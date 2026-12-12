"""
pcbx.fanout.decide - where an inward fan-out fits: the decision per package, calculated from the footprint's own pads
(F3-1, task B-301; knowledge/research/fanout.md section 3; swarm/INTERFACES.md B.1; decision D-018).

    shape = describe(pads)                              the package as its pads show it - no board, no rules
    row = decide(pads, via=(0.45, 0.2), clearance=0.1, stub=0.15, web=0.1, in_pad=False, smallest=None)
    places = sites(pads, row)                           the via sites of that row's pattern, in the footprint's frame
    rows = table(board, rules, in_pad=None, context=None, classes=None, design=None)      every IC of a board

`pads`: the pads of ONE footprint in the footprint's own frame - [{"n", "kind": smd | thru_hole | ..., "x", "y",
"angle", "w", "h", "layers": [...], "net"}] (`pads_of(footprint)` makes them from a pcbx.board.Footprint), any
rotation of the part, either side: nothing here looks at the board.

THE PACKAGE (`describe`): the pads with copper, without the exposed pad(s) - a pad of at least `fanout.exposed_factor`
times the usual pad's area inside the ring, or the ONLY pad inside the ring where it has half that factor (a UDFN-4
of 1 x 1 mm: 0.48 x 0.48 mm against lands of 0.40 x 0.25 mm) - are the RING. All of them on two opposite edges of their box: `two_row`
(SOIC, TSSOP, SON); on all four: `quad` (QFP, QFN); with pads inside the box: `array` (BGA, LGA); anything else, and
a part of through-hole pins (the pin is the via): `other`. Pitch p, pad width b along its side and length across it,
the free room under the body between the inner pad ends.

THE NUMBERS (`decide`), with the via diameter d, clearance c, stub width w and the pad-to-via web of the fab
(depths and setbacks rounded UP to 0.001 mm, so that what is laid keeps its distance on KiCad's grid):
    rows            k = ceil((d + c) / p)                   via rows needed: two vias of one row are k pitches apart
    stub passes     p >= c + (w + d) / 2                    a stub gets between its neighbours' vias - else the fab's
                                                            smallest via is tried, else nothing fits
    row_depth_mm    t = sqrt(max(0, (d + c)^2 - p^2))       depth between two rows
    setback_mm      e = sqrt(max(0, (d/2 + c)^2 - (p - b/2)^2)), and at least d/2 + web where a via may not stand in
                                                            its pad: the first row, from the pad's inner end
    band_mm         B = e + (k - 1) t + d/2                 depth of the via band
    it fits         two rows: free width >= 2 B + c;  four sides: both free sides >= 2 B + c;
                    beside an exposed pad: the room between the pad and the inner pad ends >= B + c on the sides
                    that carry pins
    vias_fit        the pattern is LAID in the footprint's frame (`sites`): going round the ring, pin i of a side
                    takes row i mod k, its via straight inward of its pad, e + (i mod k) t from the line where the
                    pads of its side end; a site counts when it keeps d/2 + c from every other pad and d + c from
                    the sites before it (the first row first). `sites_per_side` is the smallest count of a side:
                    in a corner two sides can meet.
    channels_left   floor((k p - d - c) / (w + c))          tracks that pass between two vias of a row (inner layers)
    an array        a dog-bone via between four balls fits when p / sqrt(2) >= d/2 + land/2 + c

THE VERDICT: `inward` (the pins can have their vias under the body), `inward_via_in_pad` (only with the first row in
the pads - the board's profile has to allow via-in-pad), `exposed_pad` (the room beside the exposed pad takes no
via: ground pins run into the pad, whose own vias are the way to the plane; the others leave outward or in their
pads), `dog_bone`, `outward` (v1's escape) - each with its reason in numbers.

    row = {"footprint", "package", "pins", "pitch_mm", "pad_mm": [b, l], "free_mm": [w, h], "exposed_pad": {"w", "h",
           "pads", "vias", "nets", "beside_mm"} | None, "via": {"diameter_mm", "drill_mm", "clearance_mm", "smallest":
           bool}, "stub_mm", "web_mm", "rows", "stub_passes", "row_depth_mm", "setback_mm", "band_mm", "needs_mm",
           "sites_per_side", "vias_fit", "pins_per_side", "channels_left", "verdict", "reason"}
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from .. import params
from . import values  # noqa: F401 - the numbers of this package are declared there

EPS = 1e-9
TOUCH = 1e-6                  # mm: two distances are the same within a nanometre (KiCad's grid)
VERDICTS = ("inward", "inward_via_in_pad", "exposed_pad", "dog_bone", "outward")
PACKAGES = ("two_row", "quad", "array", "other")
INWARD = {"left": (1.0, 0.0), "right": (-1.0, 0.0), "top": (0.0, 1.0), "bottom": (0.0, -1.0)}
RING = (("left", "y", False), ("bottom", "x", False), ("right", "y", True), ("top", "x", True))


def pads_of(footprint) -> List[dict]:
    """The pads of a pcbx.board.Footprint in the footprint's own frame, as `describe` and `decide` take them. A pad is
    read by its COPPER: where the copper is not the pad's own rectangle round its position - a custom pad (its anchor
    is a small shape inside the copper) or a pad whose copper is set off from its position - the place and the size
    are those of the copper's box in the footprint's frame (the CHECKER's finding of 2026-12-07: a UDFN-4 with custom
    pads was read as two rows top and bottom by its anchors; its copper makes two columns left and right)."""
    from .. import geom
    out = []
    for pad in footprint.pads:
        x, y, angle, width, height = float(pad.lx), float(pad.ly), float(pad.langle or 0.0), float(pad.w), float(pad.h)
        offset = tuple(getattr(pad, "offset", None) or (0.0, 0.0))
        if getattr(pad, "shape", "") == "custom" or any(abs(float(value)) > 1e-9 for value in offset):
            copper = geom.place(pad.local_shape(), x, y, angle)
            if not copper.is_empty:
                x0, y0, x1, y1 = copper.bounds
                x, y, angle = round((x0 + x1) / 2.0, 6), round((y0 + y1) / 2.0, 6), 0.0
                width, height = round(x1 - x0, 6), round(y1 - y0, 6)
        out.append({"n": str(pad.number or ""), "kind": pad.kind, "x": x, "y": y, "angle": angle, "w": width, "h": height,
                    "layers": [layer for layer in pad.layers if layer.endswith(".Cu")], "net": pad.net or ""})
    return out


def _size(pad: dict) -> Tuple[float, float]:
    """(extent along x, extent along y) of a pad in the footprint's frame."""
    turned = abs((float(pad.get("angle") or 0.0) % 180.0) - 90.0) < 1.0
    return (float(pad["h"]), float(pad["w"])) if turned else (float(pad["w"]), float(pad["h"]))


def _gap(x: float, y: float, pad: dict) -> float:
    """Distance from a point to the copper box of a pad (0 inside it)."""
    along_x, along_y = _size(pad)
    return math.hypot(max(abs(x - pad["x"]) - along_x / 2.0, 0.0), max(abs(y - pad["y"]) - along_y / 2.0, 0.0))


def _median(numbers: Sequence[float]) -> float:
    ordered = sorted(numbers)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2.0


def _pitch(coordinates: Sequence[float]) -> Optional[float]:
    """The usual distance between neighbours on a line (None: fewer than two places)."""
    ordered = sorted(set(round(value, 4) for value in coordinates))
    steps = [b - a for a, b in zip(ordered, ordered[1:]) if b - a > 1e-3]
    return round(_median(steps), 4) if steps else None


def _up(value: float) -> float:
    """A length rounded UP to 0.001 mm: what is laid with it keeps its distance on KiCad's grid."""
    return 0.0 if value < TOUCH else math.ceil(value * 1000.0 - 1e-6) / 1000.0


def describe(pads: Sequence[dict], exposed_factor: float = 4.0) -> dict:
    """The package as its pads show it (module text): {"package", "pins", "pitch_mm", "pad_mm": [b, l], "free_mm":
    [w, h], "exposed_pad": {"w", "h", "pads", "vias", "nets", "beside_mm"} | None, "pins_per_side": {...}, "land_mm"
    (an array), "why"} - and, for the calculation that follows, the keys that begin with `_`: `_sides` {side: [pad]},
    `_inner` (x0, y0, x1, y1: the box of the free room - where the pads of each side end), `_copper` (every pad with
    copper: what a via has to keep away from), `_exposed` (the exposed pads), `_beside` (the room on each side that
    carries pins, between the exposed pad and that box).

    A pad is ON A SIDE when its centre lies within half its own extent of the outermost centre line (the pads of a
    side need not be equally long: SOT-666); a pad in a corner belongs to the side it points into."""
    copper = [pad for pad in pads if pad.get("layers") and pad.get("kind") in ("smd", "connect")]
    through = [pad for pad in pads if pad.get("kind") == "thru_hole"]
    base = {"package": "other", "pins": len(copper), "pitch_mm": None, "pad_mm": None, "free_mm": None, "exposed_pad": None,
            "pins_per_side": {}, "land_mm": None, "why": "", "_sides": {}, "_inner": None, "_beside": None, "_exposed": [],
            "_copper": [pad for pad in pads if pad.get("layers")]}
    if len(through) > len(copper):
        return {**base, "pins": len(through), "why": "through-hole pins: the pin is the via, nothing to fan out"}
    if len(copper) < 4:
        return {**base, "why": "fewer than four surface pads"}
    usual = _median([_size(pad)[0] * _size(pad)[1] for pad in copper])
    xs, ys = [pad["x"] for pad in copper], [pad["y"] for pad in copper]
    inner = [pad for pad in copper if min(xs) < pad["x"] < max(xs) and min(ys) < pad["y"] < max(ys)]
    big = [pad for pad in inner if _size(pad)[0] * _size(pad)[1] >= exposed_factor * usual - EPS]
    if not big and len(inner) == 1 and _size(inner[0])[0] * _size(inner[0])[1] >= exposed_factor / 2.0 * usual - EPS:
        big = inner                                       # the only pad inside the ring of a small package: its exposed pad
    ring = [pad for pad in copper if not any(pad is other for other in big)]
    exposed, box = None, None
    if big:
        box = (min(pad["x"] - _size(pad)[0] / 2.0 for pad in big), min(pad["y"] - _size(pad)[1] / 2.0 for pad in big),
               max(pad["x"] + _size(pad)[0] / 2.0 for pad in big), max(pad["y"] + _size(pad)[1] / 2.0 for pad in big))
        within = [pad for pad in through if box[0] - EPS <= pad["x"] <= box[2] + EPS and box[1] - EPS <= pad["y"] <= box[3] + EPS]
        exposed = {"w": round(box[2] - box[0], 4), "h": round(box[3] - box[1], 4), "pads": len(big), "vias": len(within),
                   "nets": sorted({pad.get("net") or "" for pad in big}), "beside_mm": None}
    base.update(pins=len(ring), exposed_pad=exposed, _exposed=big)
    if len(ring) < 4:
        return {**base, "why": "fewer than four pads beside the exposed pad"}
    x0, x1 = min(pad["x"] for pad in ring), max(pad["x"] for pad in ring)
    y0, y1 = min(pad["y"] for pad in ring), max(pad["y"] for pad in ring)
    if min(x1 - x0, y1 - y0) <= 0.02 * max(x1 - x0, y1 - y0):
        return {**base, "why": "one row of pads: no ring to fan out under"}
    sides: Dict[str, List[dict]] = {"left": [], "right": [], "top": [], "bottom": []}
    inside = []
    for pad in ring:
        along_x, along_y = _size(pad)
        columns = [name for name, edge in (("left", x0), ("right", x1)) if abs(pad["x"] - edge) <= along_x / 2.0 + EPS]
        lines = [name for name, edge in (("top", y0), ("bottom", y1)) if abs(pad["y"] - edge) <= along_y / 2.0 + EPS]
        if len(columns) > 1 or len(lines) > 1:
            return {**base, "why": "a pad as wide as the whole ring: no ring to fan out under"}
        if columns and lines:                              # a pad in a corner belongs to the side it points into
            if along_x >= along_y:
                lines = []
            else:
                columns = []
        if columns:
            sides[columns[0]].append(pad)
        elif lines:
            sides[lines[0]].append(pad)
        else:
            inside.append(pad)
    if inside:
        aspect = _median([max(_size(pad)) / max(min(_size(pad)), 1e-6) for pad in ring])
        columns, rows = len({round(pad["x"], 2) for pad in ring}), len({round(pad["y"], 2) for pad in ring})
        if aspect <= 1.5 and columns >= 3 and rows >= 3:
            pitch = _pitch([pad["x"] for pad in ring]) or _pitch([pad["y"] for pad in ring])
            land = round(_median([min(_size(pad)) for pad in ring]), 4)
            return {**base, "package": "array", "pitch_mm": pitch, "pad_mm": [land, land], "land_mm": land,
                    "free_mm": [round(x1 - x0, 4), round(y1 - y0, 4)],
                    "pins_per_side": {"columns": columns, "rows": rows}, "why": f"{columns} x {rows} places of an array"}
        return {**base, "why": "pads inside the ring that are no array"}

    def beside(inner: Tuple[float, float, float, float], names: Sequence[str]) -> Optional[List[float]]:
        """The room between the exposed pad and the inner pad ends, on the sides that carry pins."""
        if box is None:
            return None
        rooms = {"left": box[0] - inner[0], "top": box[1] - inner[1], "right": inner[2] - box[2], "bottom": inner[3] - box[3]}
        exposed["beside_mm"] = round(min(rooms[name] for name in names), 4)
        return [rooms[name] for name in names]

    def ends(name: str) -> float:
        """Where the pads of a side end: the edge of the free room on that side."""
        members = sides[name]
        if name == "left":
            return max(pad["x"] + _size(pad)[0] / 2.0 for pad in members)
        if name == "right":
            return min(pad["x"] - _size(pad)[0] / 2.0 for pad in members)
        if name == "top":
            return max(pad["y"] + _size(pad)[1] / 2.0 for pad in members)
        return min(pad["y"] - _size(pad)[1] / 2.0 for pad in members)

    counts = {name: len(members) for name, members in sides.items()}
    upright = bool(counts["left"] and counts["right"]) and counts["left"] + counts["right"] == len(ring)
    lying = bool(counts["top"] and counts["bottom"]) and counts["top"] + counts["bottom"] == len(ring)
    if upright or lying:                                    # two rows: the pins leave to the left and right (upright) or up and down
        first, second = ("left", "right") if upright else ("top", "bottom")
        members = sides[first] + sides[second]
        along, across = (1, 0) if upright else (0, 1)
        b = _median([_size(pad)[along] for pad in members])
        length = _median([_size(pad)[across] for pad in members])
        key = "y" if upright else "x"
        pitch = _pitch([pad[key] for pad in sides[first]]) or _pitch([pad[key] for pad in sides[second]])
        low = min(pad[key] - _size(pad)[along] / 2.0 for pad in members)
        high = max(pad[key] + _size(pad)[along] / 2.0 for pad in members)
        if upright:
            inner = (ends("left"), low, ends("right"), high)
            free = [round(inner[2] - inner[0], 4), round(inner[3] - inner[1], 4)]
        else:
            inner = (low, ends("top"), high, ends("bottom"))
            free = [round(inner[3] - inner[1], 4), round(inner[2] - inner[0], 4)]
        return {**base, "package": "two_row", "pitch_mm": pitch, "pad_mm": [round(b, 4), round(length, 4)], "free_mm": free,
                "pins_per_side": {first: counts[first], second: counts[second]},
                "_sides": {first: sides[first], second: sides[second]}, "_inner": inner,
                "_beside": beside(inner, (first, second)), "why": f"two rows of {counts[first]} and {counts[second]} pads"}
    if min(counts.values()) >= 1:
        b = _median([_size(pad)[1] for pad in sides["left"] + sides["right"]] + [_size(pad)[0] for pad in sides["top"] + sides["bottom"]])
        length = _median([_size(pad)[0] for pad in sides["left"] + sides["right"]] + [_size(pad)[1] for pad in sides["top"] + sides["bottom"]])
        pitches = [_pitch([pad["y"] for pad in sides["left"]]), _pitch([pad["y"] for pad in sides["right"]]),
                   _pitch([pad["x"] for pad in sides["top"]]), _pitch([pad["x"] for pad in sides["bottom"]])]
        pitches = [value for value in pitches if value]
        inner = (ends("left"), ends("top"), ends("right"), ends("bottom"))
        return {**base, "package": "quad", "pitch_mm": min(pitches) if pitches else None,
                "pad_mm": [round(b, 4), round(length, 4)],
                "free_mm": [round(inner[2] - inner[0], 4), round(inner[3] - inner[1], 4)], "pins_per_side": counts,
                "_sides": sides, "_inner": inner, "_beside": beside(inner, ("left", "right", "top", "bottom")),
                "why": "pads on all four sides"}
    return {**base, "why": "pads on three sides or without order"}


def _numbers(pitch: float, b: float, d: float, c: float, w: float, web: float) -> dict:
    """The numbers of the module text for one via size."""
    rows = max(1, int(math.ceil((d + c) / pitch - EPS)))
    depth = _up(math.sqrt(max(0.0, (d + c) ** 2 - pitch ** 2)))
    in_pad = _up(math.sqrt(max(0.0, (d / 2.0 + c) ** 2 - (pitch - b / 2.0) ** 2)))
    beside = max(in_pad, _up(d / 2.0 + web))
    return {"rows": rows, "stub_passes": pitch >= c + (w + d) / 2.0 - EPS, "row_depth": depth,
            "setback_in_pad": in_pad, "setback": beside, "band_in_pad": in_pad + (rows - 1) * depth + d / 2.0,
            "band": beside + (rows - 1) * depth + d / 2.0,
            "channels": max(0, int(math.floor((rows * pitch - d - c) / (w + c) + EPS)))}


def _pattern(shape: dict, d: float, c: float, setback: float, depth: float, rows: int, order: Dict[int, int]) -> List[dict]:
    """The via sites of the staggered rows, laid in the footprint's frame (module text, `vias_fit`): one per pin of
    the ring, in ring order - {"pad", "index", "net", "side", "row", "at": [x, y], "ok", "why"}. `order`: id of a pad's
    dict -> its place in the list of pads the caller gave (`index`: which pad of the footprint the site belongs to)."""
    found = []
    inner = shape["_inner"]
    edge = {"left": inner[0], "top": inner[1], "right": inner[2], "bottom": inner[3]}
    for name, key, backwards in RING:
        members = sorted(shape["_sides"].get(name) or [], key=lambda pad: pad[key], reverse=backwards)
        for index, pad in enumerate(members):
            ux, uy = INWARD[name]
            row = index % rows
            reach = setback + row * depth                       # from the line where the pads of this side end
            at = [edge[name] + ux * reach, pad["y"]] if ux else [pad["x"], edge[name] + uy * reach]
            found.append({"pad": str(pad.get("n", "")), "index": order.get(id(pad), -1), "net": pad.get("net") or "", "side": name,
                          "row": row, "at": at, "ok": True, "why": "", "_own": pad, "_turn": len(found)})
    taken: List[dict] = []
    for site in sorted(found, key=lambda site: (site["row"], site["_turn"])):
        x, y = site["at"]
        pad = next((pad for pad in shape["_copper"] if pad is not site["_own"] and _gap(x, y, pad) < d / 2.0 + c - TOUCH), None)
        if pad is not None:
            site.update(ok=False, why=f"{_gap(x, y, pad):.3f} mm from pad {pad.get('n', '')}: {d / 2.0 + c:.3f} mm needed")
            continue
        other = next((other for other in taken if math.hypot(x - other["at"][0], y - other["at"][1]) < d + c - TOUCH), None)
        if other is not None:
            between = math.hypot(x - other["at"][0], y - other["at"][1])
            site.update(ok=False, why=f"{between:.3f} mm from the via of pad {other['pad']}: {d + c:.3f} mm needed")
            continue
        taken.append(site)
    for site in found:
        del site["_own"], site["_turn"]
        site["at"] = [round(site["at"][0], 6), round(site["at"][1], 6)]      # KiCad's grid: a nanometre
    return found


def decide(pads: Sequence[dict], via: Tuple[float, float] = (0.45, 0.2), clearance: float = 0.1, stub: float = 0.15,
           web: float = 0.1, in_pad: bool = False, smallest: Optional[Tuple[float, float]] = None, name: str = "",
           exposed_factor: float = 4.0) -> dict:
    """The row of the decision table for one footprint (module text). `via` / `smallest`: (diameter, drill) of the
    via the board lays and of the smallest one its rules and fab allow (tried where a stub does not pass);
    `clearance`: copper to copper; `stub`: the width of a pin's stub; `web`: the least distance between a pad and a
    via that is not in it; `in_pad`: the board's profile allows a via in a pad."""
    return _decide(pads, via, clearance, stub, web, in_pad, smallest, name, exposed_factor)[0]


def sites(pads: Sequence[dict], row: dict, exposed_factor: float = 4.0) -> List[dict]:
    """The via sites of a row's pattern in the footprint's own frame: one per pin of the ring, in ring order -
    [{"pad": number, "index": its place in `pads`, "net", "side": left | bottom | right | top, "row", "at": [x, y],
    "ok": bool, "why"}]. `row`: what `decide` gave for these pads; [] where its verdict is not `inward` or
    `inward_via_in_pad`. The site of a pin lies straight inward of its pad; `ok` is False where the plain pattern
    has no room for it (a corner): that pin needs a place of its own."""
    if row.get("verdict") not in ("inward", "inward_via_in_pad"):
        return []
    found = _decide(pads, (row["via"]["diameter_mm"], row["via"]["drill_mm"]), row["via"]["clearance_mm"], row["stub_mm"],
                    row["web_mm"], row["verdict"] == "inward_via_in_pad", None, row.get("footprint", ""), exposed_factor)[1]
    return found


def _decide(pads, via, clearance, stub, web, in_pad, smallest, name, exposed_factor) -> Tuple[dict, List[dict]]:
    """-> (the row, the sites of its pattern)."""
    shape = describe(pads, exposed_factor)
    d, drill = float(via[0]), float(via[1])
    c, w, web = float(clearance), float(stub), float(web)
    row = {"footprint": name, "package": shape["package"], "pins": shape["pins"], "pitch_mm": shape["pitch_mm"],
           "pad_mm": shape["pad_mm"], "free_mm": shape["free_mm"], "exposed_pad": shape["exposed_pad"],
           "via": {"diameter_mm": d, "drill_mm": drill, "clearance_mm": c, "smallest": False}, "stub_mm": w, "web_mm": web,
           "rows": None, "stub_passes": None, "row_depth_mm": None, "setback_mm": None, "band_mm": None, "needs_mm": None,
           "sites_per_side": None, "vias_fit": 0, "pins_per_side": shape["pins_per_side"], "channels_left": None,
           "verdict": "outward", "reason": shape["why"]}
    pitch = shape["pitch_mm"]
    if shape["package"] == "other" or not pitch:
        row["reason"] = f"{shape['why'] or 'no pitch can be read from the pads'}: v1's escape outward"
        return row, []
    tried = [(d, drill, False)] + ([(float(smallest[0]), float(smallest[1]), True)] if smallest and smallest[0] < d - EPS else [])
    if shape["package"] == "array":
        land = float(shape["land_mm"])
        diagonal = pitch / math.sqrt(2.0)
        for size, hole, small in tried:
            need = size / 2.0 + land / 2.0 + c
            if diagonal >= need - EPS:
                row["via"].update(diameter_mm=size, drill_mm=hole, smallest=small)
                row.update(verdict="dog_bone", rows=1, band_mm=round(size, 4), needs_mm=round(need, 4), vias_fit=shape["pins"],
                           channels_left=max(0, int(math.floor((pitch - size - c) / (w + c) + EPS))),
                           reason=f"a dog-bone via of {size:g} mm fits between four lands: {diagonal:.3f} mm from a land's centre to "
                                  f"the middle of four, {need:.3f} mm needed (half the via, half the {land:g} mm land, {c:g} mm clear)"
                                  + ("; with the smallest via of the board's rules" if small else ""))
                return row, []
        need = tried[-1][0] / 2.0 + land / 2.0 + c
        row.update(needs_mm=round(need, 4))
        if in_pad:
            row.update(verdict="inward_via_in_pad", rows=1, vias_fit=shape["pins"],
                       reason=f"no via fits between four lands ({diagonal:.3f} mm, {need:.3f} mm needed): only a via in the land - "
                              f"the board's profile allows it")
        else:
            row["reason"] = (f"no via fits between four lands at {pitch:g} mm pitch ({diagonal:.3f} mm, {need:.3f} mm needed) and the "
                             f"board's profile allows no via in a pad: the outer rows leave on the surface, the rest needs a smaller via")
        return row, []
    b = float(shape["pad_mm"][0])
    free = shape["free_mm"]
    across = [free[0]] if shape["package"] == "two_row" else [free[0], free[1]]
    beside = shape["_beside"]
    chosen = None
    for size, hole, small in tried:
        numbers = _numbers(pitch, b, size, c, w, web)
        chosen = (size, hole, small, numbers)
        if numbers["stub_passes"]:
            break
    size, hole, small, numbers = chosen
    row["via"].update(diameter_mm=size, drill_mm=hole, smallest=small)
    row.update(rows=numbers["rows"], stub_passes=numbers["stub_passes"], row_depth_mm=round(numbers["row_depth"], 4),
               channels_left=numbers["channels"])
    if not numbers["stub_passes"]:
        row.update(setback_mm=round(numbers["setback"], 4), band_mm=round(numbers["band"], 4),
                   reason=f"a {w:g} mm stub does not pass between its neighbours' vias at {pitch:g} mm pitch: "
                          f"{c + (w + size) / 2.0:.3f} mm needed for a {size:g} mm via" + (" (the smallest of the board's rules)" if small else "")
                          + ": v1's escape outward")
        return row, []

    def fits(band: float) -> bool:
        if beside is not None:
            return all(room >= band + c - EPS for room in beside)
        return all(room >= 2.0 * band + c - EPS for room in across)

    def said(band: float, setback: float) -> str:
        rows = numbers["rows"]
        text = (f"{rows} via row{'s' if rows > 1 else ''} of {size:g} mm vias" + (f" {numbers['row_depth']:.2f} mm apart" if rows > 1 else "")
                + f", the first {setback:.2f} mm from the pads' inner ends: a band of {band:.2f} mm on each side")
        if beside is not None:
            return text + f"; beside the exposed pad there are {min(beside):.2f} mm, {band + c:.2f} mm needed"
        return text + f"; the free room under the body is {min(across):.2f} mm, {2.0 * band + c:.2f} mm needed"
    tail = (f"; {numbers['channels']} track{'s' if numbers['channels'] != 1 else ''} pass between two vias of a row"
            + ("; with the smallest via of the board's rules" if small else ""))
    if fits(numbers["band"]):
        band, setback, verdict = numbers["band"], numbers["setback"], "inward"
        reason = "fits inward: " + said(band, setback) + tail
    elif in_pad and fits(numbers["band_in_pad"]):
        band, setback, verdict = numbers["band_in_pad"], numbers["setback_in_pad"], "inward_via_in_pad"
        reason = "fits inward only with the first row in the pads (the board's profile allows via-in-pad): " + said(band, setback) + tail
    elif beside is not None:
        band, setback, verdict = numbers["band"], numbers["setback"], "exposed_pad"
        reason = ("no via fits beside the exposed pad: " + said(band, setback) + " - ground pins run into the pad, whose own vias are "
                  "the way to the plane; the other pins leave outward" + (" or in their own pads" if in_pad else ""))
    else:
        band, setback, verdict = numbers["band"], numbers["setback"], "outward"
        reason = "does not fit inward: " + said(band, setback) + ": v1's escape outward"
    found: List[dict] = []
    least, fit = None, 0
    if verdict in ("inward", "inward_via_in_pad"):
        found = _pattern(shape, size, c, setback, numbers["row_depth"], numbers["rows"],
                         {id(pad): number for number, pad in enumerate(pads)})
        per_side: Dict[str, int] = {}
        for site in found:
            per_side[site["side"]] = per_side.get(site["side"], 0) + (1 if site["ok"] else 0)
        least, fit = (min(per_side.values()) if per_side else 0), sum(per_side.values())
        if fit < len(found):
            reason += (f"; {fit} of {len(found)} pins have their site in this pattern - the other {len(found) - fit} "
                       f"(where two sides meet) need a place of their own")
    need = band + c if beside is not None else 2.0 * band + c
    row.update(setback_mm=round(setback, 4), band_mm=round(band, 4), needs_mm=round(need, 4), sites_per_side=least,
               vias_fit=fit, verdict=verdict, reason=reason)
    return row, found


def _usual(numbers: Sequence) -> Optional[object]:
    """The value most pins have (the larger one among equals)."""
    counted: Dict[object, int] = {}
    for value in numbers:
        counted[value] = counted.get(value, 0) + 1
    return max(counted, key=lambda value: (counted[value], value)) if counted else None


def inputs_for(footprint, rules: Optional[dict], layer: str, context=None, design=None) -> dict:
    """The via, clearance and stub width a footprint's fan-out is calculated with: what MOST of its connected pins
    have - by rules.json (the net's via, its smallest via, its clearance, the least width of any copper of the net on
    the footprint's own layer); for a net rules.json does not have, by the project's own rules where `design` (the
    pcbx.designrules.Rules of the board) is given; where neither knows any of its nets, the registry's defaults.
    -> {"via", "smallest", "clearance", "stub", "web", "from"}"""
    if context is None:
        context = params.Context(rules=rules)
    known = (rules or {}).get("nets") or {}
    web = float(params.resolve("fanout.pad_web", context).value)
    found, by_rules = [], 0
    for pad in footprint.pads:
        if not pad.net:
            continue
        entry = known.get(pad.net)
        if entry:
            small = entry["via"].get("smallest")
            found.append(((float(entry["via"]["diameter"]), float(entry["via"]["drill"])),
                          (float(small["diameter"]), float(small["drill"])) if small else None,
                          float(entry.get("clearance_mm") or 0.0),
                          float((entry.get("stub_width_mm") or entry.get("width_mm") or {}).get(layer) or 0.0)))
            by_rules += 1
        elif design is not None:
            own, here = design.for_net(pad.net), design.for_net(pad.net, layer)
            ring = float(design.board.get("min_via_annular_width") or 0.0)
            drill = float(own.via_drill or 0.0)
            found.append(((max(float(own.via_diameter or 0.0), round(drill + 2.0 * ring, 4)), drill), None,
                          float(own.clearance or 0.0), float(here.track_width_min or here.track_width or 0.0)))
    if not found:
        return {"via": (float(params.resolve("fanout.via_diameter", context).value), float(params.resolve("fanout.via_drill", context).value)),
                "smallest": None, "clearance": float(params.resolve("fanout.clearance", context).value),
                "stub": float(params.resolve("fanout.stub_width", context).value), "web": web,
                "from": "the registry's defaults: rules.json has none of the part's nets"}
    via = _usual([entry[0] for entry in found])
    small = _usual([entry[1] for entry in found if entry[1]])
    clearance = _usual([entry[2] for entry in found])
    stub = _usual([entry[3] for entry in found])
    said = (f"rules.json: what most of the part's {len(found)} connected pins have" if by_rules == len(found) else
            f"the project's own rules for {len(found) - by_rules} of the part's {len(found)} connected pins (rules.json has the "
            f"others): what most of them have")
    return {"via": via, "smallest": small, "clearance": clearance or float(params.resolve("fanout.clearance", context).value),
            "stub": stub or float(params.resolve("fanout.stub_width", context).value), "web": web, "from": said}


def allows_in_pad(rules: Optional[dict] = None, profile: Optional[str] = None, project=None) -> bool:
    """Whether a via may stand in a pad. THE OWNER'S WORD FOR THE BOARD FIRST, where `project` is given:
    `manufacturing: {via_in_pad: true}` of knowledge/boards/<stem>.yaml or <stem>.pcbx.yaml (the owner's H743 says
    so; read as v1's route stage reads it - pcbx.route.tabs.plain: only a plain `true`, the word `tabs` is no via
    in any pad). Else `design_min.via_in_pad` of the manufacturing profile (knowledge/preferences.yaml
    manufacturing.profiles) - the owner's profile for the board, the profile named, the one of the rules, the default."""
    from .. import knowledge
    manufacturing = knowledge.load().pref["manufacturing"]
    if project is not None:
        from .. import classify
        from ..route import tabs
        owner = classify.user_file(project)[0].get("manufacturing")
        if isinstance(owner, dict):
            if tabs.plain(owner):
                return True
            profile = owner.get("profile") or profile
    name = profile or (rules or {}).get("profile") or manufacturing.get("default_profile")
    entry = (manufacturing.get("profiles") or {}).get(name) or {}
    return bool((entry.get("design_min") or {}).get("via_in_pad", False))


def _is_ic(classes: Optional[dict], ref: str, surface: int, least: int) -> Tuple[bool, Optional[str]]:
    """(does the footprint get a row?, its part class). With v1's classification (classes.json `parts`): the parts it
    calls an IC - a class of pcbx.classify.IC_PARTS, or an unknown part of five pads and more, or a `switch` of five
    pads and more whose REFERENCE says integrated circuit (U.., IC..): v1 gives an analog or RF switch IC the class of
    a push button - a USB switch in a 10-TQFN, an RF switch of 6 or 15 pads (the CHECKER's finding of 2026-12-07) -
    while a DIP switch of sixteen pads is SW..; a footprint the schematic does not know, and every footprint where no
    classification is given: `least` surface pads and more."""
    part = ((classes or {}).get("parts") or {}).get(ref)
    if part is None:
        return surface >= least, None
    from ..classify import IC_PARTS
    kind = part.get("class")
    switch_ic = kind == "switch" and str(ref).upper().startswith(("U", "IC"))
    return (kind in IC_PARTS or ((kind == "unknown" or switch_ic) and surface >= 5)) and surface >= 4, kind


def table(board, rules: Optional[dict] = None, in_pad: Optional[bool] = None, context=None,
          classes: Optional[dict] = None, design=None) -> List[dict]:
    """The decision table of a board: one row per IC footprint, sorted by reference - `decide` with the numbers of
    `inputs_for`, and `ref`, `side`, `part_class`, `inputs_from` beside them. WHICH footprints: with `classes` (v1's
    classification) the parts it calls an IC (`_is_ic`: a connector, a transistor or a passive network gets no row);
    without it every footprint of at least `fanout.min_pads` surface pads. `in_pad`: None = what the manufacturing
    profile of the rules says (`allows_in_pad`). `design`: the board's pcbx.designrules.Rules, asked for the nets
    rules.json does not have."""
    if context is None:
        context = params.Context(board=board, rules=rules, classes=classes)
    if in_pad is None:
        in_pad = allows_in_pad(rules)
    least = int(params.resolve("fanout.min_pads", context).value)
    factor = float(params.resolve("fanout.exposed_factor", context).value)
    rows = []
    for footprint in board.footprints:
        pads = pads_of(footprint)
        surface = sum(1 for pad in pads if pad["layers"] and pad["kind"] in ("smd", "connect"))
        wanted, kind = _is_ic(classes, footprint.ref, surface, least)
        if not wanted:
            continue
        layer = next((pad["layers"][0] for pad in pads if pad["layers"]), board.copper_layers[0])
        if footprint.mirror:
            layer = board.flip_layer(layer)
        numbers = inputs_for(footprint, rules, layer, context, design)
        row = decide(pads, via=numbers["via"], clearance=numbers["clearance"], stub=numbers["stub"], web=numbers["web"],
                     in_pad=in_pad, smallest=numbers["smallest"], name=str(getattr(footprint, "lib_id", "") or ""),
                     exposed_factor=factor)
        row.update(ref=footprint.ref, side=str(footprint.side), part_class=kind, inputs_from=numbers["from"])
        rows.append(row)
    rows.sort(key=lambda row: row["ref"])
    return rows
