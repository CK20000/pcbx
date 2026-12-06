"""
bench/verify/b603_report.py - CHECKER-B: writes results/verify/B-603.md from the data of my measurement of task B-603
(the plugin's result window: a run the user stopped is called 'stopped', not 'done').

    python bench/verify/b603_report.py --copy tmp/builder-c/engine_b603b --first tmp/builder-c/engine_b603 --verdict PASS

It measures nothing: it reads results/verify_data/B-603/<copy>/ (stop.json, width.json - bench/verify/b603_stop.py),
results/verify_data/B-602/<copy>/ (compare.json, second.json, suites_*.json - bench/verify/b602_push.py) and the state
files of my jobs (tmp/checker-b/jobs/<name>.json). It refuses the word PASS when a counted check of the judged copy is not
as asked.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_603 = ROOT / "results" / "verify_data" / "B-603"
DATA_602 = ROOT / "results" / "verify_data" / "B-602"
JOBS = ROOT / "tmp" / "checker-b" / "jobs"
REPORT = ROOT / "results" / "verify" / "B-603.md"
FIVE = ("pcbx/plugin/pcbx_kicad/launcher.py", "pcbx/plugin/pcbx_kicad/action.py", "pcbx/tests/test_plugin_shell.py",
        "pcbx/plugin/README.md", "pcbx/tests/test_plugin_engine.py")
PHASE6 = ROOT / "results" / "verify" / "phase6_verification.md"


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12] if Path(path).is_file() else "-"


def load(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).is_file() else {}


def cell(text) -> str:
    return str(text).replace("|", "/").replace("\n", " ")


def table(head, rows) -> list:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(cell(item) for item in row) + " |" for row in rows] + [""]


def lines_changed(old: Path, new: Path) -> str:
    if not old.is_file() or not new.is_file():
        return "-"
    first, second = old.read_text(encoding="utf-8").splitlines(), new.read_text(encoding="utf-8").splitlines()
    plus = minus = 0
    for line in difflib.unified_diff(first, second, lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            plus += 1
        elif line.startswith("-") and not line.startswith("---"):
            minus += 1
    return f"+{plus} -{minus}" if plus or minus else "the same bytes" if old.read_bytes() == new.read_bytes() else "line ends only"


def job(name: str) -> dict:
    return load(JOBS / f"{name}.json")


def job_row(name: str, what: str) -> list:
    state = job(name)
    return [f"`{state.get('job_id', name + ' (no state file)')}`", str(state.get("started", "-"))[11:19], state.get("seconds", "-"),
            state.get("exit_code", "-"), state.get("tree", "-"), what]


def by_point(checks: list) -> str:
    counts: dict = {}
    for entry in checks:
        if entry.get("counts", True):
            counts[entry["point"]] = counts.get(entry["point"], 0) + 1
    return "; ".join(f"{point}: {count}" for point, count in counts.items())


def short(text, limit=150) -> str:
    text = str(text)
    return text if len(text) <= limit else text[:limit - 3] + "..."


def report(copy: Path, first: Path, verdict: str) -> int:
    name, first_name = copy.name, first.name
    stop, width = load(DATA_603 / name / "stop.json"), load(DATA_603 / name / "width.json")
    compare, second = load(DATA_602 / name / "compare.json"), load(DATA_602 / name / "second.json")
    suites = {which: load(DATA_602 / name / f"suites_{which}.json") for which in ("candidate", "red", "red8", "redtree")}
    stop_first = load(DATA_603 / first_name / "stop.json")
    counted = [entry for entry in stop.get("checks", []) if entry.get("counts", True)]
    not_ok_stop = [entry for entry in counted if not entry["ok"]]
    not_ok_compare = [entry for entry in compare.get("checks", []) if not entry["ok"]]
    not_ok_second = [entry for entry in second.get("checks", []) if not entry["ok"]]
    only_readme = [entry for entry in not_ok_compare if "Tested, and not tested" in entry["what"]]
    green = bool(counted) and not not_ok_stop and stop.get("stood_still") and bool(second.get("checks")) and not not_ok_second \
        and bool(compare.get("checks")) and len(not_ok_compare) == len(only_readme) <= 1 and bool(width.get("ok"))
    current = {item: sha(copy / item) for item in FIVE}
    judged = dict(stop.get("files", {}).get("candidate", {}))
    same_bytes = all(judged.get(item) == current[item] for item in judged)
    if verdict.upper().startswith("PASS") and not (green and same_bytes):
        print(f"NOT WRITTEN: the word PASS is refused - counted checks not as asked: stop {len(not_ok_stop)}, B-602's accept "
              f"{len(not_ok_compare) - len(only_readme)}, the second job {len(not_ok_second)}; the width probe ok: {width.get('ok')}; "
              f"the copy's files are the judged bytes: {same_bytes}")
        return 1
    cand, tree = stop["sides"]["candidate"], stop["sides"]["tree"]
    out = []
    add = out.append
    add(f"# B-603 - the plugin's result window: a run the user stopped is called 'stopped', not 'done'; the README's 'Tested, and "
        f"not tested': verification by CHECKER-B (own measurement), with the looks again at B-602 and B-600")
    add("")
    add(f"Written {time.strftime('%Y-%m-%d %H:%M')} from `results/verify_data/B-603/{name}/` and `results/verify_data/B-602/{name}/` by "
        f"`python bench/verify/b603_report.py --copy {copy.relative_to(ROOT).as_posix()} --first {first.relative_to(ROOT).as_posix()}`. "
        f"Task B-603 (BUILDER-C, phase 6, D-368 / D-369; found by reading, BUILDER-B 21:34): `Job.cancel()` ended the engine's "
        f"process tree and noted nothing, the ended process has exit code 1, and `Job.meaning()` read 1 as 'done - with open "
        f"connections or failed checks' - after **Stop** the result window called a run the user stopped 'done'.")
    add("")
    add(f"**THE COPY JUDGED: `{copy.relative_to(ROOT).as_posix()}`** - the copy the move takes (the coordinator's word of 22:33). The "
        f"first copy `{first.relative_to(ROOT).as_posix()}` was measured to its end before it (section 9): my remark on it - a "
        f"stop before the engine has cleared a folder that held a former run - is mended in the copy judged here.")
    add("")
    add(f"**Verdict: {verdict}**")
    add("")
    add(f"My measurement of the stop: {len(counted)} checks that count, {len(not_ok_stop)} not as asked "
        f"(`results/verify_data/B-603/{name}/stop.json`; by accept point: {by_point(stop.get('checks', []))}). B-602's accept again on "
        f"these bytes: {len(compare.get('checks', []))} checks, {len(not_ok_compare)} not as asked"
        + (f" - the one is '{only_readme[0]['what']}', which is B-603's own accept (5): judged by reading, section 6" if only_readme else "")
        + f" (`results/verify_data/B-602/{name}/compare.json`). The builder's two test modules in my harness, my red copies and "
        f"B-600's look: {len(second.get('checks', []))} checks, {len(not_ok_second)} not as asked (`results/verify_data/B-602/{name}/second.json`).")
    add("")
    # ------------------------------------------------------------------------------------------------ 0
    add("## 0. The files that were judged")
    add("")
    rows = []
    for item in FIVE:
        rows.append([f"`{item}`", sha(ROOT / item), sha(first / item), current[item], lines_changed(ROOT / item, copy / item),
                     lines_changed(first / item, copy / item)])
    out.extend(table(["File", "The tree (sha256, 12 digits)", first_name, f"{name} (JUDGED)", "Lines against the tree",
                      f"Lines against {first_name}"], rows))
    add(f"The bytes my stop measurement ran on: {judged} - "
        + ("the copy's bytes as they stand now." if same_bytes else "NOT the copy's bytes as they stand now.")
        + " `pcbx/plugin/push.py` is the tree's in both copies (" + sha(copy / "pcbx/plugin/push.py") + "). Every one of the "
        "five has CRLF line ends only, as the tree's.")
    add("")
    # ------------------------------------------------------------------------------------------------ 1
    add("## 1. How it was measured")
    add("")
    add("- **Nothing here shows a window and nothing talks to a running KiCad** (the owner's order of 2026-12-04 20:24; a real "
        "KiCad window of CHECKER-V's pass stood on the screen with its API on while this ran). Every process is started "
        "hidden; `KICAD_API_SOCKET` names a pipe that does not exist; the result window is built in KiCad's own Python "
        "(`pcbx.kicad.run_python`) and never shown; the only processes ended are the instrument's own children, through the "
        "plugin's own `Job.cancel()` / the window's own `on_stop` and `on_close`.")
    add("- **Both sides:** the tree's `launcher.py` / `action.py` as they stand (the red side) and the copy's.")
    add("- **`launcher.Job` over a process of the instrument's own** (a Python that sleeps, or one that ends by itself with a "
        "code). For a stopped case the job is made over a folder that is not there yet, THEN the files are written into it "
        "with the clock of that moment (as an engine writes them during the run), then Stop. The folders: nothing; a whole "
        "result (a copy of a finished route run); a board without run.json; run.json without its board; and a folder that "
        "held a finished former run BEFORE the job was made (the job made as `start()` makes it).")
    add("- **My own reading of each run folder** (`folder_reading` in `bench/verify/b603_stop.py`), not the plugin's: "
        "'former' - run.json was written before the job's start; 'whole' - run.json and the board it names; 'lost' - "
        "run.json names a board that is not there; 'cut' - a board file, no run.json; 'none'. Each verdict of the plugin is "
        "held against THAT reading: its sentence must be the one of that state, the lines under it must name what lies there, "
        "the push must be grey unless 'whole'.")
    add("- **A REAL engine** (`launcher.start('route', ...)` on copies of the benchmark route input synth_g4_6layer, the "
        "tree's engine): stopped after 4 s, after 14 s and at the moment its result board appears in the run folder; left to "
        "end by itself; then a second run into the SAME folder stopped at once, a third left to end, a fourth stopped after "
        "6 s.")
    add("- **The builder's tests** ran as a second thing in my own harness (section 4); they are not my proof of (1) and (2).")
    add("")
    # ------------------------------------------------------------------------------------------------ 2
    add("## 2. Accept (1): a stopped run is called STOPPED, says truly what lies in the run folder, and the push stays grey "
        "unless a whole result is there")
    add("")
    add("**`launcher.Job` over a process of my own** (Stop = `Job.cancel()`, pressed about 1 s after the start):")
    add("")
    rows = []
    for case_name, case in cand["jobs"]["cases"].items():
        if not case_name.startswith("stopped"):
            continue
        reading = case.get("folder_read", {})
        old = tree["jobs"]["cases"].get(case_name, {})
        after = reading.get("run_json_written_s_after_the_start")
        rows.append([case_name.split(" | ")[1], f"**{reading.get('state')}**" + (f" (run.json written {after:+.2f} s against the job's start)" if after is not None else ""),
                     case.get("meaning"), " / ".join(case.get("head_lines", [])[1:]), "LIVE" if case.get("can_push") else "grey",
                     short(old.get("meaning"), 60) + f" (push {'LIVE' if old.get('can_push') else 'grey'})"])
    out.extend(table(["The run folder", "My own reading of it", "The copy's verdict (`Job.meaning()`; the first line of `Job.text()` is 'pcbx route: ' + it)",
                      "The lines under the verdict", "Push", "The tree's two files (the red side)"], rows))
    add("A second press of Stop changes nothing in any of them; before the press each job reads 'running' on both sides.")
    add("")
    add("**The result window in KiCad's Python, never shown** (`RunWindow.on_stop`, then the timer's tick after the process has ended):")
    add("")
    rows = []
    for case_name, case in cand["window"]["cases"].items():
        if not case_name.startswith("stopped"):
            continue
        old = tree["window"]["cases"].get(case_name, {})
        pressed = case.get("right_after_the_press", {})
        rows.append([case_name.split(" | ")[1], case.get("folder_read", {}).get("state"), f"'{pressed.get('status')}', Stop {'live' if pressed.get('stop') else 'grey'}",
                     case.get("status"), "LIVE" if case.get("push") else "grey",
                     f"Stop {'live' if case.get('stop') else 'grey'}, timer {'runs' if case.get('timer') else 'stands'}, shown: {case.get('shown')}",
                     short(old.get("status"), 70) + f" (push {'LIVE' if old.get('push') else 'grey'})"])
    out.extend(table(["The run folder", "My reading", "Right after the press", "The status line after the end (= the first line of the text)", "Push",
                      "After the end", "The tree's window"], rows))
    closed = cand["window"].get("closed_while_it_ran", {})
    add(f"The window CLOSED while the run goes on (`on_close`; its question {closed.get('questions')} answered yes by the instrument, "
        f"no box shown): the job is stopped and reads '{closed.get('meaning')}', push {'LIVE' if closed.get('can_push') else 'grey'}; "
        f"windows left shown: {closed.get('windows_shown')}. The tree's: '{short(tree['window'].get('closed_while_it_ran', {}).get('meaning'), 90)}'.")
    add("")
    add("**A REAL engine, stopped through the copy's launcher** (`route` on synth_g4_6layer; the run takes about 25 s):")
    add("")
    rows = []
    engine_cases = list(cand.get("engine", {}).items())
    twice = cand.get("engine_twice", {})
    for label, key in (("a SECOND run into the folder of a finished run, stopped at once", "second_run_into_the_same_folder_stopped_at_once"),
                       ("a fourth run into that folder, stopped after the engine has cleared it", "fourth_run_into_the_same_folder_stopped_after_6_s")):
        if twice.get(key):
            engine_cases.append((label, twice[key]))
    for label, entry in engine_cases:
        reading = entry.get("folder_read", {})
        rows.append([label, entry.get("stopped_after_s"), f"**{reading.get('state')}**: {', '.join(reading.get('names') or []) or 'nothing'}",
                     entry.get("meaning"), "LIVE" if entry.get("can_push") else "grey", "yes" if entry.get("board_unchanged") else "NO",
                     entry.get("exit_code")])
    out.extend(table(["Stopped", "After (s, my clock)", "My own reading of the run folder after it", "The copy's verdict", "Push",
                      "The saved board untouched", "The process's exit code"], rows))
    add("**'The builder says BEFORE building what a stopped engine leaves there, and how it knows'** (in accept (1)): BUILDER-C's line "
        "to the coordinator of 21:51:57 (`swarm/inbox/COORDINATOR.md`; the first copy's jobs began 21:56) said it - no result board, no "
        "run.json, no report - from `pcbx/run.py` (`Run.finish` writes the board, then the report and LAST run.json) and from its probe "
        "job `B-603_b603_stop_probe_1_20261204-215005` (a route stopped after 3 s and 8 s); its own correction of 22:05 added the run's "
        "last seconds (the board is copied in before run.json is written). My measurement agrees with the corrected statement: nothing "
        "of a result after 4 s, 14 s and 6 s; the board without run.json at the moment the board appears; a whole result only with run.json.")
    add("")
    second_run = twice.get("second_run_into_the_same_folder_stopped_at_once", {})
    if second_run:
        knows = bool(stop.get("the_candidates_launcher_knows_a_former_run"))
        add(f"**The former run (my remark of 22:26 on `{first_name}`" + (", mended here" if knows else ", NOT mended in this copy")
            + ").** `launcher.start(out=<the folder of a finished "
            f"run>)` stopped at once ({second_run.get('stopped_after_s')} s): the engine's process is ended before "
            f"`pcbx.run.Run._prepare_folder` has cleared the first run's files, so the folder still holds the FIRST run's "
            f"run.json and its board (the same bytes: {second_run.get('the_board_there_is_the_first_runs')}). `start()` itself had "
            f"noted the stamp of that run.json (`held_before` {second_run.get('held_before')}); the verdict and the lines under it:")
        add("")
        for line in second_run.get("head_lines", []):
            add(f"    {line}")
        add("")
        text_of_it = str(second_run.get("text_head", ""))
        shown_as_its_own = "result board (a COPY" in text_of_it or "--- report.md ---" in text_of_it
        add(("The former run's result board line or its report IS shown for it (NOT as it should be). " if shown_as_its_own else
             "No 'result board' line and no report are shown for it. ")
            + f"My own reading of the folder: '{second_run.get('folder_read', {}).get('state')}' (run.json written "
            f"{second_run.get('folder_read', {}).get('run_json_written_s_after_the_start')} s against this run's start); push "
            f"{'LIVE' if second_run.get('can_push') else 'grey'}. The button cannot get there - `action.py` calls `start()` "
            "without a folder and `launcher.default_out()` always takes a new one; only `start(out=...)` / `run()` of tests and "
            "scripts can name a folder that holds a run. (The tree's two files there: '"
            + short(tree.get("engine_twice", {}).get("second_run_into_the_same_folder_stopped_at_once", {}).get("meaning"), 80)
            + "' with the push "
            + ("LIVE" if tree.get("engine_twice", {}).get("second_run_into_the_same_folder_stopped_at_once", {}).get("can_push") else "grey") + ".)")
        add("")
    # ------------------------------------------------------------------------------------------------ 3
    add("## 3. Accept (2): a run that ends by itself reads as today")
    add("")
    rows = []
    for case_name, case in cand["jobs"]["cases"].items():
        if case_name.startswith("stopped"):
            continue
        old = tree["jobs"]["cases"].get(case_name, {})
        late = case.get("after_a_stop_that_came_too_late")
        rows.append([case_name, case.get("first_line"), "yes" if re.sub(r"\d+", "N", str(case.get("first_line"))) == re.sub(r"\d+", "N", str(old.get("first_line"))) else "NO",
                     f"{'LIVE' if case.get('can_push') else 'grey'} / {'LIVE' if old.get('can_push') else 'grey'}",
                     f"'{short(late.get('meaning'), 60)}'" if late else "-"])
    out.extend(table(["`Job` over a process that", "The copy's first line of `Job.text()`", "The tree's the same (numbers apart)",
                      "Push copy / tree", "After a Stop that came after the end"], rows))
    ended, ended_old = twice.get("ended_by_itself", {}), tree.get("engine_twice", {}).get("ended_by_itself", {})
    third = twice.get("third_run_into_the_same_folder_ends_by_itself", {})
    add(f"A REAL engine that ends by itself: the copy '{ended.get('first_line')}' (push {'LIVE' if ended.get('can_push') else 'grey'}), "
        f"the tree '{ended_old.get('first_line')}' (push {'LIVE' if ended_old.get('can_push') else 'grey'})."
        + (f" A THIRD real run, into the folder that still held the first run's files, left to end by itself: "
           f"'{third.get('first_line')}', push {'LIVE' if third.get('can_push') else 'grey'}, my reading 'whole' with its own run.json "
           f"(written {third.get('folder_read', {}).get('run_json_written_s_after_the_start')} s after its start) - the noted stamp of the "
           f"former run.json does not stand in the way of a run that finishes." if third else ""))
    add("")
    add("The window for the runs that ended by themselves with 0, 1 and 2 reads as the tree's (status, first line of the text, the push "
        "button); a press on Stop after the end is not called a stop on either side. The tree's own tests stay green on the copy (section 4).")
    add("")
    # ------------------------------------------------------------------------------------------------ 4
    add("## 4. Accept (3): the builder's tests - green on the copy, red on the tree's two files; how many run as ONE run")
    add("")
    rows = []
    for label, entry in (suites["candidate"].get("suites") or {}).items():
        failed = sorted({found[0] for found in (entry.get("failures") or []) + (entry.get("errors") or [])})
        rows.append([entry.get("module", "").rsplit(".", 1)[-1], f"the module's ROOT: {entry.get('root_mode')}; PCBX_HOME: {entry.get('home_mode')}"
                     + (f"; only {', '.join(entry.get('patterns') or [])}" if entry.get("patterns") else ""),
                     entry.get("ran"), "all green" if entry.get("ok") else "NOT green: " + ", ".join(failed), entry.get("seconds")])
    out.extend(table(["Module (the copy's file on the copy's pcbx)", "Mode", "Tests run", "Result", "Seconds"], rows))
    shell = (suites["candidate"].get("suites") or {}).get("shell", {})
    add(f"**How many shell tests run as ONE run (the coordinator's question of 22:28):** in my look the {shell.get('ran')} tests of "
        f"`test_plugin_shell.py` run as ONE run under 'es' (the module's ROOT and PCBX_HOME = ES): "
        f"{(shell.get('ran') or 0) - len(shell.get('failures') or []) - len(shell.get('errors') or [])} green, and the two that fail there are "
        f"the two a plain copy cannot pass in that mode - `test_it_prints_the_commands` (it needs the plugin to lie in ES itself: the "
        f"module's ROOT = the copy) and `test_a_copied_plugin_finds_es_through_its_note_or_the_environment` (it needs no PCBX_HOME) - "
        f"each green in a run of its own in the mode it needs. So every test is green, never all of them in ONE run: no single mode of a "
        f"plain copy can hold both. WHAT THE TREE WILL SHOW AFTER THE MOVE: all of them as one run - the tree is ES itself, so both modes "
        f"hold at once (the tree's 13 ran as one green run after B-602's move, 21:48); by reading, the new tests set no environment "
        f"variable and write only into their own scratch. I run `python -m unittest pcbx.tests.test_plugin_shell` and `...test_plugin_engine` "
        f"in the tree as one run each right after the move (my job `tree_suites`, as for B-602) and add the result below.")
    add("")
    rows = []
    for which, title in (("redtree", "the copy's tests over THE TREE'S `action.py` and `launcher.py` of today (B-603's red side)"),
                         ("red", "the copy's tests over push.py, action.py, launcher.py of BEFORE B-602 (B-602's red side)"),
                         ("red8", "the copy's engine tests over the push.py before B-602's point (8)")):
        for label, entry in (suites[which].get("suites") or {}).items():
            failed = sorted({found[0] for found in (entry.get("failures") or []) + (entry.get("errors") or [])})
            rows.append([title, entry.get("module", "").rsplit(".", 1)[-1], entry.get("ran"), len(failed), ", ".join(failed) or "-"])
    out.extend(table(["My red copy", "Module", "Tests run", "Not green", "Which"], rows))
    for entry in second.get("checks", []):
        if entry["point"] == "the tree":
            add(f"- {'as asked' if entry['ok'] else 'NOT AS ASKED'}: {entry['what']} - {entry['detail']}")
    add("")
    add("On the tree's two files the window test (KiCad's Python, never shown) and the stand-in tests are red, as accept (3) asks; "
        "an OLD test by name, `test_stop_ends_the_engine`, is red there at the first assert B-603 added to it ('stopped by you after') - "
        "its old part passes; `test_a_run_that_ends_by_itself_reads_as_before` is green on the tree's files too, as accept (2) asks.")
    add("")
    return finish(out, copy, first, name, first_name, stop, width, compare, second, stop_first, only_readme)


def finish(out, copy, first, name, first_name, stop, width, compare, second, stop_first, only_readme) -> int:
    add = out.append
    readme = (copy / "pcbx/plugin/README.md").read_text(encoding="utf-8").splitlines()
    # ------------------------------------------------------------------------------------------------ 5
    add("## 5. Accept (4): the README's sentences on Stop, held against the measurement")
    add("")
    start = next((index for index, line in enumerate(readme) if line.startswith("3. A window shows")), None)
    if start is not None:
        for line in readme[start:start + 9]:
            add(f"    {line}")
        add("")
    whole_text = " ".join(" ".join(readme).split())

    def held(fragment: str, note: str) -> None:
        there = " ".join(fragment.split()) in whole_text
        add(f"- '{fragment}'" + ("" if there else " (THIS SENTENCE IS NOT IN THIS README)") + f": {note}")

    held("After **Stop** the verdict reads *stopped by you after N s - NO result*, and the lines under it list what the run folder holds",
         "so in every stopped case of section 2 whose folder is not a whole result (Job, window, real engine).")
    held("Stop ends the run at once and does not write the best state reached - no report, no `run.json`, nothing that can be put into the open board",
         "the real engine stopped after 4 s, 14 s and 6 s left no run.json, no report and no board; the push was grey.")
    held("A stop in a run's last seconds can leave its board file already copied there: without `run.json` it is no result and may be cut off",
         "measured - the real engine stopped at the moment its board appeared left the board (and its project files) without "
         "run.json; the verdict says 'do not use it'. (That the file IS cut off was not produced; 'may be' is what the README says.)")
    held("Only a stop that reaches a run after its last file, `run.json`, was written reads *... but the run had already finished, its result is whole: done ...* - that result is used as after any run",
         "the 'whole' rows of section 2 (the push is live only there). With a REAL engine this case was not produced (the time "
         "between run.json and the end of the process is too short to hit); it is held with a process of the instrument's own.")
    held("To get the best state pcbx reaches within a time, give it a time limit instead of stopping it",
         "B-601's sentence on `--time-limit`; not measured here.")
    add("")
    # ------------------------------------------------------------------------------------------------ 6
    add("## 6. Accept (5) as the coordinator set it 22:06, and point (7): 'Tested, and not tested' and the docstring - read")
    add("")
    add("The coordinator's line of 22:06 replaced 'from CHECKER-V's table of K-601': the README says what the plugin's own tests and the "
        "stand-in hold, says that Stop ends a run without a result, and for a real KiCad POINTS to "
        "`results/verify/phase6_verification.md` (sections 2 and 7) - it may claim nothing of a real KiCad that that report does not hold.")
    add("")
    tested = next((index for index, line in enumerate(readme) if line.strip().lower().startswith("## tested")), 0)
    pointer = next((index for index, line in enumerate(readme) if line.startswith("**In a real KiCad**")), None)
    if pointer is not None:
        for line in readme[pointer:pointer + 5]:
            add(f"    {line}")
        add("")
    phase6 = PHASE6.read_text(encoding="utf-8", errors="replace").splitlines() if PHASE6.is_file() else []
    heads = [line for line in phase6 if line.startswith("## 2.") or line.startswith("## 7.") or line.startswith("### 7.")]
    add(f"- **What it says of a real KiCad is the pointer alone** ('this README claims nothing'). The report it points to, as it stood "
        f"when this was written ({sha(PHASE6)}, {len(phase6)} lines): " + "; ".join(f"'{short(line, 110)}'" for line in heads)
        + ". Section 2 has the table; section 7 has every try in a KiCad window with what it reached. The README names no result of "
        "any of them - so nothing in it can run ahead of the report.")
    add("- **The 'Tested' list against the tests** (read; each line of the list has its test - the builder names them in "
        "`tmp/builder-c/report_B-603.txt`, and I read the new ones): the Stop bullet = `test_stop_ends_the_engine` (a real `rules` run "
        "stopped through the launcher), `test_the_window_calls_a_stopped_run_stopped` (the window's own handler, KiCad's Python, never "
        "shown), `test_a_stopped_run_is_called_stopped_and_says_what_the_run_folder_holds` (a small process of the test's own over a "
        "folder in each state - empty, stage files only, a board without run.json, run.json without its board, a whole result, a folder "
        "that held a former run), `test_start_notes_what_lay_in_the_run_folder_before` (a real `rules` run into a finished run's folder, "
        "stopped at once), `test_a_run_that_ends_by_itself_reads_as_before`. The push lines are B-602's, verified there "
        "(`results/verify/B-602.md`) and again here (section 8).")
    add("- **'Not held by the tests above'** says of itself what is read in sources and not tried: 'the client library hands back one "
        "entry per item whatever KiCad made of it' - read by me in the installed `kipy/board.py`: `create_items` returns "
        "`unwrap(result.item)` for every entry of the answer and reads no status; 'the push counts the entries' - `push.py` line 327, "
        "`len(created or [])`; 'the push waits 5 seconds for each answer' - `push.py` line 276, `KiCad(timeout_ms=5000)`; 'exit code 3: "
        "look at the board, one Undo takes back what did go in' - `push.py` lines 124 - 126 for the commit that got no answer; 'the "
        "button is live again' - measured (section 8: after a push that ended with 3 the button is live); 'closing KiCad ... not tried', "
        "with the window's own question named - the window's `on_close` is held by my instrument (section 2).")
    add(f"- **Point (7), the fifth file `pcbx/tests/test_plugin_engine.py`** ({sha(ROOT / FIVE[4])} in the tree, {sha(copy / FIVE[4])} in "
        f"the copy; lines: {lines_changed(ROOT / FIVE[4], copy / FIVE[4])}) - " + docstring_note(ROOT / FIVE[4], copy / FIVE[4], "the tree's")
        + " Its 24 tests ran on these bytes (section 4). What the new sentence says of a real KiCad is held against the report in the "
        "line above: it names no result of a real KiCad.")
    add(f"- **The module docstring of `pcbx/plugin/pcbx_kicad/action.py`** ({sha(first / FIVE[1])} in the first copy, "
        f"{sha(copy / FIVE[1])} in the copy judged) - " + docstring_note(first / FIVE[1], copy / FIVE[1], "the first copy's"))
    add("")
    # ------------------------------------------------------------------------------------------------ 7
    add("## 7. What the window does with a verdict line that long (the coordinator's question of 22:28)")
    add("")
    side = (width.get("sides") or {}).get("candidate", {})
    add(f"Measured in KiCad's own Python (wx {side.get('wx')}), the window built and NEVER shown, laid out with a size event; system dpi "
        f"{side.get('system_dpi')}, the probe's process DPI-aware: {side.get('this_process_is_dpi_aware')} - so these are the numbers "
        f"of a 100 % screen; inside KiCad on a screen scaled above 100 % the text is wider and the window's 900 px are not (not measured).")
    add("")
    rows = []
    for case_name, case in (side.get("cases") or {}).items():
        seen = case.get("after_the_stop") or case.get("after_the_end") or {}
        wide = case.get("after_the_stop_in_a_window_1477_wide") or {}
        rows.append([case_name, seen.get("label_chars"), seen.get("label_px"), seen.get("room_px"), "yes" if seen.get("fits") else "NO",
                     f"'{seen.get('cut_off')}'" if seen.get("cut_off") else "-", ("yes" if wide.get("fits") else "NO") if wide else "-"])
    out.extend(table(["Case", "Characters of the status line", "Drawn width (px)", "Room the 900-px window gives (px)", "Fits",
                      "Cut off at the window's edge", "Fits in a window 1477 px wide"], rows))
    any_case = next(iter((side.get("cases") or {}).values()), {})
    seen = any_case.get("after_the_stop") or {}
    add(f"The status line is ONE line of a `wx.StaticText` (ellipsis style: {seen.get('ellipsis_style')}; it does not wrap): what is "
        f"wider than the room is cut at the window's right edge and nothing marks the cut. The same line is the first line of the "
        f"text box under it (it does not wrap either - a sideways scroll bar; about {seen.get('chars_of_the_first_line_inside_the_text_box')} "
        f"characters of it stand inside the box). The window can be made wider and maximized (resizable: {seen.get('frame_can_be_resized')}). "
        f"The words that matter stand first - 'stopped by you after N s - NO result'; what is lost of the two long lines is their end "
        f"('...nothing can be put into the open board', '...the run folder'). The tree's longest line of today has 97 characters. "
        f"A REMARK, not a point of the accept: a status line that wraps, or a shorter second half, would show all of it at 900 px.")
    add("")
    # ------------------------------------------------------------------------------------------------ 8
    add("## 8. B-602's accept and B-600's look again, on these bytes (their stamps are laid again with --tree)")
    add("")
    add(f"- **B-602** (`bench/verify/b602_push.py --candidate ... --base before_b602 all synth_led_6layer synth_unknown_parts`; 'the "
        f"tree' of every comparison is the kept state of the tree BEFORE B-602): {len(compare.get('checks', []))} checks, "
        f"{len(compare.get('checks', [])) - len([entry for entry in compare.get('checks', []) if not entry['ok']])} as asked (by point: "
        f"{by_point(compare.get('checks', []))})."
        + (f" The one that is not: '{only_readme[0]['what']}' ({only_readme[0]['detail']}) - B-603 REWROTE that section, which is its "
           f"own accept (5) and the coordinator's line of 22:06: it is taken out of B-602's count for this copy and judged in section 6. "
           f"The two sentences B-602 put into the README (a busy KiCad; 'Enable KiCad API' is off in a fresh KiCad) are still there." if only_readme else ""))
    add("- **push.py is the tree's bytes** (8a626bd27c0e); the window's push button after a push that did not go through is live again "
        "on the copy's `action.py` as on the tree's (the window measured again: section 7 of `results/verify/B-602.md` holds for it).")
    for entry in second.get("checks", []):
        if entry["point"] == "B-600":
            add(f"- B-600, {'as asked' if entry['ok'] else 'NOT AS ASKED'}: {entry['what']}" + (f" ({short(entry['detail'], 160)})" if entry["detail"] else ""))
    add("")
    # ------------------------------------------------------------------------------------------------ 9
    add(f"## 9. The first copy, `{first.relative_to(ROOT).as_posix()}`, and what the mend changed")
    add("")
    first_counted = [entry for entry in stop_first.get("checks", []) if entry.get("counts", True)]
    remark = [entry for entry in stop_first.get("checks", []) if not entry.get("counts", True)]
    add(f"The first copy (launcher.py {stop_first.get('files', {}).get('candidate', {}).get(FIVE[0])}, README.md "
        f"{stop_first.get('files', {}).get('candidate', {}).get(FIVE[3])}) was measured to its end: the stop {len(first_counted)} checks that "
        f"count, {len([entry for entry in first_counted if not entry['ok']])} not as asked; B-602's accept again 100 of 101 (the same one); "
        f"the second job 23 of 23 after my instrument was set right for a test that was given new asserts and for the README's new "
        f"heading (job `B-603+B-602+B-600_b603_judge_20261204-224131`).")
    if remark:
        add(f"MY REMARK ON IT (a check that did not count): {remark[0]['what']} - {remark[0]['detail']}")
    add(f"BUILDER-C mended it in `{copy.relative_to(ROOT).as_posix()}` (`file_stamp`, `Job.held_before`, the state 'old'); the "
        f"coordinator ruled 22:33 that the mended copy moves. There the same case is a check that counts (section 2). My three remarks "
        f"on the first copy's README (two sentences left out the whole case; 'by presses in its window' ran ahead of the report as it "
        f"stood 22:31; 'closing KiCad ... by the sources' left out the window's own question) are taken in README.md "
        f"{sha(copy / FIVE[3])}.")
    add("")
    return tail(out, copy, first, name, first_name)


def docstring_only(old_file: Path, new_file: Path) -> dict:
    """Is the difference between two Python files their docstrings alone? Both are parsed; the code of both is compared with
    every docstring taken out (`ast.dump`), and every changed line of the new file must lie inside a docstring of it."""
    import ast

    def parsed(path: Path):
        source = Path(path).read_text(encoding="utf-8")
        tree = ast.parse(source)
        spans = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant) and isinstance(first.value.value, str):
                    spans.append((first.lineno, first.end_lineno))
                    node.body = node.body[1:] or [ast.Pass()]
        return source.splitlines(), ast.dump(tree, include_attributes=False), spans

    old_lines, old_code, old_spans = parsed(old_file)
    new_lines, new_code, new_spans = parsed(new_file)
    changed_new, changed_old = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False).get_opcodes():
        if tag != "equal":
            changed_old += list(range(i1 + 1, i2 + 1))
            changed_new += list(range(j1 + 1, j2 + 1))
    inside = all(any(first <= line <= last for first, last in new_spans) for line in changed_new) and \
        all(any(first <= line <= last for first, last in old_spans) for line in changed_old)
    return {"the_same_bytes": old_lines == new_lines and Path(old_file).read_bytes() == Path(new_file).read_bytes(),
            "the_code_is_the_same_without_docstrings": old_code == new_code, "every_changed_line_lies_in_a_docstring": inside,
            "lines_changed_old": changed_old, "lines_changed_new": changed_new,
            "was": " ".join(old_lines[line - 1].strip() for line in changed_old),
            "now": " ".join(new_lines[line - 1].strip() for line in changed_new)}


def docstring_note(old_file: Path, new_file: Path, against: str) -> str:
    found = docstring_only(old_file, new_file)
    if found["the_same_bytes"]:
        return f"the same bytes as {against}."
    return (f"against {against}: the code is the same with every docstring taken out (`ast.dump`): "
            f"{found['the_code_is_the_same_without_docstrings']}; every changed line lies inside a docstring: "
            f"{found['every_changed_line_lies_in_a_docstring']} (lines {found['lines_changed_new']} of the copy's file). "
            f"WAS: '{found['was']}' NOW: '{found['now']}'")


def tail(out, copy, first, name, first_name) -> int:
    add = out.append
    add("## 10. What is NOT measured, and remarks that do not change the verdict")
    add("")
    add("- **The press on Stop in a real KiCad window was never made** - not by a test, not by me, not (as the report stood) by K-601's "
        "pass. What is measured is below the window: its handlers called on a window that is built in KiCad's Python and never shown.")
    add("- **A whole result after a stop** and **run.json without its board** were not produced with a real engine - only with a process "
        "of the instrument's own and folders written while it ran. 'A board file without run.json' WAS produced with the real engine "
        "(three times in my jobs, at 24 - 26 s of a 25-s run).")
    add("- **A board file that really is cut off** was not produced; the plugin says 'may be cut off'.")
    add("- **A stop that does not end the process** (taskkill failing) was not tried: by reading, the window then stays at 'stopping ...' "
        "with Stop grey until the process ends, and `cancel()` has noted the stop.")
    add("- **A folder that held a former run WITHOUT run.json** (a former stopped run): `start()` notes the stamp of run.json alone, so a "
        "stop within the first second of a run into such a folder would read 'the run folder holds only what the run wrote until then' "
        "of files a former run left. By reading only, not measured: the engine itself refuses such a folder ('--out folder is not empty "
        "and holds no earlier pcbx run', exit 2) within about a second, and the button never names an old folder.")
    add("- **`launcher.run(..., timeout=...)`** calls `cancel()` at its timeout - a script's run that timed out then reads 'stopped by "
        "you'. Tests and scripts only.")
    add("- **The width of the status line** on a screen scaled above 100 % (section 7), and how the line looks to a person.")
    add("- **Any system but Windows.**")
    add("")
    add("## 11. Jobs and files")
    add("")
    rows = [job_row("b603b_stop2", f"the stop on {name}, the last bytes (section 2, 3)"),
            job_row("b603b_measure", f"B-602's accept again on {name} (section 8)"),
            job_row("b603b_second", f"the builder's two modules on {name}, my red copies, B-600's look (section 4, 8)"),
            job_row("b603b_width", f"the long verdict line in the window, {name} (section 7)"),
            job_row("b603b_stop", f"the stop on {name} BEFORE its fifth file and its last README came (as asked; superseded by the first row)"),
            job_row("b603_stop", f"the stop on {first_name} (section 9)"),
            job_row("b603_measure", f"B-602's accept again on {first_name}"),
            job_row("b603_second", f"the two modules on {first_name} (3 expectations of my instrument outgrown)"),
            job_row("b603_judge", f"the kept data of the row above judged again with the instrument set right"),
            job_row("b603_width", f"the long verdict line, {first_name}"),
            job_row("b603_rehearsal3", "rehearsal on the tree's bytes (exit 1 as it must): it measured the former-run case on the tree"),
            job_row("b603_rehearsal2", "rehearsal on the tree's bytes (exit 1 as it must): the stop when the board appears"),
            job_row("b603_rehearsal", "rehearsal on the tree's bytes (exit 1 as it must)")]
    out.extend(table(["Job", "Started", "Seconds", "Exit", "Tree", "What"], rows))
    add("Instruments: `bench/verify/b603_stop.py` (" + sha(ROOT / "bench/verify/b603_stop.py") + "; commands `measure`, `width`, `readme`), "
        "`bench/verify/b602_push.py` (" + sha(ROOT / "bench/verify/b602_push.py") + "; `all`, `second`, `judge_second`, `tree_suites`), "
        "`bench/verify/b603_report.py` (this writer). Data: `results/verify_data/B-603/` (" + f"`{name}/stop.json`, `{name}/width.json`, "
        f"`{first_name}/`, `engine_b602c/` = the rehearsals), `results/verify_data/B-602/{name}/`. Scratch (kept): `tmp/checker-b/b602/{name}/`. "
        "The builder's report: `tmp/builder-c/report_B-603.txt`.")
    add("")
    REPORT.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {REPORT.relative_to(ROOT).as_posix()} ({len(out)} lines, {sha(REPORT)})")
    return 0


def after_the_move(copy: Path, changed_file: str) -> int:
    """Appends the section 'After the move' to the report (nothing above it is rewritten): the tree's five files are the
    stamped bytes of the copy, and the plugin's two test modules ran in the TREE itself, each as ONE run (my job
    `tree_suites` of bench/verify/b602_push.py)."""
    record = load(DATA_602 / f"tree_after_move_{copy.name}" / "suites_tree.json")
    if not record:
        print("NOT WRITTEN: no record of the tree's suites after the move")
        return 1
    text = REPORT.read_text(encoding="utf-8")
    if "\n## 12. After the move" in text:
        print("NOT WRITTEN: the report has its section 'After the move' already")
        return 1
    same = {item: (sha(ROOT / item), sha(copy / item),
                   (ROOT / item).is_file() and (copy / item).is_file() and (ROOT / item).read_bytes() == (copy / item).read_bytes())
            for item in FIVE}
    out = ["## 12. After the move (added after the stamps; nothing above this line was rewritten)", ""]
    add = out.append
    add(f"Written {time.strftime('%Y-%m-%d %H:%M')}. The tree's five files against the stamped bytes of `{copy.relative_to(ROOT).as_posix()}` "
        "(the last column compares the whole files, byte for byte):")
    add("")
    out.extend(table(["File", "The tree now", "The copy (stamped)", "The same bytes"],
                     [[f"`{item}`", found[0], found[1], "yes" if found[2] else "NO"] for item, found in same.items()]))
    rows = []
    for module_name, entry in (record.get("suites") or {}).items():
        rows.append([module_name, entry.get("tests_in_the_file"), entry.get("ran"), entry.get("last_line"), entry.get("exit"),
                     ", ".join(f"{found[0]}" for found in entry.get("not_green") or []) or "-", len(entry.get("skipped") or []),
                     entry.get("seconds")])
    out.extend(table(["Module, in the TREE as ONE run (`python -m unittest -v`, cwd = ES, no PCBX_HOME)", "Tests in the file", "Tests run",
                      "The run's last line", "Exit", "Not green", "Skipped", "Seconds"], rows))
    shell_ran = ((record.get("suites") or {}).get("test_plugin_shell") or {}).get("ran")
    add(f"Job: `{job('b603_tree_suites').get('job_id')}` (exit {job('b603_tree_suites').get('exit_code')}); data "
        f"`results/verify_data/B-602/tree_after_move_{copy.name}/`. The tree's files stood still while the two modules ran: "
        f"{record.get('stood_still')}. Everything as asked: {record.get('ok')}."
        + (f" As section 4 foretold: this is the first run in which all {shell_ran} tests of the shell module ran as ONE green run - in a "
           "plain copy no single mode holds all of them (the tree's then 13 tests ran so after B-602's move, "
           "`results/verify_data/B-602/tree_after_move/`)." if record.get("ok") else ""))
    add("")
    changed = Path(changed_file).read_text(encoding="utf-8", errors="replace").strip() if changed_file and Path(changed_file).is_file() else ""
    if changed:
        add("`python tools/swarm.py changed` after the move:")
        add("")
        for line in changed.splitlines()[:30]:
            add(f"    {line}")
        add("")
        named = [task for task in ("B-600", "B-601", "B-602", "B-603") if re.search(rf"^{task}\b", changed, re.M)]
        of_the_five = [item for item in FIVE if item in changed]
        others = [line.split()[0] for line in changed.splitlines() if re.match(r"[A-Z]-\d+\w*\s", line) and "CHECKER-B" not in line]
        add(("It names NO task of phase 6 (B-600, B-601, B-602, B-603)" if not named else
             "IT NAMES THESE TASKS OF PHASE 6: " + ", ".join(named))
            + (" and none of the five files of this move" if not of_the_five else
               "; OF THE FIVE FILES OF THIS MOVE IT NAMES: " + ", ".join(of_the_five))
            + (": the stamps of B-600, B-602 and B-603 (mine, 23:10) and of B-601 (CHECKER-V2's, 23:05) lie on the bytes the tree "
               "holds." + (" The tasks it does name are not of this move and not of my stamps." if others else "")
               if not named and not of_the_five else "."))
        add("")
    add("`bench/verify/b602_push.py` is " + sha(ROOT / "bench/verify/b602_push.py") + " now: since the stamped jobs ONE thing changed in it - "
        "`tree_suites` writes the record of a later move beside the record of B-602's move (`tree_after_move_<copy>`), so that the "
        "data `results/verify/B-602.md` names stays as it is.")
    add("")
    REPORT.write_text(text.rstrip("\n") + "\n\n" + "\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"appended: section 12 to {REPORT.relative_to(ROOT).as_posix()} ({len(REPORT.read_text(encoding='utf-8').splitlines())} lines, {sha(REPORT)})")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--copy", required=True)
    parser.add_argument("--first", default="")
    parser.add_argument("--verdict", default="not decided")
    parser.add_argument("--after", action="store_true", help="append the section 'After the move' (nothing above it is rewritten)")
    parser.add_argument("--changed", default="", help="a file with the output of `python tools/swarm.py changed`")
    args = parser.parse_args(argv)
    if args.after:
        return after_the_move(ROOT / args.copy, args.changed)
    return report(ROOT / args.copy, ROOT / args.first, args.verdict)


if __name__ == "__main__":
    sys.exit(main())
