"""
pcbx.place.poses - the poses of a footprint that KiCad's library comparison does not accept (ruling N-027 (2), D-180).

    closed = closed_poses(project)        {reference: [[side, rotation], ...]} - poses that would ADD a finding
    asked = ask(project)                  the same with what was measured: per pose the references KiCad names

WHY. `lib_footprint_mismatch` ("Footprint 'TO-252-2' does not match copy in library") is no statement about a layout,
but KiCad 9.0.6 makes it depend on the POSE of the part: measured on the input of esc_rev1.place - the four parts
Q2, D4, Q10, C15 turned in place by KiCad's own code, nothing else touched - 23 findings at 0 and 180 degrees (the
input's own 23), 25 at +90 and -90 degrees: the two TO-252-2 "do not match" at a quarter turn; a D_SMA does not
match once it is flipped to the back. Where a project counts the type as an ERROR the gate (HR-OUT-03: no type with
more errors than the input) refuses a placement for where a transistor points.

WHAT IS DONE. KiCad is asked once per project (not per run): the input board with EVERY movable part in one pose -
front and back, 0 / 90 / 180 / 270 degrees: eight boards made by KiCad's own moves, KiCad's DRC on each. A pose is
CLOSED for a part when KiCad names the part there and does not name it in the input (a part that mismatches as it
came adds nothing wherever it stands; it may lose its finding: U8 of esc_rev1 is named at 0 and 180 degrees and not
at a quarter turn). The answer is kept under <pcbx tmp>/footprint_poses/<sha256>.json - the hash of the board file,
the project's footprint library table, the footprint files of the libraries inside the project folder and the KiCad
version - and read from there afterwards.

Only asked where the project sets `lib_footprint_mismatch` to error (of the 18 place rows: esc_rev1 and
public_rp2040_minimal). Rotations other than the four quarter turns are not asked and not closed.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from .. import kicad
from ..board import Board

TYPE = "lib_footprint_mismatch"
ROTATIONS = (0.0, 90.0, 180.0, -90.0)
SIDES = ("F", "B")


def judged(project) -> bool:
    """Does the project count the library comparison as an error (KiCad's default is a warning)?"""
    severities = project.pro.severities if getattr(project, "pro", None) is not None else {}
    return str(severities.get(TYPE, "warning")).lower() == "error"


def _named(report: dict) -> List[str]:
    """The references KiCad names in `lib_footprint_mismatch` findings ('Footprint Q2')."""
    out = []
    for entry in report.get("violations") or []:
        if entry.get("type") != TYPE or str(entry.get("severity", "")).lower() != "error":
            continue
        for item in entry.get("items") or []:
            text = str(item.get("description", ""))
            if text.startswith("Footprint "):
                out.append(text[len("Footprint "):].strip())
    return sorted(set(out))


def _digest(project) -> str:
    """What the answer depends on: the board file, the project's footprint library table, every footprint file of
    a library inside the project folder, and the KiCad version (it stands for KiCad's own libraries). A run folder
    of pcbx INSIDE the project (`pcbx_out`) is no library and is left out - by the path RELATIVE to the project
    (A-119): a project that itself stands below a `pcbx_out` folder, as the working copy of a proof's round does,
    has its own footprint files in the key like any other."""
    sha = hashlib.sha256()
    sha.update(Path(project.pcb_path).read_bytes())
    folder = Path(project.dir)
    table = folder / "fp-lib-table"
    if table.is_file():
        sha.update(table.read_bytes())
    for path in sorted(folder.rglob("*.kicad_mod")):
        inside = path.relative_to(folder)
        if "pcbx_out" in inside.parts:                       # a run folder of pcbx inside the project is no library
            continue
        sha.update(inside.as_posix().encode("utf-8"))
        sha.update(path.read_bytes())
    sha.update(str(kicad.find().version if hasattr(kicad.find(), "version") else "").encode("utf-8"))
    return sha.hexdigest()


def ask(project, movable: Optional[Iterable[str]] = None, log: Optional[Callable[[str], None]] = None) -> dict:
    """What KiCad says about every pose: {"input": [refs named as the board came], "poses": {"F/0": [refs], ...},
    "closed": {ref: [[side, rot], ...]}, "seconds", "jobs"}. `movable`: the references that may be moved (default:
    every footprint that is not locked). Read from the cache when the board and its library table were asked before."""
    cache = kicad.TMP / "footprint_poses" / f"{_digest(project)}.json"
    if cache.is_file():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            pass
    started = time.time()
    work = kicad.TMP / "footprint_poses" / f"work_{uuid.uuid4().hex[:10]}"
    try:
        source = Board.load(project.pcb_path)
        refs = sorted(set(movable) if movable is not None else {fp.ref for fp in source.footprints if not fp.locked})
        kicad.copy_project_context(project.dir, work / "input", project.name)
        shutil.copyfile(project.pcb_path, work / "input" / Path(project.pcb_path).name)
        base = _named(kicad.drc(work / "input" / Path(project.pcb_path).name, parity=False))
        poses: Dict[str, List[str]] = {}
        jobs = 1
        for side in SIDES:
            for rot in ROTATIONS:
                board = Board.load(project.pcb_path)
                for ref in refs:
                    try:
                        board.move_footprint(ref, rot=rot, side=side)
                    except Exception:
                        continue
                folder = work / f"{side}_{rot:g}"
                kicad.copy_project_context(project.dir, folder, project.name)
                path = board.save(folder / Path(project.pcb_path).name, apply_moves=True)
                poses[f"{side}/{rot:g}"] = _named(kicad.drc(path, parity=False))
                jobs += 1
                if log is not None:
                    log(f"library comparison, every part at {side} {rot:g} deg: KiCad names {len(poses[f'{side}/{rot:g}'])} "
                        f"footprints ({len(base)} as the board came)")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    inherent = set(base)
    closed: Dict[str, list] = {}
    for key, named in poses.items():
        side, rot = key.split("/")
        for ref in named:
            if ref in inherent or ref not in refs:
                continue
            closed.setdefault(ref, []).append([side, float(rot)])
    out = {"schema": 1, "type": TYPE, "input": base, "poses": poses, "closed": closed, "movable": len(refs),
           "seconds": round(time.time() - started, 1), "jobs": jobs}
    cache.parent.mkdir(parents=True, exist_ok=True)
    temporary = cache.with_name(f"{cache.name}.{uuid.uuid4().hex[:6]}.tmp")
    temporary.write_text(json.dumps(out), encoding="utf-8")
    os.replace(temporary, cache)
    return out


def closed_poses(project, movable: Optional[Iterable[str]] = None, log: Optional[Callable[[str], None]] = None) -> Dict[str, list]:
    """{reference: [[side, rotation], ...]} - the poses that would add a `lib_footprint_mismatch` finding; {} where
    the project does not count that type as an error (KiCad is not asked then)."""
    if not judged(project):
        return {}
    return ask(project, movable, log)["closed"]
