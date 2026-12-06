"""
pcbx.route.exact - the exact geometric check before anything is written (written by BUILDER-B for BUILDER-A's
router core, task B-306; signatures as BUILDER-A asked for them on 2026-12-01).

    exact = Exact(board, rules, regions=())
    problems = exact.check(candidates, ignore=())        [] = clean
    exact.add(item)   exact.remove(item_or_uuid)   exact.rebuild()
    exact.check(candidates, ignore, limit=1)   exact.clean(candidates, ignore) -> bool      the fast questions

A CANDIDATE is copper that is not on the board yet, a plain dict (mm, board coordinates, canonical layer names):

    {"kind": "track", "net": "/SPI1_SCK", "layer": "F.Cu", "start": (x, y), "end": (x, y), "width": 0.15}
    {"kind": "via", "net": "/SPI1_SCK", "at": (x, y), "size": 0.4, "drill": 0.2, "layers": ("F.Cu", "B.Cu")}

A PROBLEM is a dict with KiCad's own DRC type name:

    {"type": "clearance" | "shorting_items" | "hole_clearance" | "hole_to_hole" | "copper_edge_clearance" |
             "items_not_allowed" | "track_width" | "via_diameter" | "drill_out_of_range" | "annular_width" |
             "via_in_pad" | "region" | "solder_mask_bridge",
     "index": position of the candidate in the list, "other": "track of /X on F.Cu" | "pad U1.3" | "hole of J401.MP" |
     "board edge" | "rule area GROMMET_4" | "candidate 3" ..., "other_net", "other_uuid", "layer", "value": measured mm,
     "limit": required mm, "at": (x, y)}

What is checked (HR-TOOL-01, HR-MFG-05, HR-SI-07, HR-SI-08; CASE-013):

    copper to copper     against pads, tracks, vias and copper graphics of OTHER nets on the same layer, with
                         `rules.clearance` for the pair - net classes, custom rules of the .kicad_dru and a pad's
                         local clearance (Pad.clearance_override). Copper that touches is "shorting_items".
    copper to holes      a track or a via land to the wall of every drilled hole of another net - plated, non-plated
                         and via holes - with `rules.hole_clearance`; and the hole of a new via to copper of other nets
    hole to hole         the drill of a new via to every other round drill, whatever the net
    copper to the edge   to the board outline and its cut-outs (the centre lines of Edge.Cuts) and to the graphics
                         on the Margin layer WITH their stroke - KiCad measures to the drawn line there (CHECKER-B's
                         verification of B-306: 20 of 20 steps inside the half stroke of pw_test1's rectangle);
                         `rules.board["edge_clearance"]`; copper outside the outline. B-366 (behind the switch
                         L-762): the lines are the Edge.Cuts centre lines AS THE FILE HAS THEM where the outline's
                         boundary is not them - `Board.outline` chains the lines by snapping their end points to
                         0.01 mm (`_edge_lines_as_filed`)
    rule areas           a track in an area that forbids tracks on that layer, a via in one that forbids vias: any
                         overlap ("items_not_allowed"); areas with holes keep their holes (CASE-008)
    sizes                track width, via diameter, drill and annular ring against the minima in force for the net
    via in pad           the hole of a new via over an SMD pad - reported as "via_in_pad"; the caller decides by the
                         manufacturing profile. `Exact.tabs` ({pad name: net}, B-358 behind L-756; empty unless the
                         caller fills it from pcbx.route.tabs.pads): the hole of a via OF THAT NET over that pad is
                         not reported - the owner's `via_in_pad: tabs` (ACCEPTANCE_NOTES N-029)
    regions              zones named in `regions` (supply regions on the power layer) are hard copper of their net:
                         a land of another net must stay outside the fill by the larger of the zone clearance and
                         the pair's clearance ("region"). Other zone fills are no obstacle: KiCad refills them.
                         Name REGIONS only: a board-wide supply zone is a plane (board.supply_planes, ACCEPTANCE_NOTES
                         N-021) - vias of other nets pass it, and as a region it would refuse every one of them.
    solder mask          ONLY WITH THE SWITCH L-726 ON (pcbx.improve; tasks B-322, B-322R): copper of a second
                         net under an opening that is drawn on F.Mask / B.Mask, and copper of another net
                         inside a pad's own mask opening - KiCad's "solder_mask_bridge". The numbers are
                         the board's and the project's own (`_Masks` below); a drawn opening is measured
                         as copper is - a centre geometry with a radius, a circle and an arc by centre and
                         radius. Such a problem carries "close": the radius round "at" that the search
                         should leave on that layer.

Candidates are checked against the board AND against each other. Items of one net never clash (hole to hole
excepted: two drills are two drills).

How distances are measured - no hidden margin (HR-TOOL-01: "the search runs with margin 0"):
every piece of copper is a centre geometry with a radius - a track is its centre line with half its width, a via and
a round pad are a point with a radius, an oval pad and a slot are a line with a radius; only pads of other shapes
are polygons (as pcbx.board has them, round parts within 0.001 mm). A distance is the exact distance of the centre
geometries less the two radii; it is compared with the limit with a tolerance of 1e-6 mm. A track exactly at the
clearance is clean.

The index: the centre geometries of all layers in one shapely STRtree with numpy columns beside it (each row knows
the layers it is on, so a via is one query), a second one for the holes and one for the SMD pads. `add` puts new
copper into a small table of its own, `remove` marks rows as gone; after 400 additions the big tree is built again.
"""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points

from .. import geom, improve

EPS = 1e-6
INNER_RADIUS = 1.0        # copper up to this radius takes the quick test against the board edge
Pt = Tuple[float, float]


class _Table:
    """Obstacles (the copper of all layers, or the holes of the board): rows as Python lists, frozen into numpy
    columns and a shapely STRtree. Every row carries the range of copper layers it is on (`lo` .. `hi`, indices
    in stack order), so that one query serves a via that spans several layers."""
    __slots__ = ("geoms", "radius", "net", "kind", "label", "uuid", "extra", "lo", "hi", "round", "dirty", "_g", "_r",
                 "_lo", "_hi", "_dead", "_tree", "max_radius")

    def __init__(self):
        self.geoms: List[object] = []
        self.radius: List[float] = []
        self.net: List[str] = []
        self.kind: List[str] = []
        self.label: List[str] = []
        self.uuid: List[Optional[str]] = []
        self.extra: List[float] = []          # pad clearance override / zone clearance of a region
        self.lo: List[int] = []
        self.hi: List[int] = []
        self.round: List[bool] = []           # holes: a round drill (hole-to-hole counts round drills)
        self.dirty = True
        self._g = self._r = self._lo = self._hi = self._dead = self._tree = None
        self.max_radius = 0.0

    def __len__(self) -> int:
        return len(self.geoms)

    def append(self, geometry, radius, net, kind, label, lo, hi, uuid=None, extra=0.0, is_round=True) -> int:
        self.geoms.append(geometry)
        self.radius.append(float(radius))
        self.net.append(net or "")
        self.kind.append(kind)
        self.label.append(label)
        self.uuid.append(uuid)
        self.extra.append(float(extra or 0.0))
        self.lo.append(lo)
        self.hi.append(hi)
        self.round.append(bool(is_round))
        self.dirty = True
        return len(self.geoms) - 1

    def kill(self, row: int) -> None:
        """Take a row of a frozen table out of every later answer (the row itself stays where it is)."""
        self.freeze()
        self._dead[row] = True
        self.uuid[row] = None

    def drop(self, uuid: str) -> int:
        """Remove the rows of a uuid (the row numbers of the table change: only for the small table of additions)."""
        keep = [i for i, value in enumerate(self.uuid) if value != uuid]
        dropped = len(self.uuid) - len(keep)
        if dropped:
            for name in ("geoms", "radius", "net", "kind", "label", "uuid", "extra", "lo", "hi", "round"):
                column = getattr(self, name)
                setattr(self, name, [column[i] for i in keep])
            self.dirty = True
        return dropped

    def freeze(self) -> None:
        if not self.dirty:
            return
        count = len(self.geoms)
        self._g = np.array(self.geoms, dtype=object) if count else np.empty(0, dtype=object)
        self._r = np.array(self.radius, dtype=float)
        self._lo = np.array(self.lo, dtype=np.int16)
        self._hi = np.array(self.hi, dtype=np.int16)
        self._dead = np.zeros(count, dtype=bool)
        self._tree = shapely.STRtree(self.geoms) if count else None
        self.max_radius = float(self._r.max()) if count else 0.0
        self.dirty = False

    def near(self, geometry, reach: float, lo: int, hi: int):
        """(rows, gaps): the live rows on the layers lo .. hi within `reach` of `geometry`; a gap is the distance
        of the centre geometries less the row's radius."""
        self.freeze()
        if self._tree is None:
            return (), ()
        grow = reach + self.max_radius
        minx, miny, maxx, maxy = geometry.bounds
        found = self._tree.query(shapely.box(minx - grow, miny - grow, maxx + grow, maxy + grow))
        if len(found) == 0:
            return (), ()
        keep = (self._lo[found] <= hi) & (self._hi[found] >= lo) & ~self._dead[found]
        if not keep.all():
            found = found[keep]
            if len(found) == 0:
                return (), ()
        gaps = shapely.distance(geometry, self._g[found]) - self._r[found]
        return found, gaps


def _track_geometry(start: Pt, end: Pt):
    if abs(start[0] - end[0]) < 1e-9 and abs(start[1] - end[1]) < 1e-9:
        return Point(start)
    return LineString([start, end])


def _pad_geometry(pad, layer: str):
    """(centre geometry, radius) of a pad's copper. Round, oval, rectangular and rounded-rectangle pads are exact
    (a point, a line or a rectangle with a radius); other shapes are the polygon pcbx.board has for them."""
    w, h = pad.w, pad.h
    local, radius = None, 0.0
    if pad.shape == "circle":
        local, radius = Point(0.0, 0.0), w / 2.0
    elif pad.shape in ("oval", "roundrect", "rect"):
        if pad.shape == "oval":
            radius = min(w, h) / 2.0
        elif pad.shape == "roundrect":
            if getattr(pad, "chamfer_ratio", 0.0) and getattr(pad, "chamfer_corners", None):
                return pad.polygon(layer), 0.0
            radius = min(float(getattr(pad, "rratio", 0.0) or 0.0) * min(w, h), min(w, h) / 2.0)
        a, b = w / 2.0 - radius, h / 2.0 - radius
        if a < 1e-9 and b < 1e-9:
            local = Point(0.0, 0.0)
        elif b < 1e-9:
            local = LineString([(-a, 0.0), (a, 0.0)])
        elif a < 1e-9:
            local = LineString([(0.0, -b), (0.0, b)])
        else:
            local = shapely.box(-a, -b, a, b)
    if local is None:
        return pad.polygon(layer), 0.0
    offset = getattr(pad, "offset", (0.0, 0.0)) or (0.0, 0.0)
    if offset != (0.0, 0.0):
        local = affinity.translate(local, offset[0], offset[1])
    if pad.fp.mirror:
        local = affinity.scale(local, xfact=1.0, yfact=-1.0, origin=(0, 0))
    return geom.place(local, pad.pos[0], pad.pos[1], pad.angle), radius


MARGIN_HALF_UNKNOWN = 0.1    # half stroke taken for a Margin graphic whose width could not be read (wider = safer)
EDGE_SNAP_MM = 0.01          # pcbx.geom.chain_loops: the lattice `Board.outline` snaps the end points of Edge.Cuts lines to
EDGE_SNAP_REACH = 0.0075     # a line of the file the outline is made of lies this near its boundary (the snap moves an
#                              end point by at most 0.0071 mm) - below the 0.01 mm the quick test `_inner` has to spare


def _off_the_lattice(lines) -> bool:
    """An end point of one of the lines is off the lattice `Board.outline` snaps the end points to."""
    return any(abs(round(value / EDGE_SNAP_MM) * EDGE_SNAP_MM - value) > 1e-9
               for points in lines for point in (points[0], points[-1]) for value in point)


def _edge_lines_as_filed(board, outline):
    """B-366 (switch L-762): the Edge.Cuts centre lines THE OUTLINE IS MADE OF, AS THE FILE HAS THEM, as one geometry -
    what KiCad's DRC measures the copper-to-edge clearance against. -> None where the outline's boundary is those
    lines already. `Board.outline` chains the lines to a polygon by snapping their END POINTS to EDGE_SNAP_MM
    (pcbx.geom.chain_loops), so its boundary lies beside a line wherever an end point is off that lattice - by up to
    0.0071 mm. video_4layer: the edge at x = 173.609 stands in the outline at 173.61, and a track 0.0090 mm from the
    line passed a clearance of 0.01 mm that KiCad then refused (three findings on every run of that board).
    A line the outline is not made of (one that closes no loop) is left out, as it was."""
    lines = [points for points in (getattr(board, "edge_lines", None) or []) if len(points) >= 2]
    if not _off_the_lattice(lines):
        return None
    boundary = outline.boundary
    lines = [points for points in lines
             if float(shapely.distance(shapely.points(points), boundary).max()) <= EDGE_SNAP_REACH]
    if not _off_the_lattice(lines):
        return None
    return shapely.unary_union([LineString(points) for points in lines])


def _margin_strokes(board) -> List[tuple]:
    """[(geometry, half stroke width)] of the graphics on the Margin layer, board level and inside footprints: a
    line, arc or outline as its centre line, a filled shape as its area. KiCad's DRC keeps copper off them by the
    copper-to-edge clearance, measured to the DRAWN line - the centre line widened by half the stroke - while an
    Edge.Cuts graphic counts with its centre line alone (drc_test_provider_edge_clearance: the stroke is set to 0
    on Edge.Cuts only; CASE-047). They come from the board model: `Board.margin_strokes` -> [(points, stroke mm,
    filled)]. A model that has only the centre lines (`margin_lines`) gets a half stroke of MARGIN_HALF_UNKNOWN."""
    given = getattr(board, "margin_strokes", None)
    if given is None:
        return [(line, MARGIN_HALF_UNKNOWN) for line in _margin_lines(board)]
    strokes: List[tuple] = []
    for points, width, filled in given:
        if len(points) < 2:
            continue
        geometry = Polygon(points) if filled and len(points) >= 4 else LineString(points)
        if not geometry.is_empty:
            strokes.append((geometry, max(float(width or 0.0), 0.0) / 2.0))
    return strokes


def track_geometry(start: Pt, end: Pt):
    """The centre geometry of a straight track (a point when it has no length): the public name of what the
    check itself uses, for a raster that must agree with it."""
    return _track_geometry(start, end)


def _hole_geometry(pad):
    """(centre geometry, radius, round?) of a pad's drilled hole."""
    dw, dh = pad.drill
    radius = min(dw, dh) / 2.0
    half = max(dw, dh) / 2.0 - radius
    if half < 1e-9:
        return Point(pad.pos), radius, True
    axis = LineString([(-half, 0.0), (half, 0.0)]) if dw >= dh else LineString([(0.0, -half), (0.0, half)])
    if pad.fp.mirror:
        axis = affinity.scale(axis, xfact=1.0, yfact=-1.0, origin=(0, 0))
    return geom.place(axis, pad.pos[0], pad.pos[1], pad.angle), radius, False


def _margin_lines(board) -> List[object]:
    """Centre lines of the graphics on the Margin layer - only for a board model without `margin_strokes` (see
    `_margin_strokes`): from `Board.margin_lines` (board level and inside footprints), or, for a model without
    that list too, from the board's own drawings (board level only)."""
    given = getattr(board, "margin_lines", None)
    if given is not None:
        lines = [LineString(points) for points in given if len(points) >= 2]
        return [line for line in lines if not line.is_empty]
    lines: List[object] = []
    root = getattr(board, "root", None)
    if root is None:
        return lines
    for kind in ("gr_line", "gr_rect", "gr_arc", "gr_circle", "gr_poly"):
        for node in root.children(kind):
            try:
                if node.value("layer") != "Margin":
                    continue
                if kind == "gr_poly":
                    points = [tuple(xy.floats()[:2]) for xy in node.child("pts").children("xy")]
                    if len(points) >= 2:
                        lines.append(LineString(points + [points[0]]))
                    continue
                start = tuple(node.child("start").floats()[:2]) if node.child("start") is not None else None
                end = tuple(node.child("end").floats()[:2])
                if kind == "gr_line":
                    lines.append(LineString([start, end]))
                elif kind == "gr_rect":
                    (x0, y0), (x1, y1) = start, end
                    lines.append(LineString([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]))
                elif kind == "gr_arc":
                    middle = tuple(node.child("mid").floats()[:2])
                    lines.append(LineString(geom.arc_points(start, middle, end)))
                elif kind == "gr_circle":
                    centre = tuple(node.child("center").floats()[:2])
                    radius = ((end[0] - centre[0]) ** 2 + (end[1] - centre[1]) ** 2) ** 0.5
                    lines.append(Point(centre).buffer(radius, 64).exterior)
            except Exception:
                continue
    return [line for line in lines if not line.is_empty]


# ---------------------------------------------------------------- the openings of the solder mask (B-322, B-322R; L-726)
# KiCad's DRC type `solder_mask_bridge` ("... solder mask aperture bridges items with different nets"), as KiCad
# 9.0.6 applies it and as pcbx/tests/test_route_exact_mask.py compares it with KiCad itself:
#   * an OPENING DRAWN ON A MASK LAYER (a graphic or a text of the board or of a footprint on F.Mask / B.Mask)
#     may show copper of ONE net; copper of a second net under it is a bridge. "Under it": copper of the outer
#     layer of that side that overlaps the drawn shape or lies nearer to it than the project's
#     solder_mask_to_copper_clearance. Copper that only TOUCHES the shape (or stands exactly at the clearance) is
#     not under it - except at an ARC, where KiCad counts the touch of a track (not of a via's land);
#   * A PAD'S OWN OPENING (the pad grown by its solder mask margin: the pad's, else the footprint's, else the
#     board's pad_to_mask_clearance) may not reach copper of another net: nearer than margin + that clearance.
#     Copper that is ALSO nearer than the clearance of the two nets is named `clearance` only (KiCad names both):
#     it is refused either way, and the search can make up a missing clearance by a push - a second finding
#     that is no distance would take that away on every board whose pads have a margin.
# HOW A DRAWN OPENING IS MEASURED (B-322R) - as this module measures copper: a centre geometry with a radius, no
# polygon for a curve. A line is its two points with half its stroke; a rectangle and a polygon are their area
# (not filled: their outline) with half the stroke, so a round end and a round corner are exact; a filled circle is
# a point with its radius and half its stroke; an open circle and an arc are taken by centre and radius
# (`_curve_distance`). The points are whole nanometres, as KiCad holds them - also after a footprint's turn.
# A DRAWING WITHOUT A STROKE THAT IS NOT FILLED (B-330) has a stroke of MASK_HAIRLINE = 0.1 mm: KiCad gives it that
# when it reads the file ("Only filled shapes may have a zero line-width" - pcb_io_kicad_sexpr_parser.cpp, with
# DEFAULT_LINE_WIDTH 0.1 mm; measured by CHECKER-V2 with KiCad 9.0.6: the 80 such drawings of its boards stand with
# 0.1 mm in the files KiCad wrote back, a track 0.049995 mm beside such a line is named and one 0.05 mm beside it is
# not, and the project's own other_line_width changes nothing). A FILLED drawing without a stroke stays as it is.
# What is filled is KiCad's reading too (`_mask_stroke`): the word of the file; where a file has no word on the fill,
# a polygon is filled and a rectangle or a circle is filled when it has no stroke (the same place of the parser -
# taken from KiCad's source, the cases of the test measure it). "No stroke" is KiCad's too: it holds a stroke in whole
# nanometres, so one under half a nanometre is none, and so is one below zero.
# The limit is held to MASK_EDGE = 1e-9 mm (measured: KiCad names 0.29 nm of overlap at a slanted edge and names no
# touch); at an arc a track counts up to EPS beyond a touch (KiCad rounds that distance to whole nanometres:
# 0.18 nm inside named, 0.82 nm outside not). The POLYGON of an opening (pcbx.board's: a curve is chords up to
# 0.001 mm inside it) is kept for the pours and for the place a problem names - not for the limit; the search
# window is the box of the exact shape.
# A footprint with the attribute allow_soldermask_bridges is left out, as KiCad leaves it out. A ZONE drawn on a
# mask layer is NO opening for this check of KiCad 9.0.6 (measured: copper of two nets under one is not named).
# ON THE SAFE SIDE - the check names it, KiCad 9.0.6 does not; each is a case of the test:
#   * a text is the box that holds it (pcbx reads no font);
#   * the project's clearance always counts here, while KiCad applies it to a drawn opening only where its own
#     search finds the pair - within twice the largest pad margin of the board plus the minimum web;
#   * the STROKE OF A CIRCLE (open or filled) is open mask and counts here. KiCad counts it for a via's land; for a
#     track it counts the drawn circle alone;
#   * the STROKE OF AN ALMOST CLOSED ARC counts here as the stroke of every arc does. KiCad 9.0.6 takes an arc of
#     more than half a circle whose ends are nearer to each other than half the track's width for a full circle
#     against that track, and counts the drawn curve alone (CHECKER-V2's measurement, B-322R);
#   * a pour counts while the estimate of `_net_under` leaves any of it under the opening;
#   * copper that is neither a point nor a straight line with a radius (a pad that is a polygon, a copper graphic,
#     a supply region) is measured to an open circle or an arc through chords within MASK_CURVE_ERROR and taken
#     nearer by that; a polygon whose outline has arcs and a Bezier curve are chords, grown by their error.
MASK_OF = {"F.Cu": "F.Mask", "B.Cu": "B.Mask"}
MASK_TEXT_HEADS = ("gr_text", "gr_text_box", "fp_text", "fp_text_box", "property")
MASK_CLOSE_MAX = 3.0      # mm: the most the search is asked to close round one finding (it asks again beside it)
MASK_FILL_LEFT = 1e-6     # mm2: a pour counts as copper under an opening while this much of it is left there
MASK_EDGE = 1e-9          # mm: copper is under an opening from this much of overlap on (a touch is 0 within 1e-12)
MASK_CURVE_ERROR = 1e-5   # mm: the chords of an open circle or an arc for copper that is a polygon
MASK_HAIRLINE = 0.1       # mm: the stroke KiCad gives a drawing that has none and is not filled (its DEFAULT_LINE_WIDTH)
BEZIER_STEPS = 24         # pcbx.geom.bezier_points: the chords of a Bezier curve


def _layer_names(node) -> List[str]:
    """The layers a node names: (layer "F.Mask") or (layers "F.Cu" "F.Mask" ...); '*.Mask' and 'F&B.Cu' spelt out."""
    names: List[str] = []
    for key in ("layer", "layers"):
        child = node.child(key)
        if child is not None:
            names.extend(str(value) for value in child.values())
    spelt = []
    for name in names:
        if name.startswith("*."):
            spelt.extend((f"F.{name[2:]}", f"B.{name[2:]}"))
        elif name.startswith("F&B."):
            spelt.extend((f"F.{name[4:]}", f"B.{name[4:]}"))
        else:
            spelt.append(name)
    return spelt


def _mask_setup(board) -> dict:
    """The board file's own solder mask settings: {"expansion": pad_to_mask_clearance mm, "web": solder_mask_min_width
    mm, "bridges_in_footprints": bool}."""
    root = getattr(board, "root", None)
    setup = root.child("setup") if root is not None else None
    if setup is None:
        return {"expansion": 0.0, "web": 0.0, "bridges_in_footprints": False}
    return {"expansion": setup.fvalue("pad_to_mask_clearance", 0.0), "web": setup.fvalue("solder_mask_min_width", 0.0),
            "bridges_in_footprints": str(setup.value("allow_soldermask_bridges_in_footprints", "no")) in ("yes", "true")}


def _allows_bridges(fp) -> bool:
    node = getattr(fp, "node", None)
    attr = node.child("attr") if node is not None else None
    return attr is not None and any(atom.raw == "allow_soldermask_bridges" for atom in attr.atoms())


# ---- the exact shape of a drawn opening: parts (kind, shape, radius, chords)
#   ("flat", shapely geometry, radius, None)                      straight edges: shapely's distance is exact
#   ("ring", (cx, cy, r), radius, LineString)                     an open circle: its drawn line with half its stroke
#   ("arc", (cx, cy, r, a0, sweep, start, end), radius, LineString)   an arc: centre, radius, the angle of its start,
#                                                                 its signed sweep (radians), its two ends
def _whole_nm(points, moved=None) -> List[Pt]:
    """Points as KiCad holds them: turned and shifted with their footprint (`moved` = x, y, angle), then whole
    nanometres."""
    if moved is not None:
        points = geom.transform(points, moved[0], moved[1], moved[2])
    return [(round(x, 6), round(y, 6)) for x, y in points]


def _arc_shape(start: Pt, mid: Pt, end: Pt, moved=None):
    """(cx, cy, r, a0, sweep, start, end) of the arc from `start` through `mid` to `end`: KiCad holds an arc as its
    centre and its two ends in whole nanometres, the radius is the centre's distance to the start. None when the
    three points lie on one line."""
    centre = geom.arc_centre(start, mid, end)
    if centre is None:
        return None
    centre = (round(centre[0], 6), round(centre[1], 6))
    if moved is not None:
        mid = geom.transform([mid], moved[0], moved[1], moved[2])[0]
    start, end, centre = _whole_nm([start, end, centre], moved)
    cx, cy = centre
    a0 = math.atan2(start[1] - cy, start[0] - cx)
    a1 = math.atan2(mid[1] - cy, mid[0] - cx)
    a2 = math.atan2(end[1] - cy, end[0] - cx)
    full = 2.0 * math.pi
    if start == end:
        sweep = full
    elif (a1 - a0) % full <= (a2 - a0) % full:
        sweep = (a2 - a0) % full
    else:
        sweep = -((a0 - a2) % full)
    return (cx, cy, math.hypot(start[0] - cx, start[1] - cy), a0, sweep, start, end)


def _chords(kind: str, shape) -> LineString:
    """The centre line of an open circle or an arc as chords within MASK_CURVE_ERROR (for copper that is a polygon)."""
    if kind == "ring":
        cx, cy, radius = shape
        a0, sweep, first, last = 0.0, 2.0 * math.pi, None, None
    else:
        cx, cy, radius, a0, sweep, first, last = shape
    count = max(8, geom.segments_for(radius, sweep, MASK_CURVE_ERROR))
    points = [(cx + radius * math.cos(a0 + sweep * step / count), cy + radius * math.sin(a0 + sweep * step / count))
              for step in range(count + 1)]
    if first is not None:
        points[0], points[-1] = first, last
    else:
        points[-1] = points[0]
    return LineString(points)


def _mask_stroke(node, kind: str) -> Tuple[float, bool]:
    """(stroke width mm, filled?) of a graphic on a mask layer AS KiCad HOLDS IT after reading the file (its parser,
    pcb_io_kicad_sexpr_parser.cpp): the stroke is whole nanometres, so one under half a nanometre is none; filled is
    what the file says; where the file has no word on the fill, a polygon is filled, and a rectangle or a circle is
    filled when its stroke is 0 (not when it is below 0). A drawing that is then not filled and has no stroke gets
    MASK_HAIRLINE - only a filled drawing keeps a stroke of 0."""
    from ..board import _is_filled, _stroke_width
    written = _stroke_width(node)
    nanometres = int(abs(written) * 1e6 + 0.5) * (1 if written >= 0.0 else -1)      # as KiCad rounds what it reads
    width = written if nanometres > 0 else 0.0
    filled = False
    if kind in ("rect", "circle", "poly"):
        if node.child("fill") is not None:
            filled = _is_filled(node)
        else:
            filled = kind == "poly" or nanometres == 0
    if width <= 0.0 and not filled:
        width = MASK_HAIRLINE
    return width, filled


def _mask_copper(node, kind: str, drawn: tuple):
    """The polygon of a graphic on a mask layer (pcbx.board's `_graphic`: a curve as chords) with the stroke and the
    fill KiCad holds for it (`_mask_stroke`) - for the pours and for the place a problem names."""
    from ..board import _copper_of
    width, filled = _mask_stroke(node, kind)
    return _copper_of(drawn[0], width, filled)


def _mask_parts(node, kind: str, area, moved=None) -> List[tuple]:
    """The exact shape of a graphic on a mask layer, as KiCad opens it. `kind`: line, rect, circle, arc, poly, curve,
    bezier; `area`: its polygon in board coordinates (the fall-back); `moved`: the footprint's (x, y, angle)."""
    from ..board import _read_pts, _xy
    width, filled = _mask_stroke(node, kind)
    half = width / 2.0
    if kind == "line":
        first, last = _whole_nm([_xy(node.child("start")), _xy(node.child("end"))], moved)
        return [("flat", Point(first) if first == last else LineString([first, last]), half, None)]
    if kind == "rect":
        (x1, y1), (x2, y2) = _xy(node.child("start")), _xy(node.child("end"))
        corners = _whole_nm([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], moved)
        outline = Polygon(corners)
        if outline.is_valid and not outline.is_empty:
            return [("flat", outline if filled else outline.exterior, half, None)]
    if kind == "circle":
        centre, edge = _whole_nm([_xy(node.child("center")), _xy(node.child("end"))], moved)
        radius = round(math.hypot(edge[0] - centre[0], edge[1] - centre[1]), 6)
        if filled:
            return [("flat", Point(centre), radius + half, None)]
        shape = (centre[0], centre[1], radius)
        return [("ring", shape, half, _chords("ring", shape))]
    if kind == "arc":
        start, mid, end = node.child("start"), node.child("mid"), node.child("end")
        if mid is not None:
            points = (_xy(start), _xy(mid), _xy(end))
        else:                                             # KiCad 5 / 6: (start = centre) (end = arc start) (angle a)
            (cx, cy), (sx, sy) = _xy(start), _xy(end)
            sweep = math.radians(node.fvalue("angle", 0.0))
            radius, a0 = math.hypot(sx - cx, sy - cy), math.atan2(sy - cy, sx - cx)
            points = ((sx, sy), (cx + radius * math.cos(a0 + sweep / 2.0), cy + radius * math.sin(a0 + sweep / 2.0)),
                      (cx + radius * math.cos(a0 + sweep), cy + radius * math.sin(a0 + sweep)))
        first, middle, last = _whole_nm(points, moved)
        if first == last and middle != first:             # its ends meet: a full circle through `mid`
            shape = (round((first[0] + middle[0]) / 2.0, 6), round((first[1] + middle[1]) / 2.0, 6),
                     round(math.hypot(first[0] - middle[0], first[1] - middle[1]) / 2.0, 6))
            return [("ring", shape, half, _chords("ring", shape))]
        shape = _arc_shape(points[0], points[1], points[2], moved)
        if shape is None:                                 # three points on one line: a line
            return [("flat", Point(first) if first == last else LineString([first, last]), half, None)]
        return [("arc", shape, half, _chords("arc", shape))]
    if kind == "poly":
        pts_node = node.child("pts")
        if pts_node is not None and not any(child.head == "arc" for child in pts_node.children()):
            points = _whole_nm(_read_pts(pts_node), moved)
            outline = geom.polygon_from_ring(points) if len(points) >= 3 else None
            if outline is not None and not outline.is_empty:
                return [("flat", outline if filled else outline.boundary, half, None)]
    if kind in ("curve", "bezier"):
        pts_node = node.child("pts")
        points = _read_pts(pts_node) if pts_node is not None else []
        if len(points) == 4:                              # chords: farther from the curve by at most |B''| h^2 / 8
            bend = max(math.hypot(points[n][0] - 2.0 * points[n + 1][0] + points[n + 2][0],
                                  points[n][1] - 2.0 * points[n + 1][1] + points[n + 2][1]) for n in (0, 1))
            line = LineString(_whole_nm(geom.bezier_points(*points, steps=BEZIER_STEPS), moved))
            return [("flat", line, half + 6.0 * bend / (8.0 * BEZIER_STEPS * BEZIER_STEPS), None)]
    # a polygon whose outline has arcs, or a shape that is no simple outline: pcbx.board's polygon, grown by the
    # error of its chords
    return [("flat", area, geom.ARC_ERROR_MM, None)]


def _parts_box(parts: List[tuple]):
    """The box that holds an opening's exact shape for certain (the search window of the check)."""
    left = low = math.inf
    right = high = -math.inf
    for kind, shape, grow, chords in parts:
        bounds = shape.bounds if kind == "flat" else chords.bounds
        more = grow + 2.0 * EPS + (0.0 if kind == "flat" else MASK_CURVE_ERROR)
        left, low = min(left, bounds[0] - more), min(low, bounds[1] - more)
        right, high = max(right, bounds[2] + more), max(high, bounds[3] + more)
    return shapely.box(left, low, right, high)


def _plain(geometry):
    """(x, y) of a point, (x1, y1, x2, y2) of a straight line of two points - the centre geometries of vias, round
    pads, tracks and oval pads; None for every other geometry."""
    kind = shapely.get_type_id(geometry)
    if kind == 0:
        return (geometry.x, geometry.y)
    if kind == 1:
        coords = shapely.get_coordinates(geometry)
        if len(coords) == 2:
            return (float(coords[0][0]), float(coords[0][1]), float(coords[1][0]), float(coords[1][1]))
    return None


def _to_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    """The distance of the point p to the segment a - b."""
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    if length <= 0.0:
        return math.hypot(px - ax, py - ay)
    along = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
    return math.hypot(px - (ax + along * dx), py - (ay + along * dy))


def _on_arc(dx: float, dy: float, a0: float, sweep: float) -> bool:
    """Does the direction (dx, dy) from the centre point at the arc?"""
    full = 2.0 * math.pi
    turn = (math.atan2(dy, dx) - a0) % full if sweep > 0.0 else (a0 - math.atan2(dy, dx)) % full
    return turn <= abs(sweep)


def _point_curve(px: float, py: float, kind: str, shape) -> float:
    """The distance of a point to the drawn line of an open circle ("ring") or of an arc."""
    dx, dy = px - shape[0], py - shape[1]
    if kind == "ring" or _on_arc(dx, dy, shape[3], shape[4]):
        return abs(math.hypot(dx, dy) - shape[2])
    start, end = shape[5], shape[6]
    return min(math.hypot(px - start[0], py - start[1]), math.hypot(px - end[0], py - end[1]))


def _curve_distance(plain: tuple, kind: str, shape) -> float:
    """The exact distance of a point (x, y) or of a segment (x1, y1, x2, y2) to the drawn line of an open circle or of
    an arc. For a segment the nearest pair is one of: a crossing; an end of the segment; the point of the segment
    nearest to the centre; an end of the arc - the same places KiCad looks at."""
    if len(plain) == 2:
        return _point_curve(plain[0], plain[1], kind, shape)
    ax, ay, bx, by = plain
    cx, cy, radius = shape[0], shape[1], shape[2]
    dx, dy = bx - ax, by - ay
    fx, fy = ax - cx, ay - cy
    length = dx * dx + dy * dy
    if length <= 0.0:
        return _point_curve(ax, ay, kind, shape)
    half_b = fx * dx + fy * dy
    if kind == "ring":
        near = _to_segment(cx, cy, ax, ay, bx, by)
        far = max(math.hypot(fx, fy), math.hypot(bx - cx, by - cy))
        if near <= radius <= far:
            return 0.0
        return radius - far if far < radius else near - radius
    root = half_b * half_b - length * (fx * fx + fy * fy - radius * radius)
    if root >= 0.0:                                       # the segment's line meets the circle: on the arc, in the segment?
        root = math.sqrt(root)
        for along in ((-half_b - root) / length, (-half_b + root) / length):
            if 0.0 <= along <= 1.0 and _on_arc(fx + along * dx, fy + along * dy, shape[3], shape[4]):
                return 0.0
    start, end = shape[5], shape[6]
    along = max(0.0, min(1.0, -half_b / length))
    return min(_point_curve(ax, ay, kind, shape), _point_curve(bx, by, kind, shape),
               _point_curve(ax + along * dx, ay + along * dy, kind, shape),
               _to_segment(start[0], start[1], ax, ay, bx, by), _to_segment(end[0], end[1], ax, ay, bx, by))


def _drawn_on_mask(board) -> Dict[str, List[tuple]]:
    """{mask layer: [(area in board coordinates, label, uuid, parts)]} - what is drawn on F.Mask / B.Mask: the
    graphics and the texts of the board and of the footprints (a zone on a mask layer is no opening for KiCad).
    `area` is the polygon KiCad opens as pcbx.board has it (a curve as chords): a line or an arc with its stroke, a
    filled shape grown by half its stroke, an open shape as its stroked outline - the stroke and the fill as KiCad
    holds them (`_mask_stroke`: 0.1 mm for a drawing without a stroke that is not filled); `parts` is the same shape exactly
    (`_mask_parts`). A text is the box that holds it for certain (pcbx reads no font: the box of pcbx.board, a disc
    for a footprint's text), so beside the letters the check is on the safe side."""
    from ..board import _GRAPHIC_KINDS, _graphic, _text_extent, _text_hidden, _text_shape
    found: Dict[str, List[tuple]] = {"F.Mask": [], "B.Mask": []}
    root = getattr(board, "root", None)
    if root is None:
        return found

    def keep(layer: str, area, label: str, node, parts=None) -> None:
        if area is not None and not area.is_empty:
            name = node.value("uuid") or node.value("tstamp")
            area = area if area.is_valid else area.buffer(0)
            found[layer].append((area, label, str(name) if name else None, parts or [("flat", area, 0.0, None)]))

    for item in root.children():
        head = item.head
        if not head.startswith("gr_"):
            continue
        layers = [name for name in _layer_names(item) if name in found]
        if not layers:
            continue
        kind = head[3:]
        parts = None
        if head in MASK_TEXT_HEADS:
            area, what = _text_shape(item, kind), "text"
        elif kind in _GRAPHIC_KINDS:
            drawn = _graphic(item, kind)
            area, what = (None if drawn is None else _mask_copper(item, kind, drawn)), kind
            if area is not None and not area.is_empty:
                parts = _mask_parts(item, kind, area)
        else:
            continue
        for layer in layers:
            keep(layer, area, f"{what} of the board on {layer}", item, parts)
    for fp in board.footprints:
        node = getattr(fp, "node", None)
        if node is None or _allows_bridges(fp):
            continue
        moved = (fp.x, fp.y, fp.rot)
        for item in node.children():
            head = item.head
            layers = [name for name in _layer_names(item) if name in found]
            if not layers:
                continue
            parts = None
            if head in MASK_TEXT_HEADS:
                at = item.floats("at")
                if len(at) < 2 or _text_hidden(item):
                    continue
                half_x, half_y, _angle = _text_extent(item)
                centre = geom.transform([(at[0], at[1])], fp.x, fp.y, fp.rot)[0]
                area, what = Point(centre).buffer(math.hypot(half_x, half_y), 16), "text"
            elif head.startswith("fp_") and head[3:] in _GRAPHIC_KINDS:
                drawn = _graphic(item, head[3:])
                if drawn is None:
                    continue
                area, what = geom.place(_mask_copper(item, head[3:], drawn), fp.x, fp.y, fp.rot), head[3:]
                if not area.is_empty:
                    parts = _mask_parts(item, head[3:], area, moved)
            else:
                continue
            for layer in layers:
                keep(layer, area, f"{what} of {fp.ref} on {layer}", item, parts)
    return found


def _pad_mask_reach(board, setup: dict, s2c: float) -> Dict[tuple, float]:
    """{("pad R1.2", copper layer): mm} - how far the pad's own mask opening reaches beyond its copper, plus the
    project's solder_mask_to_copper_clearance; only the pads where that is more than nothing."""
    reach: Dict[tuple, float] = {}
    for fp in board.footprints:
        fp_node = getattr(fp, "node", None)
        fp_margin = fp_node.child("solder_mask_margin") if fp_node is not None else None
        for pad in fp.pads:
            node = getattr(pad, "node", None)
            if node is None:
                continue
            own = node.child("solder_mask_margin")
            margin = (own.fvalue(None, 0.0) if own is not None else
                      fp_margin.fvalue(None, 0.0) if fp_margin is not None else setup["expansion"])
            if margin < 0.0:                               # KiCad: never smaller than the pad itself
                margin = max(margin, -min(float(pad.w), float(pad.h)) / 2.0)
            total = margin + s2c
            if total <= EPS:
                continue
            names = set(_layer_names(node))
            for copper_layer in pad.copper_layers:
                if MASK_OF.get(copper_layer) in names:
                    reach[(f"pad {pad.name}", copper_layer)] = total
    return reach


def _mask_clearance(rules) -> float:
    """The project's solder_mask_to_copper_clearance in mm (0 when the project has none)."""
    minima = getattr(rules, "minima", None) or {}
    value = minima.get("solder_mask_to_copper_clearance")
    return float(value) if isinstance(value, (int, float)) else 0.0


def _mask_read(board, s2c: float) -> Optional[tuple]:
    """(drawn, boxes, reach) - WHAT THE BOARD FILE HOLDS FOR THE MASK RULE: what is drawn on its mask layers
    (`_drawn_on_mask`), the box of each drawing's exact shape, and how far every pad's own opening reaches
    (`_pad_mask_reach`, with the project's clearance `s2c`). None when it holds nothing: no drawing on a mask layer
    and no pad whose opening reaches beyond its copper. The router changes none of it. The pours under an opening
    are no part of it - `_Masks` reads the zone fills whenever it is built."""
    drawn = _drawn_on_mask(board)
    reach = _pad_mask_reach(board, _mask_setup(board), s2c)
    if not reach and not any(drawn.values()):
        return None
    boxes = {layer: [_parts_box(entry[3]) for entry in entries] for layer, entries in drawn.items()}
    return drawn, boxes, reach


class _Masks:
    """What the exact check knows of the solder mask of one board (built by Exact.rebuild when L-726 is on).
    `read`: what the board file holds (`_mask_read`), when the caller has read it already."""
    __slots__ = ("s2c", "sides", "openings", "parts", "boxes", "trees", "pours", "pad_reach", "pad_reach_max",
                 "_under")

    def __init__(self, board, rules, index: Dict[str, int], read: Optional[tuple] = None):
        self.s2c = _mask_clearance(rules)
        if read is None:
            read = _mask_read(board, self.s2c) or ({"F.Mask": [], "B.Mask": []}, {"F.Mask": [], "B.Mask": []}, {})
        drawn, boxes, reach = read
        self.sides: List[int] = []
        self.openings: Dict[int, List[tuple]] = {}        # layer number -> [(polygon, label, uuid of the drawing)]
        self.parts: Dict[int, List[list]] = {}            # layer number -> the exact shape of each opening
        self.boxes: Dict[int, List[object]] = {}          # layer number -> the box of each exact shape
        self.trees: Dict[int, object] = {}
        self.pours: Dict[int, List[tuple]] = {}           # layer number -> [(net, copper of the pour, zone clearance)]
        for copper_layer, mask_layer in MASK_OF.items():
            number = index.get(copper_layer)
            if number is None or not drawn[mask_layer]:
                continue
            self.sides.append(number)
            self.openings[number] = [entry[:3] for entry in drawn[mask_layer]]
            self.parts[number] = [entry[3] for entry in drawn[mask_layer]]
            self.boxes[number] = boxes[mask_layer]
            self.trees[number] = shapely.STRtree(self.boxes[number])
            pours = []
            for zone in board.zones:
                if not zone.net or copper_layer not in zone.layers or getattr(zone, "is_rule_area", False):
                    continue
                fill = zone.fill(copper_layer)
                copper = fill if fill is not None and not fill.is_empty else getattr(zone, "outline", None)
                if copper is not None and not copper.is_empty:
                    pours.append((zone.net, copper, float(zone.clearance or 0.0)))
            self.pours[number] = pours
        self.pad_reach = {(label, index[layer]): value for (label, layer), value in reach.items() if layer in index}
        self.pad_reach_max = max(self.pad_reach.values(), default=0.0)
        self._under: Dict[tuple, List[tuple]] = {}

    def __bool__(self) -> bool:
        return bool(self.sides) or bool(self.pad_reach)

    def hit(self, gap: float) -> bool:
        """KiCad's collision of copper with a drawn opening: nearer than the project's clearance - with a clearance
        of 0 the copper must overlap the opening, touching it is not enough (at an arc: `under`)."""
        return gap < self.s2c - MASK_EDGE

    def under(self, number: int, position: int, geometry, radius: float) -> tuple:
        """(is this copper under the opening?, its gap to the opening in mm) - copper as the tables of the check
        hold it: a centre geometry with a radius. The gap is the distance of the centre geometries less the two
        radii, exact for a point and a straight line; at an ARC a straight line (a track, an oval pad) is under the
        opening when it only touches it, as KiCad 9.0.6 has it - a point (a via's land, a round pad) is not."""
        plain = None
        told, least = False, None
        for kind, shape, grow, chords in self.parts[number][position]:
            touch = False
            if kind == "flat":
                gap = float(shapely.distance(geometry, shape)) - grow - radius
            else:
                if plain is None:
                    plain = _plain(geometry) or ()
                if plain:
                    gap = _curve_distance(plain, kind, shape) - grow - radius
                    touch = kind == "arc" and len(plain) == 4
                else:                                     # a polygon: chords, and nearer by their error
                    gap = float(shapely.distance(geometry, chords)) - MASK_CURVE_ERROR - grow - radius
            if least is None or gap < least:
                least = gap
            if (gap <= self.s2c + EPS) if touch else (gap < self.s2c - MASK_EDGE):
                told = True
        return told, least

    def pours_under(self, number: int, position: int) -> List[tuple]:
        """[(net, the pour's copper under the opening, zone clearance)] - worked out once for each opening."""
        key = (number, position)
        if key not in self._under:
            area = self.openings[number][position][0]
            grown = area.buffer(self.s2c) if self.s2c > 0 else area
            rows = []
            for net, copper, clearance in self.pours[number]:
                if copper.intersects(grown):
                    part = copper.intersection(grown)
                    if not part.is_empty:
                        rows.append((net, part, clearance))
            self._under[key] = rows
        return self._under[key]


class Exact:
    """The exact check of new copper against a board and the rules KiCad's DRC enforces (see the module text)."""

    MERGE_AT = 400            # additions kept in a small table of their own before the big tree is built again

    def __init__(self, board, rules, regions: Iterable[str] = ()):
        self.board = board
        self.rules = rules
        self.regions = set(regions or ())
        self._clearance: Dict[tuple, float] = {}
        self._net_rules: Dict[tuple, object] = {}
        self._stop: Optional[int] = None
        self._mask_kept: Optional[tuple] = None           # what the board file holds for the mask rule (`_mask_file`)
        self.tabs: Dict[str, str] = {}                    # B-358: {pad name: net} - a via of that net may stand in it
        self.rebuild()

    # ------------------------------------------------------------------ the solder mask
    def _mask_file(self) -> Optional[tuple]:
        """What the board FILE holds for the mask rule (`_mask_read`), READ ONCE for a board (B-330). The drawings on
        its mask layers, the margins of its pads and the project's clearance are not changed by the router, so a
        rebuild of the index does not read them again - on 29 of the benchmark's 39 inputs that reading was all the
        switch did, 0.5 to 110 ms at every rebuild. They are read again when a part has been moved or flipped since
        (a footprint's drawings and its pads' openings go with it): what is kept is what a new reading would give."""
        board, s2c = self.board, _mask_clearance(self.rules)
        placed = tuple((fp.x, fp.y, fp.rot, fp.side) for fp in board.footprints)
        kept = self._mask_kept
        if kept is None or kept[0] is not board or kept[1] != s2c or kept[2] != placed:
            kept = self._mask_kept = (board, s2c, placed, _mask_read(board, s2c))
        return kept[3]

    # ------------------------------------------------------------------ the index
    def rebuild(self) -> None:
        """Build the index from the board as it is now (after an undo, or when in doubt)."""
        board = self.board
        self.copper_layers = list(board.copper_layers)
        self._index = {layer: number for number, layer in enumerate(self.copper_layers)}
        last = len(self.copper_layers) - 1
        self._copper = [_Table(), _Table()]              # [the board as built, what was added since]
        self._holes = [_Table(), _Table()]
        self._where: Dict[str, List[tuple]] = {}         # uuid -> [(table, row)] in the tables as built
        smd_shapes, self._smd = [], []                   # SMD pads for via_in_pad: (name, net, lo, hi)
        copper, holes = self._copper[0], self._holes[0]
        for fp in board.footprints:
            for pad in fp.pads:
                layers = [layer for layer in pad.copper_layers if layer in self._index]
                override = pad.clearance_override or 0.0
                for layer in layers:
                    geometry, radius = _pad_geometry(pad, layer)
                    if geometry is None or geometry.is_empty:
                        continue
                    number = self._index[layer]
                    copper.append(geometry, radius, pad.net, "Pad", f"pad {pad.name}", number, number, None, override)
                if pad.drill:
                    geometry, radius, is_round = _hole_geometry(pad)
                    holes.append(geometry, radius, pad.net, "Pad", f"hole of {pad.name}", 0, last, None, override,
                                 is_round)
                elif pad.smd and layers:
                    numbers = [self._index[layer] for layer in layers]
                    smd_shapes.append(pad.polygon(layers[0]))
                    self._smd.append((pad.name, pad.net, min(numbers), max(numbers)))
        self._smd_shapes = np.array(smd_shapes, dtype=object) if smd_shapes else np.empty(0, dtype=object)
        self._smd_tree = shapely.STRtree(smd_shapes) if smd_shapes else None
        for track in board.tracks:
            self._add_track(track, 0)
        for via in board.vias:
            self._add_via(via, 0)
        for graphic in getattr(board, "copper_graphics", []):
            layer, shape = graphic.get("layer"), graphic.get("shape")
            if layer in self._index and shape is not None and not shape.is_empty:
                number = self._index[layer]
                copper.append(shape, 0.0, graphic.get("net") or "", "Graphic",
                              f"graphic of {graphic.get('owner') or 'the board'} on {layer}", number, number)
        for zone in board.zones:
            if zone.uuid in self.regions and zone.net:
                for layer in zone.layers:
                    fill = zone.fill(layer) if layer in self._index else None
                    if fill is not None and not fill.is_empty:
                        number = self._index[layer]
                        row = copper.append(fill, 0.0, zone.net, "Zone", f"region of {zone.net} on {layer}", number,
                                            number, zone.uuid, zone.clearance or 0.0)
                        self._where.setdefault(zone.uuid, []).append((copper, row))
        self._areas = []                                  # (outline, bounds, layer numbers, tracks?, vias?, name)
        for area in board.keepouts:
            flags = area.keepout or {}
            tracks = flags.get("tracks") == "not_allowed"
            vias = flags.get("vias") == "not_allowed"
            outline = area.outline
            if (tracks or vias) and outline is not None and not outline.is_empty:
                shapely.prepare(outline)
                numbers = frozenset(self._index[layer] for layer in area.active_layers if layer in self._index)
                self._areas.append((outline, outline.bounds, numbers, tracks, vias, area.name or "(no name)"))
        limits = self.rules.board
        self._edge_clearance = float(limits.get("edge_clearance") or 0.0)
        self._hole_clearance = float(limits.get("hole_clearance") or 0.0)
        self._hole_to_hole = float(limits.get("hole_to_hole") or 0.0)
        outline = board.outline
        self._outline = outline if outline is not None and not outline.is_empty else None
        self._edge = self._inner = self._edge_cuts = None
        self._inner_margin = 0.0
        self._margin = _margin_strokes(board)             # [(geometry, half stroke width)]
        margin = [geometry.boundary if geometry.geom_type == "Polygon" else geometry for geometry, _ in self._margin]
        edges = ([self._outline.boundary] if self._outline is not None else []) + margin
        if edges:
            # `_edge`: every line copper keeps away from, as centre lines (the place a problem names, and the
            # lines of a raster); the distances are measured to `_edge_cuts` and to each Margin stroke
            self._edge = shapely.unary_union(edges) if len(edges) > 1 else edges[0]
            shapely.prepare(self._edge)
            if self._outline is not None:
                self._edge_cuts = self._outline.boundary
                # B-366 (asked only on a board with an end point of an Edge.Cuts line off the outline's lattice): the
                # lines as the file has them are the measure; the outline polygon still says what lies outside, and
                # the quick test below stays true (`_inner_margin` spares 0.01 mm, the lines lie within 0.0071)
                filed = _edge_lines_as_filed(board, self._outline)
                if filed is not None and improve.on("L-762"):
                    self._edge_cuts = filed
                shapely.prepare(self._edge_cuts)
            for geometry, _ in self._margin:
                shapely.prepare(geometry)
            # copper whose centre geometry lies in here is farther from every edge than the clearance asks, whatever
            # its radius up to INNER_RADIUS: the exact distance to the edge is only measured outside of it
            self._inner_margin = self._edge_clearance + INNER_RADIUS + 0.01
            if self._outline is not None:
                shapely.prepare(self._outline)
                inner = self._outline.buffer(-self._inner_margin)
                if self._margin and not inner.is_empty:
                    inner = inner.difference(shapely.unary_union(
                        [geometry.buffer(self._inner_margin + half) for geometry, half in self._margin]))
                if not inner.is_empty:
                    self._inner = inner
                    shapely.prepare(self._inner)
        self._masks = None                                # the solder mask: only with the switch L-726 (B-322)
        if improve.on("L-726"):
            read = self._mask_file()                      # None: the board holds nothing for the mask rule
            if read is not None:
                masks = _Masks(board, self.rules, self._index, read)
                self._masks = masks if masks else None
        self._reach = self._largest_clearance()
        if self._masks is not None:
            self._reach = max(self._reach, self._masks.pad_reach_max + 0.01)

    # ------------------------------------------------------------------ the geometry, for a raster of the same board
    @staticmethod
    def _rows(tables) -> List[tuple]:
        rows = []
        for table in tables:
            dead = table._dead
            for row in range(len(table)):
                if dead is not None and row < len(dead) and dead[row]:
                    continue
                rows.append((table.geoms[row], table.radius[row], table.net[row], table.kind[row], table.label[row],
                             table.lo[row], table.hi[row]))
        return rows

    def copper_rows(self) -> List[tuple]:
        """Every piece of copper the check knows now (what was added since the build included, what was removed
        not): (centre geometry, radius mm, net, kind, label, lo, hi). kind is "Pad", "Track", "Via" or "Zone"
        (a supply region; radius 0, the geometry is its fill); label is what a problem calls the item ("pad
        R1.2", "track of GND on F.Cu"); lo .. hi are the numbers of its first and last copper layer in stack
        order. A raster built from these rows shares the geometry of this check (pcbx.route.grid)."""
        return self._rows(self._copper)

    def hole_rows(self) -> List[tuple]:
        """Every drilled hole, plated or not, in the form of `copper_rows` (radius = half the drill)."""
        return self._rows(self._holes)

    @property
    def areas(self) -> List[tuple]:
        """Rule areas that keep tracks or vias out: (outline, bounds, layer numbers, tracks?, vias?, name)."""
        return list(self._areas)

    @property
    def edge(self):
        """The lines copper keeps the edge clearance from - the outline and the Margin graphics - as centre lines,
        or None. The distance itself is measured with `edge_rows`: a Margin graphic counts with its stroke."""
        return self._edge

    def edge_rows(self) -> List[tuple]:
        """[(geometry, radius mm)] of what copper keeps the edge clearance from: the outline's lines with radius 0
        and every graphic on the Margin layer with half its stroke width (KiCad measures to the drawn line there).
        The gap of a piece of copper is distance(centre geometry, geometry) - its radius - this radius."""
        rows = [(self._outline.boundary, 0.0)] if self._outline is not None else []
        return rows + [(geometry, half) for geometry, half in self._margin]

    @property
    def outline(self):
        """The board outline as a polygon, or None when the board has none."""
        return self._outline

    @property
    def smd_names(self) -> List[str]:
        """The names of the SMD pads ("R1.2"): a via may not sit in them (HR-MFG-03)."""
        return [entry[0] for entry in self._smd]

    @property
    def smd_labels(self) -> set:
        """The labels the SMD pads have in `copper_rows` ("pad R1.2")."""
        return {f"pad {entry[0]}" for entry in self._smd}

    def _largest_clearance(self) -> float:
        """The largest distance any rule of the board can ask between two pieces of copper (the search radius)."""
        values = [float(self.rules.board.get("clearance_min") or 0.0), self._hole_clearance]
        for entry in getattr(self.rules, "classes", {}).values():
            if isinstance(entry.get("clearance"), (int, float)):
                values.append(float(entry["clearance"]))
        for rule in getattr(self.rules, "custom", []):
            for constraint in rule.constraints:
                if constraint.get("type") in ("clearance", "hole_clearance") and isinstance(constraint.get("min"), (int, float)):
                    values.append(float(constraint["min"]))
        for table in self._copper + self._holes:
            if table.extra:
                values.append(max(table.extra))
        return max(values) + 0.01

    def _add_track(self, track, which: int) -> None:
        number = self._index.get(track.layer)
        if number is None:
            return
        geometry = LineString(track.points) if track.kind == "arc" else _track_geometry(track.start, track.end)
        table = self._copper[which]
        row = table.append(geometry, track.width / 2.0, track.net, "Track",
                           f"track of {track.net or 'no net'} on {track.layer}", number, number, track.uuid)
        if which == 0:
            self._where.setdefault(track.uuid, []).append((table, row))

    def _add_via(self, via, which: int) -> None:
        numbers = [self._index[layer] for layer in via.layers if layer in self._index]
        if not numbers:
            return
        centre = Point(via.x, via.y)
        lo, hi = min(numbers), max(numbers)
        table = self._copper[which]
        row = table.append(centre, via.size / 2.0, via.net, "Via", f"via of {via.net or 'no net'}", lo, hi, via.uuid)
        holes = self._holes[which]
        hole_row = holes.append(centre, via.drill / 2.0, via.net, "Via", f"hole of the via of {via.net or 'no net'}",
                                lo, hi, via.uuid, 0.0, True)
        if which == 0:
            self._where.setdefault(via.uuid, []).extend([(table, row), (holes, hole_row)])

    def add(self, item) -> None:
        """Keep the index in step after board.add_track / add_via (item = the Track or Via of the board model)."""
        if hasattr(item, "start"):
            self._add_track(item, 1)
        else:
            self._add_via(item, 1)
        if len(self._copper[1]) > self.MERGE_AT:
            self._merge()

    def remove(self, item_or_uuid) -> None:
        """Keep the index in step after board.remove (the Track / Via object, or its uuid)."""
        uuid = item_or_uuid if isinstance(item_or_uuid, str) else item_or_uuid.uuid
        for table, row in self._where.pop(uuid, []):
            table.kill(row)
        self._copper[1].drop(uuid)
        self._holes[1].drop(uuid)

    def _merge(self) -> None:
        """Fold the additions into the big tables (their trees are built again at the next check)."""
        for pair in (self._copper, self._holes):
            built, added = pair
            built.freeze()
            merged = _Table()
            for table, live in ((built, ~built._dead), (added, None)):
                for row in range(len(table)):
                    if live is not None and not live[row]:
                        continue
                    merged.append(table.geoms[row], table.radius[row], table.net[row], table.kind[row], table.label[row],
                                  table.lo[row], table.hi[row], table.uuid[row], table.extra[row], table.round[row])
            pair[0], pair[1] = merged, _Table()
        self._where = {}
        for table in (self._copper[0], self._holes[0]):
            for row, uuid in enumerate(table.uuid):
                if uuid is not None:
                    self._where.setdefault(uuid, []).append((table, row))

    # ------------------------------------------------------------------ rules, cached
    def _pair(self, net_a: str, type_a: str, net_b: str, type_b: str, layer: str, override: float) -> float:
        key = (net_a, type_a, net_b, type_b, layer, override)
        value = self._clearance.get(key)
        if value is None:
            value = float(self.rules.clearance(net_a, net_b, layer, type_a, type_b, override_b=override or None))
            self._clearance[key] = value
        return value

    def _for_net(self, net: str, layer: Optional[str]):
        key = (net, layer)
        value = self._net_rules.get(key)
        if value is None:
            value = self.rules.for_net(net, layer)
            self._net_rules[key] = value
        return value

    # ------------------------------------------------------------------ the check
    def check(self, candidates: Sequence[dict], ignore: Iterable[str] = (), limit: Optional[int] = None) -> List[dict]:
        """Problems of the candidates against the board and against each other; [] = clean.
        `ignore`: uuids of board items to leave out (copper about to be ripped).
        `limit`: stop after this many problems (1 = "is it clean?", the fastest question); None: all of them."""
        skip = set(ignore) if ignore else ()
        problems: List[dict] = []
        shapes = []
        self._stop = limit                                # the checks below end as soon as this many are found
        try:
            for index, candidate in enumerate(candidates):
                shape = self._shape(candidate)
                shapes.append(shape)
                self._sizes(index, candidate, problems)
                if shape["lo"] is None:
                    continue                              # a layer the board does not have: nothing to clash with
                for table in self._copper:
                    if len(table) and not self._enough(problems):
                        self._against_copper(index, shape, table, skip, problems)
                for table in self._holes:
                    if len(table) and not self._enough(problems):
                        self._against_holes(index, shape, table, skip, problems)
                if not self._enough(problems):
                    self._edge_and_areas(index, shape, problems)
                if self._masks is not None and self._masks.sides and not self._enough(problems):
                    self._mask_bridges(index, shape, skip, problems)
                if shape["hole"] is not None and self._smd_tree is not None and not self._enough(problems):
                    self._in_pad(index, shape, problems)
                if self._enough(problems):
                    return problems[:limit]
            if len(shapes) > 1:
                self._among(shapes, problems)
            return problems if limit is None else problems[:limit]
        finally:
            self._stop = None

    def _enough(self, problems: List[dict]) -> bool:
        """With `limit`, a check ends at the first problems: a candidate that collides in a crowded place costs
        one finding, not one for every neighbour (CHECKER-B's measurement on the routed H743: the question "is it
        clean?" was no faster than the full list)."""
        return self._stop is not None and len(problems) >= self._stop

    def clean(self, candidates: Sequence[dict], ignore: Iterable[str] = ()) -> bool:
        """True when the candidates have no problem at all (via_in_pad included)."""
        return not self.check(candidates, ignore, limit=1)

    def _shape(self, candidate: dict) -> dict:
        net = candidate.get("net") or ""
        if candidate["kind"] == "track":
            number = self._index.get(candidate["layer"])
            return {"kind": "track", "type": "Track", "net": net, "radius": candidate["width"] / 2.0, "hole": None,
                    "geom": _track_geometry(tuple(candidate["start"]), tuple(candidate["end"])), "lo": number, "hi": number}
        first, last = candidate.get("layers") or (self.copper_layers[0], self.copper_layers[-1])
        lo, hi = sorted((self._index[first], self._index[last]))
        return {"kind": "via", "type": "Via", "net": net, "geom": Point(tuple(candidate["at"])),
                "radius": candidate["size"] / 2.0, "hole": candidate["drill"] / 2.0, "lo": lo, "hi": hi}

    def _problem(self, kind, index, other, other_net, other_uuid, layer, value, limit, a, b) -> dict:
        try:
            point = nearest_points(a, b)[0]
            at = (round(point.x, 4), round(point.y, 4))
        except Exception:
            at = None
        return {"type": kind, "index": index, "other": other, "other_net": other_net, "other_uuid": other_uuid,
                "layer": layer, "value": round(float(value), 6), "limit": round(float(limit), 6), "at": at}

    def _sizes(self, index: int, candidate: dict, problems: List[dict]) -> None:
        net = candidate.get("net") or ""
        if candidate["kind"] == "track":
            limit = float(self._for_net(net, candidate.get("layer")).track_width_min or 0.0)
            limit = max(limit, float(self.rules.board.get("min_track_width") or 0.0))
            if candidate["width"] < limit - EPS:
                problems.append({"type": "track_width", "index": index, "other": "minimum track width", "other_net": None,
                                 "other_uuid": None, "layer": candidate.get("layer"), "value": candidate["width"],
                                 "limit": limit, "at": tuple(candidate["start"])})
            return
        net_rules = self._for_net(net, None)
        board = self.rules.board
        size, drill = float(candidate["size"]), float(candidate["drill"])
        for kind, value, limit, text in (
                ("via_diameter", size, max(float(net_rules.via_diameter_min or 0.0), float(board.get("min_via_diameter") or 0.0)),
                 "minimum via diameter"),
                ("drill_out_of_range", drill, max(float(net_rules.via_drill_min or 0.0), float(board.get("min_via_drill") or 0.0)),
                 "minimum via drill"),
                ("annular_width", (size - drill) / 2.0, float(board.get("min_via_annular_width") or 0.0),
                 "minimum annular ring")):
            if value < limit - EPS:
                problems.append({"type": kind, "index": index, "other": text, "other_net": None, "other_uuid": None,
                                 "layer": None, "value": round(value, 6), "limit": limit, "at": tuple(candidate["at"])})

    def _against_copper(self, index: int, shape: dict, table: _Table, skip, problems: List[dict]) -> None:
        radius, hole, net = shape["radius"], shape["hole"], shape["net"]
        masks = self._masks
        found, gaps = table.near(shape["geom"], radius + self._reach, shape["lo"], shape["hi"])
        for position in range(len(found)):
            centre = gaps[position]
            gap = centre - radius
            if gap >= self._reach:
                continue
            row = found[position]
            other_net = table.net[row]
            if other_net == net and net:
                continue
            uuid = table.uuid[row]
            if skip and uuid in skip:
                continue
            kind = table.kind[row]
            layer = self.copper_layers[max(table.lo[row], shape["lo"])]
            if self._stop is not None and len(problems) >= self._stop:
                return
            if kind == "Zone":
                limit = max(self._pair(net, shape["type"], other_net, "Zone", layer, 0.0), table.extra[row])
                if gap < limit - EPS:
                    problems.append(self._problem("region", index, table.label[row], other_net, uuid, layer, gap, limit,
                                                  shape["geom"], table.geoms[row]))
                continue
            override = table.extra[row] if kind == "Pad" else 0.0
            limit = self._pair(net, shape["type"], other_net, kind, layer, override)
            if gap < limit - EPS:
                problems.append(self._problem("shorting_items" if gap <= EPS else "clearance", index, table.label[row],
                                              other_net, uuid, layer, gap, limit, shape["geom"], table.geoms[row]))
            if masks is not None and kind == "Pad" and limit - EPS <= gap < masks.pad_reach_max:
                # a pad's own mask opening, where the clearance has not refused the copper already (there the
                # search is told `clearance` alone: a distance it can make up by a push)
                mask_reach = masks.pad_reach.get((table.label[row], table.lo[row]))
                if mask_reach is not None and gap < mask_reach - EPS:
                    problems.append(self._problem("solder_mask_bridge", index, f"the mask opening of {table.label[row]}",
                                                  other_net, uuid, layer, gap, mask_reach, shape["geom"],
                                                  table.geoms[row]))
            if hole is not None and kind != "Graphic":       # the hole of a new via against copper of another net
                hole_limit = max(self._hole_clearance, override)
                if centre - hole < hole_limit - EPS:
                    problems.append(self._problem("hole_clearance", index, table.label[row], other_net, uuid, layer,
                                                  centre - hole, hole_limit, shape["geom"], table.geoms[row]))

    def _against_holes(self, index: int, shape: dict, table: _Table, skip, problems: List[dict]) -> None:
        radius, hole, net = shape["radius"], shape["hole"], shape["net"]
        found, gaps = table.near(shape["geom"], max(self._reach, self._hole_to_hole) + radius, shape["lo"], shape["hi"])
        for position in range(len(found)):
            row = found[position]
            uuid = table.uuid[row]
            if skip and uuid in skip:
                continue
            if self._stop is not None and len(problems) >= self._stop:
                return
            centre = gaps[position]
            other_net = table.net[row]
            if not (other_net == net and net):                # copper to the wall of a hole of another net
                limit = max(self._hole_clearance, table.extra[row])
                if centre - radius < limit - EPS:
                    problems.append(self._problem("hole_clearance", index, table.label[row], other_net, uuid, None,
                                                  centre - radius, limit, shape["geom"], table.geoms[row]))
            if hole is not None and table.round[row] and centre - hole < self._hole_to_hole - EPS:
                problems.append(self._problem("hole_to_hole", index, table.label[row], other_net, uuid, None,
                                              centre - hole, self._hole_to_hole, shape["geom"], table.geoms[row]))

    def _edge_and_areas(self, index: int, shape: dict, problems: List[dict]) -> None:
        geometry, radius = shape["geom"], shape["radius"]
        if self._edge is not None:
            if self._inner is None or radius > INNER_RADIUS or not self._inner.covers(geometry):
                gap, nearest = float("inf"), self._edge
                if self._edge_cuts is not None:
                    gap, nearest = shapely.distance(geometry, self._edge_cuts) - radius, self._edge_cuts
                for stroke, half in self._margin:            # a Margin graphic is its drawn line: half the stroke
                    beside = shapely.distance(geometry, stroke) - radius - half
                    if beside < gap:
                        gap, nearest = beside, stroke
                outside = self._outline is not None and not self._outline.covers(geometry)
                if outside or gap < self._edge_clearance - EPS:
                    problems.append(self._problem("copper_edge_clearance", index, "board edge", None, None,
                                                  self.copper_layers[shape["lo"]], -abs(gap) if outside else gap,
                                                  self._edge_clearance, geometry, nearest))
        if self._areas:
            minx, miny, maxx, maxy = geometry.bounds
            for outline, bounds, numbers, tracks, vias, name in self._areas:
                if not ((tracks and shape["hole"] is None) or (vias and shape["hole"] is not None)):
                    continue
                if minx - radius > bounds[2] or maxx + radius < bounds[0] or miny - radius > bounds[3] \
                        or maxy + radius < bounds[1]:
                    continue
                hit = [number for number in range(shape["lo"], shape["hi"] + 1) if number in numbers]
                if not hit:
                    continue
                gap = shapely.distance(geometry, outline) - radius
                if gap < -EPS:
                    problems.append(self._problem("items_not_allowed", index, f"rule area {name}", None, None,
                                                  self.copper_layers[hit[0]], gap, 0.0, geometry, outline))

    # ------------------------------------------------------------------ the solder mask (B-322, B-322R; switch L-726)
    def _mask_bridges(self, index: int, shape: dict, skip, problems: List[dict]) -> None:
        """Copper of a second net under an opening drawn on a solder mask layer: "solder_mask_bridge". The problem
        names the net that is under the opening already ("other_net") and the drawing ("other_uuid"), and carries
        "close" - the radius round "at" the search should leave on that layer, so that its next way goes round the
        opening and not through its next cell. "value" is the gap of the candidate to the opening's exact shape."""
        masks = self._masks
        geometry, radius = shape["geom"], shape["radius"]
        reach = radius + masks.s2c
        minx, miny, maxx, maxy = geometry.bounds
        window = shapely.box(minx - reach, miny - reach, maxx + reach, maxy + reach)
        for number in masks.sides:
            if not shape["lo"] <= number <= shape["hi"]:
                continue
            openings = masks.openings[number]
            for position in masks.trees[number].query(window):
                position = int(position)
                under, gap = masks.under(number, position, geometry, radius)
                if not under:
                    continue
                other = self._net_under(number, position, shape, skip)
                if other is None:
                    continue                              # the opening shows this net only: no bridge
                area, label, drawn = openings[position]
                problem = self._problem("solder_mask_bridge", index, f"{label} (copper of {other or 'no net'} under it)",
                                        other, drawn, self.copper_layers[number], gap, masks.s2c, geometry, area)
                if problem["at"] is not None:
                    left, low, right, high = area.bounds
                    far = max(math.hypot(problem["at"][0] - x, problem["at"][1] - y) for x in (left, right) for y in (low, high))
                    problem["close"] = round(min(far, MASK_CLOSE_MAX) + reach, 4)
                problems.append(problem)
                if self._enough(problems):
                    return

    def _net_under(self, number: int, position: int, shape: dict, skip) -> Optional[str]:
        """The net of copper that lies under an opening and is not the candidate's own; None when there is none.
        Pads, tracks, vias, copper graphics and supply regions come from the tables of the check (what was added is
        in, what was removed is not) and are measured as the candidate is: to the opening's exact shape. A pour
        counts with its fill - with its outline while the board is not filled - as long as something of it stays
        under the opening beside the candidate (KiCad fills again round new copper)."""
        masks = self._masks
        net = shape["net"]
        box = masks.boxes[number][position]
        for table in self._copper:
            if not len(table):
                continue
            found, gaps = table.near(box, masks.s2c + EPS, number, number)
            for place in range(len(found)):
                row = found[place]
                if table.net[row] == net or gaps[place] > masks.s2c + EPS:
                    continue                          # its own net, or outside the box of the opening
                if skip and table.uuid[row] in skip:
                    continue
                if masks.under(number, position, table.geoms[row], table.radius[row])[0]:
                    return table.net[row]
        layer = self.copper_layers[number]
        for other, part, zone_clearance in masks.pours_under(number, position):
            if other == net:
                continue
            limit = max(self._pair(net, shape["type"], other, "Zone", layer, 0.0), zone_clearance)
            left = part.difference(shape["geom"].buffer(shape["radius"] + limit))
            if not left.is_empty and left.area > MASK_FILL_LEFT:
                return other
        return None

    def _in_pad(self, index: int, shape: dict, problems: List[dict]) -> None:
        found = self._smd_tree.query(shape["geom"], predicate="dwithin", distance=shape["hole"])
        for row in found:
            name, net, lo, hi = self._smd[row]
            if lo > shape["hi"] or hi < shape["lo"]:
                continue
            if self.tabs and net and shape["net"] == net and self.tabs.get(name) == net:
                continue                                  # B-358: a tab, and the via is of its own net (N-029)
            gap = shapely.distance(shape["geom"], self._smd_shapes[row]) - shape["hole"]
            if gap < -EPS:
                problems.append(self._problem("via_in_pad", index, f"pad {name}", net, None, None, gap, 0.0,
                                              shape["geom"], self._smd_shapes[row]))

    def _among(self, shapes: List[dict], problems: List[dict]) -> None:
        """The candidates against each other."""
        for i, a in enumerate(shapes):
            if a["lo"] is None:
                continue
            for j in range(i + 1, len(shapes)):
                b = shapes[j]
                if b["lo"] is None:
                    continue
                centre = None
                shared = a["lo"] <= b["hi"] and b["lo"] <= a["hi"]
                layer = self.copper_layers[max(a["lo"], b["lo"])] if shared else None
                different = not (a["net"] == b["net"] and a["net"])
                if different and shared:
                    centre = shapely.distance(a["geom"], b["geom"])
                    gap = centre - a["radius"] - b["radius"]
                    limit = self._pair(a["net"], a["type"], b["net"], b["type"], layer, 0.0)
                    if gap < limit - EPS:
                        problems.append(self._problem("shorting_items" if gap <= EPS else "clearance", i, f"candidate {j}",
                                                      b["net"], None, layer, gap, limit, a["geom"], b["geom"]))
                    for first, second, k, m in ((a, b, i, j), (b, a, j, i)):
                        if first["hole"] is not None:
                            hole_gap = centre - first["hole"] - second["radius"]
                            if hole_gap < self._hole_clearance - EPS:
                                problems.append(self._problem("hole_clearance", m, f"hole of candidate {k}", first["net"],
                                                              None, layer, hole_gap, self._hole_clearance,
                                                              second["geom"], first["geom"]))
                if a["hole"] is not None and b["hole"] is not None:
                    centre = shapely.distance(a["geom"], b["geom"]) if centre is None else centre
                    gap = centre - a["hole"] - b["hole"]
                    if gap < self._hole_to_hole - EPS:
                        problems.append(self._problem("hole_to_hole", i, f"candidate {j}", b["net"], None, None, gap,
                                                      self._hole_to_hole, a["geom"], b["geom"]))
