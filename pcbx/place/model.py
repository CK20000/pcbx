"""
pcbx.place.model - the placement model: what the placer knows about a board before it moves a part.

    model = Model.open(project)                 # or Model(board, rules=..., severities=..., fixed=[...])
    model.parts["C12"]                          # Part: fixed or movable (and why), on the board or not, courtyard sides
    model.fixed / model.movable / model.unplaced            lists of references, file order
    model.outline                               board shape with cut-outs; model.allowed = where copper may be
    model.shape("C12", rot=90, side="B")        Shape: courtyard per side, pads, holes with the part at (0, 0)
    model.scene()                               Scene: every obstacle of the board as it is now (spatial indexes)
    model.legal("C12", 101.5, 80.25, rot=90)    -> Verdict (pcbx.place.legal.check)
    model.legal_many("C12", xs, ys)             -> Verdicts for thousands of candidate places (CASE-014)
    model.move("C12", 101.5, 80.25, rot=90)     in the model at once; refused when the place is not legal
    mark = model.mark(); model.take_back(mark)  every move since the mark undone (a block that is not accepted)
    model.save("copy.kicad_pcb")                KiCad applies the moves; the input is never written (HR-OUT-01)

What "fixed" means (docs/TASK_BRIEF.md "The tool" item 4; knowledge/preferences.yaml placement.fixed_parts;
ACCEPTANCE.md section 2 for the benchmark): a part is never moved by the placer when it is

    locked      locked in the board file
    profile     named under `fixed` in <project>/<stem>.pcbx.yaml or knowledge/boards/<stem>.yaml
    outline     (switch V2-OUTLINE-FP, task C-001) its drawings on Edge.Cuts are pieces of the board's edge: the
                outline would open behind it, wherever it lies (pcbx.board.Board.outline_carriers)
    and, for a part that already has a place ON the board:
    connector   reference J, P, CN, CON, USB (or a footprint of a Connector / TerminalBlock library)
    switch      reference SW, BT, RV: what a hand or a panel has to reach
    hole        reference H, MH, or a footprint without a net that has a drilled hole
    test_point  reference TP;  fiducial  reference FID;  antenna  reference ANT
    mechanical  no pad with a net (logos, shields, drawings)
    edge        its courtyard crosses the board edge, or a pad lies on the edge (edge pads, castellations)

A connector that lies OFF the board (not yet placed, not locked) is movable: somebody has to place it.

Geometry: millimetres, KiCad board coordinates, Y down, shapely shapes - everything comes from pcbx.board; only
the courtyards are read per side here, because KiCad compares front courtyards with front courtyards and back
with back (DRC_TEST_PROVIDER_COURTYARD_CLEARANCE) and pcbx.board gives the union of both sides.
A footprint that draws no courtyard gets the assumed one of pcbx.board (bounding box of pads and drawings grown
by 0.25 mm, ASSUMED): the model keeps other parts out of it, KiCad's DRC cannot. A footprint that draws none and
carries KiCad's attribute `allow_missing_courtyard` (net ties, bare pads) has no body at all: only its pads count.

Copper that pcbx.board does not list and KiCad's DRC still counts is added to the obstacles here: TEXT on a copper
layer (`copper_texts`: a box that holds it for certain) and solder-mask openings DRAWN by a part that keeps its
place or on the board (`mask_openings`: a pad beside a logo in the mask is KiCad's `solder_mask_bridge`); both
count like copper without a net. And where the project counts `silk_overlap` or `silk_over_copper` as an ERROR, the
board's own SILKSCREEN drawings (`silk_drawings`: the letters of a text, the stroke of a line or frame, the area of
a filled shape) are places the pad openings and the drawn silkscreen of a part keep off on that side (`Shape.silk`)
- a pad opening or an outline on a pin label of the board is a finding that names the board's text, and nothing of
the part can answer it (HR-OUT-03).

Two things of KiCad's DRC that a clearance looked up by net alone does not carry:
  * a local clearance on a pad or on its footprint replaces the net-class clearance for that pad (KiCad: "local
    override", floored by the board minimum; `Pad.clearance_override` of pcbx.board) - pic_programmer JP1
    (0.2 mm against the 0.28 mm of class POWER);
  * a copper drawing inside a footprint (net tie) belongs to the nets of the pads of that footprint it touches.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

from .. import geom, improve
from ..board import Board, BoardError, Footprint

Pt = Tuple[float, float]

# reference prefixes of parts that keep their place (ACCEPTANCE.md section 2: the frozen rule of the benchmark)
PREFIX_KIND = {"J": "connector", "P": "connector", "CN": "connector", "CON": "connector", "USB": "connector",
               "SW": "switch", "BT": "switch", "RV": "switch", "H": "hole", "MH": "hole",
               "TP": "test_point", "FID": "fiducial", "ANT": "antenna"}
CONNECTOR_LIBRARIES = ("connector", "terminalblock")        # start of the footprint library name, lower case
EDGE_TOUCH_MM = 0.01          # a courtyard that leaves the outline by more than this makes an "edge" part
# KiCad shrinks every courtyard by 0.005 mm (its arc tolerance) before it tests for overlaps: touching courtyards
# are legal and an overlap is reported from 0.010 mm on. Measured with KiCad 9.0.6 on pairs of parts overlapping
# by 0 ... 0.050 mm: no finding up to 0.009 mm, courtyards_overlap from 0.010 mm (pcbx/tests/test_place_model.py
# measures it again). The model tests the shrunk courtyards, so its verdict is KiCad's.
COURTYARD_SHRINK_MM = 0.005
KIND_IDS: Dict[str, int] = {"": 0, "Pad": 1, "Track": 2, "Via": 3, "Graphic": 4}       # obstacle kinds as numbers
ASSUMED_CLEARANCE_MM = 0.2    # copper clearance when no rules are given: KiCad's Default class (ASSUMED)
# Text on a copper layer is copper: KiCad's DRC asks the clearance of a pad to it (complex_hierarchy: nine
# `clearance` errors and eight solder-mask bridges when parts were placed on the board's name). pcbx.board does
# not read text, so its box is worked out here, on the safe side: a character is at most TEXT_ADVANCE font
# widths wide, a line TEXT_LINE font heights high (ASSUMED upper bounds of KiCad's stroke font), and the box is
# taken on both sides of the anchor when the text is justified to one side.
TEXT_ADVANCE = 1.25
TEXT_LINE = 1.62


class PlaceError(ValueError):
    """A move the model refuses (fixed part, illegal place), or a board it cannot use."""


def prefix_of(ref: str) -> str:
    match = re.match(r"[A-Za-z_]+", ref or "")
    return match.group(0).upper() if match else ""


def norm_angle(angle: float) -> float:
    """Degrees in (-180, 180], as KiCad stores a footprint orientation (the same as pcbx.board)."""
    angle = math.fmod(float(angle), 360.0)
    if angle > 180.0:
        angle -= 360.0
    elif angle <= -180.0:
        angle += 360.0
    return 0.0 if angle == 0 else angle


# ============================================================================================= courtyards per side
def _points(pts_node) -> List[Pt]:
    out: List[Pt] = []
    for item in pts_node.children():
        if item.head == "xy":
            numbers = item.floats()
            if len(numbers) >= 2:
                out.append((numbers[0], numbers[1]))
        elif item.head == "arc":
            arc = geom.arc_points(_xy(item.child("start")), _xy(item.child("mid")), _xy(item.child("end")))
            out.extend(arc if not out or out[-1] != arc[0] else arc[1:])
    return out


def _xy(node) -> Pt:
    numbers = node.floats() if node is not None else []
    return (numbers[0], numbers[1]) if len(numbers) >= 2 else (0.0, 0.0)


def _drawing(node, kind: str):
    """A footprint drawing (fp_line, fp_rect, fp_circle, fp_arc, fp_poly) in the footprint's own frame:
    a LineString for open shapes, a Polygon for closed ones, None for anything else."""
    if kind == "line":
        return LineString([_xy(node.child("start")), _xy(node.child("end"))])
    if kind == "rect":
        (x1, y1), (x2, y2) = _xy(node.child("start")), _xy(node.child("end"))
        return box(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    if kind == "circle":
        (cx, cy), (ex, ey) = _xy(node.child("center")), _xy(node.child("end"))
        return geom.circle(cx, cy, math.hypot(ex - cx, ey - cy))
    if kind == "arc":
        start, mid, end = node.child("start"), node.child("mid"), node.child("end")
        if mid is not None:
            return LineString(geom.arc_points(_xy(start), _xy(mid), _xy(end)))
        (cx, cy), (sx, sy) = _xy(start), _xy(end)             # KiCad 5 / 6: centre, arc start, angle
        sweep = math.radians(node.fvalue("angle", 0.0))
        radius = math.hypot(sx - cx, sy - cy)
        first = math.atan2(sy - cy, sx - cx)
        steps = max(2, geom.segments_for(radius, sweep))
        return LineString([(cx + radius * math.cos(first + sweep * i / steps),
                            cy + radius * math.sin(first + sweep * i / steps)) for i in range(steps + 1)])
    if kind == "poly":
        pts_node = node.child("pts")
        pts = _points(pts_node) if pts_node is not None else []
        return geom.polygon_from_ring(pts) if len(pts) >= 3 else None
    return None


def courtyards_of(node) -> Dict[str, Polygon]:
    """{'F': polygon, 'B': polygon} - the closed courtyard a footprint draws on each side, in the footprint's own
    frame as the file has it. A side without a closed courtyard is left out (KiCad: 'malformed' or 'missing')."""
    lines: Dict[str, list] = {"F": [], "B": []}
    polys: Dict[str, list] = {"F": [], "B": []}
    for child in node.children():
        head = child.head
        if not head.startswith("fp_"):
            continue
        layer = child.value("layer", "") or ""
        if not layer.endswith(".CrtYd"):
            continue
        shape = _drawing(child, head[3:])
        if shape is None or shape.is_empty:
            continue
        side = "B" if layer.startswith("B.") else "F"
        if isinstance(shape, LineString):
            lines[side].append(list(shape.coords))
        else:
            polys[side].append(shape)
    out: Dict[str, Polygon] = {}
    for side in ("F", "B"):
        found = list(polys[side])
        if lines[side]:
            found.extend(geom.chain_loops(lines[side], tolerance=0.005))
        if not found:
            continue
        merged = unary_union(found)
        if not isinstance(merged, Polygon):
            merged = merged.convex_hull                      # the same rule as pcbx.board for split courtyards
        if not merged.is_empty and merged.area > 1e-9:
            out[side] = merged
    return out


def shrunk(poly):
    """A courtyard as KiCad's DRC tests it: shrunk by COURTYARD_SHRINK_MM with square corners."""
    smaller = poly.buffer(-COURTYARD_SHRINK_MM, join_style="mitre")
    return smaller if not smaller.is_empty else poly


def _other(side: str) -> str:
    return "B" if side == "F" else "F"


def pad_label(pad) -> str:
    """'U1.3'; a pad without a number (mounting hole) is named by its part alone."""
    return pad.name if pad.number else pad.fp.ref


def _bare_hole(pad, poly, hole) -> bool:
    """A non-plated hole whose "pad" is no larger than the drill has no copper: it is a hole only."""
    return pad.kind == "np_thru_hole" and hole is not None and poly.difference(hole.buffer(0.01)).area < 1e-6


# ============================================================================================= model objects
def copper_texts(board) -> List[dict]:
    """The text the board carries on copper layers, as obstacles: [{"layer", "shape", "text"}] - a box that holds
    the text for certain (see TEXT_ADVANCE). Text that pcbx.board already lists under copper_graphics is left out."""
    root = getattr(board, "root", None)
    if root is None:
        return []
    known = {id(drawing.get("node")) for drawing in board.copper_graphics}
    out = []
    for node in root.children():
        if node.head not in ("gr_text", "gr_text_box") or id(node) in known:
            continue
        layer = node.value("layer", "") or ""
        if not layer.endswith(".Cu"):
            continue
        words = str(node.value() or "")
        shape = None
        if node.head == "gr_text_box":
            start, end = node.floats("start"), node.floats("end")
            corners = _points(node.child("pts")) if node.child("pts") is not None else []
            if len(start) >= 2 and len(end) >= 2:
                shape = box(min(start[0], end[0]), min(start[1], end[1]), max(start[0], end[0]), max(start[1], end[1]))
            elif len(corners) >= 3:
                shape = Polygon(corners)
        else:
            at = node.floats("at")
            if len(at) < 2:
                continue
            effects = node.child("effects")
            font = effects.child("font") if effects is not None else None
            size = font.floats("size") if font is not None else []
            height, width = (size[0], size[1]) if len(size) >= 2 else (1.0, 1.0)
            thickness = font.fvalue("thickness", 0.15 * height) if font is not None else 0.15 * height
            flags = set(effects.child("justify").values()) if effects is not None and effects.child("justify") is not None else set()
            lines = words.replace("\\n", "\n").split("\n")
            wide = max(len(line) for line in lines) * width * TEXT_ADVANCE + thickness
            high = (len(lines) - 1) * height * TEXT_LINE + height * TEXT_LINE + thickness
            half_x = wide if flags & {"left", "right"} else wide / 2.0
            half_y = high if flags & {"top", "bottom"} else high / 2.0
            flat = box(-half_x, -half_y, half_x, half_y)
            angle = at[2] if len(at) > 2 else 0.0
            turned = [affinity.rotate(flat, angle, origin=(0, 0)), affinity.rotate(flat, -angle, origin=(0, 0))]
            shape = affinity.translate(unary_union(turned), at[0], at[1])
        if shape is not None and not shape.is_empty:
            out.append({"layer": layer, "shape": shape, "text": words.replace("\n", " ")[:40]})
    return out


def _stroke_of(node) -> float:
    stroke = node.child("stroke")
    width = stroke.fvalue("width", 0.0) if stroke is not None else node.fvalue("width", 0.0)
    return max(float(width or 0.0), 0.0)


def mask_openings(board, fixed: Iterable[str]) -> List[dict]:
    """Solder-mask openings that are DRAWN - by a footprint that keeps its place (a logo in the mask) or on the
    board itself: [{"layer" (the copper layer under the mask), "shape", "owner"}]. KiCad's DRC reports a pad of
    another net whose own opening runs into one as `solder_mask_bridge` (stickhub: a capacitor beside LOGO3). A
    closed shape counts with its inside, an open one with its stroke."""
    front, back = board.copper_layers[0], board.copper_layers[-1]
    under = {"F.Mask": front, "B.Mask": back}
    out = []

    def take(node, kind: str, owner: str, place) -> None:
        layer = node.value("layer", "") or ""
        if layer not in under:
            return
        shape = _drawing(node, kind)
        if shape is None or shape.is_empty:
            return
        if isinstance(shape, LineString):
            shape = shape.buffer(max(_stroke_of(node), 0.1) / 2.0, 8)
        shape = place(shape)
        if not shape.is_empty:
            out.append({"layer": under[layer], "shape": shape, "owner": owner})

    keep = set(fixed)
    for fp in board.footprints:
        if fp.ref not in keep or fp.moved:
            continue
        for child in fp.node.children():
            if child.head.startswith("fp_"):
                take(child, child.head[3:], fp.ref, lambda shape, fp=fp: geom.place(shape, fp.x, fp.y, fp.rot))
    root = getattr(board, "root", None)
    for child in (root.children() if root is not None else []):
        if child.head.startswith("gr_"):
            take(child, child.head[3:], "", lambda shape: shape)
    return out


SILK_SIDE = {"F.SilkS": "F", "B.SilkS": "B", "F.Silkscreen": "F", "B.Silkscreen": "B"}
SILK_TYPES = ("silk_overlap", "silk_over_copper")       # KiCad's findings for something on the silkscreen of another item
SILK_TEXT_MARGIN_MM = 0.05    # round the letters of a board text (ASSUMED: KiCad's own silk clearance is 0 by default)
SILK_MASK_MARGIN_MM = 0.05    # a pad's opening in the solder mask is this much larger than its copper (ASSUMED: KiCad's
#                               old default expansion 0.051 mm; newer boards use 0)


def silk_of_footprint(node) -> Dict[str, object]:
    """{'F': geometry, 'B': geometry} - what a footprint DRAWS on the silkscreen of each side (lines, arcs and
    outlines with their stroke, filled shapes with their area; its texts are left out: a text can be hidden), in
    the footprint's own frame as the file has it. A side without drawings is left out."""
    from .. import board as board_module
    graphic = getattr(board_module, "_graphic", None)
    found: Dict[str, list] = {"F": [], "B": []}
    for child in node.children():
        head = child.head
        if graphic is None or not head.startswith("fp_") or head in ("fp_text", "fp_text_box"):
            continue
        side = SILK_SIDE.get(child.value("layer", "") or "")
        if side is None:
            continue
        drawn = graphic(child, head[3:])
        if drawn is None:
            continue
        shape, width, filled = drawn
        half = max(float(width or 0.0), 0.05) / 2.0
        if isinstance(shape, LineString):
            shape = shape.buffer(half, 4)
        elif filled:
            shape = shape.buffer(half, 4) if width else shape
        else:
            shape = shape.boundary.buffer(half, 4)
        if not shape.is_empty:
            found[side].append(shape)
    return {side: unary_union(shapes) for side, shapes in found.items() if shapes}


def silk_drawings(board, letters: bool = True) -> List[dict]:
    """What the BOARD itself draws on the silkscreen, as places a part keeps off: [{"side", "shape", "label",
    "exact", "drawn"}]. A text counts with its LETTERS as KiCad draws them (pcbx.place.silk.board_text_outlines: one KiCad job
    per board file, grown by SILK_TEXT_MARGIN_MM) - or, where KiCad was not asked (`letters=False`, a board that is
    no file) or gave nothing, with the box that holds it for certain (pcbx.board._text_shape; `exact` False). A
    line, an arc and a closed shape that is not filled count with their stroke - parts stand INSIDE a drawn frame -,
    a filled shape with its area. A part placed on one puts a pad opening or its own outline on it: KiCad's
    `silk_over_copper` ("silkscreen clipped by solder mask") and `silk_overlap`, and the finding names the BOARD's
    drawing - nothing of the part can be hidden to answer it (measured on public_rp2040_minimal: nine findings on
    the pin labels 'GP23', 'Outer Row GND', 'USB_BOOT' after the block placer had put capacitors on them)."""
    from .. import board as board_module
    root = getattr(board, "root", None)
    if root is None:
        return []
    text_shape = getattr(board_module, "_text_shape", None)
    graphic = getattr(board_module, "_graphic", None)
    nodes = [(node, SILK_SIDE.get(node.value("layer", "") or "")) for node in root.children() if node.head.startswith("gr_")]
    nodes = [(node, side) for node, side in nodes if side is not None]
    outlines: Dict[str, dict] = {}
    path = getattr(board, "path", None)
    if letters and path is not None and any(node.head == "gr_text" for node, _side in nodes):
        try:
            from . import silk as silk_module
            outlines = silk_module.board_text_outlines(path)
        except Exception as error:                            # KiCad is not there, or failed: the boxes stand
            board.warnings.append(f"silkscreen texts of the board: their letters could not be asked of KiCad "
                                  f"({type(error).__name__}: {str(error)[:120]}) - their boxes are kept clear instead")
    out = []
    for node, side in nodes:
        kind = node.head[3:]
        shape, label, exact = None, "silkscreen drawing of the board", True
        letters_drawn = None                               # the letters of a text as KiCad draws them (not grown)
        if kind in ("text", "text_box"):
            atoms = node.atoms()
            words = (str(atoms[-1].value) if atoms else "").replace("\\n", " ").replace("\n", " ").strip()
            row = outlines.get(str(node.value("uuid") or node.value("tstamp") or "")) if kind == "text" else None
            rings = [ring for ring in (row or {}).get("rings", []) if len(ring) >= 3]
            if rings:
                drawn = unary_union([Polygon(ring).buffer(0) for ring in rings])
                letters_drawn = drawn
                shape = drawn.buffer(SILK_TEXT_MARGIN_MM, 4)
                label = f"the silkscreen text {words[:24]!r} of the board"
            elif text_shape is not None:
                shape, exact = text_shape(node, kind), False
                label = f"the box of the silkscreen text {words[:24]!r} of the board"
        elif graphic is not None:
            found = graphic(node, kind)
            if found is None:
                continue
            drawn, width, filled = found
            half = max(float(width or 0.0), 0.1) / 2.0
            if isinstance(drawn, LineString):
                shape = drawn.buffer(half, 4)
            elif filled:
                shape = drawn.buffer(half, 4) if width else drawn
            else:
                shape = drawn.boundary.buffer(half, 4)
        if shape is None or shape.is_empty:
            continue
        out.append({"side": side, "shape": shape, "label": label, "exact": exact,
                    "drawn": letters_drawn if letters_drawn is not None else shape})
    return out


class Part:
    """One footprint as the placer sees it."""
    __slots__ = ("ref", "fp", "kind", "fixed", "reasons", "on_board", "placed", "court_drawn", "local_courts",
                 "local_courts_shrunk", "has_body", "overrides", "pins", "nets", "area", "index", "duplicate")

    def __init__(self, ref: str, fp: Footprint):
        self.ref, self.fp = ref, fp          # `ref` is the key in Model.parts: the reference, or 'R1#2' for a
        self.duplicate = False               # second footprint with a reference that is already used
        self.kind = "part"                   # connector | switch | hole | test_point | fiducial | antenna | mechanical | part
        self.fixed = False
        self.reasons: List[str] = []         # why it is fixed: locked, profile, connector, hole, edge, ...
        self.on_board = True                 # at least one pad (or the anchor) inside the board outline
        self.placed = True                   # every pad that has a net inside the outline (the benchmark's "placed")
        self.court_drawn = False
        self.has_body = True                 # False: no courtyard and `allow_missing_courtyard` (net tie, bare pad)
        self.local_courts: Dict[str, Polygon] = {}     # per side as the FILE has the part, footprint frame
        self.local_courts_shrunk: Dict[str, Polygon] = {}       # the same, shrunk as KiCad's DRC shrinks them
        self.overrides: List[float] = []     # local clearance per pad, mm (0 = none): the pad's own, else the footprint's
        self.pins = 0
        self.nets: List[str] = []
        self.area = 0.0                      # courtyard area, mm2
        self.index = 0

    @property
    def movable(self) -> bool:
        return not self.fixed

    @property
    def pose(self) -> Tuple[float, float, float, str]:
        return self.fp.x, self.fp.y, self.fp.rot, self.fp.side

    def __repr__(self) -> str:
        state = "fixed: " + ", ".join(self.reasons) if self.fixed else "movable"
        where = "" if self.on_board else ", off the board"
        return f"Part({self.ref}, {self.kind}, {state}{where})"


class PadShape:
    """A pad of a Shape: copper and hole with the part at (0, 0)."""
    __slots__ = ("name", "number", "net", "kind", "layers", "mask", "poly", "hole", "round_hole", "drill",
                 "bounds", "has_copper", "override", "pos", "source")

    def __repr__(self) -> str:
        return f"PadShape({self.name}, {self.net!r}, {'/'.join(self.layers) or 'no copper'})"


class Shape:
    """The geometry of one part for one rotation and side, with the part's own position at (0, 0).
    A candidate place only translates it."""
    __slots__ = ("ref", "rot", "side", "courts", "courts_full", "court_drawn", "pads", "copper", "holes",
                 "keepouts", "bounds", "groups", "_unions", "silk", "drawn", "openings", "thermal")

    def __init__(self):
        self.thermal: List[dict] = []              # its pads that a pour joins by a thermal relief (pcbx.place.thermal)
        self.silk: Dict[str, object] = {}          # per side of the BOARD: the pad openings and the drawn silkscreen of
        #                                            the part (only on a board whose own silkscreen drawings count)
        self.drawn: Dict[str, object] = {}         # per side: the drawn silkscreen alone (where silk findings are errors)
        self.openings: Dict[str, object] = {}      # per side: the openings of its pads in the solder mask
        self.courts: Dict[str, Polygon] = {}       # courtyard on each side of the BOARD, shrunk as KiCad tests it
        self.courts_full: Dict[str, Polygon] = {}  # the same as drawn (for areas in reports)
        self.pads: List[PadShape] = []
        self.keepouts: List[dict] = []             # the footprint's own rule areas: {zone, poly, layers, flags}
        self.groups: Dict[int, List[int]] = {}     # layer mask -> indexes of the pads with copper on these layers
        self._unions: Dict[int, object] = {}

    def union_of(self, mask: int):
        """All pad copper of one layer group as one geometry (for the coarse search)."""
        union = self._unions.get(mask)
        if union is None:
            polys = [self.pads[index].poly for index in self.groups[mask]]
            union = unary_union(polys) if len(polys) > 1 else polys[0]
            self._unions[mask] = union
        return union


class Group:
    """A set of obstacles with one spatial index. `owner` is the reference of the part an obstacle belongs to
    ('' for tracks, vias and board drawings), `net` its net name, `label` what a report calls it."""

    def __init__(self, entries: Sequence[dict], nets: Dict[str, int], owners: Dict[str, int]):
        count = len(entries)
        self.geoms = np.empty(count, dtype=object)
        self.geoms[:] = [entry["geom"] for entry in entries]
        self.owner = [entry.get("owner", "") for entry in entries]
        self.net = [entry.get("net", "") for entry in entries]
        self.label = [entry.get("label", "") for entry in entries]
        self.kind = [entry.get("kind", "") for entry in entries]
        self.kind_id = np.array([KIND_IDS.setdefault(kind, len(KIND_IDS)) for kind in self.kind], dtype=np.int64)
        self.owner_id = np.array([owners.setdefault(name, len(owners)) for name in self.owner], dtype=np.int64)
        self.net_id = np.array([nets.setdefault(name, len(nets)) for name in self.net], dtype=np.int64)
        self.mask = np.array([entry.get("mask", 0) for entry in entries], dtype=np.int64)
        self.flag = np.array([bool(entry.get("flag", False)) for entry in entries], dtype=bool)
        self.size = np.array([float(entry.get("size", 0.0)) for entry in entries], dtype=float)
        self.override = np.array([float(entry.get("override", 0.0)) for entry in entries], dtype=float)
        self.tag = [entry.get("tag") for entry in entries]                       # the board pad of a pad entry
        self.full = [entry.get("full", entry["geom"]) for entry in entries]      # the shape as drawn (reports)
        # a copper drawing inside a footprint that joins pads of several nets (net tie): the other net ids
        self.also = {index: frozenset(nets.setdefault(name, len(nets)) for name in entry["nets"])
                     for index, entry in enumerate(entries) if entry.get("nets")}
        self.tree = STRtree(self.geoms) if count else None
        self.bounds = shapely.bounds(self.geoms) if count else np.zeros((0, 4))

    def __len__(self) -> int:
        return len(self.geoms)

    def near(self, shapes, distance: float = 0.0):
        """(indexes into `shapes`, indexes into this group) of everything within `distance` (0 = touching)."""
        if self.tree is None or len(shapes) == 0:
            empty = np.zeros(0, dtype=np.int64)
            return empty, empty
        if distance > 0:
            found = self.tree.query(shapes, predicate="dwithin", distance=distance)
        else:
            found = self.tree.query(shapes, predicate="intersects")
        return found[0], found[1]


class Scene:
    """Every obstacle of the board as the model has it now. Built by Model.scene(), rebuilt when a part moved or
    copper changed; `owner` lets a query leave out the part that is being tested."""

    def __init__(self):
        self.nets: Dict[str, int] = {"": 0}          # net name -> id (0 = no net: clear of everything)
        self.owners: Dict[str, int] = {"": 0}
        self.court: Dict[str, Group] = {}            # 'F' / 'B': courtyards on that side of the board
        self.silk: Dict[str, Group] = {}             # 'F' / 'B': what the parts DRAW on the silkscreen of that side
        self.pads: Optional[Group] = None            # pad copper; mask = copper layers
        self.pad_holes: Optional[Group] = None       # drilled pad holes; flag = round (drilled, not milled)
        self.keep_parts: Dict[str, Group] = {}       # 'F' / 'B': rule areas that forbid footprints on that side
        self.keep_pads: Optional[Group] = None       # rule areas that forbid pads; mask = copper layers
        self.copper: Optional[Group] = None          # tracks, vias, copper drawings; mask = copper layers
        self.via_holes: Optional[Group] = None

    def net_name(self, net_id: int) -> str:
        for name, value in self.nets.items():
            if value == net_id:
                return name
        return ""


# ============================================================================================= the model
class Model:
    def __init__(self, board: Board, rules=None, severities: Optional[Dict[str, str]] = None,
                 fixed: Iterable[str] = (), classes: Optional[dict] = None, via_in_pad: bool = False,
                 closed_poses: Optional[Dict[str, Iterable]] = None):
        """`rules`: pcbx.designrules.Rules of the project (None: KiCad's defaults, ASSUMED). `severities`: the
        project's rule_severities (which DRC findings are errors). `fixed`: references that keep their place even
        when the file does not lock them. `classes`: classes.json of the classifier, when there is one (its part
        classes add connectors the reference prefix does not show). `via_in_pad`: the owner allows a via in an SMD
        pad on this board (`manufacturing: via_in_pad` of his board file) - else a place that puts an SMD pad on
        the hole of a via laid since this model was made is refused (HR-MFG-03), whatever the via's net; the vias
        the board came with are its designer's own. `closed_poses`: {reference: [[side, rotation], ...]} - poses in
        which KiCad's library comparison would add a finding for that part (pcbx.place.poses, ruling N-027): no
        place is legal in such a pose."""
        self.board = board
        self.rules = rules
        self.via_in_pad = bool(via_in_pad)
        self.input_vias = {via.uuid for via in board.vias}     # the vias the board came with (HR-MFG-03 judges new ones)
        self.closed_poses: Dict[str, set] = {str(ref): {(str(side), int(round(norm_angle(float(rot))))) for side, rot in poses}
                                             for ref, poses in (closed_poses or {}).items()}
        self.severities = dict(severities or {})
        self.classes = classes
        self.outline = board.outline
        self.layer_bit = {layer: 1 << index for index, layer in enumerate(board.copper_layers)}
        self.all_layers_mask = (1 << len(board.copper_layers)) - 1
        minima = rules.board if rules is not None else {}
        self.edge_clearance = float(minima.get("edge_clearance", 0.5))
        self.hole_clearance = float(minima.get("hole_clearance", 0.25))
        self.hole_to_hole = float(minima.get("hole_to_hole", 0.25))
        self.courtyard_clearance = self._courtyard_clearance()
        self.clearance_min = float(rules.minima.get("min_clearance", 0.0) or 0.0) if rules is not None else 0.0
        self.override_max = 0.0                    # the largest local clearance of a pad or footprint (set below)
        self.allowed = None                        # where pad copper may be: the outline less the edge clearance
        if self.outline is not None:
            allowed = self.outline.buffer(-self.edge_clearance) if self.edge_clearance > 0 else self.outline
            self.allowed = allowed
            shapely.prepare(self.allowed)
            shapely.prepare(self.outline)
        self.parts: Dict[str, Part] = {}
        self.duplicates: List[str] = []            # references used by more than one footprint (the first counts)
        self._profile_fixed = {str(ref) for ref in fixed}
        self._clearances: Dict[tuple, float] = {}
        self._allowed_cache: Dict[float, object] = {}
        self._inner_cache: Dict[float, Optional[Tuple[float, float, float, float]]] = {}
        self._shapes: Dict[tuple, Shape] = {}
        self._silk_local: Dict[str, Dict[str, object]] = {}    # ref -> what the footprint draws on the silkscreen
        # the board's own silkscreen drawings, where the project counts a part on them as an ERROR (KiCad's default
        # is a warning): pad openings and outlines keep off them on that side (HR-OUT-03: no finding more than the input)
        self.silk_judged: List[str] = [name for name in SILK_TYPES
                                       if str(self.severities.get(name, "warning")).lower() == "error"]
        self.silk_drawings: List[dict] = silk_drawings(board) if self.silk_judged else []
        # ... and the same between PARTS (and to the board edge): the drawn outline of a part keeps the project's silk
        # clearance to the outline of another part and to the edge, and stays off the pad openings of other parts
        # (esc_rev1, min_silk_clearance 0.15 mm: two outlines 0.075 mm apart, an outline 0.08 mm from the edge and a
        # polygon on a pad were three of the five types that refused its first placement)
        self.silk_rules: List[str] = [name for name in SILK_TYPES + ("silk_edge_clearance",)
                                      if str(self.severities.get(name, "warning")).lower() == "error"]
        self.silk_clearance = float(rules.minima.get("min_silk_clearance") or 0.0) if rules is not None else 0.0
        self.silk_area = None                      # where a drawn outline may be: the outline less the silk clearance
        if "silk_edge_clearance" in self.silk_rules and self.outline is not None:
            self.silk_area = self.outline.buffer(-self.silk_clearance) if self.silk_clearance > 0 else self.outline
            shapely.prepare(self.silk_area)
        self._part_entries: Dict[str, tuple] = {}  # ref -> (pose, courtyards, pads, holes) as the scene has them
        self._scene: Optional[Scene] = None
        self._scene_parts_key = None
        self._scene_copper_key = None
        self.thermal = None                        # set below: the thermal reliefs, where a starved one is an error
        # the footprints that carry a piece of the board's edge keep their place (V2-OUTLINE-FP, task C-001)
        self._outline_carriers = ({id(fp) for fp in board.outline_carriers()} if improve.on("V2-OUTLINE-FP") else set())
        self._read_parts()
        # rule areas that a CUSTOM rule of the project closes to footprints or pads (H743: 'Grommet occupancy')
        self.custom_keepouts = self._custom_keepouts()
        self.custom_exempt: Dict[str, set] = {area["label"]: area["exempt"] for area in self.custom_keepouts if area["exempt"]}
        self.copper_texts = copper_texts(board)    # text on copper layers: obstacles like any copper drawing
        # solder-mask openings drawn by parts that keep their place, or on the board: kept clear like copper
        self.mask_openings = mask_openings(board, [ref for ref, part in self.parts.items() if part.fixed])
        self.clearance_max = max(self._clearance_max(), self.override_max)
        self.margin_area = self._margin_area()     # the drawn Margin graphics: KiCad keeps copper off them like off the edge
        if self.margin_area is not None and self.outline is not None:
            self.allowed = self.allowed.difference(self.margin_area.buffer(self.edge_clearance) if self.edge_clearance > 0
                                                   else self.margin_area)
            shapely.prepare(self.allowed)
        # the spokes of thermal reliefs: a place that starves a pad of its pour is KiCad's `starved_thermal`
        # (esc_rev1: seven on the placed board, one on the input, no copper laid)
        from . import thermal
        self.thermal = thermal.Thermal.of(self)

    # ------------------------------------------------------------------ construction
    @classmethod
    def open(cls, project, classes: Optional[dict] = None, fixed: Iterable[str] = ()) -> "Model":
        """The model of a pcbx.project.Project: its board, the rules KiCad's DRC will enforce (HR-TOOL-02), the
        severities of its project file and the `fixed` list of the owner's board file."""
        from . import poses
        severities = project.pro.severities if project.pro is not None else {}
        return cls(project.board(), rules=project.rules(), severities=severities,
                   fixed=list(fixed) + profile_fixed(project), classes=classes, via_in_pad=profile_via_in_pad(project),
                   closed_poses=poses.closed_poses(project))      # {} unless the project counts the type as an error

    def _custom_keepouts(self) -> List[dict]:
        """Rule areas that a custom rule of the project (.kicad_dru) closes to footprints or pads:
        `(constraint disallow footprint pad)` with a condition on `A.intersectsArea('NAME')` - KiCad reports a part
        there as `items_not_allowed` although the area itself forbids nothing (H743: the four GROMMET_* areas round
        the mounting holes). [{"rule", "zone", "flags" {'footprint', 'pad'}, "label", "exempt" {refs the
        condition leaves out}}]. A rule whose condition cannot be read is left alone (and KiCad will say so)."""
        import fnmatch
        from .. import designrules
        out: List[dict] = []
        area_functions = ("intersectsarea", "insidearea", "enclosedbyarea")

        def assume_inside(_obj, function, _args, _context):
            return True if function.lower() in area_functions else designrules.UNKNOWN

        for rule in (getattr(self.rules, "custom", None) or []):
            flags = set()
            for constraint in rule.constraints:
                if constraint.get("type") == "disallow":
                    flags |= set(constraint.get("flags") or [])
            flags &= {"footprint", "pad"}
            patterns = re.findall(r"A\.(?:intersectsArea|insideArea|enclosedByArea)\s*\(\s*'([^']+)'\s*\)",
                                  rule.condition or "", flags=re.IGNORECASE)
            if not flags or not patterns:
                continue
            try:
                tree = designrules.parse_condition(rule.condition)
            except designrules.RuleSyntaxError:
                continue
            exempt = set()
            for ref, part in self.parts.items():
                context = {"A": {"Reference": part.fp.ref, "Value": part.fp.value, "Type": "Footprint"}, "B": None, "L": None}
                if not part.fixed and designrules.evaluate(tree, context, assume_inside) is False:
                    exempt.add(ref)
            for zone in self.board.zones:
                owner = zone.footprint or ""
                if owner and owner in self.parts and not self.parts[owner].fixed:
                    continue                             # an area that travels with a movable part
                if zone.name and any(fnmatch.fnmatchcase(zone.name.lower(), pattern.lower()) for pattern in patterns):
                    out.append({"rule": rule.name, "zone": zone, "flags": flags, "exempt": exempt,
                                "label": f"rule area {zone.name!r} (custom rule {rule.name!r})"})
        return out

    def _margin_area(self):
        """The graphics on the Margin layer as KiCad's copper_edge_clearance sees them (CASE-047): the drawn line -
        the centre line widened by half the stroke -, a filled shape whole. Graphics that a MOVABLE footprint
        carries are left out (the board model has them where the footprint stood when the file was read)."""
        strokes = getattr(self.board, "margin_strokes", None) or []
        if not strokes:
            return None
        carried = []                                   # where movable footprints with Margin graphics stand
        nodes = [node for node in self.board.root.children() if node.head in ("footprint", "module")]
        for part, node in zip(self.parts.values(), nodes):
            if part.fixed:
                continue
            if any(child.head.startswith("fp_") and (child.value("layer", "") or "") == "Margin" for child in node.children()):
                x0, y0, x1, y1 = part.fp.bbox()
                carried.append(box(x0 - 1.0, y0 - 1.0, x1 + 1.0, y1 + 1.0))
        shapes = []
        for points, stroke, filled in strokes:
            if len(points) < 2:
                continue
            drawn = Polygon(points) if filled and len(points) >= 3 else LineString(points)
            if any(area.contains(drawn) for area in carried):
                continue
            shapes.append(drawn.buffer(stroke / 2.0) if stroke > 0 else drawn)
        return unary_union(shapes) if shapes else None

    def _courtyard_clearance(self) -> float:
        """The largest courtyard_clearance a custom rule asks for (KiCad's default is 0: courtyards may touch).
        Conditions are not evaluated: the largest value is used for every pair, which is never too small."""
        worst = 0.0
        for rule in (self.rules.custom if self.rules is not None else []):
            for entry in rule.constraints:
                if entry.get("type") == "courtyard_clearance" and isinstance(entry.get("min"), (int, float)):
                    worst = max(worst, float(entry["min"]))
        return worst

    def _clearance_max(self) -> float:
        """An upper bound of every copper clearance of the rules in force: the reach of the first, coarse search."""
        if self.rules is None:
            return ASSUMED_CLEARANCE_MM
        worst = float(self.rules.minima.get("min_clearance", 0.0) or 0.0)
        for entry in self.rules.classes.values():
            value = entry.get("clearance")
            if isinstance(value, (int, float)):
                worst = max(worst, float(value))
        for rule in self.rules.custom:
            for entry in rule.constraints:
                if entry.get("type") == "clearance" and isinstance(entry.get("min"), (int, float)):
                    worst = max(worst, float(entry["min"]))
        return max(worst, self.hole_clearance)

    def _read_parts(self) -> None:
        board = self.board
        nodes = [node for node in board.root.children() if node.head in ("footprint", "module")]
        if len(nodes) != len(board.footprints):
            raise PlaceError("the footprints of the file and of the board model do not match")
        part_classes = (self.classes or {}).get("parts", {}) if isinstance(self.classes, dict) else {}
        seen: Dict[str, int] = {}
        for index, (fp, node) in enumerate(zip(board.footprints, nodes)):
            count = seen.get(fp.ref, 0) + 1
            seen[fp.ref] = count
            # KiCad and pcbx.board find a footprint by its reference: of several with one reference only the
            # first can be moved. The others stay where they are and are obstacles like every fixed part.
            part = Part(fp.ref if count == 1 else f"{fp.ref}#{count}", fp)
            part.duplicate = count > 1
            if part.duplicate:
                self.duplicates.append(part.ref)
            part.index = index
            part.local_courts = courtyards_of(node)
            part.local_courts_shrunk = {side: shrunk(poly) for side, poly in part.local_courts.items()}
            part.court_drawn = bool(part.local_courts)
            part.has_body = part.court_drawn or "allow_missing_courtyard" not in fp.attrs
            part.overrides = [float(pad.clearance_override or 0.0) for pad in fp.pads]      # pcbx.board reads them
            self.override_max = max([self.override_max] + part.overrides)
            part.pins = sum(1 for pad in fp.pads if pad.net)
            part.nets = fp.nets()
            self.parts[part.ref] = part
        for part in self.parts.values():
            self._classify(part, part_classes.get(part.fp.ref, {}))

    def _classify(self, part: Part, known: dict) -> None:
        fp = part.fp
        courts = self.courts_now(part)
        part.area = sum(poly.area for poly in courts.values())
        part.on_board, part.placed = self._on_board(fp)
        prefix = prefix_of(fp.ref)
        kind = PREFIX_KIND.get(prefix, "part")
        library = (fp.lib_id or "").split(":")[0].lower()
        has_net = any(pad.net for pad in fp.pads)
        if kind == "part":
            if not has_net:
                kind = "hole" if (any(pad.drill for pad in fp.pads) or "mountinghole" in (fp.lib_id or "").lower()) \
                    else "mechanical"
            elif library.startswith(CONNECTOR_LIBRARIES) or known.get("class") == "connector":
                kind = "connector"
        part.kind = kind
        reasons: List[str] = []
        if fp.locked:
            reasons.append("locked")
        if part.duplicate:
            reasons.append("duplicate reference")
        if fp.ref in self._profile_fixed:
            reasons.append("profile")
        if id(fp) in self._outline_carriers:
            reasons.append("outline")
        if part.on_board:
            if kind != "part":
                reasons.append(kind)
            elif not has_net:
                reasons.append("mechanical")
            if self._on_edge(part, courts):
                reasons.append("edge")
        part.reasons = reasons
        part.fixed = bool(reasons)

    def _on_board(self, fp: Footprint) -> Tuple[bool, bool]:
        """(some pad inside the outline, every pad with a net inside the outline)."""
        if self.outline is None:
            return True, True
        pads = fp.pads
        if not pads:
            inside = bool(shapely.contains_xy(self.outline, fp.x, fp.y))
            return inside, inside
        xs = np.array([pad.pos[0] for pad in pads])
        ys = np.array([pad.pos[1] for pad in pads])
        inside = shapely.contains_xy(self.outline, xs, ys)
        connected = np.array([bool(pad.net) for pad in pads])
        placed = bool(inside[connected].all()) if connected.any() else bool(inside.any())
        return bool(inside.any()), placed

    def _on_edge(self, part: Part, courts: Dict[str, Polygon]) -> bool:
        """An edge part: its drawn courtyard leaves the board by more than EDGE_TOUCH_MM, or copper of one of
        its pads reaches the board edge (edge pads, castellations, card-edge fingers)."""
        if self.outline is None:
            return False
        if part.court_drawn:
            for poly in courts.values():
                outside = poly.difference(self.outline)
                if outside.is_empty:
                    continue
                corners = shapely.points(shapely.get_coordinates(outside))
                if len(corners) and float(shapely.distance(corners, self.outline).max()) > EDGE_TOUCH_MM:
                    return True
        edge = self.outline.boundary
        for pad in part.fp.pads:
            if pad.copper_layers and pad.polygon().distance(edge) <= 1e-6:
                return True
        return False

    # ------------------------------------------------------------------ lists
    @property
    def fixed(self) -> List[str]:
        return [ref for ref, part in self.parts.items() if part.fixed]

    @property
    def movable(self) -> List[str]:
        return [ref for ref, part in self.parts.items() if not part.fixed]

    @property
    def unplaced(self) -> List[str]:
        """Movable parts that still lie off the board."""
        return [ref for ref, part in self.parts.items() if not part.fixed and not self.is_placed(ref)]

    def part(self, ref: str) -> Part:
        try:
            return self.parts[ref]
        except KeyError:
            raise PlaceError(f"no part {ref!r} on the board") from None

    def is_placed(self, ref: str) -> bool:
        """Every pad of the part that has a net lies inside the board outline (ACCEPTANCE.md 4, 'Placed %')."""
        return self._on_board(self.part(ref).fp)[1]

    def summary(self) -> dict:
        reasons: Dict[str, int] = {}
        for part in self.parts.values():
            for reason in part.reasons:
                reasons[reason] = reasons.get(reason, 0) + 1
        movable = self.movable
        return {"parts": len(self.parts), "fixed": len(self.parts) - len(movable), "movable": len(movable),
                "unplaced": len(self.unplaced), "fixed_by": dict(sorted(reasons.items())),
                "without_courtyard": sum(1 for part in self.parts.values() if not part.court_drawn),
                "duplicate_references": len(self.duplicates), "outline": self.outline is not None,
                "board_area_mm2": round(self.outline.area, 3) if self.outline is not None else None,
                "edge_clearance": self.edge_clearance, "hole_clearance": self.hole_clearance,
                "hole_to_hole": self.hole_to_hole, "courtyard_clearance": self.courtyard_clearance,
                "clearance_max": self.clearance_max, "local_clearance_max": self.override_max,
                "without_body": sum(1 for part in self.parts.values() if not part.has_body)}

    # ------------------------------------------------------------------ rules
    def severity(self, drc_type: str) -> str:
        """'error', 'warning' or 'ignore' as the project file sets it for a DRC finding (KiCad's default where the
        file says nothing: the two hole-in-courtyard findings are ignored, the others are errors)."""
        value = self.severities.get(drc_type)
        if value in ("error", "warning", "ignore"):
            return value
        return "ignore" if drc_type in ("pth_inside_courtyard", "npth_inside_courtyard", "missing_courtyard") else "error"

    def clearance(self, net_a: str, net_b: str, layer: Optional[str] = None, kind_b: str = "Pad") -> float:
        """Smallest copper distance DRC allows between a pad of `net_a` and an item of `net_b` (cached)."""
        key = (net_a, net_b, layer, kind_b)
        value = self._clearances.get(key)
        if value is None:
            if self.rules is None:
                value = ASSUMED_CLEARANCE_MM
            else:
                value = float(self.rules.clearance(net_a, net_b, layer, type_a="Pad", type_b=kind_b))
            self._clearances[key] = value
        return value

    def allowed_for(self, margin: float = 0.0):
        """Where pad copper and holes may be: the board outline less the edge clearance (and `margin`)."""
        if margin <= 0 or self.outline is None:
            return self.allowed
        key = round(margin, 4)
        area = self._allowed_cache.get(key)
        if area is None:
            area = self.outline.buffer(-(self.edge_clearance + margin))
            if self.margin_area is not None:
                area = area.difference(self.margin_area.buffer(self.edge_clearance + margin))
            shapely.prepare(area)
            self._allowed_cache[key] = area
        return area

    def inner_box(self, margin: float = 0.0) -> Optional[Tuple[float, float, float, float]]:
        """A rectangle (x0, y0, x1, y1) that lies inside allowed_for(margin): the bounding box of the allowed
        area, shrunk evenly until the area covers it. None when no such rectangle is found (a cut-out in the
        middle of the board). A shape whose box is inside it is on the board - no exact test needed."""
        key = round(max(margin, 0.0), 4)
        if key in self._inner_cache:
            return self._inner_cache[key]
        allowed = self.allowed_for(margin)
        found = None
        if allowed is not None and not allowed.is_empty:
            x0, y0, x1, y1 = allowed.bounds
            most = min(x1 - x0, y1 - y0) / 2.0

            def fits(shrink: float) -> bool:
                return bool(allowed.covers(box(x0 + shrink, y0 + shrink, x1 - shrink, y1 - shrink)))
            if fits(0.0):
                found = (x0, y0, x1, y1)
            else:
                low, high = 0.0, most * 0.6
                if fits(high):
                    for _ in range(14):
                        middle = (low + high) / 2.0
                        if fits(middle):
                            high = middle
                        else:
                            low = middle
                    found = (x0 + high, y0 + high, x1 - high, y1 - high)
        self._inner_cache[key] = found
        return found

    # ------------------------------------------------------------------ geometry
    def mask_of(self, layers: Iterable[str]) -> int:
        mask = 0
        for layer in layers:
            mask |= self.layer_bit.get(layer, 0)
        return mask

    def first_layer(self, mask: int) -> Optional[str]:
        for layer, bit in self.layer_bit.items():
            if mask & bit:
                return layer
        return None

    def silk_now(self, part: Part) -> Dict[str, object]:
        """What a part DRAWS on the silkscreen of each side of the board (its texts left out), where the model has
        the part now."""
        fp = part.fp
        local_silk = self._silk_local.get(part.ref)
        if local_silk is None:
            local_silk = self._silk_local[part.ref] = silk_of_footprint(fp.node)
        mirrored = fp.side != fp.file_pose[3]
        out: Dict[str, object] = {}
        for file_side, local in local_silk.items():
            drawn = affinity.scale(local, xfact=1.0, yfact=-1.0, origin=(0, 0)) if mirrored else local
            out[_other(file_side) if mirrored else file_side] = geom.place(drawn, fp.x, fp.y, fp.rot)
        return out

    def courts_now(self, part: Part, for_drc: bool = False) -> Dict[str, Polygon]:
        """Courtyard of a part on each side of the board, where the model has the part now. `for_drc`: shrunk
        as KiCad's DRC shrinks it (COURTYARD_SHRINK_MM) - what the overlap tests use. A part without a body
        (no courtyard and `allow_missing_courtyard`) has none."""
        fp = part.fp
        mirrored = fp.side != fp.file_pose[3]
        out: Dict[str, Polygon] = {}
        if part.local_courts:
            for file_side, local in (part.local_courts_shrunk if for_drc else part.local_courts).items():
                shape = affinity.scale(local, xfact=1.0, yfact=-1.0, origin=(0, 0)) if mirrored else local
                out[_other(file_side) if mirrored else file_side] = geom.place(shape, fp.x, fp.y, fp.rot)
        elif part.has_body:
            assumed = fp.courtyard()               # the assumed courtyard of pcbx.board, on the part's own side
            out[fp.side] = shrunk(assumed) if for_drc else assumed
        return out

    def shape(self, ref: str, rot: Optional[float] = None, side: Optional[str] = None) -> Shape:
        """Geometry of a part for a rotation and a side, the part's position at (0, 0). None keeps what the part
        has; a change of side without `rot` turns the part as KiCad's flip does (rot -> 180 - rot)."""
        part = self.part(ref)
        board = self.board
        if part.duplicate:
            # only the first footprint of a reference can be moved (also in the model): take it where it is
            fp = part.fp
            if (rot is not None and norm_angle(rot) != fp.rot) or (side is not None and side != fp.side):
                raise PlaceError(f"{ref} shares its reference with another footprint: it cannot be turned or flipped")
            key = (ref, fp.rot, fp.side)
            if key not in self._shapes:
                self._shapes[key] = self._build_shape(part, fp, -fp.x, -fp.y)
            return self._shapes[key]
        mark = board.mark()
        try:
            fp = board.move_footprint(part.fp.ref, x=0.0, y=0.0, rot=rot, side=side)
            key = (ref, fp.rot, fp.side)
            shape = self._shapes.get(key)
            if shape is None:
                shape = self._build_shape(part, fp)
                self._shapes[key] = shape
        finally:
            board.undo(mark)
        return shape

    def _build_shape(self, part: Part, fp: Footprint, dx: float = 0.0, dy: float = 0.0) -> Shape:
        """The Shape from the footprint as the board model has it now, shifted by (dx, dy)."""
        def shifted(geometry):
            if geometry is None or (not dx and not dy):
                return geometry
            return affinity.translate(geometry, dx, dy)
        shape = Shape()
        shape.ref, shape.rot, shape.side = part.ref, fp.rot, fp.side
        shape.courts = {side: shifted(poly) for side, poly in self.courts_now(part, for_drc=True).items()}
        shape.courts_full = {side: shifted(poly) for side, poly in self.courts_now(part).items()}
        shape.court_drawn = part.court_drawn
        copper, holes = [], []
        for pad_index, pad in enumerate(fp.pads):
            entry = PadShape()
            entry.override = part.overrides[pad_index] if pad_index < len(part.overrides) else 0.0
            entry.name, entry.number, entry.net, entry.kind = pad_label(pad), pad.number, pad.net or "", pad.kind
            entry.source = pad                                         # the board pad (what its file says, not where it is)
            entry.pos = (pad.pos[0] + dx, pad.pos[1] + dy)             # the pad's own position (what a judge calls its centre)
            entry.hole = shifted(pad.hole())
            entry.drill = min(pad.drill) if pad.drill else 0.0
            entry.round_hole = bool(pad.drill) and abs(pad.drill[0] - pad.drill[1]) < 1e-9
            poly = shifted(pad.polygon())
            layers = tuple(pad.copper_layers)
            entry.has_copper = bool(layers) and not poly.is_empty and not _bare_hole(pad, poly, entry.hole)
            entry.layers = layers if entry.has_copper else ()
            entry.mask = self.mask_of(entry.layers)
            entry.poly = poly if entry.has_copper else None
            entry.bounds = poly.bounds if entry.has_copper else (entry.hole.bounds if entry.hole is not None else None)
            if entry.has_copper:
                copper.append(poly)
                shape.groups.setdefault(entry.mask, []).append(len(shape.pads))
            if entry.hole is not None:
                holes.append(entry.hole)
            shape.pads.append(entry)
        shape.copper = unary_union(copper) if copper else None
        shape.holes = unary_union(holes) if holes else None
        if self.thermal is not None:
            # the pads a pour joins by a thermal relief, each with its four spokes and what the part alone does to them
            shape.thermal = self.thermal.templates(part, fp, dx, dy)
        if self.silk_drawings or self.silk_rules:
            # what KiCad's DRC tests on the silkscreen: the openings of the pads in the mask (`silk_over_copper`) and
            # the part's own drawn silkscreen (`silk_overlap`, `silk_edge_clearance`)
            front, back = self.board.copper_layers[0], self.board.copper_layers[-1]
            openings: Dict[str, list] = {"F": [], "B": []}
            for entry in shape.pads:
                if entry.poly is None:
                    continue
                for side, layer in (("F", front), ("B", back)):
                    if layer in entry.layers:
                        openings[side].append(entry.poly.buffer(SILK_MASK_MARGIN_MM, 4))
            shape.openings = {side: unary_union(shapes) for side, shapes in openings.items() if shapes}
            shape.drawn = {side: shifted(drawn) for side, drawn in self.silk_now(part).items()}
            if self.silk_drawings:
                shape.silk = {side: unary_union([found for found in (shape.openings.get(side), shape.drawn.get(side))
                                                 if found is not None])
                              for side in ("F", "B") if side in shape.openings or side in shape.drawn}
        for zone in fp.zones:
            if zone.keepout is None:
                continue
            flags = {name for name, value in zone.keepout.items() if value == "not_allowed"}
            shape.keepouts.append({"zone": zone, "poly": shifted(zone.outline), "layers": tuple(zone.active_layers),
                                   "mask": self.mask_of(zone.active_layers), "flags": flags,
                                   "name": zone.name or "rule area"})
        boxes = [poly.bounds for poly in shape.courts_full.values()] + \
                [pad.bounds for pad in shape.pads if pad.bounds is not None]
        shape.bounds = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                        max(b[3] for b in boxes)) if boxes else (0.0, 0.0, 0.0, 0.0)
        return shape

    # ------------------------------------------------------------------ the scene (obstacles)
    def _parts_key(self):
        return tuple(part.pose for part in self.parts.values())

    def _copper_key(self):
        board = self.board
        return (len(board.tracks), len(board.vias), board.tracks[-1].uuid if board.tracks else "",
                board.vias[-1].uuid if board.vias else "", len(board.copper_graphics))

    def touch(self) -> None:
        """Forget the obstacle indexes (they are rebuilt at the next question). Needed only after an edit the
        model cannot see: a part moved and moved back, copper replaced by the same number of other items."""
        self._scene_parts_key = self._scene_copper_key = None
        self._part_entries.clear()

    def scene(self) -> Scene:
        parts_key, copper_key = self._parts_key(), self._copper_key()
        if self._scene is None:
            self._scene = Scene()
            self._scene_parts_key = self._scene_copper_key = None
        scene = self._scene
        if parts_key != self._scene_parts_key:
            self._build_part_groups(scene)
            self._scene_parts_key = parts_key
        if copper_key != self._scene_copper_key:
            self._build_copper_groups(scene)
            self._scene_copper_key = copper_key
        return scene

    def _entries_of(self, part: Part) -> Tuple[list, list, list, list]:
        """(courtyards [(side, entry)], pads, holes, drawn silkscreen [(side, entry)]) of one part where the model
        has it now: its obstacles. The silkscreen only where the project counts a finding on it as an error."""
        fp = part.fp
        courts, pads, holes = [], [], []
        silk = []
        if self.silk_rules:
            for side, drawn in self.silk_now(part).items():
                if not drawn.is_empty:
                    silk.append((side, {"geom": drawn, "owner": part.ref, "label": f"the drawn silkscreen of {part.ref}"}))
        full = self.courts_now(part)
        for side, poly in self.courts_now(part, for_drc=True).items():
            courts.append((side, {"geom": poly, "full": full[side], "owner": part.ref, "label": part.ref,
                                  "flag": part.court_drawn}))
        for pad_index, pad in enumerate(fp.pads):
            hole = pad.hole()
            poly = pad.polygon()
            layers = pad.copper_layers
            override = part.overrides[pad_index] if pad_index < len(part.overrides) else 0.0
            if layers and not poly.is_empty and not _bare_hole(pad, poly, hole):
                pads.append({"geom": poly, "owner": part.ref, "net": pad.net or "", "label": f"pad {pad_label(pad)}",
                             "kind": "Pad", "mask": self.mask_of(layers), "override": override, "tag": pad})
            if hole is not None:
                holes.append({"geom": hole, "owner": part.ref, "net": pad.net or "", "label": f"hole {pad_label(pad)}",
                              "kind": "npth" if pad.kind == "np_thru_hole" else "pth", "override": override,
                              "flag": abs(pad.drill[0] - pad.drill[1]) < 1e-9, "size": min(pad.drill)})
        return courts, pads, holes, silk

    def _build_part_groups(self, scene: Scene) -> None:
        courts = {"F": [], "B": []}
        silk = {"F": [], "B": []}
        pads, holes = [], []
        keep_parts = {"F": [], "B": []}
        keep_pads = []
        front, back = self.board.copper_layers[0], self.board.copper_layers[-1]
        for part in self.parts.values():
            # what a part puts into the scene depends on its pose alone: kept per part, so that moving ONE part
            # costs the entries of that part and the indexes, not the geometry of every part again (the block
            # loop moves a part, asks, and moves the next one - thousands of times)
            pose = part.pose
            kept = self._part_entries.get(part.ref)
            if kept is None or kept[0] != pose:
                kept = (pose,) + self._entries_of(part)
                self._part_entries[part.ref] = kept
            for side, entry in kept[1]:
                courts[side].append(entry)
            pads.extend(kept[2])
            holes.extend(kept[3])
            for side, entry in kept[4]:
                silk[side].append(entry)
        for zone in self.board.keepouts:
            flags = {name for name, value in zone.keepout.items() if value == "not_allowed"}
            layers = zone.active_layers
            outline = zone.outline
            if outline is None or outline.is_empty:
                continue
            owner = zone.footprint or ""
            label = f"rule area {zone.name!r}" if zone.name else "rule area"
            if owner:
                label += f" of {owner}"
            if "footprints" in flags:
                if front in layers:
                    keep_parts["F"].append({"geom": outline, "owner": owner, "label": label})
                if back in layers:
                    keep_parts["B"].append({"geom": outline, "owner": owner, "label": label})
            if "pads" in flags and layers:
                keep_pads.append({"geom": outline, "owner": owner, "label": label, "mask": self.mask_of(layers)})
        for area in self.custom_keepouts:
            zone = area["zone"]
            outline = zone.outline
            if outline is None or outline.is_empty:
                continue
            layers = [layer for layer in zone.active_layers if layer in self.layer_bit] or list(self.board.copper_layers)
            if "footprint" in area["flags"]:
                for side, layer in (("F", front), ("B", back)):
                    if layer in layers:
                        keep_parts[side].append({"geom": outline, "owner": "", "label": area["label"]})
            if "pad" in area["flags"]:
                keep_pads.append({"geom": outline, "owner": "", "label": area["label"], "mask": self.mask_of(layers)})
        for drawing in self.silk_drawings:
            # `flag`: no rule area - a drawing on the silkscreen (pcbx.place.legal says so and claims no finding)
            # `full`: the drawing as KiCad measures a silk clearance to it (the letters themselves); `kind` "box": only
            # the box of a text is known - no finding of KiCad is claimed for a distance to it
            keep_parts[drawing["side"]].append({"geom": drawing["shape"], "owner": "", "label": drawing["label"], "flag": True,
                                                "full": drawing.get("drawn", drawing["shape"]),
                                                "kind": "drawn" if drawing.get("exact", True) else "box"})
        scene.court = {side: Group(entries, scene.nets, scene.owners) for side, entries in courts.items()}
        scene.silk = {side: Group(entries, scene.nets, scene.owners) for side, entries in silk.items()}
        scene.pads = Group(pads, scene.nets, scene.owners)
        scene.pad_holes = Group(holes, scene.nets, scene.owners)
        scene.keep_parts = {side: Group(entries, scene.nets, scene.owners) for side, entries in keep_parts.items()}
        scene.keep_pads = Group(keep_pads, scene.nets, scene.owners)

    def _build_copper_groups(self, scene: Scene) -> None:
        board = self.board
        copper, holes = [], []
        for track in board.tracks:
            copper.append({"geom": track.shape, "net": track.net or "", "kind": "Track",
                           "label": f"track of {track.net or 'no net'} on {track.layer}",
                           "mask": self.layer_bit.get(track.layer, 0)})
        for via in board.vias:
            copper.append({"geom": via.shape, "net": via.net or "", "kind": "Via",
                           "label": f"via of {via.net or 'no net'} at ({via.x:.3f}, {via.y:.3f})",
                           "mask": self.mask_of(via.layers)})
            holes.append({"geom": via.hole(), "net": via.net or "", "kind": "via", "flag": True, "size": via.drill,
                          "label": f"via hole of {via.net or 'no net'} at ({via.x:.3f}, {via.y:.3f})",
                          "mask": 0 if via.uuid in self.input_vias else 1})       # 1: laid since the model was made
        for drawing in board.copper_graphics:
            owner = drawing.get("owner") or ""
            if owner and owner in self.parts and self.parts[owner].fp.moved:
                continue                  # pcbx.board keeps a footprint's copper drawings where the file has them
            shape = drawing.get("shape")
            if shape is None or shape.is_empty:
                continue
            if drawing.get("kind") == "text":
                # the box that holds a text for certain (pcbx.board, CASE-061): a part keeps out of it, but KiCad
                # measures the letters themselves - `flag` says that no finding of KiCad is claimed for it
                # (pic_programmer: four parts of the designer stand in such a box without a finding)
                copper.append({"geom": shape, "owner": owner, "net": "", "kind": "Graphic", "flag": True,
                               "label": f"the box of the text {drawing.get('text', '')!r} on {drawing['layer']}",
                               "mask": self.layer_bit.get(drawing["layer"], 0)})
                continue
            net = drawing.get("net") or ""
            joined: List[str] = []
            if owner and owner in self.parts and not net:
                # a drawing of a footprint (net tie) carries the nets of the pads of that footprint it touches
                joined = sorted({pad.net for pad in self.parts[owner].fp.pads
                                 if pad.net and drawing["layer"] in pad.copper_layers
                                 and pad.polygon().distance(shape) <= 1e-6})
                net = joined[0] if joined else ""
            what = f"copper drawing of {owner}" if owner else "copper drawing"
            copper.append({"geom": shape, "owner": owner, "net": net, "nets": joined[1:], "kind": "Graphic",
                           "label": f"{what} ({' + '.join(joined) if joined else (net or 'no net')}) on {drawing['layer']}",
                           "mask": self.layer_bit.get(drawing["layer"], 0)})
        for drawing in self.copper_texts:
            copper.append({"geom": drawing["shape"], "net": "", "kind": "Graphic", "flag": True,
                           "label": f"the box of the text {drawing['text']!r} on {drawing['layer']}",
                           "mask": self.layer_bit.get(drawing["layer"], 0)})
        for drawing in self.mask_openings:
            owner = drawing["owner"]
            # an opening is no copper: the finding KiCad has for a pad beside it is `solder_mask_bridge`, measured
            # on the pad's own opening - the model keeps the pad's clearance to the drawing and claims no finding
            copper.append({"geom": drawing["shape"], "owner": owner, "net": "", "kind": "Graphic", "flag": True,
                           "label": "solder-mask opening" + (f" of {owner}" if owner else " drawn on the board"),
                           "mask": self.layer_bit.get(drawing["layer"], 0)})
        scene.copper = Group(copper, scene.nets, scene.owners)
        scene.via_holes = Group(holes, scene.nets, scene.owners)

    # ------------------------------------------------------------------ questions and moves
    def legal(self, ref: str, x: Optional[float] = None, y: Optional[float] = None, rot: Optional[float] = None,
              side: Optional[str] = None, margin: float = 0.0):
        """Is this a place the part may take? -> pcbx.place.legal.Verdict (true when it is)."""
        from . import legal
        return legal.check(self, ref, x, y, rot, side, margin=margin)

    def legal_many(self, ref: str, xs, ys, rot: Optional[float] = None, side: Optional[str] = None,
                   margin: float = 0.0):
        """Many candidate places of one part at one rotation and side -> pcbx.place.legal.Verdicts."""
        from . import legal
        return legal.check_many(self, ref, xs, ys, rot, side, margin=margin)

    def move(self, ref: str, x: Optional[float] = None, y: Optional[float] = None, rot: Optional[float] = None,
             side: Optional[str] = None, check: bool = True, force: bool = False, margin: float = 0.0):
        """Move a part in the model (the file follows at save()). A fixed part is refused unless `force`; a place
        that is not legal is refused unless `check=False`. -> the Verdict of the new place (None without check)."""
        part = self.part(ref)
        if part.fixed and not force:
            raise PlaceError(f"{ref} is fixed ({', '.join(part.reasons)}): it is not moved")
        verdict = None
        if check:
            verdict = self.legal(ref, x, y, rot, side, margin=margin)
            if not verdict.ok:
                raise PlaceError(f"{ref}: not a legal place - {verdict.text()}")
        if part.duplicate:
            raise PlaceError(f"{ref} shares its reference with another footprint: only the first one can be moved")
        self.board.move_footprint(part.fp.ref, x=None if x is None else round(float(x), 4),
                                  y=None if y is None else round(float(y), 4), rot=rot, side=side)
        part.on_board, part.placed = self._on_board(part.fp)
        return verdict

    def mark(self) -> int:
        """A point to come back to with take_back(): every move (and copper edit of the board) made after it."""
        return self.board.mark()

    def take_back(self, mark: int) -> int:
        """Undo every move and every copper edit of the board made since `mark` (pcbx.board.Board.undo): a block
        that is not accepted leaves the board as it was before it. -> how many edits were undone."""
        count = self.board.undo(mark)
        if count:
            for part in self.parts.values():
                part.on_board, part.placed = self._on_board(part.fp)
        return count

    def moves(self) -> List[dict]:
        """What the model moved and the file does not have yet: [{'ref', 'x', 'y', 'rot', 'side'}]."""
        return self.board.pending_moves()

    def save(self, path, fill: bool = False) -> Path:
        """Write the board with every move as a new file: KiCad's own code moves the footprints, the result is
        read back and compared with the model (pcbx.board.Board.save). Never the file that was loaded (HR-OUT-01)."""
        return self.board.save(path, apply_moves=True, fill=fill)


def profile_fixed(project) -> List[str]:
    """The `fixed` list of the owner's board file: <project folder>/<stem>.pcbx.yaml, else
    knowledge/boards/<stem>.yaml (knowledge/boards/README.md), read by pcbx.classify.user_file. Empty when there
    is none."""
    from .. import classify
    data, _where = classify.user_file(project)
    fixed = (data or {}).get("fixed") or []
    return [str(ref) for ref in fixed] if isinstance(fixed, (list, tuple)) else []


def profile_via_in_pad(project) -> bool:
    """`manufacturing: via_in_pad` of the owner's board file (pcbx.classify.user_file): False when he says nothing -
    the manufacturing profiles of knowledge/preferences.yaml do not allow a via in a pad on their own."""
    from .. import classify
    data, _where = classify.user_file(project)
    manufacturing = (data or {}).get("manufacturing")
    from ..route import tabs as tabs_module                  # B-358: `tabs` (N-029) is no `true` here - pcbx.route.tabs
    return tabs_module.plain(manufacturing) if isinstance(manufacturing, dict) else False
