"""
Builds the frozen benchmark inputs in bench/boards/ from the board copies in boards/ (coordinator tool).

    python tools/make_benchmark.py            build everything that is missing, write bench/manifest.json
    python tools/make_benchmark.py --verify   check every file of the manifest against its SHA-256
    python tools/make_benchmark.py --holdout  FINAL EVALUATION ONLY (CHECKER-B, once, with PCBX_FINAL_HOLDOUT=1):
                                              the same inputs for the two holdout boards, in bench/holdout/

Per board (boards/registry.json; the holdout boards are not in it):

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
  connections_total    unconnected items with the zones unfilled = connections the netlist needs
  unconnected_filled   unconnected items after KiCad filled the zones = what the planes already join
  inherent_errors      DRC errors per type with the zones unfilled = errors no routing can remove

The manifest and every input file are frozen once written (their hashes are in bench/manifest.json and in
ACCEPTANCE.md); this script refuses to overwrite an existing stage folder.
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
MANIFEST = ROOT / "bench" / "manifest.json"
FIXED_PREFIXES = ("J", "P", "CN", "CON", "USB", "SW", "BT", "H", "MH", "TP", "FID", "ANT", "RV")
PLANE_COVER_MIN = 0.60
PILE_GAP_MM = 2.0
PILE_OFFSET_MM = 10.0
TIERS = {  # 1 small (minutes), 2 medium, 3 large; time limits per stage in seconds (ACCEPTANCE.md section 4)
    1: {"route": 600, "place": 1200}, 2: {"route": 1800, "place": 3600}, 3: {"route": 3600, "place": 7200}}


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
            "time_limit_s": TIERS[tier]["route"], "input": out.relative_to(ROOT).as_posix(),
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
        return [int(t) if t.isdigit() else t for t in re.findall(r"\d+|\D+", fp.ref)]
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
            "time_limit_s": TIERS[tier]["place"], "input": out.relative_to(ROOT).as_posix(),
            "input_sha256": kfile.sha256_of(out), "reference": entry["pcb"],
            "reference_sha256": kfile.sha256_of(source), "human_has_routing": counts["tracks"] > 0,
            "stripped": counts, "zones_removed": removed_zones, "fixed": fixed, "movable": len(movable),
            "footprints": len(board.footprints), "nets": len(board.nets()),
            "copper_layers": len(board.copper_layers), **numbers}


def verify() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    bad = 0
    for row in manifest["rows"]:
        for item in row["files"]:
            path = ROOT / item["path"]
            if not path.is_file() or kfile.sha256_of(path) != item["sha256"]:
                print("CHANGED or MISSING:", item["path"])
                bad += 1
    print(f"{sum(len(r['files']) for r in manifest['rows'])} files of {len(manifest['rows'])} benchmark rows checked, "
          f"{bad} changed or missing")
    return 1 if bad else 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    global BENCH, MANIFEST
    if "--verify" in argv:
        return verify()
    if "--holdout" in argv:
        import os
        if os.environ.get("PCBX_FINAL_HOLDOUT") != "1" or not (ROOT / "swarm" / "HOLDOUT_GO.txt").is_file():
            print("the holdout boards are opened only in the final evaluation (HOLDOUT.md): it needs "
                  "PCBX_FINAL_HOLDOUT=1 AND swarm/HOLDOUT_GO.txt, which only the coordinator writes (task K-701)")
            return 2
        argv.remove("--holdout")
        BENCH = ROOT / "bench" / "holdout" / "boards"
        MANIFEST = ROOT / "bench" / "holdout" / "manifest.json"
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        held = json.loads((ROOT / "boards" / "holdout.json").read_text(encoding="utf-8"))
        registry = [board["copy"] for board in held["boards"]]
    else:
        registry = json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else \
        {"schema": 1, "created": now(), "kicad": str(kicad.find()), "rule": __doc__.strip().split("\n\n")[1], "rows": []}
    have = {row["id"] for row in manifest["rows"]}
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
            row["files"] = files_with_hashes(target)
            row["built"] = now()
            manifest["rows"].append(row)
            MANIFEST.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
            print(f"{row_id:34s} tier {row['tier']} connections {row['connections_total']:4d} filled-open "
                  f"{row['unconnected_filled']:4d} inherent {row['inherent_errors']} "
                  f"{('movable ' + str(row['movable'])) if stage == 'place' else ''} {time.time() - started:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
