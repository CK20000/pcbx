"""
pcbx.area.lock - what a proven area HOLDS, as facts that can be compared: nothing inside a proven area changes when
the board-level job runs (task A-104, F1-4: the before/after compare of its acceptance).

    before = lock.facts(board, area)                 # {"parts": [...], "tracks": [...], "vias": [...]}
    area.proof["fingerprint"] = lock.fingerprint(board, area)          # sha256 of those facts
    tracks, vias = lock.copper(board, area)          # the board's own items the area holds: the board-level job is
    #                                                  handed their uuids - copper that is locked (pcbx.area.join)
    ...the board-level job between the areas...
    lock.changed(before, lock.facts(board_afterwards, area))           # [] - or one sentence per item that changed

WHAT AN AREA HOLDS
    parts    every footprint the area selected (`area.parts`) and every other footprint whose own position lies in
             the polygon (a part that was not selected and stands there all the same): position, rotation, side
    tracks   every track of the board on a layer of the area whose CENTRE LINE runs inside the polygon for more than
             a point: layer, net, both ends (the middle point of an arc), width. A track of the board-level job that
             ENDS on a pin touches the edge in one point and is no item of the area; a track on a layer the area does
             not name passes under it and is none either
    vias     every via whose centre lies in the polygon and that has copper on a layer of the area: net, position,
             size, drill, the two layers it joins

WHAT AN AREA KEEPS FREE FOR THE BOARD IS NOT ITS OWN (task A-105, behind V2-AREA-RESERVE; pcbx.area.reserve): where
an area names reserved channels and via sites and the switch is on, its tracks are read on its polygon LESS the
channels of their layer and less the via sites, and a via counts where its middle stands on that ground on a layer
of the area it has copper on - a track of the board-level job that passes through a channel, a via it sets on a via
site, is no item of the area. An area without reservations is read on its own polygon, as ever.

Positions are compared in nanometres (KiCad's own last digit). Uuids are not facts: KiCad may write new ones, the
copper is the same. Nothing is written and nothing is moved here; no switch of its own (a module of measures).
"""
from __future__ import annotations

import hashlib
import json
from typing import Dict, List, Tuple

from shapely.geometry import LineString, Point

from . import reserve
from .model import Area, natural_key
from .pins import _footprints_of

LENGTH_TOL_MM = 1e-6            # a centre line that shares less than a nanometre with the area only touches its edge


def _nm(value: float) -> int:
    return int(round(float(value) * 1e6))


def _key_of(board) -> Dict[int, str]:
    """id(footprint) -> part key (the reference; `R1#2` for the second footprint with a reference already used)."""
    seen: Dict[str, int] = {}
    keys: Dict[int, str] = {}
    for fp in board.footprints:
        seen[fp.ref] = seen.get(fp.ref, 0) + 1
        keys[id(fp)] = fp.ref if seen[fp.ref] == 1 else f"{fp.ref}#{seen[fp.ref]}"
    return keys


def copper(board, area: Area) -> Tuple[list, list]:
    """THE TRACKS AND THE VIAS THE AREA HOLDS on this board (see the module text), as the board's own items, in the
    board's order -> (tracks, vias). `facts` tells the same items as facts; `pcbx area join` hands their uuids to the
    board-level job: the copper of a giant IC, locked."""
    shape = area.shape()
    ground = reserve.ground_of(area)                       # A-105: per layer, the polygon less what is kept free for the
    layers = set(area.layers)                              # board - the polygon itself where nothing is reserved
    x0, y0, x1, y1 = shape.bounds
    tracks = []
    for track in board.tracks:
        if track.layer not in layers:
            continue
        points = track.points
        xs, ys = [point[0] for point in points], [point[1] for point in points]
        if max(xs) < x0 or min(xs) > x1 or max(ys) < y0 or min(ys) > y1:
            continue
        if LineString(points).intersection(ground[track.layer]).length <= LENGTH_TOL_MM:
            continue
        tracks.append(track)
    vias = []
    for via in board.vias:
        shared = layers.intersection(via.layers)
        if not (x0 <= via.x <= x1 and y0 <= via.y <= y1) or not shared:
            continue
        spot = Point(via.x, via.y)
        if not any(ground[layer].covers(spot) for layer in area.layers if layer in shared):
            continue
        vias.append(via)
    return tracks, vias


def facts(board, area: Area) -> dict:
    """Everything the area holds on this board (see the module text), sorted: the same board gives the same facts."""
    shape = area.shape()
    x0, y0, x1, y1 = shape.bounds
    keys = _key_of(board)
    own = {id(fp) for fp in _footprints_of(board, area.parts)}
    parts = sorted(([keys[id(fp)], _nm(fp.x), _nm(fp.y), round(float(fp.rot) % 360.0, 4), fp.side]
                    for fp in board.footprints
                    if id(fp) in own or (x0 <= fp.x <= x1 and y0 <= fp.y <= y1 and shape.covers(Point(fp.x, fp.y)))),
                   key=lambda entry: natural_key(entry[0]))
    held_tracks, held_vias = copper(board, area)
    tracks = []
    for track in held_tracks:
        ends = sorted([[_nm(track.start[0]), _nm(track.start[1])], [_nm(track.end[0]), _nm(track.end[1])]])
        middle = [_nm(track.mid[0]), _nm(track.mid[1])] if track.kind == "arc" else None
        tracks.append([track.layer, track.net or "", ends[0], ends[1], middle, _nm(track.width)])
    vias = [[via.net or "", _nm(via.x), _nm(via.y), _nm(via.size), _nm(via.drill), list(via.layer_pair)] for via in held_vias]
    return {"area": area.id, "parts": parts, "tracks": sorted(tracks, key=json.dumps), "vias": sorted(vias, key=json.dumps)}


def fingerprint(board, area: Area) -> str:
    """sha256 of `facts(board, area)`: two boards on which the area holds the same have the same fingerprint."""
    text = json.dumps(facts(board, area), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def changed(before: dict, after: dict, limit: int = 12) -> List[str]:
    """What an area holds now and did not hold before, and the other way round: one sentence per item, at most
    `limit` per kind ([] = nothing inside the area changed)."""
    found: List[str] = []
    then = {entry[0]: entry for entry in before.get("parts") or []}
    now = {entry[0]: entry for entry in after.get("parts") or []}
    moved = [key for key in sorted(set(then) | set(now), key=natural_key) if then.get(key) != now.get(key)]
    for key in moved[:limit]:
        if key not in now:
            found.append(f"part {key} is gone")
        elif key not in then:
            found.append(f"part {key} is new")
        else:
            was, is_ = then[key], now[key]
            found.append(f"part {key} moved: ({was[1] / 1e6:.4f}, {was[2] / 1e6:.4f}) {was[3]:g} deg {was[4]} -> "
                         f"({is_[1] / 1e6:.4f}, {is_[2] / 1e6:.4f}) {is_[3]:g} deg {is_[4]}")
    if len(moved) > limit:
        found.append(f"... and {len(moved) - limit} more parts")
    for kind, say in (("tracks", _track_text), ("vias", _via_text)):
        was = {json.dumps(entry): entry for entry in before.get(kind) or []}
        is_ = {json.dumps(entry): entry for entry in after.get(kind) or []}
        gone = [was[name] for name in sorted(set(was) - set(is_))]
        new = [is_[name] for name in sorted(set(is_) - set(was))]
        found.extend(f"{say(entry)} is gone" for entry in gone[:limit])
        found.extend(f"{say(entry)} is new" for entry in new[:limit])
        more = max(len(gone) - limit, 0) + max(len(new) - limit, 0)
        if more:
            found.append(f"... and {more} more {kind}")
    return found


def _track_text(entry: list) -> str:
    layer, net, start, end, _middle, width = entry
    return (f"the track of {net or 'no net'} on {layer} ({start[0] / 1e6:.4f}, {start[1] / 1e6:.4f}) - "
            f"({end[0] / 1e6:.4f}, {end[1] / 1e6:.4f}), {width / 1e6:g} mm")


def _via_text(entry: list) -> str:
    net, x, y, size, drill, _pair = entry
    return f"the via of {net or 'no net'} at ({x / 1e6:.4f}, {y / 1e6:.4f}), {size / 1e6:g} / {drill / 1e6:g} mm"


__all__ = ["changed", "copper", "facts", "fingerprint"]
