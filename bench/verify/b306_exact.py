"""
bench/verify/b306_exact.py - CHECKER-B's own measurement for the verification of task B-306 (pcbx/route/exact.py).

    python bench/verify/b306_exact.py agreement [--boards a,b] [--count 200] [--group 10] [--seed N]
    python bench/verify/b306_exact.py ladder        margin 0: a ladder of gaps round the clearance, Exact and KiCad
    python bench/verify/b306_exact.py margin        the same ladder beside a line on Edge.Cuts and one on Margin
    python bench/verify/b306_exact.py case013       CASE-013 rebuilt: via copper 0.10, hole wall 0.18, rule 0.20
    python bench/verify/b306_exact.py speed [--count 20000]
    python bench/verify/b306_exact.py report        results/verify/B-306.md from the data of the four commands

Nothing of the BUILDER's tests is used: the candidates are drawn here (own generator, own seed), they are written
into a copy of the board file as text (own code, not Board.add_track), and KiCad's DRC - pcbx.checker.drc.run: on
a copy, zones filled by KiCad - says what KiCad thinks of each. The accept text is BUILDER-A's request of
2026-12-01 05:10 (swarm/inbox/BUILDER-B.md): CASE-013; Exact says clean exactly when KiCad reports no additional
error of the types Exact names, on 200 random candidates on each of four bench route inputs (a miss is a defect,
false alarms below 2 %); index of h743_fc under 5 s and 2 000 candidates per second; margin 0.

Data: results/verify_data/B-306/*.json (the area of CHECKER-B); scratch: tmp/checker-b/verify_b306/.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import shutil
import sys
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shapely.geometry import LineString, Point                    # noqa: E402

from pcbx.checker import drc                                      # noqa: E402
from pcbx.project import Project                                  # noqa: E402
from pcbx.route.exact import Exact                                # noqa: E402

DATA = ROOT / "results" / "verify_data" / "B-306"
SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b306"
EVIDENCE = ROOT / "results" / "verify" / "B-306.md"
BOARDS = ("pw_test1", "synth_led_2layer", "public_devobordo", "h743_fc")       # the four the request names
# the DRC types Exact gives its problems (BUILDER-A's list); KiCad's `tracks_crossing` is its name for two tracks of
# different nets that cross - Exact calls every touching copper `shorting_items`
TYPES = ("clearance", "hole_clearance", "hole_to_hole", "copper_edge_clearance", "items_not_allowed",
         "shorting_items", "track_width", "via_diameter", "drill_out_of_range", "annular_width")
SAME_AS = {"tracks_crossing": "shorting_items"}
WIDTHS = (0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.8, 1.0)
VIAS = ((0.4, 0.2), (0.6, 0.3))
_NET = re.compile(r'^\s*\(net\s+(\d+)\s+"((?:[^"\\]|\\.)*)"\)\s*$', re.M)


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


EXACT_FILE = ROOT / "pcbx" / "route" / "exact.py"


def exact_sha256() -> str:
    """The file that is being verified, as it is now."""
    import hashlib
    return hashlib.sha256(EXACT_FILE.read_bytes()).hexdigest()


MEASURED_SHA256 = exact_sha256()          # the file this process imported (read when the process started)


def write_json(path: Path, data) -> None:
    """Every data file says which pcbx/route/exact.py it measured."""
    if isinstance(data, dict):
        data.setdefault("exact_sha256", MEASURED_SHA256)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def route_input(board: str) -> Path:
    manifest = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))
    row = next(row for row in manifest["rows"] if row["id"] == f"{board}.route")
    return ROOT / row["input"]


# --------------------------------------------------------------------------------------------- candidates
def net_codes_of(text: str) -> Dict[str, int]:
    """{net name: code} from the net table of a board file (a text scan of `(net N "name")` lines)."""
    return {name.replace('\\"', '"'): int(code) for code, name in _NET.findall(text) if name}


def as_text(candidate: dict, code: int) -> str:
    """A candidate as KiCad writes such an item into a board file."""
    if candidate["kind"] == "track":
        (x1, y1), (x2, y2) = candidate["start"], candidate["end"]
        return (f'\t(segment\n\t\t(start {x1:.6f} {y1:.6f})\n\t\t(end {x2:.6f} {y2:.6f})\n'
                f'\t\t(width {candidate["width"]:.6f})\n\t\t(layer "{candidate["layer"]}")\n\t\t(net {code})\n'
                f'\t\t(uuid "{candidate["uuid"]}")\n\t)\n')
    x, y = candidate["at"]
    first, last = candidate["layers"]
    return (f'\t(via\n\t\t(at {x:.6f} {y:.6f})\n\t\t(size {candidate["size"]:.6f})\n\t\t(drill {candidate["drill"]:.6f})\n'
            f'\t\t(layers "{first}" "{last}")\n\t\t(net {code})\n\t\t(uuid "{candidate["uuid"]}")\n\t)\n')


def board_with(source: Path, target: Path, candidates: List[dict]) -> None:
    """A copy of the board file with the candidates written before its last bracket; the project files beside
    the source are copied beside the copy (they are the rules KiCad applies)."""
    text = source.read_text(encoding="utf-8")
    codes = net_codes_of(text)
    end = text.rstrip().rfind(")")
    added = "".join(as_text(candidate, codes[candidate["net"]]) for candidate in candidates)
    target.parent.mkdir(parents=True, exist_ok=True)
    drc.copy_context(source.parent, target.parent, source.stem)
    target.write_text(text[:end] + added + ")\n", encoding="utf-8", newline="\n")


def for_exact(candidate: dict) -> dict:
    return {key: value for key, value in candidate.items() if key not in ("uuid", "how")}


def draw(board, rng: random.Random, count: int) -> List[dict]:
    """`count` random candidates: tracks of 0.15 to 1.0 mm and vias 0.4/0.2 and 0.6/0.3.

    45 %  a track that STARTS in the centre of a pad of its own net, as a router lays it, in a random direction
    20 %  a track anywhere near a pad, a hole or the edge - half of those near a pad carry that pad's net
    35 %  a via near a pad, a hole, the edge of the bounding box or anywhere
    """
    pads = [pad for pad in board.pads() if pad.net]
    holes = board.holes()
    nets = sorted({pad.net for pad in pads})
    layers = list(board.copper_layers)
    x1, y1, x2, y2 = board.bounds()
    found: List[dict] = []

    def somewhere() -> Tuple[float, float, str, str]:
        where = rng.random()
        net = rng.choice(nets)
        if where < 0.60 and pads:
            pad = rng.choice(pads)
            cx, cy = pad.pos
            reach = max(pad.w, pad.h) / 2.0 + 1.2
            if rng.random() < 0.5:
                net = pad.net
            how = "near a pad"
        elif where < 0.75 and holes:
            hole = rng.choice(holes)
            cx, cy, reach, how = hole.x, hole.y, hole.diameter / 2.0 + 1.0, "near a hole"
        elif where < 0.88:
            side = rng.randrange(4)
            cx = x1 if side == 0 else x2 if side == 1 else rng.uniform(x1, x2)
            cy = y1 if side == 2 else y2 if side == 3 else rng.uniform(y1, y2)
            reach, how = 1.5, "near the edge of the bounding box"
        else:
            cx, cy, reach, how = rng.uniform(x1, x2), rng.uniform(y1, y2), 0.0, "anywhere"
        return round(cx + rng.uniform(-reach, reach), 4), round(cy + rng.uniform(-reach, reach), 4), net, how

    def direction() -> float:
        return math.radians(rng.choice((0, 45, 90, 135, 180, 225, 270, 315)) if rng.random() < 0.8
                            else rng.uniform(0.0, 360.0))

    while len(found) < count:
        kind = rng.random()
        if kind < 0.45 and pads:
            pad = rng.choice(pads)
            on = [layer for layer in layers if pad.on_layer(layer)] or layers
            px, py = round(pad.pos[0], 4), round(pad.pos[1], 4)
            angle, length = direction(), rng.uniform(0.3, 6.0)
            candidate = {"kind": "track", "net": pad.net, "layer": rng.choice(on), "start": (px, py),
                         "end": (round(px + length * math.cos(angle), 4), round(py + length * math.sin(angle), 4)),
                         "width": rng.choice(WIDTHS), "how": "from a pad of its own net"}
        elif kind < 0.65:
            px, py, net, how = somewhere()
            angle, length = direction(), rng.uniform(0.3, 5.0)
            candidate = {"kind": "track", "net": net, "layer": rng.choice(layers), "start": (px, py),
                         "end": (round(px + length * math.cos(angle), 4), round(py + length * math.sin(angle), 4)),
                         "width": rng.choice(WIDTHS), "how": how}
        else:
            px, py, net, how = somewhere()
            size, drill = rng.choice(VIAS)
            candidate = {"kind": "via", "net": net, "at": (px, py), "size": size, "drill": drill,
                         "layers": (layers[0], layers[-1]), "how": how}
        candidate["uuid"] = str(uuid.UUID(int=rng.getrandbits(128), version=4))
        found.append(candidate)
    return found


def shape_of(candidate: dict):
    """The copper of a candidate as a shapely shape (for the question: inside the board outline?)."""
    if candidate["kind"] == "track":
        return LineString([candidate["start"], candidate["end"]]).buffer(candidate["width"] / 2.0)
    return Point(candidate["at"]).buffer(candidate["size"] / 2.0)


# --------------------------------------------------------------------------------------------- KiCad's opinion
def kicad_says(source: Path, work: Path, candidates: List[dict]) -> Tuple[Dict[str, dict], dict]:
    """KiCad's DRC of the board with these candidates in it. Returns ({candidate uuid: {"errors": {type: count},
    "warnings": {type: count}, "texts": [..]}}, facts of the run). A violation that names two candidates is
    between candidates: it is counted in the facts and given to neither (each candidate is asked of Exact alone)."""
    if work.exists():
        shutil.rmtree(work)
    target = work / "board" / source.name
    board_with(source, target, candidates)
    result = drc.run(target, parity=False, refill=True, work_dir=work / "drc")
    report = drc.load_report(result)
    ids = {candidate["uuid"] for candidate in candidates}
    said: Dict[str, dict] = {candidate["uuid"]: {"errors": {}, "warnings": {}, "texts": []} for candidate in candidates}
    between = 0
    for violation in report.get("violations", []):
        if violation.get("excluded"):
            continue
        named = [item.get("uuid") for item in violation.get("items", []) if item.get("uuid") in ids]
        if not named:
            continue
        if len(set(named)) > 1:
            between += 1
            continue
        entry = said[named[0]]
        bucket = entry["errors"] if violation.get("severity") == "error" else entry["warnings"]
        bucket[violation["type"]] = bucket.get(violation["type"], 0) + 1
        if violation.get("severity") == "error":
            entry["texts"].append(f"{violation['type']}: {violation.get('description', '')} | "
                                  + " ; ".join(item.get("description", "") for item in violation.get("items", [])))
    # the net each candidate has in the board KiCad saved after its fill: KiCad gives a track or via that touches
    # a pad of another net - and no pad of its own - that pad's net when it loads the board
    saved = Path(result["filled_board"]).read_text(encoding="utf-8")
    names = {code: name for name, code in net_codes_of(saved).items()}
    for candidate in candidates:
        position = saved.find(candidate["uuid"])
        start = max(saved.rfind("(segment", 0, position), saved.rfind("(via", 0, position)) if position >= 0 else -1
        match = re.search(r"\(net\s+(\d+)\)", saved[start:position]) if start >= 0 else None
        said[candidate["uuid"]]["net_after"] = names.get(int(match.group(1))) if match else None
    facts = {"errors": result["errors"], "errors_by_type": result["errors_by_type"], "seconds": result["seconds"],
             "between_candidates": between, "zones": result.get("zones")}
    shutil.rmtree(work, ignore_errors=True)
    return said, facts


def in_types(counts: Dict[str, int]) -> List[str]:
    """The types of a {type: count} that are among Exact's types, KiCad's tracks_crossing read as shorting_items."""
    return sorted({SAME_AS.get(kind, kind) for kind in counts if SAME_AS.get(kind, kind) in TYPES})


def judge(row: dict) -> None:
    """Exact against KiCad for one candidate, literally - and what explains a difference that is none in the
    geometry:

    renamed   KiCad gave the candidate the net of a pad it touches (it had no pad of its own net): between the two
              no DRC error is possible any more. Exact names a short with exactly that net.
    outside   the candidate is not wholly inside the board outline and Exact's only problem is the edge: KiCad
              has no test for copper beyond the outline (with an edge clearance of 0 it reports only what touches
              an edge line).
    """
    candidate = row["candidate"]
    row["exact_types"] = [kind for kind in row["exact"] if kind in TYPES]
    row["kicad_types"] = in_types(row["kicad"]["errors"])
    row["exact_clean"], row["kicad_clean"] = not row["exact_types"], not row["kicad_types"]
    row["agree"] = row["exact_clean"] == row["kicad_clean"]
    row["same_types"] = row["exact_types"] == row["kicad_types"]
    after = row["kicad"].get("net_after")
    row["renamed_to"] = after if after is not None and after != candidate["net"] else None
    row["explained"] = None
    if row["agree"]:
        return
    if not row["exact_clean"] and row["kicad_clean"]:
        left = set(row["exact_nets"])                     # "type|other net" of every problem Exact names
        if row["renamed_to"] is not None and f"shorting_items|{row['renamed_to']}" in left:
            # what is left when the copper of the net KiCad joined the candidate to is taken out
            left = {entry for entry in left if entry.split("|", 1)[1] != row["renamed_to"]}
            if not {entry for entry in left if entry.split("|", 1)[0] in TYPES}:
                row["explained"] = "renamed"
        if row["explained"] is None and not row["inside_outline"] and row["exact_types"] == ["copper_edge_clearance"]:
            row["explained"] = "outside"


# --------------------------------------------------------------------------------------------- agreement
def agreement(boards: List[str], count: int, group: int, seed: int) -> int:
    for index, name in enumerate(boards):
        source = route_input(name)
        started = time.time()
        project = Project.open(source)
        board = project.board()
        rules = project.rules()
        built = time.perf_counter()
        exact = Exact(board, rules)
        exact.check([{"kind": "via", "net": board.nets()[0], "at": (0.0, 0.0), "size": 0.6, "drill": 0.3,
                      "layers": (board.copper_layers[0], board.copper_layers[-1])}])
        index_seconds = time.perf_counter() - built
        rng = random.Random(seed + 1000 * BOARDS.index(name) if name in BOARDS else seed + 7 * index)
        candidates = draw(board, rng, count)
        rows = []
        for candidate in candidates:
            problems = exact.check([for_exact(candidate)])
            rows.append({"candidate": candidate, "exact": sorted({problem["type"] for problem in problems}),
                         "exact_nets": sorted({f"{problem['type']}|{problem.get('other_net') or ''}" for problem in problems}),
                         "inside_outline": bool(board.outline.contains(shape_of(candidate))),
                         "exact_first": [{key: (list(value) if isinstance(value, tuple) else value)
                                          for key, value in problem.items() if key != "index"} for problem in problems[:3]]})
        facts = []
        for start in range(0, count, group):
            chunk = candidates[start:start + group]
            said, fact = kicad_says(source, SCRATCH / name, chunk)
            facts.append(fact)
            for row in rows[start:start + group]:
                row["kicad"] = said[row["candidate"]["uuid"]]
            print(f"  {name}: {min(count, start + group)}/{count} candidates judged by KiCad "
                  f"({fact['seconds']} s the last group)", flush=True)
        for row in rows:
            judge(row)
        write_json(DATA / f"agreement_{name}.json", {
            "board": name, "input": source.relative_to(ROOT).as_posix(), "made": now(), "seed": seed, "count": count,
            "group": group, "index_seconds": round(index_seconds, 3), "seconds": round(time.time() - started, 1),
            "rules_board": rules.board, "copper_layers": list(board.copper_layers), "drc_runs": facts, "rows": rows})
        misses = [row for row in rows if row["exact_clean"] and not row["kicad_clean"]]
        alarms = [row for row in rows if not row["exact_clean"] and row["kicad_clean"]]
        print(f"{name}: {sum(1 for row in rows if row['agree'])}/{count} agree; misses {len(misses)}, false alarms "
              f"{len(alarms)} (renamed by KiCad {sum(1 for row in alarms if row['explained'] == 'renamed')}, outside "
              f"the outline {sum(1 for row in alarms if row['explained'] == 'outside')}, other "
              f"{sum(1 for row in alarms if row['explained'] is None)}); clean by both "
              f"{sum(1 for row in rows if row['exact_clean'] and row['kicad_clean'])}; "
              f"same types {sum(1 for row in rows if row['same_types'])}; index {index_seconds:.2f} s", flush=True)
    return 0


# --------------------------------------------------------------------------------------------- a free spot
def free_spot(board, radius: float) -> Tuple[float, float]:
    """The centre of a circle of `radius` mm inside the outline that holds no pad and no hole: the point of a 1 mm
    grid that is farthest from every pad and hole. Raises ValueError when the board has no such place."""
    x1, y1, x2, y2 = board.bounds()
    things = [(pad.pos[0], pad.pos[1], max(pad.w, pad.h) / 2.0) for pad in board.pads()]
    things += [(hole.x, hole.y, hole.diameter / 2.0) for hole in board.holes()]
    best, best_room = None, -1.0
    x = x1 + radius
    while x <= x2 - radius:
        y = y1 + radius
        while y <= y2 - radius:
            room = min((math.hypot(x - tx, y - ty) - size for tx, ty, size in things), default=1e9)
            if room > best_room and board.outline.contains(Point(x, y).buffer(radius)):
                best, best_room = (round(x, 3), round(y, 3)), room
            y += 1.0
        x += 1.0
    if best is None or best_room < radius:
        raise ValueError(f"no free circle of {radius} mm on this board (largest room {best_room:.2f} mm)")
    return best


def scratch_project(source: Path, name: str, rules_edit=None, extra: Optional[List[dict]] = None) -> Path:
    """A copy of a bench input in scratch, optionally with edited board setup rules (`rules_edit(project_json)`) and
    with extra copper written into the board file. Returns the board path."""
    folder = SCRATCH / name
    if folder.exists():
        shutil.rmtree(folder)
    target = folder / source.name
    board_with(source, target, extra or [])
    if rules_edit is not None:
        project_file = folder / (source.stem + ".kicad_pro")
        data = json.loads(project_file.read_text(encoding="utf-8"))
        rules_edit(data)
        project_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return target


def new_id(rng: random.Random) -> str:
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


# --------------------------------------------------------------------------------------------- margin 0
DELTAS = (0.0, -0.000002, -0.0005, -0.001, -0.002, -0.004, -0.005, -0.006, -0.008, -0.01, -0.02)


def ladder() -> int:
    """Pairs of parallel tracks of two nets in a free place of pw_test1, the gap at the clearance plus a delta;
    then a via beside a track the same way. Exact (candidate against a board track) and KiCad on the same copper."""
    source = route_input("pw_test1")
    rng = random.Random(306)
    project = Project.open(source)
    board = project.board()
    rules = project.rules()
    nets = [pad.net for pad in board.pads() if pad.net]
    net_a, net_b = sorted(set(nets))[:2]
    layer = board.copper_layers[0]
    clearance = rules.clearance(net_a, net_b, layer)
    width = 0.25
    pitch = 2.2
    cx, cy = free_spot(board, 14.0)                    # 11 pairs at 2.2 mm, 12 mm long: a circle of 13.6 mm
    base, tracks, vias = [], [], []
    for index, delta in enumerate(DELTAS):
        y = round(cy + (index - len(DELTAS) / 2.0) * pitch, 4)
        base.append({"kind": "track", "net": net_a, "layer": layer, "start": (cx - 6.0, y), "end": (cx + 6.0, y),
                     "width": width, "uuid": new_id(rng)})
        gap = clearance + delta
        offset = round(width + gap, 6)                    # centre to centre of two tracks of that width
        tracks.append({"kind": "track", "net": net_b, "layer": layer, "start": (cx - 5.5, round(y + offset, 6)),
                       "end": (cx - 1.0, round(y + offset, 6)), "width": width, "uuid": new_id(rng), "delta": delta,
                       "gap": gap})
        size, drill = 0.8, 0.4
        distance = round(width / 2.0 + size / 2.0 + gap, 6)
        vias.append({"kind": "via", "net": net_b, "at": (cx + 3.0, round(y + distance, 6)), "size": size,
                     "drill": drill, "layers": (board.copper_layers[0], board.copper_layers[-1]), "uuid": new_id(rng),
                     "delta": delta, "gap": gap})
    board_path = scratch_project(source, "ladder", extra=base)
    project = Project.open(board_path)
    exact = Exact(project.board(), project.rules())
    rows = []
    for candidate in tracks + vias:
        problems = exact.check([{key: value for key, value in candidate.items() if key not in ("uuid", "delta", "gap")}])
        rows.append({"kind": candidate["kind"], "delta_mm": candidate["delta"], "gap_mm": round(candidate["gap"], 6),
                     "uuid": candidate["uuid"],
                     "exact": [{"type": problem["type"], "value": problem.get("value"), "limit": problem.get("limit"),
                                "other": problem.get("other")} for problem in problems]})
    said, fact = kicad_says(board_path, SCRATCH / "ladder_drc", [dict(candidate) for candidate in tracks + vias])
    for row in rows:
        row["kicad_errors"] = said[row["uuid"]]["errors"]
        row["kicad_texts"] = said[row["uuid"]]["texts"][:2]
    # below KiCad's resolution of 1 nm: Exact alone, against its stated tolerance of 1e-6 mm
    fine = []
    for delta in (0.0, -0.0000005, -0.0000009, -0.0000011, -0.000002, -0.00001):
        y = base[0]["start"][1]
        candidate = {"kind": "track", "net": net_b, "layer": layer, "start": (cx - 5.5, y + width + clearance + delta),
                     "end": (cx - 1.0, y + width + clearance + delta), "width": width}
        fine.append({"delta_mm": delta, "exact": [problem["type"] for problem in exact.check([candidate])]})
    write_json(DATA / "ladder.json", {"made": now(), "board": "pw_test1 (bench route input) with 11 base tracks written "
                                      "into a free place", "nets": [net_a, net_b], "layer": layer,
                                      "clearance_mm": clearance, "rows": rows, "below_one_nanometre": fine,
                                      "drc": fact})
    for row in rows:
        print(f"  {row['kind']:5s} gap = clearance {row['delta_mm']:+.6f}: Exact "
              f"{[problem['type'] for problem in row['exact']] or 'clean'}, KiCad {row['kicad_errors'] or 'clean'}")
    for row in fine:
        print(f"  track gap = clearance {row['delta_mm']:+.7f}: Exact {row['exact'] or 'clean'}")
    return 0


# --------------------------------------------------------------------------------------------- the edge and the Margin layer
STEPS = (0.20, 0.10, 0.08, 0.076, 0.074, 0.05, 0.02, 0.001, 0.0, -0.001, -0.02, -0.10)
_RECT = re.compile(r'\(gr_rect\s+\(start ([\d.-]+) ([\d.-]+)\)\s+\(end ([\d.-]+) ([\d.-]+)\)\s+\(stroke\s+\(width ([\d.]+)\)'
                   r'.*?\(layer "([^"]+)"\)', re.S)


def margin() -> int:
    """A ladder of vias and tracks beside one line of pw_test1's rectangle on the Margin layer (stroke 0.15 mm) and
    beside one line of its outline on Edge.Cuts (stroke 0.1 mm): the gap between the copper and the CENTRE line is
    the edge clearance plus a step. Once with the board's own edge clearance (0), once with 0.3 mm."""
    source = route_input("pw_test1")
    rects = {}
    for match in _RECT.finditer(source.read_text(encoding="utf-8")):
        x1, y1, x2, y2, stroke, layer = match.groups()
        if layer in ("Margin", "Edge.Cuts"):
            rects[layer] = {"x1": min(float(x1), float(x2)), "x2": max(float(x1), float(x2)),
                            "y1": min(float(y1), float(y2)), "y2": max(float(y1), float(y2)), "stroke": float(stroke)}
    out = {"made": now(), "board": "pw_test1 (bench route input)", "rectangles": rects, "runs": []}
    rng = random.Random(27)
    for wanted in (None, 0.3):
        def edit(data: dict, value=wanted) -> None:
            data["board"]["design_settings"]["rules"]["min_copper_edge_clearance"] = value

        board_path = scratch_project(source, "margin", rules_edit=None if wanted is None else edit)
        project = Project.open(board_path)
        board = project.board()
        rules = project.rules()
        exact = Exact(board, rules)
        clearance = rules.board["edge_clearance"]
        net = sorted({pad.net for pad in board.pads() if pad.net})[0]
        things = [(pad.pos[0], pad.pos[1], max(pad.w, pad.h) / 2.0) for pad in board.pads()]
        things += [(hole.x, hole.y, hole.diameter / 2.0) for hole in board.holes()]
        candidates = []
        used_lines = {}
        for layer, rect in rects.items():
            away = -1.0 if layer == "Margin" else 1.0         # outside the Margin rectangle, inside the outline
            # the four lines of the rectangle: (name, the line runs along x?, its fixed coordinate, from, to,
            # the direction "into the rectangle")
            lines = [("left", False, rect["x1"], rect["y1"], rect["y2"], 1.0),
                     ("right", False, rect["x2"], rect["y1"], rect["y2"], -1.0),
                     ("top", True, rect["y1"], rect["x1"], rect["x2"], 1.0),
                     ("bottom", True, rect["y2"], rect["x1"], rect["x2"], -1.0)]
            best = None
            for name, along_x, fixed, low, high, inward in lines:
                side = inward * away                           # where the copper goes, seen from the line
                free = []
                position = low + 3.0
                while position < high - 3.0 and len(free) < 2 * len(STEPS):
                    probe = fixed + side * 0.6
                    px, py = (position, probe) if along_x else (probe, position)
                    if all(math.hypot(px - tx, py - ty) - size > 1.5 for tx, ty, size in things):
                        free.append(round(position, 3))
                        position += 1.6
                    else:
                        position += 0.4
                if best is None or len(free) > len(best[1]):
                    best = ((name, along_x, fixed, side), free)
            (name, along_x, fixed, side), free = best
            if len(free) < 2 * len(STEPS):
                raise ValueError(f"not enough free places beside a line of the {layer} rectangle ({len(free)})")
            used_lines[layer] = name
            for index, step in enumerate(STEPS):
                gap = round(clearance + step, 6)
                centre = round(fixed + side * (0.3 + gap), 6)
                at = (free[index], centre) if along_x else (centre, free[index])
                candidates.append({"kind": "via", "net": net, "at": at, "size": 0.6, "drill": 0.3,
                                   "layers": (board.copper_layers[0], board.copper_layers[-1]), "uuid": new_id(rng),
                                   "beside": layer, "step": step, "gap": gap})
                centre = round(fixed + side * (0.125 + gap), 6)
                along = free[len(STEPS) + index]
                start, stop = ((along, centre), (round(along + 0.8, 3), centre)) if along_x \
                    else ((centre, along), (centre, round(along + 0.8, 3)))
                candidates.append({"kind": "track", "net": net, "layer": board.copper_layers[0], "start": start,
                                   "end": stop, "width": 0.25, "uuid": new_id(rng), "beside": layer, "step": step,
                                   "gap": gap})
        rows = []
        for candidate in candidates:
            problems = exact.check([{key: value for key, value in candidate.items()
                                     if key not in ("uuid", "beside", "step", "gap")}])
            rows.append({"beside": candidate["beside"], "kind": candidate["kind"], "step_mm": candidate["step"],
                         "gap_to_centre_line_mm": candidate["gap"], "uuid": candidate["uuid"],
                         "exact": [{"type": problem["type"], "value": problem.get("value"), "limit": problem.get("limit"),
                                    "other": problem.get("other")} for problem in problems]})
        said, fact = kicad_says(board_path, SCRATCH / "margin_drc", [dict(candidate) for candidate in candidates])
        for row in rows:
            row["kicad_errors"] = said[row["uuid"]]["errors"]
            row["kicad_texts"] = said[row["uuid"]]["texts"][:1]
            row["same"] = bool(row["exact"]) == bool(row["kicad_errors"])
        out["runs"].append({"edge_clearance_mm": clearance, "lines": used_lines, "rows": rows, "drc": fact})
        print(f"edge clearance {clearance} mm, lines {used_lines}:")
        for row in rows:
            print(f"  {row['beside']:9s} {row['kind']:5s} gap to the centre line = clearance {row['step_mm']:+.3f}: Exact "
                  f"{[problem['type'] for problem in row['exact']] or 'clean'}, KiCad {row['kicad_errors'] or 'clean'}"
                  + ("" if row["same"] else "   <-- differ"))
    write_json(DATA / "margin.json", out)
    return 0


# --------------------------------------------------------------------------------------------- CASE-013
def case013() -> int:
    """A via whose copper clears a foreign track by 0.10 mm while its hole wall is 0.18 mm from it; hole-to-copper
    rule 0.20 mm. Expected: one hole_clearance problem naming the track. Built on a copy of pw_test1's input whose
    board setup is set to clearance 0.10, hole clearance 0.20, annular ring 0.05 (the numbers of the case)."""
    source = route_input("pw_test1")
    rng = random.Random(13)
    board = Project.open(source).board()
    nets = sorted({pad.net for pad in board.pads() if pad.net})
    net_a, net_b = nets[0], nets[1]
    layer = board.copper_layers[0]
    cx, cy = free_spot(board, 6.0)
    track = {"kind": "track", "net": net_a, "layer": layer, "start": (cx - 3.0, cy), "end": (cx + 3.0, cy),
             "width": 0.2, "uuid": new_id(rng)}

    def edit(data: dict) -> None:
        rules = data["board"]["design_settings"]["rules"]
        rules.update({"min_clearance": 0.1, "min_hole_clearance": 0.2, "min_via_annular_width": 0.05,
                      "min_via_diameter": 0.4, "min_through_hole_diameter": 0.2, "min_track_width": 0.1,
                      "min_copper_edge_clearance": 0.0, "min_hole_to_hole": 0.2})
        for entry in data["net_settings"]["classes"]:
            entry["clearance"] = 0.1

    board_path = scratch_project(source, "case013", rules_edit=edit, extra=[track])
    project = Project.open(board_path)
    rules = project.rules()
    exact = Exact(project.board(), rules)
    # via 0.46 / 0.30: land 0.23, hole 0.15; centre 0.43 from the centre line of the 0.2 mm track
    via = {"kind": "via", "net": net_b, "at": (cx, round(cy + 0.43, 6)), "size": 0.46, "drill": 0.30,
           "layers": (board.copper_layers[0], board.copper_layers[-1]), "uuid": new_id(rng)}
    problems = exact.check([{key: value for key, value in via.items() if key != "uuid"}])
    said, fact = kicad_says(board_path, SCRATCH / "case013_drc", [dict(via)])
    # the same via one annular ring further out: hole wall at 0.20 - clean for both
    far = dict(via, at=(cx + 1.5, round(cy + 0.45, 6)), uuid=new_id(rng))
    problems_far = exact.check([{key: value for key, value in far.items() if key != "uuid"}])
    said_far, _fact = kicad_says(board_path, SCRATCH / "case013_drc", [dict(far)])
    data = {"made": now(), "board": "pw_test1 (bench route input), board setup set to the numbers of the case",
            "rules_board": rules.board, "clearance_pair_mm": rules.clearance(net_a, net_b, layer, "Via", "Track"),
            "hole_clearance_mm": rules.hole_clearance(), "track": track, "via": via,
            "copper_gap_mm": round(0.43 - 0.23 - 0.1, 6), "hole_wall_gap_mm": round(0.43 - 0.15 - 0.1, 6),
            "exact": [{key: (list(value) if isinstance(value, tuple) else value) for key, value in problem.items()}
                      for problem in problems],
            "names_the_track": [problem.get("other_uuid") == track["uuid"] for problem in problems],
            "kicad_errors": said[via["uuid"]]["errors"], "kicad_texts": said[via["uuid"]]["texts"], "drc": fact,
            "at_the_limit": {"hole_wall_gap_mm": round(0.45 - 0.15 - 0.1, 6), "copper_gap_mm": round(0.45 - 0.23 - 0.1, 6),
                             "exact": [problem["type"] for problem in problems_far],
                             "kicad_errors": said_far[far["uuid"]]["errors"]}}
    write_json(DATA / "case013.json", data)
    print(json.dumps({key: data[key] for key in ("rules_board", "clearance_pair_mm", "hole_clearance_mm", "exact",
                                                 "names_the_track", "kicad_errors", "kicad_texts", "at_the_limit")},
                     indent=1)[:2500])
    return 0


# --------------------------------------------------------------------------------------------- speed
def speed(count: int, load: str = "") -> int:
    """The index of H743 (bench input and the routed original) and candidates per second (one candidate a call)."""
    out = {"made": now(), "count": count, "load": load, "boards": {}}
    for label, path in (("h743_fc route input", route_input("h743_fc")),
                        ("h743_fc human original", ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")):
        project = Project.open(path)
        board = project.board()
        rules = project.rules()
        first = {"kind": "via", "net": board.nets()[0], "at": (0.0, 0.0), "size": 0.6, "drill": 0.3,
                 "layers": (board.copper_layers[0], board.copper_layers[-1])}
        times = []
        for _repeat in range(3):
            started = time.perf_counter()
            exact = Exact(board, rules)
            exact.check([first])
            times.append(time.perf_counter() - started)
        candidates = [for_exact(candidate) for candidate in draw(board, random.Random(4711), count)]
        entry = {"index_seconds": [round(value, 3) for value in times], "tracks": len(board.tracks),
                 "pads": len(board.pads()), "vias": len(board.vias)}
        for mode in ("check", "clean", "check limit=1"):
            wall, cpu = time.perf_counter(), time.process_time()
            dirty = 0
            for candidate in candidates:
                if mode == "check":
                    dirty += 1 if exact.check([candidate]) else 0
                elif mode == "clean":
                    dirty += 0 if exact.clean([candidate]) else 1
                else:
                    dirty += 1 if exact.check([candidate], limit=1) else 0
            wall, cpu = time.perf_counter() - wall, time.process_time() - cpu
            entry[mode] = {"per_second_wall": round(count / wall, 0), "per_second_cpu": round(count / cpu, 0) if cpu else None,
                           "with_a_problem": dirty, "clean": count - dirty}
        clean_ones = [candidate for candidate in candidates if exact.clean([candidate])]
        if clean_ones:
            repeat = max(1, count // len(clean_ones))
            wall = time.perf_counter()
            for _ in range(repeat):
                for candidate in clean_ones:
                    exact.check([candidate])
            wall = time.perf_counter() - wall
            entry["check, clean candidates only"] = {"per_second_wall": round(repeat * len(clean_ones) / wall, 0),
                                                     "candidates": len(clean_ones), "calls": repeat * len(clean_ones)}
        out["boards"][label] = entry
        print(label, json.dumps(entry), flush=True)
    write_json(DATA / f"speed_{time.strftime('%H%M%S')}.json", out)
    return 0


# --------------------------------------------------------------------------------------------- the evidence file
def table(header: List[str], rows: List[List[object]]) -> List[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    return lines + ["| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |" for row in rows]


def describe(candidate: dict) -> str:
    if candidate["kind"] == "track":
        return (f"track {candidate['net']} {candidate['layer']} ({candidate['start'][0]}, {candidate['start'][1]}) -> "
                f"({candidate['end'][0]}, {candidate['end'][1]}) w {candidate['width']}")
    return f"via {candidate['net']} ({candidate['at'][0]}, {candidate['at'][1]}) {candidate['size']}/{candidate['drill']}"


def without_a_net(row: dict) -> bool:
    """Exact names a short or a clearance problem whose other copper has no net: a graphic or a text on a copper
    layer (Board.copper_graphics; text since the shared module's change of 2026-12-01 10:45, CASE-061)."""
    return any(entry in ("shorting_items|", "clearance|") for entry in row["exact_nets"])


def extra_boards() -> List[str]:
    """Boards measured beside the four of the accept text (`agreement --boards NAME`): a second observation, and
    over every board the candidates that met copper without a net."""
    lines: List[str] = []
    names = sorted(path.stem[len("agreement_"):] for path in DATA.glob("agreement_*.json")
                   if "before_the_repair" not in path.name)
    extra = [name for name in names if name not in BOARDS]
    if extra:
        rows = []
        for name in extra:
            data = read_json(DATA / f"agreement_{name}.json")
            got = data["rows"]
            alarms = [row for row in got if not row["exact_clean"] and row["kicad_clean"]]
            rows.append([name, data["made"], len(got), sum(1 for row in got if row["agree"]),
                         sum(1 for row in got if row["exact_clean"] and not row["kicad_clean"]), len(alarms),
                         sum(1 for row in alarms if row.get("explained") == "renamed"),
                         sum(1 for row in alarms if row.get("explained") == "outside"),
                         sum(1 for row in alarms if row.get("explained") is None)])
        lines += ["Beside the four boards of the accept text (not part of it, not in the sums below): the same "
                  "measurement on another bench route input.", ""]
        lines += table(["Board (bench route input)", "Measured", "Candidates", "Agree, literally", "Misses",
                        "Literal false alarms", "of these: renamed", "of these: beyond the outline",
                        "of these: neither (a false alarm)"], rows) + [""]
    rows = []
    for name in names:
        data = read_json(DATA / f"agreement_{name}.json")
        met = [row for row in data["rows"] if without_a_net(row)]
        if met:
            rows.append([name, len(met), sum(1 for row in met if row["agree"]),
                         sum(1 for row in met if row["exact_clean"] and not row["kicad_clean"]),
                         sum(1 for row in met if not row["agree"] and row.get("explained") is None)])
    if rows:
        lines += ["Candidates for which Exact names a short or a clearance problem with copper that has NO net (a "
                  "graphic or a text on a copper layer, `Board.copper_graphics`):", ""]
        lines += table(["Board", "Such candidates", "Exact and KiCad agree (clean / not clean)", "Misses",
                        "Differences without an explanation"], rows) + [""]
    return lines


def report(verdict: str, summary: str, history: str = "") -> int:
    lines = ["# B-306 - pcbx/route/exact.py: verification by CHECKER-B (own measurement)", ""]
    if history:
        lines += [f"**History.** {history}", ""]
    lines += [
             f"Written {now()} by `python bench/verify/b306_exact.py report`. Task B-306 (BUILDER-B, for BUILDER-A's "
             "router core); verified by CHECKER-B on the coordinator's decision D-117. The accept text is BUILDER-A's "
             "request of 2026-12-01 05:10: (1) CASE-013, (2) agreement with KiCad's DRC on 200 random candidates on "
             "each of four bench route inputs - a miss (Exact clean, KiCad error) is a defect, false alarms below 2 % - "
             "(3) index of h743_fc under 5 s and 2 000 candidates per second, (4) margin 0.", "",
             "**How it was measured.** Nothing of the BUILDER's tests was used. `bench/verify/b306_exact.py` draws the "
             "candidates itself (own generator, seed 20261201: tracks 0.15 to 1.0 mm, vias 0.4/0.2 and 0.6/0.3; 45 % "
             "are tracks laid from the centre of a pad of their own net in a random direction, as a router lays them; "
             "20 % are free tracks and 35 % vias near a pad, near a hole, near the edge of the bounding box or "
             "anywhere, half of those near a pad with that pad's net), asks `Exact(board, rules).check([candidate])` "
             "for each one alone, writes the candidates as text into a copy of the board file (ten per copy, own "
             "code, not `Board.add_track`) and has KiCad judge the copy: `pcbx.checker.drc.run` (zones filled by "
             "KiCad, every track error). A KiCad error is given to the candidate whose uuid it names; a violation "
             "between two candidates is given to neither. Exact is 'clean' when it names no problem of its ten KiCad "
             "types (`via_in_pad` and `region` are its own notions and no DRC error); KiCad is 'clean' when it lists "
             "no error of those types for the candidate, its `tracks_crossing` read as `shorting_items`. The net each "
             "candidate has in the board KiCad saved is read back, and whether the candidate lies inside the outline "
             "is computed here.", "",
             f"**Verdict: {verdict.upper()}** - {summary}", ""]
    # ---- agreement
    lines += ["## 1. Agreement with KiCad's DRC", ""]
    rows, every = [], []
    for name in BOARDS:
        data = read_json(DATA / f"agreement_{name}.json")
        if not data:
            rows.append([name] + ["not measured"] * 12)
            continue
        got = data["rows"]
        misses = [row for row in got if row["exact_clean"] and not row["kicad_clean"]]
        alarms = [row for row in got if not row["exact_clean"] and row["kicad_clean"]]
        every += [(name, row) for row in got]
        rows.append([name, len(data["copper_layers"]), len(got), sum(1 for row in got if row["agree"]),
                     f"{100.0 * sum(1 for row in got if row['agree']) / len(got):.1f} %", len(misses), len(alarms),
                     sum(1 for row in alarms if row.get("explained") == "renamed"),
                     sum(1 for row in alarms if row.get("explained") == "outside"),
                     sum(1 for row in alarms if row.get("explained") is None),
                     sum(1 for row in got if row["exact_clean"] and row["kicad_clean"]),
                     sum(1 for row in got if not row["exact_clean"] and not row["kicad_clean"]),
                     sum(1 for row in got if not row["exact_clean"] and not row["kicad_clean"] and row["same_types"]),
                     data["index_seconds"], sum(fact["between_candidates"] for fact in data["drc_runs"])])
    lines += table(["Board (bench route input)", "Layers", "Candidates", "Agree, literally", "Agreement", "Misses (Exact "
                    "clean, KiCad error)", "Literal false alarms (Exact problem, KiCad no error)",
                    "of these: KiCad renamed the candidate", "of these: copper beyond the outline",
                    "of these: neither (a false alarm)", "Clean by both",
                    "Problem by both", "of these: the same set of types", "Index s",
                    "KiCad violations between two candidates (given to neither)"], rows) + [""]
    lines += extra_boards()
    lines += ["**The two kinds of literal false alarm that are none.** (a) *KiCad renamed the candidate*: when KiCad "
              "loads a board, a track or via that touches a pad of another net - and is joined to no pad of its own - "
              "gets that pad's net (the board KiCad saved after its fill shows the new net). Between the two no DRC "
              "error is possible any more, so KiCad lists none; Exact names the short, with exactly the net KiCad chose. "
              "A track a router lays starts at a pad of its own net and is not renamed - see the candidates 'from a pad "
              "of its own net' below, where KiCad reports every short Exact names. (b) *Copper beyond the outline*: "
              "the candidate is not wholly inside the board outline and Exact's only problem is the edge; KiCad has no "
              "test for copper outside the board (with an edge clearance of 0 it reports only what touches an edge "
              "line).", ""]
    if every:
        total = len(every)
        agree = sum(1 for _name, row in every if row["agree"])
        alarms_all = [row for _n, row in every if not row["exact_clean"] and row["kicad_clean"]]
        real_alarms = [row for row in alarms_all if row.get("explained") is None]
        lines += [f"All boards: {agree} of {total} agree literally ({100.0 * agree / total:.2f} %); "
                  f"**{sum(1 for _n, row in every if row['exact_clean'] and not row['kicad_clean'])} misses**; "
                  f"{len(alarms_all)} literal false alarms = {sum(1 for row in alarms_all if row.get('explained') == 'renamed')} "
                  f"renamed by KiCad + {sum(1 for row in alarms_all if row.get('explained') == 'outside')} beyond the "
                  f"outline + **{len(real_alarms)} false alarms** ({100.0 * len(real_alarms) / total:.2f} %).", ""]
        anchored = [row for _n, row in every if row["candidate"]["how"] == "from a pad of its own net"]
        shorts = [row for row in anchored if "shorting_items" in row["exact"]]
        free = [row for _n, row in every if row["candidate"]["how"] != "from a pad of its own net"]
        renamed = [row for row in free if row.get("renamed_to")]
        lines += [f"Candidates laid from a pad of their own net: {len(anchored)}; KiCad renamed "
                  f"{sum(1 for row in anchored if row.get('renamed_to'))} of them; Exact names a short for {len(shorts)}, "
                  f"and KiCad lists an error of the ten types for {sum(1 for row in shorts if not row['kicad_clean'])} of "
                  f"these {len(shorts)} (`shorting_items` or `tracks_crossing` in "
                  f"{sum(1 for row in shorts if 'shorting_items' in row['kicad_types'])}). Free candidates: {len(free)}; "
                  f"KiCad renamed {len(renamed)}; for "
                  f"{sum(1 for row in renamed if 'shorting_items|' + row['renamed_to'] in row['exact_nets'])} of them "
                  "Exact names the short with exactly that net; the others were renamed through a zone they stand in or "
                  "through another candidate of the same board copy, and "
                  f"{sum(1 for row in renamed if 'shorting_items|' + row['renamed_to'] not in row['exact_nets'] and row['agree'])} "
                  "of those agree anyway. Renamed candidates that Exact calls clean: "
                  f"{sum(1 for _n, row in every if row.get('renamed_to') and row['exact_clean'])}.", ""]
        kinds: Dict[str, List[int]] = {}
        for _name, row in every:
            for kind in set(row["exact_types"]) | set(row["kicad_types"]):
                entry = kinds.setdefault(kind, [0, 0, 0])
                entry[0] += kind in row["exact_types"]
                entry[1] += kind in row["kicad_types"]
                entry[2] += kind in row["exact_types"] and kind in row["kicad_types"]
        lines += ["Per type, over all candidates (a candidate can have several types):", ""]
        lines += table(["Type", "Named by Exact", "Named by KiCad", "Named by both"],
                       [[kind] + values for kind, values in sorted(kinds.items())]) + [""]
        others: Dict[str, int] = {}
        warnings: Dict[str, int] = {}
        own: Dict[str, int] = {}
        for _name, row in every:
            for kind, number in row["kicad"]["errors"].items():
                if SAME_AS.get(kind, kind) not in TYPES:
                    others[kind] = others.get(kind, 0) + 1
            for kind in row["kicad"]["warnings"]:
                warnings[kind] = warnings.get(kind, 0) + 1
            for kind in row["exact"]:
                if kind not in TYPES:
                    own[kind] = own.get(kind, 0) + 1
        lines += ["KiCad errors of other types that name a candidate (not part of the accept text; candidates with at "
                  "least one): " + (", ".join(f"{kind} {number}" for kind, number in sorted(others.items())) or "none")
                  + ". KiCad warnings that name a candidate: "
                  + (", ".join(f"{kind} {number}" for kind, number in sorted(warnings.items())) or "none")
                  + ". Exact's own notions: " + (", ".join(f"{kind} {number}" for kind, number in sorted(own.items()))
                                                 or "none") + ".", ""]
        clean_but = [(name, row) for name, row in every if row["exact_clean"] and row["kicad_clean"]
                     and any(SAME_AS.get(kind, kind) not in TYPES for kind in row["kicad"]["errors"])]
        if clean_but:
            lines += [f"**Finding beside the accept text:** {len(clean_but)} candidates are clean for Exact and for "
                      "KiCad's ten types, and KiCad still lists an error of another type for them:", ""]
            lines += table(["Board", "Candidate", "KiCad errors"],
                           [[name, describe(row["candidate"]), ", ".join(f"{k} {v}" for k, v in row["kicad"]["errors"].items())]
                            for name, row in clean_but[:25]]) + [""]
            if len(clean_but) > 25:
                lines += [f"{len(clean_but) - 25} more in the data files.", ""]
        differ = [(name, row) for name, row in every if not row["agree"]]
        lines += ["### Every disagreement", ""]
        if differ:
            differ.sort(key=lambda pair: (0 if pair[1]["exact_clean"] else 1 if pair[1].get("explained") is None else 2,
                                          str(pair[1].get("explained"))))
            words = {"renamed": "KiCad renamed the candidate to ", "outside": "copper beyond the outline", None: "FALSE ALARM"}
            lines += table(["Board", "Kind", "Candidate", "Drawn", "Exact", "KiCad", "KiCad's words / Exact's first problem"],
                           [[name, "MISS" if row["exact_clean"] else
                             (words[row.get("explained")] + (f"`{row['renamed_to']}`" if row.get("explained") == "renamed" else "")),
                             describe(row["candidate"]),
                             row["candidate"]["how"], ", ".join(row["exact"]) or "clean",
                             ", ".join(f"{k} {v}" for k, v in row["kicad"]["errors"].items()) or "no error",
                             (row["kicad"]["texts"][0][:200] if row["kicad"]["texts"] else
                              json.dumps({key: row["exact_first"][0].get(key) for key in ("type", "other", "value", "limit", "layer")})
                              if row["exact_first"] else "")] for name, row in differ]) + [""]
        else:
            lines += ["None.", ""]
        mixed = [(name, row) for name, row in every if row["agree"] and not row["exact_clean"] and not row["same_types"]]
        lines += [f"### Both name a problem, the sets of types differ ({len(mixed)})", ""]
        if mixed:
            pairs: Dict[str, int] = {}
            for _name, row in mixed:
                key = f"Exact {', '.join(row['exact_types'])} / KiCad {', '.join(row['kicad_types'])}"
                pairs[key] = pairs.get(key, 0) + 1
            lines += table(["Exact / KiCad", "Candidates"], [[key, number] for key, number in
                                                             sorted(pairs.items(), key=lambda pair: -pair[1])[:30]]) + [""]
    # ---- CASE-013
    case = read_json(DATA / "case013.json")
    lines += ["## 2. CASE-013 rebuilt", ""]
    if case:
        lines += [f"On a copy of pw_test1's route input whose board setup was set to the numbers of the case "
                  f"(pair clearance {case['clearance_pair_mm']} mm, hole clearance {case['hole_clearance_mm']} mm, "
                  f"annular ring {case['rules_board'].get('min_via_annular_width')} mm): a 0.2 mm track of "
                  f"`{case['track']['net']}` written into a free place, and a via {case['via']['size']}/"
                  f"{case['via']['drill']} of `{case['via']['net']}` whose centre is 0.43 mm from the centre line - "
                  f"copper gap {case['copper_gap_mm']} mm, hole wall gap {case['hole_wall_gap_mm']} mm.", ""]
        lines += table(["Who", "What it says"],
                       [["Exact", "; ".join(f"{problem['type']}: {problem.get('other')}, value {problem.get('value')}, "
                                            f"limit {problem.get('limit')}" for problem in case["exact"]) or "clean"],
                        ["Exact names the track (other_uuid = the track's uuid)", ", ".join(str(flag) for flag in case["names_the_track"])],
                        ["KiCad", "; ".join(case["kicad_texts"]) or "clean"],
                        ["The same via with its hole wall at 0.20 mm (centre 0.45 mm away, copper gap 0.12)",
                         f"Exact {case['at_the_limit']['exact'] or 'clean'}, KiCad {case['at_the_limit']['kicad_errors'] or 'clean'}"]]) + [""]
    else:
        lines += ["Not measured.", ""]
    # ---- margin 0
    data = read_json(DATA / "ladder.json")
    lines += ["## 3. Margin 0", ""]
    if data:
        lines += [f"{data['board']}: nets `{data['nets'][0]}` / `{data['nets'][1]}` on {data['layer']}, clearance of the "
                  f"pair {data['clearance_mm']} mm. Each candidate lies beside its own base track with a gap of the "
                  "clearance plus a delta; Exact is asked for each alone, KiCad judges all of them in one board.", ""]
        lines += table(["Candidate", "Gap = clearance + (mm)", "Gap (mm)", "Exact", "KiCad"],
                       [[row["kind"], f"{row['delta_mm']:+.6f}", row["gap_mm"],
                         ", ".join(f"{problem['type']} (value {problem['value']}, limit {problem['limit']})"
                                   for problem in row["exact"]) or "clean",
                         ", ".join(f"{k} {v}" for k, v in row["kicad_errors"].items()) or "clean"] for row in data["rows"]]) + [""]
        lines += ["Below KiCad's resolution of 1 nm (Exact alone, a track beside the first base track): "
                  + "; ".join(f"{row['delta_mm']:+.7f} mm: {', '.join(row['exact']) or 'clean'}"
                              for row in data["below_one_nanometre"]) + ".", ""]
    else:
        lines += ["Not measured.", ""]
    # ---- the edge and the Margin layer
    data = read_json(DATA / "margin.json")
    lines += ["## 4. The board edge and graphics on the Margin layer", ""]
    if data:
        rects = data["rectangles"]
        lines += [f"{data['board']} has a rectangle on Edge.Cuts (stroke {rects['Edge.Cuts']['stroke']} mm) and one on the "
                  f"Margin layer (stroke {rects['Margin']['stroke']} mm). A via 0.6 / 0.3 and a track of 0.25 mm beside "
                  "one line of each; the gap between the copper and the CENTRE line of the graphic is the edge "
                  "clearance plus a step. Exact is asked for each alone, KiCad judges all of one run in one board.", ""]
        steps = sorted({row["step_mm"] for run in data["runs"] for row in run["rows"]}, reverse=True)
        header = ["Edge clearance (mm)", "Beside", "Candidate", "Who"] + [f"{step:+.3f}" for step in steps]
        body = []
        for run in data["runs"]:
            for layer in ("Edge.Cuts", "Margin"):
                for kind in ("via", "track"):
                    chosen = {row["step_mm"]: row for row in run["rows"] if row["beside"] == layer and row["kind"] == kind}
                    for who in ("Exact", "KiCad"):
                        cells = []
                        for step in steps:
                            row = chosen.get(step)
                            if row is None:
                                cells.append("-")
                                continue
                            bad = bool(row["exact"]) if who == "Exact" else bool(row["kicad_errors"])
                            cells.append(("error" if bad else "clean") + ("" if row["same"] else " **(differ)**"))
                        body.append([run["edge_clearance_mm"], layer, kind, who] + cells)
        lines += table(header, body) + [""]
        differ = sum(1 for run in data["runs"] for row in run["rows"] if not row["same"])
        total = sum(len(run["rows"]) for run in data["runs"])
        if differ:
            lines += [f"{differ} of {total} steps differ, all beside the Margin rectangle and all in the same direction: KiCad "
                      "reports `copper_edge_clearance` (\"Board edge clearance violation ... Rectangle on Margin\") while the "
                      f"gap to the centre line is still up to {rects['Margin']['stroke'] / 2:.3f} mm larger than the clearance - "
                      "half the stroke width of the graphic. KiCad measures to the drawn line of a Margin graphic, with its "
                      "width; to an Edge.Cuts graphic it measures to the centre line (there the two agree at every step). "
                      "Exact measures to the centre line in both cases (its docstring: \"the board's graphics on the Margin "
                      "layer (centre lines, as KiCad measures)\").", ""]
        else:
            # the sentence above describes the defect of the first verification; with no difference it would be wrong
            lines += [f"0 of {total} steps differ: Exact and KiCad say the same at every step, beside the Edge.Cuts "
                      "rectangle and beside the Margin rectangle. Beside the Margin rectangle both report the error "
                      f"from a gap to the centre line of the clearance + {rects['Margin']['stroke'] / 2:.3f} mm downwards - "
                      "half the stroke width of the graphic: KiCad measures to the drawn line of a Margin graphic and "
                      "to the centre line of an Edge.Cuts graphic, and so does Exact since its repair after the first "
                      "verification.", ""]
    else:
        lines += ["Not measured.", ""]
    # ---- speed
    lines += ["## 5. Speed", ""]
    files = sorted(DATA.glob("speed_*.json"))
    if files:
        for path in files:
            data = read_json(path)
            lines += [f"Measured {data['made']} with {data['count']} random candidates of the same generator, one "
                      "candidate per call; wall clock of this process" + (f" - {data['load']}" if data.get("load") else "")
                      + ".", ""]
            rows = []
            for label, entry in data["boards"].items():
                rows.append([label, entry["tracks"], entry["pads"], ", ".join(str(value) for value in entry["index_seconds"]),
                             f"{entry['check']['per_second_wall']:.0f} ({entry['check']['clean']} clean)",
                             f"{entry['clean']['per_second_wall']:.0f}", f"{entry['check limit=1']['per_second_wall']:.0f}",
                             f"{entry.get('check, clean candidates only', {}).get('per_second_wall', '-')}"])
            lines += table(["Board", "Tracks", "Pads", "Index s (three builds, with the first query)",
                            "check() per second", "clean() per second", "check(limit=1) per second",
                            "check() per second, clean candidates only"], rows) + [""]
    else:
        lines += ["Not measured.", ""]
    measured = {}
    for path in sorted(DATA.glob("*.json")):
        if "before_the_repair" in path.name:
            continue
        found = (read_json(path) or {}).get("exact_sha256")
        measured.setdefault(found or "not recorded", []).append(path.name)
    lines += ["## 6. Which `pcbx/route/exact.py` was measured", "",
              f"The file as it is when this report is written: sha256 `{exact_sha256()}`.", ""]
    lines += table(["sha256 of pcbx/route/exact.py at the measurement", "Data files"],
                   [[f"`{name}`", ", ".join(files)] for name, files in measured.items()]) + [""]
    lines += ["## 7. Files", "",
              "- the measurement: `bench/verify/b306_exact.py`",
              "- its data: `results/verify_data/B-306/` (every candidate with what Exact and KiCad said)", ""]
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"written: {EVIDENCE.relative_to(ROOT).as_posix()} ({len(lines)} lines)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("agreement")
    p.add_argument("--boards", default=",".join(BOARDS))
    p.add_argument("--count", type=int, default=200)
    p.add_argument("--group", type=int, default=10)
    p.add_argument("--seed", type=int, default=20261201)
    sub.add_parser("ladder")
    sub.add_parser("margin")
    sub.add_parser("case013")
    p = sub.add_parser("speed")
    p.add_argument("--count", type=int, default=20000)
    p.add_argument("--load", default="", help="what else ran on the PC (printed with the numbers)")
    p = sub.add_parser("report")
    p.add_argument("--verdict", default="not decided")
    p.add_argument("--summary", default="")
    p.add_argument("--history", default="", help="what happened before this verification (a first verdict, a repair)")
    args = parser.parse_args(argv)
    if args.command == "agreement":
        return agreement([name.strip() for name in args.boards.split(",") if name.strip()], args.count, args.group, args.seed)
    if args.command == "ladder":
        return ladder()
    if args.command == "margin":
        return margin()
    if args.command == "case013":
        return case013()
    if args.command == "speed":
        return speed(args.count, args.load)
    return report(args.verdict, args.summary, args.history)


if __name__ == "__main__":
    sys.exit(main())
