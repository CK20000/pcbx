"""
pcbx_kicad.time_limit - THE TIME LIMIT IS CHOSEN BY CALCULATION (task C-757; F6: no value the owner has to pick).

The box that asks how long `route`, `place` or `all` may work offered its four choices with no word, and at 600 seconds
two of the owner's three boards gave him his input back. Here the box gets the limit THIS board needs, estimated from
the benchmark's own measured rows, and the sentence that says why:

    This board: 244 connections, 120 parts, 6 copper layers - the 9 benchmark boards of this size took 8 to 43 minutes
    to route: 1 hour is preselected.

THE ROWS (time_limit_rows.json beside this file; made by tools/time_limit_rows.py, held by a test against its sources):
every row of results/floor.json - v1.0.0's floor, measured on the PC it was built on - with its command (`route`; a
place row of the benchmark runs `pcbx all`), the board's connections (per net its pads less one), parts and copper
layers, the seconds the run took, the limit it ran under and whether it ended with a board.

THE ESTIMATE (`estimate`): the rows OF THIS SIZE are the rows of the same command whose connections OR whose parts lie
within a factor 1.5 of this board's; where there is none, the three nearest by connections (the sentence then says
`nearest in size`). What they needed is the longest of their times; where one of them had no board when its limit ended, it is more than that limit. The choice is the
smallest of the box's four that is not below it, `no limit` where an hour is not enough. A row that stopped for another
reason than time (no outline: seconds, not minutes) says nothing here and is left out.
  * COPPER LAYERS are said and not used: in the benchmark more layers made a row faster, never slower - without them
    the estimate errs on the long side.
  * `place` ALONE has no measured row (a place row places AND routes): it gets the estimate of `all`, and says so.
  * A board with more than 1.5 times the connections of the largest measured one has no row of its size: `no limit`,
    and the sentence says that it is larger than every benchmark board.

MEASURED on the 46 floor rows that ended with a board (pcbx/tests/test_plugin_time_limit.py holds it): the choice is
not below the row's own time on 46 of 46 - and on 46 of 46 with the row itself taken out of the table.

Nothing here imports wx or pcbnew: `size_of` reads what it is handed (KiCad's board object, or a test's stand-in).
"""
import json
import math
import os

BAND = 1.5                         # a row is `of this size` within this factor of the board's connections or parts
NEAREST = 3                        # where no row is of this size: this many, the nearest by connections, are read
RAN_OUT = 0.95                     # a run without a board that used this share of its limit ended FOR TIME
LIMITS = ((300, "5 minutes"), (1200, "20 minutes"), (3600, "1 hour"), (None, "no limit"))      # launcher.TIME_LIMITS (a test holds it)
MEASURED_AS = {"route": "route", "place": "all", "all": "all"}                                  # whose rows a command is read from
WORK = {"route": "to route", "all": "to place and route",
        "place": "to place AND route (place alone was not measured)"}
ROWS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "time_limit_rows.json")
_rows = None


def rows():
    """The benchmark's measured rows -> [{"row", "command", "connections", "parts", "layers", "seconds", "limit_s", "board"}]
    ([] where the file is not there: then nothing is estimated and the box is as it always was)."""
    global _rows
    if _rows is None:
        try:
            with open(ROWS_FILE, "r", encoding="utf-8") as handle:
                _rows = list(json.load(handle)["rows"])
        except (OSError, ValueError, KeyError):
            _rows = []
    return _rows


def size_of(board):
    """What the estimate needs of a board, READ from KiCad's own object (nothing is set): {"connections": per net its
    pads less one, summed; "parts": its footprints; "layers": its copper layers} - None where the board does not answer."""
    try:
        pads = {}
        for pad in board.GetPads():
            code = int(pad.GetNetCode())
            if code > 0:
                pads[code] = pads.get(code, 0) + 1
        return {"connections": sum(count - 1 for count in pads.values() if count > 1),
                "parts": len(list(board.GetFootprints())), "layers": int(board.GetCopperLayerCount())}
    except Exception:                                   # a KiCad that answers otherwise, a test's bare stand-in
        return None


def _told(row):
    """Does a row say something about TIME: it ended with a board, or it had none when its limit ended."""
    return bool(row.get("board")) or float(row.get("seconds") or 0.0) >= RAN_OUT * float(row.get("limit_s") or 0.0) > 0.0


def of_this_size(command, size, table=None, leave=None):
    """The measured rows of this size (see the module text) -> (the rows, by their connections; are they OF this size?).
    Where no row lies within the factor, the three nearest by connections are read instead (of two as near, the larger
    board) and the second answer is False: the sentence then says `nearest in size`. `leave`: a row's name that is taken
    out of the table first (how the estimate is measured against the row itself)."""
    measured = MEASURED_AS.get(command)
    same = [row for row in (rows() if table is None else table)
            if row.get("command") == measured and row.get("row") != leave and _told(row)]
    connections, parts = max(1, int(size.get("connections") or 0)), max(1, int(size.get("parts") or 0))
    near = [row for row in same
            if connections / BAND <= max(1, row["connections"]) <= connections * BAND or parts / BAND <= max(1, row["parts"]) <= parts * BAND]
    within = bool(near)
    if not near:
        near = sorted(same, key=lambda row: (round(abs(math.log(max(1, row["connections"]) / float(connections))), 9),
                                             -row["connections"], str(row.get("row"))))[:NEAREST]
    return sorted(near, key=lambda row: (row["connections"], str(row.get("row")))), within


def minutes(seconds):
    """Seconds as the sentence says them: `under a minute`, `1 minute`, `43 minutes`."""
    if seconds < 45:
        return "under a minute"
    count = int(round(seconds / 60.0))
    return "1 minute" if count <= 1 else str(count) + " minutes"


def span(low, high):
    """Two times as one: `11 to 43 minutes`, `under a minute to 5 minutes`, `43 minutes` where both read the same."""
    first, last = minutes(low), minutes(high)
    if first == last:
        return last
    if first == "under a minute" and last == "1 minute":
        return "up to a minute"
    if last.endswith(" minutes") and (first.endswith(" minutes") or first == "1 minute"):
        return first.split(" ")[0] + " to " + last
    return first + " to " + last


def estimate(command, size, limits=LIMITS, table=None, leave=None):
    """The limit a board of `size` (see size_of) needs for `command` (route | place | all) -> {"seconds": the choice
    (None: no limit), "index": its place among `limits`, "label", "need_s": what the rows of this size needed, "low_s",
    "high_s": their shortest and longest time with a board, "rows": their names, "without_a_board": how many had none when
    their limit ended, "sentence"} - or None where nothing can be said (no size, no command with a limit, no row): the
    box is then as it always was."""
    if size is None or command not in MEASURED_AS:
        return None
    near, within = of_this_size(command, size, table, leave)
    if not near:
        return None
    head = ("This board: " + str(int(size.get("connections") or 0)) + " connections, " + str(int(size.get("parts") or 0)) + " parts, "
            + str(int(size.get("layers") or 0)) + " copper layers - ")
    largest = max(row["connections"] for row in (rows() if table is None else table) if row.get("command") == MEASURED_AS[command])
    if int(size.get("connections") or 0) > BAND * largest:               # no measured row is of this size: nothing is promised
        index = next((number for number, (seconds, _label) in enumerate(limits) if seconds is None), len(limits) - 1)
        return {"seconds": limits[index][0], "index": index, "label": limits[index][1], "need_s": None, "low_s": None, "high_s": None,
                "rows": [], "without_a_board": 0,
                "sentence": head + "larger than every benchmark board (the largest has " + str(largest) + " connections): "
                + limits[index][1] + " is preselected."}
    done = [float(row["seconds"]) for row in near if row.get("board")]
    late = [float(row["limit_s"]) for row in near if not row.get("board")]
    need = max(done + [limit + 1.0 for limit in late])
    index = next((number for number, (seconds, _label) in enumerate(limits) if seconds is not None and need <= seconds),
                 next((number for number, (seconds, _label) in enumerate(limits) if seconds is None), len(limits) - 1))
    seconds, label = limits[index]
    sentence, which = head + "the ", " of this size" if within else " nearest in size"
    if done:
        sentence += (str(len(done)) + " benchmark board" + ("s" if len(done) != 1 else "") + which + " took "
                     + span(min(done), max(done)) + " " + WORK[command])
        if late:
            sentence += ", and " + str(len(late)) + " more had no board after " + minutes(max(late))
    else:
        sentence += (str(len(late)) + " benchmark board" + ("s" if len(late) != 1 else "") + which + " had no board after "
                     + minutes(max(late)))
    sentence += ": " + label + " is preselected."
    return {"seconds": seconds, "index": index, "label": label, "need_s": round(need, 1), "low_s": min(done) if done else None,
            "high_s": max(done) if done else None, "rows": [str(row.get("row")) for row in near], "without_a_board": len(late),
            "sentence": sentence}
