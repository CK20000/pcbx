"""K-501: the commutation loops (E8) of esc_rev1.place beside the human ones - 'whatever the result' (the accept text).

    python bench/verify/k501_e8.py [--run k501_all] [--row esc_rev1.place] [--out FILE.md]

Read-only. The human values are the E8 items of the reference (results/baseline/<row>/check.json: the reference is
its own limit); the run's values are the E8 items of the judge's check of the result board
(results/runs/<run>/<row>/out/check.json) - the same judge, the same definition: the nearest capacitor of each half
bridge, the loop area in mm2 and the copper path round the loop in mm. When the run has no judged board the section
says so and gives what the row left behind (exit code, placed parts, open connections).
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def e8_of(check):
    """half bridge -> {'area': item, 'path': item} from the E8 check of a check.json."""
    found, definition = {}, None
    for entry in (check or {}).get("checks", []):
        if entry.get("id") != "E8":
            continue
        definition = entry.get("definition")
        for item in entry.get("items", []):
            name = str(item.get("item"))
            bridge = name.split(" loop ")[0]
            kind = item.get("kind") or ("area" if name.endswith("area") else "path")
            found.setdefault(bridge, {})[kind] = item
    return found, definition


def main(argv):
    run = argv[argv.index("--run") + 1] if "--run" in argv else "k501_all"
    row = argv[argv.index("--row") + 1] if "--row" in argv else "esc_rev1.place"
    out = pathlib.Path(argv[argv.index("--out") + 1]) if "--out" in argv else None
    human, definition = e8_of(read(ROOT / "results" / "baseline" / row / "check.json"))
    row_dir = ROOT / "results" / "runs" / run / row
    record = read(row_dir / "row.json") or {}
    score = read(row_dir / "score.json") or {}
    check = read(row_dir / "out" / "check.json")
    result, _definition = e8_of(check)
    engine = record.get("engine") or {}
    engine_run = read(row_dir / "out" / "run.json") or {}
    placement = engine_run.get("placement") or {}
    lines = [f"## {row}: the commutation loops (E8) beside the human ones", ""]
    lines.append(f"The row in run `{run}`: exit code {record.get('exit_code')}, {record.get('seconds')} s of "
                 f"{record.get('time_limit_s')} s"
                 + (f"; {placement.get('placed')} of {placement.get('to_place')} parts placed, {placement.get('locked')} of "
                    f"{placement.get('blocks')} blocks locked" if placement else "")
                 + (f"; {engine.get('connections_open')} of {engine.get('connections_total')} connections open"
                    if engine.get("connections_total") is not None else "")
                 + (f"; score {score.get('score')}, routed {score.get('routed_pct')} %, {score.get('drc_errors')} DRC errors, "
                    f"hard rules broken {score.get('hard_rule_breaks')}" if score else "; NO SCORE")
                 + (f"; the gate: {'ok' if (engine.get('gate') or {}).get('ok') else 'refused'}" if engine.get("gate") else "") + ".")
    lines.append("")
    if definition:
        lines.append(f"Definition (the judge's): {definition}.")
        lines.append("")
    if not record:
        lines.append("**The row has not been run in this run.**")
    elif check is None:
        lines.append("**The run left no judged board for this row: its E8 values cannot be given.** The human values:")
    elif not result:
        lines.append("**The judge's check of the result has no E8 item** (the check did not apply or found no half bridge). "
                     "The human values:")
    lines.append("")
    lines.append("| Half bridge | Human: capacitor | Human: loop area mm2 | Human: path mm (supply / switch node / return) | "
                 "pcbx: capacitor | pcbx: loop area mm2 | pcbx: path mm (supply / switch node / return) | Area pcbx / human | "
                 "Path pcbx / human | E8 passes |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")

    def legs(item):
        parts = (item or {}).get("legs_mm") or {}
        if not parts:
            return "-"
        return " / ".join("no copper" if parts.get(name) is None else str(parts.get(name))
                          for name in ("supply", "switch node", "return"))

    def path_of(item):
        """The copper path round the loop as the judge gives it: a length, or 'no copper path' where a leg is open."""
        if not item:
            return "-"
        value = item.get("value")
        return ("NO COPPER PATH" if value is None else str(value)) + f" ({legs(item)})"

    def ratio(mine, theirs):
        try:
            return f"{float(mine) / float(theirs):.2f}"
        except (TypeError, ValueError, ZeroDivisionError):
            return "-"

    larger_area = smaller_area = longer_path = open_path = compared = 0
    for bridge in list(human) + [name for name in result if name not in human]:
        human_area, human_path = (human.get(bridge) or {}).get("area") or {}, (human.get(bridge) or {}).get("path") or {}
        mine_area, mine_path = (result.get(bridge) or {}).get("area") or {}, (result.get(bridge) or {}).get("path") or {}
        if mine_area and human_area:
            compared += 1
            if isinstance(mine_area.get("value"), (int, float)) and isinstance(human_area.get("value"), (int, float)):
                larger_area += 1 if mine_area["value"] > human_area["value"] else 0
                smaller_area += 1 if mine_area["value"] < human_area["value"] else 0
            if mine_path and mine_path.get("value") is None:
                open_path += 1
            elif isinstance(mine_path.get("value"), (int, float)) and isinstance(human_path.get("value"), (int, float)):
                longer_path += 1 if mine_path["value"] > human_path["value"] else 0
        verdict = "-"
        if mine_area or mine_path:
            verdict = (f"area {'yes' if mine_area.get('pass') else 'NO'}" if mine_area else "area -") + ", " + \
                      (f"path {'yes' if mine_path.get('pass') else 'NO'}" if mine_path else "path -")
        lines.append(f"| {bridge} | {human_area.get('capacitor', '-')} | {human_area.get('value', '-')} | "
                     f"{path_of(human_path)} | {mine_area.get('capacitor', '-')} | "
                     f"{mine_area.get('value', '-')} | {path_of(mine_path)} | {ratio(mine_area.get('value'), human_area.get('value'))} | "
                     f"{ratio(mine_path.get('value'), human_path.get('value'))} | {verdict} |")
    lines.append("")
    if compared:
        e8_score = (score.get("per_check") or {}).get("E8") or {}
        lines.append(f"Of {compared} half bridges the loop area is smaller than the human one on {smaller_area} and larger on "
                     f"{larger_area}; the copper path round the loop is NOT CLOSED on {open_path} (a leg of it - supply, switch "
                     f"node or return - has no copper: the nets are not routed through) and longer than the human one on "
                     f"{longer_path} of the others. E8 items passed: {e8_score.get('passed')} of {e8_score.get('total')} (the "
                     f"human reference: 12 of 12 - it is its own limit; an area passes up to the human value + 2 %, a path "
                     f"that is not closed fails).")
    text = "\n".join(lines) + "\n"
    if out:
        out.write_text(text, encoding="utf-8", newline="\n")
        print(f"written: {out}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
