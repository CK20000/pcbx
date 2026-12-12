"""
pcbx.route.critical - the nets that are laid first and locked (task B-303).

    result = route_critical(router, classes, time_left=None, only=None)
        -> {"order": [(kind, net), ...], "nets": {net: result}, "items": [...], "locked": n, "regions": [net, ...],
            "connections", "routed", "open"}

The order (the general nets come afterwards, through the backend of the run - they find this copper locked):
  1. supply regions: a supply net above 1 A on a board with a power layer gets its region there before anything is
     routed (CASE-036: power is planned copper, not a trunk through the signal field);
  2. crystals and clocks of class clock_crystal: the shortest connection on the part's own layer, no via;
  3. differential pairs with the geometry of rules.json, the second net beside the first;
  4. the fast nets (high_speed) - only on layers that have a reference plane beside them: the layers rules.json
     allows (HR-SI-01), with the via budget of their class, over reference copper that the nets laid afterwards
     may not cut (HR-SI-02, Router.need_reference / guard_reference);
  5. nets with a current, the largest first, ground last: pads over a plane get their via, the trunk carries the
     net's current, every other pad a stub for its own current; the sense pads of a shunt are held back until
     their pair exists (pcbx.route.power; HR-PWR-01, HR-PWR-02, N-011 / N-016). On a board without a ground plane
     the pours join nothing the router counts on (Router.fragile): ground and supplies get copper of their own;
     behind the switch L-751 (task B-353) the sense pads of a shunt are held back on a shunt's net WITHOUT an
     estimated current as well (`taps_without_a_current`): such a net is laid by the plain router afterwards, which
     joined its tap like any pad - and the judge refused every new track of the shunt's nets for it (HR-PWR-02);
  6. gate drives.
Everything laid here is locked in the file (Board.set_locked): later steps and backends may not rip it.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from . import power as power_module

NO_VIA = 1.0e6
REGION_MIN_A = 1.0              # CASE-036: "a supply net above 1 A"
PAIR_CORRIDOR_CELLS = 4


def kelvin_pads(board, classes: dict, rules_json: dict) -> Dict[str, dict]:
    """{net: {"shunt": [pad names of the shunt on the net], "sense": [pad names that have to leave from there]}} for
    the nets of the shunts: a sense pad is the pad of a resistor or amplifier input whose own current is far below
    the net's - it takes its signal from the shunt's own pad (HR-PWR-02)."""
    out: Dict[str, dict] = {}
    parts = classes.get("parts", {})
    pads = board.net_pads()
    for shunt in classes.get("shunts", []):
        for net in shunt.get("nets", []):
            entry = rules_json["nets"].get(net)
            if not entry or not entry.get("amps"):
                continue
            own = [pad.name for pad in pads.get(net, []) if pad.name.rsplit(".", 1)[0] == shunt["ref"]]
            sense = []
            for pad in pads.get(net, []):
                ref = pad.name.rsplit(".", 1)[0]
                role = (parts.get(ref) or {}).get("role", "")
                kind = (parts.get(ref) or {}).get("class", "")
                if ref == shunt["ref"] or pad.name not in entry["pad_amps"]:
                    continue
                if role == "sense_amplifier" or kind in ("current_sense_amp", "opamp") or kind == "resistor":
                    sense.append(pad.name)
            if own and sense:
                slot = out.setdefault(net, {"shunt": [], "sense": []})
                slot["shunt"] += [name for name in own if name not in slot["shunt"]]
                slot["sense"] += [name for name in sense if name not in slot["sense"]]
    return out


def taps_without_a_current(board, classes: dict, rules_json: dict) -> Dict[str, dict]:
    """B-353 (L-751): {net: {"shunt": [refs], "sense": [pad names]}} for the nets of the shunts that have NO estimated
    current - the pads that pick the shunt's voltage up there.
    Why: rules.json gives such a net no `amps` (currents.yaml: not_estimated - no rating on its FETs, shunt, fuse or
    regulator), so `kelvin_pads` names nothing on it and pcbx.route.power never lays it: nobody held its taps back
    'until their pair exists', the plain router joined them like any pad, the judge found no track into the shunt's
    pad and its finding names EVERY new track of the shunt's nets (HR-PWR-02 'taps in the pads: 0'). K-504:
    pw_foc_drive.place lost 13 of its 14 open connections that way (/p+ and Motor out behind R19, and the sense nets
    /Uin+ and /Uin-), pw_foc_drive.route 8 of 8 - twice on the place row, at the placement's judge and at the last
    stage's. A tap that is left open is no break: the net is 'not completely routed', as on every shunt net with a
    current.
    A sense pad here is what the judge's own check takes for the tap (pcbx.checker.checks_power.sense_side): on a net
    of the shunt, a pad of the shunt's amplifier (on a ground net only when that net is one of the sense nets), or
    the pad of a part that is no capacitor and has exactly two connected pads, the other one on a sense net of the
    shunt - the series resistor of the input filter (pw_foc_drive: R26.1 on /p+, R25.1 on Motor out)."""
    out: Dict[str, dict] = {}
    parts = classes.get("parts", {})
    ground = set(classes.get("ground_nets") or ())
    ground |= {net for net, entry in (classes.get("nets") or {}).items() if (entry or {}).get("class") == "gnd"}
    for shunt in classes.get("shunts", []):
        ref = shunt.get("ref")
        body = next((fp for fp in board.footprints if fp.ref == ref), None) if ref else None
        if body is None:
            continue
        sense_nets = {net for net in shunt.get("sense_nets") or [] if net}
        nets = [net for net in shunt.get("nets") or [] if net]
        nets += [pad.net for pad in body.pads if pad.net and pad.net not in nets]
        for net in nets:
            if (rules_json["nets"].get(net) or {}).get("amps"):
                continue                                    # a net with a current: kelvin_pads and pcbx.route.power hold its taps
            sense = []
            for fp in board.footprints:
                if fp.ref == ref or getattr(fp, "dnp", False):
                    continue
                own = [pad for pad in fp.pads if pad.net == net]
                if not own:
                    continue
                if shunt.get("amplifier") and fp.ref == shunt["amplifier"]:
                    if net in sense_nets or net not in ground:
                        sense += [pad.name for pad in own]
                    continue
                connected = [pad for pad in fp.pads if pad.net]
                onward = [pad for pad in connected if pad.net != net and pad.net in sense_nets]
                if onward and len(connected) == 2 and (parts.get(fp.ref) or {}).get("class", "") != "capacitor":
                    sense += [pad.name for pad in own]
            if sense:
                slot = out.setdefault(net, {"shunt": [], "sense": []})
                if ref not in slot["shunt"]:
                    slot["shunt"].append(ref)
                slot["sense"] += [name for name in sense if name not in slot["sense"]]
    return out


def _corridor(router, items: Sequence[object], distance: float) -> np.ndarray:
    """bool [layers, ny, nx]: True where a cell is farther than `distance` from every laid track of `items` (the
    cells the partner of a pair should not use)."""
    grid, index = router.grid, router.fields.layer_index
    near = np.zeros(router.fields.d1.shape, dtype=bool)
    reach = int(np.ceil(distance / grid.step))
    for item in items:
        if type(item).__name__ != "Track":
            continue
        (ax, ay), (bx, by) = item.start, item.end
        count = max(1, int(np.hypot(bx - ax, by - ay) / grid.step))
        for number in range(count + 1):
            ix, iy = grid.cell(ax + (bx - ax) * number / count, ay + (by - ay) * number / count)
            near[index[item.layer], max(0, iy - reach):iy + reach + 1, max(0, ix - reach):ix + reach + 1] = True
    return ~near


def without_via_first(router, net: str, vias_allowed: bool = True, widths: Optional[List[float]] = None) -> dict:
    """A fast net is laid without a via where that can be done, and with vias only for what is then still open.
    Every via end costs reference copper (HR-SI-02 allows 0.4 mm per via end; the antipad of a 0.6 mm via in a pour
    takes 0.7 mm - measured on public_devobordo: USB_D+ with two vias had 3.72 mm without reference where 3.49 mm
    are allowed, none of it from other nets' copper). -> the result of Router.route_net for the whole net"""
    first = router.route_net(net, via_cost=NO_VIA, widths=widths)
    if not first["open"] or not vias_allowed:
        return first
    second = router.route_net(net, via_cost=24.0, widths=widths)
    merged = {"net": net, "connections": first["connections"], "routed": first["routed"] + second["routed"], "open": second["open"],
              "tries": first["tries"] + second["tries"], "reasons": second["reasons"], "items": first["items"] + second["items"]}
    router.results[net] = merged
    return merged


def route_pair(router, pair: dict) -> List[dict]:
    """The two nets of a differential pair with the pair's width; the second one is kept beside the first where it
    can be (within the gap of rules.json and a few cells), free where it cannot. Each without a via first."""
    results = []
    index = router.fields.layer_index
    width, gap = float(pair["width_mm"]), float(pair["gap_mm"])
    first_items: List[object] = []
    for number, net in enumerate((pair["p"], pair["n"])):
        parameters = router.parameters(net)
        widths = list(parameters["widths"])
        if pair.get("layer") in index:
            layer = index[pair["layer"]]
            if width < widths[layer] - 1e-9:
                # HR-MFG-02: a run of 2 mm or more below the width of the net's class is not laid. A pair whose solution
                # is narrower than its class (h743_fc, 2026-12-01: CAN solved to 0.10 mm for 120 ohm where the class lays
                # 0.15 mm - 10.38 mm of it were refused) runs at the class width, with the gap of the solution
                if number == 0:
                    router.log(f"pair {pair['p']} / {pair['n']}: laid {widths[layer]:g} mm wide (the width of its net class), not the "
                               f"{width:g} mm of its {pair.get('target_ohm', '?')} ohm solution - a run of 2 mm or more below the "
                               f"class width is not laid (HR-MFG-02)")
                width = widths[layer]
            widths[layer] = width
        if number == 1 and first_items:
            closed = _corridor(router, first_items, width + gap + PAIR_CORRIDOR_CELLS * router.grid.step)
            for pad in router.board.net_pads().get(net, []):          # free round its own pads: that is where it leaves the pair
                ix, iy = router.grid.cell(*pad.pos)
                reach = int(2.0 / router.grid.step)
                closed[:, max(0, iy - reach):iy + reach + 1, max(0, ix - reach):ix + reach + 1] = False
            groups = router.groups(net)
            if len(groups) == 2:
                done = router.connect(net, router.cells(groups[0]), router.cells(groups[1]), {**parameters, "widths": widths}, closed=closed,
                                      via_cost=NO_VIA)
                if not done["ok"]:
                    done = router.connect(net, router.cells(groups[0]), router.cells(groups[1]), {**parameters, "widths": widths}, closed=closed)
                if done["ok"]:
                    result = {"net": net, "connections": 1, "routed": 1, "open": 0, "tries": done["tries"], "reasons": [],
                              "items": done["items"], "beside": pair["p"]}
                    router.results[net] = result
                    results.append(result)
                    continue
        result = without_via_first(router, net, True, widths)
        if number == 0:
            first_items = list(result["items"])
        results.append(result)
    return results


def route_critical(router, classes: dict, time_left: Optional[Callable[[], float]] = None,
                   only: Optional[Sequence[str]] = None) -> dict:
    """`only`: lay just these nets (`pcbx route --nets a,b`); None: every critical net of the board."""
    board, rules_json = router.board, router.rules_json
    nets = classes["nets"]
    pours = power_module.Pours(router)
    router.guards = [guard for guard in router.guards if not isinstance(guard, power_module.Pours)] + [pours]
    router.release = lambda net, pad: power_module.release(router, pours, net, pad)
    routable = {net for net, pads in board.net_pads().items() if net and len(pads) > 1 and (only is None or net in only)}
    # B-353 (L-751): before anything is laid, the taps of a shunt on a net WITHOUT an estimated current are held back as
    # pcbx.route.power holds those on a net with one - open and logged until the router builds their pair (HR-PWR-02
    # as written: never laid against the rule). The switch is asked only where there is such a tap
    loose = taps_without_a_current(board, classes, rules_json)
    if loose:
        from .. import improve
        if improve.on("L-751"):
            for net in sorted(loose):
                shunts = ", ".join(loose[net]["shunt"])
                held = router.held.setdefault(net, {})
                for name in loose[net]["sense"]:
                    held.setdefault(name, power_module.SENSE_HELD.format(shunt=shunts))
                router.log(f"sense pads of shunt {shunts} on {net}, a net without an estimated current: "
                           f"{', '.join(loose[net]['sense'])} held back for their pair (L-751)")
    order: List[Tuple[str, str]] = []
    results: Dict[str, dict] = {}
    regions: List[str] = []
    before = {id(item) for item in router.laid}

    def out_of_time() -> bool:
        return time_left is not None and time_left() <= 0

    def keep(kind: str, net: str, result: dict) -> None:
        order.append((kind, net))
        results[net] = result
        if kind in ("crystal", "pair", "fast") and router.fast_nets:
            router.guard_reference(result.get("items") or [])       # HR-SI-02: what it runs over stays whole
        pours.invalidate()

    with_current = sorted((net for net, entry in rules_json["nets"].items() if entry.get("amps") and net in routable),
                          key=lambda net: (nets.get(net, {}).get("class") == "gnd", -float(rules_json["nets"][net]["amps"]), net))
    # 1. supply regions on the power layer
    if len(router.layers) >= 4 and (router.plan or {}).get("power_layer"):
        for net in with_current:
            if nets.get(net, {}).get("class") in ("power_rail", "high_current") and float(rules_json["nets"][net]["amps"]) > REGION_MIN_A:
                if power_module.ensure_region(router, pours, net) is not None:
                    regions.append(net)
    done = set()
    # 2. crystals and clocks
    for net in sorted(net for net in routable if nets.get(net, {}).get("class") == "clock_crystal"):
        if out_of_time():
            break
        keep("crystal", net, router.route_net(net, via_cost=NO_VIA))
        done.add(net)
    # 3. differential pairs
    for pair in rules_json.get("pairs", []):
        if out_of_time():
            break
        if pair["p"] in routable and pair["n"] in routable and pair["p"] not in done and pair.get("width_mm"):
            for result in route_pair(router, pair):
                keep("pair", result["net"], result)
                done.add(result["net"])
    budget = {net: rules_json["nets"].get(net, {}).get("via_budget") for net in routable}

    def lay_class(kind: str, wanted: Sequence[str]) -> None:
        for net in sorted(net for net in routable if nets.get(net, {}).get("class") in wanted and net not in done):
            if out_of_time():
                break
            if kind == "fast":
                keep(kind, net, without_via_first(router, net, budget.get(net) != 0))
            else:
                keep(kind, net, router.route_net(net, via_cost=NO_VIA if budget.get(net) == 0 else 24.0))
            done.add(net)
    # 4. the fast nets (high_speed), on the layers rules.json allows them - before the supplies: a fast net needs whole
    #    reference copper under it (HR-SI-02), and what is laid afterwards keeps off that reference
    lay_class("fast", ("high_speed",))
    # 5. nets with a current
    kelvin = kelvin_pads(board, classes, rules_json)
    for net in with_current:
        if out_of_time():
            break
        if net in done:
            continue
        keep("power", net, power_module.route_power_net(router, pours, net, kelvin.get(net)))
        done.add(net)
    # 6. gate drives
    lay_class("gate", ("gate_drive",))
    # 7. the nets with a current once more (B-303, 2026-12-02): what was laid after a net's own turn changes what the
    #    judge reads for its copper - a pour that later tracks parted, a stub that lay in fill. What the judge would
    #    refuse now is made right or taken back before the stage hands its board on (N-017: such copper is not laid)
    for net, fitted in power_module.fit_again(router, pours, [net for net in with_current if net in done]).items():
        router.log(f"critical nets, read once more at the end: {net} - {fitted['widened']} piece(s) laid again wider, "
                   f"{fitted['taken_back']} item(s) taken back" + (f" ({fitted['reasons'][0]})" if fitted["reasons"] else ""))
    items = [item for item in router.laid if id(item) not in before]     # also what a pad was given when its pour had to be cut
    locked = 0
    for item in items:
        board.set_locked(item, True)
        locked += 1
    total = {key: sum(result.get(key, 0) for result in results.values()) for key in ("connections", "routed", "open")}
    return {"order": order, "nets": results, "items": items, "locked": locked, "regions": regions, "kelvin": kelvin, **total}
