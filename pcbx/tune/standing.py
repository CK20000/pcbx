"""
pcbx.tune.standing - WHERE THE NETS OF THE LENGTH GROUPS STAND ON A BOARD AS IT IS (task C-742; F4, swarm/INTERFACES.md
B.3). Reading only: no board is changed, no rule is written, and no switch is asked - as finding the groups asks none.

    told, lanes = rows(found, lengths, opens=None)       the groups that are held to something (pcbx.tune.meander
                                                         `_is_tuned`), each with its nets' lengths and what is missing
                                                         or over - by these lengths
    account = of_board(board, found, use_height=True, opens=None)
                                                         the same of a board as it is routed, with every net's own
                                                         length and state: the `account` of `pcbx tune groups`

ONE RULE, TWO READERS. `rows` is how the step of `pcbx route` reads the board it publishes (pcbx.tune.stage `account`
calls it and adds what is its own: what changed after the tuning, whether a group's rule is an error rule), and how
`pcbx tune groups` reads the designer's board as routed - so that what the route says of its result and what the
command says of a board are one arithmetic:

  a pair, the lanes of one port     every net against the LONGEST: a net more than the tolerance below it is `missing`
                                    that much
  a group held against its base     (a clocked bus, B-414: pcbx.tune.groups `compared_to_base`) every net against the
                                    BASE, either way: more than the tolerance below it `missing`, above it `over`
  a leg of a lane                   (B-418: pcbx.tune.groups `lane_state`) a leg above its share is IN ORDER where the
                                    sum over its lane's legs is inside the lane's budget - nothing is missing; where
                                    the sum is outside it lacks what brings the lane inside by itself; `lane_sum` says
                                    the sum, its cap and its rows
  a length window                   below its least `missing`, above its most `over`
  a net that is not routed through  has no length to match: its group says `open` and is neither inside nor outside
                                    (`ok` None)

    row = {"id", "kind", "lengths_mm": {net: mm, rounded to 0.0001}, "open": [nets], "ok": True | False | None,
           "missing": [{"net", "missing_mm"}], and by kind "tolerance_mm", "spread_mm", ("compared": "base", "base",
           "over": [{"net", "over_mm"}]) | ("lane_sum": {"in_order", "cap_mm", "whole_mm", "rows"}) | "window_mm", "over"}

`of_board` adds to every row what a reader of ONE board wants beside it - nothing of it is a second arithmetic, each
figure is read off the row:

    "target_net", "target_mm"     the net the others are measured against - the base of a group that is held against
                                  it, else the longest net (the longer name where two are equal, as pcbx.tune.meander
                                  names it); None for a window
    "nets": [{"net", "length_mm": the net's length as pcbx.tune.length counts it - KiCad's own count (F4-3), not
              rounded: the figure `pcbx tune length` prints as `total_mm` and `pcbx tune run` as `before_mm`,
              "skew_mm": its length less the target's (None for a window),
              "state": target | inside | short | long | open | unmeasured, "by_mm": how far outside (0.0 inside)}]

`unmeasured`: a net of a group that has another net which is not routed through - the group has no length to match.
A leg of a lane that is above its share and in order is `inside`: its row's `lane_sum` says by what.

    account = {"use_height", "groups_inside", "groups_outside", "groups_with_an_open_net", "rows": [...],
               "not_held": [{"id", "why"}]}       the groups that are held to nothing - no rule (the tolerance is longer
                                                  than the board, a pad-to-die length no package has): named, never
                                                  counted as inside
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from . import meander
from .groups import lane_state
from .length import lengths as lengths_of


def rows(found: Sequence[dict], lengths: Dict[str, float], opens: Optional[Dict[str, int]] = None) -> Tuple[List[dict], Dict[str, dict]]:
    """Where the groups stand by these lengths (module text) -> (a row a group that is held to something, the lanes'
    state on the nets that are routed through - pcbx.tune.groups.lane_state). `lengths`: {net: mm} for every net of
    those groups; `opens`: {net: open connections}."""
    opens = dict(opens or {})
    tuned = [group for group in found if meander._is_tuned(group)]
    # B-418: the legs of lanes - each by the sum over its row (pcbx.tune.groups)
    lanes = lane_state(tuned, {net: length for net, length in lengths.items() if not opens.get(net)})
    told = []
    for group in tuned:
        values = [lengths[net] for net in group["nets"]]
        open_here = [net for net in group["nets"] if opens.get(net)]
        entry = {"id": group["id"], "kind": group["kind"], "lengths_mm": {net: round(lengths[net], 4) for net in group["nets"]},
                 "open": open_here, "ok": None, "missing": []}
        if group["kind"] in meander.SKEW:
            tolerance, longest = float(group["tolerance_mm"]), max(values)
            entry.update(tolerance_mm=tolerance, spread_mm=round(longest - min(values), 4))
            clock = meander._held_to(group)
            if clock is not None:                         # B-414: every net against the base, either way
                entry.update(compared="base", base=clock)
                entry["missing"] = [{"net": net, "missing_mm": round(lengths[clock] - lengths[net] - tolerance, 4)}
                                    for net in group["nets"] if net != clock and lengths[clock] - lengths[net] > tolerance + 1e-9]
                entry["over"] = [{"net": net, "over_mm": round(lengths[net] - lengths[clock] - tolerance, 4)}
                                 for net in group["nets"] if net != clock and lengths[net] - lengths[clock] > tolerance + 1e-9]
            else:
                entry["missing"] = [{"net": net, "missing_mm": round(longest - lengths[net] - tolerance, 4)}
                                    for net in group["nets"] if longest - lengths[net] > tolerance + 1e-9]
                leg = lanes.get(group["id"])
                if leg is not None:                       # B-418: a leg of a lane - in order where its lane's sum is inside
                    entry["lane_sum"] = {"in_order": bool(leg["in_order"]), "cap_mm": leg["cap_mm"], "whole_mm": leg["whole_mm"],
                                         "rows": [dict(row, taken=round(row["taken"], 6)) for row in leg["rows"]]}
                    if entry["missing"]:                  # above its share: it lacks what brings its lane inside, or nothing
                        entry["missing"] = ([] if leg["in_order"] else
                                            [{"net": row["net"], "missing_mm": round(leg["skew_mm"] - leg["leftover_mm"], 4)}
                                             for row in entry["missing"]])
        else:
            window = group.get("window_mm") or {}
            least, most = window.get("min"), window.get("max")
            entry.update(window_mm=dict(window))
            entry["missing"] = [{"net": net, "missing_mm": round(float(least) - lengths[net], 4)}
                                for net in group["nets"] if least is not None and lengths[net] < float(least) - 1e-9]
            entry["over"] = [{"net": net, "over_mm": round(lengths[net] - float(most), 4)}
                             for net in group["nets"] if most is not None and lengths[net] > float(most) + 1e-9]
        if not open_here:                                 # a net that is not routed through has no length to match
            entry["ok"] = not entry["missing"] and not entry.get("over")
        told.append(entry)
    return told, lanes


def _members(group: dict, row: dict, lengths: Dict[str, float]) -> Tuple[Optional[str], Optional[float], List[dict]]:
    """(the target net, its length, a row a net) of ONE group, read off its row of `rows` (module text)."""
    skew = group["kind"] in meander.SKEW
    routed = {net: lengths[net] for net in group["nets"] if net not in row["open"]}
    target_net = None
    if skew and not row["open"]:
        clock = meander._held_to(group)
        target_net = clock if clock is not None else max(group["nets"], key=lambda net: (lengths[net], net))
    target = lengths[target_net] if target_net is not None else None
    short = {entry["net"]: entry["missing_mm"] for entry in row["missing"]}
    long = {entry["net"]: entry["over_mm"] for entry in row.get("over") or []}
    members = []
    for net in group["nets"]:
        if net in row["open"]:
            state, by = "open", None
        elif row["open"]:
            state, by = "unmeasured", None
        elif net in short:
            state, by = "short", short[net]
        elif net in long:
            state, by = "long", long[net]
        elif net == target_net:
            state, by = "target", 0.0
        else:
            state, by = "inside", 0.0
        members.append({"net": net, "length_mm": lengths[net],
                        "skew_mm": round(lengths[net] - target, 4) if target is not None and net in routed else None,
                        "state": state, "by_mm": by})
    return target_net, target, members


def of_board(board, found: Sequence[dict], use_height: bool = True, opens: Optional[Dict[str, int]] = None) -> dict:
    """The account of `board` AS IT IS ROUTED (module text): `found` - the groups of pcbx.tune.groups; `use_height` -
    the project's `use_height_for_length_calcs` (pcbx.tune.length.height_counts(project)); `opens` - {net: open
    connections}, asked of pcbx.route.connectivity where it is not handed in. Nothing is changed."""
    tuned = [group for group in found if meander._is_tuned(group)]
    nets = sorted({net for group in tuned for net in group["nets"]})
    measured = lengths_of(board, nets, use_height) if nets else {}
    lengths = {net: float(measured[net]["total_mm"]) for net in nets}
    if opens is None:
        from ..route.connectivity import Connectivity
        opens = Connectivity(board).by_net() if nets else {}
    # a net without a track has no length either, whatever stands open elsewhere
    opens = {net: int(opens.get(net) or 0) or (0 if measured[net]["tracks_mm"] else 1) for net in nets}
    told, _lanes = rows(tuned, lengths, opens)
    for group, row in zip(tuned, told):
        row["target_net"], row["target_mm"], row["nets"] = _members(group, row, lengths)
    return {"use_height": bool(use_height),
            "groups_inside": sum(1 for row in told if row["ok"] is True),
            "groups_outside": sum(1 for row in told if row["ok"] is False),
            "groups_with_an_open_net": sum(1 for row in told if row["ok"] is None),
            "rows": told,
            "not_held": [{"id": group["id"], "why": str(group.get("not_measurable") or "it has no rule: its reason says why")}
                         for group in found if not meander._is_tuned(group)]}
