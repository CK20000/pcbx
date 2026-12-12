"""
pcbx.area.prove - THE PROOF of an area (task A-103, F1-3; the method: knowledge/research/areas_and_routability.md
section 3, steps 2 to 5; decision D-015): its connections are ROUTED in fact, inside its polygon, every net that
leaves it ends on an exit on its edge - or the area is not proven and every failing connection is named with its
reason and its cut.

    proof = prove(project, area, work_dir=scratch)        # project: a working COPY whose board has the area PLACED
    proof.state                                           # "proven" | "waits_for_vias" | "not_proven"
    proof.waits                                           # [{net, pads, of, why, open?}]: pads on a plane's or a
                                                          #   region's net that have no via yet (D-035); `open`: the
                                                          #   ends of each connection of that net the router left
                                                          #   open - no failing row, the net waits for its vias (D-039)
    proof.area                                            # the area the proof holds for: `area`, or `area` GROWN
    proof.pins                                            # the exits on the edge (pcbx.area.pins), each with `ok`
    proof.by_region                                       # the nets that leave by their own region (A-114): [{net,
                                                          #   current_a, regions: [{region, layer, width_mm, carries_a,
                                                          #   at, ..}], carries_a, enough, measured_on, why}]
    proof.failing                                         # [{net, ends, reason, said, cut: {between, room_mm, needed_mm,
                                                          #   layer, at}, tried: [...]}] - and `router`: {reason, said}
                                                          #   on a row that ends on a pad a hard rule closes (D-059)
    proof.nudges                                          # the moves that opened a cut (pcbx.nudge), per round
    proof.growth                                          # {stands, steps, given, polygon, added_mm2, said}: on which
                                                          #   ground the proof holds (pcbx.area.grow)
    proof.as_dict()                                       # the `proof` of the area's JSON and of `pcbx area prove`
    proof.save(new_path)                                  # the board with the copper of the proof, a NEW file

WHAT IS PROVEN, AND BY WHOM. This module lays the copper and counts what the router says. Whether the area IS
proven is KiCad's word: the command (`pcbx area prove`) asks KiCad's DRC about the board it wrote, and the judge
reads KiCad's own connectivity (the CHECKER's measures internal_connections_closed, exits_reached,
copper_inside_area) - never this module's result.

HOW, in this order:

  1. THE AREA IS PLACED: every selected part stands in the polygon (else: `pcbx area place` first).
  2. THE EXITS (pcbx.area.pins): every net with a pad of the area and a pad elsewhere gets ONE exit ON the edge - set
     side by side per layer, in the order in which they leave, each as wide as what crosses the edge there carries
     (the sense line of a 25 A net is a signal track) and clear of what stands at the edge (the pads and holes of
     other parts, rule areas without tracks). A net the edge has no room for is a failing net: the edge budget of
     that layer is spent - or no stretch of it holds a conductor that wide, and the row says how long the longest is.
     AN EXIT BY REGION (A-114): a net the edge has no track for leaves by its own region where one crosses the edge
     (pcbx.area.pins.regions_across) - no failing row and no pin: `proof.by_region` names the region, its width at
     the edge and the current that width carries by the rules engine, measured on the copper KiCad filled it with
     on the board of the proof. A region that is drawn across the edge and whose FILL does not cross it is no exit:
     the net is a failing row `no_exit` again, and the row says so.
  3. THE ROUTE, confined to the polygon: BUILDER-B's pcbx.route.confined (v1's router with the area laid over it,
     swarm/INTERFACES.md B.6) lays every net with two or more ends in the area - the exits are ends - on a copy of
     the board that KiCad filled (pours count), no copper outside the area. A net that lives on a plane or supply
     region the board does not have yet is not laid (its pads leave by a via: the fan-out) and is named (`skipped`).
  4. NOT ALL ROUTED - PATH FIRST, SPACE SECOND: every open connection comes with its cut (the throat: where, how
     wide, what stands on both sides, how much the connection needs). The nudge (pcbx.nudge.widen) opens the cut by
     the smallest legal move of a two-pad part that bounds it - a part of the area stays in the area, no rule
     distance gives way - and the WHOLE area is routed again from the nudged placement. A round of nudges that leaves
     more open than the round before is taken back. Copper of another net that hems a cut is the router's own to
     re-lay (it rips and re-lays inside its run).
  5. STILL NOT ALL ROUTED - THE AREA GROWS (pcbx.area.grow; `grow=False`: never), by what the failing list says is
     lacking: the SIDE of the polygon at a cut that the area's own edge narrows moves out by what the cut lacks;
     EVERY side where a net found no exit on the edge, or where no cut lies at the edge at all. Over free ground
     only: on the board, never onto another area (`keep_off`), never over a part that is not the area's (each
     keeps the area's margin round it); no part is moved by it. The exits are set again on the new edge and the
     whole area is routed again - up to `area.grow.steps` times, while each step leaves less failing than the one
     before (a step at the cuts' sides that gives nothing is followed by ONE that moves every side, then the
     ladder ends). A conductor wider than the area's longest side asks for no growth (it wants a region, not a
     larger area). A growth STANDS only where it PROVES the area: the proof then holds for the grown polygon
     (`proof.area`, `growth.polygon`; `growth.given` is the one that was handed in) and whoever writes the area
     writes that polygon. A growth that does not prove it is taken back with its nudges: the area stays as it was
     given, and its failing list says what was tried.
  6. PROVEN: nothing is open, every exit is reached, no net waits for an exit - AND NO PAD WAITS FOR A VIA (D-035):
     a net that lives on a plane or a supply region gets no track and no exit here; each of its pads in the area
     has its way there where it is a plated through-hole pad, where copper of its net joins it INSIDE THE AREA to
     a via that stands in the area (the fan-out's, F3) or to such a pad, or where that copper touches the fill of
     the net's own plane or region (on a layer the plan gives the net) in a piece that runs on beyond the area -
     on the board as KiCad filled it. INSIDE THE AREA (the CHECKER's ruling of 2026-12-09, task A-107): every
     piece of the net's copper is cut to the area's polygon before the pad's piece is walked (`_joined_inside`) -
     a pour island the pad hangs on serves it where a via stands in it AND the island, cut to the polygon, still
     holds both in one piece (KiCad's own connectivity: pad - fill - via; v1's choice for a pad that hangs on a
     pour); a way that runs round OUTSIDE the area is none - the board-level job's own tracks can cut it. A pour of
     the net on another layer is no way by itself, nor is an island of its own pour inside the area: such a
     piece has to hold a via or a plated pad. (The judge's reading - bench/features/measures.py,
     region_nets_have_their_vias - walks from a pad over tracks only as of 2026-12-09: a via in the pad's own
     pour is not walked there yet; the measure follows by a card of the checkers.) While a pad has none the
     state is WAITS FOR VIAS and
     `waits` names the nets and the pads: what the proof lays is proven, the area is not. NOT PROVEN, with the
     list, where a connection or an exit is open.
     THE FAN-OUT FIRST (task A-107, with V2-FANOUT-FIRST; B-303's pcbx.fanout.first.for_the_proof) GIVES THOSE PADS
     THEIR VIAS - as ONE MORE TRY of a round that ends with waits, never instead of the round (D-077): the round
     is routed once more on a fresh board on which the ICs of the area have their inward fan-out and every other
     pad on a plane its stub and via, that copper locked; it stands by the one count of every try - the area's
     open needs: fewer failing rows and waiting pads together, and no type of KiCad's errors more (D-087;
     `_fanout_first`; the record of the try is in `rounds[].tries`, its `before` says what was laid).

WHAT THE AREA KEEPS FREE FOR THE BOARD (task A-105, behind V2-AREA-RESERVE; pcbx.area.reserve): its reserved
channels on their layers and its via sites on every layer are CLOSED TO THE AREA'S OWN COPPER - no exit lies in one,
no round and no fan lays a track or a via there - and take no pad of a part a nudge moves; what stands in one all
the same (a pad, copper the proof laid) is a failing row, reason `reservation_not_free`: an area whose channel is
not free is not proven. Such an area KEEPS ITS POLYGON - a channel leads from edge to edge of the ground as it was
given, so it does not grow (`growth.said` says so).

Deterministic: the same board and area give the same copper (the router's promise, B.6), the same moves and the
same growth. Nothing of the input is written: the copper lies on a copy in `work_dir`; `save` writes a new file.

Behind the switch V2-AREA-PROVE (pcbx.improve); it needs pcbx.route.confined (switch V2-ROUTE-CONFINED) and uses
pcbx.nudge where V2-NUDGE is on.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from .. import geom, improve, layerplan, params
from .. import nudge as nudge_module
from ..board import Pad, Via
from .. import rules as rules_module
from ..nudge.path import route_rounds                  # route - nudge - route again: the nudge's own loop (F5)
from ..place import candidates
from ..place.model import Model
from ..place.placer import _Kept
from ..rules import currents as currents_module
from . import grow as grow_module
from . import pins as pins_module
from . import reserve as reserve_module
from . import tries as tries_module
from . import values as _values  # noqa: F401  (the declarations of the area's values happen at import)
from .model import SCHEMA, Area, AreaError, natural_key
from .place import body_of, rooms, stands_inside
from .select import Index

SWITCH = "V2-AREA-PROVE"
ON_A_PLANE = "it lives on a plane or a supply region of the board: its pads go there by a via"
CLOSED_BY_RULE = grow_module.CLOSED_BY_RULE   # the `reason` of a failing row that ends on a pad a hard rule closes
#                                               (D-059, A-115): "closed_by_rule" - pcbx.area.grow asks nothing for it
NO_ROOM_OPENS_IT = "no nudge and no growth is asked for it: no room opens a pad that a hard rule closes"
EXIT_TOO_NARROW = "exit_too_narrow"            # A-118 (D-076): the `reason` of a failing row for copper behind an exit
#                                               that is narrower than the exit's rating needs
VIA_GROUPS_SWITCH = "V2-VIA-GROUPS"             # B-313's switch: its try of a round is asked for only while it is on
PAIR_LEGS_SWITCH = "V2-ROUTE-PAIR-LEGS"         # B-311's switch: the same for a differential pair laid in legs
AREA_RIPUP_SWITCH = "V2-AREA-RIPUP"             # B-318's switch: the same for the rip-up inside an area
# THE TRIES OF A ROUND (D-077), in the order they are made: (the record's name, its owner's switch, its owner's
# module, the name of `asks(result) -> [rows]` there, the name of `routing() -> context manager` there)
TRIES = (("via_groups", VIA_GROUPS_SWITCH, "pcbx.route.power", "asks_for_groups", "trying"),
         ("pair_legs", PAIR_LEGS_SWITCH, "pcbx.route.pairs", "asks", "routing"),
         ("ripup", AREA_RIPUP_SWITCH, "pcbx.route.confined", "asks_for_ripup", "ripping"))
FAN = "fan"                                     # A-112: the name of the bundle escape in the record of its try
FANOUT_FIRST = "fanout_first"                   # A-107: the name of the fan-out first in the record of its try
FANOUT_FIRST_SWITCH = "V2-FANOUT-FIRST"         # B-303's switch (pcbx.fanout.first): the try is asked for only while it is on
RESOLUTION_MM = 1e-6              # KiCad's last digit (pcbx.area.grow): nearer than this, a point is on a line


class Proof:
    """What proving an area gave."""

    def __init__(self, area: Area, model: Model, board, found: dict, rounds: List[dict], stands: int, seconds: float,
                 lines: List[str], notes: List[str], *, given: Optional[Area] = None, grow: int = 0,
                 earlier: Sequence["Proof"] = (), waits: Sequence[dict] = (), closed_by_rule: Sequence[dict] = (),
                 before: Sequence[dict] = (), guests: Sequence[dict] = (), shut_in: Sequence[dict] = (),
                 fan: Optional[dict] = None):
        self.area, self.model, self.board = area, model, board
        # A-112: the bundle escape of this attempt (`_fan_first`) - `with_fan`: this attempt was made with the fan first
        # (its copper stands on the model's board); `fan` is also what a proof WITHOUT the fan says of the one more
        # attempt that was tried with it and did not stand (`_the_fan_once_more`)
        self.fan, self.with_fan = (dict(fan) if fan else None), bool(fan)
        # A-118 (D-076): the parts that stand on the area's ground without being its own (pcbx.area.pins.guests_of)
        self.guests = [dict(entry) for entry in guests]
        # D-079: the guest pads that NO PIN OF THE AREA SERVES (`_shut_in`) - under the board-level job's closure
        # they could never be reached: the area may be proven for its own parts, as a giant IC it is not SOUND
        self.shut_in = [dict(entry) for entry in shut_in]
        self.before = [dict(nudge) for nudge in before]    # the nudges made before the first round (A-115: out of a keep-out)
        self.waits = [dict(entry) for entry in waits]      # the pads of plane and region nets without a via (D-035)
        self.closed_by_rule = [dict(entry) for entry in closed_by_rule]     # pads a hard rule closes where they stand (A-115)
        self.given = given if given is not None else area  # the area as it was handed in (`area` may be it GROWN)
        self.grow = int(grow)                              # 0: on the ground as given; n: on that of its n-th growth
        self.earlier = list(earlier)                       # the attempts this one stands on: their nudges stand
        self.growth: Optional[dict] = None                 # on which ground it holds, what growing gave (prove() writes it)
        self.teardrops: Optional[dict] = None              # A-116: the teardrop flags set for its signal tracks (HR-MFG-04)
        self.found = found                                 # pcbx.area.pins.exits_of: pins, unserved, budget, nets
        self.by_region = [dict(entry) for entry in found.get("by_region") or []]      # the exits by region (A-114)
        self.rounds, self.stands = rounds, stands          # every round; the number of the one whose copper stands
        self.seconds, self.lines, self.notes = seconds, lines, notes
        result = rounds[stands - 1]["result"]
        self.result = result
        reached = {(entry["net"], entry["layer"], tuple(entry["at"])): bool(entry.get("ok")) for entry in result.get("exits") or []}
        self.pins = [dict(pin, ok=reached.get((pin["net"], pin["layer"], tuple(pin["at"])), False)) for pin in found["pins"]]
        tried = {}
        for attempt in [*self.earlier, self]:              # every nudge that was tried for a net, also one taken back
            for nudge in attempt.before:
                tried.setdefault(nudge["net"], []).append(nudge["said"])
            for entry in attempt.rounds:
                for nudge in entry["nudges"]:
                    tried.setdefault(nudge["net"], []).append(nudge["said"])
        self.failing = []
        # D-039 (2): an open connection of a net that LIVES ON A PLANE OR A REGION is no failing row - what such a
        # net lacks is a via, and that is the fan-out's to set (D-035). It stands under that net's `waits` entry
        # (`open`: the two ends of each such connection) and the state is `waits_for_vias`
        on_a_plane = {net for net, entry in found["nets"].items() if entry["kind"] == "plane"}
        for row in result.get("open") or []:
            if row["net"] in on_a_plane:
                entry = next((one for one in self.waits if one["net"] == row["net"]), None)
                if entry is None:
                    entry = {"net": row["net"], "pads": [], "of": len(found["nets"][row["net"]].get("inside") or []),
                             "why": ON_A_PLANE}
                    self.waits.append(entry)
                entry.setdefault("open", []).append(list(row.get("ends") or []))
                continue
            self.failing.append({"net": row["net"], "ends": list(row.get("ends") or []), "reason": row.get("reason"),
                                 "said": row.get("said"),
                                 "cut": {"between": list((row.get("hemmed_by") or [])[:2]), "room_mm": row.get("room_mm"),
                                         "needed_mm": row.get("needed_mm"), "layer": row.get("layer"), "at": row.get("at")},
                                 "hemmed_by": list(row.get("hemmed_by") or []), "tried": tried.get(row["net"], [])})
        for entry in found["unserved"]:
            self.failing.append({"net": entry["net"], "ends": [], "reason": "no_exit", "said": entry["why"],
                                 "cut": {"between": ["area"], "room_mm": entry.get("room_mm"), "needed_mm": entry.get("need_mm"),
                                         "layer": entry.get("layer"), "at": None},
                                 "hemmed_by": ["area"], "tried": []})
        for entry in self.by_region:                       # D-060: a region THE RUN shaped carries its current, or fails
            if not entry.get("fails"):
                continue
            widest = max(entry["regions"], key=lambda region: region["width_mm"])
            self.failing.append({"net": entry["net"], "ends": [], "reason": "region_too_narrow",
                                 "said": f"it leaves by a region the run itself shaped, and by the rules engine the copper "
                                         f"that crosses the edge carries {entry['carries_a']:g} A where "
                                         f"{entry['current_a']:g} A cross: a region of the run carries its current",
                                 "cut": {"between": ["area"], "room_mm": widest["width_mm"], "needed_mm": entry.get("width_mm"),
                                         "layer": widest["layer"], "at": widest["at"]},
                                 "hemmed_by": ["area"], "tried": []})
        for pin in self.pins:
            if not pin["ok"] and not any(entry["net"] == pin["net"] for entry in self.failing):
                self.failing.append({"net": pin["net"], "ends": [pin["from"], f"exit:{pin['layer']}@{pin['at'][0]},{pin['at'][1]}"],
                                     "reason": "exit_not_reached", "said": "the router did not reach the exit on the edge",
                                     "cut": {"between": [], "room_mm": None, "needed_mm": pin["need_mm"], "layer": pin["layer"],
                                             "at": pin["at"]}, "hemmed_by": [], "tried": tried.get(pin["net"], [])})
        # D-059: a connection that ENDS ON A PAD A HARD RULE CLOSES where it stands is reported by that rule - `closed
        # by HR-SI-06: pad X inside the keep-out of Y` - and not as the router's `no path`: no track may be laid to the
        # pad, whatever the router searched. `reason` and `said` are the rule's (of each closed end, in the order of
        # the ends); what the router said of the connection is kept under `router`. Cut and `hemmed_by` stay as they
        # were measured, and the row counts as before. No row has the key `router` without a closed end. A-116: such a
        # row asks for no nudge round and no growth (pcbx.nudge.path.not_closed, pcbx.area.grow.wanted) - its `tried`
        # says so after what was tried for its net
        closed_pads = {entry["pad"]: entry for entry in self.closed_by_rule}
        for row in self.failing:
            closed = [closed_pads[end] for end in row["ends"] if end in closed_pads]
            if closed:
                row["router"] = {"reason": row["reason"], "said": row["said"]}
                row["reason"], row["said"] = CLOSED_BY_RULE, "; ".join(entry["said"] for entry in closed)
                row["tried"] = list(row["tried"]) + [NO_ROOM_OPENS_IT]
        self.failing.sort(key=lambda entry: (natural_key(entry["net"]), str(entry["ends"])))
        self.waits.sort(key=lambda entry: natural_key(entry["net"]))
        # the nudges that made the placement of the round that stands: those of the rounds before it - and those of
        # the attempts this one stands on
        self.own_nudges = [dict(nudge, grow=self.grow, round=0) for nudge in self.before if nudge["ok"] and nudge["applied"]]
        self.own_nudges += [dict(nudge, grow=self.grow, round=entry["number"]) for entry in rounds[:stands - 1]
                            for nudge in entry["nudges"] if nudge["ok"] and nudge["applied"]]
        self.nudges = [nudge for attempt in self.earlier for nudge in attempt.own_nudges] + self.own_nudges

    @property
    def state(self) -> str:
        """`proven` only where nothing is open AND no pad of a plane's or a region's net waits for its via."""
        if self.failing:
            return "not_proven"
        return "waits_for_vias" if self.waits else "proven"

    @property
    def sound(self) -> bool:
        """D-079: AN AREA ANSWERS FOR EVERY PAD ON ITS GROUND - sound as a giant IC only where no guest's pad is shut
        in (`shut_in`). An area that is not sound is not locked (`pcbx area prove`), whatever its state."""
        return not self.shut_in

    def refuse(self, rows: Sequence[dict]) -> None:
        """A-116 (D-063): what THE GATE refuses of the copper this proof laid is a failing row of the proof (pcbx.area.
        judged.failing: reason `refused_by_the_gate`, each row names its rule and carries the judge's own sentence) -
        the state follows: `not_proven`. Asked by `pcbx area prove` once the board is written and KiCad's DRC passed.
        A-118 (D-076): and what the proof itself finds too narrow behind an exit (`_too_narrow_behind_the_exits`)."""
        self.failing.extend(dict(row) for row in rows)
        self.failing.sort(key=lambda entry: (natural_key(entry["net"]), str(entry["ends"])))

    def save(self, path) -> Path:
        """The board with the copper of the proof (and the parts where the nudges left them), as a NEW file."""
        return self.board.save(path)

    def timing(self) -> dict:
        return {"seconds": round(self.seconds, 1),
                "rounds": [round(float(entry["seconds"]), 1) for attempt in [*self.earlier, self] for entry in attempt.rounds]}

    def _round_told(self, attempt: "Proof", entry: dict) -> dict:
        """One round as `rounds` of the proof's JSON tells it. `tries` (D-077: the records of the tries that were
        made beside the round - pcbx.area.tries, handed to pcbx.nudge.path.route_rounds as its `round_try`) stands
        only in a round where a try was made; `fan: true` (A-112) only in a round of an attempt that was made
        with the fan first."""
        told = {"grow": attempt.grow, "round": entry["number"],
                "stands": attempt is self and entry["number"] == self.stands, "open": entry["open"],
                "exits_missed": entry["exits_missed"], "nudges_tried": len(entry["nudges"]),
                "nudges_made": sum(1 for nudge in entry["nudges"] if nudge["ok"])}
        if entry.get("tries") is not None:
            told["tries"] = entry["tries"]
        if attempt.with_fan:
            told["fan"] = True
        return told

    def as_dict(self) -> dict:
        """The proof as JSON-ready data (no clock): the `proof` of the area's JSON (swarm/INTERFACES.md A.1) and the
        result of `pcbx area prove`."""
        totals = self.result.get("totals") or {}
        moves = [move for nudge in self.nudges for move in nudge["moves"]]
        return {
            "schema": SCHEMA, "area": self.area.id, "state": self.state,
            # the ground the proof holds for: the area as it was given, or - `growth.stands` - the area grown
            "polygon": [[x, y] for x, y in self.area.polygon],
            "holes": [[[x, y] for x, y in hole] for hole in self.area.holes],
            # `open`: the connections left open - KiCad's own count of them (the CHECKER measured it on 128 rows). The
            # router's `connections` / `joined` count the ends as IT sees them (pads a pour joins count apart): they
            # are told as its own numbers, and nobody makes a percentage of them. Of the open ones, those of a net
            # that lives on a plane or a region are no failing rows: they stand under `waits[].open` (D-039)
            "open": len(self.result.get("open") or []),
            "router_count": {"connections": totals.get("connections"), "joined": totals.get("joined"), "open": totals.get("open")},
            "nets": {"laid": totals.get("nets"),
                     "internal": sorted((net for net, entry in self.found["nets"].items() if entry["kind"] == "internal"), key=natural_key),
                     "outgoing": sorted((net for net, entry in self.found["nets"].items() if entry["kind"] == "outgoing"), key=natural_key),
                     "on_a_plane": sorted((net for net, entry in self.found["nets"].items() if entry["kind"] == "plane"), key=natural_key)},
            "pins": self.pins,
            "exits": [{"net": pin["net"], "pin": pin["at"], "layer": pin["layer"], "ok": pin["ok"]} for pin in self.pins],
            # the nets that leave by their own region (A-114): no pin and no failing row - the region, its width at
            # the edge, what that width carries by the rules engine, what crosses, and whether it is enough
            "exits_by_region": self.by_region,
            "edge_budget": self.found["budget"],
            "failing": self.failing,
            # the pads on nets of a plane or a supply region that have no via yet: not `proven` while one is listed
            "waits": self.waits,
            # the pads HR-SI-06 closes where they stand (A-115, behind V2-CRYSTAL-KEEPOUT): each with its crystal and
            # whether its part is the area's own - no track may be laid to such a pad, whatever the router searches
            # (a row of `failing` that ends on one has the reason `closed_by_rule` and the rule's sentence)
            "closed_by_rule": self.closed_by_rule,
            "skipped": sorted(self.result.get("skipped") or [], key=lambda entry: natural_key(str(entry.get("net")))),
            "nudges": [{"grow": nudge["grow"], "round": nudge["round"], "net": nudge["net"], "between": nudge["between"],
                        "layer": nudge["layer"], "needed_mm": nudge["needed_mm"], "room_before_mm": nudge["room_before_mm"],
                        "gap_mm": nudge.get("gap_mm"),     # the cut as the copper has it: {have, needed} | null (pcbx.nudge)
                        "gained_mm": nudge["gained_mm"], "moves": nudge["moves"], "relaid": nudge["relaid"]}
                       for nudge in self.nudges],
            "moved_parts": sorted({move["id"] for move in moves}, key=natural_key),
            # `grow` 0: on the ground as given; n: on the ground of the n-th growth (only the steps that stand)
            # (A-112) a round of an attempt made with the fan first carries `fan: true` - on the same ground its
            # rounds follow those of the attempt without it
            "rounds": [self._round_told(attempt, entry) for attempt in [*self.earlier, self] for entry in attempt.rounds],
            "growth": self.growth,
            # A-112, behind V2-BUNDLE-ESCAPE: the bundle escape as ONE MORE ATTEMPT of the proof - null where it was
            # not asked (the switch off, nothing failing without it, or no fine-pitch side whose pins leave the area)
            "fan": _fan_told(self.fan),
            # A-116: the pads and vias whose teardrop flag the proof set for its own signal tracks (HR-MFG-04)
            "teardrop_flags": self.teardrops,
            # A-118 (D-076): the parts that stand on the area's ground and are not its own - [{ref, pads, nets}]; with
            # V2-AREA-GUESTS their pads are the area's (their nets have pins), and no such part is ever moved
            "guests": [dict(entry) for entry in self.guests],
            # D-079: `sound` false - a guest has a pad on a net that leaves the area and has no pin (`shut_in`:
            # [{pad, net, part}]): proven for its own parts at most, NOT SOUND as a giant IC, not locked
            "sound": self.sound,
            "shut_in": [dict(entry) for entry in self.shut_in],
            "notes": list(self.notes),
        }


def prove(project, area: Area, *, work_dir, index: Optional[Index] = None, classes: Optional[dict] = None,
          rules: Optional[dict] = None, layer_plan: Optional[dict] = None, time_limit_s: Optional[float] = None,
          nudge: bool = True, grow: bool = True, closed: Optional[Sequence[dict]] = None,
          keep_off: Optional[Sequence] = None, log: Optional[Callable[[str], None]] = None,
          own_zones: Optional[Sequence[str]] = None, ask_kicad: bool = True) -> Proof:
    """Prove one area (see the module text). `project`: the working copy whose board has the area placed;
    `work_dir`: a scratch folder of the run (the boards KiCad fills before a round is routed); `closed`: [{layer |
    None, polygon}] that the area's own copper may not enter (reservations, task A-105); `nudge=False`: no part is
    moved; `grow=False`: the area stays on the ground it was given; `keep_off`: the ground it may not grow onto -
    the polygons of the other areas (shapely shapes or corner lists); `own_zones` (A-114, D-060): the uuids of the
    zones THE RUN ITSELF shaped or changed, as the gate tells them (F2's regions; none today) - a net that leaves by
    such a region fails where the region carries less than what crosses, a region the input brought is named with
    it; `ask_kicad=False` (the command's `--no-drc`): KiCad's DRC is not asked inside the proof either - one more
    try of a round (D-077, pcbx.area.tries) and the attempt with the fan (A-112) then stand by their failing rows
    alone. AreaError where the area cannot be proven at all (not placed, no router in this tree)."""
    if not improve.on(SWITCH):
        raise AreaError(f"the proof of an area is a change of v2 behind the switch {SWITCH}: it is neither kept nor tried "
                        f"(PCBX_TRY={SWITCH})")
    try:
        from ..route import confined as confined_module
    except ImportError as error:
        raise AreaError("the proof routes an area with pcbx.route.confined (task B-304): this tree does not have it "
                        f"yet ({error})") from error
    began = time.perf_counter()
    lines: List[str] = []
    notes: List[str] = []

    def say(text: str) -> None:
        lines.append(text)
        if log is not None:
            log(text)

    if index is None:
        index = Index(project, classes=classes)
    classes = index.classes
    board = project.board()
    area.check(board=board, known=index.parts)
    selected = set(area.parts)
    chosen_refs = {index.parts[key]["ref"] for key in selected}
    others = sorted({part["ref"] for key, part in index.parts.items() if key not in selected} - chosen_refs)
    from ..place import crystal as crystal_module
    model = crystal_module.judged(Model.open(project, classes=classes, fixed=others))     # (A-115: the proof's model is
    #                                                         judged by HR-SI-06 as a rule of the placement)
    # A-105 (behind V2-AREA-RESERVE): WHAT THE AREA KEEPS FREE FOR THE BOARD - its reserved channels on their layers,
    # its via sites on every layer - is closed to the area's own copper (the exits, the rounds, the fan: `closed`),
    # takes no pad of a part a nudge moves (keep-outs of the model), and such an area keeps its polygon: a channel
    # leads from edge to edge of the ground as it was given
    reserved = reserve_module.in_force(area)
    brought = {str(item.uuid) for item in (*board.tracks, *board.vias)}        # the copper the board came with
    kept_as_given = None
    if reserved:
        closed = [*(closed or ()), *reserve_module.closed_to_the_area(area)]
        model.custom_keepouts.extend(reserve_module.keep_outs(area, _Kept))
        model.touch()
        if grow:
            grow = False
            kept_as_given = ("growing was not tried: the area keeps channels or via sites free for the board, and they "
                             "lie where its polygon was given (a channel leads from edge to edge)")
    if layer_plan is None:
        layer_plan = layerplan.plan(project, classes)
    if rules is None:
        rules = rules_module.derive(project, classes, currents_module.estimate(project, classes), plan=layer_plan)
    whole = area.shape()
    # 1. the area is placed
    out = sorted((key for key in selected if not (model.parts[key].on_board and stands_inside(model, key, whole))),
                 key=natural_key)
    if out:
        raise AreaError(f"area {area.id} is not placed: {len(out)} of its parts do not stand inside it "
                        f"({', '.join(out[:8])}{' ...' if len(out) > 8 else ''}) - `pcbx area place` first")
    # a part of the area that a nudge moves stays in the area: in the room it keeps from the edge where it stands
    # in that room now, else in the polygon itself (a part the designer set nearer to the edge). The room is that
    # of the area AS GIVEN: growing the area gives ground to its copper, not to its parts
    context = params.Context(project=project, board=board, rules=rules, classes=classes, layer_plan=layer_plan)
    margin = params.resolve("area.margin", context)
    movable = [key for key in sorted(selected, key=natural_key) if not model.parts[key].fixed]
    _usable, usable_of, _edge_room = rooms(model, area, movable, rules, classes, layer_plan, float(margin.value),
                                           float(params.resolve("nudge.margin", context).value))
    inside_board = whole.intersection(model.outline)
    model.keep_in = {key: (usable_of[key] if stands_inside(model, key, usable_of[key]) else inside_board) for key in movable}
    # the nets that get no exit and no track: they live on a plane or a region (also one the board does not have yet:
    # the router lays no track for it, its pads leave by a via)
    waiting = _waits_for_copper(confined_module, board, layer_plan, rules, classes)
    plan_for_pins = layer_plan
    if waiting:
        plan_for_pins = dict(layer_plan or {})
        plan_for_pins["layers"] = list((layer_plan or {}).get("layers") or []) + [
            {"name": "(planes and regions to come)", "role": "power_regions", "supply_zones": sorted(waiting)}]
    plan = candidates.Plan(project, classes, blocks=index.v1 if index.v1.get("blocks") else None, model=model,
                           layer_plan=layer_plan) if nudge and improve.on(nudge_module.SWITCH) else None
    if nudge and plan is None:
        notes.append(f"no part is nudged: the nudge is behind the switch {nudge_module.SWITCH}, which is neither kept nor tried")

    def attempt(now: Area, step: int, earlier: Sequence[Proof], with_fan: bool = False) -> Optional[Proof]:
        """Steps 2 to 4 on the ground of `now` - the area as given (`step` 0) or grown: its exits, its route, its
        nudges -> the Proof of that attempt. `with_fan` (A-112): THE FAN FIRST - the fine-pitch sides whose pins
        leave the area run to its edge as a bundle before anything is routed, and each tip is its net's exit
        (`_fan_first`); None where the fan gives no pin (nothing is routed then - the caller's mark takes back what
        was laid)."""
        name = f"area {area.id}" + (f", grown {step}" if step else "") + (", the fan first" if with_fan else "")
        # A-115 (D-059): a part of the area's OWN that a hard rule closes where it stands - a pad of a foreign net inside
        # a crystal's keep-out - is moved out before anything is routed: no path can be tried first, the pad is closed
        # by the rule and not by room. A part of another block on the area's ground is named, never moved here
        moved_out = _out_of_the_keepouts(model, plan, now, selected, context, say, name)
        # 2. the exits - none where something stands at the edge that a track cannot pass
        found = pins_module.exits_of(model.board, now, rules, classes, plan_for_pins, edge_clearance_mm=model.edge_clearance,
                                     closed=_closed_by_layer(closed, board), standing=_standing_at_the_edge(board, now))
        fan, slack = None, 1e-6
        if with_fan:
            def set_again(only, fixed):
                return pins_module.exits_of(model.board, now, rules, classes, plan_for_pins,
                                            edge_clearance_mm=model.edge_clearance, closed=_closed_by_layer(closed, board),
                                            standing=_standing_at_the_edge(board, now), only=only, fixed=fixed)
            found, fan = _fan_first(project, model, now, selected, found, earlier, rules, classes, layer_plan, closed,
                                    set_again, say, name)
            if not fan or not fan["pins"]:
                return None
            slack = pins_module.PLACE_MM                  # a tip lies where its copper ends, a slot has four digits
        exits = pins_module.for_router(found["pins"])
        on_planes = [net for net, entry in found["nets"].items() if entry["kind"] == "plane"]
        wrong = pins_module.gaps_hold(found["pins"], found["edge_mm"], slack)
        if wrong:                                          # the pins' own promise; never handed to the router broken
            raise RuntimeError("the exits of the area stand too near to each other: " + "; ".join(wrong[:4]))
        kinds = [entry["kind"] for entry in found["nets"].values()]
        through = found.get("by_region") or []
        say(f"{name}: {kinds.count('internal')} nets inside it, {kinds.count('outgoing')} leave it "
            f"({len(found['pins'])} exits on the edge, "
            + (f"{len(through)} by a region of their own ({', '.join(entry['net'] for entry in through[:6])}), " if through else "")
            + f"{len(found['unserved'])} without room there), "
            f"{kinds.count('plane')} live on a plane")
        # 3. / 4. route, and where a cut is too narrow: nudge and route again
        folder = Path(work_dir) / "fan" if with_fan else Path(work_dir)      # (the boards of its rounds, apart)
        rounds, stands, kept_board = route_rounds(project, model, plan, rules, classes, layer_plan, keep_in=now.shape(),
                                                  layers=list(now.layers), nets=None, exits=exits, closed=list(closed or []),
                                                  work_dir=folder / f"grown_{step}" if step else folder,
                                                  time_limit_s=time_limit_s, began=began, say=say, name=name,
                                                  confined_module=confined_module,
                                                  # A-116: a connection that ends on a pad a hard rule closes is asked
                                                  # no nudge - the pads as the placement stands after each round
                                                  closed_now=lambda: [row["pad"] for row in
                                                                      _closed_by_rule(model, now, selected, [])],
                                                  # D-077: every try of a round that is on, and the ONE rule
                                                  # by which it stands (KiCad's word after the mends)
                                                  round_try=_round_try(
                                                      _kicads_word_of_a_round(project, area, found["pins"], classes,
                                                                              rules, layer_plan, say)
                                                      if ask_kicad else None, on_planes,
                                                      # D-087: ... counted with the pads that wait on each board
                                                      waiting=lambda a_board: _waiting_pads(
                                                          a_board, now, on_planes, waiting,
                                                          _home_layers(layer_plan, classes)),
                                                      # A-107: where a round ends with waits, the fan-out first
                                                      first=_fanout_first(
                                                          project, now,
                                                          sorted({model.parts[key].fp.ref for key in selected}, key=natural_key),
                                                          rules, classes, layer_plan, closed, on_planes, waiting,
                                                          _home_layers(layer_plan, classes))))
        _regions_on_the_fill(kept_board, now, found, rules, notes, say, name, own_zones or ())   # A-114: on KiCad's fill
        guests = pins_module.guests_of(model.board, now)
        one = Proof(now, model, kept_board, found, rounds, stands, time.perf_counter() - began, lines, notes,
                    given=area, grow=step, earlier=earlier,
                    waits=_waits_for_a_via(kept_board, now, on_planes, waiting, _home_layers(layer_plan, classes)),
                    closed_by_rule=_closed_by_rule(model, now, selected, notes), before=moved_out,
                    guests=guests, shut_in=_shut_in(guests, found, pins_module.plane_nets(classes, plan_for_pins)),
                    fan=fan)
        # A-118 (D-076): the copper behind an exit is PROVEN for the exit's rating - a piece of it that is narrower
        # than the rating needs is a failing row (on the area's own board the gate reads that run at 0 A)
        thin = _too_narrow_behind_the_exits(kept_board, one.pins, rules)
        if thin:
            one.refuse(thin)
            say(f"{name}: the copper behind {len(thin)} exit{'s' if len(thin) != 1 else ''} is narrower than its rating "
                f"needs ({', '.join(row['net'] for row in thin[:6])})")
        if reserved:
            # A-105: A RESERVATION THAT IS NOT FREE IS NO PROOF - a pad that stands in a channel or on a via site, and
            # copper this proof laid there (none can be: it is closed to every round - asked all the same)
            laid = {str(item.uuid) for item in (*kept_board.tracks, *kept_board.vias)} - brought
            taken = reserve_module.failing(kept_board, now, laid=laid)
            if taken:
                one.refuse(taken)
                say(f"{name}: what the area keeps free for the board is NOT FREE - "
                    + "; ".join(row["said"] for row in taken[:3]) + (f" (and {len(taken) - 3} more)" if len(taken) > 3 else ""))
        return one

    def grown(now: Area, step: int, earlier: Sequence[Proof]) -> Proof:
        """An attempt on GROWN ground, in the way of the attempt it stands on (A-112): where that one stands with its
        fan, the fan is laid again from nothing - the edge has moved, a tip stands ON it - and where the grown ground
        gives the fan no pin, the old fan goes and the router sets every exit."""
        if earlier and earlier[-1].with_fan:
            mark = model.mark()
            after = attempt(now, step, earlier, True)
            if after is not None:
                return after
            model.take_back(mark)
            _fans_off(model, earlier)
        return attempt(now, step, earlier)

    # A-118 (D-076): a part that stands on the area's ground and is not one of its own is NAMED - never moved (it is
    # fixed in the model like every part that is not the area's), its pads joined like the area's own
    for guest in pins_module.guests_of(board, area):
        nets = ", ".join(guest["nets"][:6]) + (" ..." if len(guest["nets"]) > 6 else "")
        notes.append(
            f"{guest['ref']} stands on the area's ground and is not one of its parts ({len(guest['pads'])} pad"
            f"{'s' if len(guest['pads']) != 1 else ''} in the polygon: {', '.join(guest['pads'][:6])}"
            f"{' ...' if len(guest['pads']) > 6 else ''}; {nets or 'no net'}): "
            + ("its pads are read as the area's - its nets leave by the area's pins" if improve.on(pins_module.GUESTS_SWITCH)
               else f"a net that only it has in the area gets no pin (the switch {pins_module.GUESTS_SWITCH} is neither "
                    f"kept nor tried)")
            + " - select it into the area or give the polygon a hole; it is never moved here")
    proof = attempt(area, 0, ())
    # 4b. (A-112) still not all routed, and a fine-pitch side has pins that leave: ONE MORE ATTEMPT, THE FAN FIRST
    if proof.failing:
        def kicad_says(one: Proof, tag: str) -> Optional[dict]:
            return _kicads_word_of_an_attempt(project, area, one, Path(work_dir) / "judged" / tag, classes, rules,
                                              layer_plan, say)
        proof = _the_fan_once_more(proof, attempt, model, time_limit_s, began, say, kicad_says if ask_kicad else None)
    # 5. still not all routed: the area grows
    if proof.failing and grow:
        # the ground it may not take: the other areas, and every part that is not its own with the area's margin
        # round it (a part in the added ground would stand in the area without being a part of it)
        taken = [_shape(entry) for entry in keep_off or ()]
        for key in sorted(model.parts, key=natural_key):
            body = None if key in selected else body_of(model, key)
            if body is not None and not body.is_empty:
                taken.append(body.buffer(float(margin.value)))
        proof = _grow(proof, grown, model, context, taken, time_limit_s, began, say)
    else:
        _not_grown(proof, "not needed: nothing is open on the ground it was given" if not proof.failing
                   else kept_as_given or "growing was not tried: it is switched off (grow=False, `--no-grow`)")
    # A-116 (D-063): HR-MFG-04 is the proof's own to keep - the teardrop flags of the pads and vias its signal tracks
    # end on, set as every run of pcbx sets them for the copper it lays (KiCad builds the teardrops from the flag
    # when it fills): the gate that is asked about the proof's board judges them
    proof.teardrops = _teardrop_flags(proof.board, project, classes)
    proof.seconds = time.perf_counter() - began
    say(f"area {area.id}: {proof.state.upper().replace('_', ' ')}"
        + (f" - {len(proof.failing)} failing: {', '.join(entry['net'] for entry in proof.failing[:8])}" if proof.failing else "")
        + (f" - {sum(len(entry['pads']) for entry in proof.waits)} pads of {len(proof.waits)} nets on a plane or a region "
           f"have no via yet: {', '.join(entry['net'] for entry in proof.waits[:8])}" if proof.waits else "")
        + (f"; {len(proof.nudges)} nudges" if proof.nudges else "")
        + (f"; grown by {proof.growth['added_mm2']:g} mm2" if proof.growth and proof.growth["stands"] else "")
        + f" ({proof.seconds:.1f} s)")
    return proof


def _shut_in(guests: Sequence[dict], found: dict, on_planes) -> List[dict]:
    """D-079: THE GUEST PADS THAT NO PIN OF THE AREA SERVES. A pad of a part that is not the area's, in its polygon
    (`guests`: pcbx.area.pins.guests_of), on a net that LEAVES the polygon and has neither a pin on the area's edge
    nor a region of its own across it (`found`: the exits), and that does not live on a plane or a supply region
    (`on_planes`: its pads go there by a via). Under the closure of the board-level job nothing of the board is laid
    into a proven area: such a pad is shut in - the area is not SOUND as a giant IC. A net every pad of which stands
    in the polygon leaves nowhere and shuts nothing in; a net the area's own parts have too is served by its pin.
    -> [{"pad", "net", "part"}], by pad."""
    served = {pin["net"] for pin in found.get("pins") or []} | {entry["net"] for entry in found.get("by_region") or []}
    held = set(on_planes or ())
    rows = []
    for guest in guests:
        for name, net in (guest.get("pad_nets") or {}).items():
            if net in served or net in held or net not in (guest.get("leaving") or []):
                continue
            rows.append({"pad": name, "net": net, "part": guest["ref"]})
    rows.sort(key=lambda row: natural_key(row["pad"]))
    return rows


def _too_narrow_behind_the_exits(board, pins: Sequence[dict], rules: Optional[dict]) -> List[dict]:
    """A-118 (D-076): THE COPPER BEHIND AN EXIT IS PROVEN FOR THE EXIT'S RATING. On the area's own board the run from
    an exit back to the first pad or branch of its net carries nothing - beyond the exit there is no pad, and the gate
    reads a bridge with the pad currents of the copper as it stands (V-002: 0 A at proof time) - so no judgement of
    that board says anything of it; joined on the board it is read at the exit's rating. The proof therefore walks
    that run itself, for every REACHED pin WITH A RATING (`current_a`): from the exit's point, piece by piece, through
    vias, until a pad of the net or a branch (from there on the copper lies between pads: the gate's to read) - and
    every piece must be as wide as the rating needs on its layer (the pin's own `width_mm` on the exit's layer,
    pcbx.area.pins.width_for_rating on another; a piece that ends on a pad may be as narrow as the neck rules.json
    allows at that pad). EVERY piece that ends on the exit's point is asked, not one: a stray piece beside the exit's
    own run is copper of the pin too.
    -> the failing rows, one a pin with a narrow piece (its narrowest): reason `exit_too_narrow`, `said` names the
       width, where, the rating and the width it needs; `track`, `amps`, `width_mm`, `needs_mm` beside the usual keys
       (the cut names no width: neither a nudge nor growth is asked - room does not widen a track)."""
    import math

    reach = pins_module.PLACE_MM
    pads_of = board.net_pads()
    rows: List[dict] = []
    for pin in pins:
        amps = pin.get("current_a")
        if not pin.get("ok") or not amps:
            continue
        net, exit_layer = pin["net"], pin["layer"]
        entry = ((rules or {}).get("nets") or {}).get(net) or {}
        necks = entry.get("neck") or {}
        tracks = [track for track in board.tracks if track.net == net]
        vias = [via for via in board.vias if via.net == net]
        pads = [pad for pad in pads_of.get(net, []) if pad.copper_layers]

        def needed_on(layer: str) -> Optional[float]:
            if layer == exit_layer:
                return float(pin["width_mm"])
            return pins_module.width_for_rating(rules, net, layer, float(amps))

        def pad_at(point, layer: str):
            from shapely.geometry import Point
            here = Point(point)
            for pad in pads:
                if layer not in pad.copper_layers:
                    continue
                shape = pad.polygon(layer)
                if shape is not None and not shape.is_empty and shape.distance(here) <= reach:
                    return pad
            return None

        seen = set()
        worst = None                                           # (how much is missing, the piece, its need)
        frontier = [((float(pin["at"][0]), float(pin["at"][1])), exit_layer, True)]
        visited = set()
        crossed = set()                                        # (a via, a layer it was met on)
        while frontier:
            point, layer, first = frontier.pop()
            mark = (round(point[0], 4), round(point[1], 4), layer)
            if mark in visited:
                continue
            visited.add(mark)
            if not first and pad_at(point, layer) is not None:
                continue                                       # a pad of the net: the run has arrived
            here = [track for track in tracks if track.layer == layer and id(track) not in seen and min(
                math.hypot(track.start[0] - point[0], track.start[1] - point[1]),
                math.hypot(track.end[0] - point[0], track.end[1] - point[1])) <= reach]
            through = [via for via in vias if math.hypot(via.x - point[0], via.y - point[1]) <= max(reach, via.size / 2.0)
                       and layer in via.layers]
            onward = []                                        # the layers a via here leads on to (not back)
            for via in through:
                crossed.add((id(via), layer))
                onward.extend((via, other) for other in via.layers if (id(via), other) not in crossed)
            if not first and len(here) + len(onward) > 1:
                continue                                       # a branch: beyond it the copper lies between pads
            for track in here:
                seen.add(id(track))
                at_start = math.hypot(track.start[0] - point[0], track.start[1] - point[1]) <= reach
                far = tuple(track.end) if at_start else tuple(track.start)
                need = needed_on(layer)
                arrived = pad_at(far, layer)
                if need is not None and arrived is not None and arrived.name in necks:
                    need = min(need, float((necks[arrived.name] or {}).get("width_mm") or need))
                if need is not None and float(track.width) < need - 1e-6:
                    missing = need - float(track.width)
                    if worst is None or missing > worst[0] + 1e-9:
                        worst = (missing, track, need)
                frontier.append(((float(far[0]), float(far[1])), layer, False))
            for via, other in onward:
                crossed.add((id(via), other))
                frontier.append(((float(via.x), float(via.y)), other, False))
        if worst is None:
            continue
        _missing, track, need = worst
        middle = [round((track.start[0] + track.end[0]) / 2.0, 4), round((track.start[1] + track.end[1]) / 2.0, 4)]
        rows.append({
            "net": net, "ends": [pin.get("from"), f"exit:{exit_layer}@{pin['at'][0]},{pin['at'][1]}"],
            "reason": EXIT_TOO_NARROW,
            "said": f"HR-PWR-01: the copper behind the exit is {float(track.width):.3f} mm wide on {track.layer} at "
                    f"({middle[0]:.2f}, {middle[1]:.2f}) where the exit's rating of {float(amps):g} A needs {need:.3f} mm",
            "cut": {"between": ["rule:HR-PWR-01"], "room_mm": None, "needed_mm": None, "layer": track.layer, "at": middle},
            "hemmed_by": ["rule:HR-PWR-01"], "tried": [], "track": str(track.uuid), "amps": float(amps),
            "width_mm": float(track.width), "needs_mm": round(float(need), 4)})
    return rows


def _tries() -> List[tries_module.Try]:
    """THE TRIES OF A ROUND THAT ARE ON (D-077; `TRIES`) - each behind its owner's switch, each taken BY NAME from
    its owner's module, lazily: a tree without the module or without one of the two names has no such try. Today:
    B-313's GROUPS OF VIAS - a connection whose current needs N vias at one place gets them together (pcbx.route.
    power: `asks_for_groups(result)` names the failing rows that ask for it, inside `trying()` the router of an area
    lays groups; V2-VIA-GROUPS) - B-311's PAIR IN LEGS (pcbx.route.pairs: `asks(result)`, `routing()`;
    V2-ROUTE-PAIR-LEGS) - and B-318's RIP-UP INSIDE AN AREA (pcbx.route.confined: `asks_for_ripup(result)` names the
    open rows that copper of a net THIS round laid hems, inside `ripping()` the router takes that copper up behind its
    second chance; V2-AREA-RIPUP). A try that stood is on in the tries after it (pcbx.area.tries.round_with)."""
    import importlib

    found: List[tries_module.Try] = []
    for name, switch, module_name, asks_name, routing_name in TRIES:
        if not improve.on(switch):
            continue
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        asks, routing = getattr(module, asks_name, None), getattr(module, routing_name, None)
        if asks is not None and routing is not None:
            found.append(tries_module.Try(name, asks, routing))
    return found


def _round_try(errors_of: Optional[Callable] = None, waits: Sequence[str] = (),
               waiting: Optional[Callable[[object], int]] = None,
               first: Optional[tries_module.Try] = None) -> Optional[Callable]:
    """D-077: ONE MORE TRY OF AN AREA'S ROUND IS NEVER LAID INSTEAD OF IT, AND ONE RULE DECIDES WHICH STANDS -
    pcbx.area.tries.round_with for the tries that are on (`_tries`), handed to the rounds (pcbx.nudge.path.
    route_rounds `round_try`). `errors_of`: KiCad's word on a round's board after its mends (`_kicads_word_of_a_
    round`; None - KiCad is not asked, the rows alone decide); `waits`: the nets that live on a plane or a region -
    their open connections are no failing rows; `waiting` (D-087: the one count is the area's open needs):
    `waiting(board) -> int`, how many pads of the area wait for their via on a round's board (`_waiting_pads`) -
    counted with the failing rows on both sides of every try; `first`: a try of the proof's OWN making, made
    before the owners' (A-107: the fan-out first, `_fanout_first` - it needs the area and its board, no owner's two
    names give it). None where no try is on: a round is one route, as it was."""
    found = ([first] if first is not None else []) + _tries()
    if not found:
        return None
    more = {} if waiting is None else {"waiting": waiting}
    return tries_module.round_with(found, errors_of=errors_of, waits=waits, **more)


def _fanout_first(project, now: Area, refs: Sequence[str], rules: Optional[dict], classes: Optional[dict],
                  layer_plan: Optional[dict], closed, on_planes: Sequence[str], waiting: Dict[str, str],
                  home: Optional[Dict[str, set]]) -> Optional[tries_module.Try]:
    """A-107 (D-077, D-087; the ruling of 2026-12-08 06:42; BUILDER-B's B-303, swarm/INTERFACES.md B.1): THE FAN-OUT
    FIRST IS ONE MORE TRY OF A ROUND, NEVER INSTEAD OF IT. Asked for only where the round as it stands ends with
    WAITS - pads of the area's parts on a net that lives on a plane or a region (`on_planes`) that have no way there
    (`_waits_for_a_via`, read on the round's board). The try: on the round's FRESH board, before it is routed once
    more, `pcbx.fanout.first.for_the_proof` gives the ICs of the area their inward fan-out and every other pad on a
    plane its stub and via (`refs`: every part of the area; `inside`: its polygon as it is now; `reserved`: the
    polygons closed to it); that copper is LOCKED - the round routes round it and takes none of it off - and
    pcbx.route.confined reads a pad with a via of its own as a released pad (behind the same switch).
    IT STANDS BY THE ONE COUNT OF EVERY TRY (D-087: the area's open needs - failing rows AND waiting pads, on both
    boards; KiCad's errors per type). BUILDER-B's probe on esc_gate_driver reads: plain 13 + 3 = 16, with the
    fan-out 19 + 0 = 19 - the plain round stands; nothing open and three pads waiting against nothing at all - the
    fan-out stands and the area is proven.
    -> None while V2-FANOUT-FIRST is neither kept nor tried, or where this tree's pcbx.fanout.first has no
       `for_the_proof`; else the pcbx.area.tries.Try (its record's `before`: what the fan-out laid - no clock)."""
    if not improve.on(FANOUT_FIRST_SWITCH):
        return None
    try:
        from ..fanout import first as first_module
    except ImportError:
        return None
    lay = getattr(first_module, "for_the_proof", None)
    if lay is None:
        return None

    def asks(result, board) -> List[str]:
        return [f"{entry['net']}: {pad} waits for its via"
                for entry in _waits_for_a_via(board, now, on_planes, waiting, home) for pad in entry["pads"]]

    def before(board) -> dict:
        from ..designrules import Rules
        told = lay(board, list(refs), rules, Rules(board, project.pro, project.dru), classes=classes,
                   layer_plan=layer_plan, inside=now.shape(), reserved=[entry["polygon"] for entry in closed or ()],
                   plane_pads=True)
        if told is None:                                   # no IC of the table and no pad on a supply or ground net
            return {"laid": 0}
        held = set(told.get("uuids") or ())
        for item in [*board.tracks, *board.vias]:
            if item.uuid in held:
                board.set_locked(item, True)               # the round lays round it and takes none of it off
        return {"laid": len(held),
                "served": {ref: list(pads) for ref, pads in sorted((told.get("served") or {}).items())},
                "unserved": {ref: [row.get("pad") for row in rows] for ref, rows in sorted((told.get("unserved") or {}).items())},
                "plane_vias": [{key: row.get(key) for key in ("pad", "net", "ok", "vias", "reason")}
                               for row in told.get("plane_vias") or []],
                "released": list(told.get("released") or []), "waiting": list(told.get("waiting") or []),
                "no_plane": [dict(entry) for entry in told.get("no_plane") or []],
                "left_the_area": list(told.get("left_the_area") or []), "late": list(told.get("late") or []),
                "counts_put_off": [dict(entry) for entry in told.get("counts_put_off") or []]}

    return tries_module.Try(FANOUT_FIRST, asks, None, before=before, of_the_board=True)


def _waiting_pads(board, area: Area, nets: Sequence[str], why: Dict[str, str], home: Optional[Dict[str, set]]) -> int:
    """D-087: HOW MANY PADS OF THE AREA WAIT FOR THEIR VIA on `board` - the pads `_waits_for_a_via` names there (of
    the nets that live on a plane or a region), counted one by one. With the failing rows they are the area's OPEN
    NEEDS: the one count by which a try stands (pcbx.area.tries)."""
    return sum(len(entry["pads"]) for entry in _waits_for_a_via(board, area, nets, why, home))


def _kicads_word_of_a_round(project, area: Area, pins: Sequence[dict], classes: Optional[dict], rules: Optional[dict],
                            layer_plan: Optional[dict], say: Callable[[str], None]) -> Callable:
    """-> `errors_of(board, result, folder)` for pcbx.area.tries: KiCad's DRC of ONE round's board against the
    input, the dangling ends on the exits THIS round reached set apart (D-039), AFTER THE ROUND'S OWN MENDS (D-077):
    the board is saved below `folder`, and a thermal relief its copper starves is answered there as `pcbx area
    prove` answers one at its end (pcbx.area.reliefs.kicads_word, A-117 - KiCad asked again, its word on the board
    that stands). The mend stays on that copy: the board of the round is not changed - the command mends the board
    that stands at the end, with the same function. -> pcbx.area.runfolder.drc_compare's answer; None where KiCad
    could not be asked (said; the plain round stands then)."""
    import sys
    import traceback
    from types import SimpleNamespace

    from . import reliefs
    name = f"area_{area.id}"
    ready = SimpleNamespace(project=project, classes=classes, rules=rules, layer_plan=layer_plan)

    def errors_of(board, result: dict, folder) -> Optional[dict]:
        try:
            folder = Path(folder)
            folder.mkdir(parents=True, exist_ok=True)
            board_path = board.save(folder / project.pcb_path.name)
            reached = {(entry["net"], entry["layer"], tuple(entry["at"])): bool(entry.get("ok"))
                       for entry in result.get("exits") or []}
            exits = [dict(pin, ok=reached.get((pin["net"], pin["layer"], tuple(pin["at"])), False)) for pin in pins]
            asked, _told = reliefs.kicads_word(folder, name, project.pcb_path, board_path, ready, log=say, exits=exits)
            return asked
        except Exception as error:                     # KiCad could not be asked: said - never read as a pass
            traceback.print_exc(file=sys.stderr)
            say(f"area {area.id}: KiCad's DRC could not be asked about a round's board "
                f"({type(error).__name__}: {str(error)[:200]})")
            return None

    return errors_of


def _teardrop_flags(board, project, classes: dict) -> dict:
    """HR-MFG-04 on the copper the proof laid (pcbx.route.teardrops.flag: the flag on every pad and via a new SIGNAL
    track ends on; supply, ground and switch nodes get none; an exit's end on the edge has no pad and gets none).
    What is new: the tracks and vias `board` has and the board file of the working copy has not.
    -> {"pads": [names], "vias": n, "ends": n} - what was flagged here."""
    from ..board import Board
    from ..route import teardrops as teardrops_module
    given = Board.load(project.pcb_path)
    known = {str(item.uuid) for item in [*given.tracks, *given.vias]}
    tracks = [track for track in board.tracks if str(track.uuid) not in known]
    vias = [via for via in board.vias if str(via.uuid) not in known]
    done = teardrops_module.flag(board, tracks, vias, classes)
    return {"pads": sorted((str(name) for name in done.get("pads") or []), key=natural_key),
            "vias": int(done.get("vias") or 0), "ends": int(done.get("ends") or 0)}


def _the_fan_once_more(first: Proof, attempt: Callable, model: Model, time_limit_s: Optional[float], began: float,
                       say: Callable[[str], None], kicad_says: Optional[Callable] = None) -> Proof:
    """A-112, behind V2-BUNDLE-ESCAPE: THE BUNDLE ESCAPE AS ONE MORE ATTEMPT OF THE PROOF (the lesson of A-110's night:
    a fan is tried beside the way that stands, never instead of it). `first`: the proof as it is without the fan, with
    failing rows. The same ground is proven once more with the fan first - on the placement `first` left, as a grown
    attempt stands on the one before it - and THE ONE RULE OF EVERY TRY decides which of the two stands (D-077,
    pcbx.area.tries.stands): the attempt with the fan only where it has FEWER OPEN NEEDS - failing rows and pads that
    wait for their via, counted together on both attempts (D-087) - AND KiCad's DRC counts no
    error more on its board than on the board without it, of any type, each board read after its own mends
    (`kicad_says(proof, tag) -> pcbx.area.runfolder.drc_compare's answer | None`: `_kicads_word_of_a_round` for the
    attempt's board; asked only where the rows are fewer, about both boards; None: KiCad is not asked - `ask_kicad=
    False` - and the rows alone decide). A tie stands without the fan, and the model is as `first` left it. An area
    that is proven without the fan never comes here: no area can fall by it. The cost is one more route of the area
    where the first one fails.
    -> the proof that stands; its `fan` says what was tried: {"parts": [pcbx.bundle.escape's result per part],
       "pins": the exits the fan gave, "left": [{"net", "pad", "reason"}], "tried", and the record of a try as
       pcbx.area.tries writes it - "name": "fan", "stood": "plain" | "fan", "failing": [without, with | None],
       "waiting": [without, with] (only where a pad waits for its via in one of the two attempts),
       "errors": [without | None, with | None], "more": {type: [without, with]}, "why" -, "said"} - None where there
       was nothing to try (the switch off, or no fine-pitch side of a part of the area has a pin that leaves it)."""
    try:
        from .. import bundle as bundle_module
    except ImportError:                                    # a tree without pcbx.bundle (task A-110)
        return first
    if not improve.on(bundle_module.SWITCH):
        return first
    name = f"area {first.given.id}"
    once = float(first.rounds[0]["seconds"])
    left = None if time_limit_s is None else float(time_limit_s) - (time.perf_counter() - began)
    if left is not None and left < once:
        why = "the time limit leaves less than routing the area once more takes"
        first.fan = {"parts": [], "pins": 0, "left": [], "tried": False, "name": FAN, "stood": tries_module.PLAIN,
                     "failing": [len(first.failing), None], "errors": [None, None], "more": {}, "why": why,
                     "said": f"the bundle escape was not tried: {why}"}
        pads = sum(len(entry["pads"]) for entry in first.waits)
        if pads:                                           # D-087: the pads that wait without it, as a round's try names them
            first.fan["waiting"] = [pads, None]
        say(f"{name}: {first.fan['said']} ({max(left, 0.0):.0f} s are left, one route took {once:.0f} s)")
        return first
    mark = model.mark()
    # the fan's copper is laid on the model's board: its uuids depend on the input alone (the same input, the same
    # bytes) - and so do those of every fan a grown attempt lays after it
    model.board.seed_uuids(f"area {first.given.id}: the fan first")
    after = attempt(first.area, first.grow, [*first.earlier, first], True)
    if after is None:                                      # no fine-pitch side has a pin the fan can give: nothing to try
        model.take_back(mark)
        model.touch()
        return first
    refs = ", ".join(str(result["ref"]) for result in after.fan["parts"])
    errors = None if kicad_says is None else (lambda: kicad_says(first, "without_the_fan"),
                                              lambda: kicad_says(after, "with_the_fan"))
    # D-087: the one count is the area's open needs - the failing rows and the pads that wait for their via
    verdict = tries_module.stands(FAN, len(first.failing), len(after.failing), errors,
                                  waiting=(sum(len(entry["pads"]) for entry in first.waits),
                                           sum(len(entry["pads"]) for entry in after.waits)))
    told = dict(after.fan, tried=True, name=FAN, **verdict)
    if verdict["stood"] == FAN:
        said = f"the bundle escape stands - {after.fan['pins']} exits by the fan of {refs}: {verdict['why']}"
        after.fan = dict(told, said=said)
        for entry in after.failing:
            entry["tried"] = list(entry["tried"]) + [said]
        say(f"{name}: {said}")
        return after
    model.take_back(mark)                                  # its copper and its nudges: the model is as `first` left it
    model.touch()
    said = (f"the bundle escape was tried - {after.fan['pins']} exits by the fan of {refs}: {verdict['why']} - taken back")
    first.fan = dict(told, said=said)
    for entry in first.failing:                            # what was tried for it besides the nudges
        entry["tried"] = list(entry["tried"]) + [said]
    say(f"{name}: {said}")
    return first


def _kicads_word_of_an_attempt(project, area: Area, one: Proof, folder: Path, classes: Optional[dict],
                               rules: Optional[dict], layer_plan: Optional[dict], say: Callable[[str], None]) -> Optional[dict]:
    """KiCad's word on ONE ATTEMPT's board after its own mends - the question of every try (D-077), asked for the
    choice between the attempt with the fan and the one without (A-112): `_kicads_word_of_a_round` with the board of
    the attempt, the result of its round that stands (the exits THAT round reached are set apart) and its own pins,
    saved and asked below `folder`. The attempt's board is not changed: the command mends the board that stands at
    the end. -> pcbx.area.runfolder.drc_compare's answer; None where KiCad could not be asked."""
    word = _kicads_word_of_a_round(project, area, one.found["pins"], classes, rules, layer_plan, say)
    return word(one.board, one.result, folder)


def _fans_off(model: Model, earlier: Sequence[Proof]) -> int:
    """Take the copper of the fans that stand - those of the attempts `earlier` that were made with the fan first -
    off the model's board (pcbx.bundle.items_on finds each stub's pieces as they lie there): a grown area has
    another edge, and a tip stands ON the edge. Through the board's own undo stack: a step that is taken back
    brings them back. -> how many tracks went."""
    before = [result for attempt in earlier if attempt.with_fan for result in ((attempt.fan or {}).get("parts") or [])]
    if not before:
        return 0
    from .. import bundle as bundle_module
    board = model.board
    gone = set(bundle_module.items_on(board, before)["tracks"])
    tracks = [track for track in board.tracks if track.uuid in gone]
    for track in tracks:
        board.remove(track)
    if tracks:
        model.touch()
    return len(tracks)


def _fan_first(project, model: Model, area: Area, own, found: dict, earlier: Sequence[Proof], rules: Optional[dict],
               classes: Optional[dict], layer_plan: Optional[dict], closed: Optional[Sequence[dict]],
               set_again: Callable, say: Callable[[str], None], name: str):
    """A-112, behind V2-BUNDLE-ESCAPE: THE FAN FIRST. A fine-pitch side of a part of the area whose pins leave the
    area goes out as a BUNDLE before anything is routed (pcbx.bundle.escape with `to_edge` = the area's polygon: a
    track straight out of each pad, turned in order, ended ON the edge) - a router that lays one net at a time boxes
    such a row in. Each tip IS that net's exit: the route finds it reached (pcbx.route.confined: copper lies on it
    already). A pin the fan cannot give - something stands in its way, the fan reaches over the edge, its net has
    two pins on the part - falls to the router: its exit is set where the edge has room beside the fan's
    (pcbx.area.pins.exits_of with `only` and `fixed`) and carries the fan's reason (`fan`).
    found      pcbx.area.pins.exits_of of this attempt for every net (the ideal places; the nets' kinds)
    earlier    the attempts this one stands on: the fans that stand are taken off the model's board first
    set_again  callable(only, fixed) -> exits_of for the nets of `only` beside the pins `fixed`
    A supply or a ground net is never given to the fan (the classes' `supply_nets` and `ground_nets`): its exit is
    the usual one, at its own width.
    -> (found as the route gets it: the fan's pins with `by: "bundle"`, the others with `by: "router"`;
        {"parts": [pcbx.bundle.escape's result per part], "pins": n, "left": [{"net", "pad", "reason"}]} - None
        where no part of the area has a tight side with a pin that leaves)."""
    from shapely.geometry import LineString, Point

    from .. import bundle as bundle_module
    from ..designrules import Rules
    board = model.board
    _fans_off(model, earlier)
    shape = area.shape()
    ring = LineString(list(shape.exterior.coords))
    length = float(ring.length)
    by_region = {entry["net"] for entry in found.get("by_region") or []}
    leaving = {net for net, entry in found["nets"].items() if entry["kind"] == "outgoing"}
    staying = {net for net, entry in found["nets"].items() if entry["kind"] == "internal"}
    asked = {pin["net"]: pin for pin in found["pins"]}        # what the usual reading gave each net: its ideal place
    # A SUPPLY OR A GROUND NET IS NOT THE FAN'S (pcbx.bundle, WHAT IT IS NOT): a stub is as wide as a signal track and
    # never wider than its pad - such a net leaves by the exit the usual reading sets, at the width its current asks
    supply = set((classes or {}).get("supply_nets") or []) | set((classes or {}).get("ground_nets") or [])
    design = Rules(board, project.pro, project.dru)
    reserved = [entry["polygon"] for entry in closed or ()]   # A-105's reservations: closed to the fan on every layer
    results, pins, left = [], [], []
    served: set = set()
    for key in sorted(own, key=natural_key):
        part = model.parts[key]
        footprint = part.fp
        if not part.on_board or key != footprint.ref:        # (a reference the board has twice: the router's)
            continue
        here = sorted({pad.net for pad in footprint.pads if pad.net in leaving and pad.net not in by_region
                       and pad.net not in served and pad.net not in supply}, key=natural_key)
        stay = sorted({pad.net for pad in footprint.pads if pad.net in staying}, key=natural_key)
        if not here:
            continue

        def drawn_for(nets, ref=footprint.ref, stay=stay):
            return bundle_module.plan(board, ref, rules, design, classes=classes, layer_plan=layer_plan, nets=nets,
                                      vias=False, to_edge=shape, only_tight=True, stay=stay)
        drawn = drawn_for(here)
        # ONE exit a net: a net with two pins at different places of the part is the router's (a second stub to the
        # edge would be an open end that is no exit)
        count: Dict[str, int] = {}
        for pin in drawn["pins"]:
            count[pin["net"]] = count.get(pin["net"], 0) + 1
        twice = sorted((net for net, number in count.items() if number > 1), key=natural_key)
        if twice:
            left.extend({"net": net, "pad": None,
                         "reason": f"the net has {count[net]} pins on {footprint.ref}: one exit a net - the router joins "
                                   f"them and lays its exit"} for net in twice)
            here = [net for net in here if net not in twice]
            if not here:
                continue
            drawn = drawn_for(here)
        if not [pin for pin in drawn["pins"] if pin["ends"] is not None and not bundle_module.has_copper(board, pin["pad"])]:
            continue                                          # no side of it is tight - or every pin has its copper
        result = bundle_module.escape(board, footprint.ref, rules, design, classes=classes, layer_plan=layer_plan,
                                      nets=here, vias=False, to_edge=shape, reserved=reserved, only_tight=True, stay=stay)
        results.append(result)
        clearance_of = {pin["pad"].name: float(pin["clearance"]) for pin in drawn["pins"]}
        width_of = {stub["pad"]: float(stub["width_mm"]) for stub in result["stubs"]}
        for tip in result["tips"]:
            usual = asked.get(tip["net"]) or {}
            at = [round(float(tip["at"][0]), 4), round(float(tip["at"][1]), 4)]
            slot = float(ring.project(Point(tip["at"])))      # NOT rounded: two tips of a side stand `_apart` exactly
            ideal = list(usual.get("ideal") or at)
            moved = abs(slot - float(ring.project(Point(ideal))))
            width, clearance = width_of[tip["pad"]], clearance_of[tip["pad"]]
            pins.append({"net": tip["net"], "layer": tip["layer"], "at": at, "slot": slot, "width_mm": width,
                         "clearance_mm": clearance, "need_mm": round(width + clearance, 4),
                         "current_a": usual.get("current_a"), "kind": "track", "to": usual.get("to"), "from": tip["pad"],
                         "ideal": ideal, "moved_mm": round(min(moved, length - moved), 4), "by": "bundle"})
            served.add(tip["net"])
        left.extend({"net": row["net"], "pad": row["pad"], "reason": row["reason"]} for row in result["unserved"])
        pitches = ", ".join(f"{side} {entry['pitch_mm'][0]:g} -> {entry['pitch_mm'][1]:g} mm"
                            for side, entry in result["sides"].items()
                            if entry.get("pitch_mm") and entry["pitch_mm"][0] is not None and entry["pitch_mm"][1] is not None)
        say(f"{name}: bundle escape of {footprint.ref} - {len(result['tips'])} of {result['pins']} pins that leave the area "
            f"run to its edge as a bundle" + (f" (pitch {pitches})" if pitches else "")
            + f"; {len(result['unserved'])} are left to the router"
            + (f" ({', '.join(str(row['pad']) for row in result['unserved'][:8])})" if result["unserved"] else ""))
    if not results:
        return found, None
    model.touch()                                             # the obstacle index follows the new copper
    fan = {"parts": results, "pins": len(pins), "left": left}
    if not pins:
        return found, fan
    why: Dict[str, str] = {}
    for row in left:
        why.setdefault(row["net"], row["reason"])
    rest = set_again(sorted(leaving - served, key=natural_key), pins)
    others = [dict(pin, by="router", **({"fan": why[pin["net"]]} if pin["net"] in why else {})) for pin in rest["pins"]]
    merged = sorted(pins + others,
                    key=lambda entry: (board.copper_layers.index(entry["layer"]), entry["slot"], natural_key(entry["net"])))
    # the budget: what every net asked of the edge (the usual reading), and how many have an exit now
    budget = {layer: dict(entry) for layer, entry in found["budget"].items()}
    for layer in {pin["layer"] for pin in merged}:
        budget.setdefault(layer, {"usable_mm": None, "asked_mm": None, "nets": 0, "served": 0})
        budget[layer]["served"] = sum(1 for pin in merged if pin["layer"] == layer)
    return dict(rest, pins=merged, budget=budget), fan


def _fan_told(fan: Optional[dict]) -> Optional[dict]:
    """`fan` of the proof's JSON: what pcbx.bundle says of the parts (`told`), the exits the fan gave, what it left
    to the router with the reason, and how the one more attempt ended - `tried`, and the record of a try as
    pcbx.area.tries writes it (`name`, `stood`: "plain" | "fan", `failing`: [without, with], `errors`, `more`,
    `why`; D-087: `waiting`: [without, with | None] - the pads that wait for their via, only where one waits in one
    of the two attempts), `said` - None where nothing was tried."""
    if not fan:
        return None
    from .. import bundle as bundle_module
    said = bundle_module.told(fan.get("parts") or []) or {"switch": bundle_module.SWITCH, "parts": [], "tracks": 0, "vias": 0}
    told = dict(said, exits=int(fan.get("pins") or 0), left=[dict(row) for row in fan.get("left") or []],
                tried=bool(fan.get("tried", True)), name=FAN, stood=str(fan.get("stood") or tries_module.PLAIN),
                failing=list(fan.get("failing") or [None, None]), errors=list(fan.get("errors") or [None, None]),
                more=dict(fan.get("more") or {}), why=str(fan.get("why") or ""), said=str(fan.get("said") or ""))
    if fan.get("waiting"):
        told["waiting"] = list(fan["waiting"])
    return told


def _grow(first: Proof, attempt: Callable, model: Model, context, taken: Sequence,
          time_limit_s: Optional[float], began: float, say: Callable[[str], None]) -> Proof:
    """THE AREA GROWS (the module text, 5.): step by step by what the failing list asks (pcbx.area.grow), never onto
    the ground of `taken` (shapes), each step proven again by `attempt(grown area, step, the attempts it stands
    on)`. -> the proof that stands: that of the grown area where growing PROVED it; else `first`, the model as it
    was after it - and in both what was tried (`growth`, and `tried` of every failing entry)."""
    limit = int(params.resolve("area.grow.steps", context).value)
    off = list(taken)
    steps: List[dict] = []
    stands = first
    ended = ""
    every_side = False                                     # the second rung: after the sides at the cuts gave nothing
    nothing_asked = ""                                     # why no growth is asked at all (pcbx.area.grow.wanted)
    before_growing = model.mark()
    while stands.failing and len(steps) < limit:
        left = None if time_limit_s is None else float(time_limit_s) - (time.perf_counter() - began)
        if left is not None and left < float(first.rounds[0]["seconds"]):
            ended = (f"{max(left, 0.0):.0f} s are left of the time limit - less than routing the area once took "
                     f"({float(first.rounds[0]['seconds']):.0f} s)")
            break
        cell = float(stands.result.get("grid_mm") or params.resolve("nudge.step", context).value)
        shape = stands.area.shape()
        asked = grow_module.wanted(stands.failing, shape, cell, every_side=every_side)
        if not asked["sides"] and not asked["around_mm"]:  # nothing of what fails is a lack that a growth answers
            nothing_asked = asked["why"]
            break
        bigger, added = grow_module.grown(shape, asked, within=model.outline, keep_off=off)
        step = {"step": len(steps) + 1, "sides": asked["sides"], "around_mm": asked["around_mm"], "why": asked["why"],
                "area_mm2": None, "added_mm2": 0.0, "failing_before": len(stands.failing), "failing_after": None,
                "kept": False, "said": ""}
        steps.append(step)
        if bigger is None:
            step["said"] = (f"not grown - {_where(step)} was asked for ({asked['why']}), and there is no free ground: "
                            f"the board's outline, another area or a part that is not the area's stands there")
            say(f"area {first.given.id}: {step['said']}")
            if every_side or not asked["sides"]:
                break
            every_side = True                              # no ground at the cuts' sides: every side, once
            continue
        # the grown ground has to be a polygon an AREA can have: one of the proof's own making never ends the proof as
        # if it were the user's (the CHECKER's measure on the H743's memory block, 2026-12-07) - it is not grown onto,
        # and the area stays on the ground that stands
        mark = model.mark()
        try:
            larger = grow_module.area_on(stands.area, bigger)
            faults = larger.problems(board=model.board)
        except AreaError as error:
            larger, faults = None, [str(error)]
        after = None
        if not faults:
            step["area_mm2"] = [round(shape.area, 3), round(bigger.area, 3)]
            step["added_mm2"] = added
            say(f"area {first.given.id}: it grows - {_where(step)}, + {added:g} mm2 ({asked['why']})")
            try:
                after = attempt(larger, step["step"], [*stands.earlier, stands])
            except AreaError as error:                     # the grown ground cannot be used after all
                model.take_back(mark)
                faults = [str(error)]
                step["area_mm2"], step["added_mm2"] = None, 0.0
        if after is None:
            step["said"] = (f"not grown - {_where(step)} was asked for ({asked['why']}), and the ground it would take is no "
                            f"polygon an area can have: {faults[0]}")
            say(f"area {first.given.id}: {step['said']}")
            if every_side or not asked["sides"]:
                break
            every_side = True                              # not at the cuts' sides: every side, once
            continue
        step["failing_after"] = len(after.failing)
        if len(after.failing) < len(stands.failing):
            step["kept"] = True
            step["said"] = (f"grown - {_where(step)}, + {added:g} mm2: "
                            + (f"{len(after.failing)} of {len(stands.failing)} still failing" if after.failing
                               else "nothing is open"))
            stands, every_side = after, False
        else:
            model.take_back(mark)                          # the nudges of an attempt that does not stand
            step["said"] = (f"grown - {_where(step)}, + {added:g} mm2: {len(after.failing)} failing where "
                            f"{len(stands.failing)} were - taken back")
            if every_side or not asked["sides"]:           # every side was moved, and it gave nothing: the end
                break
            every_side = True                              # the sides at the cuts gave nothing: every side, once
    if stands is not first and stands.failing:             # a growth stands only where it proves the area
        model.take_back(before_growing)
        for step in steps:
            if step["kept"]:
                step["kept"] = False
                step["said"] += " - taken back: growing did not prove the area"
        stands = first
    if stands is not first:
        said = (f"nothing is open on grown ground - {'; then '.join(_where(step) for step in steps if step['kept'])}: "
                f"+ {round(stands.area.shape().area - first.area.shape().area, 3):g} mm2 in {len(steps)} "
                f"step{'s' if len(steps) > 1 else ''}; the polygon of the proof is the area from here on")
        stands.notes.append(f"area {first.given.id} was not proven on the ground it was given: {said}")
    elif any(step["area_mm2"] for step in steps):
        tried = sum(1 for step in steps if step["area_mm2"])
        said = (f"growing was tried in {tried} step{'s' if tried > 1 else ''} and did not prove the area: it stays on "
                f"the ground it was given" + (f" ({ended})" if ended else ""))
    elif any("no polygon an area can have" in step["said"] for step in steps):
        said = ("the area could not grow: the ground its failing connections ask for is no polygon an area can have "
                "(the steps say why)")
    elif steps:
        said = "the area could not grow: there is no free ground where its failing connections ask for it"
    elif nothing_asked:
        said = f"the area did not grow: {nothing_asked}"
    else:
        said = f"growing was not tried: {ended}"
    stands.growth = {
        "stands": stands is not first,
        "steps": steps,
        "given": [[x, y] for x, y in first.area.polygon],
        "polygon": [[x, y] for x, y in stands.area.polygon],
        "added_mm2": round(stands.area.shape().area - first.area.shape().area, 3),
        "said": said,
    }
    for entry in stands.failing:                           # what was tried for it besides the nudges
        entry["tried"] = list(entry["tried"]) + ([step["said"] for step in steps] or [said])
    return stands


def _not_grown(proof: Proof, said: str) -> None:
    """The growth record of a proof whose area did not grow, and was not asked to: every proof says in the same
    words on which ground it holds (`growth.stands` is true exactly where `polygon` is not the given one)."""
    ring = [[x, y] for x, y in proof.area.polygon]
    proof.growth = {"stands": False, "steps": [], "given": ring, "polygon": list(ring), "added_mm2": 0.0, "said": said}
    for entry in proof.failing:
        entry["tried"] = list(entry["tried"]) + [said]


def _where(step: dict) -> str:
    """Where a growth step moves the edge, in words."""
    parts = [f"the side at ({side['near'][0]:g}, {side['near'][1]:g}) out by {side['by_mm']:g} mm" for side in step["sides"]]
    if step["around_mm"]:
        parts.append(f"every side out by {step['around_mm']:g} mm")
    return ", ".join(parts)


def _regions_on_the_fill(board, area: Area, found: dict, rules: Optional[dict], notes: List[str],
                         say: Callable[[str], None], name: str, own_zones: Sequence[str] = ()) -> None:
    """A-114 - THE EXITS BY REGION, MEASURED ON THE COPPER: pcbx.area.pins decides on the DRAWN outline of a zone
    that a net leaves by its region (`found["by_region"]`); here each is measured again on `board`, the board of the
    proof as KiCad filled it - the width at the edge and the current it carries are those of the copper
    (`measured_on: fill`). A net whose region is drawn across the edge and whose FILL does not cross it has no exit:
    it goes back to `found["unserved"]` - a failing row `no_exit` - with a sentence that says so. Where the net's
    zones carry no fill on that board (a board nobody filled: a test's stand-in) the drawn outline stays the
    measure. WHOSE COPPER (D-060): a region the input brought that carries less by the rules engine than what
    crosses is NAMED (a note of the proof, the record's `enough: false`), not refused - how much a designer's region
    needs is HR-PWR-01's to say; a region the run itself shaped or changed (`own_zones`: their uuids) carries its
    current, or the record says `fails` and the Proof makes a failing row of it. `found` is changed in place."""
    kept = []
    for entry in found.get("by_region") or []:
        zones = [zone for zone in board.copper_zones if zone.net == entry["net"]]
        regions, measured_on = entry["regions"], entry["measured_on"]
        if any(zone.is_filled for zone in zones):
            regions = pins_module.regions_across(board, area, entry["net"], rules, filled=True)
            if not regions:
                drawn = sorted({region["region"] or region["layer"] for region in entry["regions"]})
                found["unserved"].append({
                    "net": entry["net"], "layer": None, "need_mm": entry.get("need_mm"), "room_mm": 0.0,
                    "why": f"{entry['why']} - and its region ({', '.join(drawn)}) is drawn across the area's edge, but "
                           f"the copper KiCad fills it with does not cross the edge there"})
                say(f"{name}: {entry['net']} does not leave by its region ({', '.join(drawn)}): it is drawn across the "
                    f"edge, KiCad's fill of it does not cross there - no exit")
                continue
            measured_on = "fill"
        entry = pins_module.leaves_by(entry, regions, measured_on, own_zones)
        kept.append(entry)
        widest = max(entry["regions"], key=lambda region: region["width_mm"])
        said = (f"{name}: {entry['net']} leaves by its region - {len(entry['regions'])} crossing(s) of the edge, the "
                f"widest {widest['width_mm']:g} mm on {widest['layer']}"
                + (f" ({widest['region']})" if widest["region"] else "")
                + (f"; by the rules engine they carry {entry['carries_a']:g} A" if entry["carries_a"] is not None else "")
                + (f", {entry['current_a']:g} A cross" if entry.get("current_a") is not None else "")
                + f" (measured on the {entry['measured_on']})")
        say(said + (" - a region of the run's own that carries less than what crosses: the exit FAILS" if entry["fails"] else ""))
        if entry["enough"] is False and not entry["fails"]:
            note = (f"{entry['net']} leaves the area by its region, and by the rules engine the copper that crosses the "
                    f"edge carries {entry['carries_a']:g} A where {entry['current_a']:g} A cross (`exits_by_region`): the "
                    f"region is copper the input brought - the proof names it, HR-PWR-01 judges it")
            if note not in notes:
                notes.append(note)
    found["by_region"] = kept
    found["unserved"].sort(key=lambda entry: natural_key(entry["net"]))


def _out_of_the_keepouts(model, plan, area: Area, own, context, say: Callable[[str], None], name: str) -> List[dict]:
    """A-115 (D-059), behind V2-CRYSTAL-KEEPOUT and the nudge's own switch: every part OF THE AREA with a pad that
    HR-SI-06 closes where it stands (pcbx.place.crystal) is moved to the nearest place it may stand on
    (pcbx.nudge.out_of: a half turn, else the shortest move of a two-pad part; no rule distance gives way) - before
    anything is routed. -> the nudges as the proof keeps them ([] without a plan - `nudge=False`, or the nudge's
    switch off -, with the rule's switch off, and where nothing of the area's own is closed): {"net", "between":
    [part:<ref>, crystal:<ref>], "layer": None, "needed_mm" / "room_before_mm" / "gap_mm" / "gained_mm": None (no cut
    is measured: the pad is closed by a rule), "moves", "relaid", "refused", "ok", "applied", "said"}."""
    from ..place import crystal as crystal_module
    if plan is None:
        return []
    rule = crystal_module.rule_of(model)
    if rule is None:
        return []
    made, seen = [], set()
    for row in rule.closed(model):
        if row["part"] not in own or row["part"] in seen:
            continue
        seen.add(row["part"])
        answer = nudge_module.out_of(model, row["part"], plan=plan, context=context)
        made.append({"net": row["net"], "between": [f"part:{row['part']}", f"crystal:{row['crystal']}"], "layer": None,
                     "needed_mm": None, "room_before_mm": None, "gap_mm": None, "gained_mm": None,
                     "moves": answer["moves"], "relaid": answer["relaid"], "refused": answer["refused"],
                     "ok": bool(answer["ok"]), "applied": bool(answer["applied"]),
                     "said": f"{row['said']}: {answer['said']}"})
        say(f"{name}: {made[-1]['said']}")
    return made


def _closed_by_rule(model, area: Area, own, notes: List[str]) -> List[dict]:
    """A-115 (D-059), behind the switch V2-CRYSTAL-KEEPOUT: the pads HR-SI-06 CLOSES where the placement has them - a
    pad of a foreign net with its anchor inside a crystal's keep-out (pcbx.place.crystal) - that are the area's
    business: pads of the area's own parts, and pads that stand on the area's ground. No track may be laid to such a
    pad: a failing row that ends on one says `closed by HR-SI-06: ...` as its reason, never the router's `no path`
    (`Proof`: `reason` closed_by_rule, the router's own words under `router`). -> [{"pad", "net", "part",
    "crystal", "at", "of_the_area", "said"}]: a part of the area is the nudge's to move out (PATH FIRST, SPACE SECOND);
    a part that is NOT the area's is named with that - an area's job moves no part of another block - and each row is
    a note of the proof. [] with the switch off and on a board without a crystal."""
    from shapely.geometry import Point
    from ..place import crystal as crystal_module
    rule = crystal_module.rule_of(model)
    if rule is None:
        return []
    ground = area.shape().buffer(RESOLUTION_MM)
    rows = []
    for entry in rule.closed(model):
        mine = entry["part"] in own
        if not mine and not ground.covers(Point(entry["at"])):
            continue
        said = entry["said"] + ("" if mine else " - the part is not the area's: select it or move it")
        rows.append(dict(entry, of_the_area=mine, said=said))
        note = f"area {area.id}: {said}"
        if note not in notes:
            notes.append(note)
    return rows


def _home_layers(layer_plan: Optional[dict], classes: Optional[dict]) -> Dict[str, set]:
    """{net: the layers on which the plan gives it its plane or its supply region} - the ground nets on the plan's
    reference layers and ground planes, a supply net on the layers that name it (`supply_planes`, `supply_zones`) and
    on the plan's power layers (the readings of pcbx.area.pins.plane_nets and pcbx.route.confined.waits_for_copper)."""
    plan, classes = layer_plan or {}, classes or {}
    ground = set(classes.get("ground_nets") or [])
    ground |= {net for net, entry in (classes.get("nets") or {}).items() if isinstance(entry, dict) and entry.get("class") == "gnd"}
    home: Dict[str, set] = {}
    for layer in plan.get("reference_layers") or []:
        for net in ground:
            home.setdefault(net, set()).add(layer)
    power = {layer for layer in [plan.get("power_layer"), *(plan.get("power_layers") or [])] if layer}
    for entry in plan.get("layers") or []:
        if entry.get("role") == "gnd_plane":
            for net in ground:
                home.setdefault(net, set()).add(entry.get("name"))
        named = list(entry.get("supply_planes") or []) + list(entry.get("supply_zones") or [])
        for net in named:
            home.setdefault(net, set()).add(entry.get("name"))
    supplies = set(classes.get("supply_nets") or [])
    supplies |= {net for net, entry in (classes.get("nets") or {}).items()
                 if isinstance(entry, dict) and entry.get("class") in ("power_rail", "high_current")}
    for net in supplies - ground:                          # a rail that gets its region later: on a power layer
        home.setdefault(net, set()).update(power)
    return home


def _waits_for_a_via(board, area: Area, nets: Sequence[str], why: Dict[str, str],
                     home: Optional[Dict[str, set]] = None) -> List[dict]:
    """What of the area still WAITS FOR A VIA (D-035; the module text, 6.): the pads of the area's parts on `nets` -
    those that live on a plane or a supply region - that have no way there on `board`, the board KiCad filled with
    the copper of the proof. A pad has its way where the copper it hangs on INSIDE THE AREA (`_joined_inside`: what
    pcbx.board.Board.connected_items names for it - its net's tracks, vias, pads and the fills that touch -, each
    piece cut to the area's polygon first) holds a VIA THAT STANDS IN THE AREA, a PLATED through-hole pad, or a fill
    ON A LAYER THE PLAN GIVES THE NET as its plane or region (`home`: {net: layers}) THAT RUNS ON BEYOND THE AREA.
    THE CHECKER's RULING (2026-12-09, esc_sense_amp's C24.2 - a ground pad with no track, on the front pour, its via
    2.2 mm away in that pour): a pad that hangs on a pour island which holds a via IS served - where the fill that
    joins the two, cut to the area's polygon, still holds both in one piece; a path that runs round outside the area
    can be cut by the board-level job's own tracks, and then the pad has lost its via. A pour of the net on another
    layer is no way by itself: an island of it with pads and no via leads nowhere (the CHECKER's measure on esc_rev1,
    2026-12-07: six ground pads of an area on outer pour islands, the ground planes two layers below). Nor is a
    piece of the net's own pour that lies wholly inside the area - an island there joins the area's pads to each
    other and to nothing else (measured on pw_foc_drive, two layers, 2026-12-07: pads of +BATT on such islands, the
    board-level job then found no way to them).
    -> [{"net", "pads": [names], "of": the net's pads in the area, "why"}] - a net whose pads all have their way is
    not listed. `why`: the router's sentence for a net whose plane or region the board does not have yet."""
    wanted, seen, own = set(area.parts), {}, set()
    for fp in board.footprints:                            # the keys of pcbx.place.model: R1, then R1#2
        seen[fp.ref] = seen.get(fp.ref, 0) + 1
        if (fp.ref if seen[fp.ref] == 1 else f"{fp.ref}#{seen[fp.ref]}") in wanted:
            own.add(id(fp))
    by_net = board.net_pads()
    ground = area.shape().buffer(RESOLUTION_MM)
    found = []
    for net in sorted(nets, key=natural_key):
        pads = [pad for pad in by_net.get(net, []) if id(pad.fp) in own and pad.copper_layers]
        has_way: Dict[int, bool] = {}
        whole: Dict[int, list] = {}                        # the board's answer for a pad serves every pad it names
        for pad in pads:
            if id(pad) in has_way:
                continue
            joined = whole.get(id(pad))
            if joined is None:
                joined = board.connected_items(pad)
                for item in joined:
                    if isinstance(item, Pad):
                        whole[id(item)] = joined
            plane = (home or {}).get(net) or ()
            inside = _joined_inside(joined, pad, ground)
            way = any((isinstance(item, Via) and _stands_in(item, ground)) or (isinstance(item, Pad) and item.plated)
                      or (isinstance(item, tuple) and item[1] in plane and _leaves(item, ground)) for item in inside)
            has_way[id(pad)] = way
            for item in inside:                            # one piece of copper INSIDE THE AREA: one answer for all its pads
                if isinstance(item, Pad):
                    has_way[id(item)] = way
        bare = sorted({pad.name for pad in pads if not has_way[id(pad)]}, key=natural_key)
        if bare:
            found.append({"net": net, "pads": bare, "of": len(pads), "why": why.get(net) or ON_A_PLANE})
    return found


def _stands_in(via, ground) -> bool:
    """Does this via stand in the area - its centre in `ground`, the area's polygon?"""
    from shapely.geometry import Point
    return bool(ground.covers(Point(float(via.x), float(via.y))))


def _joined_inside(joined: Sequence[object], start, ground) -> List[object]:
    """WHAT OF `joined` - the copper pcbx.board.Board.connected_items names for the pad `start`: tracks, vias, pads
    and filled zone pieces as (zone, layer, index) - IS JOINED TO THE PAD INSIDE `ground`, the area's polygon (the
    CHECKER's ruling, `_waits_for_a_via`). Every piece is cut to the polygon first - a track, a via, a pad as far
    as it lies in it, a filled piece as far as it lies in it (a fill the area's edge cuts in two is two pieces,
    each walked by itself) - and the walk goes from piece to piece where they touch on a common layer, as the
    board's own tracing does. `start` is taken whole. -> the items reached, each once, `start` first; [start] where
    nothing of the rest lies in the polygon."""
    pieces: List[tuple] = []                               # (item, its layers, its copper inside the polygon)
    low_x, low_y, high_x, high_y = ground.bounds
    for item in joined:
        if isinstance(item, tuple):
            zone, layer, index = item
            rings = zone.fill_rings(layer)
            if index >= len(rings):
                continue
            layers, shape = [layer], geom.polygon_from_ring(rings[index])
        elif isinstance(item, Pad):
            layers, shape = list(item.copper_layers or ()), item.polygon()
        elif isinstance(item, Via):
            layers, shape = list(item.layers), item.shape
        else:
            layers, shape = [item.layer], item.shape
        if item is start:
            pieces.insert(0, (item, layers, shape))
            continue
        if shape is None or shape.is_empty:
            continue
        x0, y0, x1, y1 = shape.bounds
        if x1 < low_x or x0 > high_x or y1 < low_y or y0 > high_y:
            continue                                       # wholly beside the area: no part of the walk
        cut = shape.intersection(ground)
        if cut.is_empty:
            continue
        for part in (getattr(cut, "geoms", None) or [cut]):
            if not part.is_empty and part.area > 0.0:
                pieces.append((item, layers, part))
    if not pieces or pieces[0][0] is not start:
        return [start]
    seen, queue = {0}, [0]
    while queue:
        _item, layers, shape = pieces[queue.pop()]
        for number, (_other, other_layers, other_shape) in enumerate(pieces):
            if number in seen or not set(layers) & set(other_layers):
                continue
            if shape.distance(other_shape) <= 1e-6:
                seen.add(number)
                queue.append(number)
    reached: List[object] = []
    for number in sorted(seen):
        item = pieces[number][0]
        if not any(item is one or (isinstance(item, tuple) and isinstance(one, tuple) and item == one) for one in reached):
            reached.append(item)
    return reached


def _leaves(piece, ground) -> bool:
    """Does this filled piece of a zone - (zone, layer, index) as pcbx.board names it - run on beyond the area's
    `ground`? A piece that lies wholly inside it is an island of the area's own."""
    zone, layer, index = piece
    rings = zone.fill_rings(layer)
    if index >= len(rings):
        return False
    return not ground.covers(geom.polygon_from_ring(rings[index]))


def _shape(entry):
    """A shapely shape as it is, a corner list as its polygon."""
    from shapely.geometry import Polygon
    return entry if hasattr(entry, "is_empty") else Polygon(entry)


def _waits_for_copper(confined_module, board, layer_plan: Optional[dict], rules: Optional[dict], classes: Optional[dict]) -> Dict[str, str]:
    """{net: why} - the nets the router will not join by tracks because they live on a plane or a supply region the
    board does not have yet (BUILDER-B's own rule, pcbx.route.confined: the ground of the plan's reference layers, the
    supply planes, every rail above 1 A where the plan has a power layer): asked of the router itself, so that the
    proof gives no exit to a net the router then skips. {} where this router does not say."""
    ask = getattr(confined_module, "waits_for_copper", None) or getattr(confined_module, "_waits_for_copper", None)
    if ask is None:
        return {}
    return dict(ask(board, list(board.copper_layers), layer_plan, rules or {"nets": {}}, classes or {}))


def _standing_at_the_edge(board, area: Area) -> Dict[str, list]:
    """{layer: shapes} of what an exit of the area cannot lie at: every pad and hole of a part that is NOT the area's
    and every rule area that forbids tracks, per layer of the area. pcbx.area.pins keeps each layer's exits half its
    widest EXIT and its largest clearance away from them (`standing`) - an exit nearer could not be reached, or not be
    left (measured on the H743's power corner: three exits lay on the pads of two connectors and a test point at the
    board's edge, one in a keep-out round a mounting hole). The shapes are handed over as they stand: how far an exit
    keeps off is the exits' own matter - the widest track of the area's NETS says nothing about it (esc_rev1,
    2026-12-07: its ground is 83.73 mm wide in rules.json and lives on a plane, and no exit was left for any net)."""
    own = set(area.parts)
    seen: Dict[str, int] = {}
    others = []
    for fp in board.footprints:
        seen[fp.ref] = seen.get(fp.ref, 0) + 1
        key = fp.ref if seen[fp.ref] == 1 else f"{fp.ref}#{seen[fp.ref]}"
        if key not in own:
            others.append(fp)
    standing: Dict[str, list] = {}
    for layer in area.layers:
        shapes = []
        for fp in others:
            for pad in fp.pads:
                hole = pad.hole()
                if hole is not None:                               # a hole stands on every layer
                    shapes.append(hole)
                if layer in (pad.copper_layers or ()):
                    shapes.append(pad.polygon())
        for zone in board.zones:
            rule = zone.keepout or {}
            if rule.get("tracks") == "not_allowed" and layer in (getattr(zone, "active_layers", None) or zone.layers or ()):
                shapes.append(zone.outline)
        shapes = [shape for shape in shapes if shape is not None and not shape.is_empty]
        if shapes:
            standing[layer] = shapes
    return standing


def _closed_by_layer(closed: Optional[Sequence[dict]], board) -> Dict[str, list]:
    """[{layer | None, polygon}] as {layer: [shapes]} (a shape without a layer closes every copper layer)."""
    from shapely.geometry import Polygon
    by_layer: Dict[str, list] = {}
    for entry in closed or []:
        shape = entry.get("polygon")
        if shape is not None and not hasattr(shape, "is_empty"):
            shape = Polygon(shape)
        for layer in ([entry["layer"]] if entry.get("layer") else list(board.copper_layers)):
            by_layer.setdefault(layer, []).append(shape)
    return by_layer


__all__ = ["SWITCH", "Proof", "prove"]
