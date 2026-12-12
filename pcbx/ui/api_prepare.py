"""
pcbx.ui.api_prepare - /api/ext/prepare: the health check's fix buttons that make pcbx's COPY right before a run (A-821).

    GET  /api/ext/prepare                -> {"offer": [{ref, value, footprint, label, args}], "missing": [refs]}
    POST /api/ext/prepare {"refs": ["U1"], "lib_ids": {"U1": "Valve:Valve_ECC-83-2"}, "base": <a prepared copy>?}
         -> {"ok": true, "input": <the copy's board>, "added": [{ref, footprint, value}], "message": "...",
             "missing_left": [refs], "details": [...]}

The page then starts the run with POST /api/start {"input": <the copy's board>, ...}: the run works on the copy, the
user's board is never written. `base`: a copy made before (inside this board's pcbx_out) to add to - so two buttons
pressed one after the other give one copy with both parts; a part the base has already is not added again.
"""
from __future__ import annotations

import time
from pathlib import Path


def _out_root(board: Path) -> Path:
    from . import runs
    return runs.out_root(board)


def _new_folder(board: Path) -> Path:
    root = _out_root(board)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    for index in range(100):
        folder = root / (f"prepared_{stamp}" if index == 0 else f"prepared_{stamp}_{index}") / "added"
        if not folder.exists():
            return folder
    raise ValueError("no free folder for the copy in pcbx_out")


def _base(board: Path, base) -> Path:
    if not base:
        return board
    path = Path(base).resolve()
    root = _out_root(board).resolve()
    if root not in path.parents or path.suffix != ".kicad_pcb" or not path.is_file():
        from .prepare import PrepareError
        raise PrepareError("the copy to add to must be a board inside this board's pcbx_out folder")
    return path


def get(board, query) -> dict:
    """What the health check offers to add: every missing part whose footprint a library of this KiCad has."""
    from . import facts
    found = facts.gather(Path(board))
    offer = []
    for entry in found.get("missing") or []:
        if entry.get("use"):
            offer.append({"ref": entry["ref"], "value": entry.get("value") or "", "footprint": entry["use"],
                          "label": f"Add {entry['ref']} ({entry['use']}) to the copy",
                          "args": {"refs": [entry["ref"]], "lib_ids": {entry["ref"]: entry["use"]}}})
    return {"offer": offer, "missing": [entry["ref"] for entry in found.get("missing") or []]}


def post(board, body) -> dict:
    """Add the asked parts of the schematic to a copy (pcbx.ui.prepare.add_missing) and say where it is."""
    from . import facts, prepare
    from ..board import Board
    board = Path(board)
    body = body or {}
    refs = [str(ref) for ref in (body.get("refs") or ([body["ref"]] if body.get("ref") else []))]
    if not refs:
        raise prepare.PrepareError("name the part to add (its reference, e.g. U1)")
    lib_ids = dict(body.get("lib_ids") or {})
    if body.get("lib_id") and len(refs) == 1:
        lib_ids.setdefault(refs[0], body["lib_id"])
    source = _base(board, body.get("base"))
    found = facts.gather(board)
    known = {entry["ref"]: entry for entry in found.get("missing") or []}
    for ref in refs:                                    # the footprint the health check offers, unless one is given
        if ref not in lib_ids and known.get(ref, {}).get("use"):
            lib_ids[ref] = known[ref]["use"]
    have = {fp.ref for fp in Board.load(source).footprints} if source != board else set()
    todo = [ref for ref in refs if ref not in have]
    already = [ref for ref in refs if ref in have]
    if not todo:
        return {"ok": True, "input": str(source), "added": [], "already": already,
                "missing_left": [ref for ref in known if ref not in have],
                "message": f"{facts._named(already)} {'is' if len(already) == 1 else 'are'} in pcbx's copy already.",
                "details": [f"copy: {source}"]}
    folder = _new_folder(board)
    out = prepare.add_missing(source, folder, todo, {ref: lib_ids[ref] for ref in todo if lib_ids.get(ref)})
    added = [{"ref": ref, "footprint": lib_ids.get(ref) or known.get(ref, {}).get("footprint", ""),
              "value": known.get(ref, {}).get("value", "")} for ref in todo]
    named = ", ".join(f"{part['ref']} ({part['value']})" if part["value"] else part["ref"] for part in added)
    left = [ref for ref in known if ref not in set(todo) | have]
    message = (f"{named} {'is' if len(added) == 1 else 'are'} added to pcbx's copy, beside the board: the next run "
               f"places and routes {'it' if len(added) == 1 else 'them'}. Your board is not touched.")
    if left:
        message += f" Still missing: {facts._named(left)}."
    return {"ok": True, "input": str(out), "added": added, "already": already, "missing_left": left,
            "message": message,
            "details": [f"copy: {out}", f"footprints: " + ", ".join(f"{part['ref']} {part['footprint']}" for part in added),
                        f"what was done: {out.parent / prepare.ADD_REPORT_NAME}"]}
