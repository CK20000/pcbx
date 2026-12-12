"""
pcbx.tune.length - the length of a net as KiCad 9's DRC counts it (F4-3, task B-403; knowledge/research/
length_tuning.md section 2; swarm/INTERFACES.md B.3). Anyone in pcbx who reports a length uses THIS function, so
that pcbx has one length - the judge's.

    found = length(board, net, use_height=True)     {"total_mm", "tracks_mm", "vias_mm", "pad_to_die_mm", "vias",
                                                     "via_rows": [{"at", "counts_mm", "connected_on", "why"}]}
    table = lengths(board, nets=None)               {net: found} for the nets that have a track (or those named)
    via_height(board, first, second)                the stack distance KiCad counts between two copper layers
    length_of_points(points)                        the length of a run of straight pieces through these points -
                                                    what `length` counts for the segments laid on them (the
                                                    meander's geometry and its bookkeeping: C-610, B-402)

THE ARITHMETIC of KiCad 9.0.6 (`drc_test_provider_matched_length.cpp`; MEASURED on 2026-12-07 on the owner's H743
with a rule no net can meet - `(constraint length (max 0.001mm))` makes the DRC print its "actual" length of every
net, four decimals):

  tracks   every segment and arc of the net at its full centre-line length: nothing is cut off inside pads or
           vias, segments that lie on each other are not merged; an arc is its radius times its angle;
  vias     the stack distance between the OUTERMOST layers on which the via is connected to a track, an arc, a via
           or a pad of its net (the fill of a zone does not count) - centre of copper to centre of copper: half the
           copper thickness of those two layers and everything between in full. BUT 9.0.6 looks for those layers by
           counting from the id of the via's top layer to the id of its bottom layer, and since KiCad 9 the ids are
           F.Cu 0, B.Cu 2, In1.Cu 4, In2.Cu 6, ...: of a THROUGH via only F.Cu and B.Cu are ever looked at. So a
           through via counts the whole F.Cu - B.Cu distance when it is connected on F.Cu AND on B.Cu, and NOTHING
           otherwise: a via that changes between an outer and an inner layer, or between two inner layers, counts
           0 mm. (Measured: /USB_DP 47.9256 mm = its tracks alone, with two such vias; /SPI1_MOSI 17.1794 =
           15.6148 + 1.5646 with one via from F.Cu to B.Cu.) pcbx counts what the judge counts - the same loop over
           the same ids. Nothing for any via where the project's `use_height_for_length_calcs` is off.
           A BOARD WITHOUT A STACK-UP IN ITS FILE gets KiCad's default one (MEASURED 2026-12-07, B-403, on
           public_devobordo - 14 nets differed by 0.02 mm a via - and on boards made for it, work/BUILDER-C/
           scratch/b403/probe_default_stackup.py): copper of 0.035 mm on every layer, a solder mask of 0.01 mm for
           each of F.Mask and B.Mask the board's layer list has, and the dielectrics share what is left of the
           board's thickness in equal parts (in whole nanometres). A via through 1.6 mm of two layers with both
           masks counts 1.545 mm, with one mask 1.555, with none 1.565.
           A DIELECTRIC OF SEVERAL SHEETS (`addsublayer` in the file) counts with every one of them (MEASURED by
           CHECKER-2 on tinytapeout_rp2040, 2026-12-07: two sheets of 0.06813 mm under each outer layer - every via
           counted 0.13626 mm short, 68 nets; pcbx.board's stack-up reads the first sheet alone, so the figures
           are read here from the file's own stack-up);
  pads     the pad-to-die length of every pad of the net (`die_length` of the pad in the board file), one pad's
           figure as the file has it, a negative one too - and their SUM IN A SIGNED 32-BIT NUMBER OF NANOMETRES:
           it wraps at 2147.483647 mm (MEASURED 2026-12-07, B-403: the file of hackrf_one carries -1518.485687 mm
           on many pads; two such pads of one net are +1257.995922 mm for KiCad 9.0.6, two pads of 1200 mm are
           -1894.967296 mm; scratch/b403/probe_pad_to_die.py). The tracks and the vias are added to that sum in
           a wider number (2100 mm of pad-to-die and 100 mm of track are 2200 mm: probe_total_wrap.py). A net
           whose length comes out negative is negative for KiCad too - no length can be matched against it.

Two items are connected when their copper OVERLAPS on a common layer - KiCad's collision test is strict, in whole
nanometres: a track when its centre line comes nearer to the via's centre than its half width plus the land's
radius, a pad when its copper comes nearer than the land's radius, a second via when the two lands overlap. Copper
that only TOUCHES is not connected. (MEASURED 2026-12-07 on /GND of the H743: the via at (141.62, 112.98) stands
exactly 0.2 mm - its land's radius - from the pad C113.2, and KiCad does not count its height: 30.1842 mm where a
test with a tolerance gave 31.7488.)
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, Point

NM = 1e6                      # KiCad counts in whole nanometres
DEFAULT_COPPER_MM = 0.035     # the copper thickness KiCad gives a layer of a board without a stack-up of its own
DEFAULT_MASK_MM = 0.01        # ... and the thickness it gives each solder mask such a board has (measured, module text)
MASKS = ("F.Mask", "B.Mask")
INT32 = 2 ** 31               # KiCad 9.0.6 adds a net's pad-to-die lengths in a signed 32-bit number of nanometres


def layer_ids(board) -> Dict[str, int]:
    """KiCad 9's ids of the copper layers of a board: F.Cu 0, B.Cu 2, In1.Cu 4, In2.Cu 6, ..."""
    ids: Dict[str, int] = {}
    for name in board.copper_layers:
        if name == "F.Cu":
            ids[name] = 0
        elif name == "B.Cu":
            ids[name] = 2
        else:
            digits = "".join(character for character in name if character.isdigit())
            ids[name] = 2 + 2 * int(digits) if digits else 4
    return ids


def _stack(board) -> List[Tuple[str, List[int]]]:
    """The stack-up of the board's file, top to bottom: (layer, the thickness of each of its sub-layers in nm). A
    dielectric of several sheets is ONE node there - `(layer "dielectric 1" (type "prepreg") (thickness a) ...
    addsublayer (thickness b) ...)`: the word `addsublayer`, then the next sheet's own figures - and KiCad adds
    every sheet (`BOARD_STACKUP::GetLayerDistance`). [] where the file has no stack-up."""
    try:
        layers = board.root.child("setup").child("stackup").children("layer")
        return [(layer.atoms()[0].value, [int(round(sheet.atoms()[0].as_float() * NM)) for sheet in layer.children("thickness")])
                for layer in layers]
    except (AttributeError, IndexError, TypeError, ValueError):
        return []


def via_height(board, first: str, second: str) -> float:
    """The stack distance KiCad counts between two copper layers: from the middle of the one's copper to the middle
    of the other's - half of each copper thickness and everything between in full, a dielectric with every one of
    its sub-layers. 0 for one and the same layer."""
    if first == second:
        return 0.0
    stackup = board.stackup
    if stackup is not None and stackup.defined_in_file:
        stack = _stack(board)
        names = [name for name, _sheets in stack]
        if first in names and second in names:            # the file's own figures, in whole nanometres as KiCad adds them
            top, bottom = sorted((names.index(first), names.index(second)))
            total = sum(sheet // 2 for place in (top, bottom) for sheet in stack[place][1])
            total += sum(sheet for _name, sheets in stack[top + 1:bottom] for sheet in sheets)
            return total / NM
        return float(stackup.distance(first, second)) + (float(stackup.copper_thickness(first)) + float(stackup.copper_thickness(second))) / 2.0
    # no stack-up in the file: KiCad builds one from the board's thickness - copper of 0.035 mm on every layer, 0.01 mm
    # for each solder mask the board has, the dielectrics sharing what is left in equal parts, in whole nanometres
    # (MEASURED against KiCad 9.0.6, B-403: module text)
    copper = list(board.copper_layers)
    if first not in copper or second not in copper or len(copper) < 2:
        return 0.0
    one_copper = int(round(DEFAULT_COPPER_MM * NM))
    one_mask = int(round(DEFAULT_MASK_MM * NM))
    left = int(round(float(board.thickness or 1.6) * NM)) - len(copper) * one_copper - _masks(board) * one_mask
    gap = max(0, left) // (len(copper) - 1)
    steps = abs(copper.index(first) - copper.index(second))
    return (steps * gap + (steps - 1) * one_copper + one_copper) / NM


def _masks(board) -> int:
    """How many solder masks the board has - F.Mask, B.Mask in the `(layers ...)` list of its file. Both where the
    list cannot be read: a board KiCad makes has both."""
    try:
        names = {entry.items[1].value for entry in board.root.child("layers").children() if len(entry.items) > 1}
    except (AttributeError, IndexError, TypeError):
        return len(MASKS)
    return sum(1 for name in MASKS if name in names)


def _centre_line(track):
    points = [tuple(point) for point in track.points]
    return LineString(points) if len(points) > 1 and points[0] != points[-1] else Point(points[0])


def _connected_on(via, layer: str, tracks: Sequence[object], vias: Sequence[object], pads: Sequence[object]) -> bool:
    """Does copper of the via's own net - a track, an arc, another via, a pad - touch the via on this layer?"""
    spot = Point(via.x, via.y)
    land = float(via.size) / 2.0

    def overlaps(gap: float, reach: float) -> bool:       # strictly nearer than the two half sizes together, in nm
        return int(round(gap * NM)) < int(round(reach * NM))
    for track in tracks:
        if track.layer == layer and overlaps(_centre_line(track).distance(spot), land + float(track.width) / 2.0):
            return True
    for other in vias:
        if other is not via and layer in other.layers and \
                overlaps(math.hypot(other.x - via.x, other.y - via.y), land + float(other.size) / 2.0):
            return True
    for pad in pads:
        if layer in pad.copper_layers:
            shape = pad.polygon(layer)
            if shape is not None and not shape.is_empty and overlaps(shape.distance(spot), land):
                return True
    return False


def _track_mm(track) -> float:
    """The centre-line length of a segment - or of an arc as KiCad counts it: its radius times its angle.
    (pcbx.geom.arc_length adds up a polyline that keeps within 0.0002 mm of the arc: a quarter turn of 2 mm radius
    comes out 0.0001 mm short - MEASURED 2026-12-07 - and a net with a dozen arcs would differ from KiCad's own
    length by more than the 0.001 mm that F4-3 allows.)"""
    if getattr(track, "kind", "") != "arc" or getattr(track, "mid", None) is None:
        return float(track.length)
    from ..geom import arc_centre
    start, mid, end = tuple(track.start), tuple(track.mid), tuple(track.end)
    centre = arc_centre(start, mid, end)
    if centre is None:                                    # three points on a line: a segment
        return math.hypot(end[0] - start[0], end[1] - start[1])
    cx, cy, radius = centre
    first = math.atan2(start[1] - cy, start[0] - cx)
    middle = math.atan2(mid[1] - cy, mid[0] - cx)
    last = math.atan2(end[1] - cy, end[0] - cx)
    turn = 2.0 * math.pi
    if start == end:
        sweep = turn                                      # a whole circle
    elif (middle - first) % turn <= (last - first) % turn:
        sweep = (last - first) % turn                     # counter-clockwise through the middle point
    else:
        sweep = (first - last) % turn                     # clockwise
    return float(radius) * sweep


def _die_length(pad) -> float:
    node = getattr(pad, "node", None)
    try:
        return float(node.fvalue("die_length", 0.0)) if node is not None else 0.0
    except (AttributeError, TypeError, ValueError):
        return 0.0


def _die_sum(pads: Sequence[object]) -> float:
    """The pad-to-die lengths of a net's pads as KiCad 9.0.6 adds them: in a signed 32-bit number of nanometres - the
    sum wraps at 2147.483647 mm (module text). One pad's own figure is taken as the file has it."""
    total = sum(int(round(_die_length(pad) * NM)) for pad in pads)
    return ((total + INT32) % (2 * INT32) - INT32) / NM


def length_of_points(points: Sequence[Sequence[float]]) -> float:
    """The length of a run of straight pieces through `points` ([(x, y), ...], mm): every piece in full - what
    KiCad counts for these points laid as track segments, so that the geometry of a meander (C-610), the
    bookkeeping of the tuning (B-402) and the judge have ONE length (INTERFACES B.7). The points are taken as
    KiCad stores them - whole nanometres - BEFORE the length is counted; nothing is added for a track's round
    ends. A straight piece broken into several on the same line is as long as before; fewer than two points
    are 0. Pure: no board, no file."""
    stored = [(round(float(point[0]), 6), round(float(point[1]), 6)) for point in points]
    return math.fsum(math.hypot(end[0] - start[0], end[1] - start[1]) for start, end in zip(stored, stored[1:]))


def length(board, net: str, use_height: bool = True, _items: Optional[tuple] = None) -> dict:
    """The length of a net as KiCad 9's DRC counts it (module text). `use_height`: the project's
    `use_height_for_length_calcs` (KiCad's default: on)."""
    if _items is None:
        tracks = [track for track in board.tracks if track.net == net]
        vias = [via for via in board.vias if via.net == net]
        pads = [pad for pad in board.pads(net)]
    else:
        tracks, vias, pads = _items
    ids = layer_ids(board)
    order = list(board.copper_layers)
    tracks_mm = math.fsum(_track_mm(track) for track in tracks)
    rows: List[dict] = []
    vias_mm = 0.0
    for via in sorted(vias, key=lambda item: (item.x, item.y)):
        spans = list(via.layers)
        top, bottom = ids.get(spans[0], 0), ids.get(spans[-1], 2)
        looked_at = [name for name in order if name in spans and top <= ids[name] <= bottom]      # 9.0.6's loop over the ids
        on = [name for name in looked_at if _connected_on(via, name, tracks, vias, pads)]
        counts = via_height(board, on[0], on[-1]) if use_height and len(on) > 1 else 0.0
        if not use_height:
            why = "the project counts no via height (use_height_for_length_calcs is off)"
        elif counts > 0.0:
            why = f"connected on {on[0]} and {on[-1]}"
        elif len(looked_at) < 2:
            why = "KiCad 9.0.6 looks at no two layers of this via (it counts layer ids from the top to the bottom layer)"
        else:
            why = (f"KiCad 9.0.6 looks at {' and '.join(looked_at)} only: connected on "
                   f"{' and '.join(on) if on else 'neither'}")
        rows.append({"at": [round(float(via.x), 6), round(float(via.y), 6)], "counts_mm": round(counts, 6), "connected_on": on, "why": why})
        vias_mm += counts
    die_mm = _die_sum(pads)
    return {"total_mm": round(tracks_mm + vias_mm + die_mm, 6), "tracks_mm": round(tracks_mm, 6), "vias_mm": round(vias_mm, 6),
            "pad_to_die_mm": round(die_mm, 6), "vias": sum(1 for row in rows if row["counts_mm"] > 0.0), "via_rows": rows}


def lengths(board, nets: Optional[Sequence[str]] = None, use_height: bool = True) -> Dict[str, dict]:
    """`length` of many nets at once: those named, or every net that has a track."""
    tracks: Dict[str, List[object]] = {}
    vias: Dict[str, List[object]] = {}
    for track in board.tracks:
        tracks.setdefault(track.net, []).append(track)
    for via in board.vias:
        vias.setdefault(via.net, []).append(via)
    pads = board.net_pads()
    wanted = sorted(net for net in tracks if net) if nets is None else list(nets)
    return {net: length(board, net, use_height, (tracks.get(net, []), vias.get(net, []), pads.get(net, []))) for net in wanted}


def height_counts(project) -> bool:
    """The project's `use_height_for_length_calcs` (board.design_settings.rules of <stem>.kicad_pro); KiCad's default
    - on - where the file does not say."""
    import json
    from pathlib import Path
    try:
        path = Path(project.dir) / f"{project.name}.kicad_pro"
        settings = json.loads(path.read_text(encoding="utf-8"))
        value = settings["board"]["design_settings"]["rules"].get("use_height_for_length_calcs")
        return True if value is None else bool(value)
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return True
