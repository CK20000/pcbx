"""The second looks after M1 (the coordinator's line of 2026-12-03 23:34, D-334) - CHECKER-B's own measurements for
B-304, B-305, B-309 and B-313, whose files M1 changed (pcbx/route/ripup.py, run.py, core.py, power.py; moved into the
tree at 22:52:47, the replaced files kept in tmp/builder/tree_backup_m1/).

    python bench/verify/m1_looks.py suites     the test files of the four tasks on the tree, PCBX_QUICK=1, one after
                                               the other (start it as ONE job that names the four tasks: its END line
                                               then holds their files) -> tmp/checker-b/m1_looks/suites.json
    python bench/verify/m1_looks.py diff       what M1 changed in each of the four files: the replaced file against the
                                               tree's, hunk by hunk with the function each hunk lies in
                                               -> tmp/checker-b/m1_looks/diff_<file>.txt, diff.json (reads only)
    python bench/verify/m1_looks.py rest       (one job more, naming the four tasks) `points`: what the accepts say of a
                                               run folder, read on the nine tier 1 route rows of my run m1_tier1 (K-505:
                                               the moved tree, nothing tried) - INTERFACES 5.6 file by file and key by
                                               key, HR-OUT-04 row by row, the judge's own KiCad numbers (check.json);
                                               `slow`: the three tests of test_route_core the quick mode leaves out
                                               (B-309's accept names them) -> points.json, slow.json

Nothing here writes into the tree, into swarm/ or into a run folder.
"""
from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "tmp" / "checker-b" / "m1_looks"
BEFORE = ROOT / "tmp" / "builder" / "tree_backup_m1"
RUN = ROOT / "results" / "runs" / "m1_tier1"                 # K-505: the nine tier 1 route rows on the moved tree
SNAPSHOT = ROOT / "tmp" / "checker-b" / "engine_m1_tier1"    # the engine those rows ran in (a snapshot of the tree)
KEPT = ["L-722", "L-725", "L-734"]
# the three tests of test_route_core that PCBX_QUICK=1 leaves out: B-309's accept names the boards of the first two
SLOW = [
    "pcbx.tests.test_route_core.SupplyRegionsAndPlanes.test_n021_h743_the_six_in3_zones_are_regions",
    "pcbx.tests.test_route_core.SupplyRegionsAndPlanes.test_n021_video_plus5v_on_in2_is_a_plane_and_a_via_through_it_is_legal",
    "pcbx.tests.test_route_core.RegionsOnRealBoards.test_n023_motormonster_each_in1_region_takes_vias_where_the_ring_of_copper_holds",
]
# open connections of the rows at the last stamp of B-313 and B-305 (CHECKER-V2, 2026-12-03 09:55; the seven others: 0)
OPEN_AT_THE_LAST_STAMP = {"public_devobordo.route": 37, "public_rp2040_minimal.route": 18}
TASK_FILES = ["pcbx/route/ripup.py", "pcbx/route/recovery.py", "pcbx/route/run.py", "pcbx/route/core.py", "pcbx/route/power.py",
              "pcbx/route/critical.py", "pcbx/layerplan.py"]

# the task's test files, and which of the four tasks each stands for (the accept of each names its tests)
SUITES = [
    ("pcbx.tests.test_route_recovery", ["B-304"]),
    ("pcbx.tests.test_route_core", ["B-309"]),
    ("pcbx.tests.test_route_run", ["B-305", "B-313"]),
    ("pcbx.tests.test_route_critical", ["B-313"]),
    ("pcbx.tests.test_rules_emit", ["B-309"]),
]

# what M1 replaced: the file, the 12 digits of the verified bytes (the 'before'), of M1's bytes, and the tasks it belongs to
CHANGED = [
    ("pcbx/route/ripup.py", "c8eed0ad0630", "d34f5921dfe3", ["B-304"]),
    ("pcbx/route/run.py", "2bb022bcf62f", "b989864ba517", ["B-305", "B-313"]),
    ("pcbx/route/core.py", "e99dff30f23d", "b9a42bf14d74", ["B-309", "B-313"]),
    ("pcbx/route/power.py", "9d9d3620c285", "2c2ca0c44e47", ["B-313"]),
]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def stamp() -> str:
    return time.strftime("%H:%M:%S")


# ------------------------------------------------------------------------------------------------ the suites
def suites(only: List[str]) -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    env = {key: value for key, value in os.environ.items() if key != "PCBX_TRY"}        # every switch as the tree has it
    env["PCBX_QUICK"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    files_before = {name: sha(ROOT / name)[:12] for name, _old, _new, _tasks in CHANGED}
    result = {"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "quick": True, "files": files_before, "suites": []}
    target = WORK / "suites.json"
    for module, tasks in SUITES:
        if only and module.rsplit(".", 1)[-1] not in only:
            continue
        print(f"{stamp()} --- {module} (PCBX_QUICK=1) for {', '.join(tasks)}", flush=True)
        started = time.time()
        done = subprocess.run([sys.executable, "-m", "unittest", "-v", module], cwd=str(ROOT), env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
        text = (done.stdout or "") + (done.stderr or "")
        (WORK / f"{module.rsplit('.', 1)[-1]}.txt").write_text(text, encoding="utf-8", newline="\n")
        ran = re.search(r"^Ran (\d+) tests? in ([0-9.]+)s", text, re.M)
        last = [line for line in text.strip().splitlines() if line.strip()][-1:] or [""]
        skipped = re.search(r"skipped=(\d+)", last[0])
        entry = {
            "module": module,
            "tasks": tasks,
            "exit": done.returncode,
            "ran": int(ran.group(1)) if ran else None,
            "test_seconds": float(ran.group(2)) if ran else None,
            "last_line": last[0],
            "ok": done.returncode == 0 and last[0].startswith("OK"),
            "skipped": int(skipped.group(1)) if skipped else 0,
            "skipped_which": re.findall(r"^(\S+) \((\S+)\)(?:\n.*?)? \.\.\. skipped (.*)$", text, re.M)[:12],
            "not_ok": re.findall(r"^(?:FAIL|ERROR): (.*)$", text, re.M)[:20],
            "seconds": round(time.time() - started, 1),
        }
        result["suites"].append(entry)
        result["files_after"] = {name: sha(ROOT / name)[:12] for name, _old, _new, _tasks in CHANGED}
        result["the_files_stood_still"] = result["files_after"] == files_before
        target.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"{stamp()} {module}: exit {entry['exit']}, ran {entry['ran']}, {entry['last_line']}, {entry['seconds']:.0f} s"
              + ("" if entry["ok"] else f"  NOT GREEN: {entry['not_ok']}"), flush=True)
    bad = [entry["module"] for entry in result["suites"] if not entry["ok"]]
    print(f"{stamp()} written: {target.relative_to(ROOT).as_posix()}; suites {len(result['suites'])}, not green: {bad or 'none'}; "
          f"the four files stood still: {result.get('the_files_stood_still')}", flush=True)
    return 1 if bad or not result.get("the_files_stood_still") else 0


# ------------------------------------------------------------------------------------------------ the diff
def spans(source: str) -> List[tuple]:
    """(first line, last line, dotted name) of every function and class of a module, the innermost last."""
    found: List[tuple] = []

    def walk(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{child.name}"
                first = min([child.lineno] + [decorator.lineno for decorator in child.decorator_list])
                found.append((first, child.end_lineno, name))
                walk(child, name + ".")
            else:
                walk(child, prefix)

    walk(ast.parse(source), "")
    return found


def where(lines: List[tuple], first: int, last: int) -> List[str]:
    """The innermost function or class that holds each line of first..last (module level: '<module>')."""
    names: List[str] = []
    for number in range(first, max(first, last) + 1):
        inner: Optional[tuple] = None
        for entry in lines:
            if entry[0] <= number <= entry[1] and (inner is None or entry[1] - entry[0] <= inner[1] - inner[0]):
                inner = entry
        name = inner[2] if inner else "<module>"
        if name not in names:
            names.append(name)
    return names


def docstring_lines(source: str) -> set:
    """The line numbers that lie inside a docstring or are a comment or blank: a change there changes no code."""
    quiet = set()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and body \
                and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                and isinstance(body[0].value.value, str):
            quiet.update(range(body[0].lineno, body[0].end_lineno + 1))
    for number, line in enumerate(source.splitlines(), 1):
        if not line.strip() or line.strip().startswith("#"):
            quiet.add(number)
    return quiet


def code_of(source: str) -> Dict[str, str]:
    """dotted name -> the code of every function and class without docstrings and comments (ast.dump)."""
    out: Dict[str, str] = {}

    def strip(node: ast.AST) -> ast.AST:
        for inner in ast.walk(node):
            body = getattr(inner, "body", None)
            if isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)) and body \
                    and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                inner.body = body[1:] or [ast.Pass()]
        return node

    def walk(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{child.name}"
                out[name] = ast.dump(strip(ast.parse(ast.unparse(child))), include_attributes=False)
                walk(child, name + ".")
            else:
                walk(child, prefix)

    tree = ast.parse(source)
    walk(tree, "")
    top = [node for node in tree.body if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    module = ast.Module(body=top, type_ignores=[])
    out["<module>"] = ast.dump(strip(ast.parse(ast.unparse(module))), include_attributes=False)
    return out


def diff() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    summary = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": []}
    for name, old12, new12, tasks in CHANGED:
        old_path, new_path = BEFORE / name, ROOT / name
        if not old_path.is_file():
            old_path = BEFORE / name.replace("/", "__")          # the mover's names: pcbx__route__core.py
        entry = {"file": name, "tasks": tasks, "before_file": old_path.relative_to(ROOT).as_posix() if old_path.is_file() else None,
                 "before": sha(old_path)[:12], "tree": sha(new_path)[:12]}
        entry["before_is_the_verified_bytes"] = entry["before"] == old12
        entry["tree_is_m1"] = entry["tree"] == new12
        if not old_path.is_file():
            summary["files"].append(entry)
            print(f"{name}: NO 'before' in {BEFORE.relative_to(ROOT).as_posix()}")
            continue
        old_source, new_source = old_path.read_text(encoding="utf-8"), new_path.read_text(encoding="utf-8")
        old_lines, new_lines = old_source.splitlines(), new_source.splitlines()
        old_spans, new_spans = spans(old_source), spans(new_source)
        old_quiet, new_quiet = docstring_lines(old_source), docstring_lines(new_source)
        hunks = []
        added = removed = 0
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            added += j2 - j1
            removed += i2 - i1
            only_words = all(number in old_quiet for number in range(i1 + 1, i2 + 1)) and \
                all(number in new_quiet for number in range(j1 + 1, j2 + 1))
            hunks.append({"what": tag, "old": [i1 + 1, i2], "new": [j1 + 1, j2], "lines_removed": i2 - i1, "lines_added": j2 - j1,
                          "in": where(new_spans, j1 + 1, j2) if j2 > j1 else where(old_spans, i1 + 1, i2),
                          "only_docstring_or_comment": only_words})
        old_code, new_code = code_of(old_source), code_of(new_source)
        entry.update(
            lines_added=added, lines_removed=removed, hunks=len(hunks),
            hunks_of_code=sum(1 for hunk in hunks if not hunk["only_docstring_or_comment"]),
            code_changed_in=sorted(key for key in old_code if key in new_code and old_code[key] != new_code[key]),
            new_names=sorted(set(new_code) - set(old_code)), gone_names=sorted(set(old_code) - set(new_code)),
            names_before=len(old_code), names_unchanged=sum(1 for key in old_code if key in new_code and old_code[key] == new_code[key]),
            hunk_list=hunks)
        text = [f"# {name}: {entry['before']} (the verified bytes: {entry['before_is_the_verified_bytes']}) -> {entry['tree']} "
                f"(M1's: {entry['tree_is_m1']}); +{added} -{removed} lines in {len(hunks)} hunks, {entry['hunks_of_code']} of them code",
                f"# code changed in: {entry['code_changed_in']}", f"# new: {entry['new_names']}", f"# gone: {entry['gone_names']}", ""]
        for hunk in hunks:
            text.append(f"@@ {hunk['what']} old {hunk['old']} new {hunk['new']} in {hunk['in']}"
                        + ("  [docstring / comment only]" if hunk["only_docstring_or_comment"] else ""))
            text += ["- " + line for line in old_lines[hunk["old"][0] - 1:hunk["old"][1]]]
            text += ["+ " + line for line in new_lines[hunk["new"][0] - 1:hunk["new"][1]]]
            text.append("")
        (WORK / f"diff_{Path(name).stem}.txt").write_text("\n".join(text) + "\n", encoding="utf-8", newline="\n")
        summary["files"].append(entry)
        print(f"{name}: {entry['before']} -> {entry['tree']} (before = the verified bytes: {entry['before_is_the_verified_bytes']}; tree = M1's: "
              f"{entry['tree_is_m1']}); +{added} -{removed} in {len(hunks)} hunks, {entry['hunks_of_code']} of code")
        print(f"   code changed in {len(entry['code_changed_in'])}: {entry['code_changed_in']}")
        print(f"   new {entry['new_names']}; gone {entry['gone_names']}; {entry['names_unchanged']} of {entry['names_before']} names unchanged in code")
    (WORK / "diff.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return 0


# ------------------------------------------------------------------------------------------------ the rows of K-505
def read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def points() -> int:
    """What the accepts of B-304, B-305, B-309 and B-313 say of a run folder, read on the nine rows of m1_tier1."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import b305_route as five                                  # my own points of INTERFACES 5.6 (B-305, 2026-12-01)
    import yaml
    WORK.mkdir(parents=True, exist_ok=True)
    recovery = yaml.safe_load((ROOT / "knowledge" / "recovery.yaml").read_text(encoding="utf-8"))
    recipes = recovery.get("recipes") or {}
    classes_known = sorted(recovery.get("blocker_classes") or {})
    needs_user = sorted({str(step.get("do")) for steps in recipes.values() for step in steps if step.get("needs") == "user"})
    result = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "run": RUN.relative_to(ROOT).as_posix(), "steps_that_need_the_user": needs_user,
              "rows": []}
    # the rows ran in a snapshot of the tree (taken 22:56:52, deleted by the runner at the run's end): run.json keeps ONE
    # hash over every engine file of it. Is the tree's engine of now that state, file for file?
    state = read(RUN / "run.json") or {}
    then = {part: (entry or {}).get("sha256") for part, entry in (state.get("fingerprint_start") or {}).items()}
    at_end = {part: (entry or {}).get("sha256") for part, entry in (state.get("fingerprint_end") or {}).items()}
    now = {part: entry["sha256"] for part, entry in five.runner.fingerprint(five.runner.fingerprint_parts(ROOT)).items()}
    result["state"] = {part: {"rows": str(then.get(part))[:12], "rows_end": str(at_end.get(part))[:12], "tree_now": str(now.get(part))[:12],
                              "same": then.get(part) == now.get(part) == at_end.get(part)} for part in now}
    result["task_files_now"] = {name: sha(ROOT / name)[:12] for name in TASK_FILES}
    result["the_rows_ran_on_the_trees_bytes"] = bool(then.get("engine")) and result["state"]["engine"]["same"]
    result["run_input_touched"] = state.get("input_touched")
    print(f"{stamp()} the state the rows ran in against the tree of now: {result['state']}", flush=True)
    print(f"{stamp()} the tree's engine of now is the engine the rows ran in, file for file: {result['the_rows_ran_on_the_trees_bytes']}; "
          f"the run's own list of inputs that were touched: {state.get('input_touched')}", flush=True)
    for row in five.tier_one_rows():
        folder, out = RUN / row["id"], RUN / row["id"] / "out"
        stem = Path(row["input"]).stem
        frozen_board = (ROOT / row["input"]).parent / f"{stem}.kicad_pcb"
        board = out / f"{stem}.kicad_pcb"
        record, run, check, score = (read(folder / "row.json") or {}), (read(out / "run.json") or {}), \
            (read(out / "check.json") or {}), (read(folder / "score.json") or {})
        kicad = check.get("kicad") or {}
        by_net = kicad.get("unconnected_by_net") or {}
        found: List[dict] = []

        def point(name: str, ok, detail="") -> None:
            found.append({"point": name, "ok": bool(ok), "detail": str(detail)[:300]})

        present = sorted(path.name for path in out.iterdir()) if out.is_dir() else []
        point("the result board is there", board.is_file())
        missing = [name for name in five.PLAIN_FILES if name not in present]
        point("the run folder has report.md, run.json, both CSVs, both pictures and the rules files of 5.6", not missing, missing)
        absent = [key for key in five.RUN_KEYS if key not in run]
        point("run.json has every key of INTERFACES 5.6", not absent, absent)
        point("run.json: schema 1, command route", run.get("schema") == 1 and run.get("command") == "route")
        point("run.json: exit_code is the exit code of the process", run.get("exit_code") == record.get("exit_code"),
              f"{run.get('exit_code')} / {record.get('exit_code')}")
        point("run.json: input_sha256 is the SHA-256 of the frozen input board", frozen_board.is_file()
              and run.get("input_sha256") == sha(frozen_board), str(run.get("input_sha256"))[:12])
        point("run.json: result names the board file", run.get("result") == f"{stem}.kicad_pcb", run.get("result"))
        gate = run.get("gate")
        point("run.json: gate is {ok, breaks}", isinstance(gate, dict) and "ok" in gate and "breaks" in gate, str(gate)[:80])
        improvements = run.get("improvements") or {}
        point("run.json: improvements has kept / trying / used", all(key in improvements for key in ("kept", "trying", "used")))
        point("the row read the kept list L-722 L-725 L-734 and tried nothing", improvements.get("kept") == KEPT
              and not improvements.get("trying"), f"kept {improvements.get('kept')}, trying {improvements.get('trying')}")
        versions = run.get("versions") or {}
        point("run.json: versions names pcbx and KiCad", bool(versions.get("pcbx")) and bool(versions.get("kicad")), versions)
        # the judge's own KiCad numbers of the published board (pcbx check, the frozen judge): out/check.json
        point("the judge read the published board (check.json is of its bytes)", board.is_file()
              and check.get("board_sha256") == sha(board), str(check.get("board_sha256"))[:12])
        point("connections_open is the judge's KiCad count of unconnected items", run.get("connections_open") == kicad.get("unconnected"),
              f"run.json {run.get('connections_open')}, KiCad {kicad.get('unconnected')}")
        point("nets_open is the judge's KiCad list of open nets", sorted(run.get("nets_open") or []) == sorted(by_net),
              f"run.json {len(run.get('nets_open') or [])}, KiCad {len(by_net)}")
        gate_ok = isinstance(gate, dict) and gate.get("ok") is True
        code = record.get("exit_code")
        if code == 0:
            point("exit code 0: nothing open and the gate passed", kicad.get("unconnected") == 0 and gate_ok,
                  f"KiCad {kicad.get('unconnected')} open, gate ok {gate_ok}")
        elif code == 1:
            point("exit code 1: open connections, a valid result", (kicad.get("unconnected") or 0) > 0 and board.is_file() and gate_ok,
                  f"KiCad {kicad.get('unconnected')} open, gate ok {gate_ok}")
        else:
            point("the exit code is 0 or 1 on a tier 1 route row", False, code)
        point("the input was not written: the runner hashed its copy after the row against the frozen files (no input_changed)",
              bool(record) and "input_changed" not in record and run.get("input_unchanged") is not False, record.get("input_changed"))
        if board.is_file() and frozen_board.is_file():
            ids_in, ids_out = five.copper_ids(frozen_board), five.copper_ids(board)
            laid = {kind: ids_out[kind] - ids_in[kind] for kind in ("tracks", "vias")}
            named = {kind: set((run.get("new_items") or {}).get(kind) or []) for kind in ("tracks", "vias")}
            point("new_items names exactly the tracks and vias the result has and the input has not",
                  all(laid[kind] == named[kind] for kind in ("tracks", "vias")),
                  {kind: [len(laid[kind]), len(named[kind])] for kind in ("tracks", "vias")})
            removed = {kind: len(ids_in[kind] - ids_out[kind]) for kind in ("tracks", "vias")}
        else:
            laid, removed = {"tracks": set(), "vias": set()}, {}
        # ---- HR-OUT-04 (B-304): open_nets.csv
        opens = five.read_csv(out / "open_nets.csv")
        point("open_nets.csv has the 14 columns of 5.6", opens["header"] == five.OPEN_COLUMNS, opens["header"])
        point("open_nets.csv: a row for every open connection the judge's KiCad counts (HR-OUT-04)",
              len(opens["rows"]) == kicad.get("unconnected"), f"{len(opens['rows'])} rows, KiCad {kicad.get('unconnected')}")
        rows_by_net: Dict[str, int] = {}
        for line in opens["rows"]:
            rows_by_net[line.get("net", "")] = rows_by_net.get(line.get("net", ""), 0) + 1
        counted = {net: (value if isinstance(value, int) else len(value) if isinstance(value, (list, dict)) else 1)
                   for net, value in by_net.items()}
        point("open_nets.csv: net by net as many rows as KiCad has open connections of that net", rows_by_net == counted,
              sorted(set(rows_by_net.items()) ^ set(counted.items()))[:6])
        bad_class = sorted({line.get("blocker_class", "") for line in opens["rows"]} - set(classes_known))
        point("open_nets.csv: every blocker class is one of knowledge/recovery.yaml", not bad_class, bad_class)
        poor = []
        for line in opens["rows"]:
            steps = {str(step.get("do")) for step in recipes.get(line.get("blocker_class", ""), [])}
            first, second = line.get("fix_1", "").strip(), line.get("fix_2", "").strip()
            if not first or not second or first == second or first not in steps or second not in steps:
                poor.append(f"{line.get('net')}: {first} / {second}")
        point("open_nets.csv: two different fixes in every row, each a step of its class's recipe (HR-OUT-04)", not poor, poor[:5])
        # ---- deviations.csv
        deviations = five.read_csv(out / "deviations.csv")
        kinds = sorted({line.get("kind", "") for line in deviations["rows"]})
        point("deviations.csv has the 10 columns of 5.6", deviations["header"] == five.DEVIATION_COLUMNS, deviations["header"])
        point("deviations.csv: every kind is one of 5.6", set(kinds) <= five.DEVIATION_KINDS, kinds)
        point("deviations.csv has as many rows as run.json says", run.get("deviations") == len(deviations["rows"]),
              f"run.json {run.get('deviations')}, file {len(deviations['rows'])}")
        taken = sorted({line.get("recovery_step", "") for line in deviations["rows"]} & set(needs_user))
        point("no row of deviations.csv is a step marked needs: user (HR-OUT-04)", not taken, taken)
        necks_and_moves = {"necks": run.get("necks"), "moved_parts": len(run.get("moved_parts") or []),
                           "rows_neck": sum(1 for line in deviations["rows"] if line.get("kind") == "neck"),
                           "rows_part": sum(1 for line in deviations["rows"] if line.get("kind") in ("part_move", "part_rotate", "nudge"))}
        point("every neck and every moved part of run.json is a row of deviations.csv",
              necks_and_moves["rows_neck"] >= int(necks_and_moves["necks"] or 0)
              and necks_and_moves["rows_part"] >= necks_and_moves["moved_parts"], necks_and_moves)
        # ---- the pictures, the report, the rules files
        pictures = {name: five.png_facts(out / name) for name in ("before.png", "after.png")}
        point("before.png and after.png are PNG pictures", all(entry.get("ok") for entry in pictures.values()),
              {name: entry.get("size") or entry.get("error") for name, entry in pictures.items()})
        if laid["tracks"]:
            point("after.png is not before.png when copper was laid", pictures["before.png"].get("sha256") != pictures["after.png"].get("sha256"))
        report = (out / "report.md").read_text(encoding="utf-8", errors="replace") if (out / "report.md").is_file() else ""
        says = {word: bool(re.search(pattern, report, re.I)) for word, pattern in (
            ("open", r"\bopen\b"), ("deviation", r"deviation"), ("layer plan", r"layer plan"), ("seconds", r"\d+(\.\d+)? ?s\b"))}
        point("report.md says the numbers, the open nets, the deviations, the layer plan and the times (words found)",
              len(report) > 400 and all(says.values()), {"characters": len(report), **says})
        for name in ("classes.json", "rules.json", "layer_plan.json"):
            point(f"{name} is JSON with schema 1", (read(out / name) or {}).get("schema") == 1)
        # ---- B-309: layer_plan.json carries supply_planes in every layer entry
        layers = (read(out / "layer_plan.json") or {}).get("layers") or []
        point("layer_plan.json: every layer entry has supply_planes (B-309, INTERFACES 5.4)",
              bool(layers) and all(isinstance(layer, dict) and "supply_planes" in layer for layer in layers),
              {str(layer.get("name")): layer.get("supply_planes") for layer in layers if isinstance(layer, dict)})
        # ---- B-313: no row with more open connections than before, the judge ok
        before = OPEN_AT_THE_LAST_STAMP.get(row["id"], 0)
        point("not more open connections than at the last stamp of B-313 (B-313)", (kicad.get("unconnected") if kicad else 99999) <= before,
              f"{kicad.get('unconnected')} now, {before} then")
        point("the judge: gate ok, no hard rule broken, the score valid (B-313)", (check.get("gate") or {}).get("ok") is True
              and score.get("hard_rule_breaks") == 0 and not score.get("invalid"),
              f"gate {(check.get('gate') or {}).get('ok')}, breaks {score.get('hard_rule_breaks')}, invalid {score.get('invalid')}")
        failed = [entry["point"] for entry in found if not entry["ok"]]
        result["rows"].append({"row": row["id"], "exit_code": code, "seconds": record.get("seconds"), "open": kicad.get("unconnected"),
                               "open_rows": len(opens["rows"]), "deviation_rows": len(deviations["rows"]), "score": score.get("score"),
                               "board": sha(board)[:12], "laid": {kind: len(laid[kind]) for kind in laid}, "removed_from_the_input": removed,
                               "points": len(found), "failed": failed, "all": found})
        print(f"{stamp()} {row['id']:30s} exit {code}, {kicad.get('unconnected')} open, {len(opens['rows'])} rows of open_nets.csv, "
              f"{len(deviations['rows'])} of deviations.csv; {len(found) - len(failed)} of {len(found)} points"
              + ("" if not failed else f"  FAILED: {failed}"), flush=True)
        for entry in found:
            if not entry["ok"]:
                print(f"      FAILED {entry['point']}: {entry['detail']}", flush=True)
    total = sum(entry["points"] for entry in result["rows"])
    bad = sum(len(entry["failed"]) for entry in result["rows"])
    result.update(points=total, failed=bad)
    (WORK / "points.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")
    print(f"{stamp()} written: tmp/checker-b/m1_looks/points.json; {len(result['rows'])} rows, {total} points, {bad} failed", flush=True)
    return 1 if bad or len(result["rows"]) != 9 or not result["the_rows_ran_on_the_trees_bytes"] else 0


def slow() -> int:
    """The three tests of test_route_core that the quick mode leaves out, by name, without PCBX_QUICK."""
    WORK.mkdir(parents=True, exist_ok=True)
    env = {key: value for key, value in os.environ.items() if key not in ("PCBX_TRY", "PCBX_QUICK")}
    env["PYTHONIOENCODING"] = "utf-8"
    print(f"{stamp()} --- the three slow tests of pcbx.tests.test_route_core (no PCBX_QUICK) for B-309", flush=True)
    started = time.time()
    done = subprocess.run([sys.executable, "-m", "unittest", "-v"] + SLOW, cwd=str(ROOT), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    text = (done.stdout or "") + (done.stderr or "")
    (WORK / "test_route_core_slow.txt").write_text(text, encoding="utf-8", newline="\n")
    ran = re.search(r"^Ran (\d+) tests? in ([0-9.]+)s", text, re.M)
    last = [line for line in text.strip().splitlines() if line.strip()][-1:] or [""]
    entry = {"tests": SLOW, "exit": done.returncode, "ran": int(ran.group(1)) if ran else None, "last_line": last[0],
             "ok": done.returncode == 0 and last[0] == "OK", "each": re.findall(r"^(test_\w+) \(.*?\) \.\.\. (\w+)", text, re.M),
             "seconds": round(time.time() - started, 1), "core_py": sha(ROOT / "pcbx/route/core.py")[:12]}
    (WORK / "slow.json").write_text(json.dumps(entry, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{stamp()} the slow tests: exit {entry['exit']}, ran {entry['ran']}, {entry['last_line']}, {entry['seconds']:.0f} s; {entry['each']}",
          flush=True)
    return 0 if entry["ok"] and entry["ran"] == len(SLOW) else 1


def limit() -> int:
    """B-305's probe of `--time-limit` again, on the state the rows ran in (M1 makes every settle read KiCad's fill
    before the judge is asked: does a run still end inside its limit with a valid result?). My own probe of 2026-12-01:
    bench/verify/b305_route.py probes --only limit (public_devobordo.route, 60 s). The earlier record of the probes
    is put aside first."""
    import shutil
    WORK.mkdir(parents=True, exist_ok=True)
    data = ROOT / "results" / "verify_data" / "B-305" / "probes.json"
    aside = WORK / "probes_before_m1.json"
    if data.is_file() and not aside.is_file():
        shutil.copyfile(data, aside)
    before = (read(data) or {}).get("probes", {}).get("limit") or {}
    env = {key: value for key, value in os.environ.items() if key not in ("PCBX_TRY", "PCBX_QUICK")}
    env["PYTHONIOENCODING"] = "utf-8"
    print(f"{stamp()} --- the probe of --time-limit 60 on public_devobordo.route, in a new snapshot of the tree, for B-305", flush=True)
    done = subprocess.run([sys.executable, "-u", "bench/verify/b305_route.py", "probes", "--only", "limit",
                           "--load", "beside the other chats' jobs (night of 2026-12-03)"],
                          cwd=str(ROOT), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = (done.stdout or "") + (done.stderr or "")
    (WORK / "limit.txt").write_text(text, encoding="utf-8", newline="\n")
    entry = (read(data) or {}).get("probes", {}).get("limit") or {}
    fresh = bool(entry) and entry.get("made") != before.get("made")
    ok = done.returncode == 0 and fresh and entry.get("exit_code") in (0, 1) and bool(entry.get("board")) \
        and float(entry.get("seconds") or 9e9) <= float(entry.get("limit_s") or 0) and not entry.get("failed")
    result = {"exit": done.returncode, "measured_now": fresh, "ok": ok,
              "now": {key: entry.get(key) for key in ("made", "row", "limit_s", "seconds", "exit_code", "board", "open_by_kicad",
                                                      "open_nets_rows", "failed")},
              "engine": (entry.get("engine") or {}).get("files"),
              "at_the_last_look": {key: before.get(key) for key in ("made", "seconds", "exit_code", "open_by_kicad", "failed")}}
    (WORK / "limit.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")
    print(f"{stamp()} the probe: {result['now']}; then: {result['at_the_last_look']}; ok {ok}", flush=True)
    for line in text.strip().splitlines()[-4:]:
        print("      " + line[:300], flush=True)
    return 0 if ok else 1


def pair(limits: List[int], tag: str = "pair") -> int:
    """`pcbx route --time-limit N` on public_devobordo.route in TWO states at the same time (one load for both): a
    snapshot of the tree of now, and a snapshot in which the four engine files M1 replaced are the mover's backups (the
    tree as it was before M1). The run folders are kept: tmp/checker-b/m1_looks/pair/<state>_<limit>/. Asked after the
    probe of --time-limit ended 7 s over its 60 s with the input returned unchanged: is that M1's doing or the load's?"""
    import concurrent.futures
    import shutil
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import b305_route as five
    runner = five.runner
    row = next(entry for entry in five.tier_one_rows() if entry["id"] == "public_devobordo.route")
    work = WORK / tag
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    benches = {"now": runner.Bench(), "before": runner.Bench()}
    result = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "row": row["id"], "limits": limits, "calls": []}
    with runner.engine_state(benches["now"], "m1_pair_now", True) as (_made_now, _parts_now), \
            runner.engine_state(benches["before"], "m1_pair_before", True) as (_made_before, _parts_before):
        root_before = Path(benches["before"].engine_root)
        for name, _old, _new, _tasks in CHANGED:
            shutil.copyfile(BEFORE / name.replace("/", "__"), root_before / name)
        result["states"] = {side: {name: sha(Path(bench.engine_root) / name)[:12] for name, _old, _new, _tasks in CHANGED}
                            for side, bench in benches.items()}
        result["states_are_what_they_should_be"] = all(
            result["states"]["now"][name] == new and result["states"]["before"][name] == old for name, old, new, _tasks in CHANGED)
        print(f"{stamp()} the two states: {result['states']}; now = M1's and before = the verified bytes: "
              f"{result['states_are_what_they_should_be']}", flush=True)

        def one(side: str, limit: int, index: int) -> dict:
            folder = work / f"{side}_{limit}_{index}"
            board = runner.copy_stage(row, folder / "in")
            project = folder / "in" / f"{board.stem}.kicad_pro"
            input_sha = sha(board)
            call = five.start(benches[side], ["route", str(project), "--out", str(folder / "out"), "--time-limit", str(limit)],
                              folder / "call.log", limit + 400)
            out = folder / "out"
            run = read(out / "run.json") or {}
            published = out / f"{board.stem}.kicad_pcb"
            gate = run.get("gate")
            return {"state": side, "limit_s": limit, "seconds_of_the_process": call["seconds"], "over_s": round(call["seconds"] - limit, 1),
                    "exit_code": call["exit_code"], "engine_seconds": run.get("seconds"), "held_back_s": run.get("time_held_back_s"),
                    "connections": [run.get("connections_open"), run.get("connections_total")],
                    "returned_unchanged": run.get("returned_unchanged"), "returned_checkpoint": run.get("returned_checkpoint"),
                    "the_board_is_the_input": published.is_file() and sha(published) == input_sha,
                    "gate": gate if not isinstance(gate, dict) else {"ok": gate.get("ok"), "breaks": len(gate.get("breaks") or [])},
                    "new_items": {kind: len(values or []) for kind, values in (run.get("new_items") or {}).items()},
                    "settle_rounds": run.get("settle_rounds"), "taken_off": len(run.get("taken_off") or []),
                    "times": run.get("times"), "used": (run.get("improvements") or {}).get("used"),
                    "files": sorted(path.name for path in out.iterdir()) if out.is_dir() else [],
                    "input_changes": runner.input_changes(row, folder / "in"),
                    "stderr": call["stderr_lines"][:4]}

        for index, limit in enumerate(limits, 1):
            print(f"{stamp()} --- --time-limit {limit}: both states at the same time", flush=True)
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                futures = {side: pool.submit(one, side, limit, index) for side in ("before", "now")}
                for side, future in futures.items():
                    entry = future.result()
                    result["calls"].append(entry)
                    print(f"{stamp()} {side:6s} limit {limit}: exit {entry['exit_code']} after {entry['seconds_of_the_process']} s "
                          f"({entry['over_s']:+.1f} s), engine {entry['engine_seconds']} s, held back {entry['held_back_s']} s, open "
                          f"{entry['connections']}, unchanged {entry['returned_unchanged']}, checkpoint {entry['returned_checkpoint']}, "
                          f"gate {entry['gate']}, new {entry['new_items']}, after.png {'after.png' in entry['files']}", flush=True)
            (WORK / f"{tag}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")
    print(f"{stamp()} written: tmp/checker-b/m1_looks/{tag}.json; the run folders are kept in tmp/checker-b/m1_looks/{tag}/", flush=True)
    return 0 if result["states_are_what_they_should_be"] and len(result["calls"]) == 2 * len(limits) else 1


def rest() -> int:
    first = points()
    second = slow()
    third = limit()
    print(f"{stamp()} rest: points exit {first}, slow tests exit {second}, the probe of the time limit exit {third}", flush=True)
    return 1 if first or second or third else 0


# ------------------------------------------------------------------------------------------------ the report
# my reading of each file's diff against the accept of its tasks (the hunks themselves: tmp/checker-b/m1_looks/diff_*.txt)
READ = {
    "pcbx/route/ripup.py": "Two docstring lines (the name `L-701` became `B-303R`). No code: every function, class and the module's own "
                           "statements are the verified ones (compared as code, docstrings and comments left out).",
    "pcbx/route/run.py": "The three asks of `improve.on(\"L-701\")` are gone and the branch B-303R wrote stands as plain code: `_settle` "
                         "reads KiCad's fill as the judge will read it before the judge is asked (still under `reads < READ_ROUNDS` and the "
                         "clock's `left_for_mending() > 0`); `_mend` does not lay a net again whose last mend joined nothing; "
                         "`_with_what_dangles` gives `ripup.branches_of(...)` for copper a break names. The six other hunks are comments, "
                         "docstrings and the comments of two constants. No hunk writes a file of the run folder, decides an exit code or "
                         "touches the input.",
    "pcbx/route/core.py": "One hunk in `Router._components`: `while left: start = left.pop()` became `for start in graph: if start not in "
                          "left: continue; left.discard(start)`. The same pieces - `left` is `set(graph) - weak`, so every key of `left` is "
                          "met by the walk over `graph` - handed out in the graph's own order instead of by memory address. The line above "
                          "it is unchanged: on a board without fragile layers the function returns before the hunk.",
    "pcbx/route/power.py": "The two asks of L-701 are gone (`Squeeze._as_kicad` is deleted; `fit_to_the_judge` asks nothing): the guard of "
                           "a pour's way to a pad (`Squeeze`, cure (e) of B-313) reads the fill as KiCad will fill it - the copper grown by "
                           "0.01 mm more, from 0.3 mm farther away, and what is thinner than the zone's minimum width beside a cut - from "
                           "the first candidate of a run that comes near a guarded side (`_near`); `fit_to_the_judge` takes copper back by "
                           "branch with FIT_ROUNDS_BY_BRANCH more rounds, the last round by piece. Every code hunk is one of these; the "
                           "guard reads MORE as taken from a pour than before, never less.",
}
ACCEPT_SHORT = {
    "B-304": "HR-OUT-04: every open connection has a row with blocker class and two fixes; steps marked needs: user are never applied; "
             "every nudge, neck or part move is a row in deviations.csv",
    "B-305": "INTERFACES 5.6; on the tier 1 route rows: result board, report.md, run.json, CSVs, before/after PNG; exit codes as "
             "specified; the input is never written (hash checked)",
    "B-309": "layer_plan.json: supply_planes in every layer entry; a supply zone on an inner layer that is not a plane is a region; a "
             "plane lets a through via pass and takes no track; the tests on h743_fc, video_4layer, public_motormonster",
    "B-313": "the cures (a) - (e), each with a test; the nine tier 1 route rows - no row with more open connections than before, the "
             "judge ok on all; h743_fc.route and public_motormonster.route measured before / after",
}


def job_end(name: str) -> dict:
    """The END line of the newest job of mine whose id ends with _<name>_<time>."""
    jobs = ROOT / "tmp" / "checker-b" / "jobs"
    folders = sorted((path for path in jobs.iterdir() if path.is_dir() and f"_{name}_" in path.name), key=lambda path: path.name[-15:])
    for folder in reversed(folders):
        try:
            last = (folder / "log.txt").read_text(encoding="utf-8").splitlines()[-1]
        except (OSError, IndexError):
            continue
        if last.startswith("END "):
            return dict(json.loads(last[4:]), folder=folder.name)
    return {}


def report() -> int:
    suites_data, diff_data, points_data = read(WORK / "suites.json") or {}, read(WORK / "diff.json") or {}, read(WORK / "points.json") or {}
    slow_data, limit_data = read(WORK / "slow.json") or {}, read(WORK / "limit.json") or {}
    first, second = job_end("m1_suites"), job_end("m1_rest")
    files = {entry["file"]: entry for entry in diff_data.get("files", [])}
    by_module = {entry["module"].rsplit(".", 1)[-1]: entry for entry in suites_data.get("suites", [])}
    rows = points_data.get("rows", [])
    out = ["# The second looks after M1 (B-304, B-305, B-309, B-313) - CHECKER-B", "",
           "M1 (B-323 + B-334, moved into the tree 2026-12-03 22:52:47, both stamped on the candidate) replaced four engine files that "
           "these four verified tasks name: `python tools/swarm.py changed` listed them. The coordinator's line of 23:34 (D-334) gives "
           "their second looks to CHECKER-B. What was asked here is ONE question per task: do the bytes M1 put into the task's files "
           "break what its accept says? M1's own lines were judged on the candidate by CHECKER-V (B-334) and CHECKER-V2 (B-323).", "",
           "## What stands under the four verdicts", "",
           "| Job (tools/job.py; each names the four tasks, its END line holds their twelve files) | Exit | Seconds | What ran |", "|---|---|---|---|"]
    for end, what in ((first, "the task's test files on the tree, PCBX_QUICK=1, one after the other"),
                      (second, "the points on the nine rows of m1_tier1; the three slow tests of test_route_core; the probe of "
                               "--time-limit (the exit 1 is that probe)"),
                      (job_end("m1_pair"), "names B-305 and B-313: --time-limit 60 and 120 on public_devobordo.route, the tree beside "
                                           "the tree as it was before M1, at the same time"),
                      (job_end("m1_b313_cases"), "names B-313: CHECKER-V2's six cases of the cures and BUILDER-A's 21 tests of the "
                                                 "cures named one by one (results/verify/scripts/v2_b313.py cases | tests), run by me "
                                                 "on the tree")):
        out.append(f"| `{end.get('folder', 'NO END LINE')}` | {end.get('exit')} | {end.get('seconds')} | {what} |")
    out += ["", f"The twelve files at the END of the second job: {second.get('files')}; changed while a job ran: "
            f"{(first.get('changed') or []) + (second.get('changed') or []) or 'nothing'}.", "",
            "The rows: my run `m1_tier1` (task K-505, job `K-505_m1_tier1_20261203-225627`, 22:56 - 23:12, exit 0): the nine tier 1 route "
            "rows on the moved tree, nothing tried, kept list L-722 L-725 L-734. The run kept ONE hash over every engine file of the "
            f"snapshot its rows ran in; against the tree at the second job's start: {points_data.get('state')} - the tree's engine is "
            f"file for file the state of those rows: {points_data.get('the_rows_ran_on_the_trees_bytes')}.", "",
            "## What M1 changed in the four files", "",
            "| File | Verified bytes -> the tree's | Lines | Hunks (of code) | Code differs in | Tasks |", "|---|---|---|---|---|---|"]
    for name, _old, _new, tasks in CHANGED:
        entry = files.get(name, {})
        out.append(f"| `{name}` | {entry.get('before')} -> {entry.get('tree')} | +{entry.get('lines_added')} -{entry.get('lines_removed')} | "
                   f"{entry.get('hunks')} ({entry.get('hunks_of_code')}) | {', '.join(entry.get('code_changed_in') or []) or 'nothing'}"
                   f"{'; gone: ' + ', '.join(entry['gone_names']) if entry.get('gone_names') else ''} | {', '.join(tasks)} |")
    out += ["", "The 'before' of each file is the mover's backup `tmp/builder/tree_backup_m1/`; each has the sha256 the task's last stamp "
            f"carries: {all(entry.get('before_is_the_verified_bytes') for entry in files.values())}; each file of the tree has the sha256 "
            f"M1's stamps carry: {all(entry.get('tree_is_m1') for entry in files.values())}. Read hunk by hunk "
            "(`python bench/verify/m1_looks.py diff` writes them with the function each lies in):", ""]
    out += [f"- `{name}`: {READ[name]}" for name, _old, _new, _tasks in CHANGED]
    out += ["", "## The tests", "", "| Test file | Ran | Result | Skipped by the quick mode | Seconds | For |", "|---|---|---|---|---|---|"]
    for key, entry in by_module.items():
        out.append(f"| `{key}` | {entry.get('ran')} | {entry.get('last_line')} | {entry.get('skipped')} | {entry.get('seconds')} | "
                   f"{', '.join(entry.get('tasks') or [])} |")
    out += ["", f"The three tests of `test_route_core` that the quick mode leaves out, by name and without PCBX_QUICK: ran "
            f"{slow_data.get('ran')}, {slow_data.get('last_line')}, {slow_data.get('seconds')} s - "
            + "; ".join(f"`{name}` {result}" for name, result in slow_data.get("each") or []) + ".", "",
            "## The nine rows of `m1_tier1`, read point by point", "",
            "| Row | Exit | Open (the judge's KiCad) | Rows of open_nets.csv | Rows of deviations.csv | S | Points | Failed |", "|---|---|---|---|---|---|---|---|"]
    for entry in rows:
        out.append(f"| `{entry['row']}` | {entry['exit_code']} | {entry['open']} | {entry['open_rows']} | {entry['deviation_rows']} | "
                   f"{entry['score']} | {entry['points']} | {', '.join(entry['failed']) or 'none'} |")
    names = [entry["point"] for entry in rows[0]["all"]] if rows else []
    out += ["", f"{points_data.get('points')} points, {points_data.get('failed')} failed. The points of a row: " + "; ".join(names) + ".", "",
            f"The run's own list of inputs that were touched (the runner hashes every row's input copy against the frozen files after "
            f"the row): {points_data.get('run_input_touched')}. Steps of knowledge/recovery.yaml marked needs: user: "
            f"{', '.join(points_data.get('steps_that_need_the_user') or [])} - none is a row of a deviations.csv.", "",
            "## The probe of `--time-limit` (B-305)", "",
            f"M1 makes every settling read KiCad's fill before the judge is asked - the one clause of INTERFACES 5.6 its lines can reach is "
            f"that a run ends inside its limit with a valid result. My probe of 2026-12-01 again, in a new snapshot of the tree: "
            f"{limit_data.get('now')}; engine files {limit_data.get('engine')}; at the last look: {limit_data.get('at_the_last_look')}. "
            f"Met as the probe words it: {limit_data.get('ok')} - the run ended 7.0 s over its limit and its result was the input.", ""]
    pair_data = read(WORK / "pair.json") or {}
    if pair_data.get("calls"):
        third = job_end("m1_pair")
        out += [f"Whose doing? The same call in TWO states at the same time, so that both have one load (job `{third.get('folder')}`, exit "
                f"{third.get('exit')}, {third.get('seconds')} s): a snapshot of the tree, and a snapshot in which the four files M1 replaced "
                f"are the mover's backups - {pair_data.get('states')}; the states are what they should be: "
                f"{pair_data.get('states_are_what_they_should_be')}.", "",
                "| Limit | State | Exit | Seconds of the process (against the limit) | Seconds of the engine (held back) | Open of | The "
                "result is the input | Gate in run.json | New tracks / vias | after.png | Input touched |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for call in pair_data["calls"]:
            out.append(f"| {call['limit_s']} s | {'the tree (M1)' if call['state'] == 'now' else 'as before M1'} | {call['exit_code']} | "
                       f"{call['seconds_of_the_process']} ({call['over_s']:+.1f}) | {call['engine_seconds']} ({call['held_back_s']}) | "
                       f"{call['connections'][0]} of {call['connections'][1]} | {call['the_board_is_the_input']} | "
                       f"{str(call['gate']).replace('|', '/')} | {call['new_items'].get('tracks')} / {call['new_items'].get('vias')} | "
                       f"{'after.png' in call['files']} | {call['input_changes'] or 'no'} |")
        out += ["", "Read from the kept run folders (tmp/checker-b/m1_looks/pair/<state>_<limit>/out/log.txt): at 60 s both states ask the "
                "judge once and it accepts (1 track, 94 rows of open_nets.csv for 94 open); at 120 s both lay more, the one judgement "
                "refuses the board (HR-SI-02: the fast net XOUT, 2.36 mm of new track without reference copper), no time is left for a "
                "second, and `the input is returned without the copper of this run` - exit 1, `returned_unchanged` true (INTERFACES 5.6: "
                "'the input came back as the result'), 95 rows for 95 open, no after.png. What a run does at its limit is the SAME before "
                "and after M1; M1's side ended 2.0 s and 4.4 s later. The three points of my probe that failed are its wording, which is "
                "older than `returned_unchanged`: for a returned input the gate entry is the string 'not needed: the board is "
                "byte-identical to the input' and there is no after.png.", ""]
    out += ["## Task by task", ""]
    for task in ("B-304", "B-305", "B-309", "B-313"):
        out += [f"### {task}", "", f"Accept (in short): {ACCEPT_SHORT[task]}.", ""]
        out += [f"- {line}" for line in TASK_LINES.get(task, [])]
        out.append("")
    out += [f"Made {time.strftime('%Y-%m-%dT%H:%M:%S')} by `python bench/verify/m1_looks.py report` from tmp/checker-b/m1_looks/ "
            "(suites.json, diff.json, points.json, slow.json, limit.json)."]
    target = ROOT / "results" / "verify" / "M1_second_looks.md"
    target.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"written: results/verify/M1_second_looks.md ({len(out)} lines; sha256 {sha(target)[:12]})")
    return 0


# what each verdict says and what it does not rest on a measurement for (my own words; the numbers stand in the tables)
TASK_LINES = {
    "B-304": ["Its changed file carries no changed code (two docstring lines); recovery.py and the test file have the stamped bytes.",
              "test_route_recovery: 6 of 6 on the tree.",
              "HR-OUT-04 on the nine rows: a row of open_nets.csv for every open connection the judge's KiCad counts, net by net "
              "(public_devobordo.route 37 for 37, public_rp2040_minimal.route 18 for 18, nothing open on seven); every row a blocker "
              "class of knowledge/recovery.yaml and two different fixes of that class's recipe; no row of a deviations.csv is a step "
              "marked needs: user; every neck of run.json is a row of kind neck (devobordo 24).",
              "NOT MEASURED: tier 2 and tier 3 rows on the moved tree (the baseline reads them)."],
    "B-305": ["run.py: three functions differ in code, each by L-701's branch standing plain; nothing of an output, an exit code or the "
              "input is in a hunk. test_route_run.py has the stamped bytes.",
              "test_route_run, quick: 32 ran, 28 OK, 4 skipped (every tier 1 route row - measured here by the run m1_tier1 itself -, "
              "and three judgements of published boards).",
              "INTERFACES 5.6 on the nine rows, 36 points a row: the result board, report.md, run.json key by key, both CSVs, both "
              "pictures; exit 0 with nothing open and the gate ok on seven rows, exit 1 with open connections and a valid result on "
              "two; the input never written (the runner's hash check after every row); new_items is exactly the copper the result "
              "has and the input has not.",
              "--time-limit ('stop cleanly and write the best state reached'): the tree beside the tree as it was before M1, at the "
              "same time - at 60 s both give the same judged result inside the limit, at 120 s both return the input inside the "
              "limit; M1's side ends 2.0 s and 4.4 s later (the section above).",
              "FINDINGS IN WORDS: (1) my one probe before the pair (23:57, another load, the tree alone) ended 67.0 s after its start "
              "with a limit of 60 s - 7 s OVER - with the input returned. There is no sample of the state before M1 under that load: "
              "it is not read as M1's doing. But the margin of a run that ends by its clock is seconds, M1 takes 2 to 4 of them in "
              "the one pair, and the benchmark counts a row as over its time limit from the first second. (2) With 120 s the row "
              "returns nothing of the run where with 60 s it returns a judged track - before M1 as after. Both are BUILDER-A's and "
              "the coordinator's to weigh; neither is a clause of this task's accept that M1 broke.",
              "NOT MEASURED AGAIN: exit codes 2, 3 and 4, the default --out, --nets, the same bytes twice, --backend - none of their "
              "code is in a hunk (B-323's stamp measured the same copper twice on public_rp2040_minimal.route)."],
    "B-309": ["core.py: one hunk, the order in which `Router._components` hands out a net's pieces - the same pieces; layerplan.py and "
              "both test files have the stamped bytes.",
              "test_route_core whole: the quick mode's 23 and the three it leaves out, by name - 26 of 26; the accept's three boards "
              "(h743_fc: the six In3 zones are regions; video_4layer: +5V on In2 is a plane and a via through it is legal; "
              "public_motormonster: three regions on In1, a via site in the fill of +12V refused) are among them.",
              "test_rules_emit, quick: 26 ran, 24 OK, 2 skipped (KiCad fills the ESC twice; the command on every registry board).",
              "layer_plan.json of the nine rows: every layer entry has supply_planes.",
              "NOT MEASURED: the two slow tests of test_rules_emit (their subject, layerplan.py, and the test file are the stamped bytes)."],
    "B-313": ["power.py, core.py, run.py: L-701's five asks are gone, B-303R's branch stands; the guard of cure (e) reads more as taken "
              "from a pour than before, never less; cure (d) gains that a net whose last mend joined nothing is not mended again.",
              "The cures on the tree: BUILDER-A's tests of the cures named one by one, 21 of 21 OK (the reading 3, (a) 4, (b) 3, (c) "
              "1, (d) 2, (e) 8), and CHECKER-V2's own six cases of the reading and of (a) to (e), run by me on the moved tree: 6 of 6 "
              "MET, as at its stamp.",
              "The two test files whole, quick: test_route_critical 35 ran, 32 OK, 3 skipped (two of the H743, one of the "
              "ESC - none of them in the classes of the cures: TheJudgesReading 6, SupplyNetsOnABoardWithTheirOwnZones 5, "
              "APoursWayToAPad 5, AReleasedPadAndTheJudge 5, TheGuardGoesOn 1, AnIsolatedFillStaysWhole 4, all OK); test_route_run "
              "32 ran, 28 OK, 4 skipped.",
              "The nine tier 1 route rows on the moved tree: no row with more open connections than at the last stamp (37, 18, seven "
              "times 0), the judge ok on all nine (gate ok, no hard rule broken, every score valid).",
              "NOT MEASURED: h743_fc.route and public_motormonster.route on the moved tree - the two long rows the accept names. They "
              "were not measured at the last stamp either; the baseline K-504 reads them. The slow tests of the H743 and of the ESC "
              "in test_route_critical were not run."],
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("suites", "diff", "points", "slow", "limit", "rest", "report", "pair"))
    parser.add_argument("--only", default="", help="suites: only these test files (names without pcbx.tests., comma separated)")
    parser.add_argument("--limits", default="60,120", help="pair: the time limits in seconds, comma separated")
    parser.add_argument("--tag", default="pair", help="pair: the name of its folder and of its json file in tmp/checker-b/m1_looks")
    arguments = parser.parse_args()
    if arguments.what == "suites":
        return suites([word for word in arguments.only.split(",") if word])
    if arguments.what == "pair":
        return pair([int(word) for word in arguments.limits.split(",") if word], arguments.tag)
    return {"diff": diff, "points": points, "slow": slow, "limit": limit, "rest": rest, "report": report}[arguments.what]()


if __name__ == "__main__":
    sys.exit(main())
