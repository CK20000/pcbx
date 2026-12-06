"""
pcbx.place.planes - the pour keep-out a footprint carries, against the planes of the board (task B-509).

    planes.protected(model)                    the copper that must stay whole: [{net, layer, kind, label, fill, limit}]
    planes.refused(model, shape, xs, ys)       the places at which a keep-out of the part would take too much of it
    planes.flush(model, shape, xs, ys)         places pushed out of the planes: the keep-out flush in the gap they leave

A footprint may carry a rule area of its own that allows no copper pour - the antenna of a radio module: no
tracks, no vias, no pour, on every copper layer. KiCad's fill takes that area out of every zone it lies on,
wherever the part stands. The judge of a run counts what a supply plane or region of an inner layer lost against
the fill of the input (pcbx.checker.gate `_zone_cuts`, HR-SI-08, ACCEPTANCE_NOTES N-023f point 6, "no cut"): a via
may take its antipad, the pads of a moved part theirs - a rule area is neither, and a connected part of more than
0.1 mm2 that is gone is a cut. The board is then refused whatever is routed on it. (Measured: K-501,
royalblue54l_feather.place - the module U1 stood 1.12 mm short of the strip the designer left without planes for
its antenna, 12.32 mm2 of the VDD plane gone on In2 and on In4, exit 3, no board.)

So, behind the switch L-725 (pcbx.improve; off: this module answers "nothing" everywhere):

  a place is not legal    when a pour keep-out of the part would take, in one connected piece, more than the bound
                          from a fill that `protected` lists. The bounds are the numbers the rest of pcbx already
                          holds copper to, read from the knowledge base:
                            a supply plane or region of an inner layer   HR-SI-08 params.cut_tolerance_mm2 (0.1 mm2):
                                                                         the judge's own number, per connected part
                            a ground plane of an inner layer             HR-SI-04 params.island_area_min_mm2
                                                                         (1.0 mm2) - what pcbx.route.backends._adopt
                                                                         lets a ground plane lose; ASSUMED for a
                                                                         placement, no rule names a number for it
  what is protected       mirrors the judge: for every supply net (classes.json: `supply_nets`, the classes
                          power_rail and high_current, less the ground nets) and every INNER layer the fill the
                          board's zones give there as the model got the board - what the judge compares with is
                          KiCad's fill of the input. Where the board file carries a fill, that fill; where it
                          carries none (the inputs of the place rows are stripped: no fill is saved) the zone's
                          DRAWN AREA stands in for it (`drawn_area`): its outline inside the board less the edge
                          clearance, less the rule areas of the board and of parts that keep their place which
                          allow no pour there. That is at least what KiCad fills (antipads and the copper other
                          zones take are not taken out), so the stand-in errs on the side of refusing a place.
                          Ground: the fill of the ground nets on an inner layer whose zones are a plane by their
                          drawn outlines (pcbx.board.BOARD_WIDE of the board outline - the definition
                          `Board.supply_planes` uses). Pours on the outer layers are not protected: a keep-out
                          there takes what it is drawn for.
  an anchor's candidates  include the places where the keep-out lies flush in the gap the planes leave: every grid
                          place at which a keep-out lies partly on a protected fill is pushed, along x and along y,
                          by the extent of that overlap towards the side the keep-out is free on (`flush`). Such a
                          place is off the grid; it is tested and scored like every other candidate.
"""
from __future__ import annotations

import weakref
from typing import Dict, Iterator, List, Sequence, Tuple

import numpy as np
import shapely
from shapely.ops import unary_union

from .. import board as board_module
from .. import improve, knowledge

SWITCH = "L-725"
CUT_MM2 = 0.1                  # HR-SI-08 params.cut_tolerance_mm2 where the knowledge base does not name it
GROUND_CUT_MM2 = 1.0           # HR-SI-04 params.island_area_min_mm2 where the knowledge base does not name it
AREA_EPS = 1e-6                # mm2: less shared area than this only touches
EDGE_EPS = 1e-6                # mm: two coordinates nearer than this are the same edge
ROUND = 4                      # a pushed place is rounded to 0.0001 mm (as the candidates are)

_known: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()       # model -> (switch on?, entries, unions)


def on() -> bool:
    return improve.on(SWITCH)


def bounds_mm2() -> Tuple[float, float]:
    """(what a supply plane or region may lose in one piece, what a ground plane may) - from the knowledge base."""
    cut, ground = CUT_MM2, GROUND_CUT_MM2
    try:
        base = knowledge.load()
    except (OSError, ValueError, KeyError):
        return cut, ground
    for rule, name, which in (("HR-SI-08", "cut_tolerance_mm2", "cut"), ("HR-SI-04", "island_area_min_mm2", "ground")):
        try:
            value = float(base.hard_param(rule, name))
        except (KeyError, TypeError, ValueError):
            continue
        if which == "cut":
            cut = value
        else:
            ground = value
    return cut, ground


def nets_of(classes) -> Tuple[set, set]:
    """(supply nets, ground nets) of a classification, as the judge reads them (pcbx.checker.context)."""
    classes = classes or {}
    by_class = {net: (record or {}).get("class") for net, record in (classes.get("nets") or {}).items()}
    ground = set(classes.get("ground_nets") or []) | {net for net, name in by_class.items() if name == "gnd"}
    supply = set(classes.get("supply_nets") or []) | {net for net, name in by_class.items()
                                                      if name in ("power_rail", "high_current")}
    return supply - ground, ground


def drawn_area(model, zone, layer: str):
    """What KiCad fills of a zone on a layer at most, for a board that came without a fill: the zone's outline inside
    the board less the edge clearance, less the rule areas that allow no pour on the layer - those of the board and
    of the parts that keep their place (a movable part's own rule area moves with it). None: nothing of it."""
    area = zone.outline
    if area is None or area.is_empty:
        return None
    inside = getattr(model, "allowed", None)
    if inside is not None:
        area = area.intersection(inside)
    for keepout in getattr(model.board, "keepouts", None) or ():
        owner = getattr(keepout, "footprint", None) or ""
        if owner and owner in model.parts and not model.parts[owner].fixed:
            continue
        if layer in keepout.active_layers and (keepout.keepout or {}).get("copperpour") == "not_allowed":
            area = area.difference(keepout.outline)
    return None if area.is_empty else area


def protected(model) -> List[dict]:
    """The fills a pour keep-out of a part may not take from (see the module text); [] while the switch is off.
    Made once per model: the board's zones as the model got them."""
    state = on()
    held = _known.get(model)
    if held is not None and held[0] == state:
        return held[1]
    entries: List[dict] = []
    if state:
        board = model.board
        supply, ground = nets_of(model.classes)
        cut, ground_cut = bounds_mm2()
        for layer in board.copper_layers[1:-1]:
            by_net: Dict[str, list] = {}
            for zone in board.copper_zones:
                if zone.net and layer in zone.layers and (zone.net in supply or zone.net in ground):
                    by_net.setdefault(zone.net, []).append(zone)
            planes = set(board.supply_planes(layer, supply))
            ground_zones = [zone for net in sorted(by_net) if net in ground for zone in by_net[net]]
            ground_plane = bool(ground_zones) and board.outline_cover(ground_zones) >= board_module.BOARD_WIDE
            for net in sorted(by_net):
                if net in ground and not ground_plane:
                    continue
                fills, saved = [], 0
                for zone in by_net[net]:
                    fill = zone.fill(layer)
                    if fill is not None and not fill.is_empty:
                        saved += 1
                    else:
                        fill = drawn_area(model, zone, layer)       # the board came without a fill of this zone
                    if fill is not None and not fill.is_empty:
                        fills.append(fill)
                if not fills:
                    continue
                fill = unary_union(fills) if len(fills) > 1 else fills[0]
                kind = "ground plane" if net in ground else ("plane" if net in planes else "region")
                shapely.prepare(fill)
                entries.append({"net": net, "layer": layer, "kind": kind, "label": f"{kind} {net} @ {layer}",
                                "fill": fill, "bounds": fill.bounds, "limit": ground_cut if net in ground else cut,
                                "from": "the fill of the board file" if saved == len(by_net[net]) else
                                        ("the drawn area of the zone" if not saved else "fill and drawn area")})
    _known[model] = (state, entries, {})
    return entries


def pour_keepouts(shape) -> List[dict]:
    """The rule areas of a part's shape that allow no copper pour."""
    return [area for area in shape.keepouts if "copperpour" in area["flags"]]


def _moved(poly, xs, ys):
    """`poly` translated to every (x, y) - one coordinate operation (as pcbx.place.legal does it)."""
    out = np.empty(len(xs), dtype=object)
    out[:] = poly
    if not len(xs):
        return out
    offsets = np.repeat(np.column_stack([xs, ys]), shapely.get_num_coordinates(poly), axis=0)
    return shapely.transform(out, lambda coords: coords + offsets)


def _reach(bounds, xs, ys, other) -> np.ndarray:
    """The places at which a box (translated) reaches another box at all."""
    x0, y0, x1, y1 = bounds
    return (xs + x0 <= other[2]) & (xs + x1 >= other[0]) & (ys + y0 <= other[3]) & (ys + y1 >= other[1])


def largest_part(geometry) -> float:
    """The area of the largest connected part of an overlap (the judge holds its tolerance against each part)."""
    if geometry is None or geometry.is_empty:
        return 0.0
    parts = getattr(geometry, "geoms", None)
    if parts is None:
        return float(geometry.area)
    return max((float(part.area) for part in parts), default=0.0)


def refused(model, shape, xs, ys) -> Iterator[Tuple[np.ndarray, str, str, np.ndarray, float]]:
    """-> (indexes of the places, the keep-out's name, the fill's label, the mm2 it would take in one piece, the
    bound): the places at which a pour keep-out of the part takes more than the bound from a protected fill."""
    entries = protected(model)
    areas = pour_keepouts(shape) if entries else []
    if not areas or not len(xs):
        return
    xs, ys = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
    for area in areas:
        moved = None
        for entry in entries:
            if entry["layer"] not in area["layers"]:
                continue
            near = np.nonzero(_reach(area["poly"].bounds, xs, ys, entry["bounds"]))[0]
            if not near.size:
                continue
            if moved is None:
                moved = _moved(area["poly"], xs, ys)
            touching = near[shapely.intersects(entry["fill"], moved[near])]
            if not touching.size:
                continue
            shared = shapely.intersection(moved[touching], entry["fill"])
            sizes = shapely.area(shared)
            over = np.nonzero(sizes > entry["limit"])[0]          # the sum is above the bound: look at the parts
            if not over.size:
                continue
            worst = np.array([largest_part(shared[index]) for index in over])
            bad = worst > entry["limit"]
            if bad.any():
                yield (touching[over[bad]], f"rule area {area['name']!r} of {shape.ref}", entry["label"], worst[bad],
                       float(entry["limit"]))


def _union_for(model, layers: Sequence[str]):
    """Every protected fill on these layers as one shape (kept with the model)."""
    entries = protected(model)
    unions = _known[model][2]
    key = tuple(sorted(layers))
    if key not in unions:
        fills = [entry["fill"] for entry in entries if entry["layer"] in layers]
        unions[key] = unary_union(fills) if fills else None
        if unions[key] is not None:
            shapely.prepare(unions[key])
    return unions[key]


def flush(model, shape, xs, ys) -> Tuple[np.ndarray, np.ndarray]:
    """Places off the grid at which a pour keep-out of the part lies flush in the gap the planes leave: every given
    place at which a keep-out lies PARTLY on protected copper, pushed along x and along y by the extent of that
    overlap towards the side on which the keep-out is free. -> (xs, ys), each place once; empty while the switch
    is off, for a part without such a keep-out, or on a board without protected copper under it."""
    empty = (np.zeros(0), np.zeros(0))
    areas = pour_keepouts(shape) if protected(model) else []
    xs, ys = np.asarray(xs, dtype=float).reshape(-1), np.asarray(ys, dtype=float).reshape(-1)
    if not areas or not xs.size:
        return empty
    found = set()
    for area in areas:
        union = _union_for(model, area["layers"])
        if union is None:
            continue
        poly = area["poly"]
        x0, y0, x1, y1 = poly.bounds
        near = np.nonzero(_reach(poly.bounds, xs, ys, union.bounds))[0]
        if not near.size:
            continue
        moved = _moved(poly, xs[near], ys[near])
        touching = np.nonzero(shapely.intersects(union, moved))[0]
        if not touching.size:
            continue
        shared = shapely.intersection(moved[touching], union)
        sizes = shapely.area(shared)
        partly = np.nonzero((sizes > AREA_EPS) & (sizes < float(poly.area) - AREA_EPS))[0]
        for index in partly:
            place = near[touching[index]]
            x, y = float(xs[place]), float(ys[place])
            ox0, oy0, ox1, oy1 = shared[index].bounds
            left, right, low, high = x + x0, x + x1, y + y0, y + y1          # the keep-out where it stands
            if ox0 <= left + EDGE_EPS and ox1 < right - EDGE_EPS:            # the copper comes in from the low-x side
                found.add((round(x + (ox1 - left), ROUND), round(y, ROUND)))
            if ox1 >= right - EDGE_EPS and ox0 > left + EDGE_EPS:
                found.add((round(x - (right - ox0), ROUND), round(y, ROUND)))
            if oy0 <= low + EDGE_EPS and oy1 < high - EDGE_EPS:
                found.add((round(x, ROUND), round(y + (oy1 - low), ROUND)))
            if oy1 >= high - EDGE_EPS and oy0 > low + EDGE_EPS:
                found.add((round(x, ROUND), round(y - (high - oy0), ROUND)))
    if not found:
        return empty
    places = np.array(sorted(found), dtype=float)
    return places[:, 0], places[:, 1]
