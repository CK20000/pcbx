"""
pcbx.ui.values - the page's Values tab: every value pcbx calculates for this board, each with its reason - what
`pcbx params` says (the owner's order no. 49; task A-804).

    values.values(board_path, command="all") -> [{"name", "value", "unit", "why", "group",
                                                  "key", "scope", "what", "origin", "board", "shown", "owner", "floor"}]

`pcbx params <board> --short` runs as a process of its own (hidden; it prints its whole document on stdout, and the
page's server prints only its address there) and its records become rows:
    name    the key, with its scope where it has one: `route.track_width (net=GND, layer=F.Cu)`
    why     the record's reason; what: what the value is; origin: calculated | project | fab | owner | standard | assumed
    board   True for a value of THIS board (calculated from it, its project's rules, its factory, the owner's word);
            False for what holds for every board (the knowledge base, the named numbers of pcbx's code)
    shown   the value as a short text for a table cell
The board's own values come first, then the rest group by group. A warning of the command (a net without a current,
an owner's value the build does not take yet) is a row of the group "Notes" at the top, its text in `why`.

`command` narrows the list to what that run uses: `route` leaves out what only the placement reads; `check` and
`rules` keep the rules, the manufacturing minima and the board's tracks and vias; `place` and `all` keep everything.
The answer is kept until the board, its project, rules, schematic or the owner's file are saved again.

ROUND UI-2 (A-825; P08: "209 rows, 66 route.stub_width rows differ only by layer"; P09: "one row per net with the same
sentence"): values() gives the rows in a user's words - `name` is a plain label with where it holds ("Track width -
GND on F.Cu, B.Cu"), the registry key stays in `key` and `details`; rows of this board with the same value, origin
and kind are ONE row ("Clearance to other copper - 9 nets", the nets in `items`); `origin` says where a value comes
from in words ("your project", "a datasheet or standard"); a current says its source as Power does ("U1 AMS1117-3.3:
output rating 1 A"; the datasheet note in `details`); notes about pcbx's own code leave the Notes.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TIMEOUT_S = 600.0        # `pcbx params` reads the whole project (netlist through KiCad): ASSUMED upper bound
OWN = ("owner", "calculated", "project", "fab")     # the origins of a value that is THIS board's
NOTES = "Notes"
# the board's own groups in the order a designer reads them: the copper first, then what the run plans with it
GROUP_ORDER = ("Tracks and vias", "Manufacturing", "Currents", "Power regions", "Fan-out", "Length tuning", "Areas",
               "Routing in an area", "Search grid", "Nudge", "Hard rules", "Recovery: limits", "Recovery: recipes")
PLACEMENT_ONLY = ("area.", "nudge.", "grid.", "pref.placement", "pref.spacing", "code.place.", "code.area.",
                  "code.nudge", "code.congestion", "code.plugin.outline", "code.ui.prepare")
RULES_ONLY = ("fab.", "rules.", "route.", "hard.", "pref.manufacturing", "pref.net_classes", "pref.ipc2152",
              "pref.impedance", "code.rules", "code.designrules", "code.checker.")
FOR_COMMAND = {"route": ("leave", PLACEMENT_ONLY), "check": ("keep", RULES_ONLY), "rules": ("keep", RULES_ONLY)}
BESIDE = (".kicad_pro", ".kicad_dru", ".kicad_sch", ".pcbx.yaml")
CODE_NOTES = "pcbx's own code"
# the registry's keys a user reads most, in plain words (the rest: the first words of the record's `what`)
LABELS = {
    "route.clearance": "Clearance to other copper", "route.track_width": "Track width",
    "route.stub_width": "Track width at a pad", "route.layers": "Layers it may use", "route.via": "Via",
    "route.via_count": "Vias it may use", "route.via_diameter": "Via diameter", "route.via_drill": "Via drill",
    "zone.min_thickness": "Zone: thinnest copper", "zone.clearance": "Zone: clearance to other copper",
    "region.width": "Power region: width", "tune.leg_gap": "Length tuning: gap between meanders",
    "rules.current": "Current", "rules.temperature_rise": "Temperature rise allowed",
    "fab.clearance": "Fab: smallest gap between copper", "fab.copper_to_edge": "Fab: copper to the board edge",
    "fab.hole_to_copper": "Fab: hole to copper", "fab.hole_to_hole": "Fab: hole to hole", "fab.track": "Fab: narrowest track",
    "fab.track_nominal": "Fab: usual track", "fab.via_diameter": "Fab: smallest via", "fab.via_drill": "Fab: smallest via drill",
    "fab.via_in_pad": "Fab: via in a pad", "area.margin": "Area: margin",
}
ORIGIN_WORDS = {"calculated": "calculated", "project": "your project", "fab": "the fab's limits", "owner": "your values",
                "standard": "a datasheet or standard", "assumed": "assumed", "note": "note"}
_cache: Dict[str, Tuple[tuple, List[dict]]] = {}
_lock = threading.Lock()


class ValuesError(ValueError):
    """`pcbx params` gave no list; the message says what it said."""


def _stamp(board_path: Path) -> tuple:
    stamps = []
    for path in [board_path] + [board_path.with_name(board_path.stem + suffix) for suffix in BESIDE]:
        try:
            stamps.append((path.name, path.stat().st_mtime_ns, path.stat().st_size))
        except OSError:
            stamps.append((path.name, None, None))
    return tuple(stamps)


def params_document(board_path) -> dict:
    """`pcbx params <board> --short` -> its JSON document (pcbx.envelope). Raises ValuesError where it gives none."""
    argv = [sys.executable, "-m", "pcbx", "params", str(board_path), "--short"]
    try:
        done = subprocess.run(argv, cwd=str(ROOT), capture_output=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT_S,
                              creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired as error:
        raise ValuesError(f"`pcbx params` did not answer within {TIMEOUT_S:.0f} s") from error
    text = done.stdout.decode("utf-8", "replace").strip()
    try:
        document = json.loads(text)
    except ValueError:
        said = (done.stderr.decode("utf-8", "replace").strip().splitlines() or ["(nothing)"])[-1]
        raise ValuesError(f"`pcbx params` gave no list (exit code {done.returncode}): {said}") from None
    if not document.get("ok", False) or "parameters" not in (document.get("result") or {}):
        errors = "; ".join(str(entry.get("message", entry)) if isinstance(entry, dict) else str(entry)
                           for entry in document.get("errors") or []) or f"exit code {done.returncode}"
        raise ValuesError(f"`pcbx params` gave no list: {errors}")
    return document


def scope_text(scope: dict) -> str:
    return ", ".join(f"{word}={value}" for word, value in (scope or {}).items())


def shown(value, unit: str = "") -> str:
    """A value as a short text for a table cell."""
    if value is None:
        return "-"
    if isinstance(value, bool):
        text = "yes" if value else "no"
    elif isinstance(value, float):
        text = f"{value:.4g}"
    elif isinstance(value, (list, tuple)):
        text = ", ".join(shown(entry) for entry in value)
    elif isinstance(value, dict):
        text = ", ".join(f"{name}: {shown(entry)}" for name, entry in value.items())
    else:
        text = str(value)
    if unit and unit not in ("count", "text", "flag", "") and isinstance(value, (int, float)) and not isinstance(value, bool):
        text += f" {unit}"
    return text if len(text) <= 120 else text[:117] + "..."


def rows_of(document: dict) -> List[dict]:
    """The records of a params document as the page's rows (see the module text), the board's own first."""
    rows: List[dict] = []
    for warning in document.get("warnings") or []:
        rows.append({"name": "note", "value": None, "unit": "", "why": str(warning), "group": NOTES, "key": "",
                     "scope": "", "what": "what `pcbx params` says of this board", "origin": "note", "board": True,
                     "shown": "", "owner": None, "floor": None})
    for record in document["result"]["parameters"]:
        scope = scope_text(record.get("scope") or {})
        key = str(record.get("key") or "")
        rows.append({
            "name": f"{key} ({scope})" if scope else key, "value": record.get("value"),
            "unit": record.get("unit") or "", "why": record.get("reason") or "", "group": record.get("group") or "",
            "key": key, "scope": scope, "what": record.get("what") or "", "origin": record.get("origin") or "",
            "board": (record.get("origin") or "") in OWN, "shown": shown(record.get("value"), record.get("unit") or ""),
            "owner": record.get("owner"), "floor": record.get("floor"), "scope_map": dict(record.get("scope") or {}),
        })
    notes = [row for row in rows if row["group"] == NOTES]
    rest = [row for row in rows if row["group"] != NOTES]
    order = {group: index for index, group in enumerate(GROUP_ORDER)}
    rest.sort(key=lambda row: (not row["board"], row["group"].startswith(("Knowledge base", "Code")),
                               order.get(row["group"], len(order)), row["group"], row["key"], row["scope"]))
    return notes + rest


def label_of(row: dict) -> str:
    """A value's plain name: LABELS, else the first words of what it is, else its key's last word."""
    if row["key"] in LABELS:
        return LABELS[row["key"]]
    what = re.split(r"[:;(]| - ", row.get("what") or "")[0].strip()
    if what and len(what.split()) <= 9:
        return what[:1].upper() + what[1:]
    last = (row["key"] or "value").split(".")[-1].replace("_", " ")
    return last[:1].upper() + last[1:]


def where_of(scope: dict) -> str:
    """'GND on F.Cu', 'GND', 'on F.Cu', 'block U1' - where a value holds, in words."""
    scope = dict(scope or {})
    net, layer = scope.pop("net", None), scope.pop("layer", None)
    words = []
    if net and layer:
        words.append(f"{net} on {layer}")
    elif net:
        words.append(str(net))
    elif layer:
        words.append(f"on {layer}")
    words += [f"{name} {value}" for name, value in scope.items()]
    return ", ".join(words)


_FILE_NOTE = re.compile(r"\s*\(([^()]*\.(?:yaml|json|py|csv)\b[^()]*)\)")
# the swarm's and the rules' numbers (B-213, HR-OUT-01, D-208, V2-REGION-MARGIN, CASE-079 ...): Details only
_CODE_ID = re.compile(r"\b(?:HR-[A-Z]+-\d+|V2-[A-Z0-9-]+|CASE-\d+|[A-Z]{1,2}-\d{2,4})\b")


def _plain_why(why: str, current: bool = False) -> Tuple[str, List[str]]:
    """A reason without pcbx's file names (they go to details); a current's source as Power says it: 'U1 AMS1117-3.3:
    output rating 1 A'."""
    details = [note for note in _FILE_NOTE.findall(why or "")]
    text = _FILE_NOTE.sub("", why or "").strip()
    for found in re.findall(r";?\s*source:\s*\S+|\b[\w./-]+\.(?:yaml|json|py|csv)\b(?:\s*->\s*[\w.]+)?", text):
        details.append(found.strip(" ;"))
    text = re.sub(r";?\s*source:\s*\S+", "", text)
    text = re.sub(r"\b[\w./-]+\.(?:yaml|json|py|csv)\b(?:\s*->\s*[\w.]+)?", "pcbx's knowledge base", text)
    codes = _CODE_ID.findall(text)
    if codes:
        details.append("ids: " + ", ".join(dict.fromkeys(codes)))
        text = _CODE_ID.sub("", text)
        text = re.sub(r"\(\s*[,;/\s]*\)", "", text)               # what is left of "(B-213)" or "(V2-..., D-1)"
        text = re.sub(r"^\s*[,;:/\s]+", "", text)
        text = re.sub(r"\s{2,}", " ", text).strip()
    if current:
        text = re.sub(r"^(part|sum of loads|owner|assumed|net class):\s*", "", text)
    return text, details


_NO_CURRENT = re.compile(r"^(\d+) nets? (?:have|has) no current, so no width from IPC-2152 "
                         r"\(say it in `?currents:?`? of the user file\):\s*(.+)$")


def plain_note(text: str) -> str:
    """An engine note in a user's words (ROUND UI-3, the coordinator's wording); a note not known here stays as it is.
    '1 nets have no current, so no width from IPC-2152 (say it in `currents:` of the user file): GND' ->
    "1 net has no current: GND keeps the project's width (give its current in currents.yaml to size it)"."""
    found = _NO_CURRENT.match(str(text or "").strip())
    if not found:
        return str(text or "")
    count, nets = int(found.group(1)), found.group(2).strip()
    if count == 1:
        return f"1 net has no current: {nets} keeps the project's width (give its current in currents.yaml to size it)"
    return (f"{count} nets have no current: {nets} keep the project's width (give their currents in currents.yaml "
            f"to size them)")


def plain_rows(rows: List[dict]) -> List[dict]:
    """The rows in a user's words (see the module text): plain names, one row for the same value of many nets."""
    notes, code, own, rest = [], [], [], []
    bunches: Dict[tuple, List[dict]] = {}
    for row in rows:
        if row["group"] == NOTES:
            if str(row.get("why") or "").startswith("no record:"):
                code.append(dict(row, group=CODE_NOTES, board=False, name="a value of pcbx's code without a record",
                                 details=[row["why"]]))
            else:
                said = plain_note(row.get("why") or "")
                notes.append(dict(row, why=said, details=[] if said == row.get("why") else [str(row.get("why"))]))
            continue
        if not row["board"] and (row.get("scope_map") or {}).get("net"):
            row = dict(row, board=True)                   # a value of one of THIS board's nets is the board's own
        bunch = (row["board"], row["group"], row["key"], row["shown"], row["origin"])
        if row["key"] == "rules.current":                 # each rail's current with its source, as Power shows it
            bunch += (row["scope"],)
        if bunch not in bunches:
            bunches[bunch] = []
            own.append(bunch)
        bunches[bunch].append(row)
    plain = []
    for bunch in own:
        members = bunches[bunch]
        first = members[0]
        label = label_of(first)
        scopes = [member.get("scope_map") or {} for member in members]
        nets = sorted({str(scope["net"]) for scope in scopes if scope.get("net")})
        layers = sorted({str(scope["layer"]) for scope in scopes if scope.get("layer")})
        items = None
        if len(members) == 1:
            where = where_of(scopes[0])
            name = label + (f" - {where}" if where else "")
        elif len(nets) == 1:
            name = f"{label} - {nets[0]}" + (f" on {', '.join(layers)}" if layers else "")
        elif nets:
            name = f"{label} - {len(nets)} nets" + (f" on {', '.join(layers)}" if layers and len(layers) <= 3 else "")
            items = nets
        else:
            name = f"{label} - {len(members)} places"
            items = [where_of(scope) for scope in scopes]
        reasons = Counter(member["why"] for member in members)
        why = reasons.most_common(1)[0][0]
        details = [f"{first['key']}" + (f" ({', '.join(member['scope'] for member in members[:12])}"
                                         f"{' ...' if len(members) > 12 else ''})" if first["scope"] else "")]
        if len(reasons) > 1:
            details += [f"{where_of(member.get('scope_map') or {})}: {member['why']}" for member in members
                        if member["why"] != why][:30]
        why, more = _plain_why(why, current=first["key"] == "rules.current")
        details += more
        what = first["what"] + (f" - {', '.join(items)}" if items else "")
        plain.append(dict(first, name=name, why=why, what=what, items=items, count=len(members),
                          origin=ORIGIN_WORDS.get(first["origin"], first["origin"]), source_kind=first["origin"],
                          details=details))
    plain.sort(key=lambda row: not row["board"])          # stable: the board's own first, each part in its order
    return notes + plain + rest + code


def used_by(row: dict, command: str) -> bool:
    """Does a run of `command` use this value (see the module text)?"""
    how = FOR_COMMAND.get(command)
    if how is None or row["group"] == NOTES:
        return True
    kind, prefixes = how
    hit = row["key"].startswith(prefixes)
    return hit if kind == "keep" else not hit


def values(board_path, command: str = "all") -> List[dict]:
    """Every value pcbx calculates for the saved board, each with its reason, for `command` (see the module text)."""
    board_path = Path(board_path).resolve()
    stamp = _stamp(board_path)
    with _lock:
        cached = _cache.get(str(board_path))
    if cached is None or cached[0] != stamp:
        rows = rows_of(params_document(board_path))
        with _lock:
            _cache[str(board_path)] = (stamp, rows)
    else:
        rows = cached[1]
    return plain_rows([row for row in rows if used_by(row, command)])


def main(argv: Optional[list] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) not in (1, 2):
        print("usage: python -m pcbx.ui.values <board.kicad_pcb> [route|place|all|check|rules]", file=sys.stderr)
        return 2
    print(json.dumps(values(argv[0], argv[1] if len(argv) > 1 else "all"), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
