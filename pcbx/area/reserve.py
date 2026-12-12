"""
pcbx.area.reserve - RESERVED CHANNELS AND VIA SITES THROUGH AN AREA (task A-105, F1-5; swarm/INTERFACES.md A.1
`reservations`): ground INSIDE an area's polygon that the area keeps free FOR THE BOARD.

    a channel    a corridor on ONE layer, from edge to edge of the area, as wide as the tracks that are to pass need:
                 another block's connections cross the area through it (A reaches C through B)
    a via site   a place where the board may change layers inside the area: free on every layer

An area keeps them free three times, and each time they are read here:
    the placement         `kept_free`            no pad of the area's parts on a channel's layer, none at all on a via site
                                                 (pcbx.area.place; and no part the proof nudges is moved onto one)
    the proof             `closed_to_the_area`   no copper of the area in them (pcbx.area.prove: the exits, the rounds,
                                                 the fan); `failing` - what stands in one all the same is a failing row
                                                 of the proof: an area with a channel that is not free is not proven
    the board-level job   `ground_of`            the area's polygon LESS its channels on their layers and LESS its via
                                                 sites (`open_to_the_board`): what the closure of pcbx.area.join closes,
                                                 and the shapes on which what the area HOLDS is read (pcbx.area.lock) -
                                                 copper of the board in a channel is no item of the area; `passing`
                                                 says which nets of the board went through each channel and site
They are written BEFORE the area is placed and proven (`pcbx area reserve`). An area without reservations is what it
was: every shape here is then the area's own polygon. AN AREA THAT RESERVES KEEPS ITS POLYGON - a channel leads from
edge to edge of the ground as it was given, so such an area does not grow (pcbx.area.prove says so).

    area.reservations = reserve(area, channels=[channel(area, "bus", "B.Cu", [(x, y), (x, y)], width_for(3, 0.2, 0.2))],
                                via_sites=[via_site(area, (x, y), 0.6, 0.3, clearance_mm=0.2)])

HOW WIDE (`width_of`, `width_for`): the tracks, a clearance between each two and one on each side - and, where the
router's grid is named, each pitch a whole number of its steps and ONE STEP MORE: a track lies on a line of the grid,
not on the channel's middle line.

mm, board coordinates, six decimals. No KiCad, nothing is written or moved here. Behind the switch V2-AREA-RESERVE
(`in_force`): while it is neither kept nor tried the reservations an area file names are read by nobody.
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from .. import improve
from .model import Area, AreaError, natural_key

SWITCH = "V2-AREA-RESERVE"
EDGE_TOL_MM = 1e-6              # KiCad's last digit: nearer than this, an end of a channel lies ON the area's edge
SITE_SEGMENTS = 16              # the corners of a quarter of a via site's circle
AREA_TOL_MM2 = 1e-9             # copper that shares less than this with a reservation only touches it
RULE = "V2-AREA-RESERVE"        # the name the kept-free shapes carry among the placement model's keep-outs
NOT_FREE = "reservation_not_free"      # the `reason` of a failing row of the proof: something stands in a reservation


def has(area: Area) -> bool:
    """Whether the area names a channel or a via site at all."""
    kept = area.reservations or {}
    return bool(kept.get("channels") or kept.get("via_sites"))


def in_force(area: Area) -> bool:
    """Whether the reservations of `area` are READ: it names one, and the switch is kept or tried."""
    return has(area) and improve.on(SWITCH)


def width_of(widths: Sequence[float], clearance_mm: float, grid_mm: float = 0.0) -> float:
    """How wide a channel for tracks of these widths, side by side in this order, is: the tracks, `clearance_mm`
    between each two and on each side (to the area's own copper beside the channel). `grid_mm` (the router's step):
    each pitch from middle line to middle line is rounded UP to a whole number of steps, and one step is added - the
    first track lies on the first line of the grid that keeps its clearance, up to a step from where it could lie."""
    try:
        tracks = [float(width) for width in widths]
        clearance, grid = float(clearance_mm), float(grid_mm)
    except (TypeError, ValueError) as error:
        raise AreaError(f"a channel is sized from the widths of its tracks, a clearance and a grid ({error})") from None
    if not tracks or min(tracks) <= 0.0 or clearance < 0.0 or grid < 0.0:
        raise AreaError(f"a channel is for one track or more of a width above 0 with a clearance of 0 or more, not {len(tracks)} "
                        f"tracks of {', '.join(f'{width:g}' for width in tracks) or 'no'} mm with {clearance:g} mm")
    total = tracks[0] / 2.0 + clearance + tracks[-1] / 2.0 + clearance
    for first, second in zip(tracks, tracks[1:]):
        pitch = (first + second) / 2.0 + clearance
        if grid > 0.0:
            pitch = math.ceil(pitch / grid - 1e-9) * grid
        total += pitch
    if grid > 0.0:
        total += grid
    return round(total, 6)


def width_for(tracks: int, width_mm: float, clearance_mm: float, grid_mm: float = 0.0) -> float:
    """How wide a channel for `tracks` tracks of ONE width is (`width_of`): the tracks, a clearance between each two
    and one on each side - on the router's grid where `grid_mm` names it."""
    try:
        count = int(tracks)
    except (TypeError, ValueError):
        count = 0
    if count < 1 or not float(width_mm) > 0.0 or float(clearance_mm) < 0.0:
        raise AreaError(f"a channel is for one track or more of a width above 0 with a clearance of 0 or more, not {tracks} "
                        f"tracks of {width_mm} mm with {clearance_mm} mm")
    return width_of([float(width_mm)] * count, clearance_mm, grid_mm)


def channel(area: Area, name: str, layer: str, path: Sequence[Sequence[float]], width_mm: float, *,
            tracks: Optional[int] = None, net_class: Optional[str] = None, nets: Optional[Iterable[str]] = None,
            why: str = "") -> dict:
    """A CHANNEL through `area`: the corridor of `width_mm` along `path` (two points or more) on `layer`, cut to the
    area's polygon. It leads FROM EDGE TO EDGE: each end of the path lies on the area's edge or beyond it.
    `tracks`, `net_class`, `nets`: how many tracks of which class it was sized for and for which nets it is kept
    (None: any) - said in the area's JSON, not checked here.
    -> {"id", "layer", "path", "polygon", "width_mm", "tracks", "class", "for", "why"}; AreaError where it is none."""
    name = str(name)
    if not name:
        raise AreaError(f"area {area.id}: a channel has a name")
    if layer not in area.layers:
        raise AreaError(f"area {area.id}: channel {name} lies on {layer}, which is no layer of the area "
                        f"({', '.join(area.layers)})")
    try:
        points = [(round(float(point[0]), 6), round(float(point[1]), 6)) for point in path]
        width = float(width_mm)
    except (TypeError, ValueError, IndexError) as error:
        raise AreaError(f"area {area.id}: channel {name}: a path is a list of [x, y] and a width a number ({error})") from None
    if len(points) < 2 or len(set(points)) < 2:
        raise AreaError(f"area {area.id}: channel {name}: a path has two different points or more")
    if not width > 0.0:
        raise AreaError(f"area {area.id}: channel {name}: its width is {width} mm")
    shape = area.shape()
    for end in (points[0], points[-1]):
        spot = Point(end)
        if shape.covers(spot) and shape.exterior.distance(spot) > EDGE_TOL_MM:
            raise AreaError(f"area {area.id}: channel {name} ends inside the area at ({end[0]:g}, {end[1]:g}): a channel "
                            f"leads from edge to edge")
    corridor = LineString(points).buffer(width / 2.0, cap_style="flat", join_style="mitre").intersection(shape)
    if corridor.is_empty or corridor.geom_type != "Polygon" or corridor.interiors:
        raise AreaError(f"area {area.id}: channel {name} is no single strip of the area's ground along its path (it "
                        f"leaves the polygon on its way, or crosses a hole of it)")
    corners = [[round(float(x), 6), round(float(y), 6)] for x, y in list(corridor.exterior.coords)[:-1]]
    return {"id": name, "layer": layer, "path": [[x, y] for x, y in points], "polygon": corners, "width_mm": round(width, 6),
            "tracks": None if tracks is None else int(tracks), "class": None if net_class is None else str(net_class),
            "for": None if nets is None else sorted({str(net) for net in nets}), "why": str(why or "")}


def via_site(area: Area, at: Sequence[float], diameter_mm: float, drill_mm: float, *, clearance_mm: float = 0.0,
             net: Optional[str] = None, why: str = "") -> dict:
    """A VIA SITE in `area`: a via of `diameter_mm` / `drill_mm` may stand at `at`; the area keeps its land and
    `clearance_mm` round it free on every layer.
    -> {"at", "diameter_mm", "drill_mm", "clearance_mm", "for", "why"}; AreaError where it is none."""
    try:
        spot = (round(float(at[0]), 6), round(float(at[1]), 6))
        diameter, drill, clearance = float(diameter_mm), float(drill_mm), float(clearance_mm)
    except (TypeError, ValueError, IndexError) as error:
        raise AreaError(f"area {area.id}: a via site is at [x, y] with a diameter and a drill ({error})") from None
    if not diameter > drill > 0.0 or clearance < 0.0:
        raise AreaError(f"area {area.id}: a via site of {diameter} / {drill} mm with a clearance of {clearance} mm is no via")
    if not area.shape().covers(Point(spot).buffer(diameter / 2.0 + clearance, SITE_SEGMENTS)):
        raise AreaError(f"area {area.id}: the via site at ({spot[0]:g}, {spot[1]:g}) does not lie in the area with its land "
                        f"and its clearance")
    return {"at": [spot[0], spot[1]], "diameter_mm": round(diameter, 6), "drill_mm": round(drill, 6),
            "clearance_mm": round(clearance, 6), "for": None if net is None else str(net), "why": str(why or "")}


def reserve(area: Area, channels: Sequence[dict] = (), via_sites: Sequence[dict] = ()) -> dict:
    """THE RESERVATIONS OF AN AREA, checked as a set -> {"channels": [...], "via_sites": [...]} for `area.reservations`
    (the area itself is not changed). Two channels have two names; a channel names a layer of the area and a polygon;
    a via site stands on no channel (a via would close the channel's layer) and on no other via site."""
    names = [str(entry.get("id")) for entry in channels]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise AreaError(f"area {area.id}: two channels are named {', '.join(twice)}")
    for entry in channels:
        if entry.get("layer") not in area.layers or len(entry.get("polygon") or []) < 3:
            raise AreaError(f"area {area.id}: channel {entry.get('id')} has no polygon on a layer of the area")
    lands = []
    for site in via_sites:
        land = _site_shape(site)
        for entry in channels:
            if land.intersects(_channel_shape(entry)):
                raise AreaError(f"area {area.id}: the via site at ({site['at'][0]:g}, {site['at'][1]:g}) stands on the channel "
                                f"{entry['id']}")
        for other, other_land in lands:
            if land.intersects(other_land):
                raise AreaError(f"area {area.id}: the via sites at ({other['at'][0]:g}, {other['at'][1]:g}) and "
                                f"({site['at'][0]:g}, {site['at'][1]:g}) stand on each other")
        lands.append((site, land))
    return {"channels": [dict(entry) for entry in channels], "via_sites": [dict(site) for site in via_sites]}


def _channel_shape(entry: dict) -> Polygon:
    return Polygon([(float(x), float(y)) for x, y in entry["polygon"]])


def _site_shape(site: dict):
    return Point(float(site["at"][0]), float(site["at"][1])).buffer(
        float(site["diameter_mm"]) / 2.0 + float(site.get("clearance_mm") or 0.0), SITE_SEGMENTS)


def _site_name(site: dict) -> str:
    return f"the via site at ({site['at'][0]:g}, {site['at'][1]:g})"


def closed_to_the_area(area: Area) -> List[dict]:
    """What the area's OWN copper may not enter - [{"layer": name | None, "polygon": shape}], the `closed` of
    pcbx.area.prove.prove: every channel on its layer, every via site on every layer (None)."""
    kept = area.reservations or {}
    return ([{"layer": entry["layer"], "polygon": _channel_shape(entry)} for entry in kept.get("channels") or []]
            + [{"layer": None, "polygon": _site_shape(site)} for site in kept.get("via_sites") or []])


def open_to_the_board(area: Area) -> Dict[str, object]:
    """{layer: shape} for every layer of the area: its polygon LESS the channels of that layer and LESS the via sites -
    what the board-level job's closure closes, and where what the area holds is read. Without reservations each is
    the area's own polygon."""
    kept = area.reservations or {}
    whole = area.shape()
    sites = [_site_shape(site) for site in kept.get("via_sites") or []]
    shapes: Dict[str, object] = {}
    for layer in area.layers:
        gone = [_channel_shape(entry) for entry in kept.get("channels") or [] if entry["layer"] == layer] + sites
        shapes[layer] = whole.difference(unary_union(gone)) if gone else whole
    return shapes


def ground_of(area: Area) -> Dict[str, object]:
    """{layer: shape} - THE GROUND THE AREA ANSWERS FOR on each of its layers, as the board-level job and the compare
    read it: `open_to_the_board` where its reservations are in force, else its own polygon on every layer (the same
    object each time: an area without reservations is read as it always was)."""
    if in_force(area):
        return open_to_the_board(area)
    whole = area.shape()
    return {layer: whole for layer in area.layers}


def pieces(shape) -> list:
    """The polygons a shape consists of (a channel parts a layer's ground in two): [Polygon, ...], none of them empty."""
    if shape is None or shape.is_empty:
        return []
    if shape.geom_type == "Polygon":
        return [shape]
    return [piece for piece in getattr(shape, "geoms", []) if piece.geom_type == "Polygon" and not piece.is_empty
            and piece.area > AREA_TOL_MM2]


def kept_free(area: Area) -> List[Tuple[object, List[str], str]]:
    """What the PLACEMENT keeps free of pads - [(shape, the layers it is kept free on, a name for the sentences)]: a
    channel on its layer, a via site on every layer of the board (an empty list of layers: every copper layer)."""
    kept = area.reservations or {}
    found = [(_channel_shape(entry), [entry["layer"]], f"the channel {entry['id']} that area {area.id} keeps free on {entry['layer']}")
             for entry in kept.get("channels") or []]
    found += [(_site_shape(site), [], f"{_site_name(site)} that area {area.id} keeps free")
              for site in kept.get("via_sites") or []]
    return found


def keep_outs(area: Area, kept_class) -> List[dict]:
    """`kept_free` as entries of the placement model's `custom_keepouts` (pcbx.place.model: a rule area that keeps
    PADS out on its layers; `kept_class`: pcbx.place.placer._Kept - an outline, its layers, a name)."""
    return [{"rule": RULE, "zone": kept_class(shape, layers, label), "flags": {"pad"}, "exempt": set(), "label": label}
            for shape, layers, label in kept_free(area)]


def standing_in(board, area: Area, laid: Optional[Iterable[str]] = None) -> List[dict]:
    """WHAT STANDS IN A RESERVATION of `area` on `board` - [] where every channel and every via site is free:
    [{"reservation": "channel <id>" | "via site (x, y)", "kind": "pad" | "track" | "via", "name": pad name | uuid,
      "net", "layer", "at": [x, y]}], in the order of the reservations, then pads, tracks, vias.
        a pad      with copper on the channel's layer (a via site: on any copper layer) whose copper lies in it;
        a track    on the channel's layer (a via site: on any layer) whose copper lies in it;
        a via      whose land lies in it and that has copper on the channel's layer (a via site: any via).
    `laid`: the uuids of the copper to ask (the proof: what IT laid - copper the board brought through a channel is
    the board's use of it); None: every track and via of the board. Copper that only touches the edge stands in nothing."""
    kept = area.reservations or {}
    wanted = None if laid is None else {str(uuid) for uuid in laid}
    asked = ([(f"channel {entry['id']}", _channel_shape(entry), entry["layer"]) for entry in kept.get("channels") or []]
             + [(f"via site ({site['at'][0]:g}, {site['at'][1]:g})", _site_shape(site), None) for site in kept.get("via_sites") or []])
    found: List[dict] = []
    for name, shape, layer in asked:
        x0, y0, x1, y1 = shape.bounds

        def inside(copper) -> bool:
            if copper is None or copper.is_empty:
                return False
            cx0, cy0, cx1, cy1 = copper.bounds
            if cx1 < x0 or cx0 > x1 or cy1 < y0 or cy0 > y1:
                return False
            return copper.intersection(shape).area > AREA_TOL_MM2

        pads = []
        for footprint in board.footprints:
            for pad in footprint.pads:
                for on in ([layer] if layer else list(pad.copper_layers)):
                    if on in pad.copper_layers and inside(pad.polygon(on)):
                        pads.append({"reservation": name, "kind": "pad", "name": pad.name, "net": pad.net or "", "layer": on,
                                     "at": [round(float(pad.pos[0]), 4), round(float(pad.pos[1]), 4)]})
                        break
        found.extend(sorted(pads, key=lambda row: natural_key(row["name"])))
        tracks = []
        for track in board.tracks:
            if (layer and track.layer != layer) or (wanted is not None and str(track.uuid) not in wanted):
                continue
            if inside(track.shape):
                middle = [round((track.start[0] + track.end[0]) / 2.0, 4), round((track.start[1] + track.end[1]) / 2.0, 4)]
                tracks.append({"reservation": name, "kind": "track", "name": str(track.uuid), "net": track.net or "",
                               "layer": track.layer, "at": middle})
        found.extend(sorted(tracks, key=lambda row: (row["net"], row["at"], row["name"])))
        vias = []
        for via in board.vias:
            if (layer and layer not in via.layers) or (wanted is not None and str(via.uuid) not in wanted):
                continue
            if inside(via.shape):
                vias.append({"reservation": name, "kind": "via", "name": str(via.uuid), "net": via.net or "",
                             "layer": layer, "at": [round(float(via.x), 4), round(float(via.y), 4)]})
        found.extend(sorted(vias, key=lambda row: (row["net"], row["at"], row["name"])))
    return found


def failing(board, area: Area, laid: Optional[Iterable[str]] = None) -> List[dict]:
    """THE PROOF'S ROWS FOR A RESERVATION THAT IS NOT FREE (`standing_in`): one failing row for each pad, track and via
    that stands in a channel or on a via site - reason `reservation_not_free`; `said` names the reservation and what
    stands in it. Neither a nudge nor growth is asked for such a row (its cut names no room)."""
    kept = area.reservations or {}
    layer_of = {f"channel {entry['id']}": entry["layer"] for entry in kept.get("channels") or []}
    rows: List[dict] = []
    for item in standing_in(board, area, laid):
        what = (f"the pad {item['name']}" if item["kind"] == "pad"
                else f"a {item['kind']} of {item['net'] or 'no net'} the proof laid at ({item['at'][0]:g}, {item['at'][1]:g})")
        where = (f"the {item['reservation']} that the area keeps free on {layer_of[item['reservation']]}"
                 if item["reservation"] in layer_of else f"the {item['reservation']} that the area keeps free on every layer")
        rows.append({"net": item["net"], "ends": [item["name"] if item["kind"] == "pad" else f"{item['kind']}:{item['name']}",
                                                  f"reservation:{item['reservation']}"],
                     "reason": NOT_FREE, "said": f"{where} is not free: {what} stands in it",
                     "cut": {"between": [f"reservation:{item['reservation']}"], "room_mm": None, "needed_mm": None,
                             "layer": item["layer"], "at": list(item["at"])},
                     "hemmed_by": [f"reservation:{item['reservation']}"], "tried": []})
    return rows


def passing(board, area: Area, own: Iterable[str] = ()) -> dict:
    """WHAT OF THE BOARD PASSES THROUGH THE RESERVATIONS of `area` on `board` (the board the board-level job
    published) -> {"channels": [{"id", "layer", "nets": [...], "tracks": n}], "via_sites": [{"at", "nets": [...],
    "vias": n}]}: a track on the channel's layer whose MIDDLE LINE runs in the channel for more than a point; a via
    whose middle stands on the site. `own`: uuids that are not asked (the area's own copper: none lies there)."""
    kept = area.reservations or {}
    skip = {str(uuid) for uuid in own}
    channels = []
    for entry in kept.get("channels") or []:
        shape = _channel_shape(entry)
        x0, y0, x1, y1 = shape.bounds
        nets, count = set(), 0
        for track in board.tracks:
            if track.layer != entry["layer"] or str(track.uuid) in skip:
                continue
            points = track.points
            xs, ys = [point[0] for point in points], [point[1] for point in points]
            if max(xs) < x0 or min(xs) > x1 or max(ys) < y0 or min(ys) > y1:
                continue
            if LineString(points).intersection(shape).length > EDGE_TOL_MM:
                nets.add(track.net or "")
                count += 1
        channels.append({"id": entry["id"], "layer": entry["layer"], "nets": sorted(nets, key=natural_key), "tracks": count})
    sites = []
    for site in kept.get("via_sites") or []:
        shape = _site_shape(site)
        there = [via for via in board.vias if str(via.uuid) not in skip and shape.covers(Point(via.x, via.y))]
        sites.append({"at": list(site["at"]), "nets": sorted({via.net or "" for via in there}, key=natural_key), "vias": len(there)})
    return {"channels": channels, "via_sites": sites}


def told(area: Area) -> dict:
    """The reservations as a result names them (JSON-ready): each channel with its layer, its path, its width and
    what it was sized for; each via site."""
    kept = area.reservations or {}
    return {"channels": [{key: entry.get(key) for key in ("id", "layer", "path", "width_mm", "tracks", "class", "for", "why")}
                         for entry in kept.get("channels") or []],
            "via_sites": [{key: site.get(key) for key in ("at", "diameter_mm", "drill_mm", "clearance_mm", "for", "why")}
                          for site in kept.get("via_sites") or []]}


__all__ = ["NOT_FREE", "RULE", "SWITCH", "channel", "closed_to_the_area", "failing", "ground_of", "has", "in_force", "keep_outs",
           "kept_free", "open_to_the_board", "passing", "pieces", "reserve", "standing_in", "told", "via_site", "width_for",
           "width_of"]
