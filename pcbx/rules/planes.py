"""
pcbx.rules.planes - which layers count as a plane beside a conductor (the plane factors of IPC-2152).

    thermal(project, classes, plan) -> {"layers": [...], "evidence": {layer: {...}}, "notes": [...]}
    ground_fill(project, ground_nets) -> {layer: share of the board that KiCad fills with ground copper}
    commitment(plan, ground_shares(filled_input, ground_nets)) -> the ground plane layers the engine promises the
                                                                   judge for its own gate call (D-194; at the end)

A plane halves the width a current needs (IPC-2152: 3 A on 35 um copper is 2.10 mm without and 0.95 mm with a
plane at 0.2 mm), so a layer is counted only when it really is one:

  * a `gnd_plane` layer of the owner's own layer plan (knowledge/boards/<stem>.yaml, <stem>.pcbx.yaml): as named;
  * otherwise a `gnd_plane` layer of the derived plan whose ground zones KiCad fills over at least
    THERMAL_PLANE_FILL of the area where the board allows a copper fill, measured on the board as it is given.

The judge calls a layer a ground plane when the FINISHED board has ground copper over 80 % of that area
(ACCEPTANCE section 6, ACCEPTANCE_NOTES.md N-001). Routing costs copper: on the boards measured (2026-12-01,
KiCad 9.0.6, human original against the same board without tracks and vias) the fill fell from 95.3 to 87.2 %
(h743_fc In1), 89.8 to 82.4 % (In6), 83.7 to 76.6 % (video_4layer In1), 81.8 to 78.1 % (royalblue54l_feather),
96.9 to 93.6 % (public_motormonster In2): 3 to 8 points. THERMAL_PLANE_FILL = 0.86 keeps that margin (ASSUMED
from these five boards). A layer that fails it gets no plane factor - the conductor is laid wider, never narrower.

The fill is KiCad's own, on a scratch copy in which the ground zones keep their islands: on a board without vias
an inner plane touches no pad, and KiCad would remove it as an island although it is the plane the vias will
reach.

WITH THE SWITCH V2-WIDTH-PLANES (task B-211; v1's B-359 / L-731, ACCEPTANCE_NOTES N-001b) that hope is not counted on: A PLANE OF THE
PLAN THAT CARRIES NO GROUND ON THE INPUT IS NO WIDTH PLANE, whoever named it - the owner's plan too. The input is
filled a second time AS ITS ZONES ASK (`ground_fill(..., islands=False)`): a ground zone that no pad, via or track of
its net reaches is removed by KiCad as an island, and a layer that so measures 0.0 gets no plane factor. Whether the
vias of a run reach such a zone is left to chance - esc_rev1.place, ten published samples: five results with In1.Cu
a plane (88 to 92 %), five with 0.0 % and HR-PWR-01 broken on Net-(D1-K), laid 0.470 mm on F.Cu for a plane 0.1 mm
under it where the judge reads 0.60 mm. A conductor sized without the plane is wider, never narrower: it holds on
both results. (pcbx.route.run hands its own gate the same set: `width_planes`.)
"""
from __future__ import annotations

import hashlib
import shutil
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from shapely.ops import unary_union

from .. import improve, kicad, sexpr
from ..board import Board

SWITCH = "V2-WIDTH-PLANES"                  # B-211: a plane of the plan without ground on the input is no width plane
THERMAL_PLANE_FILL = 0.86
PLANE_AREA_SHARE = 0.80           # ACCEPTANCE section 6: a ground plane layer has ground copper over at least 80 %
MM2_PER_IN2 = 645.16
OWNER_SOURCES = ("knowledge/boards/", ".pcbx.yaml")
_cache: Dict[str, Dict[str, float]] = {}


def owner_plan(plan: dict) -> bool:
    """Is the layer plan the owner's own (a file of the owner names it) and not derived from the board?"""
    source = str(plan.get("source", ""))
    return not source.startswith("derived") and any(mark in source for mark in OWNER_SOURCES)


def _keep_islands(board: Board, ground: set) -> int:
    """Set island removal of the filled ground zones to 'never' (in the model of a scratch copy). -> zones changed."""
    changed = 0
    for zone in board.copper_zones:
        if zone.net not in ground:
            continue
        fill = zone.node.child("fill")
        if fill is None or not any(atom.value == "yes" for atom in fill.atoms()):
            continue
        mode = fill.child("island_removal_mode")
        if mode is None:
            fill.append(sexpr.build(["island_removal_mode", 1], indent=0, style=""))
        else:
            mode.set_atoms(1)
        changed += 1
    return changed


def measure(board: Board, ground: set) -> Dict[str, float]:
    """Share of the area where the board allows a copper fill that the SAVED fills of the ground zones cover, per
    copper layer with a ground zone (0.0 when its zones are not filled)."""
    outline = board.outline
    if outline is None or outline.is_empty:
        return {}
    out = {}
    for layer in board.copper_layers:
        zones = [zone for zone in board.copper_zones if zone.net in ground and layer in zone.layers]
        if not zones:
            continue
        shapes = [zone.fill(layer) for zone in zones]
        shapes = [shape for shape in shapes if shape is not None and not shape.is_empty]
        forbidden = [area.outline for area in board.keepouts
                     if layer in area.layers and (area.keepout or {}).get("copperpour") == "not_allowed"
                     and area.outline is not None and not area.outline.is_empty]
        pourable = outline.difference(unary_union(forbidden)) if forbidden else outline
        if not shapes or pourable.is_empty:
            out[layer] = 0.0
            continue
        out[layer] = round(unary_union(shapes).intersection(pourable).area / pourable.area, 4)
    return out


def fillable_area(board: Board, layer: str) -> float:
    """mm2 of the board outline in which the board's own rule areas allow a copper fill on the layer."""
    outline = board.outline
    if outline is None or outline.is_empty:
        return 0.0
    forbidden = [area.outline for area in board.keepouts
                 if layer in area.layers and (area.keepout or {}).get("copperpour") == "not_allowed"
                 and area.outline is not None and not area.outline.is_empty]
    return float((outline.difference(unary_union(forbidden)) if forbidden else outline).area)


def plane_area_in2(board: Board, layer: str) -> float:
    """The plane area the IPC-2152 area factor is read with: PLANE_AREA_SHARE of the fillable area of the layer - the
    least ground copper a ground plane layer has (ACCEPTANCE section 6). The judge takes the measured fill of the
    human board (N-010), which is at least that: the factor used here is never the more favourable one."""
    return round(PLANE_AREA_SHARE * fillable_area(board, layer) / MM2_PER_IN2, 3)


def ground_fill(project, ground_nets, islands: bool = True) -> Dict[str, float]:
    """KiCad's fill of the ground zones of the project's board, islands kept, as a share of the fillable board area
    per layer. Works on a scratch copy in the system's temporary folder; the project is not written.
    `islands=False` (V2-WIDTH-PLANES): the fill AS THE ZONES ASK - a ground zone no pad, via or track of its net reaches is
    removed by KiCad as an island, and its layer measures 0.0.
    Raises pcbx.kicad.KiCadError when KiCad cannot fill."""
    ground = set(ground_nets)
    digest = hashlib.sha256(Path(project.pcb_path).read_bytes()).hexdigest() + "|" + ",".join(sorted(ground))
    if not islands:
        digest += "|as the zones ask"
    if digest in _cache:
        return dict(_cache[digest])
    base = Path(project.dir) / "pcbx_out"
    if any((parent / ".pcbx_run").exists() for parent in (Path(project.dir).resolve(), *Path(project.dir).resolve().parents)):
        base.mkdir(parents=True, exist_ok=True)          # a working copy of a run: its scratch stays in the run folder
        folder = Path(tempfile.mkdtemp(prefix="planes_", dir=base))
    else:
        folder = Path(tempfile.mkdtemp(prefix="pcbx_planes_"))
    try:
        stem = Path(project.pcb_path).stem
        kicad.copy_project_context(project.dir, folder / "in", stem, stem, with_schematic=False)
        (folder / "in").mkdir(parents=True, exist_ok=True)
        (folder / "out").mkdir(parents=True, exist_ok=True)
        for name in (f"{stem}.kicad_pro", f"{stem}.kicad_dru"):
            if (folder / "in" / name).is_file():
                shutil.copyfile(folder / "in" / name, folder / "out" / name)
        board = Board.load(project.pcb_path)
        if islands:
            _keep_islands(board, ground)
        board.save(folder / "in" / f"{stem}.kicad_pcb")
        kicad.refill_zones(folder / "in" / f"{stem}.kicad_pcb", folder / "out" / f"{stem}.kicad_pcb")
        result = measure(Board.load(folder / "out" / f"{stem}.kicad_pcb"), ground)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    _cache[digest] = dict(result)
    return result


def thermal(project, classes: dict, plan: dict) -> dict:
    """The layers that count as a plane for the IPC-2152 factors, with the evidence for each `gnd_plane` layer of the
    plan. -> {"layers": [...], "evidence": {layer: {"accepted", "basis", "ground_fill"}}, "notes": [...]}"""
    candidates = [entry["name"] for entry in plan["layers"] if entry["role"] == "gnd_plane"]
    evidence: Dict[str, dict] = {}
    notes: List[str] = []
    if not candidates:
        return {"layers": [], "evidence": {}, "notes": ["the layer plan has no ground plane: the widths are those of a conductor "
                                                     "without a plane beside it"]}
    empty = _without_ground(project, classes, candidates, notes) if improve.on(SWITCH) else set()
    if owner_plan(plan):
        for layer in candidates:
            if layer in empty:
                evidence[layer] = {"accepted": False, "basis": NO_GROUND, "ground_fill": 0.0}
                continue
            evidence[layer] = {"accepted": True, "basis": f"ground plane of the owner's layer plan ({plan['source']})", "ground_fill": None}
        return {"layers": [layer for layer in candidates if layer not in empty], "evidence": evidence, "notes": notes}
    fills: Optional[Dict[str, float]] = None
    try:
        fills = ground_fill(project, classes.get("ground_nets", []))
    except Exception as error:                     # no KiCad, or a board KiCad cannot fill: no plane factor
        notes.append(f"KiCad's fill could not be measured ({type(error).__name__}: {str(error)[:120]}): no layer is counted as a plane, "
                     "the widths are those of a conductor without one")
    accepted = []
    for layer in candidates:
        share = (fills or {}).get(layer)
        if layer in empty:                                # V2-WIDTH-PLANES: with its islands kept it may fill - as its zones ask it is empty
            evidence[layer] = {"accepted": False, "ground_fill": share, "basis": NO_GROUND}
            continue
        good = share is not None and share >= THERMAL_PLANE_FILL
        evidence[layer] = {"accepted": good, "ground_fill": share,
                           "basis": ("not measured" if share is None else
                                     f"KiCad fills {share * 100:.1f} % of the fillable board area with ground on this layer before routing; "
                                     f"{'at least' if good else 'below'} {THERMAL_PLANE_FILL * 100:.0f} %")}
        if good:
            accepted.append(layer)
        elif share is not None:
            notes.append(f"{layer}: ground fill {share * 100:.1f} % of the fillable board area before routing - below "
                         f"{THERMAL_PLANE_FILL * 100:.0f} %, not counted as a plane for the IPC-2152 factors (it would not reach the "
                         "80 % of a ground plane layer once the board is routed)")
    return {"layers": accepted, "evidence": evidence, "notes": notes}


NO_GROUND = ("no ground on the input: KiCad fills 0.0 % of this layer with ground as its zones ask - no pad, via or track of a "
             "ground net reaches a ground zone there, or it has none (V2-WIDTH-PLANES) - so it is no plane for the IPC-2152 factors")


def _without_ground(project, classes: dict, candidates, notes: List[str]) -> set:
    """V2-WIDTH-PLANES (B-211): the `gnd_plane` layers of the plan that carry NO ground on the input as KiCad fills it (the
    zones' own island removal). Where that fill cannot be made nothing is found, and it is said."""
    try:
        asked = ground_fill(project, classes.get("ground_nets", []), islands=False)
    except Exception as error:                     # no KiCad, or a board KiCad cannot fill
        notes.append(f"KiCad's fill as the zones ask could not be measured ({type(error).__name__}: {str(error)[:120]}): a plane of "
                     f"the plan without ground on the input is not found (V2-WIDTH-PLANES)")
        return set()
    empty = {layer for layer in candidates if float(asked.get(layer) or 0.0) <= 0.0}
    for layer in candidates:
        if layer in empty:
            notes.append(f"{layer}: a ground plane of the plan that carries no ground on the input - KiCad fills 0.0 % of it as "
                         f"its zones ask (a ground zone no pad, via or track of its net reaches is removed as an island): no plane "
                         f"factor for the widths (V2-WIDTH-PLANES); whether the vias of a run reach it is not known before the run")
    return empty


# ----------------------------------------------------------------------------- what the engine promises the judge
# ASSUMED (D-198): 0.86, the margin of THERMAL_PLANE_FILL for the same reason - what the vias of a routed board cost a
# plane. It was chosen with the 21 benchmark boards in view: the inner planes of derived plans measure 81.8 %
# (royalblue54l_feather) and 83.7 % (video_4layer) - both below 80 % as their designers routed them - and from 87.5 %
# (synth_led_6layer) upwards. The holdout boards are its only test.
COMMIT_PLANE_FILL = THERMAL_PLANE_FILL


def ground_nets_of(classes: dict) -> set:
    """The ground nets as the judge reads them from a classification: `ground_nets` and every net of class gnd."""
    nets = set(classes.get("ground_nets") or [])
    nets.update(net for net, record in (classes.get("nets") or {}).items() if (record or {}).get("class") == "gnd")
    return nets


def ground_shares(board: Board, ground) -> Dict[str, float]:
    """The judge's own measure of a ground plane layer (ACCEPTANCE section 6, ACCEPTANCE_NOTES N-001: pcbx.checker.
    context.Context.coverage, `ground_share_of_allowed`), per copper layer and not rounded: the share of the area where
    the board allows a copper fill that the SAVED fills of the ground zones cover (0.0 for a layer without ground
    fill). `board` has to come as KiCad filled it WITH the island removal its zones ask for - for the promise of a run
    that is the judge's own fill of the run's input (pcbx.gate.before_state), not `ground_fill` above."""
    ground = set(ground)
    out = {layer: 0.0 for layer in board.copper_layers}
    outline = board.outline
    if outline is None or outline.is_empty or outline.area <= 0:
        return out
    for layer in board.copper_layers:
        fills = [zone.fill(layer) for zone in board.copper_zones if zone.net in ground and layer in zone.layers]
        fills = [fill for fill in fills if fill is not None and not fill.is_empty]
        if not fills:
            continue
        copper = unary_union(fills)
        if not copper.is_valid:
            copper = copper.buffer(0)
        forbidden = [area.outline for area in board.keepouts
                     if layer in getattr(area, "active_layers", area.layers)
                     and (area.keepout or {}).get("copperpour") == "not_allowed"
                     and area.outline is not None and not area.outline.is_empty]
        allowed = outline.difference(unary_union(forbidden)) if forbidden else outline
        if allowed.area > 0:
            out[layer] = float(copper.intersection(allowed).area / allowed.area)
    return out


def commitment(plan: dict, shares: Dict[str, float]) -> dict:
    """What of the plan's ground the engine PROMISES the judge in its own gate call (D-194, task B-317): the layers
    that have to be ground planes on the result, `planes={"plane_layers": [...], "frees": False}` of pcbx.gate.judge.

    `shares` = ground_shares() of the judge's fill of the run's input. Of the layers the plan relies on
    (pcbx.layerplan.carrying: role gnd_plane, and the reference of every layer of role `signal`) one is promised when
    it is there and can be kept:
      * a layer that is no ground plane on KiCad's fill of the INPUT - ground over less than 80 % of the fillable
        area - was never one: no copper of a run loses it and no router cures it (D-194 a2). 0.0 % says more: a ground
        zone no pad or via of its net reaches is removed by KiCad as an island (esc_rev1 In1.Cu);
      * a `gnd_plane` layer of a DERIVED plan is promised from COMMIT_PLANE_FILL on (ASSUMED, see there). An inner plane loses an antipad
        to every via of the board - 3 to 8 points on the boards measured (module text) -, so below that margin the
        routed board does not hold the 80 %: royalblue54l_feather has 81.8 % on the input, 78.1 % as its designer
        routed it and 79.2 % as K-301 routed it. The layer keeps its role (no signal track is laid on it); the engine
        only does not promise what it cannot keep - as `thermal` gives its widths no plane factor for the same reason;
      * a `gnd_plane` layer of the owner's own plan is promised as named;
      * the reference of a `signal` layer that is no `gnd_plane` - the pour side of a two-layer board, an outer pour
        beside an inner signal layer - is promised as it is: what such a layer loses is mostly what a router chooses
        to lay ON it (public_rp2040_minimal B.Cu: 84.8 % on the input, 81.8 % with 10 % of the tracks on it, 73.2 %
        with 47 %).
    -> {"layers": the promised layers in stack order, "relied": layerplan.carrying(plan), "minimum": 0.8,
        "margin": 0.86, "evidence": {layer: {"promised", "role", "ground_fill", "basis"}}, "notes": [...]}"""
    from .. import layerplan
    entries = {entry["name"]: entry for entry in plan.get("layers", [])}
    relied = layerplan.carrying(plan)
    owner = owner_plan(plan)
    layers: List[str] = []
    evidence: Dict[str, dict] = {}
    notes: List[str] = []
    for layer in relied:
        share = float(shares.get(layer, 0.0))
        role = entries[layer]["role"]
        over = [entry["name"] for entry in plan["layers"] if entry.get("role") == "signal" and entry.get("reference") == layer]
        what = ("ground plane of the plan" if role == "gnd_plane" else f"{role} layer") \
            + (f", the reference of {', '.join(over)}" if over else "")
        filled = f"KiCad fills {share * 100:.1f} % of the fillable board area with ground on the input"
        if share < PLANE_AREA_SHARE:
            promised = False
            basis = (f"never a plane: {filled}, below {PLANE_AREA_SHARE * 100:.0f} %"
                     + (" - its ground zones are not filled at all (KiCad removes a zone that no pad or via of its net reaches "
                        "as an island)" if share <= 0.0 else ""))
            notes.append(f"{layer} ({what}) is no ground plane on the input - {filled}: nothing is promised for it and "
                         f"nothing laid in this run can lose it")
        elif role == "gnd_plane" and not owner and share < COMMIT_PLANE_FILL:
            promised = False
            basis = (f"not promised: {filled}, below {COMMIT_PLANE_FILL * 100:.0f} % (ASSUMED margin) - the vias of a routed board "
                     f"take 3 to 8 points of an inner plane, it would not stay at {PLANE_AREA_SHARE * 100:.0f} %")
            notes.append(f"{layer} ({what}): {filled} - below {COMMIT_PLANE_FILL * 100:.0f} % (ASSUMED margin), so the engine does not promise "
                         f"the judge that it stays a ground plane ({PLANE_AREA_SHARE * 100:.0f} %) once the board is routed; "
                         f"it keeps its role, no signal track is laid on it")
        else:
            promised = True
            basis = (f"ground plane of the owner's layer plan ({plan.get('source')}); {filled}" if role == "gnd_plane" and owner
                     else f"{filled}" + (f", at least {COMMIT_PLANE_FILL * 100:.0f} %" if role == "gnd_plane" else
                                         f", at least {PLANE_AREA_SHARE * 100:.0f} %: a layer the router itself decides what to lay on"))
            layers.append(layer)
        evidence[layer] = {"promised": promised, "role": role, "ground_fill": round(share, 4), "basis": basis}
    return {"layers": layers, "relied": relied, "minimum": PLANE_AREA_SHARE, "margin": COMMIT_PLANE_FILL,
            "evidence": evidence, "notes": notes}
