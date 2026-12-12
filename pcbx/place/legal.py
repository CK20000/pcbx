"""
pcbx.place.legal - is this a place a part may take?

    verdict = legal.check(model, "C12", x, y, rot, side)        # one place, every reason spelled out
    verdict.ok, bool(verdict)        nothing blocks the place
    verdict.reasons                  [Reason(kind, blocking, drc, item, other, net, value, limit, text)]
    verdict.text()                   "pad C12.2 is 0.031 mm from track of /3V3_MCU on F.Cu (needs 0.100 mm)"

    many = legal.check_many(model, "C12", xs, ys, rot, side)    # thousands of places of one part (CASE-014)
    many.ok                          numpy bool array, one entry per place
    many.why                         first blocking reason per place as an index into KINDS (0 = legal)

What is tested (the part against everything else on the board as the model has it NOW - parts, tracks, vias):

    kind             blocks  what                                                         KiCad DRC finding
    outside          yes     pad copper or a hole outside the board, in a cut-out, or     copper_edge_clearance
                             nearer to the edge than the edge clearance
    courtyard        yes     its courtyard overlaps another courtyard on the same side    courtyards_overlap
                             by 0.010 mm or more (KiCad's own threshold, measured)
    body             yes     the same, where one of the two parts draws no courtyard      (none: KiCad cannot see it)
                             (the assumed courtyard of pcbx.board stands in)
    copper           yes     a pad nearer than the clearance to copper of another net:    clearance, shorting_items
                             pads, tracks, vias, copper drawings (CASE-022)
    hole_copper      yes     a drilled hole nearer than the hole clearance to copper      hole_clearance
                             of another net (its holes and the holes of the others);
                             an SMD pad on the hole of a via of its OWN net that was laid (none: the judge of a
                             since the model was made - a via in a pad (HR-MFG-03),       run refuses the board)
                             unless the owner's board file allows it
    hole_hole        yes     two drilled (round) holes nearer than hole-to-hole           hole_to_hole
    hole_courtyard   yes     a pad hole inside another part's courtyard, either side      pth_inside_courtyard,
                                                                                          npth_inside_courtyard
    keepout          yes     courtyard in a rule area that forbids footprints, pad in     items_not_allowed
                             one that forbids pads (also the rule areas the part carries,
                             and the areas a custom rule of the project closes:
                             `disallow footprint` with `A.intersectsArea('NAME')`)
                             ONLY behind the switch L-725 (pcbx.place.planes, B-509): a    (none: the judge of a
                             rule area the part carries that allows no copper pour would   run refuses the board,
                             take, in one piece, more than the judge allows from the fill  HR-SI-08)
                             of a supply plane or region of an inner layer (0.1 mm2), or
                             more than 1.0 mm2 from a ground plane of an inner layer
    library          yes     a pose (side, quarter turn) in which KiCad's library         lib_footprint_mismatch
                             comparison names the footprint and does not name it as the
                             board came - asked of KiCad once per project, only where the
                             project counts the type as an error (pcbx.place.poses, N-027)
    silk             yes     ONLY where the project counts the finding as an error:
                             a pad opening or the drawn silkscreen of the part on a       (none claimed: a text
                             silkscreen drawing of the BOARD (a pin label, a frame line;   KiCad gave no letters for
                             Model.silk_drawings, Shape.silk);                             counts with its box)
                             its drawn silkscreen nearer than the project's silk          silk_overlap
                             clearance to such a drawing of the board;
                             its drawn silkscreen nearer than the project's silk          silk_overlap
                             clearance to the drawn silkscreen of another part;
                             its drawn silkscreen on the pad opening of another part,     silk_over_copper
                             or a pad opening of it on another part's drawn silkscreen;
                             its drawn silkscreen nearer to the board edge than the       silk_edge_clearance
                             silk clearance
    thermal          yes     ONLY where the project counts the finding as an error:       starved_thermal (claimed
                             a pad that a pour joins by a thermal relief - a pad of the   when no spoke of the pad is
                             part, or a pad of a neighbour - may be left with fewer       unsure; else none: KiCad may
                             spokes than the project's minimum, and could keep them       be content)
                             without this place (pcbx.place.thermal: KiCad's own rule
                             from distances, with a band of "unsure")

    crystal          yes     ONLY behind the switch V2-CRYSTAL-KEEPOUT (pcbx.place.crystal,      (none: HR-SI-06 is a hard
                             task A-115, D-059): a pad of a net that is neither the          rule of the judge, KiCad's
                             crystal's own nor ground would stand - by its ANCHOR, the       DRC knows nothing of it)
                             point a track ends on - inside a crystal's courtyard grown by
                             the rule's 0.2 mm, on either side of the board: no track of
                             its net could be laid to it there. Both ways round: a part at
                             a standing crystal, a crystal over standing pads. Asked of a
                             model that was marked for it (the area's commands, the nudge);
                             of a full run's own model only behind V2-CRYSTAL-KEEPOUT-RUN

`Reason.drc` names the finding KiCad's DRC would count as an ERROR for it under the project's own severities, or
is '' when KiCad would stay silent (ignored or warning-only finding, assumed courtyard). The model blocks either
way: a part on top of another part is wrong whether or not the project asks KiCad to say so.
A pad that touches foreign copper is `shorting_items` only when BOTH have a net - a short is between two nets.
Where one of them has none (the pad of an unconnected pin, the letters of a text on a copper layer) KiCad 9.0.6
reports `clearance` with an actual distance of 0.0000 mm (measured on public_devobordo and complex_hierarchy,
test_place_model.py). For an obstacle that only BOUNDS something no finding is claimed (`drc` ''): the box that
holds a text on copper for certain (pcbx reads no font; KiCad measures the letters - four parts of the designer
of pic_programmer stand in such a box without a finding) and a drawn solder-mask opening (KiCad's
`solder_mask_bridge` is measured on the pad's own opening). The model refuses the place all the same.

Not tested here: the TEXTS of the parts on the silkscreen (pcbx.place.silk asks KiCad after the placement and hides
the text KiCad names), solder-mask bridges, zones beyond the spokes of thermal reliefs (KiCad refills a zone round
a pad; whether a supply region survives that is HR-SI-08 and is checked on the filled board), routability
(pcbx.escape).

Distances are exact (shapely on the model's polygons; round shapes are polygons within 0.001 mm). A candidate
place is only translated, so thousands of places cost a few vectorised queries: a coarse search with the largest
clearance of the rules, then exact distances for the few pairs that are near (CASE-014: prefilter first).
`TOL` is the slack given to a limit; `margin` (mm) is added to every clearance for a caller that wants room.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from shapely.ops import unary_union

from .model import (COURTYARD_SHRINK_MM, KIND_IDS, SILK_MASK_MARGIN_MM, SILK_TEXT_MARGIN_MM, Group, Model, PlaceError,
                    Scene, Shape, norm_angle)
from . import crystal as crystal_module
from . import planes

TOL = 0.001                 # mm: a distance within 1 um of its limit meets the limit
TYPE_THERMAL = "starved_thermal"
SAME_PLACE_MM = 1e-9              # B-500R: a place asked IS the place where the part stands (floating point only)
AREA_EPS = 1e-6             # mm2: two shapes that share less area than this only touch
KINDS = ("", "outside", "courtyard", "body", "copper", "hole_copper", "hole_hole", "hole_courtyard", "keepout", "silk",
         "library", "thermal", "area",     # "area" (v2, task A-102) stands behind v1's: the codes of v1's kinds are unchanged
         "crystal")                        # ... and so does "crystal" (v2, task A-115)
KIND_CODE = {name: code for code, name in enumerate(KINDS)}
SIDE_NAME = {"F": "front", "B": "back"}


@dataclass
class Reason:
    kind: str                       # one of KINDS
    blocking: bool                  # the model refuses the place because of it
    drc: str                        # the finding KiCad's DRC would count as an error ('' = KiCad stays silent)
    item: str                       # what of the part: 'courtyard', 'pad C5.1', 'hole J1.3'
    other: str                      # what is in the way: 'U3', 'track of /NET on F.Cu', 'board edge', ...
    net: str                        # net of the other item ('' when it has none)
    value: Optional[float]          # measured: mm, or mm2 for an overlap
    limit: Optional[float]
    text: str

    def __str__(self) -> str:
        return self.text


class Verdict:
    """The answer for one place. True when nothing blocks it."""

    def __init__(self, ref: str, pose: Tuple[float, float, float, str], reasons: List[Reason]):
        self.ref, self.pose, self.reasons = ref, pose, reasons

    @property
    def ok(self) -> bool:
        return not any(reason.blocking for reason in self.reasons)

    @property
    def blocking(self) -> List[Reason]:
        return [reason for reason in self.reasons if reason.blocking]

    @property
    def drc(self) -> List[str]:
        """The DRC error types KiCad would report for this place (sorted, each once)."""
        return sorted({reason.drc for reason in self.reasons if reason.drc})

    def kinds(self) -> List[str]:
        return sorted({reason.kind for reason in self.reasons if reason.blocking})

    def text(self, limit: int = 4) -> str:
        blocking = self.blocking
        if not blocking:
            return "legal"
        shown = "; ".join(reason.text for reason in blocking[:limit])
        return shown + (f"; and {len(blocking) - limit} more" if len(blocking) > limit else "")

    def __bool__(self) -> bool:
        return self.ok

    def __repr__(self) -> str:
        x, y, rot, side = self.pose
        return f"Verdict({self.ref} at ({x:.4f}, {y:.4f}) {rot:g} deg {side}: {self.text()})"


class Verdicts:
    """The answers for many places of one part at one rotation and side."""

    def __init__(self, ref: str, xs, ys, rot: float, side: str, ok, why):
        self.ref, self.xs, self.ys, self.rot, self.side = ref, xs, ys, rot, side
        self.ok, self.why = ok, why

    def __len__(self) -> int:
        return len(self.ok)

    def counts(self) -> Dict[str, int]:
        """How many places fail for each kind of reason (the first one found per place), and how many are legal."""
        out = {"legal": int(self.ok.sum())}
        for code, name in enumerate(KINDS):
            if code:
                found = int((self.why == code).sum())
                if found:
                    out[name] = found
        return out

    def places(self) -> np.ndarray:
        """The legal places as an (n, 2) array."""
        return np.column_stack([self.xs[self.ok], self.ys[self.ok]])


# ============================================================================================= collecting
class _Hits:
    def __init__(self, count: int, detail: bool, scene: Scene):
        self.ok = np.ones(count, dtype=bool)
        self.why = np.zeros(count, dtype=np.int8)
        self.detail = detail
        self.scene = scene
        self.reasons: List[Reason] = []
        self.remap: Optional[np.ndarray] = None      # indexes of the places a test was given (None: all of them)

    def add(self, kind: str, cand, blocking: bool = True, drc="", item: str = "", group: Optional[Group] = None,
            obstacles=None, values=None, limits=None, other: str = "", text=None) -> None:
        cand = np.asarray(cand, dtype=np.int64)
        if cand.size == 0:
            return
        if self.remap is not None:
            cand = self.remap[cand]
        if blocking:
            fresh = cand[self.why[cand] == 0]
            self.why[fresh] = KIND_CODE[kind]
            self.ok[cand] = False
        if not self.detail:
            return
        for index in range(cand.size):
            other_name, net = other, ""
            if group is not None and obstacles is not None:
                obstacle = int(obstacles[index])
                other_name, net = group.label[obstacle] or group.owner[obstacle], group.net[obstacle]
            value = None if values is None else float(np.asarray(values).reshape(-1)[index])
            limit = None if limits is None else float(np.broadcast_to(np.asarray(limits, dtype=float),
                                                                       cand.shape)[index])
            finding = drc[index] if isinstance(drc, (list, tuple, np.ndarray)) else drc
            self.reasons.append(Reason(kind, blocking, str(finding), item, other_name, net, value, limit,
                                       text(item, other_name, net, value, limit) if callable(text) else str(text)))


def _moved(shape, xs, ys):
    """`shape` translated to every (x, y): an array of geometries made with one coordinate operation."""
    count = len(xs)
    out = np.empty(count, dtype=object)
    out[:] = shape
    if count == 0:
        return out
    points = shapely.get_num_coordinates(shape)
    offsets = np.repeat(np.column_stack([xs, ys]), points, axis=0)
    return shapely.transform(out, lambda coords: coords + offsets)


def _shared_area(shapes_a, shapes_b) -> np.ndarray:
    return shapely.area(shapely.intersection(shapes_a, shapes_b))


def _near_boxes(bounds, xs, ys, other_bounds, reach: float) -> np.ndarray:
    """Bounding-box test of one translated shape against many obstacles (the prefilter of CASE-014)."""
    x0, y0, x1, y1 = bounds
    return ((other_bounds[:, 0] <= x1 + xs + reach) & (other_bounds[:, 2] >= x0 + xs - reach) &
            (other_bounds[:, 1] <= y1 + ys + reach) & (other_bounds[:, 3] >= y0 + ys - reach))


def _owner_id(scene: Scene, ref: str) -> int:
    return scene.owners.get(ref, -1)


def _net_id(scene: Scene, net: str) -> int:
    return scene.nets.get(net, -1) if net else -2          # a pad without a net is foreign to everything


# ============================================================================================= the tests
def _test_outside(model: Model, shape: Shape, xs, ys, margin: float, hits: _Hits) -> None:
    if model.outline is None:
        return
    solid = [geometry for geometry in (shape.copper, shape.holes) if geometry is not None]
    if not solid:
        return
    body = unary_union(solid) if len(solid) > 1 else solid[0]
    allowed = model.allowed_for(margin)
    bad = np.zeros(xs.size, dtype=bool)
    unsure = np.ones(xs.size, dtype=bool)
    inner = model.inner_box(margin)
    if inner is not None:
        # a place whose box lies in a rectangle that is inside the allowed area needs no exact test (CASE-014)
        bx0, by0, bx1, by1 = body.bounds
        unsure = (xs + bx0 < inner[0]) | (ys + by0 < inner[1]) | (xs + bx1 > inner[2]) | (ys + by1 > inner[3])
    if unsure.any():
        bad[unsure] = ~shapely.covers(allowed, _moved(body, xs[unsure], ys[unsure]))
    if not bad.any():
        return
    cand = np.nonzero(bad)[0]
    if not hits.detail:
        hits.add("outside", cand)
        return
    limit = model.edge_clearance + margin
    edge = model.outline.boundary
    for index in cand:
        for pad in shape.pads:
            for what, geometry in (("pad", pad.poly), ("hole", pad.hole)):
                if geometry is None:
                    continue
                placed = _moved(geometry, xs[index:index + 1], ys[index:index + 1])[0]
                if shapely.covers(allowed, placed):
                    continue
                gap = float(placed.distance(edge))
                # KiCad reports copper nearer to the edge than the clearance; a pad far outside the board is
                # no finding for KiCad - and no place for a part (ACCEPTANCE.md 4: not placed)
                finding = "copper_edge_clearance" if (what == "pad" and gap < model.edge_clearance - TOL) else ""
                if shapely.covers(model.outline, placed):
                    hits.add("outside", [index], drc=finding, item=f"{what} {pad.name}", other="board edge",
                             values=[gap], limits=limit,
                             text=f"{what} {pad.name} is {gap:.3f} mm from the board edge (needs {limit:.3f} mm)")
                else:
                    off = float(placed.difference(model.outline).area)
                    hits.add("outside", [index], drc=finding, item=f"{what} {pad.name}", other="board edge",
                             values=[-off], limits=limit,
                             text=f"{what} {pad.name} lies outside the board outline ({off:.3f} mm2 of it)")


def _test_area(model: Model, shape: Shape, xs, ys, hits: _Hits) -> None:
    """v2 (task A-102, F1-2): a part that was selected for an AREA stands inside the area - its courtyards as drawn,
    its pad copper and its holes, all of it. `model.keep_in` is {part key: polygon}; pcbx.area.place sets it (behind
    its switch) and nobody else does: without it nothing is tested here and v1's answers stand as they were.
    The area is the owner's wish, not a rule of KiCad: no DRC finding is claimed. No `margin`: the room an area keeps
    to its parts is taken off the polygon by the caller."""
    keep_in = getattr(model, "keep_in", None)
    area = keep_in.get(shape.ref) if keep_in else None
    if area is None:
        return
    if area.is_empty:                                     # kept in NOTHING: the part has no place in this run at all
        hits.add("area", np.arange(xs.size), item="part", other="its area",
                 text=f"{shape.ref} has no place in its area: nothing of the area is left for it")
        return
    solid = [geometry for geometry in list(shape.courts_full.values()) + [shape.copper, shape.holes]
             if geometry is not None and not geometry.is_empty]
    if not solid:
        return
    body = unary_union(solid) if len(solid) > 1 else solid[0]
    bx0, by0, bx1, by1 = body.bounds
    ax0, ay0, ax1, ay1 = area.bounds
    # the cheap tests first (CASE-014): a place whose box leaves the box of the area is outside for certain; a place
    # whose box the area covers is inside for certain; only what is left - a place at a slanted or notched edge of
    # the area - is asked with the part's own outline. The answer is the exact one in every case.
    maybe = (xs + bx0 >= ax0 - TOL) & (ys + by0 >= ay0 - TOL) & (xs + bx1 <= ax1 + TOL) & (ys + by1 <= ay1 + TOL)
    bad = ~maybe
    if maybe.any():
        inside = shapely.covers(area, shapely.box(xs[maybe] + bx0, ys[maybe] + by0, xs[maybe] + bx1, ys[maybe] + by1))
        unsure = np.nonzero(maybe)[0][~inside]
        if unsure.size:
            bad[unsure] = ~shapely.covers(area, _moved(body, xs[unsure], ys[unsure]))
    cand = np.nonzero(bad)[0]
    if not cand.size:
        return
    if not hits.detail:
        hits.add("area", cand)
        return
    for index in cand:
        placed = _moved(body, xs[index:index + 1], ys[index:index + 1])[0]
        off = float(placed.difference(area).area)
        hits.add("area", [index], item="part", other="its area", values=[off], limits=0.0,
                 text=f"{shape.ref} leaves its area ({off:.3f} mm2 of its courtyard, pads and holes lie outside)")


def _test_crystal(model: Model, shape: Shape, xs, ys, hits: _Hits) -> None:
    """v2 (task A-115, D-059), behind the switch V2-CRYSTAL-KEEPOUT: HR-SI-06 as a rule of the placement - no pad of a
    foreign net with its anchor inside the keep-out of a crystal (pcbx.place.crystal says which pads, which layers and
    why the anchor, and whose models it judges: the area's commands' and the nudge's - a full run's own model only
    behind V2-CRYSTAL-KEEPOUT-RUN). With the switch off, for a model that is not judged and on a board without a
    crystal, nothing is tested here and every answer stands as it was. No `margin`: the rule's own growth of the
    courtyard is its room. No finding of KiCad's is claimed."""
    rule = crystal_module.rule_of(model)
    if rule is None or not len(xs):
        return
    for cand, pad, net, crystal in rule.refused(model, shape, xs, ys, every=hits.detail):
        hits.add(crystal_module.KIND, cand, item=f"pad {pad}", other=f"crystal {crystal}",
                 text=f"pad {pad} of {net} would stand inside the keep-out of the crystal {crystal} (its courtyard grown "
                      f"by {rule.growth:g} mm): no track of {net} may be laid to it there ({crystal_module.RULE})")


def _test_courtyards(model: Model, scene: Scene, shape: Shape, xs, ys, margin: float, hits: _Hits) -> None:
    """Courtyard against the courtyards on the same side. Both are the shrunk courtyards KiCad tests
    (model.COURTYARD_SHRINK_MM): touching is legal, they collide from an overlap of 0.010 mm on."""
    me = _owner_id(scene, shape.ref)
    reach = model.courtyard_clearance + margin
    severe = model.severity("courtyards_overlap") == "error"
    for side, court in shape.courts.items():
        group = scene.court.get(side)
        if group is None or not len(group):
            continue
        moved = _moved(court, xs, ys)
        cand, obstacle = group.near(moved, reach)
        keep = group.owner_id[obstacle] != me
        cand, obstacle = cand[keep], obstacle[keep]
        if not cand.size:
            continue
        gap = np.zeros(cand.size)
        if reach > 0:
            gap = shapely.distance(moved[cand], group.geoms[obstacle])
            near = gap < reach - TOL
            cand, obstacle, gap = cand[near], obstacle[near], gap[near]
        drawn = group.flag[obstacle] & shape.court_drawn
        shared = np.zeros(cand.size)
        if hits.detail and cand.size:
            full = _moved(shape.courts_full[side], xs, ys)
            shared = np.array([full[int(c)].intersection(group.full[int(o)]).area for c, o in zip(cand, obstacle)])
        for is_drawn, kind in ((True, "courtyard"), (False, "body")):
            pick = drawn == is_drawn
            finding = "courtyards_overlap" if (is_drawn and severe) else ""
            note = "" if is_drawn else " (a courtyard assumed by pcbx: one of the two parts draws none)"
            hits.add(kind, cand[pick], drc=finding, item="courtyard", group=group, obstacles=obstacle[pick],
                     values=np.where(shared[pick] > 0, shared[pick], gap[pick]), limits=reach,
                     text=lambda item, other, net, value, limit, side=side, note=note, overlap=shared[pick]:
                     (f"courtyard overlaps the courtyard of {other} on the {SIDE_NAME[side]} side "
                      f"({value:.3f} mm2){note}") if limit <= 0 or float(np.max(overlap, initial=0.0)) > 0 else
                     (f"courtyard is {value + 2 * COURTYARD_SHRINK_MM:.3f} mm from the courtyard of {other} on the "
                      f"{SIDE_NAME[side]} side (needs {limit + 2 * COURTYARD_SHRINK_MM:.3f} mm){note}"))


def _clearances(model: Model, scene: Scene, pad, group: Group, obstacle) -> np.ndarray:
    """The clearance KiCad asks between a pad and each obstacle: the rules in force (one lookup per net, kind and
    layer), unless the pad or the obstacle has a local clearance - then the larger local value, never below the
    board minimum (KiCad's "local override")."""
    names = list(scene.nets)
    common = group.mask[obstacle] & pad.mask
    key = (group.net_id[obstacle] << 40) | (group.kind_id[obstacle] << 36) | common
    need = np.zeros(obstacle.size)
    for value in np.unique(key):
        pick = key == value
        first = int(np.nonzero(pick)[0][0])
        other = int(obstacle[first])
        need[pick] = model.clearance(pad.net, names[int(group.net_id[other])], model.first_layer(int(common[first])),
                                     group.kind[other] if group.kind[other] in ("Pad", "Track", "Via") else "Track")
    local = np.maximum(pad.override, group.override[obstacle])
    has_local = local > 0
    if has_local.any():
        need[has_local] = np.maximum(local[has_local], model.clearance_min)
    return need


def _hole_clearances(model: Model, own_override: float, group: Group, obstacle) -> np.ndarray:
    """Hole clearance per obstacle: the board's, or a larger local clearance of one of the two pads."""
    return np.maximum(model.hole_clearance, np.maximum(own_override, group.override[obstacle]))


def _same_net(scene: Scene, pad, group: Group, obstacle) -> np.ndarray:
    """True where an obstacle is of the pad's own net: no clearance applies. A pad without a net is foreign to
    everything - except that KiCad compares net codes, so a track or via without a net (a stub on an unconnected
    pin) is not tested against it. A net-tie drawing counts for every net it joins."""
    if pad.net:
        net_id = _net_id(scene, pad.net)
        same = group.net_id[obstacle] == net_id
        for index, others in group.also.items():
            if net_id in others:
                same |= obstacle == index
        return same
    if group is scene.copper:
        return (group.net_id[obstacle] == 0) & ((group.kind_id[obstacle] == KIND_IDS["Track"]) |
                                                (group.kind_id[obstacle] == KIND_IDS["Via"]))
    return np.zeros(obstacle.size, dtype=bool)


def _pairs(group: Group, union, xs, ys, reach: float, me: int, mask: Optional[int] = None):
    """Places and obstacles of `group` within `reach` of the translated `union` (the coarse search)."""
    cand, obstacle = group.near(_moved(union, xs, ys), max(reach, 1e-9))
    keep = group.owner_id[obstacle] != me
    if mask is not None:
        keep &= (group.mask[obstacle] & mask) != 0
    return cand[keep], obstacle[keep]


def _test_copper(model: Model, scene: Scene, shape: Shape, xs, ys, margin: float, hits: _Hits) -> None:
    """Pad copper against copper of other nets on a common layer (CASE-022: both pads clear of foreign copper)."""
    me = _owner_id(scene, shape.ref)
    reach = model.clearance_max + margin + TOL
    for group in (scene.pads, scene.copper):
        if group is None or not len(group):
            continue
        for mask, pad_indexes in shape.groups.items():
            union = shape.union_of(mask)
            cand, obstacle = _pairs(group, union, xs, ys, reach, me, mask)
            if not cand.size:
                continue
            for pad_index in pad_indexes:
                pad = shape.pads[pad_index]
                pick = _near_boxes(pad.bounds, xs[cand], ys[cand], group.bounds[obstacle], reach)
                pick &= ~_same_net(scene, pad, group, obstacle)
                if not pick.any():
                    continue
                c, o = cand[pick], obstacle[pick]
                gap = shapely.distance(_moved(pad.poly, xs[c], ys[c]), group.geoms[o])
                need = _clearances(model, scene, pad, group, o) + margin
                bad = gap < need - TOL
                if not bad.any():
                    continue
                c, o, gap, need = c[bad], o[bad], gap[bad], need[bad]
                # a short is KiCad's finding between two NETS; touching copper without a net is `clearance`, 0.0 mm;
                # for an obstacle that only bounds something (the box of a text, a drawn mask opening: `flag` of
                # the copper group) no finding is claimed - KiCad measures the thing itself
                both = (group.net_id[o] != 0) if pad.net else np.zeros(o.size, dtype=bool)
                hits.add("copper", c, drc=["" if bound else ("shorting_items" if value <= 0 and netted else "clearance")
                                           for value, netted, bound in zip(gap, both, group.flag[o])]
                         if hits.detail else "", item=f"pad {pad.name}", group=group, obstacles=o, values=gap,
                         limits=need,
                         text=lambda item, other, net, value, limit:
                         (f"{item} lies on {other}" if value <= 0 else
                          f"{item} is {value:.3f} mm from {other} (needs {limit:.3f} mm)"))


def _test_holes(model: Model, scene: Scene, shape: Shape, xs, ys, margin: float, hits: _Hits) -> None:
    me = _owner_id(scene, shape.ref)
    holed = [pad for pad in shape.pads if pad.hole is not None]
    # ---- the part's holes against copper of other nets, on every layer
    reach = max(model.hole_clearance, model.override_max) + margin
    if holed and reach > 0:
        for group in (scene.pads, scene.copper):
            if group is None or not len(group):
                continue
            cand, obstacle = _pairs(group, shape.holes, xs, ys, reach, me)
            if not cand.size:
                continue
            for pad in holed:
                pick = _near_boxes(pad.hole.bounds, xs[cand], ys[cand], group.bounds[obstacle], reach)
                pick &= ~_same_net(scene, pad, group, obstacle)
                if not pick.any():
                    continue
                c, o = cand[pick], obstacle[pick]
                gap = shapely.distance(_moved(pad.hole, xs[c], ys[c]), group.geoms[o])
                need = _hole_clearances(model, pad.override, group, o) + margin
                bad = (gap < need - TOL) & (need > 0)
                hits.add("hole_copper", c[bad], drc=_finding(model, "hole_clearance"), item=f"hole {pad.name}",
                         group=group, obstacles=o[bad], values=gap[bad], limits=need[bad],
                         text=lambda item, other, net, value, limit:
                         f"{item} is {value:.3f} mm from {other} (hole clearance {limit:.3f} mm)")
    # ---- the holes of the others against the part's copper
    if shape.copper is not None and reach > 0:
        for group in (scene.pad_holes, scene.via_holes):
            if group is None or not len(group):
                continue
            cand, obstacle = _pairs(group, shape.copper, xs, ys, reach, me)
            if not cand.size:
                continue
            for pad in shape.pads:
                if pad.poly is None:
                    continue
                pick = _near_boxes(pad.bounds, xs[cand], ys[cand], group.bounds[obstacle], reach)
                if pad.net:
                    pick &= group.net_id[obstacle] != _net_id(scene, pad.net)
                if not pick.any():
                    continue
                c, o = cand[pick], obstacle[pick]
                gap = shapely.distance(_moved(pad.poly, xs[c], ys[c]), group.geoms[o])
                need = _hole_clearances(model, pad.override, group, o) + margin
                bad = (gap < need - TOL) & (need > 0)
                hits.add("hole_copper", c[bad], drc=_finding(model, "hole_clearance"), item=f"pad {pad.name}",
                         group=group, obstacles=o[bad], values=gap[bad], limits=need[bad],
                         text=lambda item, other, net, value, limit:
                         f"{item} is {value:.3f} mm from {other} (hole clearance {limit:.3f} mm)")
    # ---- an SMD pad of the part on the hole of a via that stands, also of its own net: a via in a pad (HR-MFG-03;
    #      KiCad has no finding for it - the judge of a run refuses the board). A via of another net is caught above.
    #      Only vias laid SINCE the model was made count (mask 1): a via the board came with is its designer's own
    #      (thermal vias in an exposed pad - 179 of the 1 198 human positions of the place rows stand on one).
    group = scene.via_holes
    if not model.via_in_pad and shape.copper is not None and group is not None and len(group):
        cand, obstacle = _pairs(group, shape.copper, xs, ys, margin + TOL, me, mask=1)
        if cand.size:
            for pad in shape.pads:
                if pad.poly is None or pad.hole is not None:
                    continue
                pick = _near_boxes(pad.bounds, xs[cand], ys[cand], group.bounds[obstacle], margin + TOL)
                if pad.net:
                    pick &= group.net_id[obstacle] == _net_id(scene, pad.net)
                if not pick.any():
                    continue
                c, o = cand[pick], obstacle[pick]
                gap = shapely.distance(_moved(pad.poly, xs[c], ys[c]), group.geoms[o])
                bad = gap < margin + TOL
                hits.add("hole_copper", c[bad], drc="", item=f"pad {pad.name}", group=group, obstacles=o[bad],
                         values=gap[bad], limits=margin,
                         text=lambda item, other, net, value, limit:
                         f"{item} would lie on the {other}: a via in a pad (HR-MFG-03)")
    # ---- drilled hole to drilled hole (round holes only: a slot is milled)
    reach = model.hole_to_hole + margin
    drilled = [pad for pad in holed if pad.round_hole]
    if drilled and reach > 0:
        union = unary_union([pad.hole for pad in drilled])
        for group in (scene.pad_holes, scene.via_holes):
            if group is None or not len(group):
                continue
            cand, obstacle = _pairs(group, union, xs, ys, reach, me)
            keep = group.flag[obstacle]
            cand, obstacle = cand[keep], obstacle[keep]
            if not cand.size:
                continue
            for pad in drilled:
                pick = _near_boxes(pad.hole.bounds, xs[cand], ys[cand], group.bounds[obstacle], reach)
                if not pick.any():
                    continue
                c, o = cand[pick], obstacle[pick]
                gap = shapely.distance(_moved(pad.hole, xs[c], ys[c]), group.geoms[o])
                bad = gap < reach - TOL
                hits.add("hole_hole", c[bad], drc=_finding(model, "hole_to_hole"), item=f"hole {pad.name}",
                         group=group, obstacles=o[bad], values=gap[bad], limits=reach,
                         text=lambda item, other, net, value, limit:
                         f"{item} is {value:.3f} mm from {other} (drilled holes need {limit:.3f} mm)")
    # ---- a pad hole inside a courtyard of another part (KiCad looks at both sides, drawn courtyards only)
    for side in ("F", "B"):
        group = scene.court.get(side)
        if holed and group is not None and len(group):
            cand, obstacle = _pairs(group, shape.holes, xs, ys, 0.0, me)
            keep = group.flag[obstacle]
            cand, obstacle = cand[keep], obstacle[keep]
            for pad in holed:
                if not cand.size:
                    break
                pick = _near_boxes(pad.hole.bounds, xs[cand], ys[cand], group.bounds[obstacle], 0.0)
                if not pick.any():
                    continue
                c, o = cand[pick], obstacle[pick]
                shared = _shared_area(_moved(pad.hole, xs[c], ys[c]), group.geoms[o])
                bad = shared > AREA_EPS
                finding = "npth_inside_courtyard" if pad.kind == "np_thru_hole" else "pth_inside_courtyard"
                hits.add("hole_courtyard", c[bad], drc=_finding(model, finding), item=f"hole {pad.name}",
                         group=group, obstacles=o[bad], values=shared[bad], limits=0.0,
                         text=lambda item, other, net, value, limit, side=side:
                         f"{item} lies inside the courtyard of {other} ({SIDE_NAME[side]} side)")
    if shape.court_drawn:
        group = scene.pad_holes
        if group is not None and len(group):
            for side, court in shape.courts.items():
                moved = _moved(court, xs, ys)
                cand, obstacle = group.near(moved, 0.0)
                keep = group.owner_id[obstacle] != me
                cand, obstacle = cand[keep], obstacle[keep]
                if not cand.size:
                    continue
                shared = _shared_area(moved[cand], group.geoms[obstacle])
                bad = shared > AREA_EPS
                cand, obstacle, shared = cand[bad], obstacle[bad], shared[bad]
                for index in range(cand.size if hits.detail else 0):
                    is_npth = group.kind[int(obstacle[index])] == "npth"
                    hits.add("hole_courtyard", cand[index:index + 1],
                             drc=_finding(model, "npth_inside_courtyard" if is_npth else "pth_inside_courtyard"),
                             item="courtyard", group=group, obstacles=obstacle[index:index + 1],
                             values=shared[index:index + 1], limits=0.0,
                             text=lambda item, other, net, value, limit, side=side:
                             f"{other} lies inside the part's courtyard ({SIDE_NAME[side]} side)")
                if not hits.detail:
                    hits.add("hole_courtyard", cand)


def _finding(model: Model, drc_type: str) -> str:
    return drc_type if model.severity(drc_type) == "error" else ""


def _test_keepouts(model: Model, scene: Scene, shape: Shape, xs, ys, margin: float, hits: _Hits) -> None:
    me = _owner_id(scene, shape.ref)
    finding = _finding(model, "items_not_allowed")
    # ---- rule areas of the board (and of other footprints) against the part
    for side, court in shape.courts.items():
        group = scene.keep_parts.get(side)
        if group is None or not len(group):
            continue
        moved = _moved(court, xs, ys)
        cand, obstacle = group.near(moved, 0.0)
        keep = group.owner_id[obstacle] != me
        if model.custom_exempt and obstacle.size:        # a custom rule that names the parts it does not mean
            keep &= np.array([shape.ref not in model.custom_exempt.get(group.label[int(index)], ())
                              for index in obstacle], dtype=bool)
        cand, obstacle = cand[keep], obstacle[keep]
        if not cand.size:
            continue
        shared = _shared_area(moved[cand], group.geoms[obstacle])
        bad = (shared > AREA_EPS) & ~group.flag[obstacle]        # flag: a drawing on the board's silkscreen, tested below
        hits.add("keepout", cand[bad], drc=finding if shape.court_drawn else "", item="courtyard", group=group,
                 obstacles=obstacle[bad], values=shared[bad], limits=0.0,
                 text=lambda item, other, net, value, limit:
                 f"courtyard lies in {other}, which allows no footprints ({value:.3f} mm2)")
    group = scene.keep_pads
    if group is not None and len(group):
        for mask, pad_indexes in shape.groups.items():
            cand, obstacle = _pairs(group, shape.union_of(mask), xs, ys, 0.0, me, mask)
            if model.custom_exempt and obstacle.size:
                meant = np.array([shape.ref not in model.custom_exempt.get(group.label[int(index)], ())
                                  for index in obstacle], dtype=bool)
                cand, obstacle = cand[meant], obstacle[meant]
            if not cand.size:
                continue
            for pad_index in pad_indexes:
                pad = shape.pads[pad_index]
                pick = _near_boxes(pad.bounds, xs[cand], ys[cand], group.bounds[obstacle], 0.0)
                if not pick.any():
                    continue
                c, o = cand[pick], obstacle[pick]
                shared = _shared_area(_moved(pad.poly, xs[c], ys[c]), group.geoms[o])
                bad = shared > AREA_EPS
                hits.add("keepout", c[bad], drc=finding, item=f"pad {pad.name}", group=group, obstacles=o[bad],
                         values=shared[bad], limits=0.0,
                         text=lambda item, other, net, value, limit:
                         f"{item} lies in {other}, which allows no pads")
    # ---- the rule areas the part carries against the others
    front, back = model.board.copper_layers[0], model.board.copper_layers[-1]
    for area in shape.keepouts:
        name = f"rule area {area['name']!r} of {shape.ref}"
        if "footprints" in area["flags"]:
            for side, layer in (("F", front), ("B", back)):
                group = scene.court.get(side)
                if layer not in area["layers"] or group is None or not len(group):
                    continue
                moved = _moved(area["poly"], xs, ys)
                cand, obstacle = group.near(moved, 0.0)
                keep = group.owner_id[obstacle] != me
                cand, obstacle = cand[keep], obstacle[keep]
                if not cand.size:
                    continue
                shared = _shared_area(moved[cand], group.geoms[obstacle])
                bad = shared > AREA_EPS
                hits.add("keepout", cand[bad], drc=finding, item=name, group=group, obstacles=obstacle[bad],
                         values=shared[bad], limits=0.0,
                         text=lambda item, other, net, value, limit:
                         f"{item} allows no footprints and would cover the courtyard of {other}")
        if "pads" in area["flags"] and area["mask"]:
            group = scene.pads
            if group is None or not len(group):
                continue
            moved = _moved(area["poly"], xs, ys)
            cand, obstacle = group.near(moved, 0.0)
            keep = (group.owner_id[obstacle] != me) & ((group.mask[obstacle] & area["mask"]) != 0)
            cand, obstacle = cand[keep], obstacle[keep]
            if not cand.size:
                continue
            shared = _shared_area(moved[cand], group.geoms[obstacle])
            bad = shared > AREA_EPS
            hits.add("keepout", cand[bad], drc=finding, item=name, group=group, obstacles=obstacle[bad],
                     values=shared[bad], limits=0.0,
                     text=lambda item, other, net, value, limit:
                     f"{item} allows no pads and would cover {other}")


def _test_planes(model: Model, shape: Shape, xs, ys, hits: _Hits) -> None:
    """A pour keep-out the part carries against the planes of the board (pcbx.place.planes, B-509; nothing while the
    switch L-725 is off): KiCad's fill takes the keep-out out of every zone it lies on, and the judge of a run calls
    a supply plane or region that lost more than its tolerance in one piece CUT (HR-SI-08) - whatever is routed."""
    for places, name, label, values, limit in planes.refused(model, shape, xs, ys):
        hits.add("keepout", places, drc="", item=name, other=label, values=values, limits=limit,
                 text=lambda item, other, net, value, limit:
                 f"{item} allows no copper pour and would take {value:.2f} mm2 of the fill of {other} in one piece "
                 f"(at most {limit:.2f} mm2: the judge of a run calls more a cut, HR-SI-08)")


def _test_silk(model: Model, scene: Scene, shape: Shape, xs, ys, margin: float, hits: _Hits) -> None:
    """The silkscreen, where the project counts a finding on it as an ERROR (nothing is tested elsewhere): the pad
    openings and the drawn silkscreen of the part against the drawings of the BOARD; its drawn silkscreen against the
    drawn silkscreen of other parts (the project's silk clearance), against their pad openings and against the board
    edge; its pad openings against the drawn silkscreen of other parts. Texts of parts are left out: a text that
    KiCad finds on something is hidden after the placement (pcbx.place.silk)."""
    me = _owner_id(scene, shape.ref)
    rules = model.silk_rules
    clearance = max(model.silk_clearance, 0.0) + margin
    # ---- the board's own silkscreen drawings (flag in keep_parts)
    for side, own in shape.silk.items():
        group = scene.keep_parts.get(side)
        if group is None or not len(group) or not group.flag.any():
            continue
        moved = _moved(own, xs, ys)
        cand, obstacle = group.near(moved, 0.0)
        keep = group.flag[obstacle]
        cand, obstacle = cand[keep], obstacle[keep]
        if cand.size:
            shared = _shared_area(moved[cand], group.geoms[obstacle])
            bad = shared > AREA_EPS
            hits.add("silk", cand[bad], drc="", item="pad openings and silkscreen", group=group,
                     obstacles=obstacle[bad], values=shared[bad], limits=0.0,
                     text=lambda item, other, net, value, limit:
                     f"a pad opening or the drawn outline of the part lies on {other} ({value:.3f} mm2): a silkscreen "
                     f"error of this project")
        # ... and the project's silk clearance between the DRAWN silkscreen of the part and a drawing of the board:
        # KiCad's silk_overlap measures it like the clearance between two parts (esc_rev1: a capacitor's outline
        # 0.062 mm from the letter 'V' of a pin label, 0.150 mm asked - the one type that refused a placement)
        drawn = shape.drawn.get(side)
        if drawn is None or drawn.is_empty or "silk_overlap" not in rules or clearance <= 0:
            continue
        moved = _moved(drawn, xs, ys)
        cand, obstacle = group.near(moved, clearance + SILK_TEXT_MARGIN_MM)      # the index holds the grown letters
        keep = group.flag[obstacle]
        cand, obstacle = cand[keep], obstacle[keep]
        if not cand.size:
            continue
        drawings = np.empty(obstacle.size, dtype=object)
        drawings[:] = [group.full[index] for index in obstacle]     # the letters as KiCad draws them, not grown
        gap = shapely.distance(moved[cand], drawings)
        bad = gap < clearance - TOL
        # KiCad's finding is claimed where the drawing is known as KiCad measures it; of a text without letters only
        # the box is known, which is larger than the text
        claimed = ["silk_overlap" if group.kind[index] != "box" else "" for index in obstacle[bad]]
        hits.add("silk", cand[bad], drc=claimed, item="drawn silkscreen", group=group,
                 obstacles=obstacle[bad], values=gap[bad], limits=clearance,
                 text=lambda item, other, net, value, limit:
                 f"the drawn silkscreen of the part is {value:.3f} mm from {other} (silk clearance {limit:.3f} mm)")
    if not rules:
        return
    front, back = model.board.copper_layers[0], model.board.copper_layers[-1]
    for side, own in shape.drawn.items():
        moved = _moved(own, xs, ys)
        # ---- outline against the outline of another part
        group = scene.silk.get(side)
        if "silk_overlap" in rules and group is not None and len(group):
            cand, obstacle = group.near(moved, clearance)
            keep = group.owner_id[obstacle] != me
            cand, obstacle = cand[keep], obstacle[keep]
            if cand.size:
                gap = shapely.distance(moved[cand], group.geoms[obstacle])
                bad = gap < clearance - TOL if clearance > 0 else gap <= 0.0
                hits.add("silk", cand[bad], drc="silk_overlap", item="drawn silkscreen", group=group,
                         obstacles=obstacle[bad], values=gap[bad], limits=clearance,
                         text=lambda item, other, net, value, limit:
                         f"the drawn silkscreen of the part is {value:.3f} mm from {other} (silk clearance {limit:.3f} mm)")
        # ---- outline on the pad opening of another part
        group = scene.pads
        if "silk_over_copper" in rules and group is not None and len(group):
            bit = model.layer_bit.get(front if side == "F" else back, 0)
            reach = SILK_MASK_MARGIN_MM + margin
            cand, obstacle = group.near(moved, reach)
            keep = (group.owner_id[obstacle] != me) & ((group.mask[obstacle] & bit) != 0)
            cand, obstacle = cand[keep], obstacle[keep]
            if cand.size:
                gap = shapely.distance(moved[cand], group.geoms[obstacle])
                bad = gap < reach - TOL
                hits.add("silk", cand[bad], drc="silk_over_copper", item="drawn silkscreen", group=group,
                         obstacles=obstacle[bad], values=gap[bad], limits=reach,
                         text=lambda item, other, net, value, limit:
                         f"the drawn silkscreen of the part lies on the opening of {other} ({value:.3f} mm from its copper)")
        # ---- outline too near the board edge
        if model.silk_area is not None:
            outside = ~shapely.contains(model.silk_area, moved)
            if outside.any():
                hits.add("silk", np.nonzero(outside)[0], drc="silk_edge_clearance", item="drawn silkscreen",
                         other="board edge", limits=model.silk_clearance,
                         text=lambda item, other, net, value, limit:
                         f"the drawn silkscreen of the part is nearer to the board edge than the silk clearance "
                         f"({limit:.3f} mm), or over it")
    # ---- its pad openings on the drawn silkscreen of another part
    if "silk_over_copper" in rules:
        for side, own in shape.openings.items():
            group = scene.silk.get(side)
            if group is None or not len(group):
                continue
            moved = _moved(own, xs, ys)
            cand, obstacle = group.near(moved, 0.0)
            keep = group.owner_id[obstacle] != me
            cand, obstacle = cand[keep], obstacle[keep]
            if not cand.size:
                continue
            shared = _shared_area(moved[cand], group.geoms[obstacle])
            bad = shared > AREA_EPS
            hits.add("silk", cand[bad], drc="silk_over_copper", item="pad openings", group=group,
                     obstacles=obstacle[bad], values=shared[bad], limits=0.0,
                     text=lambda item, other, net, value, limit:
                     f"a pad opening of the part lies on {other} ({value:.3f} mm2)")


def _test_thermal(model: Model, scene: Scene, shape: Shape, xs, ys, margin: float, hits: _Hits, stands=None) -> None:
    """The spokes of thermal reliefs, where the project counts `starved_thermal` as an error (pcbx.place.thermal):
    a place at which a pad that a pour joins by a thermal relief - one of the part, or one of a neighbour - may keep
    fewer spokes than the project's minimum although it could keep them without this place. KiCad's finding is
    claimed where the model is sure of every spoke of the pad; where one is unsure KiCad may be content.
    B-500R: THE PLACE WHERE THE PART STANDS (`stands`: its x and y; `_run` names it where the question is asked
    without room, in the part's own rotation and on its own side) is counted EXACTLY, as KiCad's fill cuts the pour
    round the pad; every other place - alone or in a field - is judged by the count of distances, as before."""
    thermal = model.thermal
    if thermal is None or not len(xs):
        return
    me = _owner_id(scene, shape.ref)
    here = None
    if stands is not None:
        here = (np.abs(np.asarray(xs, dtype=float) - stands[0]) <= SAME_PLACE_MM) \
            & (np.abs(np.asarray(ys, dtype=float) - stands[1]) <= SAME_PLACE_MM)
    if here is None or not here.any():
        found = thermal.refused(shape, xs, ys, scene, me)             # the question as it was: no place is the part's own
    else:
        # the part's own place: where the count of distances would refuse it for an UNSURE spoke, or for a pad a track
        # of its own net ends on, the pour round that pad is cut as KiCad cuts it (pcbx.place.thermal `exact_count`,
        # KiCad's manual spokes with it) and the place is refused only if that count starves the pad. A placement as
        # it stands is judged as KiCad judges it; a search pays no polygon cut for a candidate.
        found = []
        for chosen, asked in ((np.nonzero(~here)[0], {}), (np.nonzero(here)[0], {"exact": True})):
            if not chosen.size:
                continue
            for places, pad, pour, sure, certain in thermal.refused(shape, np.asarray(xs)[chosen], np.asarray(ys)[chosen],
                                                                    scene, me, **asked):
                found.append((chosen[places], pad, pour, sure, certain))
    for places, pad, pour, sure, certain in found:
        for claimed in (True, False):
            chosen = certain == claimed
            if not chosen.any():
                continue
            hits.add("thermal", places[chosen], drc=TYPE_THERMAL if claimed else "", item=f"pad {pad}", other=pour,
                     values=sure[chosen], limits=float(thermal.minimum),
                     text=lambda item, other, net, value, limit, claimed=claimed:
                     f"{item} would keep {value:.0f} spoke(s) of its thermal relief to {other} for certain "
                     f"(the project asks for {limit:.0f})" + ("" if claimed else "; KiCad may count more: a spoke is unsure"))


# ============================================================================================= the questions
def _run(model: Model, ref: str, xs, ys, rot, side, margin: float, detail: bool):
    part = model.part(ref)
    shape = model.shape(ref, rot, side)
    scene = model.scene()
    xs = np.asarray(xs, dtype=float).reshape(-1)
    ys = np.asarray(ys, dtype=float).reshape(-1)
    if xs.shape != ys.shape:
        raise PlaceError("xs and ys must have the same length")
    hits = _Hits(xs.size, detail, scene)
    # B-500R: the place where the part STANDS - named where the question is asked without room, in the rotation and on
    # the side the part has: the thermal kind counts that one place exactly, alone or in a field (`_test_thermal`)
    stands = None
    if margin <= 0.0 and shape.side == part.fp.side and abs(norm_angle(shape.rot) - norm_angle(part.fp.rot)) <= 1e-9:
        stands = (float(part.fp.x), float(part.fp.y))
    closed = model.closed_poses.get(ref)
    if closed and (shape.side, int(round(norm_angle(shape.rot)))) in closed:
        # KiCad's library comparison names this footprint in this pose and not as the board came (pcbx.place.poses):
        # where the project counts that as an error, no place is legal so
        hits.add("library", np.arange(xs.size), drc="lib_footprint_mismatch", item="footprint", other="its library copy",
                 text=lambda item, other, net, value, limit:
                 f"KiCad's library comparison does not accept {part.fp.lib_id} at {shape.rot:g} deg on the "
                 f"{SIDE_NAME.get(shape.side, shape.side)}: a finding more than the input has (N-027)")
        if not detail:
            return part, shape, xs, ys, hits
    tests = (lambda x, y: _test_outside(model, shape, x, y, margin, hits),
             lambda x, y: _test_area(model, shape, x, y, hits),              # v2: nothing unless model.keep_in is set
             lambda x, y: _test_courtyards(model, scene, shape, x, y, margin, hits),
             lambda x, y: _test_keepouts(model, scene, shape, x, y, margin, hits),
             lambda x, y: _test_silk(model, scene, shape, x, y, margin, hits),
             lambda x, y: _test_copper(model, scene, shape, x, y, margin, hits),
             lambda x, y: _test_holes(model, scene, shape, x, y, margin, hits),
             lambda x, y: _test_crystal(model, shape, x, y, hits),            # v2: nothing unless V2-CRYSTAL-KEEPOUT is on
             lambda x, y: _test_planes(model, shape, x, y, hits),                     # only the places still legal
             lambda x, y: _test_thermal(model, scene, shape, x, y, margin, hits, stands))    # the last: the dearest per place
    for test in tests:
        if detail:
            test(xs, ys)                         # one place: every reason is wanted
            continue
        left = np.nonzero(hits.ok)[0]            # many places: a place that failed a test is not tested further
        if not left.size:
            break
        hits.remap = left
        test(xs[left], ys[left])
    hits.remap = None
    return part, shape, xs, ys, hits


def check(model: Model, ref: str, x: Optional[float] = None, y: Optional[float] = None,
          rot: Optional[float] = None, side: Optional[str] = None, margin: float = 0.0) -> Verdict:
    """One place of one part, with every reason. None keeps what the part has now (so `check(model, ref)` judges
    the part where it is). The model is not changed.
    The spokes of thermal reliefs are counted EXACTLY, as KiCad's fill cuts them, for the place where the part STANDS
    asked without room (B-500R); every other place, here and in `check_many`, is judged by the count of distances."""
    fp = model.part(ref).fp
    x = fp.x if x is None else float(x)
    y = fp.y if y is None else float(y)
    _part, shape, _xs, _ys, hits = _run(model, ref, [x], [y], rot, side, margin, detail=True)
    return Verdict(ref, (x, y, shape.rot, shape.side), hits.reasons)


def check_many(model: Model, ref: str, xs, ys, rot: Optional[float] = None, side: Optional[str] = None,
               margin: float = 0.0) -> Verdicts:
    """Many places of one part at one rotation and side (None keeps what the part has). -> Verdicts
    A place gets the answer `check` gives it alone - the place where the part stands, where it is among them and
    asked without room, with the exact count of its thermal spokes (B-500R), every other by the count of distances."""
    _part, shape, xs, ys, hits = _run(model, ref, xs, ys, rot, side, margin, detail=False)
    return Verdicts(ref, xs, ys, shape.rot, shape.side, hits.ok, hits.why)


def check_all(model: Model, refs: Optional[Sequence[str]] = None, margin: float = 0.0) -> Dict[str, Verdict]:
    """Every part (or the named ones) where it is now -> {ref: Verdict}: the model's view of a whole placement."""
    return {ref: check(model, ref, margin=margin) for ref in (refs if refs is not None else list(model.parts))}
