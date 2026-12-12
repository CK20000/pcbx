"""
pcbx.fanout.inward - the inward fan-out of an IC: pin, stub under the body, via (F3-2, task B-302;
knowledge/research/fanout.md section 3; swarm/INTERFACES.md B.1; decision D-018; switch V2-FANOUT-INWARD).

    result = fan_out(board, ref, rules, design, classes=None, layer_plan=None, scope="supply", nets=None, reach=None,
                     reserved=None, apply=True, in_pad=None, router=None, context=None)
    result = fan_out_board(board, rules, design, classes=None, layer_plan=None, scope="supply", refs=None, ...)

`board`    the pcbx.board.Board the copper is laid on, through the model (`board.mark()` / `board.undo(mark)` take it
           back; `apply=False` does that itself and returns the same result). `ref`: the IC.
`rules`    the rules.json dict of pcbx.rules.derive (vias, widths, currents, clearances); `design`: the
           pcbx.designrules.Rules of the board (what v1's Router takes first); `classes` of pcbx.classify.classify_nets
           and `layer_plan` of pcbx.layerplan.plan, where the caller has them.
`scope`    "supply": the pins on a supply or ground net (rules.json class power_rail, high_current, gnd; `supply_nets`
           and `ground_nets` of the classification) - the acceptance of F3-2; "all": every pin whose net has another
           pad on the board. `nets`: exactly these nets instead.
`reach`    F2's answer "can the region of this rail come here": pcbx.power.Reach, or a function (net, x, y) -> bool.
           A supply pin takes only a site where it says yes (D-017); a rail that F2 carries as a track is not asked.
`reserved` polygons (shapely, or lists of [x, y]) that are no via site (an area's channels, swarm/INTERFACES.md A).
`in_pad`   may a via stand in a pad? None: what the manufacturing profile says. `router`: a pcbx.route.core.Router
           that already stands on this board - its exact index and fields are kept in step; else one is built.

WHAT IT DOES (knowledge/research/fanout.md section 3, F3-2):
  1. THE DECISION of the footprint (pcbx.fanout.decide). A package whose verdict is `inward` or
     `inward_via_in_pad` is fanned out as a whole. THE VERDICT IS FOR A FULL FAN-OUT, so where it says `outward`
     the SUPPLY AND GROUND pins are still tried PIN BY PIN (B-308: each its own ladder, every site by the exact
     check, on a package whose pads stand in rows round a free room), and the supply and ground BALLS of an array
     get a dog-bone each (see below). Every other pin in scope of such a package is `unserved` with the row's
     reason - it falls to v1's escape outward;
  2. per pin a LADDER of via sites straight inward of its pad: (the pad's end, where a via may stand in a pad,) the
     first row, then the rows behind it (`fanout.rungs` in all) - with the NET's own via and, after it, the net's
     smallest one; the stub runs from the pad's centre to the via on the pad's layer, as wide as the pin's own
     current asks (pcbx.rules.width_for) and no wider than the pad;
  3. every site is tested: not in a `reserved` polygon; F2's reach for a supply pin; for a ground pin, on a board
     that has a zone of its net on another layer, inside such a zone; and EXACTLY, via and stub together, by v1's
     own check (pcbx.route.core.Router: copper and holes of other nets on every layer, hole to hole, the edge, rule
     areas, supply regions and planes of other nets, the pours on the way). And THE COPPER AREAS STAY WHOLE FOR THE
     PINS THAT NEED THEM (`_Planes`, the repair of 2026-12-07): a supply or ground via stands on its plane as KiCad
     will fill it now - never on an island of it -, and no via of any net takes a via or through-hole pad of another
     net off ITS plane (the hole that would close a ring of clearance holes round it is refused: `plane_cut`).
     Under `scope="all"` the supply and ground pins of a part are settled FIRST, all round the ring: they get the
     sites the default scope gives them, and the other pins what is left;
  4. ONE site per pin, the pins of a side in their order (stubs cannot cross): a dynamic programme takes for each pin
     the site with the shortest stub such that neighbours keep their distance - via to via, via to the neighbour's
     stub, drill to drill. The sides go round the ring; a corner is settled by the exact check against what the
     side before laid;
  5. what is chosen is laid through v1's Transaction (board, exact index and fields stay in step), each pin checked
     once more against what stands by then; a pin whose current needs more than one via gets the others behind the
     first on its own axis, and is named in `short` where they do not fit. The current the vias are counted for is
     the pad's own, but no more than its stub carries (a pin is no wider than its pad): where currents.yaml does
     not know an IC's pin, the pad's "own" current is the net's whole one, and nobody lays eighteen vias for a pin.

    result = {"ref", "footprint", "verdict", "row": the decision row, "scope", "pins": pins in scope,
              "served": ["U1.5", ...] the pins in scope that have their way now: a via of their own, a neighbour's of
                        their net (`shared`), or a stub into the exposed pad that has vias,
              "stubs": [{"pad": "U1.5", "net", "layer", "points": [[x, y], [x, y]], "width_mm", "uuid"(, "into": the
                         exposed pad a stub of its net runs into)}] - one row a straight piece: a stub to a site beside
                         the pin's axis has two,
              "vias": [{"pad", "net", "at": [x, y], "diameter_mm", "drill_mm", "amps": what the pin's vias are
                        counted for, "pad_amps": the pad's own current by rules.json, "needs": region | gnd_plane |
                        layer_change, "rung", "aside": half pitches off the pin's own axis, "in_pad", "uuid"(,
                        "exposed": True for a via of an exposed pad itself)}],
              "shared": [{"pad", "net", "at": the via it takes, "via": that via's uuid}],
              "exposed": [{"pad", "net", "needs", "vias", "vias_needed", "first_failed"(, "by": [the pins whose
                           stubs run into it])}] - EVERY exposed pad on a net in scope, whatever the verdict: with its
                           own vias (an `exposed_pad` package; a pad no pin runs into, where a via may stand in a
                           pad), carried by the pins that run into it (`by`), or with the test that kept it bare,
              "kept": [{"pad", "net", "why"}],              pins that have copper already: nothing is added
              "short": [{"pad", "net", "amps", "vias_needed", "vias_laid"}],
              "sites_free": [{"at", "side", "pad", "net"}],  legal via sites under the body the fan-out did not use
                                                             (on the axes of the part's other connected pins)
              "unserved": [{"pad", "net", "reason", "first_failed": {"test": foreign_copper | hole | edge | rule_area |
                            foreign_region | region_reach | plane_cut | reserved | via_in_pad | size | pour | no_room,
                            "by", "at"}}],
              "seconds"}
`first_failed` is the first test the pin's FIRST site failed (the nearest one): what a nudge has to clear. Where the
pin carries `tried` it IS the first row of it - the same site, the same test, one rounding (B-310).

WHERE A PIN'S FIRST SITES ARE ALL TAKEN (a part on the other side stands under its pad row) it is offered the sites
BEHIND them - as far as `fanout.reach_mm` behind the first row - and BESIDE its axis, `fanout.sidesteps` half pitches
to either side: the stub then has two pieces, straight inward and at 45 degrees, its bend behind the pads' ends.
A pin that finds no site even so SHARES a via of its own net that stands under the body, where a stub reaches it
and one via carries both (`shared`).

AN EXPOSED PAD beside which the vias fit: the stub of a pin on the pad's own net runs on from its via into the pad,
which so shares that via (`into` in the stub's row).
AN EXPOSED PAD THAT LEAVES NO ROOM (verdict `exposed_pad`: a QFN, a SON, a UDFN): the pad gets its own vias - a
centred grid at the vendors' pitch (`fanout.ep_pitch_mm`), at most `fanout.ep_vias_max`, never fewer than its
current needs where they fit; the pins of the pad's net run straight into it; every other pin in scope gets a via
in its own pad (inner end, middle or outer end). All of that only where a via may stand in a pad (`in_pad`); where
none may, or no site passes, the pin is `unserved` with the test that failed and leaves outward (v1's escape).

THE BALLS OF AN ARRAY (B-308): a supply or ground ball gets a DOG-BONE where the table says such a via fits
(`dog_bone`) - a stub at 45 degrees from its land to a via in the middle of four lands, the cell towards the middle
of the package first, then the other three; where only a via in the land fits and may stand there
(`inward_via_in_pad`), the via stands in the ball's own land. One ball after the other, each site by the exact check.
NOT YET (said, not hidden): the SIGNAL balls of an array are returned `unserved` with that reason.

`pin_by_pin` of a part's result is true where its pins were tried one by one (an `outward` package's supply and
ground pins, an array's balls). A pin that had sites and found none carries `tried`: [{"at", "rung", "aside",
"in_pad", "via_mm", "test", "by"}] - EVERY site it was offered with the first test it failed, the nearest first,
each site once. So does a pin of an `exposed_pad` package whose own pad was tested for a via, and a pin whose via
was laid and TAKEN BACK (`take_back`: the site that did not hold, test `region_reach`) - B-310.
NO VIA IN A PAD means no via ON a pad (B-310): where a via may not stand in a pad on this board, the land of a
fan-out via lies on no other surface pad of its own net either - a decoupling capacitor under an array, the pin
beside it on the same rail (test `via_in_pad`; the exact check is silent there, no clearance is broken).
Two pins of DIFFERENT nets side by side (the supply pairs of a controller) are offered the sites behind and beside
at once where they are tried pin by pin: the side's programme takes a pair that keeps its distances.

WHICH PICTURE OF THE BOARD. v1's router knows a plane, a region and a pour only where they are FILLED, and an input may
come without its fills: `pcbx fanout run` lets KiCad fill a copy (`filled_copy`), makes the fan-out THERE and lays its
copper again on the board as it came (`lay_again`: the rows get that board's uuids). A caller that hands `fan_out` a
board without fills is still kept off cut planes by `_Planes`, which reads the zones themselves.

THE FAN-OUT ASKS THE NUDGE (B-501, F5-2; switch V2-NUDGE-FANOUT - PATH FIRST, SPACE SECOND, and here the space). A pin
whose first site a pad of a TWO-PAD PART stopped (`first_failed.by`: `pad C22.1`) lacks a few tenths of a millimetre,
and the part could give them. `fan_out_board(..., nudge=nudge_with(board, design, ...))` hands in the placement model
ON THE SAME BOARD OBJECT; after the parts are fanned out, each such pin asks pcbx.nudge.widen for the smallest legal
move of that part away from the site - by what the via's land or the stub lacks, measured on the copper
(`_nudge_need`) - and its IC is fanned out once more. The nudge STANDS only where the pin is then served and every
piece of copper keeps its clearance to the part where it stands now; else the board is as it was. Never a part the
model keeps (locked, a connector, outside its area), never one on whose pads copper ends already, never more than
two pads; one nudge a pin, NUDGES_A_PART a part, NUDGES_A_BOARD a call. `nudged` in the result says each pin that
asked - what moved, or why not. Measured through `pcbx fanout run` on the designers' own placements, 2026-12-10:
esc_rev1 10 -> 12 pins served (the inductor L2 moved by 0.566 mm serves U5.5 and U5.4; four pins asked in vain: no
move of up to 1 mm opens their cut, or its place is not legal), foc_g431 18 -> 18 (one pin asked: its site lies
between the capacitor's own pads); KiCad's DRC counts no error more on either. The route stage's `before_the_router`
does not ask: it fans out on a filled copy and lays the copper again on the board as it came.
"""
from __future__ import annotations

import importlib
import math
import time
from typing import Dict, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from .. import geom, improve, params
from . import values  # noqa: F401 - the numbers of this package are declared there

# the MODULE decide.py: `from . import decide` would give the package's function of that name (pcbx.fanout.decide)
decide_module = importlib.import_module(__package__ + ".decide")

SWITCH = "V2-FANOUT-INWARD"
NUDGE_SWITCH = "V2-NUDGE-FANOUT"                # B-501 (F5-2): a pin a two-pad part stopped asks pcbx.nudge for the smallest move
NUDGE_TESTS = ("foreign_copper", "no_room", "size", "via_in_pad")      # the tests of a first site that a part's pad can fail
NUDGES_A_PART = 2             # ASSUMED: so often one part is moved in one call (the bound is work, never a clock)
NUDGES_A_BOARD = 24           # ASSUMED: so many pins ask in one call
NUDGE_SPARE_MM = 0.01         # ASSUMED: asked beyond the clearance itself, so that the exact check passes on the grid
TOUCH = decide_module.TOUCH
UNSERVED = 1000.0             # the cost of leaving a pin without a site, in mm of stub: every site is cheaper
SUPPLY_CLASSES = ("power_rail", "high_current")
GROUND_CLASSES = ("gnd",)
TESTS = {"clearance": "foreign_copper", "shorting_items": "foreign_copper", "solder_mask_bridge": "foreign_copper",
         "hole_clearance": "hole", "hole_to_hole": "hole", "copper_edge_clearance": "edge", "items_not_allowed": "rule_area",
         "region": "foreign_region", "via_in_pad": "via_in_pad", "track_width": "size", "via_diameter": "size",
         "drill_out_of_range": "size", "annular_width": "size", "pour_cut": "pour", "pour_squeezed": "pour"}
Pt = Tuple[float, float]


class FanoutError(ValueError):
    """An input of the fan-out that is not well formed."""


class SwitchOff(RuntimeError):
    """The fan-out was asked for while V2-FANOUT-INWARD is off: with every v2 switch off pcbx is v1.0.0."""


def to_board(footprint, x: float, y: float) -> Pt:
    """A point of the footprint's own frame in board coordinates (as pcbx.board.Pad.pos places a pad), on KiCad's
    grid of a nanometre."""
    dx, dy = geom.rot(x, -y if footprint.mirror else y, footprint.rot)
    return round(footprint.x + dx, 6), round(footprint.y + dy, 6)


def _scope(board, rules: dict, classes: Optional[dict], scope: str, nets: Optional[Sequence[str]]) -> Tuple[set, set, set]:
    """(the nets whose pins are fanned out, the supply nets, the ground nets)."""
    known = rules.get("nets") or {}
    ground = set((classes or {}).get("ground_nets") or []) | {net for net, entry in known.items()
                                                               if (entry or {}).get("class") in GROUND_CLASSES}
    supply = (set((classes or {}).get("supply_nets") or []) | {net for net, entry in known.items()
                                                                if (entry or {}).get("class") in SUPPLY_CLASSES}) - ground
    if nets is not None:
        wanted = set(nets)
    elif scope == "supply":
        wanted = supply | ground
    elif scope == "all":
        wanted = {net for net, pads in board.net_pads().items() if len(pads) > 1}
    else:
        raise FanoutError(f"scope is 'supply' or 'all', not {scope!r}")
    return wanted, supply, ground


def _polygons(reserved) -> List[object]:
    out = []
    for number, value in enumerate(reserved or ()):
        if hasattr(value, "geom_type"):
            out.append(value)
            continue
        try:
            out.append(Polygon([(float(point[0]), float(point[1])) for point in value]))
        except (TypeError, ValueError, IndexError) as error:
            raise FanoutError(f"reserved {number} is no polygon (a shapely geometry or a list of [x, y]): {error}") from None
    return out


def _planes(board, nets: Sequence[str]) -> Dict[str, List[tuple]]:
    """net -> [(layer, shape, filled?)] of its zones: KiCad's saved fill where the zone is filled, else its outline."""
    out: Dict[str, List[tuple]] = {}
    wanted = set(nets)
    for zone in board.copper_zones:
        if zone.net not in wanted:
            continue
        for layer in zone.layers:
            shape = zone.fill(layer) if zone.is_filled else None
            filled = shape is not None and not shape.is_empty
            if not filled:
                shape = zone.outline
            if shape is not None and not shape.is_empty:
                out.setdefault(zone.net, []).append((layer, shape, filled))
    return out


def _segment_gap(point: Pt, start: Pt, end: Pt) -> float:
    """Distance from a point to a segment."""
    (px, py), (ax, ay), (bx, by) = point, start, end
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    along = 0.0 if length <= 0.0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
    return math.hypot(px - (ax + along * dx), py - (ay + along * dy))


def _track_gap(first: dict, second: dict) -> float:
    """Copper to copper between two straight tracks (their centre lines apart, less half of each width)."""
    return float(LineString([first["start"], first["end"]]).distance(LineString([second["start"], second["end"]]))) \
        - (float(first["width"]) + float(second["width"])) / 2.0


def _compatible(first: dict, second: dict, hole_to_hole: float, hole_clearance: float) -> bool:
    """May the sites of two pins stand together: drill to drill, via to via, each via to the other's stub, stub to
    stub? (A pin that runs into the exposed pad has no via of its own: only its stub is asked.)"""
    a, b = first.get("via"), second.get("via")
    same = (a or first["stubs"][0])["net"] == (b or second["stubs"][0])["net"]
    if a and b:
        between = math.hypot(a["at"][0] - b["at"][0], a["at"][1] - b["at"][1])
        if between < (a["drill"] + b["drill"]) / 2.0 + hole_to_hole - TOUCH:
            return False
        if same:
            return True
        if between < (a["size"] + b["size"]) / 2.0 + max(first["clearance"], second["clearance"]) - TOUCH:
            return False
    if same:
        return True
    clear = max(first["clearance"], second["clearance"])
    for via, stubs in ((a, second["stubs"]), (b, first["stubs"])):
        if not via:
            continue
        for stub in stubs:
            gap = _segment_gap(via["at"], stub["start"], stub["end"]) - stub["width"] / 2.0
            if gap < via["size"] / 2.0 + clear - TOUCH or gap < via["drill"] / 2.0 + hole_clearance - TOUCH:
                return False
    for mine in first["stubs"]:
        for other in second["stubs"]:
            if _track_gap(mine, other) < clear - TOUCH:
                return False
    return True


def _nearest_first(option: dict) -> tuple:
    """The order in which a pin's sites are tried: the shortest stub first; of two equally long the one nearer its own
    axis, then the one towards the pin before it (a fixed order - never the last bit of a rounded length)."""
    return round(float(option["cost"]), 5), abs(int(option.get("aside") or 0)), int(option.get("aside") or 0)


def _share(router, pin: dict, within: float, body) -> Optional[dict]:
    """A pin that found no via site of its own takes a via of ITS NET that stands under the body already (its
    neighbour's, laid a moment ago, or one the board brought): the nearest one within `within` mm of the pad that a
    stub reaches - straight, or straight inward and then at 45 degrees - by v1's exact check. Not for a pin whose
    current needs a via of its own beside the other's (the via's current is the sum of what hangs on it: the caller
    sizes vias per pin). -> an option without a via ({"via": None, "stubs": [...], "shares": {"at", "uuid"}}) or None."""
    frame, pad, net = pin["frame"], pin["pad"], pin["net"]
    if pin.get("sized") and router.vias_needed(net, 2.0 * float(pin["sized"])) > 1:
        return None                                           # two such pins on one via: its current would ask for a second
    start, layer, width = frame["start"], frame["layer"], frame["width"]
    footprint, foot, (ux, uy) = frame["footprint"], frame["foot"], frame["inward"]
    near = []
    for via in router.board.vias:
        if via.net != net or layer not in via.layers:
            continue
        away = math.hypot(via.x - start[0], via.y - start[1])
        if away > within or (body is not None and not body.buffer(1e-6).contains(Point(via.x, via.y))):
            continue
        near.append((round(away, 6), round(via.x, 6), round(via.y, 6), via))
    for _away, x, y, via in sorted(near, key=lambda entry: entry[:3]):
        ways = [[start, (x, y)]]
        # straight inward on the pin's own axis, then at 45 degrees: the bend where the two meet (the via's place in the
        # footprint's frame is not known here - the bend is found on the board, along the pin's axis)
        ahead = to_board(footprint, foot[0] + ux, foot[1] + uy)
        origin = to_board(footprint, foot[0], foot[1])
        axis = (ahead[0] - origin[0], ahead[1] - origin[1])                      # one millimetre inward, on the board
        along = (x - origin[0]) * axis[0] + (y - origin[1]) * axis[1]
        beside = abs((x - origin[0]) * axis[1] - (y - origin[1]) * axis[0])
        if beside > TOUCH and along - beside > TOUCH:
            knee = (round(origin[0] + axis[0] * (along - beside), 6), round(origin[1] + axis[1] * (along - beside), 6))
            ways.append([start, knee, (x, y)])
        for points in ways:
            stubs = [{"kind": "track", "net": net, "layer": layer, "start": first, "end": second, "width": width}
                     for first, second in zip(points, points[1:]) if math.hypot(second[0] - first[0], second[1] - first[1]) > TOUCH]
            if stubs and not router._problems([dict(stub) for stub in stubs]):
                return {"via": None, "stubs": stubs, "depth": 0.0, "aside": 0, "rung": None, "in_pad": False,
                        "clearance": frame["clearance"], "shares": {"at": [x, y], "uuid": via.uuid}}
    return None


def _site_key(option: dict) -> tuple:
    via = option["via"]
    return round(float(via["at"][0]), 4), round(float(via["at"][1]), 4), round(float(via["size"]), 4)


def _behind(frame: dict, rungs: int, reach_mm: float) -> range:
    """The rungs of a pin's ladder as far as `reach_mm` behind the first row (with the net's own via)."""
    size = float(frame["sizes"][0][0])
    own = decide_module._numbers(frame["pitch"], frame["pad_width"], size, frame["clearance"], frame["width"], frame["web"])
    step = own["row_depth"] or decide_module._up((size + frame["clearance"]) / 2.0)
    return range(0, max(rungs, int(math.floor(float(reach_mm) / step + 1e-9)) + 1))


def _ladder(frame: dict, rungs, asides: Sequence[int], judge_site, skip=()) -> Tuple[List[dict], List[tuple]]:
    """The via sites of one pin, each tested (`judge_site(option) -> the first problem | None`): on the rungs named, and
    `asides` half pitches to either side of the pin's own axis - never beyond the end of the pad rows (`under`: a via
    of the inward fan-out stands UNDER THE BODY, inside the hull of the part's pads; the CHECKER's measure reads the
    body so, bench/features/measures.py body_of). A site beside the axis is reached by a stub of two
    pieces - straight inward, then at 45 degrees - whose bend lies behind the ends of the pads; in a pad there is none.
    `skip`: sites that were asked already. -> (the good options, nearest first as they come; [(option, problem)])."""
    footprint, foot, (ux, uy), start = frame["footprint"], frame["foot"], frame["inward"], frame["start"]
    vx, vy = -uy, ux                                          # along the row
    under = frame.get("under")                                # the room under the body: the hull of the part's pads
    net, layer, width, clearance = frame["net"], frame["layer"], frame["width"], frame["clearance"]
    options, refused = [], []
    for size, drill, is_small in frame["sizes"]:
        own = decide_module._numbers(frame["pitch"], frame["pad_width"], size, clearance, width, frame["web"])
        step = own["row_depth"] or decide_module._up((size + clearance) / 2.0)
        depths = [(own["setback"] + rung * step, rung, False) for rung in rungs]
        if frame["in_pad"] and own["setback_in_pad"] < own["setback"] - TOUCH and 0 in rungs:
            depths.insert(0, (own["setback_in_pad"], 0, True))
        for depth, rung, inside in depths:
            if depth + size / 2.0 > frame["across"] / 2.0 + TOUCH:
                continue                                      # beyond the middle of the free room: the other side's
            for aside in asides:
                offset = aside * frame["pitch"] / 2.0
                if aside and (inside or depth - abs(offset) < -TOUCH):
                    continue
                spot = (foot[0] + ux * depth + vx * offset, foot[1] + uy * depth + vy * offset)
                at = to_board(footprint, spot[0], spot[1])
                if under is not None and not under.covers(Point(at)):
                    continue                                  # beyond the end of the pad rows: no site UNDER THE BODY
                via = {"kind": "via", "net": net, "at": at, "size": size, "drill": drill}
                if _site_key({"via": via}) in skip:
                    continue
                if aside:
                    knee = to_board(footprint, foot[0] + ux * (depth - abs(offset)), foot[1] + uy * (depth - abs(offset)))
                    stubs = [{"kind": "track", "net": net, "layer": layer, "start": start, "end": knee, "width": width},
                             {"kind": "track", "net": net, "layer": layer, "start": knee, "end": at, "width": width}]
                    stubs = [stub for stub in stubs if math.hypot(stub["end"][0] - stub["start"][0], stub["end"][1] - stub["start"][1]) > TOUCH]
                else:
                    stubs = [{"kind": "track", "net": net, "layer": layer, "start": start, "end": at, "width": width}]
                length = sum(math.hypot(stub["end"][0] - stub["start"][0], stub["end"][1] - stub["start"][1]) for stub in stubs)
                option = {"via": via, "stubs": stubs, "depth": depth, "aside": aside, "rung": rung, "in_pad": inside, "small": is_small,
                          "clearance": clearance, "spot": spot,
                          # (rounded: two sites that are equally far must cost the same to the last bit - the choice between
                          # them is the order they are offered in, never the noise of a sum)
                          "cost": round(length + (0.001 if is_small else 0.0) + 0.002 * abs(aside), 6)}
                problem = judge_site(option)
                if problem is None:
                    options.append(option)
                else:
                    refused.append((option, problem))
    return options, refused


def _choose(pins: Sequence[dict], hole_to_hole: float, hole_clearance: float) -> List[Optional[int]]:
    """One option per pin of a side, in the pins' order: the least sum of stub lengths such that neighbours are
    compatible; a pin may stay without (None) at the cost UNSERVED. -> the number of the option per pin."""
    table: List[Dict[Optional[int], Tuple[float, Optional[int]]]] = []
    for number, pin in enumerate(pins):
        states: List[Optional[int]] = list(range(len(pin["options"]))) + [None]
        row: Dict[Optional[int], Tuple[float, Optional[int]]] = {}
        for state in states:
            own = UNSERVED if state is None else float(pin["options"][state]["cost"])
            if number == 0:
                row[state] = (own, None)
                continue
            best: Optional[Tuple[float, Optional[int]]] = None
            before_pin = pins[number - 1]
            for before in list(range(len(before_pin["options"]))) + [None]:
                cost = table[-1][before][0]
                if state is not None and before is not None and not _compatible(
                        before_pin["options"][before], pin["options"][state], hole_to_hole, hole_clearance):
                    continue
                if best is None or cost < best[0] - 1e-12:
                    best = (cost, before)
            row[state] = (own + best[0], best[1])            # `before = None` goes with everything: best is never None
        table.append(row)
    chosen: List[Optional[int]] = [None] * len(pins)
    if not table:
        return chosen
    last = table[-1]
    state = min(last, key=lambda name: (last[name][0], name is None, -1 if name is None else name))
    for number in range(len(pins) - 1, -1, -1):
        chosen[number] = state
        state = table[number][state][1]
    return chosen


def _stub_width(rules: dict, net: str, layer: str, pad, amps: Optional[float], default: float, design=None) -> float:
    """The width of a pin's stub: what the pin's own current asks of a conductor of the net on that layer
    (pcbx.rules.width_for), no wider than the pad (the piece that serves one pad may be as narrow as the pad:
    ACCEPTANCE_NOTES N-016) - but NEVER below the least width any conductor of the net may have: rules.json's `neck`
    of the pad where it has one, its `stub_width_mm`, the project's own minimum for the net. (MEASURED 2026-12-07 on
    the owner's H743: his rule "Logic supplies" asks 0.4 mm of /3V3_MCU, the pads of the LQFP are 0.3 mm wide, and he
    lays 0.4 mm from them himself - a stub cut to the pad's width was refused by the exact check on 30 pins.)"""
    from .. import rules as rules_module
    entry = (rules.get("nets") or {}).get(net)
    narrow = min(float(pad.w), float(pad.h))
    floor = float(design.for_net(net, layer).track_width_min or 0.0) if design is not None else 0.0
    if not entry:
        return round(max(min(default, narrow), floor), 4)
    least = max(float((entry.get("stub_width_mm") or entry.get("width_mm") or {}).get(layer) or default), floor)
    neck = (entry.get("neck") or {}).get(pad.name)
    if neck and neck.get("width_mm"):
        return round(max(float(neck["width_mm"]), floor), 4)          # v1's own figure for the piece that serves this pad alone
    asked = least
    if amps and entry.get("amps"):
        asked = max(least, float(rules_module.width_for(rules, net, layer, amps)))
    return round(max(min(asked, narrow), least), 4)


def _sized_for(rules: dict, net: str, layer: str, width: float, amps: Optional[float]) -> Optional[float]:
    """The current the vias of a pin are counted for: the pad's own (pcbx.rules.pad_amps - the NET's whole current
    where currents.yaml does not know the pin), but no more than the pin's stub of this width carries at the rules'
    temperature rise (IPC-2152, the inverse of the width formula with the inputs rules.json holds for the layer): a
    pin is no wider than its pad, and copper behind a neck cannot be asked for more than the neck lets through."""
    if not amps:
        return None
    item = (((rules.get("nets") or {}).get(net) or {}).get("width_inputs") or {}).get(layer)
    if not item:
        return float(amps)
    from ..rules import ipc2152
    carries = ipc2152.current_for_width_a(float(width), float(item["dt_k"]), float(item["t_cu_um"]), float(item["board_mm"]),
                                          item.get("plane_area_in2"), item.get("plane_dist_mm"), item.get("mode") or "revised")
    return round(min(float(amps), float(carries)), 4)


class _Planes:
    """What the fan-out of ONE part asks of the copper areas under and round it (the repair of B-302 after the
    CHECKER's measure of 2026-12-07: with every pin of an LQFP-48 fanned out, the clearance holes of two staggered
    rows of vias closed a ring on both planes; three supply vias stood inside it and lost their plane):

      stands(net, at, own_layers, size)   does a via of `net` at `at` stand on the net's own area AS KICAD WILL FILL IT
                                    NOW - on THE PLANE: the piece of the net's fill that is the largest on the whole
                                    board, and what a via or a through-hole pad of the net joins to it over the layers -
                                    not on an island (a piece of a zone that nothing joins to it, copper the holes
                                    round it cut off)? The reading of `reaches`, which asks KiCad's own fill.
      cuts(net, at, size)           would a via of `net` there take a via or a through-hole pad of ANOTHER net off
                                    that net's area - the last hole that closes a ring round it? Asked in a window
                                    of `MARGIN_MM` round the hull of the part's pads: what leaves the window is the
                                    plane there (an area that lies wholly inside it: its largest piece).

    Both are read on v1's own estimate of a fill (pcbx.route.power.Pours: the zone's outline less what the copper of
    other nets takes - the zone's clearance and half its least width), from the router's fields as they stand. It needs
    no fill in the board file and no layer plan: a zone is asked as a zone."""
    MARGIN_MM = 3.0

    def __init__(self, router, footprint):
        import numpy as np
        from scipy import ndimage
        from ..route import power as power_module
        self.np, self.label, self.cross = np, ndimage.label, power_module.CROSS
        self.router, self.fields, self.grid = router, router.fields, router.grid
        self.pours = next((guard for guard in router.guards if isinstance(guard, power_module.Pours)), None)
        if self.pours is None:
            self.pours = power_module.Pours(router)
        hull = unary_union([pad.polygon() for pad in footprint.pads]).convex_hull
        minx, miny, maxx, maxy = hull.bounds
        self.window = self.grid.window(minx - self.MARGIN_MM, miny - self.MARGIN_MM, maxx + self.MARGIN_MM, maxy + self.MARGIN_MM)
        self._seen: Dict[tuple, tuple] = {}                   # (net, layer) -> (stamp, fill, labels, the labels of the plane)
        self._held: Dict[str, tuple] = {}                     # net -> (stamp, [(name, (row, column))])
        self._fresh: Optional[tuple] = None                   # the stamp the estimates of `pours` were read at
        self._mains: Dict[str, Optional[tuple]] = {}          # net -> (labels per layer, find, the root of the plane) | None

    def _stamp(self) -> tuple:
        laid = self.router.laid
        return (len(laid), id(laid[-1]) if laid else 0, len(self.router.board.vias))

    def _cell(self, at) -> Optional[Tuple[int, int]]:
        ix, iy = self.grid.cell(float(at[0]), float(at[1]))
        iy0, iy1, ix0, ix1 = self.window
        return (iy - iy0, ix - ix0) if iy0 <= iy < iy1 and ix0 <= ix < ix1 else None

    def _plane(self, labels) -> set:
        np = self.np
        edge = np.unique(np.concatenate([labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]]))
        edge = edge[edge > 0]
        if len(edge):
            return {int(value) for value in edge}
        counts = np.bincount(labels.ravel())
        counts[0] = 0
        return {int(counts.argmax())} if counts.size > 1 and counts.max() > 0 else set()

    def _now(self, net: str, layer: int) -> tuple:
        """(fill, labels, the labels of the plane) of the area of `net` on `layer` in the window, as the board stands."""
        stamp = self._stamp()
        seen = self._seen.get((net, layer))
        if seen is None or seen[0] != stamp:
            np, fields = self.np, self.fields
            iy0, iy1, ix0, ix1 = self.window
            part = (slice(iy0, iy1), slice(ix0, ix1))
            number = fields.nets.get(net or "", -2)
            foreign = np.where(fields.n1[layer][part] == number, fields.d2[layer][part], fields.d1[layer][part])
            fill = self.pours.outline(net, layer)[part] & (foreign >= self.pours.need(net, layer) - 1e-6) & fields.inside[part]
            labels, _count = self.label(fill, structure=self.cross)
            seen = self._seen[(net, layer)] = (stamp, fill, labels, self._plane(labels))
        return seen[1], seen[2], seen[3]

    def _holders(self, net: str) -> List[tuple]:
        """(name, cell) of the vias and the through-hole pads of `net` in the window."""
        stamp = self._stamp()
        held = self._held.get(net)
        if held is None or held[0] != stamp:
            found = []
            for via in self.router.board.vias:
                if via.net == net:
                    cell = self._cell((via.x, via.y))
                    if cell is not None:
                        found.append((f"the via of {net} at ({via.x:g}, {via.y:g})", cell))
            for pad in self.router.board.net_pads().get(net, []):
                if len(pad.copper_layers) > 1:
                    cell = self._cell(pad.pos)
                    if cell is not None:
                        found.append((f"pad {pad.name}", cell))
            held = self._held[net] = (stamp, found)
        return held[1]

    def _main(self, net: str) -> Optional[tuple]:
        """(labels of the estimated fill of `net` per layer, find, the root of THE PLANE) - None: the net has no fill."""
        stamp = self._stamp()
        if self._fresh != stamp:                              # copper was laid since: the estimates are read again
            self.pours.invalidate()
            self._fresh = stamp
            self._mains.clear()
        if net not in self._mains:
            np, grid, fields = self.np, self.grid, self.fields
            layers = self.pours.layers_of(net)
            labels = {layer: self.pours.labels(net, layer) for layer in layers}
            parent: Dict[tuple, tuple] = {}

            def find(node: tuple) -> tuple:
                parent.setdefault(node, node)
                while parent[node] != node:
                    parent[node] = parent[parent[node]]
                    node = parent[node]
                return node
            best, most = None, 0
            for layer in layers:
                counts = np.bincount(labels[layer].ravel())
                if counts.size > 1:
                    counts[0] = 0
                    label = int(counts.argmax())
                    if int(counts[label]) > most:
                        best, most = (layer, label), int(counts[label])
            joints = [((via.x, via.y), set(fields.layers)) for via in self.router.board.vias if via.net == net]
            joints += [(pad.pos, set(pad.copper_layers)) for pad in self.router.board.net_pads().get(net, []) if len(pad.copper_layers) > 1]
            for position, on in joints:                       # a via or a through-hole pad of the net joins its pieces over the layers
                ix, iy = grid.cell(float(position[0]), float(position[1]))
                if not grid.inside(ix, iy):
                    continue
                nodes = [(layer, int(labels[layer][iy, ix])) for layer in layers
                         if fields.layers[layer] in on and labels[layer][iy, ix]]
                for node in nodes[1:]:
                    parent[find(node)] = find(nodes[0])
            self._mains[net] = None if best is None else (labels, find, find(best))
        return self._mains[net]

    def stands(self, net: str, at, own_layers: Sequence[str], size: float = 0.0) -> Optional[bool]:
        """None: no area of `net` lies under `at` on a layer other than `own_layers` - nothing to ask. `size`: the via's
        land - it stands on a piece when any of the land does."""
        grid = self.grid
        ix, iy = grid.cell(float(at[0]), float(at[1]))
        if not grid.inside(ix, iy):
            return None
        main = self._main(net)
        asked = False
        reach = max(0, int(float(size) / 2.0 / grid.step))
        for layer in self.pours.layers_of(net):
            if self.fields.layers[layer] in own_layers or not bool(self.pours.outline(net, layer)[iy, ix]):
                continue
            asked = True
            if main is None:
                continue
            labels, find, root = main
            y0, y1, x0, x1 = max(0, iy - reach), min(grid.ny, iy + reach + 1), max(0, ix - reach), min(grid.nx, ix + reach + 1)
            xs, ys = grid.centres((y0, y1, x0, x1))
            near = labels[layer][y0:y1, x0:x1][self.np.hypot(xs - float(at[0]), ys - float(at[1])) <= float(size) / 2.0 + 1e-9]
            for label in self.np.unique(near):
                if label and find((layer, int(label))) == root:
                    return True
        return False if asked else None

    def cuts(self, net: str, at, size: float) -> Optional[str]:
        """None, or what a via of `net` (land `size` mm) at `at` would take off its area, in words."""
        if self.window is None:
            return None
        np = self.np
        centre = self._cell(at)
        if centre is None:
            return None
        for plane_net, layer in sorted(self.pours.zones):
            if plane_net == net:
                continue
            holders = self._holders(plane_net)
            if not holders:
                continue
            fill, labels, plane = self._now(plane_net, layer)
            held = [(name, cell) for name, cell in holders if int(labels[cell]) in plane]
            if not held:
                continue
            radius = float(size) / 2.0 + self.pours.need(plane_net, layer)
            reach = int(math.ceil(radius / self.grid.step)) + 1
            y0, y1 = max(0, centre[0] - reach), min(fill.shape[0], centre[0] + reach + 1)
            x0, x1 = max(0, centre[1] - reach), min(fill.shape[1], centre[1] + reach + 1)
            iy0, _iy1, ix0, _ix1 = self.window
            xs, ys = self.grid.centres((iy0 + y0, iy0 + y1, ix0 + x0, ix0 + x1))
            gone = np.hypot(xs - float(at[0]), ys - float(at[1])) < radius - 1e-9
            if not (fill[y0:y1, x0:x1] & gone).any():
                continue                                      # the via takes nothing of this area
            after = fill.copy()
            after[y0:y1, x0:x1] &= ~gone
            labels_after, _count = self.label(after, structure=self.cross)
            plane_after = self._plane(labels_after)
            for name, cell in held:
                if int(labels_after[cell]) not in plane_after:
                    return (f"{name} would lose the copper of {plane_net} on {self.fields.layers[layer]}: the clearance hole of this "
                            f"via closes the ring round it")
        return None


Planes = _Planes            # its public name: another way out of a pin (the bundle escape, A-110) asks `cuts` before it sets a via


_ASKED = [0]                # B-303: how many sites the exact check was asked since the module was loaded (`sites_judged`)


def _first_problem(router, option: dict, net: str, need: str, reach, planes: Dict[str, List[tuple]], own_layers: Sequence[str],
                   reserved: Sequence[object], watch: Optional[_Planes] = None, serves=None, in_pad: bool = True) -> Optional[dict]:
    """The first test a site fails - {"test", "by", "at"} - or None: the site is good. `watch`: the part's `_Planes`.
    `serves`, `in_pad` (B-310): the pad the via is for, and whether a via may stand in a pad on this board at all -
    where none may, its land lies on no OTHER surface pad of its net either (asked last: a site that failed a test
    before this one says that test, as it did)."""
    _ASKED[0] += 1
    via = option["via"]
    at = (float(via["at"][0]), float(via["at"][1]))
    spot = Point(at)
    half = float(via["size"]) / 2.0
    for polygon in reserved:
        if float(polygon.distance(spot)) < half - TOUCH:
            return {"test": "reserved", "by": "a reserved place", "at": list(at)}
    if need == "region" and reach is not None:
        rails = getattr(reach, "rails", None)
        if rails is None or net in rails:
            ask = reach.ok if hasattr(reach, "ok") else reach
            if not ask(net, at[0], at[1]):
                return {"test": "region_reach", "by": f"the region of {net} cannot come here", "at": list(at)}
    if need == "gnd_plane":
        elsewhere = [entry for entry in planes.get(net, []) if entry[0] not in own_layers]
        if elsewhere and not any((float(shape.distance(spot)) <= half + TOUCH) if filled else shape.contains(spot)
                                 for _layer, shape, filled in elsewhere):
            return {"test": "region_reach", "by": f"no plane of {net} under this place", "at": list(at)}
    problems = router._problems([dict(via)] + [dict(stub) for stub in option.get("stubs") or ()])
    if problems:
        first = problems[0]
        where = first.get("at") or at
        return {"test": TESTS.get(first.get("type"), str(first.get("type"))), "by": str(first.get("other") or first.get("type")),
                "at": [round(float(where[0]), 4), round(float(where[1]), 4)]}
    if watch is not None:
        # a via that needs its plane stands on the plane itself, not on an island the holes round it cut off ...
        if need in ("gnd_plane", "region") and watch.stands(net, at, own_layers, float(via["size"])) is False:
            return {"test": "region_reach", "by": f"the copper of {net} under this place is an island: nothing joins it to its "
                                                  f"plane", "at": list(at)}
        cut = watch.cuts(net, at, float(via["size"]))         # ... and no via takes another net's via off ITS plane
        if cut:
            return {"test": "plane_cut", "by": cut, "at": list(at)}
    if not in_pad and not option.get("in_pad"):
        lies_on = _pad_under(router, net, at, half, serves)
        if lies_on is not None:
            return {"test": "via_in_pad", "by": f"its land would lie on pad {lies_on} of its own net, and no via may stand in a pad "
                                               f"on this board (manufacturing: via_in_pad)", "at": list(at)}
    return None


def _pad_under(router, net: str, at: Pt, half: float, serves=None) -> Optional[str]:
    """The name of a SURFACE pad of `net` - another one than `serves` - that a via land of radius `half` at `at` would
    lie on; None where there is none. B-310 (d), the CHECKER's 13-board measure of B-308: on a board where no via may
    stand in a pad two dog-bone vias stood with their ring on a capacitor's pad of their own net (ulx4m U1.P6 / C39.1
    by 0.058 mm, U1.P15 / C29.1 by 0.012 mm). No clearance is broken there, so the exact check has nothing to say."""
    try:
        lands = vars(router).setdefault("_fanout_surface_pads", {})
    except TypeError:                                         # (a router that keeps no attributes of ours: asked each time)
        lands = {}
    if net not in lands:
        shapes = [(pad, pad.polygon()) for pad in router.board.net_pads().get(net, []) if len(pad.copper_layers) == 1]
        lands[net] = [(pad, shape, shape.bounds) for pad, shape in shapes if not shape.is_empty]
    spot = None
    for pad, shape, (minx, miny, maxx, maxy) in lands[net]:
        if at[0] < minx - half or at[0] > maxx + half or at[1] < miny - half or at[1] > maxy + half:
            continue
        if pad is serves or (serves is not None and pad.name == serves.name and tuple(pad.pos) == tuple(serves.pos)):
            continue
        spot = spot if spot is not None else Point(at)
        if float(shape.distance(spot)) < half - TOUCH:
            return pad.name
    return None


def _tried_row(option: dict, problem: dict) -> dict:
    """One row of `tried`: a via site a pin was offered, with the first test it failed there."""
    via = option["via"]
    return {"at": [round(float(via["at"][0]), 4), round(float(via["at"][1]), 4)], "rung": option.get("rung"),
            "aside": int(option.get("aside") or 0), "in_pad": bool(option.get("in_pad")), "via_mm": float(via["size"]),
            "test": problem["test"], "by": problem["by"]}


def _told(asked: Sequence[tuple]) -> List[dict]:
    """`tried` of a pin from every (site, problem) it was asked, in the order asked: a site is told ONCE, by the first
    pass that asked it (B-310 (b): two passes named another test for the same site), a way without a via is no site."""
    tried, seen = [], set()
    for option, problem in asked:
        if not option.get("via") or _site_key(option) in seen:
            continue
        seen.add(_site_key(option))
        tried.append(_tried_row(option, problem))
    return tried


def _first_failed(tried: Sequence[dict], otherwise: Optional[dict]) -> Optional[dict]:
    """B-310 (b): `first_failed` of a pin that carries `tried` IS its first row - the same site, the same test, one
    rounding. A pin for which no via site was tested says `otherwise`."""
    if tried:
        return {"test": tried[0]["test"], "by": tried[0]["by"], "at": list(tried[0]["at"])}
    return otherwise


def _lay(router, laid: List[object], result: dict, pin: dict, done: dict, pin_served: bool = True) -> Optional[dict]:
    """Lay the site a pin was given - its via (where it has one) and the pieces of its stub - through v1's Transaction,
    and write its rows into `result` (`pin_served`: the pad is a pin in scope that has its way now - not so for the
    vias of an exposed pad itself). -> the via's row (None for a pin that runs into the exposed pad)."""
    from ..route.core import Transaction
    pad, net = pin["pad"], pin["net"]
    transaction = Transaction(router)
    wanted = ([dict(done["via"])] if done.get("via") else []) + [dict(stub) for stub in done["stubs"]]
    items = list(transaction.lay(wanted))
    transaction.commit()
    laid.extend(items)
    if pin.get("sized"):
        for item in items:
            router.capacity[item.uuid] = float(pin["sized"])
    via_item = next((item for item in items if type(item).__name__ == "Via"), None)
    tracks = [item for item in items if type(item).__name__ == "Track"]
    via_row = None
    if done.get("via"):
        via_row = {"pad": pad.name, "net": net, "at": [done["via"]["at"][0], done["via"]["at"][1]],
                   "diameter_mm": done["via"]["size"], "drill_mm": done["via"]["drill"], "amps": pin.get("sized"),
                   "pad_amps": pin.get("amps"), "needs": pin["need"], "rung": done.get("rung"), "in_pad": bool(done.get("in_pad")),
                   "aside": int(done.get("aside") or 0), "uuid": via_item.uuid if via_item is not None else None}
        result["vias"].append(via_row)
    for number, stub in enumerate(done["stubs"]):
        row = {"pad": pad.name, "net": net, "layer": stub["layer"],
               "points": [[round(stub["start"][0], 6), round(stub["start"][1], 6)], [round(stub["end"][0], 6), round(stub["end"][1], 6)]],
               "width_mm": stub["width"], "uuid": tracks[number].uuid if number < len(tracks) else None}
        if done.get("into"):
            row["into"] = done["into"]
        result["stubs"].append(row)
    if pin_served and id(pad) not in result.setdefault("_served", set()):
        result["_served"].add(id(pad))                        # ONE entry a pad: pads of one part may share a number
        result["served"].append(pad.name)
    return via_row


def _grid_in(width: float, height: float, margin: float, pitch: float, most: int) -> List[Pt]:
    """Places of a centred grid of `pitch` inside a box (0, 0 its middle), `margin` from its edges - at most `most`,
    at least one (the middle); the longer side loses a row first."""
    def count(extent: float) -> int:
        return max(1, int(math.floor(max(0.0, extent - 2.0 * margin) / pitch + 1e-9)) + 1)
    nx, ny = count(width), count(height)
    while nx * ny > max(1, most):
        if nx >= ny and nx > 1:
            nx -= 1
        elif ny > 1:
            ny -= 1
        else:
            break
    return [((column - (nx - 1) / 2.0) * pitch, (line - (ny - 1) / 2.0) * pitch) for line in range(ny) for column in range(nx)]


def _own_holes(footprint, big) -> int:
    """How many PLATED HOLES THE FOOTPRINT ITSELF BRINGS in an exposed pad: through-hole pads of the pad's own net that
    stand in its copper - thermal vias drawn as pads (KiCad's `..._ThermalVias` footprints; the RP2040 of pico_ice has
    nine). Such a pad stands on its planes by them: it needs no via of the fan-out, and no pin has to carry it
    (B-308, found by the CHECKER's measure: a ground pin's stub ran on into such a pad and called its own via the pad's)."""
    copper = big.polygon()
    if copper.is_empty:
        return 0
    roomy = copper.buffer(TOUCH)
    return sum(1 for pad in footprint.pads if pad is not big and pad.net == big.net and pad.kind == "thru_hole"
               and len(pad.copper_layers) > 1 and roomy.contains(Point(float(pad.pos[0]), float(pad.pos[1]))))


def _own_vias(footprint, entry: dict, big, need: str, rules: dict, design, router, laid: List[object], result: dict, reach,
              planes: Dict[str, List[tuple]], shut: Sequence[object], in_pad: bool, context, watch: Optional[_Planes]) -> dict:
    """THE VIAS OF AN EXPOSED PAD ITSELF: a centred grid at the vendors' pitch (`fanout.ep_pitch_mm`), at most
    `fanout.ep_vias_max` and never fewer than its current needs where they fit, each tested like every via site and
    laid at once. They stand IN the pad: only where a via may stand in a pad at all (`in_pad`).
    -> the pad's row of `exposed`: {"pad", "net", "needs", "vias", "vias_needed", "first_failed"}."""
    from .. import rules as rules_module
    net = big.net
    said = {"pad": big.name, "net": net, "needs": need, "vias": 0, "vias_needed": 1, "first_failed": None}
    if not in_pad:
        said["first_failed"] = {"test": "via_in_pad", "by": "no via may stand in a pad on this board (manufacturing: via_in_pad)",
                                "at": [round(big.pos[0], 4), round(big.pos[1], 4)]}
        return said
    hole_to_hole = float(design.board.get("hole_to_hole") or 0.0)
    pitch_asked = float(params.resolve("fanout.ep_pitch_mm", context).value)
    most = max(1, int(params.resolve("fanout.ep_vias_max", context).value))
    parameters = router.parameters(net)
    size, drill, clearance = float(parameters["via"][0]), float(parameters["via"][1]), float(parameters["clearance"])
    amps = rules_module.pad_amps(rules, net, big.name) if (rules["nets"].get(net) or {}).get("amps") else None
    needed = router.vias_needed(net, amps) if amps else 1
    said["vias_needed"] = needed
    along_x, along_y = decide_module._size(entry)
    least = decide_module._up(max(size, drill + hole_to_hole))       # two vias of one net: land to land, hole to hole
    places = _grid_in(along_x, along_y, size / 2.0, max(pitch_asked, least), most)
    if len(places) < needed:                              # the current asks for more than the vendors' pitch holds
        places = _grid_in(along_x, along_y, size / 2.0, least, max(most, needed))
    pin = {"pad": big, "net": net, "amps": amps, "need": need, "sized": amps}
    for dx, dy in sorted(places, key=lambda place: (math.hypot(place[0], place[1]), place[1], place[0])):      # the middle first
        at = to_board(footprint, float(entry["x"]) + dx, float(entry["y"]) + dy)
        option = {"via": {"kind": "via", "net": net, "at": at, "size": size, "drill": drill}, "stubs": [], "depth": 0.0, "aside": 0,
                  "rung": None, "in_pad": True, "clearance": clearance}
        problem = _first_problem(router, option, net, need, reach, planes, big.copper_layers, shut, watch)
        if problem is not None:
            said["first_failed"] = said["first_failed"] or problem
            continue
        row_of = _lay(router, laid, result, pin, option, pin_served=False)
        row_of["exposed"] = True
        said["vias"] += 1
    return said


def _dog_bones(board, footprint, pads: Sequence[dict], shape: dict, row: dict, rules: dict, design, router, laid: List[object],
               result: dict, in_scope: Sequence[object], supply: set, ground: set, reach, shut: Sequence[object], in_pad: bool,
               watch: Optional[_Planes]) -> None:
    """B-308, THE BALLS OF AN ARRAY PIN BY PIN: every supply and ground ball in scope gets a DOG-BONE - a stub at 45
    degrees from its land to a via in the middle of four lands - where the table says such a via fits (`dog_bone`):
    the cell towards the middle of the package first, then the other three; each site by the exact check, the planes
    watched like under every other package. Where the table allows only a via in the land (`inward_via_in_pad`) the
    via stands in the ball's own land. A ball of another kind (a signal, under `scope="all"`) is not fanned out yet:
    it is `unserved` with that word. One ball after the other in the order of their names: a cell is one ball's."""
    from .. import rules as rules_module
    pitch = float(row["pitch_mm"])
    lands = [entry for entry in pads if entry.get("layers") and entry.get("kind") in ("smd", "connect")]
    middle = (sum(float(entry["x"]) for entry in lands) / len(lands), sum(float(entry["y"]) for entry in lands) / len(lands))
    under = unary_union([pad.polygon() for pad in footprint.pads]).convex_hull.buffer(TOUCH)
    planes = _planes(board, [net for net in ground if any(pad.net == net for pad in in_scope)])
    place = {id(pad): number for number, pad in enumerate(footprint.pads)}
    for pad in sorted(in_scope, key=lambda pad: _pad_key(pad.name)):
        net = pad.net
        where = [round(float(pad.pos[0]), 4), round(float(pad.pos[1]), 4)]
        if net not in ground and net not in supply:
            result["unserved"].append({"pad": pad.name, "net": net,
                                       "reason": "a ball of an array that is no supply and no ground ball is not fanned out yet",
                                       "first_failed": {"test": "no_room", "by": row["verdict"], "at": where}})
            continue
        if any(track.net == net and track.layer in pad.copper_layers
               and min(pad.polygon().distance(Point(track.start)), pad.polygon().distance(Point(track.end))) <= 1e-6 for track in board.tracks):
            result["kept"].append({"pad": pad.name, "net": net, "why": "the pad has a track already: nothing is added"})
            continue
        entry = pads[place[id(pad)]]
        parameters = router.parameters(net)
        clearance = float(parameters["clearance"])
        amps = rules_module.pad_amps(rules, net, pad.name) if (rules["nets"].get(net) or {}).get("amps") else None
        pad_layer = pad.copper_layers[0]
        width = _stub_width(rules, net, pad_layer, pad, amps, float(row["stub_mm"]), design)
        need = "gnd_plane" if net in ground else "region"
        sizes = [(float(parameters["via"][0]), float(parameters["via"][1]), False)]
        small = ((rules["nets"].get(net) or {}).get("via") or {}).get("smallest")
        if small and float(small["diameter"]) < sizes[0][0] - TOUCH:
            sizes.append((float(small["diameter"]), float(small["drill"]), True))
        start = (float(pad.pos[0]), float(pad.pos[1]))
        cells = sorted(((sx, sy) for sx in (-1, 1) for sy in (-1, 1)),
                       key=lambda step: (round(math.hypot(float(entry["x"]) + step[0] * pitch / 2.0 - middle[0],
                                                          float(entry["y"]) + step[1] * pitch / 2.0 - middle[1]), 6), step))
        options: List[dict] = []
        for size, drill, is_small in sizes:
            if row["verdict"] == "dog_bone":
                for sx, sy in cells:
                    at = to_board(footprint, float(entry["x"]) + sx * pitch / 2.0, float(entry["y"]) + sy * pitch / 2.0)
                    if not under.covers(Point(at)):
                        continue                              # beyond the outer row of lands: no site UNDER THE BODY
                    options.append({"via": {"kind": "via", "net": net, "at": at, "size": size, "drill": drill},
                                    "stubs": [{"kind": "track", "net": net, "layer": pad_layer, "start": start, "end": at, "width": width}],
                                    "depth": 0.0, "aside": 0, "rung": None, "in_pad": False, "small": is_small, "clearance": clearance})
            if in_pad:                                        # ... or in the land itself, where a via may stand in a pad
                options.append({"via": {"kind": "via", "net": net, "at": start, "size": size, "drill": drill}, "stubs": [],
                                "depth": 0.0, "aside": 0, "rung": None, "in_pad": True, "small": is_small, "clearance": clearance})
        pin = {"pad": pad, "net": net, "amps": amps, "need": need, "sized": _sized_for(rules, net, pad_layer, width, amps)}
        tried, done = [], None
        for option in options:
            problem = _first_problem(router, option, net, need, reach, planes, pad.copper_layers, shut, watch, serves=pad, in_pad=in_pad)
            if problem is None:
                done = option
                break
            tried.append(_tried_row(option, problem))
        if done is None:
            failed = _first_failed(tried, {
                "test": "via_in_pad" if row["verdict"] != "dog_bone" else "no_room",
                "by": ("no via fits between four lands, and none may stand in a pad on this board" if row["verdict"] != "dog_bone"
                       else "no cell under the body beside this ball"), "at": where})
            result["unserved"].append({"pad": pad.name, "net": net,
                                       "reason": f"no via site beside the ball: {failed['test']} by {failed['by']}",
                                       "first_failed": failed, "tried": tried})
            continue
        _lay(router, laid, result, pin, done)
        needed = router.vias_needed(net, pin["sized"]) if pin["sized"] else 1
        if needed > 1:                                        # (one via a ball: what its current asks for beyond that is said)
            result["short"].append({"pad": pad.name, "net": net, "amps": pin["sized"], "vias_needed": needed, "vias_laid": 1})


def _exposed_package(board, footprint, pads: Sequence[dict], shape: dict, row: dict, rules: dict, design, router, laid: List[object],
                     result: dict, wanted: set, supply: set, ground: set, reach, shut: Sequence[object], in_pad: bool, context,
                     watch: Optional[_Planes] = None) -> None:
    """A package whose exposed pad leaves no room for a via row (knowledge/research/fanout.md section 3, 'QFN and other
    exposed pads'):
      1. THE EXPOSED PAD of a net in scope gets its own vias - a centred grid at the vendors' pitch
         (`fanout.ep_pitch_mm`), at most `fanout.ep_vias_max` and never fewer than its current needs where they fit -
         each tested like every via site. They stand IN the pad: only where a via may stand in a pad at all;
      2. a pin ON THE PAD'S NET runs straight into the pad (a stub, no via of its own): the pad's vias are its way to
         the plane or the region;
      3. every other pin in scope gets a via in its own pad where that is allowed - at the inner end, the middle or
         the outer end, the neighbours settled by the dynamic programme. Where none is, the pin is `unserved` with the
         first test its nearest site failed: it leaves outward (v1's escape)."""
    limits = design.board
    hole_to_hole = float(limits.get("hole_to_hole") or 0.0)
    hole_clearance = float(limits.get("hole_clearance") or 0.0)
    order = {id(entry): number for number, entry in enumerate(pads)}
    planes = _planes(board, [net for net in ground if net in wanted])
    from .. import rules as rules_module

    def need_of(net: str) -> str:
        return "gnd_plane" if net in ground else ("region" if net in supply else "layer_change")

    # 1. the exposed pads
    result["exposed"] = []
    into: Dict[str, object] = {}                              # net -> the exposed pad (of the board) that got vias
    for entry in shape["_exposed"]:
        big = footprint.pads[order[id(entry)]]
        net = big.net
        if not net or net not in wanted:
            continue
        said = _own_vias(footprint, entry, big, need_of(net), rules, design, router, laid, result, reach, planes, shut, in_pad,
                         context, watch)
        result["exposed"].append(said)
        if said["vias"]:
            into[net] = big
    # 2. and 3. the pins of the ring, side by side
    inner = shape["_inner"]
    edge = {"left": inner[0], "top": inner[1], "right": inner[2], "bottom": inner[3]}
    free = row["free_mm"]
    tracks_of: Dict[str, List[object]] = {}
    for track in board.tracks:
        tracks_of.setdefault(track.net, []).append(track)
    for side, key, backwards in decide_module.RING:
        members = sorted(shape["_sides"].get(side) or [], key=lambda entry: entry[key], reverse=backwards)
        if not members:
            continue
        ux, uy = decide_module.INWARD[side]
        across = float(free[0]) if row["package"] == "two_row" or side in ("left", "right") else float(free[1])
        pins: List[dict] = []
        for entry in members:
            pad = footprint.pads[order[id(entry)]]
            net = pad.net
            if not net or net not in wanted or not pad.copper_layers:
                continue
            on_pad = [track for track in tracks_of.get(net, []) if track.layer in pad.copper_layers
                      and min(pad.polygon().distance(Point(track.start)), pad.polygon().distance(Point(track.end))) <= 1e-6]
            if on_pad:
                result["kept"].append({"pad": pad.name, "net": net, "why": "the pad has a track already: nothing is added"})
                continue
            parameters = router.parameters(net)
            clearance = float(parameters["clearance"])
            amps = rules_module.pad_amps(rules, net, pad.name) if (rules["nets"].get(net) or {}).get("amps") else None
            pad_layer = pad.copper_layers[0]
            width = _stub_width(rules, net, pad_layer, pad, amps, float(row["stub_mm"]), design)
            start = (float(pad.pos[0]), float(pad.pos[1]))
            foot = (edge[side], float(entry["y"])) if ux else (float(entry["x"]), edge[side])
            along_x, along_y = decide_module._size(entry)
            length = along_x if ux else along_y               # the pad's own extent along its inward axis
            judge_site = lambda option, net=net, layers=pad.copper_layers: _first_problem(                  # noqa: E731
                router, option, net, need_of(net), reach, planes, layers, shut, watch)
            options, refused = [], []
            big = into.get(net)
            if big is not None and pad_layer_of(big) == pad_layer:
                # 2. into the exposed pad of its own net: straight inward where its axis meets the pad, else the nearest way
                copper = big.polygon().buffer(-min(0.1, width))
                ahead = to_board(footprint, foot[0] + ux * across, foot[1] + uy * across)
                met = LineString([start, ahead]).intersection(copper) if not copper.is_empty else None
                points = [tuple(point) for part in getattr(met, "geoms", [met]) if part is not None and not part.is_empty
                          and part.geom_type in ("LineString", "Point") for point in part.coords] if met is not None else []
                if not points and not copper.is_empty:
                    from shapely.ops import nearest_points
                    near = nearest_points(Point(start), copper)[1]
                    points = [(near.x, near.y)]
                if points:
                    target = min(points, key=lambda point: math.hypot(point[0] - start[0], point[1] - start[1]))
                    target = (round(target[0], 6), round(target[1], 6))
                    option = {"via": None, "stubs": [{"kind": "track", "net": net, "layer": pad_layer, "start": start, "end": target,
                                                      "width": width}],
                              "depth": 0.0, "aside": 0, "rung": None, "in_pad": False, "clearance": clearance, "into": big.name,
                              "cost": math.hypot(target[0] - start[0], target[1] - start[1])}
                    problems = router._problems([dict(option["stubs"][0])])
                    if not problems:
                        options.append(option)
                    else:
                        first = problems[0]
                        where = first.get("at") or start
                        refused.append((option, {"test": TESTS.get(first.get("type"), str(first.get("type"))),
                                                 "by": str(first.get("other") or first.get("type")),
                                                 "at": [round(float(where[0]), 4), round(float(where[1]), 4)]}))
            if in_pad:
                # 3. a via in the pin's own pad: at the inner end, the middle, the outer end
                sizes = [(float(parameters["via"][0]), float(parameters["via"][1]), False)]
                small = ((rules["nets"].get(net) or {}).get("via") or {}).get("smallest")
                if small and float(small["diameter"]) < sizes[0][0] - TOUCH:
                    sizes.append((float(small["diameter"]), float(small["drill"]), True))
                for size, drill, is_small in sizes:
                    for number, back in enumerate(sorted({round(min(size / 2.0, length / 2.0), 4), round(length / 2.0, 4),
                                                           round(max(length - size / 2.0, length / 2.0), 4)})):
                        spot = (foot[0] - ux * back, foot[1] - uy * back)
                        at = to_board(footprint, spot[0], spot[1])
                        option = {"via": {"kind": "via", "net": net, "at": at, "size": size, "drill": drill}, "stubs": [],
                                  "depth": -back, "aside": 0, "rung": None, "in_pad": True, "small": is_small, "clearance": clearance,
                                  "spot": spot,
                                  "cost": UNSERVED / 4.0 + math.hypot(at[0] - start[0], at[1] - start[1]) + (0.001 if is_small else 0.0)
                                  + 0.0001 * number}
                        problem = judge_site(option)
                        if problem is None:
                            options.append(option)
                        else:
                            refused.append((option, problem))
            pins.append({"pad": pad, "net": net, "amps": amps, "need": need_of(net), "options": options, "refused": refused,
                         "width": width, "clearance": clearance, "judge": judge_site,
                         "sized": _sized_for(rules, net, pad_layer, width, amps)})
        chosen = _choose(pins, hole_to_hole, hole_clearance)
        for pin, state in zip(pins, chosen):
            pad, net = pin["pad"], pin["net"]
            others = sorted((option for number, option in enumerate(pin["options"]) if number != state), key=lambda option: option["cost"])
            done, last = None, None
            later: List[tuple] = []                           # (site, problem) of what was good when chosen and is taken by now
            for option in ([pin["options"][state]] if state is not None else []) + others:
                last = (pin["judge"](option) if option.get("via") else
                        ({"test": "foreign_copper", "by": "copper laid meanwhile", "at": list(option["stubs"][0]["end"])}
                         if router._problems([dict(option["stubs"][0])]) else None))
                if last is None:
                    done = option
                    break
                later.append((option, last))
            if done is None:
                # B-310 (c): the via sites in the pin's own pad that were tested are told like a ring's (`tried`); a pin
                # that was offered only its way into the exposed pad says the test that way failed, as before
                asked = list(pin["refused"]) + later
                tried = _told(asked)
                failed = _first_failed(tried, asked[0][1] if asked else None)
                if failed is None:
                    failed = {"test": "via_in_pad" if not in_pad else "no_room",
                              "by": ("no via may stand in a pad on this board, and the exposed pad leaves no room beside it" if not in_pad
                                     else "no site in the pin's own pad"), "at": [round(pad.pos[0], 4), round(pad.pos[1], 4)]}
                said = {"pad": pad.name, "net": net,
                        "reason": f"the exposed pad leaves no room under the body and the pin's own pad takes no via: "
                                  f"{failed['test']} by {failed['by']} - it leaves outward",
                        "first_failed": failed}
                if tried:
                    said["tried"] = tried
                result["unserved"].append(said)
                continue
            _lay(router, laid, result, pin, done)


def _router_for(board, design, rules: dict, classes: Optional[dict], layer_plan: Optional[dict], in_pad: bool):
    """v1's Router on this board, with its pours guarded (a via that would cut a pad off its pour is refused)."""
    from ..route import power as power_module
    from ..route.core import Router
    router = Router(board, design, rules_json=rules, plan=layer_plan, in_pad=in_pad)
    router.guards = [power_module.Pours(router)]
    return router


def fan_out(board, ref: str, rules: Optional[dict], design, classes: Optional[dict] = None, layer_plan: Optional[dict] = None,
            scope: str = "supply", nets: Optional[Sequence[str]] = None, reach=None, reserved=None, apply: bool = True,
            in_pad: Optional[bool] = None, router=None, context=None) -> dict:
    """The inward fan-out of one IC (module text). Raises SwitchOff while V2-FANOUT-INWARD is off, FanoutError for
    an input that is not well formed, pcbx.board.BoardError for a reference the board does not have."""
    if not improve.on(SWITCH):
        raise SwitchOff(f"pcbx.fanout.inward is behind the switch {SWITCH}: it is off (PCBX_TRY={SWITCH} turns it on for a run)")
    from ..route.core import Transaction
    started = time.perf_counter()
    rules = rules if rules is not None else {"nets": {}}
    rules.setdefault("nets", {})
    footprint = board.fp(ref)
    if context is None:
        context = params.Context(board=board, rules=rules, classes=classes, layer_plan=layer_plan)
    if in_pad is None:
        in_pad = decide_module.allows_in_pad(rules)
    wanted, supply, ground = _scope(board, rules, classes, scope, nets)
    shut = _polygons(reserved)
    pads = decide_module.pads_of(footprint)
    surface = [pad for pad in footprint.pads if pad.kind in ("smd", "connect") and pad.copper_layers]
    layer = surface[0].copper_layers[0] if surface else board.copper_layers[0]
    numbers = decide_module.inputs_for(footprint, rules, layer, context, design)
    factor = float(params.resolve("fanout.exposed_factor", context).value)
    rungs = max(1, int(params.resolve("fanout.rungs", context).value))
    reach_mm = float(params.resolve("fanout.reach_mm", context).value)
    sidesteps = max(0, int(params.resolve("fanout.sidesteps", context).value))
    row = decide_module.decide(pads, via=numbers["via"], clearance=numbers["clearance"], stub=numbers["stub"], web=numbers["web"],
                               in_pad=in_pad, smallest=numbers["smallest"], name=str(getattr(footprint, "lib_id", "") or ""),
                               exposed_factor=factor)
    result = {"ref": ref, "footprint": row["footprint"], "verdict": row["verdict"], "row": row, "scope": "nets" if nets is not None else scope,
              "pins": 0, "served": [], "stubs": [], "vias": [], "shared": [], "kept": [], "short": [], "sites_free": [],
              "unserved": [], "pin_by_pin": False, "seconds": 0.0}
    shape = decide_module.describe(pads, factor)
    ring = {id(entry) for members in shape["_sides"].values() for entry in members}
    exposed = [footprint.pads[number] for number, entry in enumerate(pads) if any(entry is other for other in shape["_exposed"])]
    in_scope = [footprint.pads[number] for number, entry in enumerate(pads)
                if (id(entry) in ring if ring else footprint.pads[number] in surface)
                and footprint.pads[number].net and footprint.pads[number].net in wanted]
    result["pins"] = len(in_scope)
    array = shape["package"] == "array" and (row["verdict"] == "dog_bone" or (row["verdict"] == "inward_via_in_pad" and in_pad)) \
        and bool(row.get("pitch_mm")) and any(pad.net in ground or pad.net in supply for pad in in_scope)
    if row["verdict"] == "exposed_pad" or array:            # their own handling: the pad's vias, the pins into the pad or in
        mark = board.mark()                                 # their pads; the balls of an array one by one (B-308)
        own_router = router is None
        if own_router:
            router = _router_for(board, design, rules, classes, layer_plan, in_pad)
        laid: List[object] = []
        try:
            if array:
                result["pin_by_pin"] = True
                _dog_bones(board, footprint, pads, shape, row, rules, design, router, laid, result, in_scope, supply, ground, reach,
                           shut, in_pad, _Planes(router, footprint))
            else:
                _exposed_package(board, footprint, pads, shape, row, rules, design, router, laid, result, wanted, supply, ground,
                                 reach, shut, in_pad, context, _Planes(router, footprint))
        except Exception:
            _take_back(board, mark, router, laid, own_router)
            raise
        if not apply:
            _take_back(board, mark, router, laid, own_router)
        for name in ("stubs", "vias", "kept", "short", "unserved", "sites_free"):
            result[name].sort(key=lambda entry: _pad_key(entry["pad"]))
        result["served"].sort(key=_pad_key)
        result.pop("_served", None)
        result["seconds"] = round(time.perf_counter() - started, 3)
        return result
    # B-308: PIN BY PIN. The table's verdict is for a FULL fan-out - every pin of the ring with its via, two rows, the
    # stubs of one row between the vias of the other. `outward` there says nothing of the few supply and ground pins of
    # the default scope: each of them is tried alone - its own ladder straight inward of its pad, the rows behind and
    # the sites beside, every site by the exact check - on a package whose pads stand in rows round a free room
    alone: List[object] = []
    if row["verdict"] not in ("inward", "inward_via_in_pad"):
        if (row["verdict"] == "outward" and shape["package"] in ("two_row", "quad") and shape["_inner"]
                and row.get("setback_mm") is not None and row.get("row_depth_mm") is not None):
            alone = [pad for pad in in_scope if pad.net in ground or pad.net in supply]
        for pad in sorted(in_scope, key=lambda pad: pad.name):
            if any(pad is other for other in alone):
                continue
            x, y = pad.pos
            result["unserved"].append({"pad": pad.name, "net": pad.net, "reason": f"the package takes no inward fan-out: {row['reason']}",
                                       "first_failed": {"test": "no_room", "by": row["verdict"], "at": [round(x, 4), round(y, 4)]}})
        for big in exposed:                                   # (an exposed pad on a net in scope is named too)
            if big.net and big.net in wanted:
                holes = _own_holes(footprint, big)            # (its own plated holes carry it: nothing failed)
                result.setdefault("exposed", []).append({
                    "pad": big.name, "net": big.net, "vias": 0, "vias_needed": 0 if holes else 1, "by": [],
                    "needs": "gnd_plane" if big.net in ground else ("region" if big.net in supply else "layer_change"),
                    "first_failed": None if holes else
                    {"test": "no_room", "by": row["verdict"], "at": [round(big.pos[0], 4), round(big.pos[1], 4)]},
                    **({"own_holes": holes} if holes else {})})
        if not alone:
            result["seconds"] = round(time.perf_counter() - started, 3)
            return result
    result["pin_by_pin"] = bool(alone)

    mark = board.mark()
    own_router = router is None
    if own_router:
        router = _router_for(board, design, rules, classes, layer_plan, in_pad)
    laid: List[object] = []
    limits = design.board
    hole_to_hole = float(limits.get("hole_to_hole") or 0.0)
    hole_clearance = float(limits.get("hole_clearance") or 0.0)
    planes = _planes(board, [net for net in ground if net in wanted])
    watch = _Planes(router, footprint)                        # the copper areas under the part, as they will be filled
    tracks_of: Dict[str, List[object]] = {}
    for track in board.tracks:
        tracks_of.setdefault(track.net, []).append(track)
    pitch, pad_width, web = float(row["pitch_mm"]), float(row["pad_mm"][0]), float(row["web_mm"])
    free = row["free_mm"]
    pattern = decide_module.sites(pads, row, factor)
    served: Dict[int, dict] = {}                              # index of the pad in footprint.pads -> its via row
    inner = shape["_inner"]                                   # the free room under the body, in the footprint's frame
    if alone:                                                 # B-308: the first site of each such pin, straight inward of its pad
        own_pins = {id(pad) for pad in alone}
        place = {id(entry): number for number, entry in enumerate(pads)}
        ends = {"left": inner[0], "top": inner[1], "right": inner[2], "bottom": inner[3]}
        for side, key, backwards in decide_module.RING:
            ux, uy = decide_module.INWARD[side]
            for entry in sorted(shape["_sides"].get(side) or [], key=lambda entry: entry[key], reverse=backwards):
                if id(footprint.pads[place[id(entry)]]) not in own_pins:
                    continue
                foot = (ends[side], float(entry["y"])) if ux else (float(entry["x"]), ends[side])
                pattern.append({"pad": entry.get("number"), "index": place[id(entry)], "net": entry.get("net"), "side": side, "row": 0,
                                "at": [foot[0] + ux * float(row["setback_mm"]), foot[1] + uy * float(row["setback_mm"])],
                                "ok": False, "why": "tried alone: the table's pattern has no site here"})
        for pad in alone:                                     # (a pin of the scope that stands on no side: named, not lost)
            if not any(footprint.pads[site["index"]] is pad for site in pattern):
                result["unserved"].append({"pad": pad.name, "net": pad.net, "reason": "the pad stands on no side of the package's ring",
                                           "first_failed": {"test": "no_room", "by": row["verdict"],
                                                            "at": [round(pad.pos[0], 4), round(pad.pos[1], 4)]}})
    box_of_body = Polygon([to_board(footprint, x, y) for x, y in ((inner[0], inner[1]), (inner[2], inner[1]), (inner[2], inner[3]),
                                                                  (inner[0], inner[3]))]) if inner else None
    # UNDER THE BODY: inside the hull of the part's pads, its edge included - no via of this fan-out stands beyond it
    under = unary_union([pad.polygon() for pad in footprint.pads]).convex_hull.buffer(TOUCH)
    # THE PINS THAT NEED THEIR PLANE GO FIRST, all round the ring, then the others (B-302's repair): the supply and
    # ground pins of a part get, under `scope="all"`, exactly the sites the default scope gives them - while the copper
    # round them is whole - and every via laid after them is asked whether its clearance hole would cut one of them
    # off (`_Planes.cuts`). Where only one kind is in scope - the default scope - the ring is gone round once, as before.
    # (Tried the other way, 2026-12-07, on the CHECKER's LQFP-48: all pins of a side chosen together, the supply pins
    # only LAID first - four more signal pins found a site and a ground pin at a corner lost its own.)
    kinds = {(site_pad.net in ground or site_pad.net in supply) for site_pad in (footprint.pads[site["index"]] for site in pattern)
             if site_pad.net and site_pad.net in wanted}
    waves = (True, False) if len(kinds) == 2 else (None,)
    try:
        for wave, side in [(wave, side) for wave in waves for side in ("left", "bottom", "right", "top")]:
            members = [site for site in pattern if site["side"] == side]
            if not members:
                continue
            across = float(free[0]) if row["package"] == "two_row" or side in ("left", "right") else float(free[1])
            ux, uy = decide_module.INWARD[side]
            pins: List[dict] = []
            for site in members:
                pad = footprint.pads[site["index"]]
                if not pad.net or pad.net not in wanted:
                    continue
                if wave is not None and (pad.net in ground or pad.net in supply) != wave:
                    continue
                net = pad.net
                on_pad = [track for track in tracks_of.get(net, []) if track.layer in pad.copper_layers
                          and min(pad.polygon().distance(Point(track.start)), pad.polygon().distance(Point(track.end))) <= 1e-6]
                if on_pad:
                    result["kept"].append({"pad": pad.name, "net": net, "why": "the pad has a track already: nothing is added"})
                    continue
                parameters = router.parameters(net)
                clearance = float(parameters["clearance"])
                amps = None
                if net in rules["nets"] and rules["nets"][net].get("amps"):
                    from .. import rules as rules_module
                    amps = rules_module.pad_amps(rules, net, pad.name)
                pad_layer = pad.copper_layers[0]
                width = _stub_width(rules, net, pad_layer, pad, amps, float(row["stub_mm"]), design)
                need = "gnd_plane" if net in ground else ("region" if net in supply else "layer_change")
                sizes = [(float(parameters["via"][0]), float(parameters["via"][1]), False)]
                small = ((rules["nets"].get(net) or {}).get("via") or {}).get("smallest")
                if small and float(small["diameter"]) < sizes[0][0] - TOUCH:
                    sizes.append((float(small["diameter"]), float(small["drill"]), True))
                # the point of the side's inner line on this pin's axis, in the footprint's frame
                back = float(row["setback_mm"]) + site["row"] * float(row["row_depth_mm"])
                foot = (site["at"][0] - ux * back, site["at"][1] - uy * back)
                start = (float(pad.pos[0]), float(pad.pos[1]))
                frame = {"footprint": footprint, "foot": foot, "inward": (ux, uy), "start": start, "across": across,
                         "pitch": pitch, "pad_width": pad_width, "web": web, "net": net, "layer": pad_layer, "width": width,
                         "clearance": clearance, "sizes": sizes, "in_pad": in_pad, "under": under}
                judge_site = lambda option, net=net, need=need, layers=pad.copper_layers, pad=pad: _first_problem(      # noqa: E731
                    router, option, net, need, reach, planes, layers, shut, watch, serves=pad, in_pad=in_pad)
                options, refused = _ladder(frame, range(rungs), (0,), judge_site)
                wider = None                                     # the sites behind and beside the first rows: asked for only
                if not options:                                  # where the pin's own first sites are all taken
                    wider = _ladder(frame, _behind(frame, rungs, reach_mm), tuple(range(-sidesteps, sidesteps + 1)), judge_site,
                                    skip={_site_key(option) for option, _problem in refused})
                    options = wider[0]
                    refused = list(refused) + list(wider[1])     # (B-308: every site that was asked is told: `tried`)
                pins.append({"pad": pad, "index": site["index"], "net": net, "amps": amps, "need": need, "options": options,
                             "refused": refused, "width": width, "clearance": clearance, "foot": foot, "frame": frame,
                             "judge": judge_site, "wider": wider is not None,
                             "sized": _sized_for(rules, net, pad_layer, width, amps)})
            if not pins:
                continue
            if alone:
                # B-308: TWO PINS OF DIFFERENT NETS SIDE BY SIDE (the supply pairs of a controller): with both vias straight
                # inward the second stub cannot pass the first via at a fine pitch. Each of the two is offered the sites
                # behind the first rows and beside its axis as well, so that the side's programme can take a pair that
                # keeps its distances (the one splays to the left, the other to the right)
                for number, pin in enumerate(pins):
                    if pin["wider"]:
                        continue
                    beside = [other for other in pins[max(0, number - 1):number + 2] if other is not pin and other["net"] != pin["net"]
                              and math.hypot(other["foot"][0] - pin["foot"][0], other["foot"][1] - pin["foot"][1]) <= 1.5 * pitch + TOUCH]
                    if not beside:
                        continue
                    asked = {_site_key(option) for option in pin["options"]} | {_site_key(option) for option, _problem in pin["refused"]}
                    more, more_refused = _ladder(pin["frame"], _behind(pin["frame"], rungs, reach_mm),
                                                 tuple(range(-sidesteps, sidesteps + 1)), pin["judge"], skip=asked)
                    pin["options"] = list(pin["options"]) + list(more)
                    pin["refused"] = list(pin["refused"]) + list(more_refused)
                    pin["wider"] = True
            chosen = _choose(pins, hole_to_hole, hole_clearance)
            for pin, state in zip(pins, chosen):
                pad, net = pin["pad"], pin["net"]
                others = sorted((option for number, option in enumerate(pin["options"]) if number != state), key=_nearest_first)
                order = ([pin["options"][state]] if state is not None else []) + others
                done, last = None, None
                later: List[tuple] = []                       # (site, problem) of what was good when chosen and is taken by now
                for option in order:                          # the chosen site, then the others, nearest first
                    last = pin["judge"](option)
                    if last is None:
                        done = option
                        break
                    later.append((option, last))
                if done is None and not pin["wider"]:         # what stands by now took them all: behind and beside the first rows
                    asked = {_site_key(option) for option in pin["options"]} | {_site_key(option) for option, _problem in pin["refused"]}
                    more, more_refused = _ladder(pin["frame"], _behind(pin["frame"], rungs, reach_mm),
                                                 tuple(range(-sidesteps, sidesteps + 1)), pin["judge"], skip=asked)
                    later += list(more_refused)
                    done = min(more, key=_nearest_first) if more else None
                if done is None:                              # no site of its own: a via of its net that stands near, shared
                    shared = _share(router, pin, reach_mm + float(row["setback_mm"]) + across / 2.0, box_of_body)
                    if shared is not None:
                        _lay(router, laid, result, pin, shared)
                        result["shared"].append({"pad": pad.name, "net": net, "at": list(shared["shares"]["at"]),
                                                 "via": shared["shares"]["uuid"]})
                        continue
                if done is None:
                    # B-308: EVERY site the pin was offered, with the first test it failed (the nearest site first);
                    # B-310: each site once, and `first_failed` is the first row of it
                    tried = _told(list(pin["refused"]) + later)
                    failed = _first_failed(tried, {"test": "no_room", "by": "no site on the pin's axis",
                                                   "at": [round(pad.pos[0], 4), round(pad.pos[1], 4)]})
                    result["unserved"].append({"pad": pad.name, "net": net,
                                               "reason": f"no via site under the body: {failed['test']} by {failed['by']}",
                                               "first_failed": failed, "tried": tried})
                    continue
                via_row = _lay(router, laid, result, pin, done)
                served[pin["index"]] = via_row
                stub_layer, stub_width = done["stubs"][-1]["layer"], done["stubs"][-1]["width"]
                # a pin on the net of the exposed pad: its stub runs on into the pad, which so shares the pin's via
                # (not into a pad that brings plated holes of its own: it stands on its planes already)
                for big in exposed:
                    if big.net != net or pad_layer_of(big) != stub_layer or _own_holes(footprint, big):
                        continue
                    spot = Point(done["via"]["at"])
                    copper = big.polygon()
                    if copper.is_empty or copper.contains(spot):
                        continue
                    ahead = to_board(footprint, done["spot"][0] + ux * across, done["spot"][1] + uy * across)
                    inside = LineString([done["via"]["at"], ahead]).intersection(copper.buffer(-min(0.1, stub_width)))
                    if inside.is_empty:
                        continue                              # the pin's axis runs past the exposed pad
                    points = [tuple(point) for part in getattr(inside, "geoms", [inside])
                              if part.geom_type in ("LineString", "Point") for point in part.coords]
                    if not points:
                        continue
                    target = min(points, key=lambda point: math.hypot(point[0] - done["via"]["at"][0], point[1] - done["via"]["at"][1]))
                    target = (round(target[0], 6), round(target[1], 6))
                    link = {"kind": "track", "net": net, "layer": stub_layer, "start": done["via"]["at"], "end": target, "width": stub_width}
                    if router._problems([dict(link)]):
                        continue
                    transaction = Transaction(router)
                    items = list(transaction.lay([dict(link)]))
                    transaction.commit()
                    laid.extend(items)
                    for item in items:
                        result["stubs"].append({"pad": pad.name, "net": net, "layer": link["layer"], "points": [list(link["start"]), list(target)],
                                                "width_mm": link["width"], "uuid": item.uuid, "into": big.name})
                    break
                # a current that needs more than one via: the others behind the first, straight inward of it
                needed = router.vias_needed(net, pin["sized"]) if pin["sized"] else 1
                count, depth, before = 1, done["depth"], done["via"]["at"]
                size, drill = done["via"]["size"], done["via"]["drill"]
                while count < needed:
                    step = decide_module._up(max(size, drill + hole_to_hole))
                    depth += step
                    if depth + size / 2.0 > across / 2.0 + TOUCH:
                        break
                    gone = depth - done["depth"]
                    at = to_board(footprint, done["spot"][0] + ux * gone, done["spot"][1] + uy * gone)
                    more = {"via": {"kind": "via", "net": net, "at": at, "size": size, "drill": drill},
                            "stubs": [{"kind": "track", "net": net, "layer": stub_layer, "start": before, "end": at, "width": stub_width}]}
                    if pin["judge"](more) is not None:
                        break
                    transaction = Transaction(router)
                    items = list(transaction.lay([dict(more["via"])] + [dict(stub) for stub in more["stubs"]]))
                    transaction.commit()
                    laid.extend(items)
                    for item in items:
                        router.capacity[item.uuid] = float(pin["sized"])
                        if type(item).__name__ == "Via":
                            result["vias"].append({**via_row, "at": [at[0], at[1]], "rung": None, "in_pad": False, "aside": done["aside"],
                                                   "uuid": item.uuid})
                        else:
                            result["stubs"].append({"pad": pad.name, "net": net, "layer": stub_layer,
                                                    "points": [list(before), list(at)], "width_mm": stub_width, "uuid": item.uuid})
                    count, before = count + 1, at
                if count < needed:
                    result["short"].append({"pad": pad.name, "net": net, "amps": pin["sized"], "vias_needed": needed, "vias_laid": count})
        # AN EXPOSED PAD ON A NET IN SCOPE IS IN A LIST WHATEVER HAPPENS (the CHECKER's finding of 2026-12-07: eight such
        # pads on six boards were in none): the pins of its net that ran into it carry it (`by`); where none did, it gets
        # its own vias like the pad of an `exposed_pad` package - where a via may stand in a pad
        result["exposed"] = []
        for number, entry in enumerate(pads):
            big = footprint.pads[number]
            if not any(entry is other for other in shape["_exposed"]) or not big.net or big.net not in wanted:
                continue
            need = "gnd_plane" if big.net in ground else ("region" if big.net in supply else "layer_change")
            fed = sorted({stub["pad"] for stub in result["stubs"] if stub.get("into") == big.name}, key=_pad_key)
            holes = _own_holes(footprint, big)
            if fed:
                said = {"pad": big.name, "net": big.net, "needs": need, "vias": sum(1 for via in result["vias"] if via["pad"] in fed),
                        "vias_needed": 1, "first_failed": None}
            elif holes:                                       # its own plated holes carry it: nothing is asked of the fan-out
                said = {"pad": big.name, "net": big.net, "needs": need, "vias": 0, "vias_needed": 0, "first_failed": None,
                        "own_holes": holes}
            else:
                said = _own_vias(footprint, entry, big, need, rules, design, router, laid, result, reach, planes, shut, in_pad,
                                 context, watch)
            said["by"] = fed
            result["exposed"].append(said)
        # the sites of the pattern nobody took: free for whoever needs a way through (an area's feed-throughs)
        size, drill = float(row["via"]["diameter_mm"]), float(row["via"]["drill_mm"])
        for site in pattern:
            if not site["ok"] or site["index"] in served:
                continue
            pad = footprint.pads[site["index"]]
            if not pad.net:
                continue                                      # (a pin without a net: nobody to ask the rules for)
            at = to_board(footprint, site["at"][0], site["at"][1])
            if any(float(polygon.distance(Point(at))) < size / 2.0 - TOUCH for polygon in shut):
                continue
            if not router._problems([{"kind": "via", "net": pad.net or "", "at": at, "size": size, "drill": drill}]):
                result["sites_free"].append({"at": [at[0], at[1]], "side": site["side"], "pad": pad.name, "net": pad.net or ""})
    except Exception:
        _take_back(board, mark, router, laid, own_router)
        raise
    if not apply:
        _take_back(board, mark, router, laid, own_router)
    for name in ("stubs", "vias", "kept", "short", "unserved", "sites_free"):
        result[name].sort(key=lambda entry: _pad_key(entry["pad"]))      # (stable: the pieces of one pin stay in the order laid)
    result["served"].sort(key=_pad_key)
    result.pop("_served", None)
    result["seconds"] = round(time.perf_counter() - started, 3)
    return result


def _pad_key(name: str) -> tuple:
    """Pad names in their natural order: U1.2 before U1.10."""
    ref, _, number = name.rpartition(".")
    return (ref, 0, int(number), "") if number.isdigit() else (ref, 1, 0, number)


def pad_layer_of(pad) -> Optional[str]:
    """The copper layer of a surface pad as the model has it now (None: a pad without copper)."""
    layers = pad.copper_layers
    return layers[0] if layers else None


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


# ------------------------------------------------------------------ B-501: the fan-out asks the nudge (V2-NUDGE-FANOUT)
def nudge_on() -> bool:
    return bool(improve.on(NUDGE_SWITCH))


def nudge_with(board, design, classes: Optional[dict] = None, in_pad: bool = False, project=None,
               layer_plan: Optional[dict] = None, parts: Optional[Sequence[str]] = None, context=None) -> dict:
    """What `fan_out_board(nudge=)` takes, made for `board`: the placement model ON THIS BOARD OBJECT (pcbx.place.model
    - its moves are moves of this board: `board.mark()` / `board.undo` take them back), with the project's rules for
    what keeps its place (locked, connectors, the owner's `fixed` list ...) where a `project` is given, and the
    placement plan (pcbx.place.candidates.Plan: no rule distance gives way to a nudge) where one can be made.
    `parts`: only these may move (None: every part the model lets move). -> {"model", "plan", "parts", "context",
    "said": why there is no plan | ""}."""
    from ..place import model as model_module
    said = ""
    plan = None
    if project is not None:
        from ..place import poses
        severities = project.pro.severities if project.pro is not None else {}
        model = model_module.Model(board, rules=design, severities=severities, fixed=model_module.profile_fixed(project),
                                   classes=classes, via_in_pad=bool(in_pad), closed_poses=poses.closed_poses(project))
        try:
            from ..place import candidates
            plan = candidates.Plan(project, classes, model=model, layer_plan=layer_plan)
        except Exception as error:                            # another package's: the nudge then asks legality alone
            said = f"no placement plan could be made ({type(error).__name__}: {str(error)[:120]}): rule distances are not asked"
    else:
        model = model_module.Model(board, rules=design, classes=classes, via_in_pad=bool(in_pad))
        said = "no project was given: the placement plan's rule distances are not asked"
    return {"model": model, "plan": plan, "parts": None if parts is None else set(parts), "context": context, "said": said}


def _pad_named(board, by: str):
    """The pad a `first_failed.by` names - `pad <ref>.<number>`, the exact check's own name for copper of another net,
    or B-310's `... would lie on pad <ref>.<number> of its own net ...` - as (footprint, pad); None where the words
    name no pad of this board."""
    words = str(by)
    name = None
    if words.startswith("pad ") and " " not in words[4:]:
        name = words[4:]
    elif " lie on pad " in words and " of its own net" in words:
        name = words.split(" lie on pad ", 1)[1].split(" of its own net", 1)[0].strip()
    if not name or "." not in name:
        return None
    ref, _, number = name.rpartition(".")
    try:
        footprint = board.fp(ref)
    except Exception:                                         # (pcbx.board.BoardError: no such part)
        return None
    for pad in footprint.pads:
        if pad.name == name:
            return footprint, pad
    return None


def _nudge_need(board, router, rules: dict, design, part: dict, entry: dict, in_pad: bool) -> Tuple[Optional[dict], str]:
    """What the FIRST site of an unserved pin lacks beside the two-pad part that stopped it - measured on the copper:
    the via's land (a through via passes every layer) and, where the part's pad lies on the stub's layer, the stub from
    the pin's pad to the site, each with the clearance the two nets keep; for a pad of the pin's OWN net on a board
    where no via may stand in a pad, the land alone. -> ({"part", "pad", "needed_mm", "room_mm", "at", "layer"}, "") -
    `needed_mm` less `room_mm` is what is missing, `at` the place of the cut - or (None, why nothing is asked)."""
    failed = entry.get("first_failed") or {}
    if failed.get("test") not in NUDGE_TESTS or not failed.get("at"):
        return None, ""
    named = _pad_named(board, failed.get("by"))
    if named is None:
        return None, ""
    footprint, blocker = named
    if len(footprint.pads) != 2:
        return None, ""                                       # (not a two-pad part: moving it is the placer's step)
    net = entry["net"]
    pin = next((pad for pad in board.fp(part["ref"]).pads if pad.name == entry["pad"]), None)
    if pin is None or not pin.copper_layers:
        return None, ""
    tried = entry.get("tried") or []
    half = float(tried[0]["via_mm"] if tried else router.parameters(net)["via"][0]) / 2.0
    site = Point(float(failed["at"][0]), float(failed["at"][1]))
    shape = blocker.polygon()
    if shape is None or shape.is_empty:
        return None, ""
    if blocker.net == net:
        if in_pad:
            return None, ""                                   # (a via may stand in a pad here: the pad is not in its way)
        needs = [(half, float(shape.distance(site)), site)]   # the land may not lie on the pad
    else:
        clearance = max(float(router.parameters(net)["clearance"]),
                        float(router.parameters(blocker.net)["clearance"]) if blocker.net else 0.0,
                        float(getattr(blocker, "clearance_override", 0.0) or 0.0))
        needs = [(half + clearance, float(shape.distance(site)), site)]
        layer = pin.copper_layers[0]
        if layer in (blocker.copper_layers or ()):            # the stub runs on the part's own layer
            amps = None
            if net in rules["nets"] and rules["nets"][net].get("amps"):
                from .. import rules as rules_module
                amps = rules_module.pad_amps(rules, net, pin.name)
            width = _stub_width(rules, net, layer, pin, amps, float((part.get("row") or {}).get("stub_mm") or 0.2), design)
            stub = LineString([(float(pin.pos[0]), float(pin.pos[1])), (site.x, site.y)])
            if stub.length > TOUCH:
                from shapely.ops import nearest_points
                needs.append((width / 2.0 + clearance, float(shape.distance(stub)), nearest_points(stub, shape)[0]))
    need, have, throat = max(needs, key=lambda row: row[0] - row[1])
    if need - have <= TOUCH:
        return None, (f"pad {blocker.name} is named by the first site and is not what it lacks room for: it stands "
                      f"{have:.3f} mm off where {need:.3f} mm are needed")
    return {"part": footprint.ref, "pad": blocker.name, "needed_mm": round(need + NUDGE_SPARE_MM, 4), "room_mm": round(have, 4),
            "at": (round(float(throat.x), 4), round(float(throat.y), 4)), "layer": (blocker.copper_layers or [None])[0]}, ""


def _clear_of(board, router, ref: str) -> str:
    """Does the copper that stands on the board keep its clearance to the pads of the part `ref` where it stands NOW?
    -> "" (it does), or the first item that does not, in words. The last word after a nudge: the placement model's
    legality knows the copper of its own making; this reads the board."""
    for pad in board.fp(ref).pads:
        shape = pad.polygon()
        if shape is None or shape.is_empty:
            continue
        layers = set(pad.copper_layers or ())
        x0, y0, x1, y1 = shape.bounds
        for item in list(board.vias) + list(board.tracks):
            if item.net == pad.net:
                continue
            track = hasattr(item, "start")
            if track and item.layer not in layers:
                continue
            if not track and not (layers & set(getattr(item, "layers", None) or layers)):
                continue
            keep = max(float(router.parameters(item.net)["clearance"]) if item.net else 0.0,
                       float(router.parameters(pad.net)["clearance"]) if pad.net else 0.0,
                       float(getattr(pad, "clearance_override", 0.0) or 0.0))
            reach = keep + (float(item.width) if track else float(item.size)) / 2.0 + 0.5
            ix, iy = (item.start if track else (item.x, item.y))
            if track:
                (ax, ay), (bx, by) = item.start, item.end
                if max(ax, bx) + reach < x0 or min(ax, bx) - reach > x1 or max(ay, by) + reach < y0 or min(ay, by) - reach > y1:
                    continue
            elif ix + reach < x0 or ix - reach > x1 or iy + reach < y0 or iy - reach > y1:
                continue
            gap = float(item.shape.distance(shape))
            if gap < keep - TOUCH:
                what = f"a track of {item.net} on {item.layer}" if track else f"a via of {item.net} at ({item.x:g}, {item.y:g})"
                return f"{what} would stand {gap:.3f} mm from pad {pad.name} where {keep:g} mm are kept"
    return ""


def _in_step(router) -> None:
    """A part of the board stands elsewhere (a nudge, or one taken back): the router reads the board again."""
    from ..route import ripup
    ripup.refresh(router)
    try:
        vars(router).pop("_fanout_surface_pads", None)        # (`_pad_under` keeps the pads' shapes by net)
    except TypeError:
        pass


def _nudge_round(board, parts: List[dict], order: Sequence[str], router, rules: dict, design, classes, layer_plan, scope: str,
                 nets, reach, reserved, in_pad: bool, context, nudge: dict) -> List[dict]:
    """B-501 (F5-2: PATH FIRST, SPACE SECOND - here the space): every pin the fan-out left `unserved` whose first site
    was stopped by a pad of a TWO-PAD PART asks pcbx.nudge.widen for the smallest legal move of that part - away from
    the site, by what the via's land or the stub lacks (`_nudge_need`) - and then its IC is fanned out ONCE more.
    THE NUDGE STANDS only where that pin is then served and every piece of copper on the board keeps its clearance to
    the part where it stands now (`_clear_of`); else the board is as it was (`board.undo`: the move and the copper of
    the second pass). A part on whose pads copper ends already is not moved - the fan-out lays no net again -, nor one
    the caller does not let move (`nudge["parts"]`), nor one the placement model keeps (fixed, locked, outside its
    area, more than two pads: pcbx.nudge says which). One nudge a pin, NUDGES_A_PART a part, NUDGES_A_BOARD a call:
    the bound is work. `parts` (the results of `fan_out`) are brought up to date in place.
    -> [{"pad", "net", "part", "by": the pad that stood in the way, "moves": pcbx.nudge's own rows, "served": the pin
         has its site now - by its own nudge (`moves`) or by a later pin's (`moves` empty, said in `why`) -,
         "also": [other pins of the IC that found a site with it], "why"}] - a row for every pin that asked."""
    from .. import nudge as nudge_module
    model, plan, allowed = nudge["model"], nudge.get("plan"), nudge.get("parts")
    if getattr(model, "board", None) is not board:
        raise FanoutError("nudge: the placement model stands on another board object than the fan-out's - its moves would "
                          "move nothing here (inward.nudge_with(board, ...) makes one for this board)")
    rows: List[dict] = []
    moved: Dict[str, int] = {}
    by_ref = {part["ref"]: part for part in parts}
    for ref in order:
        part = by_ref.get(ref)
        if part is None:
            continue
        for entry in list(part["unserved"]):
            if len(rows) >= NUDGES_A_BOARD:
                return rows
            if not any(entry is other for other in part["unserved"]):
                continue                                      # (a nudge for another pin of this IC served it already)
            need, why = _nudge_need(board, router, rules, design, part, entry, in_pad)
            if need is None:
                if why:
                    rows.append({"pad": entry["pad"], "net": entry["net"], "part": None, "by": (entry.get("first_failed") or {}).get("by"),
                                 "moves": [], "served": False, "also": [], "why": why})
                continue
            row = {"pad": entry["pad"], "net": entry["net"], "part": need["part"], "by": need["pad"], "moves": [], "served": False,
                   "also": [], "why": ""}
            rows.append(row)
            if allowed is not None and need["part"] not in allowed:
                row["why"] = f"{need['part']} is not a part the caller lets move"
                continue
            if moved.get(need["part"], 0) >= NUDGES_A_PART:
                row["why"] = f"{need['part']} was moved {NUDGES_A_PART} times in this call already"
                continue
            mark = board.mark()
            try:
                answer = nudge_module.widen(model, [f"part:{need['part']}", "throat"], need["needed_mm"], need["layer"],
                                            at=need["at"], room_mm=need["room_mm"], plan=plan, context=nudge.get("context"))
            except nudge_module.NudgeError as error:
                row["why"] = f"the nudge could not be asked: {error}"
                continue
            if not answer["ok"] or not answer["moves"]:
                row["why"] = answer["said"] or "; ".join(f"{said['id']} - {said['why']}" for said in answer["refused"]) or "no move"
                continue
            moved[need["part"]] = moved.get(need["part"], 0) + 1
            if answer["relaid"]:
                board.undo(mark)
                _in_step(router)
                row["why"] = (f"copper of {', '.join(answer['relaid'][:4])} ends on {need['part']}: the fan-out lays no net "
                              f"again, the part stays")
                continue
            _in_step(router)
            again = None
            problem = _clear_of(board, router, need["part"])
            if not problem:
                again = fan_out(board, ref, rules, design, classes=classes, layer_plan=layer_plan, scope=scope, nets=nets,
                                reach=reach, reserved=reserved, apply=True, in_pad=in_pad, router=router, context=context)
                if entry["pad"] not in again["served"]:
                    left = next((other for other in again["unserved"] if other["pad"] == entry["pad"]), None)
                    failed = (left or {}).get("first_failed") or {}
                    problem = (f"{need['part']} moved by {answer['moves'][0]['mm']:.3f} mm and the pin still has no site "
                               f"({failed.get('test', 'not asked')} by {failed.get('by', 'nothing named')})")
                else:
                    problem = _clear_of(board, router, need["part"])
            if problem:
                board.undo(mark)                              # the move, and what the second pass laid: as it was
                _in_step(router)
                row["why"] = f"{problem}: taken back"
                continue
            row.update(moves=answer["moves"], served=True, why=answer["said"],
                       also=sorted((name for name in again["served"] if name != entry["pad"]), key=_pad_key))
            for earlier in rows:                              # a pin that asked in vain before and has its site with THIS move
                if earlier is not row and not earlier["served"] and earlier["pad"] in again["served"]:
                    earlier.update(served=True, why=f"{earlier['why']} - served after all by the move of {need['part']} "
                                                    f"for {entry['pad']}")
            for name in ("served", "stubs", "vias", "shared", "short"):
                part[name] = list(part[name]) + list(again[name])
            for name in ("unserved", "sites_free"):
                part[name] = list(again[name])
            if "exposed" in again:
                part["exposed"] = again["exposed"]
            for name in ("stubs", "vias", "short", "unserved", "sites_free"):
                part[name].sort(key=lambda said: _pad_key(said["pad"]))
            part["served"].sort(key=_pad_key)
    return rows


def fan_out_board(board, rules: Optional[dict], design, classes: Optional[dict] = None, layer_plan: Optional[dict] = None,
                  scope: str = "supply", refs: Optional[Sequence[str]] = None, nets: Optional[Sequence[str]] = None, reach=None,
                  reserved=None, apply: bool = True, in_pad: Optional[bool] = None, router=None, context=None,
                  deadline: Optional[float] = None, nudge: Optional[dict] = None) -> dict:
    """The fan-out of every IC of a board (the rows of pcbx.fanout.table; `refs`: only these), one after the other on
    ONE router: the part with the most pins in scope first (its sites are the scarcest), then by reference - so that
    two parts that share room are settled in a fixed order. `deadline` (B-303; a value of time.perf_counter()): a part
    that is not begun before it is left out and named in `late` - the caller's time is over, its pins leave outward.
    `nudge` (B-501, behind V2-NUDGE-FANOUT; `nudge_with(board, ...)` makes it): the placement model on THIS board, so
    that a pin a two-pad part stopped can ask for the smallest move of that part and be tried once more
    (`_nudge_round`). None, or the switch off: nothing moves and the result has no key more.
    -> {"parts": [the result of `fan_out` per part], "order", "late": [ref], "totals": {"parts", "pins", "served",
    "vias", "unserved", "kept", "short"}, "sites_judged": how many sites the exact check was asked (a figure of work
    that is no time: the same input gives the same number), "seconds"} - and, where the nudge was asked for,
    "nudged": [the rows of `_nudge_round`] with `totals["nudged"]`: how many of them stand."""
    if not improve.on(SWITCH):
        raise SwitchOff(f"pcbx.fanout.inward is behind the switch {SWITCH}: it is off (PCBX_TRY={SWITCH} turns it on for a run)")
    started = time.perf_counter()
    rules = rules if rules is not None else {"nets": {}}
    rules.setdefault("nets", {})
    if context is None:
        context = params.Context(board=board, rules=rules, classes=classes, layer_plan=layer_plan)
    if in_pad is None:
        in_pad = decide_module.allows_in_pad(rules)
    rows = decide_module.table(board, rules, in_pad=in_pad, context=context, classes=classes, design=design)
    known = {row["ref"] for row in rows}
    if refs is not None:
        missing = [ref for ref in refs if ref not in known]
        if missing:
            raise FanoutError("refs names parts that are no IC of this board: " + ", ".join(map(str, missing[:8])))
        rows = [row for row in rows if row["ref"] in set(refs)]
    wanted, _supply, _ground = _scope(board, rules, classes, scope, nets)
    weight = {row["ref"]: sum(1 for pad in board.fp(row["ref"]).pads if pad.net and pad.net in wanted) for row in rows}
    order = sorted((row["ref"] for row in rows), key=lambda ref: (-weight[ref], ref))
    mark = board.mark()
    asked = _ASKED[0]
    own_router = router is None
    if own_router and any(weight.values()):                   # ONE router for the board: every part with a pin in scope is
        router = _router_for(board, design, rules, classes, layer_plan, in_pad)    # tried (B-308: `outward` rows and arrays too)
    parts = []
    late: List[str] = []
    for ref in order:
        if deadline is not None and time.perf_counter() >= float(deadline):
            late.append(ref)
            continue
        parts.append(fan_out(board, ref, rules, design, classes=classes, layer_plan=layer_plan, scope=scope, nets=nets, reach=reach,
                             reserved=reserved, apply=True, in_pad=in_pad, router=router, context=context))
    nudged: Optional[List[dict]] = None
    if nudge is not None and router is not None and nudge_on():       # B-501: the pins a two-pad part stopped ask for room
        nudged = _nudge_round(board, parts, order, router, rules, design, classes, layer_plan, scope, nets, reach, reserved,
                              in_pad, context, nudge)
    if not apply:
        laid = [item for item in (router.laid if router is not None else [])
                if getattr(item, "uuid", None) in {entry["uuid"] for part in parts for name in ("vias", "stubs") for entry in part[name]}]
        _take_back(board, mark, router, laid, own_router)
        if nudged and not own_router and any(row["served"] for row in nudged):
            _in_step(router)                                  # the parts stand where they stood: the caller's router reads them
    parts.sort(key=lambda part: part["ref"])
    totals = {"parts": len(parts), "pins": sum(part["pins"] for part in parts),
              "served": sum(len(part["served"]) for part in parts),
              "vias": sum(len(part["vias"]) for part in parts), "unserved": sum(len(part["unserved"]) for part in parts),
              "kept": sum(len(part["kept"]) for part in parts), "short": sum(len(part["short"]) for part in parts)}
    result = {"parts": parts, "order": order, "late": late, "totals": totals, "sites_judged": _ASKED[0] - asked,
              "seconds": round(time.perf_counter() - started, 3)}
    if nudged is not None:
        totals["nudged"] = sum(1 for row in nudged if row["served"])
        result["nudged"] = nudged
    return result


def lay_again(board, result: dict) -> Dict[str, str]:
    """The copper of a fan-out that was made on ANOTHER PICTURE of the same board - KiCad's fill of it, where the planes
    a via must not cut and the pours a pad hangs on are known - laid on `board`, the board as it came: every via and
    every stub of `result`, part by part in the order the parts were fanned out. The rows of `result` get the uuids of
    the items on `board` (`shared[].via` too). -> {uuid on the other picture: uuid on `board`}.
    (What KiCad adds when it loads and fills a board - footprint properties with uuids of the hour - has no place in a
    board pcbx writes: the same input has to give the same bytes.)"""
    parts = {part["ref"]: part for part in result.get("parts") or []}
    order = [ref for ref in result.get("order") or [] if ref in parts]
    order += [ref for ref in sorted(parts) if ref not in set(order)]
    twin: Dict[str, str] = {}
    for row in result.get("nudged") or []:                    # B-501: a part a nudge moved on the other picture stands
        if not row.get("served"):                             # there on `board` too, BEFORE the copper that needs the room
            continue
        for move in row.get("moves") or []:
            x, y, rot, side = move["to"]
            board.move_footprint(move["id"], x=float(x), y=float(y), rot=float(rot), side=side)
    for ref in order:
        part = parts[ref]
        for row in part.get("vias") or []:
            if not row.get("uuid"):
                continue
            item = board.add_via(row["net"], (float(row["at"][0]), float(row["at"][1])), float(row["diameter_mm"]), float(row["drill_mm"]))
            twin[row["uuid"]] = item.uuid
            row["uuid"] = item.uuid
        for row in part.get("stubs") or []:
            if not row.get("uuid"):                           # (a piece that lay on a track of its net already: never laid)
                continue
            start, end = row["points"]
            item = board.add_track(row["net"], row["layer"], (float(start[0]), float(start[1])), (float(end[0]), float(end[1])),
                                   float(row["width_mm"]))
            twin[row["uuid"]] = item.uuid
            row["uuid"] = item.uuid
        for row in part.get("shared") or []:
            row["via"] = twin.get(row.get("via"), row.get("via"))
    return twin


def take_back(board, result: dict, pads: Sequence[str], why: str) -> List[str]:
    """The copper of these served pins (`pads`: "U1.5", ...) leaves `board` and `result` again: their vias and stubs,
    and with a via the stubs of the pins that share it. Each such pin is `unserved` with `why` (test `region_reach`)
    and falls to v1's escape outward; the totals are counted again. For a caller that has ASKED KICAD: `pcbx fanout
    run` takes back what `reaches` finds on a cut-off island of KiCad's own fill - the estimate that chose the site
    is v1's, the fill is KiCad's, and KiCad decides. -> the pins that lost their way (those that shared one, too)."""
    wanted = set(pads)
    items = {item.uuid: item for item in list(board.vias) + list(board.tracks)}
    lost: List[str] = []
    for part in result.get("parts") or []:
        names = {name for name in part.get("served") or [] if name in wanted}
        if not names:
            continue
        gone = {row["uuid"] for row in part["vias"] if row["pad"] in names}
        names |= {row["pad"] for row in part.get("shared") or [] if row.get("via") in gone}       # who shared such a via
        gone |= {row["uuid"] for kind in ("vias", "stubs") for row in part[kind] if row["pad"] in names}
        site = {}                                             # the pin's site: its own first via, or the via it shares (B-310 (c))
        for row in part["vias"]:
            site.setdefault(row["pad"], row)
        by_uuid = {row["uuid"]: row for row in part["vias"]}
        for row in part.get("shared") or []:
            if row["pad"] not in site and row.get("via") in by_uuid:
                site[row["pad"]] = by_uuid[row["via"]]
        nets = {row["pad"]: row["net"] for kind in ("vias", "stubs") for row in part[kind]}
        for uuid in gone:
            if uuid in items:
                board.remove(items[uuid])
        part["vias"] = [row for row in part["vias"] if row["uuid"] not in gone]
        part["stubs"] = [row for row in part["stubs"] if row["uuid"] not in gone]
        part["shared"] = [row for row in part.get("shared") or [] if row["pad"] not in names]
        part["short"] = [row for row in part.get("short") or [] if row["pad"] not in names]
        for name in sorted(names, key=_pad_key):
            if name in part["served"]:
                part["served"].remove(name)
            stood = site.get(name)
            tried = [] if stood is None else [{
                "at": [round(float(stood["at"][0]), 4), round(float(stood["at"][1]), 4)], "rung": stood.get("rung"),
                "aside": int(stood.get("aside") or 0), "in_pad": bool(stood.get("in_pad")), "via_mm": float(stood["diameter_mm"]),
                "test": "region_reach", "by": why}]
            said = {"pad": name, "net": nets.get(name), "reason": f"taken back: {why}",
                    "first_failed": _first_failed(tried, {"test": "region_reach", "by": why, "at": None})}
            if tried:                                         # the site that was laid and did not hold: told like one that was refused
                said["tried"] = tried
            part["unserved"].append(said)
            lost.append(name)
        part["unserved"].sort(key=lambda entry: _pad_key(entry["pad"]))
    if lost and "totals" in result:
        parts = result["parts"]
        result["totals"].update(served=sum(len(part["served"]) for part in parts), vias=sum(len(part["vias"]) for part in parts),
                                unserved=sum(len(part["unserved"]) for part in parts), short=sum(len(part["short"]) for part in parts))
    return lost


def reaches(judged, result: dict, joined=None, regions=None) -> dict:
    """THE FEATURE TEST `inward fan-out reaching a plane`, measured on a board KiCad has filled (`judged`; `joined`: its
    pcbx.route.connectivity.Connectivity where the caller has built one; `regions`: {net: [uuid of a zone]} - the
    regions of F2 that were shaped FROM THESE VIAS, see below): does every
    SUPPLY AND GROUND pin the fan-out served stand ON ITS PLANE by a via of its stub (its own, the one it shares with a
    neighbour, the vias of the exposed pad it runs into)? THE PLANE of a net is the piece of copper that holds its
    largest filled island - by pcbx.route.connectivity, which joins what KiCad joins: a via that touches fill which
    nothing joins to that piece stands on a cut-off island and is NOT reached (`cut_off`; the CHECKER's measure of
    2026-12-07 on an LQFP-48 with every pin fanned out, K-016). And does every such via stand under the body: inside
    the hull of the part's pads (the reading of the CHECKER's measure, bench/features/measures.py body_of)?
    -> {"asked", "reached", "missing": [pads], "cut_off": [those of `missing` whose via touches fill that is not the
    plane], "plane_elsewhere": [those of `missing` whose via touches NO fill of its net although the net HAS filled
    copper on a layer the via crosses - its plane is on this board and the via does not stand on it (B-310 (a))],
    "outside_the_body": [pads], "parts": {ref: {the same for one IC}}}.
    A pin of a rail that is a REGION is `missing` until the region has come to its via: F2 shapes it from these vias
    (`pcbx power follow` after the fan-out).
    WITH `regions` (pcbx.fanout.first, which has F2 draw the regions from the vias it has just set): for a net named
    there THE PLANE is the piece of copper that holds the largest filled island OF THOSE ZONES - the region IS the
    plane of the vias it was shaped from, whatever other pour of the net the board carries (CHECKER-2, 2026-12-08, on
    buspirate5 with In2.Cu free: `pcbx region +VUSB`, 6.62 mm2, beside the designer's pour of +VUSB of 16.37 mm2 on
    an outer layer that nothing joins to it yet - its five vias were read as standing on a cut-off island and went,
    and the region stood without a via)."""
    from shapely.geometry import Point
    from shapely.ops import unary_union
    from ..route.connectivity import Connectivity
    layers = list(judged.copper_layers)
    fills: Dict[Tuple[str, str], object] = {}
    joined = joined if joined is not None else Connectivity(judged)
    planes: Dict[str, set] = {}

    def fill_of(net: str, layer: str):
        key = (net, layer)
        if key not in fills:
            shapes = [zone.fill(layer) for zone in judged.copper_zones
                      if zone.net == net and layer in zone.layers and not zone.is_rule_area and zone.is_filled]
            shapes = [shape for shape in shapes if shape is not None and not shape.is_empty]
            fills[key] = unary_union(shapes) if shapes else None
        return fills[key]

    def on_the_plane(net: str) -> set:
        """The uuids of the vias of `net` that are one piece of copper with its largest filled island."""
        if net not in planes:
            best, largest = None, 0.0
            its_own = {str(uuid) for uuid in (regions or {}).get(net) or ()}
            for group in joined.components(net):
                for item in group:
                    if isinstance(item, tuple) and item and item[0] == "zone":
                        if its_own and str(item[1]) not in its_own:
                            continue                          # (another pour of the net: not what these vias were given)
                        area = float(joined.shape(item).area)
                        if area > largest:
                            best, largest = group, area
            planes[net] = {item.uuid for item in best or () if not isinstance(item, tuple) and type(item).__name__ == "Via"}
        return planes[net]

    total = {"asked": 0, "reached": 0, "missing": [], "cut_off": [], "plane_elsewhere": [], "outside_the_body": [], "parts": {}}
    for part in result.get("parts") or []:
        try:
            footprint = judged.fp(part["ref"])
        except Exception:                                     # (a part the filled board does not have: nothing to measure)
            continue
        if footprint is None:
            continue
        hull = unary_union([pad.polygon() for pad in footprint.pads]).convex_hull.buffer(0.01)
        own = {via["uuid"]: via for via in part.get("vias") or []}
        of_pin: Dict[str, List[dict]] = {}
        for via in part.get("vias") or []:
            of_pin.setdefault(via["pad"], []).append(via)
        for row in part.get("shared") or []:
            if row.get("via") in own:
                of_pin.setdefault(row["pad"], []).append(own[row["via"]])
        side: Dict[str, str] = {}
        for stub in part.get("stubs") or []:
            side[stub["pad"]] = stub["layer"]
            if stub.get("into"):                              # a pin that runs into the exposed pad uses the pad's vias
                of_pin.setdefault(stub["pad"], [])
                of_pin[stub["pad"]] += [via for via in part.get("vias") or [] if via["pad"] == stub["into"]]
        row = {"asked": 0, "reached": 0, "missing": [], "cut_off": [], "plane_elsewhere": [], "outside_the_body": []}
        pins = list(part.get("served") or []) + [entry["pad"] for entry in part.get("exposed") or [] if entry.get("vias")]
        for name in sorted(set(pins), key=_pad_key):
            vias = [via for via in of_pin.get(name) or [] if via.get("needs") in ("gnd_plane", "region")]
            if not vias:                                      # (a signal pin's via changes the layer: it has no plane)
                continue
            pad = footprint.pad(name.rsplit(".", 1)[1])
            pad_layer = side.get(name) or pad_layer_of(pad)
            row["asked"] += 1
            on_plane, on_copper = False, False
            for via in vias:
                spot, radius = Point(via["at"]), float(via["diameter_mm"]) / 2.0
                if not hull.contains(spot):
                    row["outside_the_body"].append(name)
                touches = False
                for layer in layers:
                    fill = fill_of(via["net"], layer) if layer != pad_layer else None
                    if fill is not None and fill.distance(spot) <= radius + 1e-3:
                        touches = True
                        break
                on_copper = on_copper or touches
                on_plane = on_plane or (touches and via.get("uuid") in on_the_plane(via["net"]))
            if on_plane:
                row["reached"] += 1
            else:
                row["missing"].append(name)
                if on_copper:
                    row["cut_off"].append(name)
                elif any(fill_of(vias[0]["net"], layer) is not None for layer in layers if layer != pad_layer):
                    row["plane_elsewhere"].append(name)
        row["outside_the_body"] = sorted(set(row["outside_the_body"]), key=_pad_key)
        total["parts"][part["ref"]] = row
        total["asked"] += row["asked"]
        total["reached"] += row["reached"]
        total["missing"] += row["missing"]
        total["cut_off"] += row["cut_off"]
        total["plane_elsewhere"] += row["plane_elsewhere"]
        total["outside_the_body"] += row["outside_the_body"]
    return total


_BEFORE: Dict[tuple, dict] = {}       # (the filled copy of a project's board, its time, its size) -> KiCad's DRC and the open connections of it


def filled_copy(project, work) -> "Path":
    """KiCad's fill of the project's own board (hidden), under the project's own rules: <work>/before/<stem>.kicad_pcb,
    the project's files beside it. It is THE PICTURE THE SITES OF A FAN-OUT ARE CHOSEN ON (`pcbx fanout run`: the
    planes and the pours are known only where they are filled) and the `before` of `judge` - made once."""
    from pathlib import Path
    from .. import kicad
    first = Path(work) / "before"
    target = first / f"{project.name}.kicad_pcb"
    if not target.is_file():
        first.mkdir(parents=True, exist_ok=True)
        kicad.copy_project_context(project.dir, first, project.name, project.name)
        kicad.refill_zones(project.pcb_path, target)
    return target


def judge(project, board, work, result: dict, before: bool = True) -> dict:
    """Fill the board with KiCad (hidden) and run KiCad's DRC on it: the errors by type, and - with `before` - the
    same of the project's own board, so that what the fan-out added is `errors_new`. The board is saved under
    `work` with the project's own stem beside a copy of the project's rule files (KiCad reads <stem>.kicad_pro and
    <stem>.kicad_dru beside the board it judges). On that fill: `reaches` (see there) - which served pin stands on
    its plane, which via stands under the body - and THE OPEN CONNECTIONS, counted on KiCad's fill by
    pcbx.route.connectivity (KiCad's own joining rules; per net its pieces of copper less one): `open` for the board,
    `unconnected_on` per net the fan-out laid a via for, and with `before` `open_before`, `unconnected_on_before` and
    `more_open` - the nets that have MORE open connections than on the project's board: a via that stands on nothing
    is one more piece of its net. NEVER FROM THE LIST OF KICAD'S REPORT: it holds at most 499 unconnected items, and on
    an unrouted board (video_4layer: 1345 open) what is in the list changes with every connection the fan-out closes -
    `unconnected`, KiCad's own figure, is that list's length (the CHECKER and BUILDER-C, 2026-12-07 17:03: the repaired
    command ended exit 1 for '+5V 23 -> 32' where the connectivity says 102 -> 97)."""
    from pathlib import Path
    from .. import kicad
    from ..board import Board
    from ..route.connectivity import Connectivity
    work = Path(work)
    candidate = work / "candidate" / f"{project.name}.kicad_pcb"
    folder = work / "judge"
    candidate.parent.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    board.save(candidate)
    # KiCad fills under the rules of the project beside the board it LOADS (without one: its default clearance)
    kicad.copy_project_context(project.dir, candidate.parent, project.name, project.name, with_schematic=False)
    kicad.copy_project_context(project.dir, folder, project.name, project.name)
    filled = folder / f"{project.name}.kicad_pcb"
    kicad.refill_zones(candidate, filled)
    report = kicad.drc(filled, parity=False)
    summary = kicad.drc_summary(report)
    nets = sorted({via["net"] for part in result.get("parts") or [] for via in part.get("vias") or []})
    judged_board = Board.load(filled)
    joined = Connectivity(judged_board)
    open_now = joined.by_net()
    judged = {"filled_by": "kicad", "board": str(filled), "errors": summary["errors"], "errors_by_type": summary["errors_by_type"],
              "unconnected": summary["unconnected"], "open": int(sum(open_now.values())), "errors_before": None, "errors_new": None,
              "unconnected_on": {net: int(open_now.get(net, 0)) for net in nets},
              "reaches": reaches(judged_board, result, joined)}
    if before:
        first = filled_copy(project, work)
        key = (str(first), first.stat().st_mtime_ns, first.stat().st_size)
        was = _BEFORE.get(key)
        if was is None:                                       # (made once: the command judges twice where it took copper back)
            was = dict(kicad.drc_summary(kicad.drc(first, parity=False)))
            was["open_by_net"] = {net: int(count) for net, count in Connectivity(Board.load(first)).by_net().items()}
            _BEFORE.clear()
            _BEFORE[key] = was
        judged["errors_before"] = was["errors_by_type"]
        judged["unconnected_before"] = was["unconnected"]
        judged["open_before"] = int(sum(was["open_by_net"].values()))
        judged["errors_new"] = {name: count - int(was["errors_by_type"].get(name, 0))
                                for name, count in sorted(summary["errors_by_type"].items())
                                if count > int(was["errors_by_type"].get(name, 0))}
        judged["unconnected_on_before"] = {net: int(was["open_by_net"].get(net, 0)) for net in nets}
        judged["more_open"] = {net: [judged["unconnected_on_before"][net], count] for net, count in sorted(judged["unconnected_on"].items())
                               if count > judged["unconnected_on_before"][net]}
    return judged
