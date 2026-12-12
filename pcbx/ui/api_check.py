"""
pcbx.ui.api_check - the page's Checks panel (the owner's order no. 49, task A-810): the newest `pcbx check` of the
board as the panel shows it - KiCad's own check (errors by type, unconnected items by net, the parity with the
schematic), pcbx's engineering checks E1-E21 each passed / failed / not applicable with its failing items in words,
and the hard rules. A check run writes check.json into its folder (no run.json); pcbx.ui.runs lists it.

GET /api/ext/check[?name=<run>]   -> {"run": {name, state, started_at, seconds} | null, "running": {name, percent,
                                      seconds} | null, "stale": sentence | "", "kicad": {...}, "checks": [...],
                                      "hard_rules": [...], "gate": {...} | null, "totals", "complete", "missing"}
    checks: [{"id", "name", "critical", "state": passed | failed | not_applicable, "level": ok | warn | stop | info,
              "items", "failed", "note", "failing": [{"text", "item", "value", "limit", "unit", "note"}]}]
A check is started with the page's own POST /api/start {"command": "check"}; this GET names it under "running"
while it runs, and shows it once check.json stands.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import List, Optional

SHOWN_ITEMS = 60               # failing items a check lists in the panel (the whole list stays in check.json)
SHOWN_NETS = 40                # nets of KiCad's unconnected items the panel lists
SHOWN_PARITY = 60              # differences between board and schematic the panel lists
# ROUND UI-2 (A-825): why a check does not apply, where check.json gives no note - what the check looks for, as
# pcbx found it (P08: "19 of 20 not applicable, most with an empty 'What it found'")
NOT_APPLICABLE = {
    "ground under fast nets": "pcbx found no routed fast net",
    "fast nets on layers without a reference": "pcbx found no routed fast net",
    "parallel runs on adjacent signal layers": "the board has no two signal layers next to each other with tracks",
    "decoupling distance": "pcbx found no decoupling capacitor paired with a chip to measure",
    "crystal": "pcbx found no crystal",
    "sensitive parts away from noisy copper": "pcbx found no sensitive part beside noisy copper",
    "converter switch node and hot loop": "pcbx found no switching converter",
    "commutation loop": "pcbx found no half bridge",
    "Kelvin sense": "pcbx found no current-sense resistor",
    "track width for the current": "no track carries a known current yet",
    "vias for the current": "no via carries a known current yet",
    "ground pours on signal layers": "pcbx found no ground pour on a signal layer",
    "return via at a layer change": "no fast net changes layer",
    "route quality": "nothing is routed yet",
    "gate-drive parts at the FET": "pcbx found no gate driver",
    "signals across a ground split": "pcbx found no split in the ground",
}
# checks that measure copper: on a board without tracks they do not apply because nothing is routed yet
NEEDS_COPPER = ("ground under fast nets", "fast nets on layers without a reference", "parallel runs on adjacent signal "
                "layers", "track width for the current", "vias for the current", "return via at a layer change",
                "route quality", "signals across a ground split")


class CheckError(ValueError):
    """The check cannot be shown; the message says why."""


def _number(value) -> str:
    if isinstance(value, bool) or value is None:
        return "-" if value is None else ("yes" if value else "no")
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".") if abs(value) < 1000 else f"{value:.0f}"
    return str(value)


def item_text(item: dict) -> str:
    """A failing item in words: '/CLKREQ#: 3.15 mm, the limit 1.8 mm - routed 7.04 mm, 2 via ends'."""
    unit = f" {item['unit']}" if item.get("unit") else ""
    text = str(item.get("item") or "an item")
    if item.get("value") is not None:
        text += f": {_number(item['value'])}{unit}"
        if item.get("limit") is not None:
            text += f", the limit {_number(item['limit'])}{unit}"
    if item.get("note"):
        text += f" - {item['note']}"
    return text


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def summary_of(check: dict, routed: Optional[bool] = None) -> dict:
    """check.json as the panel shows it (see the module text)."""
    from .api_fab import DRC_WORDS
    kicad = check.get("kicad") or {}
    by_type = sorted((kicad.get("errors_by_type") or {}).items(), key=lambda entry: (-int(entry[1] or 0), entry[0]))
    by_net = sorted((kicad.get("unconnected_by_net") or {}).items(), key=lambda entry: (-int(entry[1] or 0), entry[0]))
    checks: List[dict] = []
    for entry in check.get("checks") or []:
        items = list(entry.get("items") or [])
        failing = [item for item in items if item.get("pass") is False]
        if not entry.get("applicable"):
            state, level = "not_applicable", "info"
        elif failing:
            state, level = "failed", "stop" if entry.get("critical") else "warn"
        else:
            state, level = "passed", "ok"
        note = entry.get("note") or ""
        if state == "not_applicable":
            reason = note.split(":", 1)[1].strip() if note.lower().startswith("not applicable:") else note
            if not reason and routed is False and (entry.get("name") or "") in NEEDS_COPPER:
                reason = "nothing is routed yet"
            reason = reason or NOT_APPLICABLE.get(entry.get("name") or "", "pcbx found nothing on this board that it looks at")
            found = f"Does not apply: {reason}."
        elif failing:
            found = f"{len(failing)} of {len(items)} failed" + (f" - {note}" if note else "") + "."
        else:
            found = f"All {len(items)} passed." if items else "Nothing to measure."
        checks.append({
            "id": entry.get("id"), "name": entry.get("name") or "", "critical": bool(entry.get("critical")),
            "state": state, "level": level, "items": len(items), "failed": len(failing),
            "note": note, "found": found, "details": [f"check {entry.get('id')}"] + ([note] if note else []),
            "failing": [{"text": item_text(item), "item": item.get("item"), "value": item.get("value"),
                         "limit": item.get("limit"), "unit": item.get("unit") or "", "note": item.get("note") or ""}
                        for item in failing[:SHOWN_ITEMS]],
            "more": max(0, len(failing) - SHOWN_ITEMS),
        })
    gate = check.get("gate")
    if isinstance(gate, dict):
        gate = {"ok": gate.get("ok"), "breaks": [{"rule": entry.get("rule"), "detail": entry.get("detail") or "",
                                                   "findings": entry.get("findings")}
                                                  for entry in gate.get("breaks") or []]}
    return {
        "kicad": {"errors": kicad.get("errors"), "unconnected": kicad.get("unconnected"), "parity": kicad.get("parity"),
                  "warnings": kicad.get("warnings"), "version": kicad.get("version") or "",
                  "errors_by_type": [{"type": kind, "count": count, "text": DRC_WORDS.get(kind, kind.replace("_", " "))}
                                     for kind, count in by_type],
                  "unconnected_by_net": [{"net": net, "count": count} for net, count in by_net[:SHOWN_NETS]],
                  "more_nets": max(0, len(by_net) - SHOWN_NETS),
                  "capped": bool((kicad.get("capped") or {}).get("unconnected"))},
        "checks": checks,
        "hard_rules": [{"id": rule.get("id"), "status": rule.get("status") or "", "detail": rule.get("detail") or ""}
                       for rule in check.get("hard_rules") or []],
        "gate": gate if isinstance(gate, dict) else None,
        "totals": check.get("totals") or {}, "complete": bool(check.get("complete")),
        "missing": list(check.get("checks_missing") or []), "generated": check.get("generated") or "",
        "seconds": check.get("seconds"), "board_sha256": check.get("board_sha256") or "",
    }


def verdict_of(answer: dict) -> dict:
    """ONE line for the top of the panel: ok / warn / stop with a plain title (rule 1: icon AND word on the page)."""
    kicad = answer.get("kicad") or {}
    checks = answer.get("checks") or []
    failed = [entry for entry in checks if entry["state"] == "failed"]
    critical = [entry for entry in failed if entry["critical"]]
    broken = [rule for rule in answer.get("hard_rules") or [] if rule.get("status") == "fail"]
    stops, warns = [], []
    if kicad.get("errors"):
        stops.append(f"KiCad's check found {kicad['errors']} error{'s' if kicad['errors'] != 1 else ''}")
    if critical:
        stops.append(f"{len(critical)} important check{'s' if len(critical) != 1 else ''} failed")
    if broken:
        stops.append(f"{len(broken)} hard rule{'s' if len(broken) != 1 else ''} broken")
    if kicad.get("unconnected"):
        warns.append(f"{kicad['unconnected']} connection{'s' if kicad['unconnected'] != 1 else ''} not made yet")
    if kicad.get("parity"):
        warns.append(f"{kicad['parity']} difference{'s' if kicad['parity'] != 1 else ''} from the schematic")
    if len(failed) > len(critical):
        warns.append(f"{len(failed) - len(critical)} check{'s' if len(failed) - len(critical) != 1 else ''} failed")
    if stops:
        return {"level": "stop", "word": "Problems", "title": "; ".join(stops + warns) + "."}
    if warns:
        return {"level": "warn", "word": "Check", "title": "; ".join(warns) + "."}
    return {"level": "ok", "word": "Clean", "title": "KiCad's check has no errors and every pcbx check that applies passed."}


def parity_items(board_path: Path) -> dict:
    """The differences between board and schematic as pcbx's health check lists them (P08: "no list behind 65")."""
    try:
        from . import facts
        found = facts.gather(board_path)
    except Exception:
        return {"items": [], "count": 0}
    lines = [f"{entry['ref']}{' (' + entry['value'] + ')' if entry.get('value') else ''} is in the schematic but not on "
             f"the board" for entry in found.get("missing") or []]
    lines += [f"{ref} is on the board but not in the schematic" for ref in found.get("extra") or []]
    card = next((item for item in found.get("items") or [] if item.get("id") == "nets"), None)
    lines += list((card or {}).get("items") or [])
    return {"items": lines[:SHOWN_PARITY], "count": len(lines), "more": max(0, len(lines) - SHOWN_PARITY)}


def get(board_path, query: dict) -> dict:
    """The newest check of the board - or the run named - with what runs now (see the module text)."""
    from . import runs
    board_path = Path(board_path)
    listed = [entry for entry in runs.listing(board_path, limit=200) if entry.get("command") == "check"]
    running = next((entry for entry in listed if entry.get("state") == "running"), None)
    name = (query.get("name") or [""])[0]
    chosen = None
    for entry in listed:
        if (entry["name"] == name if name else entry.get("state") != "running") and \
                (runs.out_root(board_path) / entry["name"] / "check.json").is_file():
            chosen = entry
            break
    if name and chosen is None:
        raise CheckError(f"the run {name!r} has no check.json")
    answer = {"run": None, "running": None, "stale": "", "runs": [{key: entry.get(key) for key in
                                                                    ("name", "state", "started_at", "seconds")}
                                                                   for entry in listed[:20]]}
    if running is not None:
        answer["running"] = {"name": running["name"], "seconds": running.get("seconds"),
                             "percent": (running.get("progress") or {}).get("percent")}
    if chosen is None:
        return answer
    check = json.loads((runs.out_root(board_path) / chosen["name"] / "check.json").read_text(encoding="utf-8"))
    routed = None
    try:
        from . import facts
        routed = bool((facts.gather(board_path).get("board") or {}).get("tracks"))
    except Exception:
        pass
    answer.update(summary_of(check, routed))
    answer["run"] = {key: chosen.get(key) for key in ("name", "state", "started_at", "seconds", "exit_code")}
    answer["verdict"] = verdict_of(answer)
    if (answer.get("kicad") or {}).get("parity"):
        listed = parity_items(board_path)
        answer["parity_items"] = listed
        if listed["count"] != answer["kicad"]["parity"]:
            listed["note"] = (f"pcbx's comparison lists {listed['count']}; KiCad counts {answer['kicad']['parity']} - "
                              f"KiCad also counts footprints that differ from their library.")
    try:
        if answer["board_sha256"] and board_path.is_file() and _sha256(board_path) != answer["board_sha256"]:
            answer["stale"] = (f"{board_path.name} was saved again after this check: what it says is of the board as "
                               f"it was then - run the check again")
    except OSError:
        pass
    return answer


def main(argv: Optional[list] = None) -> int:
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) not in (1, 2):
        print("usage: python -m pcbx.ui.api_check <board.kicad_pcb> [run name]", file=sys.stderr)
        return 2
    print(json.dumps(get(argv[0], {"name": argv[1:]}), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
