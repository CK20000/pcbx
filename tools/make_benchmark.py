"""
Builds the frozen benchmark inputs in bench/boards/ from the board copies in boards/ (coordinator tool).

    python tools/make_benchmark.py            build everything that is missing, write the manifest
    python tools/make_benchmark.py NAME ...   only the boards named
    python tools/make_benchmark.py --verify   check every file of both manifests against its SHA-256
    python tools/make_benchmark.py NAME --rows-file FILE
                                              the rows of ONE board into FILE instead of the manifest: boards can be
                                              built side by side (each as a job of its own) without two writers of
                                              the manifest
    python tools/make_benchmark.py --merge FILE ...
                                              append the rows of such files to bench/manifest_v2.json, in the order given
    python tools/make_benchmark.py --count-true
                                              the rows of v2's NEW boards whose input lists 499 unconnected items (the
                                              cap of KiCad's report, N-018) get `connections_true`: KiCad's connectivity
                                              count on the unrouted input, which has no cap (task K-007). bench/score.py
                                              then counts the result of such a row the same way. v1's rows and the
                                              rows of v1's holdout boards are never touched: their floor is v1's count
    python tools/make_benchmark.py --new-clock
                                              the rows of v2's NEW boards in bench/manifest_v2.json get the clock of
                                              D-028 (route 1800 s, place 3600 s at most): half of tier 3's. A full
                                              run of the benchmark has to fit a night; the floor of these rows is
                                              v1.0.0 under the same clock. To be done BEFORE their floor is measured;
                                              rows built from now on get it by themselves
    python tools/make_benchmark.py --holdout  FINAL EVALUATION ONLY (CHECKER-B, once, with PCBX_FINAL_HOLDOUT=1):
                                              the same inputs for the two holdout boards, in bench/holdout/

Per board. TWO LISTS OF BOARDS, TWO MANIFESTS (pcbx v2, K-001): boards/registry.json with bench/manifest.json are
v1's 22 boards and 39 rows and stay so - the engine's tests walk both; bench/boards_v2.json with
bench/manifest_v2.json are what v2 adds (v1's two holdout boards, seen now, and the new boards). The judge
(bench/score.py), the runner and the tables read manifest.json and then manifest_v2.json: one benchmark of all rows.
The holdout boards are in no list:

  route  stage   bench/boards/<board>/route/   the human placement with every track, via and teardrop removed and
                 the zone fills dropped. Zones and rule areas stay as the designer drew them.
  place  stage   bench/boards/<board>/place/   as above, and every movable part taken off the board: front side,
                 0 degrees, in rows to the right of the outline, unlocked. Fixed parts keep their place and are
                 LOCKED in the file. Zones (copper or solder-mask openings) that do not cover at least 60 % of the
                 board outline are removed (local pours belong to the human placement); board-wide planes and
                 all rule areas stay.

  Fixed parts (frozen rule of the benchmark, ACCEPTANCE.md section 3): locked in the original; no pad with a net;
  reference prefix J, P, CN, CON, USB, SW, BT, H, MH, TP, FID, ANT, RV (connectors, switches, batteries, holes,
  test / edge pads, fiducials, antennas, panel potentiometers).

Every stage folder holds the complete project context (.kicad_pro, .kicad_dru, schematic sheets, local libraries)
so that a tool and the judge find the same rules beside the board. KiCad itself measures, per input:
  connections_total    unconnected items with the zones unfilled = connections the netlist needs (KiCad's list:
                       at most 499 - a NEW row at that cap also carries connections_true, KiCad's connectivity count)
  unconnected_filled   unconnected items after KiCad filled the zones = what the planes already join
  inherent_errors      DRC errors per type with the zones unfilled = errors no routing can remove

The manifests and every input file are frozen once written (their hashes are in the manifests; the manifests' own
in bench/FROZEN.json); this script refuses to overwrite an existing stage folder.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pcbx import kfile, kicad                      # noqa: E402
from pcbx.board import Board                       # noqa: E402

BENCH = ROOT / "bench" / "boards"
MANIFEST = ROOT / "bench" / "manifest.json"                 # v1's 39 rows (the boards of boards/registry.json)
MANIFEST_V2 = ROOT / "bench" / "manifest_v2.json"           # the rows pcbx v2 adds (the boards of bench/boards_v2.json)
BOARDS_V2 = ROOT / "bench" / "boards_v2.json"
FIXED_PREFIXES = ("J", "P", "CN", "CON", "USB", "SW", "BT", "H", "MH", "TP", "FID", "ANT", "RV")
PLANE_COVER_MIN = 0.60
CAP_OPEN = 499                    # KiCad's DRC report lists at most this many unconnected items (ACCEPTANCE_NOTES N-018)
PILE_GAP_MM = 2.0
PILE_OFFSET_MM = 10.0
TIERS = {  # 1 small (minutes), 2 medium, 3 large; time limits per stage in seconds (ACCEPTANCE.md section 4)
    1: {"route": 600, "place": 1200}, 2: {"route": 1800, "place": 3600}, 3: {"route": 3600, "place": 7200}}
# pcbx v2, swarm/DECISIONS.md D-028 (2026-12-07): a row of a NEW board never runs longer than this - half of tier
# 3's clock. v1's rows and the rows of v1's two holdout boards keep the clocks their floor in v1 was measured under.
NEW_CLOCK = {"route": 1800, "place": 3600}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def prefix_of(ref: str) -> str:
    match = re.match(r"[A-Za-z_]+", ref)
    return match.group(0).upper() if match else ""


def is_fixed(fp) -> bool:
    if fp.locked:
        return True
    if not any(pad.net for pad in fp.pads):
        return True
    return prefix_of(fp.ref) in FIXED_PREFIXES


def tier_of(board: Board) -> int:
    parts = len(board.footprints)
    if parts <= 45:
        return 1
    if parts <= 125:
        return 2
    return 3


def measure(pcb: Path, work: Path) -> dict:
    """KiCad's own numbers for a benchmark input: unfilled and filled."""
    bare = kicad.drc_summary(kicad.drc(pcb, parity=False))
    filled_dir = work / "filled"
    shutil.rmtree(filled_dir, ignore_errors=True)
    kicad.copy_project_context(pcb.parent, filled_dir, pcb.stem)
    filled_pcb = filled_dir / pcb.name
    kicad.refill_zones(pcb, filled_pcb)
    filled = kicad.drc_summary(kicad.drc(filled_pcb, parity=False))
    shutil.rmtree(filled_dir, ignore_errors=True)
    return {"connections_total": bare["unconnected"], "unconnected_filled": filled["unconnected"],
            "inherent_errors": bare["errors_by_type"], "errors_filled": filled["errors_by_type"]}


def true_connections(pcb: Path) -> int:
    """The connections the netlist needs on an unrouted input (zones unfilled, as it is saved), counted by KiCad's
    connectivity - no cap (K-007). Counted by THE SCORER'S OWN FUNCTION (bench/score.py `open_connections`), so that
    the total of a row and the open connections of its judged board are one count. The file is only read."""
    bench = str(ROOT / "bench")
    if bench not in sys.path:
        sys.path.insert(0, bench)
    import score                                       # bench/score.py: the frozen scorer
    return int(score.open_connections(pcb, fill=False))


def time_limit(entry: dict, tier: int, stage: str) -> int:
    """The clock of a row in seconds: its tier's (ACCEPTANCE.md section 4) - and for a board of v2's group `new`
    at most NEW_CLOCK's (swarm/DECISIONS.md D-028)."""
    limit = TIERS[tier][stage]
    return min(limit, NEW_CLOCK[stage]) if entry.get("group") == "new" else limit


def new_clock() -> int:
    """`--new-clock`: the rows of the NEW boards that stand in bench/manifest_v2.json get the clock of D-028."""
    manifest = json.loads(MANIFEST_V2.read_text(encoding="utf-8"))
    new_boards = {entry["name"] for entry in json.loads(BOARDS_V2.read_text(encoding="utf-8"))["boards"] if entry["group"] == "new"}
    changed = 0
    for row in manifest["rows"]:
        if row["board"] not in new_boards or row["time_limit_s"] <= NEW_CLOCK[row["stage"]]:
            continue
        print(f"{row['id']:34s} clock {row['time_limit_s']} s -> {NEW_CLOCK[row['stage']]} s", flush=True)
        row["time_limit_tier_s"] = row["time_limit_s"]             # what its tier alone would give it
        row["time_limit_s"] = NEW_CLOCK[row["stage"]]
        changed += 1
    if changed:
        MANIFEST_V2.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"{changed} rows got the clock of D-028 in {MANIFEST_V2.relative_to(ROOT).as_posix()}")
    return 0


def count_true() -> int:
    """`--count-true`: connections_true for the rows of v2's NEW boards whose input list is at the cap."""
    manifest = json.loads(MANIFEST_V2.read_text(encoding="utf-8"))
    new_boards = {entry["name"] for entry in json.loads(BOARDS_V2.read_text(encoding="utf-8"))["boards"] if entry["group"] == "new"}
    changed = 0
    for row in manifest["rows"]:
        if row["board"] not in new_boards or row["connections_total"] < CAP_OPEN or row.get("connections_true"):
            continue
        row["connections_true"] = true_connections(ROOT / row["input"])
        changed += 1
        print(f"{row['id']:34s} KiCad's list {row['connections_total']} (the cap) -> KiCad's connectivity {row['connections_true']}", flush=True)
    if changed:
        MANIFEST_V2.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"{changed} rows got connections_true in {MANIFEST_V2.relative_to(ROOT).as_posix()}")
    return 0


def files_with_hashes(folder: Path) -> list:
    return [{"path": p.relative_to(ROOT).as_posix(), "size": p.stat().st_size, "sha256": kfile.sha256_of(p)}
            for p in sorted(folder.rglob("*")) if p.is_file()]


def build_route(entry: dict, target: Path) -> dict:
    source = ROOT / entry["pcb"]
    stem = source.stem
    kicad.copy_project_context(source.parent, target, stem)
    board = Board.load(source)
    human = board.summary()
    counts = board.strip_routing()
    out = board.save(target / source.name)
    numbers = measure(out, ROOT / "tmp" / f"bench_{entry['name']}_route")
    tier = tier_of(board)
    return {"id": f"{entry['name']}.route", "board": entry["name"], "stage": "route", "tier": tier,
            "time_limit_s": time_limit(entry, tier, "route"), "input": out.relative_to(ROOT).as_posix(),
            "input_sha256": kfile.sha256_of(out), "reference": entry["pcb"],
            "reference_sha256": kfile.sha256_of(source), "human_has_routing": human["tracks"] > 0,
            "stripped": counts, "footprints": human["footprints"], "nets": human["nets"],
            "copper_layers": human["copper_layers"], **numbers}


def build_place(entry: dict, target: Path) -> dict:
    source = ROOT / entry["pcb"]
    stem = source.stem
    kicad.copy_project_context(source.parent, target, stem)
    board = Board.load(source)
    counts = board.strip_routing()
    # local copper zones belong to the human placement: keep only board-wide planes; rule areas stay
    outline = board.outline
    board_area = outline.area if outline is not None else 0.0
    removed_zones = 0
    for zone in list(board.zones):
        if zone.is_rule_area or zone.footprint is not None:
            continue
        cover = (zone.outline.intersection(outline).area / board_area) if board_area > 0 else 1.0
        if cover < PLANE_COVER_MIN:
            board.remove(zone)
            removed_zones += 1
    fixed = sorted(fp.ref for fp in board.footprints if is_fixed(fp))
    movable = [fp for fp in board.footprints if not is_fixed(fp)]
    x0, y0, x1, y1 = board.bounds()
    row_height_limit = max(60.0, (y1 - y0))
    # the pile: rows of parts to the right of the board, sorted by reference (natural order), front side, 0 degrees
    def natural(fp):
        # a number and a word are never compared with each other (K-005: ulx4m has references that begin with a
        # digit beside those that begin with a letter); two numbers by value, two words by their letters - the order
        # of every board whose references all begin alike is what it was
        return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.findall(r"\d+|\D+", fp.ref)]
    column_x = x1 + PILE_OFFSET_MM
    cursor_y = y0
    column_width = 0.0
    for fp in sorted(movable, key=natural):
        board.move_footprint(fp.ref, rot=0.0, side="F")
        bx0, by0, bx1, by1 = fp.courtyard().bounds          # courtyard at the present position, already at 0 deg / F
        width, height = bx1 - bx0, by1 - by0
        if cursor_y + height > y0 + row_height_limit and cursor_y > y0:
            column_x += column_width + PILE_GAP_MM
            cursor_y, column_width = y0, 0.0
        # put the courtyard's top-left corner at (column_x, cursor_y)
        board.move_footprint(fp.ref, x=round(fp.x + (column_x - bx0), 4), y=round(fp.y + (cursor_y - by0), 4))
        cursor_y += height + PILE_GAP_MM
        column_width = max(column_width, width)
    stage_path = target / "stage.kicad_pcb"
    board.save(stage_path)                                   # KiCad applies the moves; the model is checked
    # lock the fixed parts, unlock the movable ones (with KiCad, one more pass), then drop the staging file
    out = target / source.name
    moves = [{"ref": ref, "locked": True} for ref in fixed] + [{"ref": fp.ref, "locked": False} for fp in movable]
    kicad.apply_placement(stage_path, out, moves)
    stage_path.unlink()
    numbers = measure(out, ROOT / "tmp" / f"bench_{entry['name']}_place")
    tier = tier_of(board)
    return {"id": f"{entry['name']}.place", "board": entry["name"], "stage": "place", "tier": tier,
            "time_limit_s": time_limit(entry, tier, "place"), "input": out.relative_to(ROOT).as_posix(),
            "input_sha256": kfile.sha256_of(out), "reference": entry["pcb"],
            "reference_sha256": kfile.sha256_of(source), "human_has_routing": counts["tracks"] > 0,
            "stripped": counts, "zones_removed": removed_zones, "fixed": fixed, "movable": len(movable),
            "footprints": len(board.footprints), "nets": len(board.nets()),
            "copper_layers": len(board.copper_layers), **numbers}


def rows_of(path: Path) -> list:
    return json.loads(path.read_text(encoding="utf-8"))["rows"] if path.is_file() else []


def verify() -> int:
    rows = rows_of(MANIFEST) + rows_of(MANIFEST_V2)
    bad = 0
    for row in rows:
        if kfile.sha256_of(ROOT / row["input"]) != row["input_sha256"]:
            print("CHANGED or MISSING (the input of a row):", row["input"])
            bad += 1
        for item in row["files"]:
            path = ROOT / item["path"]
            if not path.is_file() or kfile.sha256_of(path) != item["sha256"]:
                print("CHANGED or MISSING:", item["path"])
                bad += 1
    print(f"{sum(len(r['files']) for r in rows)} files of {len(rows)} benchmark rows checked "
          f"({len(rows_of(MANIFEST))} of v1 in bench/manifest.json, {len(rows_of(MANIFEST_V2))} of v2 in "
          f"bench/manifest_v2.json), {bad} changed or missing")
    return 1 if bad else 0


def new_manifest() -> dict:
    return {"schema": 1, "created": now(), "kicad": str(kicad.find()), "rule": __doc__.strip().split("\n\n")[1], "rows": []}


def merge(files: list) -> int:
    """Append the rows of row files (`NAME --rows-file FILE`) to bench/manifest_v2.json, in the order given. A row that
    is in a manifest already, or whose files are not what the row file says, stops the merge before anything is
    written."""
    manifest = json.loads(MANIFEST_V2.read_text(encoding="utf-8")) if MANIFEST_V2.is_file() else new_manifest()
    have = {row["id"] for row in rows_of(MANIFEST)} | {row["id"] for row in manifest["rows"]}
    new = []
    for name in files:
        for row in json.loads(Path(name).read_text(encoding="utf-8"))["rows"]:
            if row["id"] in have:
                print(f"{row['id']}: in the manifest already - nothing merged")
                return 1
            for item in row["files"]:
                path = ROOT / item["path"]
                if not path.is_file() or kfile.sha256_of(path) != item["sha256"]:
                    print(f"{row['id']}: {item['path']} is missing or changed since it was built - nothing merged")
                    return 1
            have.add(row["id"])
            new.append(row)
    manifest["rows"] += new
    MANIFEST_V2.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"{len(new)} rows merged: {len(manifest['rows'])} rows in {MANIFEST_V2.relative_to(ROOT).as_posix()}")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    global BENCH, MANIFEST, MANIFEST_V2
    if "--verify" in argv:
        return verify()
    if "--merge" in argv:
        return merge([a for a in argv if not a.startswith("--")])
    if "--count-true" in argv:
        return count_true()
    if "--new-clock" in argv:
        return new_clock()
    rows_file = None
    if "--rows-file" in argv:
        at = argv.index("--rows-file")
        if at + 1 >= len(argv) or len([a for a in argv[:at] + argv[at + 2:] if not a.startswith("--")]) != 1:
            print("--rows-file FILE goes with the name of exactly ONE board")
            return 2
        rows_file = Path(argv[at + 1])
        del argv[at:at + 2]
    if "--holdout" in argv:
        import os
        if os.environ.get("PCBX_FINAL_HOLDOUT") != "1" or not (ROOT / "swarm" / "HOLDOUT_GO.txt").is_file():
            print("the holdout boards are opened only in the final evaluation (HOLDOUT.md): it needs "
                  "PCBX_FINAL_HOLDOUT=1 AND swarm/HOLDOUT_GO.txt, which only the coordinator writes (task K-701)")
            return 2
        argv.remove("--holdout")
        BENCH = ROOT / "bench" / "holdout" / "boards"
        MANIFEST = ROOT / "bench" / "holdout" / "manifest.json"
        MANIFEST_V2 = ROOT / "bench" / "holdout" / "no_manifest_v2.json"      # the holdout has the one manifest
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        held = json.loads((ROOT / "boards" / "holdout.json").read_text(encoding="utf-8"))
        registry = [board["copy"] for board in held["boards"]]
        added = set()
    else:
        registry = json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))
        more = json.loads(BOARDS_V2.read_text(encoding="utf-8"))["boards"] if BOARDS_V2.is_file() else []
        added = {entry["name"] for entry in more}            # pcbx v2: their rows go to bench/manifest_v2.json
        registry = registry + more
    manifests = {False: json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else new_manifest(),
                 True: json.loads(MANIFEST_V2.read_text(encoding="utf-8")) if MANIFEST_V2.is_file() else new_manifest()}
    have = {row["id"] for manifest in manifests.values() for row in manifest["rows"]}
    only = [a for a in argv if not a.startswith("--")]
    for entry in registry:
        if entry["group"] == "variant" or (only and entry["name"] not in only):
            continue
        stages = ["route"]
        if entry.get("sch"):
            probe = Board.load(ROOT / entry["pcb"])
            if sum(1 for fp in probe.footprints if not is_fixed(fp)) >= 3:      # nothing to place otherwise
                stages.append("place")
        for stage in stages:
            row_id = f"{entry['name']}.{stage}"
            target = BENCH / entry["name"] / stage
            if row_id in have:
                continue
            if target.exists():
                print(f"{row_id}: folder exists without a manifest row - remove it by hand to rebuild")
                continue
            started = time.time()
            try:
                row = build_route(entry, target) if stage == "route" else build_place(entry, target)
            except Exception as error:                       # a board that cannot be prepared is reported, not hidden
                shutil.rmtree(target, ignore_errors=True)
                print(f"{row_id}: FAILED {type(error).__name__}: {str(error)[:300]}")
                continue
            if entry["group"] == "new" and TIERS[row["tier"]][stage] > row["time_limit_s"]:     # the clock of D-028 holds;
                row["time_limit_tier_s"] = TIERS[row["tier"]][stage]                       # what its tier alone would give
            if entry["group"] == "new" and row["connections_total"] >= CAP_OPEN:      # KiCad's list is full (K-007)
                row["connections_true"] = true_connections(ROOT / row["input"])
            row["files"] = files_with_hashes(target)
            row["built"] = now()
            if rows_file is not None:                        # one board, built beside others: its rows go to its file
                kept = json.loads(rows_file.read_text(encoding="utf-8")) if rows_file.exists() else {"rows": []}
                kept["rows"].append(row)
                rows_file.parent.mkdir(parents=True, exist_ok=True)
                rows_file.write_text(json.dumps(kept, indent=1), encoding="utf-8")
            else:
                is_v2 = entry["name"] in added
                manifests[is_v2]["rows"].append(row)
                (MANIFEST_V2 if is_v2 else MANIFEST).write_text(json.dumps(manifests[is_v2], indent=1), encoding="utf-8")
            print(f"{row_id:34s} tier {row['tier']} connections {row['connections_total']:4d} filled-open "
                  f"{row['unconnected_filled']:4d} inherent {row['inherent_errors']} "
                  f"{('movable ' + str(row['movable'])) if stage == 'place' else ''} {time.time() - started:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
