"""
pcbx.checker.batch.opens - the number of open connections of a board where KiCad's DRC list is cut off
(CHECKER-B; CASE-048, ACCEPTANCE_NOTES N-018).

KiCad's DRC report lists at most 499 unconnected items and 499 clearance violations, and at most 199 violations
of every other type. The frozen score counts the list, and stays as it is. The tables of a benchmark run show,
for a row whose list is full, what KiCad's own connectivity counts on the same board after KiCad's fill - beside
the scored number, marked as not scored - and write "at least" before an error count at its cap.

    opens.CAP_OPEN, opens.CAP_CLEARANCE, opens.CAP_TYPE     499, 499, 199
    opens.is_capped(score)                                  the list of unconnected items of a score.json is full
    opens.capped_error_types(errors_by_type)                the error types whose count is at its cap
    opens.kicad_open_count(board)                           {"open", "zones", "filled", "seconds"}: KiCad fills
                                                            every zone in memory and counts the missing connections
    opens.true_opens(score_path)                            the same for the board a score.json judged, kept in
                                                            open_true.json beside it (computed once per board)
    opens.total_capped(manifest_row)                        the DENOMINATOR of a row is at the cap: `connections_total`
                                                            is the list of the unrouted input, cut off at 499
    opens.input_opens(rows, root, kept_path)                for those rows: KiCad's connectivity on the unrouted input,
                                                            kept in one file (results/input_open_true.json)
    opens.read_input_opens(kept_path, rows)                 the kept counts that are for the inputs of the manifest

Nothing here changes a score: the numbers are shown beside it.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from ... import kicad

CAP_OPEN = 499               # unconnected items KiCad's report lists at most
CAP_CLEARANCE = 499          # clearance violations
CAP_TYPE = 199               # violations of any other type
FILE_NAME = "open_true.json"
INPUT_FILE = "input_open_true.json"
NOTE = ("KiCad's connectivity after KiCad's fill; not scored - the score counts KiCad's DRC list, which is cut off "
        f"at {CAP_OPEN} unconnected items (ACCEPTANCE_NOTES N-018)")
INPUT_NOTE = ("KiCad's connectivity on the unrouted input of the row after KiCad's fill; not scored - the score "
              f"divides by the unconnected items KiCad's DRC lists on that input, a list cut off at {CAP_OPEN} "
              "(ACCEPTANCE_NOTES N-018)")

_COUNT = r'''
import sys, json, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
if board is None:
    print("RESULT " + json.dumps({"error": "KiCad could not load the board"})); sys.exit(3)
zones = board.Zones()
if sys.argv[2] == "fill":
    pcbnew.ZONE_FILLER(board).Fill(zones)
board.BuildConnectivity()
connectivity = board.GetConnectivity()
print("RESULT " + json.dumps({"open": connectivity.GetUnconnectedCount(False), "zones": len(zones),
                              "filled": sum(1 for zone in zones if zone.IsFilled())}))
'''


def is_capped(score: Optional[dict]) -> bool:
    """True when the list of unconnected items behind a score.json is full: its count means 'at least'."""
    try:
        return int((score or {}).get("unconnected")) >= CAP_OPEN
    except (TypeError, ValueError):
        return False


def cap_of(kind: str) -> int:
    return CAP_CLEARANCE if kind == "clearance" else CAP_TYPE


def capped_error_types(errors_by_type: Optional[Dict[str, int]]) -> List[str]:
    """The types of a {type: count} of KiCad's report whose count is at the cap of the list."""
    return sorted(kind for kind, count in (errors_by_type or {}).items()
                  if isinstance(count, (int, float)) and count >= cap_of(kind))


def errors_capped(score: Optional[dict]) -> List[str]:
    """The error types of a score.json at their cap (scored and not scored types alike)."""
    score = score or {}
    counts = dict(score.get("drc_errors_not_scored") or {})
    counts.update(score.get("drc_errors_by_type") or {})
    return capped_error_types(counts)


def kicad_open_count(board, fill: bool = True, timeout: float = 900.0) -> dict:
    """The missing connections of a board as KiCad's connectivity counts them (no cap), after KiCad filled every
    zone in memory (the judge's way). The file is only read. {"open", "zones", "filled", "seconds"}; raises
    kicad.KiCadError / ValueError when KiCad cannot do it."""
    started = time.time()
    output = kicad.run_python(_COUNT, [str(board), "fill" if fill else "as-saved"], timeout=timeout)
    line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
    if line is None:
        raise ValueError(f"KiCad gave no count for {Path(board).name}: {output[-300:]}")
    data = json.loads(line[7:])
    if "error" in data:
        raise ValueError(f"{Path(board).name}: {data['error']}")
    data["seconds"] = round(time.time() - started, 1)
    return data


def true_opens(score_path, board=None, force: bool = False) -> Optional[dict]:
    """For a score.json whose list of unconnected items is full: {"open", "listed", "board_sha256", "note", ...},
    computed on the board the score names (or `board`) and kept as open_true.json beside the score. None when the
    list is not full. A kept file is used again as long as it is for the same board (sha256 of the score)."""
    score_path = Path(score_path)
    try:
        score = json.loads(score_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not is_capped(score):
        return None
    kept_path = score_path.with_name(FILE_NAME)
    if not force:
        try:
            kept = json.loads(kept_path.read_text(encoding="utf-8"))
            if kept.get("board_sha256") == score.get("board_sha256") and "open" in kept:
                return kept
        except (OSError, ValueError):
            pass
    board = Path(board or score.get("board_file") or "")
    data = {"listed": score.get("unconnected"), "board_sha256": score.get("board_sha256"), "note": NOTE}
    if not board.is_file():
        data["missing"] = f"the judged board is not there any more ({board.name or 'no path in the score'})"
        return data
    try:
        data.update(kicad_open_count(board))
    except Exception as error:
        data["missing"] = f"{type(error).__name__}: {str(error)[:200]}"
        return data
    try:
        kept_path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    except OSError:
        pass
    return data


def read_true_opens(score_path) -> Optional[dict]:
    """open_true.json beside a score.json, when it is there and for the same board. Never starts KiCad."""
    score_path = Path(score_path)
    try:
        score = json.loads(score_path.read_text(encoding="utf-8"))
        kept = json.loads(score_path.with_name(FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if kept.get("board_sha256") != score.get("board_sha256") or "open" not in kept:
        return None
    return kept


def total_capped(row: Optional[dict]) -> bool:
    """True for a manifest row whose `connections_total` is at the cap of KiCad's list. That number is the count of
    unconnected items KiCad's DRC lists on the unrouted input, and the frozen score divides by it: the input has
    more connections than the list shows, so every routed % of such a row reads too low."""
    try:
        return int((row or {}).get("connections_total")) >= CAP_OPEN
    except (TypeError, ValueError):
        return False


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_input_opens(kept_path, rows: Optional[Iterable[dict]] = None) -> Dict[str, dict]:
    """{row id: {"open", "listed", "input_sha256", ...}} of the kept file. With `rows` (manifest rows): only the
    entries that have a count and are for the input the manifest names (sha256). Never starts KiCad."""
    try:
        kept = json.loads(Path(kept_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(kept, dict):
        return {}
    if rows is None:
        return {row_id: data for row_id, data in kept.items() if isinstance(data, dict)}
    found = {}
    for row in rows:
        data = kept.get(row.get("id"))
        if isinstance(data, dict) and "open" in data and data.get("input_sha256") == row.get("input_sha256"):
            found[row["id"]] = data
    return found


def input_opens(rows: Iterable[dict], root, kept_path, force: bool = False) -> Dict[str, dict]:
    """For the manifest rows whose `connections_total` is at the cap (total_capped): what KiCad's connectivity
    counts on the row's unrouted input after KiCad filled every zone in memory - the number of connections the
    row really has. {row id: {"open", "listed": connections_total, "input", "input_sha256", "zones", "filled",
    "seconds", "note"}} or {..., "missing": why} when there is no count. Kept in `kept_path` and used again as
    long as the manifest names the same input (sha256). The inputs are only read."""
    kept_path = Path(kept_path)
    kept = read_input_opens(kept_path)
    found: Dict[str, dict] = {}
    changed = False
    for row in rows:
        if not total_capped(row):
            continue
        row_id = row["id"]
        old = kept.get(row_id) or {}
        if not force and "open" in old and old.get("input_sha256") == row.get("input_sha256"):
            found[row_id] = old
            continue
        data = {"listed": row.get("connections_total"), "input": row.get("input"),
                "input_sha256": row.get("input_sha256"), "note": INPUT_NOTE}
        board = Path(root) / str(row.get("input") or "")
        if not row.get("input") or not board.is_file():
            data["missing"] = f"the input of the row is not there ({row.get('input') or 'no path in the manifest'})"
        elif _sha256(board) != row.get("input_sha256"):
            data["missing"] = "the input file is not the one the manifest names (sha256 differs)"
        else:
            try:
                data.update(kicad_open_count(board))
            except Exception as error:
                data["missing"] = f"{type(error).__name__}: {str(error)[:200]}"
        found[row_id] = data
        kept[row_id] = data
        changed = True
    if changed:
        kept_path.parent.mkdir(parents=True, exist_ok=True)
        kept_path.write_text(json.dumps(kept, indent=1) + "\n", encoding="utf-8", newline="\n")
    return found


def shown(score: Optional[dict], true: Optional[dict] = None) -> str:
    """The unconnected count of a score for a table: '12', or 'at least 499 (KiCad's connectivity: 1345, not
    scored)' where the list is full."""
    score = score or {}
    value = score.get("unconnected")
    if value is None:
        return "-"
    if not is_capped(score):
        return str(value)
    if true and "open" in true:
        return f"at least {value} (KiCad's connectivity: {true['open']}, not scored)"
    return f"at least {value} (the list is full)"


def shown_errors(count, kinds_at_cap: List[str]) -> str:
    """An error total for a table: 'at least N' when one of its types is at the cap of KiCad's list."""
    if count is None:
        return "-"
    return f"at least {count}" if kinds_at_cap else str(count)
