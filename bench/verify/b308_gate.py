"""
bench/verify/b308_gate.py - CHECKER-B's own measurement of the adoption gate of the external backends
(pcbx/route/backends/_adopt.py): task B-308 (supply planes and supply regions, ACCEPTANCE_NOTES N-021) and the gate
part of task B-302 (CASE-011 locked copper, CASE-035 a rail that opens).

    python bench/verify/b308_gate.py planes       video_4layer and synth_led_6layer (a plane), h743_fc (regions)
    python bench/verify/b308_gate.py ladder       the limit 0.80: the +9V zone of synth_led_6layer drawn at 0.70 ...
                                                  0.90 of the board outline; at 0.70 it is a region fixture
    python bench/verify/b308_gate.py pieces       a plane that falls into two pieces / loses its pad (via fences)
    python bench/verify/b308_gate.py locked       CASE-011: locked and protected copper
    python bench/verify/b308_gate.py rails        CASE-035: a ground plane cut in two, a short
    python bench/verify/b308_gate.py report-b308 --verdict pass|fail --summary "..."

Nothing of the BUILDER's tests is used. Every experiment takes a bench route input as the board BEFORE, writes new
copper into a copy of the board file as text (own code) - mostly a short track from an SMD pad to a through via,
searched so that pcbx.route.exact calls it clean - and asks the gate as every backend does: `_adopt.salvage(before,
candidate, new_items, protected, layer_plan, work, before=_adopt.before_state(...))`. What the gate should do
follows from the accept text; what KiCad itself measures on the same
two boards (errors per type, open connections by its own connectivity, area and pieces of the supply zones after
its fill) is recorded beside the gate's answer.

Data: results/verify_data/B-308/*.json; scratch: tmp/checker-b/verify_b308/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for folder in (str(ROOT), str(HERE)):
    if folder not in sys.path:
        sys.path.insert(0, folder)

from shapely.geometry import Point                                # noqa: E402

from pcbx import classify, layerplan                              # noqa: E402
from pcbx.board import Board                                      # noqa: E402
from pcbx.checker import drc                                      # noqa: E402
from pcbx.checker.batch import opens                              # noqa: E402
from pcbx.project import Project                                  # noqa: E402
from pcbx.route.backends import _adopt                            # noqa: E402
from pcbx.route.exact import Exact                                # noqa: E402

import b306_exact as shared                                       # noqa: E402

DATA = ROOT / "results" / "verify_data" / "B-308"
SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b308"
EVIDENCE = ROOT / "results" / "verify" / "B-308.md"
GATE = ROOT / "pcbx" / "route" / "backends" / "_adopt.py"
BOARD_WIDE = 0.80                 # ACCEPTANCE_NOTES N-021: a supply zone over 80 % of the board outline is a plane


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def gate_sha256() -> str:
    return hashlib.sha256(GATE.read_bytes()).hexdigest()


MEASURED_SHA256 = gate_sha256()           # the gate this process imported (read when the process started)


def write_json(path: Path, data: dict) -> None:
    data.setdefault("adopt_sha256", MEASURED_SHA256)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


# --------------------------------------------------------------------------------------------- a board to work on
class Case:
    """A bench route input copied to scratch (the board BEFORE), its project, rules, layer plan, Exact and - filled
    by KiCad - its zones."""

    def __init__(self, name: str, edit: Optional[Callable[[str], str]] = None, label: Optional[str] = None):
        """`edit`: the text of the board BEFORE is passed through it once (a fixture of my own: the same board with
        one thing drawn differently); `label` names its scratch folder."""
        self.name = name
        self.home = SCRATCH / (label or name)
        if self.home.exists():
            shutil.rmtree(self.home)
        source = shared.route_input(name)
        self.before = self.home / "before" / source.name
        shared.board_with(source, self.before, [])
        if edit is not None:
            self.before.write_text(edit(self.before.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
        self.project = Project.open(self.before)
        self.board = self.project.board()
        self.rules = self.project.rules()
        self.plan = layerplan.plan(self.project, classify.classify_nets(self.project))
        self.exact = Exact(self.board, self.rules)
        self.top, self.bottom = self.board.copper_layers[0], self.board.copper_layers[-1]
        self.before_run = drc.run(self.before, parity=False, refill=True, work_dir=self.home / "before_drc")
        self.filled = Board.load(Path(self.before_run["filled_board"]))
        self.rng = random.Random(308)
        self.count = 0

    def roles(self) -> Dict[str, str]:
        return {layer["name"]: layer["role"] for layer in self.plan.get("layers", [])}

    def supply_zones(self) -> List[dict]:
        """Every zone with a net on a layer the plan calls power_regions, with its fill as KiCad made it and what it
        is by the rule of N-021: its outline over the board outline, 0.80 or more = a plane."""
        outline_area = self.filled.outline.area
        found = []
        for layer, role in self.roles().items():
            if role != "power_regions":
                continue
            for zone in self.filled.zones:
                if not zone.net or zone.is_rule_area or layer not in zone.layers:
                    continue
                fill = zone.fill(layer)
                if fill is None or fill.is_empty:
                    continue
                cover = zone.outline.area / outline_area if outline_area else 0.0
                found.append({"layer": layer, "net": zone.net, "fill": fill, "cover": round(cover, 3),
                              "kind": "plane" if cover >= BOARD_WIDE else "region", "area": round(fill.area, 3),
                              "pieces": zone.pieces(layer)})
        return found

    def ground_layers(self) -> List[str]:
        return [layer for layer, role in self.roles().items() if role == "gnd_plane"]

    def smd_shapes(self, at: Tuple[float, float], reach: float = 3.0) -> List[object]:
        """The copper of every SMD pad within `reach` mm of a point, on the outer layer it lies on."""
        if not hasattr(self, "_smd"):
            self._smd = [(pad.pos[0], pad.pos[1], pad.polygon(layer)) for pad in self.board.pads() if pad.smd
                         for layer in (self.top, self.bottom) if pad.on_layer(layer)]
        return [shape for x, y, shape in self._smd if abs(x - at[0]) < reach and abs(y - at[1]) < reach]

    def stub(self, where: Callable[[Point, float], bool], net: Optional[str] = None, avoid: Tuple[str, ...] = (),
             tries: int = 6000) -> Optional[dict]:
        """A track from an SMD pad on the top layer to a through via, the via where `where(point, radius)` says,
        both clean for Exact (against the board and each other). None when no such place is found."""
        pads = [pad for pad in self.board.pads() if pad.net and pad.smd and pad.on_layer(self.top)
                and not pad.net.startswith("unconnected-") and pad.net not in avoid and (net is None or pad.net == net)]
        self.rng.shuffle(pads)
        tried = 0
        for pad in pads:
            limits = self.rules.for_net(pad.net)
            size, drill = float(limits.via_diameter), float(limits.via_drill)
            width = round(min(float(limits.track_width), min(pad.w, pad.h)), 4)
            angles = [0, 45, 90, 135, 180, 225, 270, 315]
            self.rng.shuffle(angles)
            for angle in angles:
                for length in (0.9, 1.3, 1.8, 2.5, 3.5):
                    tried += 1
                    if tried > tries:
                        return None
                    end = (round(pad.pos[0] + length * math.cos(math.radians(angle)), 4),
                           round(pad.pos[1] + length * math.sin(math.radians(angle)), 4))
                    if not where(Point(end), size / 2.0):
                        continue
                    if any(shape.distance(Point(end)) < drill / 2.0 + 0.05 for shape in self.smd_shapes(end)):
                        continue                              # the hole would touch an SMD pad (HR-MFG-03)
                    track = {"kind": "track", "net": pad.net, "layer": self.top,
                             "start": (round(pad.pos[0], 4), round(pad.pos[1], 4)), "end": end, "width": width}
                    via = {"kind": "via", "net": pad.net, "at": end, "size": size, "drill": drill,
                           "layers": (self.top, self.bottom)}
                    if self.exact.check([track, via]):
                        continue
                    track["uuid"], via["uuid"] = shared.new_id(self.rng), shared.new_id(self.rng)
                    return {"track": track, "via": via, "pad": f"{pad.fp.ref if hasattr(pad.fp, 'ref') else pad.fp}.{pad.number}",
                            "net": pad.net}
        return None

    def judge(self, title: str, expect: str, new: List[dict], before: Optional[Path] = None,
              protected: Tuple[str, ...] = (), candidate_text: Optional[Callable[[str], str]] = None,
              blind: bool = False, adopted: bool = False) -> dict:
        """Write `new` into a copy of the board BEFORE, ask the gate, and let KiCad measure both boards.

        `blind`: `judge()` is also asked about the candidate WITHOUT being told which items are new - what its
        comparison of the two filled boards says by itself. `adopted`: where the gate kept a part of the new copper,
        a board with exactly that part is written here and KiCad measures it too (`kicad_adopted`)."""
        self.count += 1
        work = self.home / f"case_{self.count}"
        before = before or self.before
        candidate = work / "candidate" / before.name
        shared.board_with(before, candidate, new)
        if candidate_text is not None:
            candidate.write_text(candidate_text(candidate.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
        items = {"tracks": [item["uuid"] for item in new if item["kind"] == "track"],
                 "vias": [item["uuid"] for item in new if item["kind"] == "via"]}
        row = {"title": title, "expect": expect, "new": [{key: value for key, value in item.items() if key != "uuid"}
                                                        for item in new], "error": None}
        started = time.time()
        try:
            # the gate as every backend calls it (`_adopt.conclude`): salvage() with KiCad's verdict on the input
            state = _adopt.before_state(before, work / "gate")
            saved = _adopt.salvage(before, candidate, items, list(protected), self.plan, work=work / "gate", before=state)
            verdict = saved.get("verdict") or {}
            left = saved.get("new_items") or {}
            kept = {"tracks": len(left.get("tracks", ())), "vias": len(left.get("vias", ()))}
            history = [{"round": entry.get("round"), "breaks": [str(text)[:230] for text in entry.get("breaks", [])][:3]}
                       for entry in saved.get("history", [])]
            row.update({"ok": bool(saved.get("ok")), "kept": kept, "laid": {"tracks": len(items["tracks"]), "vias": len(items["vias"])},
                        "all_kept": kept["tracks"] == len(items["tracks"]) and kept["vias"] == len(items["vias"]),
                        "stripped_items": saved.get("stripped_items"), "stripped_nets": saved.get("stripped_nets"),
                        "rounds": saved.get("rounds"), "out_of_time": saved.get("out_of_time"), "history": history,
                        "salvageable": verdict.get("salvageable"),
                        "breaks": [{"rule": entry.get("rule"), "check": entry.get("check"),
                                    "detail": str(entry.get("detail"))[:260]} for entry in verdict.get("breaks", [])],
                        "notes": [str(note)[:200] for note in (verdict.get("notes") or [])][:4],
                        "rails": {"checked": (verdict.get("rails") or {}).get("checked"),
                                  "changed": [{key: entry.get(key) for key in ("net", "layer", "role", "kind", "what",
                                                                               "pieces", "area_mm2")}
                                              for entry in ((verdict.get("rails") or {}).get("changed") or [])][:6],
                                  "planes": list((verdict.get("rails") or {}).get("planes") or [])[:6]},
                        "gate_seconds": round(time.time() - started, 1)})
            if blind:
                unseen = _adopt.judge(before, candidate, protected=list(protected), new_items=None, layer_plan=self.plan,
                                      work=work / "judge_blind", before=state)
                row["judge_blind"] = {"ok": bool(unseen.get("ok")),
                                      "breaks": [f"{entry.get('rule')} {entry.get('check')}: {str(entry.get('detail'))[:200]}"
                                                 for entry in unseen.get("breaks", [])][:5]}
            if adopted and row["ok"] and not row["all_kept"] and (kept["tracks"] or kept["vias"]):
                still = set(left.get("tracks", ())) | set(left.get("vias", ()))
                part = work / "adopted" / before.name
                shared.board_with(before, part, [item for item in new if item["uuid"] in still])
                part_run = drc.run(part, parity=False, refill=True, work_dir=work / "adopted_drc")
                row["kicad_adopted"] = self.kicad_facts(before, part_run,
                                                        before_run=self.before_run if before == self.before else None,
                                                        work=work)
            # judge() alone on the candidate as it came - only where the gate took something off before its first check
            if history and history[0]["round"] == "before the first check":
                alone = _adopt.judge(before, candidate, protected=list(protected), new_items=items, layer_plan=self.plan,
                                     work=work / "judge_alone", before=state)
                row["judge_alone"] = {"ok": bool(alone.get("ok")),
                                      "breaks": [f"{entry.get('rule')} {entry.get('check')}" for entry in alone.get("breaks", [])]}
        except Exception as error:
            row["error"] = f"{type(error).__name__}: {str(error)[:300]}"
        # what KiCad itself measures on the two boards
        try:
            after_run = drc.run(candidate, parity=False, refill=True, work_dir=work / "after_drc")
            row["kicad"] = self.kicad_facts(before, after_run, before_run=self.before_run if before == self.before else None,
                                            work=work)
        except Exception as error:
            row["kicad"] = {"error": f"{type(error).__name__}: {str(error)[:200]}"}
        shutil.rmtree(work, ignore_errors=True)
        print(f"  {title[:74]:74s} gate: " + ("ERROR " + row["error"] if row["error"] else
                                                (("passes" if row["ok"] else "fails") + f", kept {row['kept']} of {row['laid']}; "
                                                 + " | ".join("; ".join(entry["breaks"])[:110] for entry in row["history"]
                                                              if entry["breaks"])[:230]
                                                 + (f" [judge alone: {'ok' if row['judge_alone']['ok'] else 'not ok'}]"
                                                    if row.get("judge_alone") else ""))),
              flush=True)
        return row

    def kicad_facts(self, before: Path, after_run: dict, before_run: Optional[dict], work: Path) -> dict:
        if before_run is None:
            before_run = drc.run(before, parity=False, refill=True, work_dir=work / "before_drc")
        before_filled, after_filled = Path(before_run["filled_board"]), Path(after_run["filled_board"])
        facts = {"errors_before": before_run["errors_by_type"], "errors_after": after_run["errors_by_type"],
                 "open_before": opens.kicad_open_count(before_filled, fill=False)["open"],
                 "open_after": opens.kicad_open_count(after_filled, fill=False)["open"], "zones": []}
        first, second = Board.load(before_filled), Board.load(after_filled)
        roles = self.roles()
        index = {(zone.uuid, layer): zone for zone in second.zones for layer in zone.layers}
        for zone in first.zones:
            for layer in zone.layers:
                if not zone.net or zone.is_rule_area or roles.get(layer) not in ("power_regions", "gnd_plane"):
                    continue
                other = index.get((zone.uuid, layer))
                old, new = zone.fill(layer), other.fill(layer) if other is not None else None
                if old is None or new is None:
                    continue
                change = round(new.area - old.area, 4)
                pieces = (zone.pieces(layer), other.pieces(layer))
                if abs(change) > 1e-4 or pieces[0] != pieces[1]:
                    facts["zones"].append({"layer": layer, "net": zone.net, "role": roles.get(layer),
                                           "area_before": round(old.area, 3), "area_change": change,
                                           "pieces_before": pieces[0], "pieces_after": pieces[1]})
        return facts


def short(stub: dict) -> List[dict]:
    return [stub["track"], stub["via"]]


# --------------------------------------------------------------------------------------------- planes and regions
def planes() -> int:
    out = {"made": now(), "boards": []}
    for name in ("synth_led_6layer", "video_4layer", "h743_fc"):
        case = Case(name)
        zones = case.supply_zones()
        entry = {"board": name, "roles": case.roles(),
                 "supply_zones": [{key: value for key, value in zone.items() if key != "fill"} for zone in zones],
                 "foundation_says_plane": {layer: case.board.supply_planes(layer, sorted({zone["net"] for zone in zones}))
                                           for layer in sorted({zone["layer"] for zone in zones})},
                 "rows": []}
        print(f"{name}: " + ", ".join(f"{zone['layer']} {zone['net']} {zone['kind']} ({zone['cover']})" for zone in zones),
              flush=True)
        every_fill = [zone["fill"] for zone in zones]
        for zone in [zone for zone in zones if zone["kind"] == "plane"][:1]:
            fill, net = zone["fill"], zone["net"]
            inside = lambda point, radius, fill=fill: fill.contains(point.buffer(radius + 0.3))   # noqa: E731
            stub = case.stub(inside, avoid=(net,))
            if stub is None:
                entry["rows"].append({"title": f"a via of another net through the plane {net}", "error": "no clean place found"})
            else:
                entry["rows"].append(case.judge(f"PLANE {net} on {zone['layer']}: a track from pad {stub['pad']} to a through via "
                                                f"of {stub['net']} that stands in the plane", "adopted", short(stub)))
                x, y = stub["via"]["at"]
                for angle in (0, 90, 180, 270, 45, 135, 225, 315):
                    end = (round(x + 1.5 * math.cos(math.radians(angle)), 4), round(y + 1.5 * math.sin(math.radians(angle)), 4))
                    inner = {"kind": "track", "net": stub["net"], "layer": zone["layer"], "start": (x, y), "end": end,
                             "width": stub["track"]["width"]}
                    if fill.contains(Point(end).buffer(0.5)) and not case.exact.check([stub["track"], stub["via"], inner]):
                        inner["uuid"] = shared.new_id(case.rng)
                        entry["rows"].append(case.judge(f"PLANE {net}: the same, and a track of {stub['net']} on {zone['layer']} "
                                                        "from the via 1.5 mm into the plane", "refused: HR-SI-08",
                                                        short(stub) + [inner]))
                        break
            own = case.stub(inside, net=net)
            if own is not None:
                entry["rows"].append(case.judge(f"PLANE {net}: a via of the plane's OWN net in it (from pad {own['pad']})",
                                                "adopted", short(own)))
        for zone in [zone for zone in zones if zone["kind"] == "region"][:2]:
            fill, net = zone["fill"], zone["net"]
            others = [other["fill"] for other in zones if other is not zone]
            inside = lambda point, radius, fill=fill: fill.contains(point.buffer(radius + 0.3))   # noqa: E731
            stub = case.stub(inside, avoid=(net,))
            if stub is not None:
                entry["rows"].append(case.judge(f"REGION {net} on {zone['layer']}: a through via of {stub['net']} that stands in "
                                                f"the region (from pad {stub['pad']})", "refused: HR-SI-08", short(stub)))
            beside = lambda point, radius, fill=fill, others=others: (                              # noqa: E731
                radius + 0.03 <= fill.distance(point) <= radius + 0.10
                and all(other.distance(point) > radius + 0.6 for other in others))
            stub = case.stub(beside, avoid=(net,))
            if stub is not None:
                gap = round(fill.distance(Point(stub["via"]["at"])) - stub["via"]["size"] / 2.0, 3)
                entry["rows"].append(case.judge(f"REGION {net}: a through via of {stub['net']} BESIDE the region, its land "
                                                f"{gap} mm from the fill", "refused: HR-SI-08", short(stub)))
            own = case.stub(inside, net=net)
            if own is not None:
                entry["rows"].append(case.judge(f"REGION {net}: a via of the region's OWN net in it (from pad {own['pad']})",
                                                "adopted", short(own)))
        if every_fill:
            away = lambda point, radius: all(other.distance(point) > radius + 1.5 for other in every_fill)   # noqa: E731
            stub = case.stub(away)
            if stub is not None:
                entry["rows"].append(case.judge(f"CONTROL: a through via of {stub['net']} 1.5 mm or more from every supply "
                                                "zone of the power layer", "adopted", short(stub)))
        out["boards"].append(entry)
        write_json(DATA / "planes.json", out)
        shutil.rmtree(case.home, ignore_errors=True)
    return 0


# --------------------------------------------------------------------------------------------- the limit 0.80
LADDER = (0.70, 0.79, 0.7995, 0.8005, 0.81, 0.90)      # share of the board outline the zone is drawn over


def redraw_zone(text: str, net: str, layer: str, box: Tuple[float, float, float, float]) -> str:
    """The board text with the drawn outline of the zone of `net` on `layer` replaced by a rectangle - my own
    fixture. The zone must carry no stored fill (KiCad fills it again wherever the board is measured)."""
    start = text.index(f'(net_name "{net}")\n\t\t(layer "{layer}")')
    end = text.index("\n\t(zone", start) if "\n\t(zone" in text[start:] else len(text)
    block = text[start:end]
    if "(filled_polygon" in block:
        raise ValueError("the zone carries a stored fill")
    x1, y1, x2, y2 = box
    points = f"(xy {x1} {y1}) (xy {x2} {y1}) (xy {x2} {y2}) (xy {x1} {y2})\n\t\t\t"
    drawn = re.compile(r"(\(polygon\s*\(pts\s*)((?:\(xy\s+[-0-9.]+\s+[-0-9.]+\)\s*)+)(\))")
    redrawn, count = drawn.subn(lambda found: found.group(1) + points + found.group(3), block, count=1)
    if count != 1:
        raise ValueError("no outline found in the zone")
    return text[:start] + redrawn + text[end:]


def ladder() -> int:
    """Plane or region is decided by the measure, at 0.80 (accept point 1): the +9V zone of synth_led_6layer (on
    In2.Cu, the layer the plan calls power_regions; drawn over 0.887 of the board) is redrawn as a rectangle over
    0.70 ... 0.90 of the board outline, and at every step the same question is asked: a through via of another net
    in its fill. Below 0.80 the zone is a REGION (refused), from 0.80 on a PLANE (adopted). The lowest step is my
    region fixture on a small board: a via beside it, a track of another net into it, a via of its own net."""
    name, net, layer = "synth_led_6layer", "+9V", "In2.Cu"
    out = {"made": now(), "board": name, "zone": f"{net} on {layer}", "steps": []}
    plain = Board.load(shared.route_input(name))
    outline_area = plain.outline.area
    drawn = next(zone for zone in plain.copper_zones if zone.net == net and layer in zone.layers)
    x1, y1, x2, y2 = drawn.outline.bounds
    for share in LADDER:
        right = round(x1 + share * outline_area / (y2 - y1), 4)
        box = (round(x1, 4), round(y1, 4), right, round(y2, 4))
        cover = (box[2] - box[0]) * (box[3] - box[1]) / outline_area
        kind = "plane" if cover >= BOARD_WIDE else "region"
        case = Case(name, edit=lambda text, box=box: redraw_zone(text, net, layer, box), label=f"ladder_{share}")
        zones = [zone for zone in case.supply_zones() if zone["net"] == net and zone["layer"] == layer]
        step = {"share_wanted": share, "box": box, "cover": round(cover, 6), "kind": kind, "roles": case.roles(),
                "supply_nets_of_the_plan": case.plan.get("supply_nets"),
                "measured_on_kicads_fill": [{key: value for key, value in zone.items() if key != "fill"} for zone in zones],
                "foundation_says_plane": case.board.supply_planes(layer, [net]), "rows": []}
        print(f"{name}: {net} on {layer} drawn over {cover:.4f} of the board = {kind}; the plan calls {layer} "
              f"{case.roles().get(layer)}; board.supply_planes: {step['foundation_says_plane']}", flush=True)
        if zones:
            fill = zones[0]["fill"]
            inside = lambda point, radius, fill=fill: fill.contains(point.buffer(radius + 0.3))     # noqa: E731
            stub = case.stub(inside, avoid=(net,))
            if stub is None:
                step["rows"].append({"title": "a through via of another net in the fill", "error": "no clean place found"})
            else:
                step["rows"].append(case.judge(
                    f"{kind.upper()} ({cover:.4f}): a track from pad {stub['pad']} to a through via of {stub['net']} that "
                    "stands in the fill", "adopted" if kind == "plane" else "refused: HR-SI-08", short(stub),
                    blind=share == LADDER[0]))
            if share == LADDER[0]:                         # the region fixture: the other three questions
                # a via BESIDE the fill: straight from an SMD pad of another net towards the edge I drew (x = box[2]),
                # its land 0.06 mm short of the fill
                for pad in sorted((pad for pad in case.board.pads() if pad.smd and pad.net and pad.net != net
                                   and not pad.net.startswith("unconnected-") and pad.pos[0] > box[2] + 1.2),
                                  key=lambda pad: pad.pos[0]):
                    limits = case.rules.for_net(pad.net)
                    size, drill = float(limits.via_diameter), float(limits.via_drill)
                    end = (round(box[2] + size / 2.0 + 0.06, 4), round(pad.pos[1], 4))
                    track = {"kind": "track", "net": pad.net, "layer": case.top, "start": (round(pad.pos[0], 4), end[1]),
                             "end": end, "width": round(min(float(limits.track_width), min(pad.w, pad.h)), 4)}
                    via = {"kind": "via", "net": pad.net, "at": end, "size": size, "drill": drill,
                           "layers": (case.top, case.bottom)}
                    if case.exact.check([track, via]):
                        continue
                    track["uuid"], via["uuid"] = shared.new_id(case.rng), shared.new_id(case.rng)
                    gap = round(fill.distance(Point(end)) - size / 2.0, 3)
                    step["rows"].append(case.judge(f"REGION ({cover:.4f}): a through via of {pad.net} BESIDE the fill, its "
                                                   f"land {gap} mm from it", "refused: HR-SI-08", [track, via]))
                    break
                away = lambda point, radius, fill=fill: fill.distance(point) > radius + 1.0          # noqa: E731
                stub = case.stub(away, avoid=(net,))
                if stub is not None:
                    x, y = stub["via"]["at"]
                    for reach in (2.5, 3.5, 5.0, 7.0):
                        end = (round(x - reach, 4), y)             # the zone lies to the left of what was cut away
                        inner = {"kind": "track", "net": stub["net"], "layer": layer, "start": (x, y), "end": end,
                                 "width": stub["track"]["width"]}
                        if fill.contains(Point(end).buffer(0.4)) and not case.exact.check(short(stub) + [inner]):
                            inner["uuid"] = shared.new_id(case.rng)
                            step["rows"].append(case.judge(
                                f"REGION ({cover:.4f}): a via of {stub['net']} well away from the fill and a track of that "
                                f"net on {layer} from it {reach} mm into the fill", "refused: HR-SI-08",
                                short(stub) + [inner], adopted=True))
                            break
                own = case.stub(inside, net=net)
                if own is not None:
                    step["rows"].append(case.judge(f"REGION ({cover:.4f}): a via of the region's OWN net in its fill (from pad "
                                                   f"{own['pad']})", "adopted", short(own)))
        out["steps"].append(step)
        write_json(DATA / "ladder.json", out)
        shutil.rmtree(case.home, ignore_errors=True)
    return 0


# --------------------------------------------------------------------------------------------- a plane in pieces
def fence(case: Case, net: str, x: float, y_from: float, y_to: float, pitch: float = 0.85) -> List[dict]:
    """Through vias of `net` on the line x = const, close enough for their antipads to join, and one track on the
    top layer through all of them."""
    limits = case.rules.for_net(net)
    size, drill, width = float(limits.via_diameter), float(limits.via_drill), float(limits.track_width)
    count = int(math.ceil((y_to - y_from) / pitch)) + 1
    heights = [round(y_from + index * (y_to - y_from) / (count - 1), 4) for index in range(count)]
    items = [{"kind": "via", "net": net, "at": (x, y), "size": size, "drill": drill, "layers": (case.top, case.bottom),
              "uuid": shared.new_id(case.rng)} for y in heights]
    items.append({"kind": "track", "net": net, "layer": case.top, "start": (x, heights[0]), "end": (x, heights[-1]),
                  "width": width, "uuid": shared.new_id(case.rng)})
    return items


def pieces() -> int:
    """After KiCad's fill a PLANE may have no more pieces than before and must hold the same pads and vias (accept
    point 3). On synth_led_6layer the plane +9V (In2.Cu) holds one drilled pad, on the left; its three SMD pads are
    on the right. A fence of through vias of another net - each of them allowed in a plane - from the lower to the
    upper edge of the zone cuts the fill in two. (1) fence alone: KiCad removes the right part (an island without a
    pad), the plane stays one piece and loses area - recorded as an observation; (2) fence and a via of +9V on the
    right: two pieces, a break; (3) four vias of another net around the drilled pad of +9V, where its thermal
    spokes are: the plane loses the pad, a break."""
    name, net, layer = "synth_led_6layer", "+9V", "In2.Cu"
    out = {"made": now(), "board": name, "zone": f"{net} on {layer}", "rows": []}
    case = Case(name, label="pieces")
    zone = next(zone for zone in case.supply_zones() if zone["net"] == net and zone["layer"] == layer)
    fill = zone["fill"]
    out.update({"roles": case.roles(), "cover": zone["cover"], "kind": zone["kind"]})
    drilled = next(pad for pad in case.board.pads() if pad.net == net and not pad.smd)
    surface = sorted((pad for pad in case.board.pads() if pad.net == net and pad.smd), key=lambda pad: pad.pos[0])
    other = next(pad for pad in case.board.pads() if pad.smd and pad.net and pad.net not in (net, "GND")
                 and not pad.net.startswith("unconnected-") and pad.pos[0] > surface[0].pos[0])
    x_fence = round((drilled.pos[0] + surface[0].pos[0]) / 2.0, 4)
    limits = case.rules.for_net(other.net)
    size = float(limits.via_diameter)
    _zx1, zy1, _zx2, zy2 = fill.bounds
    items = fence(case, other.net, x_fence, round(zy1 + size / 2.0, 4), round(zy2 - size / 2.0, 4))
    # the fence joined to a pad of its net: from the pad straight up or down to a free height, then across to the fence
    width = float(limits.track_width)
    link = None
    for lift in (-4.0, 4.0, -3.0, 3.0, -5.0, 5.0):
        corner = (round(other.pos[0], 4), round(other.pos[1] + lift, 4))
        legs = [{"kind": "track", "net": other.net, "layer": case.top, "start": (round(other.pos[0], 4), round(other.pos[1], 4)),
                 "end": corner, "width": width},
                {"kind": "track", "net": other.net, "layer": case.top, "start": corner, "end": (x_fence, corner[1]),
                 "width": width}]
        if not case.exact.check(items + legs):
            link = legs
            break
    if link is None:
        out["rows"].append({"title": "a fence of through vias across the plane", "error": "no clean fence found: "
                            + "; ".join(str(problem)[:80] for problem in case.exact.check(items)[:3])})
        write_json(DATA / "pieces.json", out)
        return 1
    for leg in link:
        leg["uuid"] = shared.new_id(case.rng)
    whole = items + link
    vias = sum(1 for item in whole if item["kind"] == "via")
    print(f"{name}: {net} on {layer} is a {zone['kind']} ({zone['cover']}); fence of {vias} vias of {other.net} at "
          f"x = {x_fence}", flush=True)
    out["fence"] = {"net": other.net, "x": x_fence, "vias": vias, "via_size": size}
    out["rows"].append(case.judge(
        f"PLANE {net}: a fence of {vias} through vias of {other.net} at x = {x_fence} from edge to edge of the zone, joined "
        "by a track on the top layer", "observation: every via is allowed; KiCad removes the part without a pad", whole,
        blind=True, adopted=True))
    right = lambda point, radius: fill.contains(point.buffer(radius + 0.3)) and point.x > x_fence + 1.5   # noqa: E731
    own = case.stub(right, net=net)
    if own is None:
        out["rows"].append({"title": "the fence and a via of the plane's own net beyond it", "error": "no clean place found"})
    else:
        out["rows"].append(case.judge(
            f"PLANE {net}: the same fence AND a via of {net} beyond it (from pad {own['pad']}): the plane is in two pieces, "
            "each with a pad or via of its net", "refused: HR-SI-08", whole + short(own), blind=True, adopted=True))
    # the drilled pad of the plane's net cut off from the plane: eight through vias of another net round it - their
    # antipads join into a ring - joined on the top layer by a track round the pad and one to a drilled pad of
    # their own net (nothing dangles, no net gains an open connection)
    partner = min((pad for pad in case.board.pads() if not pad.smd and pad.net and pad.net != net),
                  key=lambda pad: math.hypot(pad.pos[0] - drilled.pos[0], pad.pos[1] - drilled.pos[1]))
    ring_limits = case.rules.for_net(partner.net)
    ring_size, ring_drill = float(ring_limits.via_diameter), float(ring_limits.via_drill)
    ring_width = float(ring_limits.track_width)
    towards = math.degrees(math.atan2(partner.pos[1] - drilled.pos[1], partner.pos[0] - drilled.pos[0]))
    radius = max(drilled.w, drilled.h) / 2.0
    ring: List[dict] = []
    for distance in (radius + 0.25 + ring_size / 2.0, radius + 0.30 + ring_size / 2.0, radius + 0.40 + ring_size / 2.0):
        places = [(round(drilled.pos[0] + distance * math.cos(math.radians(towards + 45 * step)), 4),
                   round(drilled.pos[1] + distance * math.sin(math.radians(towards + 45 * step)), 4)) for step in range(8)]
        ring = [{"kind": "via", "net": partner.net, "at": place, "size": ring_size, "drill": ring_drill,
                 "layers": (case.top, case.bottom)} for place in places]
        ring += [{"kind": "track", "net": partner.net, "layer": case.top, "start": places[step], "end": places[(step + 1) % 8],
                  "width": ring_width} for step in range(8)]
        ring.append({"kind": "track", "net": partner.net, "layer": case.top, "start": places[0],
                     "end": (round(partner.pos[0], 4), round(partner.pos[1], 4)), "width": ring_width})
        if not case.exact.check(ring):
            break
        problems = [str(problem)[:90] for problem in case.exact.check(ring)[:3]]
        ring = []
    if not ring:
        out["rows"].append({"title": "eight vias round the drilled pad of the plane's net", "error": "no clean ring found: "
                            + "; ".join(problems)})
    else:
        for item in ring:
            item["uuid"] = shared.new_id(case.rng)
        centre_distance = round(math.hypot(ring[0]["at"][0] - drilled.pos[0], ring[0]["at"][1] - drilled.pos[1]), 3)
        out["rows"].append(case.judge(
            f"PLANE {net}: eight through vias of {partner.net} {centre_distance} mm round the centre of the drilled pad of "
            f"{net} - the only pad the plane holds - joined by tracks on the top layer to the drilled pad of {partner.net}",
            "refused: HR-SI-08", ring, blind=True, adopted=True))
    write_json(DATA / "pieces.json", out)
    shutil.rmtree(case.home, ignore_errors=True)
    return 0


# --------------------------------------------------------------------------------------------- CASE-011
def locked() -> int:
    """Locked copper and copper of a protected net must come back as they were (HR-METHOD-08, CASE-011)."""
    case = Case("synth_led_2layer")
    cx, cy = shared.free_spot(case.board, 5.0)
    nets = sorted({pad.net for pad in case.board.pads() if pad.net})
    base = {"kind": "track", "net": nets[0], "layer": case.top, "start": (cx - 2.0, cy), "end": (cx + 2.0, cy),
            "width": 0.3, "uuid": shared.new_id(case.rng)}
    plain = case.home / "with_track" / case.before.name
    shared.board_with(case.before, plain, [base])
    locked_before = case.home / "with_locked_track" / case.before.name
    shared.board_with(case.before, locked_before, [base])
    marker = f'\t\t(layer "{case.top}")\n\t\t(net {shared.net_codes_of(plain.read_text(encoding="utf-8"))[nets[0]]})\n\t\t(uuid "{base["uuid"]}")'
    text = locked_before.read_text(encoding="utf-8")
    if marker not in text:
        raise SystemExit("the track written into the board was not found again")
    locked_before.write_text(text.replace(marker, "\t\t(locked yes)\n" + marker), encoding="utf-8", newline="\n")
    reread = Board.load(locked_before)
    is_locked = [track.locked for track in reread.tracks if track.uuid == base["uuid"]]
    rows = []

    def changed(what: str) -> Callable[[str], str]:
        def edit(text: str) -> str:
            start = text.rfind("\t(segment", 0, text.index(base["uuid"]))
            closing = "\n\t)\n"                          # the end of the item, as board_with() writes it
            end = text.index(closing, text.index(base["uuid"])) + len(closing)
            block = text[start:end]
            if what == "gone":
                return text[:start] + text[end:]
            if what == "moved":
                new = block.replace(f"(end {base['end'][0]:.6f} {base['end'][1]:.6f})",
                                    f"(end {base['end'][0]:.6f} {base['end'][1] + 0.1:.6f})")
            elif what == "width":
                new = block.replace("(width 0.300000)", "(width 0.250000)")
            elif what == "unlocked":
                new = block.replace("\t\t(locked yes)\n", "")
            else:
                new = block
            if new == block and what != "same":
                raise SystemExit(f"the edit '{what}' changed nothing")
            return text[:start] + new + text[end:]
        return edit

    for what, title, expect in (("same", "locked track comes back as it was", "adopted"),
                                ("gone", "locked track is missing in the result", "refused: HR-METHOD-08"),
                                ("moved", "locked track: one end moved by 0.1 mm", "refused: HR-METHOD-08"),
                                ("width", "locked track: width 0.30 -> 0.25", "refused: HR-METHOD-08"),
                                ("unlocked", "locked track: the lock flag is gone", "refused: HR-METHOD-08")):
        rows.append(case.judge(title, expect, [], before=locked_before, candidate_text=changed(what)))
    for what, title, expect in (("same", "track of a PROTECTED net (not locked) comes back as it was", "adopted"),
                                ("gone", "track of a PROTECTED net is missing in the result", "refused: HR-METHOD-08"),
                                ("moved", "track of a PROTECTED net: one end moved by 0.1 mm", "refused: HR-METHOD-08")):
        rows.append(case.judge(title, expect, [], before=plain, protected=(nets[0],), candidate_text=changed(what)))
    rows.append(case.judge("the same track, net NOT protected and not locked, is missing in the result (control)",
                           "adopted", [], before=plain, candidate_text=changed("gone")))
    write_json(DATA / "locked.json", {"made": now(), "board": "synth_led_2layer (bench route input) with one track of "
                                      f"{nets[0]} written into a free place", "the_model_reads_the_lock": is_locked,
                                      "rows": rows})
    shutil.rmtree(case.home, ignore_errors=True)
    return 0


# --------------------------------------------------------------------------------------------- CASE-035
def rails() -> int:
    """A result that opens a supply connection is rejected (CASE-035): a track of another net across a ground plane
    layer from edge to edge cuts the plane in two. And a short is taken off by `salvage`, the rest adopted."""
    out = {"made": now(), "boards": []}
    for name in ("synth_led_6layer", "h743_fc"):
        case = Case(name)
        entry = {"board": name, "roles": case.roles(), "rows": []}
        x1, y1, x2, y2 = case.board.bounds()
        things = [(pad.pos[0], pad.pos[1], max(pad.w, pad.h) / 2.0) for pad in case.board.pads() if not pad.smd]
        things += [(hole.x, hole.y, hole.diameter / 2.0) for hole in case.board.holes()]
        nets = sorted({pad.net for pad in case.board.pads() if pad.net and not pad.net.startswith("unconnected-")})
        for layer in case.ground_layers()[:1]:
            zone = next((zone for zone in case.filled.zones if zone.net and layer in zone.layers and not zone.is_rule_area), None)
            if zone is None:
                continue
            foreign = next(net for net in nets if net != zone.net)
            best, room = None, -1.0
            y = y1 + 1.0
            while y < y2 - 1.0:
                clear = min((abs(y - ty) - size for _tx, ty, size in things), default=9.0)
                if clear > room:
                    best, room = y, clear
                y += 0.25
            if best is None or room < 0.5:
                entry["rows"].append({"title": f"a track across {layer}", "error": f"no line without a drilled pad (room {room:.2f})"})
            else:
                width = float(case.rules.for_net(foreign).track_width)
                inset = float(case.rules.board.get("edge_clearance") or 0.0) + width / 2.0 + 0.01
                cut = {"kind": "track", "net": foreign, "layer": layer, "start": (round(x1 + inset, 4), round(best, 4)),
                       "end": (round(x2 - inset, 4), round(best, 4)), "width": width, "uuid": shared.new_id(case.rng)}
                entry["rows"].append(case.judge(f"a track of {foreign} on the ground plane layer {layer} from edge to edge "
                                                f"(y = {best:.2f}): the plane {zone.net} is cut in two",
                                                "refused: rails (HR-SI-08) and a net with more open connections (HR-OUT-02)",
                                                [cut]))
        # a short: a stub that ends on a pad of another net - KiCad reports it, the gate names the copper
        top_pads = [pad for pad in case.board.pads() if pad.net and pad.smd and pad.on_layer(case.top)
                    and not pad.net.startswith("unconnected-")]
        case.rng.shuffle(top_pads)
        done = False
        for pad in top_pads:
            for other in top_pads:
                distance = math.hypot(pad.pos[0] - other.pos[0], pad.pos[1] - other.pos[1])
                if other.net != pad.net and 0.4 < distance < 2.0:
                    bad = {"kind": "track", "net": pad.net, "layer": case.top, "start": (round(pad.pos[0], 4), round(pad.pos[1], 4)),
                           "end": (round(other.pos[0], 4), round(other.pos[1], 4)),
                           "width": round(min(float(case.rules.for_net(pad.net).track_width), min(pad.w, pad.h)), 4),
                           "uuid": shared.new_id(case.rng)}
                    entry["rows"].append(case.judge(f"a track of {pad.net} from its pad onto a pad of {other.net} (a short)",
                                                    "refused: a new DRC error (HR-OUT-03) or a lost net, the track named", [bad]))
                    done = True
                    break
            if done:
                break
        out["boards"].append(entry)
        write_json(DATA / "rails.json", out)
        shutil.rmtree(case.home, ignore_errors=True)
    return 0


# --------------------------------------------------------------------------------------------- via in pad
def viainpad() -> int:
    """The hole of a new via beside an SMD pad of its own net, at a ladder of distances: what pcbx.route.exact says
    (`via_in_pad`) and what the gate's manufacturing check says (HR-MFG-03, 'its hole in an SMD pad'). No KiCad:
    KiCad has no such test; the two modules of pcbx must agree with each other."""
    source = shared.route_input("synth_led_2layer")
    home = SCRATCH / "viainpad"
    if home.exists():
        shutil.rmtree(home)
    before = home / "before" / source.name
    shared.board_with(source, before, [])
    project = Project.open(before)
    board, rules = project.board(), project.rules()
    exact = Exact(board, rules)
    top, bottom = board.copper_layers[0], board.copper_layers[-1]
    rng = random.Random(3)
    pad = next(pad for pad in board.pads() if pad.net and pad.smd and pad.on_layer(top) and abs(pad.angle or 0.0) % 180 == 0)
    shape = pad.polygon(top)
    left, low, right, high = shape.bounds
    limits = rules.for_net(pad.net)
    size, drill = float(limits.via_diameter), float(limits.via_drill)
    rows = []
    for step in (-0.05, -0.01, -0.001, 0.0, 0.001, 0.01, 0.05):
        x = round(right + drill / 2.0 + step, 6)             # on the axis through the pad's centre: a straight edge
        via = {"kind": "via", "net": pad.net, "at": (x, round(pad.pos[1], 6)), "size": size, "drill": drill,
               "layers": (top, bottom), "uuid": shared.new_id(rng)}
        candidate = home / f"step_{len(rows)}" / source.name
        shared.board_with(before, candidate, [via])
        said = exact.check([{key: value for key, value in via.items() if key != "uuid"}])
        known = _adopt.precheck(before, candidate, {"tracks": [], "vias": [via["uuid"]]}, None, {})
        rows.append({"hole_edge_to_pad_edge_mm": step, "distance_hole_centre_to_pad_mm": round(shape.distance(Point(via["at"])), 6),
                     "exact": sorted({problem["type"] for problem in said}),
                     "exact_via_in_pad": any(problem["type"] == "via_in_pad" for problem in said),
                     "gate": [text[:140] for text in known["breaks"]],
                     "gate_hole_in_pad": any("HR-MFG-03" in text for text in known["breaks"])})
        print(f"  hole edge {step:+.3f} mm from the pad edge: Exact via_in_pad {rows[-1]['exact_via_in_pad']}, gate HR-MFG-03 "
              f"{rows[-1]['gate_hole_in_pad']}", flush=True)
    write_json(DATA / "viainpad.json", {"made": now(), "board": "synth_led_2layer (bench route input)",
                                        "pad": f"{pad} at {pad.pos}", "via": f"{size}/{drill}", "rows": rows})
    shutil.rmtree(home, ignore_errors=True)
    return 0


# --------------------------------------------------------------------------------------------- the evidence file
def table(header: List[str], rows: List[List[object]]) -> List[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    return lines + ["| " + " | ".join(str(cell).replace("|", "\\|").replace("\n", " ") for cell in row) + " |" for row in rows]


def gate_cell(row: dict) -> str:
    """What the gate (salvage with KiCad's verdict on the input, as every backend calls it) did with the new copper."""
    if row.get("error"):
        return "NOT MEASURED: " + row["error"]
    laid, kept = row.get("laid") or {}, row.get("kept") or {}
    said = "; ".join(f"{entry['round']}: " + " / ".join(entry["breaks"]) for entry in row.get("history", []) if entry["breaks"])
    if not laid.get("tracks") and not laid.get("vias"):
        head = "passes" if row.get("ok") else "REJECTED"
    elif row.get("ok") and row.get("all_kept"):
        head = "adopted whole"
    elif row.get("ok"):
        head = (f"adopted after taking off {laid.get('tracks', 0) - kept.get('tracks', 0)} track(s) and "
                f"{laid.get('vias', 0) - kept.get('vias', 0)} via(s)")
    else:
        head = "NOT adopted" + ("" if kept.get("tracks") or kept.get("vias") else " (nothing of the new copper is left)")
    return head + (f" - {said[:330]}" if said else "") + (f" ({'; '.join(row['notes'])[:160]})" if row.get("notes") else "")


def kicad_cell(row: dict) -> str:
    facts = row.get("kicad") or {}
    if facts.get("error"):
        return "not measured: " + facts["error"]
    if not facts:
        return "-"
    before, after = facts.get("errors_before") or {}, facts.get("errors_after") or {}
    more = {kind: f"{before.get(kind, 0)} -> {count}" for kind, count in after.items() if count != before.get(kind, 0)}
    more.update({kind: f"{count} -> 0" for kind, count in before.items() if kind not in after})
    zones = "; ".join(f"{zone['net']} on {zone['layer']}: area {zone['area_change']:+.3f} mm2, pieces {zone['pieces_before']} -> "
                      f"{zone['pieces_after']}" for zone in facts.get("zones", [])) or "no supply or ground zone changed"
    return (f"open {facts.get('open_before')} -> {facts.get('open_after')}; errors "
            + (", ".join(f"{kind} {change}" for kind, change in sorted(more.items())) or "unchanged") + f"; {zones}")


def as_expected(row: dict) -> str:
    """'yes' when the gate did what the accept text asks: `adopted` = it passes and all the new copper is kept;
    `refused: RULE` = the new copper is not adopted as it came (the gate fails, or took copper off) and a break
    of that rule is named. An `observation` is not judged."""
    if row.get("error"):
        return "-"
    wanted = str(row.get("expect", ""))
    if wanted.startswith("observation"):
        return "(observation)"
    laid = row.get("laid") or {}
    nothing_new = not laid.get("tracks") and not laid.get("vias")
    if wanted.startswith("adopted"):
        return "yes" if row.get("ok") and (nothing_new or row.get("all_kept")) else "NO"
    if row.get("ok") and (nothing_new or row.get("all_kept")):
        return "NO"
    said = " ".join(" ".join(entry["breaks"]) for entry in row.get("history", []))
    said += " " + " ".join(f"{entry['rule']} {entry['check']}" for entry in row.get("breaks", []))
    named = [token for token in ("HR-SI-08", "HR-METHOD-08", "HR-OUT-02", "HR-OUT-03") if token in wanted]
    return "yes" if not named or any(token in said for token in named) else "refused, for another reason"


def alone_cell(row: dict) -> str:
    parts = []
    if row.get("judge_alone"):
        parts.append("told which items are new: " + ("ok" if row["judge_alone"]["ok"] else
                                                     "not ok - " + ", ".join(row["judge_alone"]["breaks"])))
    if row.get("judge_blind"):
        parts.append("NOT told: " + ("ok" if row["judge_blind"]["ok"] else
                                     "not ok - " + " / ".join(text[:150] for text in row["judge_blind"]["breaks"])))
    return "; ".join(parts) or "-"


def experiment_table(rows: List[dict]) -> List[str]:
    return table(["Experiment", "Expected", "The gate (as the backends call it)", "As expected",
                  "`judge()` alone on the candidate as it came", "KiCad on the board before and on the candidate",
                  "KiCad on what the gate adopted"],
                 [[row.get("title", ""), row.get("expect", "-"), gate_cell(row), as_expected(row), alone_cell(row),
                   kicad_cell(row), kicad_cell({"kicad": row["kicad_adopted"]}) if row.get("kicad_adopted") else "-"]
                  for row in rows])


def area_rows(rows: List[dict]) -> List[List[object]]:
    """The area a PLANE lost as the gate records it (verdict.rails.planes - what `conclude` writes into the notes of
    a backend result) beside the area KiCad's fill has on the two boards, measured here."""
    found = []
    for row in rows:
        zones = {(zone["net"], zone["layer"]): zone for zone in (row.get("kicad") or {}).get("zones", [])}
        for plane in (row.get("rails") or {}).get("planes", []):
            before, after = plane["area_mm2"]
            mine = zones.get((plane["net"], plane["layer"]))
            mine_after = None if mine is None else round(mine["area_before"] + mine["area_change"], 3)
            found.append([row.get("title", "")[:90], f"{plane['net']} on {plane['layer']}", f"{before} -> {after}",
                          "unchanged" if mine is None else f"{mine['area_before']} -> {mine_after}",
                          "yes" if (mine is None and abs(after - before) < 0.01) or
                          (mine is not None and abs(mine_after - after) < 0.01 and abs(mine["area_before"] - before) < 0.01)
                          else "NO"])
    return found


def builder_tests() -> str:
    """The accept text asks for tests with a region fixture and a plane fixture. They are counted here by name -
    not run (INTERFACES 10, rule 1): what they claim is measured above with experiments of my own."""
    path = ROOT / "pcbx" / "tests" / "test_backend_adopt.py"
    try:
        names = re.findall(r"^\s+def (test_\w+)", path.read_text(encoding="utf-8"), flags=re.M)
    except OSError:
        return "`pcbx/tests/test_backend_adopt.py` could not be read."
    plane = [name for name in names if "plane" in name]
    region = [name for name in names if "region" in name]
    return (f"`pcbx/tests/test_backend_adopt.py` (sha256 `{hashlib.sha256(path.read_bytes()).hexdigest()[:16]}`) holds "
            f"{len(names)} tests; {len(plane)} name a plane (e.g. `{plane[0] if plane else '-'}`), {len(region)} a region "
            f"(e.g. `{region[0] if region else '-'}`). Counted by name, not run by me.")


def call_lines() -> List[str]:
    """Accept point 5: numbers with one backend on synth_g4_6layer.route and video_4layer.route - my own calls
    (bench/verify/b302_backends.py call ... --task B-308), and beside them, as a second observation, what the same
    backend did in the benchmark run external_k300_v2, whose snapshot of 08:30 held the gate BEFORE ruling N-021."""
    lines: List[str] = []
    rows = []
    for path in sorted(DATA.glob("call_*.json")):
        record = read_json(path, {})
        kicad = record.get("kicad") or {}
        first, raw, kept = kicad.get("input") or {}, kicad.get("raw") or {}, kicad.get("adopted") or {}
        earlier = read_json(ROOT / "results" / "runs" / "external_k300_v2" / record.get("backend", "") / record.get("row", "")
                            / "row.json", {})
        earlier_notes = " / ".join(str(note)[:170] for note in ((earlier.get("result") or {}).get("notes") or [])[:2])
        zones = "; ".join(f"{zone['kind']} {zone['net']} on {zone['layer']} ({zone['cover']})"
                          for zone in record.get("supply_zones_of_the_input", []) if zone["kind"] != "ground") or "none"
        rows.append([f"{record.get('backend')} on {record.get('row')} (limit {record.get('time_limit_s')} s, run() "
                     f"{record.get('run_seconds')} s; `_adopt.py` {str((record.get('files') or {}).get('_adopt'))[:8]})",
                     zones,
                     f"open {first.get('open')}, errors {first.get('errors')}",
                     "-" if not raw else f"open {raw.get('open')}, errors {raw.get('errors')}, {raw.get('new_vias')} new vias; "
                     f"of other nets in a supply zone: {raw.get('new_vias_of_other_nets_in_a_supply_zone')}",
                     "nothing adopted (the board stays as it was)" if not kept else
                     f"open {kept.get('open')}, errors {kept.get('errors')}, {kept.get('new_vias')} new vias; of other nets "
                     f"in a supply zone: {kept.get('new_vias_of_other_nets_in_a_supply_zone')}; zones changed: "
                     + ("; ".join(f"{zone['net']} {zone['layer']} area {zone['area_before']} -> {zone['area_after']}, pieces "
                                  f"{zone['pieces_before']} -> {zone['pieces_after']}" for zone in kept.get("zone_changes", []))
                        or "none"),
                     f"{(record.get('result') or {}).get('stripped_nets_count')} nets; "
                     + " / ".join("; ".join(entry["breaks"])[:160] for entry in (record.get("result") or {}).get("history", [])
                                  if entry["breaks"])[:400],
                     " / ".join(note[:230] for note in (record.get("result") or {}).get("notes", [])[:3]),
                     ("-" if not earlier else f"{earlier.get('seconds')} s; {earlier.get('adopted', '')[:40]}; "
                      + earlier_notes)])
    if not rows:
        return ["Not measured: no call of a backend was made for this report (`bench/verify/b302_backends.py call`).", ""]
    lines += table(["My call", "Supply zones of the input (plan + KiCad's fill)", "Input", "The router's own result (raw)",
                    "Adopted board", "Taken off at the gate", "Notes of the result (first three)",
                    "SECOND OBSERVATION, not the proof: the same backend and row in the benchmark run external_k300_v2 "
                    "(gate before N-021)"], rows) + [""]
    return lines


def report_b308(verdict: str, summary: str) -> int:
    data = read_json(DATA / "planes.json", {})
    steps = read_json(DATA / "ladder.json", {})
    cut = read_json(DATA / "pieces.json", {})
    holes = read_json(DATA / "viainpad.json", {})
    measured = {name: str(read_json(DATA / f"{name}.json", {}).get("adopt_sha256", "not recorded"))
                for name in ("planes", "ladder", "pieces", "viainpad")}
    every = [row for entry in data.get("boards", []) for row in entry["rows"]]
    every += [row for step in steps.get("steps", []) for row in step["rows"]] + list(cut.get("rows", []))
    judged = [row for row in every if not row.get("error") and as_expected(row) != "(observation)"]
    misses = [row for row in judged if as_expected(row) != "yes"]
    lines = ["# B-308 - the adoption gate after ruling N-021 (planes and regions): verification by CHECKER-B", "",
             f"Written {now()} by `python bench/verify/b308_gate.py report-b308`. Task B-308 (BUILDER-B); verifier "
             "CHECKER-B (owner's instruction of 2026-12-01 09:58, INTERFACES 10). Accept text: plane / region decided by "
             "`board.supply_planes` (0.80 of the board outline), not by the role of the layer; REGION unchanged (no via "
             "or track of another net on or beside the fill, filled area equal to 0.01 mm2 unless its own net was "
             "routed, one piece, same pads and vias); PLANE: a through via of another net is adopted, a track of "
             "another net in its fill is a break, after KiCad's fill the plane has no more pieces and holds the same "
             "pads and vias, the area it lost is in the result's notes; tests with a region fixture AND a plane "
             "fixture; numbers before / after on synth_g4_6layer.route and video_4layer.route with one backend.", "",
             f"**Verdict: {verdict.upper()}** - {summary}", "",
             f"{len(judged)} experiments with an expectation from the accept text, {len(judged) - len(misses)} as expected, "
             f"{len(misses)} not" + (": " + "; ".join(row.get("title", "")[:80] for row in misses) if misses else "")
             + f"; {sum(1 for row in every if row.get('error'))} could not be made; "
             f"{sum(1 for row in every if as_expected(row) == '(observation)')} observation(s) beyond the accept text.", "",
             "**The region part of this task is superseded** by the owner's refined rule of 2026-12-01 10:27 "
             "(ACCEPTANCE_NOTES N-023, task B-312): what is measured here is the gate as B-308 asks for it, on the file "
             "named at the end; the plane part stays.", "",
             "**How it was measured.** Nothing of the BUILDER's tests was used (`bench/verify/b308_gate.py`). The board "
             "BEFORE is a bench route input (for the ladder: the same board with one zone outline redrawn by my script); "
             "the layer plan is the engine's (`layerplan.plan(project, classify.classify_nets(project))`); plane or "
             "region is decided HERE: the outline of the zone over the outline of the board. New copper - mostly a short "
             "track from an SMD pad to a through via, searched so that `pcbx.route.exact` calls it clean - is written "
             "into a copy of the board file as text, and the gate is asked the way every backend asks it "
             "(`_adopt.conclude`): `_adopt.salvage(before, candidate, new_items, [], layer_plan, work, "
             "before=_adopt.before_state(before, work))`. 'Adopted whole' = the gate passes and every new item is still "
             "there. `judge()` alone was asked about the candidate as it came where the gate took something off before "
             "its first check (told which items are new) and in some experiments without being told (what its "
             "comparison of the two filled boards says by itself). Beside the gate's answer: what KiCad measures on the "
             "board before and on the candidate (DRC errors per type, open connections by its own connectivity, area "
             "and pieces of every supply and ground zone after its fill) and, where the gate kept a part of the new "
             "copper, on a board with exactly that part.", "",
             "## The accept text, point by point", ""]
    ladder_rows = [(step, row) for step in steps.get("steps", []) for row in step["rows"][:1]]
    agree = all((step["kind"] == "plane") == bool(step["foundation_says_plane"]) for step in steps.get("steps", []))
    region_rows = [row for step in steps.get("steps", [])[:1] for row in step["rows"]]
    region_rows += [row for entry in data.get("boards", []) for row in entry["rows"] if row.get("title", "").startswith("REGION")]
    plane_rows = [row for entry in data.get("boards", []) for row in entry["rows"] if row.get("title", "").startswith("PLANE")]
    areas = area_rows(every)
    points = [
        ["plane / region decided by `board.supply_planes` (0.80), not by the role of the layer",
         "`ladder`: the zone +9V of synth_led_6layer on In2.Cu (role power_regions at every step) redrawn over "
         + ", ".join(f"{step['cover']:.4f}" for step in steps.get("steps", [])) + " of the board; `planes`: three boards",
         "; ".join(f"{step['cover']:.4f} = {step['kind']}: via of another net "
                   + ("adopted" if row.get("ok") and row.get("all_kept") else "taken off") + f" ({as_expected(row)})"
                   for step, row in ladder_rows)
         + f". `board.supply_planes` says the same as my own measure at every step: {'yes' if agree else 'NO'}."],
        ["REGION: no via or track of another net on or beside the fill",
         "`ladder` at its lowest step (my region fixture) and `planes` on h743_fc",
         "; ".join(f"{row.get('title', '')[:70]}: {as_expected(row)}" for row in region_rows
                   if str(row.get("expect", "")).startswith("refused")) or "not measured"],
        ["REGION: filled area equal (0.01 mm2) unless its own net was routed, one piece, same pads and vias",
         "a via of the region's own net in its fill; `judge()` not told which items are new on a via of another net",
         "; ".join(f"{row.get('title', '')[:70]}: {as_expected(row)}" for row in region_rows
                   if str(row.get("expect", "")).startswith("adopted")) + ". Not told: "
         + "; ".join(alone_cell(row)[:200] for row in region_rows if row.get("judge_blind"))],
        ["PLANE: a through via of another net is adopted",
         "`planes` (synth_led_6layer 0.887, video_4layer 0.94) and the ladder from 0.80 on",
         "; ".join(f"{row.get('title', '')[:60]}: {as_expected(row)}" for row in plane_rows
                   if str(row.get("expect", "")).startswith("adopted"))],
        ["PLANE: a track of another net in its fill is a break", "`planes`, two boards",
         "; ".join(f"{row.get('title', '')[:60]}: {as_expected(row)}" for row in plane_rows
                   if str(row.get("expect", "")).startswith("refused"))],
        ["PLANE: after KiCad's fill no more pieces than before, the same pads and vias",
         "`pieces`: a fence of through vias with a via of the plane's net beyond it; eight vias round the only pad the "
         "plane holds", "; ".join(f"{row.get('title', '')[:70]}: {as_expected(row)}" for row in cut.get("rows", [])
                                  if str(row.get("expect", "")).startswith("refused"))],
        ["PLANE: the area it lost is in the result's notes",
         "the gate's own record of a plane's area (`verdict.rails.planes`, which `conclude` turns into the note) beside "
         "KiCad's fill measured here; the note itself in a backend result (below)",
         f"{len(areas)} records, {sum(1 for row in areas if row[-1] == 'yes')} equal to KiCad's area to 0.01 mm2"],
        ["tests with a region fixture AND a plane fixture", "counted by name", builder_tests()],
        ["numbers before / after on synth_g4_6layer.route and video_4layer.route with one backend",
         "`bench/verify/b302_backends.py call --task B-308` (my own calls of run())", "see 'With one backend' below"],
    ]
    lines += table(["Accept point", "Measured by", "Result"], points) + [""]
    lines += ["## The limit 0.80 (`ladder`)", "",
              f"Board {steps.get('board')}, zone {steps.get('zone')}: the drawn outline replaced by a rectangle "
              "(left, lower and upper edge as drawn, the right edge moved). 'Cover' is the rectangle over the board "
              "outline, computed here; the fill is KiCad's.", ""]
    lines += table(["Cover", "Mine", "`board.supply_planes`", "Role of the layer in the plan", "Fill as KiCad made it"],
                   [[f"{step['cover']:.6f}", step["kind"], ", ".join(step["foundation_says_plane"]) or "none",
                     step["roles"].get("In2.Cu"),
                     "; ".join(f"{zone['area']} mm2 in {zone['pieces']} piece(s)" for zone in step["measured_on_kicads_fill"])]
                    for step in steps.get("steps", [])]) + [""]
    lines += experiment_table([row for step in steps.get("steps", []) for row in step["rows"]]) + [""]
    for entry in data.get("boards", []):
        lines += [f"## {entry['board']} (`planes`)", "",
                  "Layers by the engine's plan: " + ", ".join(f"{layer} {role}" for layer, role in entry["roles"].items())
                  + ". Supply zones on its power layer, measured on KiCad's fill: "
                  + ("; ".join(f"`{zone['net']}` on {zone['layer']}: outline {zone['cover']} of the board = {zone['kind']}, "
                               f"fill {zone['area']} mm2 in {zone['pieces']} piece(s)" for zone in entry["supply_zones"]) or "none")
                  + ". `board.supply_planes` names as planes: "
                  + ("; ".join(f"{layer}: {', '.join(nets) or 'none'}" for layer, nets in entry["foundation_says_plane"].items())
                     or "-") + ".", ""]
        lines += experiment_table(entry["rows"]) + [""]
    lines += ["## A plane in pieces, a plane without its pad (`pieces`)", "",
              f"Board {cut.get('board')}, {cut.get('zone')} ({cut.get('kind')}, {cut.get('cover')} of the board). The plane "
              "holds one drilled pad of its net (left); its SMD pads are on the right. "
              + (f"Fence: {cut['fence']['vias']} through vias of {cut['fence']['net']} at x = {cut['fence']['x']}." if cut.get("fence")
                 else ""), ""]
    lines += experiment_table(cut.get("rows", [])) + [""]
    lines += ["## The area a plane lost: the gate's record beside KiCad's fill", ""]
    lines += (table(["Experiment", "Plane", "Area before -> after, the gate (mm2)", "KiCad's fill here (mm2)", "Equal to 0.01"],
                    areas) if areas else ["No adopted result with a plane in these experiments."]) + [""]
    lines += ["## With one backend (accept point 5)", ""] + call_lines()
    lines += ["## The hole of a via beside an SMD pad (`viainpad`)", "",
              f"Found on the way (first measured on the gate e42e3647: a hole that exactly touched the pad edge was "
              f"HR-MFG-03 for the gate and no `via_in_pad` for `pcbx.route.exact`). On the file measured now - "
              f"{holes.get('board')}, pad {holes.get('pad')}, via {holes.get('via')}:", ""]
    lines += table(["Hole edge to pad edge (mm)", "`pcbx.route.exact`: via_in_pad", "The gate: HR-MFG-03", "Same answer"],
                   [[f"{row['hole_edge_to_pad_edge_mm']:+.3f}", row["exact_via_in_pad"], row["gate_hole_in_pad"],
                     "yes" if row["exact_via_in_pad"] == row["gate_hole_in_pad"] else "NO"] for row in holes.get("rows", [])]) + [""]
    lines += ["## Observation beyond the accept text", "",
              "The fence alone (first row of `pieces`): every via of the fence is allowed in a plane, and the gate adopts "
              "the whole fence. KiCad removes the part of each plane that is left without a pad or via of its net, so no "
              "plane has more pieces than before - and the supply plane and the ground plane beside it are each left "
              "with about a quarter of their area (the table above and KiCad's column in `pieces`). The lost area of the "
              "supply plane is recorded; of the ground plane the gate records nothing. The accept text of B-308 is "
              "met by this; the owner's words of 2026-12-01 10:27 ('a plane stays one connected piece: no islands or cuts "
              "from vias') read on a plane that KiCad has already cleaned are a question for N-023 / B-312 / K-215, "
              "sent to the coordinator.", "",
              "## Which file was measured", "",
              "`pcbx/route/backends/_adopt.py`, sha256 at each measurement: "
              + "; ".join(f"`{name}` {digest[:16]}" for name, digest in measured.items())
              + f". As it is when this report is written: `{gate_sha256()}`.", "",
              "## Files", "", "- the measurements: `bench/verify/b308_gate.py` (planes | ladder | pieces | viainpad), "
              "`bench/verify/b302_backends.py call`", "- their data: `results/verify_data/B-308/`", ""]
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8", newline="\n")
    print(f"written: {EVIDENCE.relative_to(ROOT).as_posix()} ({len(lines)} lines); {len(judged)} judged experiments, "
          f"{len(misses)} not as expected; measured on {sorted(set(digest[:12] for digest in measured.values()))}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("planes")
    sub.add_parser("ladder")
    sub.add_parser("pieces")
    sub.add_parser("locked")
    sub.add_parser("rails")
    sub.add_parser("viainpad")
    p = sub.add_parser("report-b308")
    p.add_argument("--verdict", default="not decided")
    p.add_argument("--summary", default="")
    args = parser.parse_args(argv)
    if args.command == "planes":
        return planes()
    if args.command == "ladder":
        return ladder()
    if args.command == "pieces":
        return pieces()
    if args.command == "locked":
        return locked()
    if args.command == "rails":
        return rails()
    if args.command == "viainpad":
        return viainpad()
    return report_b308(args.verdict, args.summary)


if __name__ == "__main__":
    sys.exit(main())
