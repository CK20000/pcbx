"""
pcbx.place.crystal - HR-SI-06 AS A RULE OF THE PLACEMENT: no pad of a foreign net under a crystal (task A-115,
decision D-059; behind the switch V2-CRYSTAL-KEEPOUT of pcbx.improve).

    crystal.judged(model)                      the model's placements are judged by the rule (see WHOSE PLACEMENTS)
    rule = crystal.rule_of(model)              None: the switch is off, the model is not judged, or the board has no
                                               crystal that is judged
    rule.keepout(model, "Y1")                  the keep-out of a crystal where the model has it now
    rule.refused(model, shape, xs, ys)         the places of a part this rule refuses (asked by pcbx.place.legal: kind
                                               `crystal`) - [(indexes, pad, net, crystal)]
    rule.closed(model)                         what the placement AS IT STANDS has closed: [{"pad", "net", "part",
                                               "crystal", "at", "said": "closed by HR-SI-06: pad .. inside the
                                               keep-out of .."}]

THE RULE, AND WHAT IT DOES TO A PAD. HR-SI-06 (knowledge/hard_rules.yaml): no track and no via of another net inside
the courtyard of a crystal or oscillator grown by `courtyard_growth_mm` (0.2 mm); the crystal's own nets and ground
may pass. The judge (pcbx.checker.checks_place.crystal_foreign) counts a TRACK by its centre line inside that area
and a VIA by its land touching it; copper without a net is nobody's. It says nothing of pads - but a pad of another
net whose ANCHOR (the point a track ends on: the pad's own position) lies inside can be left by no track of its net
and by no via without a finding. Its connections stay open BY THE RULE, whatever the router searches: on the
StickHub the ESD diodes D1 / D2 of /U1D+ and /U1D- stand in the crystal's keep-out, and four connections are open
for it (BUILDER-B, 2026-12-07; the router closes 4140 cells there, and with the mask off the path is ten cells
long). The designer's own stub at such a pad is inherited by the judge; the same stub laid by pcbx is a finding. So
where pcbx PLACES, no such pad is left there (D-059 (2)): this is a rule of the placement, not of KiCad - no finding
of KiCad's DRC is claimed for it.

WHICH PADS. A pad with copper whose net is not one of the crystal's own (classes.json `crystals[].nets`), not ground
(`ground_nets`), not empty, and has a second pad to be joined to (a net of one pad needs no track: KiCad's
`unconnected-(...)` pins). JUDGED BY ITS ANCHOR, never by its copper: a pad that only reaches into the keep-out is
left from outside without a finding (CHECKER-2's reading of the judge, 2026-12-07: a track counts by its centre
line). An anchor ON the keep-out's edge is outside.

WHICH LAYERS. The judge counts the crystal's own side and every layer below it down to the first ground plane - and
EVERY layer where the board has none, or where the plane set is one an engine handed in for its own call (N-028:
such a set frees no layer). A run's own gate is such a call, and pcbx.route.core.Router.keep_out_crystals closes
every layer for that reason: to a run, a pad under a crystal is closed whichever side it stands on. So every copper
layer counts here (`layers_of` is the one place that says it): a part on the back under a crystal on the front is
refused like one beside it.

BOTH WAYS ROUND. A part is refused a place at which one of its pads would stand inside the keep-out of a crystal
that stands; a CRYSTAL is refused a place at which its keep-out would hold such a pad of a part that stands. A
crystal marked DNP is not judged (the judge's own exception), nor one that has no place on the board yet.

WHOSE PLACEMENTS. The rule judges the placements of a model that was marked for it (`judged(model)`): the models
of the area's commands and of the nudge (pcbx.area.place, pcbx.area.prove, pcbx.nudge.path) - where a proof by
routing follows the placement, and a pad the rule closes is a failing row of that proof. The model a FULL RUN makes
for itself (`pcbx place` / `pcbx all`: pcbx.place.candidates.Plan) is not marked: there the rule waits behind a
switch of its own, V2-CRYSTAL-KEEPOUT-RUN, which turns it on for every model. MEASURED, 2026-12-08, the one place row
of the quick set whose placement the rule touches (stickhub.place; v1's placement has four pads inside Y1's
keep-out - R7.2, R8.2, R10.2, U1.48): with the rule in the full run no pad stands there and /LED1 is routed, but the
resistors that left the keep-out stand at the mask opening of the board's edge and /LC has two connections more
open - 49 open of 226 where the floor has 48. One row, one connection: not a gain, so not this task's to switch on
(its acceptance (5): no row of the quick set worse). With V2-CRYSTAL-KEEPOUT alone a full run is placed as before.

Deterministic; nothing is written and nothing moved here. The keep-out is the crystal's courtyard as the model has
it (drawn, else the assumed one), grown with shapely's own buffer - as the judge and the router grow it.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np
import shapely
from shapely.ops import unary_union

from .. import improve, knowledge

SWITCH = "V2-CRYSTAL-KEEPOUT"
RUN_SWITCH = "V2-CRYSTAL-KEEPOUT-RUN"     # the same rule for the model of a full run as well (module text: tried apart)
RULE = "HR-SI-06"
KIND = "crystal"                  # the kind of pcbx.place.legal


def growth_mm() -> float:
    """By how much the rule grows a crystal's courtyard: the hard rule's own value (knowledge/hard_rules.yaml)."""
    return float(knowledge.load().hard_param(RULE, "courtyard_growth_mm"))


def layers_of(board_layers, side: str) -> List[str]:
    """The copper layers on which the keep-out of a crystal on `side` counts FOR A RUN: every layer (the module
    text: the plane set of an engine's own call frees none, N-028)."""
    return list(board_layers)


def said(pad: str, crystal: str) -> str:
    """The sentence of every report for a pad the rule has closed (D-059 (1): the router's rows use the same)."""
    return f"closed by {RULE}: pad {pad} inside the keep-out of {crystal}"


def closes(area, allowed, net: str, anchor, pad_layers, counted_layers) -> bool:
    """THE TEST, for whoever holds a keep-out (the placement here, the router for its rows - one reading in both
    places): does a crystal's keep-out close a pad to the tracks of its own net?
    area             the crystal's courtyard grown by the rule's value (`growth_mm`), a shapely shape
    allowed          the nets that may pass under the crystal: its own, ground and "" (copper without a net)
    net, anchor      the pad's net and its anchor - the point a track ends on, (x, y)
    pad_layers       the copper layers the pad has copper on
    counted_layers   the layers on which the keep-out counts (`layers_of`: every layer, for a run)
    True where the net is foreign to the crystal, the pad has copper on a counted layer and its anchor lies INSIDE
    the area - an anchor on the area's edge is outside: a track that ends there has no length inside. (A net of ONE
    pad needs no track: whoever asks leaves such a pad out, as `Rule.foreign` does.)"""
    if not net or net in allowed or area is None or area.is_empty:
        return False
    if not set(counted_layers).intersection(pad_layers or ()):
        return False
    return bool(shapely.contains_xy(area, float(anchor[0]), float(anchor[1])))


class Rule:
    """The crystals of one placement model and what may pass under each."""

    def __init__(self, crystals: Dict[str, set], ground: set, growth: float):
        self.crystals = crystals              # part key -> its own nets
        self.ground = set(ground)
        self.growth = float(growth)
        self._single: Optional[set] = None
        self._keepouts: Dict[tuple, object] = {}
        self._standing: Dict[str, tuple] = {}

    @classmethod
    def of(cls, model) -> Optional["Rule"]:
        """The rule for a model, or None where its classes name no crystal that is judged (none at all, DNP, not a
        part of this board)."""
        classes = model.classes if isinstance(getattr(model, "classes", None), dict) else {}
        found: Dict[str, set] = {}
        for entry in classes.get("crystals") or []:
            ref = entry.get("ref") if isinstance(entry, dict) else None
            part = model.parts.get(ref) if ref else None
            if part is None or getattr(part.fp, "dnp", False):
                continue
            found[str(ref)] = {str(net) for net in entry.get("nets") or [] if net}
        if not found:
            return None
        return cls(found, set(classes.get("ground_nets") or []), growth_mm())

    # ------------------------------------------------------------------ what is foreign, and where
    def single(self, model) -> set:
        """The nets with fewer than two pads: nothing is joined, no track is laid."""
        if self._single is None:
            self._single = {net for net, pads in model.board.net_pads().items() if len(pads) < 2}
        return self._single

    def foreign(self, model, net: str, crystal: str) -> bool:
        """Is `net` foreign to the crystal: would a track of it under the crystal be a finding - and is there one?"""
        if not net or net in self.ground or net in self.crystals[crystal]:
            return False
        return net not in self.single(model)

    def _grown(self, courts) -> Optional[object]:
        courts = [court for court in courts if court is not None and not court.is_empty]
        if not courts:
            return None
        return (unary_union(courts) if len(courts) > 1 else courts[0]).buffer(self.growth)

    def keepout(self, model, crystal: str):
        """The keep-out of a crystal where the model has it now; None for one that has no place on the board (or no
        courtyard at all)."""
        part = model.parts[crystal]
        if not part.on_board:
            return None
        key = (crystal,) + tuple(part.pose)
        if key not in self._keepouts:
            self._keepouts[key] = self._grown(model.courts_now(part).values())
        return self._keepouts[key]

    def standing(self, model, crystal: str) -> List[tuple]:
        """The anchors of the pads that stand on the board and are foreign to the crystal: [(x, y, pad name, net,
        part key)] - of every part but the crystal itself, in the model's own order."""
        key = model._parts_key()
        kept = self._standing.get(crystal)
        if kept is not None and kept[0] == key:
            return kept[1]
        found = []
        counted = set(layers_of(model.board.copper_layers, model.parts[crystal].fp.side))
        for name, part in model.parts.items():
            if name == crystal or not part.on_board:
                continue
            for pad in part.fp.pads:
                if counted.intersection(pad.copper_layers or ()) and self.foreign(model, pad.net or "", crystal):
                    found.append((float(pad.pos[0]), float(pad.pos[1]), str(pad.name), str(pad.net), name))
        self._standing[crystal] = (key, found)
        return found

    # ------------------------------------------------------------------ the questions
    def refused(self, model, shape, xs, ys, every: bool = False) -> List[Tuple[np.ndarray, str, str, str]]:
        """The places (indexes into `xs` / `ys`) at which the part of `shape` may not stand by this rule:
        [(indexes, pad name, its net, crystal)]. `every`: every pad and crystal that refuses a place is told (one
        place, every reason); else each place is told once, by the first that refuses it."""
        xs = np.asarray(xs, dtype=float).reshape(-1)
        ys = np.asarray(ys, dtype=float).reshape(-1)
        out: List[Tuple[np.ndarray, str, str, str]] = []
        told = np.zeros(xs.size, dtype=bool)
        if not xs.size:
            return out

        def inside(area, px, py, pad: str, net: str, crystal: str) -> None:
            """The places at which the point (px, py) - given per place - lies inside `area`."""
            x0, y0, x1, y1 = area.bounds
            near = (px >= x0) & (px <= x1) & (py >= y0) & (py <= y1)
            if not every:
                near &= ~told
            if not near.any():
                return
            index = np.nonzero(near)[0]
            hit = index[shapely.contains_xy(area, px[index], py[index])]
            if hit.size:
                told[hit] = True
                out.append((hit, pad, net, crystal))

        if shape.ref in self.crystals:
            # the part IS a crystal: its keep-out goes where it goes, and may hold no standing pad that is foreign to it
            area = self._grown(shape.courts_full.values())
            if area is not None:
                x0, y0, x1, y1 = area.bounds
                low_x, high_x, low_y, high_y = xs.min() + x0, xs.max() + x1, ys.min() + y0, ys.max() + y1
                for ax, ay, pad, net, _part in self.standing(model, shape.ref):
                    if low_x <= ax <= high_x and low_y <= ay <= high_y:
                        inside(area, ax - xs, ay - ys, pad, net, shape.ref)
        for crystal in sorted(self.crystals):
            if crystal == shape.ref:
                continue
            area = self.keepout(model, crystal)
            if area is None:
                continue
            counted = set(layers_of(model.board.copper_layers, model.parts[crystal].fp.side))
            for pad in shape.pads:
                if pad.has_copper and counted.intersection(pad.layers) and self.foreign(model, pad.net, crystal):
                    inside(area, xs + pad.pos[0], ys + pad.pos[1], pad.name, pad.net, crystal)
        return out

    def closed(self, model) -> List[dict]:
        """What the placement AS IT STANDS has closed: every standing pad that is foreign to a standing crystal and
        has its anchor inside that crystal's keep-out - [{"pad", "net", "part", "crystal", "at": the anchor,
        "said"}], by crystal, then in the model's order of parts and pads."""
        found = []
        for crystal in sorted(self.crystals):
            area = self.keepout(model, crystal)
            if area is None:
                continue
            allowed = self.crystals[crystal] | self.ground | {""}
            counted = layers_of(model.board.copper_layers, model.parts[crystal].fp.side)
            for x, y, pad, net, part in self.standing(model, crystal):          # (foreign, and on a counted layer)
                if closes(area, allowed, net, (x, y), counted, counted):
                    found.append({"pad": pad, "net": net, "part": part, "crystal": crystal,
                                  "at": [round(x, 4), round(y, 4)], "said": said(pad, crystal)})
        return found


def judged(model):
    """Mark a model whose placements the rule judges (module text, WHOSE PLACEMENTS): said by whoever makes the model
    of an area's command or of a nudge. -> the model."""
    model.crystal_judged = True
    return model


def rule_of(model) -> Optional[Rule]:
    """The rule of a model while it is in force for it, else None: V2-CRYSTAL-KEEPOUT-RUN is on (every model), or the
    model is marked (`judged`) and V2-CRYSTAL-KEEPOUT is on. Kept with the model: its crystals do not change. A board
    whose classes name no crystal does not even ask a switch (pcbx.place.legal asks this at every question)."""
    classes = getattr(model, "classes", None)
    if not isinstance(classes, dict) or not classes.get("crystals"):
        return None
    on = bool(improve.on(RUN_SWITCH)) or (bool(getattr(model, "crystal_judged", False)) and bool(improve.on(SWITCH)))
    kept = getattr(model, "_crystal_rule", None)
    if kept is None or kept[0] != on:
        kept = (on, Rule.of(model) if on else None)
        model._crystal_rule = kept
    return kept[1]


__all__ = ["KIND", "RULE", "RUN_SWITCH", "SWITCH", "Rule", "closes", "growth_mm", "judged", "layers_of", "rule_of",
           "said"]
