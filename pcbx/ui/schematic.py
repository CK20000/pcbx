"""
pcbx.ui.schematic - the schematic as KiCad draws it (kicad-cli sch export svg), each block's symbols tinted in the
block's colour: the same colours as on the board (pcbx.ui.draw.block_colours). Order 49.

    svgs  = pages(project_path, out_dir)            # [Path] in page order; beside each <name>.boxes.json
    boxes = symbol_boxes(svg_or_sch)                # {ref: [x0, y0, x1, y1]} in the SVG's own coordinates (mm)
    units = symbol_boxes(svg_or_sch, units=True)    # {ref: [[x0, y0, x1, y1], ...]} one box per drawn unit
    svg   = page_svg(board_path, page=0, blocks=None)   # str: page N (0 = the root sheet), cropped, tinted by block
    info  = page_list(board_path)                   # [{"index", "page", "name", "path", "refs"}]

The SVG of kicad-cli is in millimetres with the sheet's own origin, so a box from the .kicad_sch is a box in the
SVG. A symbol's box: its library body and pins for its unit, turned and mirrored as KiCad places it, with its
visible reference and value texts (from the hidden <text> KiCad writes beside its stroked text). Every sheet
instance is a page of its own (a sheet used twice: two pages, each with its own references). kicad-cli runs once
per schematic version (hidden window); its pages are kept under %TEMP%\\pcbx_ui\\schematic\\<key>\\. Nothing of
the project is written.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import re
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .. import sexpr
from . import draw

__all__ = ["pages", "symbol_boxes", "page_svg", "page_list", "page_count", "sheets", "root_schematic"]

Box = List[float]
MARGIN = 0.6           # mm around a symbol's body and pins
CROP_MARGIN = 6.0      # mm around everything drawn on a page

_LOCK = threading.Lock()


# ---------------------------------------------------------------------------------------------- the files
def root_schematic(project_path) -> Optional[Path]:
    """The root .kicad_sch of a project given by its .kicad_pro, .kicad_pcb, .kicad_sch or folder."""
    path = Path(project_path)
    if path.is_dir():
        pros = sorted(path.glob("*.kicad_pro"))
        path = pros[0] if pros else path / "none.kicad_pro"
    if path.suffix == ".kicad_sch" and path.is_file():
        return path
    candidate = path.with_suffix(".kicad_sch")
    return candidate if candidate.is_file() else None


def _props(node) -> Dict[str, str]:
    out = {}
    for prop in node.children("property"):
        values = prop.values()
        if len(values) >= 2:
            out.setdefault(values[0], values[1])
    return out


def _page_key(page: str):
    return (0, int(page), "") if str(page).isdigit() else (1, 0, str(page))


def sheets(root_sch) -> List[dict]:
    """Every sheet instance in page order: {"page", "file", "path" (instance path), "names", "svg" (kicad-cli's
    file name), "chain" (sheet uuids below the root)}."""
    root_sch = Path(root_sch)
    root_doc = sexpr.load(root_sch)
    root_uuid = root_doc.root.value("uuid") or ""
    root_page = "1"
    instances = root_doc.root.child("sheet_instances")
    if instances is not None:
        for entry in instances.children("path"):
            if entry.values() and entry.values()[0] == "/":
                root_page = entry.value("page") or "1"
    found = [{"page": root_page, "file": root_sch, "path": "/" + root_uuid, "names": [], "chain": [],
              "svg": root_sch.stem + ".svg", "doc": root_doc}]

    def walk(doc, file: Path, inst_path: str, names: List[str], chain: List[str], depth: int) -> None:
        if depth > 12:
            return
        for sheet in doc.root.children("sheet"):
            props = _props(sheet)
            name = props.get("Sheetname") or props.get("Sheet name") or ""
            fname = props.get("Sheetfile") or props.get("Sheet file") or ""
            if not fname:
                continue
            child = (file.parent / fname)
            if not child.is_file():
                child = root_sch.parent / fname
            if not child.is_file():
                continue
            uuid = sheet.value("uuid") or ""
            page = ""
            inst = sheet.child("instances")
            if inst is not None:
                for project in inst.children("project"):
                    for entry in project.children("path"):
                        if not page or (entry.values() and entry.values()[0] == inst_path):
                            page = entry.value("page") or page
            try:
                child_doc = sexpr.load(child)
            except Exception:
                continue
            here = f"{inst_path}/{uuid}"
            entry = {"page": page or str(len(found) + 1), "file": child, "path": here, "names": names + [name],
                     "chain": chain + [uuid], "svg": "-".join([root_sch.stem] + names + [name]) + ".svg",
                     "doc": child_doc}
            found.append(entry)
            walk(child_doc, child, here, names + [name], chain + [uuid], depth + 1)

    walk(root_doc, root_sch, "/" + root_uuid, [], [], 0)
    first, rest = found[0], found[1:]
    rest.sort(key=lambda s: _page_key(s["page"]))
    return [first] + rest


# ---------------------------------------------------------------------------------------------- symbol geometry
def _xy(node) -> Tuple[float, float]:
    values = node.floats() if node is not None else []
    return (values[0], values[1]) if len(values) >= 2 else (0.0, 0.0)


def _graphic_points(sub) -> List[Tuple[float, float]]:
    """Points that bound the drawings and pins of one library sub-symbol (library coordinates, y up)."""
    pts: List[Tuple[float, float]] = []
    for item in sub.children():
        head = item.head
        if head == "rectangle":
            pts += [_xy(item.child("start")), _xy(item.child("end"))]
        elif head in ("polyline", "bezier"):
            pts_node = item.child("pts")
            if pts_node is not None:
                pts += [_xy(xy) for xy in pts_node.children("xy")]
        elif head == "circle":
            cx, cy = _xy(item.child("center"))
            r = item.fvalue("radius", 0.0)
            pts += [(cx - r, cy - r), (cx + r, cy + r)]
        elif head == "arc":
            pts += [_xy(item.child(k)) for k in ("start", "mid", "end") if item.child(k) is not None]
        elif head in ("text", "text_box"):
            at = item.child("at")
            if at is not None:
                pts.append(_xy(at))
                size = item.child("size")
                if size is not None:
                    w, h = _xy(size)
                    pts.append((pts[-1][0] + w, pts[-1][1] - h))
        elif head == "pin":
            at = item.child("at")
            if at is None:
                continue
            values = at.floats()
            x, y = values[0], values[1]
            angle = math.radians(values[2] if len(values) > 2 else 0.0)
            length = item.fvalue("length", 0.0)
            pts += [(x, y), (x + length * math.cos(angle), y + length * math.sin(angle))]
    return pts


def _lib_points(lib: dict, name: str, unit: int, style: int, depth: int = 0) -> List[Tuple[float, float]]:
    node = lib.get(name)
    if node is None or depth > 4:
        return []
    pts: List[Tuple[float, float]] = []
    for sub in node.children("symbol"):
        match = re.search(r"_(\d+)_(\d+)$", sub.values()[0] if sub.values() else "")
        if match:
            u, s = int(match.group(1)), int(match.group(2))
            if u not in (0, unit) or s not in (0, style):
                continue
        pts += _graphic_points(sub)
    parent = node.value("extends")
    if not pts and parent:
        prefix = name.split(":", 1)[0] + ":" if ":" in name else ""
        pts = _lib_points(lib, prefix + parent, unit, style, depth + 1) or _lib_points(lib, parent, unit, style, depth + 1)
    return pts


def _place(points, x: float, y: float, angle: float, mirror: str) -> List[Tuple[float, float]]:
    """Library points (y up) as KiCad places them: y flipped, turned counter-clockwise on the sheet, then mirrored
    ("x": top-bottom, "y": left-right), then moved (KiCad's SCH_SYMBOL::SetOrientation order)."""
    a = math.radians(angle)
    c, s = round(math.cos(a), 9), round(math.sin(a), 9)
    out = []
    for px, py in points:
        sx, sy = px, -py
        rx, ry = sx * c + sy * s, -sx * s + sy * c
        if "x" in mirror:
            ry = -ry
        if "y" in mirror:
            rx = -rx
        out.append((x + rx, y + ry))
    return out


def _bbox(points) -> Optional[Box]:
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return [min(xs), min(ys), max(xs), max(ys)]


def _union(a: Optional[Box], b: Optional[Box]) -> Optional[Box]:
    if a is None:
        return list(b) if b else None
    if b is None:
        return a
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def _hidden(prop) -> bool:
    for node in [prop] + list(prop.children("effects")):
        hide = node.child("hide")
        if hide is not None and (hide.value() or "yes") != "no":
            return True
        if node.head == "effects" and any(a.raw == "hide" for a in node.atoms()):
            return True
    return False


def _instance(symbol, inst_path: Optional[str], legacy: Dict[str, Tuple[str, int]], chain: Sequence[str]):
    """(reference, unit) of a placed symbol on one sheet instance."""
    ref, unit = None, None
    inst = symbol.child("instances")
    if inst is not None:
        for project in inst.children("project"):
            for entry in project.children("path"):
                path = entry.values()[0] if entry.values() else ""
                if ref is None or path == inst_path:
                    ref = entry.value("reference") or ref
                    unit = int(entry.value("unit") or 0) or unit
    if ref is None and legacy:
        key = "/" + "/".join(list(chain) + [symbol.value("uuid") or ""])
        if key in legacy:
            ref, unit = legacy[key]
    props = _props(symbol)
    ref = ref or props.get("Reference") or ""
    unit = unit or int(symbol.value("unit") or 1)
    return ref, unit


def _svg_texts(svg_text: str) -> List[dict]:
    """KiCad's hidden <text> elements (one per drawn text) as boxes in the SVG's coordinates."""
    out = []
    for match in re.finditer(r"<text([^>]*)>([^<]*)</text>", svg_text):
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', match.group(1)))
        try:
            x, y = float(attrs.get("x", 0)), float(attrs.get("y", 0))
            length = float(attrs.get("textLength", 0) or 0)
            size = float(attrs.get("font-size", 1.27) or 1.27)
        except ValueError:
            continue
        anchor = attrs.get("text-anchor", "start")
        left = x - length / 2 if anchor == "middle" else (x - length if anchor == "end" else x)
        corners = [(left, y - size), (left + length, y - size), (left, y + 0.25 * size), (left + length, y + 0.25 * size)]
        turn = re.search(r"rotate\(\s*([-\d.]+)[ ,]+([-\d.]+)[ ,]+([-\d.]+)", attrs.get("transform", ""))
        if turn:
            deg, cx, cy = (float(v) for v in turn.groups())
            a = math.radians(deg)
            c, s = math.cos(a), math.sin(a)
            corners = [(cx + (px - cx) * c - (py - cy) * s, cy + (px - cx) * s + (py - cy) * c) for px, py in corners]
        out.append({"text": html.unescape(match.group(2)), "box": _bbox(corners), "x": x, "y": y})
    return out


def _field_box(prop, texts: List[dict], wanted, anchor: Tuple[float, float]) -> Optional[Box]:
    """The drawn box of a visible field: KiCad's own text when the SVG has it near the field, else an estimate."""
    best, best_d = None, 6.0
    for item in texts:
        if not wanted(item["text"]):
            continue
        box = item["box"]
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        d = math.hypot(cx - anchor[0], cy - anchor[1])
        if d < best_d:
            best, best_d = box, d
    if best is not None or texts:
        return best
    size = 1.27
    font = prop.child("effects")
    if font is not None and font.child("font") is not None and font.child("font").child("size") is not None:
        size = font.child("font").child("size").floats()[0]
    half = 0.35 * size * max(1, len(prop.values()[1] if len(prop.values()) > 1 else ""))
    return [anchor[0] - half, anchor[1] - size / 2, anchor[0] + half, anchor[1] + size / 2]


def _sheet_boxes(doc, inst_path: Optional[str], chain: Sequence[str], texts: List[dict],
                 legacy: Dict[str, Tuple[str, int]]) -> Dict[str, List[Box]]:
    root = doc.root
    lib = {}
    lib_node = root.child("lib_symbols")
    if lib_node is not None:
        lib = {n.values()[0]: n for n in lib_node.children("symbol") if n.values()}
    boxes: Dict[str, List[Box]] = {}
    for symbol in root.children("symbol"):
        ref, unit = _instance(symbol, inst_path, legacy, chain)
        if not ref or ref.startswith("#"):
            continue
        at = symbol.child("at")
        values = at.floats() if at is not None else [0.0, 0.0, 0.0]
        x, y, angle = values[0], values[1], (values[2] if len(values) > 2 else 0.0)
        mirror = " ".join(symbol.child("mirror").values()) if symbol.child("mirror") is not None else ""
        style = int(symbol.value("convert") or symbol.value("body_style") or 1)
        name = symbol.value("lib_name") or symbol.value("lib_id") or ""
        body = _bbox(_place(_lib_points(lib, name, unit, style), x, y, angle, mirror))
        if body is None:
            body = [x - 1.27, y - 1.27, x + 1.27, y + 1.27]
        box = [body[0] - MARGIN, body[1] - MARGIN, body[2] + MARGIN, body[3] + MARGIN]
        props = _props(symbol)
        for prop in symbol.children("property"):
            values = prop.values()
            if len(values) < 2 or values[0] not in ("Reference", "Value") or _hidden(prop):
                continue
            field_at = prop.child("at")
            anchor = _xy(field_at) if field_at is not None else (x, y)
            if values[0] == "Reference":
                wanted = (lambda t, r=ref: t == r or (t.startswith(r) and 0 < len(t) - len(r) <= 3
                                                     and not t[len(r)].isdigit()))
            else:
                wanted = (lambda t, v=props.get("Value", ""): t == v)
            box = _union(box, _field_box(prop, texts, wanted, anchor))
        boxes.setdefault(ref, []).append([round(v, 4) for v in box])
    return boxes


def _legacy_instances(root_doc) -> Dict[str, Tuple[str, int]]:
    """KiCad 6 files keep references in the root's symbol_instances: {"/sheet uuids/symbol uuid": (ref, unit)}."""
    out = {}
    node = root_doc.root.child("symbol_instances")
    if node is not None:
        for entry in node.children("path"):
            if entry.values():
                out[entry.values()[0]] = (entry.value("reference") or "", int(entry.value("unit") or 1))
    return out


def _content_box(svg_text: str) -> Optional[Box]:
    """The box of everything drawn on a page (the background rectangle left out)."""
    xs: List[float] = []
    ys: List[float] = []
    for d in re.findall(r'\sd="([^"]*)"', svg_text):
        tokens = re.findall(r"[A-Za-z]|-?\d*\.?\d+(?:e-?\d+)?", d)
        command, numbers = "", []

        def flush():
            if command in ("M", "L", "C", "Q", "T", "S"):
                for i in range(0, len(numbers) - 1, 2):
                    xs.append(numbers[i])
                    ys.append(numbers[i + 1])
            elif command == "A":
                for i in range(5, len(numbers) - 1, 7):
                    xs.append(numbers[i])
                    ys.append(numbers[i + 1])

        for token in tokens:
            if token.isalpha():
                flush()
                command, numbers = token.upper(), []
            else:
                numbers.append(float(token))
        flush()
    for cx, cy, r in re.findall(r'<circle[^>]*cx="([-\d.]+)"[^>]*cy="([-\d.]+)"[^>]*r="([-\d.]+)"', svg_text):
        xs += [float(cx) - float(r), float(cx) + float(r)]
        ys += [float(cy) - float(r), float(cy) + float(r)]
    for x, y, w, h in re.findall(r'<rect x="([-\d.]+)" y="([-\d.]+)" width="([-\d.]+)" height="([-\d.]+)"', svg_text):
        if float(x) == 0.0 and float(y) == 0.0:
            continue                                     # the sheet's background
        xs += [float(x), float(x) + float(w)]
        ys += [float(y), float(y) + float(h)]
    if not xs:
        return None
    return [min(xs), min(ys), max(xs), max(ys)]


# ---------------------------------------------------------------------------------------------- export
def pages(project_path, out_dir, drawing_sheet: bool = False, timeout: float = 180.0) -> List[Path]:
    """Export every page of the project's schematic as SVG into `out_dir` (kicad-cli, hidden), in page order.
    Beside each page: <page>.boxes.json {"page", "name", "path", "file", "boxes": {ref: [[x0, y0, x1, y1], ...]},
    "content": [x0, y0, x1, y1]}."""
    from .. import kicad
    root = root_schematic(project_path)
    if root is None:
        raise FileNotFoundError(f"no schematic beside {project_path}")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    args = ["sch", "export", "svg", "--output", str(out_dir)]
    if not drawing_sheet:
        args.append("--exclude-drawing-sheet")
    done = kicad.run_cli(args + [str(root)], timeout=timeout)
    made = sorted(out_dir.glob("*.svg"))
    if not made:
        raise RuntimeError(f"kicad-cli wrote no SVG for {root.name} (exit {done.returncode}): "
                           f"{(done.stderr or done.stdout or '').strip()[-300:]}")
    found = sheets(root)
    legacy = _legacy_instances(found[0]["doc"])
    unused = [p for p in made if p.name not in {s["svg"] for s in found}]
    result: List[Path] = []
    for sheet in found:
        svg_path = out_dir / sheet["svg"]
        if not svg_path.is_file():
            if not unused:
                continue
            svg_path = unused.pop(0)
        svg_text = svg_path.read_text(encoding="utf-8", errors="replace")
        boxes = _sheet_boxes(sheet["doc"], sheet["path"], sheet["chain"], _svg_texts(svg_text), legacy)
        side = {"page": sheet["page"], "name": "/".join(sheet["names"]) or "/", "path": sheet["path"],
                "file": str(sheet["file"]), "boxes": boxes, "content": _content_box(svg_text)}
        svg_path.with_suffix(".boxes.json").write_text(json.dumps(side, indent=1), encoding="utf-8")
        result.append(svg_path)
    return result


def symbol_boxes(svg_or_sch, units: bool = False) -> Dict[str, list]:
    """{ref: [x0, y0, x1, y1]} (units=True: {ref: [[...], ...]}, one box per drawn unit) in the SVG's own
    coordinates. An .svg made by `pages` is read from its .boxes.json; a .kicad_sch is read directly (its first
    instance; text sizes estimated)."""
    path = Path(svg_or_sch)
    if path.suffix.lower() == ".svg":
        side = path.with_suffix(".boxes.json")
        boxes = json.loads(side.read_text(encoding="utf-8"))["boxes"] if side.is_file() else {}
    else:
        doc = sexpr.load(path)
        boxes = _sheet_boxes(doc, None, [], [], _legacy_instances(doc))
    if units:
        return boxes
    out = {}
    for ref, items in boxes.items():
        box = None
        for item in items:
            box = _union(box, item)
        out[ref] = box
    return out


# ---------------------------------------------------------------------------------------------- the page
_SHEET_FILES: Dict[str, List[Path]] = {}      # root -> its sheet files, read again when one of them changes


def _stamps(files) -> List[str]:
    out = []
    for file in sorted({Path(f).resolve() for f in files}):
        try:
            stat = file.stat()
            out.append(f"{file}|{stat.st_mtime_ns}|{stat.st_size}")
        except OSError:
            out.append(f"{file}|gone")
    return out


def _version_key(root: Path) -> str:
    """A key that changes when any sheet file of the project changes (the hierarchy is read again only then)."""
    name = str(root.resolve())
    known = _SHEET_FILES.get(name)
    stamps = _stamps(known) if known else None
    if known is None or _SHEET_FILES.get(name + "|stamps") != stamps:
        try:
            known = [Path(s["file"]) for s in sheets(root)]
        except Exception:
            known = [root]
        stamps = _stamps(known)
        _SHEET_FILES[name] = known
        _SHEET_FILES[name + "|stamps"] = stamps
    return hashlib.sha1("\n".join([name] + stamps).encode("utf-8")).hexdigest()[:16]


def _exported(project_path) -> Tuple[Path, List[Path]]:
    root = root_schematic(project_path)
    if root is None:
        raise FileNotFoundError("this board has no schematic beside it (a .kicad_sch with the project's name)")
    folder = Path(tempfile.gettempdir()) / "pcbx_ui" / "schematic" / _version_key(root)
    listing = folder / "pages.json"
    with _LOCK:
        if listing.is_file():
            names = json.loads(listing.read_text(encoding="utf-8"))
            files = [folder / n for n in names]
            if all(f.is_file() for f in files):
                return root, files
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)
        files = pages(root, folder)
        listing.write_text(json.dumps([f.name for f in files]), encoding="utf-8")
    return root, files


def page_list(project_path) -> List[dict]:
    """The pages of the project's schematic: [{"index", "page", "name", "path", "refs"}] (index 0 = root)."""
    _, files = _exported(project_path)
    out = []
    for i, svg in enumerate(files):
        side = json.loads(svg.with_suffix(".boxes.json").read_text(encoding="utf-8"))
        out.append({"index": i, "page": side["page"], "name": side["name"], "path": side["path"],
                    "refs": sorted(side["boxes"])})
    return out


def page_count(project_path) -> int:
    return len(_exported(project_path)[1])


def _message(words: str) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 24" width="640" height="96">'
            '<rect width="160" height="24" fill="#f5f4ef"/>'
            f'<text x="80" y="13" font-size="5" text-anchor="middle" font-family="{draw.FONT}" fill="#5f5f5f">'
            f'{html.escape(words)}</text></svg>')


def page_svg(project_path, page: int = 0, blocks=None, crop: bool = True, legend=None) -> str:
    """Page `page` (0 = the root sheet, then in page order) as KiCad draws it, cropped to what is drawn, with every
    symbol of a block tinted in the block's colour, each block's name at its anchor and the legend of the blocks
    on this page at the right (`legend`: default when there are blocks). Every symbol carries data-ref (and
    data-block when it is in one), every legend row data-block. Without a schematic, or when kicad-cli fails, a
    picture that says so."""
    try:
        _, files = _exported(project_path)
    except FileNotFoundError as error:
        return _message(str(error))
    except Exception as error:
        return _message(f"the schematic could not be drawn: {type(error).__name__}: {error}"[:160])
    if not files:
        return _message("kicad-cli drew no page of the schematic")
    if not 0 <= int(page) < len(files):
        return _message(f"there is no page {page}: the schematic has {len(files)} page(s), 0 to {len(files) - 1}")
    svg_path = files[int(page)]
    show = legend if legend is not None else bool(blocks)
    key = hashlib.sha1(json.dumps([str(svg_path), blocks, crop, show], sort_keys=True, default=str)
                       .encode("utf-8")).hexdigest()
    with _LOCK:
        if key in _PAGES:
            return _PAGES[key]
    svg_text = svg_path.read_text(encoding="utf-8", errors="replace")
    side = json.loads(svg_path.with_suffix(".boxes.json").read_text(encoding="utf-8"))
    svg = tint(svg_text, side["boxes"], blocks, side.get("content") if crop else None, legend=show)
    with _LOCK:
        _PAGES[key] = svg
        while len(_PAGES) > 24:
            _PAGES.pop(next(iter(_PAGES)))
    return svg


_PAGES: Dict[str, str] = {}          # tinted pages, by page file (its folder is the schematic's version) and options


def _sheet_colour(svg_text: str) -> str:
    match = re.search(r'fill:(#[0-9A-Fa-f]{6})[^>]*>\s*<rect x="0(?:\.0+)?" y="0(?:\.0+)?"', svg_text)
    return match.group(1) if match else "#f5f4ef"


_FIELD_TEXT = re.compile(r'<text[^>]*>([^<]*)</text>\s*<g class="stroked-text"><desc>[^<]*</desc>'
                         r'(?:\s*<path[^>]*/>)*\s*</g>')
_FOOTPRINT_ID = re.compile(r"^[A-Za-z][\w.+\-]*:[\w.+\-]{3,}$|^https?://")
DARK_STYLE = (
    ':root[data-theme="dark"] svg[data-sheet] .pcbx-kicad{filter:invert(0.88) hue-rotate(180deg)}'
    ':root[data-theme="dark"] svg[data-sheet] #pcbx-blocks{mix-blend-mode:normal}'
    ':root[data-theme="dark"] svg[data-sheet] .pcbx-paper{fill:#202326}'
    ':root[data-theme="dark"] svg[data-sheet] #pcbx-legend text{fill:#e8eaed}'
    ':root[data-theme="dark"] svg[data-sheet] #pcbx-block-names text{fill:#e8eaed}'
    ':root[data-theme="dark"] svg[data-sheet] #pcbx-block-tags text{fill:#cfd3d7}'
    'svg[data-sheet] #pcbx-blocks{mix-blend-mode:multiply}')


FIELD_COLOUR = "#840084"        # KiCad's colour of a symbol's other fields (footprint, description, datasheet ...)


def drop_footprint_texts(svg_text: str) -> str:
    """KiCad draws a symbol's visible fields other than its reference and value - the footprint (Lib:Name), a
    description, a datasheet link - in the field colour: on a tight sheet they run over each other and hide the
    parts' names (P08, P14, P20). They are left out; the reference and value stay."""
    styles = [(m.start(), m.group(1).upper()) for m in re.finditer(r'<g style="[^"]*?stroke:(#[0-9A-Fa-f]{6})',
                                                                    svg_text)]
    starts = [p for p, _ in styles]
    import bisect

    def keep(match) -> str:
        at = bisect.bisect_right(starts, match.start()) - 1
        colour = styles[at][1] if at >= 0 else ""
        words = html.unescape(match.group(1)).strip()
        return "" if colour == FIELD_COLOUR or _FOOTPRINT_ID.match(words) else match.group(0)

    return _FIELD_TEXT.sub(keep, svg_text)


def _pill(x: float, y: float, words: str, colour: str, size: float, block: str, kind: str) -> str:
    """A block's name on the sheet: a light label with the block's colour at its left, dark words."""
    width = size * 1.5 + draw._text_w(words, size, bold=True) + size * 0.5
    height = size * 1.45
    return (f'<g data-block="{html.escape(block)}" data-{kind}="1">'
            f'<rect class="pcbx-paper" x="{x:.3f}" y="{y:.3f}" width="{width:.3f}" height="{height:.3f}" '
            f'rx="{size * 0.3:.3f}" fill="#ffffff" fill-opacity="0.92" stroke="{colour}" stroke-width="{size * 0.09:.3f}"/>'
            f'<rect x="{x + size * 0.3:.3f}" y="{y + (height - size * 0.85) / 2:.3f}" width="{size * 0.85:.3f}" '
            f'height="{size * 0.85:.3f}" rx="{size * 0.15:.3f}" fill="{colour}"/>'
            f'<text x="{x + size * 1.45:.3f}" y="{y + height / 2:.3f}" dominant-baseline="central" fill="#1e1e1e">'
            f'{html.escape(words)}</text></g>')


def tint(svg_text: str, boxes: Dict[str, List[Box]], blocks=None, content: Optional[Box] = None,
         legend: bool = False) -> str:
    """KiCad's page SVG with a mark over every symbol (multiply: the drawing stays readable): tinted in its block's
    colour (Okabe-Ito, the board's colours), invisible but pointable when it is in no block; each block's name in
    words at its main part, and at every other symbol of the block its main part ("U1 group") - never colour
    alone; the legend with the blocks' plain names. The footprint names KiCad prints are left out. In the page's
    dark theme the sheet turns dark (its own style rule) while the block colours stay as on the board."""
    colours = draw.block_colours(blocks)
    titles = draw.block_titles(blocks)
    of_ref = draw.ref_blocks(blocks)
    anchors = {str(b.get("id")): b.get("anchor") for b in draw._blocks_list(blocks)}
    fixed = set(draw.fixed_refs(blocks))
    svg_text = drop_footprint_texts(svg_text)
    view = re.search(r'viewBox="([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+)"', svg_text)
    if content:
        x0, y0 = content[0] - CROP_MARGIN, content[1] - CROP_MARGIN
        w, h = content[2] - content[0] + 2 * CROP_MARGIN, content[3] - content[1] + 2 * CROP_MARGIN
    elif view:
        x0, y0, w, h = (float(v) for v in view.groups())
    else:
        x0 = y0 = w = h = 0.0
    size = max(1.6, min(4.0, max(w, h) / 70.0))           # the words on the sheet, sized to what is shown
    marks: List[str] = ['<g id="pcbx-blocks">']
    labels: List[str] = [f'<g id="pcbx-block-names" font-family="{draw.FONT}" font-weight="600" '
                         f'font-size="{size:.3f}">']
    tags: List[str] = [f'<g id="pcbx-block-tags" font-family="{draw.FONT}" font-size="{size * 0.72:.3f}" '
                       f'font-style="italic">']
    labelled = set()
    right = x0 + w
    for ref in sorted(boxes):
        block = of_ref.get(ref) or (draw.FIXED_ID if ref in fixed else None)
        colour = colours.get(block) if block in colours else (draw.FIXED_COLOUR if block else None)
        what = titles.get(block, block) if block else "in no group"
        tag = f'data-ref="{html.escape(ref)}"' + (f' data-block="{html.escape(block)}"' if block else "")
        paint = (f'fill="{colour}" fill-opacity="0.32" stroke="{colour}" stroke-width="0.3"' if colour
                 else 'fill="#000000" fill-opacity="0"')
        for bx0, by0, bx1, by1 in boxes[ref]:
            marks.append(f'<rect x="{bx0:.3f}" y="{by0:.3f}" width="{bx1 - bx0:.3f}" height="{by1 - by0:.3f}" '
                         f'rx="0.8" {paint} {tag}><title>{html.escape(ref)} - {html.escape(what)}</title></rect>')
        if block not in colours:
            continue
        main = anchors.get(block)
        bx0, by0 = boxes[ref][0][0], boxes[ref][0][1]
        if block not in labelled and (main == ref or main not in boxes):
            words = titles.get(block, block)
            labels.append(_pill(bx0, by0 - size * 1.6, words, colour, size, block, "label"))
            right = max(right, bx0 + size * 2.0 + draw._text_w(words, size, bold=True) + size * 0.5)
            labelled.add(block)
        elif main and main != ref:
            tags.append(f'<text x="{boxes[ref][0][2]:.3f}" y="{by0 - size * 0.25:.3f}" text-anchor="end" '
                        f'fill="{draw.darker(colour, 0.45)}" data-block="{html.escape(block)}">{html.escape(main)} '
                        f'group</text>')
    marks.append("</g>")
    labels.append("</g>")
    tags.append("</g>")
    w = right - x0                                         # a name near the right edge is not cut by the legend
    top_needed = min([y0] + [b[0][1] - size * 1.8 for b in boxes.values() if b])
    if top_needed < y0:
        h += y0 - top_needed
        y0 = top_needed
    rows = [r for r in draw.legend(blocks) if any(p in boxes for p in r["parts"])] if legend else []
    extra: List[str] = []
    if rows and h > 0:
        step = size * 1.6
        texts = [f"{r.get('title') or r['id']}: {r['count']} part{'' if r['count'] == 1 else 's'}" for r in rows]
        per_col = max(1, int((h - size) // step))
        col_w = size * 2.4 + max(draw._text_w(t, size) for t in texts)
        legend_w = math.ceil(len(rows) / per_col) * col_w + size * 0.6
        extra.append(f'<g id="pcbx-legend" font-family="{draw.FONT}" font-size="{size:.3f}" fill="#1e1e1e">')
        extra.append(f'<rect class="pcbx-paper" x="{x0 + w:.3f}" y="{y0:.3f}" width="{legend_w:.3f}" height="{h:.3f}" '
                     f'fill="{_sheet_colour(svg_text)}"/>')
        for i, (row, words) in enumerate(zip(rows, texts)):
            column, line = divmod(i, per_col)
            left, top = x0 + w + size * 0.4 + column * col_w, y0 + size * 0.8 + line * step
            title = html.escape(f"{words}: {', '.join(row['parts'])}")
            extra.append(f'<g data-block="{html.escape(row["id"])}" data-legend="1"><title>{title}</title>'
                         f'<rect x="{left:.3f}" y="{top:.3f}" width="{size * 1.1:.3f}" '
                         f'height="{size * 1.1:.3f}" rx="{size * 0.2:.3f}" fill="{row["colour"]}"/>'
                         f'<text x="{left + size * 1.6:.3f}" y="{top + size * 0.55:.3f}" dominant-baseline="central">'
                         f'{html.escape(words)}</text></g>')
        extra.append("</g>")
        w += legend_w
    out = re.sub(r'width="[^"]*" height="[^"]*" viewBox="[^"]*"',
                 f'width="{w:.2f}mm" height="{h:.2f}mm" viewBox="{x0:.4f} {y0:.4f} {w:.4f} {h:.4f}" data-sheet="1"',
                 svg_text, count=1)
    opening = re.search(r"<svg\b[^>]*>", out)
    end = out.rfind("</svg>")
    if opening is None or end < 0:
        return out
    background = (f'<rect class="pcbx-paper" x="{x0:.4f}" y="{y0:.4f}" width="{w:.4f}" height="{h:.4f}" '
                  f'fill="{_sheet_colour(svg_text)}"/>')
    return (out[:opening.end()] + f"\n<style>{DARK_STYLE}</style>\n" + background + '\n<g class="pcbx-kicad">'
            + out[opening.end():end] + "</g>\n" + "\n".join(marks + tags + labels + extra) + "\n" + out[end:])
