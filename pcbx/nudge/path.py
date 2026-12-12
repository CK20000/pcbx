"""
pcbx.nudge.path - open the path of a net: route it, and where it stays open at a cut that is too narrow, nudge
and route again (F5; tasks A-501 / A-502). The engine behind `pcbx nudge <project> --net NET --out DIR`.

    opened = open_path(project, ["/SCK"], work_dir=scratch)        # project: a working COPY of a run
    opened.open_before, opened.open_after      connections of the named nets the router left open: in the first round,
                                               and in the round that stands
    opened.moves                               [{"what": "part", "id", "how", "from", "to", "mm", "why"}] of the nudges
    opened.as_dict(); opened.save(new_path)    the result of the command; the board with the copper, a NEW file

`route_rounds` is the loop - route, nudge, route again; the proof of an area (pcbx.area.prove) and the board-level
job (pcbx.area.join) run the same one. Here it runs on the whole board: the named nets are laid by pcbx's
router confined to the board outline (pcbx.route.confined, swarm/INTERFACES.md B.6); every connection it leaves open
comes with its cut - where, how wide, what stands on both sides, how much the connection needs; the nudge
(pcbx.nudge.widen) opens the cut by the smallest legal move of a two-pad part that bounds it; the nets are laid
again from the nudged placement. A round of nudges that gains nothing is taken back. PATH FIRST, SPACE SECOND.

Nothing of the input is written. Behind the switch V2-NUDGE; it needs pcbx.route.confined (V2-ROUTE-CONFINED).
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from .. import classify, improve, layerplan
from .. import ids as ids_module
from .. import rules as rules_module
from ..board import Board
from ..designrules import Rules
from ..place import candidates
from ..place import crystal as crystal_module
from ..place.model import Model, PlaceError
from ..place.placer import filled_copy
from ..rules import currents as currents_module
from . import SWITCH, NudgeError, narrow_places, widen

ROUNDS = 3                        # route, nudge, route, nudge, route: a nudge that helps is followed by one more look;
#                                   a third round of nudges has not been needed by anything measured yet (ASSUMED)


def _clearance(rules: Optional[dict], net: Optional[str]) -> Optional[float]:
    """The clearance of a net by rules.json - None where the rules do not say."""
    value = (((rules or {}).get("nets") or {}).get(net) or {}).get("clearance_mm")
    return float(value) if isinstance(value, (int, float)) and value > 0 else None


def _ends(model: Model, row: dict) -> Optional[List[tuple]]:
    """Where the two ends of an open connection lie: a pad of a part (`R1.1`) or an exit (`exit:<layer>@<x>,<y>`).
    None where one of them cannot be read."""
    points = []
    for name in row.get("ends") or []:
        text = str(name)
        try:
            if text.startswith("exit:"):
                x, y = text.split("@", 1)[1].split(",")[:2]
                points.append((float(x), float(y)))
                continue
            ref, _, number = text.rpartition(".")
            pad = next(pad for pad in model.parts[ref].fp.pads if str(pad.number) == number)
            points.append((float(pad.pos[0]), float(pad.pos[1])))
        except (KeyError, IndexError, StopIteration, ValueError):
            return None
    return points if len(points) == 2 else None


def _nudges(model: Model, plan, rows: Sequence[dict], say: Callable[[str], None], rules: Optional[dict] = None) -> List[dict]:
    """One round of nudges: for every open connection that came with a cut the smallest legal move that opens it
    (pcbx.nudge.widen; with `rules` the deficit is measured on the copper). Where the router names the board's EDGE
    and nothing else - on its raster a part a few hundredths of a millimetre off a grid place is not seen, and the cut
    is read at a corner of the outline - the two-pad part that stands nearer to the edge than the path needs, between
    the connection's two ends and nearest to the cut, is the part of that cut (pcbx.nudge.narrow_places): its side
    that lacks least is tried first, then its other side.
    -> one entry per cut that was tried: the nudge's answer with the row's net."""
    tried = []
    seen = set()
    for row in rows:
        between = [name for name in (row.get("hemmed_by") or [])[:2]]
        at = row.get("at")
        clearance = _clearance(rules, row.get("net"))
        cuts = None
        if between and set(between) == {"edge"} and clearance is not None and row.get("needed_mm") is not None:
            places = narrow_places(model, row["needed_mm"], clearance, row.get("layer"), at, _ends(model, row))
            if places:
                first = places[0]
                where = f" at ({at[0]:g}, {at[1]:g})" if at is not None else ""
                say(f"nudge for {row['net']}: the router names the board's edge and nothing else{where}; {first['part']} "
                    f"stands {first['have_mm']:g} mm from the edge at ({first['at'][0]:g}, {first['at'][1]:g}) where the "
                    f"path needs {first['needed_mm']:g} mm: that is the cut")
                # the part nearest to the cut: its side that lacks least first, then its other side (a neck)
                cuts = [([f"part:{place['part']}", "edge"], place["at"]) for place in places if place["part"] == first["part"]]
        if cuts is None:
            if len(between) == 1 and at is not None:
                between.append("throat")                   # one side is named: the other is the throat's own place
            cuts = [(between, at)]
        between, at = cuts[0]
        if len(between) != 2 or row.get("needed_mm") is None or row.get("room_mm") is None:
            continue                                       # no cut that room would open (B.6: room_mm null)
        cut = (tuple(sorted(between)), row.get("layer"))
        if cut in seen:                                    # two connections through one throat: it is opened once
            continue
        seen.add(cut)
        for between, at in cuts:
            try:
                answer = widen(model, between, row["needed_mm"], row.get("layer"), at=at,
                               room_mm=row["room_mm"], plan=plan, clearance_mm=clearance)
            except NudgeError as error:
                answer = {"ok": False, "applied": False, "between": between, "layer": row.get("layer"),
                          "needed_mm": row.get("needed_mm"), "room_before_mm": row.get("room_mm"), "gained_mm": 0.0,
                          "moves": [], "refused": [], "relaid": [], "said": f"not tried: {error}"}
            answer = dict(answer, net=row["net"])
            tried.append(answer)
            say(f"nudge for {row['net']}: {answer['said']}")
            if answer["ok"]:
                break
    return tried


def not_closed(rows: Sequence[dict], closed_pads) -> List[dict]:
    """The open connections a nudge is asked for: those of `rows` that do not END on a pad of `closed_pads` - a pad a
    hard rule closes where it stands (pcbx.place.crystal, HR-SI-06). No room opens such a pad: the cut the router
    measured on its way to it is no cut to widen (task A-116)."""
    shut = set(closed_pads or ())
    return [row for row in rows if not shut.intersection(row.get("ends") or [])] if shut else list(rows)


def own_ids(filled, board, say: Callable[[str], None], name: str) -> dict:
    """A-120 (rule 2.7: the same input, the same output): WHAT KiCad ADDED WHEN IT WROTE A ROUND's FILL GETS AN ID OF
    ITS OWN, on the round's own file (pcbx.ids.own - the words of v1's route stage, task B-333). KiCad 9 gives a
    footprint of an older board the properties it lacks ("Datasheet", "Description"), each under a RANDOM uuid, and the
    uuids of the round's copper hang on the sha256 of the file the round loads (pcbx.board.Board.seed_uuids): without
    this the same input and the same switches ended with other bytes - 68 lines of the fill and every segment and via
    the round laid (CHECKER-2, 2026-12-08: rp2040_memory and tight_rp2040_mcu, twice each). What KiCad was GIVEN is the
    model's board as pcbx hands it over (`board.dumps()`: pcbx.place.placer.filled_copy stages that text for KiCad's
    own moves and its fill) - a part of the model is no addition of KiCad, a property KiCad wrote into its file is.
    -> {"derived": n, "left": n} of pcbx.ids.own; `say` gets its one line, headed by `name`, where either is not 0."""
    return ids_module.own(filled, known=ids_module.of_items(board.dumps()), say=lambda line: say(f"{name}: {line}"))


def route_rounds(project, model: Model, plan, rules: dict, classes: dict, layer_plan: dict, *, keep_in, layers,
                 nets, exits, closed, work_dir: Path, time_limit_s: Optional[float], began: float,
                 say: Callable[[str], None], name: str, confined_module,
                 closed_now: Optional[Callable[[], Sequence[str]]] = None, round_try: Optional[Callable] = None):
    """ROUTE - and where a cut is too narrow: NUDGE, and route again. Up to ROUNDS rounds; each round routes the
    whole of `nets` (None: every net with two ends in `keep_in`) from the placement as the model has it, on a copy of
    the board that KiCad filled (pcbx.place.placer.filled_copy) - the copper of a round never lies on the model's
    board. After a round with open connections every cut that room would open is nudged (pcbx.nudge.widen; `plan`
    None: no nudge). A round that is no better than the best before it ends the rounds, and the nudges that led to
    it are taken back. `closed_now` (task A-116): asked after a round for the pads a hard rule closes as the placement
    stands then ("R1.2", ...) - a connection that ends on one is asked no nudge (`not_closed`), and where no other
    connection is open the rounds end.
    `round_try` (task A-116; D-077: ONE MORE TRY OF A ROUND, never instead of it - the caller's rule decides which
    stands, pcbx.area.tries.round_with): None - a round is one route of the round's filled board, as it was. Else it
    is called once a round, with keywords, and decides which board of the round stands: `result, board, tried =
    round_try(route=, fresh=, left=, say=, name=, project=, folder=)` - `fresh() -> Board` reads the round's filled
    board again (the model's board is filled ONCE a round; the same seed for its uuids each time), `route(board) ->
    result` is this round's call of pcbx.route.confined on it with the time that is left WHEN IT IS CALLED
    (`route(board, left=)`: with that many seconds), `left` the seconds left of the time limit when the round began
    (None: no limit), `folder` the round's work folder; it returns the result and the board that stand, and what it
    tried (None | the records of its tries, kept as the round's `tries`).
    -> (rounds, the number of the round that stands, the board of that round with its copper).
    A round: {"number", "result" (pcbx.route.confined's), "open", "exits_missed", "nudges": [the nudge answers, each
    with its "net"], "seconds"} - and "tries" where `round_try` tried something, and "added_by_kicad": {"derived",
    "left"} where KiCad added something to the round's fill (task A-120, `own_ids`: before a round reads its filled
    board, what KiCad added to that file has an id of its own - the same input gives the same bytes; an id that is
    LEFT is one this result's bytes do not repeat for, and the round's log says so once)."""
    rounds: List[dict] = []
    best = None                                            # (open, exits missed, number) of the round that stands so far
    kept_board = None
    marks: List[int] = []
    added_before: Optional[dict] = None                    # what KiCad added to the fill of the round before (A-120)
    while len(rounds) < ROUNDS:
        number = len(rounds) + 1
        left = None if time_limit_s is None else float(time_limit_s) - (time.perf_counter() - began)
        if rounds and left is not None and left < rounds[-1]["seconds"]:
            say(f"{name}: no further round - {left:.0f} s are left of the time limit")
            break
        began_round = time.perf_counter()
        folder = work_dir / f"round_{number}"
        filled = filled_copy(model.board, project, folder)     # KiCad's fill of the placement as the model has it: once
        heard: List[str] = []
        added = own_ids(filled, model.board, heard.append, name)       # A-120: ... and what KiCad added to it, under its own id
        if added != added_before:                              # (said once - not round after round)
            for line in heard:
                say(line)
        added_before = added

        def fresh(filled=filled, seed=f"{name}/{number}") -> Board:
            """The round's filled board, read again: the same file and the same seed - the same uuids for the same
            copper, whichever try lays it."""
            board = Board.load(filled)
            board.seed_uuids(seed)
            return board

        def route(board, left=None):
            """This round's route of `board`. `left`: the seconds it may take - None: what is left of the time limit
            WHEN IT IS CALLED (a second route of a round starts after the first has spent its time)."""
            if left is None and time_limit_s is not None:
                left = float(time_limit_s) - (time.perf_counter() - began)
            return confined_module.confined(board, Rules(board, project.pro, project.dru), rules, classes, layer_plan,
                                            keep_in=keep_in, layers=layers, nets=nets, exits=exits, closed=closed,
                                            via_sites=None, time_limit_s=left, apply=True, log=say)

        tried = None
        try:
            if round_try is None:
                copy = fresh()
                result = route(copy, left)                     # as it was: what was left when the round began
            else:                                              # one more try of the round: its caller says which stands
                result, copy, tried = round_try(route=route, fresh=fresh, left=left, say=say,
                                                name=f"{name}, round {number}", project=project, folder=folder)
        except getattr(confined_module, "SwitchOff", ()) as error:
            raise NudgeError(f"pcbx.route.confined is behind its own switch: {error}") from error
        open_rows = list(result.get("open") or [])
        missed = [entry for entry in result.get("exits") or [] if not entry.get("ok")]
        entry = {"number": number, "result": result, "open": len(open_rows), "exits_missed": len(missed), "nudges": [],
                 "seconds": 0.0}
        if tried is not None:
            entry["tries"] = tried
        if added.get("derived") or added.get("left"):
            entry["added_by_kicad"] = dict(added)
        rounds.append(entry)
        score = (len(open_rows), len(missed), number)
        totals = result.get("totals") or {}
        say(f"{name}: round {number} - {totals.get('joined')} of {totals.get('connections')} connections routed, "
            f"{len(open_rows)} open, {len(missed)} exits not reached")
        if best is None or score[:2] < best[:2]:
            best, kept_board = score, copy
        elif marks:                                        # the nudges of the round before did not help: taken back
            model.take_back(marks[-1])
            say(f"{name}: round {number} is no better than round {best[2]}: its nudges are taken back")
            entry["seconds"] = time.perf_counter() - began_round
            break
        if (not open_rows and not missed) or plan is None or number == ROUNDS:
            entry["seconds"] = time.perf_counter() - began_round
            break
        asked = not_closed(open_rows, closed_now() if closed_now is not None else ())
        if len(asked) < len(open_rows):
            say(f"{name}: {len(open_rows) - len(asked)} open connection{'s end' if len(open_rows) - len(asked) > 1 else ' ends'} "
                f"on a pad that a hard rule closes: no nudge is asked for {'them' if len(open_rows) - len(asked) > 1 else 'it'} "
                f"- no room opens such a pad")
        marks.append(model.mark())
        entry["nudges"] = _nudges(model, plan, asked, say, rules)
        entry["seconds"] = time.perf_counter() - began_round
        if not any(answer["ok"] and answer["applied"] for answer in entry["nudges"]):
            break                                          # nothing could be moved: the list stands as it is
    return rounds, best[2], kept_board


class Opened:
    """What opening the path of some nets gave."""

    def __init__(self, nets: Sequence[str], model: Model, board, rounds: List[dict], stands: int, seconds: float,
                 lines: List[str], notes: List[str]):
        self.nets, self.model, self.board = list(nets), model, board
        self.rounds, self.stands = rounds, stands
        self.seconds, self.lines, self.notes = seconds, lines, notes
        self.result = rounds[stands - 1]["result"]
        self.open_before = rounds[0]["open"]
        self.open_after = rounds[stands - 1]["open"]
        made = [nudge for entry in rounds[:stands - 1] for nudge in entry["nudges"] if nudge["ok"] and nudge["applied"]]
        self.nudges = made
        self.moves = [move for nudge in made for move in nudge["moves"]]

    @property
    def state(self) -> str:
        """"open": a connection is still open; "routed": none is; `gained` says whether a nudge helped."""
        return "routed" if self.open_after == 0 else "open"

    @property
    def gained(self) -> int:
        return self.open_before - self.open_after

    def save(self, path) -> Path:
        return self.board.save(path)

    def timing(self) -> dict:
        return {"seconds": round(self.seconds, 1), "rounds": [round(float(entry["seconds"]), 1) for entry in self.rounds]}

    def as_dict(self) -> dict:
        totals = self.result.get("totals") or {}
        return {
            "nets": list(self.nets), "state": self.state,
            "router_count": {"connections": totals.get("connections"), "joined": totals.get("joined")},   # as the router sees ends
            "open_before": self.open_before, "open_after": self.open_after, "gained": self.gained,
            "moves": self.moves,
            "nudges": [{"net": nudge["net"], "between": nudge["between"], "layer": nudge["layer"],
                        "needed_mm": nudge["needed_mm"], "room_before_mm": nudge["room_before_mm"],
                        "gap_mm": nudge.get("gap_mm"),     # the cut measured on the copper: {have, needed} | null
                        "gained_mm": nudge["gained_mm"], "relaid": nudge["relaid"], "said": nudge["said"]}
                       for nudge in self.nudges],
            "open": [{"net": row["net"], "ends": list(row.get("ends") or []), "reason": row.get("reason"),
                      "said": row.get("said"), "hemmed_by": list(row.get("hemmed_by") or []), "at": row.get("at"),
                      "layer": row.get("layer"), "needed_mm": row.get("needed_mm"), "room_mm": row.get("room_mm")}
                     for row in self.result.get("open") or []],
            "tried": [{"round": entry["number"], "net": nudge["net"], "ok": bool(nudge["ok"]), "said": nudge["said"],
                       "between": list(nudge.get("between") or []), "gap_mm": nudge.get("gap_mm"),
                       "refused": nudge.get("refused") or []} for entry in self.rounds for nudge in entry["nudges"]],
            "rounds": [{"round": entry["number"], "stands": entry["number"] == self.stands, "open": entry["open"]}
                       for entry in self.rounds],
            "notes": list(self.notes),
        }


def open_path(project, nets: Sequence[str], *, work_dir, classes: Optional[dict] = None, rules: Optional[dict] = None,
              layer_plan: Optional[dict] = None, time_limit_s: Optional[float] = None,
              log: Optional[Callable[[str], None]] = None) -> Opened:
    """Route the named nets on the board as it stands and nudge where a cut is too narrow (see the module text).
    `project`: the working copy of a run; `work_dir`: a scratch folder for the boards KiCad fills before a round.
    NudgeError where the call cannot be used (no such net, no router in this tree, the switch off)."""
    if not improve.on(SWITCH):
        raise NudgeError(f"the nudge is a change of v2 behind the switch {SWITCH}: it is neither kept nor tried "
                         f"(PCBX_TRY={SWITCH})")
    try:
        from ..route import confined as confined_module
    except ImportError as error:
        raise NudgeError(f"a path is opened with pcbx.route.confined (task B-304): this tree does not have it yet "
                         f"({error})") from error
    began = time.perf_counter()
    lines: List[str] = []
    notes: List[str] = []

    def say(text: str) -> None:
        lines.append(text)
        if log is not None:
            log(text)

    board = project.board()
    if board.outline is None:
        raise NudgeError("the board has no closed outline on Edge.Cuts")
    known = set(board.net_pads())
    missing = [net for net in nets if net not in known]
    if missing or not nets:
        raise NudgeError(f"the board has no net {', '.join(missing)}" if missing else "no net is named")
    classes = classes if classes is not None else classify.classify_nets(project)
    if layer_plan is None:
        layer_plan = layerplan.plan(project, classes)
    if rules is None:
        rules = rules_module.derive(project, classes, currents_module.estimate(project, classes), plan=layer_plan)
    model = crystal_module.judged(Model.open(project, classes=classes))      # (A-115: a nudge puts no pad of a foreign
    #                                                         net under a crystal - behind V2-CRYSTAL-KEEPOUT)
    try:
        plan = candidates.Plan(project, classes, model=model, layer_plan=layer_plan)
    except PlaceError as error:                           # a board without blocks (no anchor): its rule distances are
        plan = candidates.Plan(project, classes, blocks={"blocks": [], "order": []}, model=model, layer_plan=layer_plan)
        notes.append(f"the board has no blocks ({error}): no rule distance is known that a nudge could break")
    rounds, stands, kept_board = route_rounds(project, model, plan, rules, classes, layer_plan, keep_in=model.outline,
                                              layers=None, nets=list(nets), exits=[], closed=[], work_dir=Path(work_dir),
                                              time_limit_s=time_limit_s, began=began, say=say, name="nudge",
                                              confined_module=confined_module)
    opened = Opened(nets, model, kept_board, rounds, stands, time.perf_counter() - began, lines, notes)
    say(f"nudge: {', '.join(nets)} - {opened.open_before} connections open before, {opened.open_after} after; "
        f"{len(opened.moves)} parts moved ({opened.seconds:.1f} s)")
    return opened


__all__ = ["ROUNDS", "Opened", "not_closed", "open_path", "route_rounds"]
