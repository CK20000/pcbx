"""The looks again at B-305 and B-313 on B-333 WITH ITS MEND - CHECKER-B, the second round (the coordinator's lines of
2026-12-04 20:26 and 20:27: the looks of 20:15 are laid again on B-333's new hash, with ONE THING MORE).

B-333's first build (tmp/builder/engine_m4_b333, run.py d7647c1c6b9b) was taken back: `_own_identities` held the
stage's filled copy against the USER'S INPUT, so under `pcbx all` the copper a placement had laid was counted as
'added by KiCad'. The mend (tmp/builder/engine_m5_b333): `_own_identities(run, written, loaded=None)` holds it
against THE FILE KiCad LOADED - the input where the board is the input, the placed board where parts were placed first.

    python bench/verify/b333b_looks.py run diff|suites|noop|row|points   the first round's instrument
                                                                         (bench/verify/b333_looks.py, as it stands) on the
                                                                         new copy: its names come through the environment
    python bench/verify/b333b_looks.py report    results/verify/B-333b_second_looks.md from the data of the four jobs
    python bench/verify/b333b_looks.py placed    THE ONE THING MORE: the added call asked directly on a board that holds
                                                 copper the input has not - the six placed boards of my tier 1 place rows
                                                 of tonight (results/runs/b339b_tier1_place, each with the copper of its
                                                 blocks) and the human's board of public_rp2040_minimal (KiCad 7 format)
                                                 in the place of a placed board: KiCad's fill of that board as the stage
                                                 makes it in the placed-first branch (the candidate's
                                                 pcbx.kicad.refill_zones), then `_own_identities` held against the placed
                                                 board (the mend) and, on a second copy, against the input (the first
                                                 build's way) -> <work>/placed.json

A MOVE THAT CAME AFTER THE COPY WAS MADE: B-603 (five files of the plugin) is in the tree since 2026-12-04 23:17:02; the
copy (made 21:47, `done` 22:28) still holds the tree's bytes of before that move in these five. The first round asked
'the candidate = the tree + run.py + the new test file'; here it is asked as 'the tree of before B-603's move + run.py +
the new test file': each of the five must be, in the copy, the bytes the mover kept
(tmp/builder-c/move/before_b603_20261204_231702), and no file of pcbx/ outside the plugin and its two test modules may
name the plugin - then none of the five can reach the route stage, its tests or a benchmark row.

Nothing here writes into the tree, into the builder's folder, into swarm/ or into another run's folder.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CANDIDATE = ROOT / "tmp" / "builder" / "engine_m5_b333"
WORK = ROOT / "tmp" / "checker-b" / "b333b_looks"
RUN_ID = "b333b_rp2040_route"
PLACE_RUN = ROOT / "results" / "runs" / "b339b_tier1_place"
OLD_FORMAT = ("public_rp2040_minimal.route (the human's board in the place of a placed board)",
              "bench/boards/public_rp2040_minimal/route/RP2040_minimal.kicad_pcb", "boards/public_rp2040_minimal/RP2040_minimal.kicad_pcb")

os.environ.setdefault("B333_CANDIDATE", str(CANDIDATE))
os.environ.setdefault("B333_WORK", str(WORK))
os.environ.setdefault("B333_RUN_ID", RUN_ID)
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import b333_looks as first                                       # noqa: E402  (it reads the three names above)

os.environ.setdefault("B333_LABEL", f"B-333 with its mend, {first.CANDIDATE.relative_to(ROOT).as_posix()} (the tree + pcbx/route/run.py "
                                    f"{first.sha(first.CANDIDATE / first.CHANGED)[:12]}): public_rp2040_minimal.route, the one tier 1 route "
                                    f"row the edit changes - nothing tried, kept L-722 L-725 L-734")
first.LABEL = os.environ["B333_LABEL"]

LATER_MOVE = ("B-603 (five files of the plugin, in the tree since 2026-12-04 23:17:02)",
              ROOT / "tmp" / "builder-c" / "move" / "before_b603_20261204_231702",
              ("pcbx/plugin/README.md", "pcbx/plugin/pcbx_kicad/action.py", "pcbx/plugin/pcbx_kicad/launcher.py",
               "pcbx/tests/test_plugin_engine.py", "pcbx/tests/test_plugin_shell.py"))


def names_the_plugin() -> list:
    """The Python files of the candidate's pcbx/, outside the plugin and its two test modules, that name the plugin."""
    found = []
    for path in sorted((first.CANDIDATE / "pcbx").rglob("*.py")):
        name = path.relative_to(first.CANDIDATE).as_posix()
        if "__pycache__" in path.parts or name.startswith("pcbx/plugin/") or name.startswith("pcbx/tests/test_plugin_"):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if "pcbx.plugin" in text or "pcbx/plugin" in text or "pcbx_kicad" in text or "import plugin" in text:
            found.append(name)
    return found


def as_expected(listing: dict) -> bool:
    """The candidate = the tree of BEFORE the later move + run.py + the new test file (see the top of this file)."""
    later = {name: bool(name in LATER_MOVE[2] and first.sha(first.CANDIDATE / name)
                        and first.sha(first.CANDIDATE / name) == first.sha(LATER_MOVE[1] / name))
             for name in listing["different"] if name != first.CHANGED}
    named = names_the_plugin()
    listing["behind_the_tree_by_a_later_move"] = {
        "move": LATER_MOVE[0], "kept_state_of_before_it": LATER_MOVE[1].relative_to(ROOT).as_posix(),
        "the_candidate_holds_the_bytes_of_before_it": later,
        "files_outside_the_plugin_that_name_the_plugin": named}
    return bool(first.CHANGED in listing["different"] and all(later.values()) and not named
                and listing["only_in_the_candidate"] == [first.NEW] and not listing["only_in_the_tree"])


first.as_expected = as_expected                                 # diff() and row() ask it by this name


def diff() -> int:
    code = first.diff()
    found = first.read(first.WORK / "diff.json") or {}
    later = (found.get("files") or {}).get("behind_the_tree_by_a_later_move") or {}
    print(f"{first.stamp()} besides {first.CHANGED}: the files that differ are those of a move that came after the copy was made - "
          f"{later.get('move')}; in the candidate each holds the tree's bytes of before that move "
          f"({later.get('kept_state_of_before_it')}): {later.get('the_candidate_holds_the_bytes_of_before_it')}; files of the candidate's "
          f"pcbx/ outside the plugin and its two test modules that name the plugin: "
          f"{later.get('files_outside_the_plugin_that_name_the_plugin') or 'none'}; SO, asked as 'the tree of before that move + run.py + "
          f"the new test file': {found.get('as_expected')}", flush=True)
    return code


def placed_child(row_id: str, input_board: str, placed_board: str, scratch: str) -> int:
    """Runs with the CANDIDATE first on sys.path: its pcbx.kicad and its pcbx.route.run are what is asked."""
    sys.path.insert(0, str(first.CANDIDATE))
    import pcbx
    from pcbx import kicad
    from pcbx.route import run as route_run
    scratch_dir, source, placed_source = Path(scratch), Path(input_board), Path(placed_board)
    input_dir, placed_dir = scratch_dir / "input", scratch_dir / "placed"
    shutil.copytree(source.parent, input_dir)                   # the frozen input, every file beside the board
    shutil.copytree(source.parent, placed_dir)                  # the project again, its board replaced by the placed one
    board, placed = input_dir / source.name, placed_dir / source.name
    shutil.copyfile(placed_source, placed)
    before = {folder.name: {path.relative_to(folder).as_posix(): first.sha(path) for path in sorted(folder.rglob("*")) if path.is_file()}
              for folder in (input_dir, placed_dir)}
    filled_mend, filled_old = scratch_dir / "filled_mend" / board.name, scratch_dir / "filled_old_way" / board.name
    filled_mend.parent.mkdir(parents=True)
    filled_old.parent.mkdir(parents=True)
    started = time.time()
    kicad.refill_zones(placed, filled_mend)                     # the fill of the placed board, as the stage makes it
    fill_seconds = round(time.time() - started, 1)
    shutil.copyfile(filled_mend, filled_old)

    def ids_of(path: Path) -> set:
        return {found.lower() for found in first.MY_ID.findall(path.read_text(encoding="utf-8", errors="replace"))}

    ids_input, ids_placed, ids_filled = ids_of(board), ids_of(placed), ids_of(filled_mend)
    text_before = filled_mend.read_text(encoding="utf-8", errors="replace")

    class Project:
        pcb_path = board                                         # the run's input is the user's board

    class StandIn:
        def __init__(self):
            self.project, self.said, self.facts = Project(), [], {}

        def log(self, text):
            self.said.append(str(text))

        def fact(self, **more):
            self.facts.update(more)

    def state(path: Path) -> dict:
        return {"sha": first.sha(path)[:12], "mtime_ns": path.stat().st_mtime_ns, "size": path.stat().st_size}

    first_state = state(filled_mend)
    one = StandIn()
    answer = route_run._own_identities(one, filled_mend, placed)          # THE MEND: held against the file KiCad loaded
    second_state = state(filled_mend)
    text_after = filled_mend.read_text(encoding="utf-8", errors="replace")
    again = StandIn()
    answer_again = route_run._own_identities(again, filled_mend, placed)
    third_state = state(filled_mend)
    old = StandIn()
    answer_old = route_run._own_identities(old, filled_old)               # the first build's way: held against the input
    if first_state["sha"] == second_state["sha"]:
        same_but_ids = True
    else:
        same_but_ids = first.tokens_without_ids(text_before) == first.tokens_without_ids(text_after)
    after = {folder.name: {path.relative_to(folder).as_posix(): first.sha(path) for path in sorted(folder.rglob("*")) if path.is_file()}
             for folder in (input_dir, placed_dir)}
    result = {
        "row": row_id, "pcbx_asked": str(Path(pcbx.__file__).resolve().parent.relative_to(ROOT).as_posix()),
        "run_py_asked": first.sha(Path(route_run.__file__))[:12],
        "input": source.relative_to(ROOT).as_posix(), "placed_board": placed_source.relative_to(ROOT).as_posix(),
        "kicads_fill_seconds": fill_seconds,
        "ids_in_the_input": len(ids_input), "ids_in_the_placed_board": len(ids_placed), "ids_in_the_fill": len(ids_filled),
        "ids_of_the_placement_the_input_has_not": len(ids_placed - ids_input),
        "ids_kicad_added_when_it_loaded_the_placed_board": len(ids_filled - ids_placed),
        "ids_of_the_fill_the_input_has_not": len(ids_filled - ids_input),
        "held_against_the_placed_board": {"answer": answer, "said": one.said, "facts": one.facts,
                                          "written": first_state != second_state, "bytes_changed": first_state["sha"] != second_state["sha"],
                                          "nothing_but_ids_differs": same_but_ids,
                                          "answer_of_a_second_call": answer_again, "said_at_a_second_call": again.said,
                                          "a_second_call_changes_the_bytes": second_state["sha"] != third_state["sha"]},
        "held_against_the_input_as_the_first_build_did": {"answer": answer_old, "said": old.said, "facts": old.facts},
        "the_input_and_the_placed_board_untouched": after == before,
    }
    print("RESULT " + json.dumps(result, ensure_ascii=False, default=str), flush=True)
    return 0


def placed() -> int:
    work = first.WORK
    work.mkdir(parents=True, exist_ok=True)
    manifest = (first.read(ROOT / "bench" / "manifest.json") or {}).get("rows") or []
    cases = []
    for row in manifest:
        if row["stage"] == "place" and str(row["tier"]) == "1":
            record = first.read(PLACE_RUN / row["id"] / "out" / "run.json") or {}
            board = PLACE_RUN / row["id"] / "out" / str(record.get("result") or "")
            if record.get("result") and board.is_file():
                cases.append((row["id"], ROOT / row["input"], board))
    cases.append((OLD_FORMAT[0], ROOT / OLD_FORMAT[1], ROOT / OLD_FORMAT[2]))
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    env.pop("PCBX_TRY", None)
    result = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": first.CANDIDATE.relative_to(ROOT).as_posix(),
              "run_py": first.sha(first.CANDIDATE / first.CHANGED)[:12], "rows": []}
    bad = []
    for index, (row_id, input_board, placed_board) in enumerate(cases):
        scratch = work / "placed" / f"{index}_{row_id.split(' ')[0]}"
        if scratch.exists():
            shutil.rmtree(scratch)                               # my own scratch of an earlier try
        scratch.mkdir(parents=True)
        started = time.time()
        done = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "placed-child", row_id, str(input_board), str(placed_board),
                               str(scratch)], cwd=str(first.CANDIDATE), env=env, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        text = (done.stdout or "") + (done.stderr or "")
        line = next((found for found in text.splitlines() if found.startswith("RESULT ")), None)
        entry = json.loads(line[7:]) if line else {"row": row_id, "error": text[-1500:]}
        entry["child_exit"], entry["seconds"] = done.returncode, round(time.time() - started, 1)
        if "error" not in entry:
            mend, old = entry["held_against_the_placed_board"], entry["held_against_the_input_as_the_first_build_did"]
            answer, added = mend["answer"] or {}, entry["ids_kicad_added_when_it_loaded_the_placed_board"]
            if added == 0:
                # KiCad added nothing to the placed board: the call must be nothing - no write, no word, no note
                entry["holds"] = (answer == {"derived": 0, "left": 0} and not mend["said"] and not mend["facts"] and not mend["written"])
            else:
                entry["holds"] = (answer.get("derived", 0) + answer.get("left", 0) == added and mend["nothing_but_ids_differs"]
                                  and not mend["a_second_call_changes_the_bytes"] and mend["answer_of_a_second_call"] == answer
                                  and mend["facts"].get("added_on_load") == answer)
            entry["holds"] = bool(entry["holds"] and entry["the_input_and_the_placed_board_untouched"]
                                  and entry["ids_of_the_placement_the_input_has_not"] > 0)
            # the first build's way counts the placement's copper: the flaw the mend takes away
            entry["the_old_way_counts_the_placements_copper"] = ((old["answer"] or {}).get("left", 0) - answer.get("left", 0)
                                                                 >= min(entry["ids_of_the_placement_the_input_has_not"], 1))
        else:
            entry["holds"] = False
        if not entry["holds"]:
            bad.append(row_id)
        result["rows"].append(entry)
        first.write(work / "placed.json", result)
        if "error" in entry:
            print(f"{first.stamp()} {row_id[:40]:40s} NO RESULT (exit {done.returncode}): {entry['error'][-400:]}", flush=True)
        else:
            print(f"{first.stamp()} {row_id[:40]:40s} ids: input {entry['ids_in_the_input']}, placed board {entry['ids_in_the_placed_board']} "
                  f"({entry['ids_of_the_placement_the_input_has_not']} the input has not), KiCad added on load "
                  f"{entry['ids_kicad_added_when_it_loaded_the_placed_board']}; HELD AGAINST THE PLACED BOARD: {mend['answer']}, says "
                  f"{len(mend['said'])} line(s), notes {mend['facts']}, written {mend['written']}; held against the input (the first "
                  f"build's way): {old['answer']}; HOLDS: {entry['holds']} ({entry['seconds']:.0f} s)", flush=True)
    result["rows_asked"], result["not_held"] = len(result["rows"]), bad
    result["asked_of_the_candidate"] = all(entry.get("pcbx_asked") == (first.CANDIDATE / "pcbx").relative_to(ROOT).as_posix()
                                           and entry.get("run_py_asked") == result["run_py"] for entry in result["rows"])
    first.write(work / "placed.json", result)
    print(f"{first.stamp()} written: {(work / 'placed.json').relative_to(ROOT).as_posix()}; {len(result['rows'])} boards, not held: "
          f"{bad or 'none'}; every call was the candidate's: {result['asked_of_the_candidate']}", flush=True)
    return 1 if bad or not result["asked_of_the_candidate"] or len(result["rows"]) < 2 else 0


# ------------------------------------------------------------------------------------------------ the report of this round
REPORT = ROOT / "results" / "verify" / "B-333b_second_looks.md"
FIRST_BUILD = ROOT / "tmp" / "builder" / "engine_m4_b333"
JOB_NAMES = (("b333b_row", "`{row}` once on the candidate's run.py as a row of the benchmark runner (run `{run}`), then the points on it"),
             ("b333b_noop", "the one call B-333 adds, asked directly on eleven inputs (KiCad's fill and check of each, no window)"),
             ("b333b_suites", "the two tasks' test files, quick, IN THE CANDIDATE; then CHECKER-V2's cases of B-313's cures on it"),
             ("b333b_placed", "THE ONE THING MORE: the call asked on boards that hold copper their input has not (KiCad's fill of each, no window)"))


def plus_minus(old: Path, new: Path) -> str:
    import difflib
    if not old.is_file() or not new.is_file():
        return "not read (a file is gone)"
    plus = minus = 0
    for line in difflib.unified_diff(old.read_text(encoding="utf-8").splitlines(), new.read_text(encoding="utf-8").splitlines(), lineterm="", n=0):
        plus += line.startswith("+") and not line.startswith("+++")
        minus += line.startswith("-") and not line.startswith("---")
    return f"+{plus} -{minus} lines"


def report() -> int:
    work = first.WORK
    row_id, run_id = first.ROW, first.RUN_ID
    found_diff, found_suites, found_noop = first.read(work / "diff.json") or {}, first.read(work / "suites.json") or {}, first.read(work / "noop.json") or {}
    found_placed = first.read(work / "placed.json") or {}
    candidate, tree = first.read(work / "points_candidate" / "summary.json") or {}, first.read(work / "points_tree" / "summary.json") or {}
    run_py, listing = found_diff.get("run_py") or {}, found_diff.get("files") or {}
    later = listing.get("behind_the_tree_by_a_later_move") or {}
    ends = {name: first.job_end(name) for name, _ in JOB_NAMES}
    rows = found_noop.get("rows") or []
    nothing = [entry for entry in rows if entry.get("kind") == "KiCad added nothing"]
    added = [entry for entry in rows if entry.get("kind") == "KiCad added ids"]
    table = ROOT / "tmp" / "checker-b" / f"{run_id}.md"
    table_lines = table.read_text(encoding="utf-8").splitlines() if table.is_file() else []
    row_line = next((line for line in table_lines if line.startswith(f"| `{row_id}`")), "")
    cells = [cell.strip() for cell in row_line.strip("|").split("|")] if row_line else []
    head = next((line for line in table_lines if line.startswith("| Row |")), "")
    names = [cell.strip() for cell in head.strip("|").split("|")] if head else []
    of_the_row = dict(zip(names, cells))
    against_the_baseline = of_the_row.get("Against its sample of `k504_baseline`", "no table of the run")
    clock_signs = of_the_row.get("The clock's signs", "-")
    load_beside = of_the_row.get("The load while the row ran (tmp/checker-b/loop_load_fine.csv)", "-")
    suites_ok = bool(found_suites.get("suites")) and all(entry.get("ok") for entry in found_suites.get("suites") or []) \
        and len(found_suites.get("v2") or []) == 2 and all(entry.get("exit") == 0 for entry in found_suites.get("v2") or []) \
        and found_suites.get("the_candidate_stood_still") is True
    noop_ok = found_noop.get("rows_asked") == 11 and not found_noop.get("not_held") and found_noop.get("asked_of_the_candidate") is True
    open_now, open_then = (candidate.get("open") or {}).get(row_id), (tree.get("open") or {}).get(row_id)
    row_ok = candidate.get("ok") is True and candidate.get("gate") is True and open_now is not None and open_then is not None and open_now <= open_then
    row_out = ROOT / "results" / "runs" / run_id / row_id / "out"
    board_file = row_out / str((first.read(row_out / "run.json") or {}).get("result") or "-")
    board_name, board_hash = (board_file.relative_to(ROOT).as_posix(), first.sha(board_file)) if board_file.is_file() else ("no result board", "-")
    placed_rows = found_placed.get("rows") or []
    placed_ok = len(placed_rows) >= 2 and not found_placed.get("not_held") and found_placed.get("asked_of_the_candidate") is True \
        and all(entry.get("holds") is True for entry in placed_rows)
    jobs_ok = all(entry.get("exit") == 0 for entry in ends.values())
    one_copy = len({found.get("run_py") for found in (found_noop, found_placed)} | {run_py.get("candidate")}) == 1 \
        and (found_suites.get("files") or {}).get(first.CHANGED) == run_py.get("candidate") \
        and ((candidate.get("state") or {}).get("candidate") or {}).get("laid_over_the_trees_snapshot", {}).get(first.CHANGED) == run_py.get("candidate")
    everything = bool(found_diff.get("as_expected")) and suites_ok and noop_ok and row_ok and tree.get("ok") is True and placed_ok and jobs_ok and one_copy
    name = first.CANDIDATE.relative_to(ROOT).as_posix()
    out = ["# The looks again at B-305 and B-313 on B-333 WITH ITS MEND, before its move - CHECKER-B (the second round)", "",
           "The coordinator's lines of 2026-12-04 20:26 / 20:27 and 23:18. B-333's first build (`tmp/builder/engine_m4_b333`, run.py "
           "d7647c1c6b9b) was taken back: its `_own_identities` held the stage's filled copy against the USER'S INPUT, so under `pcbx all` "
           "the copper a placement had laid was counted as 'added by KiCad'. My looks of 20:15 (`results/verify/B-333_second_looks.md`) "
           "stood for that build; both stamps were laid back on the tree's run.py b989864ba517 at 21:49. BUILDER-A's `done` again (22:28) "
           f"names the copy `{name}`: `{first.CHANGED}` {run_py.get('candidate')} and the new `{first.NEW}` "
           f"{first.sha(first.CANDIDATE / first.NEW)[:12]}. Both stamps - B-305 (`pcbx route` end to end, INTERFACES 5.6) and B-313 (the own "
           "router's supply nets beside zones of the same net) - are looked at again ON THIS COPY, measured or by reference as each accept "
           "point needs, with ONE THING MORE than at the first round: the added call asked on boards that hold copper their input has not "
           f"((f)). They are stamped with `--tree {name}`, so that `changed` names neither after the move. B-333's own stamp is "
           f"CHECKER-V2's. My instrument: `bench/verify/b333b_looks.py` ({first.sha(Path(__file__))[:12]}; run diff | suites | noop | row | "
           f"points, placed, report), which drives the first round's `bench/verify/b333_looks.py` ({first.sha(HERE / 'b333_looks.py')[:12]}) "
           "with this round's names; nothing of BUILDER-A's tests of B-333 or of its report is used.", "",
           "## My jobs", "", "| Job | Exit | Seconds | What |", "|---|---|---|---|"]
    for job_name, what in JOB_NAMES:
        end = ends[job_name]
        out.append(f"| `{end.get('folder', 'NO END LINE')}` | {end.get('exit', '-')} | {end.get('seconds', '-')} | {what.format(row=row_id, run=run_id)} |")
    out += ["", "Each END line names the candidate's bytes of the two tasks' outputs: "
            + ", ".join(f"`{file_name}` {digits}" for file_name, digits in (ends["b333b_row"].get("files") or {}).items()) + ".", "",
            "## (a) What B-333 changes in the files of the two tasks (read; `run diff`, no job)", "",
            f"The candidate's pcbx/: {listing.get('files_of_the_candidate')} files, the tree's {listing.get('files_of_the_tree')}; the same bytes: "
            f"{listing.get('the_same')}; different: {listing.get('different')}; only in the candidate: {listing.get('only_in_the_candidate')}; only "
            f"in the tree: {listing.get('only_in_the_tree') or 'none'}.", "",
            f"**The copy stands behind the tree by a move that came after it was made: {later.get('move')}.** Besides `{first.CHANGED}` the "
            "files that differ are that move's, and in the copy each holds the tree's bytes of BEFORE it (the state the mover kept, "
            f"`{later.get('kept_state_of_before_it')}`):", "",
            "| File | The candidate | The tree now | The tree before that move | The candidate = the tree before that move |", "|---|---|---|---|---|"]
    for file_name, same in (later.get("the_candidate_holds_the_bytes_of_before_it") or {}).items():
        out.append(f"| `{file_name}` | {first.sha(first.CANDIDATE / file_name)[:12]} | {first.sha(ROOT / file_name)[:12]} | "
                   f"{first.sha(LATER_MOVE[1] / file_name)[:12]} | {'yes' if same else 'NO'} |")
    out += ["", "Files of the candidate's pcbx/ outside the plugin and its two test modules that name the plugin: "
            f"{later.get('files_outside_the_plugin_that_name_the_plugin') or 'none'} - so none of the five can reach the route stage, the two "
            "tasks' tests or a benchmark row. The first round asked 'the candidate = the tree + run.py + the new test file'; this round asks "
            f"'the tree of before that move + run.py + the new test file': {found_diff.get('as_expected')}. FOR THE MOVE OF B-333 THIS "
            "MEANS: its two files only - a copy of the whole pcbx/ would take B-603 out of the tree again.", "",
            "| Task | Output | My stamp holds | The tree | The candidate |", "|---|---|---|---|---|"]
    for task, files in (found_diff.get("outputs") or {}).items():
        for file_name, entry in files.items():
            out.append(f"| {task} | `{file_name}` | {entry['stamped']} | {entry['tree']} | {entry['candidate']}"
                       + ("" if entry["candidate"] == entry["stamped"] else " - CHANGED") + " |")
    out += ["", f"`{first.CHANGED}` against the tree's: +{run_py.get('lines_added')} -{run_py.get('lines_removed')} lines in {run_py.get('hunks')} "
            f"hunks, {run_py.get('hunks_of_code')} of them code; compared as code {run_py.get('names_unchanged')} of the tree's "
            f"{run_py.get('names_of_the_tree')} names are unchanged; code changed in {run_py.get('code_changed_in')}; new: "
            f"{run_py.get('new_names')}; gone: {run_py.get('gone_names') or 'none'}. Against the first build's (d7647c1c6b9b): "
            f"{plus_minus(FIRST_BUILD / first.CHANGED, first.CANDIDATE / first.CHANGED)}; the new test file against the first build's: "
            f"{plus_minus(FIRST_BUILD / first.NEW, first.CANDIDATE / first.NEW)}.", ""]
    for hunk in run_py.get("hunk_list") or []:
        out.append(f"- {hunk['what']}: the tree's lines {hunk['tree']}, the candidate's {hunk['candidate']}, in {hunk['in']}"
                   + (" - docstring / comment only" if hunk["only_docstring_or_comment"] else ""))
    out += ["", f"Read hunk by hunk (`{(work / 'diff_run.txt').relative_to(ROOT).as_posix()}`): (1) four lines for one in the module's "
            "description of the stage; (2) a new pattern `_ID_IN_A_FILE` and a new function `_own_identities(run, written, loaded=None)` in "
            "front of `command` - it reads THE FILE KiCad LOADED (`loaded`; the run's input when none is named) and the stage's own copy of "
            "KiCad's fill as text, returns `{derived 0, left 0}` at once when every uuid of the copy stands in the loaded file, and otherwise "
            "gives each footprint property KiCad added a uuid derived from its footprint and its name, writes the stage's copy "
            "(`run.scratch('filled')`), says one line in the log and notes `added_on_load` for run.json; a uuid that is no footprint "
            "property and is not in the loaded file is counted as `left` and stays; (3) and (4) in `lay`: each branch names the file KiCad "
            "loaded for the fill - `run.project.pcb_path` where the board is the input (the judge's fill is the fill), `pristine.pcb_path` "
            "where parts were placed first (the stage fills that board itself) - and the ONE call `_own_identities(run, filled, loaded)` "
            "stands behind both branches, in front of `Board.load(filled)`. AGAINST THE FIRST BUILD (my own diff of the two files): the "
            "parameter `loaded` with its two lines in the function, the two lines in `lay` that name it, the words 'the file it loaded' for "
            "'the file given' in the two sentences of the log, and the docstring - nothing else. No hunk lies in `_settle`, `_mend`, "
            "`_with_what_dangles` or any function the cures of B-313 live in; no hunk decides an exit code, writes a file of the run folder "
            "other than the stage's scratch copy, or opens the input for writing.", "",
            "## (b) The two tasks' test files in the candidate (job `b333b_suites`)", "",
            "| Suite | For | Ran | Result | Skipped | Seconds |", "|---|---|---|---|---|---|"]
    for entry in found_suites.get("suites") or []:
        out.append(f"| `{entry['module']}` (PCBX_QUICK=1, in the candidate) | {', '.join(entry['tasks'])} | {entry['ran']} | {entry['last_line']} | "
                   f"{entry['skipped']}: " + "; ".join(str(which[0]) for which in entry.get("skipped_which") or []) + f" | {entry['seconds']} |")
    for entry in found_suites.get("v2") or []:
        text_file = work / f"v2_{entry['what']}.txt"
        text_lines = text_file.read_text(encoding="utf-8", errors="replace").splitlines() if text_file.is_file() else []
        met = sum(1 for line in text_lines if line.lstrip().startswith("[MET]"))
        other = sum(1 for line in text_lines if line.lstrip().startswith("[") and not line.lstrip().startswith("[MET]"))
        out.append(f"| `results/verify/scripts/v2_b313.py {entry['what']} --tree` the candidate (CHECKER-V2's script, run by me) | B-313 | "
                   f"{met + other} verdict lines | exit {entry['exit']}: {met} MET, {other} other | - | {entry['seconds']} |")
    out += ["", f"The candidate stood still while the suites ran: {found_suites.get('the_candidate_stood_still')}. The skipped tests are the slow "
            "ones the quick mode leaves out (the same as at the first round and at my look after M1); none of them was run.", "",
            "## (c) The one call B-333 adds, asked directly as the stage asks it where the board is the input (job `b333b_noop`)", "",
            "For each input: a scratch copy of the frozen project, KiCad's fill and check of it as the stage takes them (the candidate's "
            "`pcbx.gate.before_state`), the stage's own copy of that fill, MY OWN reading of the ids KiCad added (a pattern of my own over "
            "both texts), then the candidate's `_own_identities(run, filled)` - no file named, so the run's input is the file KiCad loaded - "
            "on a stand-in run that records what is said and noted.", "",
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
            f"## (d) `{row_id}` - the one tier 1 route row the edit changes - once on the candidate's run.py (job `b333b_row`, run `{run_id}`)", "",
            f"The state: {candidate.get('state')}; the rows' engine {candidate.get('engine_of_the_rows')} (the tree's now: "
            f"{candidate.get('engine_of_the_tree_now')}); the run's list of inputs that were touched: {candidate.get('input_touched')}. The "
            "snapshot is the TREE's of that minute - B-603's five plugin files in it - with the candidate's run.py laid over it: the engine "
            "as it will stand after B-333's move (a snapshot holds no tests).", "",
            "| " + " | ".join(names) + " |", "|" + "---|" * len(names), row_line, "",
            f"MY POINTS on its run folder (bench/verify/m1_looks.py `points`: INTERFACES 5.6 file by file and key by key, HR-OUT-04 row by row, "
            f"B-313's two): {candidate.get('points')} points, {candidate.get('failed')} failed {candidate.get('failed_which') or ''}. Exit code "
            f"{(candidate.get('exit_codes') or {}).get(row_id)} with {(candidate.get('connections') or [None, None])[0]} of "
            f"{(candidate.get('connections') or [None, None])[1]} connections open (the baseline `k504_baseline`: {open_then}; the first "
            f"round: 18), gate ok: {candidate.get('gate')}; {(candidate.get('seconds') or {}).get(row_id)} s of its {candidate.get('time_limit_s')} "
            f"({(tree.get('seconds') or {}).get(row_id)} s in the baseline, 557.9 s at the first round beside a load of 86 %); ended at its "
            f"limit: {candidate.get('ended_at_limit')}; over its limit: {candidate.get('over_limit')}. run.json: `added_on_load` "
            f"{candidate.get('added_on_load')}; the log: {candidate.get('the_log_says')}.", "",
            f"Against the baseline's board of this row (the table's column): {against_the_baseline}. The clock's signs: {clock_signs}. The "
            f"load while the row ran: {load_beside}.", "",
            f"THE PUBLISHED BOARD: `{board_name}`, sha256 {board_hash}. BUILDER-A's `done` of 22:28 names 67a15590ce31f449 for its own runs "
            f"of this row on the copy; the same 16 digits: {board_hash.startswith('67a15590ce31f449')} - the bytes of another chat's runs, "
            "from another hour and another snapshot (BUILDER-A's copy holds the plugin of before B-603). At the first round the row's board "
            "was 7eea42d4fe7d (the first build).", "",
            "## (e) The nine tier 1 route rows on the tree's state (read only: the baseline's run folders)", ""]
    against = tree.get("the_baselines_engine_against_the_tree_now") or {}
    different = against.get("different") or []
    out += [f"`{tree.get('run')}`: {tree.get('rows')} rows, {tree.get('points')} points, {tree.get('failed')} failed {tree.get('failed_which') or ''}; "
            f"open: {tree.get('open')}; exit codes: {tree.get('exit_codes')}. The baseline's engine ({tree.get('engine_of_the_rows')}) against the "
            f"tree of now ({tree.get('engine_of_the_tree_now')}): {against.get('the_same_bytes')} of {against.get('files_of_the_kept_state')} files "
            f"of the kept state have the tree's bytes; different: {different}; only in the kept state: {against.get('only_in_the_kept_state')}. "
            f"Of the files that differ, those under pcbx/route/: {[item for item in different if item.startswith('pcbx/route/')] or 'none'} - "
            "the others are the placer's (M4, M5) and the plugin's (B-602, B-603); `pcbx route` can load the placer's through `pcbx.place` "
            "(route/run.py imports `pcbx.place.mend`), so the baseline's rows are the tree's rows as of M3, not of this minute. For the "
            "looks this does not matter: on the eight rows whose inputs carry their ids the candidate does byte for byte what the tree "
            "does, whatever that is.", "",
            "## (f) THE ONE THING MORE: the call on a board that holds copper its input has not (job `b333b_placed`)", "",
            "The case the first build got wrong. For each board: the frozen input project and, beside it, the same project with its board "
            "replaced by a board that holds more copper - the six placed boards of my tier 1 place rows of tonight "
            "(`results/runs/b339b_tier1_place`, each with the copper of its blocks) and the human's board of public_rp2040_minimal (KiCad 7 "
            "format) in the place of a placed board. KiCad's fill of that board as the stage makes it in the placed-first branch (the "
            "candidate's `pcbx.kicad.refill_zones`), then the candidate's `_own_identities` on a stand-in run, HELD AGAINST THE PLACED BOARD "
            "(the mend: `loaded` = the file KiCad loaded) and, on a second copy of the same fill, AGAINST THE INPUT (the first build's way: "
            "no file named).", "",
            "| Board (input -> the board in the place of the placed one) | Ids: input | placed board | of them the input has not | KiCad added "
            "when it loaded the placed board | Held against the placed board: answers | says | notes | written | a second call | Held against "
            "the input (the first build's way): answers | The old way counts the placement's copper | The two projects untouched | Holds |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for entry in placed_rows:
        if "error" in entry:
            out.append(f"| `{entry.get('row')}` | NO RESULT: {str(entry.get('error'))[-300:]} | | | | | | | | | | | | False |")
            continue
        mend, old = entry["held_against_the_placed_board"], entry["held_against_the_input_as_the_first_build_did"]
        out.append(f"| `{entry['row']}` (`{entry['input']}` -> `{entry['placed_board']}`) | {entry['ids_in_the_input']} | "
                   f"{entry['ids_in_the_placed_board']} | {entry['ids_of_the_placement_the_input_has_not']} | "
                   f"{entry['ids_kicad_added_when_it_loaded_the_placed_board']} | {mend['answer']} | {len(mend['said'])} line(s) | "
                   f"{mend['facts'] or 'nothing'} | {mend['written']} | answers {mend['answer_of_a_second_call']}, changes the bytes: "
                   f"{mend['a_second_call_changes_the_bytes']} | {old['answer']} | {entry.get('the_old_way_counts_the_placements_copper')} | "
                   f"{entry['the_input_and_the_placed_board_untouched']} | {entry['holds']} |")
    quiet = [entry for entry in placed_rows if "error" not in entry and entry["ids_kicad_added_when_it_loaded_the_placed_board"] == 0]
    loud = [entry for entry in placed_rows if "error" not in entry and entry["ids_kicad_added_when_it_loaded_the_placed_board"] > 0]
    counted = [entry for entry in placed_rows if entry.get("the_old_way_counts_the_placements_copper")]
    exact = sum(1 for entry in placed_rows if "error" not in entry
                and (entry["held_against_the_input_as_the_first_build_did"]["answer"] or {}).get("left") == entry["ids_of_the_placement_the_input_has_not"])
    out += ["", f"{len(placed_rows)} boards asked, every call the candidate's (`{found_placed.get('candidate')}`, run.py {found_placed.get('run_py')}): "
            f"{found_placed.get('asked_of_the_candidate')}; not held: {found_placed.get('not_held') or 'none'}. On {len(quiet)} board(s) KiCad "
            "added nothing when it loaded the placed board, and the call held against that board is NOTHING - no write, no word, no note - "
            "although the placed board holds ids its input has not (the copper of the placement). On "
            f"{len(counted)} of {len(placed_rows)} the same call held against the INPUT counts that copper as 'left' - the flaw of the first "
            f"build, which the mend takes away - and what it counts is exactly the number of ids the placed board has and its input has "
            f"not: {exact} of {len(placed_rows)}. "
            + "".join(f"On `{entry['row'].split(' ')[0]}` KiCad added {entry['ids_kicad_added_when_it_loaded_the_placed_board']} ids when it "
                      f"loaded the board in the place of the placed one: the call answers {entry['held_against_the_placed_board']['answer']}, "
                      f"nothing but ids differs: {entry['held_against_the_placed_board']['nothing_but_ids_differs']}, a second call changes "
                      f"the bytes: {entry['held_against_the_placed_board']['a_second_call_changes_the_bytes']}. " for entry in loud), "",
            "## What each accept point rests on", "",
            "**B-305** - 'INTERFACES 5.6; on the tier 1 route rows: result board, report.md, run.json, CSVs, before/after PNG; exit codes as "
            "specified; the input is never written (hash checked)':", "",
            f"- the files and keys of the run folder: MEASURED on `{row_id}` on the candidate's run.py ({candidate.get('points')} points, "
            f"{candidate.get('failed')} failed); BY REFERENCE on the eight other rows (the added call is nothing there - (c) - so my stamp's "
            f"324 points of the look after M1 and today's {tree.get('points')} of {tree.get('points')} on the baseline's folders stand); run.json "
            "gets ONE NEW KEY, `added_on_load`, on an input where KiCad added ids - 5.6 lists what the stage adds 'among others' and does not "
            "name it yet (told to the coordinator at the first round, who writes it in with the move);",
            f"- the exit codes: no hunk decides one (read); MEASURED on `{row_id}`: exit {(candidate.get('exit_codes') or {}).get(row_id)} with open "
            "connections and a valid result, as the baseline; exit codes 2, 3 and 4 and --time-limit were NOT measured again (none of their "
            "code is in a hunk);",
            "- the input is never written: MEASURED in (c) on eleven inputs (every file of the input copy hashed before and after the call; "
            "the judge's fill hashed too), in (f) on the boards there (both projects hashed before and after) and on the row (the runner "
            "hashes the input copy against the frozen files after the row: none touched); the call writes the stage's own scratch copy only;",
            "- its test file `pcbx/tests/test_route_run.py` has the stamped bytes and is green in the candidate ((b)).", "",
            "**B-313** - the cures (a) to (e) each with a test; 'the nine tier 1 route rows - no row with more open connections than before, "
            "the judge ok on all'; 'in the tree only with its tests green':", "",
            "- power.py, critical.py, core.py and both test files have the stamped bytes in the candidate; in run.py no hunk lies in a "
            "function of a cure ((a), read; `_mend`'s line of cure (d) is untouched: the names are unchanged as code);",
            "- the cures' tests: MEASURED in the candidate - test_route_critical and test_route_run green, quick; CHECKER-V2's own six cases "
            "and the cures' tests named one by one MET on the candidate ((b)); I have no cases of my own for the cures, as at the last stamp;",
            f"- its rows: BY REFERENCE on eight tier 1 route rows, h743_fc.route and public_motormonster.route (the added call is nothing on "
            f"their inputs - (c)); MEASURED on `{row_id}`: {open_now} open on the candidate's run.py, {open_then} in the baseline, the judge "
            f"ok; against the baseline's board: {against_the_baseline}.", "",
            "## Not measured", "",
            "- B-333 itself (the same bytes twice, its own tests, its pairs, the place rows tree beside copy): CHECKER-V2's stamp.",
            "- A pair of this row, the tree beside the candidate under one load: the row ran alone, beside the load the table names.",
            f"- The {sum(int(entry.get('skipped') or 0) for entry in found_suites.get('suites') or [])} slow tests the quick mode skips; "
            "h743_fc.route and public_motormonster.route as rows (not at the last stamp either).",
            "- `pcbx all` as a row: (f) asks the call as the placed-first branch asks it, on real placed boards, but no place row and no "
            "`pcbx all` was run by me on this copy. What BUILDER-A reads from the code and says in its `done` - under `pcbx all` on an "
            "OLD-FORMAT input KiCad's random uuids arise one stage earlier, in the place stage's own save, so B-333 does not mend that "
            "case - is not measured here either; no bench row is such a case (the coordinator's word whether it becomes a task).",
            "- The copy's five plugin files are the tree's of before B-603: nothing of the plugin was looked at in this copy.", "",
            f"**Both looks: {'every measurement holds - PASS for B-305 and for B-313 on the candidate' if everything else 'NOT ALL HOLD - see above'}.**", "",
            f"Made {time.strftime('%Y-%m-%dT%H:%M:%S')} by `.venv\\Scripts\\python.exe -B bench\\verify\\b333b_looks.py report`."]
    REPORT.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {REPORT.relative_to(ROOT).as_posix()} ({len(out)} lines; sha256 {first.sha(REPORT)[:12]})")
    print(f"the copy as asked: {found_diff.get('as_expected')}; suites: {suites_ok}; the call: {noop_ok}; the row: {row_ok}; the tree's points: "
          f"{tree.get('ok')}; the placed boards: {placed_ok}; the four jobs exit 0: {jobs_ok}; one run.py in every part: {one_copy}; "
          f"EVERYTHING HOLDS: {everything}")
    return 0 if everything else 1


def main() -> int:
    arguments = sys.argv[1:]
    if arguments[:1] == ["placed-child"]:
        return placed_child(*arguments[1:5])
    if arguments[:1] == ["placed"]:
        return placed()
    if arguments[:1] == ["report"]:
        return report()
    if arguments[:1] == ["run"] and len(arguments) >= 2 and arguments[1] in ("diff", "suites", "noop", "row", "points"):
        if arguments[1] == "points":
            return first.points(arguments[2] if len(arguments) > 2 else "both")
        return {"diff": diff, "suites": first.suites, "noop": first.noop, "row": first.row}[arguments[1]]()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
