"""
pcbx.rules.vias - ONE via for a net's whole current: the key `via.single` of rules.json (switch V2-L728).

    single(amps, diameter, drill, widths, dt_k=10.0, plating_um=18.0, min_ring=0.0) -> dict | None      the rule itself
    single_for(amps, via, widths, dt_k=10.0, plating_um=18.0, min_ring=0.0) -> dict | None      the same for an entry of
                                                         rules.json, and None while the switch V2-L728 is off

CARRIED OVER FROM v1 (task C-804 of pcbx v2): v1's task B-326 (switch L-728 there), built and tested 2026-12-05, its
pair never judged. The rule and its numbers are v1's; WHERE IT ACTS is narrower in v2 (below, "WHO LAYS IT").

WHAT IT IS FOR. rules.json gives a net with a current its class via and a COUNT: the vias one layer change needs so
that their barrels carry the net's whole current (`nets.<net>.via.count`, pcbx.rules.ipc2152.via_count). The search
lays single vias, so a conductor whose count is 2 or 3 changes layers only where a group is built (a pad joined to its
plane; with V2-VIA-GROUPS a connection that found no path) and stays on its layer everywhere else: on v1's judged rows
of 2026-12-02 that kept 97 connections open on 8 of 39 rows (v1's measurement, its task B-326).
`via.single` names the ONE via whose barrel carries the net's whole current, where such a via is on no layer wider
than the net's own track and its drill is one step above the class via's. A layer change with it needs no group.

THE NUMBERS AND WHERE THEY COME FROM
  * what one via carries: pcbx.rules.ipc2152.via_current_a - IPC-2152 read on the barrel's cross-section,
    pi * (drill + plating) * plating, at the profile's temperature rise, 18 um of plating. It is the formula of the
    judge's own check E11 (bench/reference_calc.py `via_current_a`): a via this rule names is ONE via the judge
    counts as enough, whatever part of the net's current it reads there.
  * the ring: the class via's own (diameter - drill), never less than the board's minimum annular width on both
    sides - the project's numbers, not ours.
  * the drill: ONE step of DRILL_STEP_MM above the class drill (STEPS_ABOVE), and only where one via of that
    drill carries the current; a current that needs a larger hole keeps its count. The step of 0.05 mm is OURS
    (ASSUMED: the step of the drill tables of the board houses we know; knowledge has no source for it). THE LIMIT
    OF ONE STEP IS MEASURED (v1's builder numbers, 2026-12-05, each pair on one tree): the rule as first built took
    the first drill that carries the current however far above the class drill - h743_fc.route, two nets of 1.2 A
    with 0.45 / 0.25 mm beside the class via 0.4 / 0.2 (one step): S 77.111 -> 78.149, 114 -> 111 open;
    esc_rev1.route, four nets of 2.0 A with 0.95 / 0.65 mm beside 0.6 / 0.3 and 0.7 / 0.4 (seven and five steps):
    S 48.272 -> 35.900, 85 -> 132 open, the judge's refusals for necks of the ground pours (HR-PWR-01) six against
    two. A hole that large is no layer change, it is a hole in the pours.
  * THE LIMIT IS OURS (ASSUMED): the land of the single via is no wider than the net's NARROWEST track - the
    smallest of `width_mm` over the net's layers. A via that is on no layer wider than the conductor it joins asks
    the search for no more room than the conductor itself; a wider one is a hole of a size no designer of v1's 21
    boards drills for a layer change. NO DESIGNER'S BOARD OF THOSE USES ONE LARGER VIA FOR A CURRENT - they set
    groups of ordinary vias or one ordinary via the judge fails - so this rule is allowed by the judge's formula,
    not copied from a board. With both limits it existed on v1's benchmark for the nets of 1.2 A of h743_fc
    (0.45 / 0.25 mm beside tracks of 0.8 mm) and for no other net.
  * no larger drill than MAX_DRILL_MM is tried (ASSUMED: beyond it the hole is a mounting hole, not a via).
  The three numbers of this module are records of the registry as every named number of pcbx's code is
  (code.rules.vias.*, pcbx.params.constants); the via a net gets is the record `route.via_single` (pcbx.params.values).

WHO LAYS IT (v2; narrower than v1). v1 let `Router.parameters` and `Router.vias_needed` answer with the single via
for EVERY caller. v2 has callers v1 had not - the fan-out before the router lays the net's via or the smallest one
and counts with `vias_needed`; the confined route; the islands' via - and a count of 1 beside a via that is NOT the
single one is a via short by the judge's E11. So in v2:
  * THE SEARCH lays it, and only where a layer change of THAT conductor's current needs a group and one single via
    carries it: `Router.single_via` of pcbx.route.core (net, amps), read by `route_net`, the trunk and the stubs of
    pcbx.route.power.route_power_net;
  * `Router.parameters` and `Router.vias_needed(net, amps)` stay what they are - the class via and its count - for
    every other caller: a group that is built, the fan-out, the confined route;
  * whoever COUNTS vias that are laid says which they are: `vias_needed(net, amps, drill=...)` answers 1 where every
    one of them is at least the single via (the engine's own reading before the judge, pcbx.route.power).

WHAT IT DOES NOT TOUCH. `via.count`, `via.diameter`, `via.drill` and `amps_per_via` stay what they are. The hard rule
HR-PWR-01 (E10 / E11 on new copper) is the judge's and reads the result's own vias: a single via of this module
passes E11 by the judge's own formula, and a board routed without it is judged as before. An OWNER's via or width of
the net (`parameters:`, V2-PARAMS) takes the single via out: what the owner says is laid as it is. With the switch
off `single_for` returns None and rules.json has no `single` key - byte for byte the rules.json of before; the switch
is asked only for a net that would get one.
"""
from __future__ import annotations

import math
from typing import Dict, Optional

from .. import improve
from . import ipc2152

SWITCH = "V2-L728"
DRILL_STEP_MM = 0.05        # ASSUMED (ours): the step in which a larger drill is tried
STEPS_ABOVE = 1             # measured on v1's rows of 2026-12-05 (the module text): the single via's drill lies at most
#                             this many steps above the class via's
MAX_DRILL_MM = 2.0          # ASSUMED (ours): no single via is a larger hole than this
EPS = 1e-9


def single(amps: float, diameter: float, drill: float, widths: Dict[str, float], dt_k: float = ipc2152.DEFAULT_DT_K,
           plating_um: float = ipc2152.DEFAULT_PLATING_UM, min_ring: float = 0.0) -> Optional[dict]:
    """The ONE via that carries `amps` in place of a group of the class via (`diameter` / `drill`), or None.

    None when there is no current, when one class via carries it anyway (the count is 1), when the net has no
    width, when no drill up to STEPS_ABOVE steps above the class drill carries the current, or when the land of the
    single via would be wider than the net's narrowest track (`widths`: layer -> mm).
    The result: {"diameter", "drill", "amps_per_via", "count": 1, "in_place_of", "track_mm", "limit", "inputs"}."""
    if not amps or amps <= 0.0 or drill <= 0.0 or not widths:
        return None
    if ipc2152.via_current_a(drill, plating_um, dt_k) >= amps - EPS:
        return None                                          # one class via is enough: nothing to replace
    ring_both = max(float(diameter) - float(drill), 2.0 * float(min_ring), 0.0)
    narrowest = min(float(value) for value in widths.values())
    first = int(math.floor(drill / DRILL_STEP_MM + EPS)) + 1  # the first step ABOVE the class drill
    for steps in range(first, first + STEPS_ABOVE):
        if steps * DRILL_STEP_MM > MAX_DRILL_MM + EPS:
            break
        hole = round(steps * DRILL_STEP_MM, 4)
        carries = ipc2152.via_current_a(hole, plating_um, dt_k)
        if carries >= amps - EPS:
            land = round(hole + ring_both, 4)
            if land > narrowest + EPS:
                return None                                  # on some layer wider than the conductor it joins
            return {"diameter": land, "drill": hole, "amps_per_via": round(carries, 3), "count": 1,
                    "in_place_of": {"diameter": round(float(diameter), 4), "drill": round(float(drill), 4),
                                    "count": ipc2152.via_count(amps, drill, plating_um, dt_k)},
                    "track_mm": round(narrowest, 4),
                    "limit": "the land is no wider than the net's narrowest track (ASSUMED, pcbx.rules.vias)",
                    "inputs": {"current_a": amps, "dt_k": dt_k, "plating_um": plating_um,
                               "drill_step_mm": DRILL_STEP_MM, "steps_above": STEPS_ABOVE}}
    return None                                              # a larger hole would carry it: the count stays


def single_for(amps: float, via: dict, widths: Dict[str, float], dt_k: float = ipc2152.DEFAULT_DT_K,
               plating_um: float = ipc2152.DEFAULT_PLATING_UM, min_ring: float = 0.0) -> Optional[dict]:
    """`single` for the `via` entry rules.json holds for a net - and None while the switch V2-L728 is off. The switch
    is asked only where there is such a via (v1 asked it for every net with a current): a row that names the switch
    in run.json `improvements.used` is a row whose rules.json it can change."""
    if not via or int(via.get("count") or 1) <= 1:
        return None
    found = single(amps, float(via["diameter"]), float(via["drill"]), widths, dt_k, plating_um, min_ring)
    if found is None or not improve.on(SWITCH):
        return None
    return found
