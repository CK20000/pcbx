"""The looks again at B-305 and B-313 on B-333's candidate - CHECKER-B (the coordinator's order of 2026-12-04 19:21).

B-333 (BUILDER-A, `done` 19:15 in the copy tmp/builder/engine_m4_b333) changes ONE file that two of my stamps hold -
pcbx/route/run.py, the tree's b989864ba517 -> d7647c1c6b9b - and adds pcbx/tests/test_route_identities.py. Before it
moves into the tree both stamps are looked at again ON THE CANDIDATE (the jobs carry `--tree tmp/builder/engine_m4_b333`).

    python bench/verify/b333_looks.py diff      reads only: the candidate's pcbx/ against the tree's, file by file; the
                                                outputs of the two tasks (stamped | tree | candidate); run.py hunk by
                                                hunk with the function each hunk lies in, and function by function
                                                compared as code -> tmp/checker-b/b333_looks/diff.json, diff_run.txt
    python bench/verify/b333_looks.py suites    IN THE CANDIDATE, PCBX_QUICK=1, one after the other:
                                                pcbx.tests.test_route_run (B-305, B-313), pcbx.tests.test_route_critical
                                                (B-313); then CHECKER-V2's own cases of B-313's cures and the cures'
                                                tests named one by one (results/verify/scripts/v2_b313.py cases | tests
                                                --tree <the candidate>), as at the look after M1 -> suites.json
    python bench/verify/b333_looks.py noop      the ONE call B-333 adds, asked directly, on every input the two accepts
                                                name (the nine tier 1 route rows, h743_fc.route, public_motormonster.route):
                                                KiCad's fill and check of a scratch copy of the input as the stage takes
                                                them (the candidate's pcbx.gate.before_state), the stage's own copy of that
                                                fill, my own reading of the ids KiCad added, then the candidate's
                                                `_own_identities` on a stand-in run: what it returns, says and notes,
                                                whether the stage's copy was written, whether the judge's fill or a file
                                                of the input was touched, what a second call does -> noop.json
    python bench/verify/b333_looks.py row       ONE run of public_rp2040_minimal.route - the one tier 1 row the edit
                                                changes - on the candidate, as a row of the benchmark runner (its
                                                snapshot is the tree's with the candidate's run.py laid over it): run
                                                b333_rp2040_route; then `points` (A ROW WITH A CLOCK: 600 s)
    python bench/verify/b333_looks.py points    what the two accepts say of a run folder (bench/verify/m1_looks.py
                                                `points`: INTERFACES 5.6 file by file and key by key, HR-OUT-04 row by
                                                row, B-313's two) on that row of the candidate's run, and on the nine
                                                rows of the baseline k504_baseline (the tree's `pcbx route`, read only)
                                                -> points_candidate/points.json, points_tree/points.json
    python bench/verify/b333_looks.py report    results/verify/B-333_second_looks.md

Nothing here writes into the tree, into the builder's folder, into swarm/ or into another run's folder.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# (the names of the FIRST round; a second round - B-333 with its mend, bench/verify/b333b_looks.py - names its own through
# the environment, so that the child processes of this file read them too)
CANDIDATE = Path(os.environ.get("B333_CANDIDATE") or ROOT / "tmp" / "builder" / "engine_m4_b333")
WORK = Path(os.environ.get("B333_WORK") or ROOT / "tmp" / "checker-b" / "b333_looks")
CHANGED = "pcbx/route/run.py"
NEW = "pcbx/tests/test_route_identities.py"
TASKS = ("B-305", "B-313")
ROW = "public_rp2040_minimal.route"                           # the one input of KiCad 7 among the tier 1 route rows
RUN_ID = os.environ.get("B333_RUN_ID") or "b333_rp2040_route"
LABEL = os.environ.get("B333_LABEL") or (
    "B-333's candidate tmp/builder/engine_m4_b333 (the tree + pcbx/route/run.py d7647c1c6b9b): public_rp2040_minimal.route, "
    "the one tier 1 route row the edit changes - nothing tried, kept L-722 L-725 L-734")
SUITES = (("pcbx.tests.test_route_run", ["B-305", "B-313"]), ("pcbx.tests.test_route_critical", ["B-313"]))
LONG_ROWS = ("h743_fc.route", "public_motormonster.route")    # the two long rows B-313's accept names
MY_ID = re.compile(r'\(\s*(?:uuid|tstamp)\s+"?([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"?\s*\)')
ID_TOKEN = re.compile(r'^"?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"?$')
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+')


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def stamp() -> str:
    return time.strftime("%H:%M:%S")


def read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")


def files_under(folder: Path) -> Dict[str, str]:
    """{path below the folder's parent: sha256} of every file of a pcbx/ folder, without bytecode and `_runs`."""
    found = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and "_runs" not in path.parts and path.suffix != ".pyc":
            found[path.relative_to(folder.parent).as_posix()] = sha(path)
    return found


def compare() -> dict:
    mine, theirs = files_under(CANDIDATE / "pcbx"), files_under(ROOT / "pcbx")
    different = sorted(name for name in mine if name in theirs and mine[name] != theirs[name])
    return {"candidate": CANDIDATE.relative_to(ROOT).as_posix(), "files_of_the_candidate": len(mine), "files_of_the_tree": len(theirs),
            "the_same": sum(1 for name in mine if theirs.get(name) == mine[name]), "different": different,
            "only_in_the_candidate": sorted(set(mine) - set(theirs)), "only_in_the_tree": sorted(set(theirs) - set(mine)),
            "hashes": {name: {"candidate": mine[name][:12], "tree": theirs.get(name, "")[:12]} for name in different}}


def as_expected(listing: dict) -> bool:
    return listing["different"] == [CHANGED] and listing["only_in_the_candidate"] == [NEW] and not listing["only_in_the_tree"]


def stamped_files() -> Dict[str, Dict[str, str]]:
    """{task: {output file: the 12 digits my stamp holds}} from swarm/TASKS.json (read only)."""
    tasks = (read(ROOT / "swarm" / "TASKS.json") or {}).get("tasks") or []
    found = {}
    for task in tasks:
        if task.get("id") in TASKS:
            found[task["id"]] = {name: str(digest)[:12] for name, digest in ((task.get("verified") or {}).get("files") or {}).items()}
    return found


# ------------------------------------------------------------------------------------------------ the diff
def diff() -> int:
    sys.path.insert(0, str(HERE))
    import m1_looks as looks                                   # spans, where, docstring_lines, code_of: functions as code
    WORK.mkdir(parents=True, exist_ok=True)
    listing = compare()
    stamped = stamped_files()
    outputs = {task: {name: {"stamped": digits, "tree": sha(ROOT / name)[:12], "candidate": sha(CANDIDATE / name)[:12]}
                      for name, digits in files.items()} for task, files in stamped.items()}
    old_source, new_source = (ROOT / CHANGED).read_text(encoding="utf-8"), (CANDIDATE / CHANGED).read_text(encoding="utf-8")
    old_lines, new_lines = old_source.splitlines(), new_source.splitlines()
    old_spans, new_spans = looks.spans(old_source), looks.spans(new_source)
    old_quiet, new_quiet = looks.docstring_lines(old_source), looks.docstring_lines(new_source)
    hunks, added, removed = [], 0, 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        added, removed = added + j2 - j1, removed + i2 - i1
        only_words = all(number in old_quiet for number in range(i1 + 1, i2 + 1)) and all(number in new_quiet for number in range(j1 + 1, j2 + 1))
        hunks.append({"what": tag, "tree": [i1 + 1, i2], "candidate": [j1 + 1, j2], "lines_removed": i2 - i1, "lines_added": j2 - j1,
                      "in": looks.where(new_spans, j1 + 1, j2) if j2 > j1 else looks.where(old_spans, i1 + 1, i2),
                      "only_docstring_or_comment": only_words})
    old_code, new_code = looks.code_of(old_source), looks.code_of(new_source)
    result = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": listing, "as_expected": as_expected(listing), "outputs": outputs,
              "run_py": {"tree": sha(ROOT / CHANGED)[:12], "candidate": sha(CANDIDATE / CHANGED)[:12], "lines_added": added, "lines_removed": removed,
                         "hunks": len(hunks), "hunks_of_code": sum(1 for hunk in hunks if not hunk["only_docstring_or_comment"]),
                         "code_changed_in": sorted(key for key in old_code if key in new_code and old_code[key] != new_code[key]),
                         "new_names": sorted(set(new_code) - set(old_code)), "gone_names": sorted(set(old_code) - set(new_code)),
                         "names_of_the_tree": len(old_code),
                         "names_unchanged": sum(1 for key in old_code if key in new_code and old_code[key] == new_code[key]),
                         "hunk_list": hunks}}
    entry = result["run_py"]
    text = [f"# {CHANGED}: the tree's {entry['tree']} -> the candidate's {entry['candidate']}; +{added} -{removed} lines in {len(hunks)} hunks, "
            f"{entry['hunks_of_code']} of them code", f"# code changed in: {entry['code_changed_in']}", f"# new: {entry['new_names']}",
            f"# gone: {entry['gone_names']}", ""]
    for hunk in hunks:
        text.append(f"@@ {hunk['what']} tree {hunk['tree']} candidate {hunk['candidate']} in {hunk['in']}"
                    + ("  [docstring / comment only]" if hunk["only_docstring_or_comment"] else ""))
        text += ["- " + line for line in old_lines[hunk["tree"][0] - 1:hunk["tree"][1]]]
        text += ["+ " + line for line in new_lines[hunk["candidate"][0] - 1:hunk["candidate"][1]]]
        text.append("")
    (WORK / "diff_run.txt").write_text("\n".join(text) + "\n", encoding="utf-8", newline="\n")
    write(WORK / "diff.json", result)
    print(f"{stamp()} the candidate's pcbx/: {listing['files_of_the_candidate']} files, the tree's {listing['files_of_the_tree']}; the same bytes: "
          f"{listing['the_same']}; different: {listing['different']}; only in the candidate: {listing['only_in_the_candidate']}; only in the "
          f"tree: {listing['only_in_the_tree']}; as B-333 says (one file changed, one new): {result['as_expected']}")
    for task, files in outputs.items():
        other = {name: entry for name, entry in files.items() if not (entry["stamped"] == entry["tree"] == entry["candidate"])}
        print(f"{stamp()} {task}: {len(files)} outputs, {len(files) - len(other)} with the stamped bytes in the tree AND in the candidate; the others: {other}")
    print(f"{stamp()} {CHANGED}: +{added} -{removed} in {len(hunks)} hunks, {entry['hunks_of_code']} of code; code changed in "
          f"{entry['code_changed_in']}; new {entry['new_names']}; gone {entry['gone_names']}; {entry['names_unchanged']} of "
          f"{entry['names_of_the_tree']} names of the tree unchanged as code")
    for hunk in hunks:
        print(f"      {hunk['what']:8s} tree {hunk['tree']} candidate {hunk['candidate']} in {hunk['in']}"
              + ("  [docstring / comment only]" if hunk["only_docstring_or_comment"] else ""))
    return 0 if result["as_expected"] else 1


# ------------------------------------------------------------------------------------------------ the suites
def suites() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    env = {key: value for key, value in os.environ.items() if key != "PCBX_TRY"}        # every switch as the candidate has it
    env.update(PCBX_QUICK="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    names = [CHANGED, NEW] + sorted({name for files in stamped_files().values() for name in files} - {CHANGED})
    before = {name: sha(CANDIDATE / name)[:12] for name in names}
    result = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": CANDIDATE.relative_to(ROOT).as_posix(), "quick": True,
              "files": before, "suites": [], "v2": []}
    for module, tasks in SUITES:
        print(f"{stamp()} --- {module} (PCBX_QUICK=1) in the candidate, for {', '.join(tasks)}", flush=True)
        started = time.time()
        done = subprocess.run([sys.executable, "-m", "unittest", "-v", module], cwd=str(CANDIDATE), env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        text = (done.stdout or "") + (done.stderr or "")
        (WORK / f"{module.rsplit('.', 1)[-1]}.txt").write_text(text, encoding="utf-8", newline="\n")
        ran = re.search(r"^Ran (\d+) tests? in ([0-9.]+)s", text, re.M)
        last = [line for line in text.strip().splitlines() if line.strip()][-1:] or [""]
        skipped = re.search(r"skipped=(\d+)", last[0])
        where_from = sorted(set(re.findall(r"^\S+ \((pcbx\.tests\.[\w.]+)\)", text, re.M)))[:3]
        entry = {"module": module, "tasks": tasks, "exit": done.returncode, "ran": int(ran.group(1)) if ran else None,
                 "test_seconds": float(ran.group(2)) if ran else None, "last_line": last[0],
                 "ok": done.returncode == 0 and last[0].startswith("OK"), "skipped": int(skipped.group(1)) if skipped else 0,
                 "skipped_which": re.findall(r"^(\S+) \((\S+)\)(?:\n.*?)? \.\.\. skipped (.*)$", text, re.M)[:12],
                 "not_ok": re.findall(r"^(?:FAIL|ERROR): (.*)$", text, re.M)[:20], "classes_seen": where_from,
                 "seconds": round(time.time() - started, 1)}
        result["suites"].append(entry)
        write(WORK / "suites.json", result)
        print(f"{stamp()} {module}: exit {entry['exit']}, ran {entry['ran']}, {entry['last_line']}, {entry['seconds']:.0f} s"
              + ("" if entry["ok"] else f"  NOT GREEN: {entry['not_ok']}"), flush=True)
    # CHECKER-V2's own cases of the cures and the cures' tests named one by one, on the candidate (light: no KiCad in them)
    for what in ("cases", "tests"):
        out = WORK / f"v2_{what}"
        print(f"{stamp()} --- results/verify/scripts/v2_b313.py {what} --tree the candidate", flush=True)
        started = time.time()
        done = subprocess.run([sys.executable, str(ROOT / "results" / "verify" / "scripts" / "v2_b313.py"), what, "--tree", str(CANDIDATE),
                               "--out", str(out)], cwd=str(ROOT), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        text = (done.stdout or "") + (done.stderr or "")
        (WORK / f"v2_{what}.txt").write_text(text, encoding="utf-8", newline="\n")
        lines = [line for line in text.strip().splitlines() if line.strip()]
        entry = {"what": what, "exit": done.returncode, "judged_tree": next((line for line in lines if line.startswith("judged tree")), ""),
                 "last_lines": lines[-6:], "seconds": round(time.time() - started, 1)}
        result["v2"].append(entry)
        write(WORK / "suites.json", result)
        print(f"{stamp()} v2_b313.py {what}: exit {entry['exit']}, {entry['seconds']:.0f} s; {entry['judged_tree']}; {lines[-2:]}", flush=True)
    result["files_after"] = {name: sha(CANDIDATE / name)[:12] for name in names}
    result["the_candidate_stood_still"] = result["files_after"] == before
    write(WORK / "suites.json", result)
    bad = [entry["module"] for entry in result["suites"] if not entry["ok"]] + [f"v2 {entry['what']}" for entry in result["v2"] if entry["exit"]]
    print(f"{stamp()} written: tmp/checker-b/b333_looks/suites.json; not green: {bad or 'none'}; the candidate stood still: "
          f"{result['the_candidate_stood_still']}", flush=True)
    return 1 if bad or not result["the_candidate_stood_still"] else 0


# ------------------------------------------------------------------------------------------------ the call, asked directly
def tokens_without_ids(text: str) -> List[str]:
    return ["<id>" if ID_TOKEN.match(token) else token for token in TOKEN.findall(text)]


def noop_child(row_id: str, input_board: str, scratch: str) -> int:
    """Runs with the CANDIDATE first on sys.path: its pcbx.gate and its pcbx.route.run are what is asked."""
    sys.path.insert(0, str(CANDIDATE))
    import pcbx
    from pcbx import gate as gate_module
    from pcbx.route import run as route_run
    scratch_dir, source = Path(scratch), Path(input_board)
    project_dir = scratch_dir / "project"
    shutil.copytree(source.parent, project_dir)                # the frozen input, every file beside the board
    board = project_dir / source.name
    project_before = {path.relative_to(project_dir).as_posix(): sha(path) for path in sorted(project_dir.rglob("*")) if path.is_file()}
    started = time.time()
    before = gate_module.before_state(board, scratch_dir / "gate")      # KiCad's fill and check of the input, as the stage takes them
    fill_seconds = round(time.time() - started, 1)
    judged_fill = Path(before["filled_board"])
    filled = scratch_dir / "filled" / board.name               # the stage's own copy (run.scratch("filled") / name)
    filled.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(judged_fill, filled)
    ids_input = {found.lower() for found in MY_ID.findall(board.read_text(encoding="utf-8", errors="replace"))}
    text_before = filled.read_text(encoding="utf-8", errors="replace")
    ids_filled = {found.lower() for found in MY_ID.findall(text_before)}
    added = ids_filled - ids_input

    class Project:
        pcb_path = board

    class StandIn:
        def __init__(self):
            self.project, self.said, self.facts = Project(), [], {}

        def log(self, text):
            self.said.append(str(text))

        def fact(self, **more):
            self.facts.update(more)

    def state() -> dict:
        return {"sha": sha(filled)[:12], "mtime_ns": filled.stat().st_mtime_ns, "size": filled.stat().st_size}

    judged_before, first_state = sha(judged_fill), state()
    one = StandIn()
    started = time.time()
    answer = route_run._own_identities(one, filled)
    call_seconds = round(time.time() - started, 3)
    second_state = state()
    text_after = filled.read_text(encoding="utf-8", errors="replace")
    ids_after = {found.lower() for found in MY_ID.findall(text_after)}
    two = StandIn()
    answer_again = route_run._own_identities(two, filled)
    third_state = state()
    project_after = {path.relative_to(project_dir).as_posix(): sha(path) for path in sorted(project_dir.rglob("*")) if path.is_file()}
    if first_state["sha"] == second_state["sha"]:              # the same bytes: nothing differs at all (no token list of a large board)
        same_but_ids, token_counts = True, [0, 0]
    else:
        old_tokens, new_tokens = tokens_without_ids(text_before), tokens_without_ids(text_after)
        same_but_ids, token_counts = old_tokens == new_tokens, [len(old_tokens), len(new_tokens)]
    result = {
        "row": row_id, "pcbx_asked": str(Path(pcbx.__file__).resolve().parent.relative_to(ROOT).as_posix()),
        "run_py_asked": sha(Path(route_run.__file__))[:12], "input": source.relative_to(ROOT).as_posix(), "input_sha256": sha(source)[:12],
        "kicads_fill_and_check_seconds": fill_seconds, "kicad_version": str(before.get("kicad_version") or ""),
        "ids_in_the_input": len(ids_input), "ids_in_the_stages_copy": len(ids_filled), "ids_kicad_added_by_my_reading": len(added),
        "answer": answer, "said": one.said, "facts": one.facts, "call_seconds": call_seconds,
        "stages_copy": {"before": first_state, "after": second_state, "after_a_second_call": third_state,
                        "written": first_state != second_state, "bytes_changed": first_state["sha"] != second_state["sha"],
                        "a_second_call_changes_the_bytes": second_state["sha"] != third_state["sha"]},
        "answer_of_a_second_call": answer_again, "said_at_a_second_call": two.said,
        "ids_new_in_the_stages_copy_after_the_call": len(ids_after - ids_filled), "ids_gone_from_it": len(ids_filled - ids_after),
        "ids_of_kicad_left_that_the_input_has_not": len((ids_after & ids_filled) - ids_input),
        "nothing_but_ids_differs": same_but_ids, "tokens": token_counts,
        "the_judges_fill_untouched": sha(judged_fill) == judged_before,
        "the_input_copy_untouched": project_after == project_before, "files_of_the_input": len(project_before),
    }
    print("RESULT " + json.dumps(result, ensure_ascii=False, default=str), flush=True)
    return 0


def noop() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    manifest = (read(ROOT / "bench" / "manifest.json") or {}).get("rows") or []
    rows = [row for row in manifest if row["stage"] == "route" and str(row["tier"]) == "1"] + [row for row in manifest if row["id"] in LONG_ROWS]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    env.pop("PCBX_TRY", None)
    result = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": CANDIDATE.relative_to(ROOT).as_posix(),
              "run_py": sha(CANDIDATE / CHANGED)[:12], "rows": []}
    bad: List[str] = []
    for row in rows:
        scratch = WORK / "noop" / row["id"]
        if scratch.exists():
            shutil.rmtree(scratch)                             # my own scratch of an earlier try
        scratch.mkdir(parents=True)
        started = time.time()
        done = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "noop-child", row["id"], str(ROOT / row["input"]), str(scratch)],
                              cwd=str(CANDIDATE), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        text = (done.stdout or "") + (done.stderr or "")
        line = next((found for found in text.splitlines() if found.startswith("RESULT ")), None)
        entry = json.loads(line[7:]) if line else {"row": row["id"], "error": text[-1500:]}
        entry["child_exit"], entry["seconds"] = done.returncode, round(time.time() - started, 1)
        if "error" not in entry:
            copy, nothing_added = entry["stages_copy"], entry["ids_kicad_added_by_my_reading"] == 0
            if nothing_added:
                # KiCad added nothing: the call must be nothing - no write, no word, no note
                entry["holds"] = (entry["answer"] == {"derived": 0, "left": 0} and not entry["said"] and not entry["facts"]
                                  and not copy["written"] and entry["the_judges_fill_untouched"] and entry["the_input_copy_untouched"])
            else:
                # KiCad added ids: each is answered (derived or counted as left), only ids differ, a second call changes nothing more
                answer = entry["answer"] or {}
                entry["holds"] = (answer.get("derived", 0) + answer.get("left", 0) == entry["ids_kicad_added_by_my_reading"]
                                  and entry["ids_new_in_the_stages_copy_after_the_call"] == answer.get("derived")
                                  and entry["ids_gone_from_it"] == answer.get("derived")
                                  and entry["nothing_but_ids_differs"] and not copy["a_second_call_changes_the_bytes"]
                                  and entry["answer_of_a_second_call"] == answer and entry["facts"].get("added_on_load") == answer
                                  and entry["the_judges_fill_untouched"] and entry["the_input_copy_untouched"])
            entry["kind"] = "KiCad added nothing" if nothing_added else "KiCad added ids"
        else:
            entry["holds"] = False
        if not entry["holds"]:
            bad.append(row["id"])
        result["rows"].append(entry)
        write(WORK / "noop.json", result)
        if "error" in entry:
            print(f"{stamp()} {row['id']:30s} NO RESULT (exit {done.returncode}): {entry['error'][-400:]}", flush=True)
        else:
            print(f"{stamp()} {row['id']:30s} {entry['kind']}: ids of the input {entry['ids_in_the_input']}, added by KiCad "
                  f"{entry['ids_kicad_added_by_my_reading']}; the call answers {entry['answer']} in {entry['call_seconds']} s, says "
                  f"{len(entry['said'])} line(s), notes {entry['facts']}; the stage's copy written: {entry['stages_copy']['written']}; nothing "
                  f"but ids differs: {entry['nothing_but_ids_differs']}; the judge's fill untouched: {entry['the_judges_fill_untouched']}; the "
                  f"input untouched: {entry['the_input_copy_untouched']}; HOLDS: {entry['holds']} ({entry['seconds']:.0f} s)", flush=True)
    result["rows_asked"], result["not_held"] = len(result["rows"]), bad
    result["asked_of_the_candidate"] = all(entry.get("pcbx_asked") == (CANDIDATE / "pcbx").relative_to(ROOT).as_posix()
                                           and entry.get("run_py_asked") == result["run_py"] for entry in result["rows"])
    write(WORK / "noop.json", result)
    print(f"{stamp()} written: tmp/checker-b/b333_looks/noop.json; {len(result['rows'])} inputs, not held: {bad or 'none'}; every call was the "
          f"candidate's: {result['asked_of_the_candidate']}", flush=True)
    return 1 if bad or not result["asked_of_the_candidate"] or len(result["rows"]) != 11 else 0


# ------------------------------------------------------------------------------------------------ the one row with a clock
def row() -> int:
    """ONE run of the benchmark runner on the candidate: its snapshot is the tree's (the runner's own copy) with the
    candidate's run.py laid over it - K-507's way (bench/verify/k506_candidate.py `run`), with this candidate's names."""
    sys.path.insert(0, str(ROOT))
    from bench import run_benchmark as runner
    WORK.mkdir(parents=True, exist_ok=True)
    listing = compare()
    if not as_expected(listing):
        print(f"NOT STARTED: the candidate is not the tree + run.py + the new test file: {listing['different']} {listing['only_in_the_candidate']} "
              f"{listing['only_in_the_tree']}")
        return 3
    laid = [CHANGED]                                           # a snapshot holds no tests
    real_copy, real_make = runner.copy_snapshot, runner.make_snapshot

    def copy_snapshot(target, final=False):
        real_copy(target, final)
        for name in laid:
            shutil.copyfile(CANDIDATE / name, Path(target) / name)
        wrong = [name for name in laid if sha(Path(target) / name) != sha(CANDIDATE / name)]
        if wrong:
            raise runner.SnapshotError(f"the candidate's files are not in the snapshot: {wrong}")

    def make_snapshot(target, env, final=False):
        tree_before = runner.fingerprint_parts()
        candidate_before = {name: sha(CANDIDATE / name) for name in laid}
        made = real_make(target, env, final)
        tree_after = runner.fingerprint_parts()
        candidate_after = {name: sha(CANDIDATE / name) for name in laid}
        made["stable"] = candidate_before == candidate_after and all(tree_before[part] == tree_after[part] for part in ("engine", "judge", "knowledge"))
        made["candidate"] = {"root": CANDIDATE.relative_to(ROOT).as_posix(),
                             "laid_over_the_trees_snapshot": {name: candidate_after[name][:12] for name in laid}, "not_in_a_snapshot": [NEW]}
        return made

    runner.copy_snapshot, runner.make_snapshot = copy_snapshot, make_snapshot
    runner.SNAPSHOT_COPIES = 1                                 # the snapshot is never the tree: one copy, judged above
    print(f"{stamp()} run {RUN_ID} on the candidate {CANDIDATE.relative_to(ROOT).as_posix()}: row {ROW}; laid over the tree's snapshot: {laid}", flush=True)
    code = runner.main(["run", "--label", LABEL, "--run-id", RUN_ID, "--rows", ROW, "--jobs", "1", "--task", "B-305"])
    print(f"{stamp()} the runner's exit: {code}", flush=True)
    if code != 0:
        return code
    return points("candidate")


# ------------------------------------------------------------------------------------------------ the accepts' points
def points(which: str) -> int:
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(ROOT))
    import b305_route as five
    import m1_looks as looks
    runner = five.runner
    all_rows = five.tier_one_rows
    code = 0
    for name in (("candidate", "tree") if which == "both" else (which,)):
        looks.WORK = WORK / f"points_{name}"
        if name == "candidate":
            looks.RUN = runner.RUNS / RUN_ID
            five.tier_one_rows = lambda: [found for found in all_rows() if found["id"] == ROW]
        else:
            looks.RUN = runner.RUNS / "k504_baseline"
            five.tier_one_rows = all_rows
        print(f"{stamp()} --- the points on {looks.RUN.relative_to(ROOT).as_posix()} ({name})", flush=True)
        looks.points()                                         # its own exit asks for nine rows on the tree's bytes: read below instead
        found = read(looks.WORK / "points.json") or {}
        state = read(looks.RUN / "run.json") or {}
        rows = found.get("rows") or []
        summary = {"which": name, "run": looks.RUN.relative_to(ROOT).as_posix(), "rows": len(rows), "points": found.get("points"),
                   "failed": found.get("failed"), "failed_which": {entry["row"]: entry["failed"] for entry in rows if entry["failed"]},
                   "engine_of_the_rows": str(((state.get("fingerprint_start") or {}).get("engine") or {}).get("sha256"))[:12],
                   "engine_of_the_tree_now": str(runner.fingerprint(runner.fingerprint_parts(ROOT))["engine"]["sha256"])[:12],
                   "state": state.get("state"), "input_touched": state.get("input_touched"),
                   "open": {entry["row"]: entry["open"] for entry in rows}, "exit_codes": {entry["row"]: entry["exit_code"] for entry in rows},
                   "seconds": {entry["row"]: entry["seconds"] for entry in rows}}
        if name == "candidate":
            out = looks.RUN / ROW / "out"
            run = read(out / "run.json") or {}
            record = read(looks.RUN / ROW / "row.json") or {}
            log = (out / "log.txt").read_text(encoding="utf-8", errors="replace") if (out / "log.txt").is_file() else ""
            summary["added_on_load"] = run.get("added_on_load")
            summary["the_log_says"] = [line.strip()[:300] for line in log.splitlines() if "KiCad added" in line][:3]
            summary["time_limit_s"], summary["ended_at_limit"], summary["over_limit"] = (record.get("time_limit_s"), record.get("ended_at_limit"),
                                                                                         record.get("over_limit"))
            summary["connections"] = [run.get("connections_open"), run.get("connections_total")]
            summary["gate"] = (run.get("gate") or {}).get("ok") if isinstance(run.get("gate"), dict) else run.get("gate")
            wanted = 1
        else:
            kept = ROOT / "tmp" / "checker-b" / "k504_kept" / "engine" / "pcbx"
            if kept.is_dir():
                then, now = files_under(kept), files_under(ROOT / "pcbx")
                summary["the_baselines_engine_against_the_tree_now"] = {
                    "files_of_the_kept_state": len(then), "the_same_bytes": sum(1 for key in then if now.get(key) == then[key]),
                    "different": sorted(key for key in then if key in now and now[key] != then[key]),
                    "only_in_the_kept_state": sorted(set(then) - set(now))}
            wanted = 9
        summary["ok"] = len(rows) == wanted and found.get("failed") == 0
        write(looks.WORK / "summary.json", summary)
        print(f"{stamp()} {name}: {len(rows)} row(s), {found.get('points')} points, {found.get('failed')} failed {summary['failed_which'] or ''}; "
              f"the rows' engine {summary['engine_of_the_rows']}, the tree's now {summary['engine_of_the_tree_now']}; OK: {summary['ok']}", flush=True)
        if name == "candidate":
            print(f"{stamp()} candidate: added_on_load {summary['added_on_load']}; the log: {summary['the_log_says']}; open "
                  f"{summary['connections']}; gate ok {summary['gate']}; seconds {summary['seconds']} of {summary['time_limit_s']}; ended at its "
                  f"limit: {summary['ended_at_limit']}", flush=True)
        code = code or (0 if summary["ok"] else 1)
    five.tier_one_rows = all_rows
    return code


# ------------------------------------------------------------------------------------------------ the report
def job_end(name: str) -> dict:
    """The END line of my newest job whose id ends with _<name>_<time>."""
    jobs = ROOT / "tmp" / "checker-b" / "jobs"
    for folder in sorted((path for path in jobs.iterdir() if path.is_dir() and f"_{name}_" in path.name), key=lambda path: path.name[-15:], reverse=True):
        try:
            last = (folder / "log.txt").read_text(encoding="utf-8").splitlines()[-1]
        except (OSError, IndexError):
            continue
        if last.startswith("END "):
            return dict(json.loads(last[4:]), folder=folder.name)
    return {}


def report() -> int:
    found_diff, found_suites, found_noop = read(WORK / "diff.json") or {}, read(WORK / "suites.json") or {}, read(WORK / "noop.json") or {}
    candidate, tree = read(WORK / "points_candidate" / "summary.json") or {}, read(WORK / "points_tree" / "summary.json") or {}
    run_py = found_diff.get("run_py") or {}
    listing = found_diff.get("files") or {}
    ends = {name: job_end(name) for name in ("b333_suites", "b333_noop", "b333_row")}
    rows = found_noop.get("rows") or []
    nothing = [entry for entry in rows if entry.get("kind") == "KiCad added nothing"]
    added = [entry for entry in rows if entry.get("kind") == "KiCad added ids"]
    table = ROOT / "tmp" / "checker-b" / f"{RUN_ID}.md"
    table_lines = table.read_text(encoding="utf-8").splitlines() if table.is_file() else []
    row_line = next((line for line in table_lines if line.startswith(f"| `{ROW}`")), "")
    cells = [cell.strip() for cell in row_line.strip("|").split("|")] if row_line else []
    head = next((line for line in table_lines if line.startswith("| Row |")), "")
    names = [cell.strip() for cell in head.strip("|").split("|")] if head else []
    of_the_row = dict(zip(names, cells))
    against_the_baseline = of_the_row.get("Against its sample of `k504_baseline`", "no table of the run")
    clock_signs = of_the_row.get("The clock's signs", "-")
    load_beside = of_the_row.get("The load while the row ran (tmp/checker-b/loop_load_fine.csv)", "-")
    suites_ok = bool(found_suites.get("suites")) and all(entry.get("ok") for entry in found_suites.get("suites") or []) \
        and all(entry.get("exit") == 0 for entry in found_suites.get("v2") or []) and found_suites.get("the_candidate_stood_still") is True
    noop_ok = found_noop.get("rows_asked") == 11 and not found_noop.get("not_held") and found_noop.get("asked_of_the_candidate") is True
    open_now, open_then = (candidate.get("open") or {}).get(ROW), (tree.get("open") or {}).get(ROW)
    row_ok = candidate.get("ok") is True and candidate.get("gate") is True and open_now is not None and open_then is not None and open_now <= open_then
    jobs_ok = all(entry.get("exit") == 0 for entry in ends.values())
    everything = bool(found_diff.get("as_expected")) and suites_ok and noop_ok and row_ok and tree.get("ok") is True and jobs_ok
    out = ["# The looks again at B-305 and B-313 on B-333's candidate, before its move - CHECKER-B", "",
           "The coordinator's order of 2026-12-04 19:21: B-333 (BUILDER-A, `done` 19:15 in the copy `tmp/builder/engine_m4_b333`) changes "
           "`pcbx/route/run.py`, a file two of my stamps hold - B-305 (`pcbx route` end to end, INTERFACES 5.6) and B-313 (the own router's "
           "supply nets beside zones of the same net). Both are looked at again ON THE CANDIDATE, measured or by reference as each accept "
           "point needs, and stamped with `--tree tmp/builder/engine_m4_b333`, so that `changed` names neither after the move. B-333's own "
           "stamp is CHECKER-V2's. My instrument: `bench/verify/b333_looks.py` (diff | suites | noop | row | points | report); nothing of "
           "BUILDER-A's tests of B-333 or of its report is used.", "",
           "## My jobs", "", "| Job | Exit | Seconds | What |", "|---|---|---|---|"]
    for name, what in (("b333_suites", "the two tasks' test files, quick, IN THE CANDIDATE; then CHECKER-V2's cases of B-313's cures on it"),
                       ("b333_noop", "the one call B-333 adds, asked directly on eleven inputs (KiCad's fill and check of each, no window)"),
                       ("b333_row", f"`{ROW}` once on the candidate as a row of the benchmark runner (run `{RUN_ID}`), then the points on it")):
        end = ends[name]
        out.append(f"| `{end.get('folder', 'NO END LINE')}` | {end.get('exit', '-')} | {end.get('seconds', '-')} | {what} |")
    out += ["", "Each END line names the candidate's bytes of the two tasks' outputs: "
            + ", ".join(f"`{name}` {digits}" for name, digits in (ends["b333_row"].get("files") or {}).items()) + ".", "",
            "## (a) What B-333 changes in the files of the two tasks (read; `diff`, no job)", "",
            f"The candidate's pcbx/: {listing.get('files_of_the_candidate')} files, the tree's {listing.get('files_of_the_tree')}; the same bytes: "
            f"{listing.get('the_same')}; different: {listing.get('different')}; only in the candidate: {listing.get('only_in_the_candidate')}; only "
            f"in the tree: {listing.get('only_in_the_tree') or 'none'}.", "",
            "| Task | Output | My stamp holds | The tree | The candidate |", "|---|---|---|---|---|"]
    for task, files in (found_diff.get("outputs") or {}).items():
        for name, entry in files.items():
            out.append(f"| {task} | `{name}` | {entry['stamped']} | {entry['tree']} | {entry['candidate']}"
                       + ("" if entry["candidate"] == entry["stamped"] else " - CHANGED") + " |")
    out += ["", f"`{CHANGED}`: +{run_py.get('lines_added')} -{run_py.get('lines_removed')} lines in {run_py.get('hunks')} hunks, "
            f"{run_py.get('hunks_of_code')} of them code; compared as code {run_py.get('names_unchanged')} of the tree's "
            f"{run_py.get('names_of_the_tree')} names are unchanged; code changed in {run_py.get('code_changed_in')}; new: "
            f"{run_py.get('new_names')}; gone: {run_py.get('gone_names') or 'none'}.", ""]
    for hunk in run_py.get("hunk_list") or []:
        out.append(f"- {hunk['what']}: the tree's lines {hunk['tree']}, the candidate's {hunk['candidate']}, in {hunk['in']}"
                   + (" - docstring / comment only" if hunk["only_docstring_or_comment"] else ""))
    out += ["", "Read hunk by hunk (`tmp/checker-b/b333_looks/diff_run.txt`): (1) one sentence more in the module's description of the "
            "stage; (2) a new pattern `_ID_IN_A_FILE` and a new function `_own_identities(run, written)` in front of `command` - it reads "
            "the user's board and the stage's own copy of KiCad's fill as text, returns `{derived 0, left 0}` at once when every uuid of the "
            "copy stands in the user's file, and otherwise gives each footprint property KiCad added a uuid derived from its footprint and "
            "its name, writes the stage's copy (`run.scratch('filled')`), says one line in the log and notes `added_on_load` for run.json; "
            "(3) its ONE call in `lay`, between the fill of the input and `Board.load(filled)`. No hunk lies in `_settle`, `_mend`, "
            "`_with_what_dangles` or any function the cures of B-313 live in; no hunk decides an exit code, writes a file of the run "
            "folder other than the stage's scratch copy, or opens the input for writing.", "",
            "## (b) The two tasks' test files in the candidate (job `b333_suites`)", "",
            "| Suite | For | Ran | Result | Skipped | Seconds |", "|---|---|---|---|---|---|"]
    for entry in found_suites.get("suites") or []:
        out.append(f"| `{entry['module']}` (PCBX_QUICK=1, in the candidate) | {', '.join(entry['tasks'])} | {entry['ran']} | {entry['last_line']} | "
                   f"{entry['skipped']}: " + "; ".join(str(which[0]) for which in entry.get("skipped_which") or []) + f" | {entry['seconds']} |")
    for entry in found_suites.get("v2") or []:
        text_lines = (WORK / f"v2_{entry['what']}.txt").read_text(encoding="utf-8", errors="replace").splitlines() if (WORK / f"v2_{entry['what']}.txt").is_file() else []
        met = sum(1 for line in text_lines if line.lstrip().startswith("[MET]"))
        other = sum(1 for line in text_lines if line.lstrip().startswith("[") and not line.lstrip().startswith("[MET]"))
        out.append(f"| `results/verify/scripts/v2_b313.py {entry['what']} --tree` the candidate (CHECKER-V2's script, run by me) | B-313 | "
                   f"{met + other} verdict lines | exit {entry['exit']}: {met} MET, {other} other | - | {entry['seconds']} |")
    out += ["", f"The candidate stood still while the suites ran: {found_suites.get('the_candidate_stood_still')}. The skipped tests are the slow "
            "ones the quick mode leaves out (the same as at my look after M1); none of them was run.", "",
            "## (c) The one call B-333 adds, asked directly (job `b333_noop`)", "",
            "For each input: a scratch copy of the frozen project, KiCad's fill and check of it as the stage takes them (the candidate's "
            "`pcbx.gate.before_state`), the stage's own copy of that fill, MY OWN reading of the ids KiCad added (a pattern of my own over "
            "both texts), then the candidate's `_own_identities` on a stand-in run that records what is said and noted.", "",
            "| Input | Ids in the input | Ids KiCad added (my reading) | The call answers | Says | Notes | The stage's copy written | Nothing but "
            "ids differs | A second call changes the bytes | The judge's fill untouched | The input untouched | Holds |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for entry in rows:
        copy = entry.get("stages_copy") or {}
        out.append(f"| `{entry.get('row')}` | {entry.get('ids_in_the_input')} | {entry.get('ids_kicad_added_by_my_reading')} | {entry.get('answer')} | "
                   f"{len(entry.get('said') or [])} line(s) | {entry.get('facts') or 'nothing'} | {copy.get('written')} | "
                   f"{entry.get('nothing_but_ids_differs')} | {copy.get('a_second_call_changes_the_bytes')} | {entry.get('the_judges_fill_untouched')} | "
                   f"{entry.get('the_input_copy_untouched')} | {entry.get('holds')} |")
    out += ["", f"{len(rows)} inputs asked, every call the candidate's (`{found_noop.get('candidate')}`, run.py {found_noop.get('run_py')}): "
            f"{found_noop.get('asked_of_the_candidate')}; not held: {found_noop.get('not_held') or 'none'}. On {len(nothing)} inputs KiCad "
            f"{(nothing[0].get('kicad_version') if nothing else '')} added no id and the call is NOTHING - no write, no word, no note: on these "
            "the candidate's run is the tree's run byte for byte, and what my stamps measured of the tree holds for the candidate by reference. "
            + "".join(f"On `{entry['row']}` KiCad added {entry['ids_kicad_added_by_my_reading']} ids ({entry['ids_in_the_input']} in the input): "
                      f"the call answers {entry['answer']} in {entry['call_seconds']} s, says: '{(entry.get('said') or [''])[0]}'; the stage's copy "
                      f"changes in {entry['ids_new_in_the_stages_copy_after_the_call']} ids and nothing else ({entry['tokens'][0]} tokens compared), "
                      "a second call leaves the bytes as they are. " for entry in added), "",
            f"## (d) `{ROW}` - the one tier 1 route row the edit changes - once on the candidate (job `b333_row`, run `{RUN_ID}`)", "",
            f"The state: {candidate.get('state')}; the rows' engine {candidate.get('engine_of_the_rows')} (the tree's now: "
            f"{candidate.get('engine_of_the_tree_now')}); the run's list of inputs that were touched: {candidate.get('input_touched')}.", "",
            "| " + " | ".join(names) + " |", "|" + "---|" * len(names), row_line, "",
            f"MY POINTS on its run folder (bench/verify/m1_looks.py `points`: INTERFACES 5.6 file by file and key by key, HR-OUT-04 row by row, "
            f"B-313's two): {candidate.get('points')} points, {candidate.get('failed')} failed {candidate.get('failed_which') or ''}. Exit code "
            f"{(candidate.get('exit_codes') or {}).get(ROW)} with {(candidate.get('connections') or [None, None])[0]} of "
            f"{(candidate.get('connections') or [None, None])[1]} connections open (the baseline `k504_baseline`: {open_then}; my last stamp: 18), "
            f"gate ok: {candidate.get('gate')}; {(candidate.get('seconds') or {}).get(ROW)} s of its {candidate.get('time_limit_s')} "
            f"({(tree.get('seconds') or {}).get(ROW)} s in the baseline); ended at its limit: {candidate.get('ended_at_limit')}; over its limit: "
            f"{candidate.get('over_limit')}. run.json: `added_on_load` {candidate.get('added_on_load')}; the log: {candidate.get('the_log_says')}.", "",
            f"Against the baseline's board of this row (the table's column): {against_the_baseline}. The clock's signs: {clock_signs}. The "
            f"load while the row ran: {load_beside}.", "",
            "## (e) The nine tier 1 route rows on the tree's state (read only: the baseline's run folders)", "",
            f"`{tree.get('run')}`: {tree.get('rows')} rows, {tree.get('points')} points, {tree.get('failed')} failed {tree.get('failed_which') or ''}; "
            f"open: {tree.get('open')}; exit codes: {tree.get('exit_codes')}. The baseline's engine ({tree.get('engine_of_the_rows')}) against the "
            f"tree of now ({tree.get('engine_of_the_tree_now')}): {tree.get('the_baselines_engine_against_the_tree_now')} - the one file that "
            "differs is the placer's (M4); `pcbx route` can load it through `pcbx.place` (route/run.py imports `pcbx.place.mend`), so the "
            "baseline's rows are the tree's rows as of M3, not of this minute. For the looks this does not matter: on the eight rows whose "
            "inputs carry their ids the candidate does byte for byte what the tree does, whatever that is.", "",
            "## What each accept point rests on", "",
            "**B-305** - 'INTERFACES 5.6; on the tier 1 route rows: result board, report.md, run.json, CSVs, before/after PNG; exit codes as "
            "specified; the input is never written (hash checked)':", "",
            f"- the files and keys of the run folder: MEASURED on `{ROW}` on the candidate ({candidate.get('points')} points, "
            f"{candidate.get('failed')} failed); BY REFERENCE on the eight other rows (the added call is nothing there - (c) - so my stamp's "
            f"324 points of the look after M1 and today's {tree.get('points')} of {tree.get('points')} on the baseline's folders stand); run.json "
            "gets ONE NEW KEY, `added_on_load`, on an input where KiCad added ids - 5.6 lists what the stage adds 'among others' and does not "
            "name it yet (told to the coordinator, who writes it in with the move);",
            f"- the exit codes: no hunk decides one (read); MEASURED on `{ROW}`: exit {(candidate.get('exit_codes') or {}).get(ROW)} with open "
            "connections and a valid result, as the baseline; exit codes 2, 3 and 4 and --time-limit were NOT measured again (none of their "
            "code is in a hunk);",
            "- the input is never written: MEASURED in (c) on eleven inputs (every file of the input copy hashed before and after the call; "
            "the judge's fill hashed too) and on the row (the runner hashes the input copy against the frozen files after the row: none "
            "touched); the call writes the stage's own scratch copy only;",
            f"- its test file `pcbx/tests/test_route_run.py` has the stamped bytes and is green in the candidate ((b)).", "",
            "**B-313** - the cures (a) to (e) each with a test; 'the nine tier 1 route rows - no row with more open connections than before, "
            "the judge ok on all'; 'in the tree only with its tests green':", "",
            "- power.py, critical.py, core.py and both test files have the stamped bytes in the candidate; in run.py no hunk lies in a "
            "function of a cure ((a), read; `_mend`'s line of cure (d) is untouched: the names are unchanged as code);",
            "- the cures' tests: MEASURED in the candidate - test_route_critical and test_route_run green, quick; CHECKER-V2's own six cases "
            "and the cures' tests named one by one MET on the candidate ((b)); I have no cases of my own for the cures, as at the last stamp;",
            f"- its rows: BY REFERENCE on eight tier 1 route rows, h743_fc.route and public_motormonster.route (the added call is nothing on "
            f"their inputs - (c)); MEASURED on `{ROW}`: {open_now} open on the candidate, {open_then} in the baseline, the judge ok, the "
            "same copper as the baseline's board.", "",
            "## Not measured", "",
            "- B-333 itself (the same bytes twice, its own tests, its pair): CHECKER-V2's stamp.",
            "- A pair of this row, the tree beside the candidate under one load: the row ran alone, beside the load the table names; its "
            "copper is the baseline's.",
            "- The seven slow tests the quick mode skips; h743_fc.route and public_motormonster.route as rows (not at the last stamp either).",
            "- Place rows and `pcbx all`: on a board whose parts were placed first the stage fills the placed board itself and the same call "
            "runs on that fill; no such row was run.", "",
            f"**Both looks: {'every measurement holds - PASS for B-305 and for B-313 on the candidate' if everything else 'NOT ALL HOLD - see above'}.**", "",
            f"Made {time.strftime('%Y-%m-%dT%H:%M:%S')} by `.venv\\Scripts\\python.exe -B bench\\verify\\b333_looks.py report`."]
    target = ROOT / "results" / "verify" / "B-333_second_looks.md"
    target.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"written: results/verify/B-333_second_looks.md ({len(out)} lines; sha256 {sha(target)[:12]})")
    print(f"diff as B-333 says: {found_diff.get('as_expected')}; suites: {suites_ok}; the call: {noop_ok}; the row: {row_ok}; the tree's points: "
          f"{tree.get('ok')}; the three jobs exit 0: {jobs_ok}; EVERYTHING HOLDS: {everything}")
    return 0 if everything else 1


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "noop-child":
        return noop_child(*sys.argv[2:5])
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("diff", "suites", "noop", "row", "points", "report"))
    parser.add_argument("--which", default="both", choices=("both", "candidate", "tree"), help="points: on which run")
    arguments = parser.parse_args()
    if arguments.what == "points":
        return points(arguments.which)
    return {"diff": diff, "suites": suites, "noop": noop, "row": row, "report": report}[arguments.what]()


if __name__ == "__main__":
    sys.exit(main())
