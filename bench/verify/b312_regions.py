"""
bench/verify/b312_regions.py - verification of B-312 (BUILDER-B: the adoption gate of the external routers after
the owner's decision N-023: a via of another net may pass a supply REGION when the region stays one piece, keeps
its pads and vias and its narrowest part still carries its net's current) by CHECKER-B.

My own measurement; nothing of the BUILDER's tests or fixtures is used. The gate is asked the way every backend
asks it (`pcbx.route.backends._adopt.salvage`, through the `Case` of my verification of B-308) about copper that I
draw myself, and KiCad measures the same two boards.

    python bench/verify/b312_regions.py necks     THE REGION RULE on a fixture of my own. synth_g4_6layer.route with
                                                  the +3V3 zone of In2.Cu redrawn as a dumbbell - two blobs joined by
                                                  a corridor whose width I choose - and a current of my own for the
                                                  net (3.0 A in <stem>.pcbx.yaml, so that the IPC-2152 width is a
                                                  width one can draw: about 1 mm). A via of +3V3 from the regulator
                                                  into one blob, one from the output capacitor into the other: the
                                                  corridor is their only way. Then a through via of ANOTHER net at
                                                  the corridor: (0) corridor wide - adopted; (1) the way left beside
                                                  the via 0.2 mm above the width - adopted; (2) 0.2 mm below - only
                                                  that via comes off; (1b), (2b) the same 0.05 mm above and below;
                                                  (3) the via closes the corridor - two pieces,
                                                  only that via comes off; (4) the designer's corridor too narrow and
                                                  the via 0.6 mm away from it - adopted (inherited); (5) the same
                                                  corridor and the via bites 0.2 mm into it - that via comes off;
                                                  (6) a track of another net on In2.Cu in the region - a break.
                                                  The width is my own: bench/reference_calc.py with the inputs of the
                                                  net's row of the phase 1 data and the current I gave.
    python bench/verify/b312_regions.py pad       a REGION that holds a pad: synth_led_6layer.route, the +9V zone drawn
                                                  over 0.70 of the board; eight vias of another net ring its only pad
    python bench/verify/b312_regions.py planes    PLANE as B-308: the scenarios `planes`, `pieces` and `ladder` of
                                                  bench/verify/b308_gate.py again on this gate (their data goes to
                                                  results/verify_data/B-312/b308_again/, not over B-308's).
    python bench/verify/b312_regions.py boards    the accept text's two boards with one backend: the raw boards that
                                                  freerouting returned in my run external_k300_v2 for h743_fc.route and
                                                  public_motormonster.route through `adopt_raw` of this gate - vias
                                                  adopted / taken off, nets stripped, open connections by KiCad -
                                                  beside the same two calls under the gates before.
    python bench/verify/b312_regions.py report --verdict pass|fail --summary "..." [--history "..."]

Data: results/verify_data/B-312/*.json; scratch: tmp/checker-b/verify_b312/. KiCad runs in every command but
`report`; one process at a time.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for folder in (str(ROOT), str(HERE), str(ROOT / "bench")):
    if folder not in sys.path:
        sys.path.insert(0, folder)

from shapely.geometry import LineString, Point, box               # noqa: E402

import b306_exact as shared                                       # noqa: E402
import b308_gate as base                                          # noqa: E402
import reference_calc                                             # noqa: E402
from pcbx.board import Board                                      # noqa: E402
from pcbx.route.backends import _adopt                            # noqa: E402

DATA = ROOT / "results" / "verify_data" / "B-312"
SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b312"
EVIDENCE = ROOT / "results" / "verify" / "B-312.md"
BACKENDS = ROOT / "pcbx" / "route" / "backends"
UNDER_TEST = ("_adopt.py", "_necks.py", "_thermals.py", "_common.py")
PHASE1 = ROOT / "results" / "phase1_rules_data.json"

NAME, NET, LAYER = "synth_g4_6layer", "+3V3", "In2.Cu"
USER_AMPS = 3.0                                    # my own current for the net of the fixture (<stem>.pcbx.yaml)
A_BOX = (108.0, 84.0, 121.0, 99.0)                 # x0, y0, x1, y1: the blob round the regulator's output pad
B_BOX = (124.0, 94.0, 131.0, 108.0)                # the blob round the output capacitor
STUBS = {"A": ("U1.2", (0.0, -3.0)), "B": ("C2.1", (0.0, 3.0)), "V": ("U1.3", (0.0, 3.5))}
#        own net into blob A,         own net into blob B,       ANOTHER net at the corridor
MARGIN = 0.2                                       # mm above / below the width that the two deciding fixtures stand
CLOSE = 0.05                                       # ... and a second pair, 5 % of the width away from it
WAY_STEP = 0.01                                    # mm between the lines on which the way through the corridor is measured


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


MEASURED = {name: sha256(BACKENDS / name) for name in UNDER_TEST}        # the files this process imported


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    temporary.replace(path)


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def name_of(pad) -> str:
    return f"{pad.fp.ref if hasattr(pad.fp, 'ref') else pad.fp}.{pad.number}"


# --------------------------------------------------------------------------------------------- my own width
def reference_width(amps: float) -> dict:
    """The IPC-2152 width of the net on the region's layer for `amps`, from the frozen bench/reference_calc.py with
    the inputs (copper, board, plane) of the net's row in the phase 1 data (K-102; they are facts of the board)."""
    data = read_json(PHASE1) or {}
    entry = next(item for item in data["boards"] if item.get("board") == NAME)
    row = next(row for row in entry["widths"] if row.get("net") == NET and row.get("layer") == LAYER)
    given = dict(row["inputs"])
    found = reference_calc.ipc2152_width_mm(float(amps), float(given["dt_k"]), float(given["t_cu_um"]),
                                            float(given["board_mm"]), given.get("plane_area_in2"),
                                            given.get("plane_dist_mm"), given.get("mode") or "revised")
    return {"amps": amps, "inputs": given, "width_mm": round(found["width_mm"], 4), "dt_eff_k": round(found["dt_eff_k"], 3),
            "phase1_width_at_its_current_mm": row.get("reference", {}).get("width_mm"), "phase1_amps": row.get("amps")}


# --------------------------------------------------------------------------------------------- the fixture
def dumbbell(low: float, high: float) -> List[Tuple[float, float]]:
    """The outline: blob A, the corridor between y = low and y = high, blob B. One closed polygon."""
    ax0, ay0, ax1, ay1 = A_BOX
    bx0, by0, bx1, by1 = B_BOX
    if not (by0 <= low < high <= ay1):
        raise ValueError(f"the corridor {low} .. {high} does not lie in the height both blobs share ({by0} .. {ay1})")
    return [(ax0, ay0), (ax1, ay0), (ax1, low), (bx0, low), (bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1),
            (bx0, high), (ax1, high), (ax1, ay1), (ax0, ay1)]


def redraw(text: str, points: List[Tuple[float, float]]) -> str:
    """The board text with the drawn outline of the zone NET on LAYER replaced by a polygon of mine (as
    b308_gate.redraw_zone does it with a rectangle)."""
    import re
    start = text.index(f'(net_name "{NET}")\n\t\t(layer "{LAYER}")')
    end = text.index("\n\t(zone", start) if "\n\t(zone" in text[start:] else len(text)
    block = text[start:end]
    if "(filled_polygon" in block:
        raise ValueError("the zone carries a stored fill")
    drawn = " ".join(f"(xy {x} {y})" for x, y in points) + "\n\t\t\t"
    outline = re.compile(r"(\(polygon\s*\(pts\s*)((?:\(xy\s+[-0-9.]+\s+[-0-9.]+\)\s*)+)(\))")
    redrawn, count = outline.subn(lambda found: found.group(1) + drawn + found.group(3), block, count=1)
    if count != 1:
        raise ValueError("no outline found in the zone")
    return text[:start] + redrawn + text[end:]


class Fixture(base.Case):
    """synth_g4_6layer.route with the +3V3 zone drawn as a dumbbell and 3.0 A given for the net by the user file."""

    def __init__(self, label: str, low: float, high: float):
        self.low, self.high = round(low, 4), round(high, 4)
        self.strip = box(A_BOX[2], self.low - 1.0, B_BOX[0], self.high + 1.0)
        home = base.SCRATCH / label

        def edit(text: str) -> str:
            # the user's own current for the net: <stem>.pcbx.yaml beside the project (pcbx/rules/currents.py)
            (home / "before" / f"{NAME}.pcbx.yaml").write_text(f'currents:\n  "{NET}": {USER_AMPS}\n', encoding="utf-8",
                                                               newline="\n")
            return redraw(text, dumbbell(self.low, self.high))

        super().__init__(NAME, edit=edit, label=label)

    def stub_of(self, key: str) -> dict:
        """The track from the pad of STUBS[key] to a through via at the given offset; `problems`: what Exact says."""
        pad_name, (dx, dy) = STUBS[key]
        pad = next(pad for pad in self.board.pads() if name_of(pad) == pad_name)
        limits = self.rules.for_net(pad.net)
        size, drill = float(limits.via_diameter), float(limits.via_drill)
        width = round(min(float(limits.track_width), min(pad.w, pad.h)), 4)
        start = (round(pad.pos[0], 4), round(pad.pos[1], 4))
        end = (round(start[0] + dx, 4), round(start[1] + dy, 4))
        track = {"kind": "track", "net": pad.net, "layer": self.top, "start": start, "end": end, "width": width}
        via = {"kind": "via", "net": pad.net, "at": end, "size": size, "drill": drill, "layers": (self.top, self.bottom)}
        problems = [str(problem)[:140] for problem in self.exact.check([track, via])]
        track["uuid"], via["uuid"] = shared.new_id(self.rng), shared.new_id(self.rng)
        return {"track": track, "via": via, "pad": pad_name, "net": pad.net, "problems": problems, "key": key}

    def region(self, filled_path: Path) -> dict:
        """The region on a filled board, measured by me: pieces, area, and the widest way through the corridor at
        its narrowest place - on every vertical line through the corridor the longest run of copper, and of these
        the shortest (0 where a line meets no copper: the corridor is closed there)."""
        board = Board.load(Path(filled_path))
        zone = next(zone for zone in board.zones if zone.net == NET and LAYER in zone.layers and not zone.is_rule_area)
        fill = zone.fill(LAYER)
        if fill is None or fill.is_empty:
            return {"pieces": 0, "area_mm2": 0.0, "way_mm": 0.0}
        inside = fill.intersection(self.strip)
        x0, y0, x1, y1 = self.strip.bounds
        narrowest, where = None, None
        steps = int(round((x1 - x0 - 0.1) / WAY_STEP))
        for index in range(steps + 1):
            x = x0 + 0.05 + index * WAY_STEP
            cut = inside.intersection(LineString([(x, y0 - 1.0), (x, y1 + 1.0)]))
            runs = [part.length for part in getattr(cut, "geoms", [cut]) if not part.is_empty and part.length > 0]
            longest = max(runs) if runs else 0.0
            if narrowest is None or longest < narrowest:
                narrowest, where = longest, round(x, 3)
        return {"pieces": zone.pieces(LAYER), "area_mm2": round(fill.area, 3), "way_mm": round(narrowest or 0.0, 4),
                "way_at_x": where}

    def kicad_facts(self, before: Path, after_run: dict, before_run: Optional[dict], work: Path) -> dict:
        facts = super().kicad_facts(before, after_run, before_run, work)
        facts["region_before"] = self.region(Path((before_run or self.before_run)["filled_board"]))
        facts["region_after"] = self.region(Path(after_run["filled_board"]))
        return facts

    def hole(self, filled_path: Path, at: Tuple[float, float]) -> Optional[float]:
        """The height of the hole KiCad's fill leaves round a via at `at` (its antipad), measured on the vertical
        line through its centre. None when the via does not stand in copper of the region."""
        board = Board.load(Path(filled_path))
        zone = next(zone for zone in board.zones if zone.net == NET and LAYER in zone.layers and not zone.is_rule_area)
        fill = zone.fill(LAYER)
        line = LineString([(at[0], at[1] - 3.0), (at[0], at[1] + 3.0)])
        free = line.difference(fill)
        for part in getattr(free, "geoms", [free]):
            if not part.is_empty and part.distance(Point(at)) < 1e-6:
                ys = [point[1] for point in part.coords]
                return round(max(ys) - min(ys), 4)
        return None


def engine_rules(case: base.Case) -> dict:
    """What the engine's own rules say for the net of the fixture (pcbx.rules.derive on the fixture's project, as
    the gate derives them when the caller hands no rules.json): its current, its width on the region's layer, the
    currents of the two pads my own-net stubs start from. Recorded beside my own width; not the source of it."""
    try:
        from pcbx import classify, rules as rules_module
        from pcbx.rules import currents as currents_module
        classes = classify.classify_nets(case.project)
        currents = currents_module.estimate(case.project, classes)
        derived = rules_module.derive(case.project, classes, currents, plan=case.plan)
        entry = (currents.get("nets") or {}).get(NET) or {}
        return {"amps": entry.get("amps"), "basis": entry.get("basis"), "source": str(entry.get("source"))[:120],
                "width_mm": round(float(rules_module.width_for(derived, NET, LAYER)), 4),
                "pad_amps": {STUBS[key][0]: rules_module.pad_amps(derived, NET, STUBS[key][0]) for key in ("A", "B")}}
    except Exception as error:                              # recorded, never a reason to stop the measurement
        return {"error": f"{type(error).__name__}: {str(error)[:300]}"}


def all_notes(case: base.Case, new: List[dict], protected=()) -> dict:
    """What the gate's verdict says in full about a candidate (the row of Case.judge keeps four notes of 200
    characters): every note and every break, asked once more of `judge` alone."""
    work = case.home / "notes"
    candidate = work / "candidate" / case.before.name
    shared.board_with(case.before, candidate, new)
    items = {"tracks": [item["uuid"] for item in new if item["kind"] == "track"],
             "vias": [item["uuid"] for item in new if item["kind"] == "via"]}
    state = _adopt.before_state(case.before, work / "gate")
    verdict = _adopt.judge(case.before, candidate, protected=list(protected), new_items=items, layer_plan=case.plan,
                           work=work / "judge", before=state)
    found = {"ok": bool(verdict.get("ok")), "notes": [str(note) for note in verdict.get("notes") or []],
             "breaks": [{"rule": entry.get("rule"), "check": entry.get("check"), "detail": str(entry.get("detail"))[:600]}
                        for entry in verdict.get("breaks") or []]}
    shutil.rmtree(work, ignore_errors=True)
    return found


def kept_of(row: dict, stubs: Dict[str, dict], new: List[dict]) -> Dict[str, str]:
    """Which of my stubs the gate kept: per key 'kept', 'taken off' or 'partly' - from the board the gate adopted
    where it kept a part, else from its counts."""
    if row.get("error"):
        return {}
    if row.get("all_kept"):
        return {key: "kept" for key in stubs}
    if not row.get("ok") or not (row["kept"]["tracks"] or row["kept"]["vias"]):
        return {key: "taken off" for key in stubs}
    return dict(row.get("kept_by_stub") or {})


def judge_stubs(case: Fixture, title: str, expect: str, stubs: Dict[str, dict], extra: Optional[List[dict]] = None) -> dict:
    """Ask the gate about my stubs (and `extra` copper), and say per stub what became of it. The gate is asked a
    second time for what it kept, per stub, with `salvage` on the same candidate: its `new_items` names the uuids."""
    new = [item for stub in stubs.values() for item in base.short(stub)] + list(extra or [])
    row = case.judge(title, expect, new, adopted=True)
    row["stubs"] = {key: {"pad": stub["pad"], "net": stub["net"], "via_at": stub["via"]["at"],
                          "via_size": stub["via"]["size"], "track_width": stub["track"]["width"],
                          "exact": stub["problems"]} for key, stub in stubs.items()}
    row["corridor"] = {"low": case.low, "high": case.high, "width_drawn_mm": round(case.high - case.low, 4)}
    if not row.get("error") and row.get("ok") and not row.get("all_kept"):
        # which uuids are left: the gate once more on the same candidate (its answer names them)
        work = case.home / "kept"
        candidate = work / "candidate" / case.before.name
        shared.board_with(case.before, candidate, new)
        items = {"tracks": [item["uuid"] for item in new if item["kind"] == "track"],
                 "vias": [item["uuid"] for item in new if item["kind"] == "via"]}
        state = _adopt.before_state(case.before, work / "gate")
        saved = _adopt.salvage(case.before, candidate, items, [], case.plan, work=work / "gate", before=state)
        left = set((saved.get("new_items") or {}).get("tracks", ())) | set((saved.get("new_items") or {}).get("vias", ()))
        by_stub = {}
        for key, stub in stubs.items():
            mine = {stub["track"]["uuid"], stub["via"]["uuid"]}
            by_stub[key] = "kept" if mine <= left else ("taken off" if not (mine & left) else "partly")
        row["kept_by_stub"] = by_stub
        row["extra_kept"] = [item["uuid"] in left for item in extra or []]
        shutil.rmtree(work, ignore_errors=True)
    row["became"] = kept_of(row, stubs, new)
    return row


# --------------------------------------------------------------------------------------------- necks
def necks() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    kept_scratch = base.SCRATCH
    base.SCRATCH = SCRATCH / "necks"                      # the fixtures of this command lie in my own scratch folder
    try:
        return _necks_measured()
    finally:
        base.SCRATCH = kept_scratch


def _necks_measured() -> int:
    reference = reference_width(USER_AMPS)
    need = reference["width_mm"]
    out = {"made": now(), "under_test_sha256": MEASURED, "board": NAME, "zone": f"{NET} on {LAYER}",
           "user_amps": USER_AMPS, "reference": reference, "blobs": {"A": A_BOX, "B": B_BOX}, "stubs": STUBS,
           "margin_mm": MARGIN, "rows": []}
    print(f"{NAME}: {NET} on {LAYER} as a dumbbell; {USER_AMPS} A given by the user file; my IPC-2152 width "
          f"{need} mm (bench/reference_calc.py, inputs {reference['inputs']})", flush=True)

    # (0) the corridor wide: what the engine's rules say for the net, how large the antipad of the foreign via is
    by0, ay1 = B_BOX[1], A_BOX[3]
    case = Fixture("necks_0_wide", by0 + 0.5, ay1 - 0.1)
    limits = case.rules.for_net(NET)
    out["project_rules"] = {"netclass_track_width_mm": float(limits.track_width), "via_diameter": float(limits.via_diameter),
                            "via_drill": float(limits.via_drill)}
    out["engine_rules"] = engine_rules(case)
    zones = [{key: value for key, value in zone.items() if key != "fill"} for zone in case.supply_zones()
             if zone["net"] == NET and zone["layer"] == LAYER]
    out["fixture"] = {"roles": case.roles(), "zone": zones, "region_before": case.region(Path(case.before_run["filled_board"])),
                      "errors_before": case.before_run["errors_by_type"]}
    stubs = {key: case.stub_of(key) for key in STUBS}
    out["stub_problems"] = {key: stub["problems"] for key, stub in stubs.items()}
    via_at = stubs["V"]["via"]["at"]
    print(f"  the fixture: roles {case.roles()}; region before {out['fixture']['region_before']}; the engine's rules "
          f"for {NET}: {out['engine_rules']}; stubs: " + "; ".join(f"{key} {stub['pad']} ({stub['net']}) via at {stub['via']['at']} "
                                                         f"exact {stub['problems'] or 'clean'}" for key, stub in stubs.items()),
          flush=True)
    # the antipad of the foreign via in this zone, from KiCad's own fill of a board that has the three stubs
    probe = case.home / "probe" / case.before.name
    shared.board_with(case.before, probe, [item for stub in stubs.values() for item in base.short(stub)])
    probe_run = base.drc.run(probe, parity=False, refill=True, work_dir=case.home / "probe_drc")
    antipad = case.hole(Path(probe_run["filled_board"]), via_at)
    out["antipad_mm"] = antipad
    print(f"  the hole KiCad leaves round the via of {stubs['V']['net']} at {via_at}: {antipad} mm", flush=True)
    if antipad is None:
        out["error"] = "the foreign via does not stand in copper of the region on the wide fixture"
        write_json(DATA / "necks.json", out)
        return 1
    notes = all_notes(case, [item for stub in stubs.values() for item in base.short(stub)])
    out["notes_wide"] = notes
    out["rows"].append(judge_stubs(case, f"(0) corridor {case.high - case.low:.2f} mm wide, the via of "
                                   f"{stubs['V']['net']} in it: ways of {via_at[1] - antipad / 2 - case.low:.2f} and "
                                   f"{case.high - via_at[1] - antipad / 2:.2f} mm stay", "adopted", stubs))
    # a track of another net on the region's layer, from the foreign via into blob B
    limits_v = case.rules.for_net(stubs["V"]["net"])
    inner = {"kind": "track", "net": stubs["V"]["net"], "layer": LAYER, "start": via_at,
             "end": (round(B_BOX[0] + 2.0, 4), via_at[1]), "width": float(limits_v.track_width),
             "uuid": shared.new_id(case.rng)}
    out["rows"].append(judge_stubs(case, f"(6) the same, and a track of {stubs['V']['net']} on {LAYER} from that via "
                                   f"{inner['end'][0] - via_at[0]:.1f} mm into blob B",
                                   "a break as before: the track comes off with the piece of copper it belongs to (V); "
                                   "A and B stay", stubs, extra=[inner]))
    shutil.rmtree(case.home, ignore_errors=True)

    half = antipad / 2.0
    top = round(via_at[1] - half + 0.1, 4)                 # the antipad reaches 0.1 mm over the upper edge: no way above
    plans = [
        ("necks_1_enough", top, via_at[1] + half + need + MARGIN,
         f"(1) one way beside the via, {need + MARGIN:.2f} mm = my width + {MARGIN} mm", "adopted"),
        ("necks_2_narrow", top, via_at[1] + half + need - MARGIN,
         f"(2) one way beside the via, {need - MARGIN:.2f} mm = my width - {MARGIN} mm", "only the foreign via comes off"),
        ("necks_1b_just_enough", top, via_at[1] + half + need + CLOSE,
         f"(1b) one way beside the via, {need + CLOSE:.2f} mm = my width + {CLOSE} mm", "adopted"),
        ("necks_2b_just_narrow", top, via_at[1] + half + need - CLOSE,
         f"(2b) one way beside the via, {need - CLOSE:.2f} mm = my width - {CLOSE} mm", "only the foreign via comes off"),
        ("necks_3_closed", top, via_at[1] + half - 0.1,
         "(3) the via closes the corridor: the region is in two pieces, each with a via of its net",
         "only the foreign via comes off"),
        ("necks_4_inherited", via_at[1] + half + 0.6, via_at[1] + half + 0.6 + need - 0.25,
         f"(4) the corridor itself is {need - 0.25:.2f} mm wide (my width - 0.25 mm) and the via stands 0.6 mm from it",
         "adopted: the neck is the designer's, reported"),
        ("necks_5_bitten", via_at[1] + half - 0.2, via_at[1] + half - 0.2 + need - 0.25,
         f"(5) the same {need - 0.25:.2f} mm corridor and the via's antipad reaches 0.2 mm into it",
         "only the foreign via comes off"),
    ]
    for label, low, high, title, expect in plans:
        case = Fixture(label, low, high)
        stubs = {key: case.stub_of(key) for key in STUBS}
        row = judge_stubs(case, title, expect, stubs)
        row["fixture_region_before"] = case.region(Path(case.before_run["filled_board"]))
        if label in ("necks_2_narrow", "necks_4_inherited"):
            row["full_verdict"] = all_notes(case, [item for stub in stubs.values() for item in base.short(stub)])
        out["rows"].append(row)
        write_json(DATA / "necks.json", out)
        shutil.rmtree(case.home, ignore_errors=True)
    write_json(DATA / "necks.json", out)
    for row in out["rows"]:
        kicad = row.get("kicad") or {}
        print(f"  {row['title'][:92]:92s} -> gate {'passes' if row.get('ok') else 'fails'}, became {row.get('became')}; "
              f"my way {((kicad.get('region_after') or {}).get('way_mm'))} mm, pieces "
              f"{(kicad.get('region_after') or {}).get('pieces')}", flush=True)
    return 0


# --------------------------------------------------------------------------------------------- a region's pad
PAD_BOARD, PAD_NET, PAD_LAYER, PAD_SHARE = "synth_led_6layer", "+9V", "In2.Cu", 0.70


def pad() -> int:
    """REGION, 'pads and vias as before': synth_led_6layer.route with the +9V zone of In2.Cu redrawn as a rectangle
    over 0.70 of the board outline - a region (my fixture of the ladder of B-308) that holds ONE pad, the drilled pad
    of the connector. Eight through vias of another net round that pad, joined on the top layer and to a drilled pad
    of their own net (nothing dangles); their antipads are a closed ring: the region no longer holds its pad."""
    import math
    DATA.mkdir(parents=True, exist_ok=True)
    kept_scratch = base.SCRATCH
    base.SCRATCH = SCRATCH / "pad"
    out = {"made": now(), "under_test_sha256": MEASURED, "board": PAD_BOARD, "zone": f"{PAD_NET} on {PAD_LAYER}", "rows": []}
    try:
        plain = Board.load(shared.route_input(PAD_BOARD))
        drawn = next(zone for zone in plain.copper_zones if zone.net == PAD_NET and PAD_LAYER in zone.layers)
        x1, y1, x2, y2 = drawn.outline.bounds
        right = round(x1 + PAD_SHARE * plain.outline.area / (y2 - y1), 4)
        rectangle = (round(x1, 4), round(y1, 4), right, round(y2, 4))
        case = base.Case(PAD_BOARD, edit=lambda text: base.redraw_zone(text, PAD_NET, PAD_LAYER, rectangle), label="region_pad")
        cover = (rectangle[2] - rectangle[0]) * (rectangle[3] - rectangle[1]) / plain.outline.area
        drilled = next(pad for pad in case.board.pads() if pad.net == PAD_NET and not pad.smd)
        zone = next(zone for zone in case.filled.zones if zone.net == PAD_NET and PAD_LAYER in zone.layers)
        fill = zone.fill(PAD_LAYER)
        out.update({"box": rectangle, "cover": round(cover, 4), "kind": "plane" if cover >= base.BOARD_WIDE else "region",
                    "pad": name_of(drilled), "pad_at": tuple(round(value, 3) for value in drilled.pos),
                    "pad_in_the_fill_of_the_input": bool(fill.buffer(0.05).intersects(drilled.polygon(PAD_LAYER))),
                    "pieces_before": zone.pieces(PAD_LAYER), "roles": case.roles()})
        partner = min((other for other in case.board.pads() if not other.smd and other.net and other.net != PAD_NET),
                      key=lambda other: math.hypot(other.pos[0] - drilled.pos[0], other.pos[1] - drilled.pos[1]))
        limits = case.rules.for_net(partner.net)
        size, drill, width = float(limits.via_diameter), float(limits.via_drill), float(limits.track_width)
        towards = math.degrees(math.atan2(partner.pos[1] - drilled.pos[1], partner.pos[0] - drilled.pos[0]))
        radius = max(drilled.w, drilled.h) / 2.0
        ring: List[dict] = []
        problems: List[str] = []
        for distance in (radius + 0.25 + size / 2.0, radius + 0.30 + size / 2.0, radius + 0.40 + size / 2.0):
            places = [(round(drilled.pos[0] + distance * math.cos(math.radians(towards + 45 * step)), 4),
                       round(drilled.pos[1] + distance * math.sin(math.radians(towards + 45 * step)), 4)) for step in range(8)]
            ring = [{"kind": "via", "net": partner.net, "at": place, "size": size, "drill": drill,
                     "layers": (case.top, case.bottom)} for place in places]
            ring += [{"kind": "track", "net": partner.net, "layer": case.top, "start": places[step],
                      "end": places[(step + 1) % 8], "width": width} for step in range(8)]
            ring.append({"kind": "track", "net": partner.net, "layer": case.top, "start": places[0],
                         "end": (round(partner.pos[0], 4), round(partner.pos[1], 4)), "width": width})
            problems = [str(problem)[:90] for problem in case.exact.check(ring)[:3]]
            if not problems:
                break
            ring = []
        if not ring:
            out["rows"].append({"title": "eight vias round the drilled pad of the region's net", "error": "no clean ring found: "
                                + "; ".join(problems)})
            write_json(DATA / "pad.json", out)
            return 1
        for item in ring:
            item["uuid"] = shared.new_id(case.rng)
        centre = round(math.hypot(ring[0]["at"][0] - drilled.pos[0], ring[0]["at"][1] - drilled.pos[1]), 3)
        print(f"{PAD_BOARD}: {PAD_NET} on {PAD_LAYER} drawn over {cover:.4f} of the board = {out['kind']}; it holds pad "
              f"{out['pad']} on the input: {out['pad_in_the_fill_of_the_input']}; ring of 8 vias of {partner.net} "
              f"{centre} mm round its centre", flush=True)
        row = case.judge(
            f"REGION {PAD_NET} ({cover:.2f} of the board): eight through vias of {partner.net} {centre} mm round the centre "
            f"of the drilled pad {out['pad']} - the only pad the region holds - joined by tracks on the top layer to the "
            f"drilled pad of {partner.net}", "refused: the region no longer holds its pad (HR-SI-08)", ring, blind=True,
            adopted=True)
        # what KiCad's fill of the candidate says about the pad, measured by me
        work = case.home / "mine"
        candidate = work / "candidate" / case.before.name
        shared.board_with(case.before, candidate, ring)
        run = base.drc.run(candidate, parity=False, refill=True, work_dir=work / "drc")
        after = Board.load(Path(run["filled_board"]))
        zone_after = next(zone for zone in after.zones if zone.net == PAD_NET and PAD_LAYER in zone.layers)
        fill_after = zone_after.fill(PAD_LAYER)
        shape = next(pad for pad in after.pads() if name_of(pad) == out["pad"]).polygon(PAD_LAYER)
        parts = list(getattr(fill_after, "geoms", [fill_after])) if fill_after is not None and not fill_after.is_empty else []
        touching = [part for part in parts if part.buffer(0.05).intersects(shape)]
        row["mine"] = {"pieces_after": zone_after.pieces(PAD_LAYER), "polygons_after": len(parts),
                       "polygons_that_touch_the_pad": len(touching),
                       "area_of_the_polygon_at_the_pad_mm2": round(sum(part.area for part in touching), 3),
                       "area_of_the_fill_mm2": round(sum(part.area for part in parts), 3)}
        out["rows"].append(row)
        write_json(DATA / "pad.json", out)
        print(f"  gate {'passes' if row.get('ok') else 'fails'}, kept {row.get('kept')} of {row.get('laid')}; mine: {row['mine']}",
              flush=True)
        shutil.rmtree(case.home, ignore_errors=True)
        return 0
    finally:
        base.SCRATCH = kept_scratch


# --------------------------------------------------------------------------------------------- PLANE as B-308
def planes() -> int:
    """The plane scenarios of my verification of B-308 on the gate as it is now; their data beside B-312's."""
    target = DATA / "b308_again"
    target.mkdir(parents=True, exist_ok=True)
    kept_data, kept_scratch = base.DATA, base.SCRATCH
    base.DATA, base.SCRATCH = target, SCRATCH / "b308_again"
    code = 0
    try:
        for name in ("planes", "pieces", "ladder"):
            print(f"== b308_gate.{name}() on _adopt.py {MEASURED['_adopt.py'][:8]}", flush=True)
            code = getattr(base, name)() or code
            data = read_json(target / f"{name}.json") or {}
            data["under_test_sha256_b312"] = MEASURED
            write_json(target / f"{name}.json", data)
    finally:
        base.DATA, base.SCRATCH = kept_data, kept_scratch
    return code


# --------------------------------------------------------------------------------------------- the two boards
K300_FIRST = ROOT / "results" / "runs" / "external_k300_v2"
K300_LATER = ROOT / "results" / "runs" / "external_k300_owner"
BOARD_ROWS = ("h743_fc.route", "public_motormonster.route")


def copper_ids(board_path: Path) -> Dict[str, set]:
    board = Board.load(Path(board_path))
    return {"tracks": {track.uuid for track in board.tracks}, "vias": {via.uuid for via in board.vias}}


def stored(run_dir: Path, backend: str, row_id: str) -> dict:
    """What a K-300 run folder has for one call: the gate's own numbers and the judged score."""
    folder = run_dir / backend / row_id
    record = read_json(folder / "row.json") or {}
    result = record.get("result") or {}
    adoption = result.get("adoption") if isinstance(result.get("adoption"), dict) else {}
    score = read_json(folder / "score.json") or {}
    return {"run": run_dir.name, "found": bool(record), "new_tracks": result.get("new_tracks"), "new_vias": result.get("new_vias"),
            "routed_nets": result.get("routed_nets"), "stripped_nets": result.get("stripped_nets"),
            "stripped_items": adoption.get("stripped_items"), "rounds": adoption.get("rounds"), "opens": adoption.get("opens"),
            "first_breaks": [str(text)[:200] for text in (adoption.get("first_breaks") or [])][:3],
            "seconds_gate": record.get("seconds_gate"), "unconnected_scored": score.get("unconnected"),
            "routed_pct": score.get("routed_pct"), "drc_errors": score.get("drc_errors"), "vias_scored": score.get("vias"),
            "notes": [str(note)[:400] for note in (result.get("notes") or [])][:6]}


def boards(backend: str, limit: float) -> int:
    from pcbx import classify, layerplan
    from pcbx.checker import drc
    from pcbx.checker.batch import opens
    from pcbx.project import Project
    DATA.mkdir(parents=True, exist_ok=True)
    out = read_json(DATA / "boards.json", {}) or {}
    out.update({"made": now(), "under_test_sha256": MEASURED, "backend": backend, "gate_limit_s": limit})
    calls = {call["row"]: call for call in out.get("calls", [])}
    manifest = {row["id"]: row for row in json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]}
    for row_id in BOARD_ROWS:
        row = manifest[row_id]
        raw_kept = K300_FIRST / backend / row_id / "raw" / Path(row["input"]).name
        work = SCRATCH / "boards" / row_id
        shutil.rmtree(work, ignore_errors=True)
        source = ROOT / row["input"]
        board = work / "in" / source.name
        shared.board_with(source, board, [])                      # the input and its project files, untouched copy
        raw = work / "raw" / source.name
        raw.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(raw_kept, raw)
        out_path = work / "out" / source.name
        project = Project.open(board)
        plan = layerplan.plan(project, classify.classify_nets(project))
        started = time.time()
        error = None
        try:
            result = _adopt.adopt_raw(board, raw, out_path, None, [], {}, plan, limit, str(work / "gate.log"))
        except Exception as problem:                               # the gate itself failing is a finding
            result, error = {}, f"{type(problem).__name__}: {str(problem)[:300]}"
        seconds = round(time.time() - started, 1)
        adoption = result.get("adoption") if isinstance(result.get("adoption"), dict) else {}
        before_ids, raw_ids = copper_ids(board), copper_ids(raw)
        after_ids = copper_ids(out_path) if out_path.is_file() else before_ids
        mine = {"raw_new_tracks": len(raw_ids["tracks"] - before_ids["tracks"]), "raw_new_vias": len(raw_ids["vias"] - before_ids["vias"]),
                "adopted_new_tracks": len(after_ids["tracks"] - before_ids["tracks"]),
                "adopted_new_vias": len(after_ids["vias"] - before_ids["vias"])}
        mine["vias_taken_off"] = mine["raw_new_vias"] - mine["adopted_new_vias"]
        mine["tracks_taken_off"] = mine["raw_new_tracks"] - mine["adopted_new_tracks"]
        kicad = {}
        for label, path in (("input", board), ("adopted", out_path if out_path.is_file() else board)):
            # the adopted board is judged under the project of the INPUT (INTERFACES 5.6; bench/score.py does the same)
            run = drc.run(path, parity=False, refill=True, work_dir=work / f"drc_{label}",
                          context_of=None if path == board else board)
            kicad[label] = {"errors_by_type": run["errors_by_type"], "unconnected_listed": run.get("unconnected"),
                            "open": opens.kicad_open_count(Path(run["filled_board"]), fill=False)["open"]}
        calls[row_id] = {
            "row": row_id, "made": now(), "raw_sha256": sha256(raw_kept)[:16], "error": error, "seconds": seconds,
            "gate": {"ok": result.get("ok"), "new_tracks": result.get("new_tracks"), "new_vias": result.get("new_vias"),
                     "stripped_nets": result.get("stripped_nets"), "stripped_items": adoption.get("stripped_items"),
                     "rounds": adoption.get("rounds"), "opens": adoption.get("opens"),
                     "first_breaks": [str(text)[:300] for text in (adoption.get("first_breaks") or [])][:4],
                     "notes": [str(note)[:700] for note in (result.get("notes") or [])]},
            "mine": mine, "kicad": kicad,
            "gates_before": [stored(K300_FIRST, backend, row_id), stored(K300_LATER, backend, row_id)]}
        print(f"{row_id}: gate {seconds} s, ok {result.get('ok')}; raw {mine['raw_new_vias']} vias / {mine['raw_new_tracks']} "
              f"tracks, adopted {mine['adopted_new_vias']} / {mine['adopted_new_tracks']}; stripped nets "
              f"{len(result.get('stripped_nets') or []) if isinstance(result.get('stripped_nets'), list) else result.get('stripped_nets')}; "
              f"KiCad's DRC lists {kicad['input']['unconnected_listed']} -> {kicad['adopted']['unconnected_listed']} unconnected "
              f"items, its connectivity counts {kicad['input']['open']} -> {kicad['adopted']['open']} open"
              + (f"; ERROR {error}" if error else ""),
              flush=True)
        out["calls"] = list(calls.values())
        write_json(DATA / "boards.json", out)
        shutil.rmtree(work, ignore_errors=True)
    return 0


# --------------------------------------------------------------------------------------------- the evidence file
def table(header: List[str], rows: List[List[object]]) -> List[str]:
    return base.table(header, rows)


def report(verdict: str, summary: str, history: str = "") -> int:
    neck = read_json(DATA / "necks.json")
    again = {name: read_json(DATA / "b308_again" / f"{name}.json") for name in ("planes", "pieces", "ladder")}
    first = {name: read_json(base.DATA / f"{name}.json") for name in ("planes", "pieces", "ladder")}
    two = read_json(DATA / "boards.json")
    lines = ["# B-312 - the adoption gate after the owner's decision N-023: verification by CHECKER-B (own measurement)", ""]
    if history:
        lines += [f"**History.** {history}", ""]
    lines += [f"Written {now()} by `python bench/verify/b312_regions.py report`. Task B-312 (BUILDER-B: "
              "`pcbx/route/backends/_adopt.py`, `_necks.py`); verified by CHECKER-B (owner's instruction of 2026-12-01 "
              "09:58).", "",
              "**How it was measured.** Nothing of the BUILDER's tests or fixtures was used. The gate is asked as every "
              "backend asks it (`_adopt.salvage`, and `_adopt.adopt_raw` for the two boards) about copper I drew "
              "myself on fixtures of my own, and KiCad 9 measures the same boards (zones filled, DRC under the "
              "project of the input). The width a neck has to have is my own number: the frozen "
              "`bench/reference_calc.py` with the inputs of the net's row in the phase 1 data.", "",
              f"**Verdict: {verdict.upper()}** - {summary}", ""]
    lines += ["## 1. The region rule on a fixture of my own (accept points: pieces, pads and vias; the neck; the "
              "culprits; a track of another net)", ""]
    if neck:
        reference = neck["reference"]
        lines += [f"`{neck['board']}.route`, the zone {neck['zone']} redrawn as a dumbbell: blob A {neck['blobs']['A']} "
                  f"round the regulator's output pad, blob B {neck['blobs']['B']} round the output capacitor, a corridor "
                  f"between x = {neck['blobs']['A'][2]} and x = {neck['blobs']['B'][0]} whose height I choose. The net "
                  f"gets {neck['user_amps']} A from a user file (`<stem>.pcbx.yaml`): my IPC-2152 width for it on "
                  f"{LAYER} is **{reference['width_mm']} mm** (inputs {reference['inputs']}, with my current); the "
                  f"engine's own rules on the fixture say: {neck.get('engine_rules')}. Three stubs, each a "
                  "track on the top layer from a pad to a through via: " + "; ".join(
                      f"{key} from {value[0]} by {tuple(value[1])} mm" for key, value in neck["stubs"].items())
                  + f" - A and B are of {NET} and stand in the two blobs (the corridor is their only way), V is of "
                  f"another net and stands at the corridor. The hole KiCad's fill leaves round V: {neck.get('antipad_mm')} "
                  f"mm. Zone as KiCad fills the fixture: {neck.get('fixture', {}).get('zone')}. Measured {neck['made']}.", ""]
        body = []
        for row in neck["rows"]:
            kicad = row.get("kicad") or {}
            before, after = kicad.get("region_before") or {}, kicad.get("region_after") or {}
            adopted = (row.get("kicad_adopted") or {}).get("region_after") or {}
            body.append([row["title"], row.get("expect"), row.get("error") or ("passes" if row.get("ok") else "fails"),
                         f"{row.get('kept')} of {row.get('laid')}" if not row.get("error") else "-",
                         ", ".join(f"{key} {value}" for key, value in (row.get("became") or {}).items()) or "-",
                         f"{before.get('way_mm', '-')} / {before.get('pieces', '-')}",
                         f"{after.get('way_mm', '-')} / {after.get('pieces', '-')}",
                         f"{adopted.get('way_mm', '-')} / {adopted.get('pieces', '-')}" if adopted else "-",
                         " | ".join("; ".join(entry["breaks"])[:260] for entry in row.get("history") or [] if entry.get("breaks"))
                         or "-"])
        lines += table(["Fixture", "Expected", "Gate", "Items kept", "The stubs", "Input: way mm / pieces (mine)",
                        "Candidate: way mm / pieces (mine)", "What the gate kept: way mm / pieces (mine)",
                        "What the gate said, per round"], body) + [""]
        for label, key in (("The verdict in full on fixture (0), every note", "notes_wide"),):
            notes = neck.get(key) or {}
            lines += [f"{label} (`_adopt.judge`, ok {notes.get('ok')}):", ""] + [f"- {note}" for note in notes.get("notes") or []] + [""]
        for row in neck["rows"]:
            if row.get("full_verdict"):
                lines += [f"The verdict in full on \"{row['title'][:60]}...\" (ok {row['full_verdict'].get('ok')}):", ""]
                lines += [f"- BREAK {entry['rule']} {entry['check']}: {entry['detail']}" for entry in row["full_verdict"]["breaks"]]
                lines += [f"- note: {note}" for note in row["full_verdict"]["notes"]] + [""]
    else:
        lines += ["Not measured.", ""]
    held = read_json(DATA / "pad.json")
    lines += ["### A region that holds a pad (pads and vias as before)", ""]
    if held and held.get("rows"):
        lines += [f"`{held['board']}.route`, the zone {held['zone']} redrawn as a rectangle {held['box']} over "
                  f"{held['cover']} of the board outline: a {held['kind']} (my fixture of the ladder of B-308). On the "
                  f"input its fill holds the drilled pad {held['pad']} at {held['pad_at']} "
                  f"({'yes' if held['pad_in_the_fill_of_the_input'] else 'NO'}; {held['pieces_before']} piece). Measured "
                  f"{held['made']}.", ""]
        body = []
        for row in held["rows"]:
            mine = row.get("mine") or {}
            body.append([row["title"], row.get("expect"), row.get("error") or ("passes" if row.get("ok") else "fails"),
                         f"{row.get('kept')} of {row.get('laid')}" if not row.get("error") else "-",
                         " | ".join("; ".join(entry["breaks"])[:300] for entry in row.get("history") or [] if entry.get("breaks")) or "-",
                         f"pieces {mine.get('pieces_after')}; parts of the fill that touch the pad: "
                         f"{mine.get('polygons_that_touch_the_pad')} of {mine.get('polygons_after')}" if mine else "-",
                         ("ok" if (row.get("judge_blind") or {}).get("ok") else "; ".join((row.get("judge_blind") or {}).get("breaks") or [])[:260])
                         if row.get("judge_blind") else "-"])
        lines += table(["What was laid", "Expected", "Gate", "Items kept", "What the gate said, per round",
                        "KiCad's fill of the candidate (mine)", "`judge` without being told what is new"], body) + [""]
    else:
        lines += ["Not measured.", ""]
    lines += ["## 2. PLANE as B-308", ""]
    if any(again.values()):
        body = []
        for name in ("planes", "pieces", "ladder"):
            new, old = again.get(name) or {}, first.get(name) or {}

            def rows_of(data: dict) -> List[dict]:
                found = list(data.get("rows") or [])
                for step in data.get("steps") or []:
                    found += [dict(row, _kind=step.get("kind")) for row in step.get("rows") or []]
                for entry in data.get("boards") or []:
                    found += list(entry.get("rows") or []) if isinstance(entry, dict) else []
                return found

            old_rows = {row.get("title"): row for row in rows_of(old)}
            for row in rows_of(new):
                earlier = old_rows.get(row.get("title"))
                body.append([name, str(row.get("title"))[:150], row.get("expect"),
                             row.get("error") or ("passes" if row.get("ok") else "fails") + f", kept {row.get('kept')} of {row.get('laid')}",
                             "-" if earlier is None else (earlier.get("error") or ("passes" if earlier.get("ok") else "fails")
                                                          + f", kept {earlier.get('kept')} of {earlier.get('laid')}"),
                             "-" if earlier is None else (
                                 "yes" if (earlier.get("ok"), earlier.get("kept")) == (row.get("ok"), row.get("kept"))
                                 else ("no - a REGION: judged by N-023b now, not by the rule of B-308"
                                       if str(row.get("title")).startswith("REGION") else "NO"))])
        lines += ["The scenarios of my verification of B-308 (`bench/verify/b308_gate.py`: `planes` on synth_led_6layer, "
                  "video_4layer and h743_fc, `pieces` and the `ladder` over the limit of 0.80 on synth_led_6layer), run "
                  "again on this gate with the same copper (the same seeds). A PLANE or CONTROL row has to come out as "
                  "under B-308; a REGION row is judged by the owner's rule now: a via of another net in or beside a "
                  "region is adopted where the region stays whole and wide enough, a track is refused as before.", ""]
        lines += table(["Scenario of b308_gate.py", "What was laid", "Expected under B-308", "This gate", "The gate of B-308",
                        "The same"], body) + [""]
    else:
        lines += ["Not measured.", ""]
    lines += ["## 3. The two boards of the accept text with one backend", ""]
    if two and two.get("calls"):
        lines += [f"The raw boards `{two['backend']}` returned in my run `external_k300_v2` (no router was run again), "
                  f"through `_adopt.adopt_raw` of this gate with {two['gate_limit_s']:.0f} s; the layer plan is the "
                  "engine's, the widths are derived by the gate from the input's project. Beside it the same two calls "
                  "as my two K-300 sets have them (the gate of each set).", ""]
        body = []
        for call in two["calls"]:
            gate, mine, kicad = call["gate"], call["mine"], call["kicad"]
            stripped = gate.get("stripped_nets")
            body.append([call["row"], "this gate", call.get("error") or gate.get("ok"), call["seconds"],
                         f"{mine['raw_new_vias']} / {mine['raw_new_tracks']}", f"{mine['adopted_new_vias']} / {mine['adopted_new_tracks']}",
                         f"{mine['vias_taken_off']} / {mine['tracks_taken_off']}",
                         len(stripped) if isinstance(stripped, list) else stripped, gate.get("stripped_items"), gate.get("rounds"),
                         f"{kicad['input'].get('unconnected_listed')} -> {kicad['adopted'].get('unconnected_listed')} listed; "
                         f"{kicad['input']['open']} -> {kicad['adopted']['open']} by its connectivity; the gate says "
                         f"{(gate.get('opens') or ['-', '-'])[0]} -> {(gate.get('opens') or ['-', '-'])[-1]}",
                         "; ".join(gate.get("first_breaks") or [])[:300] or "-"])
            for earlier in call.get("gates_before") or []:
                stripped = earlier.get("stripped_nets")
                body.append([call["row"], f"`{earlier['run']}`", "-", earlier.get("seconds_gate") or "-", "-",
                             f"{earlier.get('new_vias')} / {earlier.get('new_tracks')}", "-",
                             len(stripped) if isinstance(stripped, list) else stripped, earlier.get("stripped_items"),
                             earlier.get("rounds"), f"{(earlier.get('opens') or ['-', '-'])[0]} -> {earlier.get('unconnected_scored')} (scored)",
                             "; ".join(earlier.get("first_breaks") or [])[:300] or "-"])
        lines += table(["Row", "Gate", "ok", "Seconds", "Raw board: new vias / tracks (my count)",
                        "Adopted: new vias / tracks", "Taken off: vias / tracks", "Nets stripped", "Items taken off (gate)",
                        "Rounds", "Open connections by KiCad", "First breaks"], body) + [""]
        for call in two["calls"]:
            lines += [f"Notes of the result on {call['row']}:", ""] + [f"- {note}" for note in call["gate"].get("notes") or []] + [""]
    else:
        lines += ["Not measured.", ""]
    lines += ["## 4. Which files were measured", ""]
    seen = {}
    for label, data in (("necks.json", neck), ("pad.json", held), ("boards.json", two)):
        if data:
            seen[label] = data.get("under_test_sha256") or {}
    for name, data in again.items():
        if data:
            seen[f"b308_again/{name}.json"] = data.get("under_test_sha256_b312") or {}
    lines += table(["Data file"] + list(UNDER_TEST),
                   [[label] + [f"`{hashes.get(name, '')[:8]}`" for name in UNDER_TEST] for label, hashes in seen.items()])
    lines += ["", "As they are when this report is written: "
              + ", ".join(f"`{name}` `{sha256(BACKENDS / name)[:8]}`" for name in UNDER_TEST) + ".", "",
              "## 5. Files", "", "- the measurement: `bench/verify/b312_regions.py` (on `bench/verify/b308_gate.py`)",
              "- its data: `results/verify_data/B-312/` (`necks.json`, `pad.json`, `boards.json`, `b308_again/`)", ""]
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"written: {EVIDENCE.relative_to(ROOT).as_posix()} ({len(lines)} lines)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("necks")
    sub.add_parser("pad")
    sub.add_parser("planes")
    p = sub.add_parser("boards")
    p.add_argument("--backend", default="freerouting")
    p.add_argument("--limit", type=float, default=600.0)
    p = sub.add_parser("report")
    p.add_argument("--verdict", default="not decided")
    p.add_argument("--summary", default="")
    p.add_argument("--history", default="")
    args = parser.parse_args(argv)
    if args.command == "necks":
        return necks()
    if args.command == "pad":
        return pad()
    if args.command == "planes":
        return planes()
    if args.command == "boards":
        return boards(args.backend, args.limit)
    return report(args.verdict, args.summary, args.history)


if __name__ == "__main__":
    sys.exit(main())
