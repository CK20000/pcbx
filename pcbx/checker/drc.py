"""
pcbx.checker.drc - KiCad's design rules check the way the judge runs it: on a COPY, after KiCad's own zone fill,
with the open connections counted PER NET.

    result = drc.run(board_path, parity=True, refill=True, work_dir=None)
    result["errors"], result["errors_by_type"]          violations of severity error, not excluded, per type
    result["unconnected"], result["unconnected_by_net"] KiCad's unconnected items, total and per net
    result["parity"]                                    schematic parity findings (None when it was not checked)
    result["filled_board"], result["report"]            the filled copy that was checked, KiCad's JSON report
    drc.cleanup(result)                                 removes the scratch folder run() made by itself

Why it is built like this
  * KiCad 9's `kicad-cli pcb drc` does not refill zones, and an old fill hides or invents open connections:
    the board is filled first by KiCad's own filler (pcbx.kicad.refill_zones), then checked.
  * DRC reads the .kicad_pro and the .kicad_dru BESIDE the board. Without them KiCad falls back to its defaults
    (H743: 0 errors with the rules file, 907 without - sources/FC/H743_FC/analysis/FINDINGS.md:360, CASE-031).
    The project files beside the given board are therefore copied beside the copy that is checked.
  * Nothing is run in the folder of the board itself: KiCad sees only copies in the scratch folder, so the
    owner's files and the frozen benchmark inputs can never be touched (HR-OUT-01).
  * Totals hide regressions (CASE-001: one net closed, another opened, the count stayed at 76): the unconnected
    items are attributed to their nets; pcbx.checker.regress.compare_opens compares two such results.

Uses the foundation only: pcbx.kicad (every call into KiCad), pcbx.board (to name the net of an item by its uuid),
pcbx.holdout (the guard).
"""
from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .. import ROOT, holdout, kicad
from . import CheckerError

SCRATCH = ROOT / "tmp" / "checker"
# KiCad's DRC report is cut off (measured with 9.0.6, CASE-048, ACCEPTANCE_NOTES N-018): at most 499 unconnected
# items and 499 clearance violations, at most 199 violations of every other type. A count at its cap means
# "at least"; run() says so under `capped`, and what is compared per net or per type must not trust such a list.
REPORT_CAP_LONG = 499
REPORT_CAP = 199


def report_cap(kind: str) -> int:
    """The largest number of violations of a type KiCad's report can hold."""
    return REPORT_CAP_LONG if kind in ("unconnected_items", "clearance") else REPORT_CAP

# The DRC types the frozen score counts (bench/score.py SCORED_TYPES, ACCEPTANCE.md section 4). A copy, because
# the checker does not import the scoring script; pcbx/checker/tests/test_drc.py asserts that the two are equal.
SCORED_TYPES = frozenset({
    "clearance", "shorting_items", "tracks_crossing", "track_width", "track_angle", "track_segment_length",
    "annular_width", "drill_out_of_range", "microvia_drill_out_of_range", "hole_clearance", "hole_to_hole",
    "holes_co_located", "copper_edge_clearance", "items_not_allowed", "zones_intersect", "isolated_copper",
    "starved_thermal", "via_dangling", "track_dangling", "connection_width", "copper_sliver",
    "length_out_of_range", "skew_out_of_range", "too_many_vias", "diff_pair_gap_out_of_range",
    "diff_pair_uncoupled_length_too_long", "solder_mask_bridge", "creepage",
    "courtyards_overlap", "pth_inside_courtyard", "npth_inside_courtyard"})

# DRC types whose COUNT KiCad does not repeat on one saved board once the board HAS such errors (task K-027).
# Measured: six checks of ONE saved file of buspirate5 report `invalid_outline` 8, 8, 9, 8, 8, 9 times - seven the
# same every time, an eighth under two descriptions, a ninth at another drawing each time (BUILDER-B's six reports,
# work/BUILDER-B/scratch/b303_outline_probe; every board of the benchmark checked N times:
# work/CHECKER/verify/k027_wander.json). Its outline is malformed, and what KiCad counts as wrong with a malformed
# outline changes from check to check; a sound outline counts 0 every time. THE ONE LIST: regress.compare_errors
# (HR-OUT-03) does not compare such a type where the INPUT has such errors already - from none to some it is
# compared like every other type. Copies: pcbx/power/regions.py NOT_OF_COPPER and bench/features/measures.py
# NOT_REPEATED_TYPES (tests/test_drc.py asserts that they are equal). None of them is scored (SCORED_TYPES).
NOT_REPEATED_TYPES = frozenset({"invalid_outline"})

# Files KiCad needs beside a board to judge it (the board itself is handled separately).
_CONTEXT_SUFFIXES = (".kicad_pro", ".kicad_dru", ".kicad_sch", ".kicad_sym", ".kicad_wks", ".kicad_mod")
_CONTEXT_NAMES = ("fp-lib-table", "sym-lib-table")
# Sub-folders that never belong to the project: scratch of a pcbx run, KiCad's backups, version control.
_SKIP_DIRS = ("work", "refused", "pcbx_out", "filled", "__pycache__")

UNKNOWN_NET = "?"         # an unconnected item whose net could not be named (never seen so far; kept so that
#                           the per-net counts always sum to KiCad's count)

_KICAD_ESCAPES = (("{slash}", "/"), ("{dblquote}", '"'), ("{lt}", "<"), ("{gt}", ">"), ("{backslash}", "\\"),
                  ("{colon}", ":"), ("{space}", " "), ("{dollar}", "$"), ("{tab}", "\t"), ("{return}", "\n"),
                  ("{brace}", "{"))
_NET_TOKEN = re.compile(r'\(net(?:\s+\d+)?\s+"((?:[^"\\]|\\.)*)"\)|\(net_name\s+"((?:[^"\\]|\\.)*)"\)')


class DrcError(CheckerError):
    """KiCad's DRC could not be run on this board (exit code 2 of `pcbx check`)."""


# --------------------------------------------------------------------------------------------- project context
def copy_context(source_dir: Path, target_dir: Path, stem: str) -> List[Path]:
    """Copy what KiCad reads beside `<stem>.kicad_pcb` - project file, rules file, schematic sheets, library
    tables and project-local libraries - from `source_dir` to `target_dir`. The board is not copied.

    Project and rules files of other stems are left out (they belong to other boards of the folder); scratch
    folders of pcbx runs and KiCad's backup folders are not entered."""
    source_dir, target_dir = Path(source_dir), Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    copied: List[Path] = []
    stack = [source_dir]
    while stack:
        folder = stack.pop()
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for path in entries:
            if path.is_dir():
                name = path.name
                if (name in _SKIP_DIRS or name.startswith(".") or name.endswith("-backups")
                        or name in ("_holdout", "holdout")):
                    continue
                if target_dir.resolve() == path.resolve():
                    continue
                stack.append(path)
                continue
            suffix = path.suffix.lower()
            if not (path.name in _CONTEXT_NAMES or suffix in _CONTEXT_SUFFIXES):
                continue
            if suffix in (".kicad_pro", ".kicad_dru") and (path.stem != stem or folder != source_dir):
                continue
            destination = target_dir / path.relative_to(source_dir)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
            copied.append(destination)
    return copied


# --------------------------------------------------------------------------------------------- nets of the opens
def unescape(name: str) -> str:
    """A net name as KiCad shows it in messages: {slash} and the other escapes of the file resolved."""
    if "{" not in name:
        return name
    for token, char in _KICAD_ESCAPES:
        name = name.replace(token, char)
    return name


def net_names_of_file(board_path: Path) -> Dict[str, str]:
    """{name as KiCad prints it: name as the board file has it} for every net named in a board file.
    A plain text scan (no parse): the names are needed only to read KiCad's messages."""
    try:
        text = Path(board_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    names: Dict[str, str] = {}
    for match in _NET_TOKEN.finditer(text):
        raw = match.group(1) if match.group(1) is not None else match.group(2)
        if not raw:
            continue
        name = raw.replace('\\"', '"').replace("\\\\", "\\")
        names.setdefault(unescape(name), name)
    return names


def _bracketed(description: str) -> List[str]:
    """Every text between a '[' and a later ']' of a KiCad item description, longest first.
    'Pad 1 [/VIDEO_IN] of C508 on F.Cu' -> ['/VIDEO_IN']; net and zone names may hold brackets themselves."""
    opens = [i for i, ch in enumerate(description) if ch == "["]
    closes = [i for i, ch in enumerate(description) if ch == "]"]
    found = {description[i + 1:j] for i in opens for j in closes if j > i}
    return sorted(found, key=lambda text: (-len(text), text))


def _net_from_descriptions(items: Iterable[dict], names: Dict[str, str]) -> Optional[str]:
    """The net that both ends of an unconnected item name in their descriptions, as the board file spells it.
    None when the descriptions do not decide it (run() then asks the board model by uuid)."""
    candidate_lists = [_bracketed(item.get("description", "")) for item in items]
    candidate_lists = [c for c in candidate_lists if c]
    if not candidate_lists:
        return None
    if names:
        # only names the board really has count, and both ends must agree (the two ends of a missing
        # connection are always of one net); a zone name with brackets of its own cannot mislead this
        known = [{names[text] for text in candidates if text in names} for candidates in candidate_lists]
        common = set.intersection(*known)
        return next(iter(common)) if len(common) == 1 else None
    common = set(candidate_lists[0])
    for candidates in candidate_lists[1:]:
        common &= set(candidates)
    pool = common or set(candidate_lists[0])
    return min(pool, key=lambda text: (len(text), text))   # shortest: brackets of a zone name lie outside it


def uuid_net_index(board) -> Dict[str, str]:
    """{uuid: net} of every pad, track, via and zone of a pcbx.board.Board."""
    index: Dict[str, str] = {}
    for fp in board.footprints:
        for pad in fp.pads:
            key = pad.node.value("uuid") or pad.node.value("tstamp")
            if key:
                index[key] = pad.net or ""
    for group in (board.tracks, board.vias, board.zones):
        for item in group:
            if item.uuid:
                index[item.uuid] = item.net or ""
    for graphic in board.copper_graphics:
        key = graphic["node"].value("uuid") or graphic["node"].value("tstamp")
        if key:
            index[key] = graphic.get("net") or ""
    return index


def opens_by_net(report: dict, board=None, names: Optional[Dict[str, str]] = None) -> Dict[str, int]:
    """KiCad's unconnected items counted per net. The counts sum to the number of (not excluded) unconnected
    items of the report, always.

    report   the dict of `kicad-cli pcb drc --format json` (key 'unconnected_items')
    board    a pcbx.board.Board of the checked file: the net is then taken from the item's uuid (exact)
    names    {printed name: file name} from net_names_of_file(): the net is read from KiCad's item description
             ('Pad 1 [/VIDEO_IN] of C508 on F.Cu') and returned as the board file spells it
    """
    index = uuid_net_index(board) if board is not None else {}
    names = names or {}
    counts: Dict[str, int] = {}
    for entry in report.get("unconnected_items", []):
        if entry.get("excluded"):
            continue
        items = entry.get("items", [])
        net: Optional[str] = None
        for item in items:
            found = index.get(item.get("uuid", ""))
            if found:
                net = found
                break
        if net is None:
            net = _net_from_descriptions(items, names)
        if net is None:
            net = UNKNOWN_NET
        counts[net] = counts.get(net, 0) + 1
    return dict(sorted(counts.items()))


def open_items(report: dict, names: Optional[Dict[str, str]] = None, limit: Optional[int] = None) -> List[dict]:
    """The unconnected items in a compact form for reports: [{"net", "a", "b", "ax", "ay", "bx", "by"}]."""
    out: List[dict] = []
    names = names or {}
    for entry in report.get("unconnected_items", []):
        if entry.get("excluded"):
            continue
        items = entry.get("items", [])
        row = {"net": _net_from_descriptions(items, names) or UNKNOWN_NET}
        for key, item in zip("ab", items):
            pos = item.get("pos") or {}
            row[key] = item.get("description", "")
            row[key + "x"], row[key + "y"] = pos.get("x"), pos.get("y")
        out.append(row)
        if limit is not None and len(out) >= limit:
            break
    return out


# --------------------------------------------------------------------------------------------- the check itself
def run(board_path, parity: bool = True, refill: bool = True, work_dir=None, timeout: float = 900.0,
        context_of=None) -> dict:
    """KiCad's DRC of a saved board, on a copy, after a zone fill.

    board_path  the .kicad_pcb to judge. Its .kicad_pro, .kicad_dru, schematic and local libraries are taken
                from its own folder: they are the rules KiCad applies.
    parity      also check the board against its schematic (needs <stem>.kicad_sch beside the board; without
                it the DRC still runs and result["parity"] is None)
    refill      have KiCad fill every zone first (the judge's way). False: the board is checked with the fill
                it was saved with - only for a file KiCad itself just filled
    work_dir    scratch folder for the copies; default: a new folder under ES/tmp/checker, removed by
                cleanup(result). The folder is created; it must not be the folder of the board.
    context_of  another board file whose project the board is judged under: its .kicad_pro, .kicad_dru,
                schematic and libraries are used instead of those beside `board_path`. The result of a run is
                judged under the rules of the run's INPUT (INTERFACES 5.6; bench/score.py does the same).

    Returns {"errors", "errors_by_type", "capped": {"unconnected": bool, "types": [violation types at the cap of
             KiCad's report: their counts mean "at least"]}, "warnings", "warnings_by_type", "unconnected",
             "unconnected_by_net",
             "parity", "parity_errors", "filled_board": Path, "report": Path, "refilled", "zones",
             "zones_filled", "scored_errors", "scored_errors_by_type", "kicad_version", "seconds", "work_dir",
             "work_dir_owned"}.
    Raises DrcError when KiCad cannot be run on the file (no file, not a board, KiCad missing or crashed).
    """
    started = time.time()
    board_path = Path(board_path)
    if not board_path.is_file():
        raise DrcError(f"no board file {board_path}")
    if board_path.suffix.lower() != ".kicad_pcb":
        raise DrcError(f"not a KiCad board file: {board_path.name}")
    try:
        holdout.guard(board_path)
    except PermissionError as error:
        raise DrcError(str(error)) from error
    stem, context_dir = board_path.stem, board_path.parent
    if context_of is not None:
        context_of = Path(context_of)
        if not context_of.is_file():
            raise DrcError(f"no board file {context_of} (the project the board is to be judged under)")
        try:
            holdout.guard(context_of)
        except PermissionError as error:
            raise DrcError(str(error)) from error
        stem, context_dir = context_of.stem, context_of.parent
    name = f"{stem}.kicad_pcb"
    owned = work_dir is None
    if owned:
        work = SCRATCH / f"drc_{uuid.uuid4().hex[:10]}"
    else:
        work = Path(work_dir)
        if work.resolve() in (board_path.parent.resolve(), context_dir.resolve()):
            raise DrcError("the scratch folder of a DRC run must not be the folder of the board (HR-OUT-01)")
    source_copy = work / "src"
    checked_dir = work / "filled" if refill else source_copy
    try:
        for folder in {source_copy, checked_dir}:
            if folder.exists():
                shutil.rmtree(folder)
            folder.mkdir(parents=True)
            copy_context(context_dir, folder, stem)
        shutil.copyfile(board_path, source_copy / name)
        checked = checked_dir / name
        fill: dict = {}
        if refill:
            fill = kicad.refill_zones(source_copy / name, checked, timeout=timeout)
        has_schematic = (checked_dir / f"{stem}.kicad_sch").is_file()
        report_path = work / "drc.json"
        report = kicad.drc(checked, out_json=report_path, parity=bool(parity and has_schematic), timeout=timeout)
    except (kicad.KiCadError, OSError, ValueError) as error:
        if owned:
            shutil.rmtree(work, ignore_errors=True)
        if isinstance(error, DrcError):
            raise
        raise DrcError(f"KiCad's DRC could not be run on {board_path.name}: {str(error).strip()[:600]}") from error
    summary = kicad.drc_summary(report)
    by_net: Dict[str, int] = {}
    if summary["unconnected"]:
        by_net = opens_by_net(report, names=net_names_of_file(checked))
        if UNKNOWN_NET in by_net:
            # KiCad's description did not name a net of the board: ask the board model (exact, by uuid)
            from ..board import Board
            by_net = opens_by_net(report, board=Board.load(checked), names=net_names_of_file(checked))
    scored = {kind: count for kind, count in summary["errors_by_type"].items() if kind in SCORED_TYPES}
    capped = {"unconnected": summary["unconnected"] >= REPORT_CAP_LONG,
              "types": sorted(kind for kind, count in summary["errors_by_type"].items() if count >= report_cap(kind))}
    return {"errors": summary["errors"], "errors_by_type": dict(sorted(summary["errors_by_type"].items())),
            "capped": capped,
            "warnings": summary["warnings"], "warnings_by_type": dict(sorted(summary["warnings_by_type"].items())),
            "unconnected": summary["unconnected"], "unconnected_by_net": by_net,
            "parity": summary["parity"] if (parity and has_schematic) else None,
            "parity_errors": summary["parity_errors"] if (parity and has_schematic) else None,
            "filled_board": checked, "report": report_path,
            "refilled": bool(refill), "zones": fill.get("zones"), "zones_filled": fill.get("filled"),
            "scored_errors": sum(scored.values()), "scored_errors_by_type": dict(sorted(scored.items())),
            "kicad_version": summary["kicad_version"] or kicad.find().version,
            "context_of": context_of,
            "seconds": round(time.time() - started, 2), "work_dir": work, "work_dir_owned": owned}


def cleanup(result: dict) -> None:
    """Remove the scratch folder of a run() that made its own (work_dir=None). Results with a folder the caller
    named are left alone."""
    if result and result.get("work_dir_owned") and result.get("work_dir"):
        shutil.rmtree(result["work_dir"], ignore_errors=True)


def to_json(result: dict) -> dict:
    """The result of run() with its paths as text (relative to ES where possible), for check.json and logs."""
    out = {}
    for key, value in result.items():
        if isinstance(value, Path):
            try:
                value = value.resolve().relative_to(ROOT).as_posix()
            except ValueError:
                value = str(value)
        out[key] = value
    return out


def load_report(result_or_path) -> dict:
    """KiCad's JSON report of a run() result (or of a report path)."""
    path = result_or_path["report"] if isinstance(result_or_path, dict) else result_or_path
    return json.loads(Path(path).read_text(encoding="utf-8"))
