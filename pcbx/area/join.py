"""
pcbx.area.join - THE BOARD-LEVEL JOB BETWEEN PROVEN AREAS (task A-104, F1-4; the method: knowledge/research/
areas_and_routability.md section 3, step 6 - lock and abstract; decisions D-015, D-076, D-079): every proven area is a
GIANT IC whose pins are its exits, and what is left of the board is routed between those pins and the parts that stand
outside every area - BY v1's WHOLE ROUTE STAGE UNDER A CLOSURE (BUILDER-B's pcbx.route.closure, task B-307; swarm/
INTERFACES.md A.5 and B.6). NOTHING INSIDE A GIANT IC CHANGES.

    joined = join(board_file, areas, out=<a folder of the run>, came=<the board as it came> | None)
    joined.state            "joined" | "open" | "refused" | "changed"
    joined.board_path       the board the stage published (a NEW file in `out`) - None where it published none
    joined.given_up         None, or what the stage under the closure ended with where v1's own stage ran in its place
    joined.between          [{"net", "areas": [ids], "routed": bool}] - the nets with pins on two giant ICs or more
    joined.unchanged        {area id: True | False}; joined.changes: {area id: [sentences]}
    joined.as_dict()        the result of `pcbx area join` (no clock)

WHICH AREAS ARE GIANT ICs (`giants`). An area whose proof HELD AS A WHOLE: it is LOCKED (`pcbx area prove` wrote that:
no failing row), SOUND (D-079: no pad of a guest on its ground is shut in), KiCad's DRC named no error on its board
that the input does not have (`proof.kicad_ok` is not false: its copper is locked, the stage could cure nothing of it)
and it is PROVEN - an area that WAITS FOR VIAS is none: pads of its plane and region nets have no via yet, and nothing
of the board is laid into a closed polygon. Every other area is OPEN GROUND for the job, and the result says why
(`areas[].why_not`).

WHAT THE STAGE IS HANDED (`closure_of`, `copper_of`).
    closed   every giant IC's polygon, its holes too, on each layer the area names - no track of the job enters it on
             that layer, no via on any layer
    exits    the pins of the giant ICs that their own copper reached: {net, at, layer, width_mm, current_a} -
             `current_a` is the pin's rating (D-076: what the proof sized the copper behind it for); each lies ON its
             area's edge and is reached from outside
    laid     the uuids of the copper of this run that is on the board already: declared to the judge with the rest
             and LOCKED - never taken up, shortened, moved or swept by any pass of the stage - all but the
    ways out the uuids among `laid` that the stage goes on from (see below)

WHOSE COPPER IS ON THE BOARD (`came`). The areas were placed and proven on a board that CAME from somewhere - the
user's board, a bench row's input. Where that board is named (`came`; the command's --before) it is the stage's INPUT:
the judge holds the result against the board as it came, under that project's own rules, and everything the flow laid
since - the board has it, `came` has not - is copper of this run:
    * what a giant IC holds of it, and what no area holds (a mend at a pad): LOCKED;
      THE HAIR AT AN EXIT is such copper: where an area's edge is no line of the router's grid, the exit's stub runs
      on to the next grid point and a last piece comes back to the exit's own point - its middle line touches the
      polygon in one point, so no area holds it. At a GIANT IC's exit it STAYS, locked: the exit is an end of the
      board's router where a piece ENDS on its point, and that piece is the hair (BUILDER-B, 2026-12-10); the stage
      may take it off with an exit and name it (`closure.exits[].taken_off`, D-099 - also beside `ok: true`, where
      the board's copper met the stub one grid point further: `areas[].exits_taken_off`).
      BUT WHAT NO AREA HOLDS AND HANGS ON THE COPPER OF AN AREA THAT IS NO GIANT IC ALONE GOES BEFORE THE STAGE, with
      that copper (`copper.taken_off`). Measured 2026-12-09 on public_rp2040_minimal.route: +3V3 (98.0, 87.0) -
      (98.0, 87.02), 0.02 mm beyond the edge (y = 87.02) of an area whose 440 tracks and vias were taken off; the
      hair stayed, LOCKED, stood by itself - one more open connection of its net (HR-OUT-02) and a dangling track
      that no pass of the stage may touch - and the judge refused every board of that run. Such a piece is found
      with the copper of those areas set aside (`loose_ends`): what then ends on nothing goes;
    * what an area that is NO giant IC holds of it: A WAY OUT (`copper.ways_out`; B-309's word for copper laid before the
      router that it may go on from - BUILDER-B, 2026-12-08: locked copper is an end nowhere, and a locked stub with no
      pad on it could never be joined). It is no result of a proof that held: the stage ends on it where it helps,
      takes it off where its judge names it, and its last settle sweeps what hangs on nothing.
      BUT NOTHING THAT ENDS ON NOTHING IS HANDED ON (`loose_ends`, `copper.taken_off`): the exits of such an area - each
      a stub that ends on the area's edge, open by design until somebody joins it - and what hangs on them are taken
      off BEFORE the stage, back to the first pad, via or junction; no connection between two pads is parted by it.
      Measured 2026-12-09 on public_rp2040_minimal.route: an MCU area that was not proven handed on 440 tracks and
      vias, its 41 exits among them; the stage's sweep left them (`pads of the net would be parted`), KiCad named
      them track_dangling, and the judge-fit spent SEVEN judgements of 78 s on a 600 s row - refused, no board.
      And where KiCad's DRC refused the area's own board (`proof.kicad_ok` false) ALL of that copper goes: the
      stage's judge would name it again.
The parts that stand elsewhere than on the board as it came - `pcbx area place` moved them - go to the judge with the
result (`moved_of`), as the parts `pcbx all` placed do.
Where no such board is named the board itself is the input: the giant ICs' copper is locked all the same, and what the
other areas hold stays - copper of the input, which the stage builds on as v1 does on every board that comes with copper.

WHAT A GIANT IC KEEPS FREE FOR THE BOARD IS OPEN TO THE JOB (task A-105, behind V2-AREA-RESERVE; pcbx.area.reserve).
An area that names reserved channels and via sites is closed on each of its layers LESS the channels of that layer
and less its via sites (a channel parts the ground of its layer: each piece is a closed polygon of its own), and
what the area HOLDS is read on that ground (pcbx.area.lock) - a track of the stage through a channel, a via on a via
site, is the board's and no change of the area. `reserved` in the result names, for every such giant IC, the nets
that went through each channel and stand on each via site.

THE COMPARE (the accept of A-104: no item inside a proven area changes). What every giant IC HOLDS is read from the
board before the stage and from the board the stage published (pcbx.area.lock.facts: its parts with their places, the
tracks whose centre line runs inside it on its layers, its vias): an area that holds something else afterwards is
CHANGED. And every locked item is looked up by its uuid: one that is gone, or is another track or via than it was, is
named (`copper.gone`, `copper.changed`). The state is `changed` then - never a result. An area whose fingerprint on the
board it is given differs from the one its proof wrote down is refused before anything is laid: that board is not the
one the area was proven on.

THE STAGE is the route stage of v1 as it stands (pcbx.route.run.lay: the critical nets, the power stage, the own
router, the judge, the take-off) - a run of its own in `out`, where its run.json, log.txt, report.md and its result
board are. Its exit code is the stage's own. Deterministic as the stage is; nothing of the input is written. Behind
the switch V2-AREA-JOIN; it needs pcbx.route.closure (V2-ROUTE-CLOSURE, V2-ROUTE-CONFINED).

AN EXIT OF A GIANT IC THAT NOBODY MET IS NO PIN OF THE RESULT (D-099, 2026-12-09; the stage's side is task B-326). A
published board holds no copper that hangs on nothing - v1's own settle rule, and KiCad counts a dangling track where
the project says so. The stage takes the stub of such an exit off at its last settle, back to the first pad, via or
junction, and names it (`closure.exits[].taken_off`: uuids, beside `ok: false`); the connection counts open. THE
WALK IS THE STAGE's OWN (`exit_stubs`: pcbx.route.ends.loose_pieces where the tree has it - by KiCad's count of a
track's neighbours, so a nub of a few microns in the end cap of the run before it goes with the piece that ended on
the exit; in a tree before B-326 the stage names nothing, and the answer is `loose_ends`). The compare ALLOWS EXACTLY THAT REMOVAL AND NOTHING ELSE: the named uuids have to be copper
the area held that hung on its exits before the stage, of an exit the stage says it did not meet - or AN EXIT'S OWN
HAIR (above: no area holds it; the stage's walk takes the hair first and the run behind it, and where the board's
copper met the stub one grid point beyond the exit's point the hair goes alone, beside `ok: true`). They stand under
`areas[].exits_taken_off`, and the area is held against what it held before LESS them. The area's proof stands: the
exit was reachable, this board did not use it. (Until B-326 is in the tree the stage names nothing; a board it
publishes with a pin that is not met carries that pin's stub, and KiCad's dangling track with it.)

THE JOB NEVER ENDS WITH NO BOARD WHERE v1 ALONE HAS ONE (`fall_back`; the CHECKER, 2026-12-09). Where the stage's judge
refuses the board under the closure - exit code 3, nothing published: it had no time left for one more take-off and
judgement - the areas' copper is GIVEN UP: what the refused run wrote is moved to `out`/under_the_closure/, and v1's
OWN route stage runs once more in `out`, with the same limit, on the board as the flow placed it and without any
copper of the flow (without `came`: on the board itself, as v1 takes any board). The result then says so:
`stage.given_up` holds the refused run's exit code, its judge's word and the copper it was handed; every area is no
giant IC (`why_not`: given up), no pin is met, and the state is `open` - never `joined` - whatever v1 routed; only
where v1's own board is refused too the state is `refused`. The areas that were given up are NOT LOCKED any more
(`area.locked` is set false on the objects handed in: their proofs do not hold on the published board, and the
command saves them so beside it). THE TIME: the stage's limit is the stage's own, so a
job that falls back may take that limit twice (and the proofs came before it: a route row through the areas costs
the proofs, the stage, and in this one case a second stage).
"""
from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .. import geom, improve
from ..board import Board
from . import lock
from . import reserve as reserve_module
from .model import SCHEMA, Area, AreaError, natural_key

SWITCH = "V2-AREA-JOIN"
THE_BOARD_ITSELF, AS_IT_CAME = "the board itself", "the board as it came"


def giants(areas: Sequence[Area]) -> Tuple[List[Area], Dict[str, str]]:
    """WHICH AREAS ARE GIANT ICs (the module text) -> (those areas, in the order given; {area id: why it is none} for
    every other area)."""
    found: List[Area] = []
    why: Dict[str, str] = {}
    for area in areas:
        proof = area.proof or {}
        if not proof:
            why[area.id] = "it has no proof (`pcbx area prove`)"
        elif proof.get("sound") is False:
            shut = [str(row.get("pad")) for row in proof.get("shut_in") or []]
            why[area.id] = (f"it is not sound as a giant IC (D-079): {len(shut)} guest pad{'s' if len(shut) != 1 else ''} "
                            f"shut in ({', '.join(shut[:6])}{' ...' if len(shut) > 6 else ''})")
        elif not area.locked:
            rows = len(proof.get("failing") or [])
            why[area.id] = (f"it is not proven: {rows} failing row{'s' if rows != 1 else ''}" if rows
                            else "it is not locked: its proof did not hold")
        elif proof.get("kicad_ok") is False:
            why[area.id] = ("KiCad's DRC names an error on the board its proof wrote that the input does not have "
                            "(`pcbx area prove` refused it)")
        elif proof.get("waits") or proof.get("state") == "waits_for_vias":
            pads = sum(len(entry.get("pads") or []) for entry in proof.get("waits") or [])
            why[area.id] = (f"it waits for vias: {pads} pad{'s' if pads != 1 else ''} of its plane and region nets "
                            f"{'have' if pads != 1 else 'has'} none yet, and nothing of the board is laid into a closed polygon")
        else:
            found.append(area)
    return found, why


def closure_of(found: Sequence[Area], notes: Optional[List[str]] = None) -> Tuple[dict, List[dict]]:
    """THE CLOSURE OF pcbx.route.run.lay FOR THESE GIANT ICs (swarm/INTERFACES.md A.5) -> (the closure: {"closed":
    [{"layer", "polygon": the area's shape, holes and all}], "exits": [{"net", "at", "layer", "width_mm",
    "current_a"}]}, the exits once more, each with its area: [{"area", "net", "at", "layer", "width_mm",
    "current_a"}]) - in the order of the areas, a pin as the area's file has it. A pin that the area's own copper did
    not reach is no exit (said in `notes`). A-105: an area whose reservations are in force is closed on each layer
    LESS its channels there and less its via sites - piece by piece where a channel parts the ground."""
    closed = []
    for area in found:
        ground = reserve_module.ground_of(area)            # the area's own polygon where it reserves nothing
        for layer in area.layers:
            closed.extend({"layer": layer, "polygon": piece} for piece in reserve_module.pieces(ground[layer]))
        if notes is not None and reserve_module.in_force(area):
            kept = reserve_module.told(area)
            notes.append(f"area {area.id} keeps {len(kept['channels'])} channel{'s' if len(kept['channels']) != 1 else ''} "
                         f"and {len(kept['via_sites'])} via site{'s' if len(kept['via_sites']) != 1 else ''} free for the "
                         f"board: they are open to the board-level job"
                         + ("".join(f"; channel {entry['id']} on {entry['layer']}, {entry['width_mm']:g} mm wide"
                                    for entry in kept["channels"][:4])))
    exits: List[dict] = []
    for area in found:
        for pin in area.pins:
            if not pin.get("ok", True):
                if notes is not None:
                    notes.append(f"area {area.id}: the pin of {pin['net']} was not reached by the area's own copper - the "
                                 f"board-level job has no exit for it")
                continue
            exits.append({"area": area.id, "net": pin["net"], "at": [float(pin["at"][0]), float(pin["at"][1])],
                          "layer": pin["layer"], "width_mm": pin.get("width_mm"), "current_a": pin.get("current_a")})
    handed = [{key: entry[key] for key in ("net", "at", "layer", "width_mm", "current_a")} for entry in exits]
    return {"closed": closed, "exits": handed}, exits


def copper_of(board, areas: Sequence[Area], found: Sequence[Area], came=None) -> dict:
    """WHOSE COPPER IS WHOSE on `board` before the stage (the module text). `came`: the board as it came (a pcbx Board)
    or None - the board itself is the input.
    -> {"laid": [uuids, sorted] - the copper of this run that is on the board; "ways": [uuids, sorted] - of `laid`,
        what an area that is no giant IC holds: the ways out, everything else of `laid` is locked; "held": {area id:
        [uuids]} - what each giant IC holds; "of_the_input": {area id: n} - how much of what a giant IC holds the
        board as it came has too (copper of the input: protected as all of it is, not locked)}"""
    held: Dict[str, List[str]] = {}
    for area in found:
        tracks, vias = lock.copper(board, area)
        held[area.id] = [str(item.uuid) for item in (*tracks, *vias)]
    theirs = {uuid for uuids in held.values() for uuid in uuids}
    if came is None:
        return {"laid": sorted(theirs), "ways": [], "held": held, "of_the_input": {}}
    known = {str(item.uuid) for item in (*came.tracks, *came.vias)}
    new = {str(item.uuid) for item in (*board.tracks, *board.vias)} - known
    names = {area.id for area in found}
    ways = set()
    for area in areas:
        if area.id in names or len(area.polygon) < 3:
            continue
        tracks, vias = lock.copper(board, area)
        ways.update(str(item.uuid) for item in (*tracks, *vias))
    ways = (ways & new) - theirs                          # (what a giant IC holds is locked, whoever else holds it)
    of_the_input = {name: sum(1 for uuid in uuids if uuid not in new) for name, uuids in held.items()}
    return {"laid": sorted(new), "ways": sorted(ways), "held": held,
            "of_the_input": {name: count for name, count in of_the_input.items() if count}}


def loose_ends(board, among: Sequence[str]) -> List[str]:
    """THE COPPER OF `among` (uuids of tracks and vias on `board`) THAT ENDS ON NOTHING, as KiCad would name it - found
    by taking it off piece by piece: a track with an end that touches no pad of its net, no via of its net, no other
    track of its net that is still there and no filled piece of a zone of its net on its layer (KiCad's
    `track_dangling`: the end is asked within half the track's width); a via that fewer than two other pieces of its
    net still touch (`via_dangling`). What the last piece hung on is looked at again, until nothing of `among` hangs -
    THE EXIT STUB OF AN AREA GOES BACK TO THE FIRST PAD, VIA OR JUNCTION IT LEFT FROM, and no connection between two
    pads is ever parted by it: a piece between two things that hold it does not hang. Copper that is not in `among` is
    never named, and `board` is not changed. -> the uuids, in the order they went (the same board, the same order)."""
    from shapely.geometry import Point
    wanted = sorted({str(uuid) for uuid in among})
    tracks = {str(item.uuid): item for item in board.tracks}
    vias = {str(item.uuid): item for item in board.vias}
    nets = {(tracks[uuid].net or "") for uuid in wanted if uuid in tracks} | {(vias[uuid].net or "") for uuid in wanted if uuid in vias}
    # what stands still of those nets: the pads and KiCad's filled pieces, each on its layer, with its box
    still: Dict[str, List[tuple]] = {net: [] for net in nets}
    for net, found in board.net_pads().items():
        if net in still:
            for pad in found:
                for layer in pad.copper_layers or ():
                    shape = pad.polygon(layer)
                    if shape is not None and not shape.is_empty:
                        still[net].append((layer, shape.bounds, shape))
    for zone in board.zones:
        if zone.is_rule_area or zone.net not in still:
            continue
        for layer in zone.layers:
            for ring in zone.fill_rings(layer):
                shape = geom.polygon_from_ring(ring)
                if not shape.is_empty:
                    still[zone.net].append((layer, shape.bounds, shape))
    tracks_of: Dict[str, List[str]] = {net: [] for net in nets}
    vias_of: Dict[str, List[str]] = {net: [] for net in nets}
    for uuid, item in tracks.items():
        if (item.net or "") in tracks_of:
            tracks_of[item.net or ""].append(uuid)
    for uuid, item in vias.items():
        if (item.net or "") in vias_of:
            vias_of[item.net or ""].append(uuid)

    def near(bounds, x: float, y: float, reach: float) -> bool:
        return bounds[0] - reach <= x <= bounds[2] + reach and bounds[1] - reach <= y <= bounds[3] + reach

    def held(net: str, layer: str, at, reach: float, but: str) -> bool:
        """Does anything of the net but the track `but` lie at this track end?"""
        x, y = float(at[0]), float(at[1])
        point = Point(x, y)
        for other_layer, bounds, shape in still.get(net, ()):
            if other_layer == layer and near(bounds, x, y, reach) and shape.distance(point) <= reach:
                return True
        for uuid in vias_of.get(net, ()):
            via = vias.get(uuid)
            if via is not None and layer in via.layers and math.hypot(via.x - x, via.y - y) <= via.size / 2.0 + reach:
                return True
        for uuid in tracks_of.get(net, ()):
            other = tracks.get(uuid)
            if other is not None and uuid != but and other.layer == layer and near(other.shape.bounds, x, y, reach) \
                    and other.shape.distance(point) <= reach:
                return True
        return False

    def joins(via, own: str) -> int:
        """How many other pieces of its net touch this via (a track, a via, a pad, a filled piece - each once)."""
        net, layers, shape = via.net or "", set(via.layers), via.shape
        x, y, reach = float(via.x), float(via.y), float(via.size) / 2.0 + 1e-6
        count = sum(1 for layer, bounds, other in still.get(net, ())
                    if layer in layers and near(bounds, x, y, reach) and other.distance(shape) <= 1e-6)
        for uuid in tracks_of.get(net, ()):
            other = tracks.get(uuid)
            if other is not None and other.layer in layers and near(other.shape.bounds, x, y, reach) \
                    and other.shape.distance(shape) <= 1e-6:
                count += 1
        for uuid in vias_of.get(net, ()):
            other = vias.get(uuid)
            if other is not None and uuid != own and layers & set(other.layers) and other.shape.distance(shape) <= 1e-6:
                count += 1
        return count

    gone: List[str] = []
    again = True
    while again:
        again = False
        for uuid in wanted:
            track = tracks.get(uuid)
            if track is not None:
                reach = float(track.width) / 2.0 + 1e-6
                if not all(held(track.net or "", track.layer, end, reach, uuid) for end in (track.start, track.end)):
                    del tracks[uuid]
                    gone.append(uuid)
                    again = True
                continue
            via = vias.get(uuid)
            if via is not None and joins(via, uuid) < 2:
                del vias[uuid]
                gone.append(uuid)
                again = True
    return gone


def hanging(board, among: Sequence[str]) -> List[str]:
    """WHAT OF `among` ENDS ON NOTHING ON `board` - `loose_ends`, asked of THE STAGE'S OWN WALK where the tree has it
    (pcbx.route.ends.loose_ends, task B-326: the same contract, read by KiCad's count of a track's neighbours - a nub
    of a few microns in a stub holds nothing there, and the pieces behind it go with the piece that ended in the air).
    Task A-106, measured 2026-12-10 on public_rp2040_minimal.place through the areas (the controller's block placed
    again in its grown box, not proven: 29 failing rows): 290 tracks and vias went on as ways out, `loose_ends` took 19
    off before the stage and stopped at the nubs of the exit stubs - KiCad named track_dangling 0 -> 23 on what was
    left, the stage's judge refused every board of its run and the job fell back to v1's own stage."""
    try:
        from ..route import ends as ends_module
        walk = getattr(ends_module, "loose_ends", None)
    except ImportError:
        walk = None
    if walk is None:
        return loose_ends(board, among)
    return [str(uuid) for uuid in walk(board, sorted({str(uuid) for uuid in among}))]


def exit_stubs(board_path, found: Sequence[Area], whose: dict, exits: Sequence[dict], hangers: Sequence[str] = (),
               hairs: Sequence[str] = (), reach: Optional[float] = None) -> Dict[str, List[str]]:
    """D-099 - WHAT OF EACH GIANT IC's COPPER HANGS ON ITS EXITS before the stage ({area id: [uuids]}): the one thing
    the stage may take off a giant IC, with an exit nobody met. `board_path`: the board the areas were proven on -
    asked as the stage is handed it, without `hangers` and `whose["taken"]` (what the job takes off before the stage);
    `hairs`: the exits' own hairs, which stay.
    THE STAGE's OWN WALK WHERE THE TREE HAS IT (pcbx.route.ends.loose_pieces, task B-326): begun at the exits' points,
    piece after piece back to the first pad, via or junction BY KICAD's COUNT of a track's neighbours - a nub of a
    few microns that lies in the end cap of the run before it is counted at ONE end only, and goes with the piece
    that ended on the exit. Measured 2026-12-10 on public_rp2040_minimal.route with B-326's bytes: J2_conn's stub of
    /QSPI_SS is three pieces - 0.6 mm, 0.0035 mm, and the last one; `loose_ends` (what STANDS at an end, whatever
    KiCad counts there) names the last alone, and the compare called the area CHANGED for the two the stage had
    taken off with it. With that walk a piece belongs to the area whose exit it hangs behind - a hair with them.
    `reach`: how far beyond an exit's point a stub may end and still begin the walk - THE STEP OF THE GRID THE STAGE
    RAN ON (run.json `grid_step_mm`: the stage asks its own walk with it; on a board routed at 0.1 mm a stub runs on
    up to 0.1 mm); None, or no such number: the step this board gets by itself.
    In a tree before B-326 the stage names nothing it took off; there the answer is `loose_ends` of what each area
    holds, the hangers and the hairs set aside."""
    held = whose["held"]
    try:
        from ..route import ends as ends_module
        walk = getattr(ends_module, "loose_pieces", None)
    except ImportError:
        walk = None
    board = Board.load(board_path)
    _take_off(board, sorted({*hangers, *(whose.get("taken") or ())}))
    if walk is None:
        _take_off(board, hairs)
        return {area.id: loose_ends(board, held[area.id]) for area in found}
    if reach is None or isinstance(reach, bool) or not isinstance(reach, (int, float)) or not 0.0 < float(reach) < 10.0:
        try:
            from ..route.grid import grid_step
            reach = float(grid_step(board))
        except Exception:                                  # the walk asks only how far beyond an exit's point a stub may end
            reach = 0.05
    reach = float(reach)
    points = [{"net": entry["net"], "layer": entry["layer"], "at": (float(entry["at"][0]), float(entry["at"][1])),
               "reach": reach} for entry in exits]
    locked = sorted({str(uuid) for uuids in held.values() for uuid in uuids} | {str(uuid) for uuid in hairs})
    stubs: Dict[str, List[str]] = {area.id: [] for area in found}
    for piece in walk(board, locked, None, at=points):
        for number in piece.get("points") or ():
            name = exits[number]["area"]
            if name in stubs and str(piece["uuid"]) not in stubs[name]:
                stubs[name].append(str(piece["uuid"]))
    return stubs


def moved_of(board, came) -> List[str]:
    """The references of the parts that stand elsewhere on `board` than on the board as it came (`came`), or that the
    board as it came does not have: what a placement of the flow moved. They go to the stage's judge with the result."""
    def poses(a_board) -> Dict[str, list]:
        found: Dict[str, list] = {}
        for fp in a_board.footprints:
            found.setdefault(fp.ref, []).append((_nm(fp.x), _nm(fp.y), round(float(fp.rot) % 360.0, 4), fp.side))
        return {ref: sorted(places) for ref, places in found.items()}

    then, now = poses(came), poses(board)
    return sorted((ref for ref in now if now[ref] != then.get(ref)), key=natural_key)


def _nm(value: float) -> int:
    return int(round(float(value) * 1e6))


def _fields(item) -> tuple:
    """What a track or a via IS, its uuid apart - in nanometres, KiCad's own last digit (as pcbx.area.lock compares)."""
    if type(item).__name__ == "Via":
        return ("via", item.net or "", _nm(item.x), _nm(item.y), _nm(item.size), _nm(item.drill), tuple(item.layer_pair))
    middle = (_nm(item.mid[0]), _nm(item.mid[1])) if item.kind == "arc" else None
    ends = sorted([(_nm(item.start[0]), _nm(item.start[1])), (_nm(item.end[0]), _nm(item.end[1]))])
    return ("track", item.net or "", item.layer, ends[0], ends[1], middle, _nm(item.width))


def _place(at) -> Tuple[float, float]:
    """The place of an exit as pcbx.route.closure answers it (six digits)."""
    return round(float(at[0]), 6), round(float(at[1]), 6)


class Joined:
    """What the board-level job gave."""

    def __init__(self, areas: Sequence[Area], found: Sequence[Area], why_not: Dict[str, str], before: Dict[str, dict],
                 exits: Sequence[dict], whose: dict, locked: Dict[str, tuple], result, against: str,
                 lines: List[str], notes: List[str], moved: Sequence[str] = (), given_up: Optional[dict] = None,
                 stubs: Optional[Dict[str, List[str]]] = None, without: Optional[Callable] = None,
                 hairs: Sequence[str] = ()):
        # `given_up`: None, or what the stage under the closure ended with before v1's own stage ran in its place
        # ({"exit_code", "gate", "kept_in", "copper"}): the board of this result then holds no area's copper
        self.given_up = None if given_up is None else dict(given_up)
        # D-099 (2026-12-09) - AN EXIT OF A GIANT IC THAT NOBODY MET IS NO PIN OF THE RESULT: the stage takes its stub
        # off at its last settle, back to the first pad, via or junction, and names it (`closure.exits[].taken_off`).
        # `stubs`: {area id: the area's own loose ends on the board before the stage - its exit stubs};
        # `without(uuids)`: what every giant IC holds on that board with those tracks and vias taken off;
        # `hairs`: the exits' own hairs - copper of the flow that no area holds and that hangs on a giant IC's stub alone.
        self.taken: Dict[str, List[str]] = {area.id: [] for area in found}
        self.areas, self.giants, self.why_not = list(areas), list(found), dict(why_not)
        self.before, self.whose, self.against, self.moved = before, whose, against, list(moved)
        self.lines, self.notes = lines, notes
        self.run, self.exit_code, self.out = dict(result.run), int(result.exit_code), Path(result.out)
        name = self.run.get("result")
        self.board_path = self.out / name if name and (self.out / name).is_file() else None
        self.board = Board.load(self.board_path) if self.board_path is not None else None      # None: nothing published
        self.closure = dict(self.run.get("closure") or {})
        answered = {(row["net"], row["layer"], _place(row["at"])): row for row in self.closure.get("exits") or []}
        self.exits: List[dict] = []
        for entry in exits:
            row = answered.get((entry["net"], entry["layer"], _place(entry["at"])))
            self.exits.append(dict(entry, ok=bool(row and row.get("ok")),
                                   said=str(row.get("said") or "") if row else "the stage gave no answer for this exit"))
            if row and entry["area"] in self.taken:
                # allowed: at an exit the stage did NOT meet, copper the area held that hung on its exits before the
                # stage; at ANY exit, an exit's own hair (`hairs`: no area holds it - it may go also where the board's
                # copper met the stub one grid point beyond the exit's point) - nothing else the stage names
                mine = {str(uuid) for uuid in hairs or ()}
                if not row.get("ok"):
                    mine |= set((stubs or {}).get(entry["area"]) or ())
                self.taken[entry["area"]] += [str(uuid) for uuid in row.get("taken_off") or [] if str(uuid) in mine]
        self.taken = {name: sorted(set(uuids)) for name, uuids in self.taken.items()}
        allowed = sorted({uuid for uuids in self.taken.values() for uuid in uuids})
        basis = before if not allowed or without is None else without(allowed)
        if self.board is None:
            self.after: Dict[str, dict] = {}
            self.changes: Dict[str, List[str]] = {area.id: [] for area in self.giants}
            self.unchanged: Dict[str, Optional[bool]] = {area.id: None for area in self.giants}
            self.gone, self.altered = [], []
        else:
            self.after = {area.id: lock.facts(self.board, area) for area in self.giants}
            # what a giant IC holds is held against what it held BEFORE - less the stubs of the exits nobody met,
            # which the stage took off and named (D-099): exactly that removal is no change, anything else is
            self.changes = {area.id: lock.changed(basis[area.id], self.after[area.id]) for area in self.giants}
            self.unchanged = {name: not sentences for name, sentences in self.changes.items()}
            now = {str(item.uuid): _fields(item) for item in (*self.board.tracks, *self.board.vias)}
            self.gone = sorted(uuid for uuid in locked if uuid not in now and uuid not in allowed)
            self.altered = sorted(uuid for uuid in locked if uuid in now and now[uuid] != locked[uuid])
        # every connection between areas is routed between boundary pins: a net with pins on two giant ICs or more is
        # routed where the stage published a board, KiCad counts no open connection of it and each of its pins is met
        open_nets = set(self.run.get("nets_open") or [])
        holders: Dict[str, List[str]] = {}
        met: Dict[str, bool] = {}
        for entry in self.exits:
            if entry["area"] not in holders.setdefault(entry["net"], []):
                holders[entry["net"]].append(entry["area"])
            met[entry["net"]] = met.get(entry["net"], True) and entry["ok"]
        self.between = [{"net": net, "areas": sorted(names, key=natural_key),
                         "routed": self.board is not None and net not in open_nets and met[net]}
                        for net, names in sorted(holders.items(), key=lambda item: natural_key(item[0])) if len(names) >= 2]

    @property
    def open(self) -> int:
        """KiCad's own count of the connections that are open on the board the stage published."""
        return int(self.run.get("connections_open") or 0)

    @property
    def state(self) -> str:
        """"refused": no board is published (the judge refused the stage's board - and, where the job fell back, v1's
        own too); "changed": a giant IC holds something else than before, or locked copper is gone or altered (never a
        result); "open": a connection or a pin is left - and ALWAYS where the areas were given up (`given_up`: the
        published board is v1's own, no area is joined on it); "joined": the board is routed and every giant IC is as
        it was."""
        if self.board is None:
            return "refused"
        if self.gone or self.altered or not all(self.unchanged.values()):
            return "changed"
        if self.given_up is not None:                      # v1's own board: no area is joined on it, whatever is routed
            return "open"
        if self.open or self.run.get("nets_open") or not all(entry["ok"] for entry in self.exits):
            return "open"
        return "joined"

    def timing(self) -> dict:
        """The seconds of the stage - kept out of `as_dict`: a result carries no clock."""
        return {"seconds": self.run.get("seconds"), "stages": dict(self.run.get("times") or {})}

    def as_dict(self) -> dict:
        """The result as JSON-ready data (no clock)."""
        by_area: Dict[str, List[dict]] = {}
        for entry in self.exits:
            by_area.setdefault(entry["area"], []).append(entry)
        names = {area.id for area in self.giants}
        told = self._told(by_area, names)
        if self.board is not None and any(reserve_module.in_force(area) for area in self.giants):
            # A-105: what of the board passes through what each giant IC keeps free - the nets through every channel,
            # the vias on every via site (the key stands only where a giant IC reserves something)
            told["reserved"] = [dict(area=area.id, **reserve_module.passing(self.board, area,
                                                                             own=self.whose["held"].get(area.id) or ()))
                                for area in self.giants if reserve_module.in_force(area)]
        return told

    def _told(self, by_area: Dict[str, List[dict]], names: set) -> dict:
        return {
            "schema": SCHEMA, "state": self.state,
            "areas": [{"id": area.id, "giant": area.id in names, "why_not": self.why_not.get(area.id),
                       "proof": (area.proof or {}).get("state"),
                       "pins": len(by_area.get(area.id) or []),
                       "pins_reached": sum(1 for entry in by_area.get(area.id) or [] if entry["ok"]),
                       # None: no giant IC - nothing is compared; and where the stage published no board
                       "unchanged": self.unchanged.get(area.id), "changed": list(self.changes.get(area.id) or []),
                       # D-099: the stubs of this area's exits that nobody met - taken off by the stage at its last
                       # settle (uuids); the pins are `ok: false` under `exits`, their connections count open
                       "exits_taken_off": list(self.taken.get(area.id) or []),
                       "holds": ({kind: len(self.before[area.id][kind]) for kind in ("parts", "tracks", "vias")}
                                 if area.id in names else None)} for area in self.areas],
            "between_areas": self.between,
            # KiCad's own count on the board the stage published (the whole board: what lies between the giant ICs,
            # and the nets of the areas that are open ground)
            "connections": {"total": self.run.get("connections_total"), "open": self.run.get("connections_open")},
            "nets_open": list(self.run.get("nets_open") or []),
            "exits": [{"area": entry["area"], "net": entry["net"], "pin": list(entry["at"]), "layer": entry["layer"],
                       "current_a": entry.get("current_a"), "ok": entry["ok"], "said": entry["said"]} for entry in self.exits],
            # `gone`, `changed`: the LOCKED items the published board does not have, or has as another track or via
            # `taken_off`: what the areas that are no giant IC held and the job took off BEFORE the stage - their
            # exits and what hung on them, and everything of an area whose own board KiCad refused
            "copper": {"locked": len(self.whose["laid"]) - len(self.whose["ways"]), "ways_out": len(self.whose["ways"]),
                       "taken_off": len(self.whose.get("taken") or []),
                       "of_the_input": dict(self.whose["of_the_input"]), "gone": list(self.gone), "changed": list(self.altered)},
            # the stage's own answer, as it gave it (pcbx.route.closure.said); its `exits` stand above, each with its area
            "closure": {key: self.closure.get(key) for key in ("inside", "through", "unserved", "blamed", "locked", "open",
                                                                "second_router")},
            # `given_up`: null - the stage ran under the closure; else what THAT run ended with (its exit code, its
            # judge's word, where its files are kept, the copper it was handed) before v1's own stage ran in its
            # place: `exit_code`, `result` and `gate` beside it are then those of v1's own run
            "stage": {"command": "route", "exit_code": self.exit_code, "result": self.run.get("result"),
                      "against": self.against, "moved_parts": list(self.moved), "gate": self.run.get("gate"),
                      "given_up": self.given_up},
            "notes": list(self.notes),
        }


def join(board_path, areas: Sequence[Area], *, out, came=None, time_limit_s: Optional[float] = None,
         log: Optional[Callable[[str], None]] = None, fall_back: bool = True) -> Joined:
    """THE BOARD-LEVEL JOB between the giant ICs among `areas` (see the module text). `board_path`: the board that
    carries the areas' copper (the one `pcbx area prove` wrote last) - read, never written; `out`: the folder of the
    stage's run (new, empty, or an earlier run's); `came`: the board as it came, before the flow laid anything - None:
    the board itself; `time_limit_s`: the stage's own limit (None: none); `fall_back`: where the stage's judge refuses
    the board under the closure, v1's own stage runs once more without the areas' copper (the module text) - False:
    the job ends `refused`.
    AreaError where the job cannot be done at all: the switch is off, no area is a giant IC, an area changed since its
    proof, the stage refuses its input, no closure in this tree. A stage that ends with an internal error is passed
    on as one (RuntimeError; its traceback is in `out`/error.txt)."""
    if not improve.on(SWITCH):
        raise AreaError(f"the board-level job between areas is a change of v2 behind the switch {SWITCH}: it is neither "
                        f"kept nor tried (PCBX_TRY={SWITCH})")
    from ..run import EXIT_BUG, EXIT_INPUT, EXIT_NO_OUTLINE
    try:
        from ..route import closure as closure_module
    except ImportError as error:
        raise AreaError("the board-level job is v1's route stage under a closure (pcbx.route.closure, task B-307): this "
                        f"tree does not have it yet ({error})") from error
    for name in (closure_module.SWITCH, closure_module.confined.SWITCH):
        if not improve.on(name):
            raise AreaError(f"the board-level job needs the route stage's closure, and the switch {name} is neither kept "
                            f"nor tried (PCBX_TRY={SWITCH},{closure_module.SWITCH},{closure_module.confined.SWITCH})")
    lines: List[str] = []
    notes: List[str] = []

    def say(text: str) -> None:
        lines.append(text)
        if log is not None:
            log(text)

    board_path = Path(board_path)
    came_path = None if came is None else Path(came)
    if came_path is not None and not came_path.is_file():
        raise AreaError(f"the board as it came is no file: {came_path}")
    board = Board.load(board_path)
    found, why_not = giants(areas)
    if not found:
        raise AreaError("no area of this board is a giant IC - locked, sound and proven (`pcbx area prove`): "
                        + ("; ".join(f"{name}: {why}" for name, why in list(why_not.items())[:6]) or "it has no area"))
    for area in found:                                     # the board is the one the area was proven on - or it is refused
        written = (area.proof or {}).get("fingerprint")
        if written and written != lock.fingerprint(board, area):
            raise AreaError(f"area {area.id} holds something else on this board than its proof wrote down: it was changed "
                            f"after it was proven - prove it again (`pcbx area prove --id {area.id}`)")
    before = {area.id: lock.facts(board, area) for area in found}
    closure, exits = closure_of(found, notes)
    came_board = None if came_path is None else Board.load(came_path)
    whose = copper_of(board, areas, found, came_board)
    moved = [] if came_board is None else moved_of(board, came_board)
    ways = set(whose["ways"])
    # WHAT OF THE FLOW's COPPER NO AREA HOLDS (the module text: the hair by which an exit's stub reaches beyond its
    # area's edge and comes back to the exit's own point). `hangers`: what ends on nothing with the copper of the areas
    # that are NO giant IC set aside - it hung on that copper alone and goes with it, before the stage. `hairs`: what
    # ends on nothing only with the giant ICs' copper aside as well - a giant IC's own exit hair: it STAYS, locked (the
    # stage meets the exit on it), and is the one piece no area holds that the stage may take off with an exit
    giants_hold = {uuid for uuids in whose["held"].values() for uuid in uuids}
    orphans = sorted(set(whose["laid"]) - ways - giants_hold)
    hangers: List[str] = []
    hairs: List[str] = []
    if orphans:
        aside = Board.load(board_path)
        _take_off(aside, ways)
        hangers = loose_ends(aside, orphans)
        left_over = [uuid for uuid in orphans if uuid not in set(hangers)]
        if left_over:
            _take_off(aside, [*hangers, *giants_hold])
            hairs = loose_ends(aside, left_over)
    # AN AREA THAT IS NO GIANT IC HANDS ON NO COPPER THAT ENDS ON NOTHING (measured 2026-12-09 on public_rp2040_minimal:
    # the 41 exits of an MCU area that was not proven went on as ways out, the stage's sweep left them - `pads of the
    # net would be parted` - and its judge spent seven judgements of a 600 s row on KiCad's track_dangling, until the
    # row ended refused with no board): its exits and what hangs on them are taken off BEFORE the stage, back to the
    # first pad, via or junction (`hanging`: `loose_ends`, or the stage's own walk by KiCad's count where the tree has
    # it - A-106); and where KiCad refused the area's own board, ALL the copper its proof laid goes - the stage's judge
    # would name it again. What stays goes on as ways out, as before.
    working, taken, said_of = None, [], {}
    if ways or hangers:
        working = Board.load(board_path)
        _take_off(working, hangers)
        refused = set()
        for area in areas:
            if area.id in why_not and (area.proof or {}).get("kicad_ok") is False and len(area.polygon) >= 3:
                tracks, vias = lock.copper(working, area)
                mine = sorted(str(item.uuid) for item in (*tracks, *vias) if str(item.uuid) in ways)
                refused.update(mine)
                said_of[area.id] = [len(mine), 0]
        _take_off(working, refused)
        loose = hanging(working, sorted(ways - refused))       # (A-106: by KiCad's count where the tree has the stage's walk)
        _take_off(working, loose)
        taken = sorted(refused | set(loose) | set(hangers))
        if not taken:
            working = None                                 # nothing to take off: the stage is handed the board as it is
    for area in areas:
        if area.id not in why_not:
            continue
        there = went = 0
        if ways and len(area.polygon) >= 3:
            tracks, vias = lock.copper(board, area)
            mine = {str(item.uuid) for item in (*tracks, *vias) if str(item.uuid) in ways}
            went = len(mine & set(taken))
            there = len(mine) - went
        notes.append(f"area {area.id} is no giant IC - {why_not[area.id]}: it is open ground for the board-level job"
                     + (f", and the copper the flow laid there ({there} track{'s' if there != 1 else ''} and vias) is not "
                        f"locked: the stage goes on from it, and what of it hangs on nothing at the end is swept" if there
                        else (", and what it holds stays as copper of the input" if came_path is None else ""))
                     + ((f"; {went} more were taken off before the stage - " + (
                         "KiCad refused the area's own board, nothing of its proof goes on" if area.id in said_of
                         else "its exits and what hung on them: copper that ends on nothing is handed to no stage")) if went else ""))
    if hangers:
        notes.append(f"{len(hangers)} track{'s' if len(hangers) != 1 else ''} and vias of the flow's copper that no area holds "
                     f"hung on the copper of an area that is no giant IC alone - the hair by which an exit's stub reaches "
                     f"beyond its area's edge on the router's grid - and {'were' if len(hangers) != 1 else 'was'} taken off "
                     f"before the stage with it")
    if hairs:
        notes.append(f"{len(hairs)} hair{'s' if len(hairs) != 1 else ''} at the exits of the giant ICs - the last piece of a "
                     f"stub that runs on to the router's grid point beyond the edge and comes back to the exit's own point; "
                     f"no area holds it - stay{'s' if len(hairs) == 1 else ''}, locked: the stage meets the exit on it, and "
                     f"may take it off with the exit (`areas[].exits_taken_off`)")
    if taken:
        gone_before = set(taken)
        whose = dict(whose, laid=[uuid for uuid in whose["laid"] if uuid not in gone_before],
                     ways=[uuid for uuid in whose["ways"] if uuid not in gone_before], taken=taken)
        ways = set(whose["ways"])
    for name, count in whose["of_the_input"].items():
        notes.append(f"area {name} holds copper that the board had as it came ({count} track{'s' if count != 1 else ''} and "
                     f"vias): copper of the input - the stage protects it as all copper of the input, it is not locked")
    items = {str(item.uuid): _fields(item) for item in (*board.tracks, *board.vias)}
    locked = {uuid: items[uuid] for uuid in whose["laid"] if uuid not in ways}
    against = THE_BOARD_ITSELF if came_path is None else AS_IT_CAME
    say(f"join: {len(found)} giant IC{'s' if len(found) != 1 else ''} ({', '.join(area.id for area in found)}) - "
        f"{len(closure['closed'])} closed polygons, {len(exits)} pins, {len(locked)} tracks and vias locked"
        + (f", {len(ways)} more go on as ways out (areas that are no giant IC)" if ways else "")
        + (f", {len(moved)} parts stand elsewhere than on the board as it came" if moved else "")
        + f"; v1's route stage under the closure, judged against {against}")
    result = (_stage(board_path, came_path, closure, whose, Path(out), time_limit_s, moved) if working is None
              else _stage(board_path, came_path, closure, whose, Path(out), time_limit_s, moved, working))
    if result.exit_code == EXIT_INPUT:
        raise AreaError(f"the route stage cannot use this board: {result.run.get('error') or result.run.get('message')}")
    if result.exit_code in (EXIT_BUG, EXIT_NO_OUTLINE):
        raise RuntimeError(f"the route stage under the closure ended with exit code {result.exit_code}: "
                           f"{result.run.get('error')} (its run folder: {result.out})")
    # D-099: the stubs of a giant IC's exits - what of its copper hangs on its exits before the stage - are the one
    # thing the stage may take off it (where nobody met the exit), and the compare is told what the area holds then:
    # `exit_stubs` - the stage's own walk where the tree has it (B-326: KiCad's count; asked with the step of the grid
    # the stage ran on), else `loose_ends` with the hairs set aside (a hair lies back on its own stub and holds its
    # end - BUILDER-B 2026-12-10)
    stubs = exit_stubs(board_path, found, whose, exits, hangers, hairs, reach=result.run.get("grid_step_mm"))

    def without(uuids: Sequence[str]) -> Dict[str, dict]:
        trimmed = Board.load(board_path)
        _take_off(trimmed, uuids)
        return {area.id: lock.facts(trimmed, area) for area in found}

    joined = Joined(areas, found, why_not, before, exits, whose, locked, result, against, lines, notes, moved,
                    stubs=stubs, without=without, hairs=hairs)
    if joined.state == "refused" and fall_back:
        # THE JOB NEVER ENDS WITH NO BOARD WHERE v1 ALONE HAS ONE (the CHECKER, 2026-12-09): the stage's judge refused
        # the board under the closure and the stage had no time left to mend it - the areas' copper is GIVEN UP and
        # v1's own route stage runs once more, as a run of its own with the same limit, on the board as the flow
        # placed it and without any copper of the flow. What the refused run wrote is kept in `under_the_closure/`.
        gate = joined.run.get("gate") if isinstance(joined.run.get("gate"), dict) else {}
        breaks = [f"{entry.get('rule')}: {entry.get('detail')}" for entry in (gate.get("breaks") or [])[:3]]
        why = ("the stage's judge refused the board under the closure" + (f" ({'; '.join(breaks)})" if breaks else "")
               + ": the areas' copper is given up and v1's own route stage runs on the board without it")
        say(f"join: {why}")
        kept = _set_aside(Path(out))
        bare = Board.load(board_path)
        _take_off(bare, [*whose["laid"], *(whose.get("taken") or [])] if came_path is not None else [])
        second = _stage(board_path, came_path, None, {"laid": [], "ways": []}, Path(out), time_limit_s,
                        moved if came_path is not None else (), bare if came_path is not None else None)
        if second.exit_code in (EXIT_BUG, EXIT_NO_OUTLINE, EXIT_INPUT):
            raise RuntimeError(f"v1's own route stage, run after the stage under the closure was refused, ended with exit "
                               f"code {second.exit_code}: {second.run.get('error')} (its run folder: {second.out})")
        gave_up = {area.id: "given up - it was a giant IC, and the stage's judge refused the board under the closure"
                   for area in found}
        notes.append(f"{why[0].upper()}{why[1:]} - no area's copper is on the published board, no pin is met; what the "
                     f"refused run wrote is in {kept}/")
        for area in found:                                 # their proofs do not hold on the board that is published:
            area.locked = False                            # whoever saves the areas beside it saves them as not locked
        first = {"exit_code": joined.exit_code, "gate": joined.run.get("gate"), "kept_in": kept,
                 "copper": {"locked": len(whose["laid"]) - len(whose["ways"]), "ways_out": len(whose["ways"]),
                            "taken_off": len(whose.get("taken") or [])}}
        joined = Joined(areas, [], dict(why_not, **gave_up), {}, [], {"laid": [], "ways": [], "held": {}, "of_the_input": {}},
                        {}, second, against, lines, notes, moved if came_path is not None else (), given_up=first)
    say(f"join: {joined.state} - the stage's exit code {joined.exit_code}, {joined.run.get('connections_open')} of "
        f"{joined.run.get('connections_total')} connections open, {sum(1 for entry in joined.exits if entry['ok'])} of "
        f"{len(joined.exits)} pins met"
        + (f"; CHANGED: {sum(1 for same in joined.unchanged.values() if not same)} giant ICs hold something else, "
           f"{len(joined.gone)} locked items are gone, {len(joined.altered)} altered" if joined.state == "changed" else ""))
    return joined


def _take_off(board, uuids: Sequence[str]) -> int:
    """The tracks and vias of `uuids` are taken off `board` (a copy of the job's own) -> how many went."""
    wanted = {str(uuid) for uuid in uuids}
    if not wanted:
        return 0
    there = [item for item in (*board.tracks, *board.vias) if str(item.uuid) in wanted]
    for item in there:
        board.remove(item)
    return len(there)


def _set_aside(out: Path, name: str = "under_the_closure") -> str:
    """What the refused run wrote into its folder - run.json, log.txt, REFUSED.md, the refused board, its tables - is
    moved into `out`/`name`/ before the folder is used for the next run (pcbx.run.Run replaces an earlier run's
    files). -> `name`."""
    aside = out / name
    shutil.rmtree(aside, ignore_errors=True)
    aside.mkdir(parents=True, exist_ok=True)
    for entry in sorted(out.iterdir()):
        if entry.name in (name, "work", "changed") or entry.name.startswith("."):
            continue
        if entry.name == "run.json":                       # it stays too: by it pcbx.run.Run knows the folder as a run's own
            shutil.copyfile(entry, aside / entry.name)
        else:
            shutil.move(str(entry), str(aside / entry.name))
    return name


def _stage(board_path: Path, came: Optional[Path], closure: Optional[dict], whose: dict, out: Path,
           time_limit_s: Optional[float], moved: Sequence[str] = (), working=None):
    """v1's WHOLE ROUTE STAGE UNDER THE CLOSURE - a run of its own in `out` (pcbx.run.Run, pcbx.route.run.lay: the
    call of BUILDER-B's B-307, as his row script makes it) -> its pcbx.run.RunResult. The run's INPUT is the board as
    it came, where one is named, and its working copy is the board that carries the areas' copper - `working` (a pcbx
    Board) where the job took something off first, else the file `board_path`; without `came` the input is that board
    itself. `whose["laid"]` is the copper of this run on it - locked, but `whose["ways"]`, the ways out; `moved` the
    parts a placement of the flow moved (declared to the judge). `closure` None: v1's OWN stage, no area closed and
    nothing declared - what the job falls back to where the judge refuses the board under the closure."""
    from ..route import run as route_run
    from ..run import EXIT_BUG, EXIT_INPUT, InputError, Run

    options = {"time_limit": time_limit_s, "images": False}
    try:
        frame = Run.start("route", came if came is not None else board_path, out=out, options=options, images=False)
    except InputError as error:
        raise AreaError(f"the route stage cannot begin: {error}") from error
    try:
        if came is not None:                               # the stages before this one laid the areas' copper
            if working is not None:
                working.save(frame.work.pcb_path, apply_moves=False)
            else:
                shutil.copyfile(board_path, frame.work.pcb_path)
        if closure is None:
            route_run.lay(frame, moved_parts=list(moved))
        else:
            route_run.lay(frame, moved_parts=list(moved), laid=list(whose["laid"]), ways_out=list(whose["ways"]),
                          closure=closure)
        return frame.finish()
    except InputError as error:                            # (a closure the stage cannot read is one: ClosureError)
        return frame.abort(error, EXIT_INPUT)
    except Exception as error:                             # a bug of the stage: its traceback is in error.txt
        return frame.abort(error, EXIT_BUG)


__all__ = ["SWITCH", "Joined", "closure_of", "copper_of", "giants", "join", "loose_ends", "moved_of"]
