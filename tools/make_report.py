r"""
tools/make_report.py - THE REPORT'S NUMBERS, TABLES AND PLOTS FROM THE RESULTS FILES (task X-905; swarm/DECISIONS.md D-083
point 7: no figure of the report is typed by hand).

    .venv\Scripts\python.exe tools\make_report.py --compare <file.json> [--name m1] [--out report_build]
    .venv\Scripts\python.exe tools\make_report.py --compare <file.json> --name final --template REPORT_TEMPLATE.md --report REPORT.md
    .venv\Scripts\python.exe tools\make_report.py --compare <file.json> --name final --pairs 3
    .venv\Scripts\python.exe tools\make_report.py --pair-list <pairs.json> --name features
    .venv\Scripts\python.exe tools\make_report.py --selftest [--work DIR]

WHAT IT READS (it writes none of them):
    the run's compare document   `bench\floor.py compare <run>.rejudged` - ONE JSON: every row with its state (same /
                                 above / below), the floor's four counts and the run's, what was not compared and why
    results\floor.json           v1.0.0's rows (named in the tables' head)
    results\features.json        the feature tests, a feature a line
    results\history.jsonl        every compared run so far: the quick set over time
WHAT IT WRITES, under --out (default report_build):
    numbers.json                 every figure the report may name, by key: "<name>.rows", "<name>.above", ...
    tables\<name>_rows.md        a row a line: the floor against the run by the four counts
    tables\<name>_sums.md        the sums: place rows, route rows, all
    tables\features.md           a feature a line
    numbers.json `swarm.*`       how it was built, counted from the swarm's own files: tasks, verdicts, decisions, orders,
                                 jobs, moves, the timed runs' and the pauses' hours (swarm\TASKS.json, EVENTS.jsonl, ...)
    tables\switches.md           EVERY SWITCH OF v2 in one table: on in this version (knowledge\improvements.yaml `kept`) or
                                 off, the tasks that built it, and for a switch that is off what it waits for
                                 (swarm\TASKS.json: `switch`, `switch_waits`)
    plots\<name>_states.png      how many rows above / at / below the floor / not compared
    plots\<name>_routed.png      routed % row by row: the floor's mark and the run's
    plots\quick_trend.png        the quick set over time
    plots\features.png           the feature tests
    images\<name>_gain_<n>.png   BEFORE / AFTER, with --pairs N: the N rows that gained most routed % and the N that
    images\<name>_loss_<n>.png   lost most - v1.0.0's result board above, the run's below (side by side where a board's
                                 sheet is about square or tall), a panel a copper layer
                                 (pcbx.report.board_image: drawn from the board files with Pillow, no KiCad call);
                                 and, with --pair-list FILE, the pairs a person names (the feature scenes): a JSON
                                 list of {"file", "before", "after", "before_label", "after_label", "caption",
                                 "layers": [..] | null} - the board paths from the tree's root
    pairs\<name>.json            what was drawn: [{file, caption, row, ...}] - the placeholder {{pairs:<name>}} reads it
and, with --template and --report, the report itself: the template's text with its placeholders filled -
    {{number:<key>}}   a figure of numbers.json          {{table:<file>}}   a table of tables\ (without .md)
    {{plot:<file>|the caption}}   a picture of plots\ (or images\) with its caption in italics under it (the PDF maker's form)
    {{pairs:<name>}}   every before / after picture of pairs\<name>.json, each with its caption - none drawn: one sentence
    {{part:<name>}}    a part of the report somebody wrote: parts\<name>.md, its own placeholders filled like the template's
A PLACEHOLDER WITHOUT A VALUE IS AN ERROR, never a blank: the report is not written and every missing one is named.
The PDF is tools\make_report_pdf.py's work (v1's maker), run after this.

Several runs go into one report by calling this once a run with its own --name (m1, m2, final, holdout): numbers.json
is added to, never emptied (--fresh empties it).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COUNTS = ("routed_pct", "drc_errors", "hard_breaks", "placed_pct")          # the floor's four counts
SAID = {"routed_pct": "routed %", "drc_errors": "DRC errors", "hard_breaks": "hard rules", "placed_pct": "placed %"}
STATES = ("above", "same", "below", "not compared")
INK = {"above": (86, 148, 110), "same": (120, 136, 160), "below": (188, 104, 96), "not compared": (190, 190, 186),
       "floor": (150, 150, 150), "text": (52, 56, 64), "faint": (150, 154, 160), "grid": (226, 228, 232), "paper": (252, 252, 250),
       "pass": (86, 148, 110), "fail": (188, 104, 96)}


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def number(value, digits=2):
    """A figure as the report prints it: 74.26, 100, 0 - and a dash where there is none."""
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        text = f"{value:.{digits}f}"
        return text.rstrip("0").rstrip(".") if "." in text else text
    return str(value)


def state_of(row: dict) -> str:
    state = str(row.get("state") or "").lower()
    if state in ("above", "same"):
        return state
    if state.startswith("below"):
        return "below"
    return "not compared"


# --------------------------------------------------------------------------------------------- the figures
def figures(compare: dict, name: str) -> dict:
    rows = compare.get("rows") or []
    out = {f"{name}.run": compare.get("run", ""), f"{name}.label": compare.get("label", ""),
           f"{name}.verdict": compare.get("verdict", ""), f"{name}.engine": compare.get("engine", ""),
           f"{name}.switches_tried": compare.get("try", ""), f"{name}.jobs": compare.get("jobs", ""),
           f"{name}.floor_run": (compare.get("floor") or {}).get("run", ""), f"{name}.rows": len(rows)}
    for state in STATES:
        named = [row["row"] for row in rows if state_of(row) == state]
        out[f"{name}.{state.replace(' ', '_')}"] = len(named)
        out[f"{name}.{state.replace(' ', '_')}_rows"] = ", ".join(named) if named else "none"
    for stage in ("place", "route", "all"):
        chosen = [row for row in rows if stage == "all" or str(row.get("row", "")).endswith("." + stage)]
        both = [row for row in chosen if (row.get("floor") or {}).get("result") and (row.get("run") or {}).get("result")
                and state_of(row) != "not compared"]
        out[f"{name}.{stage}.rows"] = len(chosen)
        out[f"{name}.{stage}.rows_with_a_board_on_both_sides"] = len(both)
        for side in ("floor", "run"):
            routed = [float(row[side]["routed_pct"]) for row in both if row[side].get("routed_pct") is not None]
            out[f"{name}.{stage}.{side}.routed_mean"] = round(sum(routed) / len(routed), 2) if routed else None
            for count in ("drc_errors", "hard_breaks", "unconnected"):
                values = [row[side].get(count) for row in both if row[side].get(count) is not None]
                out[f"{name}.{stage}.{side}.{count}"] = int(sum(values)) if values else None
        if both:
            gains = sorted(((float(row["run"].get("routed_pct") or 0) - float(row["floor"].get("routed_pct") or 0), row["row"])
                            for row in both), reverse=True)
            out[f"{name}.{stage}.best_gain_points"] = round(max(0.0, gains[0][0]), 2)              # no gain: no row is named
            out[f"{name}.{stage}.best_gain_row"] = gains[0][1] if gains[0][0] > 0 else "none"
            out[f"{name}.{stage}.worst_change_points"] = round(min(0.0, gains[-1][0]), 2)
            out[f"{name}.{stage}.worst_change_row"] = gains[-1][1] if gains[-1][0] < 0 else "none"
            out[f"{name}.{stage}.rows_fully_routed.floor"] = sum(1 for row in both if float(row["floor"].get("routed_pct") or 0) >= 100.0)
            out[f"{name}.{stage}.rows_fully_routed.run"] = sum(1 for row in both if float(row["run"].get("routed_pct") or 0) >= 100.0)
    designers = compare.get("designers") or {}              # the rows with a human layout: the designers' own boards beside
    if designers:                                            # v1.0.0's and the run's (the CHECKER's reading, 2026-12-12)
        rows_of = designers.get("rows")
        out[f"{name}.designers.rows"] = len(rows_of) if isinstance(rows_of, (list, tuple)) else rows_of
        for measure in ("routed_pct_mean", "score_mean"):
            for side in ("designers", "reference_v1", "v2"):
                value = (designers.get(measure) or {}).get(side)
                out[f"{name}.designers.{measure}.{side}"] = round(float(value), 2) if value is not None else None
    return out


def feature_figures(features: dict) -> dict:
    out = {"features.scenes_run": features.get("scenes_run"), "features.written": features.get("written", ""),
           "features.ok": bool(features.get("ok"))}
    for feature, entry in sorted((features.get("features") or {}).items()):
        results = entry.get("results") or []
        out[f"features.{feature}.state"] = entry.get("state", "")
        out[f"features.{feature}.scenes"] = entry.get("scenes", len(results))
        out[f"features.{feature}.negative_scenes"] = entry.get("negative_scenes")
        out[f"features.{feature}.not_as_expected"] = len(entry.get("not_as_expected") or [])
    return out


# --------------------------------------------------------------------------------------------- the tables
def rows_table(compare: dict) -> str:
    lines = ["| Row | State | Routed % v1.0.0 | Routed % now | DRC v1.0.0 | DRC now | Hard rules v1.0.0 | Hard rules now | "
             "Placed % v1.0.0 | Placed % now | Why |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for row in sorted(compare.get("rows") or [], key=lambda row: str(row.get("row"))):
        floor, run = row.get("floor") or {}, row.get("run") or {}
        cells = [f"`{row.get('row')}`", state_of(row)]
        for count in COUNTS:
            cells += [number(floor.get(count)), number(run.get(count))]
        cells.append(str(row.get("why") or row.get("by") or "").replace("|", "/")[:160])
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def sums_table(figs: dict, name: str) -> str:
    lines = ["| Rows | Count | With a board on both sides | Mean routed % v1.0.0 | Mean routed % now | Fully routed v1.0.0 | "
             "Fully routed now | DRC errors v1.0.0 | DRC errors now | Hard rules v1.0.0 | Hard rules now |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for stage, said in (("place", "place rows"), ("route", "route rows"), ("all", "all rows")):
        key = f"{name}.{stage}"
        lines.append("| " + " | ".join([
            said, number(figs.get(key + ".rows")), number(figs.get(key + ".rows_with_a_board_on_both_sides")),
            number(figs.get(key + ".floor.routed_mean")), number(figs.get(key + ".run.routed_mean")),
            number(figs.get(key + ".rows_fully_routed.floor")), number(figs.get(key + ".rows_fully_routed.run")),
            number(figs.get(key + ".floor.drc_errors")), number(figs.get(key + ".run.drc_errors")),
            number(figs.get(key + ".floor.hard_breaks")), number(figs.get(key + ".run.hard_breaks"))]) + " |")
    return "\n".join(lines) + "\n"


def features_table(features: dict) -> str:
    lines = ["| Feature | State | Scenes | Negative scenes | Not as expected |", "|---|---|---|---|---|"]
    for feature, entry in sorted((features.get("features") or {}).items()):
        unexpected = ", ".join(str(item if isinstance(item, str) else item.get("id", item)) for item in entry.get("not_as_expected") or [])
        lines.append(f"| {feature} | {entry.get('state', '')} | {number(entry.get('scenes'))} | "
                     f"{number(entry.get('negative_scenes'))} | {unexpected or 'none'} |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------------- the plots (Pillow)
def fonts():
    from PIL import ImageFont
    for folder in (ROOT / "vendor" / "report_pdf" / "site" / "reportlab" / "fonts",):
        if (folder / "Vera.ttf").is_file():
            return (ImageFont.truetype(str(folder / "Vera.ttf"), 22), ImageFont.truetype(str(folder / "Vera.ttf"), 17),
                    ImageFont.truetype(str(folder / "VeraBd.ttf"), 26) if (folder / "VeraBd.ttf").is_file()
                    else ImageFont.truetype(str(folder / "Vera.ttf"), 26))
    plain = ImageFont.load_default()
    return plain, plain, plain


def canvas(width: int, height: int, title: str):
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (width, height), INK["paper"])
    draw = ImageDraw.Draw(image)
    normal, small, bold = fonts()
    draw.text((40, 26), title, fill=INK["text"], font=bold)
    return image, draw, normal, small


def plot_states(figs: dict, name: str, target: Path, title: str) -> None:
    counts = [(state, int(figs.get(f"{name}.{state.replace(' ', '_')}") or 0)) for state in STATES]
    total = sum(count for _state, count in counts) or 1
    image, draw, normal, small = canvas(1600, 330, title)
    left, right, top, bottom = 40, 1560, 110, 200
    position = left
    for state, count in counts:
        if not count:
            continue
        width = (right - left) * count / total
        draw.rectangle([position, top, position + width, bottom], fill=INK[state])
        if width > 46:
            draw.text((position + 12, top + 30), str(count), fill=(255, 255, 255), font=normal)
        position += width
    position = left
    for state, count in counts:
        draw.rectangle([position, 246, position + 26, 272], fill=INK[state])
        said = {"above": "above the floor", "same": "at the floor", "below": "BELOW the floor"}.get(state, state)
        draw.text((position + 36, 246), f"{said}: {count}", fill=INK["text"], font=small)
        position += 370
    image.save(target, "PNG")


def plot_routed(compare: dict, target: Path, title: str) -> None:
    rows = [row for row in compare.get("rows") or [] if (row.get("floor") or {}).get("routed_pct") is not None
            or (row.get("run") or {}).get("routed_pct") is not None]
    rows.sort(key=lambda row: (float((row.get("floor") or {}).get("routed_pct") or 0.0), str(row.get("row"))))
    line_height = 30
    image, draw, normal, small = canvas(1600, 170 + line_height * max(1, len(rows)) + 70, title)
    left, right, top = 520, 1540, 120
    low = 0.0
    seen = [float(side.get("routed_pct")) for row in rows for side in (row.get("floor") or {}, row.get("run") or {})
            if side.get("routed_pct") is not None]
    if seen and min(seen) >= 40.0:
        low = 40.0

    def across(percent: float) -> float:
        return left + (right - left) * (max(low, min(100.0, percent)) - low) / (100.0 - low)

    for tick in range(int(low), 101, 10):
        draw.line([across(tick), top - 8, across(tick), top + line_height * len(rows)], fill=INK["grid"], width=1)
        draw.text((across(tick) - 16, top - 36), f"{tick}", fill=INK["faint"], font=small)
    for index, row in enumerate(rows):
        centre = top + line_height * index + line_height / 2
        floor, run = (row.get("floor") or {}).get("routed_pct"), (row.get("run") or {}).get("routed_pct")
        state = state_of(row)
        draw.text((40, centre - 11), str(row.get("row"))[:44], fill=INK["text"], font=small)
        if floor is not None and run is not None:
            draw.line([across(float(floor)), centre, across(float(run)), centre], fill=INK[state], width=3)
        if floor is not None:
            where = across(float(floor))
            draw.ellipse([where - 10, centre - 10, where + 10, centre + 10], outline=INK["floor"], width=3, fill=INK["paper"])
        if run is not None:                                      # the run's mark is smaller: the floor's ring shows round it
            where = across(float(run))
            draw.ellipse([where - 6, centre - 6, where + 6, centre + 6], fill=INK[state])
    base = top + line_height * len(rows) + 22
    draw.ellipse([40, base, 54, base + 14], outline=INK["floor"], width=3, fill=INK["paper"])
    draw.text((64, base - 4), "v1.0.0 (the floor)", fill=INK["text"], font=small)
    position = 330
    for state in STATES:
        draw.ellipse([position, base, position + 14, base + 14], fill=INK[state])
        draw.text((position + 24, base - 4), {"same": "now: at the floor", "above": "now: above", "below": "now: BELOW"}.get(state, "now: not compared"),
                  fill=INK["text"], font=small)
        position += 290
    draw.text((left, base + 30), "routed %", fill=INK["faint"], font=small)
    image.save(target, "PNG")


def plot_trend(history: list, target: Path, title: str) -> None:
    quick = [entry for entry in history if entry.get("set") == "quick"]
    image, draw, normal, small = canvas(1600, 520, title)
    left, right, top, bottom = 90, 1540, 110, 400
    if not quick:
        draw.text((left, top + 60), "no quick run is in results/history.jsonl yet", fill=INK["faint"], font=normal)
        image.save(target, "PNG")
        return
    tallest = max(len(entry.get("rows") or []) if isinstance(entry.get("rows"), (list, dict)) else int(entry.get("rows") or 0)
                  for entry in quick) or 1
    for tick in range(0, tallest + 1, max(1, tallest // 4)):
        height = bottom - (bottom - top) * tick / tallest
        draw.line([left - 8, height, right, height], fill=INK["grid"], width=1)
        draw.text((40, height - 10), str(tick), fill=INK["faint"], font=small)
    step = (right - left) / len(quick)
    for index, entry in enumerate(quick):
        total = len(entry.get("rows") or []) if isinstance(entry.get("rows"), (list, dict)) else int(entry.get("rows") or 0)
        parts = [("below", len(entry.get("below_floor") or [])), ("not compared", len(entry.get("not_compared") or [])),
                 ("above", len(entry.get("above_floor") or []))]
        parts.insert(1, ("same", max(0, total - sum(count for _state, count in parts))))
        base = bottom
        for state, count in parts:
            height = (bottom - top) * count / tallest
            if count:
                draw.rectangle([left + step * index + 6, base - height, left + step * (index + 1) - 6, base], fill=INK[state])
            base -= height
        draw.text((left + step * index + 6, bottom + 10), str(entry.get("time", ""))[5:16].replace("T", " "), fill=INK["faint"], font=small)
    position = left
    for state in STATES:
        draw.rectangle([position, 462, position + 22, 484], fill=INK[state])
        draw.text((position + 32, 462), {"same": "at the floor", "above": "above", "below": "BELOW"}.get(state, state), fill=INK["text"], font=small)
        position += 300
    image.save(target, "PNG")


def plot_features(features: dict, target: Path, title: str) -> None:
    entries = sorted((features.get("features") or {}).items())
    image, draw, normal, small = canvas(1600, 150 + 62 * max(1, len(entries)) + 40, title)
    left, right, top = 160, 1300, 110
    most = max([int(entry.get("scenes") or 0) for _feature, entry in entries] or [1]) or 1
    for index, (feature, entry) in enumerate(entries):
        centre = top + 62 * index
        scenes = int(entry.get("scenes") or 0)
        wrong = len(entry.get("not_as_expected") or [])
        draw.text((40, centre + 8), feature, fill=INK["text"], font=normal)
        width = (right - left) * scenes / most
        good = width * (scenes - wrong) / scenes if scenes else 0
        draw.rectangle([left, centre, left + good, centre + 40], fill=INK["pass"])
        if wrong:
            draw.rectangle([left + good, centre, left + width, centre + 40], fill=INK["fail"])
        draw.text((left + width + 16, centre + 8), f"{scenes - wrong} of {scenes} as expected ({entry.get('negative_scenes') or 0} negative)"
                  + ("" if entry.get("state") == "pass" else f" - {entry.get('state')}"), fill=INK["text"], font=small)
    image.save(target, "PNG")


# --------------------------------------------------------------------------------------------- the report from its template
PLACE = re.compile(r"\{\{(number|table|plot|pairs|part):([^}|]+)(?:\|([^}]*))?\}\}")


def fill(template: str, numbers: dict, out: Path, report_folder: Path) -> str:
    missing, parts_open = [], []

    def put(match):
        kind, key, more = match.group(1), match.group(2).strip(), (match.group(3) or "").strip()
        if kind == "number":
            if key not in numbers or numbers[key] is None:
                missing.append(f"number:{key}")
                return match.group(0)
            return number(numbers[key])
        if kind == "table":
            path = out / "tables" / (key + ".md")
            if not path.is_file():
                missing.append(f"table:{key}")
                return match.group(0)
            return path.read_text(encoding="utf-8").rstrip("\n")
        def picture(path: Path, caption: str) -> str:
            try:
                shown = path.resolve().relative_to(report_folder.resolve()).as_posix()
            except ValueError:
                shown = path.resolve().as_posix()
            return f"![{caption}]({shown})\n\n*{caption}*"

        if kind == "part":                                  # a part somebody wrote: its own placeholders are filled too
            path = out / "parts" / (key + ".md")
            if not path.is_file():
                missing.append(f"part:{key}")
                return match.group(0)
            if key in parts_open:
                missing.append(f"part:{key} (it names itself)")
                return match.group(0)
            parts_open.append(key)
            inner = PLACE.sub(put, path.read_text(encoding="utf-8").strip("\n"))
            parts_open.pop()
            return inner
        if kind == "pairs":                                 # every before / after picture drawn under that name
            drawn = read_json(out / "pairs" / (key + ".json"), None)
            if not isinstance(drawn, list):
                missing.append(f"pairs:{key}")
                return match.group(0)
            lost = [entry["file"] for entry in drawn if not (out / "images" / (entry["file"] + ".png")).is_file()]
            if lost:
                missing.extend(f"plot:{name}" for name in lost)
                return match.group(0)
            if not drawn:
                return more or "No before / after picture: no row has a board on both sides that differs in routed %."
            return "\n\n".join(picture(out / "images" / (entry["file"] + ".png"), entry["caption"]) for entry in drawn)
        path = out / "plots" / (key + ".png")
        if not path.is_file():
            path = out / "images" / (key + ".png")
        if not path.is_file():
            missing.append(f"plot:{key}")
            return match.group(0)
        return picture(path, more or key)

    text = PLACE.sub(put, template)
    if missing:
        raise SystemExit("REPORT NOT WRITTEN - placeholders without a value: " + ", ".join(sorted(set(missing))))
    return text


# --------------------------------------------------------------------------------------------- how it was built
def swarm_figures(root: Path) -> dict:
    """HOW IT WAS BUILT, counted from the swarm's own files - {"swarm.<key>": figure}: the tasks by their end, the verdicts
    (pass / fail), the decisions, the owner's orders; from swarm/EVENTS.jsonl the first event, the jobs started, the
    messages, the moves into the tree, the timed runs with their hours, the owner's pauses with theirs. A file that is
    not there gives no key: a report that names it is then not written (a placeholder without a value)."""
    from datetime import datetime
    out = {}
    tasks = (read_json(root / "swarm" / "TASKS.json", {}) or {}).get("tasks") or []
    if tasks:
        ends = {}
        for task in tasks:
            ends[task.get("status", "")] = ends.get(task.get("status", ""), 0) + 1
        verdicts = [entry.get("result") for task in tasks for entry in task.get("verifications") or []]
        out.update({"swarm.tasks": len(tasks), "swarm.tasks_complete": ends.get("complete", 0), "swarm.tasks_closed": ends.get("closed", 0),
                    "swarm.tasks_open": len(tasks) - ends.get("complete", 0) - ends.get("closed", 0),
                    "swarm.verdicts": len(verdicts), "swarm.verdicts_pass": verdicts.count("pass"),
                    "swarm.verdicts_fail": verdicts.count("fail"),
                    "swarm.verdicts_fail_percent": round(100.0 * verdicts.count("fail") / len(verdicts), 1) if verdicts else None})
    for key, name, pattern in (("swarm.decisions", "DECISIONS.md", r"(?m)^\| D-\d+ \|"), ("swarm.orders", "OWNER_ORDERS.md", r"(?m)^## \d+\. ")):
        try:
            out[key] = len(re.findall(pattern, (root / "swarm" / name).read_text(encoding="utf-8", errors="replace")))
        except OSError:
            pass

    def stamp(text):
        try:
            return datetime.fromisoformat(str(text))
        except (TypeError, ValueError):
            return None

    counts, first, last, open_at, hours = {}, None, None, {}, {"run": 0.0, "stop": 0.0}
    try:
        lines = (root / "swarm" / "EVENTS.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind, at = event.get("event", ""), stamp(event.get("time"))
        counts[kind] = counts.get(kind, 0) + 1
        if at is None:
            continue
        first, last = first or at, at
        for begins, ends_with, key in (("run_start", "run_end", "run"), ("stop", "resume", "stop")):
            if kind == begins:
                open_at[key] = at
            elif kind == ends_with and key in open_at:
                hours[key] += (at - open_at.pop(key)).total_seconds() / 3600.0
    if lines:
        out.update({"swarm.started": first.isoformat()[:16].replace("T", " ") if first else "", "swarm.last_event": last.isoformat()[:16].replace("T", " ") if last else "",
                    "swarm.days": round((last - first).total_seconds() / 86400.0, 1) if first and last else None,
                    "swarm.jobs": counts.get("job_start", 0), "swarm.messages": counts.get("message", 0),
                    "swarm.moves": counts.get("task_moved", 0), "swarm.timed_runs": counts.get("run_start", 0),
                    "swarm.timed_run_hours": round(hours["run"], 1), "swarm.pauses": counts.get("stop", 0),
                    "swarm.pause_hours": round(hours["stop"], 1)})
    return out


# --------------------------------------------------------------------------------------------- the switches
def kept_switches(root: Path) -> list:
    """The switches that are ON in this version: the list `kept` of knowledge/improvements.yaml (one line)."""
    try:
        text = (root / "knowledge" / "improvements.yaml").read_text(encoding="utf-8")
    except OSError:
        return []
    found = re.search(r"(?m)^kept:[ \t]*\[(.*?)\]", text)
    return [word.strip() for word in found.group(1).split(",") if word.strip()] if found else []


def switches(root: Path) -> list:
    """Every switch a task of v2 carries, in the order its first task was written: [{switch, phase, on, tasks: [ids],
    title, open: [ids of its tasks that are not in the tree], waits: what an off switch waits for | ""}]."""
    tasks = (read_json(root / "swarm" / "TASKS.json", {}) or {}).get("tasks") or []
    kept = set(kept_switches(root))
    rows = {}
    for task in tasks:
        name = task.get("switch")
        if not name or task.get("status") == "closed":
            continue
        row = rows.setdefault(name, {"switch": name, "phase": task.get("phase", ""), "on": name in kept, "tasks": [],
                                     "title": str(task.get("title", "")), "open": [], "waits": ""})
        row["tasks"].append(task.get("id", ""))
        if task.get("status") != "complete":
            row["open"].append(task.get("id", ""))
        waits = (task.get("switch_waits") or {}).get("for")
        if waits and not row["on"]:
            row["waits"] = str(waits)
    return list(rows.values())


def switches_table(rows: list) -> str:
    def cut(text: str, most: int) -> str:
        text = " ".join(str(text).split()).replace("|", "/")
        return text if len(text) <= most else text[:most - 3].rstrip() + "..."

    lines = ["| Switch | Feature | In this version | Tasks | What it is | An off switch waits for |", "|---|---|---|---|---|---|"]
    for row in rows:
        state = "ON" if row["on"] else ("off - not in the tree yet" if row["open"] and len(row["open"]) == len(row["tasks"]) else "off")
        lines.append(f"| `{row['switch']}` | {row['phase']} | {state} | {', '.join(row['tasks'])} | {cut(row['title'], 110)} | "
                     f"{cut(row['waits'], 140) if not row['on'] else ''} |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------------- before / after
def result_board(run_folder: Path, row: str):
    """The board a row's run published: <run folder>/<row>/out/<name>.kicad_pcb - None where the row left no board
    (KiCad's own backups and autosaves are no result)."""
    out = Path(run_folder) / row / "out"
    boards = sorted(path for path in out.glob("*.kicad_pcb")
                    if not path.name.startswith("_autosave") and "-bak" not in path.name) if out.is_dir() else []
    return boards[0] if boards else None


SIDE_BY_SIDE_FROM = 0.6            # a board's sheet at least this tall for its width: before and after stand SIDE BY SIDE


def beside(width: int, height: int) -> bool:
    """Do the two sheets of a pair stand side by side? A sheet that is about square or tall (the owner's 36 mm flight
    controller on one layer) - yes: both are seen at one glance and fit one page; a wide sheet stays above the other."""
    return height >= SIDE_BY_SIDE_FROM * width


def wrapped(words: str, fits, limit: float) -> list:
    """The words of a label in lines no wider than `limit` (`fits(text)` measures a line); a word alone may be wider."""
    lines, line = [], ""
    for word in str(words).split():
        longer = (line + " " + word).strip()
        if line and fits(longer) > limit:
            lines.append(line)
            line = word
        else:
            line = longer
    return lines + ([line] if line else [])


def pair_picture(before: Path, after: Path, target: Path, labels=("before", "after"), layers=None, width_px: int = 1800) -> Path:
    """ONE picture of two boards, each under its own head line: pcbx.report.board_image's sheet of each - a panel a copper
    layer, drawn from the board file with Pillow (no KiCad call, no window). A wide sheet: the first above the second.
    A sheet about square or tall (`beside`): the two SIDE BY SIDE at half the width, the labels above them in a band."""
    from PIL import Image, ImageDraw
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from pcbx import report as board_report
    target.parent.mkdir(parents=True, exist_ok=True)

    def sheet_of(board: Path, title: str, width: int):
        part = target.with_name(f"{target.stem}.part.png")
        board_report.board_image(str(board), part, layers=layers, title=title, width_px=width)
        with Image.open(part) as drawn:
            picture = drawn.convert("RGB")
        part.unlink()
        return picture

    gap = 12
    half = (width_px - gap) // 2
    first = sheet_of(before, "before", half)
    if beside(first.width, first.height):
        sheets = [first, sheet_of(after, "after", half)]
        font = board_report._font(18)
        measure = ImageDraw.Draw(Image.new("RGB", (8, 8)))
        said = [wrapped(label, lambda line: measure.textlength(line, font=font), half - 28) for label in labels]
        band = 12 + 24 * max(len(lines) for lines in said)
        sheet = Image.new("RGB", (sum(part.width for part in sheets) + gap, band + max(part.height for part in sheets)),
                          board_report.BACKGROUND)
        draw = ImageDraw.Draw(sheet)
        left = 0
        for part, lines in zip(sheets, said):
            for index, line in enumerate(lines):
                draw.text((left + 14, 8 + 24 * index), line, fill=board_report.TEXT, font=font)
            sheet.paste(part, (left, band))
            left += part.width + gap
    else:
        sheets = [sheet_of(before, labels[0], width_px), sheet_of(after, labels[1], width_px)]
        sheet = Image.new("RGB", (max(part.width for part in sheets), sum(part.height for part in sheets) + gap), board_report.BACKGROUND)
        top = 0
        for part in sheets:
            sheet.paste(part, (0, top))
            top += part.height + gap
    sheet.save(target, format="PNG")
    return target


def said_of(side: dict) -> str:
    """A side of a row in the picture's words: `74.26 % routed, 1 DRC error, 0 hard rules broken`."""
    errors, breaks = side.get("drc_errors"), side.get("hard_breaks")
    return (f"{number(side.get('routed_pct'))} % routed, {number(errors)} DRC error{'' if errors == 1 else 's'}, "
            f"{number(breaks)} hard rule{'' if breaks == 1 else 's'} broken")


def pairs_from_compare(compare: dict, name: str, out: Path, root: Path = ROOT, count: int = 3, layers=None) -> list:
    """BEFORE / AFTER of the rows that MOVED MOST: the `count` rows with the largest gain of routed % and the `count` with
    the largest loss, among the rows with a board on both sides - the floor's board first (v1.0.0), the run's second.
    A row whose board file is missing on a side is passed over and the next one is taken. -> what was drawn, and
    out/pairs/<name>.json says the same."""
    runs = root / "results" / "runs"
    floor_run = (compare.get("floor") or {}).get("run") or ""
    this_run = compare.get("rejudged_from") or compare.get("run") or ""
    both = [row for row in compare.get("rows") or [] if (row.get("floor") or {}).get("result") and (row.get("run") or {}).get("result")
            and state_of(row) != "not compared"                # (as the means: a row nobody compared is in no picture)
            and (row["floor"].get("routed_pct") is not None) and (row["run"].get("routed_pct") is not None)]
    moved = sorted(((float(row["run"]["routed_pct"]) - float(row["floor"]["routed_pct"]), row["row"], row) for row in both),
                   key=lambda item: (-item[0], item[1]))
    drawn = []
    for word, chosen in (("gain", [item for item in moved if item[0] > 0]), ("loss", [item for item in reversed(moved) if item[0] < 0])):
        rank = 0
        for points, row_name, row in chosen:
            if rank >= count:
                break
            before, after = result_board(runs / floor_run, row_name), result_board(runs / this_run, row_name)
            if before is None or after is None:
                continue
            rank += 1
            file = f"{name}_{word}_{rank}"
            pair_picture(before, after, out / "images" / (file + ".png"),
                         labels=(f"{row_name} - v1.0.0: {said_of(row['floor'])}", f"{row_name} - {name}: {said_of(row['run'])}"),
                         layers=layers)
            drawn.append({"file": file, "row": row_name, "kind": word, "points": round(points, 2),
                          "floor": {key: row["floor"].get(key) for key in ("routed_pct", "drc_errors", "hard_breaks")},
                          "run": {key: row["run"].get(key) for key in ("routed_pct", "drc_errors", "hard_breaks")},
                          "caption": f"{row_name}: v1.0.0 first ({said_of(row['floor'])}), {name} second ({said_of(row['run'])}) - "
                                     f"{'+' if points > 0 else ''}{number(round(points, 2))} points of routed %"})
    (out / "pairs").mkdir(parents=True, exist_ok=True)
    (out / "pairs" / f"{name}.json").write_text(json.dumps(drawn, indent=1), encoding="utf-8", newline="\n")
    return drawn


def pairs_from_list(entries: list, name: str, out: Path, root: Path = ROOT) -> list:
    """The pairs a person names (the feature scenes): [{"file", "before", "after", "before_label", "after_label", "caption",
    "layers"}] - the board paths from `root`. A board that is not there is an ERROR, never a pair left out silently."""
    drawn, missing = [], []
    for entry in entries:
        before, after = root / str(entry.get("before", "")), root / str(entry.get("after", ""))
        missing += [str(path) for path in (before, after) if not path.is_file()]
        if not (before.is_file() and after.is_file()):
            continue
        file = f"{name}_{entry['file']}"
        pair_picture(before, after, out / "images" / (file + ".png"),
                     labels=(entry.get("before_label") or "before", entry.get("after_label") or "after"), layers=entry.get("layers"))
        drawn.append({"file": file, "caption": entry.get("caption") or entry["file"], "before": entry["before"], "after": entry["after"]})
    if missing:
        raise SystemExit("PAIRS NOT DRAWN - no such board: " + ", ".join(missing))
    (out / "pairs").mkdir(parents=True, exist_ok=True)
    (out / "pairs" / f"{name}.json").write_text(json.dumps(drawn, indent=1), encoding="utf-8", newline="\n")
    return drawn


# --------------------------------------------------------------------------------------------- the command
def build(compare_path: Path, name: str, out: Path, root: Path = ROOT, fresh: bool = False, pairs: int = 0) -> dict:
    compare = read_json(compare_path)
    if not isinstance(compare, dict) or not isinstance(compare.get("rows"), list):
        raise SystemExit(f"{compare_path} is no compare document of bench/floor.py (no `rows`)")
    (out / "tables").mkdir(parents=True, exist_ok=True)
    (out / "plots").mkdir(parents=True, exist_ok=True)
    numbers = {} if fresh else (read_json(out / "numbers.json", {}) or {})
    figs = figures(compare, name)
    numbers.update(figs)
    floor = read_json(root / "results" / "floor.json", {}) or {}
    numbers["floor.engine"] = floor.get("engine", "")
    numbers["floor.rows"] = len(floor.get("rows") or {})
    features = read_json(root / "results" / "features.json", None)
    (out / "tables" / f"{name}_rows.md").write_text(rows_table(compare), encoding="utf-8", newline="\n")
    (out / "tables" / f"{name}_sums.md").write_text(sums_table(figs, name), encoding="utf-8", newline="\n")
    plot_states(figs, name, out / "plots" / f"{name}_states.png", f"{name}: {len(compare['rows'])} rows against v1.0.0's floor")
    plot_routed(compare, out / "plots" / f"{name}_routed.png", f"{name}: routed % row by row, v1.0.0 and now")
    if isinstance(features, dict):
        numbers.update(feature_figures(features))
        (out / "tables" / "features.md").write_text(features_table(features), encoding="utf-8", newline="\n")
        plot_features(features, out / "plots" / "features.png", "The feature tests: scenes that came out as expected")
    history = []
    for line in (root / "results" / "history.jsonl").read_text(encoding="utf-8", errors="replace").splitlines() \
            if (root / "results" / "history.jsonl").is_file() else []:
        try:
            history.append(json.loads(line))
        except ValueError:
            continue
    numbers["history.runs"] = len(history)
    numbers.update(swarm_figures(root))                       # how it was built, counted from the swarm's own files
    every = switches(root)                                    # every switch of v2: on in this version, or off and why
    (out / "tables" / "switches.md").write_text(switches_table(every), encoding="utf-8", newline="\n")
    numbers.update({"switches.total": len(every), "switches.on": sum(1 for row in every if row["on"]),
                    "switches.off": sum(1 for row in every if not row["on"]),
                    "switches.off_names": ", ".join(row["switch"] for row in every if not row["on"]) or "none"})
    if pairs > 0:                                             # before / after of the rows that moved most
        drawn = pairs_from_compare(compare, name, out, root=root, count=pairs)
        numbers[f"{name}.pairs"] = len(drawn)
        numbers[f"{name}.pairs_rows"] = ", ".join(entry["row"] for entry in drawn) if drawn else "none"
    plot_trend(history, out / "plots" / "quick_trend.png", "The quick set over time: rows above, at and below the floor")
    (out / "numbers.json").write_text(json.dumps(numbers, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
    return numbers


def selftest(work: Path) -> int:
    root = work / "root"
    (root / "results").mkdir(parents=True, exist_ok=True)
    floor_row = {"routed_pct": 80.0, "placed_pct": 100.0, "unconnected": 20, "drc_errors": 1, "hard_breaks": 0, "result": True}
    rows = [{"row": "a.route", "state": "above", "why": "routed % above the band", "floor": dict(floor_row),
             "run": dict(floor_row, routed_pct=90.0, unconnected=10, drc_errors=0)},
            {"row": "b.route", "state": "same", "why": "the floor's bytes", "floor": dict(floor_row, routed_pct=100.0, unconnected=0),
             "run": dict(floor_row, routed_pct=100.0, unconnected=0)},
            {"row": "c.place", "state": "below_floor", "why": "one hard rule more", "floor": dict(floor_row),
             "run": dict(floor_row, hard_breaks=1)},
            {"row": "d.place", "state": "not_compared", "why": "a clock row", "floor": dict(floor_row), "run": dict(floor_row, routed_pct=85.0)}]
    compare = {"run": "planted.rejudged", "rejudged_from": "planted", "label": "planted", "verdict": "BELOW THE FLOOR",
               "floor": {"run": "floor_a"}, "rows": rows}
    # the boards of a.route on both sides (a small board of the tree, twice) - and of d.place, the row nobody compared
    small = sorted((ROOT / "bench" / "boards" / "pw_test1" / "route").glob("*.kicad_pcb"))
    for run_name in ("floor_a", "planted"):
        for row_name in ("a.route", "d.place"):
            folder = root / "results" / "runs" / run_name / row_name / "out"
            folder.mkdir(parents=True, exist_ok=True)
            if small:
                (folder / "board.kicad_pcb").write_bytes(small[0].read_bytes())
    (root / "compare.json").write_text(json.dumps(compare), encoding="utf-8")
    (root / "results" / "floor.json").write_text(json.dumps({"engine": "v1.0.0", "rows": {row["row"]: row["floor"] for row in rows}}), encoding="utf-8")
    (root / "results" / "features.json").write_text(json.dumps({"scenes_run": 3, "ok": False, "features": {
        "F1": {"state": "pass", "scenes": 2, "negative_scenes": 1, "not_as_expected": []},
        "F2": {"state": "fail", "scenes": 1, "negative_scenes": 0, "not_as_expected": ["plane_under_every_via"]}}}), encoding="utf-8")
    (root / "results" / "history.jsonl").write_text(json.dumps({"time": "2026-12-08T16:00:00+05:30", "set": "quick", "rows": ["a", "b", "c"],
                                                                 "below_floor": [], "above_floor": ["a"], "not_compared": []}) + "\n", encoding="utf-8")
    (root / "swarm").mkdir(exist_ok=True)
    (root / "knowledge").mkdir(exist_ok=True)
    (root / "knowledge" / "improvements.yaml").write_text("kept: [L-1, V2-ON]\n", encoding="utf-8")
    (root / "swarm" / "TASKS.json").write_text(json.dumps({"tasks": [
        {"id": "A-1", "status": "complete", "phase": "F1", "switch": "V2-ON", "title": "a kept | change"},
        {"id": "A-2", "status": "complete", "phase": "F1", "switch": "V2-ON", "title": "its second task"},
        {"id": "B-1", "status": "complete", "phase": "F2", "switch": "V2-WAITS", "title": "in the tree, off",
         "switch_waits": {"switch": "V2-WAITS", "for": "its two rows at night"}},
        {"id": "B-2", "status": "done", "phase": "F2", "switch": "V2-OPEN", "title": "not in the tree"},
        {"id": "B-3", "status": "closed", "phase": "F2", "switch": "V2-GONE", "title": "given up"}]}), encoding="utf-8")
    (root / "swarm" / "DECISIONS.md").write_text("| D-001 | a | b |\n| D-002 | a | b |\nno row\n", encoding="utf-8")
    (root / "swarm" / "OWNER_ORDERS.md").write_text("# orders\n## 1. 2026-12-06 - a\n## 2. 2026-12-07 - b\n### 12. no order\n", encoding="utf-8")
    (root / "swarm" / "EVENTS.jsonl").write_text("\n".join(json.dumps(event) for event in (
        {"event": "job_start", "time": "2026-12-07T00:00:00+05:30"}, {"event": "run_start", "time": "2026-12-07T01:00:00+05:30"},
        {"event": "run_end", "time": "2026-12-07T03:30:00+05:30"}, {"event": "stop", "time": "2026-12-07T04:00:00+05:30"},
        {"event": "resume", "time": "2026-12-07T05:00:00+05:30"}, {"event": "task_moved", "time": "2026-12-08T00:00:00+05:30"})) + "\nno json\n",
        encoding="utf-8")
    out = work / "report_build"
    numbers = build(root / "compare.json", "planted", out, root=root, fresh=True, pairs=3)
    drawn = read_json(out / "pairs" / "planted.json", None)
    checks = {
        "four rows": numbers["planted.rows"] == 4,
        "one above, one same, one below, one not compared": [numbers[f"planted.{state}"] for state in ("above", "same", "below", "not_compared")] == [1, 1, 1, 1],
        "the clock row is in no mean": numbers["planted.all.rows_with_a_board_on_both_sides"] == 3,
        "mean routed % of the route rows": (numbers["planted.route.floor.routed_mean"], numbers["planted.route.run.routed_mean"]) == (90.0, 95.0),
        "the best gain is named": (numbers["planted.all.best_gain_row"], numbers["planted.all.best_gain_points"]) == ("a.route", 10.0),
        "the feature that failed is said": numbers["features.F2.state"] == "fail" and numbers["features.F2.not_as_expected"] == 1,
        "four plots": all((out / "plots" / name).stat().st_size > 2000 for name in
                          ("planted_states.png", "planted_routed.png", "quick_trend.png", "features.png")),
        "the rows' table has a line a row": (out / "tables" / "planted_rows.md").read_text(encoding="utf-8").count("\n") == 6,
    }
    template = ("# planted\n\n{{number:planted.rows}} rows: {{number:planted.above}} above, {{number:planted.below}} below "
                "({{number:planted.below_rows}}).\n\n{{table:planted_sums}}\n\n{{plot:planted_routed|Figure 1 - routed % row by row}}\n")
    text = fill(template, numbers, out, work)
    checks["the template is filled"] = "4 rows: 1 above, 1 below (c.place)" in text and "| route rows | 2 |" in text \
        and "![Figure 1 - routed % row by row](report_build/plots/planted_routed.png)" in text and "*Figure 1 - routed % row by row*" in text
    try:
        fill("{{number:planted.nothing}} {{table:none}}", numbers, out, work)
        checks["a placeholder without a value is an error"] = False
    except SystemExit as stop:
        checks["a placeholder without a value is an error"] = "number:planted.nothing" in str(stop) and "table:none" in str(stop)
    # before / after: ONE picture - the row that gained; the row nobody compared and the rows without a board are in none
    checks["the row that gained has its before / after picture"] = bool(small) and isinstance(drawn, list) \
        and [(entry["file"], entry["row"], entry["points"]) for entry in drawn] == [("planted_gain_1", "a.route", 10.0)] \
        and (out / "images" / "planted_gain_1.png").stat().st_size > 5000 and numbers["planted.pairs"] == 1
    if drawn:
        filled = fill("{{pairs:planted}}", numbers, out, work)
        checks["the pairs stand in the report with their captions"] = \
            "](report_build/images/planted_gain_1.png)" in filled and "80 % routed, 1 DRC error, 0 hard rules broken" in filled \
            and "+10 points of routed %" in filled
    table = (out / "tables" / "switches.md").read_text(encoding="utf-8")
    checks["every switch stands in one table: on, off and what it waits for, not in the tree"] = \
        [numbers[key] for key in ("switches.total", "switches.on", "switches.off", "switches.off_names")] == [3, 1, 2, "V2-WAITS, V2-OPEN"] \
        and "| `V2-ON` | F1 | ON | A-1, A-2 | a kept / change |  |" in table \
        and "| `V2-WAITS` | F2 | off | B-1 | in the tree, off | its two rows at night |" in table \
        and "| `V2-OPEN` | F2 | off - not in the tree yet | B-2 |" in table and "V2-GONE" not in table
    checks["how it was built is counted from the swarm's own files"] = \
        [numbers.get("swarm." + key) for key in ("tasks", "tasks_complete", "tasks_closed", "tasks_open", "verdicts", "decisions",
                                                 "orders", "jobs", "moves", "timed_runs", "timed_run_hours", "pauses",
                                                 "pause_hours", "days", "started")] == \
        [5, 3, 1, 1, 0, 2, 2, 1, 1, 1, 2.5, 1, 1.0, 1.0, "2026-12-07 00:00"]
    (out / "parts").mkdir(exist_ok=True)
    (out / "parts" / "builder.md").write_text("### A part\n\n{{number:planted.rows}} rows were read.\n", encoding="utf-8")
    (out / "parts" / "loop.md").write_text("{{part:loop}}\n", encoding="utf-8")
    checks["a part somebody wrote stands in the report with its own figures filled"] = \
        fill("before\n\n{{part:builder}}\n\nafter", numbers, out, work) == "before\n\n### A part\n\n4 rows were read.\n\nafter"
    for words, said in (("{{part:nobody}}", "part:nobody"), ("{{part:loop}}", "it names itself")):
        try:
            fill(words, numbers, out, work)
            checks["a part that is missing or names itself is an error: " + said] = False
        except SystemExit as stop:
            checks["a part that is missing or names itself is an error: " + said] = said in str(stop)
    (out / "pairs" / "empty.json").write_text("[]", encoding="utf-8")
    checks["no pair drawn is said in a sentence"] = fill("{{pairs:empty}}", numbers, out, work).startswith("No before / after picture")
    try:
        fill("{{pairs:never_drawn}}", numbers, out, work)
        checks["pairs that were never drawn are an error"] = False
    except SystemExit as stop:
        checks["pairs that were never drawn are an error"] = "pairs:never_drawn" in str(stop)
    checks["a square or tall sheet stands beside its twin, a wide one above it; a label is wrapped to its half"] = \
        beside(894, 954) and beside(894, 537) and not beside(894, 300) \
        and wrapped("one two three four", len, 9) == ["one two", "three", "four"] and wrapped("", len, 9) == []
    if small:
        from PIL import Image
        with Image.open(out / "images" / "planted_gain_1.png") as picture:
            checks["a drawn pair is as wide as it was asked for, whichever way it is laid"] = 1700 <= picture.width <= 1800
    try:
        pairs_from_list([{"file": "x", "before": "no/such.kicad_pcb", "after": "no/such.kicad_pcb"}], "named", out, root=root)
        checks["a named pair without its board is an error"] = False
    except SystemExit as stop:
        checks["a named pair without its board is an error"] = "no such board" in str(stop)
    print(json.dumps({"ok": all(checks.values()), "checks": checks, "work": str(work)}, indent=1))
    return 0 if all(checks.values()) else 1


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--compare", default=None, help="the run's compare document (bench/floor.py compare)")
    parser.add_argument("--name", default="run", help="the run's name in the keys, the tables and the plots (m1, final, ...)")
    parser.add_argument("--out", default=str(ROOT / "report_build"))
    parser.add_argument("--template", default=None)
    parser.add_argument("--report", default=None)
    parser.add_argument("--fresh", action="store_true", help="numbers.json is begun anew")
    parser.add_argument("--pairs", type=int, default=0, help="with --compare: before / after pictures of the N rows that "
                                                             "gained most and the N that lost most routed %%")
    parser.add_argument("--pair-list", default=None, help="a JSON list of named pairs (module text): drawn under --name")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--work", default=None)
    args = parser.parse_args(arguments)
    if args.selftest:
        work = Path(args.work) if args.work else ROOT / "tmp" / "make_report_selftest"
        work.mkdir(parents=True, exist_ok=True)
        return selftest(work)
    out = Path(args.out)
    numbers = read_json(out / "numbers.json", {}) or {}
    if args.compare:
        numbers = build(Path(args.compare), args.name, out, fresh=args.fresh, pairs=args.pairs)
    if args.pair_list:
        listed = read_json(args.pair_list)
        if not isinstance(listed, list):
            raise SystemExit(f"{args.pair_list} is no JSON list of pairs")
        drawn = pairs_from_list(listed, args.name, out)
        numbers[f"{args.name}.pairs"] = len(drawn)
        (out / "numbers.json").write_text(json.dumps(numbers, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
    if args.template:
        if not args.report:
            raise SystemExit("--template wants --report: where the filled report is written")
        report = Path(args.report)
        text = fill(Path(args.template).read_text(encoding="utf-8"), numbers, out, report.resolve().parent)
        report.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps({"ok": True, "out": str(out), "numbers": len(numbers), "report": args.report}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
