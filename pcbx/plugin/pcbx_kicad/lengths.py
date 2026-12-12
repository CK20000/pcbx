"""
pcbx_kicad.lengths - the length groups of a board as the plugin's dialog shows them (task C-737, F6 x F4).

A LENGTH GROUP is a set of nets whose lengths must agree: the two lines of a pair, a bus against its clock, the lanes
of one port. pcbx names the groups of the saved board and gives each its tolerance BY CALCULATION, with the reason;
it writes them as rules for KiCad, and it lengthens the shorter nets by meanders - always on a COPY.

The dialog calculates nothing and writes nothing itself. It asks the engine - `python -m pcbx tune ...`, a process of
the ES Python like every run of the plugin - and shows what its ONE document says:

    found = lengths.start(board_path, "groups")                    the groups: kind, interface, nets, base, tolerance,
                                                                   its reason, whether KiCad gets a rule
    counted = lengths.start(board_path, "length", *lengths.nets_words(found.answer()))
                                                                   each net's length as KiCad 9's DRC counts it
    written = lengths.start(board_path, "rules", "--out", folder)  the rules, written into a COPY of the project
    tuned = lengths.start(board_path, "run", "--out", folder)      the meanders on a COPY of the board; KiCad judges

Each is an Asking (pcbx_kicad.board_values): `.done()`, `.answer()` - its Answer has `.ok`, `.said`, `.result`,
`.warnings`, `.exit_code`. What the dialog shows are LINES made here from the documents, word for word where the
engine has a sentence of its own (a group's reason, a net's reason, an error, KiCad's finding):

    head_line(found)                 ONE line: how many groups, how many with a rule - or that the board has none
    group_rows(found, counted)       a row a group (and a row a pair nobody names): what the list shows
    detail_lines(row, counted)       the chosen row in full: its nets with their lengths, its tolerance AND ITS REASON
    rules_lines(written)             what `tune rules` wrote, the verdict first
    run_lines(tuned)                 what `tune run` did, THE VERDICT FIRST: every group inside - or what could not be
                                     brought inside and why -, what was bent and by how much, KiCad's own count before
                                     and after, the result board (a COPY)
    account_lines(tuned)             every group and every net of that run: before, after, where it stands, why
    account_of(found)                the `account` of `tune groups` (C-743): where every net of the groups stands on
                                     the board AS ROUTED - `routed_said`, `standing_said`, `standing_line`,
                                     `member_said` and `lane_lines` make the head line's sentence, the rows' last
                                     words and the chosen row's lines from it

WHERE A NET STANDS - inside or outside, and by how many millimetres - is the engine's word. ON THE BOARD AS IT IS
ROUTED it stands in the document of `tune groups` itself (C-743: its `account`, pcbx.tune.standing - every net's
length, its state against the net its group is measured by and by how many mm it is short or long; a bus against
its clock, a leg of a lane with the sum over its lane); after a tuning in the document of `tune run` (each net's
`state`, `missing_mm`, `over_mm`, `reason`). The dialog subtracts nothing and reckons nothing: every figure it
shows is a figure of one of the two documents. A document WITHOUT an account (an engine before C-742) shows the
groups as before - each net's LENGTH from `tune length`, and no word on where it stands.

No value is edited here. A tolerance follows from the interface's budget in the registry (`tune.budget_*`), the
lane's share and the owner's limits; the owner's word for it is a line of his knowledge file, not a field of this
dialog.

No wx and no pcbnew here: this module is tested without KiCad.
"""
import os

from . import launcher
from .board_values import Asking

TIMEOUT = 900                  # seconds the dialog waits for `tune groups` / `tune length` (the board is classified as in a run)
WORK_TIMEOUT = 7200            # seconds (two hours) `tune rules` / `tune run` may take: KiCad judges the copy
SLOW = ("rules", "run")        # the commands that write a run folder
DIGITS = 4                     # decimals of a millimetre the dialog shows for a length (the engine's own rounding)
SHOWN = 6                      # sentences of one kind a verdict shows before it says 'and n more'
KIND_SAID = {"pair_skew": "a pair", "group_skew": "a group held against its base", "length": "a length window"}
NO_GROUP = ("This board has no length group: pcbx finds no pair and no bus on it whose interface it can name - nothing "
            "to match, no rule to write.")
AS_IT_WAS = "Your board file and the open board are as they were: the result is a COPY."
STATE_SAID = {"target": "the target", "within": "inside", "matched": "brought inside", "missing": "STILL TOO SHORT",
              "over": "TOO LONG"}          # a net's `state` in a run's document, as the dialog names it before the engine's reason
# a net's `state` in the account of `tune groups` (C-743; pcbx.tune.standing), as the dialog names it
ROUTED_SAID = {"target": "the net the others are measured against", "inside": "inside", "short": "TOO SHORT",
               "long": "TOO LONG", "open": "NOT ROUTED THROUGH - no length to match",
               "unmeasured": "not measured - a net of its group is not routed through"}


def command(home, board_path, kind, *words):
    """The command line of `pcbx tune <kind> <board> ...`."""
    return [launcher.engine_python(home), "-m", "pcbx", "tune", kind, board_path] + [str(word) for word in words]


def start(board_path, kind, *words, **more):
    """Ask `pcbx tune <kind> <board> ...` -> an Asking (see the module text). Nothing is raised."""
    if not board_path or not os.path.isfile(board_path):
        return Asking(said="the board has no file yet: save it first (pcbx works on the saved file)")
    try:
        home = more.get("home") or launcher.find_home()
    except launcher.LauncherError as error:
        return Asking(said=str(error))
    timeout = more.get("timeout") or (WORK_TIMEOUT if kind in SLOW else TIMEOUT)
    return Asking(command(home, board_path, kind, *words), home, timeout)


def number(value, digits=DIGITS):
    """A length in mm as the dialog shows it: at most `digits` decimals, no trailing zeros; '' for none."""
    if value is None or isinstance(value, bool):
        return ""
    try:
        text = ("%." + str(digits) + "f") % float(value)
    except (TypeError, ValueError):
        return str(value)
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return "0" if text in ("-0", "") else text


def _more(lines, most=SHOWN):
    """At most `most` lines, and one that says how many more there are."""
    lines = list(lines)
    return lines[:most] + (["  ... and " + str(len(lines) - most) + " more"] if len(lines) > most else [])


# ----------------------------------------------------------------------------------------------- the groups
def groups_of(answer):
    """The groups a document of `tune groups` (or `rules`) names -> a list, [] where it names none."""
    result = answer.result if answer is not None and answer.ok else {}
    return [group for group in result.get("groups") or [] if isinstance(group, dict)]


def unnamed_of(answer):
    """The pairs by name that are no group - nothing names their interface -> a list."""
    result = answer.result if answer is not None and answer.ok else {}
    return [entry for entry in result.get("unnamed") or [] if isinstance(entry, dict)]


def nets_words(answer, only=None):
    """The words of `tune length` behind the board: `--nets` with the nets of the board's groups - [] where a net's
    name holds a comma (the engine parts the list at commas: every net is asked then) or where there is no group.
    `only` (C-743): of those nets just these - the ones the document's account does not count (`uncounted_nets`)."""
    nets = sorted(set(str(net) for group in groups_of(answer) for net in group.get("nets") or []))
    if only is not None:
        nets = [net for net in nets if net in set(only)]
    if not nets or any("," in net for net in nets):
        return []
    return ["--nets", ",".join(nets)]


def lengths_of(answer):
    """{net: its length in mm} as a document of `tune length` says it (`total_mm`), {} where there is none."""
    result = answer.result if answer is not None and answer.ok else {}
    total = result.get("total_mm")
    return dict(total) if isinstance(total, dict) else {}


# ------------------------------------------------------------------------------- the board as routed (C-743)
def account_of(answer):
    """The `account` of a document of `tune groups` (C-742) - where every net of the groups stands on the board AS IT
    IS ROUTED -> the dict, {} where the document holds none (an engine before C-742, or no answer)."""
    result = answer.result if answer is not None and answer.ok else {}
    account = result.get("account")
    return account if isinstance(account, dict) else {}


def standing_of(answer):
    """{group id: its row of the account} - {} where the document has no account."""
    return {str(row.get("id")): row for row in account_of(answer).get("rows") or [] if isinstance(row, dict)}


def routed_lengths(answer):
    """{net: its length in mm} as the account of `tune groups` says it (each net's `length_mm` - the figure `tune
    length` prints as `total_mm`), {} where the document has no account."""
    return {str(member.get("net")): member.get("length_mm") for row in account_of(answer).get("rows") or []
            if isinstance(row, dict) for member in row.get("nets") or [] if isinstance(member, dict)}


def uncounted_nets(answer):
    """The nets of the board's groups that the document's account has no length for - the nets of a group that is held
    to nothing (no rule) -> a sorted list; [] where the account counts every net (or the document has no account:
    then every net is asked, `nets_words`)."""
    account = account_of(answer)
    if not account:
        return []
    return sorted(set(str(net) for group in groups_of(answer) for net in group.get("nets") or []) - set(routed_lengths(answer)))


def routed_said(answer):
    """ONE sentence of the account's own counts - the groups that stand inside, outside, have a net that is not
    routed through, are held to nothing -, '' where the document has no account."""
    account = account_of(answer)
    if not account:
        return ""
    said = " As routed: " + str(account.get("groups_inside")) + " inside, " + str(account.get("groups_outside")) + " OUTSIDE"
    if account.get("groups_with_an_open_net"):
        said += ", " + str(account["groups_with_an_open_net"]) + " with a net that is not routed through"
    if account.get("not_held"):
        said += ", " + str(len(account["not_held"])) + " held to nothing (no rule)"
    return said + "."


def standing_said(standing):
    """A group's row of the account in the few words that end its row of the list: `inside`, `OUTSIDE (...)` with how
    many of its nets are too short and too long, or that a net of it is not routed through. '' for no row."""
    if not standing:
        return ""
    if standing.get("ok") is True:
        return "inside"
    if standing.get("ok") is None:
        return "NOT ROUTED THROUGH: " + ", ".join(str(net) for net in standing.get("open") or [])
    short, long = standing.get("missing") or [], standing.get("over") or []
    said = ([str(len(short)) + " too short"] if short else []) + ([str(len(long)) + " too long"] if long else [])
    return "OUTSIDE" + (" (" + ", ".join(said) + ")" if said else "")


def standing_line(standing):
    """A group's row of the account in ONE sentence, for the chosen row: every net inside - or which nets are too
    short or too long and by how many mm, or which net is not routed through. The engine's figures."""
    if standing.get("ok") is True:
        return "every net stands inside."
    if standing.get("ok") is None:
        return ("not routed through: " + ", ".join(str(net) for net in standing.get("open") or [])
                + " - the group has no length to match.")
    said = [str(entry.get("net")) + " too short by " + number(entry.get("missing_mm")) + " mm"
            for entry in standing.get("missing") or []]
    said += [str(entry.get("net")) + " too long by " + number(entry.get("over_mm")) + " mm" for entry in standing.get("over") or []]
    return "OUTSIDE - " + ("; ".join(said) if said else "its row names no net") + "."


def member_said(member, target=None):
    """A net's row of the account as the chosen row says it behind the net's length: where it stands, by how many mm
    it is too short or too long, and its length against the net its group is measured by (`target`) - the engine's
    own `state`, `by_mm` and `skew_mm`; nothing is reckoned here."""
    state, skew = member.get("state"), member.get("skew_mm")
    said = ROUTED_SAID.get(state, str(state))
    if state in ("short", "long") and member.get("by_mm") is not None:
        said += " by " + number(member["by_mm"]) + " mm"
    if state in ("inside", "short", "long") and target and isinstance(skew, (int, float)) and not isinstance(skew, bool):
        said += "   (" + ("+" if skew > 0 else "") + number(skew) + " mm against " + str(target) + ")"
    return said


def lane_lines(standing):
    """A leg of a lane (B-418: it is in order where the SUM over its lane's legs is inside the lane's budget): what its
    row of the account says of that sum -> the lines, [] for a group that is no leg. `taken` is the engine's own
    figure: the part of the lane's budget its legs take together, 1 being all of it."""
    lane = standing.get("lane_sum") if isinstance(standing, dict) and isinstance(standing.get("lane_sum"), dict) else {}
    if not lane:
        return []
    lines = ["a leg of a lane, held by THE SUM over its lane - " + ("in order" if lane.get("in_order") else "NOT in order")
             + ": it is held to " + number(lane.get("cap_mm")) + " mm now; where the other legs of its lane take nothing it may"
             " differ by " + number(lane.get("whole_mm")) + " mm"]
    for row in lane.get("rows") or []:
        lines.append("  " + " + ".join(str(leg) for leg in row.get("legs") or []) + ": together " + number(row.get("taken"), 3)
                     + " of the lane's budget (1 is all of it) - " + ("inside" if row.get("inside") else "OUTSIDE"))
    return lines


def tolerance_said(group):
    """What a group's nets are held to, in the group's own figures: the tolerance of a pair or of a group against
    its base, or the window of a length."""
    kind, tolerance = group.get("kind"), group.get("tolerance_mm")
    if kind == "length":
        window = group.get("window_mm") if isinstance(group.get("window_mm"), dict) else {}
        least, most = number(window.get("min")), number(window.get("max"))
        if least and most:
            return "each net between " + least + " and " + most + " mm"
        return "each net " + ("at least " + least if least else "at most " + most if most else "inside its window") + " mm"
    within = "within " + number(tolerance, 2) + " mm"
    if kind == "pair_skew":
        return "its two lines " + within + " of each other"
    if group.get("compared") == "base" and group.get("base"):
        return "each net " + within + " of " + str(group["base"]) + ", either way"
    return "every net " + within + " of the longest"


def rule_said(group):
    """Does KiCad get a rule for the group - and where not, the engine's own word why."""
    if group.get("rule"):
        return "KiCad gets the rule '" + str(group.get("rule_name") or "") + "'"
    if group.get("not_measurable"):
        return ("NO rule and not tuned: " + str(group["not_measurable"]) + " is a pad-to-die length no package has - KiCad "
                "adds it into the net's length")
    if group.get("too_small"):
        return "NO rule: " + str(group["too_small"])
    return "NO rule for KiCad - its reason says why"


def head_line(answer):
    """The ONE line above the list: what the board has - or that it has no group, or why pcbx could not say."""
    if answer is None:
        return ""
    if not answer.ok:
        return "pcbx could not read the board's length groups: " + (answer.said or "it gave no reason")
    found, unnamed = groups_of(answer), unnamed_of(answer)
    beside = ""
    if unnamed:
        beside = (" " + str(len(unnamed)) + (" pair has" if len(unnamed) == 1 else " pairs have") + " the names of a pair "
                  "and no interface anybody names: no group, no rule (the last rows).")
    if not found:
        return NO_GROUP + beside
    ruled = sum(1 for group in found if group.get("rule"))
    return (str(len(found)) + (" length group" if len(found) == 1 else " length groups") + " on the saved board, "
            + str(ruled) + " with a rule for KiCad." + routed_said(answer) + beside)


def group_rows(answer, counted=None):
    """The rows of the dialog's list: a group a row, then a row for every pair nobody names.
    -> [{"id", "said", "group" | None, "unnamed" | None, "standing" | None, "note"}]; `said` is the row's text,
    `standing` the group's row of the document's account (C-743: where it stands on the board as routed; None where
    the document has no account or the group is held to nothing) - its few words end the row."""
    rows = []
    notes = list(answer.warnings) if answer is not None else []
    standing = standing_of(answer)
    for group in groups_of(answer):
        name = str(group.get("id") or "")
        said = name + "   -   " + str(group.get("what") or group.get("interface") or "") + "   -   " + tolerance_said(group)
        if not group.get("rule"):
            said += "   -   NO RULE"
        if standing.get(name):
            said += "   -   " + standing_said(standing[name])
        rows.append({"id": name, "said": said, "group": group, "unnamed": None, "standing": standing.get(name),
                     "note": next((text for text in notes if str(text).startswith(name + ":")), "")})
    for entry in unnamed_of(answer):
        nets = [str(net) for net in entry.get("nets") or []]
        name = " / ".join(nets)
        rows.append({"id": name, "said": "(no group)   " + name + "   -   nothing names its interface", "group": None,
                     "unnamed": entry, "standing": None,
                     "note": next((text for text in notes if str(text).startswith(name + ":")), "")})
    return rows


def _net_line(net, lengths, mark=""):
    length = number(lengths.get(net)) if net in lengths else ""
    return "  " + str(net) + ("   " + length + " mm" if length else "   (no length counted)") + (("   " + mark) if mark else "")


def detail_lines(row, counted=None):
    """The chosen row in full, as the lines under the list: what the group is, what its nets are held to, its nets -
    each with its length and, where the document has an account (C-743), WHERE IT STANDS on the board as routed and
    by how many mm; without one the length `tune length` counted (`counted`) -, whether KiCad gets a rule - and THE
    REASON of the tolerance, the engine's own sentence with its source."""
    if not row:
        return []
    lengths = lengths_of(counted)
    if row.get("group") is None:                               # a pair nobody names: the engine's warning is its text
        entry = row.get("unnamed") or {}
        lines = [row["id"] + " - two nets that differ by their polarity alone; nothing names their interface: no group, "
                 "no rule."]
        lines += [_net_line(net, lengths) for net in entry.get("nets") or []]
        if row.get("note"):
            lines += ["", "pcbx says: " + str(row["note"])]
        lines += ["", "To make it a group, name its interface in the board's knowledge file; the dialog edits nothing."]
        return lines
    group = row["group"]
    reason = group.get("reason") if isinstance(group.get("reason"), dict) else {}
    lines = [str(group.get("id")) + " - " + str(group.get("what") or "") + " (" + str(group.get("interface") or "?") + "): "
             + KIND_SAID.get(group.get("kind"), str(group.get("kind")))]
    lines.append("held to: " + tolerance_said(group))
    base = group.get("base")
    standing = row.get("standing") if isinstance(row.get("standing"), dict) else {}
    members = {str(member.get("net")): member for member in standing.get("nets") or [] if isinstance(member, dict)}
    if members:                                              # C-743: the account's own figures - ONE document
        lines.append("AS ROUTED: " + standing_line(standing))
        lengths = dict(lengths)
        lengths.update({net: member.get("length_mm") for net, member in members.items()})
    lines += [_net_line(net, lengths, member_said(members[net], standing.get("target_net")) if net in members
                        else "(the base)" if base and net == base else "") for net in group.get("nets") or []]
    lines += lane_lines(standing)
    for left in group.get("left_out") or []:
        lines.append("  not matched: " + str(left.get("net")) + " - " + str(left.get("why") or ""))
    lines.append(rule_said(group))
    if group.get("found_by"):
        lines.append("found by: " + str(group["found_by"]))
    if reason.get("said"):
        lines += ["", "WHY THIS TOLERANCE: " + str(reason["said"])]
    if reason.get("formula"):
        lines.append("  " + str(reason["formula"]))
    if reason.get("source"):
        lines.append("  source: " + str(reason["source"]))
    if row.get("note"):
        lines += ["", "Note: " + str(row["note"])]
    return lines


# ------------------------------------------------------------------------------------------------ the rules
def rules_lines(answer):
    """What `tune rules` said, as the lines the dialog shows: the verdict first."""
    if answer is None:
        return []
    if not answer.ok:
        return ["pcbx did not write the rules: " + (answer.said or "it gave no reason")]
    result = answer.result
    written, skipped = result.get("rules") or [], result.get("skipped") or []
    found = groups_of(answer)
    if not found:
        return [NO_GROUP]
    lines = [str(len(written)) + (" rule" if len(written) == 1 else " rules") + " for " + str(len(found))
             + (" group" if len(found) == 1 else " groups") + " written into a COPY of the project: "
             + str(result.get("file") or result.get("project") or "")]
    if skipped:
        lines.append(str(len(skipped)) + (" group has" if len(skipped) == 1 else " groups have") + " no rule:")
        lines += _more("  " + str(entry.get("id")) + ": " + str(entry.get("why") or "") for entry in skipped)
    clocks = result.get("clocks") if isinstance(result.get("clocks"), dict) else {}
    if clocks:                                               # a bus round its clock, a leg round its lane's other legs
        lines.append(str(len(clocks)) + (" net was" if len(clocks) == 1 else " nets were") + " taken AS ROUTED - rules stand "
                     "round these lengths: write the rules again when one of these nets is moved.")
        lines += _more("  " + str(net) + "   " + number(length) + " mm" for net, length in sorted(clocks.items()))
    lines += _more(["  " + str(name) for name in written], 12)
    beside = [text for text in answer.warnings if not any(str(text).startswith(str(entry.get("id")) + ":") for entry in skipped)]
    lines += ["Note: " + str(text) for text in beside[:SHOWN]]
    lines.append("Open the copy in KiCad to let its DRC judge the board under these rules. " + AS_IT_WAS)
    return lines


# -------------------------------------------------------------------------------------------------- the run
def result_board(answer):
    """The tuned board `tune run` wrote into its run folder - a COPY -, '' where its result names none."""
    result = answer.result if answer is not None and answer.ok else {}
    return str(result.get("tuned") or "")


def inside(answer):
    """Did the run end with every group inside - the engine's exit code 0?"""
    return bool(answer is not None and answer.ok and answer.exit_code == 0)


def _rows(answer):
    """(group, net row) for every net of every group of a run's document."""
    result = answer.result if answer is not None and answer.ok else {}
    return [(group, row) for group in result.get("groups") or [] if isinstance(group, dict)
            for row in group.get("nets") or [] if isinstance(row, dict)]


def _lengths(row):
    return number(row.get("before_mm")) + " -> " + number(row.get("after_mm")) + " mm"


def bent_lines(answer):
    """What was bent, and by how much: a line a net that got a meander."""
    return ["  " + str(row.get("net")) + ": " + str(row.get("bumps")) + (" bump" if row.get("bumps") == 1 else " bumps")
            + ", +" + number(row.get("added_mm")) + " mm: " + _lengths(row) + "   (" + str(group.get("id")) + ")"
            for group, row in _rows(answer) if row.get("bumps")]


def outside_lines(answer):
    """What could not be brought inside, each with the engine's own reason: a net that still lacks length or stands
    too long, a group that was not tuned (a net not routed through, a pair the project's own rules forbid to bend),
    a group that keeps what it had."""
    lines = []
    for group, row in _rows(answer):
        if row.get("state") in ("missing", "over"):
            lines.append("  " + str(row.get("net")) + " of " + str(group.get("id")) + " - " + STATE_SAID[row["state"]] + ": "
                         + str(row.get("reason") or ""))
    result = answer.result if answer is not None and answer.ok else {}
    for group in result.get("groups") or []:
        if group.get("not_tuned"):
            lines.append("  " + str(group.get("id")) + " - NOT TUNED: " + str(group["not_tuned"]))
        elif group.get("kept"):
            lines.append("  " + str(group.get("id")) + " - KEEPS WHAT IT HAD: " + str(group["kept"]))
    return lines


def judge_lines(answer):
    """KiCad's own count on the copy, under pcbx's rules: the violations before and after, what is new."""
    result = answer.result if answer is not None and answer.ok else {}
    judge = result.get("judge") if isinstance(result.get("judge"), dict) else {}
    if not judge:
        return []
    rules = judge.get("rules") or []
    lines = ["KiCad's DRC under pcbx's " + str(len(rules)) + (" rule" if len(rules) == 1 else " rules") + ": skew violations "
             + str(judge.get("skew_violations_before")) + " before, " + str(judge.get("skew_violations")) + " after; length "
             "violations " + str(judge.get("length_violations_before")) + " before, " + str(judge.get("length_violations"))
             + " after."]
    new = judge.get("errors_new") if isinstance(judge.get("errors_new"), dict) else {}
    if new:
        lines.append("KiCad names errors the untuned board does not have: "
                     + ", ".join(str(name) + " (" + str(count) + ")" for name, count in sorted(new.items())))
    else:
        lines.append("KiCad names no error the untuned board does not have.")
    if judge.get("unconnected_before") is not None and judge.get("unconnected") != judge.get("unconnected_before"):
        lines.append("Open connections: " + str(judge.get("unconnected_before")) + " before, " + str(judge.get("unconnected"))
                     + " after.")
    lines += _more("  KiCad: " + str(entry.get("text") or entry.get("rule") or "") for entry in judge.get("said") or [])
    return lines


def run_lines(answer):
    """What `tune run` said, as the lines the dialog shows: THE VERDICT FIRST (see the module text)."""
    if answer is None:
        return []
    if not answer.ok:
        return ["pcbx could not tune the board: " + (answer.said or "it gave no reason")]
    result = answer.result
    found = [group for group in result.get("groups") or [] if isinstance(group, dict)]
    if not found:
        return [NO_GROUP, AS_IT_WAS]
    untuned = [group for group in found if group.get("not_tuned")]
    lengthened = result.get("nets_lengthened")
    counted = (str(len(found)) + (" group" if len(found) == 1 else " groups") + ", " + str(lengthened)
               + (" net" if lengthened == 1 else " nets") + " lengthened")
    lines = []
    if inside(answer) and not untuned:
        lines.append("EVERY GROUP STANDS INSIDE ITS TOLERANCE (" + counted + ").")
    elif inside(answer):
        lines.append("EVERY GROUP THAT WAS TUNED STANDS INSIDE - " + str(len(untuned)) + " of the " + str(len(found))
                     + " groups " + ("was" if len(untuned) == 1 else "were") + " NOT tuned (" + counted + ").")
    else:
        lines.append("NOT EVERY GROUP STANDS INSIDE (" + counted + "). pcbx says:")
        errors = (answer.document or {}).get("errors") or []
        lines += ["  " + str(error.get("message")) for error in errors if error.get("message")]
    outside = outside_lines(answer)
    if outside:
        lines += ["", "NOT BROUGHT INSIDE, AND WHY:"] + _more(outside, 12)
    bent = bent_lines(answer)
    lines += ["", "BENT (a meander on a COPY of the board):"] + (_more(bent, 24) if bent else ["  nothing: no net was lengthened"])
    judged = judge_lines(answer)
    if judged:
        lines += [""] + judged
    notes = [text for text in answer.warnings if not any(str(text).startswith(str(group.get("id")) + ":") for group in found)]
    lines += ["Note: " + str(text) for text in notes[:SHOWN]]
    board = result_board(answer)
    lines += ["", ("result board (a COPY): " + board) if board else "the run names no result board", AS_IT_WAS]
    return lines


def account_lines(answer):
    """Every group and every net of a run: before, after, where it stands and the engine's reason - the whole
    account behind the verdict."""
    if answer is None or not answer.ok:
        return run_lines(answer)
    lines = []
    for group in answer.result.get("groups") or []:
        head = str(group.get("id")) + " - "
        if group.get("kind") == "length":
            window = group.get("window_mm") if isinstance(group.get("window_mm"), dict) else {}
            head += "window " + number(window.get("min")) + " to " + number(window.get("max")) + " mm"
        else:
            head += "tolerance " + number(group.get("tolerance_mm"), 2) + " mm, " + number(group.get("spread_mm")) + " mm apart now"
        if group.get("not_tuned"):
            head += " - NOT TUNED: " + str(group["not_tuned"])
        elif group.get("kept"):
            head += " - KEEPS WHAT IT HAD: " + str(group["kept"])
        lines.append(head)
        for row in group.get("nets") or []:
            lines.append("  " + str(row.get("net")) + "   " + _lengths(row) + "   " + STATE_SAID.get(row.get("state"), str(row.get("state")))
                         + (": " + str(row.get("reason")) if row.get("reason") else ""))
    return lines or [NO_GROUP]
