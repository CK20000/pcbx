"""
bench/verify/b307_connectivity.py - CHECKER-B's own measurement for the verification of task B-307
(pcbx/route/connectivity.py).

    python bench/verify/b307_connectivity.py boards [--only a,b] [--no-extra]
    python bench/verify/b307_connectivity.py incremental
    python bench/verify/b307_connectivity.py fills
    python bench/verify/b307_connectivity.py order [--variants 6] [--engine DIR]
    python bench/verify/b307_connectivity.py report --verdict pass|fail --summary "..."

The accept text is BUILDER-A's request of 2026-12-01 05:10: `open_count()` and `by_net()` equal KiCad's unconnected
count after a fill on the 21 route inputs of bench/boards and on the human originals of boards/ - exact equality on
at least 36 of the 42 boards, every difference explained; h743_fc in under 3 s; add / remove of one item under 2 ms;
incremental add / remove equal a rebuild. The coordinator adds CASE-048 (KiCad's list is cut off at 499) and the
fill facts of CASE-058.

What is measured here, none of it with the BUILDER's tests:

  boards       every board is filled and checked by KiCad on a copy (pcbx.checker.drc.run: the saved, filled board
               and KiCad's list of unconnected items, read per net here), KiCad's OWN connectivity counts the same
               filled file (pcbnew GetUnconnectedCount, no cap), and Connectivity(Board.load(filled)) is asked for
               open_count() and by_net(). Boards: the 21 route inputs, the 21 human originals and - my choice - the
               half-routed boards the external routers left in results/runs/external_k300 (freerouting's raw boards
               before any gate, kicadroutingtools' adopted ones): copper a router laid, dangling ends included.
  incremental  on four filled boards: 150 random tracks and vias are taken off one by one and laid again;
               after every tenth change by_net() of the kept Connectivity is compared with a new one; the time of
               each add / remove; the time to build
  fills        boards built here from synth_led_2layer's route input: islands of fill that hold nothing, on each
               other, in a chain, with a via, with a track, two zones that abut, two apart - KiCad's count against
               Connectivity's (CASE-058)
  order        (since BUILDER-B's finding of 2026-12-01 21:02: the order of the answers depended on memory
               addresses) the same filled board in several processes that give its objects other addresses:
               components(net), graph(net), bridges(net) and opens() must come in the same order in all of them

Data: results/verify_data/B-307/*.json; scratch: tmp/checker-b/verify_b307/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for folder in (str(ROOT), str(HERE)):
    if folder not in sys.path:
        sys.path.insert(0, folder)

from pcbx.board import Board                                      # noqa: E402
from pcbx.checker import drc                                      # noqa: E402
from pcbx.checker.batch import opens                              # noqa: E402
from pcbx.route.connectivity import Connectivity                  # noqa: E402

import b306_exact as shared                                       # noqa: E402  (free_spot, net_codes_of, new_id)

DATA = ROOT / "results" / "verify_data" / "B-307"
SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b307"
EVIDENCE = ROOT / "results" / "verify" / "B-307.md"
MODULE = ROOT / "pcbx" / "route" / "connectivity.py"
EXTERNAL = ROOT / "results" / "runs" / "external_k300"            # the first K-300 run: boards the routers left
CAP = 499


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def module_sha256() -> str:
    return hashlib.sha256(MODULE.read_bytes()).hexdigest()


MEASURED_SHA256 = module_sha256()         # the file this process imported (read when the process started)


def write_json(path: Path, data: dict) -> None:
    data.setdefault("connectivity_sha256", MEASURED_SHA256)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def manifest_rows() -> List[dict]:
    return json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]


# --------------------------------------------------------------------------------------------- one board
def by_net_names(counts: Dict[str, int]) -> Dict[str, int]:
    """{net as KiCad prints it: count}, nets with nothing open left out."""
    return {drc.unescape(str(name)): int(count) for name, count in counts.items() if count}


def measure(label: str, board_path: Path, context_dir: Path, kind: str) -> dict:
    """KiCad fills and checks a copy of the board (the project files of `context_dir` beside it), KiCad's own
    connectivity counts the filled file, Connectivity counts the filled file."""
    work = SCRATCH / label
    if work.exists():
        shutil.rmtree(work)
    source = work / "src" / board_path.name
    source.parent.mkdir(parents=True)
    drc.copy_context(context_dir, source.parent, board_path.stem)
    shutil.copyfile(board_path, source)
    row = {"label": label, "kind": kind, "board": str(board_path.relative_to(ROOT)).replace("\\", "/"), "error": None}
    try:
        result = drc.run(source, parity=False, refill=True, work_dir=work / "drc")
        filled = Path(result["filled_board"])
        report = drc.load_report(result)
        listed = len([entry for entry in report.get("unconnected_items", []) if not entry.get("excluded")])
        model = Board.load(filled)
        kicad_by_net = by_net_names(drc.opens_by_net(report, board=model, names=drc.net_names_of_file(filled)))
        kicad_count = opens.kicad_open_count(filled, fill=False)["open"]
        started = time.perf_counter()
        connectivity = Connectivity(model)
        own = connectivity.open_count()
        seconds = time.perf_counter() - started
        own_by_net = by_net_names(connectivity.by_net())
        capped = listed >= CAP
        nets = sorted(set(kicad_by_net) | set(own_by_net))
        differing = [] if capped else [f"{net}: KiCad {kicad_by_net.get(net, 0)}, Connectivity {own_by_net.get(net, 0)}"
                                       for net in nets if kicad_by_net.get(net, 0) != own_by_net.get(net, 0)]
        row.update({"kicad_list": listed, "kicad_list_capped": capped, "kicad_connectivity": kicad_count,
                    "connectivity": own, "sum_by_net": sum(own_by_net.values()), "nets_open_kicad_list": len(kicad_by_net),
                    "nets_open_connectivity": len(own_by_net), "equal_total": own == kicad_count,
                    "equal_list_total": None if capped else own == listed,
                    "equal_per_net": None if capped else not differing, "differing_nets": differing[:40],
                    "build_seconds": round(seconds, 3), "tracks": len(model.tracks), "vias": len(model.vias),
                    "zones": result.get("zones"), "copper_items": len(model.tracks) + len(model.vias) + len(model.pads())})
    except Exception as error:                            # a board that cannot be measured is said, not dropped
        row["error"] = f"{type(error).__name__}: {str(error)[:300]}"
    shutil.rmtree(work, ignore_errors=True)
    return row


def board_list(extra: bool) -> List[dict]:
    """The 42 boards of the accept text, then the boards the external routers left (my choice)."""
    found = []
    seen = set()
    for row in manifest_rows():
        if row["stage"] != "route":
            continue
        board = row["board"]
        found.append({"label": f"{board}.input", "path": ROOT / row["input"], "context": (ROOT / row["input"]).parent,
                      "kind": "route input"})
        if board not in seen:
            seen.add(board)
            found.append({"label": f"{board}.original", "path": ROOT / row["reference"],
                          "context": (ROOT / row["reference"]).parent, "kind": "human original"})
    if extra and EXTERNAL.is_dir():
        for row in manifest_rows():
            if row["stage"] != "route":
                continue
            for backend, folder, kind in (("freerouting", "raw", "raw board of freerouting (before any gate)"),
                                          ("kicadroutingtools", "out", "adopted board of kicadroutingtools")):
                path = EXTERNAL / backend / row["id"] / folder / Path(row["input"]).name
                if path.is_file():
                    found.append({"label": f"{row['board']}.{backend}_{folder}", "path": path,
                                  "context": (ROOT / row["input"]).parent, "kind": kind})
    return found


def boards(only: Optional[List[str]], extra: bool) -> int:
    chosen = [entry for entry in board_list(extra) if not only or entry["label"] in only
              or entry["label"].split(".")[0] in only]
    data = read_json(DATA / "boards.json", {}) if only else {}
    rows = {row["label"]: row for row in (data.get("rows") or [])}
    started = time.time()
    for index, entry in enumerate(chosen, start=1):
        row = measure(entry["label"], entry["path"], entry["context"], entry["kind"])
        rows[row["label"]] = row
        print(f"{index}/{len(chosen)} {row['label']:44s} " + (
            f"KiCad list {row['kicad_list']}{' (CAPPED)' if row['kicad_list_capped'] else ''}, KiCad connectivity "
            f"{row['kicad_connectivity']}, Connectivity {row['connectivity']}  total {'=' if row['equal_total'] else 'DIFFERS'}  "
            f"per net {'-' if row['equal_per_net'] is None else '=' if row['equal_per_net'] else 'DIFFERS'}  "
            f"build {row['build_seconds']} s" if not row["error"] else "ERROR " + row["error"]), flush=True)
        write_json(DATA / "boards.json", {"made": now(), "seconds": round(time.time() - started, 1),
                                          "rows": [rows[item["label"]] for item in board_list(True) if item["label"] in rows]})
    return 0


# --------------------------------------------------------------------------------------------- incremental
def spec_of(item) -> dict:
    if hasattr(item, "layer_pair"):
        return {"kind": "via", "net": item.net, "at": (item.x, item.y), "size": item.size, "drill": item.drill,
                "layers": tuple(item.layer_pair)}
    return {"kind": "track", "net": item.net, "layer": item.layer, "start": tuple(item.start), "end": tuple(item.end),
            "width": item.width}


def incremental() -> int:
    """Random tracks and vias taken off and laid again, the kept Connectivity against a new one."""
    cases = [("h743_fc.original", ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb", None),
             ("esc_rev1.original", ROOT / "boards" / "esc_rev1" / "foc_g431_rev1.kicad_pcb", None),
             ("public_motormonster.original", ROOT / "boards" / "public_motormonster" / "MotorMonster.kicad_pcb", None)]
    raw = EXTERNAL / "freerouting" / "stickhub.route" / "raw" / "StickHub.kicad_pcb"
    if raw.is_file():
        cases.append(("stickhub.freerouting_raw", raw, ROOT / "bench" / "boards" / "stickhub" / "route"))
    out = {"made": now(), "boards": []}
    for label, path, context in cases:
        work = SCRATCH / ("inc_" + label)
        if work.exists():
            shutil.rmtree(work)
        source = work / "src" / path.name
        source.parent.mkdir(parents=True)
        drc.copy_context(context or path.parent, source.parent, path.stem)
        shutil.copyfile(path, source)
        result = drc.run(source, parity=False, refill=True, work_dir=work / "drc")
        board = Board.load(Path(result["filled_board"]))
        builds = []
        for _repeat in range(3):
            started = time.perf_counter()
            connectivity = Connectivity(board)
            connectivity.open_count()
            builds.append(round(time.perf_counter() - started, 3))
        initial = by_net_names(connectivity.by_net())
        rng = random.Random(307)
        candidates = [item for item in list(board.tracks) + list(board.vias) if getattr(item, "kind", "") != "arc"]
        sample = rng.sample(candidates, min(150, len(candidates)))
        specs, compared, mismatches = [], 0, []
        remove_ms, add_ms = [], []
        for index, item in enumerate(sample, start=1):
            specs.append(spec_of(item))
            started = time.perf_counter()
            connectivity.remove(item)
            remove_ms.append((time.perf_counter() - started) * 1000.0)
            board.remove(item)
            if index % 10 == 0 or index == len(sample):
                compared += 1
                kept, fresh = by_net_names(connectivity.by_net()), by_net_names(Connectivity(board).by_net())
                if kept != fresh:
                    mismatches.append({"after": f"{index} removed", "kept": sum(kept.values()), "new": sum(fresh.values()),
                                       "nets": sorted(net for net in set(kept) | set(fresh) if kept.get(net) != fresh.get(net))[:8]})
        after_removal = sum(by_net_names(connectivity.by_net()).values())
        for index, spec in enumerate(reversed(specs), start=1):
            if spec["kind"] == "via":
                item = board.add_via(spec["net"], spec["at"], spec["size"], spec["drill"], layers=spec["layers"])
            else:
                item = board.add_track(spec["net"], spec["layer"], spec["start"], spec["end"], spec["width"])
            started = time.perf_counter()
            connectivity.add(item)
            add_ms.append((time.perf_counter() - started) * 1000.0)
            if index % 10 == 0 or index == len(specs):
                compared += 1
                kept, fresh = by_net_names(connectivity.by_net()), by_net_names(Connectivity(board).by_net())
                if kept != fresh:
                    mismatches.append({"after": f"{index} laid again", "kept": sum(kept.values()), "new": sum(fresh.values()),
                                       "nets": sorted(net for net in set(kept) | set(fresh) if kept.get(net) != fresh.get(net))[:8]})
        final = by_net_names(connectivity.by_net())
        entry = {"label": label, "tracks": len(board.tracks), "vias": len(board.vias), "changed": len(sample),
                 "tracks_changed": sum(1 for spec in specs if spec["kind"] == "track"),
                 "vias_changed": sum(1 for spec in specs if spec["kind"] == "via"),
                 "build_seconds": builds, "open_at_start": sum(initial.values()), "open_after_the_removals": after_removal,
                 "open_at_the_end": sum(final.values()), "end_equals_start": final == initial, "comparisons": compared,
                 "mismatches": mismatches,
                 "remove_ms": {"mean": round(sum(remove_ms) / len(remove_ms), 4), "max": round(max(remove_ms), 4)},
                 "add_ms": {"mean": round(sum(add_ms) / len(add_ms), 4), "max": round(max(add_ms), 4)}}
        out["boards"].append(entry)
        print(json.dumps(entry), flush=True)
        shutil.rmtree(work, ignore_errors=True)
    write_json(DATA / "incremental.json", out)
    return 0


# --------------------------------------------------------------------------------------------- fills (CASE-058)
def zone_text(code: int, net: str, layer: str, box, priority: int, uid: str) -> str:
    x1, y1, x2, y2 = box
    return (f'\t(zone\n\t\t(net {code})\n\t\t(net_name "{net}")\n\t\t(layer "{layer}")\n\t\t(uuid "{uid}")\n'
            f'\t\t(hatch edge 0.5)\n\t\t(priority {priority})\n\t\t(connect_pads\n\t\t\t(clearance 0.2)\n\t\t)\n'
            f'\t\t(min_thickness 0.2)\n\t\t(filled_areas_thickness no)\n'
            f'\t\t(fill yes\n\t\t\t(thermal_gap 0.3)\n\t\t\t(thermal_bridge_width 0.3)\n\t\t)\n'
            f'\t\t(polygon\n\t\t\t(pts\n\t\t\t\t(xy {x1:.4f} {y1:.4f}) (xy {x2:.4f} {y1:.4f}) (xy {x2:.4f} {y2:.4f}) '
            f'(xy {x1:.4f} {y2:.4f})\n\t\t\t)\n\t\t)\n\t)\n')


def fills() -> int:
    """Boards built from synth_led_2layer's route input in a free place of its bottom layer: what KiCad counts as a
    piece of a net when zone fill is involved, and what Connectivity counts."""
    source = shared.route_input("synth_led_2layer")
    text = source.read_text(encoding="utf-8")
    codes = shared.net_codes_of(text)
    board = Board.load(source)
    cx, cy = shared.free_spot(board, 5.5)
    nets = sorted(net for net in codes if net and len(board.pads(net)) >= 2)
    net, other = nets[0], nets[1]
    layer = board.copper_layers[-1]
    rng = random.Random(58)

    def via(name: str, x: float, y: float) -> str:
        return shared.as_text({"kind": "via", "net": name, "at": (x, y), "size": 0.6, "drill": 0.3,
                               "layers": (board.copper_layers[0], board.copper_layers[-1]), "uuid": shared.new_id(rng)},
                              codes[name])

    def track(name: str, x1: float, y1: float, x2: float, y2: float) -> str:
        return shared.as_text({"kind": "track", "net": name, "layer": layer, "start": (x1, y1), "end": (x2, y2),
                               "width": 0.25, "uuid": shared.new_id(rng)}, codes[name])

    def zone(box, priority: int = 1, name: str = net) -> str:
        return zone_text(codes[name], name, layer, box, priority, shared.new_id(rng))

    a = (cx - 4.0, cy - 1.0, cx - 1.0, cy + 1.0)          # an island left of the centre
    b = (cx + 1.0, cy - 1.0, cx + 4.0, cy + 1.0)          # one right of it, 2 mm away
    variants = [
        ("nothing added", ""),
        ("one island of fill that holds nothing", zone(a)),
        ("two islands on each other", zone(a) + zone((cx - 2.5, cy - 0.5, cx + 0.5, cy + 1.5))),
        ("three islands in a chain", zone(a) + zone((cx - 1.5, cy - 1.0, cx + 1.5, cy + 1.0))
         + zone((cx + 1.0, cy - 1.0, cx + 4.0, cy + 1.0))),
        ("one island with a via of its net", zone(a) + via(net, cx - 2.5, cy)),
        ("one island with a track of its net", zone(a) + track(net, cx - 3.5, cy, cx - 1.5, cy)),
        ("two abutting zones of one net (priorities 1 and 2), a via in each",
         zone((cx - 4.0, cy - 1.0, cx, cy + 1.0), 1) + zone((cx, cy - 1.0, cx + 4.0, cy + 1.0), 2)
         + via(net, cx - 2.5, cy) + via(net, cx + 2.5, cy)),
        ("two zones apart, a via in each", zone(a) + zone(b) + via(net, cx - 2.5, cy) + via(net, cx + 2.5, cy)),
        ("two vias of the net in ONE island", zone((cx - 4.0, cy - 1.0, cx + 4.0, cy + 1.0))
         + via(net, cx - 2.5, cy) + via(net, cx + 2.5, cy)),
        ("one island with a via of ANOTHER net in it", zone(a) + via(other, cx - 2.5, cy)),
        ("a via of the net alone, no fill", via(net, cx - 2.5, cy)),
    ]
    out = {"made": now(), "board": "synth_led_2layer (bench route input)", "net": net, "other_net": other,
           "layer": layer, "place": [cx, cy], "rows": []}
    end = text.rstrip().rfind(")")
    for index, (title, added) in enumerate(variants):
        work = SCRATCH / f"fill_{index}"
        if work.exists():
            shutil.rmtree(work)
        target = work / "src" / source.name
        target.parent.mkdir(parents=True)
        drc.copy_context(source.parent, target.parent, source.stem)
        target.write_text(text[:end] + added + ")\n", encoding="utf-8", newline="\n")
        result = drc.run(target, parity=False, refill=True, work_dir=work / "drc")
        filled = Path(result["filled_board"])
        model = Board.load(filled)
        report = drc.load_report(result)
        kicad_by_net = by_net_names(drc.opens_by_net(report, board=model, names=drc.net_names_of_file(filled)))
        kicad_count = opens.kicad_open_count(filled, fill=False)["open"]
        connectivity = Connectivity(model)
        own_by_net = by_net_names(connectivity.by_net())
        row = {"what": title, "kicad_list": result["unconnected"], "kicad_connectivity": kicad_count,
               "connectivity": connectivity.open_count(), "kicad_net": kicad_by_net.get(net, 0),
               "connectivity_net": own_by_net.get(net, 0), "kicad_other": kicad_by_net.get(other, 0),
               "connectivity_other": own_by_net.get(other, 0), "equal_per_net": kicad_by_net == own_by_net,
               "pieces_of_the_net": len(connectivity.components(net)), "zones": result.get("zones"),
               "zones_filled": result.get("zones_filled")}
        out["rows"].append(row)
        print(f"  {title:62s} KiCad {row['kicad_list']} / {kicad_count}  Connectivity {row['connectivity']}  "
              f"net {net}: {row['kicad_net']} / {row['connectivity_net']}  per net {'=' if row['equal_per_net'] else 'DIFFERS'}",
              flush=True)
        shutil.rmtree(work, ignore_errors=True)
    write_json(DATA / "fills.json", out)
    return 0


# --------------------------------------------------------------------------------------------- the order of the answers
# One process of the check `order`: argv = variant, filled board. Every variant gives the objects of the board other
# memory addresses (junk of another size is kept alive, another picture is built first, another hash seed), then
# asks ONE Connectivity for everything whose ORDER a router can depend on. Printed: one JSON line with a hash of
# the answers as they came ("ordered") and of the same answers sorted ("content").
ORDER_WORKER = r'''
import gc, hashlib, json, random, sys
variant, board_path = int(sys.argv[1]), sys.argv[2]
random.seed(variant)
junk = [bytearray(random.randrange(16, 4096)) for _ in range(variant * 4000)]
kept = junk[::2]
del junk
from pcbx.board import Board
from pcbx.route.connectivity import Connectivity
if variant % 2:
    first = Connectivity(Board.load(board_path))
    if variant % 4 == 1:
        del first
        gc.collect()
connectivity = Connectivity(Board.load(board_path))


def name(item):
    if isinstance(item, tuple):
        return ["zone"] + [str(part) for part in item[1:]]
    if hasattr(item, "fp"):
        x, y = item.pos
        return ["pad", item.name, round(x, 4), round(y, 4)]
    return [type(item).__name__.lower(), str(item.uuid)]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def canonical(value):
    if isinstance(value, list):
        return sorted((canonical(entry) for entry in value), key=lambda entry: json.dumps(entry, sort_keys=True))
    if isinstance(value, dict):
        return {key: canonical(entry) for key, entry in value.items()}
    return value


nets = connectivity.nets()
answers = {"components": [], "graph": [], "bridges": [], "opens": []}
for net in nets:
    answers["components"].append([net, [[name(item) for item in piece] for piece in connectivity.components(net)]])
    answers["graph"].append([net, [[name(connectivity.item(key)), [name(connectivity.item(other)) for other in others]]
                                   for key, others in connectivity.graph(net).items()]])
    answers["bridges"].append([net, [[name(entry["item"]), [[name(pad) for pad in side] for side in entry["sides"]]]
                                     for entry in connectivity.bridges(net)]])
answers["opens"] = [[entry["net"], name(entry["a"]), name(entry["b"]), list(entry["pos_a"]), list(entry["pos_b"]),
                     entry["layer_a"], entry["layer_b"], entry["gap_mm"]] for entry in connectivity.opens()]
print(json.dumps({"variant": variant, "nets": len(nets), "open": connectivity.open_count(),
                  "ordered": {key: digest(value) for key, value in answers.items()},
                  "content": {key: digest(canonical(value)) for key, value in answers.items()}}))
'''


def order_boards() -> List[dict]:
    """Boards with much copper and with pours in several parts: a raw board of a router (the case BUILDER-B
    measured, foc_g431 / freerouting of external_k300_v2), two human originals, one route input."""
    rows = {row["board"]: row for row in manifest_rows() if row["stage"] == "route"}
    raw = ROOT / "results" / "runs" / "external_k300_v2" / "freerouting" / "foc_g431.route" / "raw" / \
        Path(rows["foc_g431"]["input"]).name
    found = [{"label": "foc_g431.freerouting_raw_v2", "path": raw, "context": (ROOT / rows["foc_g431"]["input"]).parent}]
    for board, key in (("public_motormonster", "reference"), ("h743_fc", "reference"), ("synth_g4_6layer", "input")):
        path = ROOT / rows[board][key]
        found.append({"label": f"{board}.{'original' if key == 'reference' else 'input'}", "path": path,
                      "context": path.parent})
    return [entry for entry in found if entry["path"].is_file()]


def order(variants: int, engine: str) -> int:
    """Accept point of the repair of 2026-12-01 21:02 (BUILDER-B's own finding): the ORDER of what Connectivity
    returns - the pieces of components(net), the items inside a piece, graph(net), bridges(net), opens() - is the
    same in every process. Measured here: the same filled board in `variants` processes that give its objects
    different memory addresses; the answers as they come are hashed and the hashes compared.
    `engine`: the folder the processes import pcbx from (default: the working tree) - an older tree shows whether
    this check sees the defect it is made for."""
    import subprocess
    root = (ROOT / engine) if engine else ROOT
    module = root / "pcbx" / "route" / "connectivity.py"
    sha = hashlib.sha256(module.read_bytes()).hexdigest()
    out = {"made": now(), "variants": variants, "engine": str(root.relative_to(ROOT)).replace("\\", "/") or ".",
           "connectivity_sha256": sha, "boards": []}
    print(f"pcbx from {out['engine']}; connectivity.py {sha[:16]}; {variants} processes per board", flush=True)
    for entry in order_boards():
        work = SCRATCH / "order" / entry["label"]
        if work.exists():
            shutil.rmtree(work)
        source = work / "src" / entry["path"].name
        source.parent.mkdir(parents=True)
        drc.copy_context(entry["context"], source.parent, entry["path"].stem)
        shutil.copyfile(entry["path"], source)
        filled = Path(drc.run(source, parity=False, refill=True, work_dir=work / "drc")["filled_board"])
        answers, errors = [], []
        for variant in range(1, variants + 1):
            env = dict(os.environ, PYTHONHASHSEED=str(variant))
            done = subprocess.run([sys.executable, "-c", ORDER_WORKER, str(variant), str(filled)], cwd=str(root), env=env,
                                  capture_output=True, text=True, timeout=1800)
            try:
                answers.append(json.loads(done.stdout.strip().splitlines()[-1]))
            except (ValueError, IndexError):
                errors.append(f"variant {variant}: exit {done.returncode}: " + (done.stderr or done.stdout)[-300:])
        row = {"label": entry["label"], "filled_sha256": hashlib.sha256(filled.read_bytes()).hexdigest()[:16],
               "processes": len(answers), "errors": errors,
               "nets": sorted({answer["nets"] for answer in answers}), "open": sorted({answer["open"] for answer in answers})}
        for what in ("components", "graph", "bridges", "opens"):
            row[what] = {"orders": len({answer["ordered"][what] for answer in answers}),
                         "contents": len({answer["content"][what] for answer in answers})}
        row["same_order"] = bool(answers) and not errors and all(row[what]["orders"] == 1 for what in
                                                               ("components", "graph", "bridges", "opens"))
        row["same_content"] = bool(answers) and all(row[what]["contents"] == 1 for what in
                                                    ("components", "graph", "bridges", "opens"))
        out["boards"].append(row)
        print(f"  {row['label']:34s} {row['processes']} processes, nets {row['nets']}, open {row['open']}: different "
              "orders of components / graph / bridges / opens "
              f"{row['components']['orders']} / {row['graph']['orders']} / {row['bridges']['orders']} / "
              f"{row['opens']['orders']}; content the same {row['same_content']}"
              + (f"; ERRORS {errors[:2]}" if errors else ""), flush=True)
        shutil.rmtree(work, ignore_errors=True)
    name = "order.json" if not engine else "order_" + hashlib.sha256(engine.encode("utf-8")).hexdigest()[:8] + ".json"
    path = DATA / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {path.relative_to(ROOT).as_posix()}")
    return 0


# --------------------------------------------------------------------------------------------- the evidence file
def table(header: List[str], rows: List[List[object]]) -> List[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    return lines + ["| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |" for row in rows]


def report(verdict: str, summary: str) -> int:
    data = read_json(DATA / "boards.json", {})
    rows = data.get("rows") or []
    lines = ["# B-307 - pcbx/route/connectivity.py: verification by CHECKER-B (own measurement)", "",
             f"Written {now()} by `python bench/verify/b307_connectivity.py report`. Task B-307 (BUILDER-B, for "
             "BUILDER-A's router core); verified by CHECKER-B on the coordinator's decision of 2026-12-01 09:24. Accept "
             "text (BUILDER-A's request of 05:10): `open_count()` and `by_net()` equal KiCad's unconnected count after a "
             "fill on the 21 route inputs and the 21 human originals - exact equality on at least 36 of the 42, every "
             "difference explained; h743_fc in under 3 s; add / remove of one item under 2 ms; incremental add / remove "
             "equal a rebuild. The coordinator adds CASE-048 and the fill facts of CASE-058.", "",
             "**How it was measured.** Nothing of the BUILDER's tests was used (`bench/verify/b307_connectivity.py`). "
             "Every board is filled and checked by KiCad on a copy (`pcbx.checker.drc.run`); KiCad's list of unconnected "
             "items of that run is read per net; KiCad's OWN connectivity counts the filled file once more (pcbnew "
             "`GetUnconnectedCount`, which has no cap); `Connectivity(Board.load(filled))` gives `open_count()` and "
             "`by_net()`. 'Equal per net' = the same nets with the same counts as KiCad's list; where the list is at "
             f"its cap of {CAP} entries only the total can be compared, with KiCad's connectivity.", "",
             f"**Verdict: {verdict.upper()}** - {summary}", ""]
    lines += ["## 1. The boards", ""]
    groups = [("route input", "the 21 route inputs"), ("human original", "the 21 human originals")]
    kinds = sorted({row["kind"] for row in rows if row["kind"] not in ("route input", "human original")})
    groups += [(kind, kind) for kind in kinds]
    body = []
    for kind, title in groups:
        chosen = [row for row in rows if row["kind"] == kind]
        good = [row for row in chosen if not row.get("error")]
        body.append([title, len(chosen), sum(1 for row in chosen if row.get("error")),
                     sum(1 for row in good if row["equal_total"]),
                     sum(1 for row in good if row["kicad_list_capped"]),
                     sum(1 for row in good if row["equal_per_net"]),
                     sum(1 for row in good if row["equal_per_net"] is False),
                     sum(row["kicad_connectivity"] for row in good), sum(row["connectivity"] for row in good),
                     max((row["build_seconds"] for row in good), default="-")])
    lines += table(["Boards", "Count", "Could not be measured", "Total equal to KiCad's connectivity",
                    "KiCad's list at its cap", "Equal per net to KiCad's list", "Differ per net",
                    "Open connections, KiCad's connectivity, summed", "Connectivity, summed", "Longest build s"], body) + [""]
    accept = [row for row in rows if row["kind"] in ("route input", "human original") and not row.get("error")]
    exact = [row for row in accept if row["equal_total"] and row["equal_per_net"] is not False]
    lines += [f"The 42 boards of the accept text: {len(exact)} of {len(accept)} measured boards are exactly equal (total "
              "equal to KiCad's connectivity, and per net equal to KiCad's list wherever the list is not cut off).", ""]
    lines += ["### Every board", ""]
    lines += table(["Board", "Kind", "Tracks", "Vias", "KiCad's list", "KiCad's connectivity", "Connectivity",
                    "Total", "Nets with something open: list / Connectivity", "Per net", "Build s"],
                   [[row["label"], row["kind"], row.get("tracks", "-"), row.get("vias", "-"),
                     ("ERROR " + row["error"][:80]) if row.get("error") else
                     (f"{row['kicad_list']}" + (" (at the cap)" if row["kicad_list_capped"] else "")),
                     row.get("kicad_connectivity", "-"), row.get("connectivity", "-"),
                     "-" if row.get("error") else ("equal" if row["equal_total"] else "DIFFERS"),
                     "-" if row.get("error") else f"{row['nets_open_kicad_list']} / {row['nets_open_connectivity']}",
                     "-" if row.get("error") or row["equal_per_net"] is None else ("equal" if row["equal_per_net"] else "DIFFERS"),
                     row.get("build_seconds", "-")] for row in rows]) + [""]
    differing = [row for row in rows if not row.get("error") and (not row["equal_total"] or row["equal_per_net"] is False)]
    lines += ["### Every difference", ""]
    if differing:
        for row in differing:
            lines += [f"- `{row['label']}` ({row['kind']}): KiCad's list {row['kicad_list']}, KiCad's connectivity "
                      f"{row['kicad_connectivity']}, Connectivity {row['connectivity']}; nets: "
                      + ("; ".join(row["differing_nets"][:12]) or "the totals only")]
        lines += [""]
    else:
        lines += ["None.", ""]
    capped = [row for row in rows if not row.get("error") and row["kicad_list_capped"]]
    lines += ["## 2. CASE-048: KiCad's list is cut off", ""]
    if capped:
        lines += table(["Board", "KiCad's list", "KiCad's connectivity", "Connectivity", "Sum of by_net()"],
                       [[row["label"], row["kicad_list"], row["kicad_connectivity"], row["connectivity"], row["sum_by_net"]]
                        for row in capped]) + [""]
    else:
        lines += ["No measured board was at the cap.", ""]
    data = read_json(DATA / "fills.json")
    lines += ["## 3. CASE-058: what zone fill does to the count", ""]
    if data:
        lines += [f"Built here from {data['board']}: zones of net `{data['net']}` on {data['layer']} in a free place "
                  f"round ({data['place'][0]}, {data['place'][1]}), written into the board file as text; KiCad fills and "
                  "counts, Connectivity counts the filled file.", ""]
        lines += table(["What was added", "KiCad's list", "KiCad's connectivity", "Connectivity",
                        f"Net `{data['net']}`: KiCad / Connectivity", f"Net `{data['other_net']}`: KiCad / Connectivity",
                        "Pieces of the net (components)", "Per net"],
                       [[row["what"], row["kicad_list"], row["kicad_connectivity"], row["connectivity"],
                         f"{row['kicad_net']} / {row['connectivity_net']}", f"{row['kicad_other']} / {row['connectivity_other']}",
                         row["pieces_of_the_net"], "equal" if row["equal_per_net"] else "DIFFERS"] for row in data["rows"]]) + [""]
    else:
        lines += ["Not measured.", ""]
    data = read_json(DATA / "incremental.json")
    lines += ["## 4. Incremental add / remove against a rebuild; time", ""]
    if data:
        lines += ["On each filled board random tracks and vias are taken off one by one (`connectivity.remove(item)`, "
                  "`board.remove(item)`) and laid again in the reverse order (`board.add_track` / `add_via`, "
                  "`connectivity.add(item)`); after every tenth change `by_net()` of the kept object is compared with a "
                  "new `Connectivity(board)`.", ""]
        lines += table(["Board", "Tracks", "Vias", "Changed (tracks + vias)", "Build s (three times)", "Open at the start",
                        "after the removals", "at the end", "End = start", "Comparisons with a new one", "Mismatches",
                        "remove ms mean / max", "add ms mean / max"],
                       [[entry["label"], entry["tracks"], entry["vias"],
                         f"{entry['changed']} ({entry['tracks_changed']} + {entry['vias_changed']})",
                         ", ".join(str(value) for value in entry["build_seconds"]), entry["open_at_start"],
                         entry["open_after_the_removals"], entry["open_at_the_end"], entry["end_equals_start"],
                         entry["comparisons"], len(entry["mismatches"]),
                         f"{entry['remove_ms']['mean']} / {entry['remove_ms']['max']}",
                         f"{entry['add_ms']['mean']} / {entry['add_ms']['max']}"] for entry in data["boards"]]) + [""]
        for entry in data["boards"]:
            for mismatch in entry["mismatches"][:6]:
                lines += [f"- `{entry['label']}` after {mismatch['after']}: kept {mismatch['kept']}, new {mismatch['new']}; "
                          f"nets {', '.join(mismatch['nets'])}"]
        if any(entry["mismatches"] for entry in data["boards"]):
            lines += [""]
    else:
        lines += ["Not measured.", ""]
    measured = {}
    for path in sorted(DATA.glob("*.json")):
        measured.setdefault((read_json(path) or {}).get("connectivity_sha256", "not recorded"), []).append(path.name)
    lines += ["## 5. The order of the answers is the same in every process", ""]
    current = read_json(DATA / "order.json")
    if current:
        lines += ["Not in the accept text of 05:10; measured since BUILDER-B's own finding of 2026-12-01 21:02: the nodes "
                  "were keyed by memory address, so the ORDER of `components(net)` (the pieces and the items in a piece), "
                  "`graph(net)`, `bridges(net)` and of equal-length links in `opens()` was whatever the addresses of a "
                  "process gave - and a router that takes the first of equals could differ between two ways into the "
                  "same code. The check: KiCad fills a board once; the filled file is read in "
                  f"{current['variants']} separate processes, each of which first gives its objects other addresses "
                  "(junk of another size kept alive, another picture built before, another hash seed); every answer is "
                  "hashed as it comes ('orders') and once more sorted ('contents'). One order and one content in all "
                  "processes is what is asked.", ""]
        sets = [current] + [data for data in (read_json(path) for path in sorted(DATA.glob("order_*.json"))) if data]
        body = []
        for data in sets:
            for row in data["boards"]:
                body.append([f"`{data['connectivity_sha256'][:12]}`" + ("" if data is current else f" (an older tree, `{data['engine']}`)"),
                             row["label"], row["processes"], row["nets"][0] if len(row["nets"]) == 1 else row["nets"],
                             row["open"][0] if len(row["open"]) == 1 else row["open"]]
                            + [f"{row[what]['orders']} / {row[what]['contents']}" for what in ("components", "graph", "bridges", "opens")]
                            + ["yes" if row["same_order"] else "NO"])
        lines += table(["connectivity.py", "Board (filled by KiCad)", "Processes", "Nets", "Open connections",
                        "components: orders / contents", "graph: orders / contents", "bridges: orders / contents",
                        "opens: orders / contents", "One order in every process"], body) + [""]
        lines += ["The rows of an older tree show that the check sees the defect it is made for; they are no part of the "
                  "verdict on the file as it is.", ""]
    else:
        lines += ["Not measured.", ""]
    lines += ["## 6. Which file was measured", "",
              f"`pcbx/route/connectivity.py` as it is when this report is written: sha256 `{module_sha256()}`.", ""]
    lines += table(["sha256 at the measurement", "Data files"], [[f"`{name}`", ", ".join(files)] for name, files in measured.items()])
    lines += ["", "## 7. Files", "", "- the measurement: `bench/verify/b307_connectivity.py`",
              "- its data: `results/verify_data/B-307/`", ""]
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"written: {EVIDENCE.relative_to(ROOT).as_posix()} ({len(lines)} lines)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("boards")
    p.add_argument("--only", help="labels or board names, comma separated (the other rows of the data file are kept)")
    p.add_argument("--no-extra", dest="no_extra", action="store_true")
    sub.add_parser("incremental")
    sub.add_parser("fills")
    p = sub.add_parser("order")
    p.add_argument("--variants", type=int, default=6)
    p.add_argument("--engine", default="", help="a folder with another pcbx/ to import (default: the working tree)")
    p = sub.add_parser("report")
    p.add_argument("--verdict", default="not decided")
    p.add_argument("--summary", default="")
    args = parser.parse_args(argv)
    if args.command == "boards":
        only = [name.strip() for name in args.only.split(",") if name.strip()] if args.only else None
        return boards(only, not args.no_extra)
    if args.command == "incremental":
        return incremental()
    if args.command == "fills":
        return fills()
    if args.command == "order":
        return order(args.variants, args.engine)
    return report(args.verdict, args.summary)


if __name__ == "__main__":
    sys.exit(main())
