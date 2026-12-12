"""
bench/features/measures.py - the measures of the feature tests F1 to F6 (the CHECKER's; task K-004).

Every function here takes what KiCad itself said (bench/features/facts.py: `board_facts`, `drc_report`) and the
scene's own words about what was asked (an area's polygon and parts, a rail and its current, a part, a group of nets
with its tolerance) - never a builder's result document. Each returns a list of MEASURES:

    {"name", "value", "allowed", "state": "pass" | "fail" | "could_not_run", "why", "details"}

`could_not_run` is a state of its own and never a pass (knowledge/research/measures.md, method 7): a length cannot
be measured on a net that is not routed, a region not before its vias exist, and nothing is said where this file's
own view of the board's connectivity is not KiCad's.

CONNECTIVITY IS KICAD'S. The pieces of copper that hang together (`Pieces`) are built from KiCad's own lists - which
tracks and vias KiCad joins to a pad, to a track, to a via - and from KiCad's zone fills (a pad, via or track end
that touches a filled island of its own net hangs on it). Before any measure reads them they are checked against
KiCad's own count of open connections: sum over the nets of (pieces - 1) must be that count. If it is not, every
measure that needs the pieces says `could_not_run`.
"""
from __future__ import annotations

import math
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, Point, Polygon, box as shapely_box
from shapely.ops import unary_union

TOUCH_MM = 0.002           # two coppers of one net this near are KiCad's "touching" (its fills end 1 um short of a pad)
ON_EDGE_MM = 0.01          # a boundary pin lies ON the area's edge: KiCad's nanometres through six decimals
SAME_PLACE_MM = 0.0005     # a part that did not move: KiCad saves nanometres
SAME_ANGLE_DEG = 0.0005


def measure(name: str, value, allowed, state: str, why: str = "", details=None) -> dict:
    return {"name": name, "value": value, "allowed": allowed, "state": state, "why": why, "details": details}


def could_not_run(name: str, allowed, why: str) -> dict:
    return measure(name, None, allowed, "could_not_run", why)


def polygon_of(entry: dict) -> Polygon:
    """A shapely polygon from {"outline": [[x, y], ...], "holes": [...]} or from a bare list of points."""
    if isinstance(entry, dict):
        shape = Polygon(entry["outline"], [hole for hole in entry.get("holes") or [] if len(hole) >= 3])
    else:
        shape = Polygon(entry)
    return shape if shape.is_valid else shape.buffer(0)


def distance(a: Sequence[float], b: Sequence[float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


# --------------------------------------------------------------------------------------------- copper as shapes
def pad_shape(pad: dict, layer: Optional[str] = None):
    """The pad's copper: KiCad's own polygon of it on `layer` (any layer it has where none is named) - its bounding
    box only where the facts carry no polygon."""
    shapes = pad.get("shape") or {}
    points = shapes.get(layer) if layer in shapes else (next(iter(shapes.values())) if shapes and layer is None else None)
    if points and len(points) >= 3:
        shape = Polygon(points)
        return shape if shape.is_valid else shape.buffer(0)
    left, top, right, bottom = pad["bbox"]
    return shapely_box(left, top, right, bottom)


def via_shape(via: dict):
    return Point(via["at"]).buffer(via["diameter"] / 2.0, 16)


def track_shape(track: dict):
    points = [track["start"], track["end"]] if not track.get("mid") else [track["start"], track["mid"], track["end"]]
    return LineString(points).buffer(track["width"] / 2.0, 8)


def spans(via: dict, layer: str, copper_layers: List[str]) -> bool:
    try:
        top, bottom, here = (copper_layers.index(via["layers"][0]), copper_layers.index(via["layers"][1]),
                             copper_layers.index(layer))
    except ValueError:
        return False
    return min(top, bottom) <= here <= max(top, bottom)


# --------------------------------------------------------------------------------------------- what hangs together
class Pieces:
    """The pieces of copper of every net, as KiCad's connectivity joins them.

    Two items with the same `piece(item)` are one piece of copper. An item is `pad:<uuid>`, `track:<uuid>`,
    `via:<uuid>` or `fill:<zone uuid>:<layer>:<index>` (one island of a zone's fill). A pad is named by its uuid: a
    connector may have four pads with the number 2 (seen on hackrf_one, 2026-12-07 - by "P16.2" they were one)."""

    def __init__(self, facts: dict):
        self.facts = facts
        self.parent: Dict[str, str] = {}
        self.net_of: Dict[str, str] = {}
        self.copper_layers = facts["board"]["copper_layers"]
        self.pads = {pad["uuid"]: pad for pad in facts["pads"]}      # by uuid: "U1.5" is a name, not a key
        self.tracks = {track["uuid"]: track for track in facts["tracks"]}
        self.vias = {via["uuid"]: via for via in facts["vias"]}
        self.islands: Dict[str, Tuple[str, str, Polygon]] = {}       # item -> (net, layer, shape)
        self._build()

    def _find(self, item: str) -> str:
        root = item
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[item] != root:
            self.parent[item], item = root, self.parent[item]
        return root

    def _join(self, a: str, b: str) -> None:
        if a in self.parent and b in self.parent:
            self.parent[self._find(a)] = self._find(b)

    def _add(self, item: str, net: str) -> None:
        self.parent[item] = item
        self.net_of[item] = net

    def _build(self) -> None:
        facts = self.facts
        for pad in facts["pads"]:
            if pad["net"]:
                self._add("pad:" + pad["uuid"], pad["net"])
        for track in facts["tracks"]:
            self._add("track:" + track["uuid"], track["net"])
        for via in facts["vias"]:
            self._add("via:" + via["uuid"], via["net"])
        name_of = {uuid: "track:" + uuid for uuid in self.tracks}
        name_of.update({uuid: "via:" + uuid for uuid in self.vias})
        for pad in facts["pads"]:                                    # KiCad: these tracks and vias end on this pad
            for uuid in pad.get("tracks") or []:
                if uuid in name_of:
                    self._join("pad:" + pad["uuid"], name_of[uuid])
            for other in pad.get("pads") or []:                      # ... and these pads lie on it
                self._join("pad:" + pad["uuid"], "pad:" + other)
        for item in list(facts["tracks"]) + list(facts["vias"]):     # KiCad: these hang on this track or via
            mine = name_of[item["uuid"]]
            for uuid in item.get("joined") or []:
                if uuid in name_of:
                    self._join(mine, name_of[uuid])
            for pad_uuid in item.get("pads") or []:
                self._join(mine, "pad:" + pad_uuid)
        # KiCad's fills: an island of a zone joins whatever copper of its own net touches it on its layer
        by_net_layer: Dict[Tuple[str, str], List[Tuple[str, Polygon]]] = {}
        for zone in facts["zones"]:
            if zone["rule_area"] or not zone["net"]:
                continue
            for layer, islands in (zone.get("filled") or {}).items():
                for index, island in enumerate(islands):
                    if len(island["outline"]) < 3:
                        continue
                    item = f"fill:{zone['uuid']}:{layer}:{index}"
                    shape = polygon_of(island)
                    self._add(item, zone["net"])
                    self.islands[item] = (zone["net"], layer, shape)
                    by_net_layer.setdefault((zone["net"], layer), []).append((item, shape))
        for (net, layer), islands in by_net_layer.items():
            touching = [(item, shape.buffer(TOUCH_MM)) for item, shape in islands]
            for index, (item, grown) in enumerate(touching):         # two fills of one net that touch are one piece
                for other, shape in islands[index + 1:]:             # (asking for a shared area instead broke three
                    if grown.intersects(shape):                      # boards that agree with KiCad this way: trial 3)
                        self._join(item, other)
            for pad in facts["pads"]:
                if pad["net"] == net and layer in pad["layers"]:
                    shape = pad_shape(pad, layer)
                    for item, grown in touching:
                        if grown.intersects(shape):
                            self._join("pad:" + pad["uuid"], item)
            for via in facts["vias"]:
                if via["net"] == net and spans(via, layer, self.copper_layers):
                    shape = via_shape(via)
                    for item, grown in touching:
                        if grown.intersects(shape):
                            self._join("via:" + via["uuid"], item)
            for track in facts["tracks"]:
                if track["net"] == net and track["layer"] == layer:
                    shape = track_shape(track)
                    for item, grown in touching:
                        if grown.intersects(shape):
                            self._join("track:" + track["uuid"], item)

    def piece(self, item: str) -> Optional[str]:
        return self._find(item) if item in self.parent else None

    def same(self, a: str, b: str) -> bool:
        return a in self.parent and b in self.parent and self._find(a) == self._find(b)

    def items_of(self, piece: str) -> List[str]:
        return sorted(item for item in self.parent if self._find(item) == piece)

    def open_by_net(self) -> Dict[str, int]:
        """{net: connections KiCad's ratsnest still shows} = the net's pieces, less one - counted as KiCad counts
        them: a piece with a pad, a track or a via is a node of the net's ratsnest (a loose track too); fills on
        which nothing hangs are not ("intentionally kept zone islands" - measured on esc_rev1's inner layers,
        2026-12-07: four such pieces, none counted)."""
        items_of: Dict[str, List[str]] = {}
        for item in self.parent:
            if self.net_of[item]:
                items_of.setdefault(self._find(item), []).append(item)
        pieces: Dict[str, int] = {}
        for piece, items in items_of.items():
            if all(item.startswith("fill:") for item in items):
                continue
            net = self.net_of[items[0]]
            pieces[net] = pieces.get(net, 0) + 1
        return {net: count - 1 for net, count in pieces.items() if count > 1}

    def agrees_with_kicad(self) -> Tuple[bool, str]:
        kicad_count = self.facts["board"].get("unconnected")
        mine = sum(self.open_by_net().values())
        if kicad_count is None:
            return False, "KiCad's count of open connections is not in the facts"
        if any(text.startswith("connected") for text in self.facts.get("problems") or []):
            return False, "KiCad's connectivity could not be asked: " + "; ".join(self.facts["problems"])[:200]
        if mine != kicad_count:
            return False, f"this file's pieces leave {mine} connections open, KiCad counts {kicad_count}"
        return True, f"{mine} open connections, as KiCad counts them"


def with_pieces(facts: dict, names: Iterable[str], allowed=None) -> Tuple[Optional[Pieces], List[dict]]:
    """The pieces - or, where they are not KiCad's, a `could_not_run` for every measure named."""
    pieces = Pieces(facts)
    agrees, why = pieces.agrees_with_kicad()
    if agrees:
        return pieces, []
    return None, [could_not_run(name, allowed, "no view of the connectivity that equals KiCad's: " + why) for name in names]


# --------------------------------------------------------------------------------------------- DRC, before and after
SCORED_ALWAYS = ("clearance", "shorting_items", "tracks_crossing", "hole_clearance", "hole_to_hole", "copper_edge_clearance",
                 "courtyards_overlap", "items_not_allowed", "track_dangling", "via_dangling", "annular_width",
                 "drill_out_of_range", "track_width", "via_diameter", "solder_mask_bridge", "starved_thermal",
                 "zones_intersect", "pth_inside_courtyard", "npth_inside_courtyard", "invalid_outline",
                 "length_out_of_range", "skew_out_of_range", "diff_pair_gap_out_of_range",
                 "diff_pair_uncoupled_length_too_long", "via_count_out_of_range", "connection_width")

# K-027: DRC types whose COUNT KiCad does not repeat on one saved board once the board has such errors (buspirate5:
# `invalid_outline` 8, 8, 9, 8, 8, 9 in six checks of one file - its outline is malformed). A copy of
# pcbx.checker.drc.NOT_REPEATED_TYPES - the feature measures import nothing of the engine; pcbx/checker/tests/test_drc.py
# asserts that the two are equal. `new_errors` does not compare such a type where the INPUT has such errors already;
# from none to some it counts like every other type (a sound outline counts 0 in every check).
NOT_REPEATED_TYPES = ("invalid_outline",)


def errors_by_type(report: dict, severity: str = "error") -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for entry in report.get("violations", []):
        if entry.get("severity") == severity:
            counts[entry.get("type", "?")] = counts.get(entry.get("type", "?"), 0) + 1
    return counts


EXIT_ON_EDGE_MM = 0.02     # a track end "on the area's edge": KiCad saves nanometres, an area file six decimals
SAME_POINT_MM = 0.01


def exits_dangling(report: dict, facts: dict, area: dict, parts: Sequence[str]) -> List[dict]:
    """D-039 (1): the dangling track ends of a DRC report that are EXITS OF THIS AREA. An exit is a track end that
    stands on the area's edge and waits there for the board-level job: open by design. KiCad calls it
    `track_dangling`, most projects call that a warning, some (esc_rev1, foc_g431) an error - there every proven
    area would add one DRC error per exit. Such an end is set apart (`new_errors(..., exits=...)`) when
      * its FREE end lies on the edge of the area (within EXIT_ON_EDGE_MM), and
      * its track hangs - by KiCad's own connectivity - on a pad of the area's parts, on a net that has a pad of
        another part too (a net that leaves the area).
    Read from KiCad's facts and the scene's own area alone, never from the proof's list of pins. Every other
    dangling end is an error like any other, and a board after `area join` has no exits left: no exception there."""
    edge = area_shape(area).exterior
    pieces = Pieces(facts)
    if not pieces.agrees_with_kicad()[0]:                            # no view of the connectivity that is KiCad's: nothing is set apart
        return []
    inside = set(parts)
    own: Dict[str, List[str]] = {}
    leaves = set()
    for pad in facts["pads"]:
        if not pad["net"]:
            continue
        if pad["ref"] in inside:
            own.setdefault(pad["net"], []).append("pad:" + pad["uuid"])
        else:
            leaves.add(pad["net"])
    tracks = {track["uuid"]: track for track in facts["tracks"]}

    def free(track: dict, end: Sequence[float]) -> bool:
        """Nothing else of the net stands on this end: no other track end, no via, no pad."""
        here = Point(end)
        for other in facts["tracks"]:
            if other["uuid"] != track["uuid"] and other["net"] == track["net"] and other["layer"] == track["layer"] \
                    and min(distance(other["start"], end), distance(other["end"], end)) <= SAME_POINT_MM:
                return False
        if any(via["net"] == track["net"] and distance(via["at"], end) <= via["diameter"] / 2.0 for via in facts["vias"]):
            return False
        return not any(pad["net"] == track["net"] and track["layer"] in pad["layers"]
                       and pad_shape(pad, track["layer"]).buffer(TOUCH_MM).covers(here) for pad in facts["pads"])

    found: List[dict] = []
    for entry in report.get("violations", []):
        if entry.get("type") != "track_dangling" or entry.get("severity") != "error" or entry.get("excluded"):
            continue
        track = next((tracks[item.get("uuid")] for item in entry.get("items", []) if item.get("uuid") in tracks), None)
        if track is None or track["net"] not in own or track["net"] not in leaves:
            continue
        if not any(pieces.same("track:" + track["uuid"], pad) for pad in own[track["net"]]):
            continue
        ends = [end for end in (track["start"], track["end"]) if free(track, end)]
        on_edge = [end for end in ends if edge.distance(Point(end)) <= EXIT_ON_EDGE_MM]
        if on_edge:
            found.append({"net": track["net"], "at": list(on_edge[0]), "layer": track["layer"], "track": track["uuid"]})
    return found


def new_errors(before: Optional[dict], after: dict, name: str = "drc_new_errors", ignore: Sequence[str] = (),
               exits: Optional[Sequence[dict]] = None) -> dict:
    """KiCad's DRC errors the result has and the input had not, by type (a type that grew counts by how much).
    Every type of severity error counts: a feature may not buy its result with any new error.
    `exits` (D-039, an area's proof alone): the dangling track ends that `exits_dangling` found to be exits of the
    scene's area - they are set apart, shown as `exits_dangling`, and are no new error.
    K-027: a type whose count KiCad does not repeat on one saved board (NOT_REPEATED_TYPES: `invalid_outline` on a
    malformed outline) is NOT COMPARED where the input has such errors already - more or fewer cannot be told from
    KiCad's own wander; shown as `not_compared` {type: [before, after]}, no new error. Where the input has none of
    it, or was not judged, it counts like every other type."""
    if after is None:
        return could_not_run(name, 0, "KiCad's DRC gave no report for the result")
    was = errors_by_type(before) if before else {}
    now = errors_by_type(after)
    apart = len(exits or [])
    counted = dict(now)
    if apart:
        counted["track_dangling"] = max(0, counted.get("track_dangling", 0) - apart)
    not_compared = {kind: [was[kind], counted.get(kind, 0)] for kind in NOT_REPEATED_TYPES
                    if kind not in ignore and was.get(kind, 0) > 0 and counted.get(kind, 0) != was[kind]}
    grown = {kind: counted[kind] - was.get(kind, 0) for kind in sorted(counted)
             if counted[kind] > was.get(kind, 0) and kind not in ignore and kind not in not_compared}
    total = sum(grown.values())
    said = "" if not apart else f"{apart} dangling track ends are exits of the area, open by design (D-039): set apart"
    if not_compared:
        said += ("" if not said else "; ") + (
            "not compared, the input has such errors already and KiCad does not repeat its count of them on one "
            "saved board (K-027): " + ", ".join(f"{kind} {b} -> {a}" for kind, (b, a) in not_compared.items()))
    details = {"before": was, "after": now, "new": grown, "input_judged": before is not None,
               "exits_dangling": apart, "exits": list(exits or []), "not_compared": not_compared}
    # K-018: a kind of error whose list stands at KiCad's own limit is CUT OFF - 499 before and 499 after says nothing
    # about a new one. Where no new error is seen and such a kind is among the errors, the measure cannot say `pass`.
    capped = sorted(kind for kind in set((before or {}).get("capped") or []) | set(after.get("capped") or [])
                    if kind not in ignore and (kind in was or kind in now))
    details["capped"] = capped
    if capped and total == 0:
        return measure(name, None, 0, "could_not_run",
                       "KiCad's report stands at its limit for " + ", ".join(f"{kind} ({max(was.get(kind, 0), now.get(kind, 0))})" for kind in capped)
                       + ": the list is cut off, a new error of that kind could not be seen", details)
    return measure(name, total, 0, "pass" if total == 0 else "fail",
                   said if total == 0 else "new errors by type: " + ", ".join(f"{kind} {n}" for kind, n in grown.items())
                   + ("" if not said else "; " + said)
                   + ("" if not capped else "; at KiCad's limit (cut off): " + ", ".join(capped)),
                   details)


# --------------------------------------------------------------------------------------------- parts: where they stand
def moved_parts(before: dict, after: dict) -> Tuple[List[dict], List[str]]:
    """Parts whose place, angle or side is not the input's ([{ref, mm, from, to, rot, side}]), and what cannot be
    said (a footprint that came or went, a reference that is not unique)."""
    def table(facts):
        found: Dict[str, list] = {}
        for footprint in facts["footprints"]:
            found.setdefault(footprint["uuid"], []).append(footprint)
        return found
    old, new = table(before), table(after)
    moved, unsaid = [], []
    for uuid in sorted(set(old) | set(new)):
        if uuid not in old or uuid not in new or len(old[uuid]) != 1 or len(new[uuid]) != 1:
            ref = (old.get(uuid) or new.get(uuid))[0]["ref"]
            unsaid.append(f"{ref}: {'is new' if uuid not in old else 'is gone' if uuid not in new else 'its id is not unique'}")
            continue
        a, b = old[uuid][0], new[uuid][0]
        step = distance(a["at"], b["at"])
        turn = abs((b["rot"] - a["rot"] + 180.0) % 360.0 - 180.0)
        if step > SAME_PLACE_MM or turn > SAME_ANGLE_DEG or a["side"] != b["side"]:
            moved.append({"ref": b["ref"], "mm": round(step, 6), "from": a["at"], "to": b["at"],
                          "rot": [a["rot"], b["rot"]], "turn": round(turn, 4), "side": [a["side"], b["side"]],
                          "locked": a["locked"], "edge_cuts": a["edge_cuts"], "pads": a.get("pads"),
                          "half_turn": half_turn(before, after, a, b, step, turn)})
    return moved, unsaid


def half_turn(before: dict, after: dict, a: dict, b: dict, step: float, turn: float) -> bool:
    """The owner's recipe `rotate_passive_180` (knowledge/recovery.yaml: "turn the two-pad part 180 degrees about
    its own centre"): a part with exactly two pads, turned by 180 degrees, on its side, whose two pads stand where
    its two pads stood - each on the other's place."""
    if a["side"] != b["side"] or abs(turn - 180.0) > SAME_ANGLE_DEG or step > SAME_PLACE_MM:
        return False
    was = [pad for pad in before["pads"] if pad["ref"] == a["ref"]]
    now = {pad["number"]: pad for pad in after["pads"] if pad["ref"] == b["ref"]}
    if len(was) != 2 or len(now) != 2 or {pad["number"] for pad in was} != set(now):
        return False
    first, second = was
    return (distance(first["at"], now[second["number"]]["at"]) <= 2 * SAME_PLACE_MM
            and distance(second["at"], now[first["number"]]["at"]) <= 2 * SAME_PLACE_MM)


def parts_kept(before: dict, after: dict, may_move: Iterable[str], name: str = "other_parts_unmoved") -> dict:
    """No part moved but those the feature was asked to place or to nudge; a locked part and a part that carries
    the board's outline (a drawing on Edge.Cuts in its footprint) never."""
    allowed_refs = set(may_move)
    moved, unsaid = moved_parts(before, after)
    if unsaid:
        return could_not_run(name, 0, "the parts of input and result are not the same: " + "; ".join(unsaid[:6]))
    wrong = [entry for entry in moved if entry["ref"] not in allowed_refs or entry["locked"] or entry["edge_cuts"]]
    return measure(name, len(wrong), 0, "pass" if not wrong else "fail",
                   "" if not wrong else "moved: " + ", ".join(
                       f"{entry['ref']} {entry['mm']} mm" + (" (locked)" if entry["locked"] else "")
                       + (" (carries the outline)" if entry["edge_cuts"] else "") for entry in wrong[:10]),
                   {"moved": moved})


# --------------------------------------------------------------------------------------------- F1: an area
def area_shape(area: dict) -> Polygon:
    return polygon_of({"outline": area["polygon"], "holes": area.get("holes") or []})


def f1_parts_inside(facts: dict, area: dict, parts: Sequence[str]) -> dict:
    """Every selected part stands in the area: its courtyard as drawn (the pads' boxes where it has none) lies
    inside the polygon and on a side the area names. F1-2."""
    name, shape = "parts_inside_area", area_shape(area)
    sides = set(area.get("sides") or ["F", "B"])
    by_ref: Dict[str, list] = {}
    for footprint in facts["footprints"]:
        by_ref.setdefault(footprint["ref"], []).append(footprint)
    pads_of: Dict[str, list] = {}
    for pad in facts["pads"]:
        pads_of.setdefault(pad["ref"], []).append(pad)
    outside, unsaid = [], []
    for ref in parts:
        found = by_ref.get(ref) or []
        if len(found) != 1:
            unsaid.append(f"{ref}: {len(found)} footprints with this reference")
            continue
        footprint = found[0]
        bodies = [polygon_of(entry) for entry in footprint["courtyard"] if len(entry["outline"]) >= 3]
        bodies = bodies or [pad_shape(pad) for pad in pads_of.get(ref, [])]
        if not bodies:
            unsaid.append(f"{ref}: neither a courtyard nor a pad")
            continue
        body = unary_union(bodies)
        over = body.difference(shape.buffer(ON_EDGE_MM)).area
        if over > 1e-9 or footprint["side"] not in sides:
            outside.append({"ref": ref, "outside_mm2": round(over, 6), "side": footprint["side"], "at": footprint["at"]})
    if unsaid:
        return could_not_run(name, "all", "; ".join(unsaid[:6]))
    return measure(name, f"{len(parts) - len(outside)}/{len(parts)}", "all", "pass" if not outside else "fail",
                   "" if not outside else "not inside: " + ", ".join(entry["ref"] for entry in outside[:12]), {"outside": outside})


def f1_proof(facts: dict, area: dict, parts: Sequence[str], pins: Optional[Sequence[dict]] = None,
             region_nets: Optional[Dict[str, str]] = None) -> List[dict]:
    """The CHECKER's own proof of an area (F1-3, F1-4), on the board as KiCad reads it:

    internal_connections_closed  every connection between pads of the area's parts is closed: per net, the pads
                                 of the area's parts hang on ONE piece of copper (KiCad's connectivity).
    exits_reached                every net that leaves the area (it has a pad on a part outside) arrives at the
                                 area's edge: with `pins`, a track of the net ends ON each pin's point, on the pin's
                                 layer, the point lies on the edge and hangs on the area's pads of that net; without
                                 `pins`, copper of the net that hangs on the area's pads touches the edge.
    copper_inside_area           the tracks and vias of nets that live wholly in the area lie inside it, on its layers.
    region_nets_have_their_vias  only with `region_nets` ({net: layer} - the SCENE's word for nets that live on a
                                 plane or supply region the board does not have yet; the router lays no track for
                                 them, INTERFACES B.6): every pad of such a net on the area's parts hangs on a via
                                 that crosses that layer, is a through-hole pad on it, or touches a fill of its net
                                 ON THAT LAYER (K-015: a pour of the net on another layer is no way to the plane -
                                 on a board with ground planes inside, an outer pour island without a via joins
                                 the pad to nothing; found measuring A-103, D-035).
                                 These nets are then not asked of the first two measures.
    """
    region_nets = dict(region_nets or {})
    names = ("internal_connections_closed", "exits_reached", "copper_inside_area")
    pieces, cannot = with_pieces(facts, names, "100 %")
    if pieces is None:
        return cannot
    shape, edge = area_shape(area), area_shape(area).exterior
    layers = set(area.get("layers") or facts["board"]["copper_layers"])
    inside = set(parts)
    pads_in: Dict[str, List[dict]] = {}
    pads_out: Dict[str, int] = {}
    for pad in facts["pads"]:
        if not pad["net"]:
            continue
        if pad["ref"] in inside:
            pads_in.setdefault(pad["net"], []).append(pad)
        else:
            pads_out[pad["net"]] = pads_out.get(pad["net"], 0) + 1
    # 1. the connections between the area's own pads
    wanted = closed = 0
    open_nets = []
    for net in sorted(pads_in):
        pads = pads_in[net]
        if len(pads) < 2 or net in region_nets:
            continue
        found = {pieces.piece("pad:" + pad["uuid"]) for pad in pads}
        wanted += len(pads) - 1
        closed += len(pads) - len(found)
        if len(found) > 1:
            open_nets.append({"net": net, "pads": len(pads), "pieces": len(found)})
    out = [measure(names[0], f"{closed}/{wanted}", "all", "pass" if closed == wanted else "fail",
                   "" if closed == wanted else "open inside the area: " + ", ".join(
                       f"{entry['net']} ({entry['pieces']} pieces)" for entry in open_nets[:10]), {"open": open_nets})]
    # 2. the nets that leave
    leaving = [net for net in sorted(pads_in) if pads_out.get(net) and net not in region_nets]
    reached, missed = 0, []
    pins_of: Dict[str, List[dict]] = {}
    for pin in pins or []:
        pins_of.setdefault(pin["net"], []).append(pin)
    on_plane = []
    for net in leaving:
        home = {pieces.piece("pad:" + pad["uuid"]) for pad in pads_in[net]}
        if pins is not None:
            mine = pins_of.get(net) or []
            if not mine:
                # a net that lives on a plane or a supply region has no pin: it leaves by its vias (INTERFACES A.1)
                if any(item.startswith("fill:") for piece in home for item in pieces.items_of(piece)):
                    reached += 1
                    on_plane.append(net)
                else:
                    missed.append({"net": net, "why": "no pin on the edge and no plane or region of the net under its pads"})
                continue
            bad = []
            for pin in mine:
                at = pin["at"]
                if edge.distance(Point(at)) > ON_EDGE_MM:
                    bad.append(f"the pin at {at} is not on the area's edge")
                    continue
                ends = [track for track in facts["tracks"] if track["net"] == net and track["layer"] == pin.get("layer", track["layer"])
                        and min(distance(track["start"], at), distance(track["end"], at)) <= ON_EDGE_MM]
                ends += [via for via in facts["vias"] if via["net"] == net and distance(via["at"], at) <= ON_EDGE_MM] \
                    if pin.get("kind") == "via" else []
                if not ends:
                    bad.append(f"no track of the net ends on the pin at {at} on {pin.get('layer')}")
                    continue
                item = ("via:" if "diameter" in ends[0] else "track:") + ends[0]["uuid"]
                if pieces.piece(item) not in home:
                    bad.append(f"the copper at the pin {at} does not hang on the area's pads")
            if bad:
                missed.append({"net": net, "why": "; ".join(bad)})
            else:
                reached += 1
            continue
        touches = False
        for piece in home:
            for item in pieces.items_of(piece):
                if item.startswith("track:"):
                    track = pieces.tracks[item[6:]]
                    if min(edge.distance(Point(track["start"])), edge.distance(Point(track["end"]))) <= ON_EDGE_MM \
                            or not shape.contains(LineString([track["start"], track["end"]])):
                        touches = True
                elif item.startswith("via:") and edge.distance(Point(pieces.vias[item[4:]]["at"])) <= ON_EDGE_MM:
                    touches = True
                elif item.startswith("fill:"):
                    touches = True
            if touches:
                break
        if touches:
            reached += 1
        else:
            missed.append({"net": net, "why": "copper that hangs on the area's pads does not reach the edge"})
    out.append(measure(names[1], f"{reached}/{len(leaving)}", "all", "pass" if reached == len(leaving) else "fail",
                       "" if not missed else "not at the edge: " + ", ".join(entry["net"] for entry in missed[:10]),
                       {"missed": missed, "by_plane_or_region": on_plane, "pins_given": pins is not None}))
    # 3. copper of the nets that live in the area stays in it
    local = {net for net in pads_in if not pads_out.get(net)}
    grown = shape.buffer(ON_EDGE_MM)
    stray = []
    for track in facts["tracks"]:
        if track["net"] in local and (track["layer"] not in layers or not grown.contains(track_shape(track))):
            stray.append({"net": track["net"], "what": "track", "layer": track["layer"], "at": track["start"]})
    for via in facts["vias"]:
        if via["net"] in local and not grown.contains(via_shape(via)):
            stray.append({"net": via["net"], "what": "via", "at": via["at"]})
    out.append(measure(names[2], len(stray), 0, "pass" if not stray else "fail",
                       "" if not stray else "outside the area or its layers: " + ", ".join(
                           f"{entry['what']} of {entry['net']}" for entry in stray[:8]), {"stray": stray, "local_nets": len(local)}))
    if region_nets:
        walk, copper_layers = StubWalk(facts), facts["board"]["copper_layers"]
        served, bare = 0, []
        for net, layer in sorted(region_nets.items()):
            fill = islands_of(facts, net, layer)
            grown = unary_union(fill).buffer(TOUCH_MM) if fill else None
            for pad in pads_in.get(net, []):
                _tracks, vias = walk.from_pad(pad["uuid"])
                by_via = any(spans(pieces.vias[uuid], layer, copper_layers) for uuid in vias)
                by_hole = pad["kind"] == "thru" and layer in pad["layers"]
                by_fill = grown is not None and layer in pad["layers"] and grown.intersects(pad_shape(pad, layer))
                if by_via or by_hole or by_fill:
                    served += 1
                else:
                    bare.append(pad["id"])
        asked = served + len(bare)
        if asked == 0:
            out.append(could_not_run("region_nets_have_their_vias", "all",
                                     "no pad of the area's parts is on a net the scene names for a region"))
        else:
            out.append(measure("region_nets_have_their_vias", f"{served}/{asked}", "all", "pass" if not bare else "fail",
                               "" if not bare else "no via to the region's layer: " + ", ".join(bare[:12]),
                               {"bare": bare, "region_nets": region_nets}))
    return out


def same_polygon(a, b) -> bool:
    """Two polygons that cover the same ground (their corners may be listed from another start, or the other way round)."""
    try:
        first, second = polygon_of(a), polygon_of(b)
    except (TypeError, ValueError):
        return False
    return first.symmetric_difference(second).area <= 1e-6


def f1_area_growth(facts: dict, area: dict, result_polygon, parts: Sequence[str], other_areas: Sequence = (),
                   may_grow: bool = False, said: Optional[dict] = None) -> List[dict]:
    """An area the proof may GROW (A-103: `pcbx area prove` moves the polygon out where the failing cuts lack room).
    `area`: the scene's own - the polygon that was DRAWN; `result_polygon`: the one the result names (the proof is
    measured against that one); `said`: the result's own `growth` record {stands, given, polygon, ...}.

    area_as_given   the result's polygon IS the drawn one. A scene says `area_may_grow: true` where a growth is what
                    it shows; everywhere else a polygon that moved fails here, whatever was proven in it - a proof
                    that moved the owner's polygon is not a proof of what he drew.
    area_growth     (where the polygon moved, or the result says it did) the growth itself: the grown polygon holds
                    the drawn one whole; the added ground lies inside the board's outline, on no other area, and no
                    part that is not the area's stands in it; and the result's own words are true - `given` is the
                    drawn polygon, `polygon` the grown one, `stands` is true exactly when the two differ."""
    name = "area_as_given"
    if not result_polygon:
        return [could_not_run(name, "the polygon that was drawn", "the result names no polygon of the area")]
    given, grown = area_shape(area), polygon_of(result_polygon)
    moved = given.symmetric_difference(grown).area > 1e-6
    added = grown.difference(given)
    out = [measure(name, round(added.area, 4), "0 mm2 added" if not may_grow else "it may grow (the scene says so)",
                   "pass" if not moved or may_grow else "fail",
                   "" if not moved else f"the area's polygon is not the one that was drawn: {added.area:.3f} mm2 added, "
                                        f"{given.difference(grown).area:.3f} mm2 taken away",
                   {"moved": moved, "may_grow": may_grow})]
    if not moved and not said:
        return out
    wrong, details = [], {"added_mm2": round(added.area, 4)}
    lost = given.difference(grown.buffer(ON_EDGE_MM)).area
    if lost > 1e-6:
        wrong.append(f"the grown polygon does not hold the drawn one ({lost:.3f} mm2 of it lie outside)")
    outline = facts["board"].get("outline") or {}
    if moved and not (outline.get("closed") and outline.get("polygons")):
        return out + [could_not_run("area_growth", "all", "KiCad reads no closed outline of the board: the added ground cannot be judged")]
    if moved:
        ground = unary_union([polygon_of(entry) for entry in outline["polygons"]]).buffer(ON_EDGE_MM)
        beyond = added.difference(ground).area
        if beyond > 1e-6:
            wrong.append(f"{beyond:.3f} mm2 of the added ground lie outside the board's outline")
        taken = []
        for index, other in enumerate(other_areas or ()):
            shared = added.intersection(polygon_of(other.get("polygon") if isinstance(other, dict) else other)).area
            if shared > 1e-6:
                taken.append(str(other.get("id", index)) if isinstance(other, dict) else str(index))
        if taken:
            wrong.append("the added ground lies on another area: " + ", ".join(taken))
        own = set(parts)
        pads_of: Dict[str, list] = {}
        for pad in facts["pads"]:
            pads_of.setdefault(pad["ref"], []).append(pad)
        foreign = []
        for footprint in facts["footprints"]:
            if footprint["ref"] in own:
                continue
            bodies = [polygon_of(entry) for entry in footprint["courtyard"] if len(entry["outline"]) >= 3]
            bodies = bodies or [pad_shape(pad) for pad in pads_of.get(footprint["ref"], [])]
            if bodies and unary_union(bodies).intersection(added).area > 1e-6:
                foreign.append(footprint["ref"])
        details["foreign_parts"] = sorted(set(foreign))
        if foreign:
            wrong.append("parts that are not the area's stand in the added ground: " + ", ".join(sorted(set(foreign))[:10]))
    if said is not None:
        details["said"] = {key: said.get(key) for key in ("stands", "steps", "added_mm2", "said") if key in said}
        if bool(said.get("stands")) != moved:
            wrong.append(f"the result says growth.stands = {said.get('stands')!r}, the polygon {'moved' if moved else 'did not move'}")
        if said.get("given") is not None and not same_polygon(said["given"], {"outline": area["polygon"], "holes": area.get("holes") or []}):
            wrong.append("growth.given is not the polygon that was drawn")
        if said.get("polygon") is not None and not same_polygon(said["polygon"], result_polygon):
            wrong.append("growth.polygon is not the polygon the result names")
    elif moved:
        wrong.append("the polygon moved and the result carries no `growth` record")
    out.append(measure("area_growth", len(wrong), 0, "pass" if not wrong else "fail", "; ".join(wrong), details))
    return out


# --------------------------------------------------------------------------------------------- F2: power regions
def islands_of(facts: dict, net: str, layer: str) -> List[Polygon]:
    found = []
    for zone in facts["zones"]:
        if zone["rule_area"] or zone["net"] != net:
            continue
        found += [polygon_of(island) for island in (zone.get("filled") or {}).get(layer, []) if len(island["outline"]) >= 3]
    return found


def f2_regions(facts: dict, rails: Sequence[dict]) -> List[dict]:
    """Per rail of the scene, on the board as KiCad filled it (F2-2, F2-3). A rail is {net, layer} and, the scene's
    OWN figures (from the registry's record, never from a builder's result): `source: [x, y]`, `terminals: [{at,
    amps}]`, `widths: [[amps, width_mm], ...]` (the width a current needs, rising) - or, for a rail with one sink,
    `width_mm` alone; `must_cover: [[x, y], ...]` on a board that came with its vias.

    region_under_every_via   every via and through-hole pad of the rail that crosses the rail's layer touches a
                             filled island of the rail there (with `must_cover`: those named; the others are counted
                             and reported).
    one_piece                the rail's fill on that layer is ONE island (islands nothing hangs on are counted too).
    carries_its_current      EACH NECK AGAINST THE CURRENT THROUGH IT (D-025), only for a rail with `source`,
                             `terminals` and `widths`: for every width w of the table, the fill shrunk by w / 2 falls
                             into groups; a group of terminals that no longer hangs on the source must need less than
                             w for the sum of its currents. The narrowest neck against the rail's whole current is
                             reported beside it and judges nothing.
    no_neck_below_width      for a rail with `width_mm` alone (K-014: the line was printed as `carries_its_current
                             ..., one width` and said more than it measures): shrunk by half that ONE width the fill
                             still joins every end - no neck between the ends is narrower than the width the scene
                             names. What the width stands for is the scene's word (the zone's least thickness in
                             F2-2's scenes); it is no current. With `must_cover` the NAMED ends are the ones asked:
                             it cannot run where a named end is bare or the fill is not one island - a bare end the
                             scene does not name (a via no region can reach) does not stop it.
    """
    out = []
    copper_layers = facts["board"]["copper_layers"]
    if not facts["board"].get("filled"):
        third = sorted({"carries_its_current" if rail.get("terminals") and rail.get("widths") and rail.get("source")
                        else "no_neck_below_width" for rail in rails}) or ["no_neck_below_width"]
        return [could_not_run(name, None, "KiCad did not fill the zones of this board") for name in
                ["region_under_every_via", "one_piece"] + third]
    for rail in rails:
        net, layer = rail["net"], rail["layer"]
        label = f"{net}@{layer}"
        islands = islands_of(facts, net, layer)
        ends = [("via " + str(via["at"]), via_shape(via), via["at"]) for via in facts["vias"]
                if via["net"] == net and spans(via, layer, copper_layers)]
        ends += [("pad " + pad["id"], pad_shape(pad, layer), pad["at"]) for pad in facts["pads"]
                 if pad["net"] == net and layer in pad["layers"] and pad["kind"] == "thru"]
        if not ends:
            out.append(could_not_run(f"region_under_every_via {label}", "all", "the rail has no via and no through-hole pad on this layer yet"))
            out.append(could_not_run(f"one_piece {label}", 1, "nothing to join"))
            by_current = rail.get("terminals") and rail.get("widths") and rail.get("source")
            out.append(could_not_run(f"{'carries_its_current' if by_current else 'no_neck_below_width'} {label}",
                                     "every neck >= its current's width" if by_current else f">= {rail.get('width_mm')} mm", "nothing to join"))
            continue
        fill = unary_union(islands).buffer(TOUCH_MM) if islands else None
        bare = [what for what, shape, _at in ends if fill is None or not fill.intersects(shape)]
        named = rail.get("must_cover")
        asked, lost, missed = ends, [], bare                           # without `must_cover`: every end is asked
        if named is not None:                                          # a board that came with its vias
            asked = [(what, shape, at) for what, shape, at in ends if any(distance(at, point) <= ON_EDGE_MM for point in named)]
            lost = [point for point in named if not any(distance(at, point) <= ON_EDGE_MM for _w, _s, at in ends)]
            missed = [what for what, shape, _at in asked if fill is None or not fill.intersects(shape)]
            if lost:
                out.append(could_not_run(f"region_under_every_via {label}", "all named",
                                         f"the scene names {len(lost)} vias that are not on the board, the first at {lost[0]}"))
            else:
                out.append(measure(f"region_under_every_via {label}", f"{len(asked) - len(missed)}/{len(asked)}", "all named",
                                   "pass" if not missed else "fail",
                                   "" if not missed else "not under the rail's copper: " + ", ".join(missed[:8]),
                                   {"bare": bare, "bare_not_named": len(bare) - len(missed), "all_ends": len(ends),
                                    "islands": len(islands)}))
        else:
            out.append(measure(f"region_under_every_via {label}", f"{len(ends) - len(bare)}/{len(ends)}", "all",
                               "pass" if not bare else "fail", "" if not bare else "not under the rail's copper: " + ", ".join(bare[:8]),
                               {"bare": bare, "islands": len(islands)}))
        out.append(measure(f"one_piece {label}", len(islands), 1, "pass" if len(islands) == 1 else "fail",
                           "" if len(islands) == 1 else f"{len(islands)} islands of {net} on {layer}"))
        if rail.get("terminals") and rail.get("widths") and rail.get("source"):
            name = f"carries_its_current {label}"
            if len(islands) != 1:
                out.append(could_not_run(name, "every neck >= its current's width", "the region is not one piece"))
                continue
            found = carries(islands[0], rail["source"], rail["terminals"], rail["widths"])
            whole = neck_width(islands[0], [rail["source"]] + [terminal["at"] for terminal in rail["terminals"]],
                               width_for(rail["widths"], found["total_amps"]))
            found["narrowest_against_the_whole_current"] = whole      # reported: it judges nothing (D-025)
            worst = found["failures"][0] if found["failures"] else None
            out.append(measure(name, len(found["failures"]), 0, "pass" if found["ok"] else "fail",
                               "" if found["ok"] else f"{worst['amps']} A to {len(worst['terminals'])} terminals needs "
                               f"{worst['needed_mm']} mm and is cut off from the source at {worst['cut_at_mm']} mm", found))
            continue
        width = rail.get("width_mm")
        name = f"no_neck_below_width {label}"
        if width is None:
            out.append(could_not_run(f"carries_its_current {label}", None,
                                     "the scene names neither source, terminals and widths nor one width for the rail"))
            continue
        if lost or missed or len(islands) != 1 or not asked:
            why = (f"the scene names {len(lost)} vias that are not on the board" if lost else
                   "the region is not one piece under every via" if named is None else
                   f"{len(missed)} of the ends the scene names are bare" if missed else
                   "the scene names no end of the rail" if not asked else f"the fill is {len(islands)} islands, not one")
            out.append(could_not_run(name, f">= {width} mm", why))
            continue
        neck = neck_width(islands[0], [at for _what, _shape, at in asked], width)
        neck["ends_asked"] = len(asked)
        neck["ends_not_named"] = len(ends) - len(asked)
        out.append(measure(name, neck["narrowest_mm"], f">= {width} mm", "pass" if neck["ok"] else "fail",
                           "" if neck["ok"] else f"a neck of about {neck['narrowest_mm']} mm between the rail's ends", neck))
    return out


def f2_uncovered_named(facts: dict, rails: Sequence[dict], claimed: Optional[Sequence[dict]]) -> dict:
    """A builder's word against KiCad's fill: every via and through-hole pad of the scene's rails that KiCad's fill
    leaves bare must stand in the feature's own `uncovered` list ([{net, at, ...}], INTERFACES B.2). A bare via the
    feature does not report fails; a via it reports that is in fact covered is counted and named, and fails nothing."""
    name = "every_bare_via_is_reported"
    if claimed is None:
        return could_not_run(name, "all", "the command's document has no `uncovered` list")
    if not facts["board"].get("filled"):
        return could_not_run(name, "all", "KiCad did not fill the zones of this board")
    copper_layers = facts["board"]["copper_layers"]
    bare = []
    for rail in rails:
        net, layer = rail["net"], rail["layer"]
        islands = islands_of(facts, net, layer)
        fill = unary_union(islands).buffer(TOUCH_MM) if islands else None
        ends = [(via["at"], via_shape(via)) for via in facts["vias"] if via["net"] == net and spans(via, layer, copper_layers)]
        ends += [(pad["at"], pad_shape(pad, layer)) for pad in facts["pads"]
                 if pad["net"] == net and layer in pad["layers"] and pad["kind"] == "thru"]
        bare += [{"net": net, "at": at} for at, shape in ends if fill is None or not fill.intersects(shape)]
    said = [(entry.get("net"), entry.get("at")) for entry in claimed if entry.get("at")]
    silent = [entry for entry in bare
              if not any(net == entry["net"] and distance(at, entry["at"]) <= ON_EDGE_MM for net, at in said)]
    extra = [{"net": net, "at": at} for net, at in said
             if not any(net == entry["net"] and distance(at, entry["at"]) <= ON_EDGE_MM for entry in bare)]
    return measure(name, f"{len(bare) - len(silent)}/{len(bare)}", "all", "pass" if not silent else "fail",
                   "" if not silent else f"{len(silent)} bare vias are not in the feature's list, the first: "
                   f"{silent[0]['net']} at {silent[0]['at']}",
                   {"bare": len(bare), "not_reported": silent[:20], "reported_but_covered": extra[:20]})


def width_for(table: Sequence[Sequence[float]], amps: float) -> float:
    """The width the scene's table asks for a current: the row with the smallest current that is not below it (the
    last row for a current above the table)."""
    rows = sorted((float(current), float(width)) for current, width in table)
    for current, width in rows:
        if amps <= current + 1e-12:
            return width
    return rows[-1][1]


def groups_cut(island: Polygon, source: Sequence[float], terminals: Sequence[dict], width: float) -> Tuple[bool, List[List[int]]]:
    """(the source itself hangs on nothing, the groups of terminals - by index - that the island shrunk by half of
    `width` no longer joins to the source). Terminals that hang on one shrunk piece are one group; a terminal that
    hangs on none is a group of its own."""
    shrunk = island.buffer(-width / 2.0)
    parts = [] if shrunk.is_empty else (list(shrunk.geoms) if hasattr(shrunk, "geoms") else [shrunk])
    reach = width / 2.0 + 0.6                     # a via's own pad and a pad's spokes lie between its centre and the copper

    def near(at) -> List[int]:
        return [index for index, part in enumerate(parts) if part.distance(Point(at)) <= reach]

    home = set(near(source))
    groups: Dict[object, List[int]] = {}
    for index, terminal in enumerate(terminals):
        mine = near(terminal["at"])
        if home & set(mine):
            continue
        groups.setdefault(min(mine) if mine else ("alone", index), []).append(index)
    return not home, list(groups.values())


def carries(island: Polygon, source: Sequence[float], terminals: Sequence[dict], table: Sequence[Sequence[float]]) -> dict:
    """Each neck against the current through it. A group cut off from the source at the width w hangs on a neck
    narrower than w; the current through that neck is the sum of the group's terminals; so the group must need less
    than w. Asked at every width of the table (the widths a sum of currents can need): exact to the table's steps."""
    total = sum(float(terminal["amps"]) for terminal in terminals)
    asked = sorted({float(width) for _current, width in table})
    failures, seen = [], set()
    for width in asked:
        choked, groups = groups_cut(island, source, terminals, width)
        if choked:
            groups = [list(range(len(terminals)))]
        for group in groups:
            amps = sum(float(terminals[index]["amps"]) for index in group)
            needed = width_for(table, amps)
            key = tuple(group)
            if needed + 1e-9 >= width and key not in seen:
                seen.add(key)
                failures.append({"terminals": [terminals[index]["at"] for index in group], "amps": round(amps, 6),
                                 "needed_mm": needed, "cut_at_mm": width, "source_choked": choked})
    return {"ok": not failures, "failures": failures, "widths_asked": asked, "total_amps": round(total, 6)}


def joins_all(island: Polygon, points: Sequence[Sequence[float]], width: float, reach: float) -> bool:
    """Does the island, shrunk by half of `width`, still hold every point in one piece? A point counts as held when
    the shrunk copper comes within `reach` of it (a via's own pad stands in the way of nothing)."""
    shrunk = island.buffer(-width / 2.0)
    if shrunk.is_empty:
        return False
    parts = list(shrunk.geoms) if hasattr(shrunk, "geoms") else [shrunk]
    owner = None
    for at in points:
        near = [index for index, part in enumerate(parts) if part.distance(Point(at)) <= reach]
        if not near:
            return False
        if owner is None:
            owner = set(near)
        else:
            owner &= set(near)
        if not owner:
            return False
    return True


def neck_width(island: Polygon, points: Sequence[Sequence[float]], needed: float) -> dict:
    """The narrowest place on the way between the points, to 0.01 mm: the largest width at which the shrunk island
    still joins them all (searched between 0 and four times the needed width)."""
    reach = needed / 2.0 + 0.6                         # a via's pad and its thermal spokes lie between it and the copper
    if not joins_all(island, points, 0.02, reach):
        return {"ok": False, "narrowest_mm": 0.0, "needed_mm": needed, "searched_to_mm": 0.02}
    low, high = 0.02, max(needed * 4.0, 0.1)
    if joins_all(island, points, high, reach + high / 2.0):
        return {"ok": True, "narrowest_mm": round(high, 2), "needed_mm": needed, "searched_to_mm": round(high, 2),
                "at_least": True}
    while high - low > 0.01:
        middle = (low + high) / 2.0
        if joins_all(island, points, middle, reach + middle / 2.0):
            low = middle
        else:
            high = middle
    return {"ok": low + 1e-9 >= needed, "narrowest_mm": round(low, 2), "needed_mm": needed, "searched_to_mm": round(high, 2)}


# --------------------------------------------------------------------------------------------- F3: fan-out
def body_of(facts: dict, ref: str) -> Optional[Polygon]:
    """The room under a part: the hull of its pads' copper - the pad ring with its pads. A via on the axis of an end
    pin of a two-row package (SOIC, TSSOP) stands under the body by this reading, as it does on the board; a via
    beyond the outer end of the pads does not."""
    pads = [pad for pad in facts["pads"] if pad["ref"] == ref]
    if len(pads) < 2:
        return None
    hull = unary_union([pad_shape(pad) for pad in pads]).convex_hull
    return hull if hull.geom_type == "Polygon" and hull.area > 0 else None


def f3_fanout(facts: dict, ref: str, plane_layers: Optional[Dict[str, str]] = None, inward: bool = True,
              escape_target: float = 1.0, pins: str = "all") -> List[dict]:
    """The fan-out of one part (F3-1 to F3-3), as KiCad joins it. `pins`: "all" - every pad with a net that has another
    pad is asked (a scene that runs the command with `--scope all`); "supply" - only the pads whose net is a key of
    `plane_layers` (K-015: the command's DEFAULT scope fans out the supply and ground pins alone, and a scene of
    that scope is measured as it is - the scene names those nets with their planes).

    pins_escaped             pads of `ref` with a net that reach a via - or a filled island of their own net, or a
                             track that leaves the part's body - over all pads with a net that has another pad.
    escapes_inward           of the vias that hang on the part's pads by tracks alone: the share that stands under
                             the body (inside the hull of the pads' copper, its edge included). Asked only when `inward`.
    supply_reaches_its_plane for every pad whose net is a key of `plane_layers` ({net: layer}): a via that hangs on
                             the pad touches a filled island of that net on that layer THAT HANGS TOGETHER WITH THE
                             PLANE - the largest island of that net on that layer, by KiCad's connectivity (K-016:
                             an island that the neighbours' clearance holes cut off is not the plane. Measured on
                             an LQFP-48 at 0.5 mm with every pin fanned out: a supply via of the second row touched
                             14.7 mm2 of fill inside the via ring, KiCad counted the connection open, this measure
                             had called it reached). `details`: `missing` every such pad, `cut_off` those of them
                             whose via does touch a fill, but one that nothing joins to the plane.
    """
    names = ("pins_escaped", "escapes_inward", "supply_reaches_its_plane")
    pieces, cannot = with_pieces(facts, names)
    if pieces is None:
        return cannot
    pads = [pad for pad in facts["pads"] if pad["ref"] == ref and pad["net"]]
    net_pads: Dict[str, int] = {}
    for pad in facts["pads"]:
        if pad["net"]:
            net_pads[pad["net"]] = net_pads.get(pad["net"], 0) + 1
    asked = [pad for pad in pads if net_pads.get(pad["net"], 0) > 1]
    if pins == "supply":                                # the default scope of the command: supply and ground pins alone
        asked = [pad for pad in asked if pad["net"] in (plane_layers or {})]
    elif pins != "all":
        return [could_not_run(name, None, f"`pins` is 'all' or 'supply', not {pins!r}") for name in names]
    body = body_of(facts, ref)
    if not asked or body is None:
        return [could_not_run(name, None, f"{ref} has no pad that needs a connection, or fewer than two pads") for name in names]
    copper_layers = facts["board"]["copper_layers"]
    under = body.buffer(TOUCH_MM)                      # a via ON the hull's edge stands under the body
    # what hangs on each pad BY TRACKS ALONE (no fill): the pad's own stub and its via
    stub = StubWalk(facts)
    escaped, held, inward_vias, outward_vias = [], [], 0, 0
    supply_ok, supply_bad, cut_off = [], [], []
    plane_islands: Dict[Tuple[str, str], List[Tuple[str, Polygon]]] = {}     # (net, layer) -> its islands, the largest first
    for item, (net, layer, shape) in pieces.islands.items():
        plane_islands.setdefault((net, layer), []).append((item, shape))
    for islands in plane_islands.values():
        islands.sort(key=lambda entry: -entry[1].area)
    for pad in asked:
        tracks, vias = stub.from_pad(pad["uuid"])
        on_fill = any(item.startswith("fill:") and pieces.same("pad:" + pad["uuid"], item) and
                      pieces.islands[item][2].buffer(TOUCH_MM).intersects(pad_shape(pad, pieces.islands[item][1])) for item in pieces.islands
                      if pieces.islands[item][0] == pad["net"])
        leaves = any(not body.buffer(0.3).contains(Point(end)) for uuid in tracks
                     for end in (pieces.tracks[uuid]["start"], pieces.tracks[uuid]["end"]))
        if vias or on_fill or leaves:
            escaped.append(pad["id"])
        else:
            held.append(pad["id"])
        for uuid in vias:
            if under.covers(Point(pieces.vias[uuid]["at"])):
                inward_vias += 1
            else:
                outward_vias += 1
        layer = (plane_layers or {}).get(pad["net"])
        if layer:
            islands = plane_islands.get((pad["net"], layer)) or []
            shapes = [via_shape(pieces.vias[uuid]) for uuid in vias if spans(pieces.vias[uuid], layer, copper_layers)]
            if layer in pad["layers"]:
                shapes.append(pad_shape(pad, layer))
            touched = [item for item, shape in islands
                       if any(shape.buffer(TOUCH_MM).intersects(mine) for mine in shapes)]
            lands = any(pieces.same(item, islands[0][0]) for item in touched)    # ... and that fill is one piece with the plane
            (supply_ok if lands else supply_bad).append(pad["id"])
            if touched and not lands:
                cut_off.append(pad["id"])
    share = len(escaped) / len(asked)
    out = [measure(names[0], f"{len(escaped)}/{len(asked)}", f">= {escape_target:.0%}",
                   "pass" if share + 1e-9 >= escape_target else "fail",
                   "" if not held else "no way out yet: " + ", ".join(held[:12]), {"held": held})]
    total = inward_vias + outward_vias
    if not inward:
        out.append(measure(names[1], None, None, "pass", "not asked of this package"))
    elif total == 0:
        out.append(could_not_run(names[1], "all", "no via hangs on a pad of the part by a track"))
    else:
        out.append(measure(names[1], f"{inward_vias}/{total}", "all", "pass" if outward_vias == 0 else "fail",
                           "" if outward_vias == 0 else f"{outward_vias} vias stand outside the pad ring"))
    if not plane_layers:
        out.append(measure(names[2], None, None, "pass", "the scene names no plane for a net of this part"))
    elif not supply_ok and not supply_bad:
        out.append(could_not_run(names[2], "all", "no pad of the part is on a net with a plane"))
    else:
        out.append(measure(names[2], f"{len(supply_ok)}/{len(supply_ok) + len(supply_bad)}", "all",
                           "pass" if not supply_bad else "fail",
                           "" if not supply_bad else "not on their plane: " + ", ".join(supply_bad[:12])
                           + ("" if not cut_off else " (on a fill that nothing joins to the plane: " + ", ".join(cut_off[:12]) + ")"),
                           {"missing": supply_bad, "cut_off": cut_off}))
    return out


class StubWalk:
    """From a pad along KiCad's joined tracks to the first vias: the pad's own escape, without crossing a via, a pad
    of another part or net, or a fill. A PAD OF THE SAME PART ON THE SAME NET is walked through (K-015): a pin that
    runs by its stub into its package's exposed pad under the body has that pad's vias as its own - that is how such
    packages are wired (BUILDER-B's reading for F3, taken: TI SLUA271 / SLMA002). `through[pad uuid]` names the
    pads of its own part a walk went through."""

    def __init__(self, facts: dict):
        self.tracks = {track["uuid"]: track for track in facts["tracks"]}
        self.vias = {via["uuid"]: via for via in facts["vias"]}
        self.pads = {pad["uuid"]: pad for pad in facts["pads"]}
        self.through: Dict[str, List[str]] = {}

    def from_pad(self, pad_id: str) -> Tuple[List[str], List[str]]:
        """`pad_id`: the pad's uuid. -> (uuids of the tracks of its stub, uuids of the vias the stub ends on)."""
        seen_tracks, seen_vias = [], []
        own = self.pads[pad_id]
        walked = [pad_id]                                             # the pad and the pads of its own part and net it reached
        queue = list(own.get("tracks") or [])
        while queue:
            uuid = queue.pop(0)
            if uuid in self.vias:
                if uuid not in seen_vias:
                    seen_vias.append(uuid)
                continue                                              # a via ends the stub
            if uuid not in self.tracks or uuid in seen_tracks:
                continue
            seen_tracks.append(uuid)
            others = [other for other in self.tracks[uuid].get("pads") or [] if other not in walked]
            if others:
                for other in others:                                  # the track reached another pad ...
                    there = self.pads.get(other)
                    if there is not None and own.get("net") and there.get("ref") == own.get("ref") and there.get("net") == own.get("net"):
                        walked.append(other)                          # ... of its own part and net: its vias and stubs are the pin's
                        queue += there.get("tracks") or []
                continue                                              # ... not followed on along this track
            queue += self.tracks[uuid].get("joined") or []
        if len(walked) > 1:
            self.through[pad_id] = walked[1:]
        return seen_tracks, seen_vias


# --------------------------------------------------------------------------------------------- F4: lengths and skew
def quoted(net: str) -> str:
    return net.replace("\\", "\\\\").replace("'", "\\'")


def left_out_of(group: dict) -> List[str]:
    """The nets a group NAMES AND DOES NOT JUDGE (`left_out`: the select of a clocked bus - K-035): a list of net
    names, or of rows that name one (`{"net": ..., "why": ...}` - the form a scene's writer finds in `pcbx tune
    groups`; the why is not read). Anything else there is a scene written wrongly, and is said."""
    named = [entry.get("net") if isinstance(entry, dict) else entry for entry in group.get("left_out") or []]
    if not all(isinstance(net, str) and net for net in named):
        raise ValueError(f"the group {group.get('id')}: `left_out` is a list of net names (or of rows with `net`), "
                         f"not {group.get('left_out')!r}")
    return named


def against_base(group: dict) -> bool:
    """IS THE GROUP JUDGED NET BY NET AGAINST ITS `base` (K-035)? It names a base, and `compared` - where the scene
    says it - is `base`: A CLOCKED BUS, whose budget is between each signal and the clock. `compared: longest` is THE
    LANES OF A PORT: their budget is between ANY two of them, so such a group keeps KiCad's skew rule and the spread of
    its nets, base or no base (BUILDER-C, 12-09 00:18: pcbx holds only a clocked bus against its base)."""
    return bool(group.get("base")) and str(group.get("compared") or "base") == "base"


def judged_nets(group: dict) -> List[str]:
    """The nets of a group that ARE judged: its `nets` less those it leaves out."""
    left = left_out_of(group)
    return [net for net in group["nets"] if net not in left]


def length_rules(groups: Sequence[dict], probe: bool = True) -> str:
    """The CHECKER's own rules for KiCad's DRC, from the CHECKER's own list of groups
    [{id, kind: pair_skew | group_skew | length, nets, tolerance_mm, window_mm: {min, max}, base, compared, left_out}]:
    a skew rule over the nets of a group by name, a length window, and (probe) one rule no net can meet, so that
    KiCad prints the length it counts for every net of every group (PROBE_MIN_MM: a net as long as that gets no
    line and is then named `KiCad printed no length for`).
    A GROUP THAT IS HELD AGAINST ITS `base` (K-035 - a clocked bus: it names its `base`, and `compared`, where it is
    said, is `base`; see against_base) GETS NO SKEW RULE. KiCad's `skew` compares every net of
    a rule with the rule's LONGEST net (KiCad 9.0.6 on buspirate5's own board, 2026-12-08: 'target net length
    16.2915 mm (from QSPI_SS)' - the select), and the budget of a clocked bus is each signal AGAINST ITS CLOCK, either
    way: four data lines within 7.06 mm of their clock failed that rule. f4_lengths judges such a group net by net
    against the base's own length - the window `base - T .. base + T` - from the lengths the probe makes KiCad print,
    the base's among them: the numbers a `length` rule round the base would be judged by, without a second run of the
    DRC to learn the base's length first.
    The nets a group LEAVES OUT (`left_out`: the select) are in no rule of the group and are probed with the others:
    their lengths are shown, never judged."""
    rules, every = [], []
    for group in groups:
        nets = judged_nets(group)
        every += [net for net in nets + left_out_of(group) if net not in every]
        if not nets:                                                 # nothing of it is judged: no rule (f4_lengths says so)
            continue
        condition = " || ".join(f"A.NetName == '{quoted(net)}'" for net in nets)
        if group["kind"] in ("pair_skew", "group_skew") and not against_base(group):
            rules.append(f'(rule "checker_skew_{group["id"]}"\n  (condition "{condition}")\n'
                         f'  (constraint skew (max {group["tolerance_mm"]}mm)))')
        window = group.get("window_mm")
        if window:
            rules.append(f'(rule "checker_length_{group["id"]}"\n  (condition "{condition}")\n'
                         f'  (constraint length (min {window["min"]}mm) (max {window["max"]}mm)))')
    if probe and every:
        condition = " || ".join(f"A.NetName == '{quoted(net)}'" for net in every)
        rules.append(f'(rule "checker_probe_length"\n  (condition "{condition}")\n  (constraint length (min {PROBE_MIN_MM}mm)))')
    return "\n".join(rules)


# K-019 (2026-12-07): the probe's minimum must be a length KiCad can hold. KiCad counts in whole nanometres in 32 bits:
# 2147.48 mm is its largest length, and the 1000000 mm that stood here are 1e12 nm - a value KiCad cuts down, saying
# so through wx's assert: the 'wxWidgets Debug Alert' windows of that evening (`kimathLogOverflow(): Overflow
# converting value 1000000000000.000000 to int`; D-052, measured by the coordinator on a desktop nobody sees).
# 2000 mm is inside the range and longer than any net of a board in the benchmark (BUILDER-C's value, B-403): the
# same board through the same harness then opens no window and all 318 nets answer (verify\k019_after_hackrf.json).
PROBE_MIN_MM = 2000
KICAD_LARGEST_MM = (2 ** 31 - 1) / 1e6
# ... and KiCad PRINTS A SIGN, so the sign is read: on the designer's routed hackrf_one 130 of 318 nets had a negative
# `actual`, and a reading without the sign took none of them (K-019's measure, 2026-12-07 20:46).
# WHAT THOSE NUMBERS ARE (measured 21:29 - 21:37 on the same board, KiCad 9.0.6): NOT LENGTHS OF COPPER. KiCad's count
# of a net is its tracks + its vias + the PAD-TO-DIE length of its pads, and that board's FILE gives 561 pads a
# `die_length`: 199 of them -1518.485687 mm, one 871.97184 mm (CHECKER-2 and BUILDER-C found it in the file; the sum
# is kept in 32-bit nanometres and wraps). Against the plain sum of each net's tracks: 126 nets at -1518.49 mm, 4 at
# +1257.996 (twice, wrapped: a POSITIVE number that is no length either), 1 at -260.43 (three times), 2 at +871.97;
# the 182 others within 32 mm (vias and sound pad-to-die lengths). So f4_lengths gives NO verdict on a group with
# such a net (`could_not_run`): a count below zero, or one farther from the plain sum of the net's tracks than vias
# and a package can explain - no length can be matched against it.
LENGTH_IN_TEXT = re.compile(r"actual:?\s*(-?[0-9]+(?:\.[0-9]+)?)\s*mm", re.IGNORECASE)
NOT_A_LENGTH_MM = 100.0             # KiCad's count against the plain sum of the net's tracks: its vias (5 mm each are
#                                     allowed here), what lies inside pads and a package's own lengths make millimetres
#                                     of difference; the fault above makes 260 mm and more
NET_IN_TEXT = re.compile(r"\[([^\]]+)\]")
ESCAPES = {"{slash}": "/", "{backslash}": "\\", "{colon}": ":", "{lt}": "<", "{gt}": ">", "{dblquote}": '"', "{bar}": "|",
           "{space}": " ", "{tab}": "\t", "{return}": "\n", "{brace}": "{"}


def shown(net: str) -> str:
    """A net's name as KiCad PRINTS it in a report: the board file and a rule's condition have `/VPP{slash}MCLR`,
    a DRC report says `[/VPP/MCLR]` (BUILDER-B's finding on pic_programmer, 2026-12-07)."""
    for token, plain in ESCAPES.items():
        net = net.replace(token, plain)
    return net


def kicad_lengths(drc: dict) -> Dict[str, float]:
    """{net: the length KiCad's DRC counted} from the violations of the probe rule."""
    found: Dict[str, float] = {}
    for entry in drc.get("violations", []):
        text = entry.get("description", "")
        if "checker_probe_length" not in text:
            continue
        length = LENGTH_IN_TEXT.search(text)
        nets = [name for item in entry.get("items", []) for name in NET_IN_TEXT.findall(item.get("description", ""))]
        if length and nets:
            found[nets[0]] = float(length.group(1))
    return found


def plain_lengths(facts: dict) -> Dict[str, dict]:
    """{net: {"tracks_mm": the plain sum of its tracks' own lengths, "vias": how many}} from KiCad's facts of the
    board - what KiCad's count of a net's length is held against (f4_lengths, `plain`)."""
    sums: Dict[str, dict] = {}
    for track in facts.get("tracks") or []:
        if track.get("net"):
            entry = sums.setdefault(track["net"], {"tracks_mm": 0.0, "vias": 0})
            entry["tracks_mm"] = round(entry["tracks_mm"] + float(track.get("length") or 0.0), 6)
    for via in facts.get("vias") or []:
        if via.get("net"):
            sums.setdefault(via["net"], {"tracks_mm": 0.0, "vias": 0})["vias"] += 1
    return sums


def not_a_length(value: float, plain: Optional[dict]) -> str:
    """'' where KiCad's count can be a net's length, else why not (K-019)."""
    if value < 0:
        return f"{value} mm is below zero"
    if plain is not None:
        allowed = NOT_A_LENGTH_MM + 5.0 * int(plain.get("vias") or 0)
        if abs(value - float(plain.get("tracks_mm") or 0.0)) > allowed:
            return f"{value} mm where its tracks sum to {round(float(plain.get('tracks_mm') or 0.0), 3)} mm"
    return ""


def f4_lengths(drc: dict, groups: Sequence[dict], open_nets: Optional[Dict[str, int]] = None,
               pcbx_lengths: Optional[Dict[str, float]] = None, plain: Optional[Dict[str, dict]] = None) -> List[dict]:
    """Length and skew of the CHECKER's groups, as KiCad's DRC judges them (F4-2, F4-3). `drc` = `drc_report(...,
    extra_rules=length_rules(groups))`; `open_nets` = {net: open connections} (Pieces.open_by_net): a group with a
    net that is not routed cannot be measured; `pcbx_lengths` = what pcbx says the same nets measure ({net: mm}, or
    {net: {"total_mm": mm, ...}} as `pcbx tune length` prints it) - EVERY net of the groups that KiCad measures
    must be there (K-025: one without a length from pcbx fails `pcbx_length_equals_kicad`); `plain` =
    plain_lengths(facts): a net whose count by KiCad is no length (below zero, or far from the plain sum of its
    tracks - K-019) gives its group NO verdict and is left out of the comparison with pcbx.
    A GROUP HELD AGAINST ITS `base` (K-035 - a clocked bus and its clock; against_base: it names a base and
    `compared` is not `longest`): `within_tolerance` passes where every net of the
    group but the base is within `tolerance_mm` of the base's length, either way, BY KICAD'S OWN LENGTHS (the
    probe's count of both); its value is the largest |net - base|, its allowed text 'each net within T mm of
    <base>'; `details` names every net's distance from the base (`from_base_mm`, signed) and the nets that are
    outside. A base that is no net of the group, or a group of the base alone: no verdict.
    THE NETS A GROUP LEAVES OUT (`left_out`: the select) are judged by nothing: they need not be routed, are not
    asked of pcbx, and `details` shows the length of each where KiCad printed one (`left_out_mm`).
    A group without a base - and one whose `compared` is `longest`: the lanes of a port, where ANY two nets share
    the budget - is judged as before: the spread of its nets, and KiCad's own skew rule."""
    out = []
    printed = kicad_lengths(drc)                                     # by the names KiCad prints
    every = [net for group in groups for net in judged_nets(group)]
    lengths = {net: printed[shown(net)] for net in every if shown(net) in printed}       # by the names of the board file
    left_lengths = {net: printed[shown(net)] for group in groups for net in left_out_of(group) if shown(net) in printed}
    odd = {net: why for net, why in ((net, not_a_length(value, (plain or {}).get(net) if plain is not None else None))
                                     for net, value in lengths.items()) if why}          # K-019: no length, no verdict
    by_rule: Dict[str, List[str]] = {}
    for entry in drc.get("violations", []):
        text = entry.get("description", "")
        for word in re.findall(r"checker_(?:skew|length)_[^\s'\")]+", text):
            by_rule.setdefault(word.rstrip(";,."), []).append(text)
    for group in groups:
        nets, left = judged_nets(group), left_out_of(group)
        label = group["id"]
        base = group.get("base") if against_base(group) else None   # K-035: a clocked bus is judged against its clock
        compared = str(group.get("compared") or "")
        allowed = f"each net within {group.get('tolerance_mm')} mm of {base}" if base else f"<= {group.get('tolerance_mm')} mm"
        wrong = ""                                                   # a group that cannot be judged as it is written
        if not nets:
            wrong = "the group names no net to judge"
        elif compared not in ("", "base", "longest"):
            wrong = f"`compared` is `base` (each net against the group's base) or `longest` (any two nets), not `{compared}`"
        elif compared == "base" and not group.get("base"):
            wrong = "the group is `compared: base` and names no base"
        elif base and group["kind"] == "length":
            wrong = f"a group of the kind `length` has no base ({base})"
        elif base and base not in group["nets"]:
            wrong = f"the base {base} is no net of the group"
        elif base and base not in nets:
            wrong = f"the base {base} is among the nets the group leaves out"
        elif base and len(nets) < 2:
            wrong = f"the group names no net beside its base {base}"
        if wrong:
            out.append(could_not_run(f"within_tolerance {label}", allowed, wrong))
            continue
        open_here = [net for net in nets if (open_nets or {}).get(net)]
        missing = [net for net in nets if net not in lengths]
        if open_here or missing:
            why = ("not routed: " + ", ".join(open_here)) if open_here else ("KiCad printed no length for: " + ", ".join(missing))
            out.append(could_not_run(f"within_tolerance {label}", allowed, why))
            continue
        odd_here = [f"{net} {odd[net]}" for net in nets if net in odd]
        if odd_here:
            out.append(could_not_run(f"within_tolerance {label}", allowed,
                                     "KiCad's count is not a length: " + "; ".join(odd_here)))
            continue
        values = [lengths[net] for net in nets]
        spread = round(max(values) - min(values), 6)
        broken = by_rule.get(f"checker_skew_{label}", []) + by_rule.get(f"checker_length_{label}", [])
        window = group.get("window_mm")
        details = {"lengths_mm": dict(zip(nets, values)), "kicad_violations": len(broken)}
        if left:                                                     # shown where KiCad printed one, judged by nothing
            details["left_out_mm"] = {net: left_lengths.get(net) for net in left}
        if base:
            # NET BY NET AGAINST THE BASE, by KiCad's own count of both (the probe): the window base - T .. base + T
            tolerance = group["tolerance_mm"]
            from_base = {net: round(lengths[net] - lengths[base], 6) for net in nets if net != base}
            outside = sorted((net for net in from_base if abs(from_base[net]) > tolerance + 1e-6),
                             key=lambda net: -abs(from_base[net]))
            in_window = not window or all(window["min"] - 1e-6 <= value <= window["max"] + 1e-6 for value in values)
            ok = not broken and not outside and in_window
            if ok:
                why = ""
            elif outside:
                why = (", ".join(f"{net} {from_base[net]:+g} mm" for net in outside[:6]) + (" ..." if len(outside) > 6 else "")
                       + f" from {base} ({lengths[base]} mm) by KiCad's own lengths")
            else:
                why = broken[0][:200] if broken else "outside its window by KiCad's own lengths"
            details.update({"base": base, "from_base_mm": from_base, "outside": outside})
            out.append(measure(f"within_tolerance {label}", max(abs(value) for value in from_base.values()),
                               allowed + (f"; length {window['min']} to {window['max']} mm" if window else ""),
                               "pass" if ok else "fail", why, details))
            continue
        ok = not broken
        if group["kind"] in ("pair_skew", "group_skew"):
            ok = ok and spread <= group["tolerance_mm"] + 1e-6
        if window:
            ok = ok and all(window["min"] - 1e-6 <= value <= window["max"] + 1e-6 for value in values)
        out.append(measure(f"within_tolerance {label}", spread if group["kind"] != "length" else values,
                           (f"skew <= {group['tolerance_mm']} mm" if group["kind"] != "length" else "")
                           + (f" length {window['min']} to {window['max']} mm" if window else ""),
                           "pass" if ok else "fail", "" if ok else (broken[0][:200] if broken else "outside by KiCad's own lengths"),
                           details))
    if pcbx_lengths is not None:
        # a net's length is a number - or the row `pcbx tune length` prints for it ({total_mm, tracks_mm, vias_mm,
        # pad_to_die_mm, ...}: B-403's document, `result.lengths`); a net without a number has NO length from pcbx
        pcbx_lengths = {name: (value.get("total_mm") if isinstance(value, dict) else value) for name, value in pcbx_lengths.items()}
        pcbx_lengths = {name: value for name, value in pcbx_lengths.items() if isinstance(value, (int, float))}
        for name in list(pcbx_lengths):                               # pcbx may name a net either way
            for net in every:
                if shown(net) == name and net not in pcbx_lengths:
                    pcbx_lengths[net] = pcbx_lengths[name]
        measured = set(lengths) - set(odd)                            # the nets of the groups that KiCad measures
        both = sorted(measured & set(pcbx_lengths))
        # K-025: EVERY net of the groups that KiCad measures is asked of pcbx - one its document names no length for
        # fails the comparison and is named (it was silently left out; C-727's accept says 'every net')
        silent = sorted(measured - set(pcbx_lengths))
        if not measured:                                              # nothing KiCad measures: nothing to ask of pcbx
            out.append(could_not_run("pcbx_length_equals_kicad", "<= 0.001 mm", "KiCad measures no net of the groups as a length"
                                     + (f" ({len(odd)} left out: KiCad's count is not a length)" if odd else "")))
        else:
            reasons, off = [], None                                   # (pcbx names none of them: nothing to hold against,
            if both:                                                  #  and the missing ones fail it - never 'not run')
                worst = max(both, key=lambda net: abs(lengths[net] - pcbx_lengths[net]))
                off = round(abs(lengths[worst] - pcbx_lengths[worst]), 6)
                if off > 0.001:
                    reasons.append(f"{worst}: KiCad {lengths[worst]} mm, pcbx {pcbx_lengths[worst]} mm")
            details = {"nets": len(both), "left_out_not_a_length": sorted(odd)}
            if silent:
                reasons.append(f"pcbx names no length for {len(silent)} net(s) of the groups that KiCad measures: "
                               + ", ".join(silent[:8]) + (" ..." if len(silent) > 8 else ""))
                details["without_a_pcbx_length"] = silent
            out.append(measure("pcbx_length_equals_kicad", off, "<= 0.001 mm", "fail" if reasons else "pass",
                               "; ".join(reasons), details))
    return out


# --------------------------------------------------------------------------------------------- F5: small moves
def f5_moves(before: dict, after: dict, drc_before: Optional[dict], drc_after: dict, limit_mm: float,
             may_move: Optional[Iterable[str]] = None, net: Optional[str] = None) -> List[dict]:
    """The nudge (F5-1), from the two boards as KiCad reads them:

    moves_within_limit    no part moved farther than `limit_mm` and none changed sides. A turn is the owner's one
                          recipe only: a two-pad part turned by exactly 180 degrees about its own centre, its pads
                          on each other's places (knowledge/recovery.yaml rotate_passive_180); every other turn fails.
    fixed_parts_unmoved   no locked part and no part that carries the outline moved (and, with `may_move`, no part
                          outside that list).
    path_gained           PATH FIRST: KiCad counts fewer open connections than before - with `net`, on that net.
    drc_new_errors        SPACE SECOND, never a rule: no DRC error the input had not.
    """
    moved, unsaid = moved_parts(before, after)
    if unsaid:
        return [could_not_run(name, None, "the parts of input and result are not the same: " + "; ".join(unsaid[:6]))
                for name in ("moves_within_limit", "fixed_parts_unmoved", "path_gained")] + [new_errors(drc_before, drc_after)]
    far = [entry for entry in moved if not entry["half_turn"] and (
        entry["mm"] > limit_mm + 1e-6 or entry["side"][0] != entry["side"][1] or entry["turn"] > SAME_ANGLE_DEG)]
    steps = [entry["mm"] for entry in moved]
    out = [measure("moves_within_limit", round(max(steps), 6) if steps else 0.0, f"<= {limit_mm} mm",
                   "pass" if not far else "fail", "" if not far else "too far, turned or flipped: " + ", ".join(
                       f"{entry['ref']} {entry['mm']} mm" + (f" turned {entry['turn']}" if entry["turn"] else "")
                       for entry in far[:10]),
                   {"moved": len(moved), "half_turns": sum(1 for entry in moved if entry["half_turn"]),
                    "average_mm": round(sum(steps) / len(steps), 6) if steps else 0.0})]
    allowed_refs = None if may_move is None else set(may_move)
    wrong = [entry for entry in moved if entry["locked"] or entry["edge_cuts"]
             or (allowed_refs is not None and entry["ref"] not in allowed_refs)]
    out.append(measure("fixed_parts_unmoved", len(wrong), 0, "pass" if not wrong else "fail",
                       "" if not wrong else "moved: " + ", ".join(entry["ref"] for entry in wrong[:10])))
    was, now = before["board"].get("unconnected"), after["board"].get("unconnected")
    if net is not None:                                               # the connection the nudge was asked for
        old_pieces, cannot = with_pieces(before, ["path_gained"], "> 0")
        new_pieces, cannot_now = with_pieces(after, ["path_gained"], "> 0")
        if old_pieces is None or new_pieces is None:
            out += (cannot or cannot_now)[:1]
            out.append(new_errors(drc_before, drc_after))
            return out
        was_net, now_net = old_pieces.open_by_net().get(net, 0), new_pieces.open_by_net().get(net, 0)
        gained = now_net < was_net and (was is None or now is None or now <= was)
        out.append(measure("path_gained", was_net - now_net, "> 0", "pass" if gained else "fail",
                           f"open connections of {net} {was_net} -> {now_net}; of the board {was} -> {now}", {"moves": len(moved)}))
    elif was is None or now is None:
        out.append(could_not_run("path_gained", "> 0", "KiCad's count of open connections is missing"))
    else:
        out.append(measure("path_gained", was - now, "> 0", "pass" if now < was else "fail",
                           f"open connections {was} -> {now}", {"moves": len(moved)}))
    out.append(new_errors(drc_before, drc_after))
    return out


# --------------------------------------------------------------------------------------------- F6: one JSON document
def f6_one_document(stdout: str, exit_code: int) -> List[dict]:
    """A command's stdout is exactly one JSON document of the agreed form, and its exit code is the document's
    (INTERFACES C.1; F6-4)."""
    import json
    text = stdout.strip()
    try:
        document = json.loads(text)
    except ValueError as error:
        return [measure("one_json_document", False, True, "fail", f"stdout is not one JSON document: {str(error)[:120]}; "
                        f"it begins {text[:80]!r}")]
    keys = ("ok", "command", "version", "exit_code", "result", "warnings", "errors")
    missing = [key for key in keys if key not in document] if isinstance(document, dict) else list(keys)
    out = [measure("one_json_document", not missing, True, "pass" if not missing else "fail",
                   "" if not missing else "keys missing: " + ", ".join(missing))]
    if not missing:
        agree = document["exit_code"] == exit_code and document["ok"] == (exit_code == 0)
        out.append(measure("exit_code_is_the_documents", agree, True, "pass" if agree else "fail",
                           "" if agree else f"process exit {exit_code}, document exit_code {document['exit_code']}, ok {document['ok']}"))
    return out


def summary(measures: Sequence[dict]) -> str:
    """pass only when every measure passed; could_not_run when none failed and one could not run."""
    states = [entry["state"] for entry in measures]
    if not states:
        return "could_not_run"
    if "fail" in states:
        return "fail"
    return "could_not_run" if "could_not_run" in states else "pass"
