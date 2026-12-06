"""
bench/verify/b602_report.py - the evidence file of CHECKER-B's verification of task B-602 (with the look again at B-600):
results/verify/B-602.md, written from the JSON files that bench/verify/b602_push.py left in results/verify_data/B-602/.

    python bench/verify/b602_push.py --candidate tmp/builder-c/engine_b602c report --verdict pass --summary "..."

It measures nothing and starts nothing; it reads what the jobs wrote.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import List

import b602_push as m

FIRST_ROUND = "engine_b602b"
JOBS = (("b602_measure", "my measurement on engine_b602b, first run (two checks of MY instrument were wrong - see 11)"),
        ("b602_measure2", "my measurement on engine_b602b"),
        ("b602_second", "the builder's tests on engine_b602b and on my red copy; B-600's look on its plugin"),
        ("b602c_measure", "my measurement on engine_b602c - THE CANDIDATE THE MOVE TAKES"),
        ("b602c_second", "the builder's tests on engine_b602c and on my two red copies; B-600's look on its plugin"),
        ("b602_tree_suites", "AFTER THE MOVE: the plugin's two test modules in the tree, each as one run (section 12)"),
        ("m5_after", "AFTER THE MOVE: the `after` check of K-510's rows (section 12)"))
KIND_WORDS = {"busy": "ApiError AS_BUSY", "not_ready": "ApiError AS_NOT_READY", "unhandled": "ApiError AS_UNHANDLED",
              "unpack": "ApiError without a status of KiCad", "lost": "the library's ConnectionError",
              "timeout": "built-in TimeoutError", "other": "RuntimeError"}


def table(header: List[str], rows: List[List[object]]) -> List[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    return lines + ["| " + " | ".join(str(cell).replace("|", "\\|").replace("\n", " ") for cell in row) + " |" for row in rows]


def load(folder: Path, name: str, default=None):
    path = folder / name
    return m.read(path) if path.is_file() else default


def job_facts(name: str) -> dict:
    path = m.ROOT / "tmp" / "checker-b" / "jobs" / f"{name}.json"
    return m.read(path) if path.is_file() else {}


def yes(value) -> str:
    return "yes" if value else "NO"


def report(verdict: str, summary: str) -> int:
    data = m.DATA
    first = m.DATA_BASE / FIRST_ROUND
    name = m.CANDIDATE.name
    compare, static, window = load(data, "compare.json", {}), load(data, "static.json", {}), load(data, "window.json", {})
    second, files = load(data, "second.json", {}), load(data, "files.json", {})
    boards = list((compare.get("boards") or {}).keys())
    sides = {board: {side: load(data, f"side_{side}_{board}.json", {}) for side in ("tree", "candidate")} for board in boards}
    checks = compare.get("checks") or []
    second_checks = second.get("checks") or []
    counting = [entry for entry in checks if entry.get("counts", True)]
    first_compare, first_second = load(first, "compare.json", {}), load(first, "second.json", {})
    lines: List[str] = []
    add = lines.append
    add("# B-602 - the plugin's push when KiCad answers and refuses, the push button of the result window, the nanometres: "
        "verification by CHECKER-B (own measurement), with the look again at B-600")
    add("")
    add(f"Written {time.strftime('%Y-%m-%d %H:%M')} from `results/verify_data/B-602/` by `python bench/verify/b602_push.py --candidate "
        f"{m.rel(m.CANDIDATE)} report`. Task B-602 (BUILDER-C, phase 6): 'a KiCad that answers but refuses a call - busy with a tool, a "
        "fill or an open box - ends the push with a plain sentence and its own exit code, never with a traceback and never with half "
        "a commit'; accept points (1), (1a), (2)-(5), (7) and - added 2026-12-04 21:21 from my finding - (8) 'the push lays the result "
        "file's copper to the nanometre'. Verified together with the look again at B-600 (the plugin shell) on the plugin's final "
        "bytes, on the coordinator's order of 20:50 and its lines of 21:21 / 21:22.")
    add("")
    add(f"**THE CANDIDATE JUDGED: `{m.rel(m.CANDIDATE)}`** - the copy the move takes. The first round ran on `tmp/builder-c/{FIRST_ROUND}` "
        "(the candidate before point (8)); its four files that did not change since are the same bytes in both copies (section 0).")
    add("")
    add(f"**Verdict: {verdict.upper()}** - {summary}")
    add("")
    add(f"My measurement: {len(counting)} checks of the accept, {len([entry for entry in counting if not entry['ok']])} not as asked "
        f"(`{m.rel(data / 'compare.json')}`); the builder's tests and B-600's look: {len(second_checks)} checks, "
        f"{len([entry for entry in second_checks if not entry['ok']])} not as asked (`{m.rel(data / 'second.json')}`). By accept point: "
        + "; ".join(f"{point}: {len([entry for entry in counting + second_checks if entry['point'] == point])}"
                    for point in sorted({entry["point"] for entry in counting + second_checks})) + ".")
    add("")

    # ------------------------------------------------------------------------------------------------ 0
    add("## 0. The files that were judged")
    add("")
    rows = []
    for file_name, facts in (static.get("files") or {}).items():
        before = m.sha(m.ROOT / "tmp" / "builder-c" / FIRST_ROUND / file_name)[:12] if (m.ROOT / "tmp" / "builder-c" / FIRST_ROUND / file_name).is_file() else "-"
        rows.append([f"`{file_name}`", facts["tree"], before, facts["candidate"], f"+{facts['added']} -{facts['removed']}",
                     yes(before == facts["candidate"]) if before != "-" else "-"])
    lines += table(["File", "The tree BEFORE the move (sha256, 12 digits)", f"{FIRST_ROUND}", f"{name} (JUDGED)",
                    "Lines against the tree before the move", "The same bytes in both copies"], rows)
    add("")
    pcbx_files = static.get("pcbx_files") or {}
    add(f"Of the {pcbx_files.get('candidate')} files the copy's `pcbx/` holds, {len(pcbx_files.get('differ') or [])} differ from the "
        f"tree's: " + ", ".join(f"`{entry}`" for entry in pcbx_files.get("differ") or []) + " - B-602's six and the two of B-339 "
        "(the copy was made from the tree as the move M5 leaves it; they are not B-602's and no measurement here reaches them). "
        f"The copy holds no file the tree has not; the tree's `pcbx/` has {pcbx_files.get('tree')} files "
        f"({len(pcbx_files.get('only_in_the_tree') or [])} the copy does not hold: `pcbx/ext/` and the like). The six files of the "
        f"candidate and of the tree stood still under my measurement: {yes(files.get('stood_still'))}.")
    add("")

    # ------------------------------------------------------------------------------------------------ 1
    add("## 1. How it was measured")
    add("")
    add("- **Nothing here talks to a running KiCad and nothing shows a window** (the owner's order of 2026-12-04 20:24; from 21:12 a "
        "real KiCad window of CHECKER-V's pass stood on the screen with its API on). In the measuring process `kipy.KiCad` is "
        "replaced by a stand-in; every process the instrument starts has `KICAD_API_SOCKET` set to a pipe that does not exist; my "
        "boards are not the board of the pass. ONE case uses the client library's real class, told to dial exactly that missing "
        "pipe (section 2, exit 3). The wx window is built in KiCad's own Python (`pcbx.kicad.run_python`, no console window) and "
        "never shown; `wx.MessageBox` is replaced by a stand-in that answers. No agent-host application tool was used.")
    add("- **Both sides in processes of their own**: the tree's `pcbx.plugin.push` and the candidate's, each with its own `pcbx` "
        "first on the path, on the same two finished route runs (made once by the tree's engine - B-602 touches no file of the "
        "engine - on copies of benchmark route inputs):")
    add("")
    rows = []
    for board in boards:
        made = load(data, f"route_{board}.json", {})
        cand = sides[board]["candidate"]
        rows.append([board, f"`{made.get('run_folder')}`", made.get("exit_code"), made.get("seconds"), made.get("new_tracks"),
                     made.get("new_vias"), (cand.get("one_nanometre") or {}).get("values_of_the_plan"),
                     f"{(cand.get('one_nanometre') or {}).get('values_cut_by_1_nm')} ({(cand.get('one_nanometre') or {}).get('which')})"])
    lines += table(["Board", "Run folder", "Exit of `pcbx route`", "Seconds", "New tracks", "New vias", "Values of the plan (mm)",
                    "Of them cut by 1 nm by the client library's `from_mm()`"], rows)
    add("")
    any_side = sides[boards[0]]["candidate"] if boards else {}
    add(f"- **The stand-ins.** For what must NOT change (accept (2)): the stand-in of B-601's verification itself - `Recorder` and "
        f"`StandIn` of CHECKER-V's `results/verify/scripts/verify_b601.py`, its reader of the board files and its comparison of the "
        f"created items. For what B-602 adds: my own stand-in (`OpenBoard`, `OpenKiCad` in `bench/verify/b602_push.py`) that keeps what "
        f"KiCad would keep - items created while a commit is open are pending, a commit puts them into the board, a drop forgets "
        f"them - and fails ONE call with an exception of the client library as it is installed (kicad-python "
        f"{any_side.get('kicad_python')}: an answer whose status is not AS_OK is `ApiError(message, raw_message, code)`, a failed "
        f"dial, send or receive its `ConnectionError`). Everything goes through `push.main()`, as the button runs it.")
    add("- **The builder's tests** ran as a second thing, in my own harness (section 4); they are not my proof of (1), (1a), (2), "
        "(7), (8).")
    add("")

    # ------------------------------------------------------------------------------------------------ 2
    add("## 2. Accept (2): the push that goes through does not change; the five refusals and exit 3 answer as before")
    add("")
    rows = []
    for board in boards:
        tree, cand = sides[board]["tree"], sides[board]["candidate"]
        for key, label in (("success_push", "`push()` on CHECKER-V's stand-in"), ("success_main", "`main()` with it in the place of `kipy.KiCad`")):
            old, new = tree.get(key) or {}, cand.get(key) or {}
            old_items, new_items = old.get("items") or {}, new.get("items") or {}
            rows.append([board, label, " ".join((new.get("kicad_calls") or []) + (new.get("calls") or [])),
                         yes(old.get("calls") == new.get("calls") and old.get("kicad_calls") == new.get("kicad_calls")),
                         f"{new_items.get('tracks')} tracks, {new_items.get('vias')} vias",
                         "byte for byte" if old_items.get("in_order_sha256") == new_items.get("in_order_sha256") else
                         f"all but {old_items.get('items_unlike_the_result_file')} (the values the tree cut by 1 nm, point (8))",
                         f"{len(new.get('commits') or [])} commit, {new.get('dropped')} drops: `{(new.get('commits') or ['-'])[0]}`",
                         yes(old.get("commits") == new.get("commits"))])
    lines += table(["Board", "How", "The calls of the candidate, in order", "The tree's calls the same", "Items created",
                    "The same items as the tree's", "Commits", "The same message"], rows)
    add("")
    if boards:
        new = sides[boards[0]]["candidate"]["success_main"]
        add(f"Through `main()`: exit {new.get('exit')} on both sides, one line, nothing on stderr; the client library's class is made the "
            f"same way on both sides (`{new.get('constructed')}`); the line: \"{new.get('stdout')}\".")
        add("")
    rows = []
    for board in boards:
        tree, cand = sides[board]["tree"], sides[board]["candidate"]
        for label, new in (cand.get("refusals") or {}).items():
            old = (tree.get("refusals") or {}).get(label) or {}
            rows.append([board, label, f"{old.get('exit')} / {new.get('exit')}", yes(old.get("stdout") == new.get("stdout")),
                         new.get("created"), " ".join(new.get("calls") or []) or "none", (new.get("stdout") or "")[:150]])
    lines += table(["Board", "The refusal of B-601", "Exit code tree / candidate", "The same sentence", "Items created",
                    "Calls on the board (candidate)", "The sentence"], rows)
    add("")
    add("One difference in the calls, in a refusal only: with another board open the tree's push reads the name twice (once for the "
        "comparison, once for the sentence), the candidate's once. The answer is the same.")
    add("")
    rows = []
    for board in boards[:1]:
        tree, cand = sides[board]["tree"], sides[board]["candidate"]
        for label, new in (cand.get("exit3") or {}).items():
            old = (tree.get("exit3") or {}).get(label) or {}
            rows.append([label, f"{old.get('exit')} / {new.get('exit')}", yes(old.get("stdout") == new.get("stdout")),
                         (new.get("stdout") or "")[:230] + (f" ({new.get('seconds')} s)" if new.get("seconds") is not None else "")])
    lines += table([f"Exit 3 as before ({boards[0] if boards else '-'}; the other board the same)", "Exit code tree / candidate",
                    "The same sentence", "The sentence"], rows)
    add("")

    # ------------------------------------------------------------------------------------------------ 3
    add("## 3. Accept (1), (1a): ONE call fails - the first request or one of the eight after it")
    add("")
    add(f"{len(m.CALLS)} calls x {len(m.KINDS)} kinds of error = {len(m.CALLS) * len(m.KINDS)} cases a board, each through `main()` on my "
        "stand-in. Asked of each case (function `judge_case`): the exit code; ONE line on stdout and nothing on stderr (a traceback "
        "only for exit 4); KiCad's own words in brackets; no item in the board; no commit taken and none left open (dropped exactly "
        "once when one was open); the calls before the failing one are those of a push that goes through, none after it but the "
        "drop; no call made twice (no second try).")
    add("")
    for board in boards[:1]:
        summary = compare["boards"][board]
        for side in ("candidate", "tree"):
            rows = [[f"`{call}`"] + [summary["exit_codes"][side][call][kind] for kind in m.KINDS] for call in m.CALLS]
            add(f"Exit codes, **{'the candidate ' + sides[board]['candidate'].get('push_py', '') if side == 'candidate' else 'the tree ' + sides[board]['tree'].get('push_py', '')}** "
                f"({board}):")
            add("")
            lines += table(["The call that fails"] + [KIND_WORDS[kind] for kind in m.KINDS], rows)
            add("")
    same_codes = len({json.dumps(compare["boards"][board]["exit_codes"], sort_keys=True) for board in boards}) == 1
    for board in boards:
        summary = compare["boards"][board]
        add(f"- {board}: {summary.get('cases_as_asked_on_the_candidate')} of {summary.get('cases')} cases as asked on the candidate; on "
            f"the tree's push.py {len(summary.get('cases_not_as_asked_on_the_tree') or [])} are NOT as asked (my own red side: a "
            f"traceback and exit 4 where 5 or 3 is asked, exit 3 'cannot be reached' for a KiCad that answered 'busy' at the first "
            f"request, a commit left open after a refused `push_commit`) and {len(summary.get('cases_as_asked_on_the_tree_too') or [])} "
            f"are as asked there too (what must not change: " + ", ".join(summary.get("cases_as_asked_on_the_tree_too") or []) + ").")
    add(f"- The exit codes are the same on both boards: {yes(same_codes)}.")
    add("- `get_project` with an error that is neither the library's ApiError nor a lost connection: the push goes on without the "
        "project folder, as before B-602 (exit 0). The tree went on after EVERY failure of `get_project`; the candidate ends with 5 "
        "or 3 when it is an ApiError or a lost connection (in kicad-python as installed `get_project()` and `name` send nothing to "
        "KiCad, so this cannot happen there today).")
    add("")
    add("What the candidate says (one line each, the whole of stdout):")
    add("")
    if boards:
        matrix = sides[boards[0]]["candidate"].get("matrix") or {}
        rows = []
        for call in m.CALLS:
            case = matrix.get(f"{call}|busy") or {}
            rows.append([f"`{call}`", "busy", case.get("exit"), case.get("stdout")])
        for key in ("get_board|not_ready", "get_tracks|unhandled", "get_tracks|unpack", "get_tracks|lost", "create_items|lost",
                    "push_commit|lost", "get_nets|timeout", "create_items|other", "push_commit|other"):
            case = matrix.get(key) or {}
            call, kind = key.split("|")
            rows.append([f"`{call}`", KIND_WORDS[kind], case.get("exit"), case.get("stdout")])
        lines += table(["The call that fails", "With", "Exit", "The line"], rows)
        add("")
        drops = sides[boards[0]]["candidate"].get("drops") or {}
        rows = []
        for key, case in drops.items():
            call, kind, drop_kind = key.split("|")
            rows.append([f"`{call}`", KIND_WORDS[kind], KIND_WORDS[drop_kind], case.get("exit"), case.get("drop_attempts"),
                         case.get("in_board"), yes("did not take the drop" in (case.get("stdout") or "")) if kind != "other" and
                         not (kind == "lost" and call == "push_commit") else ("no drop is sent: 'LOOK AT THE BOARD'" if kind == "lost"
                                                                              else "the sentence of exit 4: 'look at the board'")])
        add("KiCad does not take the drop of the open commit either:")
        add("")
        lines += table(["The call that fails", "With", "The drop fails with", "Exit", "Drops sent", "Items in the board",
                        "The line says that the drop was not taken"], rows)
        add("")
        taken = sides[boards[0]]["candidate"].get("commit_taken_answer_lost") or {}
        add(f"The commit is TAKEN and only its answer is lost: exit {taken.get('exit')}, {taken.get('in_board')} items in the board, "
            f"{taken.get('drop_attempts')} drops sent - \"{taken.get('stdout')}\". The tree: exit "
            f"{(sides[boards[0]]['tree'].get('commit_taken_answer_lost') or {}).get('exit')} with a traceback.")
        add("")

    # ------------------------------------------------------------------------------------------------ 4
    add("## 4. Accept (3): the builder's tests - green on the candidate, red on the tree's files")
    add("")
    add("In MY harness (`b602_push.py suites`, one process a module): the copy's `pcbx` first on the path, the copy's test file; "
        "the module's `ROOT` set to ES where a test needs the Python environment and the scratch folder of ES (a plain copy has "
        "neither), `PCBX_HOME` = ES so that the copy's launcher finds an engine (it starts THE TREE'S engine - B-602 touches no "
        "file of it), the run folders of the tests in my scratch, a benchmark board the copy does not hold taken from the tree. "
        "The plugin, the package and the fixtures under test stay the copy's.")
    add("")
    rows = []
    for which in ("candidate", "red", "red8"):
        record = load(data, f"suites_{which}.json")
        if not record:
            continue
        for label, entry in record["suites"].items():
            failed = sorted({found[0] for found in (entry.get("failures") or []) + (entry.get("errors") or [])})
            rows.append([{"candidate": f"the candidate `{record['copy']}`", "red": f"MY red copy `{record['copy']}` (the tree's push.py, "
                          "action.py, launcher.py)", "red8": f"MY second red copy `{record['copy']}` (push.py "
                          f"{record['files'].get('pcbx/plugin/push.py')} of {FIRST_ROUND})"}[which],
                         f"`{entry['module'].rsplit('.', 1)[-1]}`" + (f", only `{entry['patterns'][0]}`" if entry.get("patterns") else ""),
                         f"ROOT {entry.get('root_mode')}, PCBX_HOME {entry.get('home_mode')}", entry.get("ran"), len(failed),
                         len(entry.get("skipped") or []), entry.get("seconds"),
                         ", ".join(name.split(".", 1)[-1] for name in failed)[:900] or "-"])
    lines += table(["On", "Module", "Mode", "Ran", "Not green", "Skipped", "Seconds", "Not green: which"], rows)
    add("")
    cand_suites = load(data, "suites_candidate.json", {})
    new_tests = cand_suites.get("new_tests_of_b602") or {}
    engine_new = new_tests.get("pcbx/tests/test_plugin_engine.py") or []
    red_suites = load(data, "suites_red.json", {})
    red_failed = sorted({found[0] for found in ((red_suites.get("suites") or {}).get("engine") or {}).get("failures", [])})
    add(f"- `test_plugin_engine.py`: {len(m.test_names(m.CANDIDATE / 'pcbx/tests/test_plugin_engine.py'))} tests, "
        f"{len(engine_new)} of them new against the tree's {(cand_suites.get('tests_of_the_tree') or {}).get('pcbx/tests/test_plugin_engine.py')}. "
        f"On my red copy {len(set(red_failed) & set(engine_new))} of the new ones fail and no test the tree has; the new tests that "
        f"pass there are the ones that guard what must not change: "
        + ", ".join(f"`{entry.split('.', 1)[-1]}`" for entry in sorted(set(engine_new) - set(red_failed))) + ".")
    add(f"- `test_plugin_shell.py`: {len(m.test_names(m.CANDIDATE / 'pcbx/tests/test_plugin_shell.py'))} tests, new: "
        + ", ".join(f"`{entry.split('.', 1)[-1]}`" for entry in new_tests.get("pcbx/tests/test_plugin_shell.py") or []) + ". "
        "In a plain copy the module is never green as ONE run: `test_a_copied_plugin_finds_es_through_its_note_or_the_environment` "
        "asserts that a bare copy finds NO home (so it fails while PCBX_HOME is set) and `test_it_prints_the_commands` compares the "
        "printed home with the module's ROOT (so it fails while ROOT is ES and the install script names the copy). Each is green in "
        "the mode it needs (the table). The thirteen as one run are possible in the tree only, after the move.")
    add("")

    # ------------------------------------------------------------------------------------------------ 5, 6
    cand_static, tree_static = (static.get("sides") or {}).get("candidate") or {}, (static.get("sides") or {}).get("tree") or {}
    add("## 5. Accept (4): HR-TOOL-03, read from the candidate's sources with `ast`")
    add("")
    lines += table(["What", "The candidate", "The tree"], [
        ["Files under `pcbx/plugin` that import or name `kipy`", ", ".join(cand_static.get("files_that_import_kipy") or []),
         ", ".join(tree_static.get("files_that_import_kipy") or [])],
        ["Called or read on the board in `push.py`", ", ".join(cand_static.get("on_the_board_in_push") or []),
         "the same" if cand_static.get("on_the_board_in_push") == tree_static.get("on_the_board_in_push") else
         ", ".join(tree_static.get("on_the_board_in_push") or [])],
        ["Called on KiCad in `push.py`", ", ".join(cand_static.get("on_kicad_in_push") or []), ", ".join(tree_static.get("on_kicad_in_push") or [])],
        ["Names that update, remove, save or touch a footprint, a pad or a zone (" + ", ".join(m.FORBIDDEN_NAMES[:6]) + ", ...)",
         json.dumps(cand_static.get("forbidden_names")) if cand_static.get("forbidden_names") else "none",
         json.dumps(tree_static.get("forbidden_names")) if tree_static.get("forbidden_names") else "none"],
        ["Names the package KiCad loads takes of `pcbnew`", ", ".join(cand_static.get("pcbnew_names_of_the_package") or []),
         ", ".join(tree_static.get("pcbnew_names_of_the_package") or [])]])
    add("")
    v_sources = load(data, "v_sources_candidate.json", {})
    v_tree_sources = load(data, "v_sources_tree.json", {})
    add(f"CHECKER-V's own reading of the sources (`step_sources` of `verify_b601.py`) on the candidate: imports of kipy: "
        f"{json.dumps(v_sources.get('kipy_imports'))[:300]}; names its list of words flags: "
        f"{json.dumps(v_sources.get('names_that_write_to_a_board_or_touch_a_footprint'))[:200]} - `save` is the image's in "
        f"`make_icon.py` (it imports PIL and pathlib only, no kipy, no pcbnew), `Add` is the wx sizer's in `action.py`; the same "
        f"reading on the tree: {yes(v_sources.get('board_api_used') == v_tree_sources.get('board_api_used') and v_sources.get('names_that_write_to_a_board_or_touch_a_footprint') == v_tree_sources.get('names_that_write_to_a_board_or_touch_a_footprint'))}. "
        f"In my stand-in measurement no case asked the board for anything outside the nine names.")
    add("")
    add("## 6. Accept (5): the README of the plugin")
    add("")
    add("The lines that changed against the tree (`-` the tree, `+` the candidate):")
    add("")
    add("```")
    lines += [entry for entry in static.get("readme_diff") or []]
    add("```")
    add("")
    add(f"- one sentence on what the push says when KiCad is busy: {yes(any('KiCad is busy - end the' in entry for entry in cand_static.get('readme_says_busy') or []))};")
    add(f"- 'Enable KiCad API' is off in a fresh KiCad and the push's exit 3 says so: {yes(any('in a fresh KiCad it is off' in entry for entry in cand_static.get('readme_says_fresh') or []))};")
    add(f"- the list 'Tested, and not tested' is NOT rewritten: its {cand_static.get('readme_tested_section_lines')} lines are the tree's "
        f"({cand_static.get('readme_tested_section_sha256')} = {tree_static.get('readme_tested_section_sha256')}).")
    add("")

    # ------------------------------------------------------------------------------------------------ 7
    add("## 7. Accept (7): the window - the push button after a push that did not go through")
    add("")
    cand_window, tree_window = (window.get("sides") or {}).get("candidate") or {}, (window.get("sides") or {}).get("tree") or {}
    add(f"In KiCad's own Python ({cand_window.get('python')}, `{cand_window.get('executable')}`), for each exit code a fresh "
        f"`RunWindow` over a real `launcher.Job` of my finished route run of {window.get('board')} - built, NEVER shown: the timer's "
        "tick after the run (the push is offered), the press `on_push` (its question answered by a stand-in of `wx.MessageBox`; the "
        "push started is a REAL process that says a sentence and ends with the code - `pcbx.plugin.push` itself is never started "
        "here), the timer's tick after it has ended. `action.py` / `launcher.py`: the candidate "
        f"{'/'.join((cand_window.get('files') or {}).values())}, the tree {'/'.join((tree_window.get('files') or {}).values())}.")
    add("")
    rows = []
    for code in [str(value) for value in m.WINDOW_CODES]:
        new, old = (cand_window.get("codes") or {}).get(code) or {}, (tree_window.get("codes") or {}).get(code) or {}
        meaning = (cand_window.get("push_meaning") or {}).get(code)
        shown_text = new.get("text") or ""
        rows.append([code, yes(new.get("offered")), new.get("asked"), "grey" if not new.get("while_the_push_runs") else "LIVE",
                     "LIVE" if new.get("after") else "grey", "LIVE" if old.get("after") else "grey",
                     yes(m.WINDOW_SAID[code] in shown_text), ("(" + meaning + ")") if meaning else "(ended with exit code " + code + ")",
                     yes((("(" + meaning + ")") if meaning else "(ended with exit code " + code + ")") in shown_text),
                     yes(not new.get("shown") and not new.get("windows_shown") and not old.get("shown") and not old.get("windows_shown"))])
    lines += table(["The push ended with", "Offered after the run", "Questions asked by the press", "The button while the push runs",
                    "After it: the candidate", "After it: the tree's two files", "The window shows the push's sentence",
                    "The launcher's line for the code", "The window shows that line", "No window shown"], rows)
    add("")
    five_tree = ((tree_window.get("codes") or {}).get("5") or {}).get("text", "")
    add(f"On the tree's two files the same push that ended with 5 is shown with \"(ended with exit code 5)\": "
        f"{yes('(ended with exit code 5)' in five_tree)}; the button stays grey after every code (my own red side of (7)). "
        f"`PUSH_MEANING` of the candidate: " + "; ".join(f"{code}: \"{said}\"" for code, said in sorted((cand_static.get("push_meaning") or {}).items()))
        + ". The line for 3 changed too (the tree: \"" + str((tree_static.get("push_meaning") or {}).get("3")) + "\"): after a lost "
        "answer to the commit 'not pushed' is not known.")
    add("")
    add("SAID PLAINLY: this is the window BELOW the screen - `on_timer` and `on_push` as the candidate has them, in KiCad's Python, "
        "with nothing shown. Nobody pressed the button in a KiCad window here; a running KiCad keeps the old `action.py` and "
        "`launcher.py` until it is started again.")
    add("")

    # ------------------------------------------------------------------------------------------------ 8
    add("## 8. Accept (8): the push lays the result file's copper to the nanometre")
    add("")
    add("**How it was found.** My first job on engine_b602b (21:17) compared the created items with the new copper of the result "
        "board, read from the files with CHECKER-V's reader: on synth_led_6layer 2 of the 19 tracks were created with x = "
        "133.449999 mm where the file has 133.45. The cause: `push.py` turned millimetres into KiCad's nanometres with the client "
        "library's `from_mm()`, which is `int(value_mm * 1_000_000)` (kicad-python as installed, `kipy/util/units.py`) - it cuts, "
        "and 133.45 * 1e6 is 133449999.99999999 as a float. The tree's push.py (B-601's code) did the same. By arithmetic 1.1 % of "
        "the values on a 0.001 mm raster between 50 and 250 mm lose 1 nm so (38 of the 4001 multiples of 0.05 mm), of the widths "
        "and sizes 0.01 .. 3.00 mm: 2.01, 2.03, 2.05, 2.07, 2.09. Told to the coordinator and BUILDER-C at 21:21; taken as point "
        "(8) at 21:21; mended in engine_b602c (`_nm(mm)` = `int(round(float(mm) * 1_000_000))` at the six places: start, end, "
        "width, position, diameter, drill; the import of `from_mm` is gone; nothing else of push.py changed against engine_b602b).")
    add("")
    rows = []
    for board in boards:
        tree, cand = sides[board]["tree"], sides[board]["candidate"]
        before = load(first, f"side_candidate_{board}.json", {})
        cut = (tree.get("one_nanometre") or {}).get("values_cut_by_1_nm")
        rows.append([board, f"{cut} of {(tree.get('one_nanometre') or {}).get('values_of_the_plan')}",
                     f"{(tree.get('success_push') or {}).get('items', {}).get('items_unlike_the_result_file')} of "
                     f"{(tree.get('success_push') or {}).get('items', {}).get('count')}",
                     f"{(before.get('success_push') or {}).get('items', {}).get('items_unlike_the_result_file')} of "
                     f"{(before.get('success_push') or {}).get('items', {}).get('count')} ({before.get('push_py')}, measured {before.get('made')})",
                     f"{(cand.get('success_push') or {}).get('items', {}).get('items_unlike_the_result_file')} of "
                     f"{(cand.get('success_push') or {}).get('items', {}).get('count')} ({cand.get('push_py')})",
                     str(((tree.get("success_push") or {}).get("items", {}).get("created_but_not_in_the_result_file") or ["-"])[0])[:120]])
    lines += table(["Board", "Values of the plan that `from_mm()` cuts", "Items unlike the file: the tree's push.py",
                    f"the candidate before point (8)", "THE CANDIDATE", "An item of the tree that is not the file's"], rows)
    add("")
    red8 = load(data, "suites_red8.json", {})
    red8_failed = sorted({found[0] for found in ((red8.get("suites") or {}).get("engine") or {}).get("failures", [])
                          + ((red8.get("suites") or {}).get("engine") or {}).get("errors", [])})
    red8_parts = sorted({found[1] for found in ((red8.get("suites") or {}).get("engine") or {}).get("failures", []) if found[1]})
    add(f"- The comparison is CHECKER-V's: both ends, the width, the layer, the net of every track and position, size, drill, net of "
        f"every via, rounded at 6 decimals of a millimetre = 1 nm. On the candidate every created item is the file's on both boards; "
        f"against the tree's items the candidate's differ ONLY in the items the tree had unlike the file, each by at most 1 nm "
        f"(accept (2) 'the same items' is read so since point (8)).")
    add(f"- The test the builder added, `test_every_created_item_has_the_nanometres_of_the_result_board` (every created item against "
        f"the result board's own text with exact decimal arithmetic, on two route runs and on a plan of cut values): green on the "
        f"candidate; RED on the tree's push.py (my red copy) and RED on push.py {(red8.get('files') or {}).get('pcbx/plugin/push.py')} "
        f"(my second red copy, where it is the ONLY test that fails: {', '.join(red8_failed) or '-'}; its sub-tests that fail there: "
        f"{', '.join(red8_parts) or '-'}).")
    cut_values = load(m.DATA_BASE, "cut_values.json", {})
    if cut_values:
        add("- **B-601's verification of 2026-12-02** said 'every item equal to the new copper of the result read from the files' on "
            "pw_test2 and synth_g4_6layer. Read today from the files of those two runs: they hold NO value that the cut loses - "
            + "; ".join(f"{label}: {facts.get('values_cut_by_1_nm')} of {facts.get('values')} values ({facts.get('new_tracks')} tracks, "
                        f"{facts.get('new_vias')} vias)" for label, facts in cut_values.items() if "problem" not in facts)
            + ". Its comparison rounds at 1 nm and lets nothing pass - it is the comparison that showed the two tracks here. Its "
            "sentence was true for what it ran on; the boards did not hold the case.")
    add("- NOT MEASURED: what KiCad's DRC says to copper that is 1 nm off (a width 1 nm under its rule, a track end 1 nm beside its "
        "via); whether `create_items` of KiCad 9.0.6 keeps the nanometres it is given (never pushed against a live KiCad here).")
    add("")

    # ------------------------------------------------------------------------------------------------ 9
    add("## 9. The look again at B-600 (the plugin shell), on the candidate's plugin")
    add("")
    b600 = load(data / "b600", "data.json", {})
    load_facts, measured_on = b600.get("load") or {}, b600.get("measured_on") or {}
    add("B-600's accept: \"INTERFACES 8; the plugin module loads in KiCad 9's Python without error (`pcbx.kicad.run_python`); it "
        "starts the engine of ES/.venv as a separate process on the saved file, never edits the open board; the install script "
        "only prints; what could not be tested without the KiCad window is stated\". My stamp of 2026-12-01 stood on other bytes "
        "of `action.py`, `launcher.py`, `README.md` and `test_plugin_shell.py` (B-601 and B-602 changed them). Measured again with "
        f"the instrument of that day, unchanged (`bench/verify/b600_plugin.py` {measured_on.get('instrument')}), pointed at "
        f"`{measured_on.get('plugin')}` with a scratch and a data folder of its own: in KiCad's own Python the button's code path "
        "`PcbxAction().Run()` on a copy of `boards/public_devobordo`, the two windows replaced by stand-ins, `subprocess.Popen` "
        "watched, every use of the board object recorded, the board saved by KiCad before and after; the install script under an "
        "audit hook. `PCBX_HOME` names ES (a plain copy has no Python environment): the plugin under test is the copy's, the "
        "engine it starts is the tree's.")
    add("")
    rows = [[entry["what"], yes(entry["ok"]), entry["detail"][:330]] for entry in second_checks if entry["point"] == "B-600"]
    lines += table(["B-600: what", "As asked", "Measured"], rows)
    add("")
    add(f"KiCad {load_facts.get('kicad')}, its Python {load_facts.get('python')}; the action: \"{load_facts.get('name')}\". The "
        f"`pcbx/plugin` files that are not B-602's (`__init__.py`, `install.py`, `make_icon.py`, `pcbx_kicad/__init__.py`, `icon.png`) "
        f"are the tree's bytes in the copy (section 0: only the six differ). `install.py` was audited as the tree's file - the same "
        f"bytes. What the README states as not tested: {len((b600.get('readme') or {}).get('not_tested_items') or [])} items under "
        f"\"{(b600.get('readme') or {}).get('not_tested_heading')}\" - the push against a running KiCad, more than one KiCad, the "
        "button in the toolbar, the windows as a person sees them, a board with unsaved changes, place and all through the button, "
        "KiCad 10.")
    add("")

    # ------------------------------------------------------------------------------------------------ 10
    add("## 10. What is NOT measured, and remarks that do not change the verdict")
    add("")
    add("- **The push has never run against a live KiCad** - not in the builder's tests and not here. What KiCad answers when it is "
        "busy is ASSUMED: the words and the status of my stand-in ('KiCad is busy and cannot respond to API requests right now', "
        "AS_BUSY) are the builder's reading, not a measurement on KiCad 9.0.6. The candidate does not hang on the words: every "
        "ApiError after the first request ends the same way.")
    add("- 'Nothing of the run stays in the board' is shown on a stand-in that models an open commit as the client library's text "
        "describes it. What a commit that was opened and never closed does inside KiCad 9.0.6 is not known; after a lost answer to "
        "the commit itself no drop is sent and the line says to look at the board (the design settled at 20:01).")
    add("- A busy KiCad that does not answer within the 5 s the push waits is exit 3 ('stopped answering'), not exit 5.")
    add("- Accept (7) is measured below the window, not seen in one (section 7).")
    add("- The builder's tests ran in a plain copy: the engine they start is the tree's; the shell module's 13 tests never ran as ONE "
        "run (section 4). The thirteen in one run, in the tree, are the builder's step after the move.")
    add("- REMARK: a refusal that is not 'busy' (an ApiError with another status, or the library's own 'Failed to unpack') is exit "
        "5 too, with the lead 'KiCad refuses the call - press the button again; if it says the same, open the result board of the "
        "run folder instead'. The window then shows that sentence and, under it, the launcher's line for 5 '(not pushed: KiCad is "
        "busy - end the tool or close the box, then press the button again)': two advices that do not say the same. Accept (1a) "
        "names every ApiError after the connect as 5, so it is as asked; the line for 5 could say 'KiCad refused the call'.")
    add("- REMARK: in the exit-4 path (an error the code does not know, with a commit open) the drop is sent, but when KiCad refuses "
        "it too the line does not name it; it says 'look at the board in KiCad; one Undo takes back what a push created'.")
    add("- REMARK: the README says of exit 5 'nothing was created, an open commit was dropped'; when KiCad refuses the drop the "
        "push's own line says so and the README's short form is then not exact.")
    add("- REMARK: the tree's test of the items looked at the first track only; that is why the cut by 1 nm passed B-601's tests.")
    add("")

    # ------------------------------------------------------------------------------------------------ 11
    add("## 11. Jobs and files")
    add("")
    rows = []
    for job_name, what in JOBS:
        facts = job_facts(job_name)
        if facts:
            rows.append([f"`{facts.get('job_id')}`", what, facts.get("exit_code"), facts.get("seconds"), facts.get("peak_mb"),
                         f"`{facts.get('tree')}`"])
    lines += table(["Job (tools/job.py, hidden)", "What", "Exit", "Seconds", "Peak MB", "--tree"], rows)
    add("")
    add(f"The first job's exit 1 was no NOT MET: two checks of my instrument were wrong (one took the {len(pcbx_files.get('only_in_the_tree') or [])} "
        "files of the tree's `pcbx/` that the copy does not hold for a difference; one counted the 1-nm finding, B-601's property "
        "then, as B-602's). Mended, run again. On engine_b602b (the first round, before point (8)): "
        f"{len([entry for entry in first_compare.get('checks') or [] if entry.get('counts', True)])} checks of my measurement, "
        f"{len(first_compare.get('not_ok') or [])} not as asked, and {len(first_second.get('checks') or [])} of the second job, "
        f"{len(first_second.get('not_ok') or [])} not as asked - data in `{m.rel(first)}/`.")
    add("")
    add("- the instrument: `bench/verify/b602_push.py` (the measurement, the harness of the suites, the judgement), "
        "`bench/verify/b602_report.py` (this file's writer), `bench/verify/b600_plugin.py` (B-600's instrument of 2026-12-01)")
    add(f"- the data: `{m.rel(data)}/` - `compare.json` (every check), `side_tree_<board>.json` and `side_candidate_<board>.json` "
        "(every case with its exit code, line, calls and what was left in the board), `static.json`, `window.json`, "
        "`suites_candidate.json`, `suites_red.json`, `suites_red8.json` with the outputs `tests_*.txt`, `second.json`, "
        f"`b600/data.json`; `{m.rel(m.DATA_BASE / 'cut_values.json')}` (the values of B-601's two runs)")
    add(f"- scratch (may be cleaned): `{m.rel(m.WORK)}/` - the two route runs, my red copies")
    add("")
    # ------------------------------------------------------------------------------------------------ 12
    moved = load(m.DATA_BASE / "tree_after_move", "suites_tree.json")
    if moved:
        after_m5 = load(m.ROOT / "results" / "verify_data" / "K-510", "after_m5.json", {})
        add("## 12. After the move (added after the stamps; the move M5 + B-602 went through 2026-12-04 21:45:15)")
        add("")
        add(f"Measured {moved.get('made')} by `b602_push.py --candidate {m.rel(m.CANDIDATE)} tree_suites` (job in the table of section "
            "11). Everything above was measured BEFORE the move, on the copy; 'the tree' there is the tree as it was then.")
        add("")
        lines += table(["File", "The tree after the move", "The stamped candidate", "The same"],
                       [[f"`{file_name}`", pair[0], pair[1], yes(pair[0] == pair[1])]
                        for file_name, pair in (moved.get("files_tree_and_candidate") or {}).items()])
        add("")
        lines += table(["Module, in the TREE, as ONE run (`python -m unittest -v`, cwd ES, no PCBX_HOME)", "Ran", "Tests in the file",
                        "Last line", "Not green", "Skipped", "Seconds"],
                       [[f"`pcbx.tests.{short}`", entry.get("ran"), entry.get("tests_in_the_file"), entry.get("last_line"),
                         entry.get("not_green") or "-", entry.get("skipped") or "-", entry.get("seconds")]
                        for short, entry in (moved.get("suites") or {}).items()])
        add("")
        add("The thirteen tests of `test_plugin_shell.py` ran as ONE run here for the first time (a plain copy could not, section 4). "
            f"The six files stood still under the run: {yes(moved.get('stood_still'))}. `python tools/swarm.py changed` at 21:50 names "
            "none of B-600, B-601, B-602.")
        add("")
        if after_m5:
            add("The move brought B-339's two files in the same step. For K-510's six rows (`bench/verify/m5_after.py`, "
                f"`results/verify_data/K-510/after_m5.json`): {after_m5.get('sentence')}")
            add("")
    m.REPORT.parent.mkdir(parents=True, exist_ok=True)
    m.REPORT.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"written: {m.rel(m.REPORT)} ({len(lines)} lines)")
    return 0
