"""
pcbx.bundle - THE BUNDLE ESCAPE: a row of fine-pitch pins leaves as a bundle (task A-110, F1-6; the method:
knowledge/research/areas_and_routability.md section 8, the PERIMETER FAN; decisions D-041, D-043).

    result = bundle.escape(board, ref, rules, design, classes=None, layer_plan=None, scope="leaving", nets=None,
                           vias=True, to_edge=None, reserved=None, apply=True, router=None, context=None)
    pins = bundle.plan(board, ref, rules, design, ...)        # the same geometry, nothing checked, nothing laid

WHY. A QFN or QFP at 0.4 / 0.5 mm pitch with a track and a clearance of 0.2 mm has NO slack between two pins: a
track leaves its pad only straight along the pad's axis, and every bend of a track that is laid first lies in front
of its neighbour's pad. A router that lays one net at a time boxes the row in (the floor: 770 of 3,321 open
connections end `no path` at such a part). A row leaves as a BUNDLE - what fan-out tools call perimeter pitch
expansion, and what river routing proves: an ordered set of wires on one layer, each turning in its turn.

THE FAN, per side of the part (pads at the rim of its pad field; a part that stands at a quarter turn):
  1. THE PINS of the side that are asked for, in their order along the side. The side's middle parts the fan: the
     pins on one side of it turn one way, the others the other way.
  2. THE LAUNCH: every track runs straight along its pad's axis - as wide as its net's track (the registry:
     route.track_width), never wider than its pad - to beyond the pads' outer ends.
  3. THE TURN, THE OUTER TRACK FIRST: a track turns by 45 degrees away from the middle. Two neighbours that turn
     the same way keep their distance iff the outer one turns d = sqrt(2) A - p before the inner one - A: what their
     middles need between them (half of each track and the larger of their two clearances), p: how far their pads
     stand apart. d is computed PER PAIR: a wide pin among narrow ones has its own.
  4. THE NEW PITCH: a track runs on its diagonal until it stands where its TIP has its room, then straight on to the
     tips' line. With `vias` the tips stand a via and a clearance apart and each gets its net's via (route.via_diameter
     / route.via_drill) - an end both outer layers reach, outside the pad row; with `to_edge` (a polygon: an area)
     the tracks run on to its edge at their own pitch, and the tips are the area's exits in the pins' order.
  5. EVERY PIN'S PIECES are tested together by v1's exact check (pcbx.route.core.Router._problems: copper, holes,
     the edge, rule areas, pours) and laid through v1's Transaction, or not at all: a pin whose pattern is not free
     keeps its pad as it is (`unserved`, with the first test that failed) and falls to the router; its neighbours
     keep their own pattern.

WHAT IT IS NOT. It lays no supply and no ground pin unless the caller names their nets (`nets=`): a ground pin on a
pour would get a second way that the judge reads with the net's whole current (BUILDER-B, 2026-12-07). It is not
called from pcbx.fanout.fan_out, which promises copper UNDER the body: the caller runs fan_out first and hands this
call the nets of its `unserved` pins. A tip never ends on nothing: on its via, or on the polygon's edge.

    result = {"ref", "footprint", "verdict": "outward", "mode": "bundle", "scope", "pins": pins asked for,
              "served": ["U1.5", ...],
              "stubs": [{"pad", "net", "layer", "points": [[x, y], ...], "width_mm", "uuids": [...]}],
              "vias": [{"pad", "net", "at": [x, y], "diameter_mm", "drill_mm", "needs": "layer_change",
                        "outward": True, "uuid"}],
              "tips": [{"pad", "net", "at": [x, y], "layer", "ends": "via" | "edge"}],
              "kept": [{"pad", "net", "why"}],          pins that have copper already: nothing is added
              "unserved": [{"pad", "net", "reason", "first_failed": {"test", "by", "at"}}],
              "sides": {side: {"pins", "served", "launch_mm", "depth_mm", "pitch_mm": [the pads', the tips']}},
              "values": [{"nets": [...], "track_width", "clearance", "via": [diameter, drill] | None,
                          "why": [the registry's reasons]}],
              "order_kept": True}

Deterministic: geometry and counts, no search and no clock - the same board gives the same copper. Copper is laid
through the board model: `board.undo(mark)` takes it back, `apply=False` does that itself. Behind the switch
V2-BUNDLE-ESCAPE (pcbx.improve).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, Point, Polygon

from . import improve, params

SWITCH = "V2-BUNDLE-ESCAPE"
SIDES = ("left", "bottom", "right", "top")            # the order the sides are laid in (pcbx.fanout.inward's)
TOWARDS = {"left": (-1.0, 0.0), "right": (1.0, 0.0), "top": (0.0, -1.0), "bottom": (0.0, 1.0)}
RIM_MM = 0.02                     # a pad whose box lies this near to the box of the pad field stands at its rim
#                                   (v1's reading: pcbx.place.placer.ways_out)
SUPPLY_CLASSES = ("power_rail", "high_current", "gnd")
TOUCH = 1e-6
DIGITS = 6                        # KiCad's nanometre
Pt = Tuple[float, float]


class BundleError(ValueError):
    """An input that is not well formed."""


class SwitchOff(RuntimeError):
    """The bundle escape is asked for while its switch is off."""


def _across(direction: Pt) -> Pt:
    """The axis along a side whose pads leave towards `direction`."""
    return (0.0, 1.0) if direction[0] else (1.0, 0.0)


def rows(board, footprint) -> Dict[str, List[dict]]:
    """The pads at the rim of the part's pad field, per side, in their order along the side:
    {side: [{"pad", "at": its centre, "lateral": its place along the side, "out": its place along the way out,
             "end": from its centre to its outer end, "wide": its size across the way out}]}.
    {} for a part that stands at an angle other than a quarter turn (its rows do not run along the grid)."""
    if abs(((float(footprint.rot) + 45.0) % 90.0) - 45.0) > 1e-6:
        return {}
    layer = board.copper_layers[0] if footprint.side == "F" else board.copper_layers[-1]
    field = []
    for pad in footprint.pads:
        if layer in (pad.copper_layers or ()):
            shape = pad.polygon(layer)
            if shape is not None and not shape.is_empty:
                field.append((pad, shape))
    if not field:
        return {}
    x0 = min(shape.bounds[0] for _pad, shape in field)
    y0 = min(shape.bounds[1] for _pad, shape in field)
    x1 = max(shape.bounds[2] for _pad, shape in field)
    y1 = max(shape.bounds[3] for _pad, shape in field)
    found: Dict[str, List[dict]] = {}
    for pad, shape in field:
        bx0, by0, bx1, by1 = shape.bounds
        wide, high = bx1 - bx0, by1 - by0
        at_rim = [name for name, gap in (("left", bx0 - x0), ("right", x1 - bx1), ("top", by0 - y0), ("bottom", y1 - by1))
                  if gap <= RIM_MM]
        if not at_rim:
            continue                                          # inside the field: an exposed pad, an inner ball
        if len(at_rim) > 1:                                   # a corner of the field: the pad leaves along its own length
            at_rim = [name for name in at_rim if (name in ("left", "right")) == (wide >= high)] or at_rim
        side = at_rim[0]
        direction = TOWARDS[side]
        along = _across(direction)
        x, y = float(pad.pos[0]), float(pad.pos[1])
        outer = {"left": x - bx0, "right": bx1 - x, "top": y - by0, "bottom": by1 - y}[side]
        found.setdefault(side, []).append({
            "pad": pad, "at": (x, y), "layer": layer, "lateral": x * along[0] + y * along[1],
            "out": x * direction[0] + y * direction[1], "end": float(outer), "wide": float(high if direction[0] else wide)})
    for members in found.values():
        members.sort(key=lambda entry: (entry["lateral"], entry["pad"].name))
    return found


def _value(context, router, key: str, net: str, layer: Optional[str] = None):
    """(the value, why) of a registry key for a net - the router's own reading where the registry has no row."""
    try:
        record = params.resolve(key, context, net=net, layer=layer) if layer is not None else params.resolve(key, context, net=net)
        return record.value, f"{key}: {record.reason}"
    except Exception as error:                                # a net rules.json does not know: the project's net class
        own = router.parameters(net) if router is not None else None
        if own is None:
            raise BundleError(f"{net}: {key} is not known ({type(error).__name__}: {str(error)[:120]})") from error
        fallback = {"route.track_width": min(own["widths"]), "route.clearance": own["clearance"],
                    "route.via_diameter": own["via"][0], "route.via_drill": own["via"][1]}[key]
        return fallback, f"{key}: the project's own net class (rules.json has no row for the net)"


def _supply(rules: Optional[dict], classes: Optional[dict]) -> set:
    """The supply and ground nets: the classifier's word, and rules.json's."""
    supply = set((classes or {}).get("supply_nets") or []) | set((classes or {}).get("ground_nets") or [])
    for known in ((classes or {}).get("nets") or {}, (rules or {}).get("nets") or {}):
        supply |= {net for net, entry in known.items() if isinstance(entry, dict) and entry.get("class") in SUPPLY_CLASSES}
    return supply


def _wanted(board, rules: dict, classes: Optional[dict], footprint, scope: str, nets: Optional[Sequence[str]]) -> set:
    """The nets whose pins are asked for: `nets` exactly; else (`leaving`) every signal net with a pad on another
    part - no supply and no ground net."""
    if nets is not None:
        return set(nets)
    if scope != "leaving":
        raise BundleError(f"scope is 'leaving' (or name the nets), not {scope!r}")
    supply = _supply(rules, classes)
    return {net for net, pads in board.net_pads().items()
            if net and net not in supply and any(pad.fp is not footprint for pad in pads)
            and any(pad.fp is footprint for pad in pads)}


def of_a_block(board, footprint, block: dict, rules: Optional[dict], classes: Optional[dict]) -> Tuple[List[str], List[str]]:
    """The signal nets on the pins of a block's anchor, parted as a placer needs them: (those that LEAVE the block -
    a pad on a part that is not the block's: they get the bundle -, those that STAY in it - every other pad on a
    part of the block: a crystal, a series resistor, a load capacitor stands right at its pin, and the pin keeps its
    straight lane). No supply and no ground net; a pin alone on its net is neither."""
    own = set(block.get("parts") or [])
    supply = _supply(rules, classes)
    leaving, staying = [], []
    for net, pads in board.net_pads().items():
        if not net or net in supply or not any(pad.fp is footprint for pad in pads):
            continue
        others = [pad for pad in pads if pad.fp is not footprint]
        if not others:
            continue
        (leaving if any(pad.fp.ref not in own for pad in others) else staying).append(net)
    return sorted(leaving), sorted(staying)


def _band(row: List[dict], staying: set, supply: set) -> Optional[Tuple[float, float]]:
    """Where the fan of a side parts: the span of the LARGEST run of pins that stay - neighbours along the side's rim,
    supply pins and pins without a net between them counted in (the capacitor of a supply pin beside a crystal
    stands in the same gap). Runs of the same size: the one nearest to the side's middle. None: no pin of the side
    stays - the fan parts at the side's middle."""
    runs, current = [], []
    for entry in row:
        net = entry["pad"].net
        if net and net in staying:
            current.append(entry)
        elif current and (not net or net in supply):
            current.append(entry)
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    best = None
    middle = (row[0]["lateral"] + row[-1]["lateral"]) / 2.0
    for run in runs:
        stays = [entry for entry in run if entry["pad"].net and entry["pad"].net in staying]
        span = (min(entry["lateral"] for entry in stays), max(entry["lateral"] for entry in stays))
        key = (-len(stays), abs((span[0] + span[1]) / 2.0 - middle), span[0])
        if best is None or key < best[0]:
            best = (key, span)
    return best[1] if best else None


def _point(entry: dict, direction: Pt, out: float, lateral: float) -> Pt:
    """The point `out` along the way out and at `lateral` along the side, as board coordinates."""
    along = _across(direction)
    return (round(direction[0] * out + along[0] * lateral, DIGITS) + 0.0, round(direction[1] * out + along[1] * lateral, DIGITS) + 0.0)


def _fan(members: List[dict], row: List[dict], direction: Pt, vias: bool, hole_to_hole: float,
         band: Optional[Tuple[float, float]] = None) -> dict:
    """The fan of one side. `members`: the pins asked for, in their order along the side, each with `width`,
    `clearance` and `via` (diameter, drill) | None; `row`: every pad at that side's rim. `band`: (from, to) along
    the side - where the pins stand that STAY (a crystal's two pins, the pins of a series resistor: their part sits
    right in front of them): the fan parts THERE instead of at the side's middle, the pins on either side of the
    band turn away from it, and the first tip on each side keeps a tip's room from a track in the nearest lane of
    the band - nothing of the bundle crosses in front of a pin that stays. Sets every member's `target` (where its
    tip stands along the side), `bend` (how far out it turns; None: it runs straight) and `tip_out`;
    -> {"launch_mm", "depth_mm", "pitch_mm"}."""
    def room(first: dict, second: dict) -> float:             # what the TIPS of two neighbours need between their middles
        tracks = first["width"] / 2.0 + second["width"] / 2.0 + max(first["clearance"], second["clearance"])
        if not vias:
            return tracks
        lands = first["via"][0] / 2.0 + second["via"][0] / 2.0 + max(first["clearance"], second["clearance"])
        holes = first["via"][1] / 2.0 + second["via"][1] / 2.0 + hole_to_hole
        return max(tracks, lands, holes)

    def apart(first: dict, second: dict) -> float:            # what two TRACKS need between their middles
        return first["width"] / 2.0 + second["width"] / 2.0 + max(first["clearance"], second["clearance"])

    if band is None:
        middle = (row[0]["lateral"] + row[-1]["lateral"]) / 2.0
    else:
        middle = (band[0] + band[1]) / 2.0
    lower = [entry for entry in reversed(members) if entry["lateral"] < middle - TOUCH]        # from the middle outwards
    upper = [entry for entry in members if entry["lateral"] >= middle - TOUCH]
    # 4. where the tips stand: at least their pads' own place, at least their room from the tip before them
    if band is not None:
        for half, edge, sign in ((lower, band[0], -1.0), (upper, band[1], 1.0)):
            if half and (half[0]["lateral"] - edge) * sign > TOUCH:       # (a member INSIDE the band runs straight)
                first = half[0]
                guard = first["width"] / 2.0 + first["clearance"] + (first["via"][0] if vias else first["width"]) / 2.0
                reach = edge + sign * guard
                first["target"] = max(first["lateral"], reach) if sign > 0 else min(first["lateral"], reach)
    if lower and upper:
        lower[0].setdefault("target", lower[0]["lateral"])
        upper[0].setdefault("target", upper[0]["lateral"])
        lack = max(0.0, room(lower[0], upper[0]) - (upper[0]["target"] - lower[0]["target"]))
        lower[0]["target"], upper[0]["target"] = lower[0]["target"] - lack / 2.0, upper[0]["target"] + lack / 2.0
    for half, sign in ((lower, -1.0), (upper, 1.0)):
        for index, entry in enumerate(half):
            if index == 0:
                entry.setdefault("target", entry["lateral"])
                continue
            before = half[index - 1]
            reach = before["target"] + sign * room(before, entry)
            entry["target"] = max(entry["lateral"], reach) if sign > 0 else min(entry["lateral"], reach)
    # 2. the launch: beyond the outer ends of the side's pads by the largest clearance and a track
    rim = max(entry["out"] + entry["end"] for entry in row)
    launch = rim + max(entry["clearance"] for entry in members) + max(entry["width"] for entry in members)
    # 3. the turn, the outer track first: per pair d = sqrt(2) A - p
    for half in (lower, upper):
        for index in range(len(half) - 1, -1, -1):
            entry = half[index]
            shift = abs(entry["target"] - entry["lateral"])
            entry["shift"] = shift
            if shift <= TOUCH:
                entry["bend"] = None
                continue
            outer = half[index + 1] if index + 1 < len(half) else None
            if outer is None or outer["bend"] is None:
                entry["bend"] = launch
            else:
                before = math.sqrt(2.0) * apart(entry, outer) - abs(outer["lateral"] - entry["lateral"])
                entry["bend"] = outer["bend"] + max(before, 0.0)
    ends = [entry["bend"] + entry["shift"] for entry in members if entry["bend"] is not None]
    depth = max(ends) if ends else launch
    if vias:
        depth += max(entry["via"][0] for entry in members) / 2.0
    for entry in members:
        entry["tip_out"] = depth
    pitch_before = min((abs(second["lateral"] - first["lateral"]) for first, second in zip(members, members[1:])), default=None)
    pitch_after = min((abs(second["target"] - first["target"]) for first, second in zip(members, members[1:])), default=None)
    return {"launch_mm": round(launch - rim, 4), "depth_mm": round(depth - rim, 4),
            "pitch_mm": [None if pitch_before is None else round(pitch_before, 4),
                         None if pitch_after is None else round(pitch_after, 4)]}


def _stagger(members: List[dict], row: List[dict], context, router) -> Optional[float]:
    """HOW MUCH THE ROW LACKS FOR A FREE TURN: the largest d = sqrt(2) A - p over the neighbours of the side's rim of
    which one is a member - A: what the middles of their two tracks need between them, p: how far the two pads stand
    apart. d > 0: a track that turns in front of its neighbour's pad lies in that neighbour's way - the outer one must
    turn first, the row leaves as a BUNDLE. d <= 0: every track of the row may turn where it likes (0.65 mm pitch
    with 0.2 / 0.2 mm). A neighbour that is no member (a supply pin) counts with its own net's track. None: no
    member has a neighbour with a net."""
    own = {id(entry["pad"]): (entry["width"], entry["clearance"]) for entry in members}

    def track_of(entry: dict, beside: Tuple[float, float]) -> Tuple[float, float]:
        if id(entry["pad"]) in own:
            return own[id(entry["pad"])]
        try:
            width, _why = _value(context, router, "route.track_width", entry["pad"].net, entry["layer"])
            clearance, _why = _value(context, router, "route.clearance", entry["pad"].net)
            return min(float(width), entry["wide"]), float(clearance)
        except Exception:                                     # a net without a row anywhere: as wide as its neighbour's
            return beside

    lack = None
    with_a_net = [entry for entry in row if entry["pad"].net]
    for first, second in zip(with_a_net, with_a_net[1:]):
        mine = [entry for entry in (first, second) if id(entry["pad"]) in own]
        pitch = abs(second["lateral"] - first["lateral"])
        if not mine or pitch <= TOUCH:
            continue
        beside = own[id(mine[0]["pad"])]
        a, b = track_of(first, beside), track_of(second, beside)
        need = math.sqrt(2.0) * (a[0] / 2.0 + b[0] / 2.0 + max(a[1], b[1])) - pitch
        lack = need if lack is None else max(lack, need)
    return lack


def plan(board, ref: str, rules: Optional[dict], design, classes: Optional[dict] = None, layer_plan: Optional[dict] = None,
         scope: str = "leaving", nets: Optional[Sequence[str]] = None, vias: bool = True, to_edge=None, router=None,
         context=None, only_tight: bool = False, stay: Optional[Sequence[str]] = None) -> dict:
    """The fan of the part `ref` as geometry: nothing is checked, nothing is laid (what a placer keeps free BEFORE the
    block's own parts are placed, and what `escape` lays). `only_tight`: a side whose pads leave a track room to turn
    beside its neighbour gets no fan (`_stagger`; its pins are `skipped`) - the placer's reading: it lays a bundle
    where a row would be boxed in, not at every part. -> {"pins": [{"pad", "net", "side", "layer", "width",
    "clearance", "via": (diameter, drill) | None, "points": [the track's corners, from the pad's centre to its tip],
    "tip": (x, y), "ends": "via" | "edge" | None (the fan reaches over the edge: no tip), "also": [pads of the same
    net on the same place]}], "sides": {side: {..., "stagger_mm"}}, "skipped": [{"pad", "net", "why"}], "values"}."""
    rules = rules if rules is not None else {"nets": {}}
    footprint = board.fp(ref)
    if context is None:
        context = params.Context(board=board, rules=rules, classes=classes, layer_plan=layer_plan)
    if vias and to_edge is not None:
        raise BundleError("a fan ends on vias OR on a polygon's edge: give `to_edge` with vias=False")
    if not vias and to_edge is None:
        raise BundleError("a tip never ends on nothing: vias=True, or to_edge=<the polygon whose edge the tracks run to>")
    staying = set(stay or ())
    supply = _supply(rules, classes)
    wanted = _wanted(board, rules, classes, footprint, scope, nets) - staying
    edge = None
    if to_edge is not None:
        edge = to_edge if hasattr(to_edge, "exterior") else Polygon(to_edge)
    hole_to_hole = float((getattr(design, "board", None) or {}).get("hole_to_hole") or 0.0) if design is not None else 0.0
    found = rows(board, footprint)
    pins: List[dict] = []
    sides: Dict[str, dict] = {}
    skipped: List[dict] = []
    reasons: Dict[tuple, dict] = {}
    for side in SIDES:
        row = found.get(side) or []
        direction = TOWARDS[side]
        members = []
        for entry in row:
            pad = entry["pad"]
            if not pad.net or pad.net not in wanted:
                continue
            if members and members[-1]["net"] == pad.net and abs(entry["lateral"] - members[-1]["lateral"]) <= TOUCH \
                    and abs(entry["out"] - members[-1]["out"]) <= TOUCH:
                members[-1].setdefault("also", []).append(pad.name)   # two pads of one net on one place (a USB-C
                continue                                              # receptacle's A1 / B12): ONE way out
            layer = entry["layer"]
            width, why_width = _value(context, router, "route.track_width", pad.net, layer)
            clearance, why_clearance = _value(context, router, "route.clearance", pad.net)
            width = min(float(width), entry["wide"])              # never wider than its pad
            via = None
            why = [why_width, why_clearance]
            if vias:
                diameter, why_diameter = _value(context, router, "route.via_diameter", pad.net)
                drill, why_drill = _value(context, router, "route.via_drill", pad.net)
                via = (float(diameter), float(drill))
                why += [why_diameter, why_drill]
            key = (round(width, DIGITS), round(float(clearance), DIGITS), via)
            reasons.setdefault(key, {"nets": [], "track_width": key[0], "clearance": key[1],
                                     "via": list(via) if via else None, "why": why})["nets"].append(pad.net)
            members.append(dict(entry, net=pad.net, width=float(width), clearance=float(clearance), via=via, side=side))
        if not members:
            continue
        lack = _stagger(members, row, context, router)
        if only_tight and not (lack is not None and lack > TOUCH):
            # the pads of this side stand far enough apart for a track to turn beside its neighbour: a router that
            # lays one net at a time does not box such a row in, and a via per pin would only cost ground
            for entry in members:
                skipped.append({"pad": entry["pad"].name, "net": entry["net"],
                                "why": "its row has room for a track to turn beside its neighbour: it needs no bundle"})
            continue
        band = _band(row, staying, supply) if staying else None
        sides[side] = dict(_fan(members, row, direction, vias, hole_to_hole, band=band), pins=len(members),
                           stagger_mm=None if lack is None else round(lack, 4),
                           parts_at=None if band is None else [round(band[0], 4), round(band[1], 4)],
                           stays=[entry["pad"].name for entry in row if entry["pad"].net and entry["pad"].net in staying])
        for entry in members:
            start = entry["at"]
            points: List[Pt] = [start]
            if entry["bend"] is not None:
                points.append(_point(entry, direction, entry["bend"], entry["lateral"]))
                points.append(_point(entry, direction, entry["bend"] + entry["shift"], entry["target"]))
            last = _point(entry, direction, entry["tip_out"], entry["target"])
            tip, ends = last, "via"
            if edge is not None:
                tip, ends = _to_the_edge(points[-1], direction, edge), "edge"
                if tip is None:
                    ends = None
                    skipped.append({"pad": entry["pad"].name, "net": entry["net"],
                                    "why": "the fan reaches over the polygon's edge before its track runs straight again"})
            if tip is not None and math.hypot(tip[0] - points[-1][0], tip[1] - points[-1][1]) > TOUCH:
                points.append(tip)
            pins.append({"pad": entry["pad"], "net": entry["net"], "side": side, "layer": entry["layer"],
                         "width": entry["width"], "clearance": entry["clearance"], "via": entry["via"],
                         "points": points, "tip": tip, "ends": ends, "lateral": entry["lateral"], "target": entry["target"],
                         "also": list(entry.get("also") or [])})
    values = [dict(entry, nets=sorted(set(entry["nets"]))) for _key, entry in sorted(reasons.items(), key=lambda item: str(item[0]))]
    return {"pins": pins, "sides": sides, "skipped": skipped, "values": values, "wanted": wanted, "footprint": footprint}


def has_copper(board, pad, tracks: Optional[Sequence[object]] = None) -> bool:
    """Does a track of the pad's net end on the pad already, on a layer the pad has copper on? (`tracks`: the
    tracks of that net when the caller has them sorted.) Such a pin has left: no bundle is planned or laid for it."""
    copper = pad.polygon()
    for track in (tracks if tracks is not None else board.tracks):
        if track.net == pad.net and track.layer in (pad.copper_layers or ()) \
                and min(copper.distance(Point(track.start)), copper.distance(Point(track.end))) <= TOUCH:
            return True
    return False


def _to_the_edge(start: Pt, direction: Pt, edge) -> Optional[Pt]:
    """Where the straight way on from `start` meets the polygon's edge; None where `start` lies outside it."""
    if not edge.buffer(TOUCH).covers(Point(start)):
        return None
    x0, y0, x1, y1 = edge.bounds
    far = (x1 - x0) + (y1 - y0) + 1.0
    ray = LineString([start, (start[0] + direction[0] * far, start[1] + direction[1] * far)])
    crossing = ray.intersection(edge.exterior)
    if crossing.is_empty:
        return None
    points = [point for part in getattr(crossing, "geoms", [crossing]) for point in part.coords]
    nearest = min(points, key=lambda point: math.hypot(point[0] - start[0], point[1] - start[1]))
    return (round(float(nearest[0]), 4) + 0.0, round(float(nearest[1]), 4) + 0.0)


def _pieces(pin: dict) -> List[dict]:
    """The candidates of one pin as v1's exact check and Transaction take them: its track pieces, then its via."""
    found = []
    for first, second in zip(pin["points"], pin["points"][1:]):
        if math.hypot(second[0] - first[0], second[1] - first[1]) > TOUCH:
            found.append({"kind": "track", "net": pin["net"], "layer": pin["layer"], "start": tuple(first), "end": tuple(second),
                          "width": pin["width"]})
    if pin["ends"] == "via":
        found.append({"kind": "via", "net": pin["net"], "at": tuple(pin["tip"]), "size": pin["via"][0], "drill": pin["via"][1]})
    return found


def _router_for(board, design, rules: dict, layer_plan: Optional[dict]):
    """v1's Router on this board, with its pours guarded (copper that would cut a pad off its pour is refused)."""
    from .route import power as power_module
    from .route.core import Router
    router = Router(board, design, rules_json=rules, plan=layer_plan)
    router.guards = [power_module.Pours(router)]
    return router


def _take_back(board, mark: int, router, laid: Sequence[object], own_router: bool) -> None:
    """Undo what this call laid: on the board, and - where the router is the caller's - in its index and fields."""
    board.undo(mark)
    if own_router or not laid:
        return
    for item in laid:
        router.exact.remove(item)
        if router.connectivity is not None and hasattr(router.connectivity, "remove"):
            router.connectivity.remove(item)
    wrote = {id(item) for item in laid}
    router.laid[:] = [item for item in router.laid if id(item) not in wrote]
    router.fields.rebuild()


def escape(board, ref: str, rules: Optional[dict], design, classes: Optional[dict] = None, layer_plan: Optional[dict] = None,
           scope: str = "leaving", nets: Optional[Sequence[str]] = None, vias: bool = True, to_edge=None, reserved=None,
           apply: bool = True, router=None, context=None, only_tight: bool = False, stay: Optional[Sequence[str]] = None) -> dict:
    """The bundle escape of one part (module text). Raises SwitchOff while V2-BUNDLE-ESCAPE is off, BundleError for
    an input that is not well formed, pcbx.board.BoardError for a reference the board does not have."""
    if not improve.on(SWITCH):
        raise SwitchOff(f"pcbx.bundle is behind the switch {SWITCH}: it is off (PCBX_TRY={SWITCH} turns it on for a run)")
    from .route.core import Transaction
    rules = rules if rules is not None else {"nets": {}}
    rules.setdefault("nets", {})
    mark = board.mark()
    own_router = router is None
    if own_router:
        router = _router_for(board, design, rules, layer_plan)
    drawn = plan(board, ref, rules, design, classes=classes, layer_plan=layer_plan, scope=scope, nets=nets, vias=vias,
                 to_edge=to_edge, router=router, context=context, only_tight=only_tight, stay=stay)
    footprint = drawn["footprint"]
    shut = [shape if hasattr(shape, "distance") else Polygon(shape) for shape in (reserved or [])]
    tests = {}
    watch = None
    try:                                                      # BUILDER-B's names for a failed test, and its plane watch
        from .fanout import inward as inward_module
        tests = dict(getattr(inward_module, "TESTS", {}) or {})
        planes = getattr(inward_module, "Planes", None) or getattr(inward_module, "_Planes", None)
        watch = planes(router, footprint) if planes is not None else None
    except Exception:                                         # a tree without it: the raw names, no plane watch
        tests, watch = {}, None
    result = {"ref": ref, "footprint": str(getattr(footprint, "lib_id", "") or ""), "verdict": "outward", "mode": "bundle",
              "scope": "nets" if nets is not None else scope, "pins": len(drawn["pins"]), "served": [], "stubs": [], "vias": [],
              "tips": [], "kept": [], "unserved": [],
              "sides": {side: dict(entry, served=0) for side, entry in drawn["sides"].items()},
              "values": drawn["values"], "order_kept": True}
    tracks_of: Dict[str, List[object]] = {}
    for track in board.tracks:
        tracks_of.setdefault(track.net, []).append(track)
    laid: List[object] = []
    for pin in drawn["pins"]:
        pad, net = pin["pad"], pin["net"]
        at = [round(float(pad.pos[0]), 4), round(float(pad.pos[1]), 4)]
        if has_copper(board, pad, tracks_of.get(net, [])):
            result["kept"].append({"pad": pad.name, "net": net, "why": "the pad has a track already: nothing is added"})
            continue
        if pin["ends"] is None:
            result["unserved"].append({"pad": pad.name, "net": net, "reason": "the fan reaches over the polygon's edge",
                                       "first_failed": {"test": "no_room", "by": "the polygon's edge", "at": at}})
            continue
        pieces = _pieces(pin)
        failed = None
        for piece in pieces:
            body = Point(piece["at"]).buffer(piece["size"] / 2.0) if piece["kind"] == "via" else \
                LineString([piece["start"], piece["end"]]).buffer(piece["width"] / 2.0)
            if any(body.intersects(polygon) for polygon in shut):
                where = piece["at"] if piece["kind"] == "via" else piece["end"]
                failed = {"test": "reserved", "by": "a reserved place", "at": [round(where[0], 4), round(where[1], 4)]}
                break
        if failed is None and watch is not None and pin["ends"] == "via":
            try:
                cut = watch.cuts(net, tuple(pin["tip"]), pin["via"][0])
            except Exception:                                 # the watch could not be asked: the exact check decides alone
                cut = None
            if cut:
                failed = {"test": "plane_web", "by": str(cut if isinstance(cut, str) else "a plane's last web"),
                          "at": [round(pin["tip"][0], 4), round(pin["tip"][1], 4)]}
        if failed is None:
            problems = router._problems([dict(piece) for piece in pieces])
            if problems:
                first = problems[0]
                where = first.get("at") or pad.pos
                failed = {"test": tests.get(first.get("type"), str(first.get("type"))),
                          "by": str(first.get("other") or first.get("type")),
                          "at": [round(float(where[0]), 4), round(float(where[1]), 4)]}
        if failed is not None:
            result["unserved"].append({"pad": pad.name, "net": net,
                                       "reason": f"its way out as a bundle is not free: {failed['test']} by {failed['by']}",
                                       "first_failed": failed})
            continue
        transaction = Transaction(router)
        items = list(transaction.lay([dict(piece) for piece in pieces]))
        transaction.commit()
        laid.extend(items)
        tracks = [item for item in items if type(item).__name__ == "Track"]
        via_item = next((item for item in items if type(item).__name__ == "Via"), None)
        result["served"].append(pad.name)
        result["sides"][pin["side"]]["served"] += 1
        result["stubs"].append({"pad": pad.name, "net": net, "layer": pin["layer"],
                                "points": [[round(point[0], DIGITS), round(point[1], DIGITS)] for point in pin["points"]],
                                "width_mm": pin["width"], "uuids": [item.uuid for item in tracks],
                                "also": list(pin.get("also") or [])})
        if pin["ends"] == "via":
            result["vias"].append({"pad": pad.name, "net": net, "at": [pin["tip"][0], pin["tip"][1]],
                                   "diameter_mm": pin["via"][0], "drill_mm": pin["via"][1], "needs": "layer_change",
                                   "outward": True, "uuid": via_item.uuid if via_item is not None else None})
        result["tips"].append({"pad": pad.name, "net": net, "at": [pin["tip"][0], pin["tip"][1]], "layer": pin["layer"],
                               "ends": pin["ends"]})
    # the order along every side is the pads' own: no two tracks of a side cross (said, and checked on what was drawn)
    for side in drawn["sides"]:
        row = [pin for pin in drawn["pins"] if pin["side"] == side]
        targets = [pin["target"] for pin in row]
        if any(second < first - TOUCH for first, second in zip(targets, targets[1:])):
            result["order_kept"] = False
    for entry in drawn["skipped"]:
        if "needs no bundle" in entry["why"]:                 # `only_tight`: nothing failed - its pad stays as it is
            result["kept"].append({"pad": entry["pad"], "net": entry["net"], "why": entry["why"]})
        elif not any(row["pad"] == entry["pad"] for row in result["unserved"]):
            result["unserved"].append({"pad": entry["pad"], "net": entry["net"], "reason": entry["why"],
                                       "first_failed": {"test": "no_room", "by": "the polygon's edge", "at": None}})
    if not apply:
        _take_back(board, mark, router, laid, own_router)
    return result


def standing(project, classes: dict, rules: dict, layer_plan: dict, blocks: dict, *, work_dir, log=None) -> Optional[dict]:
    """THE BUNDLES OF THE ANCHORS AS THEY STAND ON A BOARD - pcbx.place.run calls it on the PLACED board, before the
    last stage: every block anchor with a tight row gets the pieces its pins do not have - a pin that has copper is
    left alone, so what the block's own routing took stays what it is, and a pin that lost its way out there (nobody
    took its via: pcbx.place.bundled, 3.) gets it again. The nets that leave the anchor's block get the bundle, the
    pins of those that stay in it keep their lanes (`of_a_block`). `project`: the run's working copy - ITS BOARD FILE
    IS WRITTEN AGAIN with the copper, and only where something was laid.
    -> {"parts": [the result of `escape` per part], "tracks": [uuid], "vias": [uuid]} or None."""
    if not improve.on(SWITCH):
        return None
    from pathlib import Path
    import shutil
    from . import kicad
    from .board import Board
    from .project import Project

    def say(text: str) -> None:
        if log is not None:
            log(text)

    here = Project.open(project.pcb_path)                      # a board of its own: nothing is left behind where no fan is laid
    board = here.board()
    design = here.rules()
    outline = board.outline
    before = {item.uuid for item in list(board.tracks) + list(board.vias)}
    parts = []
    router = None
    for block in (blocks or {}).get("blocks") or []:
        anchor = block.get("anchor")
        footprint = next((fp for fp in board.footprints if fp.ref == anchor), None)
        if footprint is None or outline is None or not outline.covers(Point(footprint.x, footprint.y)):
            continue                                          # no such part, or it has no place yet: the loop's turn
        leaving, staying = of_a_block(board, footprint, block, rules, classes)
        drawn = plan(board, anchor, rules, design, classes=classes, layer_plan=layer_plan, nets=leaving, stay=staying,
                     only_tight=True)
        if not [pin for pin in drawn["pins"] if pin["ends"] is not None and not has_copper(board, pin["pad"])]:
            continue                                          # no row of it would be boxed in - or every pin has left
        if router is None:
            router = _router_for(board, design, rules, layer_plan)
        result = escape(board, anchor, rules, design, classes=classes, layer_plan=layer_plan, nets=leaving, stay=staying,
                        router=router, only_tight=True)
        parts.append(result)
        pitches = ", ".join(f"{side} {entry['pitch_mm'][0]:g} -> {entry['pitch_mm'][1]:g} mm"
                            for side, entry in result["sides"].items()
                            if entry["pitch_mm"][0] is not None and entry["pitch_mm"][1] is not None)
        left = ", ".join(row["pad"] for row in result["unserved"][:8])
        say(f"bundle escape: {anchor} ({block.get('id')}) - {len(result['served'])} of {result['pins']} pins whose nets leave "
            f"the block get their way out as a bundle (a track straight out of the pad, turned in order, a via at its tip: "
            f"pitch {pitches}); {len(result['kept'])} have copper already; {len(result['unserved'])} are left to the router"
            + (f" ({left})" if left else ""))
    if not any(result["served"] for result in parts):
        return None
    folder = Path(work_dir)
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    kicad.copy_project_context(project.dir, folder, project.name)
    written = board.save(folder / project.pcb_path.name)
    after = Board.load(written)
    tracks = [item.uuid for item in after.tracks if item.uuid not in before]
    vias = [item.uuid for item in after.vias if item.uuid not in before]
    shutil.copyfile(written, project.pcb_path)                # the working copy holds the fans now
    return {"parts": parts, "tracks": tracks, "vias": vias}


def items_on(board, results: Sequence[dict]) -> Dict[str, List[str]]:
    """The copper of bundles AS IT STANDS ON `board` - a later file of the same run, whose items carry other uuids
    than the board each bundle was laid on (a block's copper is laid again on the placer's board, KiCad writes the
    file): every track that is a piece of a stub of `results` (same net, layer and ends) and every via on a tip
    (same net and place). What the router took off meanwhile is simply not found. -> {"tracks": [uuid], "vias":
    [uuid]} - the WAYS OUT a route stage may sweep when nobody took them (pcbx.route.run.lay, `ways_out`)."""
    def key(point) -> Tuple[float, float]:
        return (round(float(point[0]), 4), round(float(point[1]), 4))

    pieces, tips = set(), set()
    for result in results or []:
        for stub in result.get("stubs") or []:
            for first, second in zip(stub["points"], stub["points"][1:]):
                pieces.add((stub["net"], stub["layer"], frozenset((key(first), key(second)))))
        for via in result.get("vias") or []:
            tips.add((via["net"], key(via["at"])))
    return {"tracks": [track.uuid for track in board.tracks
                       if (track.net, track.layer, frozenset((key(track.start), key(track.end)))) in pieces],
            "vias": [via.uuid for via in board.vias if (via.net, key((via.x, via.y))) in tips]}


def told(results: Sequence[dict]) -> Optional[dict]:
    """What a run says of its bundles, short (`results`: what `escape` gave per part - those of `standing` and those
    the placer laid with its blocks): per part the pins that leave, how many have their way out, which are left to
    the router and why, the pitch per side before and at the tips."""
    results = [result for result in results or [] if result]
    if not results:
        return None
    parts = []
    for result in results:
        parts.append({"ref": result["ref"], "pins": result["pins"], "served": len(result["served"]),
                      "unserved": [{"pad": row["pad"], "net": row.get("net"), "reason": row.get("reason")}
                                   for row in result["unserved"]],
                      "order_kept": result["order_kept"],
                      "sides": {side: {"pins": entry.get("pins"), "served": entry.get("served"), "pitch_mm": entry.get("pitch_mm"),
                                       "stagger_mm": entry.get("stagger_mm"), "stays": entry.get("stays") or []}
                                for side, entry in result["sides"].items()},
                      "vias": len(result["vias"]),
                      "tips": {"via": sum(1 for tip in result["tips"] if tip["ends"] == "via"),
                               "edge": sum(1 for tip in result["tips"] if tip["ends"] == "edge")},
                      "kept": len(result["kept"]),
                      # what the block's own routing left of it (pcbx.place.bundled): vias nobody took, tracks behind
                      # them, the pins that wait for the last stage - None where nothing was swept
                      "swept": result.get("swept")})
    return {"switch": SWITCH, "parts": parts,
            "tracks": sum(len(stub["uuids"]) for result in results for stub in result["stubs"]),
            "vias": sum(len(result["vias"]) for result in results)}


__all__ = ["SWITCH", "BundleError", "SwitchOff", "escape", "has_copper", "items_on", "of_a_block", "plan", "rows", "standing",
           "told"]
