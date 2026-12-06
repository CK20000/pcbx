"""
pcbx.checker.batch.rules_data - the DATA of phase 1 for many boards (CHECKER-B, task K-102; ACCEPTANCE.md
section 8 'Rules', items 1, 2 and 4).

For one board (`board_data`) and for all of them (`merge`, `markdown`):

  1  `python -m pcbx rules <human original> --out <scratch> --no-images`: exit code and seconds; every file of
     the board's folder hashed before and after (HR-OUT-01);
  2  classes.json against the nets of the board file: nets with a class of the eleven and a reason, per class;
  3  rules.json: for every net with a current and every layer, the IPC-2152 width it states against
     bench/reference_calc.py fed with the inputs rules.json states (difference %); the line of rules_report.md
     for the same net and layer read back, compared with rules.json and recomputed from what it prints;
     the via current and count against reference_calc.via_current_a / via_count;
  4  KiCad's DRC (pcbx.checker.drc.run: on copies, zones filled by KiCad) of the human original beside its own
     project files and of the SAME board file beside the project files of the copy `pcbx rules` wrote:
     errors per type, and every violation the copy has in addition with net, layer, place and where
     rules_report.md names it.

NO verdict is made here. The limits of ACCEPTANCE 8 are applied by CHECKER-V (task K-101); this file holds
numbers, lists and where each of them comes from.

The rules engine is never imported: `pcbx rules` runs as a command, its files are read as files, and the
arithmetic is that of the frozen bench/reference_calc.py. Uses pcbx.checker.drc (KiCad's DRC the judge's way)
and pcbx.board (only to name the net of a violating item by its uuid).
"""
from __future__ import annotations

import collections
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from ... import ROOT
from .. import drc

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
RULES_TIMEOUT_S = 1800.0          # `pcbx rules` is ended after this long (recorded as "ended at the limit")
DRC_TIMEOUT_S = 1800.0
PLACE_TOLERANCE_MM = 0.002        # a place of rules_report.md is the place of a violation within this
SCHEMA = 1
# KiCad's DRC report is cut off (CASE-048, ACCEPTANCE_NOTES N-018): at most 199 violations of one type, at most 499
# clearance violations and 499 unconnected items. A count at the cap means "at least".
CAP_LISTED = 199
CAP_LISTED_EXTENDED = 499
WIDTH_DECIMALS = 4                # rules.json and rules_report.md state an IPC width in mm with four decimals
# what is kept of the run folder of `pcbx rules` for the spot checks of CHECKER-V (small text files only)
KEEP_FILES = ("rules_report.md", "rules.json", "classes.json", "classify_report.md", "currents.yaml",
              "layer_plan.json", "run.json", "report.md")
# variables of a caller's shell that would change what the engine does or may read
_ENV_DROP = ("PCBX_TRY", "PCBX_IMPROVEMENTS_FILE", "PCBX_FINAL_HOLDOUT", "PCBX_BENCH_MANIFEST", "PCBX_BASELINE_DIR")

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_PLACE = re.compile(r"\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)")
_LAYER_OF_ITEM = re.compile(r" on ([^,\[\]]+?)(?:,|$)")


# --------------------------------------------------------------------------------------------- small helpers
def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def relative(path) -> str:
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except (ValueError, OSError):
        return str(path)


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def percent(value, reference) -> Optional[float]:
    """(value - reference) / reference in percent; None when one of them is missing or the reference is 0."""
    if value is None or reference is None:
        return None
    try:
        value, reference = float(value), float(reference)
    except (TypeError, ValueError):
        return None
    if reference == 0.0:
        return None
    return round((value - reference) / reference * 100.0, 3)


def load_reference(path):
    """bench/reference_calc.py (frozen) as a module, loaded from its file: the hand calculation of ACCEPTANCE 8."""
    spec = importlib.util.spec_from_file_location("pcbx_reference_calc", str(path))
    if spec is None or spec.loader is None:
        raise FileNotFoundError(f"no reference calculation {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def eleven(preferences_path) -> List[str]:
    """The names of the net classes of knowledge/preferences.yaml (`net_classes`), in the order of the file."""
    import yaml
    data = yaml.safe_load(Path(preferences_path).read_text(encoding="utf-8")) or {}
    return [str(name) for name in (data.get("net_classes") or {})]


# --------------------------------------------------------------------------------------------- the input folder
def folder_state(folder) -> Dict[str, str]:
    """{relative path: sha256} of every file below the folder of a board. Holdout folders are never entered."""
    folder = Path(folder)
    state: Dict[str, str] = {}
    stack = [folder]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir())
        except OSError:
            continue
        for path in entries:
            if path.is_dir():
                if path.name in ("_holdout", "holdout"):
                    continue
                stack.append(path)
            elif path.is_file():
                state[path.relative_to(folder).as_posix()] = sha256_of(path)
    return dict(sorted(state.items()))


def state_changes(before: Dict[str, str], after: Dict[str, str]) -> List[str]:
    """What differs between two folder_state() results: 'changed: x', 'removed: x', 'new: x'."""
    changes = [f"changed: {name}" for name in before if name in after and after[name] != before[name]]
    changes += [f"removed: {name}" for name in before if name not in after]
    changes += [f"new: {name}" for name in after if name not in before]
    return changes


# --------------------------------------------------------------------------------------------- `pcbx rules`
def _start_in_job(command: Sequence[str], **popen):
    """Start a command in a Windows job object of its own -> (the process, the job's handle or None).

    DECISIONS.md D-209 (the owner's rule of 2026-12-02 09:13): what a child started is ended through the job object
    it sits in, never looked up through parent ids. The command is created SUSPENDED, put into the job
    (pcbx.kicad.job_for_child) and only then let run: `python -m pcbx ...` is started through the venv's launcher,
    which starts the real interpreter within milliseconds - a job taken after an ordinary start could miss it.
    Where the suspended start does not work the command is started the ordinary way and the job taken at once."""
    from ... import kicad
    flags = popen.pop("creationflags", 0)
    if os.name == "nt":
        process = subprocess.Popen(list(command), creationflags=flags | 0x00000004, **popen)        # CREATE_SUSPENDED
        job = kicad.job_for_child(process)
        try:
            import ctypes
            from ctypes import wintypes
            ntdll = ctypes.WinDLL("ntdll")
            ntdll.NtResumeProcess.restype = ctypes.c_long
            ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
            running = ntdll.NtResumeProcess(int(process._handle)) == 0
        except (OSError, AttributeError, TypeError, ValueError):
            running = False
        if running:
            return process, job
        kicad.end_child(process, job)                        # it never ran: nothing of it is left
        kicad.close_job(job)
        try:
            process.wait(timeout=30)
        except (OSError, subprocess.SubprocessError):
            pass
    process = subprocess.Popen(list(command), creationflags=flags, **popen)
    return process, kicad.job_for_child(process)


def _end_job(process: subprocess.Popen, job) -> None:
    """End a command this module started, with everything it started: through its job object (else the command
    alone, through its own handle). No process is looked up; nothing else on the PC is touched (D-209)."""
    from ... import kicad
    kicad.end_child(process, job)
    try:
        process.wait(timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


def run_rules(board, out_dir, log, timeout: float = RULES_TIMEOUT_S, extra: Sequence[str] = ()) -> dict:
    """`python -m pcbx rules <board> --out <out_dir> --no-images` as a command of its own, started in pcbx.ROOT
    (inside a snapshot that is the snapshot). Returns {"command", "exit_code", "seconds", "ended_at_limit",
    "limit_s", "log_tail"}; exit_code is None when the command had to be ended."""
    board, out_dir, log = Path(board), Path(out_dir), Path(log)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    log.parent.mkdir(parents=True, exist_ok=True)
    arguments = ["rules", str(board), "--out", str(out_dir), "--no-images", *extra]
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    for key in _ENV_DROP:
        env.pop(key, None)
    started = time.time()
    exit_code: Optional[int] = None
    ended = False
    with open(log, "w", encoding="utf-8", errors="replace") as handle:
        job = None
        try:
            process, job = _start_in_job([sys.executable, "-m", "pcbx", *arguments], cwd=str(ROOT), stdout=handle,
                                         stderr=subprocess.STDOUT, env=env, creationflags=NO_WINDOW)
        except OSError as error:
            handle.write(f"could not be started: {error}\n")
            process = None
        if process is not None:
            from ... import kicad
            kicad.note_pid(process.pid, "pcbx rules", [sys.executable, "-m", "pcbx", *arguments])
            try:
                exit_code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                ended = True
                _end_job(process, job)
            finally:
                kicad.close_job(job)
    seconds = round(time.time() - started, 1)
    try:
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]
    except OSError:
        tail = []
    shown = ["rules", relative(board), "--out", "<run folder>", "--no-images", *extra]
    return {"command": "python -m pcbx " + " ".join(shown), "exit_code": exit_code, "seconds": seconds,
            "ended_at_limit": ended, "limit_s": timeout, "log_tail": [line[:300] for line in tail]}


# --------------------------------------------------------------------------------------------- classes
def class_facts(board, classes_path, known: Sequence[str]) -> dict:
    """classes.json against the nets the board file names (the empty net left out). Names are compared as KiCad
    prints them ({slash} and the other escapes resolved)."""
    file_names = drc.net_names_of_file(Path(board))                 # {printed: as the file spells it}
    board_nets = sorted(file_names)
    data = read_json(classes_path)
    if data is None:
        return {"board_file": len(board_nets), "classes_json": None, "missing": "no readable classes.json"}
    entries = {drc.unescape(str(name)): (entry or {}) for name, entry in (data.get("nets") or {}).items()}
    known_set = set(known)
    per_class: Dict[str, int] = {}
    confidence: Dict[str, int] = {}
    not_of_the_eleven, no_reason, no_evidence = [], [], []
    for net, entry in entries.items():
        name = entry.get("class")
        per_class[str(name)] = per_class.get(str(name), 0) + 1
        if name not in known_set:
            not_of_the_eleven.append(net)
        if not str(entry.get("reason") or "").strip():
            no_reason.append(net)
        if not entry.get("evidence"):
            no_evidence.append(net)
        level = str(entry.get("confidence"))
        confidence[level] = confidence.get(level, 0) + 1
    classified = [net for net in board_nets if net in entries and entries[net].get("class") in known_set]
    with_reason = [net for net in classified if str(entries[net].get("reason") or "").strip()]
    return {"board_file": len(board_nets), "classes_json": len(entries),
            "classified": len(classified), "with_reason": len(with_reason),
            "not_classified": [net for net in board_nets if net not in entries],
            "not_on_board": [net for net in entries if net not in file_names],
            "not_of_the_eleven": not_of_the_eleven, "no_reason": no_reason, "no_evidence": no_evidence,
            "per_class": dict(sorted(per_class.items())), "confidence": dict(sorted(confidence.items())),
            "findings_of_classify": len(data.get("findings") or [])}


# --------------------------------------------------------------------------------------------- rules_report.md
def split_cells(line: str) -> List[str]:
    """The cells of one markdown table row. A '|' inside `code` or written '\\|' does not end a cell."""
    cells: List[str] = []
    current: List[str] = []
    in_code = False
    index = 0
    while index < len(line):
        char = line[index]
        if char == "`":
            in_code = not in_code
            current.append(char)
        elif char == "\\" and index + 1 < len(line) and line[index + 1] == "|":
            current.append("|")
            index += 1
        elif char == "|" and not in_code:
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        index += 1
    cells.append("".join(current).strip())
    if line.strip().startswith("|"):
        cells = cells[1:]
    if line.strip().endswith("|") and cells:
        cells = cells[:-1]
    return cells


def tables(lines: Sequence[str]) -> List[dict]:
    """Every markdown table of a text: [{"line": 1-based line of the header, "header": [...], "rows": [{"line",
    "cells": {header: cell}}]}]."""
    found: List[dict] = []
    index = 0
    while index < len(lines) - 1:
        if lines[index].lstrip().startswith("|") and re.match(r"^\s*\|\s*:?-{3,}", lines[index + 1]):
            header = split_cells(lines[index])
            rows = []
            cursor = index + 2
            while cursor < len(lines) and lines[cursor].lstrip().startswith("|"):
                rows.append({"line": cursor + 1, "cells": dict(zip(header, split_cells(lines[cursor])))})
                cursor += 1
            found.append({"line": index + 1, "header": header, "rows": rows})
            index = cursor
        else:
            index += 1
    return found


def _plain(cell: str) -> str:
    return (cell or "").replace("*", "").replace("`", "").strip()


def _code_spans(cell: str) -> List[str]:
    return [text for text in re.findall(r"`([^`]*)`", cell or "") if text]


def _first_number(cell: str) -> Optional[float]:
    match = _NUMBER.search(_plain(cell))
    return float(match.group(0)) if match else None


def printed_equal(printed: str, value) -> Optional[bool]:
    """True when the number printed in a cell is `value` rounded to the digits that were printed; None when the
    cell holds no number or there is no value to compare with."""
    match = _NUMBER.search(_plain(printed))
    if match is None or value is None:
        return None
    text = match.group(0)
    decimals = len(text.split(".")[1]) if "." in text else 0
    return abs(float(text) - float(value)) <= 0.5 * 10 ** -decimals + 1e-9


def parse_report(path) -> dict:
    """What rules_report.md prints, as far as the comparisons need it:
    {"lines", "dt_k", "board_mm", "plating_um", "plane_area_in2": {layer: in2}, "widths": [row], "violations":
    [row], "findings": [{"line", "text"}], "drc_sentence"}. A missing file gives {"missing": "..."}.

    widths row      {"line", "net", "layers": [...], "cells": {header: cell}}
    violations row  {"line", "type", "nets": [...], "layer", "place": (x, y) or None, "measured", "item", "rule"}
    """
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {"missing": "no readable rules_report.md", "widths": [], "violations": [], "findings": [],
                "plane_area_in2": {}, "dt_k": None, "board_mm": None, "plating_um": None, "lines": 0}
    text = "\n".join(lines)
    head = "\n".join(lines[:16])
    out = {"lines": len(lines), "dt_k": None, "board_mm": None, "plating_um": None, "plane_area_in2": {},
           "widths": [], "violations": [], "findings": [], "drc_sentence": None}
    match = re.search(r"temperature rise\s+(\d+(?:\.\d+)?)\s*K", head)
    if match:
        out["dt_k"] = float(match.group(1))
    match = re.search(r"board\s+(\d+(?:\.\d+)?)\s*mm thick", head)
    if match:
        out["board_mm"] = float(match.group(1))
    match = re.search(r"\((\d+(?:\.\d+)?)\s*um plating\)", text)
    if match:
        out["plating_um"] = float(match.group(1))
    for layer, area in re.findall(r"([A-Za-z0-9_.]+)\s+(\d+(?:\.\d+)?)\s*in2", head.split("Written by")[0]):
        if layer.lower() != "outline":
            out["plane_area_in2"][layer] = float(area)
    for table in tables(lines):
        header = table["header"]
        if any("IPC width" in name for name in header) and "Net" in header:
            previous = ""
            for row in table["rows"]:
                cells = row["cells"]
                net = _plain(cells.get("Net", "")) or previous
                previous = net
                layers = [name.strip() for name in _plain(cells.get("Layer", "")).split(",") if name.strip()]
                out["widths"].append({"line": row["line"], "net": drc.unescape(net), "layers": layers, "cells": cells})
        elif "Violation" in header and any(name.startswith("Place") for name in header):
            place_key = next(name for name in header if name.startswith("Place"))
            measured_key = next((name for name in header if name.startswith("Measured")), "")
            rule_key = next((name for name in header if name.startswith("Rule")), "")
            for row in table["rows"]:
                cells = row["cells"]
                nets = _code_spans(cells.get("Net", "")) or [_plain(cells.get("Net", ""))]
                place = _PLACE.search(cells.get(place_key, ""))
                out["violations"].append({
                    "line": row["line"], "type": _plain(cells.get("Violation", "")),
                    "nets": [drc.unescape(net) for net in nets if net],
                    "layer": _plain(cells.get("Layer", "")),
                    "place": (float(place.group(1)), float(place.group(2))) if place else None,
                    "measured": cells.get(measured_key, ""), "item": cells.get("Item", ""),
                    "rule": _plain(cells.get(rule_key, ""))})
    in_findings = False
    for number, line in enumerate(lines, start=1):
        if line.startswith("## "):
            in_findings = line.strip().lower() == "## findings"
            continue
        if in_findings and line.startswith("- "):
            out["findings"].append({"line": number, "text": line[2:].strip()})
    match = re.search(r"(\d+) errors? and (\d+) unconnected items? under the project's own rules; "
                      r"(\d+) errors? and (\d+) unconnected items? under the rules of the copy", text)
    if match:
        out["drc_sentence"] = {"own_errors": int(match.group(1)), "own_unconnected": int(match.group(2)),
                               "copy_errors": int(match.group(3)), "copy_unconnected": int(match.group(4))}
    return out


def _report_width_row(report: dict, net: str, layer: str) -> Optional[dict]:
    for row in report.get("widths", []):
        if row["net"] == net and layer in row["layers"]:
            return row
    return None


def _plane_of_cell(cell: str) -> Tuple[Optional[str], Optional[float]]:
    """'In1.Cu, 0.1164' -> ('In1.Cu', 0.1164); 'none' -> (None, None)."""
    text = _plain(cell)
    if not text or text.lower().startswith("none") or text == "-":
        return None, None
    parts = [part.strip() for part in text.split(",")]
    numbers = _NUMBER.findall(parts[-1])
    return (parts[0] if len(parts) > 1 else None), (float(numbers[-1]) if numbers else None)


# --------------------------------------------------------------------------------------------- widths and vias
def width_facts(rules: dict, reference, report: Optional[dict] = None) -> List[dict]:
    """One row per (net with a current, layer): what rules.json states, what bench/reference_calc.py gives for
    the inputs rules.json states, the difference in percent - and the same for the line of rules_report.md.

    row = {"net", "class", "amps", "layer", "trunk_mm", "laid_mm", "stub_mm",
           "inputs": {current_a, dt_k, t_cu_um, board_mm, plane_layer, plane_dist_mm, plane_area_in2, mode},
           "rules": {dt_eff_k, area_mil2, ipc_width_mm, extrapolated},
           "reference": {dt_eff_k, area_mil2, width_mm, extrapolated, product},
           "difference_percent":       rules.json's IPC width against the reference width,
           "difference_mm":            the same difference in mm,
           "stated_is_reference_rounded": the stated IPC width is the reference rounded to four decimals,
           "trunk_against_reference_percent": the trunk width (the least the net's main copper may have)
                                       against the reference width,
           "notes": [...],             inputs that contradict the head of rules.json, anything missing
           "report": {"line", "differs": [columns that print another value than rules.json],
                      "reference_width_mm", "difference_percent"}   (None: the report has no line for it)}
    """
    report = report or {}
    rows: List[dict] = []
    for net, entry in (rules.get("nets") or {}).items():
        amps = entry.get("amps")
        if amps is None:
            continue
        inputs_all = entry.get("width_inputs") or {}
        layers = list(entry.get("width_min_mm") or entry.get("width_mm") or {})
        layers += [layer for layer in inputs_all if layer not in layers]
        for layer in layers:
            given = inputs_all.get(layer)
            row = {"net": drc.unescape(str(net)), "class": entry.get("class"), "amps": amps, "layer": layer,
                   "trunk_mm": (entry.get("width_min_mm") or {}).get(layer),
                   "laid_mm": (entry.get("width_mm") or {}).get(layer),
                   "stub_mm": (entry.get("stub_width_mm") or {}).get(layer),
                   "inputs": None, "rules": None, "reference": None, "difference_percent": None,
                   "difference_mm": None, "stated_is_reference_rounded": None,
                   "trunk_against_reference_percent": None, "notes": [], "report": None}
            if not given:
                row["notes"].append("rules.json states no inputs for this layer")
                rows.append(row)
                continue
            row["inputs"] = {key: given.get(key) for key in ("current_a", "dt_k", "t_cu_um", "board_mm", "plane_layer",
                                                             "plane_dist_mm", "plane_area_in2", "mode")}
            row["rules"] = {key: given.get(key) for key in ("dt_eff_k", "area_mil2", "ipc_width_mm", "extrapolated")}
            if given.get("current_a") != amps:
                row["notes"].append(f"current of the inputs {given.get('current_a')} A, of the net {amps} A")
            if rules.get("dt_k") is not None and given.get("dt_k") != rules.get("dt_k"):
                row["notes"].append(f"dT of the inputs {given.get('dt_k')} K, of the head {rules.get('dt_k')} K")
            if rules.get("board_mm") is not None and given.get("board_mm") != rules.get("board_mm"):
                row["notes"].append(f"board of the inputs {given.get('board_mm')} mm, of the head "
                                    f"{rules.get('board_mm')} mm")
            plane = given.get("plane_layer")
            if plane is not None:
                head_area = (rules.get("plane_area_in2") or {}).get(plane)
                if head_area is None:
                    row["notes"].append(f"plane {plane} of the inputs is not among the planes of the head")
                elif given.get("plane_area_in2") != head_area:
                    row["notes"].append(f"plane area of the inputs {given.get('plane_area_in2')} in2, of the head "
                                        f"{head_area} in2")
            try:
                result = reference.ipc2152_width_mm(
                    float(given["current_a"]), float(given["dt_k"]), float(given["t_cu_um"]),
                    float(given.get("board_mm") if given.get("board_mm") is not None else 1.6),
                    given.get("plane_area_in2"), given.get("plane_dist_mm"), given.get("mode") or "revised")
            except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError) as error:
                row["notes"].append(f"the reference cannot be computed from these inputs: {type(error).__name__}: "
                                    f"{error}")
                rows.append(row)
                continue
            row["reference"] = {"dt_eff_k": round(result["dt_eff_k"], 4), "area_mil2": round(result["area_mil2"], 4),
                                "width_mm": round(result["width_mm"], 5), "extrapolated": bool(result["extrapolated"]),
                                "product": round(result["product"], 5)}
            row["difference_percent"] = percent(given.get("ipc_width_mm"), result["width_mm"])
            row["difference_mm"], row["stated_is_reference_rounded"] = _rounded_facts(given.get("ipc_width_mm"),
                                                                                    result["width_mm"])
            row["trunk_against_reference_percent"] = percent(row["trunk_mm"], result["width_mm"])
            row["report"] = _report_against(report, row, reference) if report.get("widths") else None
            if report.get("widths") and row["report"] is None:
                row["notes"].append("rules_report.md has no line for this net and layer")
            rows.append(row)
    return rows


def _rounded_facts(stated, reference_width: float) -> Tuple[Optional[float], Optional[bool]]:
    """(stated - reference in mm, whether the stated width IS the reference rounded to WIDTH_DECIMALS decimals).
    A width far below a micrometre differs from its own rounding by many percent: 0.00038 mm is stated 0.0004."""
    if stated is None:
        return None, None
    try:
        stated = float(stated)
    except (TypeError, ValueError):
        return None, None
    return round(stated - reference_width, 6), round(reference_width, WIDTH_DECIMALS) == round(stated, WIDTH_DECIMALS)


def _report_against(report: dict, row: dict, reference) -> Optional[dict]:
    """The line of rules_report.md for row["net"] / row["layer"]: which printed values differ from rules.json,
    and the reference recomputed from the printed inputs alone (ACCEPTANCE 8 item 2, last sentence)."""
    line = _report_width_row(report, row["net"], row["layer"])
    if line is None:
        return None
    cells = line["cells"]
    given, stated = row["inputs"], row["rules"]
    differs = []
    plane_cell = next((cells[name] for name in cells if name.startswith("Plane")), "")
    plane_layer, plane_dist = _plane_of_cell(plane_cell)
    checks = (("I (A)", given.get("current_a")), ("Cu (um)", given.get("t_cu_um")),
              ("dT_eff (K)", stated.get("dt_eff_k")), ("A (mil2)", stated.get("area_mil2")),
              ("IPC width (mm)", stated.get("ipc_width_mm")), ("Trunk (mm)", row.get("trunk_mm")),
              ("Laid (mm)", row.get("laid_mm")))
    for name, value in checks:
        if name in cells and printed_equal(cells[name], value) is False:
            differs.append(name)
    if (plane_dist is None) != (given.get("plane_dist_mm") is None):
        differs.append("Plane, distance (mm)")
    elif plane_dist is not None and printed_equal(str(plane_dist), given.get("plane_dist_mm")) is False:
        differs.append("Plane, distance (mm)")
    elif plane_layer is not None and given.get("plane_layer") is not None and plane_layer != given.get("plane_layer"):
        differs.append("Plane, distance (mm)")
    out = {"line": line["line"], "differs": differs, "reference_width_mm": None, "difference_percent": None,
           "difference_mm": None, "printed_is_reference_rounded": None, "missing": None}
    current, copper = _first_number(cells.get("I (A)", "")), _first_number(cells.get("Cu (um)", ""))
    printed_width = _first_number(cells.get("IPC width (mm)", ""))
    area = report.get("plane_area_in2", {}).get(plane_layer) if plane_layer else None
    lacking = [name for name, value in (("I (A)", current), ("Cu (um)", copper), ("temperature rise", report.get("dt_k")),
                                        ("board thickness", report.get("board_mm")),
                                        ("IPC width (mm)", printed_width)) if value is None]
    if plane_dist is not None and area is None:
        lacking.append(f"plane area of {plane_layer}")
    if lacking:
        out["missing"] = "not printed: " + ", ".join(lacking)
        return out
    try:
        result = reference.ipc2152_width_mm(current, report["dt_k"], copper, report["board_mm"], area, plane_dist,
                                            "revised")
    except (TypeError, ValueError, ZeroDivisionError, OverflowError) as error:
        out["missing"] = f"{type(error).__name__}: {error}"
        return out
    out["reference_width_mm"] = round(result["width_mm"], 5)
    out["difference_percent"] = percent(printed_width, result["width_mm"])
    out["difference_mm"], out["printed_is_reference_rounded"] = _rounded_facts(printed_width, result["width_mm"])
    return out


def via_facts(rules: dict, reference, plating_um: Optional[float] = None) -> List[dict]:
    """One row per net with a current: the via rules.json gives it, the current one such via carries and the
    count for the net's current - against reference_calc.via_current_a / via_count for the same drill,
    plating and temperature rise. `plating_um`: what rules_report.md prints; None: the default of the script."""
    rows: List[dict] = []
    dt_k = rules.get("dt_k")
    arguments = {} if plating_um is None else {"plating_um": float(plating_um)}
    if dt_k is not None:
        arguments["dt_k"] = float(dt_k)
    for net, entry in (rules.get("nets") or {}).items():
        amps = entry.get("amps")
        if amps is None:
            continue
        via = entry.get("via") or {}
        row = {"net": drc.unescape(str(net)), "amps": amps, "diameter": via.get("diameter"), "drill": via.get("drill"),
               "plating_um": plating_um, "dt_k": dt_k,
               "rules": {"count": via.get("count"), "amps_per_via": via.get("amps_per_via")},
               "reference": None, "amps_per_via_difference_percent": None, "count_difference": None,
               "smallest": None, "notes": []}
        try:
            each = reference.via_current_a(float(via["drill"]), **arguments)
            count = reference.via_count(float(amps), float(via["drill"]), **arguments)
            row["reference"] = {"count": int(count), "amps_per_via": round(each, 4)}
            row["amps_per_via_difference_percent"] = percent(via.get("amps_per_via"), each)
            if via.get("count") is not None:
                row["count_difference"] = int(via["count"]) - int(count)
        except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError) as error:
            row["notes"].append(f"the reference cannot be computed: {type(error).__name__}: {error}")
        smallest = via.get("smallest") or {}
        if smallest.get("drill") is not None:
            row["smallest"] = {"diameter": smallest.get("diameter"), "drill": smallest.get("drill"),
                               "rules_count": via.get("count_smallest"), "reference_count": None,
                               "count_difference": None}
            try:
                count = reference.via_count(float(amps), float(smallest["drill"]), **arguments)
                row["smallest"]["reference_count"] = int(count)
                if via.get("count_smallest") is not None:
                    row["smallest"]["count_difference"] = int(via["count_smallest"]) - int(count)
            except (TypeError, ValueError, ZeroDivisionError, OverflowError) as error:
                row["notes"].append(f"smallest via: {type(error).__name__}: {error}")
        rows.append(row)
    return rows


# --------------------------------------------------------------------------------------------- KiCad's DRC
def _errors(report: dict) -> List[dict]:
    return [v for v in report.get("violations", []) if v.get("severity") == "error" and not v.get("excluded")]


def _warnings(report: dict) -> List[dict]:
    return [v for v in report.get("violations", []) if v.get("severity") != "error" and not v.get("excluded")]


_UUID = re.compile(r'\((?:uuid|tstamp)\s+"?([0-9a-fA-F-]{36})"?\)')


def uuids_of_file(board_path) -> set:
    """Every uuid the board file itself holds (a text scan). KiCad gives the board as a whole ('PCB') a new uuid
    at every load: such an id is in no file and cannot tell whether two reports mean the same item."""
    try:
        return set(_UUID.findall(Path(board_path).read_text(encoding="utf-8", errors="replace")))
    except OSError:
        return set()


def violation_key(violation: dict, known: Optional[set] = None) -> Tuple:
    """What makes a violation the same one under two sets of rules: its type and the items it names - by uuid;
    an item without a uuid, or (with `known`: the uuids of the board file) with one the file does not hold, by its
    description and place."""
    parts = []
    for item in violation.get("items", []):
        identity = item.get("uuid")
        if not identity or (known is not None and identity not in known):
            pos = item.get("pos") or {}
            identity = f"{item.get('description', '')}@{round(float(pos.get('x', 0.0)), 2)},{round(float(pos.get('y', 0.0)), 2)}"
        parts.append(identity)
    return violation.get("type", "?"), tuple(sorted(parts))


def only_in(first: Iterable[dict], second: Iterable[dict], known: Optional[set] = None) -> List[dict]:
    """The violations of `first` that `second` does not have - counted, so that two violations of the same
    items in `first` against one in `second` leave one. `known`: see violation_key()."""
    remaining = collections.Counter(violation_key(v, known) for v in second)
    out = []
    for violation in first:
        key = violation_key(violation, known)
        if remaining[key] > 0:
            remaining[key] -= 1
        else:
            out.append(violation)
    return out


def _bracketed(description: str) -> List[str]:
    opens = [i for i, char in enumerate(description) if char == "["]
    closes = [i for i, char in enumerate(description) if char == "]"]
    found = {description[i + 1:j] for i in opens for j in closes if j > i}
    return sorted(found, key=lambda text: (-len(text), text))


def describe(violation: dict, net_index: Dict[str, str], names: Dict[str, str]) -> dict:
    """A violation of KiCad's report in the words the tables need: type, nets (by the uuid of its items, else by
    the name in KiCad's description), layers and places of its items, KiCad's own description."""
    nets: List[str] = []
    layers: List[str] = []
    places: List[Tuple[float, float]] = []
    items: List[str] = []
    for item in violation.get("items", []):
        text = item.get("description", "")
        items.append(text)
        net = net_index.get(item.get("uuid", "")) or None
        if net is None:
            net = next((text_ for text_ in _bracketed(text) if text_ in names), None)
        if net:
            net = drc.unescape(net)
            if net not in nets:
                nets.append(net)
        match = _LAYER_OF_ITEM.search(text)
        if match:
            layer = match.group(1).strip()
            if layer and layer not in layers:
                layers.append(layer)
        pos = item.get("pos") or {}
        if "x" in pos and "y" in pos:
            places.append((round(float(pos["x"]), 4), round(float(pos["y"]), 4)))
    return {"type": violation.get("type", "?"), "severity": violation.get("severity"),
            "measured": violation.get("description", ""), "net": nets[0] if nets else None, "nets": nets,
            "layer": ", ".join(layers) if layers else None, "layers": layers,
            "place": list(places[0]) if places else None, "places": [list(place) for place in places],
            "items": items}


def _names_net(text: str, net: str) -> bool:
    return re.search(r"(?<![\w+./-])" + re.escape(net) + r"(?![\w+./-])", text) is not None


def named_in_report(violation: dict, report: dict, used: Optional[set] = None) -> dict:
    """Where rules_report.md names a violation (a described one, see describe()). `used`: the lines of the
    report's table that were already taken for another violation (filled here), so that one row names one violation.

    {"where": "table", "line"}                   a row of the report's table of additional violations with the
                                                 same type, a net of the violation and one of its places
                                                 (within PLACE_TOLERANCE_MM); "shared": True when every such row
                                                 was already taken by another violation; "other_layer": the layer
                                                 the row names when it is not a layer of the violation
    {"where": "finding", "lines", "count",       no such row, but lines of '## Findings' name a net of the
     "same_layer", "nearest_place_mm"}           violation; same_layer: one of them names its layer too;
                                                 nearest_place_mm: distance from the violation to the nearest
                                                 place such a line prints
    {"where": "no"}                              neither
    """
    places = violation.get("places") or []
    nets = set(violation.get("nets") or [])
    layers = set(violation.get("layers") or [])
    candidates = []
    for row in report.get("violations", []):
        if row["type"] != violation["type"] or row["place"] is None:
            continue
        if not any(abs(row["place"][0] - x) <= PLACE_TOLERANCE_MM and abs(row["place"][1] - y) <= PLACE_TOLERANCE_MM
                   for x, y in places):
            continue
        if nets and row["nets"] and not nets & set(row["nets"]):
            continue
        candidates.append(row)
    if candidates:
        # one row names one violation: a row of the violation's own layer first, a row not yet taken first
        def order(row: dict) -> Tuple[int, int, int]:
            same = bool(layers) and bool(row.get("layer")) and any(layer in row["layer"] for layer in layers)
            return (0 if used is None or row["line"] not in used else 1, 0 if same else 1, row["line"])

        best = min(candidates, key=order)
        answer = {"where": "table", "line": best["line"]}
        if used is not None:
            if best["line"] in used:
                answer["shared"] = True                   # the row was already counted for another violation
            used.add(best["line"])
        if layers and best.get("layer") and not any(layer in best["layer"] for layer in layers):
            answer["other_layer"] = best["layer"]         # same type, net and place, but the row names another layer
        return answer
    lines, same_layer, nearest = [], False, None
    for finding in report.get("findings", []):
        text = finding["text"]
        if not any(_names_net(text, net) for net in nets):
            continue
        lines.append(finding["line"])
        if any(layer in text for layer in violation.get("layers") or []):
            same_layer = True
        for match in _PLACE.finditer(text):
            x, y = float(match.group(1)), float(match.group(2))
            for px, py in places:
                distance = ((x - px) ** 2 + (y - py) ** 2) ** 0.5
                if nearest is None or distance < nearest:
                    nearest = distance
    if lines:
        return {"where": "finding", "lines": lines[:8], "count": len(lines), "same_layer": same_layer,
                "nearest_place_mm": None if nearest is None else round(nearest, 3)}
    return {"where": "no"}


def _drc_counts(result: dict) -> dict:
    return {"errors": result["errors"], "errors_by_type": result["errors_by_type"],
            "warnings": result["warnings"], "warnings_by_type": result["warnings_by_type"],
            "unconnected": result["unconnected"], "unconnected_by_net": result["unconnected_by_net"],
            "zones": result.get("zones"), "zones_filled": result.get("zones_filled"),
            "seconds": result.get("seconds"), "kicad_version": result.get("kicad_version")}


def capped_types(counts: Optional[dict]) -> List[str]:
    """The types of one DRC result whose list in KiCad's report is full, so that the count is 'at least' that
    many ('unconnected' stands for the unconnected items). KiCad counts errors and warnings of a type together."""
    if not counts:
        return []
    listed = collections.Counter(counts.get("errors_by_type") or {})
    listed.update(counts.get("warnings_by_type") or {})
    full = [kind for kind, count in listed.items()
            if count >= (CAP_LISTED_EXTENDED if kind == "clearance" else CAP_LISTED)]
    if (counts.get("unconnected") or 0) >= CAP_LISTED_EXTENDED:
        full.append("unconnected")
    return sorted(full)


def drc_facts(original_board, copy_dir, work_dir, report: dict, keep_dir=None,
              timeout: float = DRC_TIMEOUT_S) -> dict:
    """KiCad's DRC of the human original twice: beside its own project files, and - the same board file, byte for
    byte - beside the project files `pcbx rules` wrote into `copy_dir`. Both on copies in `work_dir`, zones
    filled by KiCad each time.

    {"own": counts, "copy": counts, "additional": [described violation + "named" + "warning_under_own_rules"],
     "gone": [described violation], "additional_by_type", "named": {"table", "finding", "no"},
     "copy_project_files": [...], "missing": why a part could not be made}"""
    original_board, copy_dir, work_dir = Path(original_board), Path(copy_dir), Path(work_dir)
    stem = original_board.stem
    out: dict = {"own": None, "copy": None, "additional": [], "gone": [], "additional_by_type": {},
                 "named": {"table": 0, "finding": 0, "no": 0}, "copy_project_files": [], "missing": None,
                 "own_has": {"kicad_pro": (original_board.parent / f"{stem}.kicad_pro").is_file(),
                             "kicad_dru": (original_board.parent / f"{stem}.kicad_dru").is_file()},
                 "copy_has": {"kicad_pro": (copy_dir / f"{stem}.kicad_pro").is_file(),
                              "kicad_dru": (copy_dir / f"{stem}.kicad_dru").is_file()}}
    try:
        own = drc.run(original_board, parity=False, refill=True, work_dir=work_dir / "drc_own", timeout=timeout)
    except drc.DrcError as error:
        out["missing"] = f"DRC under the board's own rules: {error}"
        return out
    out["own"] = _drc_counts(own)
    own_report = drc.load_report(own)
    if keep_dir is not None:
        shutil.copyfile(own["report"], Path(keep_dir) / "drc_own.json")
    # a copy without a project file and without a rules file is judged all the same: KiCad then applies its
    # defaults, as it does for an original that has neither (out["copy_has"] says which case it is)
    project = work_dir / "copy_project"
    if project.exists():
        shutil.rmtree(project)
    copied = drc.copy_context(copy_dir, project, stem)
    out["copy_project_files"] = sorted(path.relative_to(project).as_posix() for path in copied)
    shutil.copyfile(original_board, project / original_board.name)
    try:
        copy = drc.run(project / original_board.name, parity=False, refill=True, work_dir=work_dir / "drc_copy",
                       timeout=timeout)
    except drc.DrcError as error:
        out["missing"] = f"DRC under the rules of the copy: {error}"
        return out
    out["copy"] = _drc_counts(copy)
    copy_report = drc.load_report(copy)
    if keep_dir is not None:
        shutil.copyfile(copy["report"], Path(keep_dir) / "drc_copy.json")
    known = uuids_of_file(original_board) or None
    additional = only_in(_errors(copy_report), _errors(own_report), known)
    gone = only_in(_errors(own_report), _errors(copy_report), known)
    net_index: Dict[str, str] = {}
    names = drc.net_names_of_file(original_board)
    if additional or gone:
        try:
            from ...board import Board
            net_index = drc.uuid_net_index(Board.load(original_board))
        except Exception as error:                        # the names in KiCad's descriptions are used instead
            out["missing"] = f"nets by uuid not available ({type(error).__name__}: {str(error)[:120]})"
    warned = collections.Counter(violation_key(v, known) for v in _warnings(own_report))
    used: set = set()                                     # lines of the report's table that name a violation already
    for violation in additional:
        row = describe(violation, net_index, names)
        row["named"] = named_in_report(row, report, used)
        row["warning_under_own_rules"] = warned[violation_key(violation, known)] > 0
        out["additional"].append(row)
        out["additional_by_type"][row["type"]] = out["additional_by_type"].get(row["type"], 0) + 1
        out["named"][row["named"]["where"]] += 1
    out["additional_by_type"] = dict(sorted(out["additional_by_type"].items()))
    out["gone"] = [describe(violation, net_index, names) for violation in gone]
    return out


# --------------------------------------------------------------------------------------------- one board
def board_data(board_id: str, board, work_dir, keep_dir=None, reference_path=None, preferences_path=None,
               rules_timeout: float = RULES_TIMEOUT_S, run_drc: bool = True, extra: Sequence[str] = ()) -> dict:
    """Everything of the module docstring for ONE board. `board`: the human original (.kicad_pcb); `work_dir`:
    scratch (run folder of pcbx rules, the copies KiCad sees); `keep_dir`: where the small text files of the
    run and KiCad's two reports are kept. Never raises for a board that fails: what is missing is said in the
    record."""
    board, work_dir = Path(board).resolve(), Path(work_dir).resolve()
    reference_path = Path(reference_path or ROOT / "bench" / "reference_calc.py")
    preferences_path = Path(preferences_path or ROOT / "knowledge" / "preferences.yaml")
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True)
    if keep_dir is not None:
        keep_dir = Path(keep_dir).resolve()
        keep_dir.mkdir(parents=True, exist_ok=True)
    record: dict = {"schema": SCHEMA, "board": board_id, "input": relative(board), "input_sha256": None,
                    "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "run": None, "engine": None,
                    "input_files": None, "input_changes": None, "input_changes_after_drc": None,
                    "copy_board_identical": None, "nets": None, "widths": [], "vias": [], "report": None,
                    "drc": None, "pcbx_own_drc": None, "kept": None, "notes": []}
    if not board.is_file():
        record["notes"].append(f"no board file {relative(board)}")
        return record
    record["input_sha256"] = sha256_of(board)
    before = folder_state(board.parent)
    record["input_files"] = len(before)
    out_dir = work_dir / "rules_out"
    log = (keep_dir or work_dir) / "pcbx_rules.log"
    record["run"] = run_rules(board, out_dir, log, timeout=rules_timeout, extra=extra)
    after = folder_state(board.parent)
    record["input_changes"] = state_changes(before, after)

    run_json = read_json(out_dir / "run.json") or {}
    rules = read_json(out_dir / "rules.json")
    record["engine"] = {"versions": run_json.get("versions"), "options": run_json.get("options"),
                        "times": run_json.get("times"), "exit_code_in_run_json": run_json.get("exit_code"),
                        "profile": (rules or {}).get("profile"), "dt_k": (rules or {}).get("dt_k"),
                        "board_mm": (rules or {}).get("board_mm"), "planes": (rules or {}).get("planes"),
                        "plane_area_in2": (rules or {}).get("plane_area_in2"),
                        "netclasses_written": len((rules or {}).get("netclasses") or []),
                        "custom_rules_written": len((rules or {}).get("custom_rules") or []),
                        "findings": len((rules or {}).get("findings") or [])}
    copy_board = out_dir / board.name
    if copy_board.is_file():
        record["copy_board_identical"] = sha256_of(copy_board) == record["input_sha256"]
    else:
        record["notes"].append("the run folder holds no copy of the board")

    try:
        known = eleven(preferences_path)
    except Exception as error:
        known = []
        record["notes"].append(f"net classes of {preferences_path.name} not readable: {type(error).__name__}")
    record["nets"] = class_facts(board, out_dir / "classes.json", known)
    record["nets"]["the_eleven"] = known

    report = parse_report(out_dir / "rules_report.md")
    record["report"] = {"lines": report.get("lines"), "dt_k": report.get("dt_k"), "board_mm": report.get("board_mm"),
                        "plating_um": report.get("plating_um"), "plane_area_in2": report.get("plane_area_in2"),
                        "width_lines": len(report.get("widths", [])), "violation_lines": len(report.get("violations", [])),
                        "finding_lines": len(report.get("findings", [])), "drc_sentence": report.get("drc_sentence"),
                        "missing": report.get("missing")}
    if rules is None:
        record["notes"].append("no readable rules.json: no widths, no vias")
    else:
        record["nets"]["rules_json"] = len(rules.get("nets") or {})
        record["nets"]["with_current"] = sum(1 for entry in (rules.get("nets") or {}).values()
                                             if entry.get("amps") is not None)
        record["pcbx_own_drc"] = rules.get("drc")
        try:
            reference = load_reference(reference_path)
            record["widths"] = width_facts(rules, reference, report)
            record["vias"] = via_facts(rules, reference, report.get("plating_um"))
        except Exception as error:
            record["notes"].append(f"widths and vias not computed: {type(error).__name__}: {str(error)[:200]}")

    if keep_dir is not None:
        kept = []
        for name in KEEP_FILES:
            if (out_dir / name).is_file():
                shutil.copyfile(out_dir / name, keep_dir / name)
                kept.append(name)
        for suffix in (".kicad_pro", ".kicad_dru"):
            if (out_dir / (board.stem + suffix)).is_file():
                shutil.copyfile(out_dir / (board.stem + suffix), keep_dir / ("copy" + suffix))
                kept.append("copy" + suffix)
        record["kept"] = {"folder": relative(keep_dir), "files": kept}

    if run_drc:
        try:
            record["drc"] = drc_facts(board, out_dir, work_dir, report, keep_dir=keep_dir)
        except Exception as error:
            record["drc"] = {"own": None, "copy": None, "additional": [], "gone": [], "additional_by_type": {},
                             "named": {"table": 0, "finding": 0, "no": 0},
                             "missing": f"{type(error).__name__}: {str(error)[:300]}"}
        record["input_changes_after_drc"] = state_changes(before, folder_state(board.parent))
    record["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    return record


# --------------------------------------------------------------------------------------------- all boards
def width_summary(rows: Sequence[dict]) -> dict:
    differences = [abs(row["difference_percent"]) for row in rows if row.get("difference_percent") is not None]
    report_differences = [abs(row["report"]["difference_percent"]) for row in rows
                          if row.get("report") and row["report"].get("difference_percent") is not None]
    return {"nets": len({row["net"] for row in rows}), "rows": len(rows),
            "rows_compared": len(differences),
            "largest_difference_percent": max(differences) if differences else None,
            "largest_difference_mm": max((abs(row["difference_mm"]) for row in rows
                                          if row.get("difference_mm") is not None), default=None),
            "rows_above_5_percent": sum(1 for value in differences if value > 5.0),
            "rows_above_5_percent_stated_is_reference_rounded": sum(
                1 for row in rows if row.get("difference_percent") is not None and abs(row["difference_percent"]) > 5.0
                and row.get("stated_is_reference_rounded")),
            "rows_without_reference": sum(1 for row in rows if row.get("difference_percent") is None),
            "trunk_below_reference": sum(1 for row in rows
                                         if (row.get("trunk_against_reference_percent") or 0.0) < -1e-6),
            "trunk_below_reference_by_more_than_5_percent": sum(
                1 for row in rows if (row.get("trunk_against_reference_percent") or 0.0) < -5.0),
            "report_lines_found": sum(1 for row in rows if row.get("report")),
            "report_lines_that_differ": sum(1 for row in rows if row.get("report") and row["report"]["differs"]),
            "report_rows_compared": len(report_differences),
            "report_largest_difference_percent": max(report_differences) if report_differences else None,
            "report_rows_above_5_percent": sum(1 for value in report_differences if value > 5.0),
            "report_rows_above_5_percent_printed_is_reference_rounded": sum(
                1 for row in rows if row.get("report") and row["report"].get("difference_percent") is not None
                and abs(row["report"]["difference_percent"]) > 5.0 and row["report"].get("printed_is_reference_rounded")),
            "rows_with_notes": sum(1 for row in rows if row.get("notes"))}


def via_summary(rows: Sequence[dict]) -> dict:
    each = [abs(row["amps_per_via_difference_percent"]) for row in rows
            if row.get("amps_per_via_difference_percent") is not None]
    return {"nets": len(rows),
            "counts_compared": sum(1 for row in rows if row.get("count_difference") is not None),
            "counts_that_differ": sum(1 for row in rows if row.get("count_difference")),
            "smallest_counts_compared": sum(1 for row in rows if row.get("smallest")
                                            and row["smallest"].get("count_difference") is not None),
            "smallest_counts_that_differ": sum(1 for row in rows if row.get("smallest")
                                               and row["smallest"].get("count_difference")),
            "largest_amps_per_via_difference_percent": max(each) if each else None}


def merge(records: Sequence[dict], meta: Optional[dict] = None) -> dict:
    """results/phase1_rules_data.json: the records of the boards in the order given, with the sums per board."""
    boards = []
    for record in records:
        record = dict(record)
        record["widths_summary"] = width_summary(record.get("widths") or [])
        record["vias_summary"] = via_summary(record.get("vias") or [])
        if record.get("drc"):
            record["drc"] = dict(record["drc"], at_cap={"own": capped_types(record["drc"].get("own")),
                                                        "copy": capped_types(record["drc"].get("copy"))})
        boards.append(record)
    return {"schema": SCHEMA, "what": "data for the verification of phase 1 (task K-102); no verdict - the verdict "
                                      "is CHECKER-V's (task K-101)",
            "meta": meta or {}, "boards": boards}


# --------------------------------------------------------------------------------------------- markdown
def _cell(value, digits: Optional[int] = None) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        text = f"{value:.{digits}f}" if digits is not None else f"{value:g}"
        return text
    return str(value).replace("|", "\\|").replace("\n", " ")


def _code(text) -> str:
    if text is None:
        return "-"
    return "`" + str(text).replace("`", "'").replace("|", "\\|") + "`"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]], right: Sequence[int] = ()) -> List[str]:
    lines = ["| " + " | ".join(header) + " |",
             "|" + "|".join("---:" if index in right else "---" for index in range(len(header))) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return lines


def _listed(names: Sequence[str], limit: int = 12) -> str:
    shown = ", ".join(_code(name) for name in names[:limit])
    return shown + (f" ... ({len(names)} in all, the rest in the .json)" if len(names) > limit else "")


def _at_least(value, full: bool) -> str:
    """A count of KiCad's report; 'at least N' when the list it was counted from is full."""
    return _cell(value) if value is None or not full else f"at least {value}"


def _files_beside(flags: Optional[dict]) -> str:
    """'project + rules', 'project', 'rules' or 'none': which files KiCad finds beside the board it judges."""
    if not flags:
        return "-"
    parts = [title for title, key in (("project", "kicad_pro"), ("rules", "kicad_dru")) if flags.get(key)]
    return " + ".join(parts) if parts else "none"


def grouped_widths(rows: Sequence[dict]) -> List[dict]:
    """Rows of one net that state the same inputs and the same values, as one line with all their layers."""
    groups: List[dict] = []
    index: Dict[str, dict] = {}
    for row in rows:
        report = row.get("report") or {}
        key = json.dumps([row["net"], row.get("inputs"), row.get("rules"), row.get("reference"), row.get("trunk_mm"),
                          row.get("laid_mm"), row.get("stub_mm"), row.get("notes"), report.get("differs"),
                          report.get("difference_percent"), report.get("missing"), bool(row.get("report"))],
                         sort_keys=True, default=str)
        if key in index:
            index[key]["layers"].append(row["layer"])
        else:
            index[key] = dict(row, layers=[row["layer"]])
            groups.append(index[key])
    return groups


def markdown(data: dict, violation_limit: Optional[int] = None) -> str:
    """results/phase1_rules_data.md. `violation_limit`: at most so many additional violations per board in the
    text (all of them are in the .json; the text says how many it leaves out)."""
    meta = data.get("meta") or {}
    boards = data.get("boards") or []
    lines: List[str] = ["# Phase 1 - batch data of `pcbx rules` (task K-102)", ""]
    lines += ["**Data only. This file holds no verdict:** the limits of ACCEPTANCE.md section 8 'Rules' are applied "
              "by CHECKER-V (task K-101). Every number is what a file or a program gave; a number that could not be "
              "made is shown as `-` with the reason.", ""]
    facts = [("Made", f"{meta.get('started', '-')} to {meta.get('finished', '-')} by CHECKER-B"),
             ("Boards", f"{len(boards)}: {meta.get('boards_note', 'the boards of bench/manifest.json and esc_revB')}"),
             ("Input of each run", "the human original (`reference` of the manifest row), read where it lies; the run "
                                   "folder and every copy KiCad sees are scratch"),
             ("Command", f"`{meta.get('command', 'python -m pcbx rules <board> --out <run folder> --no-images')}`, "
                         f"limit {_cell(meta.get('rules_limit_s'))} s"),
             ("Engine", meta.get("engine", "-")),
             ("State of the code", meta.get("state", "-")),
             ("Reference", "`bench/reference_calc.py` (frozen): `ipc2152_width_mm`, `via_current_a`, `via_count`"),
             ("KiCad's DRC", "`pcbx.checker.drc.run`: on a copy, zones filled by KiCad first, every track error, "
                             "severity error counted; no schematic parity"),
             ("The PC meanwhile", meta.get("load", "-")),
             ("Kept per board", f"`{meta.get('kept', 'results/phase1_rules/<board>/')}`: rules_report.md, rules.json, "
                                "classes.json, classify_report.md, currents.yaml, the project and rules file of the "
                                "copy, KiCad's two reports, the log of the command")]
    lines += _table(["What", "Value"], [[name, str(value)] for name, value in facts]) + [""]

    # ------------------------------------------------------------------ 1 runs
    lines += ["## 1. The runs", "",
              "Exit code and seconds of the command (wall clock, images off). Input unchanged: every file of the "
              "board's folder has the same sha256 after the command, and again after the two DRC runs.", ""]
    rows = []
    for record in boards:
        run = record.get("run") or {}
        nets = record.get("nets") or {}
        engine = record.get("engine") or {}
        changes = record.get("input_changes")
        later = record.get("input_changes_after_drc")
        unchanged = "-" if changes is None else ("yes" if not changes and not later else
                                                 f"NO: {len(changes or []) + len(later or [])} files")
        exit_code = "ended at the limit" if run.get("ended_at_limit") else _cell(run.get("exit_code"))
        rows.append([record["board"], exit_code, _cell(run.get("seconds"), 1), _cell(record.get("input_files")),
                     unchanged, _cell(record.get("copy_board_identical")), _cell(nets.get("board_file")),
                     _cell(nets.get("with_current")), _cell(engine.get("netclasses_written")),
                     _cell(engine.get("custom_rules_written")), _cell(engine.get("findings"))])
    lines += _table(["Board", "Exit code", "Seconds", "Files of the input folder", "Input unchanged",
                     "Board of the copy = input", "Nets (board file)", "Nets with a current", "Net classes written",
                     "Custom rules written", "Findings of pcbx"], rows, right=(1, 2, 3, 6, 7, 8, 9, 10)) + [""]
    for record in boards:
        run = record.get("run") or {}
        problems = list(record.get("notes") or [])
        if run and run.get("exit_code") != 0:
            problems.append("last lines of the log: " + " / ".join(run.get("log_tail") or [])[-500:])
        for change in (record.get("input_changes") or []) + (record.get("input_changes_after_drc") or []):
            problems.append("input folder " + change)
        if problems:
            lines.append(f"- `{record['board']}`: " + "; ".join(_cell(problem) for problem in problems))
    if lines[-1] != "":
        lines.append("")

    # ------------------------------------------------------------------ 2 classes
    known = next((record["nets"].get("the_eleven") for record in boards
                  if record.get("nets") and record["nets"].get("the_eleven")), [])
    lines += ["## 2. Net classes (classes.json against the nets of the board file)", "",
              "Nets = the names the board file declares (the empty net left out). Classified = of those, the nets "
              "classes.json gives a class of the eleven of `knowledge/preferences.yaml`; with a reason = of those, "
              "the nets whose `reason` is not empty. Whether a reason names the evidence is not judged here.", ""]
    rows = []
    for record in boards:
        nets = record.get("nets") or {}
        per_class = nets.get("per_class") or {}
        other = sum(count for name, count in per_class.items() if name not in known)
        rows.append([record["board"], _cell(nets.get("board_file")), _cell(nets.get("classified")),
                     _cell(nets.get("with_reason")), _cell(len(nets.get("not_classified") or []) if nets.get("classes_json") is not None else None),
                     _cell(len(nets.get("no_evidence") or []) if nets.get("classes_json") is not None else None)]
                    + [_cell(per_class.get(name, 0)) if nets.get("classes_json") is not None else "-" for name in known]
                    + [_cell(other) if nets.get("classes_json") is not None else "-"])
    header = ["Board", "Nets", "Classified", "With a reason", "Without a class", "Empty `evidence`"] + list(known) \
        + ["Other class"]
    lines += _table(header, rows, right=tuple(range(1, len(header)))) + [""]
    for record in boards:
        nets = record.get("nets") or {}
        parts = []
        if nets.get("missing"):
            parts.append(nets["missing"])
        for key, title in (("not_classified", "nets of the board without an entry"),
                           ("not_on_board", "entries for nets the board file does not name"),
                           ("not_of_the_eleven", "class not one of the eleven"), ("no_reason", "empty reason"),
                           ("no_evidence", "empty evidence list")):
            if nets.get(key):
                parts.append(f"{title} ({len(nets[key])}): {_listed(nets[key])}")
        if parts:
            lines.append(f"- `{record['board']}`: " + "; ".join(parts))
    if lines[-1] != "":
        lines.append("")
    rows = []
    for record in boards:
        confidence = (record.get("nets") or {}).get("confidence") or {}
        if confidence:
            rows.append([record["board"], ", ".join(f"{name} {count}" for name, count in confidence.items())])
    if rows:
        lines += ["`confidence` of the entries, as classes.json states it:", ""] + _table(["Board", "Entries"], rows) + [""]

    # ------------------------------------------------------------------ 3 widths
    lines += ["## 3. Widths (rules.json against bench/reference_calc.py)", "",
              "For every net with a current and every layer: `ipc2152_width_mm` of the frozen script, fed with the "
              "inputs rules.json states for that net and layer (`width_inputs`), against the IPC width rules.json "
              "states. Difference % = (rules.json - reference) / reference. The line of rules_report.md for the "
              "same net and layer is read back: 'report differs' counts lines that print another value than "
              "rules.json; 'report recomputed' feeds the script with what the report itself prints (current, copper, "
              "plane and distance of the line; temperature rise, board thickness and plane areas of its head).", ""]
    rows = []
    for record in boards:
        summary = record.get("widths_summary") or {}
        rows.append([record["board"], _cell(summary.get("nets")), _cell(summary.get("rows")),
                     _cell(summary.get("largest_difference_percent"), 3),
                     _cell(summary.get("largest_difference_mm"), 5), _cell(summary.get("rows_above_5_percent")),
                     _cell(summary.get("rows_above_5_percent_stated_is_reference_rounded")),
                     _cell(summary.get("rows_without_reference")), _cell(summary.get("trunk_below_reference")),
                     _cell(summary.get("report_lines_found")), _cell(summary.get("report_lines_that_differ")),
                     _cell(summary.get("report_largest_difference_percent"), 3),
                     _cell(summary.get("report_rows_above_5_percent")),
                     _cell(summary.get("report_rows_above_5_percent_printed_is_reference_rounded")),
                     _cell(summary.get("rows_with_notes"))])
    lines += _table(["Board", "Nets with a current", "Net x layer", "Largest difference %", "Largest difference mm",
                     "Net x layer above 5 %", "of these: stated width = reference rounded to 4 decimals",
                     "Without a reference", "Trunk narrower than the reference",
                     "Lines found in the report", "Report differs from rules.json",
                     "Report recomputed: largest difference %", "Report recomputed: above 5 %",
                     "of these: printed width = reference rounded to 4 decimals", "With a note"],
                    rows, right=tuple(range(1, 15))) + [""]
    lines += [f"rules.json and rules_report.md state the IPC width in mm with {WIDTH_DECIMALS} decimals. Where the width "
              "is far below a micrometre the stated number differs from the reference by many percent although it is "
              "the reference, rounded (0.00038 mm is stated as 0.0004 mm, +5.7 %): the column 'stated width = "
              "reference rounded' counts those rows, 'Largest difference mm' gives the size of the difference.", ""]
    lines += ["Every net with a current (layers that state the same inputs and values share a line). Trunk = the "
              "least width of the copper that carries the net's current (`width_min_mm`), laid = `width_mm`, stub = "
              "`stub_width_mm`; 'trunk against reference' = (trunk - reference) / reference.", ""]
    for record in boards:
        groups = grouped_widths(record.get("widths") or [])
        if not groups:
            lines += [f"### {record['board']}", "", "No net with a current in rules.json."
                      if (record.get("nets") or {}).get("rules_json") is not None else "No rules.json.", ""]
            continue
        rows = []
        for group in groups:
            given = group.get("inputs") or {}
            stated = group.get("rules") or {}
            reference = group.get("reference") or {}
            report = group.get("report")
            plane = "none" if given.get("plane_dist_mm") is None else \
                f"{given.get('plane_layer')}, {_cell(given.get('plane_area_in2'))} in2, {_cell(given.get('plane_dist_mm'))}"
            if report is None:
                read_back = "no line"
            elif report.get("differs"):
                read_back = "line " + str(report["line"]) + " differs: " + ", ".join(report["differs"])
            else:
                read_back = "line " + str(report["line"]) + " same"
            recomputed = "-"
            if report is not None:
                recomputed = _cell(report.get("difference_percent"), 3) if report.get("difference_percent") is not None \
                    else _cell(report.get("missing"))
            rows.append([_code(group["net"]), _cell(group.get("class")), _cell(given.get("current_a")),
                         ", ".join(group["layers"]), _cell(given.get("t_cu_um")), plane, _cell(given.get("mode")),
                         _cell(given.get("dt_k")), _cell(stated.get("dt_eff_k"), 3), _cell(reference.get("dt_eff_k"), 3),
                         _cell(stated.get("area_mil2"), 2), _cell(reference.get("area_mil2"), 2),
                         _cell(stated.get("ipc_width_mm"), 4), _cell(reference.get("width_mm"), 5),
                         _cell(group.get("difference_percent"), 3), _cell(group.get("difference_mm"), 5),
                         _cell(group.get("stated_is_reference_rounded")), _cell(group.get("trunk_mm")),
                         _cell(group.get("laid_mm")), _cell(group.get("stub_mm")),
                         _cell(group.get("trunk_against_reference_percent"), 1), read_back, recomputed,
                         "; ".join(_cell(note) for note in group.get("notes") or []) or ""])
        lines += [f"### {record['board']}", ""]
        lines += _table(["Net", "Class", "I (A)", "Layers", "Cu (um)", "Plane: layer, area, distance (mm)", "Mode",
                         "dT (K)", "dT_eff rules.json", "dT_eff reference", "A rules.json (mil2)", "A reference (mil2)",
                         "IPC width rules.json (mm)", "Width reference (mm)", "Difference %", "Difference mm",
                         "Stated = reference rounded", "Trunk (mm)", "Laid (mm)",
                         "Stub (mm)", "Trunk against reference %", "rules_report.md", "Report recomputed: difference %",
                         "Notes"], rows, right=(2, 4, 7, 8, 9, 10, 11, 12, 13, 14, 15, 17, 18, 19, 20, 22)) + [""]

    # ------------------------------------------------------------------ 4 vias
    lines += ["## 4. Vias (rules.json against bench/reference_calc.py)", "",
              "For every net with a current: the via rules.json gives the net, the current one such via carries "
              "(`via_current_a`) and the count for the net's current (`via_count`), for the drill of rules.json, the "
              "plating rules_report.md prints and the temperature rise of rules.json. The smallest via of the "
              "profile is compared the same way where rules.json states a count for it.", ""]
    rows = []
    for record in boards:
        summary = record.get("vias_summary") or {}
        rows.append([record["board"], _cell(summary.get("nets")), _cell(summary.get("counts_compared")),
                     _cell(summary.get("counts_that_differ")), _cell(summary.get("smallest_counts_compared")),
                     _cell(summary.get("smallest_counts_that_differ")),
                     _cell(summary.get("largest_amps_per_via_difference_percent"), 3)])
    lines += _table(["Board", "Nets with a current", "Counts compared", "Counts that differ",
                     "Counts of the smallest via compared", "that differ", "Current per via: largest difference %"],
                    rows, right=tuple(range(1, 7))) + [""]
    for record in boards:
        vias = record.get("vias") or []
        if not vias:
            continue
        rows = []
        for via in vias:
            stated = via.get("rules") or {}
            reference = via.get("reference") or {}
            smallest = via.get("smallest") or {}
            rows.append([_code(via["net"]), _cell(via.get("amps")),
                         f"{_cell(via.get('diameter'))} / {_cell(via.get('drill'))}", _cell(via.get("plating_um")),
                         _cell(via.get("dt_k")), _cell(stated.get("amps_per_via"), 3),
                         _cell(reference.get("amps_per_via"), 3), _cell(via.get("amps_per_via_difference_percent"), 3),
                         _cell(stated.get("count")), _cell(reference.get("count")),
                         f"{_cell(smallest.get('diameter'))} / {_cell(smallest.get('drill'))}" if smallest else "-",
                         _cell(smallest.get("rules_count")) if smallest else "-",
                         _cell(smallest.get("reference_count")) if smallest else "-",
                         "; ".join(_cell(note) for note in via.get("notes") or [])])
        lines += [f"### {record['board']}", ""]
        lines += _table(["Net", "I (A)", "Via: diameter / drill (mm)", "Plating (um)", "dT (K)",
                         "A per via rules.json", "A per via reference", "Difference %", "Count rules.json",
                         "Count reference", "Smallest via: diameter / drill", "Count rules.json", "Count reference",
                         "Notes"], rows, right=(1, 3, 4, 5, 6, 7, 8, 9, 11, 12)) + [""]

    # ------------------------------------------------------------------ 5 DRC
    lines += ["## 5. KiCad's DRC of the human original: its own rules against the rules of the copy", "",
              "The same board file twice, each time on a copy with zones filled by KiCad: beside the project files of "
              "its own folder, and beside the project files of the copy `pcbx rules` wrote. Additional = errors of "
              "the second run that the first does not have (same type and same items, counted); gone = the reverse. "
              "'In rules_report.md': table = a row of the report's table of additional violations with the same "
              "type, net and place; finding = no such row, but a line of its `## Findings` names the net; no = "
              "neither. 'Files beside the board' = the project file (.kicad_pro) and the rules file (.kicad_dru) "
              "KiCad finds in each run; with none of them KiCad applies its defaults. The last columns are what "
              "pcbx itself states in rules.json (`drc`).", "",
              f"KiCad's report is cut off (CASE-048, ACCEPTANCE_NOTES N-018): it lists at most {CAP_LISTED} violations "
              f"of one type, at most {CAP_LISTED_EXTENDED} clearance violations and {CAP_LISTED_EXTENDED} unconnected "
              "items. A count at that cap is written 'at least N'; the lists of additional and gone violations of "
              "such a board are then not complete either.", ""]
    rows = []
    for record in boards:
        facts_ = record.get("drc") or {}
        own, copy = facts_.get("own") or {}, facts_.get("copy") or {}
        named = facts_.get("named") or {}
        stated = record.get("pcbx_own_drc") or {}
        complete = bool(facts_.get("own")) and bool(facts_.get("copy"))
        caps = facts_.get("at_cap") or {"own": capped_types(facts_.get("own")), "copy": capped_types(facts_.get("copy"))}
        own_errors_full = any(kind != "unconnected" and kind in own.get("errors_by_type", {}) for kind in caps["own"])
        copy_errors_full = any(kind != "unconnected" and kind in copy.get("errors_by_type", {}) for kind in caps["copy"])
        rows.append([record["board"], _files_beside(facts_.get("own_has")), _files_beside(facts_.get("copy_has")),
                     _at_least(own.get("errors"), own_errors_full), _at_least(copy.get("errors"), copy_errors_full),
                     _at_least(len(facts_.get("additional") or []) if complete else None, copy_errors_full),
                     _cell(named.get("table") if complete else None), _cell(named.get("finding") if complete else None),
                     _cell(named.get("no") if complete else None),
                     _at_least(len(facts_.get("gone") or []) if complete else None, own_errors_full),
                     _at_least(own.get("unconnected"), "unconnected" in caps["own"]),
                     _at_least(copy.get("unconnected"), "unconnected" in caps["copy"]),
                     _cell(own.get("warnings")), _cell(copy.get("warnings")),
                     _cell((stated.get("before") or {}).get("errors")), _cell((stated.get("after") or {}).get("errors")),
                     _cell(stated.get("new"))])
    lines += _table(["Board", "Files beside the board: own", "copy", "Errors own rules", "Errors rules of the copy",
                     "Additional", "in the report: table", "finding", "no", "Gone", "Unconnected own",
                     "Unconnected copy", "Warnings own", "Warnings copy", "pcbx: before", "pcbx: after", "pcbx: new"],
                    rows, right=tuple(range(3, 17))) + [""]
    for record in boards:
        facts_ = record.get("drc") or {}
        if facts_.get("missing"):
            lines.append(f"- `{record['board']}`: {_cell(facts_['missing'])}")
    if lines[-1] != "":
        lines.append("")
    lines += ["Errors per type (types with an error in one of the two runs):", ""]
    rows = []
    for record in boards:
        facts_ = record.get("drc") or {}
        own, copy = facts_.get("own"), facts_.get("copy")
        if not own or not copy:
            continue
        own_full, copy_full = capped_types(own), capped_types(copy)
        for kind in sorted(set(own["errors_by_type"]) | set(copy["errors_by_type"])):
            first, second = own["errors_by_type"].get(kind, 0), copy["errors_by_type"].get(kind, 0)
            difference = f"{second - first:+d}" if second != first else "0"
            if kind in own_full or kind in copy_full:
                difference += " (a list is full)"
            rows.append([record["board"], kind, _at_least(first, kind in own_full), _at_least(second, kind in copy_full),
                         difference, "yes" if kind in drc.SCORED_TYPES else "no"])
    lines += _table(["Board", "Type", "Own rules", "Rules of the copy", "Difference", "Counted by bench/score.py"],
                    rows, right=(2, 3, 4)) + [""]
    lines += ["Every additional violation:", ""]
    rows = []
    left_out = []
    for record in boards:
        additional = (record.get("drc") or {}).get("additional") or []
        shown = additional if violation_limit is None else additional[:violation_limit]
        if len(shown) < len(additional):
            left_out.append(f"`{record['board']}`: {len(additional) - len(shown)} of {len(additional)} left out here "
                            "(all are in the .json)")
        for violation in shown:
            named = violation.get("named") or {}
            if named.get("where") == "table":
                where = (f"table, line {named.get('line')}"
                         + (" (that row names another violation too)" if named.get("shared") else "")
                         + (f" (the row says {named['other_layer']})" if named.get("other_layer") else ""))
            elif named.get("where") == "finding":
                where = (f"finding, line {', '.join(str(n) for n in named.get('lines', [])[:3])}"
                         + (f" (+{named['count'] - 3} more)" if named.get("count", 0) > 3 else "")
                         + ("; names the layer" if named.get("same_layer") else "; another layer")
                         + (f"; nearest place printed {named['nearest_place_mm']} mm away"
                            if named.get("nearest_place_mm") is not None else ""))
            else:
                where = "no"
            place = violation.get("place")
            rows.append([record["board"], violation["type"],
                         ", ".join(_code(net) for net in violation.get("nets") or []) or "-",
                         _cell(violation.get("layer")),
                         f"({place[0]:g}, {place[1]:g})" if place else "-", _cell(violation.get("measured")),
                         _cell("; ".join(violation.get("items") or [])[:160]),
                         "yes" if violation.get("warning_under_own_rules") else "no", where])
    if rows:
        lines += _table(["Board", "Type", "Net", "Layer", "Place (mm)", "Measured (KiCad)", "Items",
                         "A warning under its own rules", "In rules_report.md"], rows) + [""]
    else:
        lines += ["None on any board.", ""]
    lines += [f"- {text}" for text in left_out] + ([""] if left_out else [])
    gone_rows = []
    for record in boards:
        for violation in (record.get("drc") or {}).get("gone") or []:
            place = violation.get("place")
            gone_rows.append([record["board"], violation["type"],
                              ", ".join(_code(net) for net in violation.get("nets") or []) or "-",
                              _cell(violation.get("layer")), f"({place[0]:g}, {place[1]:g})" if place else "-",
                              _cell(violation.get("measured"))])
    if gone_rows:
        shown = gone_rows if violation_limit is None else gone_rows[:violation_limit]
        lines += ["Errors of the board under its own rules that the rules of the copy do not give:", ""]
        lines += _table(["Board", "Type", "Net", "Layer", "Place (mm)", "Measured (KiCad)"], shown) + [""]
        if len(shown) < len(gone_rows):
            lines += [f"{len(gone_rows) - len(shown)} more in the .json.", ""]
    rows = []
    for record in boards:
        facts_ = record.get("drc") or {}
        own, copy = facts_.get("own"), facts_.get("copy")
        if own and copy and own.get("unconnected_by_net") != copy.get("unconnected_by_net"):
            nets = sorted(set(own["unconnected_by_net"]) | set(copy["unconnected_by_net"]))
            changed = [f"{_code(net)} {own['unconnected_by_net'].get(net, 0)} -> {copy['unconnected_by_net'].get(net, 0)}"
                       for net in nets if own["unconnected_by_net"].get(net, 0) != copy["unconnected_by_net"].get(net, 0)]
            rows.append([record["board"], ", ".join(changed[:12]) + (f" ... ({len(changed)} nets)" if len(changed) > 12 else "")])
    if rows:
        lines += ["Unconnected items per net that differ between the two runs (own -> copy):", ""]
        lines += _table(["Board", "Nets"], rows) + [""]
    return "\n".join(lines).rstrip() + "\n"
