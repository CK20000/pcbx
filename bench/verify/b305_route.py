"""
bench/verify/b305_route.py - CHECKER-B's own measurement for the verification of task B-305 (`pcbx route` end to
end, BUILDER-A: pcbx/route/run.py).

    python bench/verify/b305_route.py rows [--rows a,b] [--limit 600] [--jobs 2] [--load "..."] [--engine DIR]
    python bench/verify/b305_route.py probes [--only exit2,limit,default_out,same,nets,injected] [--load "..."] [--engine DIR]
    python bench/verify/b305_route.py report --verdict V --summary S [--history H]      -> results/verify/B-305.md

The accept text (swarm/TASKS.json, B-305): "INTERFACES 5.6; on the tier 1 route rows: result board, report.md,
run.json, CSVs, before/after PNG; exit codes as specified; the input is never written (hash checked)".

What is measured, with nothing of the BUILDER's tests and without its report:

  rows     `python -m pcbx route <copy of the frozen stage folder>/<stem>.kicad_pro --out <dir> --time-limit N` on the
           nine tier 1 route rows, every call from ONE snapshot of the engine (the way the benchmark runs a row).
           Per row: the process's exit code and wall clock; every file of the input copy against the frozen hashes;
           the files of the run folder (INTERFACES 5.6); run.json key by key; KiCad's own count of the open
           connections and the open nets of the result (zones filled by KiCad, DRC under the project of the INPUT)
           against `connections_open` / `nets_open` and against the exit code; open_nets.csv (14 columns, a blocker
           class of knowledge/recovery.yaml, two fixes, a row for every open net); deviations.csv (10 columns, the
           kinds of 5.6, as many rows as run.json says); the two pictures; `new_items` against the copper that the
           result has and the input has not; KiCad loads the result with the project files that lie beside it.
  probes   exit code 2 (five inputs that cannot be used: one line on stderr, no traceback, no board, input untouched);
           `--time-limit` (the run ends inside its limit and still writes its best state); the default `--out`;
           the same input and seed twice (the same bytes); `--nets`; `injected`: exit codes 3 and 4.

Exit codes 3 (refused by the gate) and 4 (internal error) cannot be provoked by an input. The probe `injected`
reaches them without changing a file of the engine: one call gets a stand-in through its environment (INJECTION
below) that replaces the gate's verdict by a refusal, or makes finish() fail. What the command does then is judged.

`--engine DIR`: a kept copy of an earlier snapshot instead of a new one - so that the rows and the probes of one
verification judge ONE state of the engine although the working tree moves on under another task meanwhile.

Data: results/verify_data/B-305/*.json; scratch: tmp/checker-b/verify_b305/.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench import run_benchmark as runner                         # noqa: E402  (snapshot, copies, hashes: my own)

DATA = ROOT / "results" / "verify_data" / "B-305"
SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b305"
EVIDENCE = ROOT / "results" / "verify" / "B-305.md"
UNDER_TEST = ("pcbx/route/run.py", "pcbx/run.py", "pcbx/cli.py", "pcbx/route/__init__.py")
RUN_KEYS = ("schema", "command", "input", "input_sha256", "result", "started", "seconds", "backend", "seed",
            "connections_total", "connections_open", "nets_open", "new_items", "moved_parts", "deviations", "gate",
            "improvements", "versions", "exit_code")
OPEN_COLUMNS = ["net", "class", "gap_mm", "end_a", "end_b", "layer_a", "layer_b", "blocker_class", "blocker", "fix_1",
                "fix_1_cost", "fix_2", "fix_2_cost", "tries"]
DEVIATION_COLUMNS = ["time", "stage", "net_or_part", "kind", "item", "other", "value", "limit", "reason",
                     "recovery_step"]
DEVIATION_KINDS = {"neck", "nudge", "part_move", "part_rotate", "via_in_pad", "layer", "reference", "rule_suggestion",
                   "other"}
PLAIN_FILES = ("report.md", "run.json", "deviations.csv", "open_nets.csv", "before.png", "after.png", "classes.json",
               "currents.yaml", "rules.json", "layer_plan.json", ".pcbx_run")

# Exit codes 3 and 4 cannot be provoked by an input. For the probe `injected` the engine itself is NOT changed: one
# call of `python -m pcbx route` gets this file as `sitecustomize` through its environment; when `pcbx.run` is
# imported it replaces ONE thing in that process - the verdict of the gate by a refusal just before finish(), or an
# open net that has no row, or an exception in finish(). What the command then does - exit code, what is written,
# what is not - is the engine's own code. The processes the run starts itself do not get the injection.
INJECTION = r'''
import os
import sys

WHAT = os.environ.pop("PCBX_VERIFY_B305_INJECT", "")
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["PYTHONPATH"] = os.pathsep.join(entry for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep)
                                           if entry and os.path.abspath(entry) != HERE)
if not os.environ["PYTHONPATH"]:
    del os.environ["PYTHONPATH"]


def patch(module):
    run_class = module.Run
    if WHAT == "refuse":
        real_finish = run_class.finish

        def refused(verdict):
            return dict(verdict, ok=False, kind="gate", breaks=list(verdict.get("breaks") or []) + [
                {"rule": "HR-INJECTED", "detail": "a refusal put in by the verification of B-305"}])

        def finish(self):
            from pcbx import gate
            if getattr(self, "_judged", None) is not None:
                self._judged = dict(self._judged, verdict=refused(self._judged["verdict"]))
            # since B-311 the route stage asks the judge itself before finish() (Run.judge) and finish() takes the
            # verdict of the candidate's bytes from the run's memory of verdicts: the refusal is put in there too
            verdicts = getattr(self, "_verdicts", None)
            if isinstance(verdicts, dict):
                for key in list(verdicts):
                    verdicts[key] = refused(verdicts[key])
            real_judge = gate.judge
            gate.judge = lambda *args, **kwargs: refused(real_judge(*args, **kwargs))
            return real_finish(self)

        run_class.finish = finish
    elif WHAT == "open_net_without_row":
        real_take = run_class._take_kicads_count

        def take(self, by_net):
            real_take(self, by_net)
            self._connections["nets_open"] = list(self._connections["nets_open"] or []) + ["/NET_PUT_IN_BY_THE_VERIFICATION"]
            self.rows_for_open = None          # ... and the stage cannot write the missing row (it would: seen 16:44)

        run_class._take_kicads_count = take
    elif WHAT == "raise":
        def finish(self):
            raise RuntimeError("an error put in by the verification of B-305")

        run_class.finish = finish


if WHAT:
    import importlib.abc
    import importlib.util

    class Hook(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path, target=None):
            if name != "pcbx.run":
                return None
            sys.meta_path.remove(self)
            spec = importlib.util.find_spec(name)
            if spec is None or spec.loader is None:
                return None
            real_exec = spec.loader.exec_module

            def exec_module(module):
                real_exec(module)
                patch(module)

            spec.loader.exec_module = exec_module
            return spec

    sys.meta_path.insert(0, Hook())
'''


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=1, default=str)
        handle.write("\n")


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def tier_one_rows() -> List[dict]:
    manifest = read_json(ROOT / "bench" / "manifest.json")
    return [row for row in manifest["rows"] if row["stage"] == "route" and row["tier"] == 1]


def blocker_classes() -> List[str]:
    import yaml
    data = yaml.safe_load((ROOT / "knowledge" / "recovery.yaml").read_text(encoding="utf-8"))
    return sorted(data.get("blocker_classes") or {})


def folder_hashes(folder: Path, skip: str = "") -> Dict[str, str]:
    return {path.relative_to(folder).as_posix(): sha256(path) for path in sorted(folder.rglob("*"))
            if path.is_file() and not (skip and path.relative_to(folder).parts[0] == skip)}


def start(bench: runner.Bench, arguments: List[str], log: Path, limit_s: float, env: Optional[dict] = None) -> dict:
    """`python -m pcbx <arguments>` in the state the bench executes (its snapshot), as the benchmark starts a row.
    -> exit code, wall clock, the output. `env`: additions to the environment of that one call."""
    log.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    ended = False
    try:
        done = subprocess.run([runner.PYTHON, "-m", "pcbx"] + arguments, cwd=str(bench.engine_root),
                              env=dict(bench.env, **env) if env else bench.env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=limit_s,
                              creationflags=runner.NO_WINDOW)
        code, out, err = done.returncode, done.stdout or "", done.stderr or ""
    except subprocess.TimeoutExpired as error:               # the script's own guard, far beyond every limit
        ended, code = True, None
        out = error.stdout if isinstance(error.stdout, str) else (error.stdout or b"").decode("utf-8", "replace")
        err = error.stderr if isinstance(error.stderr, str) else (error.stderr or b"").decode("utf-8", "replace")
    seconds = round(time.time() - started, 1)
    log.write_text(f"$ python -m pcbx {' '.join(arguments)}\n--- exit {code}, {seconds} s\n--- stdout\n{out[-6000:]}\n"
                   f"--- stderr\n{err[-6000:]}\n", encoding="utf-8")
    return {"exit_code": code, "seconds": seconds, "ended_by_the_script": ended, "stdout_tail": out[-1500:],
            "stderr": err[-3000:], "stderr_lines": [line for line in err.splitlines() if line.strip()]}


def kicad_numbers(board: Path, context: Optional[Path], work: Path) -> dict:
    """KiCad's own numbers of a board: zones filled by KiCad, its DRC under the project of `context` (None: the
    project files beside the board itself)."""
    from pcbx.checker import drc
    shutil.rmtree(work, ignore_errors=True)
    started = time.time()
    try:
        result = drc.run(board, parity=False, refill=True, work_dir=work, context_of=context)
    except Exception as error:                               # KiCad could not load it: that is a finding
        return {"loaded": False, "error": f"{type(error).__name__}: {str(error)[:300]}"}
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {"loaded": True, "unconnected": result["unconnected"], "open_nets": sorted(result["unconnected_by_net"]),
            "errors": result["errors"], "errors_by_type": dict(result["errors_by_type"]),
            "scored_errors_by_type": dict(result.get("scored_errors_by_type") or {}),
            "seconds": round(time.time() - started, 1)}


def copper_ids(board_path: Path) -> Dict[str, set]:
    from pcbx.board import Board
    board = Board.load(board_path)
    return {"tracks": {track.uuid for track in board.tracks}, "vias": {via.uuid for via in board.vias},
            "zones": {zone.uuid for zone in board.zones}}


def read_csv(path: Path) -> dict:
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.reader(handle)
            lines = list(reader)
    except (OSError, csv.Error, UnicodeError) as error:
        return {"error": f"{type(error).__name__}: {error}", "header": [], "rows": []}
    header = lines[0] if lines else []
    return {"header": header, "rows": [dict(zip(header, line)) for line in lines[1:] if any(cell.strip() for cell in line)]}


def png_facts(path: Path) -> dict:
    try:
        from PIL import Image
        with Image.open(path) as image:
            image.load()
            return {"ok": image.format == "PNG" and min(image.size) > 0, "size": list(image.size), "bytes": path.stat().st_size,
                    "sha256": sha256(path)}
    except Exception as error:
        return {"ok": False, "error": f"{type(error).__name__}: {str(error)[:120]}"}


# --------------------------------------------------------------------------------------------- the project files
FILES_POINT = "the run folder has the files of INTERFACES 5.6 (project and rules file: where there is one to carry)"
CARRY_POINT = "the project files beside the result carry the input's project and what rules.json adds"
OLD_PROJECT_POINTS = ("the run folder has the files of INTERFACES 5.6", "the rules file lies beside the result (<stem>.kicad_dru)")


def project_facts(in_dir: Path, out_dir: Path, stem: str) -> dict:
    """What the input brought as a project, what pcbx's own rules (rules.json) add, and what lies beside the
    result."""
    rules = read_json(out_dir / "rules.json") or {}
    in_pro, out_pro = in_dir / f"{stem}.kicad_pro", out_dir / f"{stem}.kicad_pro"
    out_dru = out_dir / f"{stem}.kicad_dru"
    try:
        dru_text = out_dru.read_text(encoding="utf-8", errors="replace") if out_dru.is_file() else ""
    except OSError:
        dru_text = ""

    def class_names(path: Path) -> List[str]:
        data = read_json(path) or {}
        return [str(entry.get("name")) for entry in ((data.get("net_settings") or {}).get("classes") or [])]

    added_classes = [str(entry.get("name")) for entry in rules.get("netclasses") or []]
    added_rules = [str(entry.get("name")) for entry in rules.get("custom_rules") or []]
    classes_in, classes_out = class_names(in_pro), class_names(out_pro)
    return {"input_has_pro": in_pro.is_file(), "input_has_dru": (in_dir / f"{stem}.kicad_dru").is_file(),
            "out_has_pro": out_pro.is_file(), "out_has_dru": out_dru.is_file(),
            "out_pro_is_input_pro": in_pro.is_file() and out_pro.is_file() and in_pro.read_bytes() == out_pro.read_bytes(),
            "rules_netclasses": len(added_classes), "rules_custom_rules": len(added_rules),
            "rules_emitted": rules.get("emitted"),
            "rules_in_dru": dru_text.count("(rule "),
            "custom_rules_not_in_dru": [name for name in added_rules if f'"{name}"' not in dru_text][:10],
            "netclasses_not_in_pro": [name for name in added_classes if name not in classes_out][:10],
            "input_classes_not_in_out": [name for name in classes_in if name not in classes_out][:10]}


def project_points(project: dict, stem: str, missing_plain: List[str]) -> List[dict]:
    """The two points about the project files, from the facts of one run folder.

    HOW 5.6 IS READ HERE. Its letter is `<stem>.kicad_pcb (+ .kicad_pro, .kicad_dru, schematic)` - "so KiCad opens
    it as a project" (the CLI section). An input of the benchmark can be a bare board (no project file), and no
    input of the tier 1 rows has a rules file. I judge what the files are FOR: nothing that governs the board may
    be missing beside the result - the input's project file is there, and what pcbx's own rules add (net classes
    in a project file, custom rules in a rules file) is there, name by name. Where there is nothing to carry, a
    file that is not written is not counted as missing; how often the letter is not met is reported separately."""
    pro_needed = project["input_has_pro"] or project["rules_netclasses"] > 0
    dru_needed = project["input_has_dru"] or project["rules_custom_rules"] > 0
    missing = list(missing_plain)
    if pro_needed and not project["out_has_pro"]:
        missing.append(f"{stem}.kicad_pro")
    if dru_needed and not project["out_has_dru"]:
        missing.append(f"{stem}.kicad_dru")
    lost = []
    if project["input_has_pro"] and project["rules_netclasses"] == 0 and not project["out_pro_is_input_pro"]:
        lost.append("the project file is not the input's although rules.json adds no class")
    for key, what in (("custom_rules_not_in_dru", "custom rules of rules.json not in the rules file"),
                      ("netclasses_not_in_pro", "net classes of rules.json not in the project file"),
                      ("input_classes_not_in_out", "net classes of the input's project not in the result's")):
        if project.get(key):
            lost.append(f"{what}: {', '.join(project[key][:4])}")
    detail = (f"input: project file {'yes' if project['input_has_pro'] else 'no'}, rules file "
              f"{'yes' if project['input_has_dru'] else 'no'}; rules.json adds {project['rules_netclasses']} net classes, "
              f"{project['rules_custom_rules']} custom rules; beside the result: project file "
              f"{'yes' if project['out_has_pro'] else 'no'}, rules file {'yes' if project['out_has_dru'] else 'no'}")
    return [{"point": FILES_POINT, "ok": not missing, "detail": ", ".join(missing)[:400]},
            {"point": CARRY_POINT, "ok": not lost, "detail": ("; ".join(lost) + " | " if lost else "") + detail}]


# --------------------------------------------------------------------------------------------- one run folder
def judge_run(row: dict, in_dir: Path, out_dir: Path, call: dict, classes_known: List[str]) -> dict:
    """Everything INTERFACES 5.6 says about a run folder, measured on the folder a call left."""
    stem = Path(row["input"]).stem
    input_board, result = in_dir / f"{stem}.kicad_pcb", out_dir / f"{stem}.kicad_pcb"
    facts: dict = {"row": row["id"], "made": now(), "exit_code": call["exit_code"], "seconds": call["seconds"],
                   "time_limit_s": call.get("time_limit_s"), "stderr_lines": call["stderr_lines"][:6]}
    points: List[dict] = []

    def point(name: str, ok, detail: str = "") -> None:
        points.append({"point": name, "ok": bool(ok), "detail": str(detail)[:400]})

    changes = runner.input_changes(row, in_dir)
    touched = [change for change in changes if not change.startswith("added: ")]
    facts["input_changes"] = changes[:12]
    point("the input copy has the frozen hashes after the run", not touched, "; ".join(touched[:5]))
    point("nothing was written beside the input", not [c for c in changes if c.startswith("added: ")],
          "; ".join(changes[:5]))
    present = sorted(path.name for path in out_dir.iterdir()) if out_dir.is_dir() else []
    facts["out_files"] = present
    has_board = result.is_file()
    facts["board"] = has_board
    run = read_json(out_dir / "run.json") or {}
    facts["run_keys_missing"] = [key for key in RUN_KEYS if key not in run]
    facts["run_keys_more"] = sorted(set(run) - set(RUN_KEYS))
    point("run.json has every key of INTERFACES 5.6", not facts["run_keys_missing"], ", ".join(facts["run_keys_missing"]))
    if run:
        point("run.json: schema 1, command route", run.get("schema") == 1 and run.get("command") == "route",
              f"schema {run.get('schema')}, command {run.get('command')}")
        point("run.json: exit_code is the exit code of the process", run.get("exit_code") == call["exit_code"],
              f"{run.get('exit_code')} / {call['exit_code']}")
        point("run.json: input_sha256 is the SHA-256 of the input board", run.get("input_sha256") == sha256(input_board),
              str(run.get("input_sha256"))[:16])
        point("run.json: result names the board file", run.get("result") == f"{stem}.kicad_pcb", str(run.get("result")))
        gate = run.get("gate")
        facts["gate"] = gate if not isinstance(gate, dict) else {"ok": gate.get("ok"),
                                                                 "breaks": [str((entry or {}).get("rule") if isinstance(entry, dict) else entry)
                                                                            for entry in (gate.get("breaks") or [])][:8]}
        point("run.json: gate is {ok, breaks} of the judge, not 'drc only'", isinstance(gate, dict) and "ok" in gate
              and "breaks" in gate, str(gate)[:80])
        improvements = run.get("improvements")
        point("run.json: improvements has kept / trying / used", isinstance(improvements, dict)
              and all(key in improvements for key in ("kept", "trying", "used")), str(improvements)[:80])
        versions = run.get("versions") or {}
        point("run.json: versions names pcbx and KiCad", bool(versions.get("pcbx")) and bool(versions.get("kicad")),
              str(versions)[:80])
        facts.update({"backend": run.get("backend"), "seed": run.get("seed"), "connections_total": run.get("connections_total"),
                      "connections_open": run.get("connections_open"), "nets_open": len(run.get("nets_open") or []),
                      "deviations": run.get("deviations"), "manifest_connections": row.get("connections_total"),
                      "manifest_open_after_fill": row.get("unconnected_filled")})
    needed = [f"{stem}.kicad_pcb"] + list(PLAIN_FILES)
    schematics = sorted(path.name for path in in_dir.glob("*.kicad_sch"))
    facts["missing_files"] = [name for name in needed + schematics if name not in present]
    facts["has_dru"] = f"{stem}.kicad_dru" in present
    # the project files: what the input brought, what pcbx's own rules ask for, what lies beside the result
    facts["project"] = project_facts(in_dir, out_dir, stem)
    points.extend(project_points(facts["project"], stem, facts["missing_files"]))
    if has_board:
        mine = kicad_numbers(result, input_board, SCRATCH / "drc" / f"{row['id']}_judge")
        own = kicad_numbers(result, None, SCRATCH / "drc" / f"{row['id']}_own")
        before = kicad_numbers(input_board, None, SCRATCH / "drc" / f"{row['id']}_input")
        facts.update({"kicad": mine, "kicad_own_project": {key: own.get(key) for key in ("loaded", "unconnected", "errors", "error")},
                      "kicad_input": {key: before.get(key) for key in ("loaded", "unconnected", "errors", "errors_by_type")}})
        point("KiCad loads the result under the project of the input", mine.get("loaded"), mine.get("error", ""))
        point("KiCad loads the result with the project files beside it", own.get("loaded"), own.get("error", ""))
        if mine.get("loaded") and run:
            point("connections_open is KiCad's count of unconnected items", run.get("connections_open") == mine["unconnected"],
                  f"run.json {run.get('connections_open')}, KiCad {mine['unconnected']}")
            point("nets_open is KiCad's list of open nets", sorted(run.get("nets_open") or []) == mine["open_nets"],
                  f"run.json {len(run.get('nets_open') or [])} nets, KiCad {len(mine['open_nets'])}: "
                  + ", ".join(sorted(set(run.get("nets_open") or []) ^ set(mine["open_nets"]))[:6]))
            gate_ok = isinstance(run.get("gate"), dict) and run["gate"].get("ok") is True
            if call["exit_code"] == 0:
                point("exit code 0: nothing open and the gate passed", mine["unconnected"] == 0 and gate_ok,
                      f"KiCad counts {mine['unconnected']} open, gate ok {gate_ok}")
            elif call["exit_code"] == 1:
                point("exit code 1: open connections (or failed checks), a valid result", mine["unconnected"] > 0 or not gate_ok
                      or bool(run.get("checks_failed")), f"KiCad counts {mine['unconnected']} open, gate ok {gate_ok}")
            if before.get("loaded"):
                more = {kind: [before["errors_by_type"].get(kind, 0), count] for kind, count in mine["errors_by_type"].items()
                        if count > before["errors_by_type"].get(kind, 0)}
                facts["errors_added"] = more
                point("no DRC error type has more errors than the filled input (HR-OUT-03, my count)", not more, str(more)[:200])
        ids_in, ids_out = copper_ids(input_board), copper_ids(result)
        laid = {kind: ids_out[kind] - ids_in[kind] for kind in ("tracks", "vias", "zones")}
        named = {kind: set((run.get("new_items") or {}).get(kind) or []) for kind in ("tracks", "vias", "zones")}
        facts["new_items"] = {kind: {"in_the_board": len(laid[kind]), "in_run_json": len(named[kind]),
                                     "not_named": len(laid[kind] - named[kind]), "named_not_there": len(named[kind] - laid[kind])}
                              for kind in ("tracks", "vias", "zones")}
        point("new_items names exactly the tracks and vias the result has and the input has not",
              all(laid[kind] == named[kind] for kind in ("tracks", "vias")), str(facts["new_items"])[:300])
        facts["removed_from_input"] = {kind: len(ids_in[kind] - ids_out[kind]) for kind in ("tracks", "vias", "zones")}
    opens = read_csv(out_dir / "open_nets.csv")
    facts["open_nets_csv"] = {"header_ok": opens["header"] == OPEN_COLUMNS, "rows": len(opens["rows"]), "error": opens.get("error")}
    point("open_nets.csv has the 14 columns of 5.6", opens["header"] == OPEN_COLUMNS, ", ".join(opens["header"])[:200])
    bad_class = sorted({line.get("blocker_class", "") for line in opens["rows"]} - set(classes_known))
    point("open_nets.csv: every blocker class is one of knowledge/recovery.yaml", not bad_class, ", ".join(bad_class)[:200])
    one_fix = [line.get("net", "") for line in opens["rows"] if not (line.get("fix_1", "").strip() and line.get("fix_2", "").strip())]
    point("open_nets.csv: two fixes in every row (HR-OUT-04)", not one_fix, f"{len(one_fix)} rows: " + ", ".join(one_fix[:5]))
    if has_board and (facts.get("kicad") or {}).get("loaded"):
        logged = {line.get("net", "") for line in opens["rows"]}
        unlogged = [net for net in facts["kicad"]["open_nets"] if net not in logged]
        facts["open_nets_csv"]["nets_not_logged"] = unlogged[:10]
        point("open_nets.csv: a row for every net KiCad lists as open (HR-OUT-04)", not unlogged,
              f"{len(unlogged)} of {len(facts['kicad']['open_nets'])}: " + ", ".join(unlogged[:5]))
    deviations = read_csv(out_dir / "deviations.csv")
    kinds = sorted({line.get("kind", "") for line in deviations["rows"]})
    facts["deviations_csv"] = {"header_ok": deviations["header"] == DEVIATION_COLUMNS, "rows": len(deviations["rows"]),
                               "kinds": kinds, "error": deviations.get("error")}
    point("deviations.csv has the 10 columns of 5.6", deviations["header"] == DEVIATION_COLUMNS,
          ", ".join(deviations["header"])[:200])
    point("deviations.csv: every kind is one of 5.6", set(kinds) <= DEVIATION_KINDS, ", ".join(kinds)[:200])
    if run:
        point("deviations.csv has as many rows as run.json says", run.get("deviations") == len(deviations["rows"]),
              f"run.json {run.get('deviations')}, file {len(deviations['rows'])}")
    pictures = {name: png_facts(out_dir / name) for name in ("before.png", "after.png")}
    facts["pictures"] = pictures
    point("before.png and after.png are PNG pictures", all(entry.get("ok") for entry in pictures.values()), str(pictures)[:200])
    if has_board and facts.get("new_items", {}).get("tracks", {}).get("in_the_board"):
        point("after.png is not before.png when copper was laid", pictures["before.png"].get("sha256") != pictures["after.png"].get("sha256"))
    report = (out_dir / "report.md").read_text(encoding="utf-8", errors="replace") if (out_dir / "report.md").is_file() else ""
    facts["report"] = {"characters": len(report), "lines": len(report.splitlines()),
                       "says": {word: bool(re.search(pattern, report, re.I)) for word, pattern in (
                           ("open", r"\bopen\b"), ("deviation", r"deviation"), ("layer plan", r"layer plan"),
                           ("seconds", r"\d+(\.\d+)? ?s\b"))}}
    point("report.md says the numbers, the open nets, the deviations, the layer plan and the times (words found)",
          len(report) > 400 and all(facts["report"]["says"].values()), str(facts["report"])[:200])
    for name in ("classes.json", "rules.json", "layer_plan.json"):
        point(f"{name} is JSON with schema 1", (read_json(out_dir / name) or {}).get("schema") == 1)
    facts["points"] = points
    facts["failed"] = [entry["point"] for entry in points if not entry["ok"]]
    return facts


def engine_identity(bench: runner.Bench, parts: dict) -> dict:
    root = Path(bench.engine_root)
    return {"root": runner.relative(root), "engine": runner.fingerprint(parts)["engine"],
            "files": {name: sha256(root / name)[:16] for name in UNDER_TEST if (root / name).is_file()}}


@contextlib.contextmanager
def engine(bench: runner.Bench, name: str, kept: str = ""):
    """The state every call of one command runs: a new snapshot of the engine as it is now (deleted afterwards) -
    or, with `kept`, a copy of an EARLIER snapshot that I put aside (it is left alone here). The second is for a
    verification whose parts cannot all run at once while the working tree moves on under another task: the rows
    and the probes then judge one state, and the evidence can say which."""
    if not kept:
        with runner.engine_state(bench, name, True) as (state, parts):
            yield state, parts
        return
    root = Path(kept)
    root = root if root.is_absolute() else ROOT / root
    if not (root / "pcbx" / "route" / "run.py").is_file():
        raise SystemExit(f"{kept}: no copy of the engine (pcbx/route/run.py is not there)")
    bench.engine_root = root
    try:
        yield ({"snapshot": True, "kept": True, "root": runner.relative(root),
                "files": sum(1 for path in root.rglob("*") if path.is_file())},
               runner.fingerprint_parts(root, judge=bench.judge))
    finally:
        bench.engine_root = ROOT


def counted(value):
    """run.json gives the nets of backend_result as counts; a backend's own result gives lists. -> a number or None"""
    if isinstance(value, (list, tuple, set, dict)):
        return len(value)
    return value if isinstance(value, (int, float)) else None


# --------------------------------------------------------------------------------------------- the nine rows
def rows(chosen: Optional[List[str]], limit: int, jobs: int, load: str, kept_engine: str = "", backend: str = "") -> int:
    """`backend`: the same rows with `--backend NAME` (own | best | a backend's name); their facts go to a data file
    of their own (rows_backend_<NAME>.json), with one point more: run.json carries `backend_result` {ok, backend,
    tried} (INTERFACES 5.6); which backend run.json names is recorded, not judged."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    wanted = [row for row in tier_one_rows() if not chosen or row["id"] in chosen]
    classes_known = blocker_classes()
    bench = runner.Bench()
    data_file = DATA / ("rows.json" if not backend else f"rows_backend_{backend}.json")
    scratch_name = "rows" if not backend else f"rows_{backend}"
    stored = read_json(data_file, {}) or {}
    kept = {entry["row"]: entry for entry in stored.get("rows", [])}
    with engine(bench, "verify_b305_" + scratch_name, kept_engine) as (state, parts):
        identity = engine_identity(bench, parts)
        print(f"{'kept copy of a snapshot' if state.get('kept') else 'snapshot'} {state['root']} ({state['files']} files); "
              f"engine {identity['engine']['sha256'][:12]}; run.py {identity['files'].get('pcbx/route/run.py')}", flush=True)

        def one(row: dict) -> dict:
            work = SCRATCH / scratch_name / row["id"]
            shutil.rmtree(work, ignore_errors=True)
            in_dir, out_dir = work / "in", work / "out"
            board = runner.copy_stage(row, in_dir)
            project = in_dir / f"{board.stem}.kicad_pro"
            target = project if project.is_file() else board
            call = start(bench, ["route", str(target), "--out", str(out_dir), "--time-limit", str(limit)]
                         + (["--backend", backend] if backend else []), work / "call.log", limit + 120)
            call["time_limit_s"] = limit
            facts = judge_run(row, in_dir, out_dir, call, classes_known)
            facts.update({"engine": identity, "load": load, "over_limit": call["seconds"] > limit,
                          "ended_by_the_script": call["ended_by_the_script"]})
            if backend:
                run = read_json(out_dir / "run.json") or {}
                result = run.get("backend_result")
                tried = (result or {}).get("tried") if isinstance(result, dict) else None
                facts["asked_backend"] = backend
                facts["backend_result"] = None if not isinstance(result, dict) else {
                    "ok": result.get("ok"), "backend": result.get("backend"), "seconds": result.get("seconds"),
                    "limit_s": result.get("limit_s"), "routed_nets": counted(result.get("routed_nets")),
                    "failed_nets": counted(result.get("failed_nets")), "stripped_nets": counted(result.get("stripped_nets")),
                    "tried": [{"backend": entry.get("backend"), "why": str(entry.get("why"))[:120]}
                              for entry in tried] if isinstance(tried, list) else tried}
                more = [{"point": "run.json: backend_result is there with --backend (ok, backend, tried)",
                         "ok": isinstance(result, dict) and all(key in result for key in ("ok", "backend", "tried")),
                         "detail": str(result)[:200]}]
                facts["points"] = facts["points"] + more
                facts["failed"] = [entry["point"] for entry in facts["points"] if not entry["ok"]]
            shutil.rmtree(work, ignore_errors=True)
            return facts

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            for facts in pool.map(one, wanted):
                kept[facts["row"]] = facts
                kicad = facts.get("kicad") or {}
                print(f"  {facts['row']:<30} exit {facts['exit_code']}  {facts['seconds']:>6} s  open by KiCad "
                      f"{kicad.get('unconnected')} of {facts.get('manifest_connections')}  points failed "
                      f"{len(facts['failed'])}: {'; '.join(facts['failed'])[:230]}", flush=True)
                write_json(data_file, {"made": now(), "backend": backend or None, "rows": list(kept.values())})
    return 0


# --------------------------------------------------------------------------------------------- the probes
def probes(only: Optional[List[str]], load: str, kept_engine: str = "") -> int:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    manifest = {row["id"]: row for row in tier_one_rows()}
    small, medium = manifest["synth_led_2layer.route"], manifest["public_devobordo.route"]
    bench = runner.Bench()
    stored = read_json(DATA / "probes.json", {}) or {}
    results: dict = dict(stored.get("probes") or {})

    def want(name: str) -> bool:
        return not only or name in only

    with engine(bench, "verify_b305_probes", kept_engine) as (state, parts):
        identity = engine_identity(bench, parts)
        print(f"{'kept copy of a snapshot' if state.get('kept') else 'snapshot'} {state['root']}; engine "
              f"{identity['engine']['sha256'][:12]}; run.py {identity['files'].get('pcbx/route/run.py')}", flush=True)

        def stage(tag: str, row: dict) -> tuple:
            work = SCRATCH / "probes" / tag
            shutil.rmtree(work, ignore_errors=True)
            board = runner.copy_stage(row, work / "in")
            return work, board

        if want("exit2"):
            cases = []
            stem = Path(small["input"]).stem
            for tag, prepare, arguments in (
                    ("no such project", None, lambda work, board: [str(work / "in" / "nothing_here.kicad_pro")]),
                    ("the project's board file is missing", lambda work, board: board.unlink(),
                     lambda work, board: [str(work / "in" / f"{stem}.kicad_pro")]),
                    ("the board file is not a board", lambda work, board: board.write_text("this is no board\n", encoding="utf-8"),
                     lambda work, board: [str(board)]),
                    ("unknown --backend", None, lambda work, board: [str(work / "in" / f"{stem}.kicad_pro"), "--backend",
                                                                    "no_such_router"]),
                    ("unknown net in --nets", None, lambda work, board: [str(work / "in" / f"{stem}.kicad_pro"), "--nets",
                                                                        "/NO_SUCH_NET_OF_THIS_BOARD"])):
                work, board = stage("exit2", small)
                if prepare is not None:
                    prepare(work, board)
                before = folder_hashes(work / "in")
                out_dir = work / "out"
                call = start(bench, ["route"] + arguments(work, board) + ["--out", str(out_dir), "--time-limit", "120"],
                             work / "call.log", 400)
                after = folder_hashes(work / "in")
                boards = sorted(path.relative_to(out_dir).as_posix() for path in out_dir.rglob("*.kicad_pcb")) \
                    if out_dir.is_dir() else []
                result = (out_dir / f"{stem}.kicad_pcb").is_file()
                left = sorted(path.name for path in out_dir.iterdir()) if out_dir.is_dir() else []
                cases.append({"case": tag, "exit_code": call["exit_code"], "seconds": call["seconds"],
                              "stderr_lines": len(call["stderr_lines"]), "stderr": " | ".join(call["stderr_lines"])[:300],
                              "traceback": "Traceback" in call["stderr"] or "Traceback" in call["stdout_tail"],
                              "result_board": result, "boards_written": boards, "out_folder": left[:12],
                              "input_untouched": before == after})
                print(f"  exit2 / {tag}: exit {call['exit_code']}, {len(call['stderr_lines'])} line(s) on stderr, boards "
                      f"result board {result}, board files anywhere in the folder {boards[:6]}, the folder has {left[:8]}, "
                      f"input untouched {before == after}", flush=True)
                shutil.rmtree(work, ignore_errors=True)
            results["exit2"] = {"made": now(), "engine": identity, "cases": cases}
        if want("limit"):
            work, board = stage("limit", medium)
            limit = 60
            call = start(bench, ["route", str(work / "in" / f"{board.stem}.kicad_pro"), "--out", str(work / "out"),
                                 "--time-limit", str(limit)], work / "call.log", limit + 300)
            call["time_limit_s"] = limit
            facts = judge_run(medium, work / "in", work / "out", call, blocker_classes())
            results["limit"] = {"made": now(), "engine": identity, "load": load, "row": medium["id"], "limit_s": limit,
                                "seconds": call["seconds"], "exit_code": call["exit_code"], "board": facts["board"],
                                "open_by_kicad": (facts.get("kicad") or {}).get("unconnected"),
                                "open_nets_rows": facts["open_nets_csv"]["rows"], "failed": facts["failed"]}
            print(f"  limit: {medium['id']} --time-limit {limit}: exit {call['exit_code']} after {call['seconds']} s, board "
                  f"{facts['board']}, open {results['limit']['open_by_kicad']}, failed points {facts['failed']}", flush=True)
            shutil.rmtree(work, ignore_errors=True)
        if want("default_out"):
            work, board = stage("default_out", small)
            before = folder_hashes(work / "in")
            call = start(bench, ["route", str(work / "in" / f"{board.stem}.kicad_pro"), "--time-limit", "120"],
                         work / "call.log", 400)
            after = folder_hashes(work / "in", skip="pcbx_out")
            made = sorted(path.name for path in (work / "in" / "pcbx_out").iterdir()) if (work / "in" / "pcbx_out").is_dir() else []
            beside = sorted(path.name for path in (work / "in").iterdir() if path.name not in before and path.name != "pcbx_out")
            folder = (work / "in" / "pcbx_out" / made[0]) if made else None
            results["default_out"] = {"made": now(), "engine": identity, "exit_code": call["exit_code"], "folders": made,
                                      "name_as_specified": bool(made) and bool(re.fullmatch(r"route_\d{8}_\d{6}", made[0])),
                                      "result_there": bool(folder) and (folder / f"{board.stem}.kicad_pcb").is_file(),
                                      "input_untouched": before == after, "written_beside_the_input": beside}
            print(f"  default_out: exit {call['exit_code']}, folders {made}, result there "
                  f"{results['default_out']['result_there']}, input untouched {before == after}, beside it {beside}", flush=True)
            shutil.rmtree(work, ignore_errors=True)
        if want("same"):
            pairs = []
            for row in (small, manifest["ecc83_tube_amp.route"]):
                digests, codes = [], []
                for attempt in (1, 2):
                    work, board = stage(f"same_{attempt}", row)
                    call = start(bench, ["route", str(work / "in" / f"{board.stem}.kicad_pro"), "--out", str(work / "out"),
                                         "--time-limit", "300", "--seed", "0"], work / "call.log", 600)
                    result = work / "out" / f"{board.stem}.kicad_pcb"
                    digests.append(sha256(result) if result.is_file() else None)
                    codes.append(call["exit_code"])
                    shutil.rmtree(work, ignore_errors=True)
                pairs.append({"row": row["id"], "exit_codes": codes, "sha256": [str(digest)[:16] for digest in digests],
                              "same_bytes": digests[0] is not None and digests[0] == digests[1]})
                print(f"  same: {row['id']}: exit {codes}, same bytes {pairs[-1]['same_bytes']}", flush=True)
            results["same"] = {"made": now(), "engine": identity, "pairs": pairs}
        if want("nets"):
            work, board = stage("nets", small)
            from pcbx.board import Board
            loaded = Board.load(board)
            pads = loaded.net_pads()
            chosen = sorted(net for net in pads if net and len(pads[net]) >= 2)[:1]
            call = start(bench, ["route", str(work / "in" / f"{board.stem}.kicad_pro"), "--out", str(work / "out"),
                                 "--time-limit", "120", "--nets", ",".join(chosen)], work / "call.log", 400)
            result = work / "out" / f"{board.stem}.kicad_pcb"
            nets_of_new = []
            if result.is_file():
                routed = Board.load(result)
                nets_of_new = sorted({track.net for track in routed.tracks} | {via.net for via in routed.vias})
            results["nets"] = {"made": now(), "engine": identity, "asked": chosen, "exit_code": call["exit_code"],
                               "board": result.is_file(), "nets_with_new_copper": nets_of_new,
                               "only_the_nets_asked": bool(nets_of_new) and set(nets_of_new) <= set(chosen)}
            print(f"  nets: asked {chosen}: exit {call['exit_code']}, new copper on {nets_of_new}", flush=True)
            shutil.rmtree(work, ignore_errors=True)
        if want("injected"):
            cases = []
            inject_dir = SCRATCH / "inject"
            shutil.rmtree(inject_dir, ignore_errors=True)
            inject_dir.mkdir(parents=True)
            (inject_dir / "sitecustomize.py").write_text(INJECTION, encoding="utf-8", newline="\n")
            stem = Path(small["input"]).stem
            search = os.pathsep.join([str(inject_dir)] + ([bench.env["PYTHONPATH"]] if bench.env.get("PYTHONPATH") else []))
            for what, expected in (("refuse", 3), ("open_net_without_row", 4), ("raise", 4)):
                work, board = stage(f"injected_{what}", small)
                before = folder_hashes(work / "in")
                out_dir = work / "out"
                call = start(bench, ["route", str(work / "in" / f"{stem}.kicad_pro"), "--out", str(out_dir),
                                     "--time-limit", "120"], work / "call.log", 400,
                             env={"PCBX_VERIFY_B305_INJECT": what, "PYTHONPATH": search})
                after = folder_hashes(work / "in")
                run = read_json(out_dir / "run.json") or {}
                refused_md = out_dir / "REFUSED.md"
                refused_text = refused_md.read_text(encoding="utf-8", errors="replace") if refused_md.is_file() else ""
                gate = run.get("gate")
                cases.append({
                    "case": what, "expected": expected, "exit_code": call["exit_code"], "seconds": call["seconds"],
                    "result_board": (out_dir / f"{stem}.kicad_pcb").is_file(),
                    "run_json_exit_code": run.get("exit_code"), "run_json_result": run.get("result"),
                    "run_json_gate_ok": gate.get("ok") if isinstance(gate, dict) else gate,
                    "run_json_gate_rules": [str(entry.get("rule")) for entry in gate.get("breaks") or []][:6]
                    if isinstance(gate, dict) else [],
                    "run_json_error": str(run.get("error") or "")[:240],
                    "refused_md": bool(refused_text), "refused_md_names_the_rule": "HR-INJECTED" in refused_text,
                    "candidate_in_refused": sorted(path.name for path in (out_dir / "refused").glob("*.kicad_pcb"))
                    if (out_dir / "refused").is_dir() else [],
                    "error_txt": (out_dir / "error.txt").is_file(),
                    "traceback_on_stderr": "Traceback" in call["stderr"], "stderr_lines": len(call["stderr_lines"]),
                    "stderr_last": call["stderr_lines"][-1][:240] if call["stderr_lines"] else "",
                    "out_folder": sorted(path.name for path in out_dir.iterdir())[:16] if out_dir.is_dir() else [],
                    "input_untouched": before == after})
                print(f"  injected / {what}: exit {call['exit_code']} (specified {expected}), result board "
                      f"{cases[-1]['result_board']}, REFUSED.md {cases[-1]['refused_md']}, in refused/ "
                      f"{cases[-1]['candidate_in_refused']}, error.txt {cases[-1]['error_txt']}, traceback on stderr "
                      f"{cases[-1]['traceback_on_stderr']}, run.json exit_code {run.get('exit_code')}, error "
                      f"{cases[-1]['run_json_error'][:120]!r}, input untouched {before == after}", flush=True)
                shutil.rmtree(work, ignore_errors=True)
            shutil.rmtree(inject_dir, ignore_errors=True)
            results["injected"] = {"made": now(), "engine": identity, "row": small["id"], "cases": cases}
    write_json(DATA / "probes.json", {"made": now(), "probes": results})
    return 0


# --------------------------------------------------------------------------------------------- the evidence file
def table(header: List[str], body: List[List[object]]) -> List[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return out + ["| " + " | ".join(str(cell).replace("|", "/").replace("\n", " ") for cell in line) + " |" for line in body]


def as_judged_now(entry: dict, stems: Dict[str, str]) -> dict:
    """An entry that was measured before the points about the project files were worded as they are now: the SAME
    stored facts, judged by project_points (nothing is measured again, no fact is changed)."""
    points = entry.get("points") or []
    if not entry.get("project") or not any(item["point"] in OLD_PROJECT_POINTS for item in points):
        return entry
    stem = stems.get(entry["row"], "")
    plain = [name for name in entry.get("missing_files") or [] if name != f"{stem}.kicad_pro"]
    fresh, done = [], False
    for item in points:
        if item["point"] in OLD_PROJECT_POINTS:
            if not done:
                fresh.extend(project_points(entry["project"], stem, plain))
                done = True
            continue
        fresh.append(item)
    return dict(entry, points=fresh, failed=[item["point"] for item in fresh if not item["ok"]], judged_again=True)


def report(verdict: str, summary: str, history: str = "", later: bool = False) -> int:
    """`later`: the evidence of a LATER verification of the task (after B-311) - the rows are compared with those of
    the first verification (`rows_before_B-311.json`), not with a first pass of the same state, and the text says
    from which states the parts were measured."""
    measured = read_json(DATA / "rows.json") or {}
    earlier_file = "rows_before_B-311.json" if later else "rows_first.json"
    earlier = {entry["row"]: entry for entry in (read_json(DATA / earlier_file) or {}).get("rows", [])}
    probed = (read_json(DATA / "probes.json") or {}).get("probes") or {}
    lines = ["# B-305 - `pcbx route` end to end: verification by CHECKER-B (own measurement)", ""]
    if history:
        lines += [f"**History.** {history}", ""]
    lines += [f"Written {now()} by `python bench/verify/b305_route.py report`. Task B-305 (BUILDER-A: "
              "`pcbx/route/run.py`); verified by CHECKER-B (owner's instruction of 2026-12-01 09:58); CHECKER-V makes a "
              "second check of the gate result on boards of its choice (D-137). Accept text: \"INTERFACES 5.6; on the "
              "tier 1 route rows: result board, report.md, run.json, CSVs, before/after PNG; exit codes as specified; "
              "the input is never written (hash checked)\".", "",
              "**How it was measured.** Nothing of the BUILDER's tests was used and its report is the source of no "
              "number. `bench/verify/b305_route.py` starts `python -m pcbx route` on fresh copies of the frozen stage "
              "folders, "
              + ("every call from a snapshot of the engine that I kept (as the benchmark starts a row; the verdict and "
                 "the sections say which state each part ran: the fingerprint of the engine is in every table)"
                 if later else
                 "every call from ONE state of the engine (as the benchmark starts a row: a snapshot for the first "
                 "pass over the rows, a kept copy of that snapshot for the second pass and the probes - the working tree "
                 "moved on under another task meanwhile)")
              + ", and looks at what "
              "the call left: the exit code of the process, the SHA-256 of every file of the input copy, the files of "
              "the run folder, run.json key by key, and - with KiCad itself, zones filled, DRC under the project of the "
              "input - the open connections and open nets of the result, which are compared with what run.json, "
              "open_nets.csv and the exit code say.", "",
              f"**Verdict: {verdict.upper()}** - {summary}", ""]
    lines += ["## 1. The nine tier 1 route rows", ""]
    stems = {row["id"]: Path(row["input"]).stem for row in tier_one_rows()}
    entries = [as_judged_now(entry, stems) for entry in measured.get("rows") or []]
    if entries:
        body = []
        for entry in entries:
            kicad = entry.get("kicad") or {}
            items = entry.get("new_items") or {}
            body.append([entry["row"], entry["exit_code"], entry["seconds"], entry.get("time_limit_s"),
                         "yes" if entry.get("board") else "NO", kicad.get("unconnected", "-"), entry.get("connections_open", "-"),
                         entry.get("manifest_connections", "-"), entry.get("backend", "-"),
                         (entry.get("gate") or {}).get("ok") if isinstance(entry.get("gate"), dict) else entry.get("gate"),
                         f"{(items.get('tracks') or {}).get('in_the_board', '-')} / {(items.get('vias') or {}).get('in_the_board', '-')}",
                         (entry.get("open_nets_csv") or {}).get("rows", "-"), (entry.get("deviations_csv") or {}).get("rows", "-"),
                         "none" if not entry.get("input_changes") else "; ".join(entry["input_changes"][:3]),
                         len(entry.get("failed") or []), entry.get("made", "")[11:19]])
        lines += table(["Row", "Exit code", "Seconds", "Limit s", "Board", "Open connections by KiCad (my count)",
                        "connections_open (run.json)", "Connections of the input (manifest)", "Backend", "Gate ok (run.json)",
                        "Tracks / vias laid (board against input)", "Rows of open_nets.csv", "Rows of deviations.csv",
                        "Input copy changed", "Points failed", "Measured"], body) + [""]
        loads = sorted({entry.get("load") or "load not recorded" for entry in entries})
        engines = sorted({(entry.get("engine") or {}).get("engine", {}).get("sha256", "")[:12] for entry in entries})
        lines += [f"Engine of these runs (fingerprint of the snapshot): {', '.join(engines)}; `pcbx/route/run.py` "
                  + ", ".join(sorted({(entry.get('engine') or {}).get('files', {}).get('pcbx/route/run.py', '?') for entry in entries}))
                  + f". Load: {'; '.join(loads)}.", ""]
        names = []
        for entry in entries:
            for item in entry.get("points") or []:
                if item["point"] not in names:
                    names.append(item["point"])
        body = []
        for name in names:
            results = [(entry["row"], next((item for item in entry.get("points") or [] if item["point"] == name), None))
                       for entry in entries]
            judged = [(row, item) for row, item in results if item is not None]
            failed = [(row, item) for row, item in judged if not item["ok"]]
            body.append([name, len(judged), len(judged) - len(failed),
                         "; ".join(f"{row}: {item['detail'][:140]}" for row, item in failed[:4]) or "-"])
        lines += ["Every point, over the rows it could be measured on:", ""]
        lines += table(["Point (INTERFACES 5.6 and the accept text)", "Rows", "Hold", "Where it fails, and what was found"], body) + [""]
        again = [entry["row"] for entry in entries if entry.get("judged_again")]
        if again:
            lines += [f"The two points about the project files were worded as they are now after {len(again)} of these "
                      "rows had been measured; for those rows the stored facts (which files the input has, which lie "
                      "beside the result, what rules.json adds) are judged by the same function - nothing was measured "
                      "again for it.", ""]
        projects = [entry for entry in entries if entry.get("project")]
        if projects:
            lines += ["### The project files beside the result", "",
                      "The letter of INTERFACES 5.6 is `<stem>.kicad_pcb (+ .kicad_pro, .kicad_dru, schematic)`, \"so KiCad "
                      "opens it as a project\". What I judged is what the files are for: nothing that governs the board "
                      "may be missing beside the result - the input's project file, and what pcbx's own rules "
                      "(`rules.json`) add: net classes in a project file, custom rules in a rules file, name by name. "
                      "Where there is nothing to carry, a file that was not written is not counted as missing.", ""]
            body = []
            for entry in projects:
                project = entry["project"]
                kicad, own = entry.get("kicad") or {}, entry.get("kicad_own_project") or {}
                names = "-"
                if "custom_rules_not_in_dru" in project:
                    names = ("all there" if not (project["custom_rules_not_in_dru"] or project["netclasses_not_in_pro"]
                                                 or project["input_classes_not_in_out"]) else "NOT all there")
                elif project["rules_netclasses"] or project["rules_custom_rules"]:
                    names = "not looked up"
                body.append([entry["row"], "yes" if project["input_has_pro"] else "no",
                             "yes" if project["input_has_dru"] else "no",
                             f"{project['rules_netclasses']} / {project['rules_custom_rules']}",
                             "yes" if project["out_has_pro"] else "no",
                             ("the input's bytes" if project["out_pro_is_input_pro"] else "written by pcbx")
                             if project["out_has_pro"] else "-",
                             "yes" if project["out_has_dru"] else "no", names,
                             f"{kicad.get('unconnected', '-')} / {own.get('unconnected', '-')}",
                             f"{kicad.get('errors', '-')} / {own.get('errors', '-')}"])
            lines += table(["Row", "Input has a project file", "Input has a rules file",
                            "rules.json adds: net classes / custom rules", "Project file beside the result", "It is",
                            "Rules file beside the result", "The added classes and rules, by name, in those files",
                            "Open connections by KiCad: under the input's project / with the files beside the result",
                            "DRC errors by KiCad: under the input's project / with the files beside the result"], body) + [""]
            lines += [f"By the letter: a `.kicad_pro` lies beside {sum(1 for entry in projects if entry['project']['out_has_pro'])} "
                      f"of {len(projects)} results and a `.kicad_dru` beside "
                      f"{sum(1 for entry in projects if entry['project']['out_has_dru'])} of {len(projects)}. The rows without "
                      "them are those whose input has none and for which rules.json adds nothing; whether the text of 5.6 "
                      "or the engine should change there is a question for the COORDINATOR (sent), not a reason for my "
                      "verdict.", ""]
        if earlier:
            body = []

            def short(facts: dict) -> List[object]:
                items = facts.get("new_items") or {}
                return [facts.get("exit_code"), facts.get("seconds"), (facts.get("kicad") or {}).get("unconnected", "-"),
                        f"{(items.get('tracks') or {}).get('in_the_board', '-')} / {(items.get('vias') or {}).get('in_the_board', '-')}"]

            for entry in entries:
                first = earlier.get(entry["row"])
                if not first:
                    continue
                one, two = short(first), short(entry)
                body.append([entry["row"]] + one + two + ["yes" if (one[0], one[2], one[3]) == (two[0], two[2], two[3]) else "NO"])
            if body:
                if later:
                    lines += ["### The same rows in the first verification (before B-311)", "",
                              "The table at the top of this section is this verification. Beside it the same rows as "
                              "the first verification measured them (its data of 16:43, the engine before B-311) - exit "
                              "code, seconds, open connections by KiCad, tracks / vias laid. Another state of the "
                              "engine and another load on the PC: a comparison, not a repetition.", ""]
                    lines += table(["Row", "Before B-311: exit code", "seconds", "open", "tracks / vias", "Now: exit code",
                                    "seconds", "open", "tracks / vias", "Exit code, open count and copper counts the same"],
                                   body) + [""]
                else:
                    lines += ["### The same rows a second time", "",
                              "The table at the top of this section is the LATEST run of every row, from a kept copy of the "
                              "snapshot of the first pass (the same engine fingerprint). The first pass beside it - exit code, "
                              "seconds, open connections by KiCad, tracks / vias laid:", ""]
                    lines += table(["Row", "First: exit code", "seconds", "open", "tracks / vias", "Latest: exit code", "seconds",
                                    "open", "tracks / vias", "Exit code, open count and copper counts the same"], body) + [""]
        more = sorted({key for entry in entries for key in entry.get("run_keys_more") or []})
        if more:
            lines += [f"Keys of run.json beyond 5.6 (not judged): {', '.join(more)}.", ""]
        with_backend = []
        for path in sorted(DATA.glob("rows_backend_*.json")):
            for entry in (read_json(path) or {}).get("rows") or []:
                with_backend.append(as_judged_now(entry, stems))
        if with_backend:
            lines += ["### The same call with `--backend`", "",
                      "`python -m pcbx route <row> --out <dir> --time-limit N --backend NAME` on small rows: every point "
                      "of the table above is judged on the run folder in the same way, and one more - run.json carries "
                      "`backend_result` {ok, backend, tried} (INTERFACES 5.6). Which backend run.json names is shown, "
                      "not judged. What the backends lay is the matter of B-302 / B-310 / B-312 and of the benchmark, "
                      "not of this verification.", ""]
            body = []
            for entry in with_backend:
                result = entry.get("backend_result") or {}
                tried = result.get("tried")
                body.append([entry.get("asked_backend"), entry["row"], entry["exit_code"], entry["seconds"],
                             (entry.get("kicad") or {}).get("unconnected", "-"), entry.get("backend", "-"),
                             (entry.get("gate") or {}).get("ok") if isinstance(entry.get("gate"), dict) else entry.get("gate"),
                             f"{result.get('ok')} / {result.get('backend')}" if result else "MISSING",
                             "; ".join(f"{item.get('backend')}: {item.get('why')}" for item in tried)[:260]
                             if isinstance(tried, list) else str(tried),
                             len(entry.get("points") or []), "; ".join(entry.get("failed") or []) or "none",
                             str((entry.get("engine") or {}).get("engine", {}).get("sha256", ""))[:12]])
            lines += table(["`--backend`", "Row", "Exit code", "Seconds", "Open connections by KiCad", "run.json `backend`",
                            "Gate ok (run.json)", "backend_result: ok / backend", "backend_result.tried", "Points judged",
                            "Points failed", "Engine"], body) + [""]
    else:
        lines += ["Not measured.", ""]
    lines += ["## 2. Exit code 2: an input that cannot be used", ""]
    if probed.get("exit2"):
        lines += table(["Case", "Exit code", "Lines on stderr", "Traceback", "Result board `<out>/<stem>.kicad_pcb`",
                        "What the output folder has", "Input untouched", "What stderr said"],
                       [[case["case"], case["exit_code"], case["stderr_lines"], "YES" if case["traceback"] else "no",
                         ("WRITTEN" if case["result_board"] else "none") if "result_board" in case else "not looked up",
                         ", ".join(case.get("out_folder") or []) or "nothing (no folder)",
                         "yes" if case["input_untouched"] else "NO", case["stderr"]]
                        for case in probed["exit2"]["cases"]]) + [""]
        scratch = sorted({name for case in probed["exit2"]["cases"] for name in case.get("boards_written") or []
                          if "/" in name})
        if scratch:
            lines += ["Board files below the output folder in these cases are working copies of the input in the run's "
                      f"scratch (`{scratch[0]}`), not results.", ""]
    else:
        lines += ["Not measured.", ""]
    lines += ["## 3. The time limit, the default output folder, the same result twice, `--nets`", ""]
    if probed.get("limit"):
        entry = probed["limit"]
        lines += [f"- `--time-limit {entry['limit_s']}` on {entry['row']}: the process ended after {entry['seconds']} s with "
                  f"exit code {entry['exit_code']}; result board {'written' if entry['board'] else 'NOT written'}; KiCad "
                  f"counts {entry['open_by_kicad']} open connections, open_nets.csv has {entry['open_nets_rows']} rows; "
                  f"points of section 1 that fail on this folder: {', '.join(entry['failed']) or 'none'}. "
                  f"({entry.get('load') or 'load not recorded'})"]
    if probed.get("default_out"):
        entry = probed["default_out"]
        lines += [f"- without `--out`: exit code {entry['exit_code']}; folders made in `<project folder>/pcbx_out/`: "
                  f"{', '.join(entry['folders']) or 'none'} (name `route_<yyyymmdd_hhmmss>`: "
                  f"{'yes' if entry['name_as_specified'] else 'NO'}); the result is there: "
                  f"{'yes' if entry['result_there'] else 'NO'}; the input files untouched: "
                  f"{'yes' if entry['input_untouched'] else 'NO'}; written beside the input apart from pcbx_out: "
                  f"{', '.join(entry['written_beside_the_input']) or 'nothing'}."]
    if probed.get("same"):
        lines += ["- the same input and seed twice, two processes: " + "; ".join(
            f"{pair['row']} exit {pair['exit_codes']}, the same bytes: {'yes' if pair['same_bytes'] else 'NO'} "
            f"({pair['sha256'][0]} / {pair['sha256'][1]})" for pair in probed["same"]["pairs"]) + "."]
    if probed.get("nets"):
        entry = probed["nets"]
        lines += [f"- `--nets {','.join(entry['asked'])}`: exit code {entry['exit_code']}; new copper on "
                  f"{', '.join(entry['nets_with_new_copper']) or 'no net'}; only the nets asked for: "
                  f"{'yes' if entry['only_the_nets_asked'] else 'NO'}."]
    if not any(probed.get(name) for name in ("limit", "default_out", "same", "nets")):
        lines += ["Not measured."]
    lines += ["", "## 4. Exit codes 3 and 4", ""]
    if probed.get("injected"):
        put_in = {"refuse": "the verdict of the gate is replaced by a refusal (one more break, rule `HR-INJECTED`) just "
                            "before `Run.finish()`",
                  "open_net_without_row": "after KiCad's count is taken, one more net is named open that has no row in "
                                          "open_nets.csv, and the stage's own writing of missing rows is switched off",
                  "raise": "`Run.finish()` raises a RuntimeError"}
        lines += ["No input makes the engine end with 3 or 4, and no run of sections 1 to 3 ended with them. For these "
                  "three calls the engine's files are untouched; ONE call of `python -m pcbx route` "
                  f"({probed['injected'].get('row')}) gets a `sitecustomize` through its environment that replaces one "
                  "thing in that process when `pcbx.run` is imported. What the command does with it - the exit code, "
                  "what it writes and what it does not publish - is the engine's own code. (Whether the GATE refuses "
                  "what it must is not measured here: CHECKER-V's part.)", ""]
        lines += table(["Put in", "Exit code", "Specified", "Result board `<out>/<stem>.kicad_pcb`", "REFUSED.md",
                        "Candidate in `refused/`", "error.txt", "Traceback on stderr", "run.json: exit_code, gate, error",
                        "Input untouched"],
                       [[put_in.get(case["case"], case["case"]), case["exit_code"], case["expected"],
                         "WRITTEN" if case["result_board"] else "none",
                         ("yes, names the rule" if case["refused_md_names_the_rule"] else "yes") if case["refused_md"] else "no",
                         ", ".join(case["candidate_in_refused"]) or "-", "yes" if case["error_txt"] else "no",
                         "yes" if case["traceback_on_stderr"] else "no",
                         f"{case['run_json_exit_code']}; gate ok {case['run_json_gate_ok']}"
                         + (f" ({', '.join(case['run_json_gate_rules'])})" if case["run_json_gate_rules"] else "")
                         + (f"; {case['run_json_error']}" if case["run_json_error"] else ""),
                         "yes" if case["input_untouched"] else "NO"] for case in probed["injected"]["cases"]]) + [""]
        lines += [("Seen on the way in the first verification" if later else "Seen on the way")
                  + " (16:44, the same call without switching the stage's writing off): the stage wrote a "
                  "row for the net that was put in and the run was published with exit code 1 - the rule of 5.6 "
                  "(\"an open net without a row ... is exit code 4 with nothing published\") is reached only when no "
                  "row can be written.", ""]
    else:
        lines += ["Not measured: no input makes the engine end with them, and no run of this script did.", ""]
    states = sorted({f"{(entry.get('engine') or {}).get('engine', {}).get('sha256', '')[:12]} (`pcbx/route/run.py` "
                     f"{(entry.get('engine') or {}).get('files', {}).get('pcbx/route/run.py', '?')}, {name} "
                     f"{str(entry.get('made'))[11:16]})" for name, entry in probed.items() if isinstance(entry, dict)})
    if states:
        lines += ["Engine of the probes of sections 2 to 4 (fingerprint of the state they ran): " + "; ".join(states) + ".", ""]
    lines += ["## 5. Files", "",
              "- the measurement: `bench/verify/b305_route.py`",
              ("- its data: `results/verify_data/B-305/rows.json` (every point of every row with what was found), "
               "`probes.json`, `rows_backend_best.json`, `rows_backend_freerouting.json`; of the first verification: "
               "`rows_before_B-311.json`, `probes_before_B-311.json`, `rows_first.json`" if later else
               "- its data: `results/verify_data/B-305/rows.json` (the second pass; every point of every row with what was "
               "found), `rows_first.json` (the first pass), `probes.json`"), ""]
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"written: {EVIDENCE.relative_to(ROOT).as_posix()} ({len(lines)} lines)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("rows")
    p.add_argument("--rows", default="")
    p.add_argument("--limit", type=int, default=600)
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--load", default="")
    p.add_argument("--engine", default="", help="a kept copy of an earlier snapshot instead of a new one")
    p.add_argument("--backend", default="", help="the rows with --backend NAME (own | best | a backend's name)")
    p = sub.add_parser("probes")
    p.add_argument("--only", default="")
    p.add_argument("--load", default="")
    p.add_argument("--engine", default="", help="a kept copy of an earlier snapshot instead of a new one")
    p = sub.add_parser("report")
    p.add_argument("--verdict", default="not decided")
    p.add_argument("--summary", default="")
    p.add_argument("--history", default="")
    args = parser.parse_args(argv)
    if args.command == "rows":
        return rows([name.strip() for name in args.rows.split(",") if name.strip()] or None, args.limit, args.jobs,
                    args.load, args.engine, args.backend)
    if args.command == "probes":
        return probes([name.strip() for name in args.only.split(",") if name.strip()] or None, args.load, args.engine)
    return report(args.verdict, args.summary, args.history)


if __name__ == "__main__":
    sys.exit(main())
