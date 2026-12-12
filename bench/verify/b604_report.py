"""
bench/verify/b604_report.py - CHECKER-B: writes results/verify/B-604.md from the data of my measurement of task B-604
(the plugin's result window: no form of the verdict line is cut, the line and the report button say what is there, a 1 is
called a verdict only where that is true, the seconds of the first line are the run's own).

    python bench/verify/b604_report.py --copy tmp/builder-c/engine_b604 --verdict PASS --notes tmp/checker-b/b604_notes.json

It measures nothing: it reads results/verify_data/B-604/<copy>/ (wrap.json, checks.json, seconds.json, tests.json and
closing.json - bench/verify/b604_wrap.py), results/verify_data/B-603/<copy>/stop.json (bench/verify/b603_stop.py),
results/verify_data/B-602/<copy>/ (compare.json, second.json - bench/verify/b602_push.py), the state files of my jobs
(tmp/checker-b/jobs/<name>.json) and MY READINGS (the notes file: the README's sentences, the tests' sources, the changed
tests, what an older instrument asks that this task has changed on purpose). It refuses the word PASS when a counted check
of the judged copy is not as asked, a reading says 'not ok', or the copy's files are no longer the judged bytes.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_604 = ROOT / "results" / "verify_data" / "B-604"
DATA_603 = ROOT / "results" / "verify_data" / "B-603"
DATA_602 = ROOT / "results" / "verify_data" / "B-602"
JOBS = ROOT / "tmp" / "checker-b" / "jobs"
REPORT = ROOT / "results" / "verify" / "B-604.md"
PHASE6 = ROOT / "results" / "verify" / "phase6_verification.md"
OUTPUTS = ("pcbx/plugin/pcbx_kicad/action.py", "pcbx/plugin/pcbx_kicad/launcher.py", "pcbx/tests/test_plugin_shell.py",
           "pcbx/plugin/README.md")
ALSO = ("pcbx/tests/test_plugin_engine.py", "pcbx/plugin/push.py")
SCRIPTS = ("bench/verify/b604_wrap.py", "bench/verify/b604_report.py", "bench/verify/b603_stop.py", "bench/verify/b602_push.py")
JOB_NAMES = {"wrap": "b604_wrap", "checks": "b604_checks", "seconds": "b604_seconds", "tests": "b604_tests", "stop": "b604_stop",
             "all": "b604_push_all", "second": "b604_push_second", "closing": "b604_closing"}
JOB_WHAT = {"wrap": "`b604_wrap.py wrap`: every form of the line at three text scales and four widths, both sides",
            "checks": "`b604_wrap.py checks`: real `pcbx check` / `pcbx rules` runs, a broken install, an end from outside - line and button "
                      "against the run folder, both sides",
            "seconds": "`b604_wrap.py seconds`: the seconds of the first line, asked at the end and later, both sides",
            "tests": "`b604_wrap.py tests`: the builder's two test modules on the copy, its shell tests over the tree's two files and over "
                     "the bytes of 00:25 and of 00:54",
            "stop": "`b603_stop.py measure`: B-603's accept again on these bytes",
            "all": "`b602_push.py --base before_b602 all`: B-602's accept again on these bytes",
            "second": "`b602_push.py --base before_b602 second`: the builder's modules in B-602's harness, my red copies, B-600's look",
            "closing": "`b604_wrap.py closing`: the run window with a parent frame of the probe, eight cases, each closed by Close and by "
                       "X - what is left alive of the plugin after the close, both sides (a finding, no accept point)"}


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12] if Path(path).is_file() else "-"


def load(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).is_file() else {}


def cell(text) -> str:
    return str(text).replace("|", "/").replace("\n", " ")


def table(head, rows) -> list:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(cell(item) for item in row) + " |" for row in rows] + [""]


def short(text, limit=150) -> str:
    text = " ".join(str(text if text is not None else "").split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def lines_changed(old: Path, new: Path) -> str:
    if not old.is_file() or not new.is_file():
        return "new file" if new.is_file() else "-"
    first, second = old.read_text(encoding="utf-8").splitlines(), new.read_text(encoding="utf-8").splitlines()
    plus = minus = 0
    for line in difflib.unified_diff(first, second, lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            plus += 1
        elif line.startswith("-") and not line.startswith("---"):
            minus += 1
    return f"+{plus} -{minus}" if plus or minus else "the same bytes" if old.read_bytes() == new.read_bytes() else "line ends only"


def job_row(name: str, what: str) -> list:
    state = load(JOBS / f"{name}.json")
    return [f"`{state.get('job_id', name + ' (no state file)')}`", str(state.get("started", "-"))[11:19], state.get("seconds", "-"),
            state.get("peak_mb", "-"), state.get("exit_code", "-"), state.get("tree", "-"), what]


def by_point(checks: list) -> str:
    counts: dict = {}
    for entry in checks:
        if entry.get("counts", True):
            counted = counts.setdefault(entry.get("point", "?"), [0, 0])
            counted[0] += 1
            counted[1] += bool(entry.get("ok"))
    return ", ".join(f"{point} {ok} of {total}" for point, (total, ok) in sorted(counts.items())) or "none"


def explained(not_ok: list, reasons: dict) -> tuple:
    """(the checks of an older instrument that are not as asked AND named in my notes with a reason, the others)"""
    named = [entry for entry in not_ok if any(key in entry.get("what", "") for key in (reasons or {}))]
    return named, [entry for entry in not_ok if entry not in named]


def reason_of(entry: dict, reasons: dict) -> str:
    return next((reason for key, reason in (reasons or {}).items() if key in entry.get("what", "")), "")


def explained_lines(named: list, reasons: dict) -> list:
    """The explained checks, grouped by their reason: the reason once, each check with its detail under it."""
    lines, groups = [], {}
    for entry in named:
        groups.setdefault(reason_of(entry, reasons), []).append(entry)
    for reason, entries in groups.items():
        lines.append(f"  - EXPLAINED ({len(entries)} check{'s' if len(entries) != 1 else ''}): {reason}:")
        for entry in entries:
            lines.append(f"    - {entry.get('point')} '{entry['what']}': {short(entry.get('detail'), 200)}")
    return lines


def seen_at(side: dict, case: str, moment: str, width: str) -> dict:
    return (((side.get("cases") or {}).get(case) or {}).get(moment) or {}).get(width) or {}


def row_at(rows: list, key: str) -> dict:
    return next((row for row in rows if row["key"] == key), {})


def fit(row: dict) -> str:
    if not row:
        return "-"
    cut = "no_line_is_cut" in (row.get("not_ok") or [])
    return f"{row['lines']} line{'s' if row['lines'] != 1 else ''}, {row['widest_line_px']} / {row['room_px']} px" + (" **CUT**" if cut else "")


def report(copy: Path, verdict: str, notes_file: Path, out_file: Path, job_names: dict) -> int:
    name = copy.name
    where = copy.relative_to(ROOT).as_posix()
    wrap, checks, seconds, tests = (load(DATA_604 / name / f"{part}.json") for part in ("wrap", "checks", "seconds", "tests"))
    stop, compare, second = load(DATA_603 / name / "stop.json"), load(DATA_602 / name / "compare.json"), load(DATA_602 / name / "second.json")
    closing = load(DATA_604 / name / "closing.json")
    closing_judged = closing.get("judged") or {}
    closing_seen = bool((closing_judged.get("candidate") or {}).get("rows")) and not (closing_judged.get("candidate") or {}).get("error")
    notes = load(notes_file) if notes_file else {}
    outgrown = notes.get("outgrown") or {}
    stop_counted = [entry for entry in stop.get("checks", []) if entry.get("counts", True)]
    stop_named, stop_left = explained([entry for entry in stop_counted if not entry["ok"]], outgrown.get("stop"))
    compare_named, compare_left = explained([entry for entry in compare.get("checks", []) if not entry["ok"]], outgrown.get("compare"))
    second_named, second_left = explained([entry for entry in second.get("checks", []) if not entry["ok"]], outgrown.get("second"))
    readings = [entry for group in ("readme", "tests_read", "changed_tests_read", "other_read") for entry in notes.get(group) or []]
    readings_not_ok = [entry for entry in readings if entry.get("ok") is False]
    current = {item: sha(copy / item) for item in OUTPUTS + ALSO}
    judged_two = dict(((wrap.get("sides") or {}).get("candidate") or {}).get("files") or {})
    same_bytes = bool(judged_two) and all(current.get(item) == value for item, value in judged_two.items()) \
        and all((load(DATA_604 / name / f"{part}.json").get("sides", {}).get("candidate", {}).get("files") or judged_two) == judged_two
                for part in ("checks", "seconds", "closing"))
    tests_files = tests.get("files") or {}
    same_tests = all(current.get(item) == pair[1] for item, pair in tests_files.items()) if tests_files else False
    green = bool(wrap.get("ok")) and bool(checks.get("ok")) and bool(seconds.get("ok")) and bool(tests.get("ok")) \
        and bool(stop_counted) and not stop_left and bool(compare.get("checks")) and not compare_left \
        and bool(second.get("checks")) and not second_left and bool(readings) and not readings_not_ok and same_bytes and same_tests \
        and closing_seen
    if verdict.upper().startswith("PASS") and not green:
        print(f"NOT WRITTEN: the word PASS is refused - wrap ok {wrap.get('ok')}, checks ok {checks.get('ok')}, seconds ok {seconds.get('ok')}, "
              f"tests ok {tests.get('ok')}; B-603's instrument: {len(stop_left)} not as asked and not explained (of {len(stop_counted)}); "
              f"B-602's: {len(compare_left)} (of {len(compare.get('checks', []))}); the second job: {len(second_left)} (of "
              f"{len(second.get('checks', []))}); readings: {len(readings)} with {len(readings_not_ok)} not ok; the copy's files are the "
              f"judged bytes: {same_bytes} / {same_tests}; the closing probe's data are there: {closing_seen}")
        return 1
    out = []
    add = out.append
    sides_wrap = wrap.get("sides") or {}
    judged_wrap = (wrap.get("judged") or {}).get("sides") or {}
    rows_wrap = wrap.get("rows") or {}
    words = (wrap.get("judged") or {}).get("words_against_the_tree") or {}
    scales = [f"{scale:.2f}" for scale in wrap.get("scales") or []]
    widths = [str(width) for width in wrap.get("widths") or []]
    add("# B-604 - the plugin's result window: no form of the verdict line is cut, the line and the report button say what is in the "
        "run folder, a 1 is called a verdict only where that is true, the seconds of the first line are the run's own: verification "
        "by CHECKER-B (own measurement), with the looks again at B-603, B-602 and B-600 and one finding beside them (what is left "
        "alive of the plugin after its run window was closed)")
    add("")
    add(f"Written {time.strftime('%Y-%m-%d %H:%M')} from `results/verify_data/B-604/{name}/`, `results/verify_data/B-603/{name}/` and "
        f"`results/verify_data/B-602/{name}/` by `python bench/verify/b604_report.py --copy {where}`. Task B-604 (BUILDER-C, phase 6): "
        f"the repair of what I measured on B-603's bytes (the stopped forms of the verdict line were cut at the window's own width) "
        f"and of what CHECKER-V saw in the real window (F2: after a check the line said 'see the report' and the button 'Open the "
        f"report' opened check.json; F3: the seconds of the first line were counted anew at the push), in NINE accept points as "
        f"they stood when the builder called `done`.")
    add("")
    add(f"**THE COPY JUDGED: `{where}`**")
    add("")
    add(f"**Verdict: {verdict}**")
    add("")
    cand, tree = judged_wrap.get("candidate") or {}, judged_wrap.get("tree") or {}
    add(f"In one paragraph: the window was built in KiCad's own Python and never shown; at three text scales (simulated) and four "
        f"widths the copy's status line was read in {cand.get('measurements', '-')} places - {cand.get('failed', '-')} not as asked "
        f"(the tree's two files: {tree.get('failed', '-')} of {tree.get('measurements', '-')}); after real `pcbx check` and `pcbx rules` "
        f"runs, a broken install and a check ended from outside the line and the button were held against the run folder in "
        f"{((checks.get('judged') or {}).get('candidate') or {}).get('cases', '-')} cases - "
        f"{((checks.get('judged') or {}).get('candidate') or {}).get('failed', '-')} not as asked (the tree: "
        f"{((checks.get('judged') or {}).get('tree') or {}).get('failed', '-')}); the seconds of the first line were asked at the end of "
        f"three runs and later - {((seconds.get('judged') or {}).get('candidate') or {}).get('failed', '-')} of "
        f"{((seconds.get('judged') or {}).get('candidate') or {}).get('cases', '-')} runs not as asked (the tree: "
        f"{((seconds.get('judged') or {}).get('tree') or {}).get('failed', '-')}); the builder's tests: {len(tests.get('checks', []))} "
        f"checks of mine, {len(tests.get('not_ok', []))} not as asked. BESIDE THE NINE POINTS, asked by the coordinator 01:21 (the real "
        f"window's menus): with a parent frame of the probe the run window was closed {(closing_judged.get('candidate') or {}).get('cases', '-')} "
        f"times (eight cases, each by Close and by X) - {(closing_judged.get('candidate') or {}).get('failed', '-')} closings left "
        f"something of the plugin alive (the tree's two files: {(closing_judged.get('tree') or {}).get('failed', '-')} of "
        f"{(closing_judged.get('tree') or {}).get('cases', '-')}) - section 10. What is NOT measured stands in section 11.")
    add("")
    # ------------------------------------------------------------------------------------------------ 0
    add("## 0. The files that were judged")
    add("")
    rows = []
    for item in OUTPUTS + ALSO:
        rows.append([f"`{item}`", sha(ROOT / item), current[item], lines_changed(ROOT / item, copy / item),
                     "an output of B-604" if item in OUTPUTS else "not an output: must be the tree's bytes"])
    out.extend(table(["File", "The tree", "The copy", "Lines changed", ""], rows))
    other = sorted(path.relative_to(copy).as_posix() for path in (copy / "pcbx").rglob("*")
                   if path.is_file() and "__pycache__" not in path.parts and "_runs" not in path.parts
                   and path.relative_to(copy).as_posix() not in OUTPUTS
                   and sha(path) != sha(ROOT / path.relative_to(copy)))
    add(f"Every other file of the copy's `pcbx/` against the tree's (the tests' scratch `pcbx/_runs/` aside): {len(other)} unlike"
        + (f" - {other[:12]}" if other else "") + ".")
    add("")
    if notes.get("done_note"):
        add(f"The builder's `done`: {notes['done_note']}")
        add("")
    # ------------------------------------------------------------------------------------------------ 1
    add("## 1. How it was measured")
    add("")
    system = sides_wrap.get("candidate") or sides_wrap.get("tree") or {}
    add(f"- **My own instrument**, `bench/verify/b604_wrap.py` (it imports the fixtures of `b602_push.py` and `b603_stop.py`): on EACH side - "
        f"the tree's `action.py` / `launcher.py` as they stand, and the copy's - `action.RunWindow` is built in KiCad's own Python "
        f"(`pcbx.kicad.run_python`: Python {system.get('python')}, wx {system.get('wx')}) and NEVER SHOWN; its timer is stopped and "
        f"every tick is the probe's own call (only in the closing probe of section 10 the window's own timer ticks); before each "
        f"reading an event loop of the probe's own takes what a handler had put "
        f"off ({(system.get('breathe') or {}).get('way')}). `KICAD_API_SOCKET` names a pipe that does not exist: nothing here "
        f"talks to a running KiCad.")
    add(f"- **The text scale is SIMULATED**: the font of every control is scaled by 1.25 / 1.50 right after the window is built, "
        f"before any line is set; the process is not DPI-aware (system DPI {system.get('system_dpi')}, screen "
        f"{system.get('screen_px')}), so the frame keeps the pixel size the plugin gives it. It is not a Windows session at that scale.")
    add(f"- **Each form is read as it stands** the moment the line was set (the window at its own width, no size event after it) and "
        f"after a resize to {', '.join(widths)} px; counted for every reading: no line wider than the room the window gives the "
        f"status control, the control inside the panel and above the text box with all its lines, the text box above the buttons, "
        f"every button with a width and the row of buttons inside the panel, nothing shown; for a verdict also: the lines joined "
        f"are the sentence the window keeps, and the text box begins with it.")
    add("- **Real runs**: `pcbx check` on a copy of the human's board of public_devobordo and on the unrouted synth_led_2layer board, "
        "`pcbx rules`, each started by the side's own `launcher.start` as the button starts it; a `check` and a `route` over a "
        "BROKEN INSTALL (a home whose `pcbx/__main__.py` imports a module that is not there and whose environment is a copy of "
        "ES's venv launcher: Python's own exit code 1 before pcbx's main runs); the real `pcbx check` ENDED FROM OUTSIDE after one "
        "second (taskkill on its own process tree - not the Stop button, the plugin is not told). The frozen projects were copied "
        f"first and stood untouched: {checks.get('the_frozen_projects_untouched')}.")
    add(f"- **Both sides stood still** during every probe (wrap {wrap.get('stood_still')}, checks {checks.get('stood_still')}, seconds "
        f"{seconds.get('stood_still')}, closing {closing.get('stood_still')}); the jobs and their END lines are in section 12.")
    add("")
    # ------------------------------------------------------------------------------------------------ 2
    add("## 2. Accept (1) and (2): no form of the verdict line is cut - at the window's own width, at every resize, at three text scales")
    add("")
    rows = []
    for label in ("tree", "candidate"):
        entry = judged_wrap.get(label) or {}
        per_scale = {}
        for row in rows_wrap.get(label) or []:
            scale = row["key"].split(" | ")[0]
            counted = per_scale.setdefault(scale, [0, 0, 0, 0])
            counted[0] += 1
            counted[1] += bool(row["not_ok"])
            counted[2] += "no_line_is_cut" in row["not_ok"]
            counted[3] = max(counted[3], row["lines"])
        for scale in scales:
            total, failed, cut, most = per_scale.get(scale, [0, 0, 0, 0])
            rows.append(["the tree's two files" if label == "tree" else "**the copy**", scale, total, failed, cut, most,
                         entry.get("error") or "none"])
    out.extend(table(["Side", "Text scale", "Readings", "NOT as asked", "of them: a line is CUT", "Most lines of a status line", "Error"], rows))
    add("The forms, each as it stood the moment the line was set at the window's own width (lines, the widest line against the room "
        "the window gives it), and the copy's line after the resizes:")
    add("")
    for scale in scales:
        add(f"**Text scale {scale}**")
        add("")
        rows = []
        forms = []
        for stopped in ("none", "lost", "cut", "whole", "whole of a refused run", "old"):
            for moment in ("stopped, the seconds as they come", "stopped, the seconds set to 3600"):
                forms.append((f"stopped, {stopped}" + (" (3600 s)" if "3600" in moment else ""), f"{scale} | stopped | {stopped} | {moment}"))
        ended = [row for row in rows_wrap.get("tree") or [] if row["key"].startswith(f"{scale} | ended by itself | ") and row["key"].endswith("| as it stands")]
        if ended:
            longest = max(ended, key=lambda row: row["widest_line_px"])
            forms.append(("the longest verdict of a run that ended by itself on the tree: " + longest["key"].split(" | ")[2],
                          " | ".join(longest["key"].split(" | ")[:4])))
        ended = [row for row in rows_wrap.get("candidate") or [] if row["key"].startswith(f"{scale} | ended by itself | ") and row["key"].endswith("| as it stands")]
        if ended:
            longest = max(ended, key=lambda row: row["widest_line_px"] * row["lines"])
            form = ("the longest verdict of a run that ended by itself on the copy: " + longest["key"].split(" | ")[2],
                    " | ".join(longest["key"].split(" | ")[:4]))
            if form[1] not in [key for _title, key in forms]:
                forms.append(form)
        for title, key in forms:
            rows.append([title, fit(row_at(rows_wrap.get("tree") or [], key + " | as it stands")),
                         fit(row_at(rows_wrap.get("candidate") or [], key + " | as it stands"))]
                        + [fit(row_at(rows_wrap.get("candidate") or [], f"{key} | {width} px")) for width in widths])
        out.extend(table(["Form", "The tree, as it stands", "The copy, as it stands"] + [f"The copy, asked for {width} px" for width in widths], rows))
    add(f"**A run that ends by itself reads as today** (accept (1)): the copy's sentences against the tree's, numbers aside - "
        f"{words.get('sentences_compared', '-')} compared, {words.get('other_words', '-')} with other words: "
        f"{len(words.get('other_words_as_accept_5_asks') or {})} as accept (5) asks, {len(words.get('other_words_as_accept_8_asks') or {})} "
        f"as accept (8) asks, {len(words.get('other_words_the_same_rule_for_the_other_four') or {})} the same rule for the other four "
        f"commands (section 4), and **{len(words.get('not_the_same_words') or {})} others**.")
    for key, pair in list((words.get("not_the_same_words") or {}).items())[:12]:
        add(f"- OTHER WORDS, {key}: the tree '{pair[0]}' / the copy '{pair[1]}'")
    add("")
    # ------------------------------------------------------------------------------------------------ 3
    add("## 3. Accept (7): the window is never narrower than its row of buttons needs")
    add("")
    rows = []
    for scale in scales:
        for width in widths:
            cells = [scale, width]
            for label in ("tree", "candidate"):
                frames, zero, outside = set(), 0, 0
                for case, moments in ((sides_wrap.get(label) or {}).get("cases") or {}).items():
                    if not case.startswith(scale + " | "):
                        continue
                    for moment, at_width in moments.items():
                        seen = at_width.get(width) if isinstance(at_width, dict) else None
                        if not isinstance(seen, dict) or "frame" not in seen:
                            continue
                        frames.add(seen["frame"][0])
                        client = seen["panel_client"][0]
                        buttons = seen.get("buttons") or {}
                        zero += any(wide <= 0 for _left, _top, wide, _tall in buttons.values())
                        outside += any(left + wide > client for left, _top, wide, _tall in buttons.values())
                cells += ["/".join(str(frame) for frame in sorted(frames)) or "-", zero, outside]
            rows.append(cells)
    out.extend(table(["Text scale", "Asked width (px)", "The tree: the frame's width", "readings with a button of width 0",
                      "readings with a button outside the panel", "The copy: the frame's width", "readings with a button of width 0",
                      "readings with a button outside the panel"], rows))
    # ------------------------------------------------------------------------------------------------ 4
    add("## 4. Accept (5) and (8): after a check - and after any 1 - the line and the report button say what is in the run folder")
    add("")
    add("**The sentences after an exit code 1, each side's own** (the window over a process of the probe that ends with 1; the same "
        "words at all three scales):")
    add("")
    rows = []
    for group, title in (("check_with_check_json", "`check`, check.json in the run folder (made by a real `pcbx check`)"),
                         ("check_without_check_json", "`check`, NO check.json in the run folder"),
                         ("the_other_four_with_nothing_there", "the other four commands, nothing in the run folder")):
        told = set()
        for key, found in (((judged_wrap.get("candidate") or {}).get("after_a_one") or {}).get(group) or {}).items():
            form = key.split(" | ")[2]
            if form in told:
                continue
            told.add(form)
            theirs = ((((judged_wrap.get("tree") or {}).get("after_a_one") or {}).get(group) or {}).get(key) or {}).get("says", "-")
            wrong = found.get("not_as_asked") or found.get("not_the_rule_because") or []
            rows.append([title, form, theirs, found.get("says"), "as asked" if not wrong else f"NOT as asked: {wrong}"])
    out.extend(table(["", "Form", "The tree says", "The copy says", "The copy, judged"], rows))
    after = (judged_wrap.get("candidate") or {}).get("after_a_one") or {}
    add(f"The copy, all scales: {len(after.get('failed') or [])} sentences not as accept (5) / (8) ask; the other four commands after a 1 "
        f"that left nothing: **{after.get('the_other_four')}**. (The tree: {len(((judged_wrap.get('tree') or {}).get('after_a_one') or {}).get('failed') or [])} "
        f"not as asked; the other four: {((judged_wrap.get('tree') or {}).get('after_a_one') or {}).get('the_other_four')}.) 'left no "
        f"check.json' names the file that is NOT there - it does not send the reader to it; that is how accept (8)'s 'check.json "
        f"[is] named only when it is there' is read here.")
    add("")
    add("**Real runs, a broken install, an end from outside** (the window built over the job, the line and the button against what "
        "lies in the run folder):")
    add("")
    rows = []
    tree_rows = {row["case"]: row for row in ((checks.get("judged") or {}).get("tree") or {}).get("rows") or []}
    for row in ((checks.get("judged") or {}).get("candidate") or {}).get("rows") or []:
        old = tree_rows.get(row["case"]) or {}
        kind = ("a broken install, started by the launcher" if row.get("broken_install") else "the real engine, ended from outside"
                if row.get("ended_from_outside") else "the real engine" if row.get("real_engine") else "a stand-in process")
        holds = row.get("run_folder_holds") or []
        rows.append([row["case"], f"{kind}, exit {row['exit_code']}", ", ".join(holds[:4]) + (" ..." if len(holds) > 4 else "") or "nothing",
                     f"{row['line']} ({row['lines']} line{'s' if row['lines'] != 1 else ''})",
                     f"'{row['button']['label']}' {'live' if row['button']['live'] else 'grey'}" + (f" -> {row['opens']}" if row.get("opens") else ""),
                     "as asked" if not row["not_ok"] else f"NOT as asked: {row['not_ok']}",
                     f"{short(old.get('line'), 110)} / '{(old.get('button') or {}).get('label')}' "
                     f"{'live' if (old.get('button') or {}).get('live') else 'grey'}" + (f" -> {old.get('opens')}" if old.get("opens") else "")
                     + (f" - NOT as asked: {old.get('not_ok')}" if old.get("not_ok") else "")])
    out.extend(table(["Case", "The process", "The run folder holds", "The copy's line", "The copy's report button", "The copy, judged",
                      "The tree's two files (line / button)"], rows))
    add("Counted in every case: the line sends to a report only when one is there; it sends to check.json only when it is there; "
        "'the counts are in this window' only when the window shows them; the button is live exactly when there is a file to open, "
        "and its words name what it opens; a `check` that ended with 1 keeps 'with open connections or failed checks (a result, "
        "not a crash)' and sends to check.json when check.json is there, and says that there is no verdict and points to what was "
        "printed when it is not.")
    add("")
    # ------------------------------------------------------------------------------------------------ 5
    add("## 5. Accept (9): the seconds of the summary's first line are the run's own, and stay so")
    add("")
    rows = []
    tree_rows = {row["case"]: row for row in ((seconds.get("judged") or {}).get("tree") or {}).get("rows") or []}
    for row in ((seconds.get("judged") or {}).get("candidate") or {}).get("rows") or []:
        old = tree_rows.get(row["case"]) or {}
        rows.append([row["case"], row.get("my_clock_s"), "; ".join(f"{what}: **{number} s**" for what, number in row.get("asked") or []),
                     "as asked" if not row["not_ok"] else f"NOT as asked: {row['not_ok']}",
                     "; ".join(f"{number} s" for _what, number in old.get("asked") or []) + (f" - NOT as asked: {old.get('not_ok')}" if old.get("not_ok") else ""),
                     short(row.get("first"), 120)])
    out.extend(table(["Run", "My clock: the start to the end seen (s)", "The copy: what the first line names", "The copy, judged",
                      "The tree's two files, the same askings", "The copy's first line"], rows))
    add("The window's timer is ticked by the probe every 0.25 s, so the end is seen at most one tick late; 'the first are the run's "
        "own' is counted to the second against my clock for the runs with the timer ticking. The run with nobody looking while it "
        "ends (only `Job.wait()`) is counted for 'the seconds stay'; its first number against my clock is a reading:")
    for row in ((seconds.get("judged") or {}).get("candidate") or {}).get("rows") or []:
        if row.get("a_reading_only"):
            add(f"- {row['case']}: the copy's first number against my clock: {row['a_reading_only']['the_first_against_my_clock']}.")
    add("")
    # ------------------------------------------------------------------------------------------------ 6
    add("## 6. Accept (3), and the tests of (5), (7), (8), (9): green on the copy, red where the accept asks red")
    add("")
    files = tests.get("files") or {}
    add(f"The tree's `test_plugin_shell.py` has {tests.get('tests_of_the_tree', '-')} tests, the copy's {tests.get('tests_of_the_copy', '-')}: "
        f"{len(tests.get('new') or [])} new, {len(tests.get('changed') or [])} changed, {len(tests.get('gone') or [])} gone. On the copy: "
        f"{tests.get('on_the_copy')}. `test_plugin_engine.py` is the tree's bytes: "
        f"{(files.get('pcbx/tests/test_plugin_engine.py') or ['-', '?'])[0] == (files.get('pcbx/tests/test_plugin_engine.py') or ['?', '-'])[1]}.")
    add("")
    red = tests.get("on_the_trees_two_files") or {}
    rows = []
    for test in tests.get("new") or []:
        rows.append([f"`{test}`", "NEW", "RED" if test in (red.get("red") or []) else "**green**", short((tests.get("what_the_new_tests_say") or {}).get(test), 170)])
    for test in tests.get("changed") or []:
        rows.append([f"`{test}`", "changed", f"RED at line {(red.get('failed_at_line') or {}).get(test)}" if test in (red.get("red") or []) else "green",
                     short((tests.get("what_the_changed_tests_say") or {}).get(test), 170)])
    out.extend(table(["Test", "Against the tree's test file", "Over the tree's action.py + launcher.py", "What it says (its first line)"], rows))
    for clock, entry in (tests.get("since") or {}).items():
        add(f"**Over the bytes of {clock}** (before clause {entry.get('point')} was built; the test file then: {entry.get('test_file_then')}): "
            f"new since then {entry.get('new') or 'none'}, changed since then {entry.get('changed') or 'none'}; RED there: "
            f"{entry.get('red_on_the_bytes_kept_then') or 'none'}, at the lines {entry.get('failed_at_line')}.")
        add("")
    rows = [[entry["point"], entry["what"], "as asked" if entry["ok"] else "**NOT as asked**", short(entry["detail"], 260)] for entry in tests.get("checks") or []]
    out.extend(table(["Point", "My check", "", "Detail"], rows))
    for group, title in (("tests_read", "The new tests, read"), ("changed_tests_read", "The changed tests, read (none may be a weakened test)")):
        if notes.get(group):
            add(f"**{title}:**")
            add("")
            for entry in notes[group]:
                add(f"- `{entry.get('test')}` {entry.get('point', '')}: {entry.get('read')} - **{'ok' if entry.get('ok') else 'NOT ok'}**")
            add("")
    # ------------------------------------------------------------------------------------------------ 7
    add("## 7. Accept (4) and (6), and the two sentences of 01:02: the README, read against what was measured and seen")
    add("")
    add(f"`pcbx/plugin/README.md`: the tree {sha(ROOT / OUTPUTS[3])}, the copy {current[OUTPUTS[3]]} ({lines_changed(ROOT / OUTPUTS[3], copy / OUTPUTS[3])}); "
        f"`results/verify/phase6_verification.md` (CHECKER-V's facts): {sha(PHASE6)}.")
    add("")
    for entry in notes.get("readme") or []:
        add(f"- {entry.get('point', '')} '{entry.get('sentence')}' - held against: {entry.get('held_against')} - "
            f"**{'holds' if entry.get('ok') else 'DOES NOT HOLD'}**" + (f" ({entry['remark']})" if entry.get("remark") else ""))
    add("")
    for entry in notes.get("other_read") or []:
        add(f"- {entry.get('point', '')} {entry.get('read')} - **{'ok' if entry.get('ok') else 'NOT ok'}**")
    if notes.get("other_read"):
        add("")
    # ------------------------------------------------------------------------------------------------ 8
    add("## 8. Accept (8), the ground under it: what the engine has written when it ends with 1")
    add("")
    engine_note = ROOT / "tmp" / "checker-b" / "b604_engine_reading.md"
    if engine_note.is_file():
        out.extend(line for line in engine_note.read_text(encoding="utf-8").splitlines()[2:])
    add("")
    # ------------------------------------------------------------------------------------------------ 9
    add("## 9. B-603's accept, B-602's accept and B-600's look again, on these bytes (their stamps are laid again with --tree)")
    add("")
    add(f"- **B-603** (`bench/verify/b603_stop.py --candidate {where} measure`): {len(stop_counted)} checks that count, "
        f"{len(stop_counted) - len(stop_named) - len(stop_left)} as asked (by point: {by_point(stop.get('checks', []))}); "
        f"{len(stop_named)} not as asked and EXPLAINED in my notes (none of them measures the copy), {len(stop_left)} others not as asked.")
    out.extend(explained_lines(stop_named, outgrown.get("stop")))
    for entry in stop_left:
        add(f"  - **NOT AS ASKED**, {entry.get('point')} '{entry['what']}': {short(entry.get('detail'), 300)}")
    add(f"- **B-602** (`bench/verify/b602_push.py --candidate {where} --base before_b602 all synth_led_6layer synth_unknown_parts`; 'the "
        f"tree' of every comparison is the kept state of the tree BEFORE B-602): {len(compare.get('checks', []))} checks, "
        f"{len(compare.get('checks', [])) - len(compare_named) - len(compare_left)} as asked (by point: {by_point(compare.get('checks', []))}); "
        f"{len(compare_named)} not as asked and EXPLAINED in my notes (what a later task changed on purpose), {len(compare_left)} others not as asked.")
    out.extend(explained_lines(compare_named, outgrown.get("compare")))
    for entry in compare_left:
        add(f"  - **NOT AS ASKED**, {entry.get('point')} '{entry['what']}': {short(entry.get('detail'), 300)}")
    add(f"- **The builder's two modules in B-602's harness, my red copies, B-600's look** (`... second`): {len(second.get('checks', []))} "
        f"checks, {len(second.get('checks', [])) - len(second_named) - len(second_left)} as asked; {len(second_named)} explained in my notes, "
        f"{len(second_left)} others not as asked.")
    out.extend(explained_lines(second_named, outgrown.get("second")))
    for entry in second_left:
        add(f"  - **NOT AS ASKED**, {entry.get('point')} '{entry['what']}': {short(entry.get('detail'), 300)}")
    for entry in second.get("checks", []):
        if entry.get("point") == "B-600":
            add(f"  - B-600, {'as asked' if entry['ok'] else 'NOT AS ASKED'}: {entry['what']}" + (f" ({short(entry['detail'], 160)})" if entry.get("detail") else ""))
    add(f"- `pcbx/plugin/push.py` and `pcbx/tests/test_plugin_engine.py` are the tree's bytes in the copy: "
        f"{current['pcbx/plugin/push.py'] == sha(ROOT / 'pcbx/plugin/push.py')} / "
        f"{current['pcbx/tests/test_plugin_engine.py'] == sha(ROOT / 'pcbx/tests/test_plugin_engine.py')}.")
    add("")
    # ------------------------------------------------------------------------------------------------ 10
    add("## 10. A finding beside the nine points: what is left alive of the plugin after its run window was closed")
    add("")
    add("**Why.** Asked by the coordinator 2026-12-05 01:21 after CHECKER-V's pass through the real window: from 01:10 on - after a "
        "run whose Stop arrived as the run finished ('stopped by you after 15 s - but the run had already finished, its result is "
        "whole', the push button live) and after that window was closed - no menu of KiCad opened by a press any more, while the API "
        "and the standard buttons went on working. CHECKER-V settled it in the real KiCad 01:22 - 01:40 as NOT the plugin's "
        f"(`results/verify/phase6_verification.md` {sha(PHASE6)}, 'THE MENUS THAT DID NOT OPEN - NOT THE PLUGIN': shut in a fresh KiCad "
        "before any action of the plugin, back after one real click into the frame, open after a check, after a stopped run and after "
        "a closing by X); the ONE state it could not make a second time is 'after a Stop that came at the run's finish' - **case (c) "
        "below is the only look at it**. B-604 does not touch this path: it is no accept point, and it is measured on both sides.")
    add("")
    side = (closing.get("sides") or {}).get("candidate") or {}
    add(f"**How** (`bench/verify/b604_wrap.py closing`; Python {side.get('python')}, wx {side.get('wx')}): a wx.Frame of the probe with a "
        f"menu bar stands for the PCB editor - the plugin's own `_editor_window()` finds it "
        f"({side.get('the_plugin_finds_the_parent')}) - and `action.RunWindow(parent, job)` is built over it as `PcbxAction.Run()` builds "
        "it; NEITHER IS EVER SHOWN. The window's own timer ticks through the events the probe pumps (here it is NOT stopped), the "
        "buttons are pressed through their own wx event (the handler the plugin has bound), the X is WM_CLOSE sent to the window, "
        "and every question the window asks through wx.MessageBox is answered by the probe (YES, or NO where the case says so) and "
        "never shown. The runs are processes of the probe over prepared run folders (the fixture's finished route run: 'whole'; no "
        "folder at all: 'nothing'), the push is a stand-in process. After each close the events are pumped again, so that what a "
        "destroyed window leaves for the event loop is done, and then it is read.")
    add("")
    tree_rows = {(row["case"], row["closed_by"]): row for row in (closing_judged.get("tree") or {}).get("rows") or []}
    rows = []
    for row in (closing_judged.get("candidate") or {}).get("rows") or []:
        old = tree_rows.get((row["case"], row["closed_by"])) or {}
        buttons = row.get("buttons_at_the_close") or {}
        rows.append([row["case"], row["closed_by"],
                     f"{short(row.get('status_at_the_close'), 150)} - push {'LIVE' if buttons.get('push_button') else 'grey'}, "
                     f"Stop {'live' if buttons.get('stop_button') else 'grey'}",
                     "; ".join(short(question, 60) for question in row.get("asked") or []) or "nothing",
                     ("as asked, exit " + str(row.get("exit_code"))) if not row["not_ok"] else f"**NOT as asked: {row['not_ok']}** {row.get('not_as_planned') or ''}",
                     ("as asked" if not old.get("not_ok") else f"NOT as asked: {old.get('not_ok')}") if old else "-"])
    out.extend(table(["Case", "Closed by", "The copy's window at the close", "Asked by the window (answered by the probe)",
                      "The copy, after the close", "The tree's two files, after the close"], rows))
    add("Counted after EVERY close, eleven things: the case went as planned (the status line at the close is the one the case is "
        "about; the question was asked where one belongs); the window is destroyed - the wx object deleted and its native window "
        "gone; the probe's parent frame is the ONLY top-level window left and has no child; the parent is enabled (wx and Win32 "
        "IsWindowEnabled); the window's timer does not run and no wx.Timer of the process runs; no modal dialog and no event loop is "
        "active; no wx.WindowDisabler lives; the run's process has ended; no window holds the mouse and no busy cursor is set; a "
        "command of the parent's own menu reaches its handler; nothing was shown (no wx window, no native window of the thread).")
    add("")
    for label, title in (("candidate", "the copy"), ("tree", "the tree's two files")):
        entry = closing_judged.get(label) or {}
        if not entry:
            continue
        dialogs = "; ".join(f"'{seen['question']}' -> {seen['answer']}, the dialog destroyed: {seen['the_dialog_is_destroyed']}, "
                            f"{'as asked' if seen['ok'] else 'NOT as asked'}" for seen in entry.get("first_dialogs") or [])
        only_read = entry.get("readings") or {}
        add(f"- **{title}** ({entry.get('files')}): {entry.get('cases')} closings, **{entry.get('failed')} with something NOT as asked**"
            + (f" ({entry.get('failed_which')})" if entry.get("failed_which") else "")
            + f"; the whole run of the probe: {entry.get('whole_not_ok') or 'as asked'} (at the end only the parent is left, enabled, no "
            f"timer runs, its menu command arrives; after the parent itself is destroyed no window is left); error {entry.get('error')}. "
            f"The plugin's two first questions (`_ask_action`, `_ask_time`: the dialog BUILT as the plugin builds it, its modal loop left "
            f"out): {dialogs}. A reading, not counted: USER / GDI objects of the process at the start "
            f"{only_read.get('gui_objects_at_the_start')}, at the end {only_read.get('gui_objects_at_the_end')} (the growth comes with the "
            f"first windows wx builds); closings that left more USER objects than the case found: "
            f"{sum(1 for row in entry.get('rows') or [] if ((row['readings'].get('gui_objects') or {}).get('after') or {}).get('user', 0) > ((row['readings'].get('gui_objects') or {}).get('before') or {}).get('user', 0))}"
            f" of {len(entry.get('rows') or [])}.")
    new_native = sorted({str(one) for label in closing_judged for row in (closing_judged[label].get("rows") or [])
                         for one in (row["readings"].get("native_windows_new") or [])})
    add(f"- A reading, not counted: native windows of the thread that are new after a case: {new_native or 'none'} "
        "(`wxTimerHiddenWindow` is wxWidgets' own hidden window for timers: made with the first timer of the process and kept by wx "
        "until the process ends; it is not a window of the plugin and it is never shown).")
    pushes = [row for row in (closing_judged.get("candidate") or {}).get("rows") or []
              if row["readings"].get("the_push_process_runs_right_after_the_close") is not None]
    if pushes:
        add("- **A reading beside the question, not counted (both sides alike, B-604 does not touch it):** a push that still runs when "
            "its window is closed is neither ended nor waited for - `on_close` asks only whether the RUN is done. In case (g) the "
            "stand-in push "
            + "; ".join(f"closed by {row['closed_by']}: runs right after the close {row['readings']['the_push_process_runs_right_after_the_close']}, "
                        f"ended by itself with {row['readings'].get('the_push_process_ended_by_itself_with')}" for row in pushes)
            + ". With the real push that is the second or two in which the tracks still arrive in the open board with no window left "
            "to say how it ended.")
    add("")
    both = [closing_judged.get(label) or {} for label in ("candidate", "tree")]
    if all(entry.get("ok") for entry in both) and closing.get("ok"):
        add("**The finding: after every close - case (c) among them, by Close and by X - nothing of the plugin is left alive in this "
            "process.** The window and its native window are gone, the parent frame is the only top-level window left and is enabled, "
            "no timer runs, no modal dialog and no event loop is active, no wx.WindowDisabler lives, the run's process has ended, and "
            "a command of the parent's menu reaches its handler. The copy and the tree's two files behave alike. The code agrees "
            "(action.py, `RunWindow`: a plain frame with a timer; `on_close` stops the timer and destroys the frame; nothing in it "
            "disables, captures or holds its parent).")
    else:
        add("**The finding: SOMETHING IS NOT AS ASKED after a close** - " + "; ".join(
            f"{label}: {entry.get('failed_which')} {entry.get('first_dialogs_not_ok') or ''} {entry.get('whole_not_ok') or ''} "
            f"{entry.get('error') or ''}" for label, entry in closing_judged.items()) + ".")
    add("")
    add("**What this probe cannot show** (said plainly):")
    add("")
    for line in closing.get("cannot_show") or []:
        add(f"- {line}")
    add("")
    # ------------------------------------------------------------------------------------------------ 11
    add("## 11. What is NOT measured, and remarks that do not change the verdict")
    add("")
    for line in ["A real Windows session at 125 % or 150 % text scale, a DPI-aware process, another font, another system: the scale is "
                 "simulated by scaling every control's font in a process that is not DPI-aware at 96 DPI (section 1).",
                 "A window that is SHOWN: every window here is built and never shown (the owner's order: nothing of the swarm on his "
                 "screen but CHECKER-V's one KiCad window). What a shown window does is CHECKER-V's pass in the real KiCad (K-601).",
                 "The real push into a running KiCad: the push in section 5 is a stand-in process that ends with 3; the real one is "
                 "K-601's.",
                 "A run folder that held a FORMER run's run.json or check.json when a new run ended with a 1 that is not pcbx's: the "
                 "button always makes a new folder, only a caller that names `out` can meet it (section 8)."] + list(notes.get("not_measured") or []):
        add(f"- {line}")
    for line in notes.get("remarks") or []:
        add(f"- REMARK: {line}")
    add("")
    # ------------------------------------------------------------------------------------------------ 12
    add("## 12. Jobs and files")
    add("")
    out.extend(table(["Job", "Started", "Seconds", "Peak MB", "Exit", "Tree", "What"],
                     [job_row(job_names[part], JOB_WHAT[part]) for part in ("wrap", "checks", "seconds", "tests", "stop", "all", "second",
                                                                            "closing")]))
    add("Every job ended by itself; the exit code is the instrument's own (0: everything it counts is as asked; 1: something it "
        "counts is not - which, and why it is or is not B-604's, stands in the sections above).")
    add("")
    if notes.get("jobs_note"):
        add(notes["jobs_note"])
        add("")
    out.extend(table(["My script", "sha256 (12)"], [[f"`{item}`", sha(ROOT / item)] for item in SCRIPTS]))
    data_rows = []
    for folder, parts in ((DATA_604 / name, ("wrap.json", "checks.json", "seconds.json", "tests.json", "closing.json", "suites_candidate.json",
                                             "suites_redtree.json", "suites_red25.json", "suites_red54.json")),
                          (DATA_603 / name, ("stop.json",)), (DATA_602 / name, ("compare.json", "second.json"))):
        for part in parts:
            data_rows.append([f"`{(folder / part).relative_to(ROOT).as_posix()}`", sha(folder / part)])
    out.extend(table(["Data", "sha256 (12)"], data_rows))
    add("The kept bytes the red copies are made of: `tmp/checker-b/b604_bytes_0025/` (before clause (8)) and "
        "`tmp/checker-b/b604_bytes_0054/` (before clause (9)); my readings: "
        + (f"`{notes_file.relative_to(ROOT).as_posix()}` ({sha(notes_file)})" if notes_file and notes_file.is_file() else "no notes file") + ".")
    add("")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {out_file.relative_to(ROOT).as_posix()} ({len(out)} lines, sha256 {sha(out_file)}); the verdict word: {verdict}; green: {green} "
          f"(wrap {wrap.get('ok')}, checks {checks.get('ok')}, seconds {seconds.get('ok')}, tests {tests.get('ok')}; B-603's instrument "
          f"{len(stop_left)} left of {len(stop_counted)}, B-602's {len(compare_left)} left of {len(compare.get('checks', []))}, the second job "
          f"{len(second_left)} left of {len(second.get('checks', []))}; readings {len(readings)}, not ok {len(readings_not_ok)}; the judged "
          f"bytes: {same_bytes} / {same_tests})")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--copy", required=True)
    parser.add_argument("--verdict", default="not decided")
    parser.add_argument("--notes", default="tmp/checker-b/b604_notes.json")
    parser.add_argument("--out", default=str(REPORT))
    parser.add_argument("--jobs", default="", help="part=job name, comma separated (wrap, checks, seconds, tests, stop, all, second, closing)")
    args = parser.parse_args(argv)
    names = dict(JOB_NAMES)
    for pair in [word for word in args.jobs.split(",") if word.strip()]:
        part, _equals, job_name = pair.partition("=")
        names[part.strip()] = job_name.strip()
    notes = (ROOT / args.notes) if not Path(args.notes).is_absolute() else Path(args.notes)
    out_file = (ROOT / args.out) if not Path(args.out).is_absolute() else Path(args.out)
    copy = (ROOT / args.copy) if not Path(args.copy).is_absolute() else Path(args.copy)
    return report(copy.resolve(), args.verdict, notes, out_file, names)


if __name__ == "__main__":
    sys.exit(main())
