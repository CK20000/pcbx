"""
pcbx.route.sized - what ONE judgement of a board costs, counted before one is asked (task B-315, D-065)

Why. The judge measures the necks of every zone fill of a net with a current (pcbx.checker.checks_current.
measured_necks; HR-PWR-01 b). In a piece of fill every pad that hangs on nothing else is a SIDE. A side whose own
current needs less than the net's whole current shares one thinned fill a width with the others; a side AT THE FULL
WIDTH is searched for its widest way - the whole piece thinned at the full width and then at halvings of it. A pad
without a pad current of its own in the judge inputs counts with the net's whole current. lumenpnp_mobo.route,
2026-12-08: GND has 29 A and 338 pads, 221 of them without a pad current, on board-wide pours of three layers - the
reading of the fill before the judge did not come back in 1 454 s, the row ran into the runner's limit and had NO
board. Nothing in the stage asks a clock inside a reading or a judgement, and what a judgement costs was learnt
only from the first one that came back.

What. size() counts that work on a board BEFORE it is done - ON THE FILL THE JUDGE WILL READ: the context it is given
must hold KiCad's fill of the board with the copper of the run (pcbx.route.run._settle counts on the fill it has just
made). The fill of the INPUT is another board wherever the run routes on the layers of a pour: its tracks cut the
pour to pieces and join its pads (automation.route, two layers: one piece of 22 804 vertices with 20 pads to search
on the input's fill, 1081 s by the count - and a judgement of 42 s on the board as the judge reads it):
  * what is counted comes from the judge's own functions (copper_graph, sides_of_piece, required_width,
    terminal_shape, fill_groups, steps_for): the sides at the full width of each piece, and the thinnings each of
    them asks - the search of a measurement (7 halvings), the comparison at the gate's ruler (steps_for);
  * ONE unit is measured: the seconds of thinning each piece once at each width that is asked (`polygon.buffer`),
    the finest first - a board whose judgement cannot fit is known after the cheap ones.
Two judges are counted: the one that searches every side by itself (checks_current.widest_way: v1.0.0), and the one
that searches the sides of a piece together and makes every thinning once (checks_current.widest_ways, K-022) -
whichever the tree has. For the second the search is walked here level by level as the judge will walk it (the same
halving, the same test), each width thinned once: the count is the judge's own, not a guess at how many sides share
a width. Nothing here judges anything: the numbers say how long the judge will take, never what it will say.

    size(context, room=None)   -> {"model", "pieces", "sides", "thinnings": {...}, "seconds": {...}, "at_least",
                                   "worst", "sizing_s", "thinned_here"}
    fits(sized, left, what)    -> is "judgement" | "reading" | "measurement" SURE to fit into `left` seconds
                                   (`most(sized, what)`: the count at most where it has two bounds; `less=`: without
                                   the shares of it the caller knows are not paid)?
    said(sized)                -> the count in one line, for the log

Per piece, with T(w) the measured seconds of one thinning at width w (mm):
    a search a side (v1.0.0)   measurement = T(full) + the walk of every searched side (8 thinnings; 1 where the
                               side is joined at the full width); judgement = 2 measurements (zone_necks, then
                               measured_necks with the places: + 1 thinning a narrow side) + 2 comparisons a narrow
                               side (neck_on on the result and on the input: 1 + steps_for thinnings);
                               reading (pcbx.route.power._narrower) = 1 measurement with the places + 1 comparison
                               + 1 thinning a narrow side
    the sides together (K-022) measurement = T(full) + every DISTINCT width of the 7 halvings once; judgement =
                               1 measurement + 2 comparisons (every distinct width of the ruler's halvings once);
                               the reading keeps its comparison and its thinning a side - until the router reads
                               the necks of a piece together (C-619, pcbx.route.power._ways_on_their_piece; `piece`
                               is then given `reading_steps`, the halvings of the ROUTER's ruler): reading = 1
                               measurement + 1 comparison of that many halvings, every distinct width once, + 1
                               thinning a distinct neck. The comparison's share stands beside it as
                               `reading_compare`: the router remembers the input's necks, and a caller who knows
                               them remembered asks `fits(..., less=("reading_compare",))`
THE SEARCH TOGETHER IS NOT WALKED WHERE A ROOM IS GIVEN (task B-319). Which widths the sides ask together depends on
where each neck lies, and to know that exactly the count had to walk the search with real thinnings - one
comparison's worth, nearly half of the judgement it sizes (lumenpnp_mobo.route with K-022, by day: 368 s for 130
thinnings of one piece before it could say 'at least 823 s'). And the walk's time is the judgement's: with J = M + 2 C
(a measurement and two comparisons) and a walk that costs C, a judgement that fits the room alone (M + 2 C) no longer
fits after the walk wherever M + 3 C is past it - so, where a cheaper count does not decide, a walk can only turn a
judgement that fits into one that does not. THE COUNT THEREFORE STAYS AT THE EIGHT THINNINGS: they say between which
two halvings each side's neck lies, and `together_bounds` counts the search from that - AT LEAST (one width a level in each
bracket, at the cheaper end) and AT MOST (min(sides, 2^(depth-1)) widths, at the dearer end). THE COUNT IS THE LEAST
(`at_least`), the most stands beside it (`bounds`, `most()`), and WHAT IS ASKED IS DECIDED ON BOTH (`fits`,
pcbx.route.run._a_judgement_fits): the least does not fit - certain, as before; even the most fits - the judgement
is asked; BETWEEN THE TWO THE COUNT CANNOT PROMISE THAT A JUDGEMENT COMES BACK IN TIME, AND IT IS NOT ASKED - a row
never ends without a board (D-065), and a judgement that is still running when the limit ends is exactly that.
MEASURED on lumenpnp_mobo.route with K-022's judge (2026-12-08, the faster clock of D-074, twice): counted 'at least
395 s, at most 5000 s' with 1033 s left and 'at least 314 s, at most 3943 s' with 1229 s left; asked on the least,
the judgement took 1220 s and 1562 s, came back past the limit and was refused - the rows ended after 2903 s and
3423 s. system76_launch.route: at least 16 s, at most 275 s with 481 s left - asked, back after 150 s, a board.
A walk would not have told more there: by BUILDER-C's measure the walked count of lumenpnp said 823 s (by day) where
the judgement takes about twice that - the count leaves out what is no thinning (below) - and it costs a third of the
judgement. Without a room (a probe, a test) the search is walked and the count is the judge's own, width for width.
Left out, and so the numbers are low rather than high: the sides below the full width (one thinning a width for all
of them), the rings round a side, the unions of the other sides' shapes, what a comparison does before its first
thinning (the input zone's fill built, its parts at the piece found - once a neck with v1.0.0's judge), HR-SI-08 (5)'s
own measurement of the regions' nets. A judgement the count calls too long IS too long; one it lets pass can still
take longer than counted.
"""
from __future__ import annotations

import time
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from shapely.ops import unary_union
from shapely.strtree import STRtree

HALVINGS = 7                    # checks_current.widest_way: the search halves seven times below the width it starts at
JOIN_REACH_MM = 0.05            # checks_current.joined / fill_groups: a side reaches a part within half the width + this
FIRST_AT_FULL_MM = 3.0          # MEASURED on lumenpnp_mobo's ground pour (42 492 vertices; 2026-12-08, day seconds): one
#                                 thinning takes 0.8 s at 0.4 mm, 0.9 s at 1.6 mm, 1.9 s at 3.1 mm, 3.2 s at 6.3 mm, 7.7 s
#                                 at 12.6 mm, 13.9 s at 25 mm, 48 s at 50 mm - up to this full width the judge's own first
#                                 thinning is asked first, above it last (after the cheap ones have said enough)


def walk(prefix: Sequence[float], joined_at: Optional[int], steps: int = HALVINGS) -> Tuple[float, int]:
    """(seconds, thinnings) of the judge's search for ONE side that is not joined at the full width: widest_way thins
    the piece at the full width w0, then halves `steps` times. `prefix`: the seconds of one thinning at w0, w0/2, ...
    w0/2^7; `joined_at`: the first k >= 1 at which the side is joined at w0/2^k (None: at none of them). Down to that
    width the search walks the prefix; the halvings left lie between that width and the one before it and are taken
    at the seconds of the FINER of the two (the count stays on the low side; below w0/2^7: at the finest)."""
    last = HALVINGS if joined_at is None else int(joined_at)
    near = float(prefix[last])
    return float(sum(prefix[:last + 1])) + max(0, int(steps) - last) * near, 1 + max(int(steps), last)


def together_bounds(joined_at: Sequence[Optional[int]], prefix: Sequence[float], levels: int) -> Tuple[Tuple[float, int], Tuple[float, int]]:
    """((seconds, thinnings) AT LEAST, (seconds, thinnings) AT MOST) of the halvings the judge asks below the full width
    w0 when it searches several sides of a piece TOGETHER (checks_current.widest_ways, K-022: every width once for all
    sides) - from the eight thinnings alone, without walking the search (task B-319).
    `joined_at`: for every side that walks, the first k >= 1 at which it is joined at w0/2^k (None: at none of the
    seven); `prefix`: the seconds of one thinning at w0, w0/2 ... w0/2^7; `levels`: the halvings of the search (seven
    for a measurement, the ruler's for a comparison).
    A side joined first at k asks the halvings 1 .. k - every side the same widths, so each is thinned ONCE while any
    side is still apart above it - and then its neck lies between w0/2^k and w0/2^(k-1): a bracket. At depth d below,
    the sides of one bracket ask at least ONE width and at most min(their number, 2^(d-1)) distinct ones (a halving
    search of n sides inside one interval), and a thinning there costs between the seconds at the bracket's two ends:
    the count at least takes one width at the cheaper end, the count at most the most widths at the dearer. A side
    joined at none of the seven goes on halving below w0/2^7: a bracket at the finest, for both counts (as `walk`).
    For ONE side both counts are `walk`'s (less the thinning at the full width)."""
    last = HALVINGS
    brackets: Dict[int, int] = {}
    for k in joined_at:
        key = last + 1 if k is None else int(k)
        brackets[key] = brackets.get(key, 0) + 1
    low_s = up_s = 0.0
    low_n = up_n = 0
    if not brackets:
        return (low_s, low_n), (up_s, up_n)
    deepest = min(max(brackets), last)
    for level in range(1, int(levels) + 1):
        if level <= deepest:                                # the halving w0/2^level itself: once for all sides
            low_s += float(prefix[level])
            up_s += float(prefix[level])
            low_n += 1
            up_n += 1
        for key, sides in brackets.items():
            below = min(key, last)
            depth = level - below
            if depth < 1:
                continue
            finer = float(prefix[below])
            wider = float(prefix[below - 1]) if key <= last else finer
            most = min(sides, 2 ** (depth - 1))
            low_s += min(finer, wider)
            up_s += most * max(finer, wider)
            low_n += 1
            up_n += most
    return (low_s, low_n), (up_s, up_n)


def joined_sides(parts: list, shapes: list, width: float) -> Set[int]:
    """The indices of `shapes` that a thinned fill (`parts`) still joins to another of them at `width`: one part lies
    within half the width + 0.05 mm of both - checks_current.joined, asked for every side against all the others at
    once (the union of the others grown is the others grown, each)."""
    if not parts or len(shapes) < 2:
        return set()
    reach = width / 2.0 + JOIN_REACH_MM
    tree = STRtree([shape.buffer(reach) for shape in shapes])
    together: Set[int] = set()
    for part in parts:
        members = [int(index) for index in tree.query(part, predicate="intersects")]
        if len(members) > 1:
            together.update(members)
    return together


def _searched_together(walkers: Sequence[int], below: float, steps: int, ask: Callable[[float], Set[int]],
                       tell: Callable[[int, float], None]) -> Dict[int, List[float]]:
    """The widths each of `walkers` (sides not joined at `below`) asks in the judge's halving search, level by level,
    every width asked once (checks_current.widest_ways, K-022). `ask(width)` -> the sides joined there; `tell(level,
    width)` after each (it may end the count). -> {side: [below, the widths of its halvings]}"""
    bounds = {index: (0.0, float(below)) for index in walkers}
    paths: Dict[int, List[float]] = {index: [float(below)] for index in walkers}
    for level in range(1, int(steps) + 1):
        asked: Dict[float, List[int]] = {}
        for index, (low, high) in bounds.items():
            asked.setdefault((low + high) / 2.0, []).append(index)
        for middle in sorted(asked):                         # the finest first: the cheap ones
            together = ask(middle)
            tell(level, middle)
            for index in asked[middle]:
                low, high = bounds[index]
                bounds[index] = (middle, high) if index in together else (low, middle)
                paths[index].append(middle)
    return paths


def piece(polygon, shapes: list, amps: Sequence[float], heavy: Sequence[int], full: float, steps: int, shared: bool,
          stop: Optional[Callable[[float], bool]] = None, reading_steps: Optional[int] = None) -> dict:
    """The count for ONE piece of fill. `shapes`: the shape of every side that carries current, in the judge's order;
    `amps`: their currents; `heavy`: the indices of the sides at the full width `full` (mm); `steps`: the halvings of
    a comparison at the gate's ruler; `shared`: the judge searches the sides of a piece together (K-022);
    `stop(seconds)`: asked with what a judgement will CERTAINLY spend on this piece as far as it is known - True ends
    the count there; `reading_steps` (C-619): the halvings of the ROUTER's comparison where its reading asks the necks
    of a piece together (None: it asks a neck by itself, at `steps`).
    -> {"complete", "searched": sides, "narrow": sides, "seconds": {"measurement", "judgement", "reading",
        "reading_compare": the share of the reading that is its comparison with the input's fill}, "thinnings": {...},
        "widths": [mm], "unit_s": [seconds of one thinning at each], "thinned": thinnings made}
    WITH A ROOM (`stop` given) AND THE SIDES SEARCHED TOGETHER the search is not walked (B-319): `seconds` / `thinnings`
    are then the count AT LEAST, "seconds_up" / "thinnings_up" the count AT MOST, and "bounded" is True (`together_bounds`).
    Without a room the search is walked width by width and the count is the judge's own."""
    from ..checker import checks_current
    widths = [float(full) / 2 ** k for k in range(HALVINGS + 1)]
    seconds: Dict[float, float] = {}
    together: Dict[float, Set[int]] = {}
    made = [0]
    asked_of = stop or (lambda _seconds: False)

    def ask(width: float) -> Set[int]:
        if width not in together:
            started = time.time()
            parts = checks_current.copper._polygons(polygon.buffer(-width / 2.0))
            seconds[width] = time.time() - started
            together[width] = joined_sides(parts, shapes, width)
            made[0] += 1
        return together[width]

    def partial(judgement: float, reading: float) -> dict:
        known = sorted(width for width in widths if width in seconds)        # (the halvings of the full width alone)
        return {"complete": False, "searched": len(heavy), "narrow": len(heavy),
                "seconds": {"measurement": judgement / (3.0 if shared else 4.0), "judgement": judgement, "reading": reading,
                            "reading_compare": 0.0},      # (not known where the count ended early: nothing is taken off)
                "thinnings": {"measurement": 0, "judgement": 0, "reading": 0, "reading_compare": 0},
                "widths": [round(width, 4) for width in known], "unit_s": [round(seconds[width], 3) for width in known],
                "more_widths": len(seconds) - len(known), "thinned": made[0]}

    def at_the_full_width() -> list:
        started = time.time()
        found = checks_current.fill_groups(polygon, shapes, float(full))
        seconds[widths[0]] = time.time() - started
        made[0] += 1
        return found

    def whole(searched_sides: int, at_once_sides: int) -> dict:
        """The count of a piece in which no side walks: the judge's one thinning at the full width a measurement, one
        more for each side that is searched and joined there at once (and for the search itself where the sides are
        searched together)."""
        unit = seconds[widths[0]]
        more = (1 if searched_sides else 0) if shared else at_once_sides
        known = sorted(seconds, reverse=True)
        return {"complete": True, "searched": searched_sides, "narrow": 0,
                "seconds": {"measurement": unit * (1 + more), "judgement": (1.0 if shared else 2.0) * unit * (1 + more),
                            "reading": unit * (1 + more), "reading_compare": 0.0},
                "thinnings": {"measurement": 1 + more, "judgement": (1 if shared else 2) * (1 + more), "reading": 1 + more,
                              "reading_compare": 0},
                "widths": [round(width, 4) for width in known], "unit_s": [round(seconds[width], 3) for width in known],
                "thinned": made[0]}

    def who(found: list) -> Optional[Tuple[list, list]]:
        """(the sides the judge searches, those of them that walk below the full width) - None where it searches none:
        every side joined at the width the net's current needs."""
        if len(found) < 2 and sum(len(cluster) for cluster in found) == len(shapes):
            return None
        main = max(found, key=lambda members: sum(float(amps[index]) for index in members)) if found else []
        together[widths[0]] = {index for cluster in found if len(cluster) > 1 for index in cluster}
        looked_at = [index for index in heavy if index not in main]
        return looked_at, [index for index in looked_at if index not in together[widths[0]]]

    # 1. a narrow full width is thinned FIRST, as the judge does: it costs what the finest thinning costs, and most
    #    pieces end there - every side joined at the width the net's current needs, nothing to search (video_4layer,
    #    2026-12-08: eight thinnings of a plane of 36 932 vertices to find that the judge makes one)
    clusters = at_the_full_width() if float(full) <= FIRST_AT_FULL_MM else None
    if clusters is not None:
        asked = who(clusters)
        if asked is None:
            return whole(0, 0)
        if not asked[1]:
            return whole(len(asked[0]), len(asked[0]))
    # 2. the widths every search walks first, the finest first: who is still joined to another side there
    certain: Set[float] = set()
    for k in range(HALVINGS, 0, -1):
        apart = len([index for index in heavy if index not in ask(widths[k])]) - 1
        if apart < 1:                                       # (one side that is apart may be the cluster nobody searches)
            continue
        here = widths[k:k + 2]                              # a side that is apart at this width walks it and the next
        certain.update(here)
        if shared:
            judgement = 3.0 * sum(seconds[width] for width in certain)
            reading = sum(seconds[width] for width in certain) + apart * sum(seconds[width] for width in here)
        else:
            judgement = 4.0 * apart * sum(seconds[width] for width in here)
            reading = judgement / 2.0
        if asked_of(judgement):
            return partial(judgement, reading)
    # 3. the full width where it is wide (the dearest thinning: last), its clusters, and the one that is not searched
    if clusters is None:
        clusters = at_the_full_width()
        asked = who(clusters)
        if asked is None:
            return whole(0, 0)
        if not asked[1]:
            return whole(len(asked[0]), len(asked[0]))
    searched, walkers = asked
    at_once = len(searched) - len(walkers)                  # joined at the full width: one thinning, no neck
    out = {"complete": True, "searched": len(searched), "narrow": len(walkers),
           "seconds": {"measurement": 0.0, "judgement": 0.0, "reading": 0.0, "reading_compare": 0.0},
           "thinnings": {"measurement": 0, "judgement": 0, "reading": 0, "reading_compare": 0},
           "widths": [round(width, 4) for width in widths], "unit_s": [round(seconds[width], 3) for width in widths],
           "thinned": made[0]}
    prefix = [seconds[width] for width in widths]

    def first_joined(index: int) -> Optional[int]:
        for k in range(1, HALVINGS + 1):
            if index in together[widths[k]]:
                return k
        return None

    alone7 = {index: walk(prefix, first_joined(index), HALVINGS) for index in walkers}
    alone_ruler = {index: walk(prefix, first_joined(index), steps) for index in walkers}
    near = {}
    for index in walkers:
        k = first_joined(index)
        near[index] = prefix[HALVINGS if k is None else k]      # (the finer of the two widths the neck lies between)
    places_s, places_n = sum(near.values()), len(walkers)   # one thinning a narrow side: where the neck is / _way_on
    compare_alone_s = sum(value[0] for value in alone_ruler.values())
    compare_alone_n = sum(value[1] for value in alone_ruler.values())
    if shared:
        searching_s = seconds[widths[0]] if searched else 0.0   # the search's own thinning at the full width
        searching_n = 1 if searched else 0
        if stop is not None:
            # A CALLER'S ROOM (B-319): THE SEARCH TOGETHER IS NOT WALKED. A walk level by level costs one comparison's worth
            # of real thinnings - nearly half of the judgement it sizes (lumenpnp_mobo.route with K-022's judge, by day:
            # 368 s for 130 thinnings of ONE piece, to learn 'at least 823 s') - and whatever it finds, its own time is
            # then missing for the judgement. The eight thinnings say between which two halvings each side's neck lies;
            # `together_bounds` counts the search from that, at least and at most, size() sums both and the stage asks
            # a judgement only where even the most fits (`fits`).
            joined = [first_joined(index) for index in walkers]
            (measure_low_s, measure_low_n), (measure_up_s, measure_up_n) = together_bounds(joined, prefix, HALVINGS)
            (compare_low_s, compare_low_n), (compare_up_s, compare_up_n) = together_bounds(joined, prefix, steps)
            necks: Dict[Optional[int], float] = {}
            for index in walkers:                              # the places: at least one distinct neck a bracket, at most
                necks[first_joined(index)] = near[index]       # one a side
            base_s, base_n = seconds[widths[0]] + searching_s, 1 + searching_n
            full_s, full_n = (seconds[widths[0]], 1) if walkers else (0.0, 0)
            if reading_steps is not None:
                # C-619 on the bounds: the router's reading asks its comparison for all the necks of a piece together
                # too, at its own ruler's halvings, and looks at today's piece once for every distinct neck - counted
                # from the eight thinnings like the judge's search (the share is `reading_compare`, least and most)
                (read_low_s, read_low_n), (read_up_s, read_up_n) = together_bounds(joined, prefix, int(reading_steps))
                share_low, share_up = (full_s + read_low_s, full_n + read_low_n), (full_s + read_up_s, full_n + read_up_n)
                look_low, look_up = (sum(necks.values()), len(necks)), (places_s, places_n)
            else:                                              # a neck by itself: the comparison and the look a side
                share_low = share_up = (compare_alone_s, compare_alone_n)
                look_low = look_up = (places_s, places_n)
            low_s = {"measurement": base_s + measure_low_s,
                     "judgement": base_s + measure_low_s + sum(necks.values()) + 2.0 * (full_s + compare_low_s),
                     "reading": base_s + measure_low_s + sum(necks.values()) + share_low[0] + look_low[0],
                     "reading_compare": share_low[0]}
            low_n = {"measurement": base_n + measure_low_n,
                     "judgement": base_n + measure_low_n + len(necks) + 2 * (full_n + compare_low_n),
                     "reading": base_n + measure_low_n + len(necks) + share_low[1] + look_low[1],
                     "reading_compare": share_low[1]}
            if asked_of(low_s["judgement"]):                   # even the least is past what fits: certain
                return dict(partial(low_s["judgement"], low_s["reading"]), searched=len(searched), narrow=len(walkers))
            up_s = {"measurement": base_s + measure_up_s,
                    "judgement": base_s + measure_up_s + places_s + 2.0 * (full_s + compare_up_s),
                    "reading": base_s + measure_up_s + places_s + share_up[0] + look_up[0],
                    "reading_compare": share_up[0]}
            up_n = {"measurement": base_n + measure_up_n,
                    "judgement": base_n + measure_up_n + places_n + 2 * (full_n + compare_up_n),
                    "reading": base_n + measure_up_n + places_n + share_up[1] + look_up[1],
                    "reading_compare": share_up[1]}
            out.update(searched=len(searched), narrow=len(walkers), thinned=made[0], more_widths=len(seconds) - len(widths),
                       bounded=True, seconds=low_s, thinnings=low_n, seconds_up=up_s, thinnings_up=up_n)
            return out
        paths = _searched_together(walkers, widths[0], steps, ask, lambda _level, _width: None) if walkers else {}
        seven = {width for path in paths.values() for width in path[1:HALVINGS + 1]}
        every = {width for path in paths.values() for width in path[1:]}
        ends = len({tuple(path[-2:]) for path in paths.values()})        # the places: one thinning a distinct neck
        measurement_s = seconds[widths[0]] + searching_s + sum(seconds[width] for width in seven)
        measurement_n = 1 + searching_n + len(seven)
        compare_s = (seconds[widths[0]] + sum(seconds[width] for width in every)) if walkers else 0.0
        compare_n = (1 + len(every)) if walkers else 0
        places_shared_s = places_s * ends / max(1, len(walkers))
        judgement_s = measurement_s + places_shared_s + 2.0 * compare_s
        judgement_n = measurement_n + ends + 2 * compare_n
        if reading_steps is not None:
            # C-619: the router's reading asks its comparison for all the necks of a piece together too - the walks'
            # first `reading_steps` halvings (its own ruler), every distinct width once - and looks at today's piece
            # once for every distinct neck (pcbx.route.power._narrower, _ways_on_their_piece)
            first = {width for path in paths.values() for width in path[1:int(reading_steps) + 1]}
            share_s = (seconds[widths[0]] + sum(seconds[width] for width in first)) if walkers else 0.0
            share_n = (1 + len(first)) if walkers else 0
            reading_s = measurement_s + places_shared_s + share_s + places_shared_s
            reading_n = measurement_n + ends + share_n + ends
        else:
            share_s, share_n = compare_alone_s, compare_alone_n
            reading_s = measurement_s + places_shared_s + compare_alone_s + places_s
            reading_n = measurement_n + ends + compare_alone_n + places_n
    else:
        measurement_s = seconds[widths[0]] + at_once * seconds[widths[0]] + sum(value[0] for value in alone7.values())
        measurement_n = 1 + at_once + sum(value[1] for value in alone7.values())
        judgement_s = 2.0 * measurement_s + places_s + 2.0 * compare_alone_s
        judgement_n = 2 * measurement_n + places_n + 2 * compare_alone_n
        share_s, share_n = compare_alone_s, compare_alone_n
        reading_s = measurement_s + places_s + compare_alone_s + places_s
        reading_n = measurement_n + places_n + compare_alone_n + places_n
    out.update(searched=len(searched), narrow=len(walkers), thinned=made[0], more_widths=len(seconds) - len(widths),
               seconds={"measurement": measurement_s, "judgement": judgement_s, "reading": reading_s,
                        "reading_compare": share_s},
               thinnings={"measurement": measurement_n, "judgement": judgement_n, "reading": reading_n,
                          "reading_compare": share_n})
    return out


def size(context, room: Optional[float] = None, nets: Optional[Sequence[str]] = None) -> dict:
    """What one judgement of the board of `context` (the judge's own Context, pcbx.route.power.judge_context) costs
    in the necks of its zone fills - see the module's text. `room` (s): what a judgement may take at most; the count
    ends as soon as it is CERTAIN to take more ("at_least": the seconds are a lower bound then); None counts to the
    end. `nets`: only these (default: every net with a current that has zone fill).
    -> {"model", "pieces": pieces with sides at the full width, "sides": the searched ones, "narrow",
        "thinnings": {"measurement", "judgement", "reading", "reading_compare"}, "seconds": {the same}, "at_least", "sizing_s",
        "thinned_here", "left_out": pieces not counted after the end, "bounded": pieces whose search together was
        counted from the eight thinnings alone (a room was given: no walk, B-319) - the sums are then the counts AT
        LEAST ("at_least" is True where the most is more) and "bounds": {the four: [at least, at most]} says both;
        "worst": {"net", "layer", "sides", "vertices", "full_mm", "widths_mm", "unit_s", "judgement_s"} | None}"""
    from ..checker import checks_current, gate as judge_gate
    started = time.time()
    shared = hasattr(checks_current, "widest_ways")
    ruler = float(getattr(judge_gate, "NECK_RULER_MM", 0.001))
    from . import power as router_power                    # C-619: does the router's reading ask its necks together?
    together = shared and hasattr(router_power, "_ways_on_their_piece")
    routers_ruler = float(getattr(router_power, "NECK_RULER_MM", ruler))
    rows: List[dict] = []
    for net in sorted(context.nets_with_current()):
        if nets is not None and net not in nets:
            continue
        graph = checks_current.copper_graph(context, net)
        for number, (layer, polygon, _zone) in enumerate(graph.pieces):
            sides = checks_current.sides_of_piece(graph, graph.index[("piece", number)])
            if len(sides) < 2:
                continue
            if checks_current.NECK_CURRENT == "net":
                for side in sides:
                    side["amps"] = graph.amps
            carrying = [side for side in sides if side["amps"] > 0]
            if len(carrying) < 2:
                continue
            full = float(checks_current.required_width(context, net, layer, graph.amps)[0])
            heavy = [index for index, side in enumerate(carrying)
                     if not float(checks_current.required_width(context, net, layer, side["amps"])[0]) < full - 1e-6]
            if heavy:
                rows.append({"net": net, "layer": layer, "number": number, "polygon": polygon, "graph": graph,
                             "carrying": carrying, "heavy": heavy, "full": full})
    rows.sort(key=lambda row: (-len(row["heavy"]), row["net"], row["layer"], row["number"]))
    seconds = {"measurement": 0.0, "judgement": 0.0, "reading": 0.0, "reading_compare": 0.0}
    thinnings = {"measurement": 0, "judgement": 0, "reading": 0, "reading_compare": 0}
    seconds_up = dict(seconds)                              # (the counts at most: the same where a piece is not bounded)
    thinnings_up = dict(thinnings)
    sides_searched = narrow = thinned = counted = bounded = 0
    at_least = False
    worst: Optional[dict] = None
    for row in rows:
        graph, layer, polygon = row["graph"], row["layer"], row["polygon"]
        shapes = [unary_union([checks_current.terminal_shape(graph, node, layer) for node in side["terminals"]])
                  for side in row["carrying"]]

        def stop(certain: float, done: float = seconds["judgement"]) -> bool:
            return room is not None and done + certain > float(room) - (time.time() - started)

        found = piece(polygon, shapes, [side["amps"] for side in row["carrying"]], row["heavy"], row["full"],
                      checks_current.steps_for(row["full"], ruler), shared, stop,
                      checks_current.steps_for(row["full"], routers_ruler) if together else None)
        counted += 1
        thinned += found["thinned"]
        sides_searched += found["searched"]
        narrow += found["narrow"]
        bounded += 1 if found.get("bounded") else 0
        for key in seconds:
            seconds[key] += float(found["seconds"][key])
            thinnings[key] += int(found["thinnings"][key])
            seconds_up[key] += float((found.get("seconds_up") or found["seconds"])[key])
            thinnings_up[key] += int((found.get("thinnings_up") or found["thinnings"])[key])
        if worst is None or found["seconds"]["judgement"] > worst["judgement_s"]:
            rings = list(polygon.interiors)
            worst = {"net": row["net"], "layer": layer, "sides": found["searched"],
                     "vertices": len(polygon.exterior.coords) + sum(len(ring.coords) for ring in rings),
                     "full_mm": round(row["full"], 3), "widths_mm": found["widths"], "unit_s": found["unit_s"],
                     "more_widths": int(found.get("more_widths") or 0),
                     "judgement_s": round(float(found["seconds"]["judgement"]), 2)}
        if not found["complete"]:
            at_least = True
            break
    bounds = None
    if bounded and not at_least:                            # the search together was counted, not walked (B-319): THE
        # COUNT IS THE LEAST - what this module calls too long must BE too long - and the most stands beside it, said:
        # what is ASKED is decided on the most (`fits`)
        bounds = {key: [round(seconds[key], 2), round(seconds_up[key], 2)] for key in seconds}
        at_least = any(seconds_up[key] > seconds[key] + 1e-9 for key in seconds)
    return {"model": ("the sides of a piece searched together (checks_current.widest_ways)" if shared
                      else "a search a side (checks_current.widest_way)"),
            "pieces": len(rows), "sides": sides_searched, "narrow": narrow,
            "thinnings": thinnings, "seconds": {key: round(value, 2) for key, value in seconds.items()},
            "at_least": at_least, "sizing_s": round(time.time() - started, 2), "thinned_here": thinned,
            "left_out": len(rows) - counted, "bounded": bounded, "bounds": bounds, "worst": worst}


def most(sized: Optional[dict], what: str = "judgement") -> float:
    """The count AT MOST of `what` ("judgement", "reading", "measurement"): the upper of its two bounds where the search
    together was counted from the eight thinnings (`bounds`, B-319) - else the count itself. 0.0 without a count."""
    if not sized or not sized.get("seconds"):
        return 0.0
    counted = float(sized["seconds"][what])
    upper = ((sized.get("bounds") or {}).get(what) or (counted, counted))[1]
    return max(counted, float(upper))


def fits(sized: Optional[dict], left: Optional[float], what: str = "judgement", less: Sequence[str] = ()) -> bool:
    """Is the counted `what` SURE to fit into `left` seconds - even its count at most (`most`: where the count is one
    number, that number)? Without a count or without a limit: yes. `less`: shares of it the caller knows are not paid
    - ("reading_compare",) where the router has the input's necks remembered (C-619) - each taken off at ITS most."""
    if not sized or left is None:
        return True
    return most(sized, what) - sum(most(sized, key) for key in less if key in sized["seconds"]) <= float(left)


def said(sized: dict) -> str:
    """The count in one line: the sides, the piece that weighs most with its measured unit, the three sums."""
    worst = sized.get("worst") or {}
    least = "at least " if sized.get("at_least") else "about "
    between = (sized.get("bounds") or {}).get("judgement")
    how = ""
    if between:                                             # (B-319) counted from the eight thinnings, not walked
        apart = (f"between {between[0]:.0f} and {between[1]:.0f} s" if between[1] > between[0] + 1e-9
                 else "its two bounds are one")
        how = (f" - {apart}: the sides of {sized.get('bounded')} piece(s) are searched together and were counted from "
               f"the eight thinnings, not walked")
    unit = ", ".join(f"{width:g} mm {seconds:.2f} s" for width, seconds in zip(worst.get("widths_mm") or [],
                                                                               worst.get("unit_s") or []))
    return (f"{sized['sides']} side(s) at the full width in {sized['pieces']} piece(s) of fill ({sized['model']}); the "
            f"heaviest: {worst.get('net')} on {worst.get('layer')}, {worst.get('sides')} side(s) at {worst.get('full_mm')} mm "
            f"in a piece of {worst.get('vertices')} vertices, one thinning of it measured at {unit}"
            + (f" (and at {worst['more_widths']} widths between them)" if worst.get("more_widths") else "") + "; a judgement asks "
            f"{least}{sized['seconds']['judgement']:.0f} s"
            + ("" if sized.get("at_least") else f" ({sized['thinnings']['judgement']} thinnings)")
            + how
            + f", the reading before it {least}{sized['seconds']['reading']:.0f} s"
            + (f"; {sized['left_out']} piece(s) not counted: the count was past the limit" if sized.get("left_out") else ""))
