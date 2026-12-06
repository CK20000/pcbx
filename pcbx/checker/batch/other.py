"""
pcbx.checker.batch.other - the judge on the owner's boards that are in no benchmark row (CHECKER-B).

"Run the checker on all my existing boards and report" (docs/TASK_BRIEF.md, phase 2). The 21 benchmark boards are
judged by `bench/run_benchmark.py baseline`. Left over in boards/ are:

    boards/esc_revB/                   the ESC with improved copper (same parts as esc_rev1) - reference only
    boards/h743_fc_checkpoints/<n>/    the H743 on its way: pre_routing, block_1 ... block_9_partial, routed_61_open,
                                       ROUTED_COMPLETE, before_revB, before_8_layers

Most checkpoints are a bare board file. KiCad's DRC without the project's rules file gives a wrong result
(sources/FC/H743_FC/analysis/FINDINGS.md:360), so each board is judged in a scratch project: the project file, the
rules file, the schematic and the libraries of its benchmark sibling (boards/h743_fc, boards/esc_rev1) - or its own
where the folder has them - with the board put beside them. The judge itself is CHECKER-V's `python -m pcbx.checker`;
its check.json is the only source of the numbers reported here.

    other_boards() -> [{"name", "board", "sibling", "context"}]
    judge(entry, out_dir, judge_dir=None, timeout=1800) -> {"name", "exit_code", "seconds", "check", "judged_with", "log"}
    section(results) -> markdown                      section 6 of results/baseline/REPORT.md
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from ... import ROOT
from .report import by_type, check_counts, check_sort_key, failed_items, fmt, incomplete, read_json, relative, table

BOARDS = ROOT / "boards"
SCRATCH = ROOT / "tmp" / "checker-b"
SIBLINGS = {"esc_revB": "esc_rev1", "h743_fc_checkpoints": "h743_fc"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_SKIP = {"_holdout", "holdout", "pcbx_out", "__pycache__"}


def context_of(board: Path) -> str:
    """Which project files a board is judged with: "own project" (project file AND schematic beside it),
    "sibling's project, own rules" (a project or rules file beside it, no schematic), "sibling's project"."""
    board = Path(board)
    if board.with_suffix(".kicad_pro").is_file() and board.with_suffix(".kicad_sch").is_file():
        return "own project"
    if board.with_suffix(".kicad_pro").is_file() or board.with_suffix(".kicad_dru").is_file():
        return "sibling's project, own rules"
    return "sibling's project"


def other_boards(boards_dir=None) -> List[dict]:
    """The boards of the owner that are in no benchmark row, in a fixed order. The holdout folder is never entered."""
    boards_dir = Path(boards_dir or BOARDS)
    found: List[dict] = []
    variant = boards_dir / "esc_revB"
    if variant.is_dir():
        for board in sorted(variant.glob("*.kicad_pcb")):
            found.append({"name": "esc_revB", "board": board, "sibling": SIBLINGS["esc_revB"],
                          "context": context_of(board)})
    checkpoints = boards_dir / "h743_fc_checkpoints"
    if checkpoints.is_dir():
        for folder in sorted(path for path in checkpoints.iterdir() if path.is_dir() and path.name not in _SKIP):
            for board in sorted(folder.glob("*.kicad_pcb")):
                found.append({"name": f"h743_fc_checkpoints/{folder.name}", "board": board,
                              "sibling": SIBLINGS["h743_fc_checkpoints"],
                              "context": context_of(board)})
    return found


def sibling_board(sibling: str, boards_dir=None) -> Optional[Path]:
    """The board file of a benchmark board (boards/registry.json)."""
    boards_dir = Path(boards_dir or BOARDS)
    for entry in read_json(boards_dir / "registry.json") or []:
        if entry.get("name") == sibling and entry.get("pcb"):
            return ROOT / entry["pcb"]
    boards = sorted((boards_dir / sibling).glob("*.kicad_pcb"))
    return boards[0] if boards else None


def prepare(entry: dict, scratch: Path, boards_dir=None) -> Path:
    """A scratch project for one board, so that KiCad finds the rules, the schematic and the libraries beside it.

    A board with its own project file and schematic is judged with its own folder. Otherwise the project context
    of its sibling is taken (everything but board files), over it the board's own project and rules file where it
    has them, and the board is put beside them under the sibling's file name. Returns the board path in `scratch`."""
    board = Path(entry["board"])
    if context_of(board) == "own project":
        source, stem = board.parent, board.stem
    else:
        reference = sibling_board(entry["sibling"], boards_dir)
        if reference is None:
            raise FileNotFoundError(f"no board of {entry['sibling']} in boards/")
        source, stem = reference.parent, reference.stem
    scratch = Path(scratch)
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)
    for path in sorted(source.rglob("*")):
        inner = path.relative_to(source)
        if (not path.is_file() or path.suffix.lower() == ".kicad_pcb" or _SKIP.intersection(inner.parts)
                or any(part.endswith("-backups") or part.startswith(".") for part in inner.parts[:-1])):
            continue
        (scratch / inner).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, scratch / inner)
    if source != board.parent:
        for suffix in (".kicad_pro", ".kicad_dru"):             # the board's own rules win where it has them
            own = board.with_suffix(suffix)
            if own.is_file():
                shutil.copyfile(own, scratch / f"{stem}{suffix}")
    shutil.copyfile(board, scratch / f"{stem}.kicad_pcb")
    return scratch / f"{stem}.kicad_pcb"


def judge(entry: dict, out_dir, judge_dir=None, timeout: float = 1800.0, boards_dir=None) -> dict:
    """`python -m pcbx.checker` on one board (its own process: one KiCad job per process). The judge inputs of the
    sibling are used when they exist. Returns the record that `section()` prints; check.json stays in `out_dir`."""
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    scratch = SCRATCH / f"other_{uuid.uuid4().hex[:8]}"
    judge_dir = Path(judge_dir or ROOT / "results" / "judge") / entry["sibling"]
    record = {"name": entry["name"], "board": relative(entry["board"]), "sibling": entry["sibling"],
              "context": entry.get("context") or context_of(entry["board"]), "exit_code": None, "seconds": None,
              "check": None, "judge_inputs": False, "log": ""}
    started = time.time()
    try:
        board = prepare(entry, scratch, boards_dir)
        command = [sys.executable, "-m", "pcbx.checker", str(board), "--out", str(out_dir)]
        classes, currents = judge_dir / "classes.json", judge_dir / "currents.json"
        if classes.is_file() and currents.is_file():
            command += ["--classes", str(classes), "--currents", str(currents)]
            record["judge_inputs"] = True
            if (judge_dir / "planes.json").is_file():           # N-001: the plane layers are a judge input
                command += ["--planes", str(judge_dir / "planes.json")]
        environment = dict(os.environ, PYTHONIOENCODING="utf-8")
        for key in ("PCBX_FINAL_HOLDOUT", "PCBX_BENCH_MANIFEST", "PCBX_BASELINE_DIR"):
            environment.pop(key, None)
        try:
            done = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout,
                                  env=environment, creationflags=NO_WINDOW, encoding="utf-8", errors="replace")
            record["exit_code"] = done.returncode
            record["log"] = ((done.stdout or "") + (done.stderr or ""))[-1500:]
        except subprocess.TimeoutExpired:
            record["log"] = f"ended after {timeout:.0f} s"
        record["check"] = read_json(out_dir / "check.json") if record["exit_code"] in (0, 1) else None
    except (OSError, FileNotFoundError) as error:
        record["log"] = f"{type(error).__name__}: {error}"
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        shutil.rmtree(out_dir / "check_work", ignore_errors=True)
    record["seconds"] = round(time.time() - started, 1)
    (out_dir / "record.json").write_text(json.dumps({key: value for key, value in record.items() if key != "check"},
                                                    indent=1), encoding="utf-8")
    return record


def load(out_root) -> List[dict]:
    """The records of an earlier `judge` of every board, read back from `out_root/<name>/`."""
    out_root = Path(out_root)
    records = []
    for entry in other_boards():
        folder = out_root / entry["name"]
        record = read_json(folder / "record.json")
        if record is None:
            continue
        record["check"] = read_json(folder / "check.json")
        records.append(record)
    return records


def section(records: List[dict]) -> str:
    """Section 6 of results/baseline/REPORT.md: KiCad's numbers and the checks of every board that is in no row."""
    if not records:
        return "Not judged yet."
    lines = ["These boards are in no benchmark row and have no score. Each was judged by `python -m pcbx.checker` in a "
             "scratch project. A board whose folder has a project file and a schematic is judged with its own; the "
             "others - most checkpoints are a bare board file, and KiCad's DRC without the rules file is wrong - with "
             "the project file, the rules file, the schematic and the libraries of their benchmark sibling beside "
             "them, their own project and rules file on top where the folder has one (column \"Project files\"). The "
             "judge inputs (net classes, currents, plane layers) are the sibling's. Numbers: KiCad's report after a "
             "fill, as the check.json gives them.", ""]
    rows = []
    for record in records:
        check = record.get("check")
        if not check:
            rows.append([f"`{record['name']}`", record["sibling"], record.get("context") or "-",
                         "-", "-", "-", "-", "-", f"NOT JUDGED (exit {record.get('exit_code')}): "
                         + " ".join(str(record.get("log") or "").split())[-160:]])
            continue
        kicad = check.get("kicad") or {}
        counts = check_counts(check)
        items = sum(count["total"] for count in counts.values())
        passed = sum(count["passed"] for count in counts.values())
        failed: Dict[str, int] = {}
        for item in failed_items(check):
            failed[item["check"]] = failed.get(item["check"], 0) + 1
        rows.append([f"`{record['name']}`", record["sibling"] + ("" if record.get("judge_inputs") else " (no judge inputs)"),
                     record.get("context") or "-", fmt(kicad.get("unconnected")),
                     fmt(kicad.get("errors")) + (f" ({by_type(kicad.get('errors_by_type'))})" if kicad.get("errors") else ""),
                     fmt(kicad.get("parity")), f"{passed}/{items}" if items else "-",
                     ", ".join(f"{check_id} {failed[check_id]}" for check_id in sorted(failed, key=check_sort_key)) or "-",
                     ""])
    lines += table(["Board", "Judge inputs of", "Project files", "Unconnected", "DRC errors (all types)", "Parity",
                    "Check items passed", "Failed items per check", "Note"], rows, "lllrlrrll")
    missing = sorted({check_id for record in records for check_id in incomplete(record.get("check"))}, key=check_sort_key)
    if missing:
        lines += ["", f"The checker was not complete when these boards were judged (`\"complete\": false`; missing: "
                  f"{', '.join(missing)}): the engineering checks of this table are to be made again."]
    if any(record.get("check") and not record.get("judge_inputs") for record in records):
        lines += ["", "\"no judge inputs\": the net classes and currents of the sibling did not exist yet, so the "
                  "checker had no item to judge on that board - KiCad's numbers are complete, the checks are not."]
    return "\n".join(lines)
