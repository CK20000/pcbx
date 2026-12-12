"""
pcbx.place.bundled - v1's placer with THE BUNDLE ESCAPE of its anchors (task A-110, F1-6; decisions D-041, D-043,
D-044; the escape itself: pcbx.bundle). Behind the switch V2-BUNDLE-ESCAPE: pcbx.place.run takes this Placer instead of
pcbx.place.placer.Placer when the switch is tried or kept, and nothing else of v1 knows it.

ONE MECHANISM WITH L-703's WAYS (D-044). L-703 keeps a straight lane free in front of every pin of a block's anchor
that has to leave, before the block's other parts are placed, and gives the lanes up once the block's first nets
are laid. A row of pins at 0.4 mm pitch does not leave by straight lanes - a track that turns lies in front of its
neighbour's pad: such a row leaves as a BUNDLE. Here the ways of such an anchor ARE its bundle:

  1. THE ANCHOR STANDS, no other part of its block does (the loop's `after_anchor`, in every try of the block - the
     anchor may stand elsewhere than in the try before): the bundle is PLANNED where the anchor stands (pcbx.bundle.plan
     with `only_tight`: geometry, nothing laid) for the pins whose nets LEAVE THE BLOCK; the pins whose nets STAY in
     it - a crystal's, a series resistor's - keep their straight lanes, and the fan parts where they stand
     (pcbx.bundle.of_a_block, `stay`). The GROUND of every planned pin - its track with its clearance, its via site -
     is kept free of the pads of other parts (Model.custom_keepouts, exactly as L-703 keeps its lanes). The
     capacitors and resistors of the block are then placed round the bundle, not into it.
  2. THE BLOCK IS ROUTED (the placer's `_hold_ways`, before the block's first net): the bundle is LAID on the board
     the block is routed on, through the block's own router (pcbx.bundle.escape: every pin's pieces through v1's
     exact check and Transaction). It is copper of the block like every other piece - cached with the try, laid
     again with it, taken back with it, locked with it. A pin whose pattern is not free falls to the router.
  3. WHEN THE BLOCK'S ROUTING HAS ENDED, WHAT NOBODY TOOK GOES AGAIN: a via of the bundle that no track of its net
     leaves on another layer joins one layer alone - KiCad calls it dangling, and a project that counts that as an
     error has the judge of the placement take the copper of every such net off (measured on public_rp2040_minimal:
     39 vias named, 255 items of 39 nets gone). So such a via is taken off here, and its track back to where
     something else of its net holds it - to the pad, where nothing does. THE GROUND OF SUCH A PIN STAYS KEPT (it
     `waits`): later blocks stay out of it. Behind a switch of its own (V2-BUNDLE-LAST-LAY, off by default - measured
     2026-12-07: it gains nothing yet) every waiting pin gets its pieces again before the last stage as a WAY OUT
     (pcbx.place.run: pcbx.bundle.standing on the placed board, handed to the route stage, which sweeps at its own
     end what no net took - B-309).
  4. THE GROUND OF A PIN THAT HAS LEFT IS GIVEN UP when the next block's turn comes: its copper stands for itself. A
     block that was not routed at all keeps all its ground (as L-703 keeps its ways).
  5. A PART TAKES THE BUNDLE ONLY WHERE ITS OWN MEASURE SAYS IT GAINS (the CHECKER's twelve rows with the switch on,
     2026-12-08: public_devobordo and public_rp2040_minimal gained, stickhub and aioc lost).
     A BUNDLE IS WHOLE OR NONE: before any ground is kept the fan is checked DRY where the anchor stands - v1's
     exact check of every pin's pieces against what stands by now (the parts that keep their place, the copper and
     the parts of the earlier blocks). One pin that cannot be laid there, and the block is v1's at this place and
     at every other: half a fan keeps its ground free for nothing (stickhub: 6 of 12 pins behind two connectors
     that keep their place; aioc's receptacle: 0 of 4).
     THE BUNDLE IS ONE MORE TRY, NEVER INSTEAD OF v1's: the block is tried with it once, at the anchor's first
     place; where that try is not routed, v1's own tries follow as v1 makes them - the SAME place without the
     bundle (the loop's `next_way`), then its next place - and THE LOOP'S OWN KEY decides which try stands (the
     connections left open, the pads boxed in, the reserved pins lost: pcbx.place.loop.Attempt.key). So a block
     never ends worse than v1 leaves it by v1's own measure: aioc's controller, 7 pins that leave, routed 53 of 74
     without its bundle and 49 of 73 with it - v1's try stands there; a QFN whose whole rows leave keeps its bundle.
     The bundle's try does not count among the places v1 tries for the routing's sake (`route_tries`); v1's own
     rule for another try - `retry_factor` x the time of the try has to be left of the blocks' time - is read with
     the time of the WHOLE try with the bundle (its ground kept, a crowded block is placed far longer than v1 places
     it): where that time is not left, the try with the bundle stands as it is, as v1's first try does. (Before
     this the bundle's try was the only one - 'no other place of the anchor is tried once its bundle is laid': on
     stickhub that kept v1 from its second place, 26 faults where the first had 36.)
     v2, task A-123 (behind V2-BUNDLE-NEXT-PLACE): THE FAN IS ASKED AGAIN AT THE ANCHOR'S NEXT PLACE. `at this place
     and at every other` cost the larger boards their bundle (night 3, 2026-12-10 - `bundles` null on every place row
     that had finished: esc_rev1 `U2: 4 of the 12 pins of its fan cannot be laid where it stands (foreign_copper by
     pad U5.4)` - an anchor on the place the floor plan only keeps for it; tinytapeout_rp2040 `U6: 13 of 41 (pad
     J11.1)`, a connector that keeps its place; video_4layer `U22: 29 of 67`). With the switch a fan that is not
     whole makes the block v1's AT THIS PLACE: v1's own try is made there, and where v1 itself goes on to another
     place of the anchor - its first try is not routed - the fan is checked dry again THERE. The first place where
     it is whole gets the block's ONE try with the bundle; everything after it is as above (the same place without
     the bundle, v1's own ways, the loop's own key). No place is tried that v1 would not try.
     v2, task A-124 (behind V2-BUNDLE-PART): A FAN IS TRIED WHERE AT MOST A QUARTER OF ITS PINS ARE STOPPED. `Whole or
     none` dates from 2026-12-08, before the bundle became one more try that the loop's own key can take back; on
     night 3 it gave up a fan of 51 pins for 4 that a switch part stops (automation, U5: SW2's pads). With the switch
     the stopped pins FALL TO THE ROUTER - pcbx.bundle.escape lets a single pin fall as it always did, and no ground is
     kept for them - and the others keep their fan; above a quarter (esc_rev1 U2: 4 of 12, tinytapeout U6: 13 of 41,
     video_4layer U22: 29 of 67; stickhub's 6 of 12 and aioc's 4 of 4, where the rule came from) it stays `none`.
     Still ONE try, still the loop's key: never worse by v1's own measure.

An anchor none of whose rows is tight - 0.65 mm pitch with a 0.2 mm track and clearance - gets no bundle: with L-703
on it keeps L-703's lanes, without it it is placed as v1 places it. An anchor that had its bundle before the loop
(pcbx.bundle.standing: a part that keeps its place) has copper on its pins already - nothing is planned for those.

Deterministic: geometry, v1's exact check and counts - no clock of its own.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional

from shapely.geometry import LineString, Point

from .. import bundle as bundle_module
from .. import improve
from . import loop as loop_module
from . import placer as placer_module

RULE = bundle_module.SWITCH           # the name the kept ground carries among the model's keep-outs
NEXT_PLACE = "V2-BUNDLE-NEXT-PLACE"   # A-123: a fan that is not whole is asked again at the anchor's next place (5.)
PART = "V2-BUNDLE-PART"               # A-124: a fan is tried where at most a quarter of its pins are stopped (5.)
QUARTER = 4                           # ... `stopped x QUARTER <= the pins of the fan` (a COUNT, D-034)
JOINT_MM = 1e-3                       # a track end that lies this near to a track's middle line is joined to it (v1's
#                                       reading: pcbx.route.ripup._what_stays)
ROUND = 3                             # a kept circle is drawn with this many pieces per quarter - and made as much
#                                       larger as its corners cut off, so that it covers the circle


def _uuid_count(board) -> Optional[int]:
    """How many uuids the board has given its new items - None where it gives random ones (pcbx.board.Board.
    seed_uuids: the n-th new item gets a uuid that depends on the file, the seed and n)."""
    return getattr(board, "_uuid_count", None) if getattr(board, "_uuid_seed", None) is not None else None


def _uuid_count_back(board, count: Optional[int]) -> None:
    """The board counts its new items from `count` again: what was laid since is taken back, and what v1 lays next
    gets the uuids it gets without the switch - a try with the bundle that does not stand, and a fan that was only
    checked dry, leave no trace in the bytes of the run (measured on stickhub.place 2026-12-08: without this the dry
    check alone moved ONE spoke of the 461 pieces of copper by a grid step)."""
    if count is not None and getattr(board, "_uuid_seed", None) is not None:
        board._uuid_count = count


def _disc(at, radius: float):
    """A polygon that COVERS the circle of `radius` round `at` (twelve corners)."""
    return Point(at).buffer(radius / math.cos(math.pi / (4 * ROUND)), quad_segs=ROUND)


class Placer(placer_module.Placer):
    """v1's Placer; the anchors with a tight row get their bundle (see the module text)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.grounds: Dict[str, Dict[str, List[str]]] = {}     # anchor -> {pad: the labels of its kept ground}
        self.results: Dict[str, dict] = {}                    # block -> what pcbx.bundle.escape said in its try WITH the bundle
        self._with: Dict[str, bool] = {}                      # block -> the try that is made now (or stands) is the one with it
        self._plain: set = set()                              # blocks that are tried as v1 tries them from here on
        self._new_try: Dict[str, bool] = {}                   # block -> the loop's next `after_anchor` begins a NEW try (False:
        #                                                       it sets the try that stood again)
        self._number: Dict[str, int] = {}                     # block -> the number of its try with the bundle
        self._best_with: Dict[str, bool] = {}                 # block -> the best of its tries so far is the one with the bundle
        self._record: Dict[str, tuple] = {}                   # block -> (the placement, v1's record) of its try with the bundle
        self._uuids: Dict[str, Optional[int]] = {}            # block -> the board's count of new uuids when that try began
        self.waiting: Dict[str, set] = {}                     # anchor -> the pads whose pieces nobody took: they wait
        self.swept: Dict[str, dict] = {}                      # anchor -> {"vias", "tracks", "shortened"} of the last sweep
        self._fresh: Optional[str] = None                     # the anchor whose bundle the routing that runs now laid
        self._routed: set = set()                             # anchors whose bundle stands as copper of their block
        self._to_router: Dict[str, set] = {}                  # A-124: block -> the pads of its fan that fall to the router

    @property
    def bundles(self) -> Dict[str, dict]:
        """anchor -> what pcbx.bundle.escape said for the try that STANDS: the bundle of a block is named only where
        its try WITH the bundle is the one that stands - a block whose try as v1 makes it stands has none."""
        return {str(result["ref"]): result for block_id, result in self.results.items() if self._with.get(block_id)}

    def _nets_of(self, board, block: dict):
        rules = self.rules if self.rules is not None else getattr(self.loop, "rules", None)
        footprint = board.fp(block["anchor"])
        leaving, staying = bundle_module.of_a_block(board, footprint, block, rules, self.classes)
        return rules, leaving, staying

    # ------------------------------------------------------------------ the loop's calls
    def _before_block(self, block: dict, loop) -> None:
        super()._before_block(block, loop)
        loop.after_anchor = self._bundle_first                # (v1 hands the loop L-703's call, or none)
        loop.next_way = self._next_way                        # 5.: after the bundle's try, v1's own tries
        self._new_try[block.get("id")] = True
        for anchor in sorted(self._routed):                   # 4. what has left stands for itself from here on
            if anchor != block.get("anchor"):
                self._give_up(anchor, loop.model, keep=self.waiting.get(anchor) or set())

    def _bundle_first(self, block: dict, loop) -> None:
        """The loop's `after_anchor`: 1. of the module text - and never the end of a run. Where no ground is kept
        (no tight row, or the plan failed) the anchor keeps L-703's lanes when that switch is on."""
        anchor, block_id = block.get("anchor"), block.get("id")
        kept = 0
        try:
            # 5. of the module text
            if self._new_try.get(block_id, True):
                # A NEW TRY (the loop says when one begins: `_before_block`, `_next_way`): it keeps the bundle's ground
                # only while the block has not had its try with the bundle, and only where the fan is whole
                self._new_try[block_id] = False
                with_it = block_id not in self._plain and self._whole(block, loop)
                if with_it:
                    self._uuids[block_id] = _uuid_count(loop.model.board)
                elif block_id in self._record:                # v1's own try: v1's record of the bundle's try is none
                    self._cache.pop(self._record[block_id][0], None)      # of its - the same placement is routed afresh -
                    _uuid_count_back(loop.model.board, self._uuids.pop(block_id, None))    # and the board counts as before it
            else:
                # THE LOOP SETS THE TRY THAT STOOD AGAIN (a later try was taken back): it is what it was - where it
                # was the one with the bundle, v1's record of it lays its copper again
                with_it = bool(self._best_with.get(block_id))
                if with_it and block_id in self._record:
                    self._cache[self._record[block_id][0]] = self._record[block_id][1]
            kept = self._keep_the_ground(block, loop) if with_it else self._no_ground(anchor, loop.model)
        except Exception as error:                            # the switch must not cost a row its board
            self._no_ground(anchor, loop.model)
            self.say(f"{block_id}: the ground of {anchor}'s bundle could NOT be kept - {type(error).__name__}: "
                     f"{str(error)[:90]}; the block is placed without it")
        self._with[block_id] = bool(kept)
        if kept:
            self._forget_ways(anchor, loop.model)             # L-703's lanes of an earlier try: the bundle is the way
        elif improve.on("L-703"):
            self._fan_out_first(block, loop)

    def _no_ground(self, anchor: str, model) -> int:
        """A try as v1 makes it: nothing of the anchor's bundle is kept, held or waited for. -> 0."""
        self._give_up(anchor, model)
        self._routed.discard(anchor)
        self.waiting.pop(anchor, None)
        return 0

    def _whole(self, block: dict, loop) -> bool:
        """A BUNDLE IS WHOLE OR NONE (5. of the module text): is every pin of the anchor's fan free where the anchor
        stands? Checked DRY, before any ground is kept and before another part of the block has a place: pcbx.bundle.
        escape with `apply=False` - v1's exact check of every pin's pieces against what stands by now, laid and taken
        back on the model's board. An anchor without a tight row is `whole`: nothing is planned for it, and
        `_keep_the_ground` keeps nothing. One pin that cannot be laid: the block is v1's from here on, and the log
        says which pins and why. A-123, behind V2-BUNDLE-NEXT-PLACE: the block is v1's AT THIS PLACE - a new try of
        the block at another place of its anchor asks again. A-124, behind V2-BUNDLE-PART: at most a quarter of the
        fan's pins stopped is no `none` - those pins fall to the router (`_to_router`), the fan is tried in part."""
        anchor, model = block.get("anchor"), loop.model
        self._to_router.pop(block.get("id"), None)            # (A-124: asked anew where the anchor stands now)
        part = model.parts.get(anchor)
        if part is None or not part.placed:
            return False
        board = model.board
        rules, leaving, staying = self._nets_of(board, block)
        layer_plan = getattr(loop, "layer_plan", None) or self.plan
        design = self._rules_of(board)
        drawn = bundle_module.plan(board, anchor, rules, design, classes=self.classes, layer_plan=layer_plan,
                                   nets=leaving, stay=staying, only_tight=True)
        if not [pin for pin in drawn["pins"] if pin["ends"] is not None and not bundle_module.has_copper(board, pin["pad"])]:
            return True                                       # no tight row (or every pin has its copper): no fan at all
        count = _uuid_count(board)
        try:
            dry = bundle_module.escape(board, anchor, rules, design, classes=self.classes, layer_plan=layer_plan,
                                       nets=leaving, stay=staying, only_tight=True, apply=False)
        finally:
            _uuid_count_back(board, count)                    # what was laid dry is taken back: so is its count
        if not dry["unserved"]:
            return True
        if improve.on(PART) and len(dry["unserved"]) * QUARTER <= int(dry["pins"]):
            # A-124: at most a quarter of the fan is stopped - those pins fall to the router, the others keep their fan
            self._to_router[block.get("id")] = {str(row["pad"]) for row in dry["unserved"]}
            named = "; ".join(f"{row['pad']}: {str(row['reason']).split(': ', 1)[-1]}" for row in dry["unserved"][:4])
            self.say(f"{block.get('id')}: bundle in part for {anchor} - {len(dry['unserved'])} of the {dry['pins']} pins of its "
                     f"fan cannot be laid where it stands ({named}{' ...' if len(dry['unserved']) > 4 else ''}): at most a "
                     f"quarter - they fall to the router, the others keep their fan (A-124)")
            return True
        again = improve.on(NEXT_PLACE)                        # A-123: v1's at this place - asked again at the next
        if not again:
            self._plain.add(block.get("id"))
        named = "; ".join(f"{row['pad']}: {str(row['reason']).split(': ', 1)[-1]}" for row in dry["unserved"][:4])
        self.say(f"{block.get('id')}: no bundle for {anchor} - {len(dry['unserved'])} of the {dry['pins']} pins of its fan cannot "
                 f"be laid where it stands ({named}{' ...' if len(dry['unserved']) > 4 else ''}): a bundle is whole or none - "
                 + ("the block is placed and routed as v1 does it" if not again else
                    "at this place the block is placed and routed as v1 does it; where v1 tries another place of its "
                    "anchor the fan is asked again there (A-123)"))
        return False

    def _next_way(self, block: dict, attempts, ways):
        """The loop's `next_way` (5. of the module text): after the block's try WITH its bundle that is not routed, the
        SAME place once more as v1 places it; in every other case v1's own answer (`ways.after`). A try with the bundle
        that the router calls not worth another try (its time is gone) ends the tries, as it ends v1's. What the loop
        does next is kept: whether another try begins (`_new_try`), and whether the best of the tries so far is the
        one with the bundle (`_best_with`: the loop's own key) - the loop sets the best try again when a later one
        was taken back."""
        block_id = block.get("id")
        last = attempts[-1]
        if self._with.get(block_id) and block_id not in self._plain:      # the try that has just ended was the bundle's
            self._plain.add(block_id)                                     # ONE try with the bundle; v1's own from here on
            self._number[block_id] = last.number
            way = self._after_the_bundle(block_id, last) if last.routed is False else ways.after(attempts)
        else:
            way = ways.after(attempts)
        best = min(attempts, key=lambda entry: entry.key())
        self._best_with[block_id] = best.number == self._number.get(block_id)
        self._new_try[block_id] = way is not None
        return way

    def _after_the_bundle(self, block_id: str, last):
        """How the block is tried after its try with the bundle, which is not routed: where it stands, as v1 places it -
        or not at all (None) where another try is not worth it or has no time."""
        if not last.retry:
            return None
        # v1's own rule for another try (`retry_factor` x the time of the try has to be left), read with the time of
        # the WHOLE try: with its ground kept a block is placed far longer than v1 places it (public_rp2040_minimal:
        # 200 s where v1 takes 30), and a try that eats the blocks' time has the blocks after it placed in a hurry -
        # there the bundle's try stands as it is
        left = self._left()
        asked = self.settings.retry_factor * float(last.seconds)
        if left is not None and left <= asked:
            self.say(f"{block_id}: v1's own tries are not made after the bundle's - {left:.0f} s of the blocks' time are "
                     f"left, another try asks {self.settings.retry_factor:g} x the {float(last.seconds):.0f} s of this "
                     f"one: the try with the bundle stands")
            return None
        return loop_module.Way(last.anchor_place, self.loop.options.margin_mm,
                               "where its anchor stands, as v1 places it - without the bundle",
                               crystal_first=last.crystal_first)

    def _keep_the_ground(self, block: dict, loop) -> int:
        """Plan the bundle of the block's anchor where it stands and keep its ground free of other parts' pads.
        -> the pins whose ground is kept (0: no bundle for this anchor)."""
        anchor, model = block.get("anchor"), loop.model
        self._give_up(anchor, model)
        self._routed.discard(anchor)
        self.waiting.pop(anchor, None)
        part = model.parts.get(anchor)
        if part is None or not part.placed:
            return 0
        board = model.board
        rules, leaving, staying = self._nets_of(board, block)
        layer_plan = getattr(loop, "layer_plan", None) or self.plan
        drawn = bundle_module.plan(board, anchor, rules, self._rules_of(board), classes=self.classes, layer_plan=layer_plan,
                                   nets=leaving, stay=staying, only_tight=True)
        margin = float(loop.options.margin_mm)
        every_layer = list(board.copper_layers)
        kept: Dict[str, List[str]] = {}
        left = self._to_router.get(block.get("id")) or ()     # A-124: the pins of the fan that fall to the router
        for pin in drawn["pins"]:
            pad = pin["pad"]
            if pin["ends"] is None or bundle_module.has_copper(board, pad) or pad.name in left:
                continue                                      # over the edge - or its copper stands already - or no fan
            room = pin["width"] / 2.0 + pin["clearance"] + margin
            shapes = [(LineString(pin["points"]).buffer(room, quad_segs=ROUND), [pin["layer"]], "its track")]
            if pin["ends"] == "via":
                shapes.append((_disc(pin["tip"], pin["via"][0] / 2.0 + pin["clearance"] + margin), every_layer, "its via site"))
            for shape, layers, what in shapes:
                label = f"the ground of the bundle out of {pad.name} ({pin['net']}): {what}"
                model.custom_keepouts.append({"rule": RULE, "zone": placer_module._Kept(shape, list(layers), label),
                                              "flags": {"pad"}, "exempt": {anchor}, "label": label})
                model.custom_exempt[label] = {anchor}
                kept.setdefault(pad.name, []).append(label)
        if kept:
            model.touch()
            self.grounds[anchor] = kept
            sides = ", ".join(f"{side} {entry['pitch_mm'][0]:g} -> {entry['pitch_mm'][1]:g} mm"
                              for side, entry in drawn["sides"].items()
                              if entry["pitch_mm"][0] is not None and entry["pitch_mm"][1] is not None)
            stays = [name for entry in drawn["sides"].values() for name in entry.get("stays") or []]
            self.say(f"{block['id']}: bundle first - {len(kept)} pins of {anchor} whose nets leave the block stand in rows "
                     f"too tight for a track to turn beside its neighbour ({sides}); the ground of their bundle - a track "
                     f"straight out of each pad, turned in order, a via at its tip - is kept free before any other part of "
                     f"the block is placed: no pad of another part may stand in it"
                     + (f"; the fan parts at the pins that stay in the block ({', '.join(stays[:8])})" if stays else ""))
        return len(kept)

    def _give_up(self, anchor: str, model, keep: Optional[set] = None) -> int:
        """The ground kept for the bundle of `anchor` is free ground again - all of it, or all but that of the pads
        named in `keep`. -> the keep-outs taken out."""
        kept = self.grounds.get(anchor) or {}
        gone = {label for pad, labels in kept.items() if keep is None or pad not in keep for label in labels}
        if not gone:
            return 0
        model.custom_keepouts[:] = [area for area in model.custom_keepouts if area.get("label") not in gone]
        for label in gone:
            model.custom_exempt.pop(label, None)
        model.touch()
        left = {pad: labels for pad, labels in kept.items() if keep is not None and pad in keep}
        if left:
            self.grounds[anchor] = left
        else:
            self.grounds.pop(anchor, None)
        return len(gone)

    # ------------------------------------------------------------------ the routing of a block
    def _route_block(self, block: dict, loop) -> dict:
        key = self._poses(block)
        fresh = key not in self._cache                        # (a try that stood is laid again from the cache: `_relay`)
        said = super()._route_block(block, loop)
        block_id = block["id"]
        if fresh and self._with.get(block_id) and block_id not in self._plain:
            # 5. of the module text: this was the block's try WITH its bundle. v1's record of it is kept (the loop may
            # set this try again), and it is ONE MORE try - none of the places v1 tries (`route_tries`)
            self._record[block_id] = (key, self._cache.get(key))
            self._tries[block_id] = self._tries.get(block_id, 1) - 1
            self.say(f"{block_id}: that was its try WITH the bundle of {block.get('anchor')} - one more try: the places v1 "
                     f"tries for the routing's sake are counted from 1 after it")
        return said

    def _route_now(self, block: dict, loop):
        self._fresh = None
        done = super()._route_now(block, loop)
        anchor = block.get("anchor")
        if self._fresh is not None and self._fresh == anchor:
            try:
                self._sweep(block, loop, done)
            except Exception as error:                        # the copper stands as the router left it; the judge decides
                self.say(f"{block.get('id')}: what nobody took of {anchor}'s bundle could NOT be taken off - "
                         f"{type(error).__name__}: {str(error)[:90]}")
        self._fresh = None
        return done

    def _hold_ways(self, router, board, block: Optional[dict] = None) -> int:
        """2. of the module text: before the block's first net is laid, its anchor's bundle is laid on the board the
        block is routed on - then v1's own hold of L-703's ways (none for an anchor that has its bundle)."""
        anchor = (block or {}).get("anchor")
        if anchor and anchor in self.grounds:
            try:
                self._lay_the_bundle(router, board, block)
            except Exception as error:                        # the block is routed without it: the router decides
                self.say(f"{block.get('id')}: the bundle of {anchor} could NOT be laid - {type(error).__name__}: "
                         f"{str(error)[:90]}; its pins are left to the router")
        return super()._hold_ways(router, board, block)

    def _relay(self, done) -> None:
        """The same block at the same place again: its copper - the bundle with it - is laid again as it was."""
        super()._relay(done)
        # (the try that is laid again is the one with the bundle only where `_bundle_first` has just said so)
        result = self.results.get(done.block) if self._with.get(done.block) else None
        anchor = str(result["ref"]) if result else None
        if result and result["served"]:
            self._routed.add(anchor)
            waits = (result.get("swept") or {}).get("waiting")
            if waits is not None:
                self.waiting[anchor] = set(waits)

    def _lay_the_bundle(self, router, board, block: dict) -> None:
        anchor = block["anchor"]
        loop = self.loop
        rules, leaving, staying = self._nets_of(board, block)
        layer_plan = getattr(loop, "layer_plan", None) or self.plan
        result = bundle_module.escape(board, anchor, rules, self._rules_of(board), classes=self.classes, layer_plan=layer_plan,
                                      nets=leaving, stay=staying, router=router, only_tight=True)
        self.results[block["id"]] = result
        if result["served"]:
            self._routed.add(anchor)
            self._fresh = anchor
        left = ", ".join(row["pad"] for row in result["unserved"][:8])
        self.say(f"{block['id']}: bundle laid - {len(result['served'])} of {result['pins']} pins of {anchor} have their way "
                 f"out as copper of the block ({len(result['vias'])} vias), in the pins' order"
                 + (f"; {len(result['unserved'])} are left to the router ({left})" if result["unserved"] else ""))

    def _sweep(self, block: dict, loop, done) -> None:
        """3. of the module text, on the placer's own board (the block's copper has been laid on it): the vias of the
        bundle that no track of their net leaves on another layer go, and each one's track back to where something
        else of its net holds it. `done` (the block's routing) is kept true: what goes is taken out of its copper,
        a track that is cut short is in it as it now is."""
        anchor = block["anchor"]
        board = loop.model.board
        result = self.results.get(block["id"])
        if not result or not result["served"]:
            return
        number = {uuid: index for index, uuid in enumerate(done.uuids)}
        tracks_of: Dict[str, list] = {}
        for track in board.tracks:
            tracks_of.setdefault(track.net, []).append(track)
        vias_at = {(via.net, round(via.x, 4), round(via.y, 4)): via for via in board.vias if via.uuid in number}
        tips = {via["pad"]: via for via in result["vias"]}

        def near(first, second, reach: float = JOINT_MM) -> bool:
            return math.hypot(first[0] - second[0], first[1] - second[1]) <= reach

        gone: List[object] = []                               # board items that go
        cut: List[tuple] = []                                 # (the track that is cut short, its new end)
        waiting = set()
        for stub in result["stubs"]:
            net, layer, points = stub["net"], stub["layer"], [tuple(point) for point in stub["points"]]
            pieces = []                                       # the stub's own tracks on the board, from the pad to the tip
            for first, second in zip(points, points[1:]):
                found = next((track for track in tracks_of.get(net, []) if track.layer == layer and track.uuid in number
                              and ((near(track.start, first) and near(track.end, second))
                                   or (near(track.start, second) and near(track.end, first)))), None)
                if found is not None:
                    pieces.append((found, first, second))
            mine = {id(track) for track, _first, _second in pieces}
            others = [track for track in tracks_of.get(net, []) if id(track) not in mine]
            tip = tips.get(stub["pad"])
            via = vias_at.get((net, round(tip["at"][0], 4), round(tip["at"][1], 4))) if tip else None
            if via is not None:
                reach = float(via.size) / 2.0
                if any(track.layer != layer and (near(track.start, (via.x, via.y), reach) or near(track.end, (via.x, via.y), reach))
                       for track in others):
                    continue                                  # a track leaves it on another layer: the pin has left
                gone.append(via)
            # the track, from its tip back: up to the farthest place where something else of its net is joined to it
            held = False
            for track, first, second in reversed(pieces):
                line = LineString([first, second])
                joints = [line.project(Point(end)) for other in others if other.layer == layer
                          for end in (other.start, other.end) if line.distance(Point(end)) <= JOINT_MM]
                # ... and where its own far end lies on the middle of another track of its net, it is held there
                if any(other.layer == layer and LineString([other.start, other.end]).distance(Point(second)) <= JOINT_MM
                       for other in others):
                    joints.append(line.length)
                if not joints:
                    gone.append(track)
                    continue
                far = max(joints)
                if far < line.length - JOINT_MM:              # joined in its middle: it ends there now
                    at = line.interpolate(far)
                    cut.append((track, first, (round(at.x, 6), round(at.y, 6))))
                held = True
                break
            if not held and len(pieces) == len(points) - 1:
                waiting.add(stub["pad"])
        if not gone and not cut:
            result["swept"] = {"vias": 0, "tracks": 0, "shortened": 0, "waiting": []}
            self.waiting[anchor] = set()
            return
        shorter = []
        for track, first, end in cut:
            if near(first, end):                              # joined at its very beginning: nothing of it is left
                gone.append(track)
                continue
            shorter.append({"kind": "track", "net": track.net, "layer": track.layer, "start": tuple(first), "end": tuple(end),
                            "width": track.width, "locked": bool(track.locked)})
            gone.append(track)
        indexes = sorted({number[item.uuid] for item in gone}, reverse=True)
        for item in gone:
            board.remove(item)
        for index in indexes:
            del done.copper[index]
            del done.uuids[index]
        for item, piece in zip(self._lay(board, shorter), shorter):
            done.copper.append(piece)
            done.uuids.append(item.uuid)
        took_vias = sum(1 for item in gone if type(item).__name__ == "Via")
        done.vias = sum(1 for piece in done.copper if piece["kind"] == "via")
        done.tracks = sum(1 for piece in done.copper if piece["kind"] == "track")
        loop.model.touch()
        result["swept"] = {"vias": took_vias, "tracks": len(gone) - took_vias - len(shorter), "shortened": len(shorter),
                           "waiting": sorted(waiting)}
        self.swept[anchor] = dict(result["swept"])
        self.waiting[anchor] = set(waiting)
        self.say(f"{block['id']}: of {anchor}'s bundle {took_vias} vias that no track of their net leaves on another layer are "
                 f"taken off again (KiCad calls such a via dangling) with the track behind each up to where its net holds it"
                 f"{f' ({len(shorter)} tracks end there now)' if shorter else ''}; {len(waiting)} pins wait with their ground "
                 f"kept: no later block stands in it")


__all__ = ["RULE", "Placer"]
