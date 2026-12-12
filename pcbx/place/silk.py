"""
pcbx.place.silk - the silkscreen after a placement: a text that KiCad's DRC finds on a pad opening or on other
silkscreen is hidden (task B-502; hard rule HR-OUT-03).

    types = judged(project)                      the silkscreen findings this project counts as ERRORS
    done = tidy(board_path, work_dir, moved, inherent=(), log=None)
        -> {"path": Path, "hidden": [{"ref", "what", "text", "type", "against"}], "left": {type: n}, "rounds": n, ...}

Why. A part that is moved takes its silkscreen with it. Measured on the 18 place rows with the placement of the
block loop (B-504): on six boards whose project counts `silk_overlap` / `silk_over_copper` as errors the placed
board had more of them than its input - complex_hierarchy 120 where the input has 6, ecc83_tube_amp 9 where it has
none - and "pcbx adds no KiCad DRC error, per violation type" (HR-OUT-03) makes such a board a refused one. Each
of the findings looked at names a TEXT (45 of 45 on ecc83_tube_amp and pic_programmer: the reference of a part on
the outline of its neighbour, a value or a polarity letter on a pad opening): the courtyards keep the drawn
outlines of two parts apart, nothing keeps a designator off the next part.

What is done. KiCad's own DRC is asked about the placed board (it measures the letters; pcbx reads no font). Of
every silkscreen finding that the INPUT of the run did not have, one text is hidden in the file - `(hide yes)`, as
KiCad writes it: a text of a part the run moved before a text of a part that kept its place, a value or another
footprint text before a reference. The DRC is asked again until nothing new is left (at most `rounds` times).
A finding without any footprint text (two drawn outlines, an outline on a pad) cannot be answered so: it is counted
in `left`, and the judge of the run will say what it thinks of it. The same for `silk_edge_clearance` where a project
counts it: a designator that hangs over the board edge is hidden, a drawn outline there is left to the judge.

What this is NOT: no DRC exclusion, no changed severity, no rule relaxed - the cause of the finding is taken off the
silkscreen. It costs designators: every hidden text is one row of deviations.csv (the stage writes them), and the
owner's own board carries no silkscreen text at all (sources/FC/H743_FC/LAYOUT_NOTES.md: "There are no silkscreen
text labels; graphical orientation marks remain"). Moving a text to a free place instead of hiding it is the better
answer and is not built yet.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence

from .. import kicad, sexpr
from ..board import Board

TYPES = ("silk_overlap", "silk_over_copper", "silk_edge_clearance")      # the last: a text at or over the board edge
TEXT_HEADS = ("property", "fp_text", "fp_text_box")
RANK = {"value": 0, "text": 1, "reference": 2}          # what is hidden first when a finding names two texts

# The letters of the BOARD's own silkscreen texts as KiCad draws them (the one thing only KiCad knows: its font).
# The same call as pcbx.kicad.text_outlines makes for the texts on copper, for the two silkscreen layers.
_BOARD_TEXTS = """
    import sys, json
    import pcbnew
    board = pcbnew.LoadBoard(sys.argv[1])
    wanted = (pcbnew.F_SilkS, pcbnew.B_SilkS)
    rows = {}
    for drawing in board.GetDrawings():
        if drawing.GetClass() != "PCB_TEXT" or drawing.GetLayer() not in wanted or not drawing.IsVisible():
            continue
        poly = pcbnew.SHAPE_POLY_SET()
        drawing.TransformTextToPolySet(poly, 0, 5000, pcbnew.ERROR_INSIDE)
        rings = []
        for index in range(poly.OutlineCount()):
            line = poly.Outline(index)
            rings.append([[line.CPoint(i).x / 1e6, line.CPoint(i).y / 1e6] for i in range(line.PointCount())])
        rows[drawing.m_Uuid.AsString()] = {"layer": pcbnew.BOARD.GetStandardLayerName(drawing.GetLayer()),
                                           "text": drawing.GetText()[:40], "rings": rings}
    print("TEXTS" + json.dumps(rows))
"""


def board_text_outlines(board_path, timeout: float = 300.0) -> Dict[str, dict]:
    """The letters of every visible text the BOARD carries on its silkscreen, as KiCad draws them:
    {uuid of the text: {"layer", "text", "rings": [[[x, y], ...], ...]}} in mm, board coordinates (the outer outlines
    of KiCad's `TransformTextToPolySet`, arcs cut into chords at most 0.005 mm inside the true outline).
    One KiCad job per board FILE - KiCad loads a copy in a scratch folder, never the file where it lies -, kept under
    <pcbx tmp>/silk_outlines/<sha256 of the file>.json and read from there afterwards. Used by
    pcbx.place.model.silk_drawings: a part keeps off the letters, not off a box that holds them for certain."""
    import hashlib
    import json
    import os
    import shutil
    import uuid as uuid_module
    board_path = Path(board_path)
    digest = hashlib.sha256(board_path.read_bytes()).hexdigest()
    cache = kicad.TMP / "silk_outlines" / f"{digest}.json"
    if cache.is_file():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            pass                                               # a damaged cache file: ask KiCad again
    work = kicad.TMP / "silk_outlines" / f"work_{uuid_module.uuid4().hex[:10]}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        copy = work / board_path.name
        shutil.copyfile(str(board_path), str(copy))
        out = kicad.run_python(_BOARD_TEXTS, args=[copy], timeout=timeout)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if "TEXTS" not in out:
        raise kicad.KiCadError(f"KiCad gave no silkscreen text outlines for {board_path.name}: {out[-300:]}")
    rows = json.loads(out[out.index("TEXTS") + 5:])
    temporary = cache.with_name(f"{cache.name}.{uuid_module.uuid4().hex[:6]}.tmp")
    temporary.write_text(json.dumps(rows), encoding="utf-8")
    os.replace(temporary, cache)
    return rows


def judged(project) -> List[str]:
    """The silkscreen findings the project's own severities count as errors (KiCad's default for both is a warning)."""
    severities = project.pro.severities if getattr(project, "pro", None) is not None else {}
    return [name for name in TYPES if str(severities.get(name, "warning")).lower() == "error"]


def findings(report: dict, types: Sequence[str] = TYPES) -> List[dict]:
    """The silkscreen ERRORS of a DRC report (pcbx.kicad.drc)."""
    return [entry for entry in report.get("violations") or []
            if entry.get("type") in types and str(entry.get("severity", "")).lower() == "error"]


def key_of(entry: dict) -> tuple:
    """What makes two findings the same one: the type and the items it names."""
    return (entry.get("type"),) + tuple(sorted(str(item.get("uuid", "")) for item in entry.get("items") or []))


def _texts(board) -> Dict[str, tuple]:
    """uuid -> (footprint, node, 'reference' | 'value' | 'text') for every text the footprints carry."""
    out: Dict[str, tuple] = {}
    for fp in board.footprints:
        for child in fp.node.children():
            if child.head not in TEXT_HEADS:
                continue
            uuid = child.value("uuid", "") or child.value("tstamp", "") or ""
            if not uuid:
                continue
            what = "text"
            atoms = [str(value) for value in child.values()][:2]
            if child.head == "property" and atoms and atoms[0] in ("Reference", "Value"):
                what = atoms[0].lower()
            elif child.head == "fp_text" and atoms and atoms[0] in ("reference", "value"):
                what = atoms[0]
            out[str(uuid)] = (fp, child, what)
    return out


def _shown(node) -> str:
    atoms = [str(value) for value in node.values()]
    if node.head == "property":
        return atoms[1] if len(atoms) > 1 else ""
    return atoms[1] if len(atoms) > 1 else (atoms[0] if atoms else "")


def hide(board, node) -> bool:
    """`(hide yes)` on a footprint text, where KiCad 8 / 9 write it (a child of the text itself, before its uuid).
    -> True when the file changed."""
    existing = node.child("hide")
    if existing is not None:
        if str(existing.value() or "").lower() in ("yes", "true"):
            return False
        existing.set_atoms("yes")
        return True
    style, newline = board.doc.style, board.doc.newline
    index, lead = len(node.items), None
    for position, child in enumerate(node.items):
        if isinstance(child, sexpr.Node) and child.head in ("uuid", "tstamp", "effects"):
            index, lead = position, node.ws[position]
            break
    level = 3
    if lead is not None and newline in lead and style:
        level = lead.split(newline)[-1].count(style)
    child = sexpr.build(["hide", "yes"], indent=level, style=style, newline=newline)
    node.insert(index, child, newline + style * level)
    return True


def tidy(board_path, work_dir, moved: Iterable[str] = (), inherent: Iterable[tuple] = (), types: Sequence[str] = TYPES,
         rounds: int = 3, log: Optional[Callable[[str], None]] = None) -> dict:
    """Hide the texts KiCad's DRC names in silkscreen errors of the placed board `board_path` that the input did
    not have (`inherent`: the `key_of` of the input's findings). Every round writes the board under its OWN name
    into a new folder of `work_dir`, with the project files beside it (KiCad pairs a board with its project by
    name, and judges with the project's severities). `moved`: the parts the run gave a place.
    -> {"path": the board to go on with (`board_path` itself when nothing was hidden), "hidden", "left", ...}"""
    board_path, work_dir = Path(board_path), Path(work_dir)
    moved, known = set(moved), set(inherent)
    started = time.time()
    board = Board.load(board_path)
    texts = _texts(board)
    hidden: List[dict] = []
    left: Dict[str, int] = {}
    current = board_path
    asked = 0
    for number in range(1, rounds + 1):
        report = kicad.drc(current, parity=False)
        asked += 1
        fresh = [entry for entry in findings(report, types) if key_of(entry) not in known]
        left = {}
        changed = 0
        for entry in fresh:
            items = entry.get("items") or []
            candidates = []
            for item in items:
                found = texts.get(str(item.get("uuid", "")))
                if found is not None:
                    fp, node, what = found
                    candidates.append((0 if fp.ref in moved else 1, RANK.get(what, 1), fp.ref, str(item.get("uuid")), fp, node, what))
            if not candidates:
                left[entry["type"]] = left.get(entry["type"], 0) + 1
                continue
            candidates.sort(key=lambda candidate: candidate[:4])
            _moved_first, _rank, ref, uuid, fp, node, what = candidates[0]
            if hide(board, node):
                changed += 1
                others = [str(item.get("description", "")) for item in items if str(item.get("uuid", "")) != uuid]
                hidden.append({"ref": ref, "what": what, "text": _shown(node), "type": entry["type"],
                               "against": "; ".join(others) or "a pad opening in the solder mask"})
        if log is not None:
            log(f"silkscreen, DRC {number}: {len(fresh)} findings the input does not have, {changed} texts hidden"
                + (f", {sum(left.values())} without a text to hide" if left else ""))
        if not changed:
            break
        folder = work_dir / f"silk_{number}"
        kicad.copy_project_context(board_path.parent, folder, board_path.stem)
        current = board.save(folder / board_path.name, apply_moves=False)
    return {"path": current, "hidden": hidden, "left": left, "rounds": asked, "seconds": round(time.time() - started, 1)}
