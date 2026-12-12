"""
pcbx.place.mend - what the judge finds on a PLACED board, answered where a placement can answer it (task B-502;
hard rule HR-OUT-03: "no KiCad DRC error more than the input has, per violation type").

    fresh = new_findings(before_report, after_report)      KiCad's errors the input does not have, of the types
                                                           that have more errors than in the input
    spokes = Spokes(filled_board, rules)                   the board as KiCad filled it for the judge
    done = spokes.mend(pad, layer, zone)                   a starved thermal relief -> {"how", "to", "pieces"} | None
    ref = part_of(board, finding, moved)                   the part the run placed that a finding is about

STARVED THERMAL RELIEFS COME WITH A PLACEMENT. A pad inside a pour of its own net is joined to it by spokes, and
the board's rule wants a minimum number of them (KiCad's default: 2). Nothing is starved on an unplaced board; as
soon as a fine-pitch controller stands in the 3.3 V pour, each of its 3.3 V pins has ONE way out - its neighbours
left and right are pads of other nets, the exposed pad lies behind it - and KiCad reports `starved_thermal` for
every one of them the fill reaches. Measured: the designer's own placement of public_rp2040_minimal, stripped of
its tracks and filled by KiCad 9.0.6, has 6 such errors (bench/manifest.json, row public_rp2040_minimal.route,
errors_filled); his routed board has none. What he did is what is done here: KiCad counts a TRACK that leaves the
pad as a spoke of its own - "manual spokes", zone connection test of KiCad 9: for every track joined to the pad,
one end inside the pad's outline and the other end of that same segment on the fill of the zone.

`Spokes.mend` looks for such a track, in this order, and lays nothing it has not checked with the router's exact
check (pcbx.route.exact, margin 0):
  1. to a pad of the same net that stands within NEIGHBOUR_REACH_MM on the same layer - the decoupling capacitor of
     a supply pin: straight, or out of the pad along its axis and then across. A real second way for the current,
     and the short direct connection between a pin and its capacitor that the pour alone does not give.
  2. a spoke of its own: straight out of the pad in a direction in which the pour has no spoke, ending on the fill.
  3. the same along the direction the pour's one spoke already takes ("along the pour's spoke"). KiCad counts two,
     the copper is hardly more than that of one: the caller writes a deviation row that says so. It is what a
     designer draws at a pin that has one way out, and it is the last thing tried.

What this module does NOT do: it changes no pad (no solid zone connection), no zone and no rule, and it excludes
nothing from the DRC. A spoke is not laid under a crystal it is foreign to (HR-SI-06).
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import shapely
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

from .. import geom

Pt = Tuple[float, float]
NEIGHBOUR_REACH_MM = 4.0           # a pad of the same net this near is joined by a track (ASSUMED: a capacitor at its pin)
NEIGHBOURS_TRIED = 6
STEPS_MM = (0.15, 0.3, 0.5, 0.8, 1.2, 1.6, 2.0, 2.5, 3.0)   # how far beyond the thermal gap a manual spoke bends or ends (ASSUMED)
IN_GAP = (0.5, 0.8)                # ... and, as the last thing tried, where INSIDE the gap it ends on the pour's own spoke
DEFAULT_GAP_MM = 0.5               # KiCad's default thermal relief gap, where a zone names none
_LAYER = re.compile(r"layer ([A-Za-z0-9_.]+)")
_PAD = re.compile(r"Pad (\S+) \[(.*)\] of (\S+)")


def key_of(entry: dict) -> tuple:
    """What makes two findings the same one: the type and the items it names."""
    return (entry.get("type"),) + tuple(sorted(str(item.get("uuid", "")) for item in entry.get("items") or []))


def errors_of(report: dict) -> List[dict]:
    return [entry for entry in (report or {}).get("violations") or []
            if str(entry.get("severity", "")).lower() == "error" and not entry.get("excluded")]


def new_findings(before_report: dict, after_report: dict) -> List[dict]:
    """KiCad's errors of the result that the input does not have - only of the types that have MORE errors than in
    the input (what HR-OUT-03 counts). Two findings are the same when they name the same items."""
    before, after = errors_of(before_report), errors_of(after_report)
    had = Counter(entry.get("type") for entry in before)
    have = Counter(entry.get("type") for entry in after)
    known = Counter(key_of(entry) for entry in before)
    out = []
    for entry in after:
        if have[entry.get("type")] <= had.get(entry.get("type"), 0):
            continue
        key = key_of(entry)
        if known.get(key, 0) > 0:
            known[key] -= 1
            continue
        out.append(entry)
    return out


def position_of(entry: dict) -> Optional[Pt]:
    """Where KiCad puts a finding (the marker, else the first item that has a position)."""
    for holder in [entry] + list(entry.get("items") or []):
        pos = holder.get("pos") if isinstance(holder, dict) else None
        if isinstance(pos, dict) and pos.get("x") is not None and pos.get("y") is not None:
            return float(pos["x"]), float(pos["y"])
    return None


def pads_by_uuid(board) -> Dict[str, object]:
    out = {}
    for fp in board.footprints:
        for pad in fp.pads:
            uuid = pad.node.value("uuid", "") or pad.node.value("tstamp", "") or ""
            if uuid:
                out[str(uuid)] = pad
    return out


def owners(board) -> Dict[str, str]:
    """uuid of everything a footprint carries (pads, texts, drawings) -> its reference."""
    out = {}
    for fp in board.footprints:
        for child in fp.node.children():
            uuid = child.value("uuid", "") or child.value("tstamp", "") or ""
            if uuid:
                out[str(uuid)] = fp.ref
    return out


def starved_pad(entry: dict, pads: Dict[str, object], board=None):
    """(pad, layer, uuid of the zone) of a `starved_thermal` finding, or (None, None, None). KiCad counts the spokes
    of ONE zone: a board may have two pours of a net on a layer (public_rp2040_minimal: two +3V3 zones on F.Cu, one
    joined solid, one with thermal reliefs), and a track that ends on the other one's fill is not counted."""
    layer = None
    found = _LAYER.search(str(entry.get("description", "")))
    if found:
        layer = found.group(1)
    pad, zone = None, None
    for item in entry.get("items") or []:
        described = str(item.get("description", ""))
        if described.startswith("Zone"):
            zone = str(item.get("uuid", "")) or None
            continue
        if pad is not None:
            continue
        pad = pads.get(str(item.get("uuid", "")))
        if pad is None and board is not None:
            named = _PAD.search(described)
            if named:
                try:
                    pad = board.pad(f"{named.group(3)}.{named.group(1)}")
                except Exception:
                    pad = None
        if pad is not None:
            on = re.search(r" on ([A-Za-z0-9_.]+)", described)
            if layer is None and on:
                layer = on.group(1)
    if pad is None:
        return None, None, None
    if layer is None or layer not in pad.copper_layers:
        layer = pad.copper_layers[0] if pad.copper_layers else None
    return pad, layer, zone


def part_of(board, entry: dict, moved: Iterable[str], reach: float = 1.5, owner_of: Optional[Dict[str, str]] = None) -> Optional[str]:
    """The part the run placed that a finding is about: the one that owns an item KiCad names, else the one with a
    pad or its courtyard within `reach` mm of the place KiCad names. None when no placed part is near."""
    moved = set(moved)
    owner_of = owner_of if owner_of is not None else owners(board)
    for item in entry.get("items") or []:
        ref = owner_of.get(str(item.get("uuid", "")))
        if ref in moved:
            return ref
    where = position_of(entry)
    if where is None:
        return None
    point = Point(where)
    best, best_distance = None, reach
    for fp in board.footprints:
        if fp.ref not in moved:
            continue
        distance = min([pad.polygon().distance(point) for pad in fp.pads] + [fp.courtyard().distance(point)])
        if distance < best_distance - 1e-9:
            best, best_distance = fp.ref, distance
    return best


class Spokes:
    """Manual spokes for the pads of one filled board (see the module text). `rules`: pcbx.designrules.Rules."""

    def __init__(self, filled_board, rules, classes: Optional[dict] = None, crystal_growth_mm: float = 0.2):
        """`classes`: classes.json of the run - its crystals are kept free of the copper of other nets (HR-SI-06: the
        courtyard of a crystal grown by `crystal_growth_mm`; the crystal's own nets and ground may pass)."""
        from ..route.exact import Exact
        self.board, self.rules = filled_board, rules
        self.exact = Exact(filled_board, rules)
        self.pads = pads_by_uuid(filled_board)
        self._fills: Dict[tuple, object] = {}
        self._net_pads = filled_board.net_pads()
        self.crystals: List[tuple] = []                       # (area, nets allowed inside)
        ground = set((classes or {}).get("ground_nets") or [])
        for entry in (classes or {}).get("crystals") or []:
            try:
                area = filled_board.fp(entry.get("ref")).courtyard()
            except Exception:
                area = None
            if area is not None and not area.is_empty:
                self.crystals.append((area.buffer(crystal_growth_mm), set(entry.get("nets") or []) | ground))

    # ------------------------------------------------------------------ the pour of a net on a layer
    def _zones(self, net: str, layer: str, zone: Optional[str] = None) -> List[object]:
        found = [entry for entry in self.board.copper_zones if entry.net == net and layer in entry.layers]
        named = [entry for entry in found if zone and str(entry.uuid) == str(zone)]
        return named or found

    def fill(self, net: str, layer: str, zone: Optional[str] = None):
        """The fill of the zone a finding names (`zone`: its uuid) - or of every zone of the net on the layer."""
        key = (net, layer, zone)
        if key not in self._fills:
            shapes = [entry.fill(layer) for entry in self._zones(net, layer, zone)]
            shapes = [shape for shape in shapes if shape is not None and not shape.is_empty]
            union = unary_union(shapes) if shapes else None
            if union is not None:
                shapely.prepare(union)
            self._fills[key] = union
        return self._fills[key]

    def gap(self, net: str, layer: str, zone: Optional[str] = None) -> float:
        gaps = [float(entry.thermal_gap) for entry in self._zones(net, layer, zone) if getattr(entry, "thermal_gap", None)]
        return max(gaps) if gaps else DEFAULT_GAP_MM

    def _on(self, fill, point: Pt, inset: float = 0.0) -> bool:
        if inset <= 0:
            return bool(shapely.intersects_xy(fill, point[0], point[1]))
        return bool(shapely.contains_properly(fill, Point(point).buffer(inset, 6)))

    # ------------------------------------------------------------------ one pad
    def width(self, pad, layer: str) -> float:
        limits = self.rules.for_net(pad.net, layer)
        least = max(float(limits.track_width_min or 0.0), float(self.rules.board.get("min_track_width") or 0.0))
        narrow = min(float(pad.w), float(pad.h))
        return round(max(least, min(float(limits.track_width or 0.2), narrow)), 4)

    def widths(self, pad, layer: str, zone: Optional[str] = None) -> List[float]:
        """The widths a manual spoke is tried at, the first first: at least as wide as the pour's own spokes where
        the pad allows it (ruling N-011c: judged with its pad, a manual spoke narrower than the spoke the pad lost
        leaves the pad less copper than it had) - and, where that does not fit, the track width of the net as before."""
        plain = self.width(pad, layer)
        bridges = [float(entry.thermal_bridge) for entry in self._zones(pad.net, layer, zone)
                   if getattr(entry, "thermal_bridge", None)]
        narrow = min(float(pad.w), float(pad.h))
        wide = round(max(plain, min(max(bridges), narrow)), 4) if bridges else plain
        return [wide] if abs(wide - plain) < 1e-6 else [wide, plain]

    def directions(self, pad) -> List[Tuple[Pt, float]]:
        """[(unit vector, half the pad along it)] - the four ways out along the pad's own axes."""
        ux = geom.rot(1.0, 0.0, pad.angle)
        uy = geom.rot(0.0, 1.0, pad.angle)
        half_x, half_y = float(pad.w) / 2.0, float(pad.h) / 2.0
        return [(ux, half_x), ((-ux[0], -ux[1]), half_x), (uy, half_y), ((-uy[0], -uy[1]), half_y)]

    def _clean(self, pieces: Sequence[dict]) -> bool:
        for piece in pieces:                                  # HR-SI-06: nothing of another net under a crystal
            line = LineString([piece["start"], piece["end"]]).buffer(piece["width"] / 2.0, 4)
            if any(piece["net"] not in allowed and line.intersects(area) for area, allowed in self.crystals):
                return False
        return not self.exact.check(list(pieces), limit=1)

    def _track(self, net: str, layer: str, start: Pt, end: Pt, width: float) -> dict:
        return {"kind": "track", "net": net, "layer": layer, "start": (round(start[0], 6), round(start[1], 6)),
                "end": (round(end[0], 6), round(end[1], 6)), "width": width}

    def mend(self, pad, layer: str, zone: Optional[str] = None, allow_along: bool = True,
             skip: Iterable[str] = ()) -> Optional[dict]:
        """A track that KiCad counts as one more spoke of `pad` on `layer` in the zone the finding names (`zone`: its
        uuid; None: any zone of the net) -> {"how": "to a pad" | "own spoke" | "along the pour's spoke",
        "to": name of the other pad | "", "pieces": [track candidates], "width": mm}; the pieces are ALSO put into
        the exact check of this object, so that the next pad is checked against them. `skip`: kinds (`how`) that are
        not tried - the judge refused one of that kind at this pad (a track from pad to pad of a supply net can be
        too thin for the current the judge gives it, HR-PWR-01; a stub that ends on the pour is a stub). The track is
        as wide as the pour's own spokes where the pad and the exact check allow it (N-011c), else as wide as a
        track of the net. None: no such track passes the exact check."""
        for width in self.widths(pad, layer, zone):
            found = self._mend(pad, layer, zone, allow_along, skip, width)
            if found is not None:
                found["width"] = width
                return found
        return None

    def _mend(self, pad, layer: str, zone: Optional[str], allow_along: bool, skip: Iterable[str],
              width: float) -> Optional[dict]:
        skip = set(skip)
        net = pad.net
        fill = self.fill(net, layer, zone) if net else None
        if fill is None:
            return None
        centre = (float(pad.pos[0]), float(pad.pos[1]))
        gap = self.gap(net, layer, zone)
        ways = self.directions(pad)

        def beyond(way, extra: float) -> Pt:
            (dx, dy), half = way
            return centre[0] + dx * (half + extra), centre[1] + dy * (half + extra)

        spoke_there = [self._on(fill, beyond(way, gap / 2.0)) for way in ways]
        found = None
        # 1. to a pad of the same net (a capacitor at its pin)
        others = []
        for other in self._net_pads.get(net, []):
            if other is pad or layer not in other.copper_layers:
                continue
            distance = math.hypot(other.pos[0] - centre[0], other.pos[1] - centre[1])
            if 1e-6 < distance <= NEIGHBOUR_REACH_MM:
                others.append((distance, other.name, other))
        others.sort(key=lambda entry: entry[:2])
        if "to a pad" in skip:
            others = []
        for _distance, _name, other in others[:NEIGHBOURS_TRIED]:
            end = (float(other.pos[0]), float(other.pos[1]))
            thin = round(max(min(width, min(float(other.w), float(other.h))), float(self.rules.board.get("min_track_width") or 0.0)), 4)
            # KiCad counts the track when the far end of the segment that LEAVES the pad lies on the fill: the other
            # pad's centre (straight), or a bend on the axis of one of the two pads, beyond its thermal gap
            bends = [beyond(way, gap + step) for way in ways for step in STEPS_MM]
            for (dx, dy), half in self.directions(other):
                bends += [(end[0] + dx * (half + gap + step), end[1] + dy * (half + gap + step)) for step in STEPS_MM]
            paths = []
            # straight: to the pad's centre, or onto one of ITS spokes (half way through its thermal gap) - the fill of
            # a pour leaves a pad with thermal reliefs out, its centre is on the fill only where the pad is joined solid
            ends = [end] + [(end[0] + dx * (half + gap / 2.0), end[1] + dy * (half + gap / 2.0))
                            for (dx, dy), half in self.directions(other)]
            for point in ends:
                if self._on(fill, point):
                    paths.append((math.hypot(point[0] - centre[0], point[1] - centre[1]),
                                  [self._track(net, layer, centre, point, thin)]))
            for bend in bends:
                first = (bend[0] - centre[0], bend[1] - centre[1])
                second = (end[0] - bend[0], end[1] - bend[1])
                if first[0] * second[0] + first[1] * second[1] < 0:        # no hairpin: the track does not turn back
                    continue
                if math.hypot(*first) < 0.05 or math.hypot(*second) < 0.05 or not self._on(fill, bend):
                    continue
                paths.append((math.hypot(*first) + math.hypot(*second),
                              [self._track(net, layer, centre, bend, thin), self._track(net, layer, bend, end, thin)]))
            paths.sort(key=lambda entry: entry[0])
            for _length, pieces in paths:
                if self._clean(pieces):
                    found = {"how": "to a pad", "to": other.name, "pieces": pieces}
                    break
            if found:
                break
        # 2. a spoke of its own, 3. along the spoke the pour has
        if found is None:
            for along in ((False, True) if allow_along else (False,)):
                if ("along the pour's spoke" if along else "own spoke") in skip:
                    continue
                for way, there in zip(ways, spoke_there):
                    if there != along:
                        continue
                    reaches = [(gap + step, width / 2.0) for step in STEPS_MM]
                    if along:                                 # on the spoke itself, inside the gap, when nothing beyond it is free
                        reaches += [(gap * share, 0.0) for share in IN_GAP]
                    for reach, inset in reaches:
                        end = beyond(way, reach)
                        if not self._on(fill, end, inset=inset):
                            continue
                        pieces = [self._track(net, layer, centre, end, width)]
                        if self._clean(pieces):
                            found = {"how": "along the pour's spoke" if along else "own spoke", "to": "", "pieces": pieces}
                            break
                    if found:
                        break
                if found:
                    break
        if found is not None:
            for piece in found["pieces"]:                     # the next pad is checked against what this one got
                self.exact.add(_Laid(piece))
        return found


class _Laid:
    """A candidate as the exact check takes copper that stands (pcbx.route.exact.Exact.add reads these fields)."""

    def __init__(self, piece: dict):
        self.net, self.layer, self.width = piece["net"], piece["layer"], piece["width"]
        self.start, self.end = tuple(piece["start"]), tuple(piece["end"])
        self.uuid = f"mend-{id(self):x}"
        self.kind, self.mid, self.locked = "segment", None, False

    @property
    def points(self):
        return [self.start, self.end]
