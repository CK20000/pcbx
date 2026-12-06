"""B-512 (BUILDER-C: `pcbx all` with NO accepted placed board ends on the board as it came, exit 1 - never exit 3) -
CHECKER-B's own measurement on the copy tmp/builder-c/engine_b512 (= B-510's two files + B-512's edits), beside
tmp/builder-c/engine_b510 (B-510 alone: 'the files as they stand').

    python bench/verify/b512_as_it_came.py measure [--only tests,case,control]     ONE job; -> tmp/checker-b/b512/measure.json

  tests     accept (2): pcbx.tests.test_place_prejudge in engine_b512 (green), and B-512's test file on B-510's run.py
            in a scratch copy of my own (one test must fail there - the files as they stand)
  case      accept (1), end to end through the command itself, no unit test: `pcbx all` on synth_led_2layer.place with
            EVERY judgement of the run turned into a refusal for a finding that names no plane and no part (a stand-in
            put in through the environment of that one call: the judge runs, its verdict is made a refusal for HR-OUT-03) -
            in engine_b512 and in engine_b510 at the same time. With B-512: exit 1, the input byte for byte, the sentence
            in report.md, run.json and deviations.csv, every part not placed, the open rows. Without: exit 3, no board.
  control   accept (3): two rows of the kept state with the plain judge, engine_b512 beside engine_b510 at the same
            time - the same bytes with and without the lines.

Nothing is written into the builder's copies (PYTHONDONTWRITEBYTECODE=1 for every call that runs in them) or the tree.
"""
from __future__ import annotations

import argparse
import concurrent.futures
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
from typing import Dict, List

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for entry in (str(ROOT), str(HERE)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import b305_route as five                                      # noqa: E402  (start, copy of a stage: my own)

runner = five.runner
WORK = ROOT / "tmp" / "checker-b" / "b512"
WITH = ROOT / "tmp" / "builder-c" / "engine_b512"              # B-510 + B-512
WITHOUT = ROOT / "tmp" / "builder-c" / "engine_b510"           # B-510 alone
FILES = ("pcbx/place/run.py", "pcbx/tests/test_place_prejudge.py")
SAID = {"with": {"pcbx/place/run.py": "cb1758acf51a", "pcbx/tests/test_place_prejudge.py": "6fbf52df7656"},
        "without": {"pcbx/place/run.py": "e38f2ec53f01", "pcbx/tests/test_place_prejudge.py": "fb56095595e7"}}
SENTENCE = "NOTHING OF THIS RUN IS IN THE RESULT"
QUIET = {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}

# the stand-in of `case`: this file is `sitecustomize` for ONE call of `python -m pcbx all`; when pcbx.gate is imported
# its judge is wrapped - the real judge runs, and its verdict is made a refusal for a finding of KiCad's alone
# (HR-OUT-03 names no plane and no part: B-510 takes no part back for it). The processes the run starts do not get it.
INJECTION = r'''
import os
import sys

WHAT = os.environ.pop("PCBX_VERIFY_B512_REFUSE", "")
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["PYTHONPATH"] = os.pathsep.join(entry for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep)
                                           if entry and os.path.abspath(entry) != HERE)
if not os.environ["PYTHONPATH"]:
    del os.environ["PYTHONPATH"]

if WHAT:
    import importlib.abc
    import importlib.util

    class Hook(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path, target=None):
            if name != "pcbx.gate":
                return None
            sys.meta_path.remove(self)
            spec = importlib.util.find_spec(name)
            if spec is None or spec.loader is None:
                return None
            real_exec = spec.loader.exec_module

            def exec_module(module):
                real_exec(module)
                real_judge = module.judge
                asked = {"n": 0}

                def judge(*args, **kwargs):
                    verdict = real_judge(*args, **kwargs)
                    asked["n"] += 1
                    with open(WHAT, "a", encoding="utf-8") as handle:
                        handle.write(f"{asked['n']}\t{verdict.get('ok')}\t{len(verdict.get('breaks') or [])}\n")
                    return dict(verdict, ok=False, kind="gate", breaks=list(verdict.get("breaks") or []) + [
                        {"rule": "HR-OUT-03", "detail": f"a finding put in by the verification of B-512 (judgement {asked['n']} of "
                                                         f"this run is made a refusal; it names no plane and no part)"}])

                module.judge = judge

            spec.loader.exec_module = exec_module
            return spec

    sys.meta_path.insert(0, Hook())
'''


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def stamp() -> str:
    return time.strftime("%H:%M:%S")


def read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def hashes() -> dict:
    return {"with": {name: sha(WITH / name)[:12] for name in FILES}, "without": {name: sha(WITHOUT / name)[:12] for name in FILES},
            "tree": {name: sha(ROOT / name)[:12] for name in FILES}}


class Checks:
    def __init__(self, name: str):
        self.name, self.checks, self.facts = name, [], {}

    def check(self, what: str, ok, got=None) -> bool:
        self.checks.append({"check": what, "ok": bool(ok), "got": got})
        print(f"  {'ok  ' if ok else 'FAIL'} {what}" + ("" if got is None else f" [{str(got)[:260]}]"), flush=True)
        return bool(ok)

    def close(self) -> dict:
        return {"part": self.name, "ok": all(entry["ok"] for entry in self.checks), "checks": self.checks, "facts": self.facts}


def unittest_in(folder: Path, module: str) -> dict:
    env = dict({key: value for key, value in os.environ.items() if key not in ("PCBX_TRY", "PCBX_QUICK")}, **QUIET)
    started = time.time()
    done = subprocess.run([sys.executable, "-m", "unittest", "-v", module], cwd=str(folder), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    text = (done.stdout or "") + (done.stderr or "")
    ran = re.search(r"^Ran (\d+) tests? in ([0-9.]+)s", text, re.M)
    last = [line for line in text.strip().splitlines() if line.strip()][-1:] or [""]
    bad = re.findall(r"^(FAIL|ERROR): (\w+) \(([\w.]+)\)", text, re.M)
    return {"exit": done.returncode, "ran": int(ran.group(1)) if ran else None, "last_line": last[0], "seconds": round(time.time() - started, 1),
            "not_ok": [f"{kind}: {name}" for kind, name, _where in bad], "text": text}


def tests() -> dict:
    s = Checks("tests")
    first = unittest_in(WITH, "pcbx.tests.test_place_prejudge")
    (WORK / "tests_with.txt").write_text(first.pop("text"), encoding="utf-8", newline="\n")
    s.facts["in_engine_b512"] = first
    s.check("pcbx.tests.test_place_prejudge in engine_b512: green", first["exit"] == 0 and first["last_line"].startswith("OK"),
            {key: first[key] for key in ("ran", "last_line", "seconds")})
    s.check("... 39 tests (the builder's number)", first["ran"] == 39, first["ran"])
    # the files as they stand: B-510's run.py under B-512's test file, in a scratch copy of my own
    scratch = WORK / "b510_under_the_new_tests"
    shutil.rmtree(scratch, ignore_errors=True)
    for part in ("pcbx", "bench"):
        if (WITHOUT / part).is_dir():
            shutil.copytree(WITHOUT / part, scratch / part, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(WITH / FILES[1], scratch / FILES[1])
    made = {"pcbx/place/run.py": sha(scratch / FILES[0])[:12], "pcbx/tests/test_place_prejudge.py": sha(scratch / FILES[1])[:12]}
    s.facts["scratch"] = made
    s.check("my scratch copy: B-510's run.py under B-512's test file", made == {FILES[0]: SAID["without"][FILES[0]], FILES[1]: SAID["with"][FILES[1]]}, made)
    second = unittest_in(scratch, "pcbx.tests.test_place_prejudge")
    text = second.pop("text")
    (WORK / "tests_on_b510.txt").write_text(text, encoding="utf-8", newline="\n")
    s.facts["on_b510s_run_py"] = second
    s.check("on B-510's run.py the new test file is NOT green (a test fails on the files as they stand)",
            second["exit"] != 0 and bool(second["not_ok"]), {key: second[key] for key in ("ran", "last_line", "not_ok")})
    through_stage = "test_the_board_as_it_came_is_published_where_no_placed_board_was_accepted"
    block = text.split(f"FAIL: {through_stage}", 1)[1][:3000] if f"FAIL: {through_stage}" in text else ""
    s.check("the test through `_stage` and the real Run.finish() fails there with exit 3 where 1 is asked ('3 != 1')",
            "3 != 1" in block, block.strip().splitlines()[-1:] if block else "that test did not fail")
    s.check("the tests B-510 brought still pass there (only tests of the new class TestNeverWithoutABoard are not ok)",
            bool(second["ran"]) and all("TestNeverWithoutABoard" in where for _kind, _name, where in
                                        re.findall(r"^(FAIL|ERROR): (\w+) \(([\w.]+)\)", text, re.M)),
            sorted({where.rsplit(".", 2)[-2] for _kind, _name, where in re.findall(r"^(FAIL|ERROR): (\w+) \(([\w.]+)\)", text, re.M)}))
    shutil.rmtree(scratch, ignore_errors=True)
    return s.close()


def place_row(row_id: str) -> dict:
    manifest = read(ROOT / "bench" / "manifest.json")
    return next(row for row in manifest["rows"] if row["id"] == row_id)


def call(engine: Path, row: dict, folder: Path, limit: int, more_env: Dict[str, str]) -> dict:
    """`python -m pcbx all <copy of the row's frozen stage folder> --out ... --time-limit N` in an engine copy, as the
    benchmark starts a place row. -> the facts of the call and of the run folder."""
    bench = runner.Bench()
    bench.engine_root = engine
    shutil.rmtree(folder, ignore_errors=True)
    board = runner.copy_stage(row, folder / "in")
    project = folder / "in" / f"{board.stem}.kicad_pro"
    target = project if project.is_file() else board
    input_sha = sha(board)
    done = five.start(bench, ["all", str(target), "--out", str(folder / "out"), "--time-limit", str(limit)], folder / "call.log",
                      limit + 240, env=dict(QUIET, **more_env))
    out = folder / "out"
    run = read(out / "run.json") or {}
    published = out / f"{board.stem}.kicad_pcb"
    rows = five.read_csv(out / "open_nets.csv")["rows"] if (out / "open_nets.csv").is_file() else []
    deviations = five.read_csv(out / "deviations.csv")["rows"] if (out / "deviations.csv").is_file() else []
    report = (out / "report.md").read_text(encoding="utf-8", errors="replace") if (out / "report.md").is_file() else ""
    log = (out / "log.txt").read_text(encoding="utf-8", errors="replace") if (out / "log.txt").is_file() else ""
    placement = run.get("placement") if isinstance(run.get("placement"), dict) else {}
    gate = run.get("gate")
    return {"exit_code": done["exit_code"], "seconds": done["seconds"], "stderr": done["stderr_lines"][:3],
            "board": published.is_file(), "board_sha": sha(published)[:12], "input_sha": input_sha[:12],
            "the_board_is_the_input": published.is_file() and sha(published) == input_sha,
            "refused_md": (out / "REFUSED.md").is_file(), "files": sorted(path.name for path in out.iterdir()) if out.is_dir() else [],
            "run_exit_code": run.get("exit_code"), "returned_unchanged": run.get("returned_unchanged"),
            "returned_as_it_came": run.get("returned_as_it_came"),
            "gate": gate if not isinstance(gate, dict) else {"ok": gate.get("ok"), "breaks": [str((entry or {}).get("rule")) for entry in gate.get("breaks") or []][:4]},
            "placement": {"placed": placement.get("placed"), "unplaced": len(placement.get("unplaced") or []),
                          "reached_before_the_end": placement.get("reached_before_the_end") and {
                              "placed": placement["reached_before_the_end"].get("placed"),
                              "unplaced": len(placement["reached_before_the_end"].get("unplaced") or [])}},
            "connections": [run.get("connections_open"), run.get("connections_total")],
            "new_items": {kind: len(values or []) for kind, values in (run.get("new_items") or {}).items()},
            "moved_parts": len(run.get("moved_parts") or []), "checks_failed": run.get("checks_failed"),
            "open_rows": len(rows), "deviation_rows": len(deviations),
            "sentence_in": {"report.md": SENTENCE in report, "run.json": SENTENCE in json.dumps(run), "log.txt": SENTENCE in log,
                            "deviations.csv": any(SENTENCE in " ".join(str(value) for value in line.values()) for line in deviations)},
            "input_changes": runner.input_changes(row, folder / "in"), "kept": (run.get("improvements") or {}).get("kept"),
            "score_parts": None}


def case() -> dict:
    """Accept (1) through the command: every judgement of the run a refusal that names no plane and no part."""
    s = Checks("case")
    row = place_row("synth_led_2layer.place")
    hook = WORK / "hook"
    shutil.rmtree(hook, ignore_errors=True)
    hook.mkdir(parents=True)
    (hook / "sitecustomize.py").write_text(INJECTION, encoding="utf-8")
    limit = 240

    def one(side: str, engine: Path) -> dict:
        asked = WORK / f"case_{side}_judgements.txt"
        asked.unlink(missing_ok=True)
        entry = call(engine, row, WORK / f"case_{side}", limit, {
            "PCBX_VERIFY_B512_REFUSE": str(asked),
            "PYTHONPATH": os.pathsep.join([str(hook)] + [value for value in [os.environ.get("PYTHONPATH", "")] if value])})
        lines = asked.read_text(encoding="utf-8").splitlines() if asked.is_file() else []
        entry["judgements_made_refusals"] = len(lines)
        entry["the_real_judge_said_ok"] = sum(1 for line in lines if line.split("\t")[1:2] == ["True"])
        return entry

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures = {"with": pool.submit(one, "with", WITH), "without": pool.submit(one, "without", WITHOUT)}
        got = {side: future.result() for side, future in futures.items()}
    s.facts.update(row=row["id"], time_limit_s=limit, **got)
    new, old = got["with"], got["without"]
    for side, entry in got.items():
        print(f"  {side:8s} exit {entry['exit_code']} after {entry['seconds']} s; board {entry['board']} (the input: {entry['the_board_is_the_input']}); "
              f"REFUSED.md {entry['refused_md']}; judgements made refusals {entry['judgements_made_refusals']}; placement {entry['placement']}; "
              f"open {entry['connections']}, rows {entry['open_rows']}; sentence {entry['sentence_in']}", flush=True)
    s.check("the stand-in was met in both runs: the judge was asked and every verdict made a refusal",
            new["judgements_made_refusals"] > 0 and old["judgements_made_refusals"] > 0,
            {"with": new["judgements_made_refusals"], "without": old["judgements_made_refusals"]})
    s.check("WITHOUT B-512 (B-510's files) the run ends exit 3 with no board: the hole", old["exit_code"] == 3 and not old["board"],
            {"exit": old["exit_code"], "board": old["board"], "REFUSED.md": old["refused_md"]})
    s.check("WITH B-512 the run ends exit 1 - never exit 3", new["exit_code"] == 1 and new["run_exit_code"] == 1, new["exit_code"])
    s.check("... and publishes THE BOARD AS IT CAME: the input byte for byte", new["board"] and new["the_board_is_the_input"],
            {"board": new["board_sha"], "input": new["input_sha"]})
    s.check("... no REFUSED.md; run.json: returned_unchanged true, returned_as_it_came there, no new item, no moved part",
            not new["refused_md"] and new["returned_unchanged"] is True and isinstance(new["returned_as_it_came"], dict)
            and not any(new["new_items"].values()) and new["moved_parts"] == 0,
            {"returned_as_it_came": str(new["returned_as_it_came"])[:200], "new_items": new["new_items"]})
    s.check(f"'{SENTENCE}' stands in report.md, in run.json and in deviations.csv (and in log.txt)", all(new["sentence_in"].values()),
            new["sentence_in"])
    placement = new["placement"]
    reached = placement.get("reached_before_the_end") or {}
    to_place = (reached.get("placed") or 0) + (reached.get("unplaced") or 0)
    s.check("every part counts as NOT PLACED: placement.placed 0, placement.unplaced = every part the run had placed or left",
            placement.get("placed") == 0 and placement.get("unplaced", 0) > 0 and placement.get("unplaced") >= to_place
            and (new["returned_as_it_came"] or {}).get("parts_not_placed") == placement.get("unplaced"),
            {"placement": placement, "parts_not_placed": (new["returned_as_it_came"] or {}).get("parts_not_placed")})
    s.check("the open rows are written for it: a row of open_nets.csv for every open connection run.json counts",
            new["connections"][0] is not None and new["open_rows"] == new["connections"][0] and new["open_rows"] > 0,
            {"connections_open": new["connections"], "rows": new["open_rows"]})
    s.check("the input copy was not written in either run", not new["input_changes"] and not old["input_changes"],
            {"with": new["input_changes"][:3], "without": old["input_changes"][:3]})
    return s.close()


def control() -> dict:
    """Accept (3): rows of the kept state with the plain judge - the same bytes with and without the lines."""
    s = Checks("control")
    s.facts["rows"] = {}
    for row_id in ("synth_led_2layer.place", "synth_g4_6layer.place"):
        row = place_row(row_id)
        limit = int(row["time_limit_s"])
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = {"with": pool.submit(call, WITH, row, WORK / f"control_{row_id}_with", limit, {}),
                       "without": pool.submit(call, WITHOUT, row, WORK / f"control_{row_id}_without", limit, {})}
            got = {side: future.result() for side, future in futures.items()}
        s.facts["rows"][row_id] = got
        new, old = got["with"], got["without"]
        print(f"  {row_id}: with exit {new['exit_code']} {new['seconds']} s board {new['board_sha']}; without exit {old['exit_code']} "
              f"{old['seconds']} s board {old['board_sha']}; kept {new['kept']}", flush=True)
        s.check(f"{row_id}: the same board byte for byte in engine_b512 and in engine_b510, the same exit code",
                new["board"] and new["board_sha"] == old["board_sha"] and new["exit_code"] == old["exit_code"],
                {"with": [new["exit_code"], new["board_sha"], new["seconds"]], "without": [old["exit_code"], old["board_sha"], old["seconds"]]})
        s.check(f"{row_id}: B-512 did not act (no returned_as_it_came, returned_unchanged not true, the placement as the run made it)",
                new["returned_as_it_came"] is None and new["returned_unchanged"] is not True and not new["sentence_in"]["report.md"]
                and new["placement"]["reached_before_the_end"] is None,
                {"returned_unchanged": new["returned_unchanged"], "placement": new["placement"]})
    return s.close()


PARTS = {"tests": tests, "case": case, "control": control}


def measure(only: List[str]) -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    before = hashes()
    as_said = before["with"] == SAID["with"] and before["without"] == SAID["without"]
    print(f"{stamp()} the two copies: {before}; as the builder named them: {as_said}", flush=True)
    target = WORK / "measure.json"
    known = {entry["part"]: entry for entry in (read(target) or {}).get("parts", [])} if target.is_file() else {}
    for name, part in PARTS.items():
        if only and name not in only:
            continue
        print(f"{stamp()} --- {name}: {(part.__doc__ or '').strip().splitlines()[0] if part.__doc__ else ''}", flush=True)
        started = time.time()
        try:
            result = part()
        except Exception as error:                               # noqa: BLE001 - a part that breaks is a part that failed, said as such
            result = {"part": name, "ok": False, "checks": [{"check": "the part ran to its end", "ok": False,
                                                              "got": f"{type(error).__name__}: {error}"}], "facts": {}}
            print(f"  FAIL the part broke: {type(error).__name__}: {error}", flush=True)
        result.update(seconds=round(time.time() - started, 1), time=time.strftime("%Y-%m-%dT%H:%M:%S"))
        known[name] = result
        print(f"{stamp()} {name}: {'ok' if result['ok'] else 'NOT OK'} - {sum(1 for entry in result['checks'] if entry['ok'])} of "
              f"{len(result['checks'])} checks, {result['seconds']:.0f} s", flush=True)
    after = hashes()
    data = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": before, "files_after": after, "the_copies_stood_still": after == before,
            "as_the_builder_named_them": as_said, "parts": [known[name] for name in PARTS if name in known]}
    target.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")
    bad = [entry["part"] for entry in data["parts"] if not entry["ok"]]
    print(f"{stamp()} written: tmp/checker-b/b512/measure.json; parts {len(data['parts'])}, not ok: {bad or 'none'}; the copies stood "
          f"still: {data['the_copies_stood_still']}", flush=True)
    return 1 if bad or not as_said or not data["the_copies_stood_still"] else 0


def report() -> int:
    """results/verify/B-512.md from tmp/checker-b/b512/measure.json and the END line of my job (it runs nothing)."""
    data = read(WORK / "measure.json")
    if not data:
        print("no tmp/checker-b/b512/measure.json: run `measure` first")
        return 2
    jobs = ROOT / "tmp" / "checker-b" / "jobs"
    ends = []
    for folder in sorted((path for path in jobs.iterdir() if path.is_dir() and path.name.startswith("B-512_")), key=lambda path: path.name[-15:]):
        try:
            last = (folder / "log.txt").read_text(encoding="utf-8").splitlines()[-1]
            ends.append(dict(json.loads(last[4:]), folder=folder.name) if last.startswith("END ") else {"folder": folder.name})
        except (OSError, IndexError, ValueError):
            ends.append({"folder": folder.name})
    parts = {entry["part"]: entry for entry in data["parts"]}
    out = ["# B-512 - `pcbx all` with no accepted placed board ends on the board as it came, exit 1, never exit 3: verification by CHECKER-B", "",
           "BUILDER-C's repair of the hole B-510 leaves, without a switch, in the copy `tmp/builder-c/engine_b512` (= B-510's two files + "
           "B-512's edits; not in the tree: it moves with M2). Claimed for CHECKER-B by the coordinator's hand (D-338).", "",
           "## What was judged", "", "| File | The tree | B-510 alone (`engine_b510`) | B-510 + B-512 (`engine_b512`) |", "|---|---|---|---|"]
    for name in FILES:
        out.append(f"| `{name}` | {data['files']['tree'][name]} | {data['files']['without'][name]} | {data['files']['with'][name]} |")
    out += ["", f"The two copies have the hashes the builder named: {data['as_the_builder_named_them']}; they stood still while I measured: "
            f"{data['the_copies_stood_still']}. The task has no `outputs` in swarm/TASKS.json yet, so the END line of my job holds no file of "
            "it: the hashes above are read by my script at the job's start and its end.", "",
           "My job (tools/job.py, `--tree tmp/builder-c/engine_b512`): "
           + "; ".join(f"`{end['folder']}` exit {end.get('exit')}, {end.get('why')}, {end.get('seconds')} s" for end in ends) + ".", "",
           "## The diff, read (B-510's run.py -> B-512's: +148 -6 in 11 hunks)", "",
           "- One new function, `_the_board_as_it_came_instead`, and three lines of `_stage` that call it only where "
           "`_the_accepted_board_instead` (B-510's clause 2) named no board; `_open_rows_of` gets one optional argument (`filled`); one "
           "constant (the sentence). Nothing of pcbx/route, pcbx/run.py or the gate is in the diff.",
           "- The new function returns at once, with no side effect, unless `_refused_at_the_end(run)` (B-510's reading of the candidate, "
           "as Run.finish() reads it) gives a refusal - so it acts only where the run would end exit 3. Then: a copy of the input in the "
           "run's scratch, its sha256 checked against the run's own; `checks_failed` raised by the number of parts (at least 1) BEFORE "
           "`Run.candidate(copy, unchanged=True)`; then the rows of the input, the placement facts, `returned_as_it_came`, the log line, one "
           "row of deviations.csv, one paragraph of report.md. Every step stands in a try: an error is logged and the run ends as the last "
           "stage left it.",
           "- NAMED BY THE BUILDER, AND SO IT READS: a candidate no verdict is kept for is judged at the end of the stage where no placed "
           "board was accepted - the judgement Run.finish() would have paid for, taken over by finish() from the run's memory of verdicts.", "",
           "## The accept, point by point", "",
           "| Point | Verdict | What stands for it |", "|---|---|---|"]
    verdict = {}
    for number, part, words in (("1", "case", "where the last stage's candidate is refused and no placed board was ever accepted: the board "
                                                  "as it came, exit 1, the sentence in report.md, run.json and deviations.csv, every part NOT "
                                                  "PLACED, the open rows - never exit 3"),
                                 ("2", "tests", "unit tests through the real Run.finish(), one failing on the files as they stand"),
                                 ("3", "control", "it acts only where a run ends exit 3 today: two control rows of the kept state give the "
                                                  "same bytes with and without the lines")):
        entry = parts.get(part)
        verdict[number] = "NOT MEASURED" if entry is None else ("PASS" if entry["ok"] else "FAIL")
        out.append(f"| ({number}) {words} | **{verdict[number]}** | "
                   + ("-" if entry is None else f"{sum(1 for check in entry['checks'] if check['ok'])} of {len(entry['checks'])} checks of `{part}`") + " |")
    out.append("| (4) said in the report: what such a result scores | **READ, NOT MEASURED** | the builder's report says 20.41 for its constructed "
               "case on royalblue54l_feather (its job B-512_b512_as_it_came_probe_20261203-233410); I did not judge a returned input with "
               "pcbx check and bench/score.py |")
    out += ["", "## What was measured", ""]
    for name, entry in parts.items():
        out += [f"### `{name}` - {'ok' if entry['ok'] else 'NOT OK'} ({sum(1 for check in entry['checks'] if check['ok'])} of {len(entry['checks'])} "
                f"checks, {entry.get('seconds')} s, {entry.get('time')})", ""]
        for check in entry["checks"]:
            got = "" if check.get("got") in (None, "", [], {}) else f" - got `{str(check['got'])[:330].replace('|', '/').replace('`', chr(39))}`"
            out.append(f"- {'ok' if check['ok'] else '**FAIL**'}: {check['check']}{got}")
        out.append("")
    case_facts = (parts.get("case") or {}).get("facts") or {}
    if case_facts:
        new, old = case_facts.get("with") or {}, case_facts.get("without") or {}
        out += ["How `case` was made: `python -m pcbx all` on a copy of the frozen stage folder of `synth_led_2layer.place`, as the benchmark "
                f"starts the row (--time-limit {case_facts.get('time_limit_s')}), in both copies at the same time. ONE thing is put in "
                "through the environment of that call (a `sitecustomize` of my own, the engine's files untouched): when pcbx.gate is "
                "imported its `judge` is wrapped - the real judge runs and its verdict is returned as a refusal with one more break, "
                "`HR-OUT-03` (a finding that names no plane and no part, so B-510 takes no part back for it). "
                f"The judge was asked {new.get('judgements_made_refusals')} times with B-512 and {old.get('judgements_made_refusals')} times "
                f"without; the real judge had said ok {new.get('the_real_judge_said_ok')} and {old.get('the_real_judge_said_ok')} times. "
                f"With B-512: exit {new.get('exit_code')} after {new.get('seconds')} s, the board {new.get('board_sha')} = the input "
                f"{new.get('input_sha')}, placement {new.get('placement')}, {new.get('connections')} connections open with "
                f"{new.get('open_rows')} rows, gate entry `{new.get('gate')}`. Without: exit {old.get('exit_code')} after {old.get('seconds')} s, "
                f"a board: {old.get('board')}, REFUSED.md: {old.get('refused_md')}.", ""]
    out += ["## What was not measured", "",
            "- Point (4), the score of such a result: read in the builder's report, not measured by me.",
            "- The case is ONE row (5 parts, 9 connections) with a stand-in for the judge's verdict; a refusal the real judge gives for "
            "more open connections or for a finding of KiCad's alone on a real placed board was not met by any of the 70 place rows in "
            "results/runs (the builder's count), and I did not construct one.",
            "- `pcbx place` alone (the same `_stage`), the last resort of B-510 before the end (the builder's unit test covers it), and the "
            "branch 'an accepted placed board could not be named the result' were not run by me.",
            "- TestPcbxAll on these two files: it runs once on the M2 candidate (the coordinator's plan of 23:34).",
            "- What the benchmark should give a row that returns its input is not a question of this task: the builder named it for the "
            "benchmark's keepers, and it is the coordinator's to rule.", "",
            f"Made {time.strftime('%Y-%m-%dT%H:%M:%S')} by `python bench/verify/b512_as_it_came.py report` from tmp/checker-b/b512/measure.json. "
            "Repeat: `python bench/verify/b512_as_it_came.py measure` (one job, about 4 minutes, up to 1.1 GB)."]
    target = ROOT / "results" / "verify" / "B-512.md"
    target.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"written: results/verify/B-512.md ({len(out)} lines; sha256 {sha(target)[:12]}); the verdict: "
          + "; ".join(f"({number}) {value}" for number, value in verdict.items()))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("measure", "report"))
    parser.add_argument("--only", default="")
    arguments = parser.parse_args()
    if arguments.what == "report":
        return report()
    return measure([word for word in arguments.only.split(",") if word])


if __name__ == "__main__":
    sys.exit(main())
