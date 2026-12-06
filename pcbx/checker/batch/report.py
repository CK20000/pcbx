"""
pcbx.checker.batch.report - the tables and reports of the benchmark (CHECKER-B).

    entries = load_baseline()                       score.json + check.json of every row of bench/manifest.json
    text = baseline_report(entries, ...)            results/baseline/REPORT.md  (task K-210, phase 2 of the task)
    text = run_table(summary, ...)                  one benchmark run beside the human reference (K-501)
    text = backend_table({backend: summary}, ...)   the same rows, one run per routing backend (K-301)
    name, why = recommend(backend_stats(...))       the default backend, from the numbers alone
    text = router_benchmark({backend: {"summary", "info"}}, rows, ...)     results/router_benchmark.md (K-301): the
                                                    runs' states, backend_table, the external backends alone
                                                    (external_alone(), K-300), rows measured twice (run_to_run())

Nothing is measured here. Every number is taken from a `score.json` / `summary.json` (bench/score.py, frozen) or
a `check.json` (pcbx check); what is missing is printed as "-" or said in words. The names of the numbers are those
of ACCEPTANCE.md section 4, the checks those of its section 6.
"""
from __future__ import annotations

import ast
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from ... import ROOT
from . import opens

# Names of the checks for people (ACCEPTANCE.md section 6). Weights and "critical" are read from bench/score.py.
CHECK_NAMES = {
    "E1": "Ground under fast nets", "E2": "Fast nets on layers without a reference",
    "E3": "Parallel runs on adjacent signal layers", "E4": "Decoupling distance", "E5": "Crystal",
    "E6": "Sensitive parts away from noisy copper", "E7": "Converter switch node and hot loop",
    "E8": "Commutation loop", "E9": "Kelvin sense", "E10": "Track width for the current",
    "E11": "Vias for the current", "E12": "Power rail in one piece", "E13": "Ground pours on signal layers",
    "E14": "Return via at a layer change", "E15": "Manufacturing", "E16": "Route quality",
    "E17": "Gate-drive parts at the FET", "E18": "Signals across a ground split",
    "E19": "Switching parts under the controller", "E20": "Bus length targets", "E21": "Escape (diagnostic)"}
CLOSE_SCORES = 0.5          # two backends within this many points of mean score count as equal (recommend())


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def relative(path) -> str:
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def manifest_rows(manifest=None) -> List[dict]:
    data = read_json(manifest or ROOT / "bench" / "manifest.json") or {}
    return data.get("rows", [])


def frozen_value(name: str, score_py=None):
    """A constant of the frozen bench/score.py (CHECKS, WEIGHTS ...), or None. Read from its source text: the
    judge's script is not imported here (it would bring its frozen copy of the foundation onto the import path)."""
    path = Path(score_py) if score_py else ROOT / "bench" / "score.py"
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == name
                                                for target in node.targets):
            try:
                return ast.literal_eval(node.value)
            except (ValueError, TypeError):
                return None
    return None


def frozen_checks(score_py=None) -> Dict[str, Tuple[int, bool]]:
    """{check id: (weight, critical)} as the frozen bench/score.py has them."""
    try:
        return {key: (int(value[0]), bool(value[1])) for key, value in (frozen_value("CHECKS", score_py) or {}).items()}
    except (ValueError, TypeError, IndexError):
        return {}


def frozen_weights(score_py=None) -> Dict[str, float]:
    """{"routed": 0.50, "drc": 0.15, "engineering": 0.20, "critical": 0.10, "vias": 0.05} - the weights of the row
    score as the frozen bench/score.py has them (ACCEPTANCE 7)."""
    try:
        return {str(key): float(value) for key, value in (frozen_value("WEIGHTS", score_py) or {}).items()}
    except (ValueError, TypeError):
        return {}


# --------------------------------------------------------------------------------------------- markdown
def fmt(value, digits: int = 2) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        text = f"{value:.{digits}f}"
        return text.rstrip("0").rstrip(".") if "." in text else text
    return str(value)


def cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def table(headers: List[str], rows: Iterable[Iterable], align: str = "") -> List[str]:
    """A markdown table; `align` has one letter per column, 'r' = right."""
    marks = (align + "l" * len(headers))[:len(headers)]
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "|".join("---:" if mark == "r" else "---" for mark in marks) + "|"]
    lines += ["| " + " | ".join(cell(value) for value in row) + " |" for row in rows]
    return lines


def by_type(counts: Optional[dict]) -> str:
    if not counts:
        return "-"
    return ", ".join(f"{kind} {count}" for kind, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0])))


# --------------------------------------------------------------------------------------------- what the judge wrote
def load_baseline(baseline_dir=None, rows: Optional[List[dict]] = None) -> List[dict]:
    """[{"row": manifest entry, "score": score.json or None, "check": check.json or None, "gate": gate.json or None}]
    in manifest order. gate.json: the verdict of the hard-rule gate on the human original judged as a run from the
    route input of its board (`bench/run_benchmark.py human-gate`)."""
    baseline_dir = Path(baseline_dir or ROOT / "results" / "baseline")
    rows = manifest_rows() if rows is None else rows
    return [{"row": row, "score": read_json(baseline_dir / row["id"] / "score.json"),
             "check": read_json(baseline_dir / row["id"] / "check.json"),
             "gate": read_json(baseline_dir / row["id"] / "gate.json")} for row in rows]


def check_counts(check: Optional[dict]) -> Dict[str, dict]:
    """{check id: {"passed", "total", "applicable", "name"}} - counted as bench/score.py counts a check.json:
    a check that is not applicable has no items, an item passes only with `"pass": true`."""
    counts: Dict[str, dict] = {}
    for entry in (check or {}).get("checks", []):
        check_id = entry.get("id")
        if not check_id:
            continue
        items = entry.get("items", []) if entry.get("applicable", True) else []
        counts[check_id] = {"passed": sum(1 for item in items if item.get("pass") is True), "total": len(items),
                            "applicable": len(items) > 0,
                            "name": entry.get("name") or CHECK_NAMES.get(check_id, "")}
    return counts


def failed_items(check: Optional[dict]) -> List[dict]:
    """Every item of a check.json that did not pass: {"check", "name", "item", "value", "limit", "unit", "note"}."""
    failed = []
    for entry in (check or {}).get("checks", []):
        if not entry.get("applicable", True):
            continue
        for item in entry.get("items", []):
            if item.get("pass") is not True:
                failed.append({"check": entry.get("id"),
                               "name": entry.get("name") or CHECK_NAMES.get(entry.get("id"), ""),
                               "item": item.get("item"), "value": item.get("value"), "limit": item.get("limit"),
                               "unit": item.get("unit"), "note": item.get("note") or ""})
    return failed


def check_digest(check: Optional[dict]) -> str:
    """The same for two check.json files that judge the same items with the same results."""
    if not check:
        return ""
    content = [(entry.get("id"), entry.get("applicable", True),
                [(item.get("item"), item.get("value"), item.get("limit"), item.get("pass"))
                 for item in entry.get("items", [])]) for entry in check.get("checks", [])]
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def check_sort_key(check_id: str):
    digits = "".join(character for character in str(check_id) if character.isdigit())
    return (int(digits) if digits else 999, str(check_id))


def incomplete(check: Optional[dict]) -> List[str]:
    """The checks the checker did not have yet when it wrote this check.json (`"complete": false`); [] when it was
    complete or does not say. A baseline judged by an incomplete checker is not the reference of a later result."""
    if not check or check.get("complete") is not False:
        return []
    return sorted((str(check_id) for check_id in check.get("checks_missing") or ["?"]), key=check_sort_key)


# --------------------------------------------------------------------------------------------- the human baseline
def _critical(score: Optional[dict]) -> str:
    if not score or not score.get("check_present"):
        return "-"
    if not score.get("critical_total"):
        return "none applies"
    return f"{score.get('critical_passed')}/{score.get('critical_total')}"


def _engineering(score: Optional[dict]) -> str:
    if not score or not score.get("check_present"):
        return "-"
    if score.get("engineering_score") is None:
        return "no check applies"
    return fmt(score.get("engineering_score"))


def baseline_summary_lines(entries: List[dict]) -> List[str]:
    scored = [entry for entry in entries if entry["score"]]
    routed_rows = [entry for entry in scored if entry["row"].get("human_has_routing")]
    lines = [f"- Rows: {len(entries)} ({sum(1 for e in entries if e['row']['stage'] == 'route')} `route`, "
             f"{sum(1 for e in entries if e['row']['stage'] == 'place')} `place`) of "
             f"{len({e['row']['board'] for e in entries})} boards; with `score.json`: {len(scored)}; "
             f"with `check.json`: {sum(1 for e in entries if e['check'])}."]
    if scored:
        mean = sum(entry["score"]["score"] for entry in scored) / len(entries)
        lines.append(f"- **Human total** (mean of the score S over all {len(entries)} rows; a row without a "
                     f"score counts 0): **{mean:.3f}**."
                     + (f" Over the {len(routed_rows)} rows whose original is routed: "
                        f"{sum(e['score']['score'] for e in routed_rows) / len(routed_rows):.3f}." if routed_rows else ""))
        lines.append(f"- 100 % routed: {sum(1 for e in scored if e['score'].get('routed_pct') == 100.0)} rows; "
                     f"0 scored DRC errors: {sum(1 for e in scored if e['score'].get('drc_errors') == 0)} rows; "
                     f"both: {sum(1 for e in scored if e['score'].get('routed_pct') == 100.0 and e['score'].get('drc_errors') == 0)} rows.")
    without = sorted({entry["row"]["board"] for entry in entries if not entry["check"]})
    if without:
        lines.append(f"- **No engineering checks yet** for {len(without)} boards (no `check.json`: the judge inputs of the "
                     f"board or the checker are missing): {', '.join(without)}. Their score S has E = 0 and C = 0 "
                     f"(ACCEPTANCE 7), so 70.0 is the highest a row can show here.")
    partial = [entry for entry in entries if incomplete(entry["check"])]
    if partial:
        missing = sorted({check_id for entry in partial for check_id in incomplete(entry["check"])}, key=check_sort_key)
        lines.append(f"- **Judged by an incomplete checker**: the `check.json` of {len(partial)} rows says "
                     f"`\"complete\": false` (checks not yet in the checker: {', '.join(missing)}). These rows must be "
                     f"judged again when the checker is complete, before any result is compared with them.")
    return lines


def baseline_overview(entries: List[dict]) -> List[str]:
    rows = []
    for entry in entries:
        row, score = entry["row"], entry["score"]
        if not score:
            rows.append([f"`{row['id']}`", row["tier"], row["copper_layers"], "-", "-", "-", "-", "-", "-", "-",
                         "NOT JUDGED"])
            continue
        rows.append([f"`{row['id']}`", row["tier"], row["copper_layers"], fmt(score.get("routed_pct")),
                     score.get("unconnected"), score.get("drc_errors"), score.get("vias"), fmt(score.get("track_mm"), 1),
                     _critical(score), _engineering(score), fmt(score.get("score"), 3)])
    return table(["Row", "Tier", "Layers", "Routed %", "Unconnected", "DRC errors", "Vias", "Track mm",
                  "Critical-net checks", "Engineering score", "Score S"], rows, "lrrrrrrrrrr")


def _board_numbers(entries: List[dict]) -> List[str]:
    """The numbers of ACCEPTANCE 4 for the rows of one board, one column per row."""
    headers = ["Number (ACCEPTANCE 4)"] + [f"`{entry['row']['id']}`" for entry in entries]
    scores = [entry["score"] or {} for entry in entries]

    def line(name, values):
        return [name] + list(values)

    rows = [
        line("Unconnected", (fmt(s.get("unconnected")) for s in scores)),
        line("Routed %", (fmt(s.get("routed_pct")) for s in scores)),
        line("Placed %", (fmt(s.get("placed_pct")) if e["row"]["stage"] == "place" else "-"
                          for e, s in zip(entries, scores))),
        line("DRC errors (scored types, above the inherent ones)", (fmt(s.get("drc_errors")) for s in scores)),
        line("- by type", (by_type(s.get("drc_errors_by_type")) for s in scores)),
        line("- inherent errors of the benchmark input", (by_type(e["row"].get("inherent_errors")) for e in entries)),
        line("- errors of types that are not scored", (by_type(s.get("drc_errors_not_scored")) for s in scores)),
        line("Schematic parity findings", (fmt(s.get("parity")) for s in scores)),
        line("Vias", (fmt(s.get("vias")) for s in scores)),
        line("Track length mm", (fmt(s.get("track_mm"), 1) for s in scores)),
        line("Critical-net checks passed", (_critical(e["score"]) for e in entries)),
        line("Engineering score", (_engineering(e["score"]) for e in entries)),
        line("Run time", ("- (human)" for _ in entries)),
        line("Hard rules broken, judged as a run from the route input (section 7; not scored)",
             (gate_word(e.get("gate")) for e in entries)),
        line("Invalid (ACCEPTANCE 3)", ("; ".join(s.get("invalid") or []) or "no" if s else "-" for s in scores)),
        line("**Score S**", (f"**{fmt(s.get('score'), 3)}**" if s else "NOT JUDGED" for s in scores)),
    ]
    return table(headers, rows, "l" + "r" * len(entries))


def _checks_of(check: dict, weights: Dict[str, Tuple[int, bool]]) -> List[str]:
    counts = check_counts(check)
    rows = []
    for check_id in sorted(counts, key=check_sort_key):
        entry = counts[check_id]
        weight, critical = weights.get(check_id, (None, None))
        rows.append([check_id, entry["name"], fmt(weight), fmt(critical),
                     entry["total"] if entry["applicable"] else "not applicable",
                     entry["passed"] if entry["applicable"] else "-",
                     entry["total"] - entry["passed"] if entry["applicable"] else "-"])
    return table(["Check", "What", "Weight", "Critical", "Items", "Passed", "Failed"], rows, "llrlrrr")


def _failed_table(failed: List[dict]) -> List[str]:
    rows = [[item["check"], item["item"], fmt(item["value"], 3), fmt(item["limit"], 3), item["unit"] or "",
             item["note"]] for item in sorted(failed, key=lambda item: (check_sort_key(item["check"]), str(item["item"])))]
    return table(["Check", "Item", "Value", "Limit", "Unit", "Note"], rows, "llrrll")


def baseline_board_section(board: str, entries: List[dict], weights: Dict[str, Tuple[int, bool]],
                           note: str = "") -> List[str]:
    first = entries[0]["row"]
    lines = [f"### {board}" + (f" - {note}" if note else ""), "",
             f"`{first.get('reference')}` (SHA-256 `{str(first.get('reference_sha256'))[:16]}...`): "
             f"{first.get('copper_layers')} copper layers, {first.get('footprints')} parts, {first.get('nets')} nets, "
             f"{first.get('connections_total')} connections"
             + ("" if first.get("human_has_routing") else "; **the original has no routing**") + ".", ""]
    lines += _board_numbers(entries) + [""]
    groups: Dict[str, List[dict]] = {}
    for entry in entries:
        groups.setdefault(check_digest(entry["check"]), []).append(entry)
    for digest, members in groups.items():
        names = ", ".join(f"`{entry['row']['id']}`" for entry in members)
        if not digest:
            lines += [f"Engineering checks of {names}: **not judged** - no `check.json`.", ""]
            continue
        check = members[0]["check"]
        lines += [f"Engineering checks of {names}"
                  + (" (the same items and results for these rows)" if len(members) > 1 else "") + ":", ""]
        if incomplete(check):
            lines += [f"**The checker was not complete when this was judged** - missing: {', '.join(incomplete(check))}.", ""]
        lines += _checks_of(check, weights) + [""]
        failed = failed_items(check)
        if failed:
            lines += [f"Failed items ({len(failed)}):", ""] + _failed_table(failed) + [""]
        else:
            lines += ["Failed items: none.", ""]
        for key in ("findings", "planes"):                      # what the checker reports beside the items
            value = check.get(key)
            if value:
                text = json.dumps(value, ensure_ascii=False)
                lines += [f"`{key}` of the check.json: {text if len(text) <= 1200 else text[:1200] + ' ...'}", ""]
    return lines


def baseline_failures_by_check(entries: List[dict], weights: Dict[str, Tuple[int, bool]]) -> List[str]:
    """Per check: on how many boards it applies, the items and the failures - one check.json per board (its
    `route` row when there is one)."""
    per_board: Dict[str, dict] = {}
    for entry in entries:
        if entry["check"] and (entry["row"]["board"] not in per_board or entry["row"]["stage"] == "route"):
            per_board[entry["row"]["board"]] = entry["check"]
    totals: Dict[str, dict] = {}
    for board, check in per_board.items():
        for check_id, count in check_counts(check).items():
            if not count["applicable"]:
                continue
            total = totals.setdefault(check_id, {"boards": 0, "items": 0, "failed": 0, "where": []})
            total["boards"] += 1
            total["items"] += count["total"]
            failed = count["total"] - count["passed"]
            total["failed"] += failed
            if failed:
                total["where"].append(f"{board} {failed}")
    if not totals:
        return ["No `check.json` yet: nothing to count.", ""]
    rows = []
    for check_id in sorted(totals, key=check_sort_key):
        total = totals[check_id]
        weight, critical = weights.get(check_id, (None, None))
        rows.append([check_id, CHECK_NAMES.get(check_id, ""), fmt(weight), fmt(critical), total["boards"], total["items"],
                     total["failed"], ", ".join(total["where"]) or "-"])
    return table(["Check", "What", "Weight", "Critical", "Boards it applies to", "Items", "Failed", "Failed on"],
                 rows, "llrlrrrl") + [""]


def judge_inputs_table(entries: List[dict], judge_dir=None) -> List[str]:
    judge_dir = Path(judge_dir or ROOT / "results" / "judge")
    rows, seen = [], set()
    for entry in entries:
        board = entry["row"]["board"]
        if board in seen:
            continue
        seen.add(board)
        check = entry["check"] or {}
        inputs = check.get("judge_inputs") or {}
        planes = read_json(judge_dir / board / "planes.json") or {}
        layers = planes.get("plane_layers")
        rows.append([board, str(inputs.get("classes_sha256") or "-")[:16], str(inputs.get("currents_sha256") or "-")[:16],
                     ", ".join(layers) if layers else ("none" if layers == [] else "-"),
                     check.get("checker_version") or "-", (check.get("kicad") or {}).get("version") or
                     (entry["score"] or {}).get("kicad_version") or "-"])
    return table(["Board", "classes.json SHA-256", "currents.json SHA-256", "Ground plane layers (planes.json)",
                  "Checker", "KiCad"], rows) + [""]


# --------------------------------------------------------------------------------------------- the human original as a run
def gate_word(gate: Optional[dict]) -> str:
    """One cell for the verdict of the hard-rule gate on a human original (gate.json): the rules it names as
    broken, 'none', or '-' when the board was not judged that way."""
    if not gate:
        return "- (not judged as a run)"
    broken = [str(rule) for rule in gate.get("broken") or []]
    not_judged = [str(entry.get("rule")) for entry in gate.get("not_judged") or [] if isinstance(entry, dict)]
    if gate.get("ok") and not broken:
        text = "none"
    else:
        text = ", ".join(broken) if broken else "gate not ok, no rule named"
    if not_judged:
        text += "; not judged: " + ", ".join(not_judged)
    return text


def _rule_status(gate: dict, rule_id: str) -> str:
    for rule in gate.get("hard_rules") or []:
        if rule.get("id") == rule_id:
            return str(rule.get("status") or "-")
    return "-"


def _region_count(count) -> str:
    """A cell of the literal-rule numbers of one region: the gate writes {"vias": n, "tracks": m} (or one number)."""
    if isinstance(count, dict):
        vias, tracks = count.get("vias") or 0, count.get("tracks") or 0
        return f"{vias} vias" + (f" + {tracks} tracks" if tracks else "")
    return fmt(count)


def baseline_gate_section(entries: List[dict]) -> List[str]:
    """Section 7 of results/baseline/REPORT.md: every human original judged AS A RUN from the frozen route input of
    its board by the hard-rule gate that judges pcbx (ACCEPTANCE_NOTES N-023d), and - once, for comparison - what
    the rule HR-SI-08 as written before the owner's decision would have said (N-023e). From gate.json; nothing is
    computed here. One line per board: the verdict is the same for its route row and its place row."""
    boards: List[Tuple[str, dict]] = []
    seen = set()
    for entry in sorted(entries, key=lambda item: item["row"]["stage"] != "route"):      # the route row's file first
        board = entry["row"]["board"]
        if board in seen or not entry.get("gate"):
            continue
        seen.add(board)
        boards.append((board, entry["gate"]))
    order = []
    for entry in entries:
        if entry["row"]["board"] not in order:
            order.append(entry["row"]["board"])
    boards.sort(key=lambda pair: order.index(pair[0]))
    missing = [board for board in order if board not in seen]
    if not boards:
        return ["Not judged yet. `python bench/run_benchmark.py human-gate` judges every human original as a run from "
                "the route input of its board (`pcbx check <original> --before <route input>`) and writes "
                "`results/baseline/<row>/gate.json`; it needs the gate of task K-215.", ""]
    lines = ["The designer's board of every benchmark board, judged as if it were the result of a run that started "
             "from the board's frozen `route` input: `pcbx check <human original> --before <route input>` with the "
             "judge inputs of the board - the same gate, the same rules and the same blame as for a result of pcbx "
             "(the owner's condition of 2026-12-01: \"the same rule judges the human boards\", `ACCEPTANCE_NOTES.md` "
             "N-023d). Everything the designer routed is 'new copper' of that run. The verdict is not part of any "
             "score: the frozen score of the human reference is section 1. Files: `results/baseline/<row>/gate.json`, "
             "the whole judgement in `gate_check.json` beside the route row.", ""]
    passed = [board for board, gate in boards if gate.get("ok")]
    lines += [f"- Judged: {len(boards)} of {len(order)} boards" + (f" (not judged: {', '.join(missing)})" if missing else "")
              + f". The gate passes {len(passed)}: {', '.join(passed) or 'none'}.", ""]
    rows = []
    for board, gate in boards:
        changes = gate.get("changes") or {}
        through = gate.get("vias_through_zones") or {}
        cuts = gate.get("zone_cuts") or {}
        necks = gate.get("region_necks") or {}
        planes = gate.get("ground_planes") or {}
        rows.append([board, "ok" if gate.get("ok") else "NOT OK", ", ".join(gate.get("broken") or []) or "-",
                     fmt(gate.get("rules_applicable")),
                     ", ".join(str(entry.get("rule")) for entry in gate.get("not_judged") or []) or "-",
                     fmt(gate.get("inherited_total")), f"{fmt(changes.get('tracks'))} / {fmt(changes.get('vias'))}",
                     _rule_status(gate, "HR-SI-08"),
                     fmt(sum(int(count or 0) for count in through.values())) if through else "-",
                     f"{fmt(cuts.get('cut'))} of {fmt(cuts.get('zones_compared'))}" if cuts else "-",
                     fmt(necks.get("broken")) if necks else "-",
                     ", ".join(planes.get("lost") or []) or ("none" if planes else "-"),
                     str(gate.get("time") or "-")[:16]])
    lines += table(["Board", "Gate", "Hard rules broken", "Rules that apply", "Not judged", "Inherited findings",
                    "Copper the gate found laid (tracks / vias)", "HR-SI-08", "Vias of other nets through supply zones",
                    "Supply zones cut (N-023f)", "Necks broken (N-023b)", "Ground plane layers lost (N-023g)",
                    "Judged"], rows, "lllrlrllrlrll") + [""]
    detail = []
    for board, gate in boards:
        for entry in gate.get("breaks") or []:
            detail.append([board, str(entry.get("rule") or "-"), fmt(entry.get("findings")),
                           str(entry.get("detail") or "")[:420]])
    if detail:
        lines += ["What the gate names, break by break (the first 420 characters of its text):", ""]
        lines += table(["Board", "Rule", "Findings", "What the gate says"], detail, "llrl") + [""]
    literal_rows = []
    for board, gate in boards:
        literal = gate.get("literal_rule")
        if not literal:
            continue
        regions = literal.get("by_region") or {}
        literal_rows.append([board, fmt(literal.get("vias")), fmt(literal.get("tracks")),
                             "; ".join(f"{region} {_region_count(count)}" for region, count in regions.items())[:400]
                             or "-",
                             fmt(literal.get("areas_changed")), fmt(literal.get("would_refuse"))])
    lines += ["**The literal rule, once, for comparison** (`ACCEPTANCE_NOTES.md` N-023e): HR-SI-08 as it was written "
              "before the owner's decision of 2026-12-01 - no via or track of another net on or beside the fill of a "
              "supply region, the filled area of a region unchanged to 0.01 mm2. The numbers are reported by the gate "
              "and decide nothing.", ""]
    if literal_rows:
        lines += table(["Board", "Vias of other nets on or beside a region", "Tracks", "By region",
                        "Regions whose filled area changed", "The literal rule would have refused the board"],
                       literal_rows, "lrrlrl") + [""]
    else:
        lines += ["The gate that judged these boards did not report the literal-rule numbers.", ""]
    return lines


def baseline_report(entries: List[dict], findings: str = "", others: str = "", notes: Optional[Dict[str, str]] = None,
                    generated: Optional[str] = None, judge_dir=None) -> str:
    """results/baseline/REPORT.md: the checker on all existing boards (task K-210).

    `findings`: the hand-written section "findings against the owner's notes" (markdown), `others`: the section about
    the owner's boards that are in no benchmark row, `notes`: {board: one line about the board} (boards/registry.json)."""
    weights = frozen_checks()
    notes = notes or {}
    lines = ["# Human baseline - the checker on all existing boards", "",
             f"Generated {generated or now()} by `python -m pcbx.checker.batch baseline-report` (CHECKER-B) from "
             "`results/baseline/<row>/score.json` - the human original of every benchmark row judged by the frozen "
             "`bench/score.py human` (KiCad fills the zones and runs its DRC with schematic parity) - and "
             "`results/baseline/<row>/check.json` (`pcbx check` with the judge inputs of `results/judge/<board>/`). "
             "Nothing in this file is computed here: a number that is missing is printed as `-`.", "",
             "The `route` row and the `place` row of a board judge the same board file, the designer's original; they "
             "differ where the two benchmark inputs differ (the inherent errors that are subtracted).", ""]
    without_check = sum(1 for entry in entries if not entry["check"])
    if without_check:
        lines += [f"**Status: {'PRELIMINARY - the numbers of KiCad only' if without_check == len(entries) else 'PARTIAL'}.** "
                  f"{without_check} of {len(entries)} rows have no `check.json` yet (the engineering checks need the "
                  "complete checker and the judge inputs of the board). The baseline is complete only when every row "
                  "has one; until then the scores below are without the engineering part (E) and the critical-net "
                  "part (C).", ""]
    lines += ["## 1. Summary", ""]
    lines += baseline_summary_lines(entries) + [""]
    lines += baseline_overview(entries) + [""]
    lines += ["## 2. Per board", ""]
    order: List[str] = []
    for entry in entries:
        if entry["row"]["board"] not in order:
            order.append(entry["row"]["board"])
    for board in order:
        lines += baseline_board_section(board, [e for e in entries if e["row"]["board"] == board], weights,
                                        notes.get(board, ""))
    lines += ["## 3. Failed items per check, over all boards", ""]
    lines += baseline_failures_by_check(entries, weights)
    lines += ["## 4. Findings against the owner's notes", "", findings.strip() or
              "Nothing written yet: this section is filled when the engineering checks have run on every board.", ""]
    lines += ["## 5. Judge inputs and versions", ""]
    lines += judge_inputs_table(entries, judge_dir)
    lines += ["## 6. Boards of the owner that are in no benchmark row", "", others.strip() or "Not judged yet.", ""]
    lines += ["## 7. The human originals judged by the hard-rule gate, as a run from their route input", ""]
    lines += baseline_gate_section(entries)
    return "\n".join(lines).rstrip() + "\n"


# --------------------------------------------------------------------------------------------- the cap of KiCad's lists
CAP_NOTE = (f"KiCad's DRC report is cut off (CASE-048, ACCEPTANCE_NOTES N-018): it lists at most {opens.CAP_OPEN} "
            f"unconnected items and {opens.CAP_CLEARANCE} clearance violations, and at most {opens.CAP_TYPE} violations "
            "of any other type. The frozen score counts the list. 'at least N' marks a count at that cap; the number "
            "of open connections from KiCad's own connectivity (after KiCad's fill) is shown beside it and is NOT "
            "scored. Routed % of such a row reads too low for a partly routed result, never too high.")


def cap_info(score_path) -> Optional[dict]:
    """What a table has to say about the cap of KiCad's lists for one judged board, from its score.json, the
    open_true.json beside it (`python -m pcbx.checker.batch open-count`) and - where the board was checked - the
    check.json of the judge (`kicad.capped`, `kicad.unconnected_counted`): {"unconnected_full", "open_true": the
    count of KiCad's connectivity, else the judge's count from the copper (then "open_true_from" says so), else None,
    "errors_at_cap": [types]}. None: nothing at a cap."""
    score = read_json(score_path)
    if not score:
        return None
    folder = Path(score_path).parent
    judged = ((read_json(folder / "out" / "check.json") or read_json(folder / "check.json") or {}).get("kicad") or {})
    capped = judged.get("capped") or {}
    full = opens.is_capped(score) or bool(capped.get("unconnected"))
    kinds = sorted(set(opens.errors_capped(score)) | set(capped.get("types") or []))
    if not full and not kinds:
        return None
    true = opens.read_true_opens(score_path) if full else None
    info = {"unconnected_full": full, "open_true": (true or {}).get("open"), "errors_at_cap": kinds}
    if full and info["open_true"] is None and isinstance(judged.get("unconnected_counted"), (int, float)):
        info["open_true"] = judged["unconnected_counted"]
        info["open_true_from"] = "the judge's count from the copper"
    return info


def run_caps(run_dir, rows: Iterable[str]) -> Dict[str, dict]:
    """{row id: cap_info} of the rows of a run folder whose lists are at a cap."""
    found = {}
    for row_id in rows:
        info = cap_info(Path(run_dir) / row_id / "score.json")
        if info:
            found[row_id] = info
    return found


def open_cell(value, cap: Optional[dict]) -> str:
    """The unconnected count of a row for a table. Without `cap` a count at the cap is still marked."""
    if value is None:
        return "-"
    full = bool(cap and cap.get("unconnected_full")) or (not cap and isinstance(value, (int, float))
                                                         and value >= opens.CAP_OPEN)
    if not full:
        return fmt(value)
    true = (cap or {}).get("open_true")
    source = (cap or {}).get("open_true_from") or "KiCad's connectivity"
    return f"at least {fmt(value)} " + (f"({source}: {true}, not scored)" if true is not None
                                        else "(the list is full)")


def error_cell(value, cap: Optional[dict]) -> str:
    """The DRC error count of a row for a table: 'at least N' when one of its types is at the cap of its list."""
    if value is None:
        return "-"
    return ("at least " if cap and cap.get("errors_at_cap") else "") + fmt(value)


def cap_lines(caps: Dict[str, dict], title: str = "") -> List[str]:
    """The note under a table that has rows at a cap: the rule, then the rows with their numbers."""
    if not caps:
        return []
    parts = []
    for name, info in sorted(caps.items()):
        text = f"`{name}`"
        if info.get("unconnected_full"):
            source = info.get("open_true_from") or "KiCad's connectivity"
            text += (f": the list of unconnected items is full; {source} counts {info['open_true']}"
                     if info.get("open_true") is not None else
                     ": the list of unconnected items is full; KiCad's connectivity was not asked")
        if info.get("errors_at_cap"):
            text += ("; " if info.get("unconnected_full") else ": ") + "error types at their cap: " + ", ".join(
                info["errors_at_cap"])
        parts.append(text)
    return [(f"{title} " if title else "") + CAP_NOTE + " At a cap: " + "; ".join(parts) + ".", ""]


def total_cap_lines(columns: Dict[str, Dict[str, dict]], rows: Iterable[str], totals: Optional[Dict[str, object]],
                    input_opens: Optional[Dict[str, dict]] = None,
                    caps: Optional[Dict[str, Dict[str, dict]]] = None) -> List[str]:
    """The note for the rows whose DENOMINATOR is at the cap of KiCad's list (ACCEPTANCE_NOTES N-018): the frozen
    score divides the unconnected items of a result by `connections_total` of the manifest - the unconnected items
    KiCad's DRC lists on the unrouted input, at most 499 - so a board with more connections than that reads a
    routed % that is too low in every column. One paragraph per such row: the count of KiCad's connectivity on the
    input, and per column what the result closes of it (not scored).
    `columns`: {column name: {row id: summary row}}; `totals`: {row id: connections_total of the manifest};
    `input_opens`: {row id: {"open": count}} of opens.input_opens(); `caps`: {column: {row id: cap_info}}."""
    lines: List[str] = []
    for row_id in rows:
        total = (totals or {}).get(row_id)
        if not isinstance(total, (int, float)) or total < opens.CAP_OPEN:
            continue
        true_total = ((input_opens or {}).get(row_id) or {}).get("open")
        text = (f"**`{row_id}`: the routed % of this row reads too low in every column.** The frozen score divides "
                f"the unconnected items of a result by the unconnected items KiCad's DRC lists on the unrouted input "
                f"(`connections_total` of the manifest: {fmt(total)}), and that list is cut off at {opens.CAP_OPEN} "
                f"(CASE-048, ACCEPTANCE_NOTES N-018). ")
        if not isinstance(true_total, (int, float)):
            lines += [text + "How many connections the input really has was not counted (`python -m "
                      "pcbx.checker.batch input-opens`); the score S of the row carries the low number, for every "
                      "backend alike.", ""]
            continue
        parts = []
        for name, by_row in columns.items():
            row = by_row.get(row_id)
            if row is None or row.get("missing") or not isinstance(row.get("unconnected"), (int, float)):
                parts.append(f"`{name}` no result")
                continue
            cap = ((caps or {}).get(name) or {}).get(row_id) or {}
            still_open = row["unconnected"]
            if still_open >= opens.CAP_OPEN or cap.get("unconnected_full"):
                if not isinstance(cap.get("open_true"), (int, float)):
                    parts.append(f"`{name}` at least {fmt(still_open)} open (the list of the result is full and its "
                                 f"board was not counted)")
                    continue
                still_open = cap["open_true"]
            closed = max(0, true_total - still_open)
            parts.append(f"`{name}` {fmt(still_open)} open, {fmt(closed)} of {fmt(true_total)} closed "
                         f"({fmt(round(100.0 * closed / true_total, 2))} % against {fmt(row.get('routed_pct'))} % "
                         f"in the table)")
        lines += [text + f"KiCad's own connectivity counts {fmt(true_total)} missing connections on that input after "
                  f"KiCad's fill. Measured against that count (a result whose own list is below the cap is counted "
                  f"by that list, which is then complete) - NOT scored, the score S keeps the number of the list, "
                  f"for every backend alike: " + "; ".join(parts) + ".", ""]
    return lines


# --------------------------------------------------------------------------------------------- external routers alone
def _external_row(row_id: str, score: Optional[dict], record: Optional[dict], human: Optional[dict]) -> dict:
    """One (backend, row) in the form `backend_stats` and the tables read."""
    entry = {"row": row_id, "human": None if not human else {
        "score": human.get("score"), "routed_pct": human.get("routed_pct"), "drc_errors": human.get("drc_errors"),
        "vias": human.get("vias"), "eng_score": human.get("engineering_score"), "unconnected": human.get("unconnected")}}
    if not score:
        entry.update({"missing": True, "score": 0.0, "time_s": (record or {}).get("seconds")})
        return entry
    entry.update({"missing": False, "score": score.get("score"), "routed_pct": score.get("routed_pct"),
                  "unconnected": score.get("unconnected"), "drc_errors": score.get("drc_errors"),
                  "drc_errors_by_type": score.get("drc_errors_by_type") or {}, "vias": score.get("vias"),
                  "track_mm": score.get("track_mm"), "eng_score": None, "time_s": (record or {}).get("seconds"),
                  "invalid": score.get("invalid") or [], "over_time": bool((record or {}).get("over_budget")),
                  "hard_rule_breaks": None})
    return entry


def _numbers(entry: Optional[dict], with_time: bool = True) -> str:
    if not entry or entry.get("missing"):
        return "no board"
    cap = entry.get("cap")
    text = " / ".join([fmt(entry.get("routed_pct")), open_cell(entry.get("unconnected"), cap),
                       error_cell(entry.get("drc_errors"), cap), fmt(entry.get("vias"))]
                      + ([fmt(entry.get("time_s"), 0)] if with_time else []))
    return text + (" **INVALID**" if entry.get("invalid") else "")


def _gate_text(result: dict) -> str:
    """The verdict of a backend's adoption gate in one cell: rounds, what it took off, the first reason."""
    adoption = result.get("adoption")
    if not isinstance(adoption, dict):
        return str(adoption or "")[:100]
    counts = adoption.get("opens") or []

    def listed(count) -> str:                               # the gate counts KiCad's list too: at the cap, "at least"
        return f"at least {count}" if isinstance(count, (int, float)) and count >= opens.CAP_OPEN else str(count)

    text = (f"open {listed(counts[0])} -> {listed(counts[1])}; " if len(counts) == 2 else "") \
        + f"{adoption.get('rounds')} rounds"
    if adoption.get("stripped_items"):
        text += f", {adoption['stripped_items']} new items taken off"
    breaks = adoption.get("first_breaks") or []
    return text + (f": {breaks[0]}" if breaks else "")


def _external_load(run_dir: Path, names: List[str], wanted: List[str], humans: Dict[str, Optional[dict]]):
    """What a run of the external routers left for the given backends and rows: (adopted, raw, records, caps) -
    {backend: {row: entry}} each; caps: {"<backend> <row>[ (raw)]": cap_info}."""
    adopted: Dict[str, Dict[str, dict]] = {}
    raw: Dict[str, Dict[str, dict]] = {}
    records: Dict[str, Dict[str, dict]] = {}
    caps: Dict[str, dict] = {}                                    # "<backend> <row>": the lists that are at a cap
    for name in names:
        adopted[name], raw[name], records[name] = {}, {}, {}
        for row_id in wanted:
            folder = run_dir / name / row_id
            record = read_json(folder / "row.json")
            if record is None:
                continue                                          # not run (yet)
            records[name][row_id] = record
            adopted[name][row_id] = _external_row(row_id, read_json(folder / "score.json"), record, humans.get(row_id))
            adopted[name][row_id]["cap"] = cap_info(folder / "score.json")
            if adopted[name][row_id]["cap"]:
                caps[f"{name} {row_id}"] = adopted[name][row_id]["cap"]
            raw_score = read_json(folder / "raw" / "score.json")
            if raw_score:
                raw[name][row_id] = _external_row(row_id, raw_score, record, humans.get(row_id))
                raw[name][row_id]["cap"] = cap_info(folder / "raw" / "score.json")
                if raw[name][row_id]["cap"]:
                    caps[f"{name} {row_id} (raw)"] = raw[name][row_id]["cap"]
    return adopted, raw, records, caps


def _state_text(info: dict) -> str:
    """Which code a run of the external routers measured, in a few words: when, the two hashes."""
    prints = info.get("fingerprint") or {}
    return (f"run `{info.get('run_id')}`, {info.get('started')} to {info.get('finished') or 'NOT FINISHED'}, engine "
            f"`{str((prints.get('engine') or {}).get('sha256'))[:12]}`, backends and their programs "
            f"`{str((info.get('backends_fingerprint') or {}).get('sha256'))[:12]}`")


def external_table(run_dir, baseline_dir=None, manifest=None, later=None, first_title: str = "",
                   later_title: str = "") -> str:
    """results/router_benchmark_external.md (task K-300): the external routers ALONE on the route rows, each through
    its `run()` and its adoption gate, judged by the frozen bench/score.py without a check.json. PRELIMINARY - the
    acceptance run of the routing stage is `pcbx route --backend` (K-301).

    `later`: the folder of a second run that ran SOME rows again from a later state of the code (a ruling changed
    what the adoption gate may take off). Its numbers are the ones every section uses for those rows; the numbers
    of the first run stay in a section of their own, `first_title` / `later_title` naming the two states.
    A later run made by `bench/external_routers.py regate` (run.json `regated_from`) ran NO router: the raw boards
    of the first run went through the gate of the later state. Then the two runs are two GATES on the same routing:
    only the calls that left a raw board are taken from the later run (a row it merely kept is the first run's),
    and section 6 compares the gates per backend and per row."""
    run_dir = Path(run_dir)
    baseline_dir = Path(baseline_dir or ROOT / "results" / "baseline")
    info = read_json(run_dir / "run.json") or {}
    rows = {row["id"]: row for row in manifest_rows(manifest)}
    wanted = [row_id for row_id in info.get("rows") or [] if row_id in rows]
    described = {entry["name"]: entry for entry in info.get("backends") or []}
    names = [name for name in info.get("run_backends") or [] if described.get(name, {}).get("available")]
    humans = {row_id: read_json(baseline_dir / row_id / "score.json") for row_id in wanted}
    adopted, raw, records, caps = _external_load(run_dir, names, wanted, humans)
    # rows that a later run measured again: its numbers take their place, the earlier ones are kept aside
    again: Dict[str, Dict[str, dict]] = {}                        # {backend: {row: the adopted entry of the FIRST run}}
    again_raw: Dict[str, Dict[str, dict]] = {}
    later_info: dict = {}
    first_adopted = {name: dict(adopted[name]) for name in names}        # the first run alone, for the comparison
    first_records = {name: dict(records[name]) for name in names}
    regated = False
    if later is not None:
        later = Path(later)
        later_info = read_json(later / "run.json") or {}
        regated = bool(later_info.get("regated_from"))
        later_rows = [row_id for row_id in later_info.get("rows") or [] if row_id in wanted]
        new_adopted, new_raw, new_records, new_caps = _external_load(later, names, later_rows, humans)
        for name in names:
            for row_id, record in new_records.get(name, {}).items():
                if regated and not record.get("regated"):
                    continue                                      # kept as it was: no raw board, nothing judged again
                if row_id in adopted[name]:
                    again.setdefault(name, {})[row_id] = adopted[name][row_id]
                if row_id in raw[name]:
                    again_raw.setdefault(name, {})[row_id] = raw[name].pop(row_id)
                records[name][row_id] = record
                adopted[name][row_id] = new_adopted[name][row_id]
                if row_id in new_raw[name]:
                    raw[name][row_id] = new_raw[name][row_id]
                for key in (f"{name} {row_id}", f"{name} {row_id} (raw)"):
                    caps.pop(key, None)
                    if key in new_caps:
                        caps[key] = new_caps[key]
    summaries = {name: {"rows": [adopted[name].get(row_id) or {"row": row_id, "missing": True, "score": 0.0}
                                 for row_id in wanted]} for name in names}
    stats = backend_stats(summaries, wanted)
    state = info.get("state") or {}
    prints = info.get("fingerprint") or {}
    given = info.get("options") or {}
    plan_text = ("the engine's derived layer plan of the row - `pcbx.layerplan.plan(project, "
                 "pcbx.classify.classify_nets(project))`, made once per row outside every budget and handed to every "
                 "backend alike (with no plan the routers lay tracks into the planes and the gate takes them off again)"
                 if given.get("layer_plan") == "engine" else f"`{json.dumps(given.get('layer_plan'))[:200]}`")
    per_backend = (given.get("rules") or {}).get("backend_options") or {}
    options_text = ("; ".join(f"`{name}`: {json.dumps(values)}" for name, values in sorted(per_backend.items()))
                    or "none")
    lines = ["# External routers alone on the route rows of the benchmark - PRELIMINARY", "",
             f"Run `{info.get('run_id')}` ({info.get('started')} to {info.get('finished') or 'NOT FINISHED'}), written "
             f"{now()} by `python -m pcbx.checker.batch external-table` (CHECKER-B, task K-300).", "",
             "**What this is.** Every external routing backend of pcbx that can run on this PC, called alone through "
             "the contract of `swarm/INTERFACES.md` section 7 - `backends.load(NAME).run(board, out, nets=None, "
             "protected=[], rules, layer_plan, time_limit_s, log)` - on a copy of the frozen `route` input of each "
             "row (the human placement, every track and via removed). What is at `out` has passed the backend's own "
             "adoption gate (copper that breaks a rule is taken off net by net); it is judged by the frozen "
             "`bench/score.py`: KiCad fills the zones, runs its DRC with schematic parity, and counts.", "",
             "**What this is not.** Not the acceptance run of the routing stage: that is `pcbx route --backend NAME` "
             "with the classifier, the rules engine and the critical-net router in front (task K-301). No `check.json` "
             "exists yet, so the engineering part and the critical-net part of the score are 0 for every backend "
             "alike - compare routed %, DRC errors and vias; the score S is given only as the frozen script prints it.",
             "",
             f"**Same conditions for every backend.** Budget per row: min(time limit of the row, "
             f"{fmt(info.get('budget_s'), 0)} s) as `time_limit_s`; the process is ended 60 s after it. Rows side by "
             f"side: {info.get('jobs')}. `nets` = None (every net), `protected` = []; `layer_plan` = {plan_text}; `rules` "
             f"holds only the options of each backend (widths and clearances come from the project and rules files "
             f"beside the board): {options_text}. State: "
             + (f"a snapshot of `pcbx/` ({state.get('files')} files) taken at the start" if state.get("snapshot")
                else "the working tree")
             + f"; engine fingerprint `{str((prints.get('engine') or {}).get('sha256'))[:12]}`.", "",
             ]
    if info.get("load"):                              # run.json "load": what else the PC did while the run was going
        lines += [f"**Load on the PC - every time and every result here was measured under it.** {info['load']}", ""]
    again_rows = sorted({row_id for values in again.values() for row_id in values}, key=wanted.index)
    calls_again = sum(len(values) for values in again.values())
    calls_first = sum(len(values) for values in first_records.values())
    if later is not None and regated:
        gate_time = later_info.get("gate_time_s")
        lines += [f"**Two gates on the same routing.** No router was run a second time. {calls_again} of the "
                  f"{calls_first} calls of the first run kept the board as the router returned it (raw); these boards "
                  "went through the adoption gate of a later state of the code, and what that gate adopted was judged "
                  "by the same frozen script. A call without a raw board (the router did not come back, could not "
                  "take the row, or handed no board out) keeps the result of the first run. "
                  f"First: {_state_text(info)}" + (f" - {first_title}" if first_title else "") + ". "
                  f"Later: {_state_text(later_info)}" + (f" - {later_title}" if later_title else "") + ". "
                  "The later gate had for each board "
                  + (f"{fmt(gate_time, 0)} s" if gate_time else "what the first call had left of its budget (the budget "
                     "less the router's own seconds, 60 s at least)")
                  + "; the seconds of a result marked \u2020 are the router's seconds of the first run plus the seconds "
                  "of the later gate. Sections 1 to 5 use the later gate for the calls marked \u2020 and the first run "
                  "for the others; section 6 puts the two gates side by side. BOTH REST ON THE ROUTING OF THE FIRST "
                  "RUN: a difference between them is a difference of the gates alone, and which router is better is "
                  "not decided by either.", ""]
        if later_info.get("load"):
            lines += [f"**Load on the PC while the later gate ran.** {later_info['load']}", ""]
    elif later is not None:
        lines += [f"**Two states of the code.** {len(again_rows)} rows were run again for every backend from a later "
                  f"state: {', '.join(f'`{row_id}`' for row_id in again_rows) or 'none yet'}. "
                  f"First: {_state_text(info)}" + (f" - {first_title}" if first_title else "") + ". "
                  f"Later: {_state_text(later_info)}" + (f" - {later_title}" if later_title else "") + ". "
                  "Sections 1 to 5 use the later numbers for these rows (marked \u2020) and the first run for all "
                  "others; section 6 shows both sets side by side.", ""]
    lines += ["## 1. The backends", ""]
    body = []
    for name, entry in described.items():
        if name not in names:
            body.append([name, entry.get("license") or "-",
                         ("yes, but not run in this run" if entry.get("available") else "no: " + str(entry.get("why"))[:160]),
                         str(entry.get("why"))[:120] if entry.get("available") else "-"] + ["-"] * 12)
            continue
        done = records[name]
        stat = stats[name]
        with_board = [row for row in adopted[name].values() if not row.get("missing")]
        mean_routed = sum(row.get("routed_pct") or 0.0 for row in adopted[name].values()) / len(wanted) if wanted else 0.0
        body.append([name, entry.get("license") or "-", "yes", str(entry.get("why"))[:120],
                     f"{len(done)} of {len(wanted)}", len(with_board),
                     sum(1 for r in done.values() if str(r.get("adopted") or "").startswith("nothing")),
                     stat["routed_100"], stat["drc_0"], stat["clean"], f"{mean_routed:.1f}", stat["unconnected"],
                     stat["drc_errors"], stat["vias"], fmt(sum(r.get("seconds") or 0.0 for r in done.values()), 0),
                     sum(1 for r in done.values() if r.get("ended_at_limit"))])
    lines += table(["Backend", "Licence", "Available here", "What it is", "Rows run", "With a board to judge",
                    "of these: nothing adopted (= input)", "100 % routed",
                    "0 DRC errors", "100 % and 0 errors, valid, in time", "Mean routed % (no board = 0)",
                    "Unconnected, summed", "DRC errors, summed", "Vias, summed", "Time s, summed",
                    "Ended at the limit + 60 s"], body, "llllrrrrrrrrrrr") + [""]
    lines += ["## 2. Per row: the adopted results beside the human reference", "",
              "Human: routed % / unconnected / DRC errors / vias of the designer's board. Backend: routed % / "
              "unconnected / DRC errors above the inherent ones of the input / vias / seconds of the whole call. "
              "\"= input\": the call came back without an adopted result - its gate rejected the candidate, or it did "
              "not route (section 4 says which) - so the board is the input: what its planes connect by themselves.", ""]
    body = []
    for row_id in wanted:
        human = humans.get(row_id) or {}
        line = [f"`{row_id}`", rows[row_id].get("connections_total"), rows[row_id].get("copper_layers"),
                " / ".join([fmt(human.get("routed_pct")), fmt(human.get("unconnected")), fmt(human.get("drc_errors")),
                            fmt(human.get("vias"))]) if human else "-"]
        for name in names:
            record = records[name].get(row_id)
            if record is None:
                line.append("not run")
                continue
            rejected = str(record.get("adopted") or "").startswith("nothing")
            line.append(_numbers(adopted[name].get(row_id)) + (" (= input)" if rejected else "")
                        + (" \u2020" if row_id in again.get(name, {}) else ""))
        body.append(line)
    lines += table(["Row", "Connections", "Layers", "Human"] + names, body, "lrr") + [""]
    if again_rows:
        lines += [("\u2020 the raw board of the first run through the later gate" if regated else "\u2020 from the later run")
                  + (f" ({later_title})" if later_title else "") + ".", ""]
    lines += cap_lines(caps)
    lines += ["## 3. Raw against adopted: what the adoption gate took off", ""]
    lines += ["Adopted = the board at `out`, after the backend's gate took off the copper that broke a rule (KiCad "
              "fills and checks the candidate; no new DRC error, no lost net, locked copper identical, rails in one "
              "piece). Raw = the board as the router returned it, judged by the same frozen script - shown where the "
              "backend hands that board out. Routed % / unconnected / DRC errors / vias. \"Gate\": open connections "
              "before -> after the call, rounds of the gate, new items taken off, its first reason.", ""]
    for name in names:
        body = []
        for row_id in wanted:
            if row_id not in records[name]:
                continue
            result = records[name][row_id].get("result") or {}
            body.append([f"`{row_id}`", _numbers(raw[name].get(row_id), False) if row_id in raw[name] else "not handed out",
                         _numbers(adopted[name].get(row_id), False), result.get("routed_nets", "-"),
                         result.get("failed_nets", "-"), result.get("stripped_nets", "-"), _gate_text(result)[:220]])
        lines += [f"### {name}", ""] + table(["Row", "Raw", "Adopted", "Nets routed", "Nets still open",
                                             "Nets stripped by the gate", "Gate"], body, "lllrrrl") + [""]
    lines += ["## 4. Rows a backend could not take, or where nothing was adopted", ""]
    body = []
    for name in names:
        for row_id in wanted:
            record = records[name].get(row_id)
            rejected = str((record or {}).get("adopted") or "").startswith("nothing")
            if record is None or (record.get("scored") and not rejected):
                continue
            result = record.get("result") or {}
            why = (result.get("error") or "; ".join(result.get("notes") or []) or
                   ("ended at the budget + 60 s" if record.get("ended_at_limit") else f"exit code {record.get('exit_code')}"))
            if record.get("ended_at_limit") and record.get("alive_at_limit"):
                why += f" (still running: {', '.join(record['alive_at_limit'][:4])})"
            body.append([name, f"`{row_id}`", "nothing adopted: the board is the input" if rejected else "no board",
                         str(why)[:300]])
    lines += (table(["Backend", "Row", "What", "Why"], body) if body else ["None."]) + [""]
    chosen, why = recommend({name: dict(stat, counted=None) for name, stat in stats.items()})
    lines += ["## 5. What follows - and what does not", "",
              f"By the rule fixed for K-301 (highest mean score over the rows; within {CLOSE_SCORES} points: fewer DRC "
              f"errors, then less run time) the numbers above point to **{chosen or 'no backend'}**: {why}. Mean score "
              "S per backend (no board = 0; E = C = 0 for all): "
              + ", ".join(f"{name} {stats[name]['mean_score']:.3f}" for name in names) + ".", "",
              "This is a PRELIMINARY indication for the choice of the default backend. It says nothing about the "
              "critical nets, the layer plan or the engineering checks: those belong to `pcbx route` and to K-301.", ""]
    if later is not None and regated:
        lines += ["## 6. The two gates on the same routing", "",
                  f"First gate = {first_title or 'the first run'} ({_state_text(info)}). Later gate = "
                  f"{later_title or 'the later run'} ({_state_text(later_info)}). Every number is \"first gate -> later "
                  "gate\", over all rows of the table; a call without a raw board has the same result on both sides.", ""]

        def side(adopted_of: Dict[str, Dict[str, dict]], records_of: Dict[str, Dict[str, dict]]) -> Dict[str, dict]:
            summaries_of = {name: {"rows": [adopted_of[name].get(row_id) or {"row": row_id, "missing": True, "score": 0.0}
                                            for row_id in wanted]} for name in names}
            numbers = backend_stats(summaries_of, wanted)
            for name in names:
                done = records_of[name].values()
                numbers[name].update(
                    mean_routed=(sum(row.get("routed_pct") or 0.0 for row in adopted_of[name].values()) / len(wanted)
                                 if wanted else 0.0),
                    nothing=sum(1 for record in done if str(record.get("adopted") or "").startswith("nothing")),
                    stripped=sum(int((record.get("result") or {}).get("stripped_nets") or 0) for record in done))
            return numbers

        one, two = side(first_adopted, first_records), side(adopted, records)

        def both(name: str, key: str, digits: int = 2) -> str:
            return f"{fmt(one[name][key], digits)} -> {fmt(two[name][key], digits)}"

        body = []
        for name in names:
            gate_s = sum(float(record.get("seconds_gate") or 0.0) for record in records[name].values()
                         if record.get("regated"))
            body.append([name, f"{len(again.get(name, {}))} of {len(first_records[name])}", both(name, "mean_routed", 1),
                         both(name, "routed_100"), both(name, "drc_0"), both(name, "clean"), both(name, "unconnected"),
                         both(name, "drc_errors"), both(name, "vias"), both(name, "nothing"), both(name, "stripped"),
                         both(name, "mean_score", 3), fmt(gate_s, 0)])
        lines += table(["Backend", "Calls with a raw board (through the later gate)", "Mean routed % (no board = 0)",
                        "100 % routed", "0 DRC errors", "100 % and 0 errors, valid, in time", "Unconnected, summed",
                        "DRC errors, summed", "Vias, summed", "Nothing adopted (= input)",
                        "Nets stripped by the gate, summed", "Mean score S", "Seconds of the later gate, summed"],
                       body, "llrrrrrrrrrrr") + [""]
        lines += ["Per call that had a raw board. Adopted: routed % / unconnected / DRC errors / vias / seconds; raw (the "
                  "same board for both gates): routed % / unconnected / DRC errors / vias. \"Gate s / left\": the "
                  "seconds the later gate took, and what the first call had left of its budget when its router came "
                  "back (budget less the router's seconds) - a gate that took longer would not have fitted that call. "
                  "\"Gate\": what the later gate did.", ""]
        body = []
        too_long = 0
        for row_id in again_rows:
            for name in names:
                if row_id not in again.get(name, {}):
                    continue
                first_raw = again_raw.get(name, {}).get(row_id)
                record = records[name][row_id]
                result = record.get("result") or {}
                took = float(record.get("seconds_gate") or 0.0)
                left = float(record.get("budget_s") or 0.0) - float(record.get("seconds_router") or 0.0)
                too_long += took > left
                body.append([f"`{row_id}`", name, _numbers(again[name][row_id]), _numbers(adopted[name].get(row_id)),
                             _numbers(first_raw, False) if first_raw else
                             (_numbers(raw[name].get(row_id), False) if row_id in raw[name] else "not judged"),
                             f"{fmt(took, 0)} / {fmt(left, 0)}" + (" **longer**" if took > left else ""),
                             _gate_text(result)[:200] or "; ".join(result.get("notes") or [])[:200] or "-"])
        lines += (table(["Row", "Backend", "Adopted, first gate", "Adopted, later gate", "Raw", "Gate s / left", "Gate"],
                        body)
                  if body else ["No raw board went through the later gate yet."]) + [""]
        if body:
            lines += [f"{too_long} of the {len(body)} later gates took longer than the first call had left of its "
                      "budget (measured on the PC as it was loaded then).", ""]
    elif later is not None:
        lines += ["## 6. The rows that were run twice: both sets of numbers", "",
                  f"First = {first_title or 'the first run'} ({_state_text(info)}). Later = "
                  f"{later_title or 'the later run'} ({_state_text(later_info)}). Adopted results: routed % / "
                  "unconnected / DRC errors / vias / seconds; raw (where the backend hands the board out): routed % / "
                  "unconnected / DRC errors / vias.", ""]
        body = []
        for row_id in again_rows:
            for name in names:
                if row_id not in again.get(name, {}):
                    continue
                first_raw = again_raw.get(name, {}).get(row_id)
                body.append([f"`{row_id}`", name, _numbers(again[name][row_id]), _numbers(adopted[name].get(row_id)),
                             _numbers(first_raw, False) if first_raw else "not handed out",
                             _numbers(raw[name].get(row_id), False) if row_id in raw[name] else "not handed out"])
        lines += (table(["Row", "Backend", "Adopted, first", "Adopted, later", "Raw, first", "Raw, later"], body)
                  if body else ["No row has been run twice yet."]) + [""]
    return "\n".join(lines).rstrip() + "\n"


# --------------------------------------------------------------------------------------------- a benchmark run
def _flags(row: dict, rules: Optional[Iterable[str]] = None) -> str:
    """What a reader must not miss about a row. A result with a broken hard rule is one the judge of the benchmark
    refuses (coordinator's ruling D-190: it keeps the score of the frozen script and is marked). `rules`: the ids
    of the broken rules where the caller read them from the row's check.json."""
    flags = []
    if row.get("missing"):
        flags.append("NO RESULT")
    if row.get("invalid") and not row.get("missing"):
        flags.append("INVALID: " + str(row["invalid"][0])[:60])
    if row.get("over_time"):
        flags.append("over the time limit")
    if row.get("hard_rule_breaks"):
        named = ", ".join(str(rule) for rule in rules or [])
        flags.append("REFUSED BY A HARD RULE (" + (named or f"{row['hard_rule_breaks']} broken") + ")")
    return "; ".join(flags)


def _pair(value, human, digits: int = 2) -> str:
    """A number of the run with the human one in brackets."""
    return f"{fmt(value, digits)} ({fmt(human, digits)})"


def run_table(summary: dict, title: str = "", rows: Optional[Iterable[str]] = None, limits: Optional[Dict[str, float]] = None,
              reasons: Optional[Dict[str, str]] = None, caps: Optional[Dict[str, dict]] = None) -> str:
    """One benchmark run, per row beside the human reference (in brackets). `rows`: row ids to show (default all),
    `limits`: {row id: time limit s}, `reasons`: {row id: why there is no score} from the runner's run.json,
    `caps`: {row id: cap_info} of the rows at a cap of KiCad's lists (default: what the runner put into the
    summary under run.caps)."""
    wanted = set(rows) if rows is not None else None
    chosen = [row for row in summary.get("rows", []) if wanted is None or row.get("row") in wanted]
    limits, reasons = limits or {}, reasons or {}
    if caps is None:
        caps = (summary.get("run") or {}).get("caps") or {}
    caps = {row["row"]: caps[row["row"]] for row in chosen if caps.get(row["row"])}
    for row in chosen:                                    # a summary without the runner's note: the count itself tells
        if row["row"] not in caps and not row.get("missing") and (row.get("unconnected") or 0) >= opens.CAP_OPEN:
            caps[row["row"]] = {"unconnected_full": True, "open_true": None, "errors_at_cap": []}
    body = []
    for row in chosen:
        human = row.get("human") or {}
        flags = _flags(row)
        if row.get("missing") and reasons.get(row["row"]):
            flags += f" ({reasons[row['row']]})"
        placed = fmt(row.get("placed_pct")) if row.get("stage") == "place" and not row.get("missing") else "-"
        cap = caps.get(row["row"])
        body.append([f"`{row['row']}`", _pair(row.get("routed_pct"), human.get("routed_pct")), placed,
                     open_cell(row.get("unconnected"), cap),
                     f"{error_cell(row.get('drc_errors'), cap)} ({fmt(human.get('drc_errors'))})",
                     _pair(row.get("vias"), human.get("vias")), _pair(row.get("eng_score"), human.get("eng_score")),
                     row.get("critical", "-"), fmt(row.get("time_s"), 0), fmt(limits.get(row["row"]), 0),
                     _pair(row.get("score"), human.get("score"), 3), flags])
    scored = [row for row in chosen if not row.get("missing")]
    clean = [row for row in scored if row.get("routed_pct") == 100.0 and row.get("drc_errors") == 0
             and not row.get("invalid") and not row.get("over_time")]
    mean = sum(row.get("score") or 0.0 for row in chosen) / len(chosen) if chosen else 0.0
    humans = [row["human"]["score"] for row in chosen if (row.get("human") or {}).get("score") is not None]
    lines = ([f"## {title}", ""] if title else [])
    lines += [f"{summary.get('label', '')} - {summary.get('time', '')}. {summary.get('note', '')}".strip(), "",
              f"Rows shown: {len(chosen)}; with a result: {len(scored)}; 100 % routed, 0 DRC errors, valid and inside "
              f"the time limit: {len(clean)}. Mean score of these rows: **{mean:.3f}**"
              + (f" (human {sum(humans) / len(humans):.3f} over the {len(humans)} rows with a reference in the run)"
                 if humans else "") + ". A row without a result counts 0. Human numbers in brackets.", ""]
    lines += table(["Row", "Routed % (human)", "Placed %", "Unconnected", "DRC errors (human)", "Vias (human)",
                    "Engineering score (human)", "Critical-net checks", "Time s", "Limit s", "Score S (human)", "Flags"],
                   body, "lrrrrrrrrrrl")
    if caps:
        lines += [""] + cap_lines(caps)[:1]
    return "\n".join(lines) + "\n"


def backend_stats(summaries: Dict[str, dict], rows: Iterable[str], counted: Optional[Dict[str, List[str]]] = None) -> Dict[str, dict]:
    """Per backend, over the same rows: what the recommendation is taken from. `counted`: {backend: rows that count
    for the stage limit} as `bench/score.py acceptance` gave them."""
    wanted = list(rows)
    stats: Dict[str, dict] = {}
    for name, summary in summaries.items():
        by_row = {row["row"]: row for row in summary.get("rows", [])}
        chosen = [by_row.get(row_id) or {"row": row_id, "missing": True, "score": 0.0} for row_id in wanted]
        scored = [row for row in chosen if not row.get("missing")]
        stats[name] = {
            "rows": len(chosen), "with_result": len(scored),
            "mean_score": round(sum(row.get("score") or 0.0 for row in chosen) / len(chosen), 3) if chosen else 0.0,
            "routed_100": sum(1 for row in scored if row.get("routed_pct") == 100.0),
            "drc_0": sum(1 for row in scored if row.get("drc_errors") == 0),
            "clean": sum(1 for row in scored if row.get("routed_pct") == 100.0 and row.get("drc_errors") == 0
                         and not row.get("invalid") and not row.get("over_time")),
            "counted": len((counted or {}).get(name, [])) if counted is not None else None,
            "unconnected": sum(row.get("unconnected") or 0 for row in scored),
            "drc_errors": sum(row.get("drc_errors") or 0 for row in scored),
            "vias": sum(row.get("vias") or 0 for row in scored),
            "seconds": round(sum(row.get("time_s") or 0.0 for row in scored), 1),
            "invalid": sum(1 for row in scored if row.get("invalid")),
            "hard_rule_breaks": sum(row.get("hard_rule_breaks") or 0 for row in scored),
            "refused": [row["row"] for row in scored if row.get("hard_rule_breaks")]}
    for name in stats:                    # the rows where a backend has the highest score of all (a tie counts for each)
        stats[name]["highest"] = 0
    for row_id in wanted:
        scores = {}
        for name, summary in summaries.items():
            row = next((row for row in summary.get("rows", []) if row["row"] == row_id), None)
            if row is not None and not row.get("missing") and isinstance(row.get("score"), (int, float)):
                scores[name] = row["score"]
        if scores:
            top = max(scores.values())
            for name, score in scores.items():
                if score == top:
                    stats[name]["highest"] += 1
    return stats


def recommend_default(stats: Dict[str, dict]) -> Tuple[Optional[str], str]:
    """The default backend after the coordinator's ruling D-190: the rule of recommend() - and a backend that handed
    out a result the judge of the benchmark refuses for a hard rule cannot be the default before that is repaired
    (hard rules come before scores). (the backend or None, the sentence for the table)."""
    first, why = recommend(stats)
    if first is None:
        return None, f"**Recommended default backend: none** - {why}."
    if not stats[first].get("refused"):
        return first, f"**Recommended default backend: {first}** - {why}."
    clean = {name: entry for name, entry in stats.items() if not entry.get("refused")}
    count = len(stats[first]["refused"])
    text = (f"By the rule fixed before the runs the first is `{first}` - {why}. But `{first}` handed out {count} "
            f"result{'s' if count != 1 else ''} that the judge of the benchmark refuses for a hard rule "
            f"({', '.join(f'`{row_id}`' for row_id in stats[first]['refused'])}), and a backend that does so cannot be "
            f"the default before that is repaired: hard rules come before scores (coordinator's ruling D-190).")
    if not clean:
        return None, ("**Recommended default backend: none** - every backend handed out a result that the judge "
                      "refuses for a hard rule. " + text)
    chosen, clean_why = recommend(clean, alone="the only backend without such a result")
    return chosen, (f"**Recommended default backend: {chosen}.** " + text + f" Among the backends without such a "
                    f"result: `{chosen}` - {clean_why}.")


def recommend(stats: Dict[str, dict], alone: str = "the only backend that was run") -> Tuple[Optional[str], str]:
    """The default backend, from the numbers alone: the highest mean score over the rows; among backends within
    0.5 points of it: more rows that count for the stage limit, then fewer DRC errors, then less run time.
    `alone`: the words for a `stats` with one backend."""
    if not stats:
        return None, "no backend was run"
    best = max(entry["mean_score"] for entry in stats.values())
    close = {name: entry for name, entry in stats.items() if best - entry["mean_score"] <= CLOSE_SCORES}
    order = sorted(close, key=lambda name: (-(close[name]["counted"] or 0), close[name]["drc_errors"],
                                            close[name]["seconds"], -close[name]["mean_score"], name))
    chosen = order[0]
    entry = close[chosen]
    if len(close) == 1:
        others = sorted((other["mean_score"] for name, other in stats.items() if name != chosen), reverse=True)
        why = (f"highest mean score over the {entry['rows']} rows: {entry['mean_score']:.3f}"
               + (f" (next: {others[0]:.3f})" if others else f" ({alone})"))
    else:
        why = (f"{len(close)} backends are within {CLOSE_SCORES} points of the best mean score ({best:.3f}): "
               + ", ".join(f"{name} {close[name]['mean_score']:.3f}" for name in sorted(close))
               + f"; among them {chosen} has {entry['counted'] or 0} rows that count for the stage limit, "
               f"{entry['drc_errors']} DRC errors and {entry['seconds']:.0f} s of run time")
    return chosen, why


def backend_table(summaries: Dict[str, dict], rows: Iterable[str], counted: Optional[Dict[str, List[str]]] = None,
                  title: str = "", caps: Optional[Dict[str, Dict[str, dict]]] = None,
                  limits: Optional[Dict[str, float]] = None, humans: Optional[Dict[str, dict]] = None,
                  totals: Optional[Dict[str, object]] = None, input_opens: Optional[Dict[str, dict]] = None,
                  refused: Optional[Dict[str, Dict[str, List[dict]]]] = None) -> str:
    """The same rows run once per routing backend (task K-301): per row and backend routed %, unconnected, DRC errors,
    vias, engineering score, time and score, beside the human reference; then the totals and the recommendation.
    `caps`: {backend: {row id: cap_info}} of the rows at a cap of KiCad's lists (default: run.caps of each summary).
    `limits`: {row id: time limit s} - shown beside the row id. `humans`: {row id: the `human` part of a summary
    row} for the rows that no summary has a result for (a summary carries the reference only with a result).
    `totals`: {row id: connections_total of the manifest} and `input_opens`: {row id: {"open": N}} - the rows whose
    denominator is at the cap get the note of total_cap_lines().
    `refused`: {backend: {row id: [{"rule", "detail", "engine_ok"}]}} - the hard rules the row's check.json reports
    as broken (and whether the engine's own last gate call had accepted the board): named in the cell and under the
    table. A result with a broken hard rule is marked REFUSED BY A HARD RULE whether or not it is named here."""
    wanted = list(rows)
    names = list(summaries)
    stats = backend_stats(summaries, wanted, counted)
    by_backend = {name: {row["row"]: row for row in summary.get("rows", [])} for name, summary in summaries.items()}
    if caps is None:
        caps = {name: (summary.get("run") or {}).get("caps") or {} for name, summary in summaries.items()}
    at_cap: Dict[str, dict] = {}
    lines = ([f"## {title}", ""] if title else [])
    headers = ["Row (time limit s)" if limits else "Row", "Human: routed % / DRC / vias / eng / S"]
    for name in names:
        headers.append(f"{name}: routed % / unconnected / DRC / vias / eng / time s / S")
    body = []
    for row_id in wanted:
        human = (humans or {}).get(row_id) or {}
        for name in names:
            human = (by_backend[name].get(row_id) or {}).get("human") or human
        line = [f"`{row_id}`" + (f" ({fmt(limits.get(row_id), 0)})" if limits else ""),
                " / ".join([fmt(human.get("routed_pct")), fmt(human.get("drc_errors")), fmt(human.get("vias")),
                            fmt(human.get("eng_score")), fmt(human.get("score"), 3)]) if human else "-"]
        for name in names:
            row = by_backend[name].get(row_id)
            if row is None or row.get("missing"):
                line.append("NO RESULT")
                continue
            cap = (caps.get(name) or {}).get(row_id)
            if cap is None and (row.get("unconnected") or 0) >= opens.CAP_OPEN:
                cap = {"unconnected_full": True, "open_true": None, "errors_at_cap": []}
            if cap:
                at_cap[f"{name} {row_id}"] = cap
            text = " / ".join([fmt(row.get("routed_pct")), open_cell(row.get("unconnected"), cap),
                               error_cell(row.get("drc_errors"), cap), fmt(row.get("vias")), fmt(row.get("eng_score")),
                               fmt(row.get("time_s"), 0), fmt(row.get("score"), 3)])
            broken = ((refused or {}).get(name) or {}).get(row_id) or []
            flags = _flags(row, [entry.get("rule") for entry in broken if entry.get("rule")])
            line.append(text + (f" **{flags}**" if flags else ""))
        body.append(line)
    lines += table(headers, body) + [""]
    lines += cap_lines(at_cap)
    lines += total_cap_lines(by_backend, wanted, totals, input_opens, caps)
    lines += refused_lines(by_backend, wanted, refused)
    summed = [["Mean score over the rows (no result = 0)"] + [f"**{stats[name]['mean_score']:.3f}**" for name in names],
              ["Rows with a result"] + [f"{stats[name]['with_result']} of {stats[name]['rows']}" for name in names],
              ["Rows 100 % routed"] + [stats[name]["routed_100"] for name in names],
              ["Rows with 0 DRC errors"] + [stats[name]["drc_0"] for name in names],
              ["Rows 100 % routed, 0 DRC errors, valid, in time"] + [stats[name]["clean"] for name in names],
              ["Rows that count for the stage limit (bench/score.py acceptance)"]
              + [fmt(stats[name]["counted"]) for name in names],
              ["Rows where it has the highest score of the columns (a tie counts for each)"]
              + [stats[name]["highest"] for name in names],
              ["Unconnected items, summed"] + [stats[name]["unconnected"] for name in names],
              ["DRC errors, summed"] + [stats[name]["drc_errors"] for name in names],
              ["Vias, summed"] + [stats[name]["vias"] for name in names],
              ["Invalid results"] + [stats[name]["invalid"] for name in names],
              ["Results the judge refuses for a hard rule"] + [len(stats[name]["refused"]) for name in names],
              ["Hard-rule breaks, summed"] + [stats[name]["hard_rule_breaks"] for name in names],
              ["Run time s, summed"] + [fmt(stats[name]["seconds"], 0) for name in names]]
    lines += table(["Over the same rows"] + names, summed, "l" + "r" * len(names)) + [""]
    _chosen, sentence = recommend_default(stats)
    lines += [sentence, "",
              f"Rule of the recommendation (fixed before the runs): highest mean score over the rows; among backends "
              f"within {CLOSE_SCORES} points of it: more rows that count for the stage limit, then fewer DRC errors, "
              f"then less run time. Added by the coordinator's ruling D-190 when a run handed out results with a broken "
              f"hard rule: such a backend cannot be the default before that is repaired.", ""]
    return "\n".join(lines)


def broken_rules(row_dir, detail_limit: int = 1000) -> List[dict]:
    """The hard rules the judge reports as broken on the result of one row of a run folder, from the row's
    out/check.json (`hard_rules` with status 'fail'): [{"rule", "detail", "engine_ok"}]. `engine_ok`: what the
    engine's own last gate call had said about the same board (out/run.json `gate.ok`), None when it left no word."""
    row_dir = Path(row_dir)
    check = read_json(row_dir / "out" / "check.json") or {}
    gate = (read_json(row_dir / "out" / "run.json") or {}).get("gate")
    engine_ok = gate.get("ok") if isinstance(gate, dict) else None
    found = []
    for rule in check.get("hard_rules") or []:
        if rule.get("status") != "fail":
            continue
        detail = " ".join(str(rule.get("detail") or "").split())
        if len(detail) > detail_limit:
            detail = detail[:detail_limit].rstrip() + " ..."
        found.append({"rule": rule.get("id"), "detail": detail, "engine_ok": engine_ok})
    return found


def refused_lines(columns: Dict[str, Dict[str, dict]], rows: Iterable[str],
                  refused: Optional[Dict[str, Dict[str, List[dict]]]] = None) -> List[str]:
    """The paragraph under a table for the results with a broken hard rule: which rule, what the judge found, and
    whether the engine's own last gate call had accepted the board. Nothing is adjusted: the score of such a row is
    the frozen script's. `columns`: {column name: {row id: summary row}}; `refused`: see backend_table."""
    parts = []
    for name, by_row in columns.items():
        for row_id in rows:
            row = by_row.get(row_id)
            if row is None or row.get("missing") or not row.get("hard_rule_breaks"):
                continue
            broken = ((refused or {}).get(name) or {}).get(row_id) or []
            if not broken:
                parts.append(f"`{name}` `{row_id}`: {row['hard_rule_breaks']} hard rule(s) broken (the check.json of "
                             f"the row names them)")
                continue
            accepted = [entry.get("engine_ok") for entry in broken]
            words = "; ".join(f"{entry.get('rule')}: {str(entry.get('detail') or '').strip()}" for entry in broken)
            parts.append(f"`{name}` `{row_id}` - {words}"
                         + (" (the engine's own last gate call had accepted this board)" if all(accepted) and accepted
                            else ""))
    if not parts:
        return []
    return ["**Refused by a hard rule.** `pcbx check` of the runner - the judge of the benchmark, with the frozen judge "
            "inputs - reports a broken hard rule on these results (`check.json` -> `hard_rules`). The gate refuses "
            "such a board; its score is the one the frozen script gives and is NOT adjusted (ruling D-190):", ""] + [
                f"- {part}." for part in parts] + [""]


# --------------------------------------------------------------------------------------------- the router benchmark
def external_alone(run_dir, later=None, baseline_dir=None, manifest=None) -> dict:
    """The external routers ALONE (bench/external_routers.py, task K-300) in the form `router_benchmark` shows beside
    the full runs: {"names": the backends that ran, "rows": row ids, "adopted": {backend: {row: entry}} - what passed
    the backend's adoption gate, "caps": {"<backend> <row>": cap_info}, "info": the run.json, "later_info": the
    run.json of `later` or {}, "from_later": how many calls are taken from `later`}.
    `later`: as in external_table - a second run folder whose calls take the place of the first run's; of a run made
    by `regate` only the calls that were judged again (a call it merely kept is the first run's)."""
    run_dir = Path(run_dir)
    baseline_dir = Path(baseline_dir or ROOT / "results" / "baseline")
    info = read_json(run_dir / "run.json") or {}
    known = {row["id"] for row in manifest_rows(manifest)}
    wanted = [row_id for row_id in info.get("rows") or [] if row_id in known]
    described = {entry["name"]: entry for entry in info.get("backends") or []}
    names = [name for name in info.get("run_backends") or [] if described.get(name, {}).get("available")]
    humans = {row_id: read_json(baseline_dir / row_id / "score.json") for row_id in wanted}
    adopted, _raw, _records, caps = _external_load(run_dir, names, wanted, humans)
    later_info: dict = {}
    from_later = 0
    if later is not None:
        later = Path(later)
        later_info = read_json(later / "run.json") or {}
        regated = bool(later_info.get("regated_from"))
        later_rows = [row_id for row_id in later_info.get("rows") or [] if row_id in wanted]
        new_adopted, _new_raw, new_records, new_caps = _external_load(later, names, later_rows, humans)
        for name in names:
            for row_id, record in new_records.get(name, {}).items():
                if regated and not record.get("regated"):
                    continue                                      # kept as it was: the first run's result stands
                adopted[name][row_id] = new_adopted[name][row_id]
                caps.pop(f"{name} {row_id}", None)
                if f"{name} {row_id}" in new_caps:
                    caps[f"{name} {row_id}"] = new_caps[f"{name} {row_id}"]
                from_later += 1
    caps = {key: value for key, value in caps.items() if not key.endswith(" (raw)")}
    return {"names": names, "rows": wanted, "adopted": adopted, "caps": caps, "info": info, "later_info": later_info,
            "from_later": from_later}


def _part_print(info: dict, part: str, key: str = "fingerprint_start") -> str:
    value = ((info.get(key) or {}).get(part) or {}).get("sha256")
    return f"`{str(value)[:12]}`" if value else "-"


def _moved(info: dict) -> str:
    """What the runner saw change while a run was going. 'nothing' is what a judged run needs; the working tree
    moving on beside a snapshot does not touch the run and is named apart."""
    found = []
    if not info.get("finished"):
        found.append("NOT FINISHED")
    if info.get("parts_changed"):
        found.append("NOT ONE STATE: " + ", ".join(str(part) for part in info["parts_changed"]) + " changed")
    if info.get("input_touched"):
        touched = [str(row) for row in info["input_touched"]]
        found.append(f"{len(touched)} rows touched their input folder (HR-OUT-01): " + ", ".join(touched[:4]))
    if info.get("tree_moved_on"):
        found.append("the working tree moved on beside the snapshot ("
                     + ", ".join(str(part) for part in info["tree_moved_on"]) + ") - the run did not see it")
    return "; ".join(found) or "nothing"


def run_states(runs: Dict[str, dict]) -> List[str]:
    """The judged runs side by side, from the run.json of each: when, which code and which judge, how the rows
    ended, memory. `runs`: {column name: run.json}."""
    names = list(runs)

    def line(title: str, value) -> List[str]:
        return [title] + [value(runs[name]) for name in names]

    def heaviest(info: dict) -> str:
        records = [record for record in (info.get("records") or {}).values()
                   if isinstance(record.get("peak_memory_mb"), (int, float))]
        if not records:
            return "-"
        top = max(records, key=lambda record: record["peak_memory_mb"])
        return f"{fmt(top['peak_memory_mb'], 0)} (`{top.get('row')}`, {top.get('peak_memory_step') or 'step not named'})"

    def count(info: dict, key: str) -> str:
        records = info.get("records") or {}
        return f"{sum(1 for record in records.values() if record.get(key))} of {len(records)}"

    def memory(info: dict, key: str, digits: int = 0) -> str:
        value = (info.get("memory") or {}).get(key)
        if isinstance(value, list):
            return ", ".join(f"`{item}`" for item in value) or "none"
        return fmt(value, digits)

    body = [line("Run folder", lambda info: f"`results/runs/{info.get('run_id')}`"),
            line("`--backend`", lambda info: fmt(info.get("backend"))),
            line("Started", lambda info: fmt(info.get("started"))),
            line("Finished", lambda info: fmt(info.get("finished"))),
            line("Wall time min", lambda info: fmt(round(info["seconds"] / 60.0, 1), 1)
                 if isinstance(info.get("seconds"), (int, float)) else "-"),
            line("Rows side by side", lambda info: fmt(info.get("jobs"))),
            line("Engine (the snapshot the run used)", lambda info: _part_print(info, "engine")),
            line("Judge", lambda info: _part_print(info, "judge")),
            line("Knowledge", lambda info: _part_print(info, "knowledge")),
            line("Inputs of the judge", lambda info: _part_print(info, "judge_inputs")),
            line("Human references (baseline stamp)", lambda info: f"`{info['baseline']}`" if info.get("baseline") else "-"),
            line("Rows with a score", lambda info: count(info, "scored")),
            line("Rows the runner ended at limit + 60 s", lambda info: count(info, "ended_at_limit")),
            line("Highest memory of one row MB", heaviest),
            line("Least free memory of the PC MB", lambda info: memory(info, "free_min_mb")),
            line("Rows ended for memory", lambda info: memory(info, "rows_ended")),
            line("Changed while the run was going", _moved)]
    return table(["Run"] + names, body)


def _signed(value, digits: int = 2) -> str:
    if value is None:
        return "-"
    if round(value, digits) == 0:
        return "0"
    text = fmt(round(value, digits) if isinstance(value, float) else value, digits)
    return text if text.startswith("-") else "+" + text


RUN_TO_RUN = (("routed_pct", "routed %", 2), ("unconnected", "unconnected", 0), ("drc_errors", "DRC", 0),
              ("vias", "vias", 0), ("eng_score", "eng", 2), ("time_s", "time s", 0), ("score", "S", 3))


def run_to_run(first: dict, second: dict, rows: Iterable[str], limits: Optional[Dict[str, float]] = None) -> List[str]:
    """Rows of one run measured a second time from the same code (K-301: the run-to-run difference under the load
    of the PC - a wall-clock limit is not deterministic). `first`, `second`: the two summaries; `rows`: the rows
    the second run ran. Per row both results and second minus first; then the largest differences in words."""
    wanted = list(rows)
    by_first = {row["row"]: row for row in first.get("rows", [])}
    by_second = {row["row"]: row for row in second.get("rows", [])}
    limits = limits or {}

    def numbers(row: Optional[dict]) -> str:
        if row is None or row.get("missing"):
            return "NO RESULT"
        return " / ".join(fmt(row.get(key), digits) for key, _name, digits in RUN_TO_RUN)

    body, largest = [], {}
    for row_id in wanted:
        one, two = by_first.get(row_id), by_second.get(row_id)
        both = bool(one and two and not one.get("missing") and not two.get("missing"))
        delta = {}
        if both:
            for key, _name, digits in RUN_TO_RUN:
                if isinstance(one.get(key), (int, float)) and isinstance(two.get(key), (int, float)):
                    delta[key] = round(two[key] - one[key], max(digits, 1))
                    if abs(delta[key]) > abs(largest.get(key, (0, ""))[0]):
                        largest[key] = (delta[key], row_id)
        body.append([f"`{row_id}`", fmt(limits.get(row_id), 0), numbers(one), numbers(two),
                     " / ".join(_signed(delta.get(key), digits) for key, _name, digits in RUN_TO_RUN) if both
                     else "not comparable"])
    names = " / ".join(name for _key, name, _digits in RUN_TO_RUN)
    lines = table(["Row", "Limit s", f"First run: {names}", f"Second run: {names}", "Second minus first"], body, "lr")
    compared = sum(1 for line in body if line[4] != "not comparable")
    if compared:
        words = [f"{name} {_signed(largest[key][0], digits)} (`{largest[key][1]}`)"
                 for key, name, digits in RUN_TO_RUN if key in largest]
        lines += ["", f"Largest difference between the two runs over the {compared} rows that have a result in both: "
                  + ("; ".join(words) if words else "none - every number is the same") + "."]
    return lines


def _mean(values: List[float], digits: int = 2) -> Optional[float]:
    return round(sum(values) / len(values), digits) if values else None


CUT_BY_LIMIT = 0.95                # a row that used this share of its time limit counts as cut by the limit


def _limit_sentence(first: dict, second: dict, rows: Iterable[str], limits: Optional[Dict[str, float]],
                    name: str) -> List[str]:
    """What a 'run to run' section can and cannot say (K-301): a row that ends by itself repeats; a row that its time
    limit cuts depends on the load. Says how much of their limits the rows measured twice used, and which rows of
    the first run were cut by their limit but measured once. [] without limits."""
    if not limits:
        return []
    wanted = list(rows)

    def share(row: Optional[dict]) -> Optional[float]:
        if not row or row.get("missing"):
            return None
        limit, seconds = limits.get(row.get("row")), row.get("time_s")
        if not isinstance(limit, (int, float)) or not isinstance(seconds, (int, float)) or limit <= 0:
            return None
        return seconds / limit

    by_first = {row["row"]: row for row in first.get("rows", [])}
    by_second = {row["row"]: row for row in second.get("rows", [])}
    shares = [value for row_id in wanted for value in (share(by_first.get(row_id)), share(by_second.get(row_id)))
              if value is not None]
    if not shares:
        return []
    cut_twice = [row_id for row_id in wanted
                 if max(share(by_first.get(row_id)) or 0.0, share(by_second.get(row_id)) or 0.0) >= CUT_BY_LIMIT]
    cut_once = [row["row"] for row in first.get("rows", [])
                if row["row"] not in wanted and (share(row) or 0.0) >= CUT_BY_LIMIT]
    text = (f"What these rows used of their time limit in the two runs: {fmt(round(100.0 * min(shares), 0), 0)} to "
            f"{fmt(round(100.0 * max(shares), 0), 0)} %. "
            + (f"Cut by their limit ({fmt(100.0 * CUT_BY_LIMIT, 0)} % of it or more): "
               + ", ".join(f"`{row_id}`" for row_id in cut_twice) + ". " if cut_twice else
               "None of them was cut by its limit: this section shows how far rows that end by themselves repeat. "))
    if cut_once:
        text += (f"The rows of `{name}` that their limit did cut - " + ", ".join(f"`{row_id}`" for row_id in cut_once)
                 + " - were measured once; what the load does to them is not measured here.")
    else:
        text += f"No other row of `{name}` was cut by its limit."
    return [text, ""]


def external_section(external: dict, rows: Iterable[str], full_runs: Iterable[str] = ()) -> List[str]:
    """The external backends alone on the rows (K-300), per row and as means: the numbers the K-301 text asks for
    beside the full runs. `full_runs`: names that also have a full `pcbx route` run in the table."""
    wanted = [row_id for row_id in rows]
    adopted = external.get("adopted") or {}
    caps = external.get("caps") or {}
    full = set(full_runs)

    def mean_routed(name: str) -> float:
        entries = [(adopted.get(name) or {}).get(row_id) or {} for row_id in wanted]
        return sum((entry.get("routed_pct") or 0.0) for entry in entries if not entry.get("missing")) / max(1, len(wanted))

    names = sorted(external.get("names") or [], key=lambda name: (-mean_routed(name), name))    # best first
    headers = ["Row"] + [f"{name} alone" + (" (full run: section 2)" if name in full else "")
                         + ": routed % / unconnected / DRC / vias / time s" for name in names]
    body = []
    for row_id in wanted:
        line = [f"`{row_id}`"]
        for name in names:
            entry = (adopted.get(name) or {}).get(row_id)
            if entry is None:
                line.append("not run")
            else:
                line.append(_numbers(dict(entry, cap=caps.get(f"{name} {row_id}"))))
        body.append(line)
    lines = table(headers, body) + [""]
    totals = []
    for title, value in (
            ("Rows with an adopted board", lambda entries: f"{sum(1 for entry in entries if not entry.get('missing'))} of {len(wanted)}"),
            ("Mean routed % over the rows (no board = 0)",
             lambda entries: fmt(_mean([(entry.get("routed_pct") or 0.0) if not entry.get("missing") else 0.0 for entry in entries]))),
            ("Rows 100 % routed", lambda entries: sum(1 for entry in entries if entry.get("routed_pct") == 100.0)),
            ("Rows 100 % routed with 0 DRC errors",
             lambda entries: sum(1 for entry in entries if entry.get("routed_pct") == 100.0 and entry.get("drc_errors") == 0)),
            ("Unconnected items, summed", lambda entries: sum(entry.get("unconnected") or 0 for entry in entries)),
            ("DRC errors, summed", lambda entries: sum(entry.get("drc_errors") or 0 for entry in entries)),
            ("Vias, summed", lambda entries: sum(entry.get("vias") or 0 for entry in entries)),
            ("Time s, summed", lambda entries: fmt(round(sum(entry.get("time_s") or 0.0 for entry in entries), 0), 0))):
        line = [title]
        for name in names:
            line.append(value([(adopted.get(name) or {}).get(row_id) or {"row": row_id, "missing": True}
                               for row_id in wanted]))
        totals.append(line)
    lines += table(["Over the rows, alone"] + names, totals, "l" + "r" * len(names)) + [""]
    lines += cap_lines({key: value for key, value in caps.items() if key.split(" ", 1)[-1] in wanted})
    return lines


def taken_off_section(taken: Dict[str, Dict[str, object]], rows: Iterable[str], rule: str = "HR-PWR-01") -> List[str]:
    """What the route stage took off again after the judge refused a board (run.json of `pcbx route`, key
    `taken_off`: one entry per refusal that cost copper - {"round", "items", "nets", "by", "rules"}), per row and
    backend, and how much of it went after a refusal that named `rule` (the coordinator's D-182: the price of that
    rule per board). `taken`: {column name: {row id: the list, or None when the row left no run.json}}."""
    wanted = list(rows)
    names = list(taken)

    def numbers(entries) -> Tuple[int, int, int, int]:
        """(items in all, refusals, items after a refusal that named the rule, items after one that named it alone)"""
        found = [entry for entry in entries if isinstance(entry, dict)]
        with_rule = [entry for entry in found if rule in (entry.get("rules") or [])]
        alone = [entry for entry in with_rule if list(entry.get("rules") or []) == [rule]]
        return (sum(int(entry.get("items") or 0) for entry in found), len(found),
                sum(int(entry.get("items") or 0) for entry in with_rule),
                sum(int(entry.get("items") or 0) for entry in alone))

    body, sums = [], {name: [0, 0, 0, 0] for name in names}
    for row_id in wanted:
        line = [f"`{row_id}`"]
        for name in names:
            entries = (taken.get(name) or {}).get(row_id)
            if entries is None:
                line.append("no run.json")
                continue
            items, refusals, after_rule, alone = numbers(entries)
            for index, value in enumerate((items, refusals, after_rule, alone)):
                sums[name][index] += value
            if not refusals:
                line.append("0")
                continue
            rules = sorted({str(found) for entry in entries if isinstance(entry, dict) for found in entry.get("rules") or []})
            line.append(f"{items} in {refusals} / {after_rule} / {alone} ({', '.join(rules)})")
        body.append(line)
    body.append(["**All rows**"] + [f"**{sums[name][0]} in {sums[name][1]} / {sums[name][2]} / {sums[name][3]}**" for name in names])
    return table(["Row"] + [f"{name}: items taken off in N refusals / after a refusal that named {rule} / that named "
                            f"{rule} alone (rules of the refusals)" for name in names], body)


def router_benchmark(runs: Dict[str, dict], rows: Iterable[str], limits: Optional[Dict[str, float]] = None,
                     counted: Optional[Dict[str, List[str]]] = None, external: Optional[dict] = None,
                     twice: Optional[Dict[str, dict]] = None, notes: str = "", load: str = "",
                     humans: Optional[Dict[str, dict]] = None, taken: Optional[Dict[str, Dict[str, object]]] = None,
                     totals: Optional[Dict[str, object]] = None, input_opens: Optional[Dict[str, dict]] = None,
                     refused: Optional[Dict[str, Dict[str, List[dict]]]] = None) -> str:
    """results/router_benchmark.md (task K-301): full `pcbx route` runs on the same rows and limits, one per backend.

    `runs`: {column name: {"summary": summary.json, "info": run.json}} in the order of the columns;
    `rows` / `limits`: the route rows of the manifest and their time limits;
    `counted`: {column name: rows that count for the stage limit} from `bench/score.py acceptance`;
    `external`: what external_alone() returned - the external backends alone (K-300), or None;
    `twice`: {column name: {"summary", "info"}} - a second run of some rows of that run from the same code;
    `notes`: Markdown put under 'Notes' as it is; `load`: what else the PC did (one paragraph);
    `humans`: {row id: the human reference in the form of a summary row's `human`} - see backend_table;
    `taken`: {column name: {row id: `taken_off` of the row's run.json}} - see taken_off_section;
    `totals` / `input_opens`: {row id: connections_total of the manifest} and {row id: {"open": N}} - the rows whose
    denominator is at the cap of KiCad's list get the note of total_cap_lines();
    `refused`: {column name: {row id: [{"rule", "detail", "engine_ok"}]}} - the broken hard rules of a result, from
    the row's check.json (see backend_table and broken_rules)."""
    wanted = list(rows)
    names = list(runs)
    summaries = {name: runs[name].get("summary") or {} for name in names}
    infos = {name: runs[name].get("info") or {} for name in names}
    lines = ["# Router benchmark: `pcbx route` per backend on the route rows", "",
             f"Written {now()} by `python -m pcbx.checker.batch router-benchmark` (CHECKER-B, task K-301). Every "
             "number is taken from the `summary.json` / `run.json` of a run of `bench/run_benchmark.py`: the engine "
             "runs `pcbx route --backend NAME` on the frozen route input of each row (the human placement, every "
             "track and via removed) inside the row's time limit, and the frozen `bench/score.py` judges what comes "
             "back - KiCad's fill, its DRC with schematic parity, `pcbx check`.", "",
             f"Rows: the {len(wanted)} route rows of `bench/manifest.json`, the same rows and limits for every "
             f"backend. Backends run in full: {', '.join(f'`{name}`' for name in names)}.", ""]
    if load:
        lines += [f"**Load on the PC - every time and every result here was measured under it.** {load}", ""]
    lines += ["## 1. The runs", ""] + run_states(infos) + [""]
    engines = {_part_print(info, "engine") for info in infos.values()}
    judges = {_part_print(info, "judge") for info in infos.values()}
    lines += [("All runs measured the same engine state and were judged by the same judge."
               if len(engines) == 1 and len(judges) == 1 else
               f"**CAUTION: the runs did not all measure the same code** - engine {', '.join(sorted(engines))}; "
               f"judge {', '.join(sorted(judges))}. Numbers of different states are not a comparison of backends alone."),
              ""]
    lines += ["## 2. Per row and backend", "",
              "A cell: routed % / unconnected items / DRC errors / vias / engineering score / wall time s / score S "
              "of ACCEPTANCE.md section 4. A row without a result counts S = 0.", ""]
    lines += [backend_table(summaries, wanted, counted, limits=limits, humans=humans, totals=totals,
                            input_opens=input_opens, refused=refused)]
    number = 3
    if external is not None:
        info = external.get("info") or {}
        later_info = external.get("later_info") or {}
        others = [name for name in external.get("names") or [] if name not in names]
        lines += [f"## {number}. The external backends alone (task K-300) - NOT full runs", "",
                  "Marked as the task asks: these numbers are NOT `pcbx route` runs. Each router was called ALONE "
                  "through the contract of INTERFACES 7 on the same route input, with the engine's layer plan and "
                  "nothing else of the engine in front (no classifier, no rules engine, no critical-net router), and "
                  "what passed its adoption gate was judged by the frozen `bench/score.py` without a `check.json`: "
                  "there is no engineering score, and the score S of that table is not comparable with section 2. "
                  "Compare routed %, unconnected items, DRC errors and vias. The columns are in the order of the "
                  "mean routed % (the first one is the backend K-300 ranks first). "
                  + (f"Backends WITHOUT a full run: {', '.join(f'`{name}`' for name in others)}. " if others else "")
                  + f"First: {_state_text(info)}."
                  + (f" {external.get('from_later')} calls are taken from the later {_state_text(later_info)}"
                     + (" - the raw boards of the first run through the adoption gate of that later state, no router "
                        "ran again" if later_info.get("regated_from") else "") + "." if later_info else "")
                  + f" The whole table with the reasons of every gate: `{external.get('table') or 'results/router_benchmark_external.md'}`.",
                  ""]
        lines += external_section(external, wanted, names)
        number += 1
    for name, again in (twice or {}).items():
        info = again.get("info") or {}
        again_rows = [row_id for row_id in info.get("rows") or [] if row_id in wanted]
        first_info = infos.get(name) or {}
        same = (_part_print(info, "engine") == _part_print(first_info, "engine")
                and _part_print(info, "judge") == _part_print(first_info, "judge"))
        plural = "s" if len(again_rows) != 1 else ""
        lines += [f"## {number}. Run to run: {len(again_rows)} row{plural} of `{name}` measured twice", "",
                  f"The row{plural} {', '.join(f'`{row_id}`' for row_id in again_rows)} of the run `{name}` "
                  f"{'were' if plural else 'was'} run a "
                  f"second time (`results/runs/{info.get('run_id')}`, {info.get('started')} to "
                  f"{info.get('finished') or 'NOT FINISHED'}, {fmt(info.get('jobs'))} rows side by side) "
                  + ("from the same engine state and with the same judge" if same else
                     f"- **NOT the same code**: engine {_part_print(info, 'engine')} against "
                     f"{_part_print(first_info, 'engine')}, judge {_part_print(info, 'judge')} against "
                     f"{_part_print(first_info, 'judge')}")
                  + ". A time limit is wall-clock time: what a router reaches inside it depends on what else the PC "
                  "does, so two runs of the same code need not give the same board. On rows like these, the "
                  "difference below is the size a difference between two backends must exceed before it says "
                  "anything.", ""]
        lines += _limit_sentence(summaries.get(name) or {}, again.get("summary") or {}, again_rows, limits, name)
        lines += run_to_run(summaries.get(name) or {}, again.get("summary") or {}, again_rows, limits) + [""]
        number += 1
    if taken:
        lines += [f"## {number}. Copper the route stage took off again after a refusal of the judge", "",
                  "`pcbx route` asks the judge before it names its result; a refused board loses the copper the "
                  "refusal names and is asked again (run.json of the row, `taken_off`). A cell: the items taken off "
                  "and in how many refusals / the items that went after a refusal that named HR-PWR-01 (width and "
                  "vias for the current, with the necks of the input's pours since N-025) / after one that named "
                  "HR-PWR-01 alone; in brackets every rule the refusals named. What a rule costs a board in copper "
                  "that had been laid - not a score.", ""]
        lines += taken_off_section(taken, wanted) + [""]
        number += 1
    if notes.strip():
        lines += [f"## {number}. Notes", "", notes.strip(), ""]
    return "\n".join(lines) + "\n"
