"""C-705 - results/verify/C-705.md from the raw output of bench/verify/c705_low_ram.py (CHECKER-B's own).

    python bench/verify/c705_low_ram.py report

It reads tmp/checker-b/verify_c705/static.json (the two files compared) and measure.json (the scenarios), and the
records of my own jobs in tmp/checker-b/jobs/. It runs nothing. A point of the accept is PASS only when every check
that stands for it holds; a point whose measurement is missing is said to be NOT MEASURED.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "tmp" / "checker-b" / "verify_c705"
JOBS = ROOT / "tmp" / "checker-b" / "jobs"
TARGET = ROOT / "results" / "verify" / "C-705.md"
COPY = "tmp/coordinator/low_ram/copy"

# the accept's seven points: the words of the task, which scenarios stand for each, which facts of the static part
POINTS: List[Tuple[str, str, List[str], List[str]]] = [
    ("1", "the rule is NOT removed: with the switch ON its check, its numbers (0.5 GB, 20 s, 15 s more for every younger job), the youngest "
          "first, never a row of a judged run, and exit 122 are as they were; the two tests of the rule pass with the switch on; the diff of "
          "tools/job.py changes no line of the rule itself", ["on", "young", "run", "tests"], ["rule", "constants"]),
    ("2", "OFF BY DEFAULT: no file = off - a chat's job under low RAM is not ended and ends with its own exit code", ["off"], []),
    ("3", "the switch is read from the file at EVERY check: a job that is RUNNING follows a flip both ways with no restart", ["flip"], ["asked"]),
    ("4", "everything else is untouched: the start gate, --max-mb (126), --limit-s (124), the stop file (125), never twice (123), "
          "below-normal priority; tests/test_job_tool.py green as a whole in the copy", ["else", "tests"], ["named", "loop", "gate"]),
    ("5", "one line `low-RAM self-end: ON (...)` or `... OFF (...)` in `status` and in the dashboard's Swarm tab, the two agreeing for every way the file "
          "can be written; the WHOLE content is the word, anything else = OFF and said (amended 23:01); a test for both states",
     ["lines", "command", "tests", "window"], []),
    ("6", "the coordinator's options: the word `run`; the command `low-ram-end off / on / run`; with the switch off ONE line per episode in "
          "swarm/LOW_RAM.log; held_mb, peak_mb and `low_ram: switch` in swarm/JOBS.json", ["run", "command", "off"], []),
    ("7", "a file that cannot be read counts as off and ends no job", ["locked"], []),
]
# what a verdict does NOT rest on a measurement for - said in the table itself, beside the point
LIMITS = {"5": "the dashboard's line is measured as its FUNCTION; that the Swarm tab's label shows it is READ from the diff, not measured "
               "(the last section)"}


def read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def end_of(job_id: str) -> dict:
    try:
        last = (JOBS / job_id / "log.txt").read_text(encoding="utf-8").splitlines()[-1]
        return json.loads(last[4:]) if last.startswith("END ") else {}
    except (OSError, ValueError, IndexError):
        return {}


def my_jobs() -> List[dict]:
    """My jobs of task C-705, oldest first: the id, how it ended, what it judged."""
    found = []
    if JOBS.is_dir():
        for folder in sorted((path for path in JOBS.iterdir() if path.is_dir() and path.name.startswith("C-705_")),
                             key=lambda path: path.name.rsplit("_", 1)[-1]):          # by the time in the job's id
            job = read(folder / "job.json") or {}
            end = end_of(folder.name)
            found.append({"id": folder.name, "started": str(job.get("started") or "")[:19], "end": end,
                          "files": {name: str(digest)[:12] for name, digest in (end.get("files") or {}).items()}})
    return found


def static_facts(static: dict) -> Dict[str, Tuple[bool, str]]:
    """The facts the static part stands for, each (holds, sentence)."""
    job, swarm = static.get("job_py") or {}, static.get("swarm_py") or {}
    rule = job.get("memory_is_short_statements") or []
    asked = job.get("switch_asked_inside_the_check") or {}
    loop = job.get("loop_statements_changed") or []
    named = job.get("named_things_unchanged") or {}
    gate = swarm.get("named_things_unchanged") or {}
    return {
        "rule": (job.get("rule_statements_kept_word_for_word") == (job.get("rule_statements_of_the_tree") or 0) - 1 and len(rule) == 1,
                 f"tools/job.py, the rule `memory_is_short`: {job.get('rule_statements_kept_word_for_word')} of {job.get('rule_statements_of_the_tree')} "
                 "statements of the tree stand in the copy word for word (code compared without docstrings and comments); the one that "
                 "differs is `if free >= swarm.LOW_RAM_MB:`, which got one line, and two statements are new in front of the rule's own lines "
                 "(the switch block, `low_off.update`)"),
        "constants": (all(gate.get(name) for name in ("LOW_RAM_MB", "LOW_RAM_S")) and bool(named.get("EXIT_PC")),
                      "the bound LOW_RAM_MB (500 MB), the grace LOW_RAM_S (20 s) and EXIT_PC (122) are the tree's; `LOW_RAM_S + 15.0 * younger` "
                      "stands in the unchanged statements of the rule"),
        "asked": (bool(asked.get("calls_inside_memory_is_short")) and not asked.get("calls_elsewhere_in_run") and bool(asked.get("inside_the_while_loop"))
                  and bool(swarm.get("the_reader_reads_the_file_at_each_call")),
                  f"the switch is asked by ONE call `swarm.low_ram_end_on(going)` inside the check (copy line {asked.get('calls_inside_memory_is_short')}), "
                  f"nowhere else in run(); the check is called inside the job's `while True` loop (line {asked.get('memory_is_short_called_at')}); "
                  "the reader `low_ram_end_read` opens the file at each call and keeps no value"),
        "named": (bool(named) and all(named.values()) and job.get("top_level_changed_in_code") == ["run"],
                  f"tools/job.py: only run() differs in code; {sum(named.values())} of {len(named)} named things are the tree's "
                  f"({', '.join(named)})"),
        "loop": (len(loop) == 1 and "job_beat" in json.dumps(loop),
                 f"the loop of a running job: {(job.get('loop_statements_of_the_tree') or 0) - 1} of {job.get('loop_statements_of_the_tree')} statements word "
                 "for word (the stop file, the time limit, the memory bound, the low-RAM look and its exit) - the one that differs is the sign "
                 "of life, which carries held_mb and peak_mb"),
        "gate": (bool(gate) and all(gate.values()),
                 f"tools/swarm.py: the gate is the tree's by name, {sum(gate.values())} of {len(gate)} (start_gate, job_class, word_for, "
                 f"pc_memory_mb, judged_run, jobs_rows and the constants); code differs in {swarm.get('top_level_changed_in_code')}; "
                 f"{len(swarm.get('new') or [])} new names"),
    }


def report() -> int:
    static, measure = read(WORK / "static.json"), read(WORK / "measure.json")
    if not static or not measure:
        print("no static.json or no measure.json in tmp/checker-b/verify_c705: run `static` and `measure` first")
        return 2
    scenarios = {entry["scenario_key"]: entry for entry in measure.get("scenarios", [])}
    facts = static_facts(static)
    files = static.get("files") or {}
    jobs = my_jobs()
    same_copy = all((files.get(name) or {}).get("copy") == digest for name, digest in (measure.get("copy") or {}).items())
    out = ["# C-705 - the owner's switch of a job's self-end on low RAM (exit 122): verification by CHECKER-B", "",
           "The owner's decision of 2026-12-03 22:27 (docs/SWARM_BRIEF.md; D-333): the self-end of a chat's job on low RAM is lifted - the rule "
           "stays in tools/job.py behind ONE switch, the file swarm/LOW_RAM_END.txt, OFF by default, read at every check. Built by the "
           f"COORDINATOR in the copy `{COPY}`; verified here by a different agent BEFORE the swap into tools/.", "",
           "## What was judged", "",
           "| File | The tree (the 'before') | The copy | Lines added / removed |", "|---|---|---|---|"]
    for name, entry in files.items():
        out.append(f"| `{name}` | {entry.get('tree')} | {entry.get('copy')} | +{entry.get('lines_added')} / -{entry.get('lines_removed')} |")
    out += ["", f"The copy's hashes are the ones the coordinator named in copy_hashes.json: {all(entry.get('the_copy_is_what_was_named') for entry in files.values())}. "
            f"The scenarios were measured on these very files (measure.json carries the same five hashes: {same_copy}; the copy stood still while I "
            f"measured: {measure.get('the_copy_stood_still')}).", "",
            "## How it was measured", "",
            "- **My own scripts**: `bench/verify/c705_low_ram.py` (`static`: the tree's and the copy's files compared as code, statement by "
            "statement, with Python's ast - docstrings and comments left out), `bench/verify/c705_scenarios.py` (`measure`: the scenarios), "
            "`bench/verify/c705_report.py` (this file). The coordinator's tests were run too, as the accept itself names them (points 1, 4, 5) - "
            "no scenario of mine uses them.",
            "- **Where**: every tool that ran is the copy's file inside a root of my own, `tmp/checker-b/verify_c705/root` (tools/job.py, "
            "tools/swarm.py, tools/progress_dashboard.py copied hash for hash; its own `swarm/` and `tmp/`). The project's swarm/ folder was "
            "not touched: no job of a scenario stood in swarm/JOBS.json.",
            f"- **How low RAM was made**: the PC's free memory is the file PCBX_TEST_MEMORY_FILE names (the tool's own door for tests): 300 MB "
            f"'free' against the bound of 500 MB. The grace is the rule's own PCBX_LOW_RAM_S: {measure.get('grace_s'):g} s (12 s where a "
            f"scenario acts inside the grace) instead of 20 s, the warning PCBX_LOW_RAM_WARN_S {measure.get('warn_s'):g} s instead of 60 s; the "
            "15 s for a younger job were NOT shortened. The jobs of a scenario only sleep.",
            "- **My jobs** (tools/job.py of the project, `--tree " + COPY + "`: each hashes the task's five files in the copy at its start "
            "and its end):"]
    for job in jobs:
        end = job["end"]
        out.append(f"  - `{job['id']}`: " + (f"exit {end.get('exit')}, {end.get('why')}, {end.get('seconds')} s; judged {job['files']}; changed while it ran: "
                                             f"{end.get('changed') or 'nothing'}" if end else "NO END LINE")
                   + (" - EXIT 1: three expectations of MY OWN script were wrong in that run (the last section says which); the copy "
                      "did nothing wrong, and no verdict rests on this job" if end and end.get("exit") not in (0, None) else ""))
    out += ["", "## The verdict, point by point of the accept", "", "| Point | The accept says | Verdict | What stands for it |", "|---|---|---|---|"]
    verdicts = {}
    for number, words, keys, fact_keys in POINTS:
        missing = [key for key in keys if key not in scenarios]
        failed = [f"{key}: {entry['check']}" for key in keys if key in scenarios for entry in scenarios[key]["checks"] if not entry["ok"]]
        failed += [f"static: {facts[key][1][:90]}" for key in fact_keys if not facts[key][0]]
        verdict = "NOT MEASURED" if missing else ("FAIL" if failed else "PASS")
        verdicts[number] = verdict
        count = sum(len(scenarios[key]["checks"]) for key in keys if key in scenarios)
        out.append(f"| ({number}) | {words} | **{verdict}** | {count} checks in {', '.join('`' + key + '`' for key in keys)}"
                   + (f"; {len(fact_keys)} fact{'s' if len(fact_keys) != 1 else ''} of the two files" if fact_keys else "")
                   + (f"; LIMIT: {LIMITS[number]}" if number in LIMITS and "window" not in scenarios else "")
                   + (f"; MISSING: {', '.join(missing)}" if missing else "") + (f"; FAILED: {'; '.join(failed)[:400]}" if failed else "") + " |")
    overall = "PASS" if all(verdict == "PASS" for verdict in verdicts.values()) else ("FAIL" if "FAIL" in verdicts.values() else "NOT COMPLETE")
    out += ["", f"**All seven: {overall}.**", "", "## The two files compared (the `static` part)", ""]
    out += [f"- {'holds' if holds else '**DOES NOT HOLD**'}: {sentence}." for holds, sentence in facts.values()]
    job = static.get("job_py") or {}
    for change in job.get("memory_is_short_statements") or []:
        out += ["", "The one place of the rule that differs (the copy's statements, tree lines "
                f"{change.get('old_lines')} -> copy lines {change.get('new_lines')}):", "", "```python"] + list(change.get("new") or []) + ["```"]
    out += ["", "Repeat: `python bench/verify/c705_low_ram.py static` (it writes tmp/checker-b/verify_c705/static.json and prints every difference).", "",
            "## The scenarios (the `measure` part)", ""]
    for key, entry in scenarios.items():
        out += [f"### `{key}` - {'ok' if entry['ok'] else 'NOT OK'} ({sum(1 for check in entry['checks'] if check['ok'])} of {len(entry['checks'])} checks, "
                f"{entry.get('seconds')} s, {entry.get('time')})", ""]
        for check in entry["checks"]:
            got = "" if check.get("got") in (None, "", [], {}) else f" - got `{str(check['got'])[:260].replace('|', '/').replace('`', chr(39))}`"
            out.append(f"- {'ok' if check['ok'] else '**FAIL**'}: {check['check']}{got}")
        shown = {name: value for name, value in (entry.get("facts") or {}).items() if name not in ("lines",)}
        if shown:
            out += ["", "Measured: " + "; ".join(f"{name.replace('_', ' ')} = `{str(value)[:300].replace('`', chr(39))}`" for name, value in shown.items()) + "."]
        if key == "lines":
            lines = (entry.get("facts") or {}).get("lines") or []
            out += ["", "| The content of the file | Wanted | `status` | The dashboard |", "|---|---|---|---|"]
            out += [f"| `{line['content'].replace('|', '/')}` | {line['wanted']} | {line['status']} | {line['dashboard']} |" for line in lines]
        out.append("")
    out += ["Repeat: `python bench/verify/c705_low_ram.py measure` (the scenarios of mine, about 9 minutes, one light job; `--only window` "
            "for the window alone - it takes the keyboard focus while it runs, see below) and "
            "`python bench/verify/c705_low_ram.py measure --only tests` (the copy's own tests; they hold up to 400 MB for a moment).", "",
            "## What was not measured, and what was found on the way", ""]
    window = (scenarios.get("window") or {}).get("facts") or {}
    if window:
        rested, gone, back = window.get("locked_after_7_s_of_rest") or {}, window.get("progress_json_gone") or {}, window.get("progress_json_back") or {}
        fit = window.get("fit") or {}
        needs = {line["content"]: line["needs_px"] for line in fit.get("lines") or []}
        out += [
            "- THE WINDOW ITSELF, ADDED 2026-12-04 00:15 (the verdict of 23:41 named it as its one limit; the coordinator's word of 23:42: "
            "measure it). No test of the copy builds the window (tests/test_dashboard_live.py works 'without a window'), so scenario "
            "`window` builds it the way the dashboard's own `--selftest` does (no title bar, alpha 0: laid out, not visible), lets ITS OWN "
            f"timer refresh it and reads the label of the Swarm tab: the label is a child of that tab's frame; {len(window.get('steps') or [])} "
            f"changes of the file and of the judged run, each on the tab within {window.get('slowest_step_s')} s at the most (the window "
            f"refreshes every {(window.get('built') or {}).get('refresh_ms', 0) / 1000:g} s) and each agreeing with `status`; ON in the text "
            "colour, OFF muted; a file another process holds right after a change: OFF (cannot be read) on the tab as in `status`. The "
            f"dashboard's own `--selftest` in my root: exit {(window.get('selftest_in_my_root') or {}).get('exit')}, texts cut off: 0.",
            "- SEEN IN THE WINDOW, BESIDE THE ACCEPT (1) - a file that has RESTED and is then held by another process: the window opens "
            "the file once per change (and for 5 s after one), so it keeps its last word. Measured: `on`, 7 s of rest, then held with "
            f"no sharing - the tab went on saying `{str(rested.get('label_while_locked'))[:24]}...` while `status` said "
            f"`{str(rested.get('status_while_locked'))[:66]}...`; the two agreed while it was held: {rested.get('the_two_agree_while_locked')}; "
            f"after the release both said ON again: {rested.get('on_again_after_the_release')}. The jobs follow `status` (accept (7), "
            "scenario `locked`): for as long as such a hold lasts the window says ON where nothing is ended.",
            "- SEEN IN THE WINDOW, BESIDE THE ACCEPT (2) - `refresh` shows the Swarm tab only when PROGRESS.json was read, as the tree "
            "does for the whole tab. Measured: PROGRESS.json taken away, the file flipped from `on` to `off` - the tab followed within "
            f"7 s: {gone.get('the_label_followed_the_flip_to_off')} (it still said ON, `status` said OFF); the window's bottom line said "
            f"`{str(gone.get('bottom_line'))[10:]}`, in red: {gone.get('bottom_line_is_red')}; PROGRESS.json back: the tab said OFF after "
            f"{back.get('seconds')} s.",
            f"- The line's length: `on` needs {needs.get('`on`')} px, `run` {needs.get('`run`')} px, a wrong word of 23 characters "
            f"{needs.get('a long wrong word')} px; the window opens {fit.get('window_px')} px wide and may be made as narrow as 620 px - "
            "there the end of the ON line is cut, its beginning (ON / OFF and the word) is not. The label's own width on the screen was "
            "not measured (in my window the tab's frame was not laid out: it gave 1 px).",
            "- A SIDE EFFECT OF THE MEASUREMENT, TO KNOW: a window built this way cannot be seen, but it seems to TAKE THE KEYBOARD "
            "FOCUS - ten seconds after scenario `window` began (it ran 63 s) the desktop's foreground window was a `python` process "
            "with the dashboard's title (the owner's own dashboard runs as `pythonw`): in all likelihood mine; after its end the "
            "owner's browser was in front again. The dashboard's own `--selftest` builds its window the same way."]
    else:
        out += [
            "- The dashboard's WINDOW was not opened by me, and NO TEST OF THE COPY BUILDS IT EITHER (tests/test_dashboard_live.py works "
            "'without a window': its new test asks the function `low_ram_end_line()`, as my scenario `lines` does in a process that lives "
            "on). That the Swarm tab SHOWS that line is READ from the diff, not measured: the label is made in `build_swarm_tab` with the "
            "line and set again in `show_swarm` (`self.low_ram_label.configure(text=switch, ...)`, in front of that function's early "
            "return). `refresh` calls `show_swarm` only when PROGRESS.json was read and the tabs before it did not raise - as the tree does "
            "for the whole Swarm tab: while that fails the line stands as it last was, and the window's bottom line says in red that the "
            "file could not be read. It can be measured with no visible window, the way the dashboard's own `--selftest` builds one (no "
            "title bar, alpha 0): not done for this verdict."]
    out += [
            "- The numbers 0.5 GB and 20 s themselves were not waited for: they are the tree's constants (the `static` part) and the "
            "sentence of a job that ended itself names the bound; the grace was run at 3 s and 12 s, the 15 s for a younger job in full.",
            "- A job that started BEFORE the swap keeps the old rule in its own process (the owner's text says so): not a matter of the copy, "
            "not measured.",
            "- FOUND AND DECIDED BEFORE THE MEASUREMENT (told to the coordinator 22:59, its answer 23:01): the reader took the FIRST WORD of "
            "the file, so `on now`, `on off` or `on # a note` switched the rule ON - the side that ends jobs. The copy was changed: the WHOLE "
            "content is the word (swarm.py d8a7005787c3, the dashboard 7f6732731171); my scenario `lines` asks eleven such contents and each "
            "is OFF and said. The dashboard's kept value (the folder's listing: `off` and `run` have the same size) was changed in the same "
            "step: it reads the file again for 5 s after every change; `lines` flips 72 times without a pause and compares.",
            "- A TRAP OF cmd.exe, NOT OF THE COPY (measured in `lines`): `echo on > swarm\\LOW_RAM_END.txt` typed in cmd.exe leaves an EMPTY "
            "file - `echo on` is cmd's own switch and prints nothing. The rule then stays OFF, and both lines say so (`says ''`, none of off / "
            "on / run - counted as off): the safe side, but not what the hand meant. PowerShell's `'on' > file`, `Set-Content` and `Out-File`, "
            "and the one-line command `python tools/swarm.py low-ram-end on`, write the word.",
            "- MY OWN SCRIPT WAS WRONG THREE TIMES ON THE WAY, the copy never: in the first run of `lines` my two cmd.exe checks passed although "
            "cmd.exe had written nothing (the file still held the bytes of the check before - seen in the raw output, set right: every shell "
            "check now takes the file away first and asks for the very bytes that shell writes); the run after it (job "
            "`C-705_c705_measure2_...`, exit 1) then failed on three expectations of mine that were wrong - cmd.exe's `echo on` (above, twice) "
            "and a `0.0 or 9` in my check of the writer's wait. The third run (`..._measure3_...`) is the one whose results stand for `lines` "
            "and `command`.", "",
            f"Made {time.strftime('%Y-%m-%dT%H:%M:%S')}+05:30 by `python bench/verify/c705_low_ram.py report` from tmp/checker-b/verify_c705/static.json "
            f"(sha256 {hashlib.sha256((WORK / 'static.json').read_bytes()).hexdigest()[:12]}) and measure.json "
            f"(sha256 {hashlib.sha256((WORK / 'measure.json').read_bytes()).hexdigest()[:12]}).", ""]
    text = "\n".join(out)
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"written: results/verify/C-705.md ({len(out)} lines; sha256 {hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]})")
    print("the verdict: " + "; ".join(f"({number}) {verdict}" for number, verdict in verdicts.items()) + f" - all seven: {overall}")
    return 0 if overall == "PASS" else 1
