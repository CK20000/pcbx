"""
pcbx.area.tries - ONE MORE TRY OF AN AREA'S ROUND, AND THE ONE RULE BY WHICH IT STANDS (D-077, 2026-12-08).

A helper that could close what a plain round leaves open - a group of vias (B-313), the bundle fan (A-112), the
fan-out first (A-107), the legs of a pair, a rip-up - is never laid INSTEAD of the plain round. It is ONE MORE TRY
beside it, and ONE comparison decides which of the two stands - the same for every helper (`stands`):

    the try stands only where FEWER connections fail than in the plain round - counted one way, as the proof makes
    its failing rows (`failing`) - AND KiCad's DRC counts NO ERROR MORE on its board than on the plain round's, of
    ANY type (`more_errors`), each board read AFTER ITS OWN MENDS (a thermal relief that pcbx.area.reliefs.kicads_word
    cures is no error of a round). Else the plain round stands: also on a tie, and wherever KiCad gives no count.

THE ONE COUNT IS THE AREA'S OPEN NEEDS (D-087, 2026-12-08), FOR EVERY TRY ALIKE: the failing rows AND the pads that
wait for their via, on both sides. A wait is no success: a try that only turns a failing row into a waiting pad
gains nothing, and a try that answers waits is counted for what it does. `failing` counts the rows (a connection of
a net that lives on a plane is none, D-039); the pads that wait are read ON THE BOARD, by the caller (`stands(...,
waiting=(without, with))`; `round_with(..., waiting=<board -> how many pads wait>)`): where none is handed in, or
none waits on either board, the rows alone are the count, as before.

    Try(name, asks, routing, ...)     what a helper's owner hands in (`before`, `of_the_board`: a try that LAYS
                                      something first and reads the round's board - the fan-out first, A-107)
    failing(result, waits)            the ONE count of a round's result
    more_errors(plain, tried)         {type: [plain, with the try]} of what KiCad counts more on the try's board
    stands(name, plain, tried, ...)   THE ONE COMPARISON -> what it found
    did(result, name)                 what a try did, in its owner's words: the route result's entry under its name
    round_with(tries, ...)            -> the `round_try` of pcbx.nudge.path.route_rounds: the plain round, then every
                                         try that a failing row asks for, where the time lets the round be routed
                                         once more

THE RECORD OF A TRY (no clock in it; `rounds[].tries` of the proof's JSON is a list of them, in the order they were
made): {"name", "stood": "plain" | <name>, "asked_by": [the rows of the plain round that asked for it], "failing":
[plain, with the try | None], "errors": [plain | None, with the try | None] (KiCad's totals, the dangling ends on
reached exits set apart), "more": {type: [plain, with the try]}, "why"}. "plain" is the round as it stood BEFORE this
try - the plain route, or the route with the tries that stood before it. "failing" are the failing ROWS; where a
pad waits for its via on one of the two boards the record has "waiting": [plain, with the try | None] too, and the
two together decided (D-087). A try that laid something first (`Try.before`) says what under "before".

KiCad's word on a board is the caller's to fetch (`errors_of(board, result, folder) -> pcbx.area.runfolder.drc_
compare's answer | None`: the proof saves the board below `folder` and asks pcbx.area.reliefs.kicads_word, so that the
answer is the one AFTER the mends); it is asked only where the rows are fewer, about both boards. `errors_of` None:
KiCad is not asked at all (`pcbx area prove --no-drc`) and the rows alone decide - the record says so.

WHAT THE TRY DID (task A-125, 2026-12-10): where the route of the round WITH the try says something under the try's
own name - `result["ripup"]` of B-318's rip-up: which nets it took up for which row, what it kept - the record has it
as "did", copied as it is (`did`), whichever of the two stands. Until then a try that stood down dropped its route
result, and nobody could read why (B-318's measure on stickhub_hub: asked by 7 rows, 28 failing with it and
without). The key is ADDED to a record that exists only where a try was made: with every try off no document changes.
"""
from __future__ import annotations

import contextlib
import json
import time
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

PLAIN = "plain"


class Try:
    """ONE MORE TRY of a round, as its owner hands it in:
    name      what the record calls it ("via_groups")
    asks      asks(result) -> [str]: the failing rows of a round's result (pcbx.route.confined's) that this try
              could close; none - the try is not made, nothing is paid
    routing   routing() -> a context manager: inside it the round is routed with the try ON (outside it the try
              lays nothing, whatever its switch says); None - nothing to switch
    before    before(board) -> None | what it laid (JSON-ready; the record's "before"): called on the round's FRESH
              board inside `routing()`, right before that board is routed - for a try that LAYS SOMETHING FIRST (the
              fan-out's vias of the pads that live on a plane, task A-107). Where the try stood it is called again
              on the fresh board of every later try of the round, in the order the tries stood. None - nothing
    of_the_board   True: `asks(result, board)` - a try that has to read the round's board to know whether it is
              asked for (the pads that wait are read on the board, not in the router's result)"""

    def __init__(self, name: str, asks: Callable[..., Sequence[str]], routing: Optional[Callable] = None,
                 before: Optional[Callable] = None, of_the_board: bool = False):
        self.name = str(name)
        self.asks = asks
        self.routing = routing if routing is not None else contextlib.nullcontext
        self.before = before
        self.of_the_board = bool(of_the_board)

    def __repr__(self) -> str:
        return f"Try({self.name!r})"


def failing(result: dict, waits: Iterable[str] = ()) -> int:
    """THE ONE COUNT (D-077: by connections) of what fails in a round's result, as the proof makes its failing rows of
    it (pcbx.area.prove.Proof): every open connection - but not one of a net that lives on a plane or a region
    (`waits`: such a connection waits for its via, D-039) - and every exit that is not reached and that no open
    connection of its net names already (the connection to an exit IS an open connection where the router lists
    it: it counts once)."""
    held = set(waits or ())
    rows = [row for row in result.get("open") or [] if row.get("net") not in held]
    named = {row.get("net") for row in rows}
    missed = [entry for entry in result.get("exits") or [] if not entry.get("ok") and entry.get("net") not in named]
    return len(rows) + len(missed)


def _by_type(asked: dict) -> Dict[str, Tuple[int, int]]:
    """{type: (the input's count, the board's)} of every type KiCad counts differently on a board than on its input
    (pcbx.area.runfolder.drc_compare's `removed` and `added`; a type in neither has the input's count)."""
    found: Dict[str, Tuple[int, int]] = {}
    for part in ("removed", "added"):
        for kind, counts in (asked.get(part) or {}).items():
            found[str(kind)] = (int(counts[0]), int(counts[1]))
    return found


def more_errors(plain: dict, tried: dict) -> Dict[str, List[int]]:
    """What KiCad's DRC counts MORE on the try's board than on the plain round's, PER TYPE: {type: [plain, with the
    try]} - {} where no type has more. Both are pcbx.area.runfolder.drc_compare's answers against the SAME input: a
    type one of them does not name has the input's count there. (A total hides a new error behind a cured one: two
    reliefs mended and one clearance broken is one error MORE, of its type.)"""
    ours, theirs = _by_type(plain), _by_type(tried)
    more: Dict[str, List[int]] = {}
    for kind in sorted(set(ours) | set(theirs)):
        before = (ours.get(kind) or theirs.get(kind))[0]
        count_plain = ours[kind][1] if kind in ours else before
        count_tried = theirs[kind][1] if kind in theirs else before
        if count_tried > count_plain:
            more[kind] = [count_plain, count_tried]
    return more


def total(asked: dict) -> Optional[int]:
    """KiCad's own total of DRC errors on a board, less the dangling ends that are reached exits of the area (D-039:
    open by design) - for the record; the comparison is per type (`more_errors`)."""
    counts = asked.get("errors")
    if not counts or len(counts) < 2 or counts[1] is None:
        return None
    return int(counts[1]) - len(asked.get("exits_dangling") or [])


def stands(name: str, plain_failing: int, tried_failing: int,
           errors: Optional[Tuple[Callable[[], Optional[dict]], Callable[[], Optional[dict]]]] = None,
           waiting: Sequence[int] = (0, 0)) -> dict:
    """THE ONE COMPARISON (D-077) between a round - or a whole attempt of the proof - as it stands (`plain`) and the
    same once more with a try on. `plain_failing`, `tried_failing`: the failing ROWS of each, counted one way
    (`failing` for a round's result; the proof's failing rows for an attempt). `waiting` (D-087: THE ONE COUNT IS
    THE AREA'S OPEN NEEDS): (without, with) - how many pads WAIT FOR THEIR VIA on each board; rows and waiting pads
    together are compared. `errors`: two functions without arguments, the first for the plain board and the second
    for the try's, each -> pcbx.area.runfolder.drc_compare's answer for its board AFTER ITS OWN MENDS, or None where
    KiCad gave none; called only where the count is lower, the plain one first. None: KiCad is not asked and the
    count alone decides.
    -> {"stood": "plain" | name, "failing": [plain, tried] (the rows), "waiting": [plain, tried] (only where a pad
        waits on one of the two boards), "errors": [plain | None, tried | None], "more": {type: [plain, tried]},
        "why"} - the try stands only with FEWER open needs AND no type of error more."""
    told = {"stood": PLAIN, "failing": [int(plain_failing), int(tried_failing)], "errors": [None, None], "more": {},
            "why": ""}
    pads = (int(waiting[0]), int(waiting[1]))
    if pads[0] or pads[1]:
        told["waiting"] = [pads[0], pads[1]]

        def needs(rows: int, waits: int) -> str:
            return (f"{rows + waits} open need{'s' if rows + waits != 1 else ''} ({rows} failing, {waits} waiting for "
                    f"{'their' if waits != 1 else 'its'} via)")

        if tried_failing + pads[1] >= plain_failing + pads[0]:
            told["why"] = f"with it {needs(tried_failing, pads[1])}, without it {needs(plain_failing, pads[0])}: not fewer"
            return told
        fewer = f"{needs(tried_failing, pads[1])} where {needs(plain_failing, pads[0])} stand without it"
    elif tried_failing >= plain_failing:
        told["why"] = (f"with it {tried_failing} connection{'s fail' if tried_failing != 1 else ' fails'}, without it "
                       f"{plain_failing}: not fewer")
        return told
    else:
        fewer = (f"{tried_failing} connection{'s fail' if tried_failing != 1 else ' fails'} where {plain_failing} "
                 f"fail{'' if plain_failing != 1 else 's'} without it")
    if errors is None:
        told.update(stood=name, why=f"{fewer}; KiCad's DRC is not asked here: the rows alone decide")
        return told
    plain_asked = errors[0]()
    tried_asked = errors[1]() if plain_asked is not None else None
    if plain_asked is None or tried_asked is None:
        told["why"] = f"{fewer}, but KiCad's DRC gave no count for one of the two boards"
        return told
    told["errors"] = [total(plain_asked), total(tried_asked)]
    more = more_errors(plain_asked, tried_asked)
    if more:
        told["more"] = more
        told["why"] = (f"{fewer}, but KiCad's DRC counts more errors on its board: "
                       + ", ".join(f"{kind} {counts[1]} where the plain one has {counts[0]}" for kind, counts in more.items()))
        return told
    told.update(stood=name, why=f"{fewer}, and KiCad's DRC counts no error more on its board, of any type")
    return told


def did(result, name: str):
    """WHAT A TRY DID, IN ITS OWNER'S WORDS (task A-125): the entry of the route's result under the try's own name
    (pcbx.route.confined's `result["ripup"]` for the try `ripup`: [{for, took_up, kept, open_before, open_after}]),
    as data of its own - the result may change after it. None: the result has no such entry, an entry that is None, or
    one that is no JSON data (a record is part of a command's ONE JSON document)."""
    if not isinstance(result, dict) or result.get(str(name)) is None:
        return None
    try:
        return json.loads(json.dumps(result[str(name)], allow_nan=False))
    except (TypeError, ValueError):
        return None


def round_with(tries: Sequence[Try], errors_of: Optional[Callable] = None, waits: Iterable[str] = (),
               clock: Callable[[], float] = time.perf_counter,
               waiting: Optional[Callable[[object], int]] = None) -> Callable:
    """-> THE `round_try` OF pcbx.nudge.path.route_rounds FOR THESE TRIES (D-077: the rule lives in the proof's round
    loop, once). Called once a round with the keywords of the hook (`route`, `fresh`, `left`, `say`, `name`,
    `project`, `folder`), it
      * routes THE PLAIN ROUND FIRST - no try is on outside its own `routing()`;
      * asks every try in turn whether a failing row of the round AS IT STANDS asks for it (`Try.asks`); a try that
        no row asks for is not made and leaves no record;
      * does not begin a try where less time is left than the round took (`left`: the seconds left when the round
        began; None - no limit);
      * routes the round ONCE MORE on a fresh board (`fresh()`: the same file, the same uuid seed) inside the try's
        `routing()` - and inside that of every try that stood before it -, after what the standing tries and this
        one lay first (`Try.before`, in that order), and lets `stands` decide: fewer open
        needs - the failing rows (`failing(result, waits)`) and, D-087, the pads that wait for their via on each
        board (`waiting(board) -> int`, the caller's reading of a round's board; None: no pad is counted) -, and
        no type of KiCad's errors more (`errors_of(board, result, folder / "tries" / <label>)`, each board after
        its own mends; asked once a board);
      * notes what the try did in its record (`did`: the entry of that route's result under the try's name),
        whichever of the two stands.
    -> (the result that stands, its board, the records of the tries that were made | None where none was)."""
    held = tuple(waits or ())

    def pads_on(a_board) -> int:
        return int(waiting(a_board)) if waiting is not None else 0

    def round_try(*, route: Callable, fresh: Callable, left: Optional[float] = None,
                  say: Optional[Callable[[str], None]] = None, name: str = "the round", project=None, folder=None):
        def tell(text: str) -> None:
            if say is not None:
                say(f"{name}: {text}")

        began = clock()
        board = fresh()
        result = route(board)
        took = clock() - began
        records: List[dict] = []
        standing: List[Try] = []                              # the tries that stood: on in every later route of the round
        known: List[Tuple[object, Optional[dict]]] = []       # KiCad's word on each board that was asked about
        label = PLAIN
        for one in tries:
            asked_by = [str(row) for row in ((one.asks(result, board) if one.of_the_board else one.asks(result)) or [])]
            if not asked_by:
                continue
            count, pads = failing(result, held), pads_on(board)
            record = {"name": one.name, "stood": PLAIN, "asked_by": asked_by, "failing": [count, None],
                      "errors": [None, None], "more": {}, "why": ""}
            if pads:
                record["waiting"] = [pads, None]
            records.append(record)
            remaining = None if left is None else float(left) - (clock() - began)
            if remaining is not None and remaining < took:
                record["why"] = ("the round was not routed once more: the time limit leaves less than one route of "
                                 "the round took")
                tell(f"{one.name} - {record['why']} ({max(remaining, 0.0):.0f} s are left, the route took {took:.0f} s)")
                continue
            tell(f"{len(asked_by)} failing row{'s' if len(asked_by) != 1 else ''} of the round ask{'' if len(asked_by) != 1 else 's'} "
                 f"for {one.name} - the round is routed once more with it")
            again = clock()
            other = fresh()
            with contextlib.ExitStack() as stack:
                for earlier in standing:
                    stack.enter_context(earlier.routing())
                stack.enter_context(one.routing())
                for earlier in standing:                   # what a try that stood lays first is laid on this board too
                    if earlier.before is not None:
                        earlier.before(other)
                laid = one.before(other) if one.before is not None else None
                second = route(other)
            spent = clock() - again
            if laid is not None:
                record["before"] = laid
            errors = None
            if errors_of is not None:
                home = None if folder is None else Path(folder) / "tries"

                def word(the_board, the_result, the_label):
                    for asked_board, answer in known:      # (a board is asked about once: the one that stands
                        if asked_board is the_board:       # is the plain side of the next try)
                            return answer
                    answer = errors_of(the_board, the_result, None if home is None else home / the_label)
                    known.append((the_board, answer))
                    return answer

                errors = (lambda: word(board, result, label), lambda: word(other, second, one.name))
            record.update(stands(one.name, count, failing(second, held), errors, waiting=(pads, pads_on(other))))
            told = did(second, one.name)                       # A-125: what the try did, whichever stands
            if told is not None:
                record["did"] = told
            tell(f"{one.name} tried beside the round as it stood - "
                 + (f"the round with {one.name} stands" if record["stood"] == one.name else "the round stands as it was")
                 + f": {record['why']} (the route took {took:.0f} s, the one with {one.name} {spent:.0f} s)")
            if record["stood"] == one.name:
                result, board, label = second, other, one.name
                standing.append(one)
                took = spent
        return result, board, (records or None)

    return round_try


__all__ = ["PLAIN", "Try", "did", "failing", "more_errors", "round_with", "stands", "total"]
