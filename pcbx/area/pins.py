"""
pcbx.area.pins - where the nets of an area leave it: one EXIT on the area's edge for every outgoing net (the
boundary pins of the 'giant IC', tasks A-103 / A-104; the method: knowledge/research/areas_and_routability.md
section 3, steps 1 and 2 - the edge budget and the pin assignment; decision D-015).

    found = pins.exits_of(board, area, rules, classes, layer_plan)
    found["pins"]        [{"net", "layer", "at": [x, y], "slot": mm along the edge, "width_mm", "clearance_mm",
                           "need_mm", "current_a": THE EXIT'S RATING (D-076) | None, "kind": "track" | "segment",
                           "to": "part:J1" | None, "from": "U2.4", "ideal": [x, y], "moved_mm"}]
                                                                             - the `pins` of the area's JSON (A.1)
    found["unserved"]    [{"net", "layer", "need_mm", "why"(, "room_mm")}]    - a net the edge has no room for
    found["by_region"]   [{"net", "from", "to", "current_a", "need_mm", "width_mm", "regions": [{"region", "uuid",
                           "layer", "width_mm", "edge_mm", "stretches", "at", "carries_a"}], "carries_a", "enough",
                           "shaped_by_the_run", "fails", "measured_on", "why"}]
                                                      - a net the edge has no track for that leaves BY ITS REGION
    found["budget"]      {layer: {"usable_mm", "asked_mm", "nets"}}           - the edge budget, per layer
    found["nets"]        {net: {"kind": internal | outgoing | plane | single, "inside": [...], "outside": [...]}}
    pins.for_router(found["pins"])     -> the `exits` of pcbx.route.confined (B.6): [{net, at, layer, width_mm}]

WHAT A NET IS TO AN AREA. The pads OF THE AREA are the pads of its parts (`area.parts`; for an area that names no
part: the pads whose centre lies in the polygon). A net with a pad of the area and a pad on ANY other part is
OUTGOING: it gets ONE exit - also where that other part has no place on the board yet (the judge reads it so: a net
that leaves must arrive at the edge). A net whose pads are all the area's is INTERNAL: the proof routes it and it
needs no exit. A net that lives on a plane or a supply region (ground on a board with a ground plane, a rail with
its region - v1's rule, pcbx.congestion) leaves by a via under its own pad and has no pin. A net with one pad is
nothing to join.

WHERE AN EXIT GOES. The edge is the outer ring of the polygon, measured in mm from its first corner. Of it only the
stretches count WHERE THE MIDDLE OF AN EXIT MAY LIE (`usable_stretches`): inside the board, farther from the board's
own edge than the edge clearance and half the track, off what the caller closes (`closed`: reservations of another
net, A-105) and off what stands at the edge (`standing`: pads and holes of parts that are not the area's, rule areas
that forbid tracks) - each of them GROWN BY THE EXIT'S OWN REACH, half its track, its clearance and the margin v1
adds for every place pcbx chooses (pcbx.place.candidates.MARGIN_MM): an exit nearer could not be reached, or not be
left -, and OFF THE CORNERS of the polygon (`corner_room`:
two exits on the two sides of a corner are nearer to each other than the edge between them is long). What bounds
such a stretch is grown already: an exit may stand at its very end, and ONE exit stands anywhere in it - the stretch
is not asked for the exit's width and clearances a second time (the CHECKER's proof by KiCad on esc_rev1, 2026-12-07:
a track of 0.98 mm crosses the edge clean in the middle of stretches of 1.158, 0.695 and 0.66 mm of such places).
Every outgoing net has an IDEAL place - where the straight line from its inside pad to where the net
goes (the middle of its pads outside that have a place; without one: the nearest point of the edge) crosses the
ring - and a NEED along the edge: its track plus its clearance on its layer (rules.json). THE TRACK IS AS WIDE AS
THE EXIT'S RATING NEEDS (`_width_across`; D-076, task A-118: AN EXIT OF A NET WITH A CURRENT IS A PIN WITH A RATING,
`current_a`): the copper there is a bridge between the net's pads in the area and its pads outside. Its rating is
the area's OWN LOAD on the net - the sum of the currents of every pad of the net that stands in the polygon
(rules.json `pad_amps`; the net's current where a pad has none) - never more than the net's current and never more
than what stands outside can pass (N-011: a bridge carries the smaller of the two sums, and so the judge reads it
on the joined board, V-002) - the sense line that leaves a 25 A net at an amplifier's input is a signal track, not
84 mm of copper. A NET WITH ITS POUR OVER THE AREA (`pour_over`: ground on a two-layer board) is no leaf: the judge
reads its tracks as a mesh at the net's whole current, so its exit is rated and sized for the net. The proof lays
the copper behind an exit at that width and checks it (pcbx.area.prove: a piece narrower than the rating needs is a
failing row). Per layer the exits are
then set side by side, IN THE ORDER OF THEIR IDEAL PLACES - two stubs that leave on one layer never cross - each as
near to its ideal place as its neighbours allow: least squares of the displacements, the classic row legalisation
(Spindler's Abacus) with the exits as cells; exact and without any search. TWO NEIGHBOURS stand half of each one's
track and THE LARGER of their two clearances apart, middle to middle (`_apart`: KiCad's clearance between two nets
is the larger one's - the mean of the two would put a net with a wide clearance too near to its neighbour). Only
where the ring of the edge CLOSES (0 and its whole length are one place) the first exit behind that point and the
last one before it keep half their track and their whole clearance from it (`_end`, `_hard`): they are neighbours.
A stretch that is over-asked gives its last-fitting exits to the nearest stretch that has room; a net no stretch
has room for is UNSERVED and named - the edge budget of that layer is spent.

AN EXIT THAT NO STRETCH CAN HOLD (a conductor that carries the whole of a 25 A net is wider than the area's side)
is set aside FIRST and named (`room_mm`: the longest stretch that was left with it): the room it would keep from
the corners, from the board's edge and from what stands there is not taken from the exits that can be placed
(measured on esc_rev1, 2026-12-07: one such net left no stretch for any). THE WIDEST EXITS ARE SET FIRST, each
width with the places ITS OWN reach leaves and off the exits that are set already (`_without`: `_apart` to both
sides of each): a narrow exit beside a wide one stands where the narrow one may. Among exits of one width the order
of the ideal places is kept; a narrow exit takes the free place nearest to its ideal one beside the wide ones.

An exit wider than `SEGMENT_FROM` single tracks' worth (a high-current net) is a SEGMENT: a stretch of the edge of
its own width, not a point (the area's JSON says `kind: segment`); the router still gets its middle point and its
width.

A GUEST ON THE AREA'S GROUND (task A-118). A part that is NOT one of the area's and has a pad whose centre stands
in the polygon (`guests_of`). The proof joins such a pad like any other (every net with two ends in the polygon is
routed), so its current COUNTS IN THE RATING of its net's exit, always. Its other nets are the question: a net that
only the guest has in the area got no pin - a pad in a closed polygon that no exit serves, which the board-level
job can never reach (BUILDER-B's finding on pw_foc_drive, 2026-12-08: R9.1 in J4_conn). Behind V2-AREA-GUESTS a
guest's pad IS a pad of the area: `nets_of` puts it among `inside`, its net gets a pin like every outgoing net -
a giant IC has no pad it does not answer for. `found["nets"][net]["guests"]` names such pads with or without the
switch, and the proof names the parts (`guests`): select them into the area, or give the polygon a hole.

AN EXIT BY REGION (task A-114). A net the edge has no track for - the conductor of a 25 A net is wider than the
area's side - LEAVES BY ITS OWN REGION where one crosses the edge: a copper zone of that net, on a layer the area
names, that the ring of the edge runs through (`regions_across`). Such a net is not `unserved`: it stands in
`by_region`, named with each region, ITS WIDTH AT THE EDGE (the longest stretch of the edge that lies in it; all
its stretches together as `edge_mm`) and THE CURRENT THAT WIDTH CARRIES BY THE RULES ENGINE (pcbx.rules.ipc2152.
current_for_width_a with the inputs rules.json holds for the net on that layer - each stretch a conductor of its
own, the layers side by side), beside what crosses the edge (`current_a`) and whether the regions carry it
(`enough`; None where rules.json gives no current). Measured here on the DRAWN outline of the zone (`measured_on:
outline` - the board need not be filled); the proof measures it again on the copper KiCad filled the zone with. It
is no pin: nothing is laid to it and the router is not asked for it - the region's own copper is what leaves. A net
with no region across the edge is `unserved` as before, with the same sentence.
WHOSE COPPER IT IS (D-060): a region the INPUT brought is the designer's - where it carries less than what crosses,
the record says `enough: false` and the proof adds a note (how much a designer's region needs is HR-PWR-01's to
say; the judge inherits input copper in the same way). A region THE RUN shaped or changed (`own_zones`, the uuids
as the gate tells them: F2's regions) carries its current - or the exit FAILS (`shaped_by_the_run`, `fails`).

Deterministic: the same board and area give the same pins (sorted inputs, no random number, no clock). Nothing is
written and nothing moved here. The layer of an exit is the layer of the inside pad it starts from where the area
and the net's rules allow that layer; else the first layer both allow (the stub then needs a via inside the area).
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, MultiPoint, Point
from shapely.ops import unary_union

from .. import improve
from .. import rules as rules_module
from ..place.candidates import MARGIN_MM       # the room v1 adds to every clearance for a place pcbx chooses (0.05 mm)
from .model import Area, AreaError, natural_key

UNCONNECTED_PREFIX = "unconnected-("          # KiCad's name for the net of a pin that goes nowhere
GUESTS_SWITCH = "V2-AREA-GUESTS"            # A-118: a pad of ANOTHER part that stands in the polygon is a pad of the
#                                               area - its nets get pins (see A GUEST ON THE AREA'S GROUND)
SEGMENT_FROM = 3.0                            # an exit as wide as this many of the layer's narrowest needs is a segment:
#                                               a word for the report and the area's JSON, no number of a result
EPS = 1e-9
CHORDS = math.cos(math.pi / 64.0)             # a chord of shapely's quarter circle (16 of them) lies this much of the radius
#                                               from the middle: what is grown is grown by 1 / CHORDS, and nothing is nearer
PLACE_MM = 1e-4                               # the last digit a place on the edge is written with
STRAIGHT_RAD = 0.0175                         # one degree: where the edge turns by less, two exits that are `apart` along
#                                               the edge are within 0.004 % of it in fact - no corner to keep off


def plane_nets(classes: Optional[dict], layer_plan: Optional[dict]) -> set:
    """The nets that live on a plane or a supply region - v1's rule (pcbx.congestion.Congestion._plane_nets): the
    ground nets where a layer of the plan is a ground plane, and the supply nets the plan names for a layer of
    supply regions or a mixed layer. Their pads go there by a via: no track joins them, no exit serves them."""
    classes, plan = classes or {}, layer_plan or {}
    ground = set(classes.get("ground_nets") or [])
    ground |= {net for net, entry in (classes.get("nets") or {}).items()
               if isinstance(entry, dict) and entry.get("class") == "gnd"}
    nets = set()
    for layer in plan.get("layers") or []:
        if layer.get("role") == "gnd_plane":
            nets |= ground
        if layer.get("role") in ("power_regions", "mixed"):
            nets |= set(layer.get("supply_zones") or [])
    return nets


def _footprints_of(board, keys: Iterable[str]) -> list:
    """The footprints of part keys - the reference, or `R1#2` for the second footprint with a reference that is
    used already (the keys of pcbx.place.model and pcbx.area.select)."""
    wanted, seen, found = set(keys), {}, []
    for fp in board.footprints:
        seen[fp.ref] = seen.get(fp.ref, 0) + 1
        key = fp.ref if seen[fp.ref] == 1 else f"{fp.ref}#{seen[fp.ref]}"
        if key in wanted:
            found.append(fp)
    return found


def nets_of(board, area: Area, classes: Optional[dict] = None, layer_plan: Optional[dict] = None) -> Dict[str, dict]:
    """Every net with a pad of the area: {net: {"kind", "inside": [pads], "outside": [pads], "away": n, "guests":
    [pads]}} - `inside` the pads of the area (see the module text), `outside` the pads of the net on other parts
    that HAVE A PLACE on the board, `away` how many more it has on parts without one, `guests` (A-118) its pads on
    parts that are NOT the area's and whose centre stands in the polygon all the same - with V2-AREA-GUESTS they are
    among `inside` (a net that only a guest has in the area is a net of the area then), without it among `outside`
    as before. `kind`: internal | outgoing | plane | single. The pads are pcbx.board pads."""
    shape = area.shape()
    outline = board.outline
    on_planes = plane_nets(classes, layer_plan)
    own = {id(fp) for fp in _footprints_of(board, area.parts)} if area.parts else None
    as_the_areas = improve.on(GUESTS_SWITCH)
    found: Dict[str, dict] = {}
    for net, pads in sorted(board.net_pads().items()):
        if not net or net.startswith(UNCONNECTED_PREFIX):
            continue
        inside, outside, away, guests = [], [], 0, []
        for pad in pads:
            if not pad.copper_layers:
                continue
            centre = Point(pad.pos)
            stands = outline is None or outline.covers(centre)
            mine = (id(pad.fp) in own) if own is not None else (stands and shape.covers(centre))
            guest = own is not None and not mine and stands and shape.covers(centre)
            if guest:
                guests.append(pad)
            if mine or (guest and as_the_areas):
                inside.append(pad)
            elif stands:
                outside.append(pad)
            else:
                away += 1
        if not inside:
            continue
        if net in on_planes:
            kind = "plane"
        elif outside or away:
            kind = "outgoing"
        elif len(inside) >= 2:
            kind = "internal"
        else:
            kind = "single"
        found[net] = {"kind": kind, "inside": sorted(inside, key=lambda pad: natural_key(pad.name)),
                      "outside": sorted(outside, key=lambda pad: natural_key(pad.name)), "away": away,
                      "guests": sorted(guests, key=lambda pad: natural_key(pad.name))}
    return found


def guests_of(board, area: Area) -> List[dict]:
    """A GUEST ON THE AREA'S GROUND (A-118, D-079): every part that is NOT one of the area's and has a pad whose
    centre stands in the polygon -> [{"ref", "pads": [names, in the polygon], "nets": [their nets], "pad_nets":
    {pad: its net} (a pad without a net is not in it), "leaving": [those of its nets that have a pad OUTSIDE the
    polygon or on a part without a place yet - such a net has to cross the area's edge]}], by reference. [] for an
    area that names no part (every pad in its polygon is its own)."""
    if not area.parts:
        return []
    shape, outline = area.shape(), board.outline
    own = {id(fp) for fp in _footprints_of(board, area.parts)}
    pads_of = board.net_pads()
    net_of = {id(pad): net for net, pads in pads_of.items() for pad in pads
              if net and not net.startswith(UNCONNECTED_PREFIX)}
    rows: Dict[str, dict] = {}
    for fp in board.footprints:
        if id(fp) in own:
            continue
        for pad in fp.pads:
            centre = Point(pad.pos)
            if not pad.copper_layers or not shape.covers(centre) or (outline is not None and not outline.covers(centre)):
                continue
            row = rows.setdefault(fp.ref, {"ref": fp.ref, "pads": [], "nets": [], "pad_nets": {}, "leaving": []})
            row["pads"].append(pad.name)
            net = net_of.get(id(pad))
            if net is None:
                continue
            row["pad_nets"][pad.name] = net
            if net not in row["nets"]:
                row["nets"].append(net)
                # does the net leave the polygon? a pad of it stands outside, or on a part that has no place yet
                if any(not shape.covers(Point(other.pos)) or (outline is not None and not outline.covers(Point(other.pos)))
                       for other in pads_of.get(net, []) if other.copper_layers):
                    row["leaving"].append(net)
    for row in rows.values():
        row["pads"].sort(key=natural_key)
        row["nets"].sort(key=natural_key)
        row["leaving"].sort(key=natural_key)
        row["pad_nets"] = {name: row["pad_nets"][name] for name in sorted(row["pad_nets"], key=natural_key)}
    return [rows[ref] for ref in sorted(rows, key=natural_key)]


def usable_stretches(area: Area, outline, keep_off_mm: float, closed: Iterable = ()) -> List[Tuple[float, float]]:
    """The stretches [s0, s1] of the area's edge (mm along its outer ring from the first corner) where an exit may
    lie: inside the board and at least `keep_off_mm` from the board's own edge, and outside the `closed` shapes.
    A ring that is usable all round is ONE stretch [0, length]."""
    ring = LineString(list(area.shape().exterior.coords))
    length = float(ring.length)
    room = ring
    if outline is not None:
        inner = outline.buffer(-keep_off_mm) if keep_off_mm > 0 else outline
        room = room.intersection(inner)
    shut = [shape for shape in closed if shape is not None and not shape.is_empty]
    if shut and not room.is_empty:
        room = room.difference(unary_union(shut))
    if room.is_empty:
        return []
    pieces = [piece for piece in getattr(room, "geoms", [room]) if piece.geom_type == "LineString" and piece.length > EPS]
    found = []
    for piece in pieces:
        if piece.length >= length - 1e-6:
            return [(0.0, length)]                        # the whole ring
        first, last = float(ring.project(Point(piece.coords[0]))), float(ring.project(Point(piece.coords[-1])))
        low, high = min(first, last), max(first, last)
        direct = high - low
        if abs(direct - piece.length) <= abs((length - direct) - piece.length):
            found.append((low, high))
        else:                                             # the piece runs through the ring's closing point
            found.append((high, length))
            if low > 1e-9:
                found.append((0.0, low))
    found.sort()
    merged: List[List[float]] = []
    for start, end in found:                              # pieces that meet at a corner of the ring are one stretch
        if merged and start <= merged[-1][1] + 1e-6:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def corner_room(area: Area, apart_mm: float) -> list:
    """Round every corner of the area's edge the place where no exit may lie: -> discs (shapes).
    Along the edge two exits on the two sides of a corner are farther apart than they are in fact: at a corner where the
    two edges meet at the angle phi, two points `r` from it are 2 r sin(phi / 2) apart. A disc of
    r = apart / (2 sin(phi / 2)) round the corner keeps every two exits that the corner lies between `apart_mm` apart
    in fact - `apart_mm` is what two exits of one width need (their track and their clearance); a narrower exit on
    the other side of the corner keeps its own, smaller disc, and the two are still as far apart as THEY need
    ((a - b)^2 (1 + cos phi) >= 0). The disc is drawn a hair wider (`_wider`): an exit may stand ON its edge."""
    coords = list(area.shape().exterior.coords)[:-1]
    discs = []
    for index, (x, y) in enumerate(coords):
        before, after = coords[index - 1], coords[(index + 1) % len(coords)]
        ax, ay, bx, by = before[0] - x, before[1] - y, after[0] - x, after[1] - y
        length_a, length_b = math.hypot(ax, ay), math.hypot(bx, by)
        if length_a <= EPS or length_b <= EPS:
            continue
        phi = math.acos(max(-1.0, min(1.0, (ax * bx + ay * by) / (length_a * length_b))))     # between the two edges, 0 .. pi
        if phi >= math.pi - STRAIGHT_RAD:
            continue                                      # the edge runs straight on: no corner
        discs.append(Point(x, y).buffer(_wider(apart_mm / (2.0 * math.sin(max(phi, STRAIGHT_RAD) / 2.0))), 32))
    return discs


def _apart(first: dict, second: dict) -> float:
    """How far the middles of two neighbouring exits stand apart along the edge, at least: half of each one's track,
    and between their copper the LARGER of the two clearances (KiCad's clearance between two nets is the larger)."""
    return first["width"] / 2.0 + second["width"] / 2.0 + max(first["clearance"], second["clearance"])


def _end(entry: dict) -> float:
    """How far the middle of the first or the last exit of a stretch keeps from the stretch's end: half its track and
    its whole clearance (what stands beyond the end may be copper of another net)."""
    return entry["width"] / 2.0 + entry["clearance"]


def _span(row: Sequence[dict], hard: Tuple[bool, bool] = (True, True)) -> float:
    """The length of edge a row of exits takes when they stand as near together as they may, in this order. `hard`:
    does the first / the last exit keep `_end` from its end of the stretch (see `_hard`)?"""
    if not row:
        return 0.0
    return ((_end(row[0]) if hard[0] else 0.0) + sum(_apart(first, second) for first, second in zip(row, row[1:]))
            + (_end(row[-1]) if hard[1] else 0.0))


def _hard(low: float, high: float, length: float, soft: bool) -> Tuple[bool, bool]:
    """Which ends of a stretch [low, high] of a ring of `length` an exit keeps `_end` from. A stretch of places where
    the MIDDLE of an exit may lie (`soft`: what bounds it was grown by the exit's reach already) asks nothing more
    at its ends - but at the ring's closing point (0 and `length` are one place) the first exit behind it and the last
    one before it are neighbours, and each keeps its `_end`."""
    return (not soft or low <= 1e-9), (not soft or high >= length - 1e-9)


def _side_by_side(items: Sequence[dict], low: float, high: float,
                  hard: Tuple[bool, bool] = (True, True)) -> Optional[List[float]]:
    """Places for exits on a line [low, high], in the order given, each as near to its ideal place as the others
    allow: the least sum of squared displacements with every two neighbours at least `_apart` from each other and the
    first and the last `_end` inside the line (the row legalisation of Abacus: clusters that are merged while they
    overlap - inside a cluster every exit stands `_apart` behind the one before it).
    `items`: [{"ideal", "width", "clearance"}] sorted by ideal; `hard`: the ends of the line the first / the last exit
    keeps `_end` from (an end that is not hard may carry the middle of an exit). -> the places, or None when the line
    is too short."""
    if not items:
        return []
    if _span(items, hard) > (high - low) + 1e-9:
        return None
    first_end = _end if hard[0] else (lambda _item: 0.0)
    last_end = _end if hard[1] else (lambda _item: 0.0)
    clusters: List[dict] = []                             # {first, count, q: sum of (ideal - offset), reach, x}
    offsets: List[float] = [0.0] * len(items)             # per item: how far it stands behind the first of its cluster
    for index, item in enumerate(items):
        clusters.append({"first": index, "count": 1, "q": item["ideal"], "reach": 0.0, "x": 0.0})
        while True:
            cluster = clusters[-1]
            first, last = items[cluster["first"]], items[cluster["first"] + cluster["count"] - 1]
            cluster["x"] = min(max(cluster["q"] / cluster["count"], low + first_end(first)),
                               high - last_end(last) - cluster["reach"])
            if len(clusters) < 2:
                break
            before = clusters[-2]
            gap = _apart(items[before["first"] + before["count"] - 1], first)
            if before["x"] + before["reach"] + gap <= cluster["x"] + 1e-12:
                break
            shift = before["reach"] + gap                 # they overlap: one cluster, the later exits behind the earlier
            for member in range(cluster["first"], cluster["first"] + cluster["count"]):
                offsets[member] += shift
            before["q"] += cluster["q"] - cluster["count"] * shift
            before["count"] += cluster["count"]
            before["reach"] = shift + cluster["reach"]
            clusters.pop()
    places = [0.0] * len(items)
    for cluster in clusters:
        for member in range(cluster["first"], cluster["first"] + cluster["count"]):
            places[member] = cluster["x"] + offsets[member]
    return places


def assign(requests: Sequence[dict], length: float, stretches: Sequence[Tuple[float, float]],
           soft: bool = False) -> Tuple[List[dict], List[dict]]:
    """Exits along ONE ring on ONE layer. `requests`: [{"net", "ideal": mm along the ring, "width": the track,
    "clearance": of its net}]; `length`: the ring's length; `stretches`: where an exit may lie ([s0, s1], sorted);
    `soft`: the stretches are the places where the MIDDLE of an exit may lie - an exit may stand at their very ends
    (`_hard`); else each exit keeps `_end` from the ends of its stretch.
    -> (served, unserved): served [{"net", "slot", "moved"}] (the request's other keys kept), unserved [{..., "why"}].
    A ring that is usable all round is cut where the two neighbouring ideal places lie farthest apart."""
    wanted = sorted((dict(entry) for entry in requests), key=lambda entry: (entry["ideal"], natural_key(entry["net"])))
    if not wanted:
        return [], []
    if not stretches:
        return [], [dict(entry, why="no stretch of the edge lets a track cross on this layer") for entry in wanted]
    lines = [[float(start), float(end)] for start, end in stretches]
    turn = 0.0
    if len(lines) == 1 and lines[0][0] <= 1e-9 and lines[0][1] >= length - 1e-9:
        # the whole ring: cut it in the middle of the widest gap between two ideal places, and count from there
        ideals = [entry["ideal"] for entry in wanted]
        widest, index = length, 0
        if len(ideals) > 1:
            gaps = [((ideals[(number + 1) % len(ideals)] - ideals[number]) % length, number) for number in range(len(ideals))]
            widest, index = max(gaps, key=lambda gap: (gap[0], -gap[1]))
            if widest <= EPS:                             # every ideal place is the same one: cut opposite to it
                widest = length
        turn = (ideals[index] + widest / 2.0) % length
        for entry in wanted:
            entry["ideal"] = (entry["ideal"] - turn) % length
        wanted.sort(key=lambda entry: (entry["ideal"], natural_key(entry["net"])))
        lines = [[0.0, length]]

    def away(entry: dict, line: Sequence[float]) -> float:
        """How far an ideal place lies from a stretch, along the ring (either way round)."""
        if line[0] <= entry["ideal"] <= line[1]:
            return 0.0
        direct = min(abs(entry["ideal"] - line[0]), abs(entry["ideal"] - line[1]))
        return min(direct, length - max(abs(entry["ideal"] - line[0]), abs(entry["ideal"] - line[1])))

    def seen_from(entry: dict, line: Sequence[float]) -> float:
        """The ideal place of an exit as its stretch sees it: where the shorter way round the ring comes in."""
        ideal = entry["ideal"]
        if ideal < line[0] and (ideal + length - line[1]) < (line[0] - ideal):
            return ideal + length
        if ideal > line[1] and (line[0] + length - ideal) < (ideal - line[1]):
            return ideal - length
        return ideal

    def row_of(entries: Sequence[dict], line: Sequence[float]) -> List[dict]:
        """The exits of a stretch in the order they stand in along it."""
        return sorted(entries, key=lambda entry: (seen_from(entry, line), natural_key(entry["net"])))

    def fits(entries: Sequence[dict], line: Sequence[float]) -> bool:
        return _span(row_of(entries, line), _hard(line[0], line[1], length, soft)) <= (line[1] - line[0]) + 1e-9

    # every request to the stretch its ideal place lies in or nearest to; an over-asked stretch gives away the
    # requests that lie farthest from its middle, each to the nearest stretch that still has the room
    members: List[List[dict]] = [[] for _line in lines]
    for entry in wanted:
        number = min(range(len(lines)), key=lambda index: (away(entry, lines[index]), index))
        members[number].append(entry)
    unserved: List[dict] = []
    moved = True
    while moved:
        moved = False
        for number, line in enumerate(lines):
            if fits(members[number], line):
                continue
            middle = (line[0] + line[1]) / 2.0
            entry = max(members[number], key=lambda item: (abs(item["ideal"] - middle), natural_key(item["net"])))
            members[number].remove(entry)
            entry.setdefault("tried", []).append(number)
            free = [index for index in range(len(lines)) if index not in entry["tried"]
                    and fits(members[index] + [entry], lines[index])]
            if free:
                target = min(free, key=lambda index: (away(entry, lines[index]), index))
                members[target].append(entry)
            else:
                unserved.append(dict(entry, why=f"the edge has no room left on this layer for a track of "
                                                f"{entry['width']:.3f} mm with its clearance of {entry['clearance']:.3f} mm"))
            moved = True
            break

    served: List[dict] = []
    for number, line in enumerate(lines):
        row = row_of(members[number], line)
        places = _side_by_side([{"ideal": seen_from(entry, line), "width": entry["width"], "clearance": entry["clearance"]}
                                for entry in row], line[0], line[1], _hard(line[0], line[1], length, soft))
        if places is None:                                # cannot happen after the loop above; said, never hidden
            unserved.extend(dict(entry, why="the stretch of the edge is too short for the exits set to it") for entry in row)
            continue
        for entry, place in zip(row, places):
            served.append(dict(entry, slot=(place + turn) % length if turn else place,
                               moved=abs(place - seen_from(entry, line))))
    for entry in served + unserved:
        entry.pop("tried", None)
        if turn:
            entry["ideal"] = (entry["ideal"] + turn) % length
    served.sort(key=lambda entry: (entry["slot"], natural_key(entry["net"])))
    unserved.sort(key=lambda entry: natural_key(entry["net"]))
    return served, unserved


def _rule_of(rules: Optional[dict], net: str, layer: str) -> Optional[Tuple[float, float]]:
    """(track width, clearance) of a net on a layer from rules.json; None where rules.json does not name them."""
    entry = ((rules or {}).get("nets") or {}).get(net) or {}
    width = (entry.get("width_mm") or {}).get(layer)
    clearance = entry.get("clearance_mm")
    if width is None or clearance is None:
        return None
    return float(width), float(clearance)


def _grown(shape, by: float):
    """`shape` grown by `by` mm - and a hair more: shapely draws a quarter circle with 16 chords, which lie up to
    0.12 % INSIDE it, and a place is written with four decimals. A point on the grown shape's edge is `by` away from
    `shape` in fact: an exit may stand ON such an edge (`_hard`)."""
    return shape.buffer(_wider(by))


def _wider(by: float) -> float:
    """A distance as `_grown` and the corner discs draw it: over the chords of shapely's quarter circle (16, the
    least it is drawn with here) and the last digit a place is written with."""
    return float(by) / CHORDS + PLACE_MM


def _without(stretches: Sequence[Tuple[float, float]], taken: Sequence[Tuple[float, float]],
             length: float) -> List[Tuple[float, float]]:
    """`stretches` ([s0, s1] along a ring of `length`) less what is `taken`: [(middle, half)] - the stretch of
    `half` mm to both sides of every middle, round the ring's closing point where it reaches over it."""
    holes: List[Tuple[float, float]] = []
    for middle, half in taken:
        low, high = float(middle) - float(half), float(middle) + float(half)
        if high - low >= length:
            return []
        if low < 0.0:
            holes += [(0.0, high), (low + length, length)]
        elif high > length:
            holes += [(low, length), (0.0, high - length)]
        else:
            holes.append((low, high))
    left = [(float(start), float(end)) for start, end in stretches]
    for low, high in sorted(holes):
        after: List[Tuple[float, float]] = []
        for start, end in left:
            if high <= start or low >= end:               # the hole only touches the stretch, or lies beside it
                after.append((start, end))
                continue
            if start < low:
                after.append((start, low))
            if high < end:
                after.append((high, end))
        left = after
    return sorted(left)


def _width_across(rules: Optional[dict], net: str, layer: str, inside: Sequence, outside: Sequence,
                  away: int, over_a_pour: bool = False) -> Optional[Tuple[float, float, Optional[float]]]:
    """(track width, clearance, THE EXIT'S RATING in A or None) of the copper by which `net` crosses the area's edge
    on `layer` (D-076: an exit of a net with a current is a pin with a rating). That copper is a bridge between the
    net's pads IN THE AREA (`inside`: every pad of the net that stands in the polygon - the area's own parts' and a
    guest's alike: the proof joins them all) and its pads outside (`outside`; `away`: how many more have no place
    yet). THE RATING is the area's OWN LOAD - the sum of the currents of the pads in the area (rules.json's
    `pad_amps`, which holds D-073's bound of a closed part; the net's current where a pad has none) - never more than
    the net's current, and never more than what stands outside can pass (N-011: the judge reads a bridge at the
    smaller of the two sums - V-002 measured it on the joined board; an area that holds the source of a 25 A net and
    feeds a sense line outside gets that line's exit, not 84 mm of copper). Where a pad of the net has no place yet,
    what stands outside is not known: the pads in the area alone bound it. The exit is as wide as THAT current
    needs (pcbx.rules.width_for), never narrower than the project's own width for the net and never wider than the
    net's own track. `over_a_pour`: a pour of the net lies over the area - its tracks are no leaf, the judge reads
    every one as a mesh at the NET's current (V-002: ground) - so the exit is rated and sized for the whole net. A
    net without a current and a rating that is the whole of it keep the net's own width. None where rules.json
    names no width or clearance of the net on that layer."""
    found = _rule_of(rules, net, layer)
    if found is None:
        return None
    width, clearance = found
    entry = ((rules or {}).get("nets") or {}).get(net) or {}
    amps = entry.get("amps")
    inputs = (entry.get("width_inputs") or {}).get(layer)
    if not amps:
        return width, clearance, None
    amps = float(amps)
    listed = entry.get("pad_amps") or {}

    def carried(pads: Sequence) -> float:
        return sum(float(listed.get(pad.name, amps)) for pad in pads)

    if over_a_pour:
        return width, clearance, amps
    bridge = min(carried(inside), amps) if away or not outside else min(carried(inside), carried(outside), amps)
    if bridge >= amps - 1e-12 or not inputs or (entry.get("width_min_mm") or {}).get(layer) is None:
        return width, clearance, amps
    needed = float(rules_module.width_for(rules, net, layer, bridge))
    return min(width, max(float(inputs.get("project_width_mm") or 0.0), needed)), clearance, bridge


def width_for_rating(rules: Optional[dict], net: str, layer: str, amps: Optional[float]) -> Optional[float]:
    """HOW WIDE THE COPPER BEHIND AN EXIT IS FOR ITS RATING (A-118; `_width_across`'s own arithmetic, for a layer the
    exit's run changes to and for the proof's check of that run): what `amps` need on `layer` by the rules engine
    (pcbx.rules.width_for), never narrower than the project's own width for the net and never wider than the net's
    own track there; the net's own track where the rating is the whole of the net's current, where there is none, or
    where rules.json holds no inputs for a narrower one. None where rules.json names no width of the net on that
    layer."""
    found = _rule_of(rules, net, layer)
    if found is None:
        return None
    width, _clearance = found
    entry = ((rules or {}).get("nets") or {}).get(net) or {}
    whole = entry.get("amps")
    inputs = (entry.get("width_inputs") or {}).get(layer)
    if amps is None or not whole or float(amps) >= float(whole) - 1e-12 or not inputs \
            or (entry.get("width_min_mm") or {}).get(layer) is None:
        return width
    needed = float(rules_module.width_for(rules, net, layer, float(amps)))
    return min(width, max(float(inputs.get("project_width_mm") or 0.0), needed))


def _layer_for(area: Area, rules: Optional[dict], net: str, pad, signal_layers: Sequence[str]) -> Optional[str]:
    """The layer an exit of a net lies on: the layer of the pad it starts from when the area has it, the plan lets
    signals run there and the net may use it; else the first layer of the area that all three allow."""
    allowed = ((rules or {}).get("nets") or {}).get(net, {}).get("layers_allowed")
    fits = [layer for layer in area.layers if layer in signal_layers and (not allowed or layer in allowed)
            and _rule_of(rules, net, layer) is not None]
    own = [layer for layer in fits if layer in (pad.copper_layers or ())]
    return (own or fits or [None])[0]


def exits_of(board, area: Area, rules: Optional[dict], classes: Optional[dict] = None,
             layer_plan: Optional[dict] = None, edge_clearance_mm: Optional[float] = None,
             closed: Optional[Dict[str, Iterable]] = None, standing: Optional[Dict[str, Iterable]] = None,
             only: Optional[Iterable[str]] = None, fixed: Optional[Sequence[dict]] = None) -> dict:
    """The exits of an area on the board as it stands (see the module text). `rules`: rules.json (the width and the
    clearance of every net per layer, its allowed layers, its currents); `edge_clearance_mm`: the board's
    copper-to-edge clearance (None: the project's own, read from the board's design rules by the caller - 0 here);
    `closed`: {layer: shapes} that no exit may lie in (reservations of other nets); `standing`: {layer: shapes} that
    an exit keeps half the layer's widest exit and its largest clearance away from (pads and holes of other parts,
    rule areas without tracks). `only` with `fixed` (A-109 - some exits are SET AGAIN, the others stay): exits are set
    for the nets of `only` alone, beside the pins of `fixed` (pins of an earlier call) that keep their places - a new
    exit keeps its distance from each of them as from one set in this call; `pins`, `unserved` and `budget` then speak
    of the nets of `only`. AreaError for an area that is none."""
    problems = area.problems(board=board)
    if problems:
        raise AreaError("; ".join(problems))
    plan_layers = {layer.get("name"): layer.get("role") or "signal" for layer in (layer_plan or {}).get("layers") or []}
    signal_layers = [layer for layer in board.copper_layers
                     if plan_layers.get(layer, "signal") in ("signal", "signal_no_fast", "mixed")]
    shape = area.shape()
    outline = board.outline
    ring = LineString(list(shape.exterior.coords))
    length = float(ring.length)
    nets = nets_of(board, area, classes, layer_plan)
    edge = float(edge_clearance_mm or 0.0)
    per_layer: Dict[str, List[dict]] = {}
    asked_of_the_edge: Dict[str, dict] = {}               # net -> what it asked of the edge (its layer, width, current)
    unserved: List[dict] = []
    asked_for = None if only is None else set(only)
    for net, entry in nets.items():
        if entry["kind"] != "outgoing" or (asked_for is not None and net not in asked_for):
            continue
        inside = [pad for pad in entry["inside"] if outline is None or outline.covers(Point(pad.pos))]
        if not inside:
            unserved.append({"net": net, "layer": None, "need_mm": None,
                             "why": "no pad of the area on this net has a place on the board yet"})
            continue
        if entry["outside"]:                              # towards the middle of its pads outside that have a place
            outside = MultiPoint([pad.pos for pad in entry["outside"]]).centroid
            start = min(inside, key=lambda pad: (Point(pad.pos).distance(outside), natural_key(pad.name)))
            crossing = LineString([start.pos, (outside.x, outside.y)]).intersection(ring)
        else:                                             # where it goes has no place yet: the nearest point of the edge
            outside = None
            start = min(inside, key=lambda pad: (ring.distance(Point(pad.pos)), natural_key(pad.name)))
            crossing = None
        layer = _layer_for(area, rules, net, start, signal_layers)
        if layer is None:
            unserved.append({"net": net, "layer": None, "need_mm": None,
                             "why": "no layer of the area that the plan gives to signals is allowed to this net and "
                                    "named for it in rules.json"})
            continue
        # D-076 (A-118): the rating sums EVERY pad of the net that stands in the polygon - a guest's pad is joined by
        # the proof like the area's own (V-002: 3V3 of pw_foc_drive's J3_conn is R3.2 + R4.2, 0.0066 A)
        guests = [pad for pad in entry.get("guests") or [] if pad not in entry["inside"]]
        across = _width_across(rules, net, layer, [*entry["inside"], *guests],
                               [pad for pad in entry["outside"] if pad not in guests], entry["away"],
                               over_a_pour=pour_over(board, area, net))
        width, clearance, carries = across
        points = [] if crossing is None or crossing.is_empty else \
            [point for point in getattr(crossing, "geoms", [crossing]) if point.geom_type == "Point"]
        ideal_point = min(points, key=lambda point: point.distance(Point(start.pos))) if points else \
            ring.interpolate(ring.project(Point(start.pos)))
        partner = min(entry["outside"], key=lambda pad: (Point(pad.pos).distance(ideal_point), natural_key(pad.name))) \
            if entry["outside"] else None
        per_layer.setdefault(layer, []).append({
            "net": net, "ideal": float(ring.project(ideal_point)), "need": width + clearance, "width": width,
            "clearance": clearance, "carries": carries,
            "from": start.name, "to": f"part:{partner.fp.ref}" if partner is not None else None,
            "towards": [round(outside.x, 4), round(outside.y, 4)] if outside is not None else None})
        asked_of_the_edge[net] = per_layer[layer][-1]
    pins: List[dict] = []
    budget: Dict[str, dict] = {}
    corners = list(shape.exterior.coords)
    longest_side = max(math.hypot(bx - ax, by - ay) for (ax, ay), (bx, by) in zip(corners, corners[1:]))
    for layer in [name for name in board.copper_layers if name in per_layer]:
        requests = list(per_layer[layer])
        asked, count = round(sum(entry["need"] for entry in requests), 3), len(requests)
        narrowest = min(entry["need"] for entry in requests)
        beside = [shape for shape in list((closed or {}).get(layer) or ()) + list((standing or {}).get(layer) or ())
                  if shape is not None and not shape.is_empty]
        # THE WIDEST EXITS FIRST, each width with the places ITS OWN reach leaves: a thin exit stands nearer to a pad at
        # the edge than a wide one may, and a wide one that finds no place takes none from the thin ones
        kinds = sorted({(entry["width"], entry["clearance"]) for entry in requests},
                       key=lambda kind: (-(kind[0] + kind[1]), -kind[0]))
        served: List[dict] = []
        # (A-109) the exits that keep their places: each takes its room on the edge like one that is set here
        # (A-112) a pin `by: "bundle"` is COPPER THAT STANDS (pcbx.bundle laid a track to the edge): a new exit beside
        # it is a place pcbx chooses beside copper, and keeps v1's margin beyond the clearance like every such place
        held = [{"slot": float(pin["slot"]), "width": float(pin["width_mm"]), "clearance": float(pin["clearance_mm"]),
                 "margin": MARGIN_MM if pin.get("by") == "bundle" else 0.0}
                for pin in fixed or () if pin["layer"] == layer]
        usable = 0.0
        for width, clearance in kinds:
            members = [entry for entry in requests if (entry["width"], entry["clearance"]) == (width, clearance)]
            # an exit is a place pcbx chooses: like every such place it keeps v1's margin beyond the clearance (the copper
            # of a pad is drawn with chords, a track comes to its exit at an angle - at the bare clearance v1's own exact
            # check refused a track by 0.04 um, esc_rev1 2026-12-07)
            reach = width / 2.0 + clearance + MARGIN_MM
            # THE PLACES WHERE THE MIDDLE OF SUCH AN EXIT MAY LIE: off the corners of the edge (two exits round a corner
            # are nearer to each other than along the edge), off everything it keeps its distance from - what stands at
            # the edge and what the caller closes, grown by its reach (half its track, its clearance, the margin); the
            # board's own edge is kept off by half the track, the edge clearance and the margin in the same way
            shut = corner_room(area, width + clearance) + [_grown(shape, reach) for shape in beside if shape.distance(ring) <= reach]
            own = usable_stretches(area, board.outline, _wider(edge + width / 2.0 + MARGIN_MM), shut)
            usable = sum(end - start for start, end in own)        # in the end: that of the layer's narrowest exits
            # ... and off the exits that are set already: each keeps `_apart` to both sides of its place
            stretches = _without(own, [(entry["slot"], _apart(entry, members[0]) + entry.get("margin", 0.0))
                                       for entry in [*held, *served]], length)
            # what bounds a stretch is grown already: ONE exit stands anywhere in it (only where the ring closes it
            # keeps its `_end`, `_hard`) - the stretch is not asked for the exit's width a second time
            if not any(_span(members[:1], _hard(start, end, length, True)) <= (end - start) + 1e-9 for start, end in stretches):
                longest = max((end - start for start, end in own), default=0.0)
                if width > longest_side + EPS:
                    why = (f"a track of {width:.3f} mm is wider than the longest side of the area's edge "
                           f"({longest_side:.3f} mm): a conductor like that leaves by a region, not by an exit")
                elif longest <= EPS:
                    why = (f"no stretch of the edge lets a track of {width:.3f} mm cross on this layer: half of it and its "
                           f"clearance of {clearance:.3f} mm are kept from the corners, from the board's edge and from what "
                           f"stands at the area's edge, and nothing is left")
                elif not stretches:
                    why = (f"the edge has no room left on this layer for a track of {width:.3f} mm with its clearance of "
                           f"{clearance:.3f} mm beside the wider exits that are set already")
                else:
                    why = (f"what is left of the edge on this layer (the longest stretch: {longest:.3f} mm) lies where the "
                           f"ring of the edge closes, and no track of {width:.3f} mm with its clearance of "
                           f"{clearance:.3f} mm stands there beside the ring's own end")
                unserved.extend({"net": entry["net"], "layer": layer, "need_mm": round(entry["need"], 4),
                                 "room_mm": round(longest, 4), "why": why} for entry in members)
                continue
            fitted, left = assign(members, length, stretches, soft=True)
            served.extend(fitted)
            unserved.extend({"net": entry["net"], "layer": layer, "need_mm": round(entry["need"], 4), "why": entry["why"]}
                            for entry in left)
        budget[layer] = {"usable_mm": round(usable, 3), "asked_mm": asked, "nets": count, "served": len(served)}
        for entry in served:
            at = ring.interpolate(entry["slot"])
            ideal = ring.interpolate(entry["ideal"])
            pins.append({"net": entry["net"], "layer": layer, "at": [round(at.x, 4), round(at.y, 4)],
                         "slot": round(entry["slot"], 4), "width_mm": entry["width"], "clearance_mm": entry["clearance"],
                         "need_mm": round(entry["need"], 4), "current_a": entry["carries"],
                         "kind": "segment" if entry["need"] >= SEGMENT_FROM * narrowest - EPS and entry["need"] > narrowest + EPS else "track",
                         "to": entry["to"], "from": entry["from"], "ideal": [round(ideal.x, 4), round(ideal.y, 4)],
                         "moved_mm": round(entry["moved"], 4)})
    # (A-114) AN EXIT BY REGION: a net the edge has no track for leaves by its own region where one crosses the edge
    by_region: List[dict] = []
    without: List[dict] = []
    for entry in unserved:
        request = asked_of_the_edge.get(entry["net"])
        regions = regions_across(board, area, entry["net"], rules) if request is not None else []
        if not regions:
            without.append(entry)
            continue
        by_region.append(leaves_by({"net": entry["net"], "from": request["from"], "to": request["to"],
                                    "current_a": request["carries"], "need_mm": round(request["need"], 4),
                                    "width_mm": request["width"], "why": entry["why"]}, regions, "outline"))
    unserved = without
    pins.sort(key=lambda entry: (board.copper_layers.index(entry["layer"]), entry["slot"], natural_key(entry["net"])))
    unserved.sort(key=lambda entry: natural_key(entry["net"]))
    by_region.sort(key=lambda entry: natural_key(entry["net"]))
    return {"pins": pins, "unserved": unserved, "by_region": by_region, "budget": budget, "edge_mm": round(length, 4),
            "nets": {net: dict({"kind": entry["kind"], "inside": [pad.name for pad in entry["inside"]],
                                "outside": [pad.name for pad in entry["outside"]], "away": entry["away"]},
                               # (A-118) its pads on parts that are not the area's and stand in the polygon -
                               # the key only where there is one
                               **({"guests": [pad.name for pad in entry["guests"]]} if entry.get("guests") else {}))
                     for net, entry in nets.items()}}


def _edge_stretches(copper, ring: LineString, length: float) -> List[Tuple[float, float]]:
    """The stretches of the ring that lie in `copper`: [(where it begins - mm along the ring -, how long it is)]. A
    stretch that runs through the ring's closing point (0 and `length` are one place) is ONE stretch and begins
    before that point; a ring that lies in the copper all round is [(0, length)]."""
    crossing = copper.intersection(ring)
    if crossing.is_empty:
        return []
    pieces = [piece for piece in getattr(crossing, "geoms", [crossing])
              if piece.geom_type == "LineString" and piece.length > EPS]
    found: List[Tuple[float, float]] = []
    for piece in pieces:
        if piece.length >= length - 1e-6:
            return [(0.0, length)]                        # the whole ring
        first, last = float(ring.project(Point(piece.coords[0]))), float(ring.project(Point(piece.coords[-1])))
        low, high = min(first, last), max(first, last)
        direct = high - low
        if abs(direct - piece.length) <= abs((length - direct) - piece.length):
            found.append((low, high))
        else:                                             # the piece runs through the ring's closing point
            found.append((high, length))
            if low > 1e-9:
                found.append((0.0, low))
    found.sort()
    merged: List[List[float]] = []
    for start, end in found:                              # pieces that meet at a corner of the ring are one stretch
        if merged and start <= merged[-1][1] + 1e-6:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    if len(merged) > 1 and merged[0][0] <= 1e-6 and merged[-1][1] >= length - 1e-6:
        first_stretch = merged.pop(0)                     # ... and so are the two at the ring's closing point
        merged[-1][1] += first_stretch[1] - first_stretch[0]
    return [(start, end - start) for start, end in merged]


def pour_over(board, area: Area, net: str) -> bool:
    """DOES A POUR OF `net` LIE OVER THE AREA (A-118)? A copper zone of the net on a layer the area names whose drawn
    outline covers ground of the polygon. The tracks of such a net in the area are no leaf of it: beside its pour the
    judge reads every one as a mesh at the net's WHOLE current (V-002, measured on pw_foc_drive: 95 of 95 track
    pieces of GND) - an exit of that net is rated and sized for the net, not for the area's own pads."""
    shape = area.shape()
    for zone in getattr(board, "copper_zones", None) or ():
        if zone.net != net or not any(layer in area.layers for layer in zone.layers or ()):
            continue
        outline = zone.outline
        if outline is not None and not outline.is_empty and outline.intersection(shape).area > 1e-6:
            return True
    return False


def regions_across(board, area: Area, net: str, rules: Optional[dict] = None, filled: bool = False) -> List[dict]:
    """THE REGIONS OF A NET THAT CROSS THE AREA'S EDGE (task A-114; the module text): every copper zone of `net` on a
    layer the area names, where its DRAWN OUTLINE crosses the ring of the edge - or, `filled`, where the copper KiCad
    filled it with does (a zone without a fill on that layer crosses nowhere then). One row a zone and layer:
        {"region": the zone's name ("" where it has none), "uuid", "layer",
         "width_mm": the longest stretch of the edge that lies in it - its width where it leaves,
         "edge_mm": all its stretches together, "stretches": how many,
         "at": [x, y] the middle of the longest stretch (a point of the edge, in the region),
         "carries_a": what its stretches carry by the rules engine - pcbx.rules.ipc2152.current_for_width_a with the
                      inputs rules.json holds for the net on that layer, each stretch a conductor of its own; None
                      where rules.json gives the net no such inputs}
    in the board's order of layers, on a layer the widest first. [] where no region of the net crosses."""
    from ..rules import ipc2152
    ring = LineString(list(area.shape().exterior.coords))
    length = float(ring.length)
    inputs = (((rules or {}).get("nets") or {}).get(net) or {}).get("width_inputs") or {}
    order = {layer: index for index, layer in enumerate(board.copper_layers)}
    rows = []
    for zone in board.copper_zones:
        if zone.net != net:
            continue
        for layer in zone.layers or ():
            if layer not in area.layers or layer not in order:
                continue
            copper = zone.fill(layer) if filled else zone.outline
            if copper is None or copper.is_empty:
                continue
            found = _edge_stretches(copper, ring, length)
            if not found:
                continue
            start, extent = max(found, key=lambda stretch: (stretch[1], -stretch[0]))
            at = ring.interpolate((start + extent / 2.0) % length)
            item = inputs.get(layer) or {}
            carries = None
            if item.get("dt_k") and item.get("t_cu_um"):
                carries = round(sum(ipc2152.current_for_width_a(
                    one, float(item["dt_k"]), float(item["t_cu_um"]), float(item.get("board_mm") or 1.6),
                    item.get("plane_area_in2"), item.get("plane_dist_mm"), item.get("mode") or "revised")
                    for _start, one in found), 3)
            rows.append({"region": str(zone.name or ""), "uuid": str(zone.uuid), "layer": layer,
                         "width_mm": round(extent, 4), "edge_mm": round(sum(one for _start, one in found), 4),
                         "stretches": len(found), "at": [round(at.x, 4), round(at.y, 4)], "carries_a": carries})
    rows.sort(key=lambda row: (order[row["layer"]], -row["width_mm"], row["uuid"]))
    return rows


def leaves_by(entry: dict, regions: Sequence[dict], measured_on: str, own_zones: Iterable[str] = ()) -> dict:
    """The record of a net that leaves by its region (`found["by_region"]`): `entry` - {"net", "from", "to",
    "current_a": what crosses the edge carries | None, "need_mm", "width_mm": what a TRACK for it would be, "why": why
    the edge has no track for it} - with its `regions` (`regions_across`), what they carry together by the rules
    engine (`carries_a`; None where none of them says) and whether that is what crosses (`enough`; None where either
    is unknown). `measured_on`: "outline" (as drawn) | "fill" (the copper KiCad filled the regions with).
    `own_zones` (D-060): the uuids of the zones THE RUN ITSELF shaped or changed, as the gate tells them - a region
    the input brought is the designer's copper: where it carries less than what crosses that is SAID (`enough: false`)
    and judged where regions are judged (HR-PWR-01); a region of the run's own carries its current, or the exit
    FAILS (`shaped_by_the_run`, `fails`)."""
    known = [float(region["carries_a"]) for region in regions if region.get("carries_a") is not None]
    carries = round(sum(known), 3) if known else None
    crosses = entry.get("current_a")
    enough = None if carries is None or crosses is None else bool(carries + 1e-9 >= float(crosses))
    own = {str(uuid) for uuid in own_zones or ()}
    shaped = any(str(region.get("uuid")) in own for region in regions)
    return {"net": entry["net"], "from": entry.get("from"), "to": entry.get("to"), "current_a": crosses,
            "need_mm": entry.get("need_mm"), "width_mm": entry.get("width_mm"),
            "regions": [dict(region) for region in regions], "carries_a": carries, "enough": enough,
            "shaped_by_the_run": shaped, "fails": bool(shaped and enough is False),
            "measured_on": measured_on, "why": entry.get("why")}


def for_router(pins: Sequence[dict]) -> List[dict]:
    """The exits as pcbx.route.confined takes them (swarm/INTERFACES.md B.6): one more end of each net, ON the edge."""
    return [{"net": pin["net"], "at": list(pin["at"]), "layer": pin["layer"], "width_mm": pin["width_mm"]} for pin in pins]


def gaps_hold(pins: Sequence[dict], length: float, slack: float = 1e-6) -> List[str]:
    """What is wrong with a set of pins, one sentence each ([] = nothing): two exits of one layer nearer along the
    edge than half of each one's track and the larger of their two clearances (`_apart`). For tests and for the proof's
    own check of what it hands to the router. `slack`: by how much a gap may lack (A-112: an exit's slot is written
    with four digits, a bundle's tip lies where its copper ends - beside a fan the proof asks with 1e-4). Two pins
    that are BOTH `by: "bundle"` are not asked: they are copper that stands, laid through the router's exact check -
    along an edge that turns between them they may be nearer along the edge than `_apart` and still be clear."""
    found = []
    by_layer: Dict[str, List[dict]] = {}
    for pin in pins:
        by_layer.setdefault(pin["layer"], []).append(pin)
    for layer, row in sorted(by_layer.items()):
        row = sorted(row, key=lambda pin: pin["slot"])
        for index, pin in enumerate(row):
            other = row[(index + 1) % len(row)]
            if other is pin:
                continue
            if pin.get("by") == "bundle" and other.get("by") == "bundle":
                continue
            apart = (other["slot"] - pin["slot"]) % length
            needed = _apart({"width": pin["width_mm"], "clearance": pin["clearance_mm"]},
                            {"width": other["width_mm"], "clearance": other["clearance_mm"]})
            if apart < needed - slack:
                found.append(f"{layer}: the exits of {pin['net']} and {other['net']} are {apart:.3f} mm apart along the "
                             f"edge, they need {needed:.3f} mm")
    return found


__all__ = ["GUESTS_SWITCH", "assign", "corner_room", "exits_of", "for_router", "gaps_hold", "guests_of", "leaves_by",
           "nets_of", "plane_nets", "pour_over", "regions_across", "usable_stretches", "width_for_rating"]
