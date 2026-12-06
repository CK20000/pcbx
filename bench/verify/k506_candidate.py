"""K-506 (before M2) - CHECKER-B: the M2 candidate tmp/builder-c/engine_m2_B (layer B = B-510 + B-512 + B-506R).

    python bench/verify/k506_candidate.py files     the candidate's pcbx/ against the tree's, file by file (reads only)
    python bench/verify/k506_candidate.py merge     the merge check: where each changed file comes from; for the two
                                                    merged files every changed function and every changed line comes
                                                    from one of the two copies, and my own three-way merge gives the
                                                    candidate's bytes -> tmp/checker-b/k506/merge.json
    python bench/verify/k506_candidate.py run       the six tier 1 place rows as ONE run of the benchmark runner
                                                    (`m2_tier1_place`), whose snapshot is the tree's with the
                                                    candidate's changed files laid over it - one state; a plain job
    python bench/verify/k506_candidate.py suites    the candidate's place suites, quick, in the candidate

Nothing is written into the builder's folders or into the tree.
"""
from __future__ import annotations

import argparse
import collections
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from bench import run_benchmark as runner                      # noqa: E402
import m1_looks as looks                                       # noqa: E402  (code_of: functions compared as code)

WORK = ROOT / "tmp" / "checker-b" / "k506"
CANDIDATE = ROOT / "tmp" / "builder-c" / "engine_m2_B"
LAYER_A = ROOT / "tmp" / "builder-c" / "engine_b512"           # B-510 + B-512
B506R = ROOT / "tmp" / "builder-c" / "engine_b506r_tree"       # B-506R
RUN_ID = "m2_tier1_place"
LABEL = "M2 candidate (layer B = B-510 + B-512 + B-506R): the six tier 1 place rows - nothing tried, kept L-722 L-725 L-734"
# what layer B changes against the tree (tmp/builder-c/m2/files.json): two files merged, two taken as B-506R has them
MERGED = ("pcbx/place/run.py", "pcbx/tests/test_place_prejudge.py")
TAKEN = ("pcbx/place/thermal.py", "pcbx/tests/test_place_thermal.py")
EXPECTED = tuple(sorted(MERGED + TAKEN))
TASK = "K-506"
SOURCES = {name: B506R / name for name in TAKEN}              # where each file that is taken whole comes from
# M3's candidate (layer C, BUILDER-C 2026-12-04 01:11): the tree of M2 + four files replaced whole, nothing merged.
# `--m3 TASK` makes every command below work on it (its scratch: tmp/checker-b/m3_candidate; its run: m3_tier1_place).
M3 = {
    "work": ROOT / "tmp" / "checker-b" / "m3_candidate",
    "candidate": ROOT / "tmp" / "builder-c" / "engine_m3",
    "run_id": "m3_tier1_place",
    "label": "M3 candidate (layer C = the tree of M2 + B-500R + the repaired test_place_planes.py): the six tier 1 place rows - "
             "nothing tried, kept L-722 L-725 L-734",
    "sources": {
        "pcbx/place/thermal.py": ROOT / "tmp" / "builder-b" / "engine_tree17_b500r" / "pcbx" / "place" / "thermal.py",
        "pcbx/place/legal.py": ROOT / "tmp" / "builder-b" / "engine_tree17_b500r" / "pcbx" / "place" / "legal.py",
        "pcbx/tests/test_place_thermal.py": ROOT / "tmp" / "builder-b" / "engine_tree17_b500r" / "pcbx" / "tests" / "test_place_thermal.py",
        "pcbx/tests/test_place_planes.py": ROOT / "tmp" / "builder-c" / "m2" / "planes_repair" / "test_place_planes.py",
    },
}


def use_m3(task: str, run_id: str = "", b500r: str = "") -> None:
    """`run_id`, `b500r`: a second run on a layer C that was built again - its own run folder, and the copy B-500R's
    three files come from now (D-345 of 2026-12-04 01:31 gave legal.py and test_place_thermal.py new bytes)."""
    global WORK, CANDIDATE, RUN_ID, LABEL, MERGED, TAKEN, EXPECTED, SOURCES, TASK
    WORK, CANDIDATE, RUN_ID, LABEL = M3["work"], M3["candidate"], M3["run_id"], M3["label"]
    MERGED, SOURCES = (), dict(M3["sources"])
    if b500r:
        copy = (ROOT / b500r).resolve()
        for name in list(SOURCES):
            if "planes" not in name:
                SOURCES[name] = copy / name
    if run_id:
        RUN_ID = run_id
        WORK = M3["work"].with_name(M3["work"].name + "_" + run_id)
        LABEL = LABEL.replace("B-500R", "B-500R (the bytes of D-345)")
    TAKEN = tuple(SOURCES)
    EXPECTED = tuple(sorted(TAKEN))
    TASK = task
SUITES = ("pcbx.tests.test_place_prejudge", "pcbx.tests.test_place_thermal", "pcbx.tests.test_place_loop", "pcbx.tests.test_place_model",
          "pcbx.tests.test_placer")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def stamp() -> str:
    return time.strftime("%H:%M:%S")


def files_under(folder: Path) -> Dict[str, str]:
    """{path below the folder's parent: sha256} of every file of a pcbx/ folder. Left out: bytecode and `_runs` (what
    the suites of a chat wrote while they ran - no file of the engine; the runner's snapshot leaves both out too)."""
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


def files() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    listing = compare()
    (WORK / "files.json").write_text(json.dumps(listing, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{stamp()} the candidate's pcbx/: {listing['files_of_the_candidate']} files, the tree's: {listing['files_of_the_tree']}; the same "
          f"bytes: {listing['the_same']}; different: {listing['different']}; only in the candidate: {listing['only_in_the_candidate']}; "
          f"only in the tree: {len(listing['only_in_the_tree'])} {listing['only_in_the_tree'][:6]}")
    print(f"{stamp()} {listing['hashes']}")
    ok = tuple(listing["different"]) == EXPECTED and not listing["only_in_the_candidate"]
    print(f"{stamp()} the candidate differs from the tree in exactly the {len(EXPECTED)} files of its layer, and has no file the tree has not: {ok}")
    return 0 if ok else 1


# ------------------------------------------------------------------------------------------------ the merge check
def line_changes(old: List[str], new: List[str]):
    """(lines taken out, lines put in) between two versions, as multisets of their text."""
    out, put = collections.Counter(), collections.Counter()
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes():
        if tag != "equal":
            out.update(old[i1:i2])
            put.update(new[j1:j2])
    return out, put


def merged_by_git(first: Path, base: Path, second: Path) -> dict:
    """`git merge-file -p` on copies of the three files: my own run of the three-way merge."""
    with tempfile.TemporaryDirectory(dir=str(WORK)) as scratch:
        copies = []
        for index, source in enumerate((first, base, second)):
            target = Path(scratch) / f"{index}_{source.name}"
            shutil.copyfile(source, target)
            copies.append(str(target))
        try:
            done = subprocess.run(["git", "merge-file", "-p", "--diff3"] + copies, capture_output=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            return {"ran": False, "why": f"{type(error).__name__}: {error}"}
        return {"ran": True, "conflicts": done.returncode, "sha": hashlib.sha256(done.stdout).hexdigest()[:12],
                "stderr": done.stderr.decode("utf-8", "replace")[:200]}


def merge() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    listing = compare()
    result = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": listing, "merged": {}, "taken": {}, "checks": []}

    def check(what: str, ok, got=None) -> None:
        result["checks"].append({"check": what, "ok": bool(ok), "got": got})
        print(f"  {'ok  ' if ok else 'FAIL'} {what}" + ("" if got is None else f" [{str(got)[:300]}]"), flush=True)

    check(f"the candidate's pcbx/ differs from the tree's in exactly the {len(EXPECTED)} files of the layer "
          f"({len(MERGED)} merged, {len(TAKEN)} taken whole) and has no file the tree has not",
          tuple(listing["different"]) == EXPECTED and not listing["only_in_the_candidate"],
          {"different": listing["different"], "the_same": listing["the_same"], "of": listing["files_of_the_candidate"],
           "only_in_the_tree": len(listing["only_in_the_tree"])})
    for name in TAKEN:
        source = SOURCES[name]
        entry = {"candidate": sha(CANDIDATE / name)[:12], "source": sha(source)[:12], "source_file": source.relative_to(ROOT).as_posix(),
                 "tree": sha(ROOT / name)[:12]}
        if TASK == "K-506":                                    # layer B: the file is B-506R's, and layer A must not have touched it
            entry.update(b506r=entry["source"], layer_a=sha(LAYER_A / name)[:12])
        result["taken"][name] = entry
        check(f"{name}: the candidate's file is its source's byte for byte ({entry['source_file']})"
              + (", and layer A (B-510 + B-512) does not touch it" if TASK == "K-506" else ""),
              entry["candidate"] == entry["source"] != entry["tree"] and (TASK != "K-506" or entry["layer_a"] == entry["tree"]), entry)
    for name in MERGED:
        tree, first, second, merged = (base / name for base in (ROOT, LAYER_A, B506R, CANDIDATE))
        entry = {"candidate": sha(merged)[:12], "layer_a": sha(first)[:12], "b506r": sha(second)[:12], "tree": sha(tree)[:12]}
        texts = {key: path.read_text(encoding="utf-8") for key, path in (("tree", tree), ("a", first), ("r", second), ("m", merged))}
        lines = {key: text.splitlines() for key, text in texts.items()}
        # (1) function by function, compared as code: every function of the candidate is the tree's, layer A's or B-506R's
        code = {key: looks.code_of(text) for key, text in texts.items()}
        from_a = sorted(key for key in code["m"] if code["m"][key] != code["tree"].get(key) and code["m"][key] == code["a"].get(key)
                        and code["r"].get(key) == code["tree"].get(key))
        from_r = sorted(key for key in code["m"] if code["m"][key] != code["tree"].get(key) and code["m"][key] == code["r"].get(key)
                        and code["a"].get(key) == code["tree"].get(key))
        both = sorted(key for key in code["m"] if code["m"][key] != code["tree"].get(key) and key not in from_a and key not in from_r)
        gone = sorted(set(code["tree"]) - set(code["m"]))
        entry.update(functions=len(code["m"]), as_the_tree=sum(1 for key in code["m"] if code["m"][key] == code["tree"].get(key)),
                     from_layer_a=from_a, from_b506r=from_r, changed_by_both_or_neither=both, gone=gone)
        nested = [key for key in both if any(inner != key and inner.startswith(key + ".") and (inner in from_a or inner in from_r or inner in both)
                                             for inner in code["m"])]
        # a class or an outer function differs when one inside it does: what is left are the names BOTH copies changed
        entry["changed_by_both"] = [key for key in both if code["a"].get(key) != code["tree"].get(key) and code["r"].get(key) != code["tree"].get(key)]
        entry["changed_by_neither"] = [key for key in both if code["a"].get(key) == code["tree"].get(key) and code["r"].get(key) == code["tree"].get(key)]
        entry["holds_changed_names"] = nested
        check(f"{name}: no function of the candidate differs from the tree where NEITHER copy changed it",
              not entry["changed_by_neither"], entry["changed_by_neither"])
        # (2) line by line: what the candidate takes out of / puts into the tree's file is what the two copies do, together
        out_m, put_m = line_changes(lines["tree"], lines["m"])
        out_a, put_a = line_changes(lines["tree"], lines["a"])
        out_r, put_r = line_changes(lines["tree"], lines["r"])
        entry["lines"] = {"candidate": [sum(put_m.values()), sum(out_m.values())], "layer_a": [sum(put_a.values()), sum(out_a.values())],
                          "b506r": [sum(put_r.values()), sum(out_r.values())]}
        more_put, less_put = put_m - (put_a + put_r), (put_a + put_r) - put_m
        more_out, less_out = out_m - (out_a + out_r), (out_a + out_r) - out_m
        entry["lines_not_explained"] = {"put_in_by_neither": sum(more_put.values()), "put_in_by_a_copy_and_missing": sum(less_put.values()),
                                        "taken_out_by_neither": sum(more_out.values()), "taken_out_by_a_copy_and_still_there": sum(less_out.values()),
                                        "examples": [text[:90] for text in list(more_put)[:3] + list(less_put)[:3]]}
        check(f"{name}: line by line, what the candidate puts in and takes out against the tree is what layer A and B-506R put in and take "
              "out - nothing more, nothing less", not (more_put or less_put or more_out or less_out),
              {"lines +/-": entry["lines"], "not explained": entry["lines_not_explained"]})
        # (3) what the candidate adds to each copy is what the OTHER copy adds to the tree
        out_ma, put_ma = line_changes(lines["a"], lines["m"])
        out_mr, put_mr = line_changes(lines["r"], lines["m"])
        check(f"{name}: against layer A the candidate changes exactly what B-506R changes against the tree, and the other way round",
              (out_ma, put_ma) == (out_r, put_r) and (out_mr, put_mr) == (out_a, put_a),
              {"candidate against A": [sum(put_ma.values()), sum(out_ma.values())], "B-506R against the tree": [sum(put_r.values()), sum(out_r.values())],
               "candidate against B-506R": [sum(put_mr.values()), sum(out_mr.values())], "A against the tree": [sum(put_a.values()), sum(out_a.values())]})
        # (4) my own three-way merge, both orders
        one, other = merged_by_git(first, tree, second), merged_by_git(second, tree, first)
        entry["git_merge_file"] = {"a_tree_r": one, "r_tree_a": other}
        check(f"{name}: my own `git merge-file` of layer A's and B-506R's file over the tree's gives the candidate's bytes, without a "
              "conflict, in either order", one.get("ran") and other.get("ran") and one.get("conflicts") == 0 == other.get("conflicts")
              and one.get("sha") == entry["candidate"] == other.get("sha"), {"a, tree, r": one, "r, tree, a": other, "candidate": entry["candidate"]})
        result["merged"][name] = entry
        print(f"{stamp()} {name}: {entry['functions']} functions - {entry['as_the_tree']} as the tree, {len(from_a)} from layer A, {len(from_r)} from "
              f"B-506R, changed by both {entry['changed_by_both']}", flush=True)
    result["ok"] = all(entry["ok"] for entry in result["checks"])
    (WORK / "merge.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")
    print(f"{stamp()} written: {(WORK / 'merge.json').relative_to(ROOT).as_posix()}; {sum(1 for entry in result['checks'] if entry['ok'])} of "
          f"{len(result['checks'])} checks")
    return 0 if result["ok"] else 1


# ------------------------------------------------------------------------------------------------ the rows
def run() -> int:
    """ONE run of the benchmark runner on the candidate: its snapshot is the tree's (the runner's own copy) with the
    candidate's changed files laid over it. bench/run_benchmark.py is not changed: two of its functions are wrapped
    for this one process."""
    WORK.mkdir(parents=True, exist_ok=True)
    listing = compare()
    if tuple(listing["different"]) != EXPECTED or listing["only_in_the_candidate"]:
        print(f"NOT STARTED: the candidate is not the tree + the four files of layer B: {listing['different']} {listing['only_in_the_candidate']}")
        return 3
    laid = [name for name in listing["different"] if not any(part == "tests" for part in Path(name).parts)]   # a snapshot holds no tests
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
        candidate_before = {name: sha(CANDIDATE / name) for name in listing["different"]}
        made = real_make(target, env, final)
        tree_after = runner.fingerprint_parts()
        candidate_after = {name: sha(CANDIDATE / name) for name in listing["different"]}
        # the runner calls a snapshot stable when it is the tree; this one is the tree + the candidate's files: stable
        # when neither moved while it was made
        made["stable"] = candidate_before == candidate_after and all(tree_before[part] == tree_after[part] for part in ("engine", "judge", "knowledge"))
        made["candidate"] = {"root": CANDIDATE.relative_to(ROOT).as_posix(), "laid_over_the_trees_snapshot": {name: candidate_after[name][:12] for name in laid},
                             "not_in_a_snapshot": sorted(set(listing["different"]) - set(laid))}
        return made

    runner.copy_snapshot, runner.make_snapshot = copy_snapshot, make_snapshot
    runner.SNAPSHOT_COPIES = 1                                  # the snapshot is never the tree: one copy, judged above
    rows = ",".join(row["id"] for row in runner.Bench().select(stage="place", tier=1))
    print(f"{stamp()} run {RUN_ID} on the candidate {CANDIDATE.relative_to(ROOT).as_posix()}: rows {rows}; laid over the tree's snapshot: {laid}", flush=True)
    return runner.main(["run", "--label", LABEL, "--run-id", RUN_ID, "--rows", rows, "--jobs", "1", "--task", TASK])


# ------------------------------------------------------------------------------------------------ the suites
def suites() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    env = {key: value for key, value in os.environ.items() if key != "PCBX_TRY"}
    env.update(PCBX_QUICK="1", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    result = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "candidate": CANDIDATE.relative_to(ROOT).as_posix(), "suites": []}
    before = {name: sha(CANDIDATE / name)[:12] for name in EXPECTED}
    for module in SUITES:
        if not (CANDIDATE / (module.replace(".", "/") + ".py")).is_file():
            result["suites"].append({"module": module, "ok": False, "last_line": "NOT IN THE CANDIDATE"})
            continue
        print(f"{stamp()} --- {module} (PCBX_QUICK=1) in the candidate", flush=True)
        started = time.time()
        done = subprocess.run([sys.executable, "-m", "unittest", "-v", module], cwd=str(CANDIDATE), env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        text = (done.stdout or "") + (done.stderr or "")
        (WORK / f"{module.rsplit('.', 1)[-1]}.txt").write_text(text, encoding="utf-8", newline="\n")
        ran = re.search(r"^Ran (\d+) tests? in ([0-9.]+)s", text, re.M)
        last = [line for line in text.strip().splitlines() if line.strip()][-1:] or [""]
        skipped = re.search(r"skipped=(\d+)", last[0])
        entry = {"module": module, "exit": done.returncode, "ran": int(ran.group(1)) if ran else None, "last_line": last[0],
                 "ok": done.returncode == 0 and last[0].startswith("OK"), "skipped": int(skipped.group(1)) if skipped else 0,
                 "not_ok": re.findall(r"^(?:FAIL|ERROR): (.*)$", text, re.M)[:12], "seconds": round(time.time() - started, 1)}
        result["suites"].append(entry)
        result["files"] = before
        result["the_candidate_stood_still"] = before == {name: sha(CANDIDATE / name)[:12] for name in EXPECTED}
        (WORK / "suites.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"{stamp()} {module}: exit {entry['exit']}, ran {entry['ran']}, {entry['last_line']}, {entry['seconds']:.0f} s"
              + ("" if entry["ok"] else f"  NOT GREEN: {entry['not_ok']}"), flush=True)
    bad = [entry["module"] for entry in result["suites"] if not entry["ok"]]
    print(f"{stamp()} written: tmp/checker-b/k506/suites.json; not green: {bad or 'none'}", flush=True)
    return 1 if bad or not result.get("the_candidate_stood_still") else 0


# ------------------------------------------------------------------------------------------------ the builder's suites, read
# BUILDER-C's jobs on layer B (its line of 2026-12-04 00:27; the coordinator's ruling of 00:33, D-334: a builder may make
# the run, the checker reads it) and its job of the tree's own test_place_planes
BUILDERS_JOBS = ("job_m2b_prejudge_1_20261203-234450", "job_m2b_thermal_quick_1_20261203-234603", "job_m2b_placer_quick_1_20261203-234706",
                 "job_m2b_loop_quick_1_20261203-235246", "job_m2b_model_quick_1_20261203-235831", "job_m2b_model_quick_2_20261204-000011",
                 "B-335_m2b_rest_1_20261204-000244", "B-335_m2b_placer_all_1_20261204-001039", "job_tree_planes_full_1_20261204-000948")


def read_suites() -> int:
    """Reads only: for each of the builder's jobs its END line, how it ended, the test counts in its log - and that the
    four files of the layer are today what they were when it ran."""
    WORK.mkdir(parents=True, exist_ok=True)
    jobs_dir = ROOT / "tmp" / "builder-c" / "jobs"
    said = (json.loads((ROOT / "tmp" / "builder-c" / "m2" / "files.json").read_text(encoding="utf-8")).get("layers") or {}).get("B", {}).get("files", {})
    layer = {name: {"sha": sha(CANDIDATE / name)[:12], "as_the_builder_named_it": sha(CANDIDATE / name)[:12] == (said.get(name) or {}).get("sha"),
                    "written": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime((CANDIDATE / name).stat().st_mtime))} for name in EXPECTED}
    newest = max(entry["written"] for entry in layer.values())
    result = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "layer": layer, "newest_file_of_the_layer": newest, "jobs": []}
    print(f"{stamp()} the four files of the layer: {layer}", flush=True)
    for job_id in BUILDERS_JOBS:
        folder = jobs_dir / job_id
        try:
            job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            job = {}
        try:
            last = (folder / "log.txt").read_text(encoding="utf-8", errors="replace").splitlines()[-1]
            end = json.loads(last[4:]) if last.startswith("END ") else {}
        except (OSError, IndexError, ValueError):
            end = {}
        log = ROOT / str(job.get("log") or "")
        text = log.read_text(encoding="utf-8", errors="replace") if job.get("log") and log.is_file() else ""
        sections, current = [], None
        for line in text.splitlines():
            head = re.match(r"^===== \S+\s+(\S+)(.*)$", line)
            if head:
                current = {"module": head.group(1), "how": head.group(2).strip(), "not_ok": []}
                sections.append(current)
                continue
            if current is None and (line.startswith("Ran ") or re.match(r"^(FAIL|ERROR): ", line)):
                current = {"module": " ".join(str(word) for word in (job.get("command") or [])[-3:]), "how": "", "not_ok": []}
                sections.append(current)
            if current is None:
                continue
            ran = re.match(r"^Ran (\d+) tests? in ([0-9.]+)s", line)
            if ran:
                current["ran"], current["test_seconds"] = int(ran.group(1)), float(ran.group(2))
            elif re.match(r"^(OK|FAILED)", line) and "ran" in current and "result" not in current:
                current["result"] = line.strip()
            elif re.match(r"^(FAIL|ERROR): ", line):
                current["not_ok"].append(line.split(" (")[0])
        entry = {"job": job_id, "started": job.get("started"), "ended": job.get("ended"), "why": job.get("why"), "exit": job.get("exit_code"),
                 "end_line": bool(end), "end_line_exit": end.get("exit"), "seconds": job.get("seconds"), "peak_mb": job.get("peak_mb"),
                 "tree": job.get("tree"), "command": " ".join(str(word) for word in (job.get("command") or []))[-150:],
                 "started_after_the_layers_last_write": bool(job.get("started")) and str(job.get("started")) > newest, "sections": sections}
        result["jobs"].append(entry)
        print(f"{stamp()} {job_id}: {entry['why']}, exit {entry['exit']} (END line: {entry['end_line']}, exit {entry['end_line_exit']}), "
              f"{entry['seconds']} s, tree {entry['tree']}, after the layer's last write: {entry['started_after_the_layers_last_write']}", flush=True)
        for section in sections:
            print(f"      {section['module']} {section['how']}: ran {section.get('ran')}, {section.get('result')}"
                  + (f"; not ok: {section['not_ok']}" if section["not_ok"] else ""), flush=True)
    (WORK / "builder_suites.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{stamp()} written: tmp/checker-b/k506/builder_suites.json")
    return 0


# ------------------------------------------------------------------------------------------------ the report
def end_of(name: str) -> dict:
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


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def report() -> int:
    merged, suites_read = read_json(WORK / "merge.json") or {}, read_json(WORK / "builder_suites.json") or {}
    after = read_json(WORK / "after_m2.json")
    table = ROOT / "tmp" / "checker-b" / "m2_tier1_place.md"
    rows_job, merge_job = end_of("m2_tier1_place"), end_of("k506_merge")
    listing = merged.get("files") or {}
    out = ["# K-506 - before M2: the candidate (layer B = B-510 + B-512 + B-506R), its merge check and the six tier 1 place rows - CHECKER-B", "",
           f"The candidate: `{CANDIDATE.relative_to(ROOT).as_posix()}`, assembled by BUILDER-C (its list tmp/builder-c/m2/files.json). It holds "
           f"{listing.get('files_of_the_candidate')} files of pcbx/ (the tree: {listing.get('files_of_the_tree')}; what the candidate has not - "
           "pcbx/ext and the like - stays the tree's at the move).", "",
           "## My jobs", "", "| Job | Exit | Seconds | What |", "|---|---|---|---|",
           f"| `{rows_job.get('folder', 'NO END LINE YET')}` | {rows_job.get('exit')} | {rows_job.get('seconds')} | the run `{RUN_ID}`: the six tier 1 "
           "place rows, one at a time, on ONE state (`--tree` the candidate; it names the tasks whose second looks rest on it) |",
           f"| `{merge_job.get('folder', 'NO END LINE YET')}` | {merge_job.get('exit')} | {merge_job.get('seconds')} | the merge check |", "",
           "## (1) The merge check", "",
           "| File | The tree | Layer A (`engine_b512`: B-510 + B-512) | B-506R (`engine_b506r_tree`) | The candidate | How it got there |", "|---|---|---|---|---|---|"]
    for name, entry in (merged.get("merged") or {}).items():
        out.append(f"| `{name}` | {entry['tree']} | {entry['layer_a']} | {entry['b506r']} | {entry['candidate']} | merged: the tree's file as the base |")
    for name, entry in (merged.get("taken") or {}).items():
        out.append(f"| `{name}` | {entry['tree']} | {entry['layer_a']} (the tree's) | {entry['b506r']} | {entry['candidate']} | B-506R's file as it is |")
    out += ["", f"{sum(1 for check in merged.get('checks', []) if check['ok'])} of {len(merged.get('checks', []))} checks hold:", ""]
    for check in merged.get("checks", []):
        got = "" if check.get("got") in (None, "", [], {}) else f" - got `{str(check['got'])[:330].replace('|', '/').replace('`', chr(39))}`"
        out.append(f"- {'ok' if check['ok'] else '**FAIL**'}: {check['check']}{got}")
    for name, entry in (merged.get("merged") or {}).items():
        out += ["", f"`{name}`, function by function (compared as code, docstrings and comments left out): {entry['functions']} functions and "
                f"classes - {entry['as_the_tree']} as the tree has them, {len(entry['from_layer_a'])} as layer A has them "
                f"({', '.join(entry['from_layer_a'][:14])}{' ...' if len(entry['from_layer_a']) > 14 else ''}), {len(entry['from_b506r'])} as B-506R has "
                f"them ({', '.join(entry['from_b506r'])}); changed by BOTH copies: {', '.join(entry['changed_by_both']) or 'none'} - there the line "
                f"checks decide; changed by neither: {entry['changed_by_neither'] or 'none'}. Lines against the tree (+ / -): the candidate "
                f"{entry['lines']['candidate']}, layer A {entry['lines']['layer_a']}, B-506R {entry['lines']['b506r']}."]
    out += ["", "How it was measured: four ways that do not share a tool - (a) every file of the candidate's pcbx/ hashed against the "
            "tree's; (b) each function of a merged file compared as code (Python's ast) with the tree's, layer A's and B-506R's; (c) the lines "
            "the candidate takes out of and puts into the tree's file as multisets against what the two copies take out and put in, and "
            "the candidate against each copy; (d) my own `git merge-file` of the three files, in both orders, against the candidate's "
            "bytes. Repeat: `python bench/verify/k506_candidate.py merge`.", "",
            "### 'The candidate's quick suites green': BUILDER-C's jobs on layer B, READ (the coordinator's ruling of 00:33)", ""]
    layer = suites_read.get("layer") or {}
    out += [f"The four files of the layer today: {{{', '.join(name + ': ' + entry['sha'] for name, entry in layer.items())}}} - each as the builder "
            f"named it: {all(entry.get('as_the_builder_named_it') for entry in layer.values())}; last written "
            f"{suites_read.get('newest_file_of_the_layer')}; every job below started after that.", "",
            "| Job of BUILDER-C | Its tree | How it ended | Exit (its END line) | Seconds | Test file | Ran | Result |", "|---|---|---|---|---|---|---|---|"]
    for job in suites_read.get("jobs", []):
        sections = [section for section in job["sections"] if section.get("ran") is not None] or [{}]
        for index, section in enumerate(sections):
            module = str(section.get("module", "")).replace("tmp\\builder-c\\next\\run_in_engine.py test ", "").replace("test ", "")
            out.append(f"| {'`' + job['job'] + '`' if index == 0 else ''} | {job['tree'] if index == 0 else ''} | {job['why'] if index == 0 else ''} | "
                       f"{str(job['exit']) + ' (' + str(job['end_line_exit']) + ')' if index == 0 else ''} | {job['seconds'] if index == 0 else ''} | "
                       f"`{module}` {section.get('how', '')} | {section.get('ran')} | {section.get('result')}"
                       + (f": {'; '.join(section['not_ok'])}" if section.get("not_ok") else "") + " |")
    out += ["", "- Read as green: test_place_prejudge 40, test_place_thermal 27 (4 skipped), test_placer 56 (7 skipped), test_place_loop 31 (2 "
            "skipped), test_place_model 44 (2 skipped; its second job), test_blocks 12, test_place_measure 13, test_congestion 13, "
            "test_place_candidates 24, TestPcbxAll 4 (`pcbx all` end to end).",
            "- NAMED: the FIRST job of test_place_model ended exit 1 - three tests found `no board file` under the copy itself "
            "(`engine_m2_B/boards/...`: the copy holds no boards); the job after it, on the tree's data, is the green one. No file of the "
            "layer was written between the two.",
            "- NAMED: test_place_planes has 3 failures in the candidate (`test_the_candidates_of_the_module_keep_off_the_planes_and_some_"
            "are_off_the_grid`, `test_nothing_changes_while_the_switch_is_off`, `test_nothing_is_protected_while_the_switch_is_off`) - the "
            "same three in the builder's job on its copy of the tree (`engine_step2`); planes.py and the test file are the tree's bytes in "
            "the candidate (they are not among the four files). Not layer B's doing; the builder holds a repair of the test file for M3.",
            "- NOT MEASURED BY ME: none of these suites was run by me (one heavy job of mine at a time, and it was the rows).", "",
            "## (2) The six tier 1 place rows on the candidate", ""]
    if table.is_file():
        text = table.read_text(encoding="utf-8").splitlines()
        out += text[2:]
    else:
        out += ["NOT YET: the table tmp/checker-b/m2_tier1_place.md is not written."]
    out += ["", "## (3) After M2: are the tree's files the candidate's?", ""]
    if after:
        out += [f"Measured {after.get('time')}: {after.get('sentence')}"]
    else:
        out += ["NOT YET: M2 has not moved. After the move `python bench/verify/k506_candidate.py after` compares the tree with the candidate "
                "file by file and the tree's engine hash with the one the rows ran in."]
    out += ["", f"Made {time.strftime('%Y-%m-%dT%H:%M:%S')} by `python bench/verify/k506_candidate.py report`."]
    target = ROOT / "results" / "verify" / "K-506.md"
    target.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"written: results/verify/K-506.md ({len(out)} lines; sha256 {sha(target)[:12]})")
    return 0


def report_m3() -> int:
    """results/verify/K-507.md: M3's candidate - the two files checks, the two runs of the six rows, what was read."""
    first_work, second_work = M3["work"], M3["work"].with_name(M3["work"].name + "_m3b_tier1_place")
    checks = {"first": read_json(first_work / "merge.json") or {}, "second": read_json(second_work / "merge.json") or {}}
    after_m3 = read_json(second_work / "after_m2.json")
    jobs = [("k507_files", "the files check on layer C with B-500R's bytes of 01:10"),
            ("m3_tier1_place", "the six tier 1 place rows on that layer: run `m3_tier1_place`"),
            ("k507_files2", "the files check again, on layer C with B-500R's bytes of D-345 (01:52)"),
            ("m3b_tier1_place", "the six rows again on that layer: run `m3b_tier1_place`"),
            ("k507_after", "after M3: the tree against the candidate and against the second run's state")]
    out = ["# K-507 - before M3: the candidate (layer C = the tree of M2 + B-500R + the repaired test_place_planes.py), its files check and "
           "the six tier 1 place rows - CHECKER-B", "",
           "The candidate `tmp/builder-c/engine_m3` was built twice: with B-500R's bytes of 01:10 and, after the coordinator's ruling D-345 "
           "(01:31: the exact count of thermal spokes only for the place where the part stands), with its bytes of 01:52 from "
           "`tmp/builder-b/engine_tree18_b500r`. Both were measured; the second is what moves.", "",
           "## My jobs", "", "| Job | Exit | Seconds | What |", "|---|---|---|---|"]
    for name, what in jobs:
        end = end_of(name)
        out.append(f"| `{end.get('folder', 'not run yet')}` | {end.get('exit', '-')} | {end.get('seconds', '-')} | {what} |")
    out += ["", "## (1) The files check", ""]
    for label, data in (("The bytes of 01:10", checks["first"]), ("The bytes of D-345", checks["second"])):
        out += [f"**{label}** - {sum(1 for check in data.get('checks', []) if check['ok'])} of {len(data.get('checks', []))} checks hold:", "",
                "| File | The tree | The candidate | Its source |", "|---|---|---|---|"]
        out += [f"| `{name}` | {entry['tree']} | {entry['candidate']} | `{entry['source_file']}` {entry['source']} |"
                for name, entry in (data.get("taken") or {}).items()]
        listing = data.get("files") or {}
        out += ["", f"The candidate's pcbx/: {listing.get('files_of_the_candidate')} files, {listing.get('the_same')} the tree's bytes, different: "
                f"{', '.join(listing.get('different') or [])}; only in the candidate: {listing.get('only_in_the_candidate') or 'none'}. Nothing is "
                "merged: each of the four replaces the tree's file whole.", ""]
    out += ["What D-345 changed in `pcbx/place/legal.py`, read (3cd21b0d943a -> dee0432803a8, +38 -11 in 8 hunks; code in `_run`, `_test_thermal` "
            "and one constant): `_run` names the place where the part stands only when the question is asked without room (margin <= 0), on the "
            "part's own side and in its own rotation; `_test_thermal` asks pcbx.place.thermal for the exact count for that ONE place (x and y "
            "within 1e-9 mm) and asks every other place - alone or in a field - with the call the tree makes today. Against the bytes of "
            "01:10 the exact count is asked in fewer places, never in one more.", "",
            "## (2) The six tier 1 place rows, each against the tree of now (`m2_tier1_place`)", ""]
    for run_id, label in (("m3_tier1_place", "The bytes of 01:10 (each row against m2_tier1_place, the tree after M2)"),
                          ("m3b_tier1_place", "The bytes of D-345 (each row against m3_tier1_place, whose boards are m2_tier1_place's)")):
        table = ROOT / "tmp" / "checker-b" / f"{run_id}.md"
        out += [f"### `{run_id}` - {label}", ""]
        out += table.read_text(encoding="utf-8").splitlines()[2:] if table.is_file() else ["NOT YET: no table."]
        out.append("")
    out += ["Every row of both runs published the board of `m2_tier1_place` byte for byte: B-500R moves no board of the six rows, with the "
            "bytes of 01:10 and with the bytes of D-345. What differs is time: public_rp2040_minimal.place took 597 s on the tree (M2), 681 s "
            "with the bytes of 01:10 and 620 s with the bytes of D-345 - one run each, beside four to six jobs of other chats, so the load "
            "is in these numbers and they are not a measurement of B-500R's cost.", "",
            "## (3) After M3", ""]
    out += [f"Measured {after_m3.get('time')}: {after_m3.get('sentence')}"] if after_m3 else \
        ["NOT YET: M3 has not moved. After the move: `python bench/verify/k506_candidate.py after --m3 K-507 --run-id m3b_tier1_place --b500r "
         "tmp/builder-b/engine_tree18_b500r`."]
    out += ["", "## What was not measured", "",
            "- The candidate's suites: BUILDER-C ran them on the new layer C (its job B-335_m3_suites_2_20261204-015708, ten test files "
            "green; its lines of 02:13 and 02:15) - not run and not read line by line by me; K-507's accept does not ask for them.",
            "- Rows other than the six tier 1 place rows; the baseline K-504 reads all 39 on the tree.", "",
            f"Made {time.strftime('%Y-%m-%dT%H:%M:%S')} by `python bench/verify/k506_candidate.py report --m3 K-507`."]
    target = ROOT / "results" / "verify" / "K-507.md"
    target.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"written: results/verify/K-507.md ({len(out)} lines; sha256 {sha(target)[:12]})")
    return 0


def after() -> int:
    """Accept (3), after M2: the tree's files are the candidate's, hash for hash, and the tree's engine is the state
    the rows ran in."""
    WORK.mkdir(parents=True, exist_ok=True)
    listing = compare()
    run = read_json(runner.RUNS / RUN_ID / "run.json") or {}
    then = ((run.get("fingerprint_start") or {}).get("engine") or {}).get("sha256")
    now = runner.fingerprint(runner.fingerprint_parts(ROOT))["engine"]["sha256"]
    same_files = not listing["different"] and not listing["only_in_the_candidate"]
    sentence = (f"of the candidate's {listing['files_of_the_candidate']} files of pcbx/ {listing['the_same']} are the tree's bytes; different: "
                f"{listing['different'] or 'none'}; the tree's engine hash is {str(now)[:12]}, the rows of `{RUN_ID}` ran in "
                f"{str(then)[:12]}: {'THE SAME STATE - the rows count for the tree' if now == then else 'NOT the same state'}.")
    (WORK / "after_m2.json").write_text(json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": listing, "engine_now": now,
                                                    "engine_of_the_rows": then, "sentence": sentence}, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{stamp()} {sentence}")
    return 0 if same_files and now == then else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("files", "merge", "run", "suites", "read", "report", "after"))
    parser.add_argument("--m3", metavar="TASK", default="", help="work on M3's candidate tmp/builder-c/engine_m3 for this task id")
    parser.add_argument("--run-id", default="", help="with --m3: another run id (a second run on a layer that was built again)")
    parser.add_argument("--b500r", default="", help="with --m3: the copy B-500R's three files come from (relative to ES)")
    arguments = parser.parse_args()
    if arguments.m3:
        use_m3(arguments.m3, arguments.run_id, arguments.b500r)
        if arguments.what == "report":
            return report_m3()
    return {"files": files, "merge": merge, "run": run, "suites": suites, "read": read_suites, "report": report, "after": after}[arguments.what]()


if __name__ == "__main__":
    sys.exit(main())
