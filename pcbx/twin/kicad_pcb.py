# Vendored unchanged from C:\\Users\\user\\Desktop\\kicad_plugin\\twinlib\\kicad_pcb.py (the owner's KiCad digital twin).
# Copy recorded in boards/SOURCES.md as sources/kicad_plugin/twinlib/kicad_pcb.py. Only this header was added.
# Reused by pcbx for part classification (docs/TASK_BRIEF.md: "REUSE working code from here").
"""
Board extraction from a ``.kicad_pcb`` file by S-expression parsing.

Works without KiCad installed and without the ``pcbnew`` Python module.
Supported: KiCad 6 / 7 / 8 / 9 board files (and best effort for KiCad 5
``module`` syntax), any number of copper layers, tracks, arcs, vias (through,
blind, micro), zones with their filled polygons, footprint pads with pin
functions and pin electrical types, footprint graphics, board outline.

The result is a plain ``dict`` (JSON serialisable) - see :func:`load_board`.
All coordinates are absolute board coordinates in millimetres, Y pointing
down as in KiCad.
"""
from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import sexpr as sx

NM = 1e-6  # mm


def _r(v: float) -> float:
    """Round to 1 nm like KiCad's internal integer coordinates."""
    r = round(v, 6)
    return 0.0 if r == 0 else r


def _rot(x: float, y: float, angle_deg: float) -> Tuple[float, float]:
    """Rotate a footprint-local vector by the footprint orientation.

    KiCad angles are counter-clockwise on screen while Y points down, hence
    the sign convention below.
    """
    if angle_deg == 0:
        return x, y
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    return x * c + y * s, -x * s + y * c


def _layer_names(node: Optional[list]) -> List[str]:
    return [str(a) for a in sx.atoms(node)] if node else []


class _Xf:
    """Footprint-local -> board transform."""

    def __init__(self, x: float, y: float, angle: float):
        self.x, self.y, self.angle = x, y, angle

    def pt(self, lx: float, ly: float) -> Tuple[float, float]:
        dx, dy = _rot(lx, ly, self.angle)
        return _r(self.x + dx), _r(self.y + dy)


def _stroke_width(node: list) -> float:
    st = sx.child(node, "stroke")
    if st is not None:
        return sx.fvalue(st, "width", 0.0)
    return sx.fvalue(node, "width", 0.0)


def _is_filled(node: list) -> bool:
    f = sx.child(node, "fill")
    if f is None or len(f) < 2:
        return False
    v = f[1]
    if isinstance(v, list):               # (fill (type solid))
        v = v[1] if len(v) > 1 else "none"
    return v not in ("none", "no", "false")


def _arc_points(start, mid, end, max_seg_deg: float = 10.0):
    """Polyline approximation of the arc through three points."""
    (x1, y1), (x2, y2), (x3, y3) = start, mid, end
    d = 2.0 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-12:
        return [start, end], math.hypot(x3 - x1, y3 - y1), None
    ux = ((x1 ** 2 + y1 ** 2) * (y2 - y3) + (x2 ** 2 + y2 ** 2) * (y3 - y1)
          + (x3 ** 2 + y3 ** 2) * (y1 - y2)) / d
    uy = ((x1 ** 2 + y1 ** 2) * (x3 - x2) + (x2 ** 2 + y2 ** 2) * (x1 - x3)
          + (x3 ** 2 + y3 ** 2) * (x2 - x1)) / d
    rad = math.hypot(x1 - ux, y1 - uy)
    a1 = math.atan2(y1 - uy, x1 - ux)
    a2 = math.atan2(y2 - uy, x2 - ux)
    a3 = math.atan2(y3 - uy, x3 - ux)

    def ccw(a, b):
        return (b - a) % (2 * math.pi)

    sweep = ccw(a1, a3)
    if ccw(a1, a2) > sweep:               # mid point is on the other side
        sweep -= 2 * math.pi
    n = max(2, int(math.ceil(abs(math.degrees(sweep)) / max_seg_deg)))
    pts = [(_r(ux + rad * math.cos(a1 + sweep * k / n)),
            _r(uy + rad * math.sin(a1 + sweep * k / n))) for k in range(n + 1)]
    pts[0], pts[-1] = start, end
    return pts, abs(sweep) * rad, (ux, uy, rad)


def _v6_arc_to_three_points(node: list):
    """KiCad 6 arcs: (start = centre) (end = arc start) (angle a)."""
    cx, cy = sx.xy(sx.child(node, "start"))
    sx_, sy_ = sx.xy(sx.child(node, "end"))
    ang = math.radians(sx.fvalue(node, "angle", 0.0))
    rad = math.hypot(sx_ - cx, sy_ - cy)
    a0 = math.atan2(sy_ - cy, sx_ - cx)

    def at(t):
        return cx + rad * math.cos(a0 + t), cy + rad * math.sin(a0 + t)

    return (sx_, sy_), at(ang / 2.0), at(ang)


def _shape(node: list, xf: Optional[_Xf], kind_prefix: str) -> Optional[dict]:
    """Convert a gr_* / fp_* graphic item to a legacy-style shape dict."""
    kind = node[0][len(kind_prefix):]
    width = _stroke_width(node)
    tp = (lambda p: xf.pt(*p)) if xf else (lambda p: (_r(p[0]), _r(p[1])))
    if kind == "line":
        (x1, y1), (x2, y2) = tp(sx.xy(sx.child(node, "start"))), tp(sx.xy(sx.child(node, "end")))
        return {"type": "line", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "width": width}
    if kind == "rect":
        s, e = sx.xy(sx.child(node, "start")), sx.xy(sx.child(node, "end"))
        cardinal = xf is None or abs(math.fmod(xf.angle, 90.0)) < 1e-9
        if cardinal:
            (x1, y1), (x2, y2) = tp(s), tp(e)
            return {"type": "rect", "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                    "width": width, "filled": _is_filled(node)}
        pts = [tp(p) for p in (s, (e[0], s[1]), e, (s[0], e[1]))]
        return {"type": "poly", "points": [list(p) for p in pts], "filled": True,
                "width": width, "from_rect": True, "solid": _is_filled(node)}
    if kind == "circle":
        c = sx.xy(sx.child(node, "center"))
        e = sx.xy(sx.child(node, "end"))
        cx, cy = tp(c)
        return {"type": "circle", "cx": cx, "cy": cy,
                "r": _r(math.hypot(e[0] - c[0], e[1] - c[1])),
                "width": width, "filled": _is_filled(node)}
    if kind == "arc":
        if sx.child(node, "mid") is not None:
            s, m, e = (sx.xy(sx.child(node, k)) for k in ("start", "mid", "end"))
        else:
            s, m, e = _v6_arc_to_three_points(node)
        s, m, e = tp(s), tp(m), tp(e)
        pts, length, circ = _arc_points(s, m, e)
        return {"type": "line", "x1": s[0], "y1": s[1], "x2": e[0], "y2": e[1],
                "width": width, "arc": {"mid": list(m), "points": [list(p) for p in pts],
                                        "length": _r(length)}}
    if kind == "poly":
        pts_node = sx.child(node, "pts")
        if pts_node is None:
            return None
        pts = [tp(sx.xy(p)) for p in sx.children(pts_node, "xy")]
        if len(pts) < 3:
            return None
        return {"type": "poly", "points": [list(p) for p in pts], "filled": True,
                "width": width, "solid": _is_filled(node)}
    if kind == "text":
        at = sx.child(node, "at")
        x, y = tp(sx.xy(at))
        txt = next((a for a in node[1:] if isinstance(a, sx.QStr)), "")
        eff = sx.child(node, "effects")
        size = 1.0
        if eff is not None and sx.child(eff, "font") is not None:
            size = sx.fvalue(sx.child(eff, "font"), "size", 1.0)
        return {"type": "text", "x": x, "y": y, "text": str(txt), "size": size}
    return None


def _net_of(node: list, net_names: Dict[int, str]) -> str:
    """(net 5 "GND") | (net 5) | (net "GND") -> name."""
    n = sx.child(node, "net")
    if n is None or len(n) < 2:
        return ""
    if len(n) >= 3 and isinstance(n[2], str):
        return str(n[2])
    a = n[1]
    if isinstance(a, sx.QStr):
        return str(a)
    try:
        return net_names.get(int(a), "")
    except ValueError:
        return str(a)


def _copper_layers(root: list) -> List[str]:
    out = []
    layers = sx.child(root, "layers")
    if layers is None:
        return ["F.Cu", "B.Cu"]
    for entry in layers[1:]:
        if isinstance(entry, list) and len(entry) >= 3 and str(entry[1]).endswith(".Cu"):
            out.append((int(entry[0]) if str(entry[0]).lstrip("-").isdigit() else 0, str(entry[1])))

    def order(item):
        _num, name = item
        if name == "F.Cu":
            return (0, 0)
        if name == "B.Cu":
            return (2, 0)
        m = re.match(r"In(\d+)\.Cu", name)
        return (1, int(m.group(1)) if m else 0)

    return [name for _n, name in sorted(out, key=order)]


def _stackup(root: list, copper: List[str], thickness: float) -> dict:
    """Physical stack: copper thickness per layer + dielectric gaps."""
    setup = sx.child(root, "setup")
    st = sx.child(setup, "stackup") if setup else None
    layers = []
    if st is not None:
        for lay in sx.children(st, "layer"):
            name = str(lay[1]) if len(lay) > 1 else ""
            layers.append({
                "name": name,
                "type": str(sx.value(lay, "type", "")),
                "thickness_mm": sx.fvalue(lay, "thickness", 0.0),
                "material": str(sx.value(lay, "material", "")),
            })
    cu_t = {}
    for lay in layers:
        if lay["name"] in copper and lay["thickness_mm"] > 0:
            cu_t[lay["name"]] = lay["thickness_mm"]
    defined = bool(cu_t)
    for name in copper:
        cu_t.setdefault(name, 0.035)
    # dielectric thickness between consecutive copper layers
    gaps = []
    if layers and defined:
        acc, seen_cu = 0.0, False
        for lay in layers:
            if lay["name"] in copper:
                if seen_cu:
                    gaps.append(round(acc, 6))
                acc, seen_cu = 0.0, True
            elif seen_cu and lay["type"] in ("core", "prepreg"):
                acc += lay["thickness_mm"]
    if len(gaps) != len(copper) - 1:
        total_cu = sum(cu_t[n] for n in copper)
        n_gaps = max(1, len(copper) - 1)
        gaps = [round(max(thickness - total_cu, 0.05) / n_gaps, 6)] * (len(copper) - 1)
    return {"defined_in_file": defined, "copper_thickness_mm": cu_t,
            "dielectric_gaps_mm": gaps, "layers": layers}


def _edge_outline(shapes: List[dict]) -> dict:
    """Board outline polygons from Edge.Cuts shapes + pcbnew-style bbox."""
    xs, ys = [], []
    segs = []
    polys = []
    for sh, w in shapes:
        half = w / 2.0
        if sh["type"] == "line":
            pts = sh.get("arc", {}).get("points") or [[sh["x1"], sh["y1"]], [sh["x2"], sh["y2"]]]
            for a, b in zip(pts, pts[1:]):
                segs.append((tuple(a), tuple(b)))
            for p in pts:
                xs += [p[0] - half, p[0] + half]
                ys += [p[1] - half, p[1] + half]
        elif sh["type"] == "rect":
            x1, y1, x2, y2 = sh["x1"], sh["y1"], sh["x2"], sh["y2"]
            polys.append([[x1, y1], [x2, y1], [x2, y2], [x1, y2]])
            xs += [min(x1, x2) - half, max(x1, x2) + half]
            ys += [min(y1, y2) - half, max(y1, y2) + half]
        elif sh["type"] == "circle":
            n = 72
            polys.append([[_r(sh["cx"] + sh["r"] * math.cos(2 * math.pi * k / n)),
                           _r(sh["cy"] + sh["r"] * math.sin(2 * math.pi * k / n))]
                          for k in range(n)])
            xs += [sh["cx"] - sh["r"] - half, sh["cx"] + sh["r"] + half]
            ys += [sh["cy"] - sh["r"] - half, sh["cy"] + sh["r"] + half]
        elif sh["type"] == "poly":
            polys.append(sh["points"])
            xs += [p[0] - half for p in sh["points"]] + [p[0] + half for p in sh["points"]]
            ys += [p[1] - half for p in sh["points"]] + [p[1] + half for p in sh["points"]]
    polys.extend(_chain_segments(segs))
    if not xs:
        return {"bbox": None, "polygons": []}

    def area(poly):
        return abs(sum(a[0] * b[1] - b[0] * a[1]
                       for a, b in zip(poly, poly[1:] + poly[:1]))) / 2.0

    polys.sort(key=area, reverse=True)
    return {
        "bbox": {"x_mm": _r(min(xs)), "y_mm": _r(min(ys)),
                 "w_mm": _r(max(xs) - min(xs)), "h_mm": _r(max(ys) - min(ys))},
        "polygons": polys,
    }


def _chain_segments(segs, tol: float = 0.01) -> List[List[List[float]]]:
    """Join loose line segments into closed polygons (endpoints within tol)."""
    remaining = list(segs)
    out = []

    def close(a, b):
        return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol

    while remaining:
        a, b = remaining.pop()
        chain = [a, b]
        grew = True
        while grew and not close(chain[0], chain[-1]):
            grew = False
            for i, (p, q) in enumerate(remaining):
                if close(chain[-1], p):
                    chain.append(q)
                elif close(chain[-1], q):
                    chain.append(p)
                elif close(chain[0], q):
                    chain.insert(0, p)
                elif close(chain[0], p):
                    chain.insert(0, q)
                else:
                    continue
                remaining.pop(i)
                grew = True
                break
        if len(chain) >= 4 and close(chain[0], chain[-1]):
            out.append([list(p) for p in chain[:-1]])
        elif len(chain) >= 3:
            out.append([list(p) for p in chain])      # open outline, keep as is
    return out


_FP_GRAPHICS = ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly", "fp_text")


def _footprint(node: list, net_names: Dict[int, str]) -> dict:
    at = sx.child(node, "at")
    fx, fy = sx.xy(at)
    fangle = float(at[3]) if at is not None and len(at) > 3 else 0.0
    xf = _Xf(fx, fy, fangle)
    layer = str(sx.value(node, "layer", "F.Cu"))
    lib_name = str(node[1]) if len(node) > 1 and isinstance(node[1], str) else ""

    props: Dict[str, str] = {}
    hidden = set()
    for p in sx.children(node, "property"):
        if len(p) >= 3 and isinstance(p[1], str) and isinstance(p[2], str):
            props[str(p[1])] = str(p[2])
            if sx.has_flag(p, "hide"):
                hidden.add(str(p[1]))
        elif len(p) >= 2 and isinstance(p[1], str):
            props[str(p[1])] = ""
    ref, val = props.get("Reference"), props.get("Value")
    for t in sx.children(node, "fp_text"):            # KiCad 5/6/7 style
        if len(t) >= 3 and t[1] == "reference" and ref is None:
            ref = str(t[2])
        elif len(t) >= 3 and t[1] == "value" and val is None:
            val = str(t[2])
    attr = sx.child(node, "attr")
    attrs = sx.atoms(attr) if attr else []

    fp = {
        "ref": ref or "",
        "value": val or "",
        "footprint": lib_name,
        "description": str(sx.value(node, "descr", "") or ""),
        "tags": str(sx.value(node, "tags", "") or ""),
        "properties": {k: v for k, v in props.items()
                       if k not in ("Reference", "Value")},
        "sheetname": str(sx.value(node, "sheetname", props.get("Sheetname", "")) or ""),
        "sheetfile": str(sx.value(node, "sheetfile", props.get("Sheetfile", "")) or ""),
        "path": str(sx.value(node, "path", "") or ""),
        "attrs": [str(a) for a in attrs],
        "dnp": "dnp" in attrs or sx.has_flag(node, "dnp"),
        "x_mm": _r(fx), "y_mm": _r(fy),
        "angle_deg": fangle,          # as stored (pcbnew reports the same)
        "layer": layer.replace(".", "_"),
        "side": "back" if layer.startswith("B.") else "front",
        "pads": [],
        "fab_shapes": [], "silk_shapes": [], "courtyard_shapes": [],
        "other_shapes": [],
    }

    for p in sx.children(node, "pad"):
        name = str(p[1]) if len(p) > 1 and isinstance(p[1], str) else ""
        ptype = str(p[2]) if len(p) > 2 and isinstance(p[2], str) else ""
        pshape = str(p[3]) if len(p) > 3 and isinstance(p[3], str) else ""
        pat = sx.child(p, "at")
        lx, ly = sx.xy(pat)
        pangle = float(pat[3]) if pat is not None and len(pat) > 3 else 0.0
        ax, ay = xf.pt(lx, ly)
        size = sx.child(p, "size")
        w, h = sx.xy(size, (0.0, 0.0))
        drill = sx.child(p, "drill")
        drill_mm = 0.0
        if drill is not None:
            nums = [a for a in drill[1:] if isinstance(a, str) and a != "oval"]
            try:
                drill_mm = float(nums[0]) if nums else 0.0
            except ValueError:
                drill_mm = 0.0
        pad = {
            "pad_name": name,
            "net_name": _net_of(p, net_names),
            "pinfunction": str(sx.value(p, "pinfunction", "") or ""),
            "pintype": str(sx.value(p, "pintype", "") or ""),
            "x_mm": ax, "y_mm": ay,
            "w_mm": w, "h_mm": h,
            "angle_deg": pangle,          # absolute pad orientation as stored
            "type": ptype, "shape": pshape,
            "layers": _layer_names(sx.child(p, "layers")),
            "drill_mm": drill_mm,
        }
        rr = sx.child(p, "roundrect_rratio")
        if rr is not None:
            pad["roundrect_rratio"] = sx.fvalue(p, "roundrect_rratio", 0.25)
        fp["pads"].append(pad)

    for g in node:
        if not (isinstance(g, list) and g and g[0] in _FP_GRAPHICS):
            continue
        if g[0] == "fp_text" and len(g) > 1 and g[1] in ("reference", "value"):
            continue
        glayer = str(sx.value(g, "layer", "") or "")
        sh = _shape(g, xf, "fp_")
        if sh is None:
            continue
        sh["layer"] = glayer
        base = glayer.split(".", 1)[-1] if "." in glayer else glayer
        if base == "Fab":
            fp["fab_shapes"].append(sh)
        elif base in ("SilkS", "Silkscreen"):
            fp["silk_shapes"].append(sh)
        elif base in ("CrtYd", "Courtyard"):
            fp["courtyard_shapes"].append(sh)
        else:
            fp["other_shapes"].append(sh)
    return fp


class BoardFileError(ValueError):
    """The file given as the board cannot be read as a KiCad board."""


def load_board(pcb_path) -> dict:
    """Parse a .kicad_pcb file into the board dictionary used by the twin."""
    pcb_path = Path(pcb_path)
    raw = pcb_path.read_bytes()
    if not raw.strip():
        raise BoardFileError(f"{pcb_path.name} is empty")
    try:
        root, repair_notes = sx.loads_tolerant(sx.decode(raw))
    except sx.SexprError as e:
        raise BoardFileError(f"{pcb_path.name} cannot be read as a KiCad board: {e}") from e
    if not root or root[0] != "kicad_pcb":
        raise BoardFileError(f"{pcb_path.name} is not a KiCad board file "
                             f"(it starts with '({root[0] if root else ''}', a board starts with '(kicad_pcb')")

    version = int(sx.value(root, "version", "0") or 0)
    general = sx.child(root, "general")
    thickness = sx.fvalue(general, "thickness", 1.6) if general else 1.6
    copper = _copper_layers(root)

    net_names: Dict[int, str] = {}
    for n in sx.children(root, "net"):
        if len(n) >= 3:
            try:
                net_names[int(n[1])] = str(n[2])
            except ValueError:
                pass

    title_block = sx.child(root, "title_block")
    title = str(sx.value(title_block, "title", "") or "") if title_block else ""

    footprints = []
    for node in root:
        if isinstance(node, list) and node and node[0] in ("footprint", "module"):
            footprints.append(_footprint(node, net_names))

    tracks, arcs, vias = [], [], []
    for node in root:
        if not isinstance(node, list) or not node:
            continue
        k = node[0]
        if k == "segment":
            (x1, y1), (x2, y2) = sx.xy(sx.child(node, "start")), sx.xy(sx.child(node, "end"))
            tracks.append({
                "layer": str(sx.value(node, "layer", "")).replace(".", "_"),
                "x1": _r(x1), "y1": _r(y1), "x2": _r(x2), "y2": _r(y2),
                "width_mm": sx.fvalue(node, "width", 0.0),
                "net_name": _net_of(node, net_names),
            })
        elif k == "arc":
            s, m, e = (sx.xy(sx.child(node, key)) for key in ("start", "mid", "end"))
            pts, length, _c = _arc_points(s, m, e)
            arcs.append({
                "layer": str(sx.value(node, "layer", "")).replace(".", "_"),
                "x1": _r(s[0]), "y1": _r(s[1]), "x2": _r(e[0]), "y2": _r(e[1]),
                "mid": [_r(m[0]), _r(m[1])],
                "points": [list(p) for p in pts], "length_mm": _r(length),
                "width_mm": sx.fvalue(node, "width", 0.0),
                "net_name": _net_of(node, net_names),
            })
        elif k == "via":
            x, y = sx.xy(sx.child(node, "at"))
            kinds = [a for a in sx.atoms(node)]
            vias.append({
                "x_mm": _r(x), "y_mm": _r(y),
                "diameter_mm": sx.fvalue(node, "size", 0.0),
                "drill_mm": sx.fvalue(node, "drill", 0.0),
                "net_name": _net_of(node, net_names),
                "layers": _layer_names(sx.child(node, "layers")),
                "kind": ("blind" if "blind" in kinds else "micro" if "micro" in kinds
                         else "through"),
            })

    zones = []
    for z in sx.children(root, "zone"):
        zl = sx.child(z, "layers")
        layers = _layer_names(zl) if zl else _layer_names(sx.child(z, "layer"))
        net_name = sx.value(z, "net_name", None)
        if net_name is None:
            net_name = _net_of(z, net_names)
        outline = []
        poly = sx.child(z, "polygon")
        if poly is not None and sx.child(poly, "pts") is not None:
            outline = [list(map(_r, sx.xy(p))) for p in sx.children(sx.child(poly, "pts"), "xy")]
        fills = []
        for fpoly in sx.children(z, "filled_polygon"):
            pts_node = sx.child(fpoly, "pts")
            if pts_node is None:
                continue
            fills.append({
                "layer": str(sx.value(fpoly, "layer", layers[0] if layers else "")),
                "points": [list(map(_r, sx.xy(p))) for p in sx.children(pts_node, "xy")],
            })
        zones.append({
            "net_name": str(net_name or ""),
            "layers": layers,
            "keepout": sx.child(z, "keepout") is not None,
            "priority": int(sx.fvalue(z, "priority", 0)),
            "outline": outline,
            "filled": fills,
        })

    edge_shapes, drawings = [], []
    for node in root:
        if isinstance(node, list) and node and node[0].startswith("gr_"):
            sh = _shape(node, None, "gr_")
            if sh is None:
                continue
            layer = str(sx.value(node, "layer", "") or "")
            sh["layer"] = layer
            if layer == "Edge.Cuts":
                edge_shapes.append((sh, sh.get("width", 0.0)))
            else:
                drawings.append(sh)
    for fp in footprints:                              # slots / cut-outs inside footprints
        for sh in fp["other_shapes"]:
            if sh.get("layer") == "Edge.Cuts":
                edge_shapes.append((sh, sh.get("width", 0.0)))
    outline = _edge_outline(edge_shapes)
    if outline["bbox"] is None:
        # no Edge.Cuts: fall back to the extent of everything that carries copper
        xs = [t[k] for t in tracks for k in ("x1", "x2")] + \
             [p["x_mm"] for f in footprints for p in f["pads"]] + [v["x_mm"] for v in vias]
        ys = [t[k] for t in tracks for k in ("y1", "y2")] + \
             [p["y_mm"] for f in footprints for p in f["pads"]] + [v["y_mm"] for v in vias]
        if xs:
            m = 2.0
            outline = {"bbox": {"x_mm": _r(min(xs) - m), "y_mm": _r(min(ys) - m),
                                "w_mm": _r(max(xs) - min(xs) + 2 * m),
                                "h_mm": _r(max(ys) - min(ys) + 2 * m)},
                       "polygons": [], "estimated": True}
        else:
            outline = {"bbox": {"x_mm": 0.0, "y_mm": 0.0, "w_mm": 10.0, "h_mm": 10.0},
                       "polygons": [], "estimated": True}

    return {
        "source": {
            "pcb": pcb_path.name,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "format_version": version,
            "generator": str(sx.value(root, "generator", "") or ""),
            "generator_version": str(sx.value(root, "generator_version", "") or ""),
            "repairs": repair_notes,
        },
        "title": title,
        "thickness_mm": thickness,
        "copper_layers": copper,
        "stackup": _stackup(root, copper, thickness),
        "outline": outline,
        "net_names": [net_names[k] for k in sorted(net_names) if net_names[k]],
        "footprints": footprints,
        "tracks": tracks,
        "arcs": arcs,
        "vias": vias,
        "zones": zones,
        "drawings": drawings,
    }


# --------------------------------------------------------------------------
# Views of the board used by the rest of the pipeline
# --------------------------------------------------------------------------
def netlist_view(board: dict) -> dict:
    """{net: {"nodes": [{"component", "value", "pin", "pinfunction", "pintype"}]}}

    Same structure (and same ordering rule: footprints in file order, pads in
    file order, a net appears when its first pad is met) as the JSON the old
    pcbnew based extraction.py produced, with the two pin fields added.
    Pads without a net are skipped exactly as before.
    """
    nets: Dict[str, dict] = {}
    for fp in board["footprints"]:
        for pad in fp["pads"]:
            net = pad["net_name"]
            if not net:
                continue
            nets.setdefault(net, {"nodes": []})["nodes"].append({
                "component": fp["ref"],
                "value": fp["value"],
                "pin": pad["pad_name"],
                "pinfunction": pad["pinfunction"],
                "pintype": pad["pintype"],
            })
    return nets


def geometry_view(board: dict, arc_mode: str = "polyline") -> dict:
    """Geometry in the schema the viewers use (superset of the old one).

    arc_mode "chord"    - a copper arc becomes one straight segment between its
                          end points (what the old pcbnew extraction did).
    arc_mode "polyline" - arcs are approximated by short segments and carry
                          their true length.
    """
    tracks = [dict(t) for t in board["tracks"]]
    for a in board["arcs"]:
        if arc_mode == "chord":
            tracks.append({"layer": a["layer"], "x1": a["x1"], "y1": a["y1"],
                           "x2": a["x2"], "y2": a["y2"], "width_mm": a["width_mm"],
                           "net_name": a["net_name"], "from_arc": True})
        else:
            pts = a["points"]
            for p, q in zip(pts, pts[1:]):
                tracks.append({"layer": a["layer"], "x1": p[0], "y1": p[1],
                               "x2": q[0], "y2": q[1], "width_mm": a["width_mm"],
                               "net_name": a["net_name"], "from_arc": True})
    bbox = board["outline"]["bbox"]
    return {
        "outline": {
            "x_mm": bbox["x_mm"], "y_mm": bbox["y_mm"],
            "w_mm": bbox["w_mm"], "h_mm": bbox["h_mm"],
            "layer_count": len(board["copper_layers"]),
            "polygons": board["outline"].get("polygons", []),
            "estimated": bool(board["outline"].get("estimated", False)),
        },
        "copper_layers": [n.replace(".", "_") for n in board["copper_layers"]],
        "thickness_mm": board["thickness_mm"],
        "stackup": board["stackup"],
        "tracks": tracks,
        "vias": board["vias"],
        "zones": board["zones"],
        "footprints": board["footprints"],
        "title": board.get("title", ""),
    }
