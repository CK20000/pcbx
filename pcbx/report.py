"""
pcbx.report - what a run tells people: report.md, REFUSED.md and the before / after pictures.

    board_image(board, png_path, layers=None, highlight=None)     one panel per copper layer (INTERFACES 3)
    Report()                                                       sections the engine adds while it works
    write_report(run, run_dict, gate_detail)                       <out>/report.md (called by Run.finish)
    write_refused(run, gate_detail)                                <out>/REFUSED.md

The pictures are drawn from the board model with Pillow (no KiCad call, no SVG converter): outline, zone fills as
KiCad saved them, rule areas, tracks, pads, vias and holes, one panel per copper layer in stack order.
Numbers in report.md come from the run (KiCad's counts, the files of the run folder); nothing is estimated here.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import __version__

# --------------------------------------------------------------------------------------------- pictures
LAYER_COLOURS = {
    "F.Cu": (214, 60, 60), "B.Cu": (72, 128, 214), "In1.Cu": (110, 190, 110), "In2.Cu": (214, 138, 52),
    "In3.Cu": (64, 196, 196), "In4.Cu": (214, 100, 150), "In5.Cu": (160, 150, 214), "In6.Cu": (190, 190, 70),
}
SPARE_COLOURS = [(150, 200, 90), (210, 120, 210), (90, 170, 230), (230, 170, 90), (120, 220, 180), (200, 200, 200)]
BACKGROUND = (16, 18, 22)
BOARD_FILL = (26, 30, 36)
OUTLINE = (150, 156, 164)
HIGHLIGHT = (255, 255, 255)
HOLE = (10, 10, 12)
VIA = (212, 184, 96)
KEEPOUT = (200, 70, 200)
COURTYARD = (74, 80, 90)
TEXT = (224, 226, 230)
SUBTEXT = (150, 156, 164)


def _colour(layer: str, index: int) -> Tuple[int, int, int]:
    return LAYER_COLOURS.get(layer) or SPARE_COLOURS[index % len(SPARE_COLOURS)]


def _mix(colour, other, share: float):
    return tuple(int(round(a * (1.0 - share) + b * share)) for a, b in zip(colour, other))


def _font(size: int):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:                                   # older Pillow: the fixed bitmap font
        return ImageFont.load_default()


def _rings(shape) -> List[Tuple[list, List[list]]]:
    """(exterior, [holes]) of every polygon of a shapely geometry."""
    if shape is None or shape.is_empty:
        return []
    if shape.geom_type == "Polygon":
        return [(list(shape.exterior.coords), [list(ring.coords) for ring in shape.interiors])]
    out = []
    for part in getattr(shape, "geoms", []):
        out.extend(_rings(part))
    return out


def _normalise_highlight(highlight) -> Dict[str, set]:
    """highlight: None, an iterable of net names and / or uuids, or {"nets": [...], "uuids": [...]}."""
    nets, uuids = set(), set()
    if highlight:
        if isinstance(highlight, dict):
            nets.update(highlight.get("nets") or ())
            uuids.update(highlight.get("uuids") or ())
        else:
            for value in highlight:
                (uuids if _looks_like_uuid(value) else nets).add(value)
    return {"nets": nets, "uuids": uuids}


def _looks_like_uuid(value) -> bool:
    text = str(value)
    return len(text) == 36 and text.count("-") == 4


def board_image(board, png_path, layers: Optional[Sequence[str]] = None, highlight=None, title: Optional[str] = None,
                width_px: int = 2400) -> Path:
    """Draw the copper layers of a board, one panel per layer in stack order, and save a PNG.

    board      a pcbx.board.Board or the path of a .kicad_pcb
    layers     copper layers to draw (default: all of the board)
    highlight  nets and / or item uuids drawn in white on top: an iterable, or {"nets": [...], "uuids": [...]}
               (after.png of a run highlights the copper pcbx laid)
    """
    from PIL import Image, ImageDraw

    if not hasattr(board, "copper_layers"):
        from .board import Board
        board = Board.load(board)
    layers = [layer for layer in (layers or board.copper_layers) if layer in board.copper_layers]
    if not layers:
        raise ValueError("board_image: none of the requested layers is a copper layer of this board")
    marks = _normalise_highlight(highlight)
    x0, y0, x1, y1 = board.bounds()
    margin = 1.0
    x0, y0, x1, y1 = x0 - margin, y0 - margin, x1 + margin, y1 + margin
    board_w, board_h = max(x1 - x0, 1.0), max(y1 - y0, 1.0)

    count = len(layers)
    columns = 1 if count == 1 else 2 if count <= 4 else 3 if count <= 6 else 4
    aspect = board_w / board_h
    if count > 1 and aspect > 2.5:                      # a long board: panels below each other read better
        columns = 1 if count <= 3 else 2
    rows = math.ceil(count / columns)
    supersample = 2
    gap, header, top = 14, 30, 44
    panel_w = max(160, (width_px - gap * (columns + 1)) // columns)
    scale = panel_w / board_w                           # px per mm in the final picture
    panel_h = int(math.ceil(board_h * scale))
    max_panel_h = 1500
    if panel_h > max_panel_h:                           # a tall board: limit the height, narrow the panels
        scale *= max_panel_h / panel_h
        panel_w, panel_h = int(math.ceil(board_w * scale)), max_panel_h
    s = scale * supersample
    image_w = gap + columns * (panel_w + gap)
    image_h = top + rows * (header + panel_h + gap)
    sheet = Image.new("RGB", (image_w, image_h), BACKGROUND)
    sheet_draw = ImageDraw.Draw(sheet)
    font, small = _font(18), _font(14)

    outline = board.outline
    courtyards = {"F": [], "B": []}
    for fp in board.footprints:
        try:
            shape = fp.courtyard()
        except Exception:
            shape = None
        if shape is not None and not shape.is_empty:
            courtyards[fp.side].append(shape)
    zone_fills: Dict[str, list] = {layer: [] for layer in layers}
    zone_outlines: Dict[str, list] = {layer: [] for layer in layers}
    for zone in board.copper_zones:
        for layer in zone.layers:
            if layer not in zone_fills:
                continue
            rings = zone.fill_rings(layer)
            marked = zone.uuid in marks["uuids"] or zone.net in marks["nets"]
            if rings:
                zone_fills[layer].append((rings, marked))
            else:
                zone_outlines[layer].append((zone.outline, marked))
    by_layer_tracks: Dict[str, list] = {layer: [] for layer in layers}
    for track in board.tracks:
        if track.layer in by_layer_tracks:
            by_layer_tracks[track.layer].append(track)
    outer = {board.copper_layers[0]: "F", board.copper_layers[-1]: "B"}

    def to_px(point):
        return ((point[0] - x0) * s, (point[1] - y0) * s)

    def draw_polygon(draw, shape, fill=None, line=None, width=1, background=None):
        for exterior, holes in _rings(shape):
            if len(exterior) < 3:
                continue
            pts = [to_px(p) for p in exterior]
            if fill is not None:
                draw.polygon(pts, fill=fill)
                for hole in holes:
                    if len(hole) >= 3:
                        draw.polygon([to_px(p) for p in hole], fill=background or BOARD_FILL)
            if line is not None:
                draw.line(pts + [pts[0]], fill=line, width=width)
                for hole in holes:
                    hole_pts = [to_px(p) for p in hole]
                    draw.line(hole_pts + [hole_pts[0]], fill=line, width=width)

    def draw_circle(draw, centre, radius_mm, fill):
        cx, cy = to_px(centre)
        r = max(radius_mm * s, 1.0)
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)

    for index, layer in enumerate(layers):
        colour = _colour(layer, board.copper_layers.index(layer))
        panel = Image.new("RGB", (panel_w * supersample, panel_h * supersample), BACKGROUND)
        draw = ImageDraw.Draw(panel)
        if outline is not None:
            draw_polygon(draw, outline, fill=BOARD_FILL, background=BACKGROUND)
        fill_colour = _mix(colour, BOARD_FILL, 0.62)
        for rings, marked in zone_fills[layer]:
            for ring in rings:
                if len(ring) >= 3:
                    draw.polygon([to_px(p) for p in ring], fill=_mix(HIGHLIGHT, BOARD_FILL, 0.55) if marked else fill_colour)
        for shape, marked in zone_outlines[layer]:
            draw_polygon(draw, shape, line=HIGHLIGHT if marked else _mix(colour, BOARD_FILL, 0.3), width=supersample)
        for zone in board.keepouts:
            if layer in zone.all_layers:
                draw_polygon(draw, zone.outline, line=KEEPOUT, width=supersample)
        if layer in outer:
            for shape in courtyards[outer[layer]]:
                draw_polygon(draw, shape, line=COURTYARD, width=1)
        later = []
        for track in by_layer_tracks[layer]:
            marked = track.uuid in marks["uuids"] or track.net in marks["nets"]
            if marked:
                later.append(track)
                continue
            _draw_track(draw, track, to_px, s, colour)
        for fp in board.footprints:
            for pad in fp.pads:
                if not pad.on_layer(layer):
                    continue
                marked = pad.net in marks["nets"] if pad.net else False
                try:
                    draw_polygon(draw, pad.polygon(layer), fill=HIGHLIGHT if marked else _mix(colour, (255, 255, 255), 0.35))
                except Exception:
                    continue
        for via in board.vias:
            if layer not in via.layers:
                continue
            marked = via.uuid in marks["uuids"] or via.net in marks["nets"]
            draw_circle(draw, via.pos, via.size / 2.0, HIGHLIGHT if marked else VIA)
        for track in later:
            _draw_track(draw, track, to_px, s, HIGHLIGHT)
        for hole in board.holes():
            draw_circle(draw, (hole.x, hole.y), hole.diameter / 2.0, HOLE)
        if outline is not None:
            draw_polygon(draw, outline, line=OUTLINE, width=supersample)
        panel = panel.resize((panel_w, panel_h), Image.LANCZOS)
        column, row = index % columns, index // columns
        px = gap + column * (panel_w + gap)
        py = top + row * (header + panel_h + gap)
        sheet.paste(panel, (px, py + header))
        tracks = by_layer_tracks[layer]
        length = sum(track.length for track in tracks)
        sheet_draw.rectangle((px, py + 4, px + 14, py + 18), fill=colour)
        sheet_draw.text((px + 22, py + 1), layer, fill=TEXT, font=font)
        note = f"{len(tracks)} track pieces, {length:.0f} mm"
        if zone_fills[layer] or zone_outlines[layer]:
            note += f", {len(zone_fills[layer]) + len(zone_outlines[layer])} zones"
        sheet_draw.text((px + 110, py + 4), note, fill=SUBTEXT, font=small)
    name = Path(board.path).name if getattr(board, "path", None) else "board"
    head = title or name
    head += f"   |   {board_w - 2 * margin:.1f} x {board_h - 2 * margin:.1f} mm, {len(board.footprints)} parts, " \
            f"{len(board.tracks)} track pieces, {len(board.vias)} vias"
    if marks["nets"] or marks["uuids"]:
        head += "   |   white = highlighted"
    sheet_draw.text((gap, 10), head, fill=TEXT, font=font)
    png_path = Path(png_path)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(png_path, format="PNG", optimize=False)
    return png_path


def _draw_track(draw, track, to_px, s: float, colour) -> None:
    points = [to_px(p) for p in track.points]
    width = max(int(round(track.width * s)), 1)
    draw.line(points, fill=colour, width=width)
    if width >= 3:                                      # round ends, as copper has them
        r = width / 2.0
        for cx, cy in (points[0], points[-1]):
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=colour)


# --------------------------------------------------------------------------------------------- report.md
class Report:
    """Sections of report.md that the engine adds while it works (plain Markdown, no geometry dumps)."""

    def __init__(self):
        self.parts: List[str] = []

    def heading(self, text: str, level: int = 2) -> "Report":
        self.parts.append(f"\n{'#' * level} {text}\n")
        return self

    def text(self, text: str) -> "Report":
        self.parts.append(text.rstrip() + "\n")
        return self

    def bullets(self, items: Iterable[str]) -> "Report":
        lines = [f"- {item}" for item in items]
        if lines:
            self.parts.append("\n".join(lines) + "\n")
        return self

    def table(self, headers: Sequence[str], rows: Iterable[Sequence], limit: Optional[int] = None) -> "Report":
        self.parts.append(table(headers, rows, limit))
        return self

    def render(self) -> str:
        return "\n".join(self.parts)


def table(headers: Sequence[str], rows: Iterable[Sequence], limit: Optional[int] = None) -> str:
    """A Markdown table; with `limit` only the first rows and a line saying how many more there are."""
    rows = [list(row) for row in rows]
    shown = rows if limit is None else rows[:limit]
    lines = ["| " + " | ".join(str(h) for h in headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for row in shown:
        lines.append("| " + " | ".join(_md(cell) for cell in row) + " |")
    text = "\n".join(lines) + "\n"
    if limit is not None and len(rows) > limit:
        text += f"\n... and {len(rows) - limit} more rows (see the CSV file).\n"
    return text


def _md(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".")
    return str(value).replace("|", "\\|").replace("\n", " ")


def write_report(run, run_dict: dict, gate_detail: Optional[dict]) -> Path:
    """<out>/report.md: what was done, the numbers, the gate, open nets, deviations, times."""
    from .run import EXIT_MEANING
    lines: List[str] = []
    lines.append(f"# pcbx {run.command} - {run.stem}\n")
    result = run_dict.get("result")
    facts = [
        ("Input", f"`{run_dict['input']}` (sha256 `{run_dict['input_sha256'][:16]}...`), never written"),
        ("Result", f"`{result}` in this folder (a COPY with its project files)" if result else "no result board"),
        ("Exit code", f"{run_dict['exit_code']} - {EXIT_MEANING.get(run_dict['exit_code'], '')}"),
        ("Started", f"{run_dict['started']}, {run_dict['seconds']} s"),
        ("Versions", f"pcbx {run_dict['versions']['pcbx']}, KiCad {run_dict['versions']['kicad']}"),
    ]
    if run_dict.get("backend"):
        facts.append(("Backend", str(run_dict["backend"])))
    if run_dict.get("connections_total") is not None:
        facts.append(("Connections", f"{run_dict['connections_total']} needed, {run_dict['connections_open']} open "
                                     f"on {len(run_dict['nets_open'])} nets (KiCad DRC after a zone fill)"))
    new = run_dict.get("new_items") or {}
    if any(new.get(key) for key in ("tracks", "vias", "zones")):
        facts.append(("New copper", f"{len(new.get('tracks', []))} track pieces, {len(new.get('vias', []))} vias, "
                                    f"{len(new.get('zones', []))} zones"))
    if run_dict.get("moved_parts"):
        facts.append(("Moved parts", str(len(run_dict["moved_parts"]))))
    facts.append(("Deviations", str(run_dict["deviations"])))
    lines.append(table(("What", "Value"), facts))

    lines.append("\n## Gate\n")
    gate = run_dict.get("gate")
    if gate is None:
        lines.append("No board was put forward as a result, so nothing was judged.\n")
    elif isinstance(gate, str) and gate_detail is None:
        lines.append(gate + "\n")
    else:
        detail = gate_detail or {}
        verdict = "passed" if detail.get("ok") else "REFUSED"
        lines.append(f"Judged by `{detail.get('by')}`: **{verdict}**.\n")
        if detail.get("kind") != "gate":
            lines.append("This is KiCad's DRC only (errors per type and open items per net, input against result); "
                         "the engineering rules of the gate were not judged in this run.\n")
        elif detail.get("covers") and detail.get("complete") is False:
            lines.append("Hard rules this version of the gate decides: " + ", ".join(detail["covers"])
                         + ". The others were not judged in this run.\n")
        drc = detail.get("drc") or {}
        if "before" in drc and "after" in drc:
            lines.append(table(("KiCad DRC after a fill", "Input", "Result"),
                               [("errors", drc["before"].get("errors"), drc["after"].get("errors")),
                                ("unconnected items", drc["before"].get("unconnected"), drc["after"].get("unconnected"))]))
        if detail.get("breaks"):
            lines.append("\nBroken rules:\n")
            lines.append(table(("Rule", "Detail"), [(b.get("rule"), b.get("detail")) for b in detail["breaks"]], 40))
        if detail.get("inherited"):
            lines.append(f"\n{len(detail['inherited'])} findings were already in the input (inherited: reported, "
                         f"not blocking).\n")

    body = run.report.render() if run.report is not None else ""
    if body.strip():
        lines.append(body)

    lines.append("\n## Open nets\n")
    if run.open_nets:
        lines.append(f"{len(run.open_nets)} connections could not be closed. Blocker and the two cheapest fixes "
                     f"per connection (`open_nets.csv`):\n")
        lines.append(table(("Net", "Class", "Gap mm", "Ends", "Blocker", "Fix 1", "Fix 2", "Tries"),
                           [(r["net"], r["class"], r["gap_mm"], f"{r['end_a']} - {r['end_b']}",
                             f"{r['blocker_class']}: {r['blocker']}", r["fix_1"], r["fix_2"], r["tries"])
                            for r in run.open_nets], 40))
    else:
        lines.append("None logged.\n")

    lines.append("\n## Deviations\n")
    if run.deviations:
        lines.append(f"{len(run.deviations)} deviations (`deviations.csv`):\n")
        lines.append(table(("Stage", "Net or part", "Kind", "Item", "Value", "Limit", "Reason", "Recovery step"),
                           [(d["stage"], d["net_or_part"], d["kind"], d["item"], d["value"], d["limit"], d["reason"],
                             d["recovery_step"]) for d in run.deviations], 40))
    else:
        lines.append("None.\n")

    if run.times:
        lines.append("\n## Times\n")
        lines.append(table(("Stage", "Seconds"), [(name, seconds) for name, seconds in run.times.items()]))
    pictures = [name for name in ("before.png", "after.png") if (run.out / name).is_file()]
    if pictures:
        lines.append("\n## Pictures\n")
        lines.append("\n".join(f"![{name}]({name})" for name in pictures) + "\n")
    lines.append(f"\n---\nWritten by pcbx {__version__}. Every number above is KiCad's count or is read from the "
                 f"files of this folder (`run.json`, the CSV files).\n")
    path = run.out / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_refused(run, gate_detail: dict) -> Path:
    """<out>/REFUSED.md: why the candidate was not published (exit code 3)."""
    lines = [f"# REFUSED - pcbx {run.command} on {run.stem}\n",
             "The candidate board broke a hard rule and was not published. It is kept in `refused/` so that the "
             "problem can be looked at in KiCad; it is not a result.\n",
             f"Judged by `{gate_detail.get('by')}`.\n",
             table(("Rule", "Detail"), [(b.get("rule"), b.get("detail")) for b in gate_detail.get("breaks", [])], 100)]
    if gate_detail.get("new_open_nets"):
        lines.append("\nNets with a new open connection: " + ", ".join(gate_detail["new_open_nets"][:40]) + "\n")
    drc = gate_detail.get("drc") or {}
    if "before" in drc and "after" in drc:
        lines.append("\n" + table(("KiCad DRC after a fill", "Input", "Candidate"),
                                  [("errors", drc["before"].get("errors"), drc["after"].get("errors")),
                                   ("unconnected items", drc["before"].get("unconnected"),
                                    drc["after"].get("unconnected"))]))
    path = run.out / "REFUSED.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
