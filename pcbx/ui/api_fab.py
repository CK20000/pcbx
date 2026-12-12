"""
pcbx.ui.api_fab - /api/ext/fab?run=X: "Ready for the fab?" (round UI-2, A-823; the fab DFM engineer of the review:
"its big green 'passed' on an unrouted valve board with an unknown B+ voltage is exactly the false comfort that sends
bad boards to my fab").

    GET /api/ext/fab?run=<run>  -> {"ready": bool, "level": "ready"|"check"|"not_ready"|"running"|"none", "title",
                                    "proven": [sentences], "not_checked": [sentences],
                                    "problems": [{"level": "stop"|"warn"|"info", "text", "fix", "refs", "action"}],
                                    "counts": {...}, "details": [...]}
    problems(board_path, run_dir) -> [{"level", "text", "fix", "refs", "action"}]   for the run's ONE verdict
                                    (server.py merges it): only what KiCad's check and the run's counters do NOT
                                    say - part outlines over the board edge, parts beside the board, nets that
                                    look like high voltage with 0.2 mm clearance.

PROVEN is said only when it is true: every part placed (missing parts of the schematic counted), every connection
routed, KiCad's design check without errors, every part inside the outline. NOT CHECKED says what pcbx did not know:
the nets' voltages (so the clearance is the project's, e.g. 0.2 mm everywhere), nets that look high-voltage by their
name, the fab's own limits (pcbx's profile). PROBLEMS: what to do before ordering, each with its fix and parts.

The part outlines over the edge are BUILDER-B's pcbx.ui.draw.parts_over_edge (the picture shows the same); a part
whose PAD lies outside the outline is a stop, a courtyard alone a warn, a connector or mounting hole at the edge is
meant. Connectors more than CONNECTOR_EDGE_MM from every edge are an info line (cables leave a board at its edge).
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Dict, List, Optional

CONNECTOR_EDGE_MM = 3.0        # ASSUMED: a connector whose outline keeps more than this from every board edge is "inside"
HIGH_VOLTAGE_V = 50.0          # ASSUMED: from about here 0.2 mm between bare copper is not enough (IPC-2221 asks more)
TIMED = ("route", "place", "all")
# names that say "high voltage" (a tube amp's B+ and HT, mains, a number of volts from 50 up): ASSUMED, a hint only
_HV_NAME = re.compile(r"(?i)(?:^|[^A-Z0-9])(HV|HT|B\+|HT\+|MAINS|VAC|AC_?L|AC_?N|L_?AC|N_?AC|NEUTRAL|LIVE|"
                      r"(?:[5-9]\d|[1-9]\d{2,})(?:[.,]\d+)?\s*V(?:AC|DC|RMS)?)(?=$|[^A-Z0-9])")
_CONNECTOR_REFS = ("J", "CN", "X", "USB", "CONN", "JP")
# KiCad's design check, its kinds of error in a user's words (the rest: the kind with spaces)
DRC_WORDS = {"courtyards_overlap": "part outlines (courtyards) overlap", "clearance": "copper too close",
             "copper_edge_clearance": "copper too close to the board edge", "hole_clearance": "copper too close to a hole",
             "tracks_crossing": "tracks cross", "shorting_items": "two nets touch", "unconnected_items": "not connected",
             "silk_over_copper": "silkscreen over copper", "solder_mask_bridge": "solder mask bridge",
             "track_width": "track too narrow", "via_diameter": "via too small", "annular_width": "ring of a hole too thin",
             "drill_out_of_range": "hole size out of range", "hole_to_hole": "holes too close", "malformed_courtyard":
             "part outline (courtyard) malformed", "missing_courtyard": "part without an outline (courtyard)",
             "lib_footprint_mismatch": "footprint differs from its library", "lib_footprint_issues": "footprint not in its library"}
_lock = threading.Lock()
_boards: Dict[str, tuple] = {}


def _natural(ref: str):
    return [(0, int(piece), "") if piece.isdigit() else (1, 0, piece) for piece in re.findall(r"\d+|\D+", ref or "")]


def _named(refs, limit: int = 8) -> str:
    refs = list(refs)
    return ", ".join(refs[:limit]) + (f" and {len(refs) - limit} more" if len(refs) > limit else "")


def _plural(count: int, word: str, many: Optional[str] = None) -> str:
    return f"{count} {word if count == 1 else (many or word + 's')}"


def drc_words(by_type: dict) -> str:
    """'part outlines (courtyards) overlap x4, copper too close x1' - KiCad's kinds of error in plain words."""
    return ", ".join(f"{DRC_WORDS.get(kind, kind.replace('_', ' '))} x{count}" for kind, count in (by_type or {}).items())


def _result_board(run_dir: Path) -> Optional[Path]:
    boards = sorted(Path(run_dir).glob("*.kicad_pcb"))
    return boards[0] if boards else None


def _load(path: Path):
    """The result board, kept while its file stays the same (the page asks again and again)."""
    from ..board import Board
    stat = path.stat()
    key = str(path.resolve())
    stamp = (stat.st_mtime_ns, stat.st_size)
    with _lock:
        cached = _boards.get(key)
    if cached is not None and cached[0] == stamp:
        return cached[1]
    board = Board.load(path)
    with _lock:
        _boards[key] = (stamp, board)
        while len(_boards) > 8:
            _boards.pop(next(iter(_boards)))
    return board


def is_connector(fp) -> bool:
    lib = (getattr(fp, "lib_id", "") or "").lower()
    letters = (fp.ref or "").rstrip("0123456789").upper()
    return ("connector" in lib or "terminalblock" in lib or "pinheader" in lib or "pin_header" in lib
            or letters in _CONNECTOR_REFS)


def edges(board) -> List[dict]:
    """The parts that leave the outline (draw.parts_over_edge), each with `pads_out`: a pad of it lies outside."""
    try:
        from .draw import parts_over_edge
        found = parts_over_edge(board)
    except Exception:
        found = []
    outline = board.outline
    for entry in found:
        entry["pads_out"] = False
        try:
            fp = board.fp(entry["ref"])
            entry["pads_out"] = any(not outline.buffer(0.001).contains(pad.polygon()) for pad in fp.pads)
        except Exception:
            pass
    return found


def connectors_inside(board) -> List[dict]:
    """Connectors whose outline keeps more than CONNECTOR_EDGE_MM from every board edge: [{ref, mm}]."""
    outline = board.outline
    if outline is None:
        return []
    found = []
    for fp in board.footprints:
        if not is_connector(fp):
            continue
        try:
            shape = fp.courtyard()
            if not outline.contains(shape):
                continue
            gap = outline.exterior.distance(shape)
        except Exception:
            continue
        if gap > CONNECTOR_EDGE_MM:
            found.append({"ref": fp.ref, "mm": round(gap, 1)})
    return sorted(found, key=lambda entry: _natural(entry["ref"]))


def high_voltage_nets(run_dir: Path, board=None) -> List[dict]:
    """Nets that look like high voltage: a known voltage from HIGH_VOLTAGE_V up (classes.json), or a name that says so
    (B+, HT, HV, mains, 230V ...), with the clearance the run used (rules.json): [{net, volts, by, clearance_mm}]."""
    def read(name: str) -> dict:
        try:
            return json.loads((Path(run_dir) / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    classes = (read("classes.json").get("nets") or {})
    rules = (read("rules.json").get("nets") or {})
    names = set(classes) | set(rules)
    if board is not None:
        names |= set(board.nets())
    found = []
    for net in sorted(names):
        volts = (classes.get(net) or {}).get("voltage_v")
        by = ""
        if isinstance(volts, (int, float)) and abs(volts) >= HIGH_VOLTAGE_V:
            by = "voltage"
        elif volts is None and _HV_NAME.search(net):
            by = "name"
        if not by:
            continue
        clearance = (rules.get(net) or {}).get("clearance_mm")
        found.append({"net": net, "volts": volts, "by": by, "clearance_mm": clearance})
    return found


def _clearances(run_dir: Path) -> List[float]:
    try:
        rules = json.loads((Path(run_dir) / "rules.json").read_text(encoding="utf-8")).get("nets") or {}
    except (OSError, ValueError):
        return []
    return sorted({float(entry["clearance_mm"]) for entry in rules.values()
                   if isinstance(entry, dict) and isinstance(entry.get("clearance_mm"), (int, float))})


def _profile(run_dir: Path) -> str:
    try:
        return str(json.loads((Path(run_dir) / "rules.json").read_text(encoding="utf-8")).get("profile") or "")
    except (OSError, ValueError):
        return ""


def _unknown_voltages(run_dir: Path) -> int:
    try:
        nets = json.loads((Path(run_dir) / "classes.json").read_text(encoding="utf-8")).get("nets") or {}
    except (OSError, ValueError):
        return 0
    return sum(1 for entry in nets.values() if isinstance(entry, dict) and entry.get("voltage_v") is None)


def _edge_problems(board, unplaced: List[str]) -> List[dict]:
    """Part outlines over the edge and parts beside the board (not those the run's counters already count)."""
    out = []
    over = [entry for entry in edges(board) if not entry.get("meant")]
    pads = [entry for entry in over if entry["state"] == "over" and entry.get("pads_out")]
    body = [entry for entry in over if entry["state"] == "over" and not entry.get("pads_out")]
    beside = [entry for entry in over if entry["state"] == "off" and entry["ref"] not in set(unplaced)]

    def how_far(entries: List[dict]) -> str:
        return ", ".join(f"{entry['ref']} {entry['by_mm']:g} mm" for entry in entries[:8]) + \
            (f" and {len(entries) - 8} more" if len(entries) > 8 else "")
    if pads:
        refs = [entry["ref"] for entry in pads]
        text = (f"{refs[0]} has pads outside the board edge (it sticks out {pads[0]['by_mm']:g} mm)." if len(refs) == 1
                else f"{len(refs)} parts have pads outside the board edge: {how_far(pads)}.")
        out.append({"level": "stop", "refs": refs,
                    "text": text,
                    "fix": f"Move {'it' if len(refs) == 1 else 'them'} inside the outline in KiCad, or run Place again "
                           f"with a larger outline.",
                    "action": {"label": "Show on board", "kind": "show", "args": {"refs": refs}}})
    if body:
        refs = [entry["ref"] for entry in body]
        text = (f"{refs[0]} sticks out {body[0]['by_mm']:g} mm over the board edge" if len(refs) == 1
                else f"{len(refs)} parts stick out over the board edge ({how_far(body)})")
        out.append({"level": "warn", "refs": refs,
                    "text": text + ": the part outline (courtyard) leaves the board. KiCad's design check does not see this.",
                    "fix": "Move the part inside in KiCad if its body must not overhang, or check that it may.",
                    "action": {"label": "Show on board", "kind": "show", "args": {"refs": refs}}})
    if beside:
        refs = [entry["ref"] for entry in beside]
        out.append({"level": "stop", "refs": refs,
                    "text": f"{_named(refs)} {'lies' if len(refs) == 1 else 'lie'} beside the board, not on it.",
                    "fix": f"Give {'it' if len(refs) == 1 else 'them'} a place in KiCad, or run Place again (pcbx places "
                           f"parts that lie outside the outline).",
                    "action": {"label": "Show on board", "kind": "show", "args": {"refs": refs}}})
    return out


def _voltage_problem(found: List[dict]) -> Optional[dict]:
    if not found:
        return None
    nets = [entry["net"] for entry in found]
    clearance = sorted({entry["clearance_mm"] for entry in found if isinstance(entry.get("clearance_mm"), (int, float))})
    gap = f"{clearance[0]:g} mm" if len(clearance) == 1 else (f"{clearance[0]:g} to {clearance[-1]:g} mm" if clearance else "the project's clearance")
    by_name = [entry["net"] for entry in found if entry["by"] == "name"]
    said = (f"{_named(nets)} {'looks' if len(nets) == 1 else 'look'} like high voltage by {'its' if len(nets) == 1 else 'their'} "
            f"name, but no voltage is known, so pcbx kept {gap} to other copper." if by_name and len(by_name) == len(nets)
            else f"{_named(nets)} {'carries' if len(nets) == 1 else 'carry'} {HIGH_VOLTAGE_V:g} V or more; pcbx kept {gap} to other copper.")
    return {"level": "warn", "refs": [], "nets": nets, "text": said + " That is enough only for low voltages.",
            "fix": "Give these nets their voltage (a net class with a larger clearance in KiCad's Board Setup), then run again.",
            "action": None}


def problems(board_path, run_dir) -> List[dict]:
    """What the run's ONE verdict should also say (server.py): the box's 'to change before you order' items (stop and
    warn) minus what the verdict says itself (missing parts, parts not placed, open connections, KiCad's errors, a
    stop): parts over the edge or beside the board, high-voltage nets, pads connected otherwise than the schematic."""
    run_dir = Path(run_dir)
    found_board = _result_board(run_dir) if run_dir.is_dir() else None
    if found_board is None:
        return []
    try:
        board = _load(found_board)
    except Exception:
        return []
    unplaced = _unplaced(run_dir)
    out = _edge_problems(board, unplaced) if board.outline is not None else []
    voltage = _voltage_problem(high_voltage_nets(run_dir, board))
    if voltage:
        out.append(voltage)
    note = _net_note(Path(board_path))
    if note:
        out.append(note)
    return out


def _unplaced(run_dir: Path) -> List[str]:
    try:
        record = json.loads((Path(run_dir) / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    placement = record.get("placement") if isinstance(record.get("placement"), dict) else {}
    return [str(ref) for ref in placement.get("unplaced") or []]


def _missing(board: Path) -> List[str]:
    try:
        from . import facts
        return [entry["ref"] for entry in facts.gather(board).get("missing") or []]
    except Exception:
        return []


def _net_note(board: Path) -> Optional[dict]:
    try:
        from . import facts
        item = next((item for item in facts.gather(board).get("items") or [] if item.get("id") == "nets"), None)
    except Exception:
        item = None
    if not item or item.get("level") == "info":
        return None
    return {"level": "warn", "refs": item.get("refs") or [], "text": f"{item['title']}: the result follows the board, not "
            f"the schematic.", "fix": item.get("fix") or "", "action": None}


def get(board, query) -> dict:
    """The "Ready for the fab?" box of a run (see the module text)."""
    from . import runs
    board = Path(board)
    name = (query.get("run") or query.get("name") or [""])[0] if isinstance(query, dict) else ""
    if not name:
        raise ValueError("name the run: /api/ext/fab?run=<run>")
    run_dir = runs.out_root(board) / name
    if not run_dir.is_dir():
        raise ValueError(f"there is no run {name}")
    entry = runs.detail(board, name, lines=20, missing=_missing(board))
    command, state = entry.get("command"), entry.get("state")
    answer = {"run": name, "ready": False, "level": "none", "title": "", "proven": [], "not_checked": [],
              "problems": [], "counts": {}, "details": []}
    if command not in TIMED:
        answer["title"] = "This step makes no board to order: run Place or Route first."
        return answer
    if state == "running":
        answer.update({"level": "running", "title": "The run is still working: the answer comes when it ends."})
        return answer
    result = entry.get("result") or {}
    found_board = _result_board(run_dir)
    if found_board is None or not result.get("connections_total") and result.get("placed") is None:
        answer.update({"level": "not_ready", "title": "Not ready to order: this run left no board.",
                       "problems": [{"level": "stop", "text": "The run ended before it wrote a board.",
                                     "fix": "Run again.", "refs": [], "action": None}]})
        return answer
    proven, not_checked, found = [], [], []
    missing = list(result.get("missing_parts") or [])
    placed, to_place = result.get("placed"), result.get("to_place")
    total, open_count = result.get("connections_total"), result.get("connections_open")
    errors = result.get("drc_errors")
    unplaced = _unplaced(run_dir)
    # ---- parts
    if missing:
        names = ", ".join(missing)
        found.append({"level": "stop", "refs": missing,
                      "text": f"{names} {'is' if len(missing) == 1 else 'are'} in the schematic but not on the board.",
                      "fix": "Add it to pcbx's copy and run again, or update the board from the schematic in KiCad.",
                      "action": {"label": f"Add {names} and run again", "kind": "prepare", "args": {"refs": missing}}})
    if isinstance(placed, int) and isinstance(to_place, int):
        if placed < to_place:
            refs = unplaced
            found.append({"level": "stop", "refs": refs,
                          "text": f"{to_place - placed} of {to_place} parts {'was' if to_place - placed == 1 else 'were'} not placed"
                                  + (f": {_named(refs)}." if refs else "."),
                          "fix": "Run again with more time, or a larger outline.", "action": None})
        elif not missing:
            proven.append(f"Every part is placed ({placed} of {to_place}).")
    elif command == "route" and not missing:
        proven.append("Every part was already placed (route only).")
    # ---- connections
    if isinstance(total, int) and isinstance(open_count, int):
        if open_count > 0:
            found.append({"level": "stop", "refs": [],
                          "text": f"{open_count} of {total} connections are not routed.",
                          "fix": "Run again with more time, or route the rest in KiCad.", "action": None})
        else:
            proven.append(f"Every connection is routed ({total} of {total}).")
    # ---- KiCad's check
    if isinstance(errors, int):
        if errors > 0:
            kinds = drc_words(result.get("drc_errors_by_type") or {})
            found.append({"level": "stop", "refs": [],
                          "text": f"KiCad's design check found {_plural(errors, 'error')}" + (f" ({kinds})." if kinds else "."),
                          "fix": "Open the result in KiCad: Inspect > Design Rules Checker shows each one.",
                          "action": {"label": "Open in KiCad", "kind": "open", "args": {"what": "board"}}})
        else:
            proven.append("KiCad's design check: no errors.")
    else:
        not_checked.append("KiCad's design check did not run on this result.")
    # ---- the edge, read from the result board
    try:
        board_object = _load(found_board)
    except Exception as error:
        board_object = None
        not_checked.append(f"The result board could not be read for the edge check ({type(error).__name__}).")
    if board_object is not None and board_object.outline is not None:
        edge = _edge_problems(board_object, unplaced)
        found.extend(edge)
        if not edge:
            proven.append("Every part lies inside the board outline.")
        inside = connectors_inside(board_object)
        if inside:
            refs = [entry["ref"] for entry in inside]
            far = ", ".join(f"{entry['ref']} {entry['mm']:g} mm" for entry in inside[:8])
            found.append({"level": "info", "refs": refs,
                          "text": (f"Connector {refs[0]} is {inside[0]['mm']:g} mm from the nearest board edge." if len(refs) == 1
                                   else f"{len(refs)} connectors are not at a board edge ({far} from it)."),
                          "fix": "Cables usually leave a board at its edge: move a connector there in KiCad if it takes "
                                 "a cable (lock it and pcbx keeps it).",
                          "action": {"label": "Show on board", "kind": "show", "args": {"refs": refs}}})
    # ---- what pcbx did not know
    clearances = _clearances(run_dir)
    unknown = _unknown_voltages(run_dir)
    gap = (f"{clearances[0]:g} mm" if len(clearances) == 1 else f"{clearances[0]:g} to {clearances[-1]:g} mm") if clearances else "the project's clearance"
    if unknown:
        not_checked.append(f"Voltages: {_plural(unknown, 'net')} {'has' if unknown == 1 else 'have'} no known voltage, so "
                           f"pcbx kept {gap} between copper - enough for low voltages only.")
    voltage = _voltage_problem(high_voltage_nets(run_dir, board_object))
    if voltage:
        found.append(voltage)
    profile = _profile(run_dir)
    if profile:
        not_checked.append(f"Your fab's own limits: pcbx checked against its {profile.upper() if len(profile) <= 8 else profile} "
                           f"profile; compare it with your fab's capabilities.")
    note = _net_note(board)
    if note:
        found.append(note)
    not_checked.append("Silkscreen, assembly and the parts' values are not checked by pcbx.")
    # ---- the answer
    stops = [item for item in found if item["level"] == "stop"]
    warns = [item for item in found if item["level"] == "warn"]
    if entry.get("state") == "stopped" or result.get("stopped_by"):
        stops.insert(0, {"level": "stop", "refs": [], "text": "The run was stopped before it ended.", "fix": "Run again.",
                         "action": None})
        found.insert(0, stops[0])
    if stops:
        level, title = "not_ready", f"Not ready to order: {_plural(len(stops), 'problem')} to solve first."
    elif warns:
        level, title = "check", f"Nearly ready: check {_plural(len(warns), 'thing')} before you order."
    else:
        level, title = "ready", "Ready to order, as far as pcbx can check."
    order = {"stop": 0, "warn": 1, "info": 2}
    found.sort(key=lambda item: order.get(item["level"], 3))
    answer.update({"ready": level == "ready", "level": level, "title": title, "proven": proven,
                   "not_checked": not_checked, "problems": found,
                   "counts": {"placed": placed, "to_place": to_place, "missing": len(missing), "connections_total": total,
                              "connections_open": open_count, "drc_errors": errors},
                   "details": [f"result board: {found_board}", f"run folder: {run_dir}"]})
    return answer
