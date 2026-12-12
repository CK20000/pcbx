"""
pcbx.board - the board model: the ONE data format between reader, classifier, rules, router, placer and checker.

    board = Board.load("x.kicad_pcb")          # lossless tree + model objects
    board.copper_layers                         # ["F.Cu", "In1.Cu", ..., "B.Cu"] in stack order
    board.stackup                               # copper thickness, dielectrics, er
    board.footprints / board.fp("U1")           # Footprint: ref, value, pose, pads, courtyard
    board.pad("U1.3")                           # Pad: net, polygon(layer), hole, pin name / type
    board.tracks / board.vias / board.zones     # copper items, each with .net and .uuid and .shape
    board.keepouts                              # rule areas (zones with keep-out settings)
    board.outline / board.holes()               # board shape with cut-outs; every drilled hole
    board.connections_total()                   # how many connections the netlist needs

    mark = board.mark()
    t = board.add_track("/SPI1_SCK", "F.Cu", (10, 10), (12, 10), 0.15)
    v = board.add_via("/SPI1_SCK", (12, 10), 0.4, 0.2)
    board.undo(mark)                            # exactly back to the state at the mark
    board.move_footprint("C12", 101.5, 80.25, rot=90, side="B")     # model moves at once, file on save
    board.save("copy.kicad_pcb")                # never the file it was loaded from (HR-OUT-01)

Geometry is in millimetres, board coordinates, Y down; shapes are shapely geometries. Everything is read from
the file itself (no pcbnew). Untouched parts of the file are written back byte for byte; new tracks, vias and
zones are added to the tree in the file's own style; footprint moves are applied by KiCad's own code when the
board is saved (pcbx.kicad.apply_placement), because only KiCad can flip and rotate every footprint detail.

Reading conventions (pad transforms, arcs, stack-up, net references) follow kicad_plugin/twinlib/kicad_pcb.py
(copy in sources/kicad_plugin/twinlib/); the model, the lossless editing and the pad polygons are new here.
"""
from __future__ import annotations

import hashlib
import math
import shutil
import uuid as uuid_module
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

from . import geom, sexpr
from .sexpr import Node, Q

Pt = Tuple[float, float]

# A zone is BOARD-WIDE when its drawn outline covers at least this share of the board outline: the measure of
# ACCEPTANCE.md section 6 for a ground plane (ACCEPTANCE_NOTES.md N-001) and for a supply plane (N-021).
BOARD_WIDE = 0.80

# Task C-001, the outline that footprints help to close. Two loops are THE SAME loop where the area between them is
# not more than SAME_LOOP_MM2 - the area below which `geom.chain_loops` itself drops a face. CARRIERS_NAMED: how
# many of the footprints that carry the outline one sentence names (the list "carried_by" always holds them all).
SAME_LOOP_MM2 = 1e-6
CARRIERS_NAMED = 6
# Task C-613: a dielectric of several SHEETS is read with every one of them behind this switch (pcbx.improve).
SHEETS_SWITCH = "V2-STACKUP-SHEETS"


class BoardError(ValueError):
    """The file is not a board pcbx can use, or an edit is not possible."""


# ============================================================================================= stack-up
class Stackup:
    """Physical layers of the board, top to bottom, as stored in (setup (stackup ...))."""

    def __init__(self, layers: List[dict], copper: List[str], board_thickness: float):
        self.layers = layers                      # [{name, type, thickness, material, epsilon_r, loss_tangent}]
        self.copper = copper
        self.defined_in_file = any(l["type"] == "copper" and l["thickness"] > 0 for l in layers)
        self.board_thickness = board_thickness

    def copper_thickness(self, layer: str) -> float:
        """Copper thickness of a layer in mm; 0.035 (1 oz, ASSUMED) when the file has no stack-up."""
        for entry in self.layers:
            if entry["name"] == layer and entry["thickness"] > 0:
                return entry["thickness"]
        return 0.035

    def dielectrics_between(self, layer_a: str, layer_b: str) -> List[dict]:
        """The dielectric entries between two copper layers (any order). Empty when the file has no stack-up."""
        names = [entry["name"] for entry in self.layers]
        if layer_a not in names or layer_b not in names:
            return []
        i, j = sorted((names.index(layer_a), names.index(layer_b)))
        return [entry for entry in self.layers[i + 1:j] if entry["type"] in ("core", "prepreg")]

    def distance(self, layer_a: str, layer_b: str) -> float:
        """Dielectric thickness between two copper layers (copper in between included). Without a stack-up in
        the file: board thickness spread evenly over the gaps (ASSUMED)."""
        if layer_a == layer_b:
            return 0.0
        names = [entry["name"] for entry in self.layers]
        if self.defined_in_file and layer_a in names and layer_b in names:
            i, j = sorted((names.index(layer_a), names.index(layer_b)))
            return sum(entry["thickness"] for entry in self.layers[i + 1:j])
        if layer_a in self.copper and layer_b in self.copper and len(self.copper) > 1:
            gaps = abs(self.copper.index(layer_a) - self.copper.index(layer_b))
            return self.board_thickness * gaps / (len(self.copper) - 1)
        return self.board_thickness

    def epsilon_r(self, layer_a: str, layer_b: str, default: float = 4.5) -> float:
        """Thickness-weighted relative permittivity between two copper layers (default 4.5 ASSUMED for FR-4)."""
        parts = [d for d in self.dielectrics_between(layer_a, layer_b) if d["thickness"] > 0 and d["epsilon_r"] > 0]
        total = sum(d["thickness"] for d in parts)
        return sum(d["thickness"] * d["epsilon_r"] for d in parts) / total if total > 0 else default


def stackup_sheets(layer: Node) -> List[Tuple[float, float]]:
    """(thickness mm, epsilon_r) of every SHEET of one layer of the stack-up, as KiCad 9 writes them (task C-613):
    ONE `(layer "dielectric 1" ...)` node holds the first sheet's (thickness ...) (material ...) (epsilon_r ...)
    (loss_tangent ...), then for each further sheet the bare word `addsublayer` and that sheet's own figures as
    further children of the same node - there is no `(addsublayer ...)` list. A layer of one sheet gives one pair;
    0.0 where a sheet names no thickness or no permittivity."""
    sheets: List[List[float]] = [[0.0, 0.0]]
    for item in layer.items[1:]:
        if item.__class__ is Node:
            if item.head == "thickness":
                sheets[-1][0] = item.fvalue(None, 0.0)
            elif item.head == "epsilon_r":
                sheets[-1][1] = item.fvalue(None, 0.0)
        elif item.raw == "addsublayer":
            sheets.append([0.0, 0.0])
    return [(thickness, epsilon) for thickness, epsilon in sheets]


def _every_sheet() -> bool:
    """C-613: is a dielectric of several sheets read with ALL of them (switch V2-STACKUP-SHEETS)? Asked only for a
    board that HAS such a layer: every other board is read exactly as before and never names the switch."""
    from . import improve
    return improve.on(SHEETS_SWITCH)


# ============================================================================================= model objects
class Pad:
    """A pad of a footprint. Absolute geometry follows the pose of its footprint."""
    __slots__ = ("fp", "number", "kind", "shape", "lx", "ly", "langle", "w", "h", "drill", "offset", "layers",
                 "net", "pinfunction", "pintype", "rratio", "chamfer_ratio", "chamfer_corners", "rect_delta",
                 "primitives", "anchor", "node", "remove_unused", "clearance", "has_padstack", "_cache")

    def __init__(self):
        self._cache = {}

    @property
    def name(self) -> str:
        return f"{self.fp.ref}.{self.number}"

    @property
    def pos(self) -> Pt:
        fp = self.fp
        ly = -self.ly if fp.mirror else self.ly
        dx, dy = geom.rot(self.lx, ly, fp.rot)
        return fp.x + dx, fp.y + dy

    @property
    def angle(self) -> float:
        """Absolute orientation of the pad copper, degrees."""
        fp = self.fp
        return fp.rot + (-self.langle if fp.mirror else self.langle)

    @property
    def clearance_override(self) -> Optional[float]:
        """KiCad's LOCAL clearance of this pad, mm: its own `(clearance x)` when that is above 0, else its
        footprint's, else None. Where one of two items has it, KiCad's DRC uses it INSTEAD of the net class and
        of the custom rules (two items with one: the larger; never below the board minimum) - pass it to
        `Rules.clearance(..., override_a=, override_b=)`. Measured with KiCad 9.0.6 by BUILDER-C."""
        if self.clearance:
            return self.clearance
        own = getattr(self.fp, "clearance", None)
        return own if own else None

    @property
    def smd(self) -> bool:
        return self.kind in ("smd", "connect")

    @property
    def plated(self) -> bool:
        return self.kind == "thru_hole"

    def on_layer(self, layer: str) -> bool:
        return layer in self.copper_layers

    @property
    def copper_layers(self) -> List[str]:
        board, fp = self.fp.board, self.fp
        if not fp.mirror:
            return self.layers
        return [board.flip_layer(layer) for layer in self.layers]

    def local_shape(self) -> Polygon:
        """Copper outline in the pad's own frame (origin = pad position, before rotation)."""
        cached = self._cache.get("local")
        if cached is not None:
            return cached
        w, h = self.w, self.h
        if self.shape == "circle":
            shape = geom.circle(0.0, 0.0, w / 2.0)
        elif self.shape == "oval":
            shape = geom.oval(w, h)
        elif self.shape == "rect":
            shape = box(-w / 2.0, -h / 2.0, w / 2.0, h / 2.0)
        elif self.shape == "roundrect":
            shape = geom.rect_like(w, h, radius=self.rratio * min(w, h),
                                   chamfer=self.chamfer_ratio * min(w, h), chamfered=self.chamfer_corners)
        elif self.shape == "trapezoid":
            shape = geom.trapezoid(w, h, self.rect_delta[0], self.rect_delta[1])
        elif self.shape == "custom":
            parts = []
            if self.anchor == "rect":
                parts.append(box(-w / 2.0, -h / 2.0, w / 2.0, h / 2.0))
            else:
                parts.append(geom.circle(0.0, 0.0, min(w, h) / 2.0))
            parts.extend(self.primitives)
            shape = unary_union([p for p in parts if not p.is_empty])
        else:
            shape = box(-w / 2.0, -h / 2.0, w / 2.0, h / 2.0)
        if self.offset != (0.0, 0.0) and self.shape != "custom":
            from shapely import affinity
            shape = affinity.translate(shape, self.offset[0], self.offset[1])
        self._cache["local"] = shape
        return shape

    def polygon(self, layer: Optional[str] = None):
        """Copper of the pad in board coordinates (the same outline on every copper layer it is on).
        Returns an empty polygon for a layer the pad has no copper on."""
        if layer is not None and layer not in self.copper_layers:
            return Polygon()
        cached = self._cache.get("abs")
        if cached is None:
            shape = self.local_shape()
            if self.fp.mirror:
                from shapely import affinity
                shape = affinity.scale(shape, xfact=1.0, yfact=-1.0, origin=(0, 0))
            x, y = self.pos
            cached = geom.place(shape, x, y, self.angle)
            self._cache["abs"] = cached
        return cached

    def hole(self):
        """The drilled hole in board coordinates (a circle or a slot), or None."""
        if not self.drill:
            return None
        cached = self._cache.get("hole")
        if cached is None:
            dw, dh = self.drill
            shape = geom.oval(dw, dh) if abs(dw - dh) > 1e-9 else geom.circle(0.0, 0.0, dw / 2.0)
            x, y = self.pos
            cached = geom.place(shape, x, y, self.angle)
            self._cache["hole"] = cached
        return cached

    def invalidate(self) -> None:
        local = self._cache.get("local")
        self._cache = {"local": local} if local is not None else {}

    def __repr__(self) -> str:
        return f"Pad({self.name}, {self.net!r}, {self.shape} {self.w}x{self.h})"


class Footprint:
    """A placed part. `mirror` is True while the model holds it on the other side than the file does."""
    __slots__ = ("board", "node", "ref", "value", "lib_id", "x", "y", "rot", "side", "locked", "attrs", "dnp",
                 "properties", "sheetname", "sheetfile", "path", "uuid", "pads", "mirror", "file_pose", "clearance",
                 "_local_courtyard", "_local_bbox_pts", "has_zones", "zones", "_cache")

    def __init__(self):
        self.pads: List[Pad] = []
        self.zones: List["Zone"] = []          # rule areas drawn inside the footprint; they move with it
        self.mirror = False
        self._cache = {}

    @property
    def pose(self) -> Tuple[float, float, float, str]:
        return self.x, self.y, self.rot, self.side

    @property
    def moved(self) -> bool:
        return self.pose != self.file_pose

    @property
    def smd(self) -> bool:
        return "smd" in self.attrs

    @property
    def through_hole(self) -> bool:
        return "through_hole" in self.attrs or any(p.kind == "thru_hole" for p in self.pads)

    def pad(self, number: str) -> Optional[Pad]:
        for pad in self.pads:
            if pad.number == str(number):
                return pad
        return None

    def nets(self) -> List[str]:
        return sorted({pad.net for pad in self.pads if pad.net})

    def _abs(self, shape):
        if shape is None or shape.is_empty:
            return shape
        if self.mirror:
            from shapely import affinity
            shape = affinity.scale(shape, xfact=1.0, yfact=-1.0, origin=(0, 0))
        return geom.place(shape, self.x, self.y, self.rot)

    def courtyard(self):
        """Courtyard of the part in board coordinates. When the footprint draws none: the bounding box of its
        pads and drawings grown by 0.25 mm (ASSUMED margin)."""
        cached = self._cache.get("courtyard")
        if cached is None:
            cached = self._abs(self._local_courtyard)
            self._cache["courtyard"] = cached
        return cached

    def bbox(self) -> Tuple[float, float, float, float]:
        return self.courtyard().bounds

    def invalidate(self) -> None:
        self._cache = {}
        for pad in self.pads:
            pad.invalidate()
        for zone in self.zones:
            zone._outline = None

    def __repr__(self) -> str:
        return f"Footprint({self.ref}, {self.value!r}, ({self.x:.3f}, {self.y:.3f}) {self.rot:g} deg, {self.side})"


class Track:
    """A straight track segment, or an arc track (kind 'arc' with `mid`)."""
    __slots__ = ("node", "kind", "net", "layer", "start", "end", "mid", "width", "uuid", "locked", "_shape")

    @property
    def points(self) -> List[Pt]:
        if self.kind == "arc":
            return geom.arc_points(self.start, self.mid, self.end)
        return [self.start, self.end]

    @property
    def length(self) -> float:
        if self.kind == "arc":
            return geom.arc_length(self.start, self.mid, self.end)
        return math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])

    @property
    def shape(self):
        if self._shape is None:
            self._shape = geom.stroke(self.points, self.width)
        return self._shape

    @property
    def layers(self) -> List[str]:
        return [self.layer]

    def __repr__(self) -> str:
        return f"Track({self.net!r}, {self.layer}, {self.start} -> {self.end}, w {self.width})"


class Via:
    __slots__ = ("node", "net", "x", "y", "size", "drill", "layer_pair", "kind", "uuid", "locked", "free",
                 "board", "remove_unused", "_shape", "_hole")

    @property
    def pos(self) -> Pt:
        return self.x, self.y

    @property
    def layers(self) -> List[str]:
        """Copper layers the via spans, in stack order."""
        copper = self.board.copper_layers
        a, b = self.layer_pair
        if a in copper and b in copper:
            i, j = sorted((copper.index(a), copper.index(b)))
            return copper[i:j + 1]
        return list(copper)

    @property
    def shape(self):
        if self._shape is None:
            self._shape = geom.circle(self.x, self.y, self.size / 2.0)
        return self._shape

    def hole(self):
        if self._hole is None:
            self._hole = geom.circle(self.x, self.y, self.drill / 2.0)
        return self._hole

    def __repr__(self) -> str:
        return f"Via({self.net!r}, ({self.x}, {self.y}), {self.size}/{self.drill}, {self.layer_pair})"


class Zone:
    """A copper zone or a rule area (keep-out). Filled polygons are read on demand."""
    __slots__ = ("node", "net", "name", "layers", "all_layers", "priority", "uuid", "locked", "keepout", "clearance",
                 "min_thickness", "connect_pads", "island_mode", "island_area_min", "teardrop", "footprint",
                 "outline_pts", "board", "thermal_gap", "thermal_bridge", "_outline", "_fills", "_fp", "_local_pts")

    @property
    def is_rule_area(self) -> bool:
        return self.keepout is not None

    @property
    def outline(self):
        """The drawn boundary of the zone as a polygon (board coordinates), its cut-outs as holes. A zone drawn
        inside a footprint follows that footprint when the model moves it."""
        if self._outline is None:
            rings = self.outline_pts
            fp = self._fp
            if fp is not None and fp.moved and self._local_pts is not None:
                rings = [geom.transform([(x, -y) if fp.mirror else (x, y) for x, y in ring], fp.x, fp.y, fp.rot)
                         for ring in self._local_pts]
            # KiCad reads the first `polygon` of a zone as its outline and every further one as a CUT-OUT
            # (ZONE::AddPolygon: AddOutline for the first, AddHole after). United, a cut-out counted as pour:
            # the +3V3 zone of public_rp2040_minimal had 2550.0 mm2 where KiCad's outline has 1564.3 (CASE-079).
            if rings and len(rings[0]) >= 3:
                outline = geom.polygon_from_ring(rings[0])
                cuts = [geom.polygon_from_ring(pts) for pts in rings[1:] if len(pts) >= 3]
                self._outline = outline.difference(unary_union(cuts)) if cuts else outline
            else:
                self._outline = unary_union([])
        return self._outline

    @property
    def active_layers(self) -> List[str]:
        """Copper layers of the zone as the model has it now: a footprint's own zone changes side with it."""
        fp = self._fp
        if fp is not None and fp.mirror:
            return [self.board.flip_layer(layer) for layer in self.layers]
        return self.layers

    def _read_fills(self) -> Dict[str, List[List[Pt]]]:
        if self._fills is None:
            fills: Dict[str, List[List[Pt]]] = {}
            for filled in self.node.children("filled_polygon"):
                layer = filled.value("layer") or (self.layers[0] if self.layers else "")
                pts_node = filled.child("pts")
                if pts_node is None:
                    continue
                fills.setdefault(layer, []).append(_read_pts(pts_node))
            self._fills = fills
        return self._fills

    def fill_rings(self, layer: str) -> List[List[Pt]]:
        """The filled areas on a layer as KiCad saved them: one point list per connected piece."""
        return self._read_fills().get(layer, [])

    def pieces(self, layer: str) -> int:
        """Number of separate copper pieces of this zone on a layer after KiCad's fill."""
        return len(self.fill_rings(layer))

    def filled_area(self, layer: str) -> float:
        return sum(geom.ring_area(ring) for ring in self.fill_rings(layer))

    def fill(self, layer: str):
        """Filled copper on a layer as a shapely geometry (holes resolved)."""
        polys = [geom.polygon_from_ring(ring) for ring in self.fill_rings(layer)]
        polys = [p for p in polys if not p.is_empty]
        if not polys:
            return Polygon()
        return unary_union(polys) if len(polys) > 1 else polys[0]

    @property
    def is_filled(self) -> bool:
        return any(True for _ in self.node.children("filled_polygon"))

    def __repr__(self) -> str:
        kind = "RuleArea" if self.is_rule_area else "Zone"
        return f"{kind}({self.net!r}, {self.name!r}, {self.layers}, prio {self.priority})"


class Hole:
    __slots__ = ("x", "y", "shape", "diameter", "plated", "owner", "net", "kind")

    def __init__(self, x, y, shape, diameter, plated, owner, net, kind):
        self.x, self.y, self.shape, self.diameter = x, y, shape, diameter
        self.plated, self.owner, self.net, self.kind = plated, owner, net, kind

    def __repr__(self) -> str:
        return f"Hole({self.kind}, ({self.x:.3f}, {self.y:.3f}), d {self.diameter}, {self.owner})"


# ============================================================================================= reading helpers
def _xy(node: Optional[Node]) -> Pt:
    if node is None:
        return 0.0, 0.0
    atoms = node.items
    return float(atoms[1].raw), float(atoms[2].raw)


def _read_pts(pts_node: Node) -> List[Pt]:
    """(pts (xy x y) ... (arc (start) (mid) (end)) ...) -> point list (arcs as polylines)."""
    out: List[Pt] = []
    for item in pts_node.items[1:]:
        if item.__class__ is not Node:
            continue
        head = item.items[0].raw
        if head == "xy":
            out.append((float(item.items[1].raw), float(item.items[2].raw)))
        elif head == "arc":
            arc = geom.arc_points(_xy(item.child("start")), _xy(item.child("mid")), _xy(item.child("end")))
            out.extend(arc if not out or out[-1] != arc[0] else arc[1:])
    return out


def _stroke_width(node: Node, default: float = 0.0) -> float:
    stroke = node.child("stroke")
    if stroke is not None:
        return stroke.fvalue("width", default)
    return node.fvalue("width", default)


def _is_filled(node: Node) -> bool:
    fill = node.child("fill")
    if fill is None:
        return False
    values = fill.values()
    if values:
        return values[0] in ("yes", "solid")
    return (fill.value("type") or "none") in ("solid", "yes", "background")


def _graphic(node: Node, kind: str):
    """A gr_* / fp_* drawing as (shapely geometry in the node's own coordinates, line width, filled?).
    Lines and arcs come back as LineStrings, closed shapes as Polygons. None for texts and unknown items."""
    width = _stroke_width(node)
    if kind == "line":
        return LineString([_xy(node.child("start")), _xy(node.child("end"))]), width, False
    if kind == "rect":
        (x1, y1), (x2, y2) = _xy(node.child("start")), _xy(node.child("end"))
        return box(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), width, _is_filled(node)
    if kind == "circle":
        centre, edge = _xy(node.child("center")), _xy(node.child("end"))
        return geom.circle(centre[0], centre[1], math.hypot(edge[0] - centre[0], edge[1] - centre[1])), width, _is_filled(node)
    if kind == "arc":
        start, mid, end = node.child("start"), node.child("mid"), node.child("end")
        if mid is not None:
            return LineString(geom.arc_points(_xy(start), _xy(mid), _xy(end))), width, False
        # KiCad 5 / 6: (start = centre) (end = arc start) (angle a)
        (cx, cy), (sx, sy) = _xy(start), _xy(end)
        sweep = node.fvalue("angle", 0.0)
        radius = math.hypot(sx - cx, sy - cy)
        a0 = math.atan2(sy - cy, sx - cx)
        steps = max(2, geom.segments_for(radius, math.radians(sweep)))
        pts = [(cx + radius * math.cos(a0 + math.radians(sweep) * i / steps),
                cy + radius * math.sin(a0 + math.radians(sweep) * i / steps)) for i in range(steps + 1)]
        return LineString(pts), width, False
    if kind == "poly":
        pts_node = node.child("pts")
        pts = _read_pts(pts_node) if pts_node is not None else []
        if len(pts) < 3:
            return None
        return geom.polygon_from_ring(pts), width, True if node.child("fill") is None else _is_filled(node)
    if kind in ("curve", "bezier"):
        pts_node = node.child("pts")
        pts = _read_pts(pts_node) if pts_node is not None else []
        if len(pts) == 4:
            return LineString(geom.bezier_points(*pts)), width, False
    return None


_GRAPHIC_KINDS = {"line": "line", "rect": "rect", "circle": "circle", "arc": "arc", "poly": "poly",
                  "curve": "curve", "bezier": "bezier"}


# Text on a copper layer is copper for KiCad's DRC: it keeps the clearance to every net, and a part or a track laid
# over the board's name is a `clearance` error (found by BUILDER-C on complex_hierarchy and pic_programmer, 2026-12-01).
# pcbx reads no font; the obstacle is a box that holds the text for certain (the idea is BUILDER-C's, from
# pcbx.place.model). The bounds are upper bounds of KiCad 9.0.6's stroke font, measured with KiCad's own outline
# (TransformTextToPolySet) on the 22 copper texts of the registry boards and on constructed strings
# (tests/test_board_model.py::CopperText): the widest glyphs are 1.27 ('m'), 1.29 (Greek / Cyrillic capitals) and
# 1.42 (CJK) font widths; a line reaches 0.93 font heights above its anchor (accented capitals) and 0.84 below
# (brackets, descenders), pen excluded; the pitch of the lines is KiCad's 1.62.
TEXT_ADVANCE = 1.5         # width of a character / font width (measured maximum 1.42)
TEXT_LINE = 1.7            # pitch of the lines / font height (KiCad: 1.62)
TEXT_REACH = 1.0           # reach of one line above and below its anchor / font height (measured 0.93 and 0.84)


def _text_words(node: Node) -> str:
    """The string of a gr_text / fp_text node ('fp_text user "ABC" ...': the last plain item before the lists)."""
    atoms = node.atoms()
    words = str(atoms[-1].value) if atoms else ""
    return words.replace("\\n", "\n")


def _text_hidden(node: Node) -> bool:
    effects = node.child("effects")
    for holder in (node, effects):
        if holder is None:
            continue
        if any(atom.raw == "hide" for atom in holder.atoms()):
            return True
        hide = holder.child("hide")
        if hide is not None and (hide.value() in (None, "yes", True) or str(hide.value()) == "yes"):
            return True
    return False


def _text_extent(node: Node) -> Tuple[float, float, float]:
    """(half width, half height, angle in degrees) of the box that holds a text drawn at its anchor: both sides of
    the anchor where the text is justified to one side (pcbx does not decide which side KiCad draws on)."""
    at = node.floats("at")
    effects = node.child("effects")
    font = effects.child("font") if effects is not None else None
    size = font.floats("size") if font is not None else []
    height, width = (size[0], size[1]) if len(size) >= 2 else (1.0, 1.0)
    thickness = font.fvalue("thickness", 0.15 * height) if font is not None else 0.15 * height
    justify = effects.child("justify") if effects is not None else None
    flags = {atom.raw for atom in justify.atoms()} if justify is not None else set()
    lines = _text_words(node).split("\n") or [""]
    wide = max(len(line) for line in lines) * width * TEXT_ADVANCE + thickness
    high = (len(lines) - 1) * height * TEXT_LINE + 2.0 * height * TEXT_REACH + thickness
    half_x = wide if flags & {"left", "right"} else wide / 2.0
    half_y = high if flags & {"top", "bottom"} else high / 2.0
    return half_x, half_y, (at[2] if len(at) > 2 else 0.0)


def _text_shape(node: Node, kind: str):
    """A text or text box on a copper layer as an obstacle, in the node's own coordinates: a box that holds the
    text for certain (turned both ways round its anchor, so that the sign of KiCad's angle does not matter).
    None for a hidden text and for a node without a position."""
    if _text_hidden(node):
        return None
    if kind == "text_box":
        start, end = node.floats("start"), node.floats("end")
        pts_node = node.child("pts")
        if len(start) >= 2 and len(end) >= 2:
            return box(min(start[0], end[0]), min(start[1], end[1]), max(start[0], end[0]), max(start[1], end[1]))
        pts = _read_pts(pts_node) if pts_node is not None else []
        return geom.polygon_from_ring(pts) if len(pts) >= 3 else None
    at = node.floats("at")
    if len(at) < 2:
        return None
    half_x, half_y, angle = _text_extent(node)
    corners = [(-half_x, -half_y), (half_x, -half_y), (half_x, half_y), (-half_x, half_y)]
    turned = [geom.polygon_from_ring(geom.transform(corners, at[0], at[1], turn)) for turn in (angle, -angle)]
    return turned[0] if abs(angle) % 180.0 < 1e-9 else unary_union(turned)


def _coords(shape) -> List[Pt]:
    """Outline points of a line, polygon or multi-polygon."""
    if shape is None or shape.is_empty:
        return []
    if isinstance(shape, LineString):
        return list(shape.coords)
    if isinstance(shape, Polygon):
        return list(shape.exterior.coords)
    out: List[Pt] = []
    for part in getattr(shape, "geoms", []):
        out.extend(_coords(part))
    return out


def _copper_of(shape, width: float, filled: bool):
    """Copper a drawing makes on a copper layer."""
    if isinstance(shape, LineString):
        return shape.buffer(max(width, 0.001) / 2.0, quad_segs=geom.quad_segs(max(width, 0.001) / 2.0))
    if filled:
        return shape.buffer(width / 2.0) if width > 0 else shape
    return shape.boundary.buffer(max(width, 0.001) / 2.0)


def _carriers_said(refs: Sequence[str]) -> str:
    """The footprints that carry the outline, in one clause without a colon (task C-001): 'J15 carries a piece of
    the outline and is not moved'."""
    named = ", ".join(refs[:CARRIERS_NAMED]) + (" ..." if len(refs) > CARRIERS_NAMED else "")
    return f"{named} " + ("carries a piece of the outline and is" if len(refs) == 1
                          else "carry pieces of the outline and are") + " not moved"


# ============================================================================================= the board
class Board:
    def __init__(self):
        self.path: Optional[Path] = None
        self.doc: Optional[sexpr.Document] = None
        self.root: Optional[Node] = None
        self.version = 0
        self.generator_version = ""
        self.copper_layers: List[str] = []
        self.layer_types: Dict[str, str] = {}
        self.layer_user_names: Dict[str, str] = {}
        self.stackup: Optional[Stackup] = None
        self.thickness = 1.6
        self.net_codes: Dict[int, str] = {}
        self.net_ids: Dict[str, int] = {}
        self.footprints: List[Footprint] = []
        self.tracks: List[Track] = []
        self.vias: List[Via] = []
        self.zones: List[Zone] = []
        self.copper_graphics: List[dict] = []
        self.edge_lines: List[List[Pt]] = []
        self.part_edge_lines: List[List[Pt]] = []      # those of them a footprint draws: they move with its part (B-372)
        self.part_edge_owners: List[Footprint] = []    # ... and the footprint of each of those, in the same order (C-001)
        self.margin_lines: List[List[Pt]] = []         # centre lines of graphics on the Margin layer (board and footprints)
        # the same graphics in the same order as (points, stroke width mm, filled?): KiCad's copper_edge_clearance
        # measures to the DRAWN line of a Margin graphic (centre line widened by half the stroke), CASE-047
        self.margin_strokes: List[Tuple[List[Pt], float, bool]] = []
        self.warnings: List[str] = []
        self._by_ref: Dict[str, Footprint] = {}
        self._outline = None
        self._undo: List[tuple] = []
        self._uuid_key = "uuid"
        self._uses_net_codes = True
        self.source_sha256 = ""
        self._uuid_seed: Optional[str] = None
        self._uuid_count = 0

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, path) -> "Board":
        from . import holdout, kfile
        path = Path(path)
        holdout.guard(path)
        doc = sexpr.load(path)
        board = cls.from_document(doc)
        board.path = path
        board.source_sha256 = kfile.sha256_of(path)
        return board

    @classmethod
    def from_document(cls, doc: sexpr.Document) -> "Board":
        root = doc.root
        if root.head != "kicad_pcb":
            raise BoardError(f"not a KiCad board file (the first list is '{root.head}', expected 'kicad_pcb')")
        board = cls()
        board.doc, board.root = doc, root
        board.version = int(root.value("version", "0") or 0)
        board.generator_version = root.value("generator_version", "") or ""
        board._read_layers()
        board._read_setup()
        nets_declared = False
        for item in root.items:
            if item.__class__ is not Node:
                continue
            head = item.items[0].raw
            if head == "net":
                atoms = item.atoms()
                if len(atoms) >= 2:
                    code, name = int(atoms[0].raw), atoms[1].value
                    board.net_codes[code] = name
                    board.net_ids[name] = code
                    nets_declared = True
            elif head in ("footprint", "module"):
                board._read_footprint(item)
            elif head == "segment":
                board.tracks.append(board._read_track(item, "segment"))
            elif head == "arc":
                board.tracks.append(board._read_track(item, "arc"))
            elif head == "via":
                board.vias.append(board._read_via(item))
            elif head == "zone":
                board.zones.append(board._read_zone(item, None))
            elif head.startswith("gr_"):
                board._read_board_graphic(item, head[3:])
        board._uses_net_codes = nets_declared
        for fp in board.footprints:
            board._by_ref.setdefault(fp.ref, fp)
        if any(n.child("tstamp") is not None for n in list(root.children("segment"))[:3] + list(root.children("footprint"))[:3]):
            board._uuid_key = "tstamp"
        return board

    def _read_layers(self) -> None:
        layers = self.root.child("layers")
        if layers is None:
            raise BoardError("the board file has no (layers ...) section")
        copper = []
        for entry in layers.children():
            atoms = entry.items
            if len(atoms) < 3:
                continue
            number, name = atoms[0].raw, atoms[1].value
            if name.endswith(".Cu"):
                kind = atoms[2].value if atoms[2].__class__ is sexpr.Atom else "signal"
                copper.append((name, kind))
                self.layer_types[name] = kind
                if len(atoms) > 3 and atoms[3].__class__ is sexpr.Atom:
                    self.layer_user_names[name] = atoms[3].value
        # file order is F.Cu, In1 .. InN, B.Cu in KiCad 6-8 and F.Cu, B.Cu, In1 .. in KiCad 9: sort by role
        def order(entry):
            name = entry[0]
            if name == "F.Cu":
                return 0
            if name == "B.Cu":
                return 10 ** 6
            digits = "".join(ch for ch in name if ch.isdigit())
            return int(digits) if digits else 500
        self.copper_layers = [name for name, _kind in sorted(copper, key=order)]

    def _read_setup(self) -> None:
        general = self.root.child("general")
        if general is not None:
            self.thickness = general.fvalue("thickness", 1.6)
        layers: List[dict] = []
        setup = self.root.child("setup")
        stack = setup.child("stackup") if setup is not None else None
        if stack is not None:
            for layer in stack.children("layer"):
                atoms = layer.atoms()
                name = atoms[0].value if atoms else ""
                kind = layer.value("type", "") or ""
                thickness = layer.fvalue("thickness", 0.0)
                # a dielectric with several sub-layers lists them as (addsublayer ...): sum their thickness
                extra, er_weighted = 0.0, 0.0
                sub = [n for n in layer.children("addsublayer")]
                epsilon = layer.fvalue("epsilon_r", 0.0)
                if sub:
                    for part in sub:
                        extra += part.fvalue("thickness", 0.0)
                # C-613 (switch V2-STACKUP-SHEETS): KiCad 9 writes no (addsublayer ...) list - the further sheets of a
                # dielectric are further (thickness ...) / (epsilon_r ...) children of THIS node, so the lines above
                # read the first sheet alone (tinytapeout_rp2040: 0.06813 mm between F.Cu and In1.Cu where KiCad
                # counts two sheets, 0.13626 mm). With the switch every sheet counts, as in KiCad: the thickness is
                # the sum, the permittivity the mean weighted by thickness of the sheets that name one.
                sheets = stackup_sheets(layer)
                if len(sheets) > 1 and _every_sheet():
                    thickness, extra = sum(sheet[0] for sheet in sheets), 0.0
                    named = [sheet for sheet in sheets if sheet[0] > 0 and sheet[1] > 0]
                    if named:
                        epsilon = sum(sheet[0] * sheet[1] for sheet in named) / sum(sheet[0] for sheet in named)
                layers.append({"name": name, "type": kind, "thickness": thickness + extra,
                               "material": layer.value("material", "") or "", "epsilon_r": epsilon,
                               "loss_tangent": layer.fvalue("loss_tangent", 0.0),
                               "is_copper": name.endswith(".Cu")})
        self.stackup = Stackup(layers, self.copper_layers, self.thickness)

    def flip_layer(self, layer: str) -> str:
        """The layer a copper layer becomes when its footprint goes to the other side."""
        copper = self.copper_layers
        if layer in copper:
            return copper[len(copper) - 1 - copper.index(layer)]
        if layer.startswith("F."):
            return "B." + layer[2:]
        if layer.startswith("B."):
            return "F." + layer[2:]
        return layer

    def _net_of(self, node: Node) -> str:
        net = node.child("net")
        if net is None:
            return ""
        atoms = net.atoms()
        if not atoms:
            return ""
        if len(atoms) >= 2:
            return atoms[1].value
        if atoms[0].quoted:
            return atoms[0].value
        try:
            return self.net_codes.get(int(atoms[0].raw), "")
        except ValueError:
            return atoms[0].value

    def _expand_layers(self, names: Iterable[str]) -> List[str]:
        out = []
        for name in names:
            if name == "*.Cu":
                out.extend(self.copper_layers)
            elif name == "F&B.Cu":
                out.extend(["F.Cu", "B.Cu"])
            elif name.endswith(".Cu"):
                out.append(name)
        seen, unique = set(), []
        for name in out:
            if name not in seen and name in self.copper_layers:
                seen.add(name)
                unique.append(name)
        return unique

    # ------------------------------------------------------------------ footprints
    def _read_footprint(self, node: Node) -> None:
        fp = Footprint()
        fp.board, fp.node = self, node
        atoms = node.atoms()
        fp.lib_id = atoms[0].value if atoms else ""
        at = node.child("at")
        fp.x, fp.y = _xy(at)
        at_atoms = at.atoms() if at is not None else []
        fp.rot = float(at_atoms[2].raw) if len(at_atoms) > 2 else 0.0
        layer = node.value("layer", "F.Cu") or "F.Cu"
        fp.side = "B" if layer.startswith("B.") else "F"
        fp.file_pose = (fp.x, fp.y, fp.rot, fp.side)
        fp.locked = node.has_flag("locked")
        fp.clearance = node.fvalue("clearance", 0.0) if node.child("clearance") is not None else None   # local clearance
        attr = node.child("attr")
        fp.attrs = attr.values() if attr is not None else []
        fp.dnp = "dnp" in fp.attrs or node.has_flag("dnp")
        fp.uuid = node.value("uuid") or node.value("tstamp") or ""
        fp.path = node.value("path", "") or ""
        props: Dict[str, str] = {}
        for prop in node.children("property"):
            patoms = prop.atoms()
            if len(patoms) >= 2:
                props[patoms[0].value] = patoms[1].value
            elif patoms:
                props[patoms[0].value] = ""
        ref, value = props.get("Reference"), props.get("Value")
        for text in node.children("fp_text"):
            tatoms = text.atoms()
            if len(tatoms) >= 2 and tatoms[0].raw == "reference" and ref is None:
                ref = tatoms[1].value
            elif len(tatoms) >= 2 and tatoms[0].raw == "value" and value is None:
                value = tatoms[1].value
        fp.ref, fp.value = ref or "", value or ""
        fp.properties = {k: v for k, v in props.items() if k not in ("Reference", "Value")}
        fp.sheetname = node.value("sheetname", props.get("Sheetname", "")) or ""
        fp.sheetfile = node.value("sheetfile", props.get("Sheetfile", "")) or ""
        fp.has_zones = False

        courtyard_lines, courtyard_polys, body_pts = [], [], []
        for item in node.items[1:]:
            if item.__class__ is not Node:
                continue
            head = item.items[0].raw
            if head == "pad":
                pad = self._read_pad(item, fp)
                fp.pads.append(pad)
            elif head == "zone":
                fp.has_zones = True
                zone = self._read_zone(item, fp)
                fp.zones.append(zone)
                self.zones.append(zone)
            elif head.startswith("fp_") and head[3:] in _GRAPHIC_KINDS:
                layer_name = item.value("layer", "") or ""
                drawn = _graphic(item, head[3:])
                if drawn is None:
                    continue
                shape, width, filled = drawn
                if layer_name.endswith(".CrtYd"):
                    if isinstance(shape, LineString):
                        courtyard_lines.append(list(shape.coords))
                    else:
                        courtyard_polys.append(shape)
                elif layer_name.endswith(".Fab") or layer_name.endswith(".SilkS"):
                    body_pts.extend(_coords(shape))
                elif layer_name == "Edge.Cuts":
                    self.edge_lines.append(geom.transform(_coords(shape), fp.x, fp.y, fp.rot))
                    self.part_edge_lines.append(self.edge_lines[-1])
                    self.part_edge_owners.append(fp)
                elif layer_name == "Margin":
                    self.margin_lines.append(geom.transform(_coords(shape), fp.x, fp.y, fp.rot))
                    self.margin_strokes.append((self.margin_lines[-1], float(width or 0.0), bool(filled)))
                elif layer_name.endswith(".Cu"):
                    copper = geom.place(_copper_of(shape, width, filled), fp.x, fp.y, fp.rot)
                    self.copper_graphics.append({"layer": layer_name, "shape": copper, "net": self._net_of(item),
                                                 "owner": fp.ref, "node": item})
            elif head in ("fp_text", "fp_text_box", "property"):
                # a footprint's own text on a copper layer: a disc round its anchor that holds the text whatever
                # way it is turned (no board of the registry has one; the box of a board text is compared with KiCad)
                layer_name = item.value("layer", "") or ""
                at = item.floats("at")
                if layer_name.endswith(".Cu") and len(at) >= 2 and not _text_hidden(item):
                    half_x, half_y, _angle = _text_extent(item)
                    centre = geom.transform([(at[0], at[1])], fp.x, fp.y, fp.rot)[0]
                    self.copper_graphics.append({"layer": layer_name, "net": "", "owner": fp.ref, "node": item,
                                                 "shape": Point(centre).buffer(math.hypot(half_x, half_y), 16),
                                                 "kind": "text", "text": _text_words(item).replace("\n", " ")[:40]})
        polys = list(courtyard_polys)
        if courtyard_lines:
            polys.extend(geom.chain_loops(courtyard_lines, tolerance=0.005))
        if polys:
            local = unary_union(polys)
            if not isinstance(local, Polygon):
                local = local.convex_hull
        else:
            pts = list(body_pts)
            for pad in fp.pads:
                pts.extend(_coords(geom.place(pad.local_shape(), pad.lx, pad.ly, pad.langle)) or [(pad.lx, pad.ly)])
            if pts:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                local = box(min(xs) - 0.25, min(ys) - 0.25, max(xs) + 0.25, max(ys) + 0.25)
            else:
                local = box(-0.5, -0.5, 0.5, 0.5)
        fp._local_courtyard = local
        self.footprints.append(fp)

    def _read_pad(self, node: Node, fp: Footprint) -> Pad:
        pad = Pad()
        pad.fp, pad.node = fp, node
        atoms = node.atoms()
        pad.number = atoms[0].value if atoms else ""
        pad.kind = atoms[1].raw if len(atoms) > 1 else "smd"
        pad.shape = atoms[2].raw if len(atoms) > 2 else "rect"
        at = node.child("at")
        pad.lx, pad.ly = _xy(at)
        at_atoms = at.atoms() if at is not None else []
        absolute_angle = float(at_atoms[2].raw) if len(at_atoms) > 2 else 0.0
        pad.langle = absolute_angle - fp.rot
        size = node.child("size")
        pad.w, pad.h = _xy(size) if size is not None else (0.0, 0.0)
        pad.offset = (0.0, 0.0)
        pad.drill = None
        drill = node.child("drill")
        if drill is not None:
            values = [a.raw for a in drill.atoms()]
            numbers = [float(v) for v in values if v != "oval"]
            if numbers and numbers[0] > 0:
                pad.drill = (numbers[0], numbers[1] if ("oval" in values and len(numbers) > 1) else numbers[0])
            offset = drill.child("offset")
            if offset is not None:
                pad.offset = _xy(offset)
        layers = node.child("layers")
        pad.layers = self._expand_layers(layers.values() if layers is not None else [])
        pad.net = self._net_of(node)
        pad.pinfunction = node.value("pinfunction", "") or ""
        pad.pintype = node.value("pintype", "") or ""
        pad.rratio = node.fvalue("roundrect_rratio", 0.0)
        pad.chamfer_ratio = node.fvalue("chamfer_ratio", 0.0)
        chamfer = node.child("chamfer")
        pad.chamfer_corners = tuple(chamfer.values()) if chamfer is not None else ()
        delta = node.child("rect_delta")
        pad.rect_delta = _xy(delta) if delta is not None else (0.0, 0.0)
        pad.remove_unused = node.has_flag("remove_unused_layers") or node.has_flag("remove_unused_layer")
        pad.clearance = node.fvalue("clearance", 0.0) if node.child("clearance") is not None else None
        pad.has_padstack = node.child("padstack") is not None
        if pad.has_padstack:
            self.warnings.append(f"{fp.ref}.{pad.number}: per-layer pad stack - the front shape is used on every layer")
        pad.anchor = "circle"
        pad.primitives = []
        if pad.shape == "custom":
            options = node.child("options")
            if options is not None:
                pad.anchor = options.value("anchor", "circle") or "circle"
            primitives = node.child("primitives")
            if primitives is not None:
                for prim in primitives.children():
                    head = prim.items[0].raw
                    kind = head[3:] if head.startswith("gr_") else head
                    drawn = _graphic(prim, kind) if kind in _GRAPHIC_KINDS else None
                    if drawn is None:
                        continue
                    shape, width, filled = drawn
                    if kind == "poly":
                        filled = True if prim.child("fill") is None else _is_filled(prim)
                    pad.primitives.append(_copper_of(shape, width, filled))
        return pad

    # ------------------------------------------------------------------ tracks, vias, zones
    def _read_track(self, node: Node, kind: str) -> Track:
        track = Track()
        track.node, track.kind = node, kind
        track.start, track.end = _xy(node.child("start")), _xy(node.child("end"))
        track.mid = _xy(node.child("mid")) if kind == "arc" else None
        track.width = node.fvalue("width", 0.0)
        track.layer = node.value("layer", "") or ""
        track.net = self._net_of(node)
        track.uuid = node.value("uuid") or node.value("tstamp") or ""
        track.locked = node.has_flag("locked")
        track._shape = None
        return track

    def _read_via(self, node: Node) -> Via:
        via = Via()
        via.node, via.board = node, self
        via.x, via.y = _xy(node.child("at"))
        via.size = node.fvalue("size", 0.0)
        via.drill = node.fvalue("drill", 0.0)
        layers = node.child("layers")
        names = layers.values() if layers is not None else ["F.Cu", "B.Cu"]
        via.layer_pair = (names[0], names[-1]) if names else ("F.Cu", "B.Cu")
        flags = [a.raw for a in node.atoms()]
        kind = node.value("type")
        via.kind = kind or ("blind" if "blind" in flags else "micro" if "micro" in flags else "through")
        via.net = self._net_of(node)
        via.uuid = node.value("uuid") or node.value("tstamp") or ""
        via.locked = node.has_flag("locked")
        via.free = node.has_flag("free")
        via.remove_unused = node.has_flag("remove_unused_layers")
        via._shape = via._hole = None
        return via

    def _read_zone(self, node: Node, fp: Optional[Footprint]) -> Zone:
        zone = Zone()
        zone.node, zone.board, zone.footprint = node, self, (fp.ref if fp is not None else None)
        zone.net = node.value("net_name") or self._net_of(node)
        zone.name = node.value("name", "") or ""
        layers = node.child("layers")
        names = layers.values() if layers is not None else [node.value("layer", "") or ""]
        zone.layers = self._expand_layers(names)            # copper layers only
        zone.all_layers = zone.layers + [n for n in names if n and not n.endswith(".Cu")]     # e.g. F.Mask
        zone.priority = int(node.fvalue("priority", 0))
        zone.uuid = node.value("uuid") or node.value("tstamp") or ""
        zone.locked = node.has_flag("locked")
        keepout = node.child("keepout")
        zone.keepout = None
        if keepout is not None:
            zone.keepout = {child.head: (child.value() or "") for child in keepout.children()}
        connect = node.child("connect_pads")
        zone.clearance = connect.fvalue("clearance", 0.0) if connect is not None else 0.0
        modes = connect.values() if connect is not None else []
        zone.connect_pads = modes[0] if modes else "thermal"
        zone.min_thickness = node.fvalue("min_thickness", 0.0)
        fill = node.child("fill")
        zone.island_mode = int(fill.fvalue("island_removal_mode", 0)) if fill is not None else 0
        zone.island_area_min = fill.fvalue("island_area_min", 0.0) if fill is not None else 0.0
        zone.thermal_gap = fill.fvalue("thermal_gap", 0.0) if fill is not None else 0.0
        zone.thermal_bridge = fill.fvalue("thermal_bridge_width", 0.0) if fill is not None else 0.0
        attr = node.child("attr")
        zone.teardrop = attr is not None and attr.child("teardrop") is not None
        zone.outline_pts = []
        for polygon in node.children("polygon"):
            pts_node = polygon.child("pts")
            if pts_node is not None:
                zone.outline_pts.append(_read_pts(pts_node))
        zone._outline = None
        zone._fills = None
        zone._fp = fp
        zone._local_pts = None
        if fp is not None:
            # the file stores a footprint's zone in board coordinates: keep it in the footprint's own frame too
            zone._local_pts = [[geom.rot(x - fp.x, y - fp.y, -fp.rot) for x, y in ring] for ring in zone.outline_pts]
        return zone

    def _read_board_graphic(self, node: Node, kind: str) -> None:
        if kind in ("text", "text_box"):
            layer = node.value("layer", "") or ""
            if layer.endswith(".Cu"):
                shape = _text_shape(node, kind)
                if shape is not None and not shape.is_empty:
                    self.copper_graphics.append({"layer": layer, "shape": shape, "net": "", "owner": None, "node": node,
                                                 "kind": "text", "text": _text_words(node).replace("\n", " ")[:40]})
            return
        if kind not in _GRAPHIC_KINDS:
            return
        layer = node.value("layer", "") or ""
        if layer not in ("Edge.Cuts", "Margin") and not layer.endswith(".Cu"):
            return
        drawn = _graphic(node, kind)
        if drawn is None:
            return
        shape, width, filled = drawn
        if layer == "Edge.Cuts":
            self.edge_lines.append(_coords(shape))
        elif layer == "Margin":
            self.margin_lines.append(_coords(shape))       # KiCad's copper_edge_clearance counts these like the edge
            self.margin_strokes.append((self.margin_lines[-1], float(width or 0.0), bool(filled)))
        else:
            self.copper_graphics.append({"layer": layer, "shape": _copper_of(shape, width, filled),
                                         "net": self._net_of(node), "owner": None, "node": node})

    # ------------------------------------------------------------------ queries
    def fp(self, ref: str) -> Footprint:
        try:
            return self._by_ref[ref]
        except KeyError:
            raise BoardError(f"no footprint {ref!r} on the board") from None

    def fps(self, ref: str) -> List[Footprint]:
        """Every footprint with this reference. A reference can occur more than once ('REF**' mounting holes of
        pw_foc_drive: four of them); `fp(ref)` and KiCad's own FindFootprintByReference reach only the first."""
        return [fp for fp in self.footprints if fp.ref == ref]

    def pad(self, name: str) -> Pad:
        """'U101.12' -> the pad (the first one when a footprint has several pads with that number)."""
        ref, _, number = name.rpartition(".")
        pad = self.fp(ref).pad(number)
        if pad is None:
            raise BoardError(f"footprint {ref} has no pad {number!r}")
        return pad

    def pads(self, net: Optional[str] = None) -> List[Pad]:
        out = []
        for fp in self.footprints:
            for pad in fp.pads:
                if net is None or pad.net == net:
                    out.append(pad)
        return out

    def nets(self) -> List[str]:
        """Names of the nets that have at least one pad (the unnamed net is left out)."""
        return sorted({pad.net for fp in self.footprints for pad in fp.pads if pad.net})

    def net_pads(self) -> Dict[str, List[Pad]]:
        out: Dict[str, List[Pad]] = {}
        for fp in self.footprints:
            for pad in fp.pads:
                if pad.net:
                    out.setdefault(pad.net, []).append(pad)
        return out

    def connections_total(self) -> int:
        """Connections the netlist needs: for each net its pad count minus one (pads of one footprint that
        share a number and a net count once - KiCad joins them inside the footprint)."""
        total = 0
        for net, pads in self.net_pads().items():
            distinct = {(pad.fp.ref, pad.number, id(pad.fp)) for pad in pads if pad.copper_layers or pad.drill}
            total += max(0, len(distinct) - 1)
        return total

    def pad_gap(self, name_a: str, name_b: str) -> float:
        """Smallest copper-to-copper distance between two pads (0 when they overlap), layers ignored."""
        return self.pad(name_a).polygon().distance(self.pad(name_b).polygon())

    @property
    def keepouts(self) -> List[Zone]:
        return [zone for zone in self.zones if zone.is_rule_area]

    @property
    def copper_zones(self) -> List[Zone]:
        """Zones that make copper: on at least one copper layer, no rule area, no teardrop."""
        return [zone for zone in self.zones if zone.layers and not zone.is_rule_area and not zone.teardrop]

    @property
    def mask_zones(self) -> List[Zone]:
        """Zones drawn on a solder-mask layer: openings in the mask (solder on high-current copper, HR-PWR-05)."""
        return [zone for zone in self.zones if not zone.layers and not zone.is_rule_area
                and any(name.endswith(".Mask") for name in zone.all_layers)]

    @property
    def outline(self):
        """Board shape (Edge.Cuts) as a polygon with its cut-outs; None when the outline is not closed."""
        if self._outline is None:
            self._outline = geom.outline_from(geom.chain_loops(self.edge_lines))
        return self._outline

    def outline_found(self) -> dict:
        """Is there ONE closed outline on Edge.Cuts (task B-372)? `geom.read_outline` of the Edge.Cuts lines as the
        file has them: {"found": "one" | "no_item" | "not_closed" | "several_loops" | "no_area", "detail", "items",
        "loops"} and "gap_mm" for "not_closed". The board has one closed outline exactly when "found" is "one".
        THE BOARD'S OWN DRAWINGS ARE ASKED FIRST: where the board itself draws on Edge.Cuts, what footprints draw
        there is not asked - a part's cut-out moves with its part and is no second outline, wherever the part lies
        now. Where the board itself draws nothing, the footprints' drawings are read as `outline` reads them (a
        footprint that carries the outline: one loop, or several); where they close no loop the board has "no_item".
        `outline` is neither asked nor changed by this.

        Switch V2-OUTLINE-FP (task C-001; v1 refused a board whose connector draws its cut-out into the board's edge,
        and KiCad reads that outline as closed: it counts what footprints draw on Edge.Cuts). Where the board's own
        drawings close NO loop and footprints draw there too, ALL drawings are read together, as `outline` reads
        them. Where the outer loop of that reading runs along a drawing of the board itself, the board has its
        outline: "found" is what all drawings read as ("one" or "several_loops"), and "carried_by" names the
        footprints whose drawings are pieces of that loop - parts that keep their place (`outline_carriers`). Where
        the footprints' drawings close nothing of the board's own, the outline stays open as above; the gap named is
        the one that all drawings leave. A board on which nothing is drawn stops as before."""
        of_parts = {id(line) for line in self.part_edge_lines}
        own = [line for line in self.edge_lines if id(line) not in of_parts]
        parts = [line for line in self.edge_lines if id(line) in of_parts]
        one = len(parts) == 1
        drawings = f"{len(parts)} drawing{'' if one else 's'} of footprints on Edge.Cuts"
        if own or not parts:
            found = geom.read_outline(own)
            if parts:
                if found["found"] in ("not_closed", "no_area"):
                    from . import improve
                    if improve.on("V2-OUTLINE-FP"):
                        return self._outline_with_parts(found, own, drawings, one)
                moves = "moves with its part and is" if one else "move with their parts and are"
                found["detail"] += f"; {drawings} {moves} not asked"
            return found
        found = geom.read_outline(parts)
        if found["found"] in ("one", "several_loops"):
            found["detail"] += "; drawn in footprints - the board itself has no item on Edge.Cuts"
            from . import improve
            if improve.on("V2-OUTLINE-FP"):
                refs = [fp.ref for fp in self.outline_carriers()]
                if refs:
                    found["detail"] += f"; {_carriers_said(refs)}"
                found["carried_by"] = refs
            return found
        detail = f"there is no item of the board itself on Edge.Cuts; {drawings} close{'s' if one else ''} no loop"
        return {"found": "no_item", "detail": detail, "items": 0, "loops": 0}

    def _outline_with_parts(self, found: dict, own: List[List[Pt]], drawings: str, one: bool) -> dict:
        """`outline_found` under switch V2-OUTLINE-FP where the board's own drawings (`own`, read as `found`) close
        no loop and footprints draw on Edge.Cuts too: all drawings read together (task C-001). The words are put
        behind the sentence of `geom.read_outline` without a colon: the run's line for several loops (task B-376)
        takes what stands behind that sentence's own colon."""
        together = geom.read_outline(self.edge_lines)
        shape = self.outline
        if together["found"] in ("one", "several_loops") and shape is not None \
                and any(geom.on_ring(line, shape.exterior) for line in own):
            refs = [fp.ref for fp in self.outline_carriers()]
            closed = "closed" if together["found"] == "one" else "the largest closed"
            together["detail"] += f", {closed} with {drawings}" + (f" - {_carriers_said(refs)}" if refs else "")
            together["carried_by"] = refs
            return together
        said = together if together["found"] == "not_closed" else found
        said["detail"] += f"; {drawings} {'was' if one else 'were'} counted and {'does' if one else 'do'} not close it"
        return said

    def outline_carriers(self) -> List[Footprint]:
        """The footprints that carry a piece of the board's edge (task C-001), in the order of the file: those with
        a drawing on Edge.Cuts that is a piece of the outer loop of `outline`. Such a part must keep its place - its
        drawings move with it, and the outline would open or change behind it. [] where the board's own drawings
        close that very loop (what a part draws inside it is its own cut-out and moves with it, as before), where no
        footprint draws on Edge.Cuts and where the board has no outline. Nothing here asks a switch: the placement
        model asks it (pcbx.place.model, V2-OUTLINE-FP)."""
        shape = self.outline
        if shape is None or not self.part_edge_lines:
            return []
        outer = Polygon(shape.exterior)
        of_parts = {id(line) for line in self.part_edge_lines}
        own = [line for line in self.edge_lines if id(line) not in of_parts]

        def same_loop(lines: List[List[Pt]]) -> bool:
            alone = geom.outline_from(geom.chain_loops(lines)) if lines else None
            return alone is not None and Polygon(alone.exterior).symmetric_difference(outer).area <= SAME_LOOP_MM2

        if same_loop(own):
            return []
        ring = shape.exterior

        def owners(is_piece) -> List[Footprint]:
            found: List[Footprint] = []
            seen = set()
            for line, fp in zip(self.part_edge_lines, self.part_edge_owners):
                if id(fp) not in seen and is_piece(line):
                    seen.add(id(fp))
                    found.append(fp)
            return found

        chosen = owners(lambda line: geom.on_ring(line, ring))
        kept = {id(fp) for fp in chosen}
        theirs = [line for line, fp in zip(self.part_edge_lines, self.part_edge_owners) if id(fp) in kept]
        if not same_loop(own + theirs):
            # the loop does not stand on these alone (a drawing of which only a short piece lies on it): every
            # footprint that draws along the loop at all keeps its place
            chosen = owners(lambda line: geom.along_ring(line, ring) > 0.0)
        return chosen

    def use_text_outlines(self, outlines: Optional[dict] = None, margin: float = 0.01) -> int:
        """The texts of the BOARD on copper layers as KiCad draws them (task C-702). The `shape` of every
        copper_graphics entry of kind "text" with owner None becomes the outline of its letters - from `outlines`
        ({uuid: {"layer", "rings"}}), or asked of KiCad here when it is None and the board came from a file
        (`pcbx.kicad.text_outlines`: one job per board file, then read from ES/tmp) - grown by `margin` mm for the
        arcs KiCad cuts into chords. The box that holds the text for certain stays in the entry as "box", and "exact"
        becomes True.

        The bound is never given up for nothing: a footprint's own text keeps its disc (the footprint may be moved),
        a text KiCad returned no outline for keeps its box, and so does one whose outline does not lie inside its box
        (a warning says so). -> the number of texts that got their outline. Call it before anything is built from
        copper_graphics (fields, exact check, placement model). Without the call nothing changes and no KiCad is
        needed: the box refuses some copper KiCad would accept, never the other way round (CASE-061)."""
        from shapely.geometry import Polygon
        entries = [drawing for drawing in self.copper_graphics
                   if drawing.get("kind") == "text" and drawing.get("owner") is None and not drawing.get("exact")
                   and drawing.get("node") is not None]
        if not entries:
            return 0
        if outlines is None:
            path = getattr(self, "path", None)
            if path is None:
                return 0
            from . import kicad
            outlines = kicad.text_outlines(path)
        done = 0
        for entry in entries:
            node = entry["node"]
            key = node.value("uuid") or node.value("tstamp") or ""
            row = outlines.get(str(key)) if key else None
            if not row or row.get("layer") != entry.get("layer"):
                continue
            parts = [Polygon(ring).buffer(0) for ring in row.get("rings", []) if len(ring) >= 3]
            parts = [part for part in parts if not part.is_empty]
            if not parts:
                continue
            drawn = unary_union(parts)
            if drawn.difference(entry["shape"].buffer(1e-6)).area > 1e-9:
                self.warnings.append(f"text {entry.get('text', '')!r} on {entry['layer']}: KiCad's outline leaves the box "
                                     f"of the board model - the box is kept")
                continue
            entry["box"] = entry["shape"]
            entry["shape"] = drawn.buffer(float(margin))
            entry["exact"] = True
            done += 1
        return done

    def outline_cover(self, zones) -> float:
        """Share of the board outline that the drawn OUTLINES of the given zone(s) cover (a zone or a list of
        zones; their union counts once). What the designer drew - the same on a routed and on a stripped board,
        unlike the fill. 0.0 when the board outline is not closed."""
        outline = self.outline
        if outline is None or outline.is_empty or outline.area <= 0:
            return 0.0
        if isinstance(zones, Zone):
            zones = [zones]
        shapes = [zone.outline for zone in zones if zone.outline is not None and not zone.outline.is_empty]
        if not shapes:
            return 0.0
        return unary_union(shapes).intersection(outline).area / outline.area

    def supply_planes(self, layer: str, supply_nets: Iterable[str]) -> List[str]:
        """The nets among `supply_nets` whose copper zones on `layer` are a PLANE: together their outlines cover at
        least BOARD_WIDE of the board outline. Every other supply zone on an inner layer is a REGION
        (ACCEPTANCE_NOTES.md N-021: a through via of another net may pass through a plane, never through the fill
        of a region - HR-SI-08). Sorted by name."""
        wanted = set(supply_nets)
        by_net: Dict[str, List[Zone]] = {}
        for zone in self.copper_zones:
            if zone.net in wanted and layer in zone.layers:
                by_net.setdefault(zone.net, []).append(zone)
        return sorted(net for net, zones in by_net.items() if self.outline_cover(zones) >= BOARD_WIDE)

    def bounds(self) -> Tuple[float, float, float, float]:
        outline = self.outline
        if outline is not None:
            return outline.bounds
        pts = [p for line in self.edge_lines for p in line] or [pad.pos for pad in self.pads()]
        if not pts:
            return 0.0, 0.0, 0.0, 0.0
        return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)

    def holes(self) -> List[Hole]:
        """Every drilled hole: vias, plated and non-plated pad holes (obstacles on all layers, HR-MFG-05)."""
        out: List[Hole] = []
        for fp in self.footprints:
            for pad in fp.pads:
                if pad.drill:
                    x, y = pad.pos
                    kind = "npth" if pad.kind == "np_thru_hole" else "pth"
                    out.append(Hole(x, y, pad.hole(), min(pad.drill), kind == "pth", pad.name, pad.net, kind))
        for via in self.vias:
            out.append(Hole(via.x, via.y, via.hole(), via.drill, True, "via", via.net, "via"))
        return out

    def copper_items(self, net: Optional[str] = None) -> List[object]:
        """Tracks, vias and pads (not zones), optionally of one net."""
        items: List[object] = [t for t in self.tracks if net is None or t.net == net]
        items += [v for v in self.vias if net is None or v.net == net]
        items += self.pads(net)
        return items

    def track_length(self, net: Optional[str] = None) -> float:
        return sum(t.length for t in self.tracks if net is None or t.net == net)

    def summary(self) -> dict:
        return {"file": str(self.path) if self.path else "", "version": self.version,
                "copper_layers": len(self.copper_layers), "footprints": len(self.footprints),
                "pads": sum(len(fp.pads) for fp in self.footprints), "nets": len(self.nets()),
                "tracks": len(self.tracks), "vias": len(self.vias),
                "zones": len(self.copper_zones), "mask_zones": len(self.mask_zones), "rule_areas": len(self.keepouts),
                "teardrops": sum(1 for z in self.zones if z.teardrop),
                "connections": self.connections_total(), "track_mm": round(self.track_length(), 3),
                "stackup_in_file": bool(self.stackup and self.stackup.defined_in_file),
                "warnings": len(self.warnings)}

    # ------------------------------------------------------------------ connectivity (same net, touching copper)
    def connected_items(self, start, with_zones: bool = True) -> List[object]:
        """Everything of the start item's net that is joined to it by touching copper on a common layer:
        tracks, vias, pads and - with `with_zones` - the filled zone pieces as (zone, layer, index) tuples.
        This is pcbx's own tracing for rip-up and reports (HR-TOOL-04); KiCad's DRC decides what is connected."""
        net = start.net
        items: List[object] = self.copper_items(net)
        geoms: List[Tuple[object, List[str], object]] = []
        for item in items:
            if isinstance(item, Pad):
                geoms.append((item, item.copper_layers, item.polygon()))
            elif isinstance(item, Via):
                geoms.append((item, item.layers, item.shape))
            else:
                geoms.append((item, [item.layer], item.shape))
        if with_zones:
            for zone in self.zones:
                if zone.net != net or zone.is_rule_area:
                    continue
                for layer in zone.layers:
                    for index, ring in enumerate(zone.fill_rings(layer)):
                        geoms.append(((zone, layer, index), [layer], geom.polygon_from_ring(ring)))
        from shapely.strtree import STRtree
        tree = STRtree([g[2] for g in geoms])
        start_index = next((i for i, g in enumerate(geoms) if g[0] is start), None)
        if start_index is None:
            return []
        seen, queue = {start_index}, [start_index]
        while queue:
            current = queue.pop()
            _item, layers, shape = geoms[current]
            for other in tree.query(shape.buffer(1e-6)):
                other = int(other)
                if other in seen:
                    continue
                _o, other_layers, other_shape = geoms[other]
                if set(layers) & set(other_layers) and shape.distance(other_shape) <= 1e-6:
                    seen.add(other)
                    queue.append(other)
        return [geoms[i][0] for i in sorted(seen)]

    # ------------------------------------------------------------------ editing: copper
    def _net_node(self, net: str) -> list:
        if not net:
            return ["net", 0] if self._uses_net_codes else ["net", Q("")]
        if self._uses_net_codes:
            if net not in self.net_ids:
                raise BoardError(f"the board has no net {net!r}")
            return ["net", self.net_ids[net]]
        return ["net", Q(net)]

    def _insert_index(self, heads: Sequence[str], before: Sequence[str]) -> int:
        items = self.root.items
        last = -1
        for i, item in enumerate(items):
            if item.__class__ is Node and item.items[0].raw in heads:
                last = i
        if last >= 0:
            return last + 1
        for i, item in enumerate(items):
            if item.__class__ is Node and item.items[0].raw in before:
                return i
        return len(items)

    def seed_uuids(self, seed) -> None:
        """Make the uuids of new tracks, vias and zones repeatable: after this call the n-th new item gets a
        uuid that depends only on the loaded file, the seed and n. Without it every new item gets a random one.
        (Same input + same seed + same sequence of edits = the same bytes.)"""
        self._uuid_seed = f"{self.source_sha256}:{seed}"
        self._uuid_count = 0

    def _new_uuid(self) -> str:
        if self._uuid_seed is None:
            return str(uuid_module.uuid4())
        self._uuid_count += 1
        digest = hashlib.sha256(f"{self._uuid_seed}:{self._uuid_count}".encode("utf-8")).digest()
        return str(uuid_module.UUID(bytes=digest[:16], version=4))

    def _new_node(self, expr: list) -> Node:
        return sexpr.build(expr, indent=1, style=self.doc.style, newline=self.doc.newline)

    def _lead(self) -> str:
        return self.doc.newline + self.doc.style

    def _insert(self, node: Node, heads: Sequence[str], before: Sequence[str]) -> None:
        index = self._insert_index(heads, before)
        self.root.insert(index, node, self._lead())

    def add_track(self, net: str, layer: str, start: Pt, end: Pt, width: float, locked: bool = False) -> Track:
        """One straight track segment. Coordinates in mm; nothing is checked here (the caller checks)."""
        if layer not in self.copper_layers:
            raise BoardError(f"{layer!r} is not a copper layer of this board")
        expr = ["segment", ["start", start[0], start[1]], ["end", end[0], end[1]], ["width", width],
                ["layer", Q(layer)], self._net_node(net), [self._uuid_key, Q(self._new_uuid())]]
        if locked:
            expr.insert(1, ["locked", "yes"])
        node = self._new_node(expr)
        self._insert(node, ("segment", "arc", "via"), ("zone", "embedded_fonts", "group"))
        track = self._read_track(node, "segment")
        self.tracks.append(track)
        self._undo.append(("add", "tracks", track))
        return track

    def add_via(self, net: str, at: Pt, size: float, drill: float, layers: Optional[Tuple[str, str]] = None,
                locked: bool = False, free: bool = False) -> Via:
        pair = layers or (self.copper_layers[0], self.copper_layers[-1])
        through = pair[0] == self.copper_layers[0] and pair[1] == self.copper_layers[-1]
        expr: list = ["via"]
        if not through:
            expr.append("blind")
        expr += [["at", at[0], at[1]], ["size", size], ["drill", drill], ["layers", Q(pair[0]), Q(pair[1])]]
        if locked:
            expr.append(["locked", "yes"])
        if free:
            expr.append(["free", "yes"])
        expr += [self._net_node(net), [self._uuid_key, Q(self._new_uuid())]]
        node = self._new_node(expr)
        self._insert(node, ("segment", "arc", "via"), ("zone", "embedded_fonts", "group"))
        via = self._read_via(node)
        self.vias.append(via)
        self._undo.append(("add", "vias", via))
        return via

    def add_zone(self, net: str, layers: Sequence[str], points: Sequence[Pt], name: str = "", priority: int = 0,
                 clearance: float = 0.2, min_thickness: float = 0.25, island_area_min: Optional[float] = None,
                 connect_pads: str = "", thermal_gap: float = 0.5, thermal_bridge_width: float = 0.5) -> Zone:
        """A copper zone (unfilled: KiCad fills it - pcbx.kicad.refill_zones). `connect_pads` is '' for thermal
        reliefs, 'yes' for solid, 'no' for none. `island_area_min` (mm2) removes islands below that area."""
        for layer in layers:
            if layer not in self.copper_layers:
                raise BoardError(f"{layer!r} is not a copper layer of this board")
        net_code = self.net_ids.get(net, 0)
        expr: list = ["zone"]
        expr.append(["net", net_code] if self._uses_net_codes else ["net", Q(net)])
        expr.append(["net_name", Q(net)])
        expr.append(["layers"] + [Q(l) for l in layers] if len(layers) > 1 else ["layer", Q(layers[0])])
        expr.append([self._uuid_key, Q(self._new_uuid())])
        if name:
            expr.append(["name", Q(name)])
        expr.append(["hatch", "edge", 0.5])
        if priority:
            expr.append(["priority", priority])
        connect = ["connect_pads"] + ([connect_pads] if connect_pads else []) + [["clearance", clearance]]
        expr.append(connect)
        expr.append(["min_thickness", min_thickness])
        expr.append(["filled_areas_thickness", "no"])
        fill = ["fill", "yes", ["thermal_gap", thermal_gap], ["thermal_bridge_width", thermal_bridge_width]]
        if island_area_min is not None:
            fill += [["island_removal_mode", 2], ["island_area_min", island_area_min]]
        expr.append(fill)
        expr.append(["polygon", ["pts"] + [["xy", x, y] for x, y in points]])
        node = self._new_node(expr)
        self._insert(node, ("zone",), ("embedded_fonts", "group"))
        zone = self._read_zone(node, None)
        self.zones.append(zone)
        self._undo.append(("add", "zones", zone))
        return zone

    def remove(self, item) -> None:
        """Take a track, via or zone off the board (tree and model)."""
        for name in ("tracks", "vias", "zones"):
            collection = getattr(self, name)
            for index, existing in enumerate(collection):
                if existing is item:
                    node_index = self.root.index_of(item.node)
                    if node_index < 0:
                        raise BoardError("the item is not a top-level item of the board (a footprint's zone cannot be removed)")
                    ws = self.root.ws[node_index]
                    del self.root.items[node_index]
                    del self.root.ws[node_index]
                    del collection[index]
                    self._undo.append(("remove", name, item, index, node_index, ws))
                    return
        raise BoardError("the item is not on the board")

    def set_locked(self, item, locked: bool) -> None:
        """Lock or unlock a track or via in the file (locked copper is never ripped: HR-METHOD-08)."""
        node: Node = item.node
        existing = node.child("locked")
        before = item.locked
        bare = [i for i, a in enumerate(node.items) if a.__class__ is sexpr.Atom and a.raw == "locked" and i > 0]
        snapshot = (list(node.items), list(node.ws))
        if locked:
            if existing is None and not bare:
                child = sexpr.build(["locked", "yes"], indent=2, style=self.doc.style, newline=self.doc.newline)
                node.insert(1, child, self.doc.newline + self.doc.style * 2)
            elif existing is not None:
                existing.set_atoms("yes")
        else:
            if existing is not None:
                node.remove(existing)
            for i in reversed(bare):
                del node.items[i]
                del node.ws[i]
        item.locked = locked
        self._undo.append(("locked", item, before, snapshot))

    def clear_fills(self) -> int:
        """Drop the saved fill of every zone (KiCad fills again). Returns the number of pieces dropped."""
        dropped = 0
        for zone in self.zones:
            snapshot = (list(zone.node.items), list(zone.node.ws))
            n = zone.node.remove_children("filled_polygon")
            if n:
                dropped += n
                zone._fills = None
                self._undo.append(("nodestate", zone, snapshot))
        return dropped

    def strip_routing(self, keep_locked: bool = False, drop_teardrops: bool = True, drop_fills: bool = True) -> dict:
        """Remove tracks and vias (all, or all but the locked ones), teardrop zones and saved zone fills.
        Zones and rule areas themselves stay. Used to make the benchmark inputs."""
        counts = {"tracks": 0, "vias": 0, "teardrops": 0, "fills": 0}
        for track in list(self.tracks):
            if not (keep_locked and track.locked):
                self.remove(track)
                counts["tracks"] += 1
        for via in list(self.vias):
            if not (keep_locked and via.locked):
                self.remove(via)
                counts["vias"] += 1
        if drop_teardrops:
            for zone in list(self.zones):
                if zone.teardrop and zone.footprint is None:
                    self.remove(zone)
                    counts["teardrops"] += 1
        if drop_fills:
            counts["fills"] = self.clear_fills()
        return counts

    # ------------------------------------------------------------------ editing: placement (model now, file on save)
    def move_footprint(self, ref: str, x: Optional[float] = None, y: Optional[float] = None,
                       rot: Optional[float] = None, side: Optional[str] = None) -> Footprint:
        """Move a part in the model: position (mm), rotation (degrees as KiCad shows them), side 'F' or 'B'.
        Pads, courtyard and holes follow at once. The file follows when the board is saved: KiCad's own code
        applies the same moves (side first, then rotation, then position). A locked part can be moved - the
        caller decides what is fixed."""
        fp = self.fp(ref)
        before = (fp.x, fp.y, fp.rot, fp.side, fp.mirror)
        if side is not None and side != fp.side:
            if side not in ("F", "B"):
                raise BoardError("side must be 'F' or 'B'")
            fp.side = side
            fp.mirror = not fp.mirror
            # KiCad's left-right flip about the part's own position: mirror, orientation -> 180 - orientation
            fp.rot = _norm_angle(180.0 - fp.rot)
        if rot is not None:
            fp.rot = _norm_angle(rot)
        if x is not None:
            fp.x = float(x)
        if y is not None:
            fp.y = float(y)
        fp.invalidate()
        self._undo.append(("pose", fp, before))
        return fp

    def pending_moves(self) -> List[dict]:
        """Footprint moves the model holds that the file does not: the job for pcbx.kicad.apply_placement."""
        moves = []
        for fp in self.footprints:
            if fp.moved:
                moves.append({"ref": fp.ref, "x": fp.x, "y": fp.y, "rot": fp.rot, "side": fp.side})
        return moves

    # ------------------------------------------------------------------ undo
    def mark(self) -> int:
        """A point to come back to with undo()."""
        return len(self._undo)

    def undo(self, mark: int = 0) -> int:
        """Take back every edit made since `mark`, newest first. Returns how many were undone."""
        count = 0
        while len(self._undo) > mark:
            entry = self._undo.pop()
            kind = entry[0]
            if kind == "add":
                _, name, item = entry
                collection = getattr(self, name)
                for index in range(len(collection) - 1, -1, -1):
                    if collection[index] is item:
                        del collection[index]
                        break
                self.root.remove(item.node)
            elif kind == "remove":
                _, name, item, index, node_index, ws = entry
                getattr(self, name).insert(index, item)
                self.root.items.insert(node_index, item.node)
                self.root.ws.insert(node_index, ws)
            elif kind == "pose":
                _, fp, before = entry
                fp.x, fp.y, fp.rot, fp.side, fp.mirror = before
                fp.invalidate()
            elif kind == "locked":
                _, item, before, snapshot = entry
                item.node.items, item.node.ws = snapshot
                item.locked = before
            elif kind == "nodestate":
                _, zone, snapshot = entry
                zone.node.items, zone.node.ws = snapshot
                zone._fills = None
            count += 1
        return count

    # ------------------------------------------------------------------ saving
    def dumps(self) -> str:
        """The board file as text: the tree with every copper edit; footprint moves are NOT in it (see save)."""
        return self.doc.dumps()

    def save(self, path, apply_moves: bool = True, fill: bool = False) -> Path:
        """Write the board as a new file. The file the board was loaded from is never written (HR-OUT-01).

        Copper edits are written by pcbx itself (untouched text byte-identical). When the model holds footprint
        moves they are applied by KiCad's own code on the way (the file is then in KiCad's formatting) and the
        result is read back and compared with the model: a pad more than 1 um from where the model has it
        raises BoardError. `fill=True` also has KiCad fill the zones (needs KiCad's Python) - under the settings
        and rules of the project the board was loaded from (<stem>.kicad_pro / .kicad_dru beside it).
        """
        from . import kicad
        path = Path(path)
        if self.path is not None and path.resolve() == self.path.resolve():
            raise BoardError("pcbx never writes over the board it loaded; give another path (HR-OUT-01)")
        path.parent.mkdir(parents=True, exist_ok=True)
        moves = self.pending_moves() if apply_moves else []
        if not moves and not fill:
            path.write_bytes(self.dumps().encode("utf-8"))
            return path
        # KiCad pairs a board with its project by NAME. A stage file beside the target under another name had no
        # project, and KiCad filled it under its default rules instead of the project's (esc_rev1: F.Cu 1383.81 mm2
        # where the project's rules give 1440.25 - BUILDER-C, 2026-12-02, CASE-081). The stage is a folder of its own
        # that holds the board under the name it was loaded with, the project's settings and rules beside it.
        source = self.path if self.path is not None else path
        stage_dir = kicad.TMP / f"stage_{uuid_module.uuid4().hex[:10]}"
        stage_dir.mkdir(parents=True)
        stage = stage_dir / source.name
        stage.write_bytes(self.dumps().encode("utf-8"))
        for suffix in (".kicad_pro", ".kicad_dru"):
            beside = source.with_suffix(suffix)
            if beside.is_file():
                shutil.copyfile(beside, stage.with_suffix(suffix))
        try:
            if moves:
                kicad.apply_placement(stage, path, moves, fill=fill)
                check = Board.load(path)
                worst, where = 0.0, ""
                for fp in self.footprints:
                    if not fp.moved:
                        continue
                    other = check._by_ref.get(fp.ref)
                    if other is None:
                        continue
                    # KiCad writes pads sorted; pads that share a number are matched by position
                    remaining = list(other.pads)
                    for mine in fp.pads:
                        ax, ay = mine.pos
                        same = [p for p in remaining if p.number == mine.number]
                        if not same:
                            worst, where = float("inf"), mine.name
                            continue
                        theirs = min(same, key=lambda p: math.hypot(p.pos[0] - ax, p.pos[1] - ay))
                        remaining.remove(theirs)
                        distance = math.hypot(theirs.pos[0] - ax, theirs.pos[1] - ay)
                        if distance > worst:
                            worst, where = distance, mine.name
                if worst > 0.001:
                    raise BoardError(f"after KiCad applied the moves, pad {where} is {worst:.4f} mm from where the "
                                     f"model has it: the board was written to {path} but the model is not trustworthy")
            else:
                kicad.refill_zones(stage, path)
        finally:
            shutil.rmtree(stage_dir, ignore_errors=True)
        return path


def _norm_angle(angle: float) -> float:
    """Degrees in (-180, 180], as KiCad stores a footprint orientation."""
    angle = math.fmod(angle, 360.0)
    if angle > 180.0:
        angle -= 360.0
    elif angle <= -180.0:
        angle += 360.0
    return 0.0 if angle == 0 else angle
