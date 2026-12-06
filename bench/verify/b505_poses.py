"""B-505 verified by CHECKER-B's own measurement: the poses KiCad's library comparison does not accept.

    python bench/verify/b505_poses.py kicad    [--board esc_rev1]   my own question to KiCad, pose by pose
    python bench/verify/b505_poses.py ask      [--board esc_rev1]   pcbx's answer, the jobs it starts, the cache
    python bench/verify/b505_poses.py unjudged [--board public_devobordo]
    python bench/verify/b505_poses.py placed   --result BOARD [--board esc_rev1]
    python bench/verify/b505_poses.py report

The accept text (ACCEPTANCE_NOTES N-027 (2), D-180): (1) ONE question to KiCad per project, cached by the hash of the
project's board and libraries: for every footprint the placer may turn, the poses (0 / 90 / 180 / 270 degrees, each
side) at which KiCad's DRC reports a `lib_footprint_mismatch` that the pose of the input does not have; (2) where the
project counts that type as an error those poses are closed to the placer, run.json and the report name them; (3)
esc_rev1: the quarter turns of the TO-252-2 footprints are closed, 0 and 180 degrees stay open, and KiCad's count of
the type on a placed result is the input's; a project that does not count the type keeps every pose; the cache is
not asked twice for one project.

HOW IT IS MEASURED HERE - nothing of the BUILDER's tests, and not pcbx's own moves:
  kicad     the place input of the board is copied; KiCad's OWN Python (pcbnew) turns and flips footprints -
            (a) every movable part at once into each of the eight poses, (b) ONE part alone into one pose, for a
            sample of parts the BUILDER calls closed and parts it calls open - and KiCad's DRC (kicad-cli, the
            project's own severities and rules beside the board) names the footprints of `lib_footprint_mismatch`.
            A pose is closed BY MY MEASUREMENT when KiCad names the part there and not on the input.
  ask       pcbx.place.poses.ask() with an empty cache folder of mine: the KiCad jobs it starts are counted by
            wrapping pcbx.kicad.drc; a second call must start none and give the same answer; its `closed` is
            compared pose by pose with `kicad` (a).
  unjudged  a project that counts the type as a warning: closed_poses() == {} and no KiCad job.
  placed    KiCad's count of the type on a result board of `pcbx all` against the input's (my own DRC run on both).
Each command is ONE process; KiCad's children run one after the other. Start it through tools/job.py.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
DATA = ROOT / "results" / "verify_data" / "B-505"
WORK = ROOT / "tmp" / "checker-b" / "verify_b505"
TYPE = "lib_footprint_mismatch"
POSES = [(side, rot) for side in ("F", "B") for rot in (0.0, 90.0, 180.0, -90.0)]


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S") + "+05:30"


def place_input(board: str) -> Path:
    manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
    row = next(row for row in manifest["rows"] if row["board"] == board and row["stage"] == "place")
    return ROOT / row["input"]


# KiCad's own code moves the parts: every footprint that is not locked (or the named ones) is put on a side and at an
# angle, its place kept. Flip() mirrors about the part's own position (left-right, as the editor's F key does).
_MOVE = r'''
import sys, json, pcbnew
source, target, side, angle, names = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5]
wanted = set(name for name in names.split(",") if name)
board = pcbnew.LoadBoard(source)
moved, state = [], {}
for footprint in board.GetFootprints():
    reference = footprint.GetReference()
    state[reference] = {"side": "B" if footprint.IsFlipped() else "F",
                        "angle": round(footprint.GetOrientationDegrees(), 3), "locked": bool(footprint.IsLocked())}
    if footprint.IsLocked() or (wanted and reference not in wanted):
        continue
    if side != "-":
        if (side == "B") != footprint.IsFlipped():
            footprint.Flip(footprint.GetPosition(), False)
        footprint.SetOrientationDegrees(angle)
    moved.append(reference)
if side != "-":
    pcbnew.SaveBoard(target, board)
print("RESULT " + json.dumps({"moved": sorted(moved), "state": state}))
'''


def kicad_move(source: Path, target: Path, side: str, angle: float, names: Optional[List[str]] = None) -> dict:
    from pcbx import kicad
    output = kicad.run_python(_MOVE, [str(source), str(target), side, str(angle), ",".join(names or [])], timeout=300.0)
    line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
    if line is None:
        raise ValueError(f"KiCad's Python gave no answer for {source.name}: {output[-300:]}")
    return json.loads(line[7:])


def kicad_names(board_path: Path) -> Dict[str, object]:
    """KiCad's DRC on a board file with its project beside it -> the footprints named in the type, as errors."""
    from pcbx import kicad
    cli = Path(kicad.find().cli)
    report = board_path.with_suffix(".drc.json")
    done = subprocess.run([str(cli), "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", "--output",
                           str(report), str(board_path)], capture_output=True, text=True, timeout=900)
    data = read_json(report) or {}
    named, severities = [], set()
    for entry in data.get("violations") or []:
        if entry.get("type") != TYPE:
            continue
        severities.add(str(entry.get("severity", "")).lower())
        if str(entry.get("severity", "")).lower() != "error":
            continue
        for item in entry.get("items") or []:
            text = str(item.get("description", ""))
            if text.startswith("Footprint "):
                named.append(text[len("Footprint "):].strip())
    return {"named": sorted(set(named)), "findings": sum(1 for entry in data.get("violations") or [] if entry.get("type") == TYPE),
            "severities": sorted(severities), "exit": done.returncode, "report": bool(data)}


def copy_project(source_board: Path, folder: Path) -> Path:
    """The whole input folder of the row (project file, rules, schematic, libraries) into `folder`."""
    if folder.exists():
        shutil.rmtree(folder)
    shutil.copytree(source_board.parent, folder)
    return folder / source_board.name


def command_kicad(board: str, sample: Optional[str]) -> int:
    source = place_input(board)
    work = WORK / board / "kicad"
    started = time.time()
    base_board = copy_project(source, work / "input")
    state = kicad_move(base_board, base_board, "-", 0.0)["state"]
    base = kicad_names(base_board)
    movable = sorted(ref for ref, entry in state.items() if not entry["locked"])
    print(f"{board}: {len(state)} footprints, {len(movable)} not locked; as the board came KiCad names {len(base['named'])} "
          f"in {TYPE} (severities {base['severities']})", flush=True)
    all_poses: Dict[str, List[str]] = {}
    for side, angle in POSES:
        key = f"{side}/{angle:g}"
        target = copy_project(source, work / f"all_{side}_{angle:g}")
        kicad_move(target, target, side, angle)
        all_poses[key] = kicad_names(target)["named"]
        print(f"  every movable part at {key}: KiCad names {len(all_poses[key])}", flush=True)
    inherent = set(base["named"])
    closed: Dict[str, List[List[object]]] = {}
    for key, named in all_poses.items():
        side, angle = key.split("/")
        for ref in named:
            if ref not in inherent and ref in movable:
                closed.setdefault(ref, []).append([side, float(angle)])
    # (b) one part alone: parts that are closed somewhere, at a closed pose and at an open one; and parts never closed
    singles = []
    chosen = [name.strip() for name in (sample or "").split(",") if name.strip()]
    if not chosen:
        chosen = sorted(closed)[:4] + [ref for ref in movable if ref not in closed and ref not in inherent][:2]
    for ref in chosen:
        closed_here = {(side, angle) for side, angle in (tuple(pose) for pose in closed.get(ref, []))}
        wanted = sorted(closed_here)[:1] + [pose for pose in POSES if pose not in closed_here][:1]
        if not closed_here:
            wanted = [("F", 90.0), ("B", -90.0)]
        for side, angle in wanted:
            target = copy_project(source, work / f"one_{ref}_{side}_{angle:g}")
            kicad_move(target, target, side, angle, [ref])
            named = kicad_names(target)["named"]
            added = sorted(set(named) - inherent)
            lost = sorted(inherent - set(named))
            singles.append({"part": ref, "pose": [side, angle], "by_all_parts_at_once": [side, angle] in closed.get(ref, []),
                            "named_alone": ref in named, "added": added, "lost": lost,
                            "agrees": (ref in named and ref not in inherent) == ([side, angle] in closed.get(ref, []))
                                      and set(added) <= {ref}})
            print(f"  {ref} alone at {side}/{angle:g}: named {ref in named}; added {added}; lost {lost}; closed by the "
                  f"eight boards: {[side, angle] in closed.get(ref, [])}", flush=True)
    data = {"board": board, "time": now(), "seconds": round(time.time() - started, 1), "input": str(source.relative_to(ROOT)),
            "footprints": len(state), "movable": len(movable), "input_named": base["named"], "input_severities": base["severities"],
            "poses": all_poses, "closed": closed, "closed_parts": len(closed),
            "closed_poses": sum(len(poses) for poses in closed.values()), "singles": singles,
            "state": {ref: state[ref] for ref in sorted(closed)}}
    write_json(DATA / f"kicad_{board}.json", data)
    print(f"closed by my measurement: {data['closed_parts']} parts, {data['closed_poses']} poses; one part alone agrees with "
          f"the eight boards in {sum(1 for entry in singles if entry['agrees'])} of {len(singles)} cases "
          f"({data['seconds']} s) -> {(DATA / f'kicad_{board}.json').relative_to(ROOT).as_posix()}")
    shutil.rmtree(work, ignore_errors=True)
    return 0


def command_ask(board: str) -> int:
    from pcbx import kicad
    from pcbx.place import poses
    from pcbx.project import Project
    source = place_input(board)
    cache_root = WORK / board / "cache"
    if cache_root.exists():
        shutil.rmtree(cache_root)
    cache_root.mkdir(parents=True)
    kicad.TMP = cache_root                               # an empty cache of mine: the question must be put to KiCad
    counted = {"jobs": 0}
    real = kicad.drc

    def counting(*arguments, **keywords):
        counted["jobs"] += 1
        return real(*arguments, **keywords)

    kicad.drc = counting
    project = Project.open(str(source))
    started = time.time()
    first = poses.ask(project)
    first_seconds, first_jobs = round(time.time() - started, 1), counted["jobs"]
    files = sorted(path.name for path in (cache_root / "footprint_poses").glob("*.json"))
    started = time.time()
    second = poses.ask(Project.open(str(source)))
    second_seconds, second_jobs = round(time.time() - started, 2), counted["jobs"] - first_jobs
    closed_now = poses.closed_poses(Project.open(str(source)))
    mine = read_json(DATA / f"kicad_{board}.json") or {}

    def as_set(closed):
        return {(ref, str(pose[0]), float(pose[1])) for ref, entries in (closed or {}).items() for pose in entries}

    theirs, own = as_set(first.get("closed")), as_set(mine.get("closed"))
    data = {"board": board, "time": now(), "judged": poses.judged(project), "first": {"seconds": first_seconds, "kicad_jobs": first_jobs,
            "jobs_it_says": first.get("jobs"), "closed_parts": len(first.get("closed") or {}),
            "closed_poses": len(theirs), "movable": first.get("movable"), "input_named": len(first.get("input") or [])},
            "cache_files": files, "second": {"seconds": second_seconds, "kicad_jobs": second_jobs, "same_answer": second == first},
            "closed_poses_gives_the_same": as_set(closed_now) == theirs, "closed": first.get("closed"),
            "against_my_measurement": {"measured": bool(mine), "the_same": theirs == own if mine else None,
                                       "only_pcbx": sorted(theirs - own) if mine else None,
                                       "only_kicad_by_me": sorted(own - theirs) if mine else None}}
    write_json(DATA / f"ask_{board}.json", data)
    print(f"{board}: the project counts {TYPE} as an error: {data['judged']}")
    print(f"  first question: {first_jobs} KiCad jobs ({first.get('jobs')} by its own count), {first_seconds} s; closed "
          f"{data['first']['closed_parts']} parts / {data['first']['closed_poses']} poses; cache files {files}")
    print(f"  second question: {second_jobs} KiCad jobs, {second_seconds} s, the same answer: {second == first}")
    if mine:
        print(f"  against my own measurement ({mine.get('closed_parts')} parts / {mine.get('closed_poses')} poses): the same "
              f"{theirs == own}; only pcbx {sorted(theirs - own)[:8]}; only mine {sorted(own - theirs)[:8]}")
    else:
        print("  my own measurement is not there yet: run `kicad` first")
    shutil.rmtree(WORK / board / "cache", ignore_errors=True)
    return 0


def command_unjudged(board: str) -> int:
    from pcbx import kicad
    from pcbx.place import poses
    from pcbx.project import Project
    source = place_input(board)
    cache_root = WORK / board / "cache_unjudged"
    if cache_root.exists():
        shutil.rmtree(cache_root)
    cache_root.mkdir(parents=True)
    kicad.TMP = cache_root
    counted = {"jobs": 0}
    real = kicad.drc

    def counting(*arguments, **keywords):
        counted["jobs"] += 1
        return real(*arguments, **keywords)

    kicad.drc = counting
    project = Project.open(str(source))
    severity = str((project.pro.severities if getattr(project, "pro", None) is not None else {}).get(TYPE, "warning (KiCad's default)"))
    closed = poses.closed_poses(project)
    data = {"board": board, "time": now(), "severity_in_the_project": severity, "judged": poses.judged(project),
            "closed": closed, "kicad_jobs": counted["jobs"], "cache_files": sorted(path.name for path in cache_root.rglob("*.json"))}
    write_json(DATA / f"unjudged_{board}.json", data)
    print(f"{board}: {TYPE} is '{severity}' in the project; judged {data['judged']}; closed poses {closed}; KiCad jobs "
          f"{counted['jobs']}; cache files {data['cache_files']}")
    shutil.rmtree(cache_root, ignore_errors=True)
    return 0 if not closed and counted["jobs"] == 0 and not data["judged"] else 1


def command_placed(board: str, result: Path) -> int:
    source = place_input(board)
    work = WORK / board / "placed"
    base_board = copy_project(source, work / "input")
    base = kicad_names(base_board)
    target = copy_project(source, work / "result")
    shutil.copyfile(result, target)                      # the result board under the input's own project and rules
    placed = kicad_names(target)
    state_before = kicad_move(base_board, base_board, "-", 0.0)["state"]
    state_after = kicad_move(target, target, "-", 0.0)["state"]
    turned = sorted(ref for ref in state_after if ref in state_before and (
        state_after[ref]["side"] != state_before[ref]["side"] or abs(state_after[ref]["angle"] - state_before[ref]["angle"]) > 0.01))
    data = {"board": board, "time": now(), "result": str(result), "input_named": base["named"], "result_named": placed["named"],
            "added": sorted(set(placed["named"]) - set(base["named"])), "lost": sorted(set(base["named"]) - set(placed["named"])),
            "parts_turned_or_flipped": len(turned), "severities": placed["severities"]}
    write_json(DATA / f"placed_{board}.json", data)
    print(f"{board}: KiCad names {len(base['named'])} footprints in {TYPE} on the input and {len(placed['named'])} on the result "
          f"({len(turned)} parts stand turned or flipped); added by the placement: {data['added']}; lost: {data['lost']}")
    shutil.rmtree(work, ignore_errors=True)
    return 0 if not data["added"] else 1


def command_report() -> int:
    print("data files:")
    for path in sorted(DATA.glob("*.json")):
        data = read_json(path) or {}
        print(f"  {path.name}: {json.dumps({key: data[key] for key in list(data)[:6]}, ensure_ascii=False)[:300]}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("kicad", "ask", "unjudged", "placed", "report"))
    parser.add_argument("--board")
    parser.add_argument("--sample", help="kicad: the parts to turn alone (default: four closed ones and two open ones)")
    parser.add_argument("--result", help="placed: a result board of pcbx all for this board")
    arguments = parser.parse_args(argv)
    if arguments.command == "kicad":
        return command_kicad(arguments.board or "esc_rev1", arguments.sample)
    if arguments.command == "ask":
        return command_ask(arguments.board or "esc_rev1")
    if arguments.command == "unjudged":
        return command_unjudged(arguments.board or "public_devobordo")
    if arguments.command == "placed":
        if not arguments.result:
            parser.error("placed needs --result BOARD")
        return command_placed(arguments.board or "esc_rev1", Path(arguments.result))
    return command_report()


if __name__ == "__main__":
    sys.exit(main())
