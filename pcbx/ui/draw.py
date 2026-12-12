"""
pcbx.ui.draw - the board as a picture: SVG in KiCad's own PCB colours, every part tinted by its block (order 49).

    svg = board_svg(board_path, blocks=None, highlight=None, new_items=None, legend=None)
                                                   # str; viewBox in mm = board coordinates (y down)
    svg = run_svg(run_folder, which="after", blocks=None, highlight=None, layers=None)
                                                   # before | after | live of a run, its new copper lit;
                                                   # layers: "In3.Cu" or a list - only those copper layers
    colours = block_colours(blocks_json)           # {block id: "#rrggbb"}: the SAME colours on the board and in
                                                   # the schematic (pcbx.ui.schematic uses this)
    rows = legend(blocks_json)                     # [{"id", "colour", "count", "parts", "kind", "anchor"}]
    refs = ref_blocks(blocks_json)                 # {ref: block id}
    before, after = run_boards(run_folder)         # the boards a run started from and ended with
    live = live_board(run_folder)                  # the newest board a running run has written (or None)
    tag = svg_version(board_path)                  # changes when the file changes (an ETag for the server)

Drawn bottom to top: the canvas (#001023), the board area, each part's courtyard tinted in its block's colour, zone
fills, tracks (B.Cu, inner layers, F.Cu), the run's NEW copper lit above the old (new_items: run.json "new_items",
{"tracks": [uuid], "vias": [uuid], "zones": [uuid]}), pads, vias, the outline (Edge.Cuts), courtyard outlines,
reference labels, and the legend of the blocks at the right. Every part carries data-ref / data-block (its tint
and its group with a hover <title>), every legend row data-block, so the page can light one block on the board and
the schematic at once. `highlight`: a reference, a block id, or a list of references - those stand out.

Fast enough for a live picture: zone fills (most of a big file) are read by a regular expression instead of the
lossless parser, and each drawing is kept by (path, modification time, size, options); one board is drawn once
even when several requests ask for it together (H743_FC, 5.6 MB: about 1.3 s, then nothing). Read only.
"""
from __future__ import annotations

import colorsys
import hashlib
import html
import json
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

__all__ = ["board_svg", "run_svg", "block_colours", "block_title", "block_titles", "legend", "ref_blocks",
           "block_order", "run_boards", "live_board", "svg_version", "parts_over_edge", "PALETTE", "FIXED_COLOUR",
           "CANVAS"]

# KiCad 9 "KiCad Default" PCB theme
CANVAS = "#001023"
LAYER_COLOURS = {
    "F.Cu": "#c83434", "B.Cu": "#4d7fc4",
    "In1.Cu": "#7fc87f", "In2.Cu": "#ce7d2c", "In3.Cu": "#4fcbcb", "In4.Cu": "#db628b",
    "In5.Cu": "#a7a5c6", "In6.Cu": "#28ccd9", "In7.Cu": "#e8b2a7", "In8.Cu": "#f2eda1",
    "In9.Cu": "#8dcb81", "In10.Cu": "#ed7c33", "In11.Cu": "#5bc3eb", "In12.Cu": "#f76f8e",
}
PTH_PAD = "#e3b72e"
VIA = "#ececec"
HOLE = "#0a0f14"
NPTH = "#1ac4d2"
EDGE = "#d0d2cd"
COURTYARD = {"F": "#ff26e2", "B": "#26e9ff"}
SILK = {"F": "#f2eda1", "B": "#e8b2a7"}
NEW_GLOW = "#ffffff"
LEGEND_TEXT = "#d0d2cd"
FONT = "Segoe UI, system-ui, sans-serif"

# block colours: Okabe-Ito (Wong, Nature Methods 2011) - told apart with every common colour-vision deficiency;
# the same colours on the board and on the schematic sheet. More blocks than colours: a lighter round, then a
# darker one (their frames dashed), then golden-angle hues - the block's NAME on the picture carries it anyway.
PALETTE = ("#e69f00", "#56b4e9", "#009e73", "#f0e442", "#cc79a7", "#0072b2", "#d55e00")
FIXED_COLOUR = "#9aa0a6"
FIXED_ID = "kept in place"
OVER_EDGE = "#ff4d3d"         # a part over the board edge (with the words "over the edge": never colour alone)
OVER_EDGE_FILL = "#c62828"
CHECK_EDGE = "#e69f00"        # a connector over the edge: often meant so - amber, "check"
LABEL_TEXT = "#f1f3f4"
KIND_WORDS = {"mcu": "microcontroller", "cpu": "processor", "fpga": "FPGA", "ldo": "regulator",
              "regulator": "regulator", "buck": "regulator", "boost": "regulator", "power": "power supply",
              "conn": "connector", "connector": "connector", "memory": "memory", "flash": "memory",
              "sensor": "sensor", "switch": "switch", "transceiver": "transceiver", "phy": "transceiver",
              "crystal": "crystal", "osc": "oscillator", "led": "LED", "usb": "USB", "audio": "audio",
              "driver": "driver", "amp": "amplifier", "opamp": "amplifier", "valve": "valve", "tube": "valve"}
QUIET_KINDS = {"", "unknown", "other", "misc", "none", "generic"}
_BLOCK_ID = re.compile(r"^([A-Za-z]+[0-9]+[A-Za-z]?)_([A-Za-z][A-Za-z0-9]*)$")
PIXELS = 960          # the longer side of the picture's own size (the page may scale it)
SETTLE_S = 1.0        # a live board younger than this may still be being written
_LAST_LIVE: Dict[str, str] = {}     # run folder -> its last good live picture


# ---------------------------------------------------------------------------------------------- blocks and colours
def _blocks_list(blocks_json) -> List[dict]:
    if not blocks_json:
        return []
    if isinstance(blocks_json, dict):
        return [b for b in blocks_json.get("blocks") or [] if isinstance(b, dict)]
    return [b for b in blocks_json if isinstance(b, dict)]


def block_order(blocks_json) -> List[str]:
    """Block ids in the run's order (blocks.json "order", then any block it does not name)."""
    ids = [str(b.get("id")) for b in _blocks_list(blocks_json) if b.get("id") is not None]
    order = list(blocks_json.get("order") or []) if isinstance(blocks_json, dict) else []
    ordered = [i for i in order if i in ids]
    return ordered + [i for i in ids if i not in ordered]


def mix(colour: str, other: str, amount: float) -> str:
    """`colour` moved `amount` (0..1) of the way to `other`."""
    a = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * amount) for x, y in zip(a, b))


def _colour(index: int) -> str:
    n = len(PALETTE)
    if index < n:
        return PALETTE[index]
    if index < 2 * n:
        return mix(PALETTE[index - n], "#ffffff", 0.45)
    if index < 3 * n:
        return mix(PALETTE[index - 2 * n], "#000000", 0.3)
    hue = ((index - 3 * n) * 137.508 + 20.0) % 360.0 / 360.0      # golden angle: neighbours differ
    r, g, b = colorsys.hls_to_rgb(hue, 0.62, 0.62)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def block_title(block_id, kind: str = "", anchor: str = "") -> str:
    """A block's name in a user's words: U1_unknown -> "Group around U1"; U3_mcu -> "Group around U3
    (microcontroller)"; P2_conn -> "Group around P2 (connector)". A name a person gave (an area) stays as it is."""
    text = str(block_id or "")
    if text == FIXED_ID:
        return "Kept in place"
    found = _BLOCK_ID.match(text)
    if not found and not anchor:
        return text
    ref = anchor or found.group(1)
    word = (kind or (found.group(2) if found else "")).strip().lower()
    said = "" if word in QUIET_KINDS else KIND_WORDS.get(word, word.replace("_", " "))
    return f"Group around {ref}" + (f" ({said})" if said else "")


def block_titles(blocks_json) -> Dict[str, str]:
    """{block id: its plain name} for every block (and "kept in place")."""
    out = {str(b.get("id")): block_title(b.get("id"), b.get("kind") or "", b.get("anchor") or "")
           for b in _blocks_list(blocks_json) if b.get("id") is not None}
    out[FIXED_ID] = block_title(FIXED_ID)
    return out


def block_colours(blocks_json) -> Dict[str, str]:
    """{block id: "#rrggbb"} in the run's block order; the same input gives the same colours everywhere."""
    return {block_id: _colour(i) for i, block_id in enumerate(block_order(blocks_json))}


def ref_blocks(blocks_json) -> Dict[str, str]:
    """{reference: block id} for every part a block holds."""
    out: Dict[str, str] = {}
    for block in _blocks_list(blocks_json):
        for ref in block.get("parts") or []:
            out.setdefault(str(ref), str(block.get("id")))
    return out


def fixed_refs(blocks_json) -> List[str]:
    if isinstance(blocks_json, dict):
        return [str(r) for r in blocks_json.get("fixed") or [] if isinstance(r, str)]
    return []


def legend(blocks_json) -> List[dict]:
    """The blocks with their colours, in the run's order: [{"id", "title" (plain words), "colour", "count",
    "parts", "kind", "anchor"}], and a last row "kept in place" (grey) when the run keeps parts where they are."""
    colours = block_colours(blocks_json)
    by_id = {str(b.get("id")): b for b in _blocks_list(blocks_json)}
    rows = []
    for block_id, colour in colours.items():
        block = by_id.get(block_id, {})
        parts = [str(r) for r in block.get("parts") or []]
        rows.append({"id": block_id, "title": block_title(block_id, block.get("kind") or "", block.get("anchor") or ""),
                     "colour": colour, "count": len(parts), "parts": parts,
                     "kind": block.get("kind") or "", "anchor": block.get("anchor") or ""})
    fixed = fixed_refs(blocks_json)
    if fixed:
        rows.append({"id": FIXED_ID, "title": block_title(FIXED_ID), "colour": FIXED_COLOUR, "count": len(fixed),
                     "parts": fixed, "kind": "fixed", "anchor": ""})
    return rows


legend_rows_of = legend          # the function, where a parameter is called `legend`


def darker(colour: str, amount: float = 0.38) -> str:
    """The colour mixed with black: for text on a light sheet."""
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(round(c * (1.0 - amount)) for c in (r, g, b))


def _lit(highlight, blocks_json) -> Optional[set]:
    if highlight is None or highlight == "" or highlight == []:
        return None
    if isinstance(highlight, str):
        for block in _blocks_list(blocks_json):
            if str(block.get("id")) == highlight:
                return {str(r) for r in block.get("parts") or []}
        return {r.strip() for r in highlight.split(",") if r.strip()}
    return {str(r) for r in highlight}


# ---------------------------------------------------------------------------------------------- the run's boards
def _run_record(folder: Path) -> dict:
    try:
        return json.loads((folder / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run_boards(run_folder) -> Tuple[Optional[Path], Optional[Path]]:
    """(before, after) boards of a run folder: before = run.json "input" (the board the run started from; the
    folder's work/ copy is the run's own working board), after = run.json "result" or the folder's board."""
    folder = Path(run_folder)
    record = _run_record(folder)
    after = folder / record["result"] if record.get("result") else None
    if after is None or not after.is_file():
        found = sorted(folder.glob("*.kicad_pcb"))
        after = found[0] if found else None
    before = None
    given = record.get("input")
    if given:
        here = Path(given)
        tries = [here] if here.is_absolute() else [folder / here, Path.cwd() / here,
                                                   Path(__file__).resolve().parents[2] / here]
        before = next((p for p in tries if p.is_file()), None)
    return before, after


def live_board(run_folder) -> Optional[Path]:
    """The newest board a run has written so far (<run>/work/pcbx_out/**: one per block as it is placed and
    routed), else the run's working board; None when there is none yet. While the router works, its own snapshot
    (work/pcbx_out/route_live/, about once a minute and at the end of each stage - B-807) is the live board: the
    other scratch boards of a route stage (its input, refills) would show the board without its new copper."""
    folder = Path(run_folder)
    live = sorted((folder / "work" / "pcbx_out" / "route_live").glob("*.kicad_pcb"))
    if live:
        return live[0]                      # written beside and moved over: never half a file
    for root in (folder / "work" / "pcbx_out", folder / "work"):
        if not root.is_dir():
            continue
        pattern = "**/*.kicad_pcb" if root.name == "pcbx_out" else "*.kicad_pcb"
        found = []
        for path in root.glob(pattern):
            if "before" in path.relative_to(root).parts[:-1]:
                continue                                         # the gate's copy of the input, not the run's state
            try:
                found.append((path.stat().st_mtime, path))
            except OSError:
                continue
        if found:
            found.sort(reverse=True)
            settled = [path for stamp, path in found if time.time() - stamp >= SETTLE_S]
            return settled[0] if settled else found[0][1]        # a file written this very second may be half
    return None


_UUID_TEXT = re.compile(r'\((?:uuid|tstamp) "?([0-9a-fA-F-]{8,})"?\)')
_INPUT_UUIDS: "OrderedDict[str, frozenset]" = OrderedDict()


def _uuids_of(path: Path) -> frozenset:
    """Every uuid written in a board file (a fast scan; kept by path, time and size)."""
    stat = path.stat()
    key = f"{path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}"
    with _CACHE_LOCK:
        if key in _INPUT_UUIDS:
            return _INPUT_UUIDS[key]
    found = frozenset(_UUID_TEXT.findall(path.read_text(encoding="utf-8", errors="replace")))
    with _CACHE_LOCK:
        _INPUT_UUIDS[key] = found
        while len(_INPUT_UUIDS) > 6:
            _INPUT_UUIDS.popitem(last=False)
    return found


def run_svg(run_folder, which: str = "after", blocks=None, highlight=None, legend_rows=None, layers=None) -> str:
    """The picture of a run: "before" (its input), "after" (its result, the run's new copper lit, run.json
    new_items) or "live" (the newest board it has written; copper that its input did not have is lit). `blocks`
    defaults to the run's blocks.json. A picture that says so when the board is not there (yet)."""
    folder = Path(run_folder)
    if blocks is None and (folder / "blocks.json").is_file():
        try:
            blocks = json.loads((folder / "blocks.json").read_text(encoding="utf-8"))
        except ValueError:
            blocks = None
    before, after = run_boards(folder)
    new_items = None
    if which == "before":
        board = before
    elif which == "live":
        board = live_board(folder) or after
        if board is not None and before is not None and board != before:
            new_items = {"not_in": str(before)}
    else:
        board = after
        new_items = _run_record(folder).get("new_items") or None
    if board is None or not Path(board).is_file():
        return message_svg({"before": "the board this run started from is not there any more",
                            "live": "the run has written no board yet"}.get(which, "this run left no board"))
    if isinstance(layers, str):
        layers = [layer for layer in layers.split(",") if layer.strip()] or None
    edge = {"before": "over", "live": "none"}.get(which, "all")     # parts beside the outline: not placed YET
    if which != "live":
        return board_svg(board, blocks=blocks, highlight=highlight, new_items=new_items, legend=legend_rows,
                         layers=layers, edge=edge, names=which != "before")
    key = str(folder.resolve()) + "|" + ",".join(layers or [])
    try:
        svg = board_svg(board, blocks=blocks, highlight=highlight, new_items=new_items, legend=legend_rows,
                        layers=layers, edge=edge)
    except Exception:                       # the run is writing that file now: its last picture stands
        return _LAST_LIVE.get(key) or message_svg("the run is writing its board - the picture follows")
    with _CACHE_LOCK:
        _LAST_LIVE[key] = svg
        while len(_LAST_LIVE) > 4:
            _LAST_LIVE.pop(next(iter(_LAST_LIVE)))
    return svg


def message_svg(words: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 24" width="640" height="96">'
            f'<rect width="160" height="24" fill="{CANVAS}"/><text x="80" y="13" font-size="5" text-anchor="middle" '
            f'font-family="{FONT}" fill="{LEGEND_TEXT}">{html.escape(words)}</text></svg>')


# ---------------------------------------------------------------------------------------------- SVG pieces
def _n(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _ring(coords) -> str:
    pts = list(coords)
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 2:
        return ""
    return "M" + " ".join(f"{_n(x)} {_n(y)}" for x, y in pts) + "Z"


def _path_d(shape) -> str:
    """Path data of a shapely geometry: polygons as closed rings (holes included), lines as open lines."""
    if shape is None or shape.is_empty:
        return ""
    kind = shape.geom_type
    if kind == "Polygon":
        return _ring(shape.exterior.coords) + "".join(_ring(i.coords) for i in shape.interiors)
    if kind in ("MultiPolygon", "GeometryCollection", "MultiLineString"):
        return "".join(_path_d(g) for g in shape.geoms)
    if kind in ("LineString", "LinearRing"):
        pts = list(shape.coords)
        return "M" + " ".join(f"{_n(x)} {_n(y)}" for x, y in pts) if len(pts) > 1 else ""
    return ""


def _line_d(points: Sequence[Tuple[float, float]]) -> str:
    if len(points) < 2:
        return ""
    return "M" + " ".join(f"{_n(x)} {_n(y)}" for x, y in points)


def _layer_colour(layer: str, index: int = 0) -> str:
    if layer in LAYER_COLOURS:
        return LAYER_COLOURS[layer]
    fallback = list(LAYER_COLOURS.values())[2:]
    return fallback[index % len(fallback)]


def _copper_order(copper_layers: Sequence[str]) -> List[str]:
    """Drawing order: B.Cu at the bottom, the inner layers from the back, F.Cu on top."""
    inner = [layer for layer in copper_layers if layer not in ("F.Cu", "B.Cu")]
    return (["B.Cu"] if "B.Cu" in copper_layers else []) + list(reversed(inner)) + \
        (["F.Cu"] if "F.Cu" in copper_layers else [])


def _simple(shape, tolerance: float = 0.004):
    try:
        return shape.simplify(tolerance, preserve_topology=True)
    except Exception:
        return shape


# ---------------------------------------------------------------------------------------------- fast loading
# a zone's fill as KiCad 7-9 write it; it is most of a big file, and only its points are needed for a picture
_FILL = re.compile(r'\(filled_polygon\s*\(layer "([^"]*)"\)\s*(?:\(island\)\s*)?\(pts\s*((?:\(xy [^()]*\)\s*)*)\)\s*\)')
_XY = re.compile(r"\(xy (-?[\d.]+) (-?[\d.]+)\)")
_TRIM = re.compile(r"(\.\d{3})\d+")


def _fill_d(points_text: str) -> str:
    pairs = _XY.findall(points_text)
    if len(pairs) < 3:
        return ""
    return _TRIM.sub(r"\1", "M" + " ".join(a + " " + b for a, b in pairs) + "Z")


def _load(path: Path):
    """(Board, fills): the board read with each zone fill replaced by (pcbx_fill N); fills[N] = (layer, path d)."""
    from .. import holdout, sexpr
    from ..board import Board
    holdout.guard(path)
    text = path.read_text(encoding="utf-8")
    fills: List[Tuple[str, str]] = []

    def keep(match) -> str:
        fills.append((match.group(1), _fill_d(match.group(2))))
        return f"(pcbx_fill {len(fills) - 1})"

    board = Board.from_document(sexpr.loads(_FILL.sub(keep, text)))
    board.path = path
    return board, fills


# ---------------------------------------------------------------------------------------------- the drawing
_CACHE: "OrderedDict[str, str]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_DRAWING: Dict[str, threading.Lock] = {}


def svg_version(board_path) -> str:
    """A short tag that changes when the board file changes (for an ETag / a page's cache-buster)."""
    path = Path(board_path)
    stat = path.stat()
    return hashlib.sha1(f"{path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}".encode("utf-8")).hexdigest()[:16]


def _key(path: Path, *options) -> str:
    blob = json.dumps([svg_version(path), options], sort_keys=True, default=str)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


def _new_ids(new_items) -> Optional[set]:
    """The uuids to light: run.json new_items {"tracks", "vias", "zones"}, a list of uuids, or {"not_in": board}
    (every item the given board does not have)."""
    if not new_items:
        return None
    if isinstance(new_items, dict):
        if new_items.get("not_in"):
            return {"__not_in__"}
        ids = set()
        for key in ("tracks", "vias", "zones"):
            ids.update(str(u) for u in new_items.get(key) or [])
        return ids
    return {str(u) for u in new_items}


def board_svg(board_path, blocks=None, highlight=None, new_items=None, legend=None, layers=None,
              edge: str = "over", names: bool = True) -> str:
    """The board as SVG text (see the module text). `blocks`: blocks.json as read (dict) or its list of blocks;
    `legend`: draw the blocks' legend (default: when there are blocks); `layers`: only these copper layers
    (e.g. ["In3.Cu"] for the supply regions; default: all); `edge`: which parts to mark red - "all" (over the
    edge and wholly off the board: a result), "over" (only those over the edge: parts beside the outline are
    not placed yet) or "none"; `names`: frame each block whose parts lie together and write its name there
    (not on a board the run has not placed yet)."""
    path = Path(board_path)
    lit = highlight if highlight is None or isinstance(highlight, str) else sorted(highlight)
    key = _key(path, blocks, lit, new_items, legend, sorted(layers) if layers else None, edge, names)
    with _CACHE_LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return _CACHE[key]
        gate = _DRAWING.setdefault(key, threading.Lock())
    with gate:                                    # one drawing per board, however many requests wait for it
        with _CACHE_LOCK:
            if key in _CACHE:
                return _CACHE[key]
        board, fills = _load(path)
        known = None
        if isinstance(new_items, dict) and new_items.get("not_in"):
            other = Path(new_items["not_in"])
            known = _uuids_of(other) if other.is_file() else None
        svg = draw(board, blocks=blocks, highlight=highlight, new_items=new_items, legend=legend, fills=fills,
                   known=known, layers=layers, edge=edge, names=names)
        with _CACHE_LOCK:
            _CACHE[key] = svg
            while len(_CACHE) > 16:
                _CACHE.popitem(last=False)
            _DRAWING.pop(key, None)
    return svg


def _bounds(board) -> Tuple[float, float, float, float]:
    xs: List[float] = []
    ys: List[float] = []
    for line in board.edge_lines:
        for x, y in line:
            xs.append(x)
            ys.append(y)
    for fp in board.footprints:
        court = fp.courtyard()
        if court is not None and not court.is_empty:
            b = court.bounds
            xs.extend((b[0], b[2]))
            ys.extend((b[1], b[3]))
        else:
            xs.append(fp.x)
            ys.append(fp.y)
    for track in board.tracks:
        for x, y in (track.start, track.end):
            xs.append(x)
            ys.append(y)
    for via in board.vias:
        xs.append(via.x)
        ys.append(via.y)
    if not xs:
        return 0.0, 0.0, 10.0, 10.0
    return min(xs), min(ys), max(xs), max(ys)


def _text_w(text: str, size: float, bold: bool = False) -> float:
    """About how wide `text` is in the picture's font (Segoe UI); a little generous so words never leave their box."""
    wide = sum(1 for c in text if c.isupper() or c in "mwMW%@")
    narrow = sum(1 for c in text if c in "il1.,:;'|()[] ")
    rest = len(text) - wide - narrow
    return size * (0.62 * wide + 0.33 * narrow + 0.56 * rest) * (1.06 if bold else 1.0)


def _part_shape(fp):
    """The part's outline: its courtyard (the footprint's own fallback when it draws none), else a 1 mm square at
    its origin."""
    try:
        court = fp.courtyard()
    except Exception:
        court = None
    if court is None or court.is_empty or court.area <= 0:
        from shapely.geometry import box
        return box(fp.x - 0.5, fp.y - 0.5, fp.x + 0.5, fp.y + 0.5)
    return court


def _corners(shape) -> List[Tuple[float, float]]:
    if shape.geom_type == "Polygon":
        return list(shape.exterior.coords)
    out: List[Tuple[float, float]] = []
    for piece in getattr(shape, "geoms", []):
        out.extend(_corners(piece))
    return out


def _is_connector(ref: str) -> bool:
    return bool(re.match(r"^(J|P|CN|X|USB|CON)\d", ref or "", re.I))


def _is_mounting(ref: str) -> bool:
    return bool(re.match(r"^(H|MH|MK|FID)\d", ref or "", re.I))


EDGE_TOLERANCE = 0.5      # mm a courtyard may stick out (its own margin round the body: 0.25 - 0.5 mm) unmarked


def parts_over_edge(board, tolerance: float = EDGE_TOLERANCE) -> List[dict]:
    """The parts whose outline (courtyard) leaves the board - KiCad's design check does not report this:
    [{"ref", "state": "over" (sticks out more than `tolerance` mm) | "off" (wholly beside the board), "by_mm" (how
    far it sticks out), "connector", "meant" (a connector or a mounting hole: often meant to sit at the edge -
    "check", not "wrong")}]. `board`: a loaded Board or a path; [] without one closed outline."""
    if not hasattr(board, "footprints"):
        board, _ = _load(Path(board))
    try:
        outline = board.outline
    except Exception:
        outline = None
    if outline is None or outline.is_empty:
        return []
    from shapely.geometry import Point
    from shapely.prepared import prep
    inside = prep(outline)
    found = []
    for fp in board.footprints:
        shape = _part_shape(fp)
        if inside.contains(shape):
            continue
        try:
            over = shape.difference(outline)
        except Exception:
            continue
        if over.area < 0.01:
            continue
        if shape.area - over.area < 0.01:
            state, by = "off", 0.0
        else:
            state = "over"
            by = max(outline.distance(Point(x, y)) for x, y in _corners(shape))
            if by <= tolerance:
                continue
        found.append({"ref": fp.ref, "state": state, "by_mm": round(by, 1), "connector": _is_connector(fp.ref),
                      "meant": _is_connector(fp.ref) or _is_mounting(fp.ref)})
    return found


def _clusters(boxes: List[Tuple[float, float, float, float]], gap: float) -> List[List[int]]:
    """Groups of boxes that lie within `gap` of each other (a block placed together is one group)."""
    parent = list(range(len(boxes)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(boxes):
        for j in range(i + 1, len(boxes)):
            b = boxes[j]
            if a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]:
                parent[root(i)] = root(j)
    groups: Dict[int, List[int]] = {}
    for i in range(len(boxes)):
        groups.setdefault(root(i), []).append(i)
    return list(groups.values())


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _dash(layer: str, width: float) -> str:
    """B.Cu tracks dashed (the layer key says so): the gap allows for the round caps."""
    if layer != "B.Cu":
        return ""
    gap = max(0.35, 1.1 * width) + width
    dash = max(0.7, 2.4 * width)
    return f' stroke-dasharray="{_n(dash)} {_n(gap)}"'


def _layer_words(layer: str) -> str:
    return {"F.Cu": "F.Cu (top)", "B.Cu": "B.Cu (bottom)"}.get(layer, f"{layer} (inner)")


def draw(board, blocks=None, highlight=None, new_items=None, legend=None, fills=None, known=None, layers=None,
         edge: str = "over", names: bool = True) -> str:
    """The SVG of a loaded pcbx.board.Board (board_svg reads the file fast and keeps the result). `fills`: the
    zone fills `_load` took out; `known`: the uuids of the board new copper is measured against; `edge`: see
    board_svg."""
    import math
    names_on = names
    colours = block_colours(blocks)
    titles = block_titles(blocks)
    of_ref = ref_blocks(blocks)
    anchors = {str(b.get("id")): str(b.get("anchor") or "") for b in _blocks_list(blocks)}
    rank = {block_id: i for i, block_id in enumerate(block_order(blocks))}
    fixed = set(fixed_refs(blocks))
    lit = _lit(highlight, blocks)
    new_ids = _new_ids(new_items)
    if new_ids == {"__not_in__"}:
        new_ids = None if known is None else "known"

    def is_new(uuid) -> bool:
        if new_ids is None:
            return False
        if new_ids == "known":
            return bool(uuid) and uuid not in known
        return uuid in new_ids

    copper = list(getattr(board, "copper_layers", []) or ["F.Cu", "B.Cu"])
    shown = {str(layer) for layer in layers} & set(copper) if layers else None
    order = [layer for layer in _copper_order(copper) if shown is None or layer in shown]
    rows = legend_rows_of(blocks) if (legend or (legend is None and blocks)) else []
    bx0, by0, bx1, by1 = _bounds(board)
    span = max(bx1 - bx0, by1 - by0, 1.0)
    margin = max(1.0, 0.03 * span)
    try:
        outline = board.outline
    except Exception:
        outline = None
    if outline is not None and not outline.is_empty:
        ox0, oy0, ox1, oy1 = outline.bounds
        span = max(ox1 - ox0, oy1 - oy0, 1.0)      # the words sized to the board, not to parts left far beside it
    fs = min(5.0, max(0.8, 0.033 * span))           # the words on the picture: names, marks, legend, key
    label_h = fs * 1.45

    parts = []
    for fp in board.footprints:
        shape = _part_shape(fp)
        block = of_ref.get(fp.ref)
        colour = colours.get(block) if block else (FIXED_COLOUR if fp.ref in fixed else None)
        parts.append((fp, shape, block, colour))

    flagged: Dict[str, dict] = {}
    if edge in ("all", "over"):
        for row in parts_over_edge(board):
            if row["state"] == "over" or edge == "all":
                flagged[row["ref"]] = row

    taken: List[Tuple[float, float, float, float]] = []          # the word boxes placed so far

    def place(candidates, width: float, height: float):
        """The first free place of a word box; None when every place is taken (then the words stay in the
        part's hover title, the legend and the key - never one on top of another)."""
        for x, y in candidates:
            box = (x, y, x + width, y + height)
            if not any(_overlap(box, other) for other in taken):
                taken.append(box)
                return box
        return None

    # the marks of parts over the edge first (they matter most), then the blocks' names at their frames
    marks = []
    for fp, shape, block, colour in parts:
        row = flagged.get(fp.ref)
        if not row:
            continue
        words = f"{fp.ref} over the edge" if row["state"] == "over" else f"{fp.ref} off the board"
        width = _text_w(words, fs, bold=True) + fs * 0.9
        sx0, sy0, sx1, sy1 = shape.bounds
        cx, cy = (sx0 + sx1) / 2, (sy0 + sy1) / 2
        box = place([(cx - width / 2, sy0 - label_h - 0.2 * fs), (cx - width / 2, sy1 + 0.2 * fs),
                     (sx1 + 0.2 * fs, cy - label_h / 2), (sx0 - width - 0.2 * fs, cy - label_h / 2)], width, label_h)
        if box is not None:
            marks.append((fp, shape, row, words, box))

    frames = []                       # (block, colour, box, dashed)
    by_block: Dict[str, List[Tuple[float, float, float, float]]] = {}
    refs_of: Dict[str, List[str]] = {}
    for fp, shape, block, colour in parts:
        if block and colour:
            by_block.setdefault(block, []).append(shape.bounds)
            refs_of.setdefault(block, []).append(fp.ref)
    gap = max(1.0, 0.04 * span)
    pad = 0.3 * fs
    for block in sorted(by_block, key=lambda b: rank.get(b, 1 << 20)) if names_on else []:
        boxes, refs = by_block[block], refs_of[block]
        groups = _clusters(boxes, gap)
        if len(boxes) < 2 or len(groups) > 2:
            continue                  # one part (its own name is on it) or spread out: its colour, legend, title
        main = anchors.get(block) or ""
        named = next((g for g in groups if any(refs[i] == main for i in g)), max(groups, key=len))
        for members in groups:
            frames.append((block, colours[block],
                           (min(boxes[i][0] for i in members) - pad, min(boxes[i][1] for i in members) - pad,
                            max(boxes[i][2] for i in members) + pad, max(boxes[i][3] for i in members) + pad),
                           rank.get(block, 0) >= len(PALETTE), members is named))
    names = []
    for block, colour, (fx0, fy0, fx1, fy1), dashed, labelled in frames:
        if not labelled:
            continue                  # a group in two pieces: named once, at its main part
        words = titles.get(block, block)
        width = fs * 1.55 + _text_w(words, fs, bold=True) + fs * 0.4
        box = place([(fx0, fy0 - label_h - 0.15 * fs), (fx0, fy1 + 0.15 * fs), (fx0 + 0.25 * fs, fy0 + 0.25 * fs),
                     (fx1 - width, fy0 - label_h - 0.15 * fs), (fx1 - width, fy1 + 0.15 * fs)], width, label_h)
        if box is not None:
            names.append((block, colour, words, box))

    x0 = min([bx0 - margin] + [b[0] - 0.3 * fs for b in taken])
    y0 = min([by0 - margin] + [b[1] - 0.3 * fs for b in taken])
    x1 = max([bx1 + margin] + [b[2] + 0.3 * fs for b in taken])
    y1 = max([by1 + margin] + [b[3] + 0.3 * fs for b in taken])
    board_w, board_h = x1 - x0, y1 - y0

    # the legend beside the board, in as many columns as its height needs
    step = fs * 1.55
    legend_w = legend_h = 0.0
    texts = [f"{r.get('title') or block_title(r['id'])}: {r['count']} part{'' if r['count'] == 1 else 's'}"
             for r in rows]
    col_w = fs * 2.4 + max((_text_w(t, fs) for t in texts), default=0.0)
    per_col = max(1, int((board_h - fs) // step))
    # beside a tall board; under a wide one, in as many columns as fit - so a half-width picture keeps the legend
    # as large as the board's own words
    beside = bool(rows) and board_h > board_w * 1.25 and math.ceil(len(rows) / per_col) <= 2
    if rows and beside:
        legend_w = math.ceil(len(rows) / per_col) * col_w + fs * 0.4
    elif rows:
        columns = max(1, min(len(rows), int(board_w // col_w)))
        per_col = math.ceil(len(rows) / columns)
        legend_h = per_col * step + fs * 0.6
    width = board_w + legend_w

    # the layer key: one sample per copper layer drawn, then vias, new copper and parts over the edge
    key_items: List[Tuple[str, str, str]] = []      # (kind, colour, words)
    drawn_layers = {t.layer for t in board.tracks} | {l for z in board.zones if not z.is_rule_area
                                                       for l in (z.active_layers or [])}
    for fp in board.footprints:
        for pad_item in fp.pads:
            try:
                drawn_layers.update(pad_item.copper_layers)
            except Exception:
                continue
    colour_of = {layer: _layer_colour(layer, i) for i, layer in enumerate(copper)}
    for layer in reversed(order):                    # F.Cu first, as KiCad lists them
        if layer in drawn_layers:
            key_items.append(("dash" if layer == "B.Cu" else "line", colour_of[layer], _layer_words(layer)))
    if any(shown is None or shown & set(v.layers) for v in board.vias):
        key_items.append(("via", VIA, "via"))
    if new_ids is not None:
        key_items.append(("new", NEW_GLOW, "new copper of this run"))
    over_count = sum(1 for v in flagged.values() if v["state"] == "over")
    if over_count:
        key_items.append(("over", OVER_EDGE, f"over the board edge ({over_count})"))
    if len(flagged) - over_count:
        key_items.append(("over", OVER_EDGE, f"off the board ({len(flagged) - over_count})"))
    key_rows: List[List[Tuple[float, Tuple[str, str, str]]]] = [[]]
    cursor = fs * 0.5
    for item in key_items:
        item_w = fs * 2.6 + _text_w(item[2], fs) + fs * 1.2
        if key_rows[-1] and cursor + item_w > width:
            key_rows.append([])
            cursor = fs * 0.5
        key_rows[-1].append((cursor, item))
        cursor += item_w
    key_h = (len(key_rows) * step + fs * 0.5) if key_items else 0.0
    height = board_h + legend_h + key_h
    scale = PIXELS / max(width, height)
    name = html.escape(board.path.stem if board.path else "board")
    outline_box = " ".join(_n(v) for v in outline.bounds) if outline is not None and not outline.is_empty else ""
    hatch = max(0.35, fs * 0.4)
    out: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{_n(x0)} {_n(y0)} {_n(width)} {_n(height)}" '
        f'width="{round(width * scale)}" height="{round(height * scale)}" data-board="{name}" data-units="mm" '
        f'data-layers="{html.escape(",".join(order))}" data-outline="{outline_box}" '
        f'data-over-edge="{html.escape(",".join(r for r, v in flagged.items() if v["state"] == "over"))}" '
        f'data-off-board="{html.escape(",".join(r for r, v in flagged.items() if v["state"] == "off"))}" '
        f'font-family="{FONT}">',
        f'<title>{name}</title>',
        f'<defs><pattern id="pcbx-over-hatch" patternUnits="userSpaceOnUse" width="{_n(hatch)}" height="{_n(hatch)}" '
        f'patternTransform="rotate(45)"><rect width="{_n(hatch)}" height="{_n(hatch)}" fill="{OVER_EDGE_FILL}" '
        f'fill-opacity="0.35"/><path d="M0 0V{_n(hatch)}" stroke="{OVER_EDGE}" stroke-width="{_n(hatch * 0.45)}"/>'
        f'</pattern></defs>',
        f'<rect x="{_n(x0)}" y="{_n(y0)}" width="{_n(width)}" height="{_n(height)}" fill="{CANVAS}"/>',
    ]
    if outline is not None and not outline.is_empty:
        out.append(f'<path d="{_path_d(outline)}" fill="#ffffff" fill-opacity="0.045" fill-rule="evenodd"/>')

    # the parts' tints, under the copper
    out.append('<g id="tints">')
    for fp, shape, block, colour in parts:
        if not colour:
            continue
        strong = lit is not None and fp.ref in lit
        faded = lit is not None and fp.ref not in lit
        opacity = 0.5 if strong else (0.1 if faded else 0.26)
        tag = f' data-block="{html.escape(block)}"' if block else ""
        out.append(f'<path d="{_path_d(shape)}" fill="{colour}" fill-opacity="{opacity}" '
                   f'data-ref="{html.escape(fp.ref)}"{tag}/>')
    out.append('</g>')

    # zone fills (the new ones stronger)
    out.append('<g id="zones">')
    for layer in order:
        old, new, unfilled = [], [], []
        for zone in board.zones:
            if zone.is_rule_area or layer not in (zone.active_layers or []):
                continue
            pieces = []
            if fills is not None:
                for stub in zone.node.children("pcbx_fill"):
                    fill_layer, d = fills[int(stub.values()[0])]
                    if fill_layer == layer and d:
                        pieces.append(d)
            if not pieces:
                pieces = [_ring(r) for r in zone.fill_rings(layer)]
            if pieces:
                (new if is_new(zone.uuid) else old).extend(pieces)
            elif zone.outline is not None and not zone.outline.is_empty:
                unfilled.append(_path_d(zone.outline))
        if old:
            opacity = "0.22" if new_ids is not None else "0.32"
            out.append(f'<path d="{"".join(old)}" fill="{colour_of[layer]}" fill-opacity="{opacity}" data-layer="{layer}"/>')
        if new:
            out.append(f'<path d="{"".join(new)}" fill="{colour_of[layer]}" fill-opacity="0.5" data-layer="{layer}" '
                       f'data-new="1"/>')
        if unfilled:
            out.append(f'<path d="{"".join(unfilled)}" fill="none" stroke="{colour_of[layer]}" stroke-opacity="0.6" '
                       f'stroke-width="1" stroke-dasharray="4 3" vector-effect="non-scaling-stroke" data-layer="{layer}"/>')
    out.append('</g>')

    # tracks, one path per layer and width (B.Cu dashed); the run's new copper above the old, with a light halo
    old_tracks: Dict[str, Dict[float, List[str]]] = {}
    new_tracks: Dict[str, Dict[float, List[str]]] = {}
    count_new = 0
    for track in board.tracks:
        target = new_tracks if is_new(track.uuid) else old_tracks
        count_new += target is new_tracks
        target.setdefault(track.layer, {}).setdefault(round(track.width, 4), []).append(_line_d(track.points))
    out.append('<g id="tracks" fill="none" stroke-linecap="round" stroke-linejoin="round">')
    for layer in order:
        if layer not in old_tracks:
            continue
        opacity = 0.92 if layer == "F.Cu" else 0.8
        if new_ids is not None:
            opacity = 0.42
        out.append(f'<g stroke="{colour_of[layer]}" stroke-opacity="{opacity}" data-layer="{layer}">')
        for width_mm, pieces in sorted(old_tracks[layer].items()):
            out.append(f'<path d="{"".join(pieces)}" stroke-width="{_n(width_mm)}"{_dash(layer, width_mm)}/>')
        out.append('</g>')
    if new_tracks:
        out.append(f'<g id="new-copper" data-new="1"><title>{count_new} new tracks</title>')
        for layer in order:
            for width_mm, pieces in sorted(new_tracks.get(layer, {}).items()):
                d = "".join(pieces)
                out.append(f'<path d="{d}" stroke="{NEW_GLOW}" stroke-opacity="0.3" '
                           f'stroke-width="{_n(width_mm + max(0.2, width_mm * 0.8))}"/>')
                out.append(f'<path d="{d}" stroke="{colour_of[layer]}" stroke-width="{_n(width_mm)}" '
                           f'data-layer="{layer}"{_dash(layer, width_mm)}/>')
        out.append('</g>')
    out.append('</g>')

    # pads: back, inner-only, through-hole, front; then the holes
    groups: Dict[str, List[str]] = {"B": [], "TH": [], "IN": [], "F": []}
    holes: List[str] = []
    npth: List[str] = []
    for fp in board.footprints:
        for pad_item in fp.pads:
            try:
                pad_layers = pad_item.copper_layers
                hole = pad_item.hole()
            except Exception:
                continue
            if hole is not None and not hole.is_empty:
                (holes if pad_item.kind != "np_thru_hole" else npth).append(_path_d(_simple(hole)))
            if not pad_layers or (shown is not None and not shown & set(pad_layers)):
                continue
            try:
                shape = pad_item.polygon()
            except Exception:
                continue
            if shape is None or shape.is_empty:
                continue
            if pad_item.kind == "thru_hole" or len(pad_layers) > 1:
                group = "TH"
            elif "F.Cu" in pad_layers:
                group = "F"
            elif "B.Cu" in pad_layers:
                group = "B"
            else:
                group = "IN"
            groups[group].append(_path_d(_simple(shape)))
    out.append('<g id="pads">')
    pad_colours = {"B": LAYER_COLOURS["B.Cu"], "TH": PTH_PAD, "IN": LAYER_COLOURS["In1.Cu"], "F": LAYER_COLOURS["F.Cu"]}
    pad_layer_names = {"B": "B.Cu", "IN": "inner", "TH": "through", "F": "F.Cu"}
    for group in ("B", "IN", "TH", "F"):
        if groups[group]:
            out.append(f'<path d="{"".join(groups[group])}" fill="{pad_colours[group]}" '
                       f'data-layer="{pad_layer_names[group]}"/>')
    if holes:
        out.append(f'<path d="{"".join(holes)}" fill="{HOLE}"/>')
    if npth:
        out.append(f'<path d="{"".join(npth)}" fill="{HOLE}" stroke="{NPTH}" stroke-width="1" '
                   f'vector-effect="non-scaling-stroke"/>')
    out.append('</g>')

    # vias (the new ones ringed)
    vias = [v for v in board.vias if shown is None or shown & set(v.layers)]
    if vias:
        fresh = [v for v in vias if is_new(v.uuid)]
        out.append(f'<g id="vias"><g fill="{VIA}" fill-opacity="0.9">')
        out.extend(f'<circle cx="{_n(v.x)}" cy="{_n(v.y)}" r="{_n(v.size / 2)}"/>' for v in vias)
        out.append(f'</g><g fill="{HOLE}">')
        out.extend(f'<circle cx="{_n(v.x)}" cy="{_n(v.y)}" r="{_n(v.drill / 2)}"/>' for v in vias if v.drill)
        out.append('</g>')
        if fresh:
            out.append(f'<g fill="none" stroke="{NEW_GLOW}" data-new="1"><title>{len(fresh)} new vias</title>')
            out.extend(f'<circle cx="{_n(v.x)}" cy="{_n(v.y)}" r="{_n(v.size / 2 + 0.08)}" stroke-width="1.4" '
                       f'vector-effect="non-scaling-stroke"/>' for v in fresh)
            out.append('</g>')
        out.append('</g>')

    # the outline
    edge_d = "".join(_line_d(line) for line in board.edge_lines)
    if edge_d:
        out.append(f'<path id="outline" d="{edge_d}" fill="none" stroke="{EDGE}" stroke-width="1.6" '
                   f'stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>')

    # each block's frame (where its parts lie together)
    lit_blocks = {of_ref.get(r) for r in lit} if lit is not None else None
    out.append(f'<g id="blocks" fill="none" stroke-width="{_n(max(0.12, fs * 0.1))}">')
    for block, colour, (fx0, fy0, fx1, fy1), dashed, labelled in frames:
        faded = lit_blocks is not None and block not in lit_blocks
        extra = f' stroke-dasharray="{_n(fs * 0.6)} {_n(fs * 0.35)}"' if dashed else ""
        extra += ' opacity="0.35"' if faded else ""
        out.append(f'<rect x="{_n(fx0)}" y="{_n(fy0)}" width="{_n(fx1 - fx0)}" height="{_n(fy1 - fy0)}" '
                   f'rx="{_n(fs * 0.3)}" stroke="{colour}" data-block="{html.escape(block)}" data-frame="1"{extra}/>')
    out.append('</g>')

    # courtyard outlines and labels, one group per part (hover title, data attributes)
    out.append('<g id="parts">')
    for fp, shape, block, colour in parts:
        side = "B" if (fp.side or "").startswith("B") else "F"
        strong = lit is not None and fp.ref in lit
        faded = lit is not None and fp.ref not in lit
        row = flagged.get(fp.ref)
        stroke = "#ffffff" if strong else (colour or COURTYARD[side])
        stroke_width = "2.4" if strong else "1.1"
        if row:
            stroke = CHECK_EDGE if row["meant"] else OVER_EDGE
            stroke_width = "2.6"
        said = [f"{fp.ref} ({fp.value})" if fp.value else fp.ref]
        if block:
            said.append(titles.get(block, block))
        elif fp.ref in fixed:
            said.append("kept in place")
        if side == "B":
            said.append("on the bottom side")
        if row and row["state"] == "over":
            said.append(f"sticks out {row['by_mm']:g} mm over the board edge"
                        + (" - check: fine only if it is meant to overhang" if row["meant"] else ""))
        elif row:
            said.append("not on the board")
        attrs = f'data-ref="{html.escape(fp.ref)}" data-side="{side}"'
        if block:
            attrs += f' data-block="{html.escape(block)}"'
            if anchors.get(block):
                attrs += f' data-anchor="{html.escape(anchors[block])}"'
        elif fp.ref in fixed:
            attrs += f' data-block="{FIXED_ID}"'
        if row:
            attrs += f' data-edge="{row["state"]}"'
        if faded:
            attrs += ' opacity="0.35"'
        out.append(f'<g {attrs}><title>{html.escape(" - ".join(said))}</title>')
        if row:
            try:
                over = shape.difference(outline) if row["state"] == "over" else shape
                out.append(f'<path d="{_path_d(over)}" fill="url(#pcbx-over-hatch)"/>')
            except Exception:
                pass
        out.append(f'<path d="{_path_d(shape)}" fill="#000000" fill-opacity="0" stroke="{stroke}" '
                   f'stroke-opacity="0.95" stroke-width="{stroke_width}" vector-effect="non-scaling-stroke"/>')
        sx0, sy0, sx1, sy1 = shape.bounds
        label = fp.ref or ""
        if label:
            w, h = sx1 - sx0, sy1 - sy0
            size_ref = max(0.45, min(1.6, 0.3 * min(w, h), 0.95 * w / max(1, len(label)) / 0.62))
            out.append(f'<text x="{_n((sx0 + sx1) / 2)}" y="{_n((sy0 + sy1) / 2)}" font-size="{_n(size_ref)}" '
                       f'text-anchor="middle" dominant-baseline="central" fill="{SILK[side]}" stroke="{CANVAS}" '
                       f'stroke-width="{_n(size_ref * 0.22)}" stroke-opacity="0.85" paint-order="stroke" '
                       f'font-weight="600">{html.escape(label)}</text>')
        out.append('</g>')
    out.append('</g>')

    # the blocks' names, on a dark label with the block's colour at its left
    out.append(f'<g id="block-names" font-size="{_n(fs)}" font-weight="600">')
    for block, colour, words, (lx0, ly0, lx1, ly1) in names:
        faded = lit_blocks is not None and block not in lit_blocks
        dim = ' opacity="0.35"' if faded else ""
        out.append(f'<g data-block="{html.escape(block)}" data-label="1"{dim}>'
                   f'<rect x="{_n(lx0)}" y="{_n(ly0)}" width="{_n(lx1 - lx0)}" height="{_n(ly1 - ly0)}" '
                   f'rx="{_n(fs * 0.3)}" fill="{CANVAS}" fill-opacity="0.88" stroke="{colour}" '
                   f'stroke-width="{_n(max(0.08, fs * 0.08))}"/>'
                   f'<rect x="{_n(lx0 + fs * 0.3)}" y="{_n(ly0 + (label_h - fs * 0.9) / 2)}" width="{_n(fs * 0.9)}" '
                   f'height="{_n(fs * 0.9)}" rx="{_n(fs * 0.15)}" fill="{colour}"/>'
                   f'<text x="{_n(lx0 + fs * 1.55)}" y="{_n(ly0 + label_h / 2)}" dominant-baseline="central" '
                   f'fill="{LABEL_TEXT}">{html.escape(words)}</text></g>')
    out.append('</g>')

    # the parts over the edge: a red (a connector: amber) label in words
    if marks:
        out.append(f'<g id="edge-marks" font-size="{_n(fs)}" font-weight="700">')
        for fp, shape, row, words, (lx0, ly0, lx1, ly1) in marks:
            fill, ink = (CHECK_EDGE, "#1a1a1a") if row["meant"] else (OVER_EDGE_FILL, "#ffffff")
            out.append(f'<g data-ref="{html.escape(fp.ref)}" data-edge="{row["state"]}">'
                       f'<rect x="{_n(lx0)}" y="{_n(ly0)}" width="{_n(lx1 - lx0)}" height="{_n(ly1 - ly0)}" '
                       f'rx="{_n(fs * 0.3)}" fill="{fill}"/>'
                       f'<text x="{_n((lx0 + lx1) / 2)}" y="{_n(ly0 + label_h / 2)}" text-anchor="middle" '
                       f'dominant-baseline="central" fill="{ink}">{html.escape(words)}</text></g>')
        out.append('</g>')

    # the legend of the blocks
    if rows:
        if beside:
            lx, ly = x1 + fs * 0.2, y0 + fs * 0.5
        else:
            lx, ly = x0 + fs * 0.3, y1 + fs * 0.3
        out.append(f'<g id="legend" font-size="{_n(fs)}" fill="{LEGEND_TEXT}">')
        for i, (row, words) in enumerate(zip(rows, texts)):
            column, line = divmod(i, max(1, per_col))
            tx, ty = lx + column * col_w, ly + line * step
            title = html.escape(f"{words}: {', '.join(row['parts'])}")
            out.append(f'<g data-block="{html.escape(row["id"])}" data-legend="1"><title>{title}</title>'
                       f'<rect x="{_n(tx + fs * 0.3)}" y="{_n(ty + fs * 0.1)}" width="{_n(fs * 1.1)}" '
                       f'height="{_n(fs * 1.1)}" rx="{_n(fs * 0.2)}" fill="{row["colour"]}"/>'
                       f'<text x="{_n(tx + fs * 1.9)}" y="{_n(ty + fs * 0.65)}" dominant-baseline="central">'
                       f'{html.escape(words)}</text></g>')
        out.append('</g>')

    # the layer key
    if key_items:
        top = y1 + legend_h
        out.append(f'<g id="layer-key" font-size="{_n(fs)}" fill="{LEGEND_TEXT}">')
        for r, row_items in enumerate(key_rows):
            cy = top + fs * 0.25 + r * step + step / 2
            for cursor, (kind, colour, words) in row_items:
                sx = x0 + cursor
                if kind in ("line", "dash", "new"):
                    sw = max(0.15, fs * 0.28)
                    dash = (f' stroke-dasharray="{_n(fs * 0.55)} {_n(fs * 0.35 + sw)}"' if kind == "dash" else "")
                    glow = (f'<path d="M{_n(sx)} {_n(cy)}H{_n(sx + fs * 2.2)}" stroke="{NEW_GLOW}" stroke-opacity="0.3" '
                            f'stroke-width="{_n(sw * 2.4)}" stroke-linecap="round"/>' if kind == "new" else "")
                    out.append(f'<g data-key="{html.escape(words)}">{glow}<path d="M{_n(sx)} {_n(cy)}H{_n(sx + fs * 2.2)}" '
                               f'stroke="{LAYER_COLOURS["F.Cu"] if kind == "new" else colour}" stroke-width="{_n(sw)}" '
                               f'stroke-linecap="round"{dash}/>')
                elif kind == "via":
                    out.append(f'<g data-key="via"><circle cx="{_n(sx + fs * 1.1)}" cy="{_n(cy)}" r="{_n(fs * 0.45)}" '
                               f'fill="{VIA}"/><circle cx="{_n(sx + fs * 1.1)}" cy="{_n(cy)}" r="{_n(fs * 0.2)}" '
                               f'fill="{HOLE}"/>')
                else:
                    out.append(f'<g data-key="{html.escape(words)}"><rect x="{_n(sx + fs * 0.3)}" y="{_n(cy - fs * 0.5)}" '
                               f'width="{_n(fs * 1.6)}" height="{_n(fs)}" fill="url(#pcbx-over-hatch)" stroke="{OVER_EDGE}" '
                               f'stroke-width="{_n(max(0.1, fs * 0.1))}"/>')
                out.append(f'<text x="{_n(sx + fs * 2.6)}" y="{_n(cy)}" dominant-baseline="central">'
                           f'{html.escape(words)}</text></g>')
        out.append('</g>')
    out.append('</svg>')
    return "\n".join(out)


def area_overlay(svg: str, areas: Sequence[dict]) -> str:
    """The board picture with areas drawn on it: [{"id", "polygon": [[x, y], ...], "lit": bool}] - each a dashed
    outline with its name (the page's Areas panel drags new ones on the same mm coordinates)."""
    pieces = []
    for area in areas or []:
        points = [(float(x), float(y)) for x, y in (area.get("polygon") or [])]
        if len(points) < 3:
            continue
        colour = "#56b4e9" if area.get("lit") else "#f0e442"
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        size = max(0.9, min(3.0, 0.08 * max(max(xs) - min(xs), max(ys) - min(ys))))
        words = html.escape(str(area.get("id") or ""))
        pieces.append(f'<g data-area="{words}"><path d="{_ring(points)}" fill="{colour}" fill-opacity="0.1" '
                      f'stroke="{colour}" stroke-width="2" stroke-dasharray="6 4" vector-effect="non-scaling-stroke"/>'
                      f'<text x="{_n(min(xs) + size * 0.3)}" y="{_n(min(ys) + size * 1.1)}" font-size="{_n(size)}" '
                      f'font-weight="700" fill="{colour}" stroke="{CANVAS}" stroke-width="{_n(size * 0.2)}" '
                      f'paint-order="stroke">area {words}</text></g>')
    if not pieces:
        return svg
    end = svg.rfind("</svg>")
    return svg[:end] + '<g id="areas">' + "".join(pieces) + "</g>\n" + svg[end:]
