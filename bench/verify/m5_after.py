"""
bench/verify/m5_after.py - CHECKER-B's `after` check of the move M5 (B-339's two files) when it went into the tree in
ONE step with B-602's six files (the coordinator's line of 2026-12-04 21:40).

    .venv\\Scripts\\python.exe -B -u bench\\verify\\m5_after.py            -> results/verify_data/K-510/after_m5.json

K-510 said: the six tier 1 place rows on B-339's candidate (run `b339b_tier1_place`, engine 237d5883dcd6) move no
row. After a move of B-339's files ALONE the tree's engine hash would be that run's and the rows would count for the
tree by the plain equality of two hashes. Moved together with B-602 the hash cannot be equal: the benchmark's engine
fingerprint (bench/run_benchmark.py, fingerprint_parts) covers pcbx/ without checker/ and without tests/ - so
pcbx/plugin's push.py, README.md, action.py and launcher.py are in it. What is asked here instead, file by file:

  1, 2  ONLY WHEN THE STATE OF THE ROWS IS STILL THERE (run.json `state.path`; the runner removes a snapshot when its
     run has ended, so it usually is not): its engine fingerprint is the run's, and the tree's engine files are unlike
     it in EXACTLY B-602's four plugin files;
  3  the tree with those four files as they were before the move (their hashes were taken at 21:42:50, before the
     move) has the run's engine hash. The fingerprint is one hash over every (path, content hash) of the engine: when
     it comes out the run's with four entries put back, every other engine file of the tree - thermal.py with them -
     is byte for byte what the rows ran on;
  4  B-339's test file (not in a fingerprint) is the candidate's in the tree;
  5  no source of the engine, of the benchmark runner or of the judge imports pcbx.plugin - no benchmark row reaches
     the four files.

It reads files and starts nothing.
"""
from __future__ import annotations

import ast
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench import run_benchmark as runner                      # noqa: E402

RUN_ID = "b339b_tier1_place"
CANDIDATE = ROOT / "tmp" / "builder-c" / "engine_b339"
PLUGIN_FILES = ("pcbx/plugin/README.md", "pcbx/plugin/pcbx_kicad/action.py", "pcbx/plugin/pcbx_kicad/launcher.py",
                "pcbx/plugin/push.py")
THERMAL, THERMAL_TEST = "pcbx/place/thermal.py", "pcbx/tests/test_place_thermal.py"
BEFORE = ROOT / "tmp" / "checker-b" / "b602" / "tree_before_move" / "kept.json"
OUT = ROOT / "results" / "verify_data" / "K-510" / "after_m5.json"


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def one_hash(files: dict) -> str:
    return runner.fingerprint({"engine": files})["engine"]["sha256"]


def imports_of_the_plugin() -> dict:
    """Every .py of the engine (pcbx/ without plugin/ and tests/), of bench/ and of tools/ that imports pcbx.plugin or
    the package KiCad loads - read with `ast`."""
    found = {}
    folders = [ROOT / "pcbx", ROOT / "bench", ROOT / "tools"]
    read = 0
    for folder in folders:
        for path in sorted(folder.rglob("*.py")):
            relative = path.relative_to(ROOT).as_posix()
            if "__pycache__" in path.parts or "_runs" in path.parts or relative.startswith(("pcbx/plugin/", "pcbx/tests/")):
                continue
            try:
                parsed = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
            except SyntaxError:
                continue
            read += 1
            names = set()
            for node in ast.walk(parsed):
                if isinstance(node, ast.Import):
                    names.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    names.add(("." * node.level) + (node.module or ""))
                    names.update(alias.name for alias in node.names)
            hits = sorted(name for name in names if name.lstrip(".").split(".")[0] in ("plugin", "pcbx_kicad", "kipy")
                          or "pcbx.plugin" in name or name == "plugin")
            if hits:
                found[relative] = hits
    return {"files_read": read, "files_that_import_it": found}


def main() -> int:
    run = json.loads((runner.RUNS / RUN_ID / "run.json").read_text(encoding="utf-8"))
    then = run["fingerprint_start"]["engine"]["sha256"]
    state = ROOT / run["state"]["path"]
    now = runner.fingerprint_parts(ROOT)["engine"]
    before = json.loads(BEFORE.read_text(encoding="utf-8")) if BEFORE.is_file() else {"files": {}}
    as_before = dict(now)
    for name in PLUGIN_FILES:
        if name in before["files"]:
            as_before[name] = before["files"][name]
    imports = imports_of_the_plugin()
    engine_imports = {name: hits for name, hits in imports["files_that_import_it"].items() if name.startswith("pcbx/")}
    runner_imports = {name: hits for name, hits in imports["files_that_import_it"].items()
                      if not name.startswith(("pcbx/", "bench/verify/"))}
    out = {
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "run": RUN_ID, "engine_of_the_rows": then,
        "files_of_the_rows_engine": run["fingerprint_start"]["engine"]["files"],
        "engine_now": one_hash(now), "engine_files_now": len(now),
        "the_four_plugin_files_now": {name: now.get(name, "")[:12] for name in PLUGIN_FILES},
        "before_the_move": {"taken": before.get("taken"), "files": {name: before["files"].get(name, "")[:12] for name in PLUGIN_FILES}},
        "engine_with_the_four_as_before": one_hash(as_before),
        "3_the_tree_with_the_four_as_before_has_the_runs_hash": one_hash(as_before) == then
        and len(now) == run["fingerprint_start"]["engine"]["files"],
        "thermal": {"tree": sha(ROOT / THERMAL)[:12], "candidate": sha(CANDIDATE / THERMAL)[:12],
                    "laid_over_the_rows_state": (run["state"].get("candidate") or {}).get("laid_over_the_trees_snapshot", {}).get(THERMAL)},
        "thermal_test": {"tree": sha(ROOT / THERMAL_TEST)[:12], "candidate": sha(CANDIDATE / THERMAL_TEST)[:12]},
        "imports": imports, "5_no_engine_runner_or_judge_file_imports_the_plugin": not engine_imports and not runner_imports,
        "kept_state": run["state"]["path"], "kept_state_is_there": state.is_dir(),
    }
    out["3_thermal_is_the_candidates"] = len(set(out["thermal"].values())) == 1
    out["4_the_test_file_is_the_candidates"] = len(set(out["thermal_test"].values())) == 1
    different = None
    if state.is_dir():
        kept = runner.fingerprint_parts(state)["engine"]          # the names are those of the working tree
        different = sorted(name for name in now if name in kept and now[name] != kept[name])
        out.update({"kept_state_hash": one_hash(kept), "1_the_kept_state_is_the_runs": one_hash(kept) == then,
                    "different": different, "only_in_the_tree": sorted(set(now) - set(kept)),
                    "only_in_the_kept_state": sorted(set(kept) - set(now)),
                    "2_unlike_in_exactly_the_four_plugin_files": different == sorted(PLUGIN_FILES) and set(now) == set(kept)})
    out["ok"] = all(out[key] for key in out if key[:2] in ("1_", "2_", "3_", "4_", "5_"))
    out["sentence"] = (
        f"the tree's engine hash is {out['engine_now'][:12]} ({len(now)} files), the rows of `{RUN_ID}` ran in {then[:12]}; with "
        f"B-602's four plugin files as they were before the move ({', '.join(out['before_the_move']['files'].values())}; taken "
        f"{out['before_the_move']['taken']}) the tree's engine hash is {out['engine_with_the_four_as_before'][:12]}; thermal.py "
        f"{out['thermal']['tree']} = the candidate's {out['thermal']['candidate']} = what was laid over the rows' state "
        f"{out['thermal']['laid_over_the_rows_state']}; test_place_thermal.py {out['thermal_test']['tree']} = the candidate's "
        f"{out['thermal_test']['candidate']}; files of the engine, the runner or the judge that import pcbx.plugin: "
        f"{sorted(engine_imports) + sorted(runner_imports) or 'none'} ({imports['files_read']} files read)"
        + (f"; against the kept state, file by file, unlike: {different}" if different is not None else
           "; the rows' own state folder is gone (the runner removes a snapshot when its run has ended)") + ": "
        + ("THE ROWS COUNT FOR THE TREE - it is the state they ran in plus four files of the plugin that no row reaches"
           if out["ok"] else "NOT as expected - read after_m5.json"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{time.strftime('%H:%M:%S')} {out['sentence']}")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
