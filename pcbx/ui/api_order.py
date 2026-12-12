"""
pcbx.ui.api_order - "Make order files" (task B-822, round UI-2): what a fab and an assembler need, made from a run's
result board by kicad-cli (hidden), into <run>/order/:

    gerbers/                  every copper layer, mask, paste, silkscreen and the outline (Gerber X2, Protel names)
    drill/                    Excellon in mm, plated and non-plated holes apart, a drill map
    <board>-positions.csv     pick and place, mm, both sides
    <board>-bom.csv           the parts list, grouped by value and footprint (when there is a schematic)
    <board>-order.zip         all of it in one file

POST {"run": X}               starts it as a hidden job (python -m pcbx.ui.api_order <run folder>); {"state": "working"}
POST {"run": X, "do": "stop"} ends that job
GET  ?run=X                   {state: none | working | done | failed | stopped, level: ready | check | not_ready |
                              failed, title (one plain sentence), step, zip, folder, files: [{name, kind, bytes}],
                              warnings: [plain sentences, each with what to do], details: [the commands, exit codes]}

The user's board is never written: the files come from the run's own copy (its result board, its schematic copy).
`make(run_folder)` does the work in this process (the job's runner and the tests use it).
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

from . import tooljobs

ORDER = "order"
STEP_TIMEOUT_S = 240
OTHER_LAYERS = ("F.Paste", "B.Paste", "F.Silkscreen", "B.Silkscreen", "F.Mask", "B.Mask", "Edge.Cuts")
KINDS = {".gtl": "Gerber", ".gbl": "Gerber", ".gto": "Gerber", ".gbo": "Gerber", ".gts": "Gerber", ".gbs": "Gerber",
         ".gtp": "Gerber", ".gbp": "Gerber", ".gm1": "Gerber", ".gbr": "Gerber", ".gbrjob": "Gerber job",
         ".drl": "drill", ".csv": "table", ".zip": "zip"}


class OrderError(ValueError):
    """A refusal, said as a plain sentence (the server answers it with 400)."""


# ---------------------------------------------------------------------------------------------- places
def run_folder(board_path, run: str) -> Path:
    if not run or "/" in run or "\\" in run or run.startswith("."):
        raise OrderError("Choose a run first: the order files are made from a run's result.")
    folder = Path(board_path).resolve().parent / "pcbx_out" / run
    if not folder.is_dir():
        raise OrderError(f"The run {run} is not there any more - start a new run, then make the order files.")
    return folder


def result_board(folder: Path) -> Optional[Path]:
    from .draw import run_boards
    return run_boards(folder)[1]


def schematic_of(board: Path) -> Optional[Path]:
    """The schematic beside the result board (the run's copy), else none."""
    here = board.with_suffix(".kicad_sch")
    return here if here.is_file() else None


def _read(path: Path) -> Optional[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _kind(path: Path) -> str:
    suffix = path.suffix.lower()
    if "drl_map" in path.name:
        return "drill map"
    if path.name.endswith("-bom.csv"):
        return "parts list"
    if path.name.endswith("-positions.csv"):
        return "positions"
    if suffix.startswith(".g") and suffix[2:].isdigit():
        return "Gerber"
    return KINDS.get(suffix, "file")


# ---------------------------------------------------------------------------------------------- the work
def _cli(args: List[str], details: List[str], what: str) -> None:
    from .. import kicad
    started = time.time()
    try:
        done = kicad.run_cli(args, timeout=STEP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        details.append(f"kicad-cli {' '.join(map(str, args[:3]))}: stopped after {STEP_TIMEOUT_S} s")
        raise OrderError(f"KiCad took longer than {STEP_TIMEOUT_S // 60} minutes to write the {what}.")
    details.append(f"kicad-cli {' '.join(map(str, args[:3]))} ... exit code {done.returncode}, "
                   f"{time.time() - started:.1f} s")
    if done.returncode != 0:
        said = " ".join((done.stderr or done.stdout or "").split())[-300:]
        if said:
            details.append(said)
        raise OrderError(f"KiCad could not write the {what} (see Details).")


def _bom_refs(bom: Path) -> List[str]:
    refs: List[str] = []
    with open(bom, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            for ref in (row.get("Refs") or "").split(","):
                if ref.strip() and not ref.strip().startswith("#"):
                    refs.append(ref.strip())
    return refs


def _warnings(folder: Path, board_path: Path, bom: Optional[Path], board) -> List[dict]:
    """What to check before ordering, plain: [{level: stop | warn, text}]."""
    from .draw import parts_over_edge
    out: List[dict] = []
    record = _read(folder / "run.json") or {}
    total = int(record.get("connections_total") or 0)
    open_ = max(0, min(int(record.get("connections_open") or 0), total)) if total else int(record.get("connections_open") or 0)
    if open_:
        out.append({"level": "stop", "text": f"{open_} of {total} connections are not routed: the fab would make the "
                                             "board with them open. Run again with more time, or route them in KiCad."})
    drc = (((record.get("gate_detail") or {}).get("drc") or {}).get("after") or {})
    errors = int(drc.get("errors") or 0)
    if errors:
        out.append({"level": "stop", "text": f"KiCad's design check finds {errors} error{'s' if errors != 1 else ''} "
                                             "on this board. Open it in KiCad and fix them first."})
    for row in parts_over_edge(board):
        if row["state"] == "off":
            out.append({"level": "stop", "text": f"{row['ref']} is not on the board. Place it inside the outline."})
        else:
            out.append({"level": "warn" if row["meant"] else "stop",
                        "text": f"{row['ref']} sticks out {row['by_mm']:g} mm over the board edge"
                                + (" - fine only if it is meant to overhang." if row["meant"]
                                   else ". Move it inside the outline in KiCad.")})
    if bom is None:
        out.append({"level": "warn", "text": "No parts list: there is no schematic beside the board. "
                                             "Save the schematic with the board, then make the files again."})
    else:
        on_board = {fp.ref for fp in board.footprints}
        missing = [ref for ref in _bom_refs(bom) if ref not in on_board]
        if missing:
            out.append({"level": "stop",
                        "text": f"{', '.join(missing[:8])}{' ...' if len(missing) > 8 else ''} "
                                f"{'is' if len(missing) == 1 else 'are'} in the parts list but not on the board. "
                                f"Add {'it' if len(missing) == 1 else 'them'} first (Before a run: Add "
                                f"{missing[0]} to the copy), then run again."})
    return out


def make(folder, progress=None) -> dict:
    """Write the order files of a run folder; the finished state (also written to <run>/order/job.json by the
    runner). `progress(step)` is told each step in plain words."""
    from ..board import Board
    folder = Path(folder)
    board_path = result_board(folder)
    if board_path is None or not board_path.is_file():
        raise OrderError("This run left no board to make order files from.")
    out = folder / ORDER
    out.mkdir(parents=True, exist_ok=True)
    for old in out.iterdir():                                   # an earlier set: replaced, never mixed
        if old.name in ("job.json", "job.json.part"):
            continue
        if old.is_dir():
            shutil.rmtree(old)
        else:
            old.unlink()
    details: List[str] = [f"made from {board_path}"]
    say = progress or (lambda step: None)
    board = Board.load(board_path)
    stem = board_path.stem
    layers = [layer for layer in (getattr(board, "copper_layers", None) or ["F.Cu", "B.Cu"])] + list(OTHER_LAYERS)

    say("Gerbers")
    gerbers = out / "gerbers"
    gerbers.mkdir()
    _cli(["pcb", "export", "gerbers", "--output", str(gerbers) + os.sep, "--layers", ",".join(layers),
          str(board_path)], details, "Gerbers")
    say("drill files")
    drill = out / "drill"
    drill.mkdir()
    _cli(["pcb", "export", "drill", "--output", str(drill) + os.sep, "--format", "excellon", "--excellon-units", "mm",
          "--excellon-separate-th", "--generate-map", "--map-format", "gerberx2", str(board_path)], details,
         "drill files")
    say("pick-and-place positions")
    _cli(["pcb", "export", "pos", "--output", str(out / f"{stem}-positions.csv"), "--format", "csv", "--units", "mm",
          "--side", "both", str(board_path)], details, "positions")
    schematic = schematic_of(board_path)
    bom = None
    if schematic is not None:
        say("parts list (BOM)")
        bom = out / f"{stem}-bom.csv"
        _cli(["sch", "export", "bom", "--output", str(bom), "--group-by", "Value,Footprint",
              "--ref-range-delimiter", "", str(schematic)], details, "parts list")
        if not bom.is_file():
            bom = None
    say("the zip")
    files = [p for p in sorted(out.rglob("*")) if p.is_file() and p.name not in ("job.json", "job.json.part")]
    archive = out / f"{stem}-order.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in files:
            bundle.write(path, path.relative_to(out).as_posix())
    gerber_files = [p for p in files if p.parent == gerbers and _kind(p) == "Gerber"]
    drill_files = [p for p in files if p.parent == drill and p.suffix.lower() == ".drl"]
    if not gerber_files or not drill_files:
        raise OrderError("KiCad wrote no Gerbers or no drill file for this board (see Details).")
    warnings = _warnings(folder, board_path, bom, board)
    stops = [w for w in warnings if w["level"] == "stop"]
    level = "not_ready" if stops else ("check" if warnings else "ready")
    made = f"Gerbers ({len(gerber_files)} layers), drill, positions" + (", parts list" if bom else "")
    if level == "ready":
        title = f"Order files ready: {made} - one zip."
    elif level == "check":
        title = f"Order files made ({made}) - check {len(warnings)} thing{'s' if len(warnings) != 1 else ''} first."
    else:
        title = (f"Order files made, but the board is not ready to order: {len(stops)} problem"
                 f"{'s' if len(stops) != 1 else ''} below.")
    listing = [{"name": p.relative_to(out).as_posix(), "kind": _kind(p), "bytes": p.stat().st_size}
               for p in files + [archive]]
    return {"state": "done", "level": level, "title": title, "zip": str(archive), "folder": str(out),
            "files": listing, "warnings": [w["text"] for w in warnings], "problems": warnings, "details": details}


# ---------------------------------------------------------------------------------------------- the job
def _job_file(folder: Path) -> Path:
    return folder / ORDER / "job.json"


def _write(folder: Path, state: dict) -> None:
    (folder / ORDER).mkdir(parents=True, exist_ok=True)
    tooljobs._write(_job_file(folder), state)


def status(board_path, run: str) -> dict:
    folder = run_folder(board_path, run)
    state = _read(_job_file(folder))
    if not state:
        has_board = result_board(folder) is not None
        return {"state": "none", "level": "", "run": run, "files": [], "warnings": [], "details": [],
                "title": "Make the files a fab needs: Gerbers, drill, positions and the parts list, in one zip."
                if has_board else "This run left no board: there is nothing to order."}
    if state.get("state") == "working":
        runner = state.get("runner_pid")
        if runner and not tooljobs.alive(runner) and time.time() - float(state.get("started") or 0) > 10:
            state.update({"state": "failed", "level": "failed",
                          "title": "Making the order files stopped without a word. Try again."})
        else:
            state["title"] = f"Making the order files: {state.get('step') or 'starting'} ..."
    state.setdefault("files", [])
    state.setdefault("warnings", [])
    state.setdefault("details", [])
    state["run"] = run
    state["seconds"] = round((state.get("finished") or time.time()) - float(state.get("started") or time.time()), 1)
    state.pop("runner_pid", None)
    return state


def start(board_path, run: str) -> dict:
    folder = run_folder(board_path, run)
    if result_board(folder) is None:
        raise OrderError("This run left no board to make order files from.")
    known = _read(_job_file(folder)) or {}
    if known.get("state") == "working" and tooljobs.alive(known.get("runner_pid")):
        raise OrderError("The order files of this run are being made already - wait a moment.")
    _write(folder, {"state": "working", "step": "starting", "started": time.time(), "run": run})
    runner = subprocess.Popen([tooljobs.engine_python(), "-m", "pcbx.ui.api_order", str(folder)],
                              cwd=str(tooljobs.ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, creationflags=tooljobs.NO_WINDOW)
    state = _read(_job_file(folder)) or {}
    if state.get("state") == "working":
        state["runner_pid"] = runner.pid
        _write(folder, state)
    return status(board_path, run)


def stop(board_path, run: str) -> dict:
    folder = run_folder(board_path, run)
    state = _read(_job_file(folder)) or {}
    if state.get("state") != "working":
        return status(board_path, run)
    tooljobs._kill_tree(state.get("runner_pid"))
    state.update({"state": "stopped", "level": "failed", "finished": time.time(),
                  "title": "Stopped: no order files were made. Press Make order files to try again."})
    _write(folder, state)
    return status(board_path, run)


def run_job(folder) -> int:
    folder = Path(folder)
    state = _read(_job_file(folder)) or {"started": time.time()}
    state.update({"state": "working", "runner_pid": os.getpid()})
    _write(folder, state)

    def progress(step: str) -> None:
        current = _read(_job_file(folder)) or state
        current["step"] = step
        _write(folder, current)

    try:
        result = make(folder, progress)
    except Exception as error:
        plain = isinstance(error, OrderError)
        result = {"state": "failed", "level": "failed",
                  "title": str(error) if plain else "Could not make the order files (see Details).",
                  "details": [] if plain else [f"{type(error).__name__}: {error}"]}
    current = _read(_job_file(folder)) or {}
    if current.get("state") == "stopped":
        return 1
    result.update({"started": state.get("started"), "finished": time.time(), "step": ""})
    _write(folder, result)
    return 0 if result["state"] == "done" else 1


# ---------------------------------------------------------------------------------------------- the endpoint
def _one(query, key: str, default: str = "") -> str:
    value = query.get(key, default) if isinstance(query, dict) else default
    if isinstance(value, list):
        return value[0] if value else default
    return value or default


def get(board_path, query) -> dict:
    return status(board_path, _one(query, "run"))


def post(board_path, body) -> dict:
    body = body or {}
    run = str(body.get("run") or "")
    if body.get("do") == "stop":
        return stop(board_path, run)
    return start(board_path, run)


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: python -m pcbx.ui.api_order <run folder>", file=sys.stderr)
        return 2
    return run_job(args[0])


if __name__ == "__main__":
    sys.exit(main())
