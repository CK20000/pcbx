"""
pcbx.area.place - the parts selected for an area are placed INSIDE its polygon, each at its electrically most
suitable position (task A-102, F1-2; the method: knowledge/research/placement_and_adjustment.md, decision D-016).

    ready = prepare(work_copy)                       # as `pcbx place` begins: classes, currents, LAYER PLAN, rules -
    ready.project, ready.classes, ready.rules ...    # the rules of pcbx in the copy's project files, the copy reopened
    result = place(ready.project, area, classes=ready.classes, rules=ready.rules, layer_plan=ready.layer_plan)
    result = place(project, area)                    # or plainly: the loop derives plan and rules itself (v1's way)
    result.state                                     # "placed" | "not_all_placed"
    result.placed, result.unplaced, result.over, result.rejects, result.outside, result.kept      part keys
    result.as_dict()                                 # the JSON of `pcbx area place` (no clock in it)
    result.timing()                                  # the seconds, apart: {"seconds", "blocks": {id: seconds}}
    result.save(new_path)                            # the board with the moves, a NEW file (KiCad moves the parts)
    result.take_back()                               # the model as it was before: nothing was placed

HOW. The placing itself is v1's block loop (pcbx.place.loop): deterministic, legal by construction, with the owner's
rule distances - the capacitor at its pin, the crystal at its pins, the inductor at its switch pin. What this module
adds is the AREA:

  1. every part that is NOT selected keeps its place for this run (the model's `fixed` list): where it stands it is
     an obstacle like any other, where it lies off the board it is nothing yet;
  2. the selected parts that may move are LIFTED - set off the board - and placed again, because the loop places a
     part only when it has no place. A part the owner wants where it stands is locked in KiCad: a locked part, a
     connector, a mounting hole, a part that carries the outline is never lifted (`model.parts[key].fixed`);
  3. the placement model keeps the lifted parts in the area (`model.keep_in`, pcbx.place.legal's kind `area`): the
     courtyards as drawn, the pad copper and the holes of a part lie inside the polygon less the room the part
     keeps from the edge - `area.margin`, and at least HALF THE WIDEST TRACK THAT LEAVES ONE OF ITS PADS plus the
     room pcbx adds to every place it chooses (rules.json: the net's track on the pad's layer, never wider than the
     pad itself; nets that live on a plane leave by a via and ask for none):
     a track out of any of its pads then lies inside the area with its whole width, and no pad lies in the band
     along the edge that its track cannot enter - what the proof's router (B.6) and the judge's measure
     `copper_inside_area` ask of an area; the room of a block is counted inside the area only (`model.area_room`),
     and every search 'over the whole board' is a search over the box of the area (pcbx.place.candidates.search_box);
  4. the blocks are v1's, in v1's order of work; of each block only the selected parts are placed (the others are
     fixed), round the anchor where that stands; the sides the parts may take are the area's (`area.sides`). A
     through-hole part is never flipped, here as everywhere in pcbx: one that stands on a side the area does not
     name is NOT placed, and said (`refused`);
  5. THE WAYS OUT BEFORE THE SATELLITES (`ways=True`; the owner's HR-METHOD-03, v1's task B-508): when the anchor
     of the controller's block - or of a fine-pitch IC - stands, a straight lane is kept free in front of every pin
     whose signal leaves the block, before a capacitor of the block is set (pcbx.place.placer.ways_out);
  6. A SECOND AND A THIRD PASS where a part found no place (`passes`): in a tight area the small anchors of the
     late blocks find the room built over by the parts of the early ones - v1 keeps a place before the first block
     only for the large anchors (a small IC is better placed when its turn comes: measured on the H743). So the
     whole area is taken back and placed again with a place kept for every anchor at least as large as the smallest
     one of a block that left a part behind, and then for every anchor. The pass that leaves the fewest parts
     without a place stands (then the fewest hard rules broken, the fewest parts over a limit, the earlier pass);
  7. a part that finds no place inside the area in any pass goes back to EXACTLY where it stood and is REPORTED: it
     is never placed outside its area. Such an area is not placed - grow it, or take parts out of it. Where a part
     that was placed now stands on the old place of such a part, the report names both (`old_place_taken_by`): that
     board is to look at, it is no result;
  8. AN AREA IS PLACED WHEN EVERY SELECTED PART STANDS INSIDE IT - also the selected parts that keep their place: a
     locked part or a connector that was selected and stands outside the polygon (`kept_outside`) leaves the area
     `not_all_placed`: draw the area round it, or take it out of the selection;
  9. WHAT THE AREA KEEPS FREE FOR THE BOARD (task A-105, behind V2-AREA-RESERVE; pcbx.area.reserve) takes no pad of a
     part that is placed here: a reserved channel on its layer, a via site on every layer - keep-outs of the
     placement model, judged at every place like a rule area that keeps pads out.

What this module does NOT do: it routes nothing and proves nothing - that is pcbx.area's proof (task A-103), which
takes this placement, routes the area and asks KiCad's DRC; it moves no copper with a part (tracks that end on a
part that is placed again stay where they lie, and are named: `copper_left_behind`); and it changes no file:
`save` writes a new one.

`unconfined(project, area)` is the measure beside it (the acceptance of task A-102: "no worse than v1's placer on
the same parts"): the same parts, lifted and placed by the same loop with NOTHING that keeps them in the area -
what v1's placer does with them on the board as it stands. Its `outside` names the parts v1 puts elsewhere.

Behind the switch V2-AREA-PLACE (pcbx.improve).
"""
from __future__ import annotations

import dataclasses
import math
import time
from typing import Callable, Dict, List, Optional, Sequence

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .. import classify, improve, layerplan, params
from .. import ids as ids_module
from .. import rules as rules_module
from ..place import crystal as crystal_module
from ..place.legal import AREA_EPS
from ..place.loop import Loop, Options
from ..place.model import Model, PlaceError
from ..place.placer import FINE_PITCH_PADS, _Kept, ways_out
from ..project import Project
from ..rules import currents as currents_module
from ..run import write_json
from . import reserve as reserve_module
from . import values as _values  # noqa: F401  (the declarations of the area's values happen at import)
from .model import SCHEMA, Area, AreaError, natural_key
from .pins import plane_nets
from .select import Index

SWITCH = "V2-AREA-PLACE"
WAYS_RULE = "V2-AREA-WAYS"        # the name the kept ways carry among the model's keep-outs
ONE_SIDE_SWITCH = "V2-AREA-ONE-SIDE"   # task A-129: the sides the parts of an area TAKE (`sides_to_take`)
SIDE_BY_NET_SWITCH = "V2-AREA-SIDE-BY-NET"   # task A-130: the small parts of nets that take no via keep one side
NO_VIA_CLASSES = ("clock_crystal", "diff_pair")   # ... the classes of such nets (ASSUMED: the two that were measured)
SMALL_PART_PADS = 4               # ... and what a small part is: no more pads than this (a capacitor, a resistor, an array)
INSIDE_TOL_MM = 1e-6              # a body that leaves its area by less than KiCad's last digit (1 nm) is inside


class Prepared:
    """What stands before the first part is placed (`prepare`): the working copy with the rules of pcbx in force,
    and what they were derived from."""
    __slots__ = ("project", "classes", "currents", "layer_plan", "rules")

    def __init__(self, project, classes: dict, currents: dict, layer_plan: dict, rules: dict):
        self.project, self.classes, self.currents = project, classes, currents
        self.layer_plan, self.rules = layer_plan, rules

    def write(self, folder) -> List[str]:
        """classes.json, currents.yaml, layer_plan.json, rules.json into `folder`, as `pcbx place` writes them.
        -> their names."""
        write_json(folder / "classes.json", self.classes)
        currents_module.write(self.currents, folder / "currents.yaml")
        layerplan.write(self.layer_plan, folder / "layer_plan.json")
        write_json(folder / "rules.json", self.rules)
        return ["classes.json", "currents.yaml", "layer_plan.json", "rules.json"]


def prepare(work) -> Prepared:
    """The first step of `pcbx place` (pcbx.place.run), for an area: classes, currents, LAYER PLAN and rules of the
    working copy `work` (a Project inside a run folder), the net classes and custom rules of pcbx written into the
    copy's project files (pcbx.rules.emit - never into the input), and the copy opened again with them in force.
    No part is placed without a layer plan (HR-METHOD-02)."""
    classes = classify.classify_nets(work)
    amps = currents_module.estimate(work, classes)
    plan = layerplan.plan(work, classes)
    if not (plan or {}).get("layers"):
        raise AreaError("no layer plan: no part is placed without one (HR-METHOD-02)")
    owner = classify.user_file(work)[0].get("manufacturing")
    profile = owner.get("profile") if isinstance(owner, dict) else None
    rules = (rules_module.derive(work, classes, amps, profile, plan=plan) if profile
             else rules_module.derive(work, classes, amps, plan=plan))
    rules_module.emit(work, rules)
    return Prepared(Project.open(work.pcb_path), classes, amps, plan, rules)


def body_of(model: Model, key: str):
    """Everything of a part that must lie in its area, where the model has the part now: its courtyards as drawn,
    its pad copper, its holes - the very geometry pcbx.place.legal's kind `area` tests (the model's Shape of the part,
    set to where the part stands), so that what the placement model calls inside is inside here too. None for a part
    that has none of them."""
    part = model.parts[key]
    shape = model.shape(key)                              # the part as it is turned and sided now, its position at (0, 0)
    solid = [geometry for geometry in list(shape.courts_full.values()) + [shape.copper, shape.holes]
             if geometry is not None and not geometry.is_empty]
    if not solid:
        return None
    body = unary_union(solid) if len(solid) > 1 else solid[0]
    return affinity.translate(body, part.fp.x, part.fp.y)


def stands_inside(model: Model, key: str, polygon) -> bool:
    """Does a part stand inside a polygon with everything `body_of` names (KiCad's last digit of tolerance)?"""
    body = body_of(model, key)
    if body is None:
        return True
    if polygon is None or polygon.is_empty:
        return False
    return bool(polygon.buffer(INSIDE_TOL_MM).covers(body))


def _across(pad) -> float:
    """How wide a track can be where it leaves this pad: the pad's own smaller side (v1's lane out of a pad,
    pcbx.place.placer.ways_out: as wide as a track of the net, never wider than the pad)."""
    sides = [float(value) for value in (getattr(pad, "w", 0.0), getattr(pad, "h", 0.0)) if value and float(value) > 0.0]
    if len(sides) == 2:
        return min(sides)
    x0, y0, x1, y1 = pad.polygon().bounds
    return min(x1 - x0, y1 - y0)


def rooms(model: Model, area: Area, keys: Sequence[str], rules: Optional[dict], classes: Optional[dict],
          layer_plan: Optional[dict], margin_mm: float, chosen_room_mm: float):
    """Where the parts of an area may stand: -> (usable, usable_of, edge_room).

    usable      the area less its margin, inside the board
    usable_of   {part: the polygon it is kept in} - the area less the room THIS part keeps from the edge
    edge_room   {part: that room, mm}: the margin, and at least half the widest track that LEAVES ONE OF ITS PADS plus
                the room pcbx adds to every place it chooses. The track out of a pad is as wide as the net's track on
                that pad's layer (rules.json `width_mm`, the area's layers alone) and never wider than the pad itself:
                the trunk of a net with a large current is no measure of a sense resistor's pad (esc_rev1: a net of
                34 mm would have kept its 0603 resistors 17 mm from every edge - no place in any area). A net that
                lives on a plane leaves by a via under its pad and asks for none. A track out of any pad of the part
                then lies in the area with its whole width, and no pad lies in the band along the edge that its
                track cannot enter (swarm/INTERFACES.md B.6; the judge's measure `copper_inside_area`).
    A polygon may be EMPTY: nothing of the area is left for that part."""
    whole = area.shape()

    def inside_by(room_mm: float):
        shape = whole.buffer(-room_mm) if room_mm > 0 else whole
        shape = shape.intersection(model.outline)
        if not shape.is_empty:
            shapely.prepare(shape)                            # it is asked for every candidate place of every part
        return shape

    on_planes = plane_nets(classes, layer_plan)
    widths = (rules or {}).get("nets") or {}
    layers = set(area.layers)
    shapes = {float(margin_mm): inside_by(float(margin_mm))}
    usable_of: Dict[str, object] = {}
    edge_room: Dict[str, float] = {}
    for key in keys:
        widest = 0.0
        for pad in model.parts[key].fp.pads:
            if not pad.net or pad.net in on_planes:
                continue
            per_layer = (widths.get(pad.net) or {}).get("width_mm") or {}
            asked = [float(per_layer[layer]) for layer in (pad.copper_layers or ()) if layer in layers and layer in per_layer]
            if asked:
                widest = max(widest, min(max(asked), _across(pad)))
        room = max(float(margin_mm), round(widest / 2.0 + chosen_room_mm, 4)) if widest > 0.0 else float(margin_mm)
        if room not in shapes:
            shapes[room] = inside_by(room)
        edge_room[key], usable_of[key] = room, shapes[room]
    return shapes[float(margin_mm)], usable_of, edge_room


def cannot_stand(model: Model, key: str, room, sides: Sequence[str]) -> Optional[str]:
    """D-040 (2): a part for which NO place in its room can be legal - told from geometry alone, before the placer
    looks at a single place. v1's loop searches about half a minute for a place for ONE part that has none
    (measured 2026-12-07 on fixtures/c/place_loop with a rule area that keeps pads out over the whole area: 163 s
    for a block of five such parts, 66 s for one of three, 252 s under a time limit of 150 s). What is certain is
    said here in a count of work - one union and one difference per part:
      * THE PART IS LARGER THAN ITS ROOM: neither as it is turned nor a quarter turn on does its box (`body_of`: its
        courtyards, pads and holes) fit into the box of the room - no place can hold it;
      * EVERY POINT OF THE ROOM LIES IN A RULE AREA THAT KEEPS IT OUT, on every side it may take: one that forbids
        pads on a layer its pads take (a through-hole part: any copper layer), or footprints on its side - a rule
        area of the board, or one a custom rule of the project closes (Model.custom_keepouts).
    -> the reason, or None: the placer decides. A part this test lets through may still find no place; a part it
    names has none - it is refused before the loop, and an area whose parts are all refused says so at once."""
    part = model.parts[key]
    fp, board = part.fp, model.board
    if room is None or room.is_empty:
        return None                                           # said elsewhere: nothing of the area is left for it
    body = body_of(model, key)
    if body is not None and not body.is_empty:
        x0, y0, x1, y1 = body.bounds
        wide, high = x1 - x0, y1 - y0
        rx0, ry0, rx1, ry1 = room.bounds
        room_wide, room_high = rx1 - rx0, ry1 - ry0
        as_it_is = wide <= room_wide + INSIDE_TOL_MM and high <= room_high + INSIDE_TOL_MM
        turned = high <= room_wide + INSIDE_TOL_MM and wide <= room_high + INSIDE_TOL_MM
        if not as_it_is and not turned:
            return (f"it is larger than the room the area leaves it: {wide:.2f} x {high:.2f} mm, the room is "
                    f"{room_wide:.2f} x {room_high:.2f} mm")
    front, back = board.copper_layers[0], board.copper_layers[-1]
    takes = [fp.side] if fp.through_hole else ([side for side in ("F", "B") if side in (sides or ("F", "B"))] or [fp.side])
    closed_by: List[str] = []
    for side in takes:
        own = front if side == "F" else back
        layers = set(board.copper_layers) if fp.through_hole else {own}
        shapes = []
        for zone in board.keepouts:
            if zone.footprint:
                continue                                      # an area a part carries: the placer's own matter
            flags = {name for name, value in (zone.keepout or {}).items() if value == "not_allowed"}
            active = set(zone.active_layers or zone.layers or ())
            if ("pads" in flags and layers & active) or ("footprints" in flags and own in active):
                shapes.append((zone.outline, f"the rule area {zone.name!r}" if zone.name else "a rule area"))
        for entry in model.custom_keepouts:
            if key in (entry.get("exempt") or ()) or fp.ref in (entry.get("exempt") or ()):
                continue
            zone = entry["zone"]
            active = set(zone.active_layers or ()) or set(board.copper_layers)
            if ("pad" in entry["flags"] and layers & active) or ("footprint" in entry["flags"] and own in active):
                shapes.append((zone.outline, str(entry.get("label") or "a rule area of a custom rule")))
        shapes = [(shape, label) for shape, label in shapes if shape is not None and not shape.is_empty]
        if not shapes:
            return None                                       # nothing closes this side
        left = room.difference(unary_union([shape for shape, _label in shapes]))
        if not left.is_empty and left.area > AREA_EPS:
            return None                                       # some ground is left on this side: the placer decides
        closed_by.extend(label for shape, label in shapes if shape.intersects(room) and label not in closed_by)
    return (f"every place inside the area lies in {' and '.join(closed_by[:3])}"
            f"{' ...' if len(closed_by) > 3 else ''}: no pad (or no footprint) may stand there")


def sides_to_take(model: Model, area: Area, to_place: Sequence[str], usable, fill: float):
    """Task A-129, behind V2-AREA-ONE-SIDE: THE SIDES THE PARTS OF AN AREA TAKE. An area names the sides its parts MAY
    take (`area.sides`: both, wherever it names both outer copper layers), and the placer was handed them as the sides
    they take. MEASURED 2026-12-10 on the controller's block of public_rp2040_minimal.place and
    public_devobordo.place, placed again in its box: 16 of 18 and 16 of 23 parts went to the back - every capacitor
    and resistor of the block, the crystal's load capacitors under the crystal - where v1's own place stage has all
    of them on the front; and of the 25 failing rows of the class `end_boxed_in` the two proofs then left (the largest
    class by far), 15 are a connection between a pad on the front and such a part on the back: a clock, a pair's leg, a
    supply pin of a 0.4 mm pitch package, which has no via site at its pin. v1 has a rule for a board (pcbx.place.loop:
    the back is used where the board uses it already, or where the courtyards of all parts are more than
    `one_side_fill` of it); it is read ON THE AREA here:
      * the area names one side, or its parts stand on both sides already: the sides it names;
      * the parts to place need more than `fill` of the ground they may stand on: the sides it names (one side has not
        the room for them);
      * else THE ONE SIDE ITS PARTS STAND ON.
    -> (the sides, what is said of it). `place` hands them to the loop, and where one side leaves a part without a
    place the whole area is tried again with every side it names (never fewer parts placed than without the rule)."""
    named = [side for side in ("F", "B") if side in area.sides] or list(area.sides)
    if len(named) < 2:
        return named, f"its parts take side {'/'.join(named)}: the one the area names"
    stand: Dict[str, int] = {}
    for key in area.parts:
        if key in model.parts:
            side = model.parts[key].fp.side
            stand[side] = stand.get(side, 0) + 1
    if len(stand) != 1 or next(iter(stand)) not in named:
        return named, ("its parts take both sides: they stand on both already ("
                       + ", ".join(f"{count} on {side}" for side, count in sorted(stand.items())) + ")")
    side = next(iter(stand))
    need = sum(float(model.parts[key].area) for key in to_place)
    room = float(usable.area)
    if need > float(fill) * room:
        return named, (f"its parts take both sides: their courtyards are {need:.1f} mm2 and one side has {room:.1f} mm2 "
                       f"for them - more than {float(fill):g} of it")
    return [side], (f"its parts keep side {side}, where all {stand[side]} of them stand: {need:.1f} mm2 of courtyards on "
                    f"{room:.1f} mm2 - the back is taken where an area uses it already or one side has not the room "
                    f"(v1's rule for a board, read on the area)")


def held_sides(model: Model, area: Area, to_place: Sequence[str], classes: Optional[dict]):
    """Task A-130, behind V2-AREA-SIDE-BY-NET: THE SMALL PARTS OF THE NETS THAT TAKE NO VIA KEEP THE SIDE THE AREA'S
    PARTS STAND ON; every other part takes the sides the area names, as it did. What A-129 measured on the controller's
    block of two boards: the placer takes the back for the small parts of a block wherever it may - which is right for
    a supply pin's capacitor (it stands under its pin at the rule distance, and a supply net takes a via) and wrong for
    the crystal's load capacitors, its series resistor and a pair's series resistors: a clock and a pair's leg are laid
    on ONE layer, and at a pin of 0.4 mm pitch no via site is. With every part on one side (V2-AREA-ONE-SIDE) the
    capacitors stand in the ways out of the pins instead and leave their rule distances. So the hold is a part at a
    time:
      * a part of the area that is placed now, no through-hole part, with at most SMALL_PART_PADS pads, one of them on
        a net of a class in NO_VIA_CLASSES (the classes' `nets`) -> the one side the area's parts stand on;
      * an area that names one side, or whose parts stand on both sides already: no part is held.
    -> ({part key: side}, what is said of it). `place` sets it as `model.keep_side` for the time of its passes
    (pcbx.place.candidates.sides_of reads it, and nobody else sets it); where a pass with the hold leaves a part
    without a place the whole area is placed again without it."""
    named = [side for side in ("F", "B") if side in area.sides] or list(area.sides)
    if len(named) < 2:
        return {}, f"no part is held on a side: the area names side {'/'.join(named)} alone"
    stand: Dict[str, int] = {}
    for key in area.parts:
        if key in model.parts:
            side = model.parts[key].fp.side
            stand[side] = stand.get(side, 0) + 1
    if len(stand) != 1 or next(iter(stand)) not in named:
        return {}, "no part is held on a side: the area's parts stand on both already"
    side = next(iter(stand))
    nets = (classes or {}).get("nets") or {}
    held: Dict[str, str] = {}
    for key in to_place:
        footprint = model.parts[key].fp
        if footprint.through_hole or len(footprint.pads) > SMALL_PART_PADS:
            continue
        if any((nets.get(pad.net) or {}).get("class") in NO_VIA_CLASSES for pad in footprint.pads if pad.net):
            held[key] = side
    if not held:
        return {}, "no part is held on a side: no small part of the area stands on a net that takes no via"
    names = sorted(held, key=natural_key)
    return held, (f"{len(held)} small part{'s' if len(held) != 1 else ''} of nets that take no via "
                  f"({', '.join(NO_VIA_CLASSES)}) keep{'s' if len(held) == 1 else ''} side {side}: {', '.join(names[:8])}"
                  f"{' ...' if len(names) > 8 else ''} - the others take the sides the area names")


class Placement:
    """What placing an area gave: the model with the moves, v1's outcome, and what became of every selected part."""

    def __init__(self, area: Area, model: Model, outcome, origin: Dict[str, tuple], movable: List[str],
                 kept: List[str], went_back: Sequence[str], usable, margin, mark: int, seconds: float,
                 lines: List[str], notes: List[str], ways: Dict[str, List[dict]], block_of: Dict[str, str],
                 copper_on: Sequence[str], context, confined: bool = True, passes: Sequence[dict] = (),
                 refused: Optional[Dict[str, str]] = None, usable_of: Optional[Dict[str, object]] = None,
                 edge_room: Optional[Dict[str, float]] = None, sides: Optional[dict] = None,
                 held: Optional[dict] = None):
        self.area, self.model, self.outcome = area, model, outcome
        self.sides = dict(sides) if sides else None        # A-129: {named, taken, why} where V2-AREA-ONE-SIDE decided
        self.held = dict(held) if held else None           # A-130: {side, parts, kept, why} where V2-AREA-SIDE-BY-NET decided
        self.confined = bool(confined)                     # False: the measure `unconfined` - nothing kept the parts in
        self.passes = [dict(entry) for entry in passes]    # every pass over the area: what it was tried with and left
        self.origin, self.movable, self.kept = origin, movable, kept
        self.usable, self.margin, self.mark = usable, margin, mark
        self.seconds, self.lines, self.notes, self.ways = seconds, lines, notes, ways
        self.block_of, self.context = block_of, context
        self.copper_on = list(copper_on)                   # parts placed again on whose pads copper of the board ends
        self.refused = dict(refused or {})                 # selected parts that are not placed at all, each with its reason
        self.usable_of = dict(usable_of or {})             # part -> the polygon it is kept in (its own room from the edge)
        self.edge_room = dict(edge_room or {})             # part -> mm it keeps from the edge
        self.added_by_kicad: Optional[dict] = None         # A-120: {"derived", "left"} of pcbx.ids.own, once `save` wrote
        self._roomy: Dict[int, object] = {}
        records = {part.ref: part for part in outcome.parts()}
        self.records = {key: records[key] for key in movable if key in records}
        back = set(went_back)                              # found no place in the area: they stand where they stood
        self.placed = [key for key in movable if key not in back and model.is_placed(key)]
        self.unplaced = sorted([key for key in movable if key not in self.placed] + list(self.refused), key=natural_key)
        self.over = [key for key in self.placed if key in self.records and self.records[key].faulty]
        # a place that breaks a hard rule the judge measures on the placement itself (pcbx.place.score `reject`)
        self.rejects = [key for key in self.placed if key in self.records and self.records[key].reject]
        self.outside = [key for key in self.placed if not self._inside(key)]
        # the selected parts that keep their place and do not stand inside the area: it is not placed with them
        self.kept_outside = [key for key in kept if not (model.parts[key].on_board and self._inside(key))]
        # a part that went back: which of the parts placed now stand on its old place (KiCad's courtyards_overlap)
        self.taken = {key: self._on_the_place_of(key) for key in self.unplaced if model.parts[key].on_board}

    def _body(self, key: str):
        return body_of(self.model, key)

    def _inside(self, key: str) -> bool:
        """Does the part stand in the polygon it is kept in - the area less its own room from the edge?"""
        body = self._body(key)
        if body is None:
            return True
        room = self.usable_of.get(key, self.usable)
        if room is None or room.is_empty:
            return False
        if id(room) not in self._roomy:
            self._roomy[id(room)] = room.buffer(INSIDE_TOL_MM)
        return bool(self._roomy[id(room)].covers(body))

    def _on_the_place_of(self, key: str) -> List[str]:
        mine = self.model.courts_now(self.model.parts[key], for_drc=True)
        found = []
        for other in self.placed:
            theirs = self.model.courts_now(self.model.parts[other], for_drc=True)
            for side, court in mine.items():
                against = theirs.get(side)
                if against is None or court.is_empty or against.is_empty:
                    continue
                if court.intersection(against).area > AREA_EPS:
                    found.append(other)
                    break
        return sorted(found, key=natural_key)

    @property
    def state(self) -> str:
        """"placed": EVERY selected part stands inside the area - the ones that were placed and the ones that keep
        their place."""
        return "placed" if not self.unplaced and not self.outside and not self.kept_outside else "not_all_placed"

    def take_back(self) -> int:
        """Undo every move of this placement in the model: the board as it stood before. -> edits undone."""
        return self.model.take_back(self.mark)

    def save(self, path, partial: bool = False):
        """Write the board with the moves as a NEW file (KiCad's own code moves the footprints; never the input).
        A placement that left a part without a place is refused unless `partial` is asked.
        Task A-120 (rule 2.7): what KiCad ADDS when it writes that file - the properties a footprint of an older
        board lacks, each under a random uuid - gets an id of its own (pcbx.ids.own, held against the model's board
        as it was handed to KiCad): the same placement of the same input is the same bytes. Where KiCad adds nothing
        the file stays as KiCad wrote it."""
        if self.state != "placed" and not partial:
            left = self.unplaced + self.kept_outside
            raise AreaError(f"area {self.area.id} is not placed: {len(left)} parts do not stand inside it "
                            f"({', '.join(left[:6])}{' ...' if len(left) > 6 else ''}) - grow the "
                            f"area or take parts out of it (save(partial=True) writes what stands)")
        written = self.model.save(path)
        self.added_by_kicad = ids_module.own(written, known=ids_module.of_items(self.model.board.dumps()))
        return written

    def timing(self) -> dict:
        """The seconds of this placement - kept out of `as_dict`: a result carries no clock."""
        return {"seconds": round(self.seconds, 1),
                "passes": [round(float(entry.get("seconds", 0.0)), 1) for entry in self.passes],
                "blocks": {record.id: round(float(record.seconds), 1) for record in self.outcome.records if record.to_place}}

    def _pose(self, key: str) -> dict:
        x, y, rot, side = self.model.parts[key].pose
        return {"at": [round(float(x), 4), round(float(y), 4)], "rot": float(rot), "side": side}

    def as_dict(self) -> dict:
        """The result as JSON-ready data: the same placement gives the same bytes (no seconds, no log lines)."""
        model = self.model
        parts = []
        for key in sorted(self.placed, key=natural_key):
            record = self.records.get(key)
            measured = record.measured if record is not None else {}
            parts.append({"part": key, "block": self.block_of.get(key), "kind": record.kind if record else "",
                          "how": record.how if record else "", **self._pose(key),
                          "over": round(float(record.over), 3) if record else 0.0,
                          "measured": {name: round(float(value), 3) for name, value in sorted(measured.items())}})
        unplaced = []
        for key in sorted(self.unplaced, key=natural_key):
            taken = self.taken.get(key) or []
            why = self.refused.get(key) or "no legal place inside the area; it stands where it stood before"
            if taken:
                why += f" - where {', '.join(taken[:6])}{' ...' if len(taken) > 6 else ''} stand{'s' if len(taken) == 1 else ''} now"
            unplaced.append({"part": key, "block": self.block_of.get(key),
                             "courtyard_mm2": round(float(model.parts[key].area), 2),
                             "on_board": bool(model.parts[key].on_board), **self._pose(key),
                             "old_place_taken_by": taken, "why": why})
        kept = [{"part": key, "reasons": list(model.parts[key].reasons), "on_board": bool(model.parts[key].on_board),
                 "inside": bool(model.parts[key].on_board and self._inside(key))}
                for key in sorted(self.kept, key=natural_key)]
        blocks = []
        for record in self.outcome.records:
            if not record.to_place:
                continue
            standing = record.standing
            blocks.append({"id": record.id, "anchor": record.anchor, "kind": record.kind, "to_place": record.to_place,
                           "placed": sum(1 for part in standing.parts if part.placed) if standing is not None else 0,
                           "tries": len(record.attempts), "why": standing.why if standing is not None else ""})
        over = set(self.over)
        to_place_mm2 = sum(float(model.parts[key].area) for key in list(self.movable) + list(self.refused))
        base = float(self.margin.value)
        wider: Dict[str, List[str]] = {}                   # the parts that keep more than the margin from the edge
        for key in sorted(self.edge_room, key=natural_key):
            if self.edge_room[key] > base + 1e-9:
                wider.setdefault(f"{self.edge_room[key]:g}", []).append(key)
        return {
            "schema": SCHEMA, "area": self.area.id, "state": self.state, "confined": self.confined,
            "selected": len(self.area.parts), "to_place": len(self.movable) + len(self.refused), "placed": len(self.placed),
            "parts": parts, "unplaced": unplaced,
            "over_a_limit": [entry for entry in parts if entry["part"] in over],
            "break_a_hard_rule": sorted(self.rejects, key=natural_key),
            "outside": sorted(self.outside, key=natural_key),
            "kept_their_place": kept,
            "kept_outside": sorted(self.kept_outside, key=natural_key),
            "copper_left_behind": sorted(self.copper_on, key=natural_key),
            "room": {"area_mm2": round(float(self.area.shape().area), 2), "usable_mm2": round(float(self.usable.area), 2),
                     "to_place_mm2": round(to_place_mm2, 2),
                     "edge_mm": {"margin": base, "half_the_widest_track_out_of_its_pads": dict(sorted(wider.items(), key=lambda item: float(item[0])))}},
            "margin": self.margin.as_dict(),
            "blocks": blocks,
            "passes": [{"pass": entry["number"], "way": entry["way"], "stands": bool(entry["stands"]),
                        "placed": entry["placed"], "unplaced": list(entry["unplaced"]),
                        "over_a_limit": entry["over"], "break_a_hard_rule": entry["rejects"]} for entry in self.passes],
            "ways_out": [{"anchor": anchor, "kept": len(ways), "pads": [way["pad"] for way in ways]}
                         for anchor, ways in sorted(self.ways.items())],
            "notes": list(self.notes),
            # A-129 (the key stands only where V2-AREA-ONE-SIDE decided): the sides the area names, the sides its
            # parts took in the pass that stands, and why
            **({"sides": {"named": list(self.sides["named"]), "taken": list(self.sides["taken"]),
                          "why": self.sides["why"]}} if self.sides is not None else {}),
            # A-130 (the key stands only where V2-AREA-SIDE-BY-NET decided): the small parts of nets that take no
            # via, the side they were held on, whether the pass that stands kept the hold, and why
            **({"held": {"side": self.held["side"], "parts": list(self.held["parts"]),
                         "kept": bool(self.held["kept"]), "why": self.held["why"]}} if self.held is not None else {}),
        }


class _NoPass:
    """What a placement has in the place of the loop's outcome when the placer was not started at all (D-040 (2):
    every part to place was refused before it): no block was tried, no part has a record."""
    records: List[object] = []

    @staticmethod
    def parts() -> List[object]:
        return []


def _lift(model: Model, movable: Sequence[str]) -> None:
    """Set the parts off the board, each on a cell of its own beyond everything the board file holds: the loop then
    takes them for what they are in this run - parts without a place. Where they lie decides nothing: a lifted part
    is placed inside its area or goes back to where it stood."""
    if not movable:
        return
    right = max([model.outline.bounds[2]] + [part.fp.courtyard().bounds[2] for part in model.parts.values()])
    top = model.outline.bounds[1]
    largest = 0.0
    for key in movable:
        x0, y0, x1, y1 = model.parts[key].fp.courtyard().bounds
        largest = max(largest, x1 - x0, y1 - y0)
    pitch = 2.0 * largest if largest > 0.0 else 1.0       # a cell holds the largest part wherever its origin lies in it
    per_row = max(1, int(math.ceil(math.sqrt(len(movable)))))
    for number, key in enumerate(movable):
        model.move(key, right + pitch * (1 + number % per_row), top + pitch * (number // per_row), check=False)


def _put_back(model: Model, key: str, pose: tuple) -> None:
    """A part goes back to EXACTLY where it stood - position, rotation and side as the file has them (Model.move
    rounds a position to 0.1 um; a part that goes back must be found unmoved when the board is written)."""
    part = model.parts[key]
    x, y, rot, side = pose
    same_side = part.fp.side == side
    # a rotation and a side that already are the old ones are not set again: the board keeps the very numbers of
    # the file (an angle the file writes as 270 would come back as -90 - the same place, but a move for KiCad)
    model.board.move_footprint(part.fp.ref, x=x, y=y, rot=None if same_side and part.fp.rot == rot else rot,
                               side=None if same_side else side)
    model.move(key, check=False)                          # nothing moves: the model reads the part's state again


def _copper_on(model: Model, keys: Sequence[str]) -> List[str]:
    """The parts among `keys` on whose pads copper of the board ends: a track end or a via of the pad's own net
    inside the pad, on a layer the pad has copper on. pcbx moves no copper with a part."""
    board = model.board
    ends: Dict[str, list] = {}
    for track in board.tracks:
        if track.net:
            ends.setdefault(track.net, []).extend(((track.start[0], track.start[1], track.layer),
                                                   (track.end[0], track.end[1], track.layer)))
    for via in board.vias:
        if via.net:
            ends.setdefault(via.net, []).extend((via.x, via.y, layer) for layer in via.layers)
    if not ends:
        return []
    points = {net: (np.array([entry[0] for entry in found], dtype=float), np.array([entry[1] for entry in found], dtype=float),
                    np.array([entry[2] for entry in found], dtype=object)) for net, found in ends.items()}
    hit = []
    for key in keys:
        for pad in model.parts[key].fp.pads:
            if not pad.net or pad.net not in points or not pad.copper_layers:
                continue
            xs, ys, layers = points[pad.net]
            poly = pad.polygon()
            x0, y0, x1, y1 = poly.bounds
            near = (xs >= x0) & (xs <= x1) & (ys >= y0) & (ys <= y1) & np.isin(layers, list(pad.copper_layers))
            if near.any() and bool(shapely.intersects_xy(poly, xs[near], ys[near]).any()):
                hit.append(key)
                break
    return hit


def _drop_ways(model: Model, anchor: Optional[str] = None) -> int:
    """Take the kept ways out of the model again - those of one anchor, or all of them. -> how many were dropped."""
    gone = {entry.get("label") for entry in model.custom_keepouts
            if entry.get("rule") == WAYS_RULE and (anchor is None or anchor in (entry.get("exempt") or ()))}
    if not gone:
        return 0
    model.custom_keepouts[:] = [entry for entry in model.custom_keepouts if entry.get("label") not in gone]
    for label in gone:
        model.custom_exempt.pop(label, None)
    model.touch()
    return len(gone)


def _keep_ways(loop: Loop, block: dict, classes: dict, kept_ways: Dict[str, List[dict]], say: Callable[[str], None]) -> None:
    """The loop's `after_anchor`: the anchor of a block stands and no other part of it does. For the controller's
    block and for a fine-pitch IC (the owner's HR-METHOD-03) a straight way out is kept free in front of every pin
    whose signal leaves the block: no pad of another part may stand in it (v1's task B-508, pcbx.place.placer).
    Called in every try of a block - the anchor may stand elsewhere than before: the ways of the try before go first."""
    anchor, model = block.get("anchor"), loop.model
    _drop_ways(model, anchor)
    kept_ways.pop(anchor, None)
    part = model.parts.get(anchor)
    if part is None or not part.placed:
        return                                            # (an anchor that KEEPS its place - a locked controller, a
    #                                                       connector - has pins that leave like any other: its ways
    #                                                       are kept too, D-041's finding on public_devobordo)
    if block.get("kind") != "mcu" and len(part.fp.pads) <= FINE_PITCH_PADS:
        return
    supply = set(classes.get("supply_nets") or []) | set(classes.get("ground_nets") or [])
    own = set(block["parts"])
    pads = model.board.net_pads()

    def leaves(net: str) -> bool:                         # a signal with an end outside the block
        return net not in supply and any(pad.fp.ref not in own for pad in pads.get(net, []))

    found = [way for way in ways_out(model, anchor, getattr(loop, "rules", None), loop.options.margin_mm) if leaves(way["net"])]
    kept = [way for way in found if way["area"] is not None]
    for way in kept:
        way["label"] = f"the way out of {way['pad']} ({way['net']}) that is kept free in its area"
        model.custom_keepouts.append({"rule": WAYS_RULE, "zone": _Kept(way["area"], [way["layer"]], way["label"]),
                                      "flags": {"pad"}, "exempt": {anchor}, "label": way["label"]})
        model.custom_exempt[way["label"]] = {anchor}
    if kept:
        model.touch()
        kept_ways[anchor] = kept
    say(f"{block['id']}: ways out - {len(found)} pins of {anchor} have to leave the block; a way is kept free for "
        f"{len(kept)} of them before any other part of the block is placed")


def _look(model: Model, outcome, movable: Sequence[str]) -> dict:
    """What a pass left, read from the model and from the loop's records: the parts without a place, how many
    stand over a limit and where a hard rule is broken, and the place of every part that has one."""
    records = {part.ref: part for part in outcome.parts()}
    placed = [key for key in movable if model.is_placed(key)]
    return {"unplaced": [key for key in movable if key not in set(placed)], "placed": len(placed),
            "over": sum(1 for key in placed if key in records and records[key].faulty),
            "rejects": sum(1 for key in placed if key in records and records[key].reject),
            "poses": {key: model.parts[key].pose for key in placed}}


def _more_passes(model: Model, blocks: dict, given: Options, movable: Sequence[str], unplaced: Sequence[str]) -> list:
    """The passes that follow a first one that left parts without a place: [(what is tried, Options)] - a place kept
    before the first block for more anchors than v1 keeps one for (the module text, point 6). A pass that would
    keep a place for the very anchors of an earlier one is left out."""
    to_place, left = set(movable), set(unplaced)
    anchors = [block["anchor"] for block in blocks.get("blocks") or []
               if block["anchor"] in to_place and block["anchor"] in model.parts]
    if not anchors:
        return []
    size = {anchor: float(model.parts[anchor].area) for anchor in anchors}

    def kept_for(threshold: float) -> frozenset:
        return frozenset(anchor for anchor in anchors if size[anchor] >= threshold)

    behind = [size[block["anchor"]] for block in blocks.get("blocks") or []
              if block["anchor"] in size and any(ref in left for ref in block["parts"])]
    wanted = []
    if behind:
        wanted.append((min(behind), "a place is kept before the first block for every anchor of {size:.1f} mm2 or more - "
                                    "the smallest anchor of a block that left a part without a place"))
    wanted.append((0.0, "a place is kept before the first block for every anchor of the area"))
    seen = {kept_for(given.floorplan_min_mm2) if given.floorplan else frozenset()}
    more = []
    for threshold, text in wanted:
        kept = kept_for(threshold)
        if kept in seen:
            continue
        seen.add(kept)
        more.append((text.format(size=threshold), dataclasses.replace(given, floorplan=True, floorplan_min_mm2=threshold)))
    return more


def place(project, area: Area, *, index: Optional[Index] = None, classes: Optional[dict] = None,
          rules: Optional[dict] = None, layer_plan: Optional[dict] = None, time_limit_s: Optional[float] = None,
          options: Optional[Options] = None, ways: bool = True, log: Optional[Callable[[str], None]] = None) -> Placement:
    """Place the selected parts of `area` inside its polygon (see the module text). `project`: the working copy of
    a run - nothing is written here. `index`: the board's pcbx.area.Index when the caller has one; `rules`,
    `layer_plan`: rules.json and layer_plan.json when the caller has them (else the loop derives them, as v1's
    place does); `options`: pcbx.place.loop.Options (v1's numbers); `ways`: keep the ways out (point 5)."""
    return _run(project, area, True, index, classes, rules, layer_plan, time_limit_s, options, ways, log)


def unconfined(project, area: Area, *, index: Optional[Index] = None, classes: Optional[dict] = None,
               rules: Optional[dict] = None, layer_plan: Optional[dict] = None, time_limit_s: Optional[float] = None,
               options: Optional[Options] = None, ways: bool = True,
               log: Optional[Callable[[str], None]] = None) -> Placement:
    """THE MEASURE beside `place`: the same parts lifted and placed by the same loop, and nothing keeps them in the
    area - v1's placer on the same parts. The result is a Placement like any other (`confined` False); its
    `outside` names the parts that stand outside the area's polygon, and it is no placement of the area."""
    return _run(project, area, False, index, classes, rules, layer_plan, time_limit_s, options, ways, log)


def _run(project, area: Area, confine: bool, index: Optional[Index], classes: Optional[dict], rules: Optional[dict],
         layer_plan: Optional[dict], time_limit_s: Optional[float], options: Optional[Options], ways: bool,
         log: Optional[Callable[[str], None]]) -> Placement:
    if not improve.on(SWITCH):
        raise AreaError(f"placing an area is a change of v2 behind the switch {SWITCH}: it is neither kept nor tried "
                        f"(PCBX_TRY={SWITCH})")
    began = time.perf_counter()
    lines: List[str] = []
    notes: List[str] = []

    def say(text: str) -> None:
        lines.append(text)
        if log is not None:
            log(text)

    if index is None:
        index = Index(project, classes=classes)
    classes = index.classes
    board = project.board()
    area.check(board=board, known=index.parts)
    if board.outline is None:
        raise AreaError("the board has no closed outline on Edge.Cuts: nothing is placed without one")
    selected = set(area.parts)
    chosen_refs = {index.parts[key]["ref"] for key in selected}
    others = sorted({part["ref"] for key, part in index.parts.items() if key not in selected} - chosen_refs)
    model = crystal_module.judged(Model.open(project, classes=classes, fixed=others))     # (A-115: no pad of a foreign
    #                                                         net is placed under a crystal - behind V2-CRYSTAL-KEEPOUT)
    if confine and reserve_module.in_force(area):
        # A-105 (behind V2-AREA-RESERVE): WHAT THE AREA KEEPS FREE FOR THE BOARD takes no pad of a part that is placed
        # here - a reserved channel on its layer, a via site on every layer: keep-outs of the model (pcbx.place.legal
        # judges every place by them like a rule area that keeps pads out; `cannot_stand` reads them before the loop)
        free = reserve_module.keep_outs(area, _Kept)
        model.custom_keepouts.extend(free)
        model.touch()
        say(f"area {area.id}: {len(free)} reservation{'s' if len(free) != 1 else ''} kept free of pads - "
            + "; ".join(entry["label"] for entry in free[:4]) + (" ..." if len(free) > 4 else ""))
    # the layer plan and the rules the loop would derive itself (pcbx.place.loop._prepare) are derived here, once:
    # the room a part keeps from the edge is read from them, and the loop is handed the same
    if layer_plan is None:
        layer_plan = layerplan.plan(project, classes)
    if rules is None:
        try:
            rules = rules_module.derive(project, classes, currents_module.estimate(project, classes), plan=layer_plan)
        except Exception as error:                            # as in the loop: placed with the profile's design minima
            notes.append(f"no rules.json ({type(error).__name__}: {str(error)[:120]}): every part keeps the margin "
                         f"alone from the edge of the area, whatever the width of its tracks")
    context = params.Context(project=project, board=board, rules=rules, classes=classes, layer_plan=layer_plan)
    margin = params.resolve("area.margin", context)
    base = float(margin.value)
    whole = area.shape()
    movable = [key for key in sorted(selected, key=natural_key) if not model.parts[key].fixed]
    kept = [key for key in sorted(selected, key=natural_key) if model.parts[key].fixed]
    block_of = {key: index.parts[key]["block"] for key in selected}
    chosen_room = float((options if options is not None else Options()).margin_mm)
    usable, usable_of, edge_room = rooms(model, area, movable, rules, classes, layer_plan, base, chosen_room)
    if usable.is_empty or usable.area <= 0.0:
        raise AreaError(f"area {area.id}: nothing of it is left inside the board once its margin of {margin.value} mm "
                        f"is taken off")
    refused: Dict[str, str] = {}
    # a part that keeps its place is inside when it stands in the polygon itself: its place was not chosen here, and
    # a connector that hangs over the board's edge stands in its area all the same
    usable_of.update({key: whole for key in kept})
    if confine:                                               # the measure refuses nothing: it is v1's placer as it is
        sides = set(area.sides)
        for key in movable:
            fp = model.parts[key].fp
            if usable_of[key].is_empty:
                refused[key] = (f"nothing of the area is left for it: it keeps {edge_room[key]:g} mm from the edge "
                                f"(half of the widest track out of its pads and the placer's margin)")
            elif fp.through_hole and fp.side not in sides:
                refused[key] = (f"a through-hole part on side {fp.side}: the area names {'/'.join(area.sides)} alone, "
                                f"and pcbx does not flip a through-hole part")
            else:                                             # D-040 (2): no place can be legal - said before the loop
                why = cannot_stand(model, key, usable_of[key], area.sides)
                if why:
                    refused[key] = why
    to_place = [key for key in movable if key not in refused]
    origin = {key: model.parts[key].pose for key in to_place}
    # A-129 (behind V2-AREA-ONE-SIDE): the sides the loop is handed - without the switch the sides the area names
    taken = {"sides": list(area.sides), "why": None, "decided": False}
    if confine and improve.on(ONE_SIDE_SWITCH):
        fill = float((options if options is not None else Options()).one_side_fill)
        taken["sides"], taken["why"] = sides_to_take(model, area, to_place, usable, fill)
        taken.update(decided=True, first=list(taken["sides"]), first_why=taken["why"])
    # A-130 (behind V2-AREA-SIDE-BY-NET): the small parts of nets that take no via are held on the side the area's
    # parts stand on - a part at a time; the loop reads the hold through `model.keep_side`, set pass by pass
    hold = {"parts": {}, "now": {}, "why": None, "decided": False, "side": None}
    if confine and improve.on(SIDE_BY_NET_SWITCH):
        hold["parts"], hold["why"] = held_sides(model, area, to_place, classes)
        hold.update(decided=True, now=dict(hold["parts"]), first_why=hold["why"],
                    side=next(iter(hold["parts"].values()), None))
    wider = sorted({room for room in edge_room.values() if room > base + 1e-9})
    say(f"area {area.id}: {len(selected)} parts selected, {len(to_place)} to place, {len(kept)} keep their place"
        + (f", {len(refused)} are not placed" if refused else "")
        + f"; {usable.area:.1f} mm2 inside the margin of {margin.value} mm ({margin.reason})"
        + (f"; parts with wide tracks keep {', '.join(f'{room:g}' for room in wider)} mm from the edge" if wider else ""))
    for key, why in sorted(refused.items()):
        say(f"area {area.id}: {key} is not placed - {why}")
    if taken["decided"]:
        say(f"area {area.id}: {taken['why']}")
    if hold["decided"]:
        say(f"area {area.id}: {hold['why']}")
    for key in kept:
        part = model.parts[key]
        if not part.on_board:
            notes.append(f"{key} keeps its place ({', '.join(part.reasons)}) and lies off the board: it is not placed")
    anchors_away = sorted({block["anchor"] for block in index.v1.get("blocks", [])
                           if block["anchor"] not in selected and block["anchor"] in model.parts
                           and not model.parts[block["anchor"]].on_board
                           and any(ref in selected for ref in block["parts"])}, key=natural_key)
    for anchor in anchors_away:
        notes.append(f"{anchor} anchors parts of this area, is not selected and has no place yet: its parts are placed "
                     f"without it")
    copper_on = _copper_on(model, to_place)                   # asked while the parts stand where the copper ends
    if copper_on:
        text = (f"{len(copper_on)} parts that are placed again have copper of the board on their pads "
                f"({', '.join(copper_on[:8])}{' ...' if len(copper_on) > 8 else ''}): the tracks and vias stay where "
                f"they lie - pcbx moves no copper with a part")
        notes.append(text)
        say(text)
    mark = model.mark()
    if confine:
        # a part that is not placed at all is kept in NOTHING - no place is legal for it, wherever it lies now - and
        # it keeps its place for every mover of this run (the loop, a nudge): the model has it as fixed, with the word
        model.keep_in = {key: (Polygon() if key in refused else usable_of[key]) for key in movable}
        model.area_room = usable
        for key in refused:
            model.parts[key].fixed = True
            model.parts[key].reasons = list(model.parts[key].reasons) + ["no place in its area"]
    else:
        say(f"area {area.id}: THE MEASURE - nothing keeps the parts in the area (v1's placer on the same parts)")
    movable = to_place                                        # from here on: the parts that are lifted and placed
    _lift(model, movable)
    lifted = model.mark()                                 # every pass begins here: the parts lifted, nothing placed
    kept_ways: Dict[str, List[dict]] = {}
    blocks = index.v1 if index.v1.get("blocks") else dict(index.v1, blocks=[], order=[], corridors=index.v1.get("corridors") or [])

    def hook(block: dict, loop: Loop) -> None:
        try:
            _keep_ways(loop, block, classes, kept_ways, say)
        except Exception as error:        # the ways are a help and never the end of a placement: said, placed without
            anchor = block.get("anchor")
            _drop_ways(loop.model, anchor)
            kept_ways.pop(anchor, None)
            text = (f"{block.get('id')}: the ways out of {anchor} could NOT be kept ({type(error).__name__}: "
                    f"{str(error)[:90]}); the block is placed without them")
            if text not in notes:
                notes.append(text)
            say(text)

    def one_pass(pass_options: Optional[Options], seconds_left: Optional[float]):
        kept_ways.clear()
        if hold["decided"]:                              # A-130: the hold of this pass (none without the switch:
            model.keep_side = dict(hold["now"])          # the model is not touched)
        try:
            loop = Loop(project, classes, blocks=blocks, route_block=None, time_limit_s=seconds_left, rules=rules,
                        layer_plan=layer_plan, options=pass_options, log=say, after_anchor=hook if ways else None,
                        model=model, sides=(taken["sides"] or None) if confine else None)   # the measure: v1's own sides
            return loop.run()
        except PlaceError as error:
            model.take_back(mark)
            raise AreaError(f"area {area.id}: the placer could not start - {error}") from error
        finally:
            _drop_ways(model)             # the ways are kept for the placing alone: what stands afterwards is the parts
            if hold["decided"]:
                model.keep_side = {}      # ... and so is the hold: no later mover of the model is held by it

    given = options if options is not None else Options()
    planned = [("as v1 places a board: a place is kept before the first block for the large anchors alone", options)]
    passes: List[dict] = []
    first_pass = 1                # the number of the first pass with the sides in force (A-129: 2 after one side failed)
    if confine and refused and not movable:
        # D-040 (2): NO PART CAN STAND IN THE AREA - every part that was to be placed is refused on geometry alone
        # (`cannot_stand`, the room, the side). The placer is not started: it would look half a minute per part
        # for a place that does not exist
        planned = []
        reasons = sorted(set(refused.values()))
        say(f"area {area.id}: NO PART CAN STAND IN IT - all {len(refused)} parts to place are refused before the placer "
            f"looks at a single place: {reasons[0]}" + (f" (and {len(reasons) - 1} other reasons)" if len(reasons) > 1 else ""))
    while len(passes) < len(planned):
        text, pass_options = planned[len(passes)]
        left = None if time_limit_s is None else float(time_limit_s) - (time.perf_counter() - began)
        if passes:
            if left is not None and left < passes[-1]["seconds"]:
                say(f"area {area.id}: no further pass - {left:.0f} s are left of the time limit, the last pass took "
                    f"{passes[-1]['seconds']:.0f} s")
                break
            model.take_back(lifted)
            say(f"area {area.id}: pass {len(passes) + 1}, the whole area again - {text}")
        began_pass = time.perf_counter()
        outcome = one_pass(pass_options, left)
        entry = _look(model, outcome, movable)
        entry.update(number=len(passes) + 1, way=text, outcome=outcome, stands=False,
                     ways={anchor: list(found) for anchor, found in kept_ways.items()},
                     seconds=time.perf_counter() - began_pass, sides=list(taken["sides"]), held=bool(hold["now"]))
        passes.append(entry)
        if not entry["unplaced"]:
            break
        say(f"area {area.id}: pass {entry['number']} leaves {len(entry['unplaced'])} parts without a place "
            f"({', '.join(entry['unplaced'][:8])}{' ...' if len(entry['unplaced']) > 8 else ''})")
        if len(passes) == 1 and confine and len(taken["sides"]) < len(area.sides):
            # A-129: ONE SIDE HAS NOT THE PLACES - the whole area again with every side the area names, before any
            # other order of the parts is tried (the passes after it are planned as without the rule)
            taken["sides"], first_pass = list(area.sides), 2
            taken["why"] = (f"its parts take both sides: side {'/'.join(entry['sides'])} alone left "
                            f"{len(entry['unplaced'])} of them without a place")
            planned.append((f"every side the area names ({'/'.join(area.sides)}): one side left parts without a place",
                            pass_options))
            continue
        if len(passes) == first_pass and confine and hold["now"]:
            # A-130: THE HOLD LEFT A PART WITHOUT A PLACE - the whole area again without it, before any other pass
            hold["now"], first_pass = {}, first_pass + 1
            hold["why"] = (f"no part is held on a side: with {len(hold['parts'])} held on side {hold['side']} "
                           f"{len(entry['unplaced'])} parts were left without a place")
            planned.append(("no part is held on a side: the hold left parts without a place", pass_options))
            continue
        if len(passes) == first_pass and confine and not entry["placed"]:
            # D-040 (2): not one part found a place - each was tried on the area with nothing placed in it, so no
            # other order of the same parts finds one either
            say(f"area {area.id}: no further pass - not one part found a place inside the area; another order of the "
                f"same parts finds none either")
            break
        if len(passes) == first_pass and confine:
            planned.extend(_more_passes(model, blocks, given, movable, entry["unplaced"]))
    if passes:
        best = min(passes, key=lambda entry: (len(entry["unplaced"]), entry["rejects"], entry["over"], entry["number"]))
        best["stands"] = True
        if best is not passes[-1]:                            # the pass that stands is put back as it was
            model.take_back(lifted)
            for key, pose in best["poses"].items():
                model.move(key, *pose, check=False)
            say(f"area {area.id}: pass {best['number']} stands ({best['placed']} of {len(movable)} parts placed)")
        outcome = best["outcome"]
        kept_ways = best["ways"]
        stood_sides = list(best["sides"])
    else:
        outcome = _NoPass()                                   # the placer was not started (no part can stand)
        stood_sides = list(taken["sides"])
    sides_told = None
    if taken["decided"]:                                      # A-129: what the pass that stands was handed, and why
        why = taken["first_why"] if stood_sides == taken["first"] else taken["why"]
        if stood_sides == taken["first"] and len(passes) > 1 and len(taken["first"]) < len(area.sides):
            why += "; a pass with every side the area names placed no more of them"
        sides_told = {"named": list(area.sides), "taken": stood_sides, "why": why}
    held_told = None
    if hold["decided"]:                                       # A-130: whether the pass that stands kept the hold
        kept_hold = bool(passes and hold["parts"] and best["held"])
        why = hold["first_why"] if kept_hold or not hold["parts"] else hold["why"]
        if hold["parts"] and kept_hold and len(passes) > 1 and not passes[-1]["held"]:
            why += "; a pass without the hold placed no more of them"
        held_told = {"side": hold["side"], "parts": sorted(hold["parts"], key=natural_key), "kept": kept_hold,
                     "why": why}
    went_back = []
    for key in movable:
        if not model.is_placed(key):                          # no place inside the area: back to where it stood
            _put_back(model, key, origin[key])
            went_back.append(key)
    result = Placement(area, model, outcome, origin, movable, kept, went_back, usable, margin, mark,
                       time.perf_counter() - began, lines, notes, kept_ways, block_of, copper_on, context,
                       confined=confine, passes=passes, refused=refused, usable_of=usable_of, edge_room=edge_room,
                       sides=sides_told, held=held_told)
    say(f"area {area.id}: {len(result.placed)} of {len(movable) + len(refused)} parts placed" + (" inside it" if confine else "")
        + (f"; {len(result.unplaced)} without a place ({', '.join(result.unplaced[:8])})" if result.unplaced else "")
        + (f"; {len(result.kept_outside)} that keep their place stand outside it ({', '.join(result.kept_outside[:8])})"
           if result.kept_outside else "")
        + (f"; {len(result.outside)} outside the area ({', '.join(result.outside[:8])})" if result.outside else "")
        + (f"; {len(result.over)} over a limit ({', '.join(result.over[:8])})" if result.over else "")
        + (f"; {len(result.rejects)} where a hard rule is broken ({', '.join(result.rejects[:8])})" if result.rejects else "")
        + f" ({result.seconds:.1f} s)")
    return result
