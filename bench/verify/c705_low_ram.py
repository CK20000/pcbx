"""C-705 (the owner's decision of 2026-12-03 22:27, D-333) - CHECKER-B's own verification of the switch of a job's
self-end on low RAM, on the coordinator's COPY tmp/coordinator/low_ram/copy BEFORE the swap into tools/.

    python bench/verify/c705_low_ram.py static                 what the copy changes against the tree, read from the
                                                               two files themselves (no job, nothing is started)
    python bench/verify/c705_low_ram.py prepare                my own root tmp/checker-b/verify_c705/root with the
                                                               copy's three tools (hash for hash) and an empty swarm/
    python bench/verify/c705_low_ram.py measure [--only A,B]   the measurements: small sleeping jobs through THE COPY'S
                                                               tools/job.py inside my own root (a scratch swarm folder,
                                                               a made-up free memory of the PC) - start it as a job
    python bench/verify/c705_low_ram.py report                 results/verify/C-705.md from the raw output

Nothing here touches the project's swarm/ folder: every tool that is run is the copy's file inside my own root, whose
`swarm/` is a scratch folder; the PC's free memory is the file PCBX_TEST_MEMORY_FILE names (tools/swarm.py reads it
when it is set - the tool's own door for tests). The raw output: tmp/checker-b/verify_c705/static.json, measure.json.
"""
from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))          # c705_scenarios.py, c705_report.py beside this file
COPY = ROOT / "tmp" / "coordinator" / "low_ram" / "copy"
WORK = ROOT / "tmp" / "checker-b" / "verify_c705"
MINE = WORK / "root"                                   # my own root: tools/ (the copy's files), swarm/, tmp/
FILES = ("tools/job.py", "tools/swarm.py", "tools/progress_dashboard.py", "tests/test_job_tool.py", "tests/test_dashboard_live.py")
TOOLS = FILES[:3]
# what the accept calls 'everything else': the functions and constants of the gate and of the other ends of a job
GATE_NAMES = ("start_gate", "job_class", "word_for", "verifications_needing_a_checker", "pc_memory_mb", "judged_run",
              "jobs_rows", "LOW_RAM_MB", "LOW_RAM_S", "GATE_RAM_MB", "GATE_RAM_RUN_MB", "GATE_COMMIT_MB", "GATE_COMMIT_RUN_MB",
              "GATE_SUM_MB", "GATE_SUM_RUN_MB", "GATE_SUM_BUILDER_MB", "GATE_BUILDER_EXTRA_MB", "GATE_QUEUE", "RUN_MAX_MB",
              "LIGHT_MAX_MB", "QUIET_MAX_MB", "LIGHT_LIMIT_S", "JOB_UNBOUNDED_MB", "LIGHT_ROLES", "JOB_BEAT_S")
JOB_NAMES = ("EXIT_LIMIT", "EXIT_STOP", "EXIT_MEMORY", "EXIT_TWICE", "EXIT_PC", "BELOW_NORMAL", "POLL_S", "_refusal", "_judged",
             "_folder", "_owner", "_name", "stop", "watch", "_tasks")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def top_level(tree: ast.Module) -> Dict[str, ast.AST]:
    """name -> node of every function, class and plain assignment at the top of a module."""
    found: Dict[str, ast.AST] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            found[node.name] = node
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name):
                        found[name.id] = node
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            found[node.target.id] = node
    return found


def without_docstring(node: ast.AST) -> str:
    """The code of a node as a text that does not change with a docstring or a comment."""
    copy = ast.parse(ast.unparse(node)).body[0] if not isinstance(node, ast.Module) else ast.parse(ast.unparse(node))
    for inner in ast.walk(copy):
        body = getattr(inner, "body", None)
        if isinstance(inner, (ast.FunctionDef, ast.ClassDef, ast.Module)) and body and isinstance(body[0], ast.Expr) \
                and isinstance(getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
            inner.body = body[1:] or [ast.Pass()]
    return ast.dump(copy, include_attributes=False)


def statements(function: ast.FunctionDef) -> List[ast.stmt]:
    body = list(function.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    return body


def statement_changes(old: ast.FunctionDef, new: ast.FunctionDef) -> List[dict]:
    """What differs between the statements of two versions of one function, statement by statement (code only)."""
    first, second = statements(old), statements(new)
    left, right = [without_docstring(node) for node in first], [without_docstring(node) for node in second]
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=left, b=right, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        out.append({"what": tag, "old_lines": [first[i1].lineno, first[i2 - 1].end_lineno] if i2 > i1 else None,
                    "new_lines": [second[j1].lineno, second[j2 - 1].end_lineno] if j2 > j1 else None,
                    "old": [ast.unparse(node)[:400] for node in first[i1:i2]], "new": [ast.unparse(node)[:400] for node in second[j1:j2]],
                    "old_nodes": first[i1:i2], "new_nodes": second[j1:j2]})
    return out


def inner_function(function: ast.FunctionDef, name: str) -> ast.FunctionDef:
    return next(node for node in ast.walk(function) if isinstance(node, ast.FunctionDef) and node.name == name)


def static() -> dict:
    result: dict = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": {}, "findings": []}
    said = json.loads((COPY.parent / "copy_hashes.json").read_text(encoding="utf-8"))
    for name in FILES:
        result["files"][name] = {"tree": sha(ROOT / name)[:12], "copy": sha(COPY / name)[:12],
                                 "the_copy_is_what_was_named": sha(COPY / name) == said[name]["copy_sha256"],
                                 "the_tree_is_the_before": sha(ROOT / name) == said[name]["tree_sha256"]}
        lines_tree = (ROOT / name).read_text(encoding="utf-8").splitlines()
        lines_copy = (COPY / name).read_text(encoding="utf-8").splitlines()
        removed = sum(1 for line in difflib.ndiff(lines_tree, lines_copy) if line.startswith("- "))
        added = sum(1 for line in difflib.ndiff(lines_tree, lines_copy) if line.startswith("+ "))
        result["files"][name].update(lines_added=added, lines_removed=removed)

    # ---- tools/job.py: which top-level things differ in CODE, and inside `run` which statements
    tree_job, copy_job = (ast.parse((base / "tools/job.py").read_text(encoding="utf-8")) for base in (ROOT, COPY))
    top_tree, top_copy = top_level(tree_job), top_level(copy_job)
    changed = sorted(name for name in top_tree if name in top_copy and without_docstring(top_tree[name]) != without_docstring(top_copy[name]))
    result["job_py"] = {"top_level_changed_in_code": changed, "new": sorted(set(top_copy) - set(top_tree)),
                        "gone": sorted(set(top_tree) - set(top_copy)),
                        "named_things_unchanged": {name: (name in top_tree and name in top_copy and
                                                          without_docstring(top_tree[name]) == without_docstring(top_copy[name]))
                                                   for name in JOB_NAMES}}
    run_changes = statement_changes(top_tree["run"], top_copy["run"])
    result["job_py"]["run_statements"] = [{key: value for key, value in change.items() if not key.endswith("_nodes")} for change in run_changes]
    # the loop of a running job - its ends by the stop file, the time limit, the memory bound, low RAM: statement by statement
    loop_tree, loop_copy = (next(node for node in reversed(tree["run"].body) if isinstance(node, ast.While)) for tree in (top_tree, top_copy))
    loop_left, loop_right = [without_docstring(node) for node in loop_tree.body], [without_docstring(node) for node in loop_copy.body]
    result["job_py"]["loop_statements_of_the_tree"] = len(loop_left)
    result["job_py"]["loop_statements_changed"] = [
        {"what": tag, "old": [ast.unparse(node)[:500] for node in loop_tree.body[i1:i2]], "new": [ast.unparse(node)[:500] for node in loop_copy.body[j1:j2]]}
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=loop_left, b=loop_right, autojunk=False).get_opcodes() if tag != "equal"]
    # the rule itself: the nested function memory_is_short, statement by statement
    rule_changes = statement_changes(inner_function(top_tree["run"], "memory_is_short"), inner_function(top_copy["run"], "memory_is_short"))
    result["job_py"]["memory_is_short_statements"] = [{key: value for key, value in change.items() if not key.endswith("_nodes")}
                                                      for change in rule_changes]
    result["job_py"]["rule_only_insertions"] = all(change["what"] == "insert" or
                                                   (change["what"] == "replace" and all(text in "\n".join(change["new"]) for text in
                                                                                         ("low_since = None", "return ''")))
                                                   for change in rule_changes)
    old_rule = [without_docstring(node) for node in statements(inner_function(top_tree["run"], "memory_is_short"))]
    new_rule = [without_docstring(node) for node in statements(inner_function(top_copy["run"], "memory_is_short"))]
    kept = [text for text in old_rule if text in new_rule]
    result["job_py"]["rule_statements_of_the_tree"] = len(old_rule)
    result["job_py"]["rule_statements_kept_word_for_word"] = len(kept)
    # where the switch is asked: inside memory_is_short, which the loop calls at every look
    new_function = inner_function(top_copy["run"], "memory_is_short")
    asks = [node for node in ast.walk(new_function) if isinstance(node, ast.Call) and ast.unparse(node.func) == "swarm.low_ram_end_on"]
    outside = [node for node in ast.walk(top_copy["run"]) if isinstance(node, ast.Call) and ast.unparse(node.func).startswith("swarm.low_ram_end")
               and not (new_function.lineno <= node.lineno <= new_function.end_lineno)]
    calls = [node for node in ast.walk(top_copy["run"]) if isinstance(node, ast.Call) and ast.unparse(node.func) == "memory_is_short"]
    loops = [node for node in ast.walk(top_copy["run"]) if isinstance(node, ast.While)]
    result["job_py"]["switch_asked_inside_the_check"] = {"calls_inside_memory_is_short": [node.lineno for node in asks],
                                                         "calls_elsewhere_in_run": [node.lineno for node in outside],
                                                         "memory_is_short_called_at": [node.lineno for node in calls],
                                                         "inside_the_while_loop": all(any(loop.lineno <= node.lineno <= loop.end_lineno for loop in loops)
                                                                                      for node in calls)}

    # ---- tools/swarm.py: new, changed, and the gate untouched
    tree_swarm, copy_swarm = (ast.parse((base / "tools/swarm.py").read_text(encoding="utf-8")) for base in (ROOT, COPY))
    top_tree, top_copy = top_level(tree_swarm), top_level(copy_swarm)
    result["swarm_py"] = {"top_level_changed_in_code": sorted(name for name in top_tree if name in top_copy
                                                             and without_docstring(top_tree[name]) != without_docstring(top_copy[name])),
                          "new": sorted(set(top_copy) - set(top_tree)), "gone": sorted(set(top_tree) - set(top_copy)),
                          "named_things_unchanged": {name: (name in top_tree and name in top_copy and
                                                            without_docstring(top_tree[name]) == without_docstring(top_copy[name]))
                                                     for name in GATE_NAMES}}
    reader = top_copy.get("low_ram_end_read")
    result["swarm_py"]["the_reader_reads_the_file_at_each_call"] = bool(reader) and "read_bytes()" in ast.unparse(reader) \
        and not any(isinstance(node, (ast.Global, ast.Nonlocal)) for node in ast.walk(reader))
    for name in ("main",):
        if name in top_tree and name in top_copy:
            result["swarm_py"][f"{name}_statements"] = [{key: value for key, value in change.items() if not key.endswith("_nodes")}
                                                        for change in statement_changes(top_tree[name], top_copy[name])]

    # ---- tools/progress_dashboard.py
    tree_dash, copy_dash = (ast.parse((base / "tools/progress_dashboard.py").read_text(encoding="utf-8")) for base in (ROOT, COPY))
    top_tree, top_copy = top_level(tree_dash), top_level(copy_dash)
    result["dashboard_py"] = {"top_level_changed_in_code": sorted(name for name in top_tree if name in top_copy
                                                                 and without_docstring(top_tree[name]) != without_docstring(top_copy[name])),
                              "new": sorted(set(top_copy) - set(top_tree)), "gone": sorted(set(top_tree) - set(top_copy))}
    return result


def show_static(result: dict) -> None:
    print("the five files (sha256, 12 digits): tree / copy; the copy is what the coordinator named; the tree is the 'before'")
    for name, facts in result["files"].items():
        print(f"  {name:32s} {facts['tree']} / {facts['copy']}  named: {facts['the_copy_is_what_was_named']}  before: "
              f"{facts['the_tree_is_the_before']}  +{facts['lines_added']} -{facts['lines_removed']} lines")
    job = result["job_py"]
    print(f"tools/job.py - top-level things whose CODE differs: {job['top_level_changed_in_code']}; new: {job['new']}; gone: {job['gone']}")
    print(f"  unchanged by name: {sum(job['named_things_unchanged'].values())} of {len(job['named_things_unchanged'])}"
          + "".join(f"\n    CHANGED OR MISSING: {name}" for name, same in job["named_things_unchanged"].items() if not same))
    print(f"  statements of run() that differ: {len(job['run_statements'])}")
    for change in job["run_statements"]:
        print(f"    {change['what']:8s} tree lines {change['old_lines']} -> copy lines {change['new_lines']}")
        for text in change["old"]:
            print("      - " + text.replace("\n", "\n        ")[:300])
        for text in change["new"]:
            print("      + " + text.replace("\n", "\n        ")[:300])
    print(f"  the rule (memory_is_short): {job['rule_statements_kept_word_for_word']} of {job['rule_statements_of_the_tree']} statements of "
          f"the tree stand in the copy word for word; what differs:")
    for change in job["memory_is_short_statements"]:
        print(f"    {change['what']:8s} tree lines {change['old_lines']} -> copy lines {change['new_lines']}")
        for text in change["old"]:
            print("      - " + text.replace("\n", "\n        ")[:420])
        for text in change["new"]:
            print("      + " + text.replace("\n", "\n        ")[:420])
    print(f"  where the switch is asked: {job['switch_asked_inside_the_check']}")
    print(f"  the loop of a running job: {job['loop_statements_of_the_tree'] - sum(len(change['old']) for change in job['loop_statements_changed'])} of "
          f"{job['loop_statements_of_the_tree']} statements of the tree stand word for word; what differs:")
    for change in job["loop_statements_changed"]:
        for text in change["old"]:
            print("      - " + text.replace("\n", "\n        "))
        for text in change["new"]:
            print("      + " + text.replace("\n", "\n        "))
    swarm = result["swarm_py"]
    print(f"tools/swarm.py - top-level things whose CODE differs: {swarm['top_level_changed_in_code']}; new: {swarm['new']}; gone: {swarm['gone']}")
    print(f"  the gate, unchanged by name: {sum(swarm['named_things_unchanged'].values())} of {len(swarm['named_things_unchanged'])}"
          + "".join(f"\n    CHANGED OR MISSING: {name}" for name, same in swarm["named_things_unchanged"].items() if not same))
    print(f"  the reader opens the file at each call, no kept value: {swarm['the_reader_reads_the_file_at_each_call']}")
    for change in swarm.get("main_statements", []):
        print(f"  main(): {change['what']} tree lines {change['old_lines']} -> copy lines {change['new_lines']}")
    dash = result["dashboard_py"]
    print(f"tools/progress_dashboard.py - top-level things whose CODE differs: {dash['top_level_changed_in_code']}; new: {dash['new']}; gone: {dash['gone']}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("static", "prepare", "measure", "report"))
    parser.add_argument("--only", default="", help="measure: the scenarios to run, by name with commas (default: all)")
    args = parser.parse_args(argv)
    if args.command == "static":
        result = static()
        WORK.mkdir(parents=True, exist_ok=True)
        (WORK / "static.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        show_static(result)
        print(f"written: {(WORK / 'static.json').relative_to(ROOT).as_posix()}")
    elif args.command == "prepare":
        import c705_scenarios
        print(json.dumps(c705_scenarios.prepare(), indent=1))
    elif args.command == "measure":
        import c705_scenarios
        return c705_scenarios.measure([name for name in args.only.split(",") if name])
    elif args.command == "report":
        import c705_report
        return c705_report.report()
    return 0


if __name__ == "__main__":
    sys.exit(main())
