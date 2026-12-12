"""
pcbx.tune.meander - THE WIRING of the length tuning: which nets get how much length, on which stretches, in which
room, and the laying (F4-2, task B-402; swarm/INTERFACES.md B.3 and B.7; knowledge/research/length_tuning.md section
3 (5) to (7); switch V2-LENGTH-TUNE). The GEOMETRY of a meander is pcbx.tune.shape's (task C-610), the ROOM of a
stretch pcbx.tune.room's, THE MEASURE pcbx.tune.length's - KiCad 9's DRC arithmetic (task B-403).

    result = tune(board, found, rules, design, apply=True, keep_partial=False, context=None, exact=None,
                  may_bend=None, time_left=None, skip=None, changes=None, judge=None, closed=None,
                  use_height=True)
                                                    `found`: the groups of pcbx.tune.groups
    want = plan(lengths, found, stuck=(), held=(), free=(), loose=(), smallest=0.0)
                                                    the length every net shall have - numbers alone, no board
    added / amplitude_for / bump                    one bump (pcbx.tune.shape's; the names this module always had)

WHAT IS TUNED: every group with a rule - a skew group (`pair_skew`, `group_skew`: no net shorter than the group's
LONGEST by more than the tolerance - KiCad's skew is every net against the longest of the rule; a CLOCKED BUS is
held against its base instead, below) and a window (`length`: every net between `window_mm.min` and `.max`). A
meander only ADDS length: a net above a window's `max` is said (`over`), never bent.

THE PLAN comes first, in numbers alone (`plan`): a net that is shorter than the longest of a skew group by more than
the tolerance shall stand in the MIDDLE of the window below it (longest - tolerance / 2: inside the tolerance, not on
its edge); a net below a window's `min` in the middle of the window; a net of several groups gets the largest of
its needs, and what one group lengthens the other groups see - reckoned again until nothing moves. No net is planned
above a window's `max`.
THE NETS ARE LAID ONE AT A TIME, the one with the LONGEST planned length first, and the plan is reckoned again from
the lengths as they then ARE: a net is only ever lengthened towards a length that already stands on the board. A
net that does not get there is put back as it was (`keep_partial`: it keeps what it got) and is not asked again;
what was planned to follow it is planned anew without it.

A GROUP WITH A BASE (`base`: the clock of a bus - every other net of the group is matched to IT; CHECKER-2's finding
of 2026-12-08 on system76_launch's Quad-SPI bus: its clock found no room, and a data line was lengthened towards the
chip select all the same - 5.6 mm further from its clock). THE RULE: no net of such a group ends farther from its
base than it was, unless it then stands within the tolerance of it.
  the base first  while the base stands shorter than the group's longest net by more than the tolerance, the group
                  plans its base ALONE; the other nets follow when the base stands inside. A base that does not get
                  there leaves its group as it was: nothing else of it is lengthened for it (`kept` says why).
  the bounds      whatever asks for a net's length - another group it is in - it is never planned above its base +
                  the tolerance, and a base never above the shortest other net of its group + the tolerance, each
                  from the lengths as they STAND: every single net that is laid keeps the rule. A net whose aim
                  lies above such a bound is not planned at all.
  all or nothing  where a base would have to rise above its bound - a net of its group stands far below it - the
                  group is ONE TRANSACTION: its nets are laid with the group's own bounds lifted, the base before
                  the others of the same aim, and then every net of it is held against the rule. Where one breaks
                  it (it did not follow its base), ALL the group got is taken out again, the group KEEPS WHAT IT
                  HAD (`kept`) and plans nothing more; its bounds stay.
A net that is not routed through and a net of negative length are no measure: they bound nothing.

A GROUP HELD AGAINST ITS BASE (B-414; pcbx.tune.groups `compared_to_base`: a clocked bus - ULPI, SD, Quad-SPI, RGMII,
HyperBus, SPI; CHECKER-2's finding of 2026-12-08 on buspirate5's Quad-SPI bus). Its budget is between EACH SIGNAL AND
ITS CLOCK, either way - not between each net and the longest. So for such a group (`_held_to`):
  the plan        nothing is aimed at the group's longest net. THE BASE IS LENGTHENED ONLY WHERE A NET STANDS MORE THAN
                  THE TOLERANCE ABOVE IT, alone and first, by JUST what brings that net within the tolerance: to (that
                  net - tolerance) and, inside by it, the least length a meander adds (`smallest`: a bump without legs of
                  the smallest amplitude - what no bump could add afterwards; half the tolerance where that is less).
                  Then every net that stands more than the tolerance BELOW the base, as it stands, shall stand in the
                  middle under it (base - tolerance / 2). A base that does not get there leaves its group as it was
                  (`kept`), as before; the bounds, the transaction and the rule above hold for it unchanged.
  the account     the group's `target_net` is its BASE: `skew_mm` of a net is its length less the base's; a net more
                  than the tolerance BELOW it is `missing` with what it lacks; a net more than the tolerance ABOVE it
                  is `over` - a meander only adds length, the base would have to be that much longer, and the row says
                  why it is not (a base without room: never a silent pass). The base's own row is `target`, or
                  `missing` with what it lacks to bring its longest net inside (it asks for its room); the group says
                  `compared: "base"` and `base_added_mm`: what was laid on the clock.
The lanes of one port (their budget holds between any two lanes) keep the comparison with the longest net, and with
it everything above.

THE LEGS OF A LANE (B-418; pcbx.tune.groups `lane_state`: THE LANE'S SUM). A lane cut by series parts is several
pairs, each with its SHARE of the lane's budget as its tolerance - sufficient, not necessary: on system76_launch a
leg 0.0811 mm apart (share 0.07) was named `open` and two USB legs of 1.51 and 1.53 mm (share 1.5) were bent, each in
a lane that took 0.08 of 0.15 mm and 1.98 of 3 mm. So a leg is held to THE SUM OVER ITS ROW:
  in order        a leg above its share is in order (`within`, its reason names the sum) where every row it stands
                  in is inside the lane's budget; where a row is outside, the legs above their share are `missing`
                  what brings the row inside by themselves - a leg within its share holds its part;
  the plan        of a row that is outside ONE leg is planned: the one that takes most of the lane (a leg that does
                  not get there is passed over - the next one gives), by JUST what brings the row inside, and inside
                  by the least length a meander adds (half of what the other legs leave it where that is less) -
                  the least total length; then the plan is reckoned again from the lengths as they stand;
  the group       says `lane_sum`: {"in_order", "cap_mm": what it is held to (its rule), "whole_mm", "rows"}.
A leg whose rows are not whole (a neighbour without a share) or not measured is held to its share, as before.
THE LOWEST BUMP (B-418): where a stretch is asked for less than its lowest bump adds, the net still lacks length to
stand inside (one that stands inside after an earlier stretch gets no bump for the middle of its window alone), and
with that bump it still stands inside every group of it (`_ceiling`), exactly that bump is asked for - a pair
0.0811 mm apart with a tolerance
of 0.07 mm was aimed at the middle (0.046 mm to add), the lowest bump adds 0.080 mm, and nothing was laid. One line of
a pair may so pass the other line - by less than the tolerance: the pair stands inside the other way round, and the
line that was the shorter is the one the other is measured against. Where even the lowest bump would leave the net
outside (0.04 mm apart, 0.03 allowed, the bump adds 0.12), nothing is laid and the net says what it misses, as before.

A NET IS LENGTHENED on its straight stretches, the longest first: `room.beside` gives the stretch's room from the
exact index, `shape.meander` the meander that adds what is still missing (or the most that fits - the rest goes to
the next stretch), and pcbx.route.exact judges the pieces that leave the old track's line BEFORE anything is laid;
where it refuses them, a disc round the place it names goes off the room and the shape is asked again (ASK_AGAIN
times). Then the stretch's track is taken out and the pieces are laid: same net, layer, width, and locked where the
track was. Vias and pads stay where they are.
  which tracks    `may_bend`: None - every straight track that is not locked (a locked track and an arc are the
                  designer's); a set of uuids - exactly these tracks, locked or not (the route's own copper: it locks
                  its critical nets itself). A piece this call laid is never bent again.
  a pair          one line of a `pair_skew` group gets LOW bumps without legs (shape's style "pair"), on the side
                  AWAY from the other line, on a stretch that runs beside it (within `tune.pair_bump_gaps` gaps:
                  coupled); a stretch the other line does not run beside is a single line's and is bent as one
                  (where the pair parts to reach its pads - and the only place where a pair whose gap is too small
                  for a low bump can be mended); where the other line runs on both sides of a stretch, it gets none.
                  THE PROJECT'S OWN PAIR RULES are kept (`_pair_rules`): where a custom rule bounds a pair's gap
                  (`diff_pair_gap` with a `max`), no bump is laid on a stretch beside the other line; where one
                  bounds the uncoupled length (`diff_pair_uncoupled`), no line of a pair is lengthened at all and
                  its group says `not_tuned` - KiCad's DRC of the result would count either as a new error.
  the leg gap     to the net's own other copper: pcbx.tune.room.own_copper.
  under a router  `judge` and `closed` are the router's own word (pcbx.tune.stage): `judge(net, candidates, ignore)`
                  takes the place of the plain exact check - the router judges new copper with its guards too (a
                  pad cut off its pour); `closed(net, track, zone)` names what else the room loses - where a fast
                  net has no reference copper under it (HR-SI-02).

NO ROOM IS SAID, never hidden: the net is `missing` with the millimetres it still lacks, the words of the stretches
that could not take them, and `room_request` - what F4 asks of the nudge (F5): the rectangle beside the first stretch
that named one, as pcbx.tune.shape reckons it (`needed_mm`: what that stretch could not add of what it was asked
for; with that much free room the stretch holds it). A group with a net named in `skip` ({net: why} - a net that
is not routed through, a net whose length is negative) is not tuned and says `not_tuned`. So does every group of a
board whose project has LENGTH OR SKEW RULES OF ITS OWN (a custom rule with `length` or `skew` and a `max`, other than
this package's own block): pcbx does not read the designer's rules as groups yet, KiCad's DRC judges the result under
them, and a net lengthened for a group of pcbx's could pass one - nothing is tuned there.

    result = {"groups": [{"id", "kind", "target_mm", "target_net", "tolerance_mm", "window_mm", "spread_mm",
                          "not_tuned": why | None, "kept": why a group with a base keeps what it had | None,
                          a group held against its base also "compared": "base", "base_added_mm",
                          "nets": [{"net", "before_mm", "after_mm", "skew_mm", "bumps", "added_mm",
                                    "state": target | within | matched | missing | over, "missing_mm", "over_mm",
                                    "reason", "room_request": {"layer", "rect": [x0, y0, x1, y1], "needed_mm"} | None}]}],
              "tracks_before", "tracks_after", "seconds", "nets_lengthened", "nets_missing", "room_tests",
              "refused": how often the exact check refused a meander the room held, "out_of_time": bool}

NOT YET (said, not hidden): the two lines of a pair are not bent TOGETHER (shape's style "together": needed where a
pair is also a member of a group, a HyperBus clock pair - its lines are lengthened one by one with low bumps and
say what they miss); a net is not tuned again after a later stage changed it; a meander does not ask whether its
reference plane is whole under it; arcs are no stretches.
"""
from __future__ import annotations

import math
import time
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from shapely.geometry import LineString, Point
from shapely.ops import nearest_points, unary_union

from .. import improve, params
from . import room as room_module
from . import shape
from . import values  # noqa: F401 - the numbers of this package are declared there
from .groups import SWITCH, SwitchOff, compared_to_base, lane_state
from .length import lengths as lengths_of
from .shape import added, amplitude_for, bump  # noqa: F401 - one bump: the names this module had before C-610

ASK_AGAIN = 3             # how often the shape is asked again for a stretch whose meander the exact check refused (each
#                           time with a disc off the room): the room is the exact index's own geometry, so a refusal is
#                           rare - a mask opening, a rounding - and three more questions are a bound in work, not in time
TRIES = 2                 # how often one net is lengthened in one call: once, and once more where a net of another of
#                           its groups came out longer after it (the plan lays the longest first, so that is rare)
SKEW = ("pair_skew", "group_skew")
Pt = Tuple[float, float]


class _Run:
    """One straight track of a net and the frame along it."""

    def __init__(self, track):
        self.track = track
        (ax, ay), (bx, by) = track.start, track.end
        self.start, self.length = (float(ax), float(ay)), math.hypot(bx - ax, by - ay)
        self.along = ((bx - ax) / self.length, (by - ay) / self.length) if self.length > 0.0 else (1.0, 0.0)
        self.across = (-self.along[1], self.along[0])

    def at(self, u: float, v: float) -> Pt:
        return (round(self.start[0] + u * self.along[0] + v * self.across[0], 6),
                round(self.start[1] + u * self.along[1] + v * self.across[1], 6))

    def off(self, point: Sequence[float]) -> float:
        """How far a point lies beside the run's line."""
        return abs((point[0] - self.start[0]) * self.across[0] + (point[1] - self.start[1]) * self.across[1])


def _centre_line(track):
    points = [tuple(point) for point in track.points]
    return LineString(points) if len(points) > 1 and points[0] != points[-1] else Point(points[0])


def _toward(run: _Run, middle: float, beside: Sequence[tuple], reach: float) -> int:
    """The side of a run on which the other line of its pair runs beside this place (+1 | -1), 0 where it is further
    than `reach` (copper to copper) - there the two are not coupled. `beside`: (centre line, width) of the other
    line's tracks on the run's layer."""
    here = Point(run.at(middle, 0.0))
    nearest, toward = None, 0
    for line, width in beside:
        away = line.distance(here) - width / 2.0 - float(run.track.width) / 2.0
        if away <= reach and (nearest is None or away < nearest):
            spot = nearest_points(line, here)[0]
            lean = (spot.x - here.x) * run.across[0] + (spot.y - here.y) * run.across[1]
            if abs(lean) < 1e-6:                          # ahead of the run or behind it, on its own line: not beside it
                continue
            nearest, toward = away, (1 if lean > 0.0 else -1)
    return toward


def _away(run: _Run, beside: Sequence[tuple], reach: float) -> Optional[int]:
    """The side of a run that looks AWAY from the other line of its pair (+1 | -1) - asked at seven places along it;
    None where the other line runs nowhere beside it (either side will do), 0 where it runs on both its sides."""
    sides = {_toward(run, run.length * eighth / 8.0, beside, reach) for eighth in range(1, 8)} - {0}
    if not sides:
        return None
    return -sides.pop() if len(sides) == 1 else 0


def _is_tuned(group: dict) -> bool:
    """Is this a group the tuning works on - one with a rule, and a tolerance (skew) or a window (length)?"""
    if not group.get("rule"):
        return False
    if group.get("kind") in SKEW:
        return group.get("tolerance_mm") is not None
    window = group.get("window_mm") or {}
    return group.get("kind") == "length" and (window.get("min") is not None or window.get("max") is not None)


def _base(group: dict) -> Optional[str]:
    """The base of a skew group - the net its other nets are matched to, a bus's clock - where it is one of its nets."""
    base = group.get("base")
    if group.get("kind") in SKEW and base and base in group["nets"] and len(group["nets"]) > 1:
        return base
    return None


def _held_to(group: dict) -> Optional[str]:
    """B-414 - the base of a group whose EVERY NET IS HELD AGAINST IT, either way (a clocked bus: pcbx.tune.groups
    `compared_to_base`; module text), else None: a pair, the lanes of one port and a window are held as they were."""
    return _base(group) if compared_to_base(group) else None


def _bounds(lengths: Dict[str, float], found: Sequence[dict], free: Iterable[str] = (),
            loose: Iterable[str] = ()) -> Dict[str, Tuple[float, str]]:
    """How long a net may become BY ITS BASE (module text: the bounds): {net: (mm, the words of that bound)}, from the
    lengths as they stand - a net of a group with a base not above the base + the tolerance, the base not above the
    shortest other net of its group + the tolerance. `free`: the ids of groups that bound nothing (the group that is
    laid as one transaction); `loose`: nets whose length is no measure - they bound nothing and are not bounded."""
    lifted, unmeasured = set(free), set(loose)
    bounds: Dict[str, Tuple[float, str]] = {}
    for group in found:
        base = _base(group)
        if base is None or group["id"] in lifted or base in unmeasured or group.get("tolerance_mm") is None:
            continue
        tolerance = float(group["tolerance_mm"])
        others = [net for net in group["nets"] if net != base and net not in unmeasured]
        if not others:
            continue
        # (the shape meets a length within shape.EQUAL_MM: a bound stands two of them inside the tolerance)
        ceiling = float(lengths[base]) + tolerance - 2.0 * shape.EQUAL_MM
        for net in others:
            if ceiling < bounds.get(net, (float("inf"), ""))[0]:
                bounds[net] = (ceiling, f"more than {tolerance:g} mm above {base} ({float(lengths[base]):.4f} mm), the base of "
                                        f"{group['id']}")
        shortest = min(others, key=lambda net: (float(lengths[net]), net))
        ceiling = float(lengths[shortest]) + tolerance - 2.0 * shape.EQUAL_MM
        if ceiling < bounds.get(base, (float("inf"), ""))[0]:
            bounds[base] = (ceiling, f"more than {tolerance:g} mm above {shortest} ({float(lengths[shortest]):.4f} mm), a net of "
                                     f"{group['id']} whose base it is")
    return bounds


def _left(group: dict, before: Dict[str, float], after: Dict[str, float], loose: Iterable[str] = ()) -> List[dict]:
    """The nets of a group with a base that BREAK ITS RULE between two states of the lengths (module text): farther
    from the base than before, and not within the tolerance of it."""
    base = _base(group)
    unmeasured = set(loose)
    if base is None or base in unmeasured or group.get("tolerance_mm") is None:
        return []
    tolerance = float(group["tolerance_mm"])
    broken = []
    for net in group["nets"]:
        if net == base or net in unmeasured:
            continue
        was, stands = abs(float(before[net]) - float(before[base])), abs(float(after[net]) - float(after[base]))
        if stands > tolerance + 1e-6 and stands > was + 1e-6:
            broken.append({"net": net, "base": base, "before_mm": round(was, 4), "after_mm": round(stands, 4),
                           "tolerance_mm": tolerance})
    return broken


def plan(lengths: Dict[str, float], found: Sequence[dict], stuck: Iterable[str] = (), held: Iterable[str] = (),
         free: Iterable[str] = (), loose: Iterable[str] = (), smallest: float = 0.0) -> Dict[str, float]:
    """The length every net of the groups shall have, in numbers alone (module text): {net: mm}, never less than the
    net has. `lengths`: {net: mm as it is}; `found`: the groups that are tuned; `stuck`: nets that stay as long as
    they are (no track that may be bent, tried and not got there) - the others are planned round them; `held`: the
    ids of groups that plan nothing (not tuned, or kept as they were) - a base of theirs still bounds its nets;
    `free`, `loose`: as `_bounds` takes them; `smallest`: the least length a meander adds, mm - a base that is
    lengthened for a net above it is aimed that much (and two shape.EQUAL_MM) inside (module text: A GROUP HELD
    AGAINST ITS BASE)."""
    want = {net: float(value) for net, value in lengths.items()}
    fixed = set(stuck)
    quiet = set(held)
    skews = [group for group in found if group.get("kind") in SKEW]
    windows = [group for group in found if group.get("kind") == "length"]
    caps: Dict[str, float] = {}                           # no net is planned above the `max` of a window it stands in
    for group in windows:
        most = (group.get("window_mm") or {}).get("max")
        if most is not None:
            for net in group["nets"]:
                caps[net] = min(caps.get(net, float("inf")), float(most) - 2.0 * shape.EQUAL_MM)
    bounds = _bounds(lengths, skews, free, loose)        # ... and none above what its base allows

    def aimed(net: str, aim: float) -> Optional[float]:
        aim = min(aim, caps.get(net, float("inf")))
        if net in bounds and bounds[net][0] < aim - 1e-9:   # it would leave its base: not planned at all
            return None
        return aim

    by_id = {group["id"]: group for group in skews}
    unmeasured = set(loose)
    for _round in range(2 * len(found) + 4):              # what one group lengthens the others see: until nothing moves
        moved = False
        # B-418 - THE LANE'S SUM (module text): the legs of a lane are held to the SUM over their row, not each to its
        # share. Where a row is outside, ONE leg of it is planned - the one that takes most of the lane and can still
        # be lengthened - by JUST what brings the row inside, and inside by what no bump could add afterwards
        lanes = lane_state([group for group in skews if group["id"] not in quiet],
                           {net: length for net, length in want.items() if net not in unmeasured})
        rows_seen = set()
        for name in sorted(lanes):
            for row in lanes[name]["rows"]:
                if row["inside"] or frozenset(row["legs"]) in rows_seen:
                    continue
                rows_seen.add(frozenset(row["legs"]))
                for leg_id in sorted(row["legs"], key=lambda one: (-lanes[one]["taken"], one)):
                    leg = by_id[leg_id]
                    short, long = sorted(leg["nets"], key=lambda net: (want[net], net))
                    if short in fixed:
                        continue                              # it does not get there: the next leg of the row gives
                    left = float(lanes[leg_id]["whole_mm"]) * (1.0 - (row["taken"] - lanes[leg_id]["taken"]))
                    goal = (left - min(left / 2.0, float(smallest) + 2.0 * shape.EQUAL_MM) if left > 0.0
                            else float(leg["tolerance_mm"]) / 2.0)      # the other legs alone fill the row: to its share
                    aim = aimed(short, want[long] - goal)
                    if aim is not None and aim > want[short] + 1e-9:
                        want[short], moved = aim, True
                        break
        for group in skews:
            if group["id"] in quiet or group["id"] in lanes:  # (a leg of a lane is planned above, by its row)
                continue
            tolerance = float(group["tolerance_mm"])
            clock = _held_to(group)
            if clock is not None:                         # B-414: every net against the base, either way (module text)
                others = [net for net in group["nets"] if net != clock]
                top = max(want[net] for net in others)
                if top - float(lengths[clock]) > tolerance + 1e-9:
                    # a net stands more than the tolerance ABOVE the base: the base first and alone, by just what
                    # brings that net inside - and inside by what no bump could add afterwards
                    if clock not in fixed:
                        aim = aimed(clock, top - tolerance + min(tolerance / 2.0, float(smallest) + 2.0 * shape.EQUAL_MM))
                        if aim is not None and aim > want[clock] + 1e-9:
                            want[clock], moved = aim, True
                    continue                              # (the others follow when the base STANDS; else the group keeps what it had)
                for net in others:                        # then every net more than the tolerance BELOW the base, as it stands
                    if net in fixed or float(lengths[clock]) - want[net] <= tolerance + 1e-9:
                        continue
                    aim = aimed(net, float(lengths[clock]) - tolerance / 2.0)
                    if aim is not None and aim > want[net] + 1e-9:
                        want[net], moved = aim, True
                continue
            longest = max(want[net] for net in group["nets"])
            members = group["nets"]
            base = _base(group)
            if base is not None and longest - float(lengths[base]) > tolerance + 1e-9:
                if base in fixed:                         # its base does not get there: the group keeps what it had
                    continue
                members = [base]                          # the base first: the others follow when it STANDS inside
            for net in members:
                if net in fixed or longest - want[net] <= tolerance + 1e-9:
                    continue
                aim = aimed(net, longest - tolerance / 2.0)
                if aim is not None and aim > want[net] + 1e-9:
                    want[net], moved = aim, True
        for group in windows:
            if group["id"] in quiet:
                continue
            window = group.get("window_mm") or {}
            least, most = window.get("min"), window.get("max")
            if least is None:
                continue
            for net in group["nets"]:
                if net in fixed or want[net] >= float(least) - 1e-9:
                    continue
                # the middle of the window; a window without an upper end: just inside it (the shape meets a length
                # within shape.EQUAL_MM)
                aim = aimed(net, (float(least) + float(most)) / 2.0 if most is not None else float(least) + 2.0 * shape.EQUAL_MM)
                if aim is not None and aim > want[net] + 1e-9:
                    want[net], moved = aim, True
        if not moved:
            break
    return want


def _outside(net: str, length: float, want: Dict[str, float], found: Sequence[dict],
             lengths: Optional[Dict[str, float]] = None, shorts: Optional[List[float]] = None) -> List[str]:
    """The groups a net of this length is still OUTSIDE of, the others as long as they are planned: [what lacks].
    `lengths`: the nets as they stand - a group whose base does not stand inside yet asks nothing of its other nets
    (module text: the base first; what such a net may become is the plan's bound). `shorts` (B-418): a list that gets
    the millimetres of each lack - the largest is what the net must still get to stand inside."""
    said: List[str] = []

    def lacks(short: float, words: str) -> None:
        said.append(f"{short:.4f} mm still missing {words}")
        if shorts is not None:
            shorts.append(float(short))

    view = dict(want)
    view[net] = float(length)
    lanes = lane_state(found, view)                       # B-418: the legs of lanes, this net as long as it then is
    for group in found:
        if net not in group["nets"]:
            continue
        if group.get("kind") in SKEW:
            leg = lanes.get(group["id"])
            if leg is not None:                           # B-418: a leg of a lane - by the sum over its row (module text)
                if not leg["in_order"]:
                    lacks(leg["skew_mm"] - leg["leftover_mm"], f"to bring the lane of {group['id']} inside its budget")
                continue
            clock = _held_to(group)
            if clock is not None:                         # B-414: against the base (module text)
                tolerance = float(group["tolerance_mm"])
                if net == clock:                          # the base lacks what brings its longest net inside
                    top_net = max((other for other in group["nets"] if other != clock), key=lambda other: (want[other], other))
                    short = want[top_net] - tolerance - length
                    if short > 1e-9:
                        lacks(short, f"to bring {top_net} within {tolerance:g} mm of it, the base of {group['id']}")
                    continue
                stands = float(lengths[clock]) if lengths is not None else want[clock]
                top = max(length if other == net else want[other] for other in group["nets"] if other != clock)
                if lengths is not None and top - stands > tolerance + 1e-9:
                    continue                              # the base first: it does not stand inside yet
                short = stands - tolerance - length
                if short > 1e-9:
                    lacks(short, f"to come within {tolerance:g} mm of {clock}, the base of {group['id']}")
                continue
            longest = max(length if other == net else want[other] for other in group["nets"])
            base = _base(group)
            if (lengths is not None and base is not None and base != net
                    and longest - float(lengths[base]) > float(group["tolerance_mm"]) + 1e-9):
                continue
            short = longest - length - float(group["tolerance_mm"])
            if short > 1e-9:
                lacks(short, f"to come within {float(group['tolerance_mm']):g} mm of the longest net of {group['id']}")
        else:
            least = (group.get("window_mm") or {}).get("min")
            if least is not None and length < float(least) - 1e-9:
                lacks(float(least) - length, f"to reach the {float(least):g} mm of {group['id']}")
    return said


def _ceiling(net: str, want: Dict[str, float], found: Sequence[dict], lengths: Dict[str, float],
             loose: Iterable[str] = ()) -> float:
    """B-418 - how long a net may become and still stand inside every group that is tuned with it: one line of a PAIR
    (two nets) not more than the tolerance above the other line - less two shape.EQUAL_MM: the pair then stands inside
    the other way round -, a net of a larger skew group not above its longest net as planned (a net that passes it
    would be the measure of all the others), no net above what its base allows (`_bounds`) nor above the `max` of
    its window. infinite where nothing bounds it. `_lengthen` lays the LOWEST bump of a stretch where less is asked
    than that bump adds and the net then still stands under this ceiling (module text); `lay` holds the net against
    its groups afterwards as it holds every net, and puts it back where it does not stand inside."""
    top = float("inf")
    for group in found:
        if net not in group["nets"]:
            continue
        if group.get("kind") in SKEW:
            if _held_to(group) is None:                   # (a group held against its base: `_bounds` below)
                others = [float(want[other]) for other in group["nets"] if other != net]
                if len(group["nets"]) == 2 and others:
                    top = min(top, others[0] + float(group["tolerance_mm"]) - 2.0 * shape.EQUAL_MM)
                else:
                    top = min(top, max(float(want[other]) for other in group["nets"]))
        else:
            most = (group.get("window_mm") or {}).get("max")
            if most is not None:
                top = min(top, float(most) - 2.0 * shape.EQUAL_MM)
    bound = _bounds(lengths, [group for group in found if group.get("kind") in SKEW], (), loose).get(net)
    return min(top, bound[0]) if bound is not None else top


def _slack(net: str, found: Sequence[dict], smallest: Optional[float] = None) -> float:
    """What may be left to add to a net when its lengthening stops: a quarter of its tightest tolerance (it aims at
    the middle of the window: a quarter more or less stays well inside), a quarter of its tightest window. `smallest`:
    the least length a meander adds - the BASE of a group that is held against it is aimed JUST inside (`plan`), so
    its lengthening stops no farther off than that."""
    slack = []
    for group in found:
        if net not in group["nets"]:
            continue
        if group.get("kind") in SKEW:
            part = float(group["tolerance_mm"]) / 4.0
            if smallest is not None and _held_to(group) == net:
                part = min(part, max(float(smallest), shape.EQUAL_MM))
            slack.append(part)
        else:
            window = group.get("window_mm") or {}
            if window.get("min") is not None and window.get("max") is not None:
                slack.append((float(window["max"]) - float(window["min"])) / 4.0)
            else:
                slack.append(shape.EQUAL_MM)
    return max(min(slack), 1e-6) if slack else 1e-6


def _own_length_rules(design) -> List[str]:
    """The names of the PROJECT'S OWN custom rules that bound a length or a skew (`length`, `skew` with a `max`) - not
    this package's own block of an earlier run (pcbx.tune.groups: every rule name begins 'pcbx '). KiCad's DRC judges a
    result under the rules of the run's input: a net this module lengthens could pass such a rule, or widen the skew of
    a group of the designer's that it does not know."""
    names: List[str] = []
    for rule in getattr(design, "custom", None) or ():
        name = str(getattr(rule, "name", "") or "")
        if name.startswith("pcbx "):
            continue
        if any(constraint.get("type") in ("length", "skew") and isinstance(constraint.get("max"), (int, float))
               for constraint in getattr(rule, "constraints", None) or ()):
            names.append(name or "a custom rule")
    return names


def _pair_rules(design) -> dict:
    """What the PROJECT'S OWN rules bound of a differential pair: {"gap_max": the smallest `max` of a `diff_pair_gap`
    constraint | None, "uncoupled_max": the smallest `max` of a `diff_pair_uncoupled` constraint | None, "gap_rule",
    "uncoupled_rule": the names}. Whatever nets their conditions name: a condition with KiCad's `inDiffPair` is not
    evaluated here, so such a rule counts for every pair of the board. KiCad's DRC counts what passes them
    (`diff_pair_gap_out_of_range`, `diff_pair_uncoupled_length_too_long`) - and a bump on ONE line of a pair widens
    the gap there and is uncoupled length."""
    found = {"gap_max": None, "uncoupled_max": None, "gap_rule": None, "uncoupled_rule": None}
    for rule in getattr(design, "custom", None) or ():
        for constraint in getattr(rule, "constraints", None) or ():
            most = constraint.get("max")
            word = {"diff_pair_gap": "gap", "diff_pair_uncoupled": "uncoupled"}.get(constraint.get("type"))
            if word is None or not isinstance(most, (int, float)):
                continue
            if found[word + "_max"] is None or float(most) < found[word + "_max"]:
                found[word + "_max"], found[word + "_rule"] = float(most), str(getattr(rule, "name", "") or "a custom rule")
    return found


def _lengthen(board, exact, net: str, want: float, context, pair: Optional[dict] = None, slack: float = 1e-6,
              bendable: Optional[Set[str]] = None, never: Optional[Set[str]] = None, pads: Optional[Sequence[object]] = None,
              cache: Optional[dict] = None, judge: Optional[Callable] = None, closed: Optional[Callable] = None,
              over: float = 0.0, must: float = 0.0) -> dict:
    """Add `want` mm to a net by meanders on its straight stretches, the longest first; it stops as soon as no more
    than `slack` is left to add. `pair`: {"gap", "partner", "reach", "gap_max", "gap_rule"} for one line of a pair
    (module text; `gap_max`: the project's own bound of the pair's gap | None);
    `bendable`: the uuids of the tracks that may be replaced (None: every unlocked one); `never`: uuids that are
    never stretches (the pieces this call of `tune` laid before); `judge`, `closed`: the router's own word (module
    text).
    -> {"added", "bumps", "left", "laid": the new tracks, "replaced": [(the track taken out, its pieces)],
        "stretches": how many it had, "said": why a stretch gave less than it was asked for, "request": the room
        the first such stretch asks for | None, "room_tests", "refused"}"""
    slack = max(float(slack), 1e-6)
    cache = {} if cache is None else cache
    tracks = [track for track in board.tracks
              if track.net == net and getattr(track, "kind", "") != "arc" and track.uuid not in (never or ())
              and (track.uuid in bendable if bendable is not None else not getattr(track, "locked", False))]
    runs = sorted((_Run(track) for track in tracks), key=lambda run: (-run.length, run.track.layer, run.start))
    runs = [run for run in runs if run.length > 0.0]
    done = {"added": 0.0, "bumps": 0, "left": float(want), "laid": [], "replaced": [], "stretches": len(runs), "said": [],
            "request": None, "room_tests": 0, "refused": 0}
    left = float(want)
    for run in runs:
        if left <= slack:
            break
        track = run.track
        width = float(track.width)
        where = f"{track.layer} ({track.start[0]:g}, {track.start[1]:g}) - ({track.end[0]:g}, {track.end[1]:g})"
        style, side, gap = "bumps", None, None
        if pair is not None:                              # one line of a pair
            beside = [(_centre_line(other), float(other.width)) for other in board.tracks
                      if other.net == pair["partner"] and other.layer == track.layer]
            side = _away(run, beside, float(pair["reach"])) if beside else None
            if side == 0:
                done["said"].append(f"{where}: the other line of the pair ({pair['partner']}) runs on both sides of it")
                continue
            if side is not None and pair.get("gap_max") is not None:
                # the project's own rule bounds the gap of a pair: a bump beside the other line widens it there, and
                # KiCad's DRC would count it (diff_pair_gap_out_of_range) - this stretch stays as it is
                done["said"].append(f"{where}: it runs beside the other line of the pair, and the project's own rule "
                                    f"'{pair.get('gap_rule')}' bounds the pair's gap at {float(pair['gap_max']):g} mm - no bump "
                                    f"is laid there")
                continue
            if side is not None:                          # the other line runs beside it: low bumps, away from it;
                style, gap = "pair", float(pair["gap"])    # where it does not, the stretch is a single line's
        key = (track.layer, round(width, 4), None if gap is None else round(gap, 6))
        if key not in cache:
            cache[key] = shape.values_for(context, track.layer, width, pair=None if gap is None else {"gap_mm": gap})
        numbers = cache[key]
        if run.length < float(numbers["leg_gap_mm"]):     # shorter than the run between the two legs of ONE bump: no
            continue                                      # bump stands on it, and its room need not be made
        if pair is not None and style == "bumps" and beside:
            # not coupled here - but where the other line runs within the reach of this stretch's bumps on ONE of its
            # sides, they stand on the other: a bump never walks towards the line's own partner
            far = _away(run, beside, float(numbers["amplitude_max_mm"]) + float(pair["reach"]))
            side = far if far in (1, -1) else None
        # the stretch's own line as a hair of a polygon: what is united with a room stays polygons (an overlay of
        # shapes of mixed kinds is not every GEOS's)
        line = LineString([run.at(0.0, 0.0), run.at(run.length, 0.0)]).buffer(shape.TOUCH_MM, cap_style=2)
        free = room_module.beside(exact, board, track, float(numbers["amplitude_max_mm"]), float(numbers["leg_gap_mm"]), pads)
        if closed is not None and float(numbers["amplitude_max_mm"]) > 0.0:
            more = closed(net, track, room_module.window(track.start, track.end, float(numbers["amplitude_max_mm"])))
            if more is not None and not more.is_empty:    # (the stretch itself lies where it lies)
                free = unary_union([free.difference(more), line])
        stretch = {"start": [float(track.start[0]), float(track.start[1])], "end": [float(track.end[0]), float(track.end[1])],
                   "width_mm": width}
        accepted, last, refusal = None, None, None
        asked = left
        for _again in range(ASK_AGAIN + 1):
            last = shape.meander(stretch, free, asked, numbers, side=side, style=style)
            done["room_tests"] += int(last.get("room_tests") or 0)
            lowest = last.get("lowest_mm")
            if (lowest is not None and asked == left and done["added"] < float(must) - 1e-9
                    and float(lowest) <= left + float(over) + 1e-9):
                # B-418: less is asked than the lowest bump adds, the net STILL LACKS length to stand inside (`must`:
                # what it lacked when its turn came - a net that stands inside after an earlier stretch gets no bump
                # for the middle of its window alone), and with that bump it still stands inside (`over`: how much
                # more than asked it may get) - exactly that bump is asked for
                asked = float(lowest)
                continue
            if not last["added_mm"] > 0.0:
                break
            fresh = [(tuple(a), tuple(b)) for a, b in zip(last["points"], last["points"][1:])
                     if run.off(a) > 2.0 * shape.TOUCH_MM or run.off(b) > 2.0 * shape.TOUCH_MM]
            candidates = [{"kind": "track", "net": net, "layer": track.layer, "start": a, "end": b, "width": width}
                          for a, b in fresh]
            problems = (exact.check(candidates, ignore=[track.uuid], limit=1) if judge is None
                        else judge(net, candidates, [track.uuid]))
            if not problems:
                accepted = last
                break
            done["refused"] += 1
            refusal = problems[0]
            if refusal.get("at") is None:
                break
            # the place the exact check names goes off the room - as far round it as the copper there still lacks
            radius = max(float(refusal.get("close") or 0.0),
                         float(refusal.get("limit") or 0.0) - float(refusal.get("value") or 0.0) + width / 2.0)
            free = unary_union([room_module.less(free, refusal["at"], radius), line])
        if accepted is None:
            if refusal is not None:
                done["said"].append(f"{where}: the check of new copper refuses the meander the room held ({refusal.get('type')} "
                                    f"against {refusal.get('other')}, {done['refused']} time(s))")
            elif last is not None and last.get("why"):
                done["said"].append(f"{where}: {last['why']}")
            if done["request"] is None and refusal is None and last is not None and last.get("room_request"):
                done["request"] = {"layer": track.layer,
                                   "rect": [round(float(value), 3) for value in last["room_request"]["rect"]],
                                   "needed_mm": round(float(last["room_request"]["needed_mm"]), 4)}
            continue
        if not accepted["ok"]:                            # the most that fits: the rest goes to the next stretch
            if accepted.get("why"):
                done["said"].append(f"{where}: {accepted['why']}")
            if done["request"] is None and accepted.get("room_request"):
                done["request"] = {"layer": track.layer,
                                   "rect": [round(float(value), 3) for value in accepted["room_request"]["rect"]],
                                   "needed_mm": round(float(accepted["room_request"]["needed_mm"]), 4)}
        points = [(float(x), float(y)) for x, y in accepted["points"]]
        locked = bool(getattr(track, "locked", False))
        exact.remove(track)                               # INTERFACES B.7 R1: the index in step, in this order
        board.remove(track)
        pieces = []
        for a, b in zip(points, points[1:]):
            item = board.add_track(net, track.layer, a, b, width, locked=locked)
            exact.add(item)
            pieces.append(item)
        done["laid"] += pieces
        done["replaced"].append((track, pieces))
        done["bumps"] += int(accepted["bumps"])
        done["added"] += float(accepted["added_mm"])
        left -= float(accepted["added_mm"])
    done["left"] = left
    return done


def tune(board, found: Sequence[dict], rules: Optional[dict], design, apply: bool = True, keep_partial: bool = False,
         context=None, exact=None, may_bend: Optional[Iterable[str]] = None, time_left: Optional[Callable[[], float]] = None,
         skip: Optional[Dict[str, str]] = None, changes: Optional[list] = None, judge: Optional[Callable] = None,
         closed: Optional[Callable] = None, use_height: bool = True) -> dict:
    """Bring the groups of pcbx.tune.groups inside their tolerances and windows by meanders (module text).
    `design`: the pcbx.designrules.Rules of the board; `exact`: a pcbx.route.exact.Exact that already stands on this
    board (it is kept in step); `may_bend`: the uuids of the tracks that may be replaced, locked or not (None: every
    unlocked straight track); `time_left`: a call that says how many seconds are left - a net whose turn comes after
    they ended is said, not tried; `skip`: {net: why} - a group with such a net is not tuned; `changes`: a list that
    gets (the track taken out, [its pieces]) for every stretch that stays bent (the caller's own indexes follow by it);
    `judge(net, candidates, ignore) -> problems` in the place of `exact.check(candidates, ignore, limit=1)`;
    `closed(net, track, zone) -> a geometry | None`: what else goes off the room of that track (module text);
    `use_height`: the project's `use_height_for_length_calcs` (pcbx.tune.length.height_counts(project); KiCad's
    default: on) - every length is counted as KiCad's DRC of that project will count it.
    Raises SwitchOff while V2-LENGTH-TUNE is off."""
    if not improve.on(SWITCH):
        raise SwitchOff(f"pcbx.tune lays meanders behind the switch {SWITCH}: it is off (PCBX_TRY={SWITCH} turns it on for a run)")
    from ..route.exact import Exact
    started = time.perf_counter()
    rules = rules or {"nets": {}}
    if context is None:
        context = params.Context(board=board, rules=rules)
    mark = board.mark()
    own_exact = exact is None
    if own_exact:
        exact = Exact(board, design)
    tuned = [group for group in found if _is_tuned(group)]
    nets = sorted({net for group in tuned for net in group["nets"]})
    before = lengths_of(board, nets, use_height) if nets else {}
    now = {net: float(before[net]["total_mm"]) for net in nets}
    was = dict(now)
    out = {"groups": [], "tracks_before": len(board.tracks), "tracks_after": 0, "seconds": 0.0, "nets_lengthened": 0,
           "nets_missing": 0, "room_tests": 0, "refused": 0, "out_of_time": False}
    # which groups are tuned at all, and which nets can be lengthened
    not_tuned: Dict[str, str] = {}
    named = dict(skip or {})
    for group in tuned:
        for net in group["nets"]:
            if net in named:
                not_tuned.setdefault(group["id"], f"{net}: {named[net]}")
            elif now[net] < 0.0:                          # B-403 (3): the file's pad-to-die lengths wrap - for KiCad too
                not_tuned.setdefault(group["id"], f"{net}: its length is {now[net]:g} mm - below zero, as KiCad counts it too "
                                                  f"(the pad-to-die lengths of the board file): no length can be matched against it")
    # the project's OWN length and skew rules: pcbx does not read them as groups yet, and KiCad's DRC judges the result
    # under them - nothing is tuned on such a board, and every group says so
    own_rules = _own_length_rules(design)
    if own_rules:
        for group in tuned:
            not_tuned.setdefault(group["id"], (
                f"the project has length rules of its own ({', '.join(repr(name) for name in own_rules[:4])}"
                f"{' ...' if len(own_rules) > 4 else ''}): pcbx does not read them as groups yet, and a net it lengthens "
                f"could pass one of them - KiCad's DRC of the result would count it"))
    # the project's own rules of a differential pair (module text): where one bounds the UNCOUPLED length, no line of a
    # pair gets a meander at all - every bump on one line is uncoupled length, and KiCad's DRC of the result counts it
    bounds = _pair_rules(design)
    lines_of_pairs: Dict[str, str] = {}
    if bounds["uncoupled_max"] is not None:
        why = (f"the project's own rule '{bounds['uncoupled_rule']}' bounds the uncoupled length of a differential pair at "
               f"{bounds['uncoupled_max']:g} mm: a meander on one line adds to it, and KiCad's DRC would count it")
        for group in tuned:
            if group["kind"] == "pair_skew":
                not_tuned.setdefault(group["id"], why + " - the pair is left as it is")
                for net in group["nets"]:
                    lines_of_pairs[net] = why
    active = [group for group in tuned if group["id"] not in not_tuned]
    stuck: Dict[str, str] = dict(lines_of_pairs)          # net -> why it is not lengthened (any more)
    for net in nets:
        if not before[net]["tracks_mm"]:
            stuck[net] = "the net has no track yet: nothing to lengthen"
    pair_gaps: Dict[str, float] = {}
    for entry in rules.get("pairs") or []:
        if entry.get("gap_mm"):
            pair_gaps[entry["p"]] = pair_gaps[entry["n"]] = float(entry["gap_mm"])
    pairs: Dict[str, dict] = {}
    if any(group["kind"] == "pair_skew" and len(group["nets"]) == 2 for group in active):
        coupled = float(params.resolve("tune.pair_bump_gaps", context).value)
        for group in active:
            if group["kind"] == "pair_skew" and len(group["nets"]) == 2:
                for net, partner in (tuple(group["nets"]), tuple(reversed(group["nets"]))):
                    own_rules = design.for_net(net, None)
                    gap = float(pair_gaps.get(net) or own_rules.diff_pair_gap or own_rules.clearance)
                    pairs[net] = {"gap": gap, "partner": partner, "reach": coupled * gap,
                                  "gap_max": bounds["gap_max"], "gap_rule": bounds["gap_rule"]}
    pads = board.net_pads()
    bendable = None if may_bend is None else set(may_bend)
    bent: Set[str] = set()                                # the pieces this call laid: never bent again
    records: Dict[str, dict] = {net: {"bumps": 0, "tried": 0, "said": [], "request": None} for net in nets}
    kept: List[tuple] = []
    cache: dict = {}
    # a group with a base (module text): `loose` - the nets whose length is no measure; `held` - the groups that keep
    # what they had after their transaction, each with the net that did not get there; `asked` - those that had theirs
    loose = set(named) | {net for net in nets if now[net] < 0.0}
    held: Dict[str, dict] = {}
    asked: Set[str] = set()

    # B-414: the least length a meander adds - a bump without legs of the smallest amplitude. A base that is lengthened
    # for a net above it is aimed that much inside (`plan`), and its lengthening may leave no more (`_slack`)
    least_bump = (float(params.resolve("tune.amplitude_min", context).value) * shape.LEGLESS
                  if any(_held_to(group) is not None for group in active) or lane_state(active, now) else 0.0)

    def planned(free: Iterable[str] = ()) -> Dict[str, float]:
        return plan(now, tuned, stuck, held=set(not_tuned) | set(held), free=free, loose=loose, smallest=least_bump)

    def planning() -> List[dict]:
        return [group for group in active if group["id"] not in held]

    def waiting(want: Dict[str, float]) -> List[dict]:
        """The groups whose base would have to rise above its own bound: each is one transaction."""
        found_here = []
        for group in planning():
            base = _base(group)
            if base is None or group["id"] in asked or base in stuck:
                continue
            if planned(free=(group["id"],))[base] > want[base] + 1e-9:
                found_here.append(group)
        return found_here

    def lay(net: str, want: Dict[str, float]) -> bool:
        """One net's turn: it is lengthened towards `want[net]`. True where it then stands inside every group that asks
        it; else it is put back as it was (`keep_partial`: it keeps what it got), says why and is not asked again."""
        record = records[net]
        record["tried"] += 1
        groups = planning()
        inner = board.mark()
        slack = _slack(net, groups, least_bump)
        lanes_now = lane_state(groups, {name: length for name, length in now.items() if name not in loose})
        for group in groups:                              # B-418: a leg of a lane is aimed JUST inside its row - so less
            leg = lanes_now.get(group["id"]) if net in group["nets"] else None       # may be left to add when it stops
            needed = leg["skew_mm"] - leg["leftover_mm"] if leg is not None else 0.0
            if needed > 0.0:
                slack = min(slack, max(((want[net] - now[net]) - needed) / 2.0, shape.EQUAL_MM))
        shorts: List[float] = []
        _outside(net, now[net], want, groups, now, shorts)        # B-418: what it lacks, as it stands, to stand inside
        top = _ceiling(net, want, groups, now, loose)
        over = max(0.0, top - want[net] - shape.EQUAL_MM) if math.isfinite(top) else 0.0      # (the shape meets a length within EQUAL_MM)
        done = _lengthen(board, exact, net, want[net] - now[net], context, pair=pairs.get(net), slack=slack,
                         bendable=bendable, never=bent, pads=pads.get(net, []), cache=cache, judge=judge, closed=closed,
                         over=over, must=max(shorts, default=0.0))
        out["room_tests"] += done["room_tests"]
        out["refused"] += done["refused"]
        after = float(lengths_of(board, [net], use_height)[net]["total_mm"]) if done["laid"] else now[net]
        lacks = _outside(net, after, want, groups, now)
        if not lacks:                                     # it stands inside every group it is in
            now[net] = after
            record["bumps"] += done["bumps"]
            bent.update(item.uuid for item in done["laid"])
            kept.extend(done["replaced"])
            return True
        if not done["stretches"]:
            why = "it has no straight track that may be bent (a locked track and an arc are the designer's)"
        elif done["left"] <= slack + 1e-9:
            # it got all the plan gave it (or the plan gave it nothing worth a bump), and the plan could give no
            # more: no net is planned above a window's end
            why = f"it would stand at the {after:.4f} mm planned for it and still be outside - a window of its own allows no more"
        else:
            why = "no room for the meanders it needs on its straight stretches"
        record["said"], record["request"] = list(done["said"][:3]), done["request"]
        if done["laid"] and not keep_partial:             # it did not get there: put back as it was
            for item in done["laid"]:
                exact.remove(item)
            board.undo(inner)
            for old, _pieces in done["replaced"]:           # the undo put the SAME track objects back on the board:
                exact.add(old)                              # the index follows item by item (no whole build a net)
        elif done["laid"]:
            now[net] = after
            record["bumps"] += done["bumps"]
            bent.update(item.uuid for item in done["laid"])
            kept.extend(done["replaced"])
        stuck[net] = why
        return False

    def again(net: str, want: Dict[str, float]) -> str:
        return (f"lengthened {TRIES} times already: a net of another of its groups came out longer after it "
                f"({want[net] - now[net]:.4f} mm more would be needed)")

    def all_or_nothing(group: dict) -> None:
        """A group whose base has to rise above its bound, as ONE transaction (module text): its nets are laid with
        its own bounds lifted; where a net of it then breaks the group's rule, all it got is taken out again and the
        group is held."""
        base = _base(group)
        start, stuck_start, bent_start, kept_start = dict(now), dict(stuck), set(bent), len(kept)
        counts = {net: (records[net]["bumps"], records[net]["tried"]) for net in group["nets"]}
        here = board.mark()
        while True:
            want = planned(free=(group["id"],))
            ahead = sorted((net for net in group["nets"] if net not in stuck and want[net] - now[net] > 1e-9),
                           key=lambda net: (-want[net], net != base, net))
            if not ahead:
                break
            if time_left is not None and time_left() <= 0.0:
                out["out_of_time"] = True
                for net in ahead:
                    stuck[net] = "not tried: the time for copper ended before its turn"
                break
            net = ahead[0]                                # the longest planned length first, the base before its equals
            if records[net]["tried"] >= TRIES:
                stuck[net] = again(net, want)
                continue
            if not lay(net, want) and net == base:
                break                                     # the base does not get there: nothing follows it
        broken = _left(group, start, now, loose)
        if not broken:
            return                                        # every net of it stands by the rule: what it got stays
        culprit = base if base in stuck and base not in stuck_start else broken[0]["net"]
        why = stuck.get(culprit) or "it was not lengthened"
        for _old, pieces in kept[kept_start:]:            # ALL the group got is taken out again
            for piece in pieces:
                exact.remove(piece)
        board.undo(here)
        for old, _pieces in kept[kept_start:]:
            exact.add(old)
        del kept[kept_start:]
        bent.clear()
        bent.update(bent_start)
        now.clear()
        now.update(start)
        stuck.clear()
        stuck.update(stuck_start)
        for net, (bumps, tried) in counts.items():
            records[net]["bumps"], records[net]["tried"] = bumps, tried
        held[group["id"]] = {"net": culprit, "why": why, "broken": broken[0]}

    try:
        while active:
            want = planned()
            timed_out = time_left is not None and time_left() <= 0.0
            turns = waiting(want)
            if turns and not timed_out:
                asked.add(turns[0]["id"])
                all_or_nothing(turns[0])
                continue
            ahead = sorted((net for net in nets if net not in stuck and want[net] - now[net] > 1e-9),
                           key=lambda net: (-want[net], net))
            if timed_out and (ahead or turns):
                out["out_of_time"] = True
                for net in ahead + [_base(group) for group in turns]:
                    stuck.setdefault(net, "not tried: the time for copper ended before its turn")
                break
            if not ahead:
                break
            net = ahead[0]                                # the longest planned length first (module text)
            if records[net]["tried"] >= TRIES:
                stuck[net] = again(net, want)
                continue
            lay(net, want)
        # the rule of a group with a base, held against the whole call: every lay above keeps it by its bound, every
        # transaction by its own check - where it is broken all the same, this module is at fault and nothing stays
        for group in tuned:
            broken = _left(group, was, now, loose)
            if broken:
                raise RuntimeError(f"pcbx.tune.meander: {broken[0]['net']} of {group['id']} ends {broken[0]['after_mm']:g} mm from "
                                   f"its base {broken[0]['base']} ({broken[0]['before_mm']:g} mm before, tolerance "
                                   f"{broken[0]['tolerance_mm']:g} mm) - a net was lengthened away from its base")
        # ---------------------------------------------------------------------------------------- what stands now
        by_base = _bounds(now, tuned, (), loose)          # what a base allows, as the nets stand at the end
        # B-418: the legs of lanes as they stand at the end - each by the sum over its row (module text)
        lanes_end = lane_state([group for group in tuned if group["id"] not in not_tuned],
                               {name: length for name, length in now.items() if name not in loose})
        for group in tuned:
            skew = group["kind"] in SKEW
            tolerance = float(group["tolerance_mm"]) if skew else None
            window = None if skew else dict(group.get("window_mm") or {})
            clock = _held_to(group)                       # B-414: every net of such a group is measured against its base
            target_net = max(group["nets"], key=lambda net: (now[net], net)) if skew else None
            far_net = target_net                          # the net a base has to stand within the tolerance of
            if clock is not None:
                far_net = max((net for net in group["nets"] if net != clock), key=lambda net: (now[net], net))
                target_net = clock
            target = now[target_net] if skew else None
            # a group with a base that keeps what it had (module text): after its transaction, or because its base
            # does not stand inside - `culprit` is the net that did not get there, the others say so
            base, kept_why, culprit = _base(group), None, None
            if group["id"] in held:
                culprit = held[group["id"]]["net"]
                kept_why = f"{culprit} did not get there: {held[group['id']]['why']}"
            elif base is not None and group["id"] not in not_tuned and now[far_net] - now[base] > tolerance + 1e-9:
                culprit = base
                kept_why = (f"its base {base} does not stand within {tolerance:g} mm of {far_net}: "
                            f"{stuck.get(base) or 'it was not lengthened'}")
            leg = lanes_end.get(group["id"])              # B-418: a leg of a lane whose rows are whole and measured
            lane_words = ""
            if leg is not None:
                fullest = max(leg["rows"], key=lambda one: (one["taken"], len(one["legs"])))
                lane_words = (f"the sum over its lane's {len(fullest['legs'])} legs is {fullest['taken'] * leg['whole_mm']:.4f} of "
                              f"{leg['whole_mm']:g} mm ("
                              + ", ".join(f"{'this leg' if one == group['id'] else one} {lanes_end[one]['skew_mm']:.4f} mm"
                                          for one in fullest["legs"]) + ")")
            rows = []
            for net in group["nets"]:
                record = records[net]
                gained = now[net] - was[net]
                row = {"net": net, "before_mm": was[net], "after_mm": now[net],
                       "skew_mm": round(now[net] - target, 4) if skew else None, "bumps": record["bumps"],
                       "added_mm": round(gained, 4), "state": "within", "missing_mm": 0.0, "over_mm": 0.0, "reason": "",
                       "room_request": None}
                rows.append(row)
                if clock is not None and net == clock:    # B-414 - the base: what it lacks to bring its longest net inside
                    short = now[far_net] - tolerance - now[net]
                    inside, needed = short <= 1e-9, now[far_net] - tolerance
                    lacking, goal = round(short, 4), f"to bring {far_net} within {tolerance:g} mm of it"
                elif clock is not None:                   # ... a net of its group: against the base, either way
                    above = now[net] - now[clock] - tolerance
                    if above > 1e-9:                      # a meander only adds length: said, with why the base is not longer
                        why = (f"the group is not tuned - {not_tuned[group['id']]}" if group["id"] in not_tuned
                               else f"the group keeps what it had - {kept_why}" if kept_why is not None
                               else f"{clock} was not lengthened")
                        row.update(state="over", over_mm=round(above, 4),
                                   reason=f"{above:.4f} mm more than the {tolerance:g} mm it may be longer than its base {clock}: a "
                                          f"meander only adds length, so {clock} would have to be {above:.4f} mm longer - {why}")
                        continue
                    short = now[clock] - now[net]
                    inside, needed = short <= tolerance + 1e-9, now[clock] - tolerance
                    lacking, goal = round(short - tolerance, 4), f"to come within {tolerance:g} mm of {clock}"
                elif skew:
                    short = target - now[net]
                    inside, needed = short <= tolerance + 1e-9, target - tolerance
                    lacking, goal = round(short - tolerance, 4), f"to come within {tolerance:g} mm of {target_net}"
                    if leg is not None and short > tolerance + 1e-9:
                        # B-418: above its share - in order where the sum over its lane's legs is inside; else it lacks
                        # what brings the lane inside by itself
                        inside, needed = bool(leg["in_order"]), target - float(leg["leftover_mm"])
                        lacking, goal = round(short - float(leg["leftover_mm"]), 4), f"to bring its lane inside - {lane_words}"
                else:
                    least, most = window.get("min"), window.get("max")
                    if most is not None and now[net] > float(most) + 1e-9:
                        row.update(state="over", over_mm=round(now[net] - float(most), 4),
                                   reason=f"{now[net] - float(most):.4f} mm longer than the {float(most):g} mm its window allows: a "
                                          f"meander only adds length")
                        continue
                    short = float(least) - now[net] if least is not None else 0.0
                    inside, needed = short <= 1e-9, now[net] + short
                    lacking, goal = round(short, 4), f"to reach {float(least):g} mm" if least is not None else ""
                if inside and clock is not None and net == clock:
                    row.update(state="target", reason="the base of the group: the others are measured against it" + (
                        f"; {record['bumps']} bump(s) add {gained:.4f} mm to it, so that {far_net} stands within {tolerance:g} mm of it"
                        if gained > 1e-9 else ""))
                elif inside and skew and net == target_net:
                    row.update(state="target", reason="the longest net of the group: the others are measured against it")
                elif inside and gained > 1e-9:
                    row.update(state="matched", reason=f"{record['bumps']} bump(s) add {gained:.4f} mm" + (
                        f": {abs(short):.4f} mm {'below' if short >= 0.0 else 'above'} {clock}, its base" if clock is not None
                        else f": {short:.4f} mm from {target_net}" if skew else f": inside its window"))
                elif inside:
                    row["reason"] = (f"{abs(short):.4f} mm {'shorter' if short >= 0.0 else 'longer'} than {clock}, its base: inside "
                                     f"the tolerance of {tolerance:g} mm" if clock is not None
                                     else f"{short:.4f} mm shorter than {target_net}: inside the tolerance of {tolerance:g} mm" if skew
                                     else "inside its window")
                    if leg is not None and skew and clock is None and short > tolerance + 1e-9:
                        row["reason"] = (f"{short:.4f} mm shorter than {target_net}: above its share of {tolerance:g} mm, and "
                                         f"in order - {lane_words}")
                else:
                    own = True                            # are the net's own words - its stretches, its room - this row's?
                    if group["id"] in not_tuned:
                        why = f"the group is not tuned - {not_tuned[group['id']]}"
                    elif kept_why is not None and net != culprit:
                        why, own = f"the group keeps what it had - {kept_why}", False
                    elif group["id"] in held:
                        why = held[group["id"]]["why"]
                    elif net in stuck:
                        why = stuck[net]
                    elif net in by_base and by_base[net][0] < needed - 1e-9:
                        why, own = f"it is not lengthened that far: it would stand {by_base[net][1]}", False
                    else:
                        why = "no room for the meanders it needs on its straight stretches"
                    row.update(state="missing", missing_mm=lacking, room_request=record["request"] if own else None,
                               reason=f"{why} - {lacking:.4f} mm still missing {goal}" + (
                                   " (" + " | ".join(record["said"]) + ")" if own and record["said"] else ""))
            lengths_now = [now[net] for net in group["nets"]]
            entry = {"id": group["id"], "kind": group["kind"], "target_mm": target, "target_net": target_net,
                     "tolerance_mm": tolerance, "window_mm": window,
                     "spread_mm": round(max(lengths_now) - min(lengths_now), 4) if skew else None,
                     "not_tuned": not_tuned.get(group["id"]), "kept": kept_why, "nets": rows}
            if clock is not None:                         # B-414: said with the group - and what was laid on its base
                entry.update(compared="base", base_added_mm=round(now[clock] - was[clock], 4))
            if leg is not None:                           # B-418: said with a leg of a lane - what it is held to
                entry["lane_sum"] = {"in_order": bool(leg["in_order"]), "cap_mm": leg["cap_mm"], "whole_mm": leg["whole_mm"],
                                     "rows": [dict(row, taken=round(row["taken"], 6)) for row in leg["rows"]]}
            out["groups"].append(entry)
    except BaseException:
        board.undo(mark)
        if not own_exact:
            exact.rebuild()
        raise
    out["tracks_after"] = len(board.tracks)
    out["nets_lengthened"] = sum(1 for net in nets if now[net] - was[net] > 1e-9)
    out["nets_missing"] = len({row["net"] for group in out["groups"] for row in group["nets"] if row["state"] == "missing"})
    if not apply:
        board.undo(mark)
        if not own_exact:
            exact.rebuild()
    elif changes is not None:
        changes.extend(kept)
    out["seconds"] = round(time.perf_counter() - started, 3)
    return out
