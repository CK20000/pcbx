"""
bench/features/run.py - the feature tests of pcbx v2: scenes, their run and results/features.json (the CHECKER's; K-004).

    python bench/features/run.py list
    python bench/features/run.py run [--feature F1 ...] [--scene ID ...] [--engine DIR] [--scenes DIR] [--run-id ID] [--no-write]
        every scene (or the ones named): the scene's command is started as `python -m pcbx ...` in the engine's
        folder (the tree; `--engine DIR`: a copy that holds a candidate) with the scene's switch, on a COPY of the
        scene's input; the result board is measured from KiCad's own facts and DRC (bench/features/measures.py);
        results/features.json is written. Exit 0 = every feature that has scenes passes, 1 = one does not,
        2 = nothing could be run.
    python bench/features/run.py measure SCENE_DIR --board RESULT.kicad_pcb [--stdout FILE --exit-code N]
        the measures of one scene on a result that exists already (a builder's run folder, a stamp): one JSON document.

A SCENE is a folder bench/features/scenes/<F1..F6>/<id>/ with `scene.json` and its input (frozen once written):

    {"schema": 1, "id", "feature": "F1", "what": one sentence, "expect": "pass" | "fail",
     "input": "in/<stem>.kicad_pro",            the project; the run works on a copy of its folder
     "switch": "V2-AREA,V2-AREA-PLACE",          PCBX_TRY of the run ("" = none)
     "command": ["area", "place", "{project}", "--id", "ldo", "--out", "{out}"],     after `python -m pcbx`
     "exit_codes": [0],                          the exit codes this scene takes from the command
     "result": "{out}/<stem>.kicad_pcb",         the board to measure ("" = no board: only what the command says)
     "time_limit_s": 600,
     "measures": [{"kind": ..., ...}, ...],      see MEASURES below
     "expect_failing": ["name", ...]}            a negative scene: the measures that must be the failing ones

`expect: "fail"` is the NEGATIVE scene every feature has: the feature is asked for what cannot be done (an area too
small, a via no region can reach, a pair with no room for a meander) and the measure must say FAIL on it - a
measure that cannot fail measures nothing. A feature passes when every scene ends as expected; a scene that could
not run is never a pass.

`{project}` is the copied project file, `{board}` the copied board, `{in}` the copied input folder, `{out}` the
scene's run folder, `{scene}` the scene's own folder (read only), `{stdout}` the file the command's stdout was saved
to (a builder's claim that a measure CHECKS - `pins_file`, `lengths_file` - stands in the command's one document).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
ROOT = BENCH.parent
sys.path.insert(0, str(ROOT))

from bench.features import facts as kicad_facts                  # noqa: E402
from bench.features import measures as m                         # noqa: E402

SCENES = HERE / "scenes"
RESULT = ROOT / "results" / "features.json"
WORK = ROOT / "work" / "CHECKER" / "features" / "runs"
FEATURES = ("F1", "F2", "F3", "F4", "F5", "F6")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def scenes(features: Optional[List[str]] = None, ids: Optional[List[str]] = None, folder: Optional[Path] = None) -> List[dict]:
    """Every scene of bench/features/scenes (or of `folder`: the scenes a candidate brings, before they are in the
    tree), sorted by feature and id; a scene.json that cannot be read is a scene with `problem`."""
    found = []
    for path in sorted((folder or SCENES).glob("*/*/scene.json")):
        scene = read_json(path)
        if not isinstance(scene, dict):
            scene = {"id": path.parent.name, "feature": path.parent.parent.name, "problem": "scene.json cannot be read"}
        scene.setdefault("id", path.parent.name)
        scene.setdefault("feature", path.parent.parent.name)
        scene["folder"] = str(path.parent)
        if features and scene["feature"] not in features:
            continue
        if ids and scene["id"] not in ids:
            continue
        missing = [key for key in ("what", "expect", "input", "command", "measures") if key not in scene]
        if missing and "problem" not in scene:
            scene["problem"] = "scene.json has no " + ", ".join(missing)
        found.append(scene)
    return found


def fill(text: str, words: Dict[str, str]) -> str:
    for key, value in words.items():
        text = text.replace("{" + key + "}", value)
    return text


def lookup(document, dotted: str):
    """`result.pins` in a JSON document; None where a step is missing."""
    for key in [part for part in dotted.split(".") if part]:
        if isinstance(document, dict) and key in document:
            document = document[key]
        else:
            return None
    return document


def lengths_said(spec: dict, words: Dict[str, str]) -> Optional[dict]:
    """What pcbx says the nets measure, for the measure f4_lengths. None where the scene does not ask the comparison
    (no `lengths_file`). Where it asks and the command's document holds no lengths at the key, pcbx names NO length:
    {} - every net of the groups that KiCad measures then fails `pcbx_length_equals_kicad` by name (K-025; the runner
    handed None, and the comparison was silently not made)."""
    if "lengths_file" not in spec:
        return None
    found = lookup(read_json(fill(spec["lengths_file"], words)), spec.get("lengths_key", "result.lengths"))
    return found if isinstance(found, dict) else {}


# --------------------------------------------------------------------------------------------- the measures of a scene
def measure_scene(scene: dict, words: Dict[str, str], board_before: Optional[Path], board_after: Optional[Path],
                  stdout: str = "", exit_code: Optional[int] = None) -> List[dict]:
    """Every measure the scene names, on the result. KiCad is asked once per board for its facts and once for its
    DRC, and only when a measure needs it. A measure that raises is `could_not_run` with the error's words."""
    cache: Dict[str, object] = {}

    def facts(which: str) -> dict:
        board = board_before if which == "before" else board_after
        if board is None or not Path(board).is_file():
            raise kicad_facts.FactsError(f"no board {which} the run ({board})")
        key = "facts_" + which
        if key not in cache:                                         # filled under the INPUT's rules, as the DRC judges under them:
            cache[key] = kicad_facts.board_facts(board, context_from=Path(words["in"]),      # KiCad fills by the project
                                                 context_stem=Path(words["project"]).stem)   # BESIDE the board it loads
        return cache[key]

    def area_of(spec: dict) -> dict:
        """The scene's area - with the polygon the RESULT names where the scene says where it stands (`polygon_key`:
        an area the proof may have grown, A-103; whether it may is the measure f1_area_growth's)."""
        if not spec.get("polygon_key"):
            return spec["area"]
        polygon = lookup(read_json(fill(spec.get("claim_file", "{stdout}"), words)), spec["polygon_key"])
        if not polygon:
            raise kicad_facts.FactsError(f"no polygon at {spec['polygon_key']} in the command's document")
        return dict(spec["area"], polygon=polygon)

    def drc(which: str, extra_rules: str = "") -> dict:
        board = board_before if which == "before" else board_after
        if board is None or not Path(board).is_file():
            raise kicad_facts.FactsError(f"no board {which} the run ({board})")
        key = f"drc_{which}_{hash(extra_rules)}"
        if key not in cache:                                         # the rules are the INPUT's, never the result folder's
            cache[key] = kicad_facts.drc_report(board, context_from=Path(words["in"]), extra_rules=extra_rules,
                                                context_stem=Path(words["project"]).stem)
            if not cache[key]["rules_found"]:
                raise kicad_facts.FactsError(f"no project file {Path(words['project']).name} beside the scene's input: "
                                             f"KiCad would judge under its own defaults")
        return cache[key]

    def pins_of(spec: dict) -> Optional[list]:
        if "pins" in spec:
            return spec["pins"]
        if "pins_file" in spec:                                       # the builder's pins are a CLAIM: KiCad's facts check it
            found = lookup(read_json(fill(spec["pins_file"], words)), spec.get("pins_key", "result.pins"))
            if found is None:
                raise kicad_facts.FactsError(f"no pins in {spec['pins_file']} at {spec.get('pins_key', 'result.pins')}")
            return found
        return None

    out: List[dict] = []
    for spec in scene.get("measures") or []:
        kind = spec.get("kind", "?")
        try:
            if kind == "one_document":
                found = m.f6_one_document(stdout, exit_code if exit_code is not None else -1)
            elif kind == "new_errors":
                # D-039: in a scene that PROVES AN AREA (it has an f1_proof measure) the exits of that area dangle by
                # design - set apart from KiCad's facts; any other scene gets no exception
                proof = next((other for other in scene.get("measures") or [] if other.get("kind") == "f1_proof"), None)
                exits = m.exits_dangling(drc("after"), facts("after"), area_of(proof), proof["parts"]) if proof is not None else None
                found = [m.new_errors(drc("before"), drc("after"), ignore=spec.get("ignore", ()), exits=exits)]
            elif kind == "parts_kept":
                found = [m.parts_kept(facts("before"), facts("after"), spec.get("may_move", ()))]
            elif kind == "f1_parts_inside":
                found = [m.f1_parts_inside(facts("after"), area_of(spec), spec["parts"])]
            elif kind == "f1_proof":
                found = m.f1_proof(facts("after"), area_of(spec), spec["parts"], pins_of(spec), spec.get("region_nets"))
            elif kind == "f1_area_growth":                            # the drawn polygon against the one the result names
                document = read_json(fill(spec.get("claim_file", "{stdout}"), words))
                found = m.f1_area_growth(facts("after"), spec["area"], lookup(document, spec.get("polygon_key", "result.polygon")),
                                         spec["parts"], spec.get("other_areas", ()), bool(spec.get("area_may_grow")),
                                         lookup(document, spec.get("growth_key", "result.growth")))
            elif kind == "f2_regions":
                found = m.f2_regions(facts("after"), spec["rails"])
            elif kind == "f2_uncovered_named":                        # the feature's own list against KiCad's fill
                claimed = lookup(read_json(fill(spec.get("claim_file", "{stdout}"), words)), spec.get("claim_key", "result.uncovered"))
                found = [m.f2_uncovered_named(facts("after"), spec["rails"], claimed)]
            elif kind == "f3_fanout":
                found = m.f3_fanout(facts("after"), spec["ref"], spec.get("plane_layers"), spec.get("inward", True),
                                    spec.get("escape_target", 1.0), spec.get("pins", "all"))
            elif kind == "f4_lengths":
                judged = drc("after", m.length_rules(spec["groups"]))
                pieces, cannot = m.with_pieces(facts("after"), [f"within_tolerance {group['id']}" for group in spec["groups"]])
                found = cannot if pieces is None else m.f4_lengths(judged, spec["groups"], pieces.open_by_net(),
                                                                   lengths_said(spec, words),
                                                                   plain=m.plain_lengths(facts("after")))      # K-019
            elif kind == "f5_moves":
                found = m.f5_moves(facts("before"), facts("after"), drc("before"), drc("after"), spec["limit_mm"],
                                   spec.get("may_move"), spec.get("net"))
            else:
                found = [m.could_not_run(kind, None, f"bench/features/run.py knows no measure of the kind {kind!r}")]
        except Exception as error:                                   # KiCad gave nothing, a key is missing in the scene
            found = [m.could_not_run(kind, None, f"{type(error).__name__}: {str(error)[:300]}")]
        for entry in found:
            entry["kind"] = kind
        out += found
    return out


def verdict(scene: dict, measures: List[dict], exit_code: Optional[int]) -> dict:
    """{"state": pass | fail | could_not_run, "as_expected": bool, "why"} of one scene."""
    state = m.summary(measures)
    why = []
    accepted = scene.get("exit_codes")
    if exit_code is not None and accepted is not None and exit_code not in accepted:
        why.append(f"the command ended with exit code {exit_code}, the scene takes {accepted}")
        if scene.get("expect") == "pass":
            state = "fail" if state != "could_not_run" else state
    failing = sorted(entry["name"] for entry in measures if entry["state"] == "fail")
    cannot = sorted(entry["name"] for entry in measures if entry["state"] == "could_not_run")
    expected = scene.get("expect") == state
    if scene.get("expect") == "fail" and state == "fail" and scene.get("expect_failing"):
        named = set(scene["expect_failing"])
        if not named & set(failing):
            expected = False
            why.append(f"it fails, but not on what the scene is about ({', '.join(sorted(named))}): {', '.join(failing)}")
    if cannot:
        why.append("could not run: " + ", ".join(cannot[:6]))
    if failing:
        why.append("failing: " + ", ".join(failing[:8]))
    return {"state": state, "as_expected": bool(expected and state != "could_not_run"), "why": "; ".join(why)}


# --------------------------------------------------------------------------------------------- one scene, run
def run_scene(scene: dict, engine: Path, run_dir: Path, python: str = sys.executable) -> dict:
    record = {"id": scene["id"], "feature": scene["feature"], "what": scene.get("what", ""), "expect": scene.get("expect"),
              "switch": scene.get("switch", ""), "state": "could_not_run", "as_expected": False, "measures": [],
              "exit_code": None, "seconds": None, "why": ""}
    if scene.get("problem"):
        record["why"] = scene["problem"]
        return record
    folder = Path(scene["folder"])
    project = folder / scene["input"]
    if not project.is_file():
        record["why"] = f"the scene's input {scene['input']} is not there"
        return record
    work = run_dir / scene["id"]
    shutil.rmtree(work, ignore_errors=True)
    copy = work / "in"
    shutil.copytree(project.parent, copy)
    out = work / "out"
    board = (copy / project.name).with_suffix(".kicad_pcb")
    words = {"project": str(copy / project.name), "board": str(board), "in": str(copy), "out": str(out), "scene": str(folder),
             "stdout": str(work / "stdout.txt")}
    command = [python, "-m", "pcbx"] + [fill(str(word), words) for word in scene["command"]]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for key in ("PCBX_TRY", "PCBX_IMPROVEMENTS_FILE"):
        env.pop(key, None)
    if scene.get("switch"):
        env["PCBX_TRY"] = scene["switch"]
    started = time.time()
    try:
        done = subprocess.run(command, cwd=str(engine), env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", creationflags=NO_WINDOW,
                              timeout=float(scene.get("time_limit_s", 900)))
        stdout, stderr, code = done.stdout or "", done.stderr or "", done.returncode
    except subprocess.TimeoutExpired as error:
        record.update(seconds=round(time.time() - started, 1), why=f"the command did not end in {scene.get('time_limit_s', 900)} s")
        (work / "stdout.txt").write_text(str(error.stdout or ""), encoding="utf-8")
        record["state"] = "fail" if scene.get("expect") == "pass" else "could_not_run"
        return record
    record.update(exit_code=code, seconds=round(time.time() - started, 1))
    (work / "stdout.txt").write_text(stdout, encoding="utf-8")
    (work / "stderr.txt").write_text(stderr, encoding="utf-8")
    result = Path(fill(scene["result"], words)) if scene.get("result") else None
    before = board if board.is_file() else None
    # the input must be what the scene froze: an engine that writes into its input is caught here (HR-OUT-01)
    changed = [path.name for path in project.parent.iterdir() if path.is_file()
               and (copy / path.name).is_file() and (copy / path.name).read_bytes() != path.read_bytes()]
    measures = measure_scene(scene, words, before, result, stdout, code)
    if changed:
        measures.append(m.measure("input_untouched", len(changed), 0, "fail", "the command wrote into its input: " + ", ".join(changed[:6])))
    record["measures"] = measures
    record.update(verdict(scene, measures, code))
    record["run_folder"] = str(work)
    return record


def run(features: Optional[List[str]], ids: Optional[List[str]], engine: Path, run_id: str, write: bool = True,
        folder: Optional[Path] = None) -> int:
    """`folder`: scenes that are not the tree's (a candidate's, in its copy) - such a run is always `partial`: it
    writes its run folder alone, never results/features.json."""
    chosen = scenes(features, ids, folder)
    if not chosen:
        print(json.dumps({"ok": False, "error": f"no scene in {folder or SCENES}" + (f" for {features or ids}" if features or ids else "")}))
        return 2
    run_dir = WORK / run_id
    by_feature: Dict[str, List[dict]] = {name: [] for name in FEATURES}
    for index, scene in enumerate(chosen, start=1):
        print(f"PROGRESS {index - 1}/{len(chosen)} scenes", file=sys.stderr, flush=True)
        record = run_scene(scene, engine, run_dir)
        by_feature.setdefault(scene["feature"], []).append(record)
        print(f"  {scene['feature']} {scene['id']:36s} expect {str(scene.get('expect')):4s} -> {record['state']:13s} "
              f"{'as expected' if record['as_expected'] else 'NOT AS EXPECTED'}  {record['seconds']} s", file=sys.stderr, flush=True)
    print(f"PROGRESS {len(chosen)}/{len(chosen)} scenes", file=sys.stderr, flush=True)
    document = {"schema": 1, "written": now(), "run": run_id, "engine": "." if engine == ROOT else str(engine),
                "scenes_run": len(chosen), "partial": bool(features or ids or folder),
                "scenes_from": str(folder) if folder else "bench/features/scenes", "features": {}}
    for name in sorted(by_feature):
        records = by_feature[name]
        negative = [record for record in records if record["expect"] == "fail"]
        if not records:
            state = "no_scenes"
        elif any(record["state"] == "could_not_run" for record in records):
            state = "could_not_run"
        else:
            state = "pass" if all(record["as_expected"] for record in records) else "fail"
        document["features"][name] = {
            "state": state, "scenes": len(records), "negative_scenes": len(negative),
            "enough_scenes": len(records) >= 3 and len(negative) >= 1,       # K-004: three or more, one of them negative
            "not_as_expected": [record["id"] for record in records if not record["as_expected"]], "results": records}
    with_scenes = [entry for entry in document["features"].values() if entry["scenes"]]
    document["ok"] = bool(with_scenes) and all(entry["state"] == "pass" for entry in with_scenes)
    if write:
        write_json(RESULT if not document["partial"] else run_dir / "features.json", document)
    print(json.dumps({"ok": document["ok"], "command": "features run", "run": run_id, "written": write and not document["partial"],
                      "features": {name: {"state": entry["state"], "scenes": entry["scenes"], "not_as_expected": entry["not_as_expected"]}
                                   for name, entry in document["features"].items()}}, ensure_ascii=False))
    if not with_scenes:
        return 2
    return 0 if document["ok"] else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    p = sub.add_parser("run")
    p.add_argument("--feature", action="append", choices=FEATURES)
    p.add_argument("--scene", action="append")
    p.add_argument("--engine", default="", help="the folder whose pcbx is run: a copy that holds a candidate (default: the tree)")
    p.add_argument("--run-id", default="")
    p.add_argument("--no-write", action="store_true", help="results/features.json is left as it is")
    p.add_argument("--scenes", default="", help="another scenes folder than the tree's: the scenes a candidate brings in its "
                                                "copy (<copy>/bench/features/scenes); such a run never writes results/features.json")
    p = sub.add_parser("measure")
    p.add_argument("scene_dir")
    p.add_argument("--board", default="")
    p.add_argument("--before", default="", help="the input board (default: the scene's own)")
    p.add_argument("--out", default="", help="the run folder the scene's {out} stands for")
    p.add_argument("--stdout", default="")
    p.add_argument("--exit-code", type=int, default=None)
    args = parser.parse_args(argv)
    if args.command == "list":
        found = scenes()
        print(json.dumps({"ok": True, "command": "features list", "scenes": [
            {key: scene.get(key) for key in ("feature", "id", "expect", "what", "switch", "problem")} for scene in found]},
            ensure_ascii=False))
        return 0
    if args.command == "run":
        engine = Path(args.engine).resolve() if args.engine else ROOT
        if not (engine / "pcbx" / "__init__.py").is_file():
            print(json.dumps({"ok": False, "error": f"no pcbx in {engine}"}))
            return 2
        folder = Path(args.scenes).resolve() if args.scenes else None
        if folder is not None and not folder.is_dir():
            print(json.dumps({"ok": False, "error": f"no scenes folder {folder}"}))
            return 2
        return run(args.feature, args.scene, engine, args.run_id or datetime.now().strftime("%Y%m%d_%H%M%S"),
                   write=not args.no_write, folder=folder)
    scene = read_json(Path(args.scene_dir) / "scene.json")
    if not isinstance(scene, dict):
        print(json.dumps({"ok": False, "error": f"no scene.json in {args.scene_dir}"}))
        return 2
    folder = Path(args.scene_dir).resolve()
    project = folder / scene["input"]
    before = Path(args.before) if args.before else project.with_suffix(".kicad_pcb")
    words = {"project": str(project), "board": str(before), "in": str(project.parent), "out": args.out, "scene": str(folder),
             "stdout": args.stdout}
    stdout = Path(args.stdout).read_text(encoding="utf-8") if args.stdout else ""
    measures = measure_scene(scene, words, before, Path(args.board) if args.board else None, stdout, args.exit_code)
    found = verdict(scene, measures, args.exit_code)
    print(json.dumps(dict({"ok": found["as_expected"], "command": "features measure", "scene": scene.get("id"),
                           "expect": scene.get("expect")}, **found, measures=measures), ensure_ascii=False))
    return 0 if found["as_expected"] else 1


if __name__ == "__main__":
    sys.exit(main())
