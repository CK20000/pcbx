#!/usr/bin/env python
"""
tools/area_pictures.py - F1 in pictures: an area drawn as the GIANT IC the board-level job takes it for.

    python tools/area_pictures.py area <area_ID.prove.json> --out <picture.png>
    python tools/area_pictures.py join <area_join.json>     --out <picture.png>

`area` draws ONE area from the document its proof wrote (`pcbx area prove`: area_<id>.prove.json in the run folder)
and from the board beside it: the polygon as the body of an IC, the area's parts and the copper laid inside, and
every exit on the edge as a pin with the name of its net. A proof that did not hold is drawn the same way with what
fails on top: a pin that was not met is red, every failing connection is a dashed line between its two ends with a
number where it is hemmed, and the numbers are read out below the picture - net, ends, reason, room and need.

`join` draws the BOARD from the document the board-level job wrote (`pcbx area join`: area_join.json): every area
that went in as a giant IC with its pins, in white the copper that meets a pin outside its area (walked to the first
pad), the areas that stayed open ground, and the connections that stayed open.

Options of both:
    --board <.kicad_pcb>   the board to draw            (default: the file the document names, beside the document)
    --areas <.json>        the areas file               (default: <board>.pcbx_areas.json beside the board)
    --width <px>           width of the picture         (default 1800)
    --title <text>         first line of the picture    (default: said from the document)

One JSON document on stdout: {command, ok, exit_code, errors, warnings, result}. `result` names the picture, its
size and sha256, what was drawn (`drawn`), where each pin stands in the picture (`pins[].px`) and the two lines the
picture is headed with (`said`). No KiCad call; nothing but the picture is written; the same files give the same
picture. Exit code 0, or 2 where the files do not hold what a picture needs (`errors` says which).

The palette and the way copper is drawn are those of the run's own pictures (pcbx.report.board_image).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SUPERSAMPLE = 2
WIDTH = 1800
MAX_PANEL = 1250                      # px of panel height at the default width

BODY_TINT = (255, 255, 255, 20)       # the ground of a giant IC, laid over the board
OPEN_TINT = (240, 176, 72, 14)        # the ground of an area that is no giant IC
EDGE_PROVEN = (122, 214, 150)
EDGE_OPEN = (240, 176, 72)
PIN_OK = (96, 220, 130)
PIN_BAD = (244, 84, 84)
FAIL = (255, 204, 72)                  # a failing or open connection, and the number at its cut
MARK = (255, 204, 72)
CASING = (10, 10, 12)
MARK_TEXT = (24, 20, 8)
GUEST = (206, 164, 250)
OWN = (196, 204, 214)
WAY = (255, 255, 255)

END_EXIT = re.compile(r"^exit:(?P<layer>[^@]+)@(?P<x>-?\d+(?:\.\d+)?),(?P<y>-?\d+(?:\.\d+)?)$")
END_TRACK = re.compile(r"^track end \((?P<x>-?\d+(?:\.\d+)?), (?P<y>-?\d+(?:\.\d+)?)\)$")

Pt = Tuple[float, float]


class Refused(Exception):
    """The files do not hold what the picture needs: said in `errors`, nothing is written."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# ------------------------------------------------------------------------------------------- the files
def load_document(path, wanted: str, what: str) -> dict:
    """The result a pcbx command wrote into its run folder - or the JSON document the command printed."""
    path = Path(path)
    if not path.is_file():
        raise Refused("not_found", f"{path} is no file - {what}")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Refused("unreadable", f"{path} is not a JSON document: {error}") from None
    if isinstance(document, dict) and "command" in document and isinstance(document.get("result"), dict):
        document = document["result"]
    if not isinstance(document, dict) or wanted not in document:
        raise Refused("not_the_document", f"{path} has no `{wanted}` - {what}")
    return document


def board_beside(document: dict, document_path, given: Optional[str]) -> Path:
    if given:
        path = Path(given)
    else:
        name = document.get("board")
        if not name:
            raise Refused("no_board", "the document names no board - give it with --board")
        path = Path(document_path).parent / str(name)
    if not path.is_file():
        raise Refused("no_board", f"{path} is no file - the board the document was written for, or --board")
    return path


def areas_beside(board_path: Path, given: Optional[str]) -> Dict[str, dict]:
    """{area id: its entry of the areas file}; no file beside the board: {} (the picture reads the board instead)."""
    path = Path(given) if given else board_path.with_name(board_path.stem + ".pcbx_areas.json")
    if not path.is_file():
        if given:
            raise Refused("no_areas", f"{path} is no file - the areas file of the run")
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Refused("unreadable", f"{path} is not a JSON document: {error}") from None
    areas = data.get("areas") if isinstance(data, dict) else None
    return {str(area.get("id")): area for area in areas or [] if isinstance(area, dict)}


def ground_of(points, holes=None):
    """The polygon of an area as a shapely shape; Refused where it is none."""
    from shapely.geometry import Polygon
    try:
        shape = Polygon([tuple(point) for point in points], [[tuple(point) for point in hole] for hole in holes or []])
    except (TypeError, ValueError) as error:
        raise Refused("no_polygon", f"the polygon cannot be read: {error}") from None
    if shape.is_empty or shape.area <= 0.0:
        raise Refused("no_polygon", "the polygon holds no ground")
    return shape


# ------------------------------------------------------------------------------------------- geometry
def spread(wanted: Sequence[float], pitch: float) -> List[float]:
    """Places as near to the wanted ones as the pitch allows, in the same order (least squares, pooled)."""
    order = sorted(range(len(wanted)), key=lambda index: (wanted[index], index))
    blocks: List[List[float]] = []
    for rank, index in enumerate(order):
        blocks.append([wanted[index] - rank * pitch, 1.0])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            total, count = blocks.pop()
            blocks[-1][0] += total
            blocks[-1][1] += count
    out = [0.0] * len(wanted)
    rank = 0
    for total, count in blocks:
        for _ in range(int(count)):
            out[order[rank]] = total / count + rank * pitch
            rank += 1
    return out


def fit(placed: Sequence[float], low: float, high: float) -> List[float]:
    """The places shifted as one into [low, high]; centred there where they are longer than it."""
    if not placed:
        return []
    first, last = min(placed), max(placed)
    if last - first > high - low:
        shift = (low + high) / 2.0 - (first + last) / 2.0
    elif first < low:
        shift = low - first
    elif last > high:
        shift = high - last
    else:
        shift = 0.0
    return [place + shift for place in placed]


def outward(ground, point: Pt) -> Pt:
    """The unit normal of the edge of `ground` nearest to `point`, away from the ground."""
    from shapely.geometry import Point
    best = None
    rings = [list(ground.exterior.coords)] + [list(ring.coords) for ring in ground.interiors]
    for ring in rings:
        for a, b in zip(ring, ring[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length2 = dx * dx + dy * dy
            if length2 <= 0.0:
                continue
            along = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / length2))
            distance = math.hypot(point[0] - a[0] - along * dx, point[1] - a[1] - along * dy)
            if best is None or distance < best[0] - 1e-9:
                best = (distance, dx, dy, math.sqrt(length2))
    if best is None:
        return 0.0, -1.0
    _, dx, dy, length = best
    normal = (dy / length, -dx / length)
    if ground.contains(Point(point[0] + normal[0] * 0.05, point[1] + normal[1] * 0.05)):
        normal = (-normal[0], -normal[1])
    return normal


def side_of(normal: Pt) -> str:
    if abs(normal[0]) >= abs(normal[1]):
        return "E" if normal[0] > 0 else "W"
    return "S" if normal[1] > 0 else "N"


def end_point(board, end: str) -> Optional[Pt]:
    """Where an end of a failing row stands: a pad ('U3.52'), an exit ('exit:F.Cu@x,y') or a track end."""
    text = str(end)
    for pattern in (END_EXIT, END_TRACK):
        match = pattern.match(text)
        if match:
            return float(match.group("x")), float(match.group("y"))
    try:
        return tuple(board.pad(text).pos)
    except Exception:
        return None


def end_said(end: str) -> str:
    match = END_EXIT.match(str(end))
    if match:
        return f"its exit at ({float(match.group('x')):.2f}, {float(match.group('y')):.2f})"
    return str(end)


def cut_of(row: dict) -> dict:
    """The cut of a failing or open row: the proof says `cut`, the board job's closure says it on the row."""
    cut = row.get("cut")
    if isinstance(cut, dict):
        return cut
    return {"at": row.get("at"), "room_mm": row.get("room_mm"), "needed_mm": row.get("needed_mm"),
            "layer": row.get("layer"), "between": list(row.get("hemmed_by") or [])[:2]}


def row_said(row: dict) -> str:
    """One line for a failing or open row: net, ends, reason, and the room at its cut where the document has it."""
    ends = " - ".join(end_said(end) for end in row.get("ends") or [])
    text = f"{row.get('net') or '?'}:  {ends}  |  {str(row.get('reason') or 'open').replace('_', ' ')}"
    cut = cut_of(row)
    if isinstance(cut.get("room_mm"), (int, float)) and isinstance(cut.get("needed_mm"), (int, float)):
        text += f"  |  {cut['room_mm']:.2f} mm where {cut['needed_mm']:.2f} mm are needed"
        between = [str(name).replace("part:", "part ").replace("net:", "net ") for name in cut.get("between") or []]
        if between:
            text += " between " + " and ".join(between)
    return text


def ascii_only(text: str) -> str:
    return "".join(letter if 32 <= ord(letter) < 127 else "?" for letter in str(text))


# ------------------------------------------------------------------------------------------- drawing
def colours():
    from pcbx import report
    return report


def font(size: float):
    from PIL import ImageFont
    size = max(int(round(size)), 8)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                                   # older Pillow: the fixed bitmap font
        return ImageFont.load_default()


def mix(colour, other, share: float):
    return tuple(int(round(a * (1.0 - share) + b * share)) for a, b in zip(colour, other))


def rings_of(shape) -> List[Tuple[list, List[list]]]:
    if shape is None or shape.is_empty:
        return []
    if shape.geom_type == "Polygon":
        return [(list(shape.exterior.coords), [list(ring.coords) for ring in shape.interiors])]
    out = []
    for part in getattr(shape, "geoms", []):
        out.extend(rings_of(part))
    return out


class Panel:
    """The drawing in board millimetres, twice as fine as the picture; text is laid on the finished sheet."""

    def __init__(self, x0: float, y0: float, scale: float, width: int, height: int, top: int, left: int = 0):
        from PIL import Image, ImageDraw
        palette = colours()
        self.x0, self.y0, self.scale = x0, y0, scale
        self.width, self.height, self.top, self.left = width, height, top, left
        self.s = scale * SUPERSAMPLE
        self.image = Image.new("RGB", (width * SUPERSAMPLE, height * SUPERSAMPLE), palette.BACKGROUND)
        self.draw = ImageDraw.Draw(self.image, "RGBA")

    def at(self, point) -> Pt:                          # a place of the board on the fine panel
        return (point[0] - self.x0) * self.s, (point[1] - self.y0) * self.s

    def final(self, point) -> Pt:                       # the same place in the finished picture
        return self.left + (point[0] - self.x0) * self.scale, self.top + (point[1] - self.y0) * self.scale

    def fine(self, pixel) -> Pt:                        # a pixel of the finished picture on the fine panel
        return (pixel[0] - self.left) * SUPERSAMPLE, (pixel[1] - self.top) * SUPERSAMPLE

    def polygon(self, shape, fill=None, line=None, width: float = 1.0, dash: Optional[Tuple[float, float]] = None):
        for exterior, holes in rings_of(shape):
            if len(exterior) < 3:
                continue
            points = [self.at(point) for point in exterior]
            if fill is not None:
                if holes:                               # a fill with holes: laid as a mask, the holes left open
                    self._fill_with_holes(points, [[self.at(point) for point in hole] for hole in holes], fill)
                else:
                    self.draw.polygon(points, fill=fill)
            if line is not None:
                for ring in [points] + [[self.at(point) for point in hole] for hole in holes]:
                    self.stroke(ring + [ring[0]], line, width, dash)

    def _fill_with_holes(self, points, holes, fill):
        from PIL import Image, ImageDraw
        mask = Image.new("L", self.image.size, 0)
        mask_draw = ImageDraw.Draw(mask)
        alpha = fill[3] if len(fill) > 3 else 255
        mask_draw.polygon(points, fill=alpha)
        for hole in holes:
            if len(hole) >= 3:
                mask_draw.polygon(hole, fill=0)
        self.image.paste(tuple(fill[:3]), (0, 0), mask)

    def stroke(self, points, colour, width: float = 1.0, dash: Optional[Tuple[float, float]] = None):
        """A line through fine-panel pixels; `width` and `dash` (on, off) in pixels of the finished picture."""
        pixels = max(int(round(width * SUPERSAMPLE)), 1)
        if dash is None:
            self.draw.line(points, fill=colour, width=pixels, joint="curve")
            return
        on, off = dash[0] * SUPERSAMPLE, dash[1] * SUPERSAMPLE
        phase, drawing = 0.0, True
        for a, b in zip(points, points[1:]):
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            if length <= 0.0:
                continue
            ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
            done = 0.0
            while done < length - 1e-9:
                step = min((on if drawing else off) - phase, length - done)
                if drawing:
                    self.draw.line([(a[0] + ux * done, a[1] + uy * done),
                                    (a[0] + ux * (done + step), a[1] + uy * (done + step))], fill=colour, width=pixels)
                done += step
                phase += step
                if phase >= (on if drawing else off) - 1e-9:
                    phase, drawing = 0.0, not drawing

    def line(self, points_mm, colour, width: float = 1.0, dash=None):
        self.stroke([self.at(point) for point in points_mm], colour, width, dash)

    def dot(self, centre_mm, radius_px: float, fill, outline=None, outline_px: float = 0.0):
        cx, cy = self.at(centre_mm)
        r = radius_px * SUPERSAMPLE
        if outline is not None and outline_px > 0.0:
            edge = outline_px * SUPERSAMPLE
            self.draw.ellipse((cx - r - edge, cy - r - edge, cx + r + edge, cy + r + edge), fill=outline)
        self.draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)

    def ring(self, centre_mm, radius_px: float, colour, width: float = 2.0):
        cx, cy = self.at(centre_mm)
        r = radius_px * SUPERSAMPLE
        self.draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=colour, width=max(int(round(width * SUPERSAMPLE)), 1))

    def disc(self, centre_mm, radius_mm: float, fill):
        cx, cy = self.at(centre_mm)
        r = max(radius_mm * self.s, 1.0)
        self.draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)

    def track(self, track, colour):
        points = [self.at(point) for point in track.points]
        width = max(int(round(track.width * self.s)), 1)
        self.draw.line(points, fill=colour, width=width)
        if width >= 3:                                  # round ends, as copper has them
            r = width / 2.0
            for cx, cy in (points[0], points[-1]):
                self.draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=colour)

    def finished(self):
        from PIL import Image
        return self.image.resize((self.width, self.height), Image.LANCZOS)


class Words:
    """Text on the finished sheet: straight, or turned to stand along a pin of the top or bottom edge."""

    def __init__(self, sheet):
        from PIL import ImageDraw
        self.sheet = sheet
        self.draw = ImageDraw.Draw(sheet)
        self.halo = colours().BACKGROUND

    def length(self, text: str, face) -> float:
        return float(self.draw.textlength(text, font=face))

    def put(self, at, text: str, face, fill, anchor: str = "la", halo: int = 0, plate: bool = False):
        at = (round(at[0]), round(at[1]))
        if plate:
            left, top, right, bottom = self.draw.textbbox(at, text, font=face, anchor=anchor)
            self.draw.rectangle((left - 4, top - 3, right + 4, bottom + 3), fill=self.halo)
        self.draw.text(at, text, font=face, fill=fill, anchor=anchor, stroke_width=halo, stroke_fill=self.halo if halo else None)

    def turned(self, at, text: str, face, fill, upward: bool, halo: int = 2, plate: bool = False):
        """The text along the vertical through `at`: upward it starts at `at` and reads up, else it reads down."""
        from PIL import Image, ImageDraw
        left, top, right, bottom = self.draw.textbbox((0, 0), text, font=face, stroke_width=halo)
        width, height = right - left + (10 if plate else 2), bottom - top + (8 if plate else 2)
        tile = Image.new("RGBA", (width, height), tuple(self.halo) + (255,) if plate else (0, 0, 0, 0))
        ImageDraw.Draw(tile).text(((5 if plate else 1) - left, (4 if plate else 1) - top), text, font=face,
                                  fill=tuple(fill) + (255,), stroke_width=halo, stroke_fill=tuple(self.halo) + (255,))
        tile = tile.rotate(90 if upward else 270, expand=True)
        x = int(round(at[0] - tile.size[0] / 2.0))
        y = int(round(at[1] - tile.size[1])) if upward else int(round(at[1]))
        self.sheet.paste(tile, (x, y), tile)

    def wrapped(self, text: str, face, room: float) -> List[str]:
        lines, line = [], ""
        for word in text.split(" "):
            trial = word if not line else line + " " + word
            if not line or self.length(trial, face) <= room:
                line = trial
            else:
                lines.append(line)
                line = word
        return lines + [line] if line else lines

    def clipped(self, text: str, face, room: float) -> str:
        if self.length(text, face) <= room:
            return text
        while len(text) > 4 and self.length(text + " ...", face) > room:
            text = text[:-1]
        return text.rstrip() + " ..."


def layer_colour(board, layer: str):
    palette = colours()
    index = board.copper_layers.index(layer) if layer in board.copper_layers else 0
    return palette.LAYER_COLOURS.get(layer) or palette.SPARE_COLOURS[index % len(palette.SPARE_COLOURS)]


def courtyard_of(footprint):
    try:
        shape = footprint.courtyard()
    except Exception:
        return None
    return None if shape is None or shape.is_empty else shape


def draw_board(panel: Panel, board, bright_tracks, bright_vias, bright_refs, dashed_refs, dim: float, fills: bool):
    """The board on the panel, back to front: the copper named bright in its layer's colour, the rest dimmed."""
    palette = colours()
    outline = board.outline
    if outline is not None:
        panel.polygon(outline, fill=palette.BOARD_FILL)
    layers = list(reversed(board.copper_layers))
    if fills:
        for layer in layers:
            tint = mix(layer_colour(board, layer), palette.BOARD_FILL, 0.86)
            for zone in board.copper_zones:
                if layer not in zone.layers:
                    continue
                for ring in zone.fill_rings(layer):
                    if len(ring) >= 3:
                        panel.draw.polygon([panel.at(point) for point in ring], fill=tint)
    sides = {board.copper_layers[0]: "F", board.copper_layers[-1]: "B"}
    for footprint in board.footprints:
        if footprint.ref in bright_refs or footprint.ref in dashed_refs:
            continue
        shape = courtyard_of(footprint)
        if shape is not None:
            panel.polygon(shape, line=palette.COURTYARD, width=0.6)
    for layer in layers:
        colour = layer_colour(board, layer)
        low = mix(colour, palette.BOARD_FILL, dim)
        for track in board.tracks:
            if track.layer == layer and id(track) not in bright_tracks:
                panel.track(track, low)
        for footprint in board.footprints:
            lit = footprint.ref in bright_refs or footprint.ref in dashed_refs
            shade = mix(colour, (255, 255, 255), 0.35) if lit else mix(mix(colour, (255, 255, 255), 0.35), palette.BOARD_FILL, dim)
            for pad in footprint.pads:
                if not pad.on_layer(layer):
                    continue
                try:
                    panel.polygon(pad.polygon(layer), fill=shade)
                except Exception:
                    continue
        for track in board.tracks:
            if track.layer == layer and id(track) in bright_tracks:
                panel.track(track, colour)
    for via in board.vias:
        lit = id(via) in bright_vias
        panel.disc(via.pos, via.size / 2.0, palette.VIA if lit else mix(palette.VIA, palette.BOARD_FILL, dim))
    for hole in board.holes():
        panel.disc((hole.x, hole.y), hole.diameter / 2.0, palette.HOLE)
    for footprint in board.footprints:
        shape = courtyard_of(footprint)
        if shape is None:
            continue
        if footprint.ref in dashed_refs:
            panel.polygon(shape, line=GUEST, width=1.4, dash=(7.0, 4.0))
        elif footprint.ref in bright_refs:
            back = sides.get(board.copper_layers[-1]) == footprint.side and len(board.copper_layers) > 1
            panel.polygon(shape, line=mix(OWN, palette.BOARD_FILL, 0.35) if back else OWN, width=1.2,
                          dash=(5.0, 3.0) if back else None)
    if outline is not None:
        panel.polygon(outline, line=palette.OUTLINE, width=1.5)


def place_pins(panel: Panel, ground, pins: List[dict], words: Words, face, unit: float, stub: float, room,
               aside: float = 0.0) -> None:
    """Every pin gets its side, the tip of its stub and the place of its label (pixels of the finished picture).
    `aside`: the label stands that far beside the pin's axis - on a board the copper that meets the pin runs there."""
    left, top = panel.final((ground.bounds[0], ground.bounds[1]))
    right, bottom = panel.final((ground.bounds[2], ground.bounds[3]))
    gap = 8.0 * unit
    pitch = (face.size if hasattr(face, "size") else 11) + 6.0 * unit
    by_side: Dict[str, List[dict]] = {"N": [], "E": [], "S": [], "W": []}
    for pin in pins:
        normal = outward(ground, pin["at"])
        pin["side"] = side_of(normal)
        px = panel.final(pin["at"])
        pin["px"] = [round(px[0], 1), round(px[1], 1)]
        pin["tip"] = (px[0] + normal[0] * stub * 0.6, px[1] + normal[1] * stub * 0.6)
        by_side[pin["side"]].append(pin)
    x_low, y_low, x_high, y_high = room
    for side, group in by_side.items():
        if not group:
            continue
        upright = side in "EW"
        wanted = [pin["px"][1 if upright else 0] for pin in group]
        low, high = (y_low, y_high) if upright else (x_low, x_high)
        placed = fit(spread(wanted, pitch), low + pitch / 2.0, high - pitch / 2.0)
        for pin, along in zip(group, placed):
            if side == "E":
                pin["elbow"], pin["label"] = (right + stub, along), (right + stub + gap, along - aside)
            elif side == "W":
                pin["elbow"], pin["label"] = (left - stub, along), (left - stub - gap, along - aside)
            elif side == "N":
                pin["elbow"], pin["label"] = (along, top - stub), (along - aside, top - stub - gap)
            else:
                pin["elbow"], pin["label"] = (along, bottom + stub), (along - aside, bottom + stub + gap)


def draw_pins(panel: Panel, pins: List[dict], unit: float, bar: float = 5.0) -> None:
    palette = colours()
    for pin in pins:
        colour = PIN_OK if pin["ok"] else PIN_BAD
        start = panel.fine(pin["px"])
        panel.stroke([panel.fine(pin["tip"]), panel.fine(pin["elbow"])], mix(colour, palette.BACKGROUND, 0.3), 1.4 * unit)
        panel.stroke([start, panel.fine(pin["tip"])], colour, bar * unit)
    for pin in pins:
        colour = PIN_OK if pin["ok"] else PIN_BAD
        panel.dot(pin["at"], (bar + 1.5) * unit, colour, outline=palette.BACKGROUND, outline_px=1.5 * unit)


def label_pins(words: Words, pins: List[dict], face, many_layers: bool, plate: bool = False) -> None:
    """The net of every pin beside it; `plate`: on a dark plate, where the board's copper runs under the words."""
    palette = colours()
    for pin in pins:
        text = pin_text(pin, many_layers)
        fill = palette.TEXT if pin["ok"] else PIN_BAD
        if pin["side"] == "E":
            words.put(pin["label"], text, face, fill, anchor="lm", halo=0 if plate else 2, plate=plate)
        elif pin["side"] == "W":
            words.put(pin["label"], text, face, fill, anchor="rm", halo=0 if plate else 2, plate=plate)
        else:
            words.turned(pin["label"], text, face, fill, upward=pin["side"] == "N", halo=0 if plate else 2, plate=plate)


def pin_text(pin: dict, many_layers: bool) -> str:
    text = ascii_only(pin["net"])
    if many_layers and pin.get("layer"):
        text += f" ({pin['layer']})"
    return text if pin["ok"] else text + " - not met"


def pins_of(rows: Sequence[dict]) -> List[dict]:
    """The pins of a proof (`pins`: at) or the exits of a proof or of a join (`exits`: pin), read alike."""
    out = []
    for row in rows or []:
        at = row.get("at") if row.get("at") is not None else row.get("pin")
        if not isinstance(at, (list, tuple)) or len(at) != 2:
            continue
        out.append({"net": str(row.get("net") or ""), "at": (float(at[0]), float(at[1])), "layer": row.get("layer"),
                    "ok": bool(row.get("ok", True)), "area": row.get("area")})
    return out


def marks_of(board, rows: Sequence[dict]) -> List[dict]:
    """A failing or open row for the drawing: its two ends where they can be found, and where its number stands."""
    marks = []
    for number, row in enumerate(rows or [], start=1):
        ends = [end_point(board, end) for end in row.get("ends") or []]
        ends = [end for end in ends if end is not None]
        at = cut_of(row).get("at")
        if isinstance(at, (list, tuple)) and len(at) == 2:
            where, cut = (float(at[0]), float(at[1])), True
        elif len(ends) >= 2:
            where, cut = ((ends[0][0] + ends[1][0]) / 2.0, (ends[0][1] + ends[1][1]) / 2.0), False
        elif ends:
            where, cut = ends[0], False
        else:
            where, cut = None, False
        marks.append({"number": number, "ends": ends, "at": where, "cut": cut, "said": row_said(row)})
    return marks


def draw_marks(panel: Panel, marks: List[dict], unit: float) -> List[dict]:
    """Dashed lines between the ends, a ring on each end; -> the numbered discs (rows at one place share a disc)."""
    for mark in marks:
        if len(mark["ends"]) >= 2:
            panel.line(mark["ends"][:2], CASING, 6.0 * unit)
    for mark in marks:
        if len(mark["ends"]) >= 2:
            panel.line(mark["ends"][:2], FAIL, 2.6 * unit, dash=(10.0 * unit, 6.0 * unit))
        for end in mark["ends"]:
            panel.dot(end, 4.5 * unit, FAIL, outline=CASING, outline_px=2.0 * unit)
    discs: List[dict] = []
    for mark in marks:
        if mark["at"] is None:
            continue
        for disc in discs:
            if math.hypot(disc["at"][0] - mark["at"][0], disc["at"][1] - mark["at"][1]) * panel.scale < 20.0 * unit:
                disc["numbers"].append(mark["number"])
                break
        else:
            discs.append({"at": mark["at"], "numbers": [mark["number"]]})
    return discs


def label_marks(panel: Panel, words: Words, discs: List[dict], face, unit: float) -> None:
    from PIL import ImageDraw
    draw = ImageDraw.Draw(words.sheet)
    for disc in discs:
        text = ",".join(str(number) for number in disc["numbers"])
        cx, cy = panel.final(disc["at"])
        half_w = max(words.length(text, face) / 2.0 + 7.0 * unit, 13.0 * unit)
        half_h = 13.0 * unit
        draw.rounded_rectangle((cx - half_w, cy - half_h, cx + half_w, cy + half_h), radius=half_h, fill=MARK,
                               outline=colours().BACKGROUND, width=max(int(round(1.5 * unit)), 1))
        words.put((cx, cy), text, face, MARK_TEXT, anchor="mm")


def key_row(words: Words, x: float, y: float, items: List[Tuple[str, tuple, str]], face, unit: float, width: float) -> float:
    """The key under the picture: a mark and its meaning, left to right, wrapped; -> the y below it."""
    from PIL import ImageDraw
    draw = ImageDraw.Draw(words.sheet)
    palette = colours()
    line = (face.size if hasattr(face, "size") else 11) + 12.0 * unit
    start = x
    for kind, colour, text in items:
        needed = 34.0 * unit + words.length(text, face) + 30.0 * unit
        if x + needed > width and x > start:
            x, y = start, y + line
        middle = y + line / 2.0
        if kind == "pin":
            draw.ellipse((x + 4 * unit, middle - 7 * unit, x + 18 * unit, middle + 7 * unit), fill=colour)
        elif kind == "swatch":
            draw.rectangle((x + 2 * unit, middle - 4 * unit, x + 22 * unit, middle + 4 * unit), fill=colour)
        elif kind == "box":
            draw.rectangle((x + 2 * unit, middle - 8 * unit, x + 22 * unit, middle + 8 * unit), outline=colour,
                           width=max(int(round(2 * unit)), 1))
        elif kind == "dash":
            for offset in (0.0, 9.0, 18.0):
                draw.line((x + (1 + offset) * unit, middle, x + (7 + offset) * unit, middle), fill=colour,
                          width=max(int(round(3 * unit)), 1))
        elif kind == "mark":
            draw.ellipse((x + 2 * unit, middle - 10 * unit, x + 22 * unit, middle + 10 * unit), fill=colour)
        words.put((x + 32.0 * unit, middle), text, face, palette.SUBTEXT, anchor="lm")
        x += needed
    return y + line


def said_rows(words: Words, x: float, y: float, rows: List[Tuple[tuple, str, str]], face, unit: float, width: float,
              right_tags: bool = False) -> float:
    """Rows of a tag and what is said of it, the saying wrapped under itself; -> the y below them."""
    palette = colours()
    if not rows:
        return y
    step = (face.size if hasattr(face, "size") else 11) + 8.0 * unit
    column = max([words.length(tag, face) for _, tag, _ in rows] + [20.0 * unit]) + 16.0 * unit
    for colour, tag, text in rows:
        y += 4.0 * unit
        if right_tags:
            words.put((x + column - 14.0 * unit, y), tag, face, colour, anchor="ra")
        else:
            words.put((x, y), tag, face, colour)
        for line in words.wrapped(text, face, max(width - x - column, 120.0 * unit)):
            words.put((x + column, y), line, face, palette.TEXT)
            y += step
    return y


def finish(sheet, png_path) -> dict:
    png_path = Path(png_path)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(png_path, format="PNG", optimize=False)
    return {"picture": str(png_path), "size_px": [sheet.size[0], sheet.size[1]],
            "sha256": hashlib.sha256(png_path.read_bytes()).hexdigest()}


def inside_copper(board, ground):
    """The tracks and vias that lie on the ground of an area (both ends of a track on it)."""
    from shapely.geometry import Point
    from shapely.prepared import prep
    held = prep(ground.buffer(0.02))
    tracks = [track for track in board.tracks if held.contains(Point(track.start)) and held.contains(Point(track.end))]
    vias = [via for via in board.vias if held.contains(Point(via.pos))]
    return tracks, vias


def parts_on(board, ground, guests) -> List[str]:
    """No areas file: the parts whose place lies on the ground are the area's, but for its guests."""
    from shapely.geometry import Point
    return sorted({footprint.ref for footprint in board.footprints
                   if ground.contains(Point(footprint.x, footprint.y)) and footprint.ref not in guests})


# ------------------------------------------------------------------------------------------- one area
def area_picture(document: dict, board, entry: Optional[dict], png_path, width: int = WIDTH, title: Optional[str] = None) -> dict:
    """An area as the proof left it: `document` is the proof's result, `entry` the area's entry of the areas file."""
    from PIL import Image
    palette = colours()
    unit = width / float(WIDTH)
    ground = ground_of(document.get("polygon") or [], document.get("holes"))
    proven = document.get("state") == "proven"
    pins = pins_of(document.get("pins") or document.get("exits"))
    guests = sorted({str(guest.get("ref")) for guest in document.get("guests") or [] if isinstance(guest, dict)})
    known = {footprint.ref for footprint in board.footprints}
    if entry is not None and entry.get("parts") is not None:
        own = sorted(str(ref) for ref in entry.get("parts") or [] if str(ref) in known)
    else:
        own = [ref for ref in parts_on(board, ground, set(guests))]
    guests = [ref for ref in guests if ref in known and ref not in own]
    tracks, vias = inside_copper(board, ground)
    failing = [row for row in document.get("failing") or [] if isinstance(row, dict)]
    marks = marks_of(board, failing)

    title_face, text_face, small_face = font(30 * unit), font(22 * unit), font(19 * unit)
    probe = Words(Image.new("RGB", (8, 8)))
    many_layers = len({pin["layer"] for pin in pins if pin.get("layer")}) > 1
    stub = 30.0 * unit
    longest = {"N": 0.0, "E": 0.0, "S": 0.0, "W": 0.0}
    for pin in pins:
        side = side_of(outward(ground, pin["at"]))
        longest[side] = max(longest[side], probe.length(pin_text(pin, many_layers), text_face))
    pad = 26.0 * unit
    margin = {side: max(stub + 8.0 * unit + length + pad, 70.0 * unit) for side, length in longest.items()}
    x0, y0, x1, y1 = ground.bounds
    scale = (width - margin["W"] - margin["E"]) / max(x1 - x0, 0.1)
    body_h = (y1 - y0) * scale
    limit = MAX_PANEL * unit - margin["N"] - margin["S"]
    if body_h > limit:
        scale *= limit / body_h
    panel_h = int(math.ceil((y1 - y0) * scale + margin["N"] + margin["S"]))
    side_room = (width - (x1 - x0) * scale - margin["W"] - margin["E"]) / 2.0     # a tall area: centred
    head = int(round(98 * unit))
    panel = Panel(x0 - (margin["W"] + side_room) / scale, y0 - margin["N"] / scale, scale, width, panel_h, head)

    lit_tracks = {id(track) for track in tracks}
    lit_vias = {id(via) for via in vias}
    draw_board(panel, board, lit_tracks, lit_vias, set(own), set(guests), dim=0.66, fills=True)
    panel.polygon(ground, fill=BODY_TINT if proven else OPEN_TINT)
    edge = EDGE_PROVEN if proven else EDGE_OPEN
    panel.polygon(ground, line=edge, width=3.5 * unit, dash=None if proven else (16.0 * unit, 9.0 * unit))
    discs = draw_marks(panel, marks, unit)
    place_pins(panel, ground, pins, probe, text_face, unit, stub,
               (pad / 2.0, head + pad / 2.0, width - pad / 2.0, head + panel_h - pad / 2.0))
    draw_pins(panel, pins, unit, bar=6.0)

    legend_h = int(round((3 * 36 + 26 + len(marks) * 62) * unit))                 # room to write in; cut to what is used
    sheet = Image.new("RGB", (width, head + panel_h + legend_h), palette.BACKGROUND)
    sheet.paste(panel.finished(), (0, head))
    words = Words(sheet)
    for ref in own + guests:
        shape = courtyard_of(board.fp(ref))
        if shape is not None:
            centre = shape.centroid
            words.put(panel.final((centre.x, centre.y)), ascii_only(ref), small_face,
                      GUEST if ref in guests else palette.TEXT, anchor="mm", halo=2)
    label_pins(words, pins, text_face, many_layers)
    label_marks(panel, words, discs, small_face, unit)

    name = Path(str(document.get("board") or getattr(board, "path", "") or "board")).stem
    area_id = str(document.get("area") or (entry or {}).get("id") or "?")
    not_met = sum(1 for pin in pins if not pin["ok"])
    nets = document.get("nets") if isinstance(document.get("nets"), dict) else {}
    count = document.get("router_count") if isinstance(document.get("router_count"), dict) else {}
    guests_said = f" and {len(guests)} guest{'s' if len(guests) != 1 else ''}" if guests else ""
    if proven:
        first = f"Area {area_id} of {name}: PROVEN - the board-level job takes it for one giant IC"
        second = (f"{len(own)} parts{guests_said}, {nets.get('laid', '?')} nets laid inside it with {len(tracks)} track pieces "
                  f"and {len(vias)} vias, {len(pins)} exits on the edge: its pins")
    else:
        first = f"Area {area_id} of {name}: NOT PROVEN - it stays open ground for the board-level job"
        second = (f"{len(failing)} of {count.get('connections', '?')} connections fail, {not_met} of {len(pins)} exits are not met; "
                  f"{len(own)} parts{guests_said}, {len(tracks)} track pieces and {len(vias)} vias laid inside it")
    errors = (document.get("drc") or {}).get("errors") if isinstance(document.get("drc"), dict) else None
    if proven and isinstance(errors, list) and len(errors) == 2:
        second += f"; KiCad's DRC errors before and after: {errors[0]} and {errors[1]}"
    first = ascii_only(title) if title else first
    words.put((pad / 2.0, 14 * unit), words.clipped(first, title_face, width - pad), title_face, palette.TEXT)
    words.put((pad / 2.0, 58 * unit), words.clipped(second, text_face, width - pad), text_face, palette.SUBTEXT)

    items: List[Tuple[str, tuple, str]] = [("pin", PIN_OK, "an exit on the edge, met: a pin of the giant IC")]
    if not_met:
        items.append(("pin", PIN_BAD, "an exit that is not met"))
    for layer in board.copper_layers:
        if any(track.layer == layer for track in tracks):
            items.append(("swatch", layer_colour(board, layer), f"copper laid inside, {layer}"))
    if vias:
        items.append(("pin", palette.VIA, "via"))
    items.append(("box", OWN, "a part of the area"))
    if guests:
        items.append(("dash", GUEST, "a guest: it stands on the area's ground and is not its part"))
    if failing:
        items.append(("dash", FAIL, "a failing connection, end to end"))
        items.append(("mark", MARK, "where it is hemmed (its cut), else its middle"))
    y = key_row(words, pad / 2.0, head + panel_h + 8 * unit, items, small_face, unit, width - pad / 2.0)
    y = said_rows(words, pad / 2.0, y, [(MARK, str(mark["number"]), ascii_only(mark["said"])) for mark in marks], small_face,
                  unit, width - pad / 2.0, right_tags=True)
    sheet = sheet.crop((0, 0, width, min(sheet.size[1], int(math.ceil(y + 14 * unit)))))

    result = finish(sheet, png_path)
    result.update({
        "area": area_id, "state": document.get("state"), "board": Path(str(getattr(board, "path", "") or name)).name,
        "view_mm": [round(panel.x0, 4), round(panel.y0, 4), round(panel.x0 + width / scale, 4), round(panel.y0 + panel_h / scale, 4)],
        "px_per_mm": round(scale, 4), "panel_top_px": head,
        "drawn": {"parts": len(own), "guests": len(guests), "tracks": len(tracks), "vias": len(vias), "pins": len(pins),
                  "pins_not_met": not_met, "failing": len(marks),
                  "failing_with_both_ends": sum(1 for mark in marks if len(mark["ends"]) >= 2),
                  "cuts": sum(1 for mark in marks if mark["cut"])},
        "parts": own, "guests": guests,
        "pins": [{"net": pin["net"], "layer": pin.get("layer"), "at": [pin["at"][0], pin["at"][1]], "ok": pin["ok"],
                  "side": pin["side"], "px": pin["px"]} for pin in pins],
        "marks": [{"number": mark["number"], "at": list(mark["at"]) if mark["at"] else None,
                   "px": [round(value, 1) for value in panel.final(mark["at"])] if mark["at"] else None,
                   "said": mark["said"]} for mark in marks],
        "said": [first, second],
    })
    return result


# ------------------------------------------------------------------------------------------- the board, joined
def ways_from_pins(board, pins: List[dict], grounds: Dict[str, object]):
    """The copper that meets a pin outside its area, walked end to end as far as the first pad.

    A way starts with every track of the pin's net that passes the pin and is not the area's own (both ends on its
    ground): the stub of an exit may reach a hair beyond the edge, and the board's copper starts where it ends."""
    from shapely.geometry import LineString, Point
    from shapely.prepared import prep

    def key(point) -> Pt:
        return round(point[0], 3), round(point[1], 3)

    held = {area: prep(ground.buffer(0.02)) for area, ground in grounds.items()}
    tracks_of: Dict[str, list] = {}
    for track in board.tracks:
        tracks_of.setdefault(track.net, []).append(track)
    vias_of: Dict[str, list] = {}
    for via in board.vias:
        vias_of.setdefault(via.net, []).append(via)
    pads_of: Dict[str, list] = {}
    found_tracks, found_vias = {}, {}
    for pin in pins:
        net, own = pin["net"], held.get(pin.get("area"))
        ends: Dict[tuple, list] = {}
        for track in tracks_of.get(net, []):
            for point in (track.start, track.end):
                ends.setdefault((track.layer, key(point)), []).append(track)
        vias_at = {key(via.pos): via for via in vias_of.get(net, [])}
        if net not in pads_of:
            pads_of[net] = list(board.pads(net))

        def of_the_area(track) -> bool:
            return own is not None and own.contains(Point(track.start)) and own.contains(Point(track.end))

        def on_a_pad(layer: str, point: Pt) -> bool:
            spot = Point(point)
            return any(pad.on_layer(layer) and pad.polygon(layer).buffer(0.01).contains(spot) for pad in pads_of[net])

        layers = [pin["layer"]] if pin.get("layer") else list(board.copper_layers)
        spot = Point(pin["at"])
        queue, seen = [], set()
        for track in tracks_of.get(net, []):
            if track.layer not in layers or of_the_area(track) or LineString(track.points).distance(spot) > 0.02:
                continue
            found_tracks[id(track)] = track
            for point in (track.start, track.end):
                if own is not None and own.contains(Point(point)) and Point(point).distance(spot) > 0.02:
                    continue                            # the end on the area's ground: the way goes the other way
                place = (track.layer, key(point))
                if place not in seen and not on_a_pad(track.layer, point):
                    seen.add(place)
                    queue.append(place)
        while queue:
            layer, point = queue.pop()
            for track in ends.get((layer, point), []):
                if of_the_area(track):
                    continue                            # the copper the area holds: not a way out of it
                found_tracks[id(track)] = track
                other = key(track.end) if key(track.start) == point else key(track.start)
                if (layer, other) in seen or on_a_pad(layer, other):
                    continue                            # walked already, or the way ends on a pad
                seen.add((layer, other))
                queue.append((layer, other))
            via = vias_at.get(point)
            if via is not None:
                found_vias[id(via)] = via
                for other_layer in via.layers:
                    if (other_layer, point) not in seen:
                        seen.add((other_layer, point))
                        queue.append((other_layer, point))
    return found_tracks, found_vias


def tag_place(words: Words, face, text: str, box, pins: List[dict], unit: float, top_limit: float, taken: List[tuple]):
    """Where the name of an area stands: over its top left corner, under its bottom left one where pins or another
    name stand in the way, in its middle where both are taken. -> (at, anchor); the place is added to `taken`."""
    left, top, right, bottom = box
    length = words.length(text, face)
    height = (face.size if hasattr(face, "size") else 11) + 8.0 * unit

    def pins_there(side: str) -> bool:
        return any(pin["side"] == side and left - 12.0 * unit <= pin["label"][0] <= left + length + 12.0 * unit for pin in pins)

    places = []
    if top - 34.0 * unit >= top_limit and not pins_there("N"):
        places.append(((left, top - 9.0 * unit), "ls", (left, top - 9.0 * unit - height, left + length, top - 9.0 * unit)))
    if not pins_there("S"):
        places.append(((left, bottom + 9.0 * unit), "la", (left, bottom + 9.0 * unit, left + length, bottom + 9.0 * unit + height)))
    middle = ((left + right) / 2.0, (top + bottom) / 2.0)
    places.append((middle, "mm", (middle[0] - length / 2.0, middle[1] - height / 2.0, middle[0] + length / 2.0, middle[1] + height / 2.0)))
    for at, anchor, plate in places:
        if not any(plate[0] < other[2] and other[0] < plate[2] and plate[1] < other[3] and other[1] < plate[3] for other in taken):
            taken.append(plate)
            return at, anchor
    taken.append(places[0][2])
    return places[0][0], places[0][1]


def join_picture(document: dict, board, entries: Dict[str, dict], png_path, width: int = WIDTH, title: Optional[str] = None) -> dict:
    """The board as the board-level job left it: `document` is the join's result, `entries` the areas file."""
    from PIL import Image
    palette = colours()
    unit = width / float(WIDTH)
    rows = [row for row in document.get("areas") or [] if isinstance(row, dict)]
    grounds: Dict[str, object] = {}
    warnings: List[str] = []
    for row in rows:
        entry = entries.get(str(row.get("id")))
        if entry is None or not entry.get("polygon"):
            warnings.append(f"area {row.get('id')} has no polygon in the areas file: it is not drawn")
            continue
        grounds[str(row.get("id"))] = ground_of(entry["polygon"], entry.get("holes"))
    giants = [str(row.get("id")) for row in rows if row.get("giant") and str(row.get("id")) in grounds]
    others = [str(row.get("id")) for row in rows if not row.get("giant") and str(row.get("id")) in grounds]
    pins = [pin for pin in pins_of(document.get("exits")) if pin.get("area") in giants]
    closure = document.get("closure") if isinstance(document.get("closure"), dict) else {}
    open_rows = [row for row in closure.get("open") or [] if isinstance(row, dict)]
    marks = marks_of(board, open_rows)
    way_tracks, way_vias = ways_from_pins(board, pins, {area: grounds[area] for area in giants})

    title_face, text_face, small_face = font(30 * unit), font(22 * unit), font(19 * unit)
    pad = 26.0 * unit
    x0, y0, x1, y1 = board.bounds()
    for ground in grounds.values():                     # an area off the board's outline is in the picture all the same
        x0, y0 = min(x0, ground.bounds[0]), min(y0, ground.bounds[1])
        x1, y1 = max(x1, ground.bounds[2]), max(y1, ground.bounds[3])
    rim = 2.0
    x0, y0, x1, y1 = x0 - rim, y0 - rim, x1 + rim, y1 + rim
    scale = width / max(x1 - x0, 1.0)
    if (y1 - y0) * scale > MAX_PANEL * unit:
        scale = MAX_PANEL * unit / (y1 - y0)
    panel_h = int(math.ceil((y1 - y0) * scale))
    head = int(round(98 * unit))
    beside = width - (x1 - x0) * scale >= 640.0 * unit                           # a tall board: the words stand beside it
    panel_w = int(math.ceil((x1 - x0) * scale)) if beside else width
    panel = Panel(x0 - (panel_w / scale - (x1 - x0)) / 2.0, y0, scale, panel_w, panel_h, head)

    held_tracks, held_vias, held_refs = set(), set(), set()
    known = {footprint.ref for footprint in board.footprints}
    for area in giants:
        tracks, vias = inside_copper(board, grounds[area])
        held_tracks.update(id(track) for track in tracks)
        held_vias.update(id(via) for via in vias)
        parts = entries[area].get("parts")
        held_refs.update(str(ref) for ref in (parts if parts is not None else parts_on(board, grounds[area], set())) if str(ref) in known)
    draw_board(panel, board, held_tracks, held_vias, held_refs, set(), dim=0.62, fills=True)
    for track in way_tracks.values():
        panel.track(track, WAY)
    for via in way_vias.values():
        panel.disc(via.pos, via.size / 2.0, WAY)
    for area in others:
        panel.polygon(grounds[area], fill=OPEN_TINT)
        panel.polygon(grounds[area], line=EDGE_OPEN, width=2.5 * unit, dash=(14.0 * unit, 8.0 * unit))
    for area in giants:
        panel.polygon(grounds[area], fill=BODY_TINT)
        panel.polygon(grounds[area], line=EDGE_PROVEN, width=3.5 * unit)
    discs = draw_marks(panel, marks, unit)
    probe = Words(Image.new("RGB", (8, 8)))
    many_layers = len({pin["layer"] for pin in pins if pin.get("layer")}) > 1
    room = (pad / 2.0, head + pad / 2.0, panel_w - pad / 2.0, head + panel_h - pad / 2.0)
    for area in giants:
        place_pins(panel, grounds[area], [pin for pin in pins if pin["area"] == area], probe, small_face, unit, 24.0 * unit, room,
                   aside=17.0 * unit)
    draw_pins(panel, pins, unit, bar=4.0)

    spare = int(round((6 * 36 + 60 + (len(rows) + len(marks)) * 110) * unit))    # room to write in; cut to what is used
    sheet = Image.new("RGB", (width, head + panel_h + spare), palette.BACKGROUND)
    sheet.paste(panel.finished(), (0, head))
    words = Words(sheet)
    label_pins(words, pins, small_face, many_layers, plate=True)
    names_at: List[tuple] = []
    for area in giants + others:                        # the giant ICs first: theirs are the better places
        ground = grounds[area]
        left, top = panel.final((ground.bounds[0], ground.bounds[1]))
        right, bottom = panel.final((ground.bounds[2], ground.bounds[3]))
        text = ascii_only(area) if area in giants else ascii_only(area) + ": not proven"
        at, anchor = tag_place(words, text_face, text, (left, top, right, bottom), [pin for pin in pins if pin["area"] == area],
                               unit, head, names_at)
        words.put(at, text, text_face, EDGE_PROVEN if area in giants else EDGE_OPEN, anchor=anchor, halo=3)
    label_marks(panel, words, discs, small_face, unit)

    name = Path(str(document.get("board") or getattr(board, "path", "") or "board")).stem
    connections = document.get("connections") if isinstance(document.get("connections"), dict) else {}
    total, still_open = connections.get("total"), connections.get("open")
    met = sum(1 for pin in pins if pin["ok"])
    first = (f"{name} joined between {len(giants)} giant IC{'s' if len(giants) != 1 else ''}"
             + (f" ({', '.join(giants)})" if giants else ""))
    second = f"{met} of {len(pins)} pins met"
    if isinstance(total, int) and isinstance(still_open, int):
        second += f", {total - still_open} of {total} connections of the board closed, {still_open} open"
        nets_open = [ascii_only(net) for net in document.get("nets_open") or []]
        if nets_open:
            second += f" ({', '.join(nets_open[:6])}{' ...' if len(nets_open) > 6 else ''})"
    if others:
        second += f"; {len(others)} area{'s' if len(others) != 1 else ''} not proven: open ground"
    first = ascii_only(title) if title else first
    words.put((pad / 2.0, 14 * unit), words.clipped(first, title_face, width - pad), title_face, palette.TEXT)
    words.put((pad / 2.0, 58 * unit), words.clipped(second, text_face, width - pad), text_face, palette.SUBTEXT)

    items: List[Tuple[str, tuple, str]] = [("box", EDGE_PROVEN, "a giant IC: a proven area, its parts and copper locked"),
                                           ("pin", PIN_OK, "a pin: an exit on its edge, met")]
    if any(not pin["ok"] for pin in pins):
        items.append(("pin", PIN_BAD, "a pin that is not met"))
    items.append(("swatch", WAY, "the board's copper that meets a pin, to the first pad"))
    if others:
        items.append(("dash", EDGE_OPEN, "an area that is no giant IC: open ground"))
    if marks:
        items.append(("dash", FAIL, "a connection left open, end to end"))
    said = []
    for row in rows:
        area = str(row.get("id"))
        holds = row.get("holds") if isinstance(row.get("holds"), dict) else {}
        if row.get("giant"):
            said.append((EDGE_PROVEN, ascii_only(area),
                         f"giant IC - {row.get('pins_reached', '?')} of {row.get('pins', '?')} pins met; it holds "
                         f"{holds.get('parts', '?')} parts, {holds.get('tracks', '?')} tracks and {holds.get('vias', '?')} vias, locked"))
        else:
            said.append((EDGE_OPEN, ascii_only(area),
                         ascii_only(f"no giant IC - {row.get('why_not') or 'not proven'}: open ground for the board-level job")))
    left = panel_w + pad if beside else pad / 2.0
    y = key_row(words, left, (head + 6 * unit) if beside else (head + panel_h + 8 * unit), items, small_face, unit, width - pad / 2.0)
    y = said_rows(words, left, y + 10 * unit, said, small_face, unit, width - pad / 2.0)
    y = said_rows(words, left, y + 10 * unit, [(MARK, str(mark["number"]), "open - " + ascii_only(mark["said"])) for mark in marks],
                  small_face, unit, width - pad / 2.0, right_tags=True)
    bottom = max(y, head + panel_h) if beside else y
    sheet = sheet.crop((0, 0, width, min(sheet.size[1], int(math.ceil(bottom + 14 * unit)))))

    result = finish(sheet, png_path)
    result.update({
        "state": document.get("state"), "board": Path(str(getattr(board, "path", "") or name)).name,
        "view_mm": [round(panel.x0, 4), round(panel.y0, 4), round(panel.x0 + panel_w / scale, 4), round(panel.y0 + panel_h / scale, 4)],
        "px_per_mm": round(scale, 4), "panel_top_px": head,
        "drawn": {"giants": len(giants), "areas_open": len(others), "pins": len(pins), "pins_not_met": len(pins) - met,
                  "ways_tracks": len(way_tracks), "ways_vias": len(way_vias), "open": len(marks),
                  "open_with_both_ends": sum(1 for mark in marks if len(mark["ends"]) >= 2)},
        "giants": giants, "areas_open": others,
        "pins": [{"area": pin["area"], "net": pin["net"], "layer": pin.get("layer"), "at": [pin["at"][0], pin["at"][1]],
                  "ok": pin["ok"], "side": pin["side"], "px": pin["px"]} for pin in pins],
        "marks": [{"number": mark["number"], "at": list(mark["at"]) if mark["at"] else None,
                   "px": [round(value, 1) for value in panel.final(mark["at"])] if mark["at"] else None,
                   "said": mark["said"]} for mark in marks],
        "said": [first, second],
    })
    result["warnings"] = warnings
    return result


# ------------------------------------------------------------------------------------------- the command
class Parser(argparse.ArgumentParser):
    def error(self, message):                           # one JSON document, whatever was typed
        raise Refused("usage", f"{message} - {self.format_usage().strip()}")


def build_parser() -> Parser:
    parser = Parser(prog="area_pictures.py", description="F1 in pictures: an area as a giant IC, the board joined between them")
    commands = parser.add_subparsers(dest="command", parser_class=Parser)
    for name, what in (("area", "area_<id>.prove.json of a run of `pcbx area prove`"),
                       ("join", "area_join.json of a run of `pcbx area join`")):
        command = commands.add_parser(name)
        command.add_argument("document", help=what)
        command.add_argument("--out", required=True, help="the PNG to write")
        command.add_argument("--board", help="the board (default: the file the document names, beside it)")
        command.add_argument("--areas", help="the areas file (default: <board>.pcbx_areas.json beside the board)")
        command.add_argument("--width", type=int, default=WIDTH, help="width of the picture in pixels")
        command.add_argument("--title", help="first line of the picture")
    return parser


def run(arguments: Sequence[str]) -> dict:
    """The command as a dictionary: {command, ok, exit_code, errors, warnings, result}."""
    told = {"command": "area_pictures", "ok": False, "exit_code": 2, "errors": [], "warnings": [], "result": None}
    try:
        options = build_parser().parse_args(list(arguments))
        if not options.command:
            raise Refused("usage", "name what to draw: `area <area_ID.prove.json> --out <png>` or `join <area_join.json> --out <png>`")
        told["command"] = f"area_pictures {options.command}"
        if not 600 <= options.width <= 6000:
            raise Refused("usage", f"--width {options.width}: a picture is 600 to 6000 pixels wide")
        if Path(options.out).suffix.lower() != ".png":
            raise Refused("usage", f"--out {options.out}: the picture is a PNG file")
        from pcbx.board import Board
        if options.command == "area":
            document = load_document(options.document, "polygon", "the document `pcbx area prove` wrote (area_<id>.prove.json)")
            board_path = board_beside(document, options.document, options.board)
            entries = areas_beside(board_path, options.areas)
            ground_of(document.get("polygon") or [], document.get("holes"))
            result = area_picture(document, Board.load(board_path), entries.get(str(document.get("area"))), options.out,
                                  options.width, options.title)
        else:
            document = load_document(options.document, "areas", "the document `pcbx area join` wrote (area_join.json)")
            board_path = board_beside(document, options.document, options.board)
            entries = areas_beside(board_path, options.areas)
            if not entries:
                raise Refused("no_areas", f"no areas file beside {board_path.name}: the polygons of the giant ICs are read from it "
                                          f"(--areas)")
            result = join_picture(document, Board.load(board_path), entries, options.out, options.width, options.title)
            told["warnings"] = result.pop("warnings")
        told.update(ok=True, exit_code=0, result=result)
    except Refused as refused:
        told["errors"].append({"code": refused.code, "message": refused.message})
    return told


def main(arguments: Optional[Sequence[str]] = None) -> int:
    told = run(sys.argv[1:] if arguments is None else arguments)
    print(json.dumps(told, indent=1, sort_keys=True))
    return told["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
