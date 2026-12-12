"""
bench/features/facts.py - what KiCad itself says about a board file (the CHECKER's; task K-004).

Every measure of a feature test is computed from these facts and from KiCad's own design rules check - never from
a builder's log, result document or board model. One KiCad job per board:

    facts = board_facts(board_file)                 # KiCad's own Python (pcbnew), hidden
    report = drc_report(board_file, context_from)   # kicad-cli pcb drc on a filled COPY, the project's rules beside it

`board_facts` returns plain data, millimetres, KiCad's board coordinates (y down), KiCad's canonical layer names:

    {"board": {"file", "sha256", "kicad", "copper_layers": ["F.Cu", ...], "layer_names": {canonical: the user's name},
               "bbox": [x1, y1, x2, y2], "outline": {"closed": bool, "polygons": [{"outline": [[x, y], ...],
               "holes": [[[x, y], ...]]}]}, "filled": bool, "unconnected": KiCad's count of open connections},
     "nets": {name: {"code", "class", "pads", "tracks", "vias"}},
     "footprints": [{"ref", "uuid", "lib", "value", "at", "rot", "side": "F" | "B", "locked", "path", "sheet",
                     "sheet_file", "attributes": [...], "bbox", "courtyard": [polygon ...], "edge_cuts": n drawings
                     of the footprint on Edge.Cuts (a part that carries the outline), "pads": n}],
     "pads": [{"id": "U1.5" (a NAME, not unique: a connector may have four pads numbered 2), "ref", "number", "uuid"
               (unique: what every list below names a pad by), "net", "at", "layers", "kind": smd | thru | npth |
               edge, "size", "drill", "bbox", "shape": {layer: [[x, y], ...] the pad's copper as KiCad draws it},
               "pin_type", "pin_function", "tracks": [uuid of the tracks and vias KiCad's connectivity joins to it],
               "pads": [uuid of the pads KiCad's connectivity joins to it directly]}],
     "tracks": [{"uuid", "kind": segment | arc, "net", "layer", "start", "end", "mid", "width", "length", "locked",
                 "joined": [uuid of tracks and vias], "pads": [pad uuid]}],
     "vias": [{"uuid", "net", "at", "diameter", "drill", "layers": [top, bottom], "kind": through | blind_buried |
               micro, "locked", "joined": [...], "pads": [...]}],
     "zones": [{"uuid", "name", "net", "layers", "priority", "rule_area", "keepout": {tracks, vias, pads, copper,
                footprints}, "placement": {"enabled", "source_type", "source"} | None, "outline": [polygon ...],
                "filled": {layer: [polygon ...]}, "min_thickness", "is_filled"}],
     "problems": [what KiCad's Python could not be asked, in words]}

A polygon is {"outline": [[x, y], ...], "holes": [[[x, y], ...], ...]}.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import uuid
from pathlib import Path
from typing import List, Optional

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
ROOT = BENCH.parent
sys.path.insert(0, str(BENCH / "frozen"))

from pcbx_snapshot import kicad                      # noqa: E402  (the judge's frozen way into KiCad)

SCRATCH = ROOT / "work" / "CHECKER" / "features"
CONTEXT_SUFFIXES = (".kicad_pro", ".kicad_dru", ".kicad_sch", ".kicad_sym", ".kicad_wks", ".kicad_mod")
CONTEXT_NAMES = ("fp-lib-table", "sym-lib-table")

_FACTS = r'''
import json, sys, pcbnew

source, target, fill = sys.argv[1], sys.argv[2], sys.argv[3] == "fill"
problems = []
board = pcbnew.LoadBoard(source)
if board is None:
    json.dump({"error": "KiCad could not load the board"}, open(target, "w", encoding="utf-8"))
    sys.exit(3)
filled = False
if fill:
    try:
        board.BuildConnectivity()
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        filled = True
    except Exception as error:
        problems.append("zones not filled: %r" % (error,))
board.BuildConnectivity()
connectivity = board.GetConnectivity()


def mm(value):
    return round(pcbnew.ToMM(value), 6)


def point(p):
    return [mm(p.x), mm(p.y)]


def box(b):
    return [mm(b.GetLeft()), mm(b.GetTop()), mm(b.GetRight()), mm(b.GetBottom())]


def uid(item):
    return item.m_Uuid.AsString()


def canonical(layer):
    for ask in (lambda: pcbnew.BOARD.GetStandardLayerName(layer), lambda: pcbnew.LayerName(layer)):
        try:
            name = str(ask())
            if name:
                return name
        except Exception:
            continue
    return str(board.GetLayerName(layer))


def chain(line):
    return [point(line.CPoint(index)) for index in range(line.PointCount())]


def polygons(shape):
    found = []
    for index in range(shape.OutlineCount()):
        holes = [chain(shape.Hole(index, hole)) for hole in range(shape.HoleCount(index))]
        found.append({"outline": chain(shape.Outline(index)), "holes": holes})
    return found


def copper_of(layer_set):
    """The copper layers of a layer set THAT THIS BOARD HAS (a through-hole pad names all thirty-two)."""
    try:
        return [canonical(layer) for layer in layer_set.CuStack() if layer in ENABLED]
    except Exception:
        return [canonical(layer) for layer in layer_set.Seq() if pcbnew.IsCopperLayer(layer) and layer in ENABLED]


def first(*asks):
    """The first way of asking that this KiCad knows (the Python API moved between KiCad 7, 8 and 9)."""
    error = None
    for ask in asks:
        try:
            return ask()
        except Exception as caught:
            error = caught
    raise error


copper = [layer for layer in board.GetEnabledLayers().CuStack()]
ENABLED = set(copper)
SHAPE_ERROR = pcbnew.FromMM(0.002)                    # how far a pad's polygon may lie inside its true outline
outline = pcbnew.SHAPE_POLY_SET()
try:
    closed = bool(board.GetBoardPolygonOutlines(outline))
except Exception as error:
    closed = False
    problems.append("board outline not asked: %r" % (error,))
try:
    unconnected = int(connectivity.GetUnconnectedCount(False))
except Exception as error:
    unconnected = None
    problems.append("unconnected count not asked: %r" % (error,))

facts = {
    "board": {
        "kicad": pcbnew.GetBuildVersion(),
        "copper_layers": [canonical(layer) for layer in copper],
        "layer_names": {canonical(layer): str(board.GetLayerName(layer)) for layer in copper},
        "bbox": box(board.GetBoardEdgesBoundingBox()),
        "outline": {"closed": closed, "polygons": polygons(outline) if closed else []},
        "filled": filled,
        "unconnected": unconnected,
    },
    "nets": {}, "footprints": [], "pads": [], "tracks": [], "vias": [], "zones": [], "problems": problems,
}

for name, net in board.GetNetsByName().items():
    name = str(name)
    if not name:
        continue
    try:
        net_class = str(net.GetNetClassName())
    except Exception:
        net_class = ""
    facts["nets"][name] = {"code": int(net.GetNetCode()), "class": net_class, "pads": 0, "tracks": 0, "vias": 0}


def count(net, what):
    if net in facts["nets"]:
        facts["nets"][net][what] += 1


def joined(item):
    tracks, pads = [], []
    try:
        tracks = sorted(uid(other) for other in connectivity.GetConnectedTracks(item))
    except Exception as error:
        if not any(text.startswith("connected tracks") for text in problems):
            problems.append("connected tracks not asked: %r" % (error,))
    try:
        pads = sorted(uid(pad) for pad in connectivity.GetConnectedPads(item))
    except Exception as error:
        if not any(text.startswith("connected pads") for text in problems):
            problems.append("connected pads not asked: %r" % (error,))
    return tracks, pads


ATTRIBUTES = [(name, getattr(pcbnew, name)) for name in
              ("FP_THROUGH_HOLE", "FP_SMD", "FP_EXCLUDE_FROM_POS_FILES", "FP_EXCLUDE_FROM_BOM", "FP_BOARD_ONLY", "FP_DNP")
              if hasattr(pcbnew, name)]
PAD_KINDS = {}
for name, kind in (("PAD_ATTRIB_PTH", "thru"), ("PAD_ATTRIB_SMD", "smd"), ("PAD_ATTRIB_CONN", "edge"),
                   ("PAD_ATTRIB_NPTH", "npth")):
    if hasattr(pcbnew, name):
        PAD_KINDS[getattr(pcbnew, name)] = kind

for footprint in board.GetFootprints():
    ref = str(footprint.GetReference())
    courtyard = []
    try:
        try:
            footprint.BuildCourtyardCaches()
        except Exception:
            pass
        layer = pcbnew.B_CrtYd if footprint.IsFlipped() else pcbnew.F_CrtYd
        courtyard = polygons(footprint.GetCourtyard(layer))
    except Exception as error:
        if not any(text.startswith("courtyard") for text in problems):
            problems.append("courtyard not asked: %r" % (error,))
    edge = 0
    try:
        edge = sum(1 for drawing in footprint.GraphicalItems() if drawing.GetLayer() == pcbnew.Edge_Cuts)
    except Exception:
        pass
    try:
        attributes = [name for name, bit in ATTRIBUTES if footprint.GetAttributes() & bit]
    except Exception:
        attributes = []
    pads = list(footprint.Pads())
    facts["footprints"].append({
        "ref": ref, "uuid": uid(footprint), "lib": str(footprint.GetFPID().GetUniStringLibId()),
        "value": str(footprint.GetValue()), "at": point(footprint.GetPosition()),
        "rot": round(float(footprint.GetOrientationDegrees()), 4), "side": "B" if footprint.IsFlipped() else "F",
        "locked": bool(footprint.IsLocked()), "path": str(footprint.GetPath().AsString()),
        "sheet": str(first(lambda: footprint.GetSheetname(), lambda: "")),
        "sheet_file": str(first(lambda: footprint.GetSheetfile(), lambda: "")),
        "attributes": attributes,
        "bbox": box(first(lambda: footprint.GetBoundingBox(False), lambda: footprint.GetBoundingBox(False, False),
                          lambda: footprint.GetBoundingBox())),
        "courtyard": courtyard, "edge_cuts": edge, "pads": len(pads)})
    for pad in pads:
        net = str(pad.GetNetname())
        count(net, "pads")
        tracks, touching = joined(pad)
        size = first(lambda: pad.GetSize(pcbnew.F_Cu), lambda: pad.GetSize())
        drill = pad.GetDrillSize()
        shapes = {}
        for layer in copper:                              # the pad's copper as KiCad draws it, per layer it is on
            if not pad.IsOnLayer(layer):
                continue
            copper_shape = pcbnew.SHAPE_POLY_SET()
            try:
                pad.TransformShapeToPolygon(copper_shape, layer, 0, SHAPE_ERROR, pcbnew.ERROR_INSIDE)
            except Exception as error:
                if not any(text.startswith("pad shape") for text in problems):
                    problems.append("pad shape not asked: %r" % (error,))
                continue
            if copper_shape.OutlineCount():
                shapes[canonical(layer)] = chain(copper_shape.Outline(0))
        facts["pads"].append({
            "id": "%s.%s" % (ref, pad.GetNumber()), "ref": ref, "number": str(pad.GetNumber()), "uuid": uid(pad),
            "net": net, "at": point(pad.GetPosition()), "layers": copper_of(pad.GetLayerSet()),
            "kind": PAD_KINDS.get(pad.GetAttribute(), "other"), "size": point(size), "drill": point(drill),
            "bbox": box(pad.GetBoundingBox()), "shape": shapes,
            "pin_type": str(first(lambda: pad.GetPinType(), lambda: "")),
            "pin_function": str(first(lambda: pad.GetPinFunction(), lambda: "")), "tracks": tracks,
            "pads": [other for other in touching if other != uid(pad)]})

VIA_KINDS = {}
for name, kind in (("VIATYPE_THROUGH", "through"), ("VIATYPE_BLIND_BURIED", "blind_buried"), ("VIATYPE_MICROVIA", "micro")):
    if hasattr(pcbnew, name):
        VIA_KINDS[getattr(pcbnew, name)] = kind

for track in board.GetTracks():
    kind = track.GetClass()
    net = str(track.GetNetname())
    tracks, pads = joined(track)
    if kind == "PCB_VIA":
        via = track if hasattr(track, "GetDrillValue") else pcbnew.Cast_to_PCB_VIA(track)
        count(net, "vias")
        facts["vias"].append({
            "uuid": uid(via), "net": net, "at": point(via.GetPosition()),
            "diameter": mm(first(lambda: via.GetWidth(pcbnew.F_Cu), lambda: via.GetWidth())),
            "drill": mm(via.GetDrillValue()), "layers": [canonical(via.TopLayer()), canonical(via.BottomLayer())],
            "kind": VIA_KINDS.get(via.GetViaType(), "other"), "locked": bool(via.IsLocked()), "joined": tracks, "pads": pads})
        continue
    count(net, "tracks")
    entry = {"uuid": uid(track), "kind": "arc" if kind == "PCB_ARC" else "segment", "net": net,
             "layer": canonical(track.GetLayer()), "start": point(track.GetStart()), "end": point(track.GetEnd()),
             "mid": None, "width": mm(track.GetWidth()), "length": mm(track.GetLength()), "locked": bool(track.IsLocked()),
             "joined": tracks, "pads": pads}
    if kind == "PCB_ARC":
        arc = track if hasattr(track, "GetMid") else pcbnew.Cast_to_PCB_ARC(track)
        entry["mid"] = point(arc.GetMid())
    facts["tracks"].append(entry)

for zone in board.Zones():
    rule_area = bool(zone.GetIsRuleArea())
    layers = copper_of(zone.GetLayerSet())
    entry = {"uuid": uid(zone), "name": str(zone.GetZoneName()), "net": "" if rule_area else str(zone.GetNetname()),
             "layers": layers, "priority": int(first(lambda: zone.GetAssignedPriority(), lambda: zone.GetPriority(), lambda: 0)),
             "rule_area": rule_area, "keepout": None, "placement": None, "outline": polygons(zone.Outline()),
             "filled": {}, "min_thickness": mm(zone.GetMinThickness()), "is_filled": bool(zone.IsFilled())}
    if rule_area:
        entry["keepout"] = {"tracks": bool(zone.GetDoNotAllowTracks()), "vias": bool(zone.GetDoNotAllowVias()),
                            "pads": bool(zone.GetDoNotAllowPads()), "footprints": bool(zone.GetDoNotAllowFootprints()),
                            "copper": bool(first(lambda: zone.GetDoNotAllowZoneFills(), lambda: zone.GetDoNotAllowCopperPour()))}
        try:
            entry["placement"] = {"enabled": bool(zone.GetRuleAreaPlacementEnabled()),
                                  "source_type": int(zone.GetRuleAreaPlacementSourceType()),
                                  "source": str(zone.GetRuleAreaPlacementSource())}
        except Exception:
            entry["placement"] = None
    else:
        for layer in zone.GetLayerSet().CuStack():
            try:
                entry["filled"][canonical(layer)] = polygons(zone.GetFilledPolysList(layer))
            except Exception as error:
                if not any(text.startswith("zone fill") for text in problems):
                    problems.append("zone fill not asked: %r" % (error,))
    facts["zones"].append(entry)

facts["footprints"].sort(key=lambda entry: (entry["ref"], entry["uuid"]))
facts["pads"].sort(key=lambda entry: (entry["ref"], entry["number"], entry["uuid"]))
facts["tracks"].sort(key=lambda entry: entry["uuid"])
facts["vias"].sort(key=lambda entry: entry["uuid"])
facts["zones"].sort(key=lambda entry: entry["uuid"])
json.dump(facts, open(target, "w", encoding="utf-8"))
print(json.dumps({"footprints": len(facts["footprints"]), "pads": len(facts["pads"]), "tracks": len(facts["tracks"]),
                  "vias": len(facts["vias"]), "zones": len(facts["zones"]), "problems": len(problems)}))
'''


class FactsError(RuntimeError):
    """KiCad could not be asked about a board (the message says what happened)."""


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def scratch(name: str = "") -> Path:
    folder = SCRATCH / (name or f"job_{uuid.uuid4().hex[:10]}")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def board_facts(board_file, fill: bool = True, timeout: float = 1800.0, context_from=None,
                context_stem: Optional[str] = None) -> dict:
    """What KiCad's own Python says about `board_file` (never written to: KiCad loads it and, with `fill`, fills
    the zones in memory - the fills, the connectivity and the count of open connections are then those of the
    board as KiCad would save it now).

    UNDER WHICH RULES KiCad fills: those of the project that lies BESIDE THE BOARD IT LOADS (<stem>.kicad_pro,
    <stem>.kicad_dru). A board in a bare folder is filled under KiCad's DEFAULTS - 0.2 mm clearance also where the
    project asks for 0.1 - and its fills, its pieces and its open connections are then not the project's (BUILDER-B,
    2026-12-07, measured on the H743: regions 0.2 mm narrower, one rail in two islands). So: `context_from` (a
    folder; `context_stem` where its project has another name) lays that project's context beside a COPY of the
    board and KiCad loads the copy. `facts["board"]["rules_found"]` says whether a project file stood beside the
    board that was loaded; with `fill` and without one, `filled_under` says "KiCad's defaults" - a measure that
    reads fills must not be taken from such facts where the project has rules of its own."""
    board_file = Path(board_file).resolve()
    if not board_file.is_file():
        raise FactsError(f"no board file {board_file}")
    folder = scratch()
    target = folder / "facts.json"
    loaded = board_file
    try:
        if context_from is not None:
            beside = folder / "board"
            beside.mkdir(parents=True, exist_ok=True)
            copy_context(Path(context_from).resolve(), beside, context_stem or board_file.stem, new_stem=board_file.stem)
            loaded = beside / board_file.name
            shutil.copyfile(board_file, loaded)
        rules_found = loaded.with_suffix(".kicad_pro").is_file()
        kicad.run_python(_FACTS, [str(loaded), str(target), "fill" if fill else "as-saved"], timeout=timeout)
        facts = json.loads(target.read_text(encoding="utf-8"))
    except Exception as error:                                       # KiCadError, a timeout, no file, bad JSON
        raise FactsError(f"KiCad's Python gave no facts for {board_file.name}: {type(error).__name__}: {str(error)[:600]}") from error
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if "error" in facts:
        raise FactsError(f"{facts['error']}: {board_file}")
    facts["board"].update(file=str(board_file), sha256=sha256_of(board_file), rules_found=rules_found,
                          filled_under=(None if not fill else "the project's rules" if rules_found
                                        else "KiCad's defaults (no project file beside the board)"))
    return facts


def copy_context(source_dir, target_dir, stem: str, new_stem: Optional[str] = None) -> List[Path]:
    """What KiCad needs beside a board to judge it under the project's own rules: <stem>.kicad_pro, <stem>.kicad_dru,
    the schematic sheets, the library tables and the libraries the folder carries. The board is not copied.
    The engine's own output folder INSIDE the context (pcbx_out) is left out - by the path RELATIVE to the context,
    never by where the context itself stands: a proof's round or a hook's board lies UNDER a pcbx_out folder, and
    its project beside it is its context (K-030; until 2026-12-08 the absolute path was tested, such a board got no
    context at all and was filled and judged under KiCad's defaults - CHECKER-2's finding)."""
    source_dir, target_dir = Path(source_dir), Path(target_dir)
    new_stem = new_stem or stem
    copied = []
    for path in sorted(source_dir.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source_dir)
        if "pcbx_out" in relative.parts:
            continue
        suffix = path.suffix.lower()
        if path.name not in CONTEXT_NAMES and suffix not in CONTEXT_SUFFIXES:
            continue
        if suffix in (".kicad_pro", ".kicad_dru") and path.stem != stem:
            continue
        if len(relative.parts) == 1 and path.stem == stem and suffix in (".kicad_pro", ".kicad_dru", ".kicad_sch"):
            relative = Path(new_stem + path.suffix)
        destination = target_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
        copied.append(destination)
    return copied


# KiCad's DRC stops reporting a kind of finding at a limit of its own (drc_engine.cpp: ERROR_LIMIT 199, and
# EXTENDED_ERROR_LIMIT 499 for clearance and for unconnected items; v1's note N-018). A list that stands at its limit
# is CUT OFF: its length is no count, and what it holds per net is which lines fell inside (measured 2026-12-07 on
# video_4layer's route input: 1345 open connections by KiCad's connectivity, 499 in the report before AND after a
# fan-out that closed 14 - '+5V 23 -> 32' in a builder's judge while +5V went 102 -> 97).
REPORT_LIMITS = {"clearance": 499, "unconnected_items": 499}
REPORT_LIMIT = 199


def capped_kinds(report: dict) -> List[str]:
    """The kinds of finding of a DRC report that stand at KiCad's limit - cut off, not counted. Every entry of the
    report counts here, excluded ones too: the limit is on what KiCad reports."""
    counts = {}
    for entry in report.get("violations", []):
        kind = entry.get("type", "?")
        counts[kind] = counts.get(kind, 0) + 1
    capped = sorted(kind for kind, count in counts.items() if count >= REPORT_LIMITS.get(kind, REPORT_LIMIT))
    if len(report.get("unconnected_items", [])) >= REPORT_LIMITS["unconnected_items"]:
        capped.append("unconnected_items")
    return capped


def drc_report(board_file, context_from=None, extra_rules: str = "", fill: bool = True, parity: bool = False,
               keep: Optional[Path] = None, timeout: float = 1800.0, context_stem: Optional[str] = None) -> dict:
    """KiCad's design rules check of `board_file`, on a COPY: the project context of `context_from` (default: the
    board's own folder) is laid beside the copy - its project file, rules and root sheet are those named
    `context_stem` (default: the board's own stem) and are given the board's name, as KiCad pairs them -,
    `extra_rules` (text in KiCad's rule language: the CHECKER's own length and skew rules of a feature test) are
    appended to the copy's .kicad_dru, KiCad fills the zones, then `kicad-cli pcb drc`. Returns {"report": KiCad's
    JSON, "summary": counts by type, "unconnected": [...], "violations": [...], "capped": the kinds whose list stands
    at KiCad's own limit and is CUT OFF (no count: see `capped_kinds`; open connections per net are counted from the
    connectivity - `board_facts` and measures.Pieces.open_by_net - never from "unconnected"), "filled": {...}, "rules_found":
    was there a project file to judge under, "filled_under": which rules the fill was made under (None without
    `fill`), "board": the judged file when `keep` is given}.

    THE FILL IS MADE UNDER THE PROJECT TOO: KiCad fills under the project that lies beside the board it LOADS and
    finds it by that board's own stem. The copy that is filled therefore lies in a folder of its own (`unfilled/`)
    under the board's name, with <stem>.kicad_pro and <stem>.kicad_dru beside it. (Until 2026-12-07 10:00 it was
    named <stem>.unfilled.kicad_pcb beside the context: no project of THAT name lay there, so every fill of this
    function was made under KiCad's defaults - 0.2 mm - and judged under the project's rules: on the H743's own
    board 20 open connections that KiCad does not have, found while measuring B-202.)"""
    board_file = Path(board_file).resolve()
    context = Path(context_from).resolve() if context_from else board_file.parent
    folder = Path(keep) if keep else scratch()
    folder.mkdir(parents=True, exist_ok=True)
    stem = board_file.stem
    try:
        copy_context(context, folder, context_stem or stem, new_stem=stem)
        rules = folder / (stem + ".kicad_dru")
        if extra_rules.strip():
            before = rules.read_text(encoding="utf-8") if rules.is_file() else "(version 1)\n"
            rules.write_text(before.rstrip("\n") + "\n\n# the CHECKER's rules for this measure (bench/features)\n"
                             + extra_rules.strip("\n") + "\n", encoding="utf-8")
        judged = folder / (stem + ".kicad_pcb")
        rules_found = (folder / (stem + ".kicad_pro")).is_file()
        filled = None
        if fill:
            first = folder / "unfilled"                                  # the board KiCad loads to fill, under its own name,
            first.mkdir(parents=True, exist_ok=True)                     # its project and its rules beside it
            plain = first / (stem + ".kicad_pcb")
            shutil.copyfile(board_file, plain)
            for suffix in (".kicad_pro", ".kicad_dru"):
                if (folder / (stem + suffix)).is_file():
                    shutil.copyfile(folder / (stem + suffix), first / (stem + suffix))
            filled = kicad.refill_zones(plain, judged, timeout=timeout)
        else:
            shutil.copyfile(board_file, judged)
        report = kicad.drc(judged, parity=parity, timeout=timeout)
        summary = kicad.drc_summary(report)
        return {"report": report, "summary": summary, "filled": filled, "capped": capped_kinds(report),
                "rules_found": rules_found,
                "filled_under": (None if not fill else "the project's rules" if rules_found
                                 else "KiCad's defaults (no project file beside the board)"),
                "violations": [entry for entry in report.get("violations", []) if not entry.get("excluded")],
                "unconnected": [entry for entry in report.get("unconnected_items", []) if not entry.get("excluded")],
                "board": str(judged) if keep else None}
    except Exception as error:
        raise FactsError(f"KiCad's DRC gave no report for {board_file.name}: {type(error).__name__}: {str(error)[:600]}") from error
    finally:
        if not keep:
            shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":                                           # python bench/features/facts.py BOARD [OUT.json]
    made = board_facts(sys.argv[1])
    text = json.dumps(made, indent=1)
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(text, encoding="utf-8")
    print(json.dumps({key: (len(value) if isinstance(value, (list, dict)) else value) for key, value in made.items()
                      if key != "board"} | {"unconnected": made["board"]["unconnected"], "problems": made["problems"]}))
