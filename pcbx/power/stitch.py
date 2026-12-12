"""
pcbx.power.stitch - the board job pays the via debt of its pours (task B-314, the coordinator's D-064; switch
V2-POUR-STITCH).

    owed = debts(router)                       # what the judge reads today: the layer changes with fewer vias than needed
    paid = stitch(router, deadline=None)       # vias of the net added IN the pieces' own fill until the count is met

THE DEBT. A layer change of a net with a current needs as many vias as that current asks (HR-PWR-01 (c), the judge's
E11), and the vias between ONE PIECE OF COPPER and the rest count together (ACCEPTANCE_NOTES N-019c): an outer pour
of ground that a plane holds by the vias of its pads is read as one layer change of the current that can flow
between the pour and the plane. An area cannot settle that count - its proof gives every pad of a plane's net ONE via
and puts the count off to the board job (pcbx.fanout.first `counts_put_off`, the proof's `gate.put_off`; measured on
the CHECKER's area esc_gate_driver, 2026-12-07: 6 vias where the judge reads 24.7 A, 16 needed). At the board job
the areas' copper is locked: nothing of it can be taken back, so what is missing is ADDED.

HOW. The reading is the judge's own, not a second model: pcbx.checker.checks_current.CopperGraph of the net on the
board as the router has it (pcbx.route.power.JudgeView: KiCad's saved fill less the copper of other nets laid
since), `judged_via_groups()`, and THE JUDGE'S OWN COUNT of the vias that current asks (`needs`: what
checks_current.check_e11 computes - reference_calc().via_count of the group's current at its smallest drill, 18 um
of plating, 10 K - and not the router's `vias_needed`, which reads rules.json: where the two differ the board is
held against the judge's; D-073: when the judge follows Kirchhoff at closed parts, K-029, the groups and their
currents change HERE with it, because they are read there). For a group that has
fewer vias than it needs, the pieces of copper EVERY via of the group stands on are its `bodies` (what hangs
together without any via: CopperGraph.bodies). A new via that stands in the fill of each of those pieces joins the
same pieces - it is one more via of that layer change. So the sites are the places where the fills of all the
group's bodies lie over each other, each shrunk by the via's land (the via stands IN the fill); they are asked on a
lattice, the one that lies FARTHEST from every via of the net first (stitching spreads, it does not cluster), each
by the router's own exact check with its guards (clearances, holes, rule areas, pads - no via in a pad the owner
does not allow -, a plane or a region of another net that would be cut, HR-SI-08, the reference of a fast net,
HR-SI-02, the closed ground of proven areas where the router is the board job's). What passes is laid through v1's
Transaction; then the net is read again (the groups change when vias come), three rounds at most.

WHAT IT DOES NOT DO, and says: a group one of whose bodies has no fill (a via between two pieces of TRACK: that is
a conductor's own layer change - a group of vias at one place, BUILDER-C's B-312) is named with `why` and left; a
piece without a legal place for the vias it owes is named with what is missing - never silently. Nothing that
stands on the board is moved or removed.

A PARTED POUR IS JOINED AGAIN BY A VIA (task B-330, switch V2-POUR-REJOIN - asked by the caller, `rejoin_on()`). Copper
of a run that runs through a pour parts it: the piece that is cut off hangs on its pads alone and is one open
connection more (HR-OUT-02; the floor, 2026-12-10: foc_g431.route 96 of 127 open rows end `cuts_ground_pour`, GND 7 ->
8 at every judgement). The mend may not join it by a TRACK where the net carries a current no track is wide enough for,
and so the copper that parted it went, judgement after judgement. A pour is joined to its net by VIAS: where the
piece's own fill lies over fill of the same net that belongs to ANOTHER piece of the net - a plane under an outer
pour - ONE via there makes the two one (`rejoin`: the judge's graph says which pieces there are, `components()`; the
sites are those of the stitching, the farthest from the net's vias first, each by the router's exact check with its
guards), and then `stitch` pays the count that layer change's current asks. THE REST OF THE NET is the piece with the
most pads (the larger fill among equals); every other piece that has fill of its own is asked, the same piece once.
What cannot be joined is said with the piece and why - THE REASON THAT STOPPED THE VIA (B-338): no fill of the net lies
over it; another net's pour lies wherever it does; the room there holds no point of the lattice the sites are asked on;
or no site passes the exact check (with what the check held against the first).

NO VIA IN ANOTHER NET'S POUR (B-330; measured on foc_g431.route, 2026-12-10, the first pair of the switch: of the 57
vias of three joins one stood in /inverter/V's fill on In1.Cu and In2.Cu and a row of them in the pour of /current
sensing/U on B.Cu - "neck in the fill towards pad Q1.3 ... would have 0.000 mm where the input has 3.391 mm"; the
reading before the judge took six off, the next mend's stitch laid vias there again, and the judge read HR-PWR-01
where the run without the switch had none). A via of the stitch or of a join passes EVERY copper layer, and KiCad's
next fill cuts its hole out of whatever pour lies there. The router's guard estimates that at the pads it watches,
one candidate at a time (pcbx.route.power.Squeeze: "the judge has the last word"); a row of stitching vias is how a
pour is cut (N-023f). So a site is a place where the via's land, grown by the clearance a zone keeps to it, touches
NO FILL OF ANOTHER NET on any layer (`_foreign`): every other pour stays as KiCad filled it. Where another net's pour
lies under all of a piece, the piece gets no via, and that is what its row says.

A JOIN THAT CANNOT PAY ITS COUNT IS TAKEN BACK (B-330). One via where the net's current asks for twenty is a break
the judge reads (HR-PWR-01 (c), E11) in the place of the open connection it mended. So the count of a join is paid AT
ONCE, piece by piece (`stitch` for that net), and where the judge's reading still owes vias at that join, the join
and every via laid for it go again: the board is as it was before the piece was asked, the row says
`taken_back: true` and why, and the caller does not ask that piece again (`skip`: pieces named by their pads).

    parted(router, nets=None) -> [{"net", "pads": [the pads on the piece], "layers": [where it has fill], "area_mm2",
                                   "over": can a via reach other fill of the net from it (a site exists)}]
    rejoin(router, nets=None, deadline=None, skip=None) -> {"rows": [{"net", "pads", "layers", "area_mm2", "at": [x, y]
                                   of the via that stands | None, "taken_back": bool, "said"}], "uuids": {uuid of every
                                   via that stands, the stitch's too}, "added": n vias of `rejoin` itself, "joined":
                                   {net: pieces fewer than before}, "stitched": {"rows", "added", "uuids", "left",
                                   "rounds", "seconds"} of the joins that stand - `stitch`'s own keys, `left` the last
                                   reading | None, "seconds"}

    debts(router, nets=None) -> [{"net", "at": [x, y] of the group's first via, "have", "needs", "owes", "amps", "why": the
                                  judge's own, "pads": [the pads with a current on the piece the judge named],
                                  "bodies": how many pieces of copper the group joins, "fills": how many of them
                                  have fill of their own, "vias": [[x, y] of every via of the group]}]
    stitch(router, nets=None, deadline=None) -> {"rows": [{"net", "at": the group's first via, "pads": the pads the
                                  judge names for it, "amps", "needs", "had", "added": [[x, y]], "have", "met":
                                  bool, "why", "said"} - ONE ROW A DEBT, named by the vias its group had before the
                                  call: two debts can share their first via, and each has its own row], "left":
                                  `debts` of the board as it stands afterwards - the judge's reading, the last word
                                  -, "uuids": {uuid of every via laid}, "added": n, "rounds": n, "seconds"}
"""
from __future__ import annotations

import math
import time
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .. import improve

SWITCH = "V2-POUR-STITCH"
REJOIN = "V2-POUR-REJOIN"       # B-330: a piece of a pour that copper of the run parted is joined again by a via
ROUNDS = 3                      # the net is read again after the vias of a round are laid: so often at most
PIECES_MOST = 24                # ASSUMED: so many pieces of one net are asked in one call of `rejoin` (the bound is work)
LATTICE_MM = 0.5                # ASSUMED: the sites of a piece are asked on a lattice this wide (a via with its clearance
#                                 takes about 1 mm: two sites a via - finer than the vias can stand, far fewer than cells)
Pt = Tuple[float, float]


def on() -> bool:
    return bool(improve.on(SWITCH))


def rejoin_on() -> bool:
    return bool(improve.on(REJOIN))


def _graph(router, net: str):
    from ..checker import checks_current
    from ..route import power as power_module
    return checks_current.CopperGraph(power_module.JudgeView(router, net), net)


def needs(graph, group: dict) -> int:
    """How many vias the judge asks of this layer change - its own count (checks_current.check_e11): the vias the
    group's current needs at the smallest drill of the group."""
    from ..checker import checks_current
    drill = min(float(graph.vias[number].drill) for number in group["vias"])
    return int(checks_current.reference_calc().via_count(float(group["amps"]), drill, checks_current.PLATING_UM,
                                                         checks_current.DT_K))


def _nets(router, nets: Optional[Sequence[str]]) -> List[str]:
    """The nets with a current that have a via on the board (`nets`: only these)."""
    with_vias = {via.net for via in router.board.vias}
    wanted = with_vias if nets is None else (set(nets) & with_vias)
    return sorted(net for net in wanted if net and (router.rules_json["nets"].get(net) or {}).get("amps"))


def _owed(router, net: str, graph) -> List[dict]:
    """The groups of vias of `net` that are fewer than their current needs, each with the pieces of copper it joins:
    [{"group": the judge's row, "needs", "nodes": the via nodes, "bodies": [body label], "shapes": [the fill of each
    body that has any: {layer: polygon}]}]."""
    if not graph.vias:
        return []
    groups, _idle = graph.judged_via_groups()
    label, members = graph.bodies()
    found = []
    for group in groups:
        asked = needs(graph, group)
        if len(group["vias"]) >= asked:
            continue
        nodes = [graph.index[("via", number)] for number in group["vias"]]
        common: Optional[set] = None
        for node in nodes:
            touched = {label[other] for other, _edge in graph.adjacent[node] if label[other] != -1}
            common = touched if common is None else (common & touched)
        bodies = sorted(common or ())
        shapes = []
        for body in bodies:
            by_layer: Dict[str, list] = {}
            for node in members[body]:
                key = graph.nodes[node]
                if key[0] == "piece":
                    layer, polygon, _zone = graph.pieces[key[1]]
                    by_layer.setdefault(layer, []).append(polygon)
            if by_layer:
                shapes.append(by_layer)
        found.append({"group": group, "needs": asked, "nodes": nodes, "bodies": bodies, "shapes": shapes})
    return found


def debts(router, nets: Optional[Sequence[str]] = None) -> List[dict]:
    """What the judge reads on the board as it stands (the module text). Nothing is changed."""
    rows: List[dict] = []
    for net in _nets(router, nets):
        graph = _graph(router, net)
        for entry in _owed(router, net, graph):
            group = entry["group"]
            first = graph.vias[group["vias"][0]]
            rows.append({"net": net, "at": [round(float(first.x), 4), round(float(first.y), 4)], "have": len(group["vias"]),
                         "needs": entry["needs"], "owes": entry["needs"] - len(group["vias"]), "amps": float(group["amps"]),
                         "why": group["why"],
                         "pads": list(group.get("pads") or []), "bodies": len(entry["bodies"]), "fills": len(entry["shapes"]),
                         "vias": [[round(float(graph.vias[number].x), 4), round(float(graph.vias[number].y), 4)]
                                  for number in group["vias"]]})
    return rows


FOREIGN_SAID = ("another net's pour lies on a layer the via would pass wherever the fills of its pieces lie over each "
                "other - KiCad would cut the via's hole out of that pour (no via in another net's pour)")


def _foreign(router, net: str, size: float):
    """Where a via of `net` would cut into ANOTHER net's pour (the module text): the fill of every zone of another net
    on every copper layer - a via of the stitch passes them all -, grown by the via's land and the clearance that zone
    keeps to it (the largest of the zone's own, this net's and that net's: what pcbx.route.power.fills_of_today cuts
    out for a via). A site outside it leaves every other pour as KiCad filled it. None: no other net has fill here.
    Kept on the router while it stands on this board (the fills are the ones KiCad saved: no copper the router lays
    changes them)."""
    from shapely.ops import unary_union
    cache = router.__dict__.setdefault("_stitch_foreign", {})
    key = (id(router.board), net, round(float(size), 4))
    if key not in cache:
        own = float(router.parameters(net)["clearance"])
        clearances: Dict[str, float] = {}
        grown = []
        for zone in router.board.copper_zones:
            if zone.net == net:
                continue
            if zone.net not in clearances:
                clearances[zone.net] = float(router.parameters(zone.net)["clearance"]) if zone.net else own
            reach = size / 2.0 + max(float(zone.clearance) if zone.clearance is not None else 0.0, own, clearances[zone.net])
            for layer in zone.layers:
                fill = zone.fill(layer)
                if fill is not None and not fill.is_empty:
                    grown.append(fill.buffer(reach))
        cache[key] = unary_union(grown) if grown else None
    return cache[key]


def _sites(router, net: str, entry: dict, size: float, told: Optional[dict] = None) -> List[Pt]:
    """The places where a via of `size` stands IN the fill of every body of the group and touches no fill of another
    net on any layer (`_foreign`) - on the lattice, in the order of the grid (y, then x); [] where fewer than two of
    its bodies have fill, where their fills lie nowhere over each other, where they do so only in or beside another
    net's pour (`told["foreign"]` is True then), or where that room holds no point of the lattice (B-338:
    `told["lattice"]` is its area in mm2 then) - the caller says which it was."""
    from shapely.ops import unary_union
    from ..route.grid import rasterise
    if len(entry["shapes"]) < 2 or len(entry["shapes"]) < len(entry["bodies"]):
        return []
    region = None
    for by_layer in entry["shapes"]:                      # a body: its fill on any of its layers, the land inside it
        own = unary_union([polygon.buffer(-(size / 2.0)) for polygons in by_layer.values() for polygon in polygons])
        region = own if region is None else region.intersection(own)
        if region.is_empty:
            return []
    foreign = _foreign(router, net, size)
    if foreign is not None:
        region = region.difference(foreign)
        if region.is_empty:
            if told is not None:
                told["foreign"] = True
            return []
    parts = [part for part in getattr(region, "geoms", [region]) if part.geom_type in ("Polygon", "MultiPolygon") and not part.is_empty]
    if not parts:
        return []
    grid = router.grid
    room = unary_union(parts)
    cells = rasterise(room, grid)
    every = max(1, int(round(LATTICE_MM / grid.step)))
    ys, xs = np.nonzero(cells)
    found = [grid.xy(int(ix), int(iy)) for iy, ix in zip(ys.tolist(), xs.tolist())
             if (int(iy) + grid.iy0) % every == 0 and (int(ix) + grid.ix0) % every == 0]
    if not found and told is not None:                    # B-338: the room IS there - no point of the lattice lies in it
        told["lattice"] = round(float(room.area), 4)
    return found


def _off_the_lattice(area: float) -> str:
    """B-338 (CHECKER-2 on B-330, the owner's H743: a piece with 0.247 mm2 of such room, 103 cells of the grid and none
    of them a lattice point, was said to have NO fill over it): the true reason of a row whose room holds no site."""
    return (f"the fills lie over each other with room for a via's land ({float(area):g} mm2 outside every other net's "
            f"pour), but no point of the {LATTICE_MM:g} mm lattice the sites are asked on lies in it")


def _first_problem(problems) -> str:
    """What the exact check holds against a site, in a few words: the first problem's type and what it names."""
    first = problems[0] if problems else None
    if not isinstance(first, dict):
        return str(first)[:80] if first is not None else ""
    return (str(first.get("type") or "refused") + (f" against {first['other']}" if first.get("other") else ""))[:120]


def _farthest_first(sites: Sequence[Pt], taken: Sequence[Pt]):
    """The sites one by one, each time the one that lies farthest from every place in `taken` (which grows by what the
    caller sends back: `generator.send((x, y))` after a via was laid there); equal distances: the smaller (y, x)."""
    left = list(sites)
    if not left:
        return
    points = np.array(left, dtype=float).reshape(-1, 2)
    nearest = np.full(len(left), np.inf)
    for x, y in taken:
        np.minimum(nearest, np.hypot(points[:, 0] - x, points[:, 1] - y), out=nearest)
    alive = np.ones(len(left), dtype=bool)
    while alive.any():
        order = np.lexsort((points[:, 0], points[:, 1], -np.where(alive, nearest, -np.inf)))
        number = int(order[0])
        alive[number] = False
        laid = yield left[number]
        if laid is not None:
            np.minimum(nearest, np.hypot(points[:, 0] - laid[0], points[:, 1] - laid[1]), out=nearest)


def _owed_by_group(rows: Sequence[dict], net: str, without: Sequence[Sequence[float]] = ()) -> Dict[frozenset, int]:
    """{the vias of a group that owes, as a set of places - less the places in `without`: how many vias it owes} for the
    debts of `net`: what names a layer change from one reading of the board to the next while vias are added to it."""
    new = {(round(float(x), 3), round(float(y), 3)) for x, y in without}
    found: Dict[frozenset, int] = {}
    for row in rows:
        if row["net"] == net:
            key = frozenset((round(float(x), 3), round(float(y), 3)) for x, y in row["vias"]) - new
            found[key] = max(found.get(key, 0), int(row["owes"]))
    return found


def _group_key(net: str, graph, group: dict, laid: set) -> tuple:
    """What names a debt over the rounds of ONE call: its net and the vias of its group that stood before the call
    (`laid`: the places of the vias this call added). NOT the group's first via: two debts can share it - CHECKER-2 on
    the designer's own esc_rev1, 2026-12-10: GND 14 of 18 and 11 of 18 vias at one place, eleven vias and the first
    one in common, and the report had ONE row with the first debt's figures and the second's sentence."""
    places = frozenset((round(float(graph.vias[number].x), 3), round(float(graph.vias[number].y), 3)) for number in group["vias"])
    return (net, places - laid)


def stitch(router, nets: Optional[Sequence[str]] = None, deadline: Optional[float] = None) -> dict:
    """Pay the via debt of the pours of a board (the module text). `router`: the pcbx.route Router that stands on the
    board (the board job's: under a closure the ground of proven areas is closed to it, and so to these vias); `nets`:
    only these; `deadline`: a value of time.perf_counter() - what is not begun before it is named as not begun.
    The caller decides whether the switch is on (`on()`); the function itself lays whenever it is called."""
    from ..route.core import Transaction
    started = time.perf_counter()
    out = {"rows": [], "left": [], "uuids": set(), "added": 0, "rounds": 0, "seconds": 0.0}
    rows: Dict[tuple, dict] = {}                           # `_group_key` -> its row: one row a debt, over the rounds
    laid_places: set = set()                               # where this call added a via
    for round_number in range(ROUNDS):
        laid_now = 0
        for net in _nets(router, nets):
            graph = _graph(router, net)
            owed = _owed(router, net, graph)
            if not owed:
                continue
            size, drill = float(router.parameters(net)["via"][0]), float(router.parameters(net)["via"][1])
            everywhere = [(float(via.x), float(via.y)) for via in router.board.vias if via.net == net]
            for entry in owed:
                group = entry["group"]
                first = graph.vias[group["vias"][0]]
                key = _group_key(net, graph, group, laid_places)
                row = rows.get(key)
                if row is None:
                    row = rows[key] = {"net": net, "at": [round(float(first.x), 4), round(float(first.y), 4)],
                                       "amps": float(group["amps"]), "needs": entry["needs"], "had": len(key[1]), "added": [],
                                       "have": len(group["vias"]), "met": False, "why": group["why"],
                                       "pads": list(group.get("pads") or []), "said": ""}
                    out["rows"].append(row)
                row.update(needs=entry["needs"], have=len(group["vias"]), amps=float(group["amps"]))
                missing = entry["needs"] - len(group["vias"])
                if deadline is not None and time.perf_counter() >= float(deadline):
                    row["said"] = f"not begun: the caller's time was over - {missing} via(s) are still owed"
                    continue
                told: dict = {}
                sites = _sites(router, net, entry, size, told)
                if not sites:
                    row["said"] = (f"{missing} via(s) are owed and none is added here: "
                                   + ("the layer change joins pieces of track, not two fills - a group of vias at one place is the "
                                      "conductor's own (B-312)" if len(entry["shapes"]) < 2 or len(entry["shapes"]) < len(entry["bodies"])
                                      else FOREIGN_SAID if told.get("foreign")
                                      else _off_the_lattice(told["lattice"]) if told.get("lattice") is not None
                                      else "the fills of its pieces lie nowhere over each other with room for a via's land"))
                    continue
                chooser = _farthest_first(sites, everywhere)
                at = next(chooser, None)
                while at is not None and missing > 0:
                    candidate = {"kind": "via", "net": net, "at": (float(at[0]), float(at[1])), "size": size, "drill": drill}
                    sent = None
                    if not router._problems([candidate]):
                        transaction = Transaction(router)
                        transaction.lay([candidate])
                        for item in transaction.commit():
                            out["uuids"].add(item.uuid)
                            laid_places.add((round(float(item.x), 3), round(float(item.y), 3)))
                        row["added"].append([round(float(at[0]), 4), round(float(at[1]), 4)])
                        everywhere.append((float(at[0]), float(at[1])))
                        missing -= 1
                        laid_now += 1
                        sent = (float(at[0]), float(at[1]))
                    try:
                        at = chooser.send(sent)
                    except StopIteration:
                        at = None
                if missing > 0:
                    row["said"] = (f"{missing} via(s) are still owed: no further place in the piece's own fill passes the exact "
                                   f"check ({len(sites)} asked)")
        out["rounds"] = round_number + 1
        out["added"] += laid_now
        if not laid_now:
            break
    # THE LAST WORD IS THE JUDGE'S: the board as it stands now, read once more. `left` is that reading; a row is `met`
    # where no debt is left for ITS group (named as above: the vias it had before the call) - `left` is what counts,
    # the rows say what was done
    out["left"] = debts(router, nets) if out["rows"] else []
    owing = set()
    for net in sorted({row["net"] for row in out["rows"]}):
        owing |= {(net, places) for places in _owed_by_group(out["left"], net, without=laid_places)}
    for key, row in rows.items():
        row["have"] = row["had"] + len(row["added"])
        row["met"] = key not in owing and row["have"] >= row["needs"]
        if row["met"]:
            row["said"] = ""
    out["seconds"] = round(time.perf_counter() - started, 3)
    return out


# ------------------------------------------------------------------------- a parted pour, joined again (B-330)
def _pieces_of_the_net(graph) -> Tuple[Optional[int], List[dict]]:
    """The pieces of a net as the judge's graph has them (`components()`: what hangs together, vias included) ->
    (the piece that is THE REST OF THE NET - the most pads, the larger fill among equals, then the first -, [every
    piece: {"component", "pads": [names], "fill": {layer: [polygons]}, "area": mm2 of its fill, "key": what names
    the piece from one reading of the board to the next - its pads, its layers and the size of its fill}])."""
    label, pads = graph.components()
    fills: Dict[int, Dict[str, list]] = {}
    for number, (layer, polygon, _zone) in enumerate(graph.pieces):
        fills.setdefault(label[graph.index[("piece", number)]], {}).setdefault(layer, []).append(polygon)
    pieces: List[dict] = []
    for component in sorted(set(pads) | set(fills)):
        names = sorted(str(graph.pad_of[node].name) for node in pads.get(component) or ())
        by_layer = fills.get(component) or {}
        area = float(sum(polygon.area for polygons in by_layer.values() for polygon in polygons))
        pieces.append({"component": component, "pads": names, "fill": by_layer, "area": area,
                       "key": (tuple(names), tuple(sorted(by_layer)), round(area, 2))})
    if not pieces:
        return None, []
    rest = max(pieces, key=lambda piece: (len(piece["pads"]), piece["area"], -piece["component"]))
    return rest["component"], pieces


def _over(pieces: Sequence[dict], piece: dict) -> Dict[str, list]:
    """The fill of every OTHER piece of the net, by layer: what a via in `piece` can land on."""
    others: Dict[str, list] = {}
    for other in pieces:
        if other["component"] != piece["component"]:
            for layer, polygons in other["fill"].items():
                others.setdefault(layer, []).extend(polygons)
    return others


def _with_fill(router, nets: Optional[Sequence[str]]) -> List[str]:
    """The nets that have a zone on the board (`nets`: only these) - with or without a current: a parted pour is an
    open connection either way."""
    zoned = {zone.net for zone in router.board.copper_zones if zone.net}
    return sorted(zoned if nets is None else (set(nets) & zoned))


def parted(router, nets: Optional[Sequence[str]] = None) -> List[dict]:
    """The pieces of pour that have no way to the rest of their net on the board as it stands - a reading (the
    judge's graph), nothing is changed. `over`: a via of the net's own size has a place in the piece's fill over fill
    of another piece of the net (before the exact check)."""
    rows: List[dict] = []
    for net in _with_fill(router, nets):
        graph = _graph(router, net)
        rest, pieces = _pieces_of_the_net(graph)
        size = float(router.parameters(net)["via"][0])
        for piece in pieces:
            if piece["component"] == rest or not piece["fill"]:
                continue
            sites = _sites(router, net, {"shapes": [piece["fill"], _over(pieces, piece)], "bodies": [0, 1]}, size) \
                if _over(pieces, piece) else []
            rows.append({"net": net, "pads": list(piece["pads"]), "layers": sorted(piece["fill"]),
                         "area_mm2": round(piece["area"], 3), "over": bool(sites)})
    return rows


def _take_back(router, uuids) -> int:
    """Take the vias with these uuids off the board again - they were laid in this call - and bring the router's
    indexes in step with the board (pcbx.route.ripup.refresh). -> how many went."""
    from ..route import ripup
    by_uuid = {item.uuid: item for item in router.laid}
    gone = 0
    for uuid in sorted(uuids):                               # one order in every process (a set of strings has none)
        item = by_uuid.get(uuid)
        if item is not None:
            router.board.remove(item)
            gone += 1
    if gone:
        ripup.refresh(router)
    return gone


def rejoin(router, nets: Optional[Sequence[str]] = None, deadline: Optional[float] = None,
           skip: Optional[Sequence[Sequence[str]]] = None) -> dict:
    """Join the parted pieces of the pours of a board to their nets again, ONE via a piece, and pay the count of the
    layer change each makes AT ONCE (the module text). `router`: the Router that stands on the board KiCad filled last
    (the mend's: it sees what the pours join now); `nets`: only these; `deadline`: a value of time.perf_counter() - a
    piece that is not begun before it is named as not begun; `skip`: pieces that are not asked, each named by its
    pads (what an earlier call returned with `taken_back`). A join whose count cannot be paid is taken back with every
    via laid for it. The caller decides whether the switch is on (`rejoin_on()`)."""
    from ..route.core import Transaction
    started = time.perf_counter()
    out = {"rows": [], "uuids": set(), "added": 0, "joined": {}, "stitched": None, "seconds": 0.0}
    skipped = {tuple(pads) for pads in (skip or ())}
    paid = {"rows": [], "added": 0, "uuids": set(), "left": [], "rounds": 0, "seconds": 0.0}
    for net in _with_fill(router, nets):
        size, drill = float(router.parameters(net)["via"][0]), float(router.parameters(net)["via"][1])
        asked: set = set()                                    # the pieces that had their turn and got no via: once
        first_count: Optional[int] = None
        stands = False
        owed_before: Optional[Dict[frozenset, int]] = None    # the debts of the net before a join, read when one is made
        for _turn in range(PIECES_MOST):
            graph = _graph(router, net)
            rest, pieces = _pieces_of_the_net(graph)
            if first_count is None:
                first_count = len(pieces)
            waiting = [piece for piece in pieces if piece["component"] != rest and piece["fill"] and piece["key"] not in asked
                       and tuple(piece["pads"]) not in skipped]
            if not waiting:
                break
            everywhere = [(float(via.x), float(via.y)) for via in router.board.vias if via.net == net]
            laid = False
            for piece in sorted(waiting, key=lambda entry: entry["key"]):
                row = {"net": net, "pads": list(piece["pads"]), "layers": sorted(piece["fill"]),
                       "area_mm2": round(piece["area"], 3), "at": None, "taken_back": False, "said": ""}
                out["rows"].append(row)
                asked.add(piece["key"])
                if deadline is not None and time.perf_counter() >= float(deadline):
                    row["said"] = "not begun: the caller's time was over"
                    continue
                others = _over(pieces, piece)
                told: dict = {}
                sites = _sites(router, net, {"shapes": [piece["fill"], others], "bodies": [0, 1]}, size, told) if others else []
                if not sites:
                    row["said"] = ("another net's pour lies on a layer the via would pass wherever this piece lies over fill of "
                                   "its net: a via cannot join it without being cut out of that pour (no via in another net's pour)"
                                   if told.get("foreign") else
                                   _off_the_lattice(told["lattice"]) + ": no via was tried"
                                   if told.get("lattice") is not None else
                                   "no fill of the net lies over this piece on another layer with room for a via's land: a via "
                                   "cannot join it")
                    continue
                candidate = None
                refused = ""                                   # B-338: what the exact check held against the first site
                for at in _farthest_first(sites, everywhere):
                    asked_here = {"kind": "via", "net": net, "at": (float(at[0]), float(at[1])), "size": size, "drill": drill}
                    problems = router._problems([asked_here])
                    if not problems:
                        candidate = asked_here
                        break
                    refused = refused or _first_problem(problems)
                if candidate is None:
                    row["said"] = (f"no place in the piece's own fill passes the exact check ({len(sites)} asked"
                                   + (f"; the first: {refused}" if refused else "") + ")")
                    continue
                if owed_before is None:
                    owed_before = _owed_by_group(debts(router, [net]), net)
                transaction = Transaction(router)
                transaction.lay([candidate])
                here = {item.uuid for item in transaction.commit()}
                # THE COUNT OF THIS LAYER CHANGE, AT ONCE - and a join that cannot pay it does not stand (the module text)
                count = stitch(router, nets=[net], deadline=deadline)
                here |= set(count["uuids"])
                place = [round(float(candidate["at"][0]), 4), round(float(candidate["at"][1]), 4)]
                new_places = [(float(item.x), float(item.y)) for item in router.laid if item.uuid in here]
                owed_now = _owed_by_group(count["left"], net, without=new_places)
                worse = {key: owes for key, owes in owed_now.items() if owes > owed_before.get(key, 0)}
                if worse:
                    owes = max(worse.values())
                    debt = next((entry for entry in count["left"] if entry["net"] == net and int(entry["owes"]) == owes), None)
                    _take_back(router, here)
                    row["taken_back"] = True
                    row["said"] = (f"joined by a via at ({place[0]:g}, {place[1]:g}) and taken back with {len(here) - 1} via(s) of its "
                                   f"count: the layer change it makes needs {debt['needs'] if debt else '?'} via(s) for "
                                   f"{debt['amps'] if debt else 0:g} A and {owes} of them found no place in the piece's own fill - "
                                   f"the judge would read that (HR-PWR-01 (c))")
                    continue
                row["at"] = place
                out["uuids"] |= here
                out["added"] += 1
                paid["rows"].extend(count["rows"])
                paid["added"] += count["added"]
                paid["uuids"] |= set(count["uuids"])
                paid["left"] = count["left"]
                paid["rounds"] = max(paid["rounds"], count["rounds"])
                paid["seconds"] += count["seconds"]
                owed_before = None                            # the net's layer changes are other ones now: read again
                laid = stands = True
                break                                         # the pieces are read again: this one is part of another now
            if not laid:
                break
        if stands and first_count is not None:
            graph = _graph(router, net)
            out["joined"][net] = first_count - len(_pieces_of_the_net(graph)[1])
    if out["added"]:                                          # the count of the joins that stand: `stitch`'s own keys
        paid["seconds"] = round(paid["seconds"], 3)
        out["stitched"] = paid
    out["seconds"] = round(time.perf_counter() - started, 3)
    return out
