"""
pcbx.route.noise - HR-SI-05 IN A ROUTER'S FIELDS (task B-413, F4-4: v1's B-351 / L-750 carried over; behind the switch
V2-NOISE-KEPT-OFF, off by default).

    kept = keep_noise_off(router, classes, parts=(), repeat=None)      the number of sensitive parts that are kept off
    router.noise_off                                                   the guard (a NoiseOff: `.parts`, `.said`) | None
    noisy_kinds(classes) -> [(label, nets)]                            the copper the judge counts as noisy

WHAT IT IS FOR. The judge's check E6 (pcbx.checker.checks_place) measures every sensitive part THE RUN PLACED OR MOVED
against the copper it counts as noisy - the switch nodes, USB, video - and HR-SI-05 refuses a board on which one
stands nearer than 3.0 mm (knowledge/hard_rules.yaml `sensitive_to_noisy_min_mm`). The placement keeps a sensitive
part that far from the noisy copper that is ON THE BOARD when the part is placed, and a noisy part as far from the
sensitive ones (pcbx.place.candidates `keep_apart`) - but the copper that is laid AFTERWARDS knew nothing of the rule:
a track of a video net laid 0.11 mm beside a load capacitor of the crystal (h743_fc.place, v1's K-504); the judge
names the part and a KIND of copper and no item, and v1's answer was all the copper of the blocks taken off and then
everything the last stage had laid.

WHAT IT DOES. `keep_noise_off(router, classes, parts)` closes the fields of a router for the nets the judge counts
as noisy within 3.0 mm of the pads of the sensitive parts among `parts`:
  * for the centre line of a track and the land of a via in the router's own list of kept-out areas (`Router.
    crystals`, the one a crystal's courtyard is in) - an area as wide as the limit and half the THINNEST track those
    nets are laid with, so that it closes only where no track of them could run;
  * and, as the last word on what a search proposes, a guard (`Router.guards`) that measures every piece as the
    judge does - the board model's own shape of a track and a via against the union of the part's pads: a wider
    track that comes too near is refused there, the cells round it are closed and the search goes again.
A part the run did not place, a part on the noisy net itself, a quiet net and every other net are as before.

WHERE IT ACTS - each caller hands in the parts the run has placed or moved (the judge's `moved_parts`; HR-SI-05
judges no other part); with none, nothing is kept off and the switch is not asked:
  * pcbx.route.confined.confined(..., placed=[references])    the route of an area (B-304): the gate an area's proof
    asks (A-116) then finds no HR-SI-05 on the proof's own copper; the result names what was kept off
    (`noise_kept_off`);
  * the board-level job and the last stage of `pcbx all` (pcbx.route.run.lay with `moved_parts`): that stage looks
    for `pcbx.place.placer.keep_noise_off` - this function under the name it had in v1 - beside its
    keep_out_crystals, and a router it makes anew on a board KiCad has filled repeats what the earlier one kept
    (`repeat`);
  * the block router of the placement (pcbx.place.placer.Placer._route_block), for the parts that stand when a
    block is routed.

THE SWITCH IS ASKED IN `keep_noise_off`, once a call, and only when there is something to keep off: a run that placed
no sensitive part, a board without a noisy net and a route-only run never name V2-NOISE-KEPT-OFF, so the rows it can
move are named by their logs. Off, nothing of a router is changed. An error is logged by the router and the router
is left as it was: the switch never costs a run its board.

v1's REFUTATION (TASKS.json of v1, B-351, closed 2026-12-06): with the switch on HR-SI-05 was named at none of the
judgements of h743_fc.place and the placed board was accepted WITH the blocks' copper - and the row fell from 66.7 to
61.5 all the same, because v1's last stage, refused five times for other rules, took off everything the run had laid.
It is kept in v2 only if its rows gain or hold with the HR-SI-05 findings down.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from .. import improve

SWITCH = "V2-NOISE-KEPT-OFF"
MARGIN_MM = 0.001                  # the guard asks this much more than the judge's limit (ASSUMED): the judge reads the
#                                    copper from a file that rounds a place to 1e-6 mm


def noisy_kinds(classes: dict) -> List[Tuple[str, frozenset]]:
    """The copper that check E6 / HR-SI-05 counts as noisy and that a router lays, named as the judge names it
    (pcbx.checker.checks_place.noisy_items): [(label, nets)] - 'switch node <net>' for every net of the class
    switch_node, 'USB copper' (the pairs of kind usb and the buses USB*), 'video copper' (the buses VIDEO*). The
    inductor of a converter is noisy too, but it is a part, no copper a router lays: pcbx.place.candidates keeps it and
    the sensitive parts apart."""
    nets = (classes or {}).get("nets") or {}
    kinds = [(f"switch node {net}", frozenset({net})) for net in sorted(nets)
             if isinstance(nets[net], dict) and nets[net].get("class") == "switch_node"]
    usb, video = set(), set()
    for pair in (classes or {}).get("pairs") or []:
        if str(pair.get("kind", "")).lower() == "usb":
            usb.update(net for net in (pair.get("p"), pair.get("n")) if net)
    for bus, members in ((classes or {}).get("buses") or {}).items():
        if bus.upper().startswith("USB"):
            usb.update(members)
        if bus.upper().startswith("VIDEO"):
            video.update(members)
    if usb:
        kinds.append(("USB copper", frozenset(usb)))
    if video:
        kinds.append(("video copper", frozenset(video)))
    return kinds


class _AllBut:
    """The nets that may run inside a kept-off area: every net but these. pcbx.route.core.Router asks an entry of its
    `crystals` list `net not in allowed`; with this in the place of the set the area is closed for the noisy nets alone
    and every other net finds the masks it had."""

    def __init__(self, nets):
        self.nets = frozenset(nets)

    def __contains__(self, net) -> bool:
        return net not in self.nets


class NoiseOff:
    """HR-SI-05 for the copper a router lays: the sensitive parts the run has placed and, for each, the noisy nets it
    is not on itself - `places`: [(part, the judge's label of the copper, its nets, the union of the part's pads)];
    `parts`: the references among them. `set_on(router)` closes the router's fields for those nets round those parts;
    `problems(net, candidates)` is the exact word on what a search then proposes, in the judge's own measure
    (`distance`)."""

    def __init__(self, board, classes: dict, parts):
        from shapely.ops import unary_union
        from .. import knowledge
        self.limit = float(knowledge.load().hard_param("HR-SI-05", "sensitive_to_noisy_min_mm"))
        self.step = 0.05                                      # the router's grid step, once it is set on one
        self.error = ""                                       # what went wrong in `problems`, if anything did
        on_board = set(board.net_pads())
        kinds = [(label, nets) for label, nets in noisy_kinds(classes) if nets & on_board]
        sensitive = {ref for ref, entry in ((classes or {}).get("parts") or {}).items()
                     if isinstance(entry, dict) and entry.get("sensitive")}
        self.places: List[Tuple[str, str, frozenset, object]] = []
        for ref in (sorted(set(parts or ()) & sensitive) if kinds else ()):
            try:
                footprint = board.fp(ref)
            except Exception:                                 # not on this board
                continue
            if footprint is None or footprint.dnp or not footprint.pads:
                continue
            body = unary_union([pad.polygon() for pad in footprint.pads])     # check E6: the union of ALL its pads
            if body.is_empty:
                continue
            own = {pad.net for pad in footprint.pads if pad.net}
            for label, nets in kinds:
                if not own & nets:                            # a part on the noisy net itself is not judged against it
                    self.places.append((ref, label, nets, body))
        self.parts: Tuple[str, ...] = tuple(sorted({place[0] for place in self.places}))
        self._by_net: Dict[str, List[Tuple[str, str, object]]] = {}
        for ref, label, nets, body in self.places:
            for net in nets:
                self._by_net.setdefault(net, []).append((ref, label, body))

    @property
    def said(self) -> str:
        """One sentence for the log."""
        labels = sorted({place[1] for place in self.places})
        nodes = [label for label in labels if label.startswith("switch node ")]
        named = [label for label in labels if not label.startswith("switch node ")]
        if nodes:
            named.append(f"{len(nodes)} switch node(s)")
        parts = ", ".join(self.parts[:6]) + (" ..." if len(self.parts) > 6 else "")
        return (f"HR-SI-05 ({SWITCH}): {len(self.parts)} sensitive part(s) that stand ({parts}) - the tracks and vias "
                f"of {', '.join(named)} keep {self.limit:g} mm from their pads")

    def told(self) -> dict:
        """What a result says of it: {"parts", "limit_mm", "copper": the judge's labels, "said", "error" | None}."""
        return {"parts": list(self.parts), "limit_mm": self.limit, "copper": sorted({place[1] for place in self.places}),
                "said": self.said, "error": self.error or None}

    @staticmethod
    def thinnest(router, net: str) -> float:
        """The thinnest track `net` is ever laid with (mm): the smallest of the widths the rules give it - a stub to a
        pad without a current, a neck at a pad, its least and its own width on every layer - or, for a net the rules
        do not list, the router's own width for it. NOT the net's own width: the rules give a phase net the width its
        current would need (esc_rev1: 45.73 mm, which no track is ever laid with - its pads are reached by necks and
        stubs), and an area grown by half of that closes the board (found on v1's K-504 rows before any row ran)."""
        entry = (getattr(router, "rules_json", None) or {}).get("nets", {}).get(net) or {}
        widths: List[float] = []
        for key in ("stub_width_mm", "width_min_mm", "width_mm"):
            widths += [float(value) for value in (entry.get(key) or {}).values()]
        widths += [float(neck["width_mm"]) for neck in (entry.get("neck") or {}).values()
                   if isinstance(neck, dict) and neck.get("width_mm")]
        if not widths:
            widths = [float(width) for width in router.parameters(net)["widths"]]
        return max(0.0, min(widths))

    def set_on(self, router) -> None:
        """The router's own list of kept-out areas (`Router.crystals`, read by `Router.connect` for every net it lays)
        gets one entry per place: the pads grown by the limit and half the THINNEST track those nets are laid with
        (`thinnest`), closed for those nets alone - the centre line of a track and the land of a via stay outside it, as
        outside a crystal's courtyard. So the mask closes only where NO track of the net could run by the rule; a wider
        track that comes too near outside it is the guard's (`problems`), which measures the piece itself. The masks the
        router keeps per net are forgotten (the next search builds them again) and this object joins the router's
        guards. Nothing of the router is changed before every area is made."""
        on_board = set(router.board.net_pads())
        entries = []
        for _ref, _label, nets, body in self.places:
            half = min([self.thinnest(router, net) / 2.0 for net in sorted(nets & on_board)] or [0.0])
            entries.append((body.buffer(self.limit + half, quad_segs=32), _AllBut(nets)))
        self.step = float(router.grid.step)
        router.crystals.extend(entries)
        router._crystal_masks.clear()
        router.guards.append(self)
        router.noise_off = self

    @staticmethod
    def _copper(candidate: dict):
        """The copper of a piece a search proposes, as the board model draws it once it is laid (Track.shape,
        Via.shape: pcbx.geom.stroke and circle) - the shapes the judge measures."""
        from .. import geom
        if candidate["kind"] == "via":
            return geom.circle(float(candidate["at"][0]), float(candidate["at"][1]), float(candidate["size"]) / 2.0)
        return geom.stroke([tuple(candidate["start"]), tuple(candidate["end"])], float(candidate["width"]))

    def distance(self, net: str, candidate: dict) -> Optional[float]:
        """The judge's number for one piece a search proposes: the smallest distance, copper to copper, from it to the
        pads of a part that has to keep off `net`. None: the net is kept off nothing."""
        places = self._by_net.get(net)
        if not places:
            return None
        copper = self._copper(candidate)
        return min(float(body.distance(copper)) for _ref, _label, body in places)

    def problems(self, net: str, candidates: Sequence[dict]) -> List[dict]:
        """A guard of the router (`Router.guards`, asked when the exact check has passed the candidates): the pieces
        that come nearer than the limit to a part that keeps off `net` - one problem per place along such a piece, so
        that the router closes the cells round each and searches again. An error here is no fault of the copper: it
        is kept in `error` and the candidates pass (the judge has the last word, as without the switch)."""
        places = self._by_net.get(net)
        if not places:
            return []
        try:
            return self._too_near(places, candidates)
        except Exception as error:                            # the switch never costs a run its board
            self.error = f"{type(error).__name__}: {error}"
            return []

    def _too_near(self, places, candidates: Sequence[dict]) -> List[dict]:
        from shapely.geometry import Point
        need = self.limit + MARGIN_MM
        out: List[dict] = []
        for index, candidate in enumerate(candidates):
            copper = self._copper(candidate)
            if candidate["kind"] == "via":
                half, points = float(candidate["size"]) / 2.0, [(float(candidate["at"][0]), float(candidate["at"][1]))]
            else:
                half = float(candidate["width"]) / 2.0
                (ax, ay), (bx, by) = candidate["start"], candidate["end"]
                count = max(1, int(math.ceil(math.hypot(bx - ax, by - ay) / max(self.step, 0.01))))
                points = [(ax + (bx - ax) * number / count, ay + (by - ay) * number / count) for number in range(count + 1)]
            for ref, label, body in places:
                distance = float(body.distance(copper))
                if distance >= need:
                    continue
                short = [(need - (float(body.distance(Point(x, y))) - half), x, y) for x, y in points]
                near = [entry for entry in short if entry[0] > 0.0] or [max(short)]
                for lack, x, y in near:
                    out.append({"type": "sensitive_part", "index": index, "other": f"{ref} ({label}, HR-SI-05)",
                                "other_net": None, "other_uuid": None, "layer": None, "value": round(distance, 4),
                                "limit": self.limit, "at": (round(x, 6), round(y, 6)),
                                "close": max(lack, 0.0) + self.step})
        return out


def keep_noise_off(router, classes: dict, parts=(), repeat=None) -> int:
    """HR-SI-05 IN A ROUTER'S FIELDS: the nets the judge counts as noisy are kept 3.0 mm from the pads of the sensitive
    parts the run has placed, in what this router lays from here on.

        router    a pcbx.route.core.Router (or the router of an area, of a closure), AFTER its keep_out_crystals(classes)
                  - that call starts the list this one adds to - and after its `guards` are set
        classes   the classification of the run: parts[ref]["sensitive"], nets[net]["class"] == "switch_node", the
                  pairs of kind usb, the buses USB* and VIDEO* - read as the judge reads its own (check E6)
        parts     the references the run has placed or moved (the judge's `moved_parts`): HR-SI-05 judges no other part
        repeat    the router this one replaces (the last stage makes a router anew on every board KiCad has filled):
                  what that router kept is set again here - `parts` is not read and the switch is NOT asked again

    -> the number of sensitive parts that are kept off (0: none of `parts` is sensitive and stands, no noisy net it
    is not on is on the board, or the switch is off). `router.noise_off` is the guard (a NoiseOff: `.parts`, `.said`
    for the log, `.told()` for a result) or None.

    THE SWITCH IS ASKED HERE, once a call, and only when there is something to keep off: a run that placed no
    sensitive part, a board without a noisy net and a route-only run never name it. An error is logged by the router
    (`Router.log`) and the router is left as it was."""
    router.noise_off = None
    try:
        if repeat is not None:
            earlier = getattr(repeat, "noise_off", None)
            if earlier is None:
                return 0
            guard = NoiseOff(router.board, classes, earlier.parts)
        else:
            guard = NoiseOff(router.board, classes, parts)
        if not guard.places:
            return 0
        if repeat is None and not improve.on(SWITCH):
            return 0
        guard.set_on(router)
    except Exception as error:                                # the switch never costs a run its board
        router.noise_off = None
        log = getattr(router, "log", None)
        if callable(log):
            log(f"HR-SI-05 ({SWITCH}): the noisy nets are NOT kept off the sensitive parts here - "
                f"{type(error).__name__}: {error}")
        return 0
    return len(guard.parts)


__all__ = ["MARGIN_MM", "NoiseOff", "SWITCH", "keep_noise_off", "noisy_kinds"]
