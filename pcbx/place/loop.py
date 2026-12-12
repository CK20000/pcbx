"""
pcbx.place.loop - the block loop: place a block, check it, route it, lock it - then the next block.

    outcome = loop(project, classes, blocks, route_block=None, time_limit_s=600)
    outcome.placed_only            True when no router was plugged in: "PLACED ONLY - not a result (HR-METHOD-01)"
    outcome.records                one BlockRecord per block: its tries, the places, what is over a limit, via sites
    outcome.report()               the same as text (the first line is the mark of a run without a router)
    outcome.save(copy_path)        the moves applied to a COPY by KiCad's own code (pcbx.kicad.apply_placement)

This is the placement half of the place-route-lock loop of docs/TASK_BRIEF.md "Method" (hard rules HR-METHOD-01
... 07). The routing of a block is a callable, `route_block(block) -> bool` (or a dict with "ok"; a callable with
two parameters gets the Loop as the second): it is called when the parts of a block stand, and a block it cannot
route is taken back and placed again elsewhere (HR-METHOD-07). Its copper has to be laid through the board of
the model (pcbx.board edits): then taking a block back takes its copper back with it (`Model.take_back`).
A dict may say more (B-502): "open" - the connections of the block it left open (of two tries that are not routed
the one with fewer stands), "retry": False - another place is not worth a try (the reason is not the place, or
the time is gone); the dict is kept with the try (`Attempt.route`). `before_block(block, loop)` is called before
a block is tried at all: the placer's stages between two blocks (the fan-out of the controller, the corridors).
`after_anchor(block, loop)` is called in every try of a block when its anchor stands and before any other part of the
block is placed (L-703, B-508: the placer keeps the ways out of a controller's pins free before its own parts come).
`next_way(block, attempts, ways)` (v2, A-110; None by default) is asked how a block is tried next where one is set:
`ways.after(attempts)` is v1's own answer, and a caller may put a way of its own before it.
Without it nothing is routed: such a run only shows where the parts would go, it is marked PLACED ONLY in its
report, `Outcome.assert_result()` refuses it and nothing here publishes it as a `pcbx place` result (HR-METHOD-01:
never place everything first and route afterwards).

What happens, in this order:

  1. Before the first part is placed: the layer plan (HR-METHOD-02; pcbx.layerplan unless one is given), the
     rules (pcbx.rules.derive), the blocks (pcbx.place.blocks) and the via sites of the board as it stands.
     Then the FLOOR PLAN: a place is kept for every large anchor, in the order of the blocks, each where it
     has the room for its block; the anchors stand there as obstacles until their block's turn comes (a
     large IC of a late block would else find the board built over by the small parts of the early ones).
     The back of the board is used as well when the courtyards of all parts are more than `one_side_fill` of
     the board (the benchmark's unplaced inputs come with every part on the front).
  2. The blocks in the order of blocks.json. Of each block:
       the ANCHOR   every legal place of a 1 mm grid, scored (pcbx.place.candidates.anchor_places); places that
                    lack the room for the parts of the block come last (free board in a box round the anchor
                    against `block_room` x the courtyard area of its parts, ASSUMED 2.0). On a board where
                    that grid times the pads of the anchor is too much work (candidates.ANCHOR_WORK_MAX: a
                    160-pad IC on a 312 x 107 mm board) the first pass takes a wider grid and the 1 mm grid
                    is searched round the places it leads to;
       its PARTS    in stages: large parts (ICs, FETs, inductor) one by one; the capacitors with a 1.0 mm rule
                    AS A SET; the crystal; its load capacitors as a set; bulk capacitors as a set; gate parts,
                    snubbers, shunts as a set; then the rest, one by one - always a part that connects to
                    something that stands. Large parts and the crystal stay on the side of their anchor when
                    they keep their limits there; the others may take the back when the board uses it.
     A SET (CASE-054: placed one at a time, the last capacitors of a crowded IC find their pin built in): the
     members that are alike (same footprint, same nets, same rules) share one list of candidate places, found
     with all members of the set off the board. Then, again and again: the NEED with the fewest places left is
     taken - a supply pin without a capacitor, or a member that has to keep a limit of its own - and of a few
     places for it (the best of every rotation, the best ones at all, the ones that serve most open pins) the one
     is chosen that leaves the other needs their places: each is tried in the model itself (the member is
     moved there, the places of the others near it are tested again, the member is taken back). A pin whose
     places are all gone is given up and reported; members no need is left for are placed on their own.
     TWO ORDERS: these capacitors before the crystal (1.0 mm against 5.0 mm: the crystal has more room to give)
     and, when that leaves the crystal or a load capacitor over its limit, the crystal first; the better try is
     kept (fewest supply pins without a capacitor, then fewest parts over a limit).
     A PLACE IS TAKEN BACK when a part ends over its limit or without a place: the parts of the block that
     stand where it wants to be are lifted one at a time, the part is placed first and the lifted one again; kept
     when both are within their limits then.
     Every place is tested by pcbx.place.legal with the margin of the try (0.05 mm), and `Model.move` tests it
     again when the part is moved: no place is taken that the model calls illegal.
  3. After every block: pcbx.congestion on the board as it stands - the via sites left and the pads that have
     none within 1.6 mm. What counts are the pads that need a via FOR CERTAIN (their net lives on a plane or a
     supply region, or may not be routed on the pad's own layer); a pad that only may need one (the estimate's
     1 - 1/n) is reported, no more: on a two-layer board without planes it is no fault that passives stand close
     round an IC. A block STARVES when such a pad of an earlier block lost its last via site, or such a pad of the
     block itself has none and copper of another part lies within reach of it. A starving block is taken back and
     placed again with more room between its parts (`spreads_mm`); a block that found no room (a faulty part
     hemmed in by parts of other blocks or by the board edge) is placed again at the next place of its anchor.
     The try with the fewest faults is kept; every try is logged. Then `route_block` is called.
  4. Per block a note for its supply regions (ACCEPTANCE_NOTES D-127: on a placed-only board pcbx draws none):
     where the region of each supply net of the block would go on the power layer of the plan - a trunk along the
     shortest tree of the block's pads on the net, as wide as pcbx.route.power draws one - and how many via sites
     it would close to the other nets; the hull of the pads beside it, for comparison.

The congestion numbers are an estimate and no proof of anything (CASE-059, HR-METHOD-07): whether a block can be
routed is known when it has been routed.

Deterministic: the same input gives the same moves (grids from the board origin, stable sorts, no random numbers) -
unless the time limit cuts in: from `hurry_share` of `time_limit_s` on the remaining parts are placed one by one
without sets, repairs and second tries, the floor plan keeps no more places and an anchor takes the place that was
kept for it without a second search, so that every part still gets a place.
A block placed that way is PLACED IN A HURRY (D-208): the log and the report name it, with the second it was placed
at, and it is not an accepted block: `Loop.in_a_hurry` tells the router that is plugged in, and the placer never
locks it. ITS MEASURE IS KEPT (B-504R): the estimate is kept from one measure to the next and only what changed is
drawn again (pcbx.place.measure - the same numbers as a fresh estimate), so a block placed in a hurry is measured
like every other one - HOWEVER NEAR THE LIMIT: by default the measure is made after every block (measured on
video_4layer, K-501: with its routing the loop is past 0.95 of its time at block 14 of 36, and a measure costs
seconds). A caller may name a share of the time limit from which on not even the measure is made
(`Options.measure_share`; None, the default: never). A block placed WITHOUT ITS MEASURE - so, or because the loop
was run without the measure - is told to the router by `Loop.not_measured`, and such a block is never locked
either (HR-METHOD-06). The summary of the report says how many blocks were placed in a hurry and how many
without their measure - also when none was - and names them; `Outcome.measured()` has the same for run.json.
The loop works on the board as the project has it in memory (`project.board()`): parts that stand are not placed
again, so a second run on the same Project object places nothing - open the project anew for a run from the file.

The work of one search is bounded (pcbx.place.candidates: ANCHOR_WORK_MAX; `Options.anywhere_work`,
`Options.anywhere_points`) - in places x pads, a count that stands for its TIME: measured on video_4layer (312 x
107 mm, ICs of 160 pads), where the 1 mm grid of the whole board for one anchor is 133 000 places - 250 s for one
anchor. Memory is no argument for these bounds (D-004, task A-010): the places are tested in pieces
(CHUNK_PAD_PLACES), a search holds one piece at a time.

AN ANCHOR NEVER LOSES THE PLACE THE FLOOR PLAN KEPT FOR IT (v2, task A-010, behind its switch
V2-PLACE-NO-MEMORY-STOP; `Loop._anchor`). A kept anchor stands on the board while the earlier blocks are placed and
routed: their parts keep the placement's margin from it, their COPPER the bare distances of the rules - the router
lays a track at the clearance from a pad, and the placement asks `Options.margin_mm` on top. Lifted at its turn,
such an anchor is refused the very place it stood on (video_4layer.place, U12: `pad U12.38 is 0.241 mm from via ...
(needs 0.250 mm)`, and legal at the rules' own 0.200 mm), on a full board it finds no other, stays off the board,
and the later blocks build over its place: ten ICs of 177 parts with the blocks routed. v1.0.0 placed them only
because its memory rule dropped the copper of the first block; with the PC under load, when that rule does not
fire, v1 loses the first of them too (the CHECKER's three logs, 2026-12-08). So: where v1's own steps end without a
place - the way's place, then the search of one part - the anchor GOES BACK TO ITS KEPT PLACE AT THE DISTANCES OF
THE RULES (margin 0): the place it had a moment ago, with everything round it as it was laid. The model tests it
like every place. A kept place it refuses even so is taken all the same - nothing was placed or laid since the anchor
was lifted, so the board is what it was while the anchor stood there, and a part left off the board is the worse
result: the reasons are said in the log and kept with the outcome (`anchors_back_where_the_model_refuses`), and
KiCad's DRC judges what stands there. A board on which every anchor finds a place is placed as before, step for step.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from shapely.geometry import MultiPoint, Point
from shapely.ops import unary_union

from .. import congestion as congestion_module
from .. import improve
from . import candidates
from . import measure as measure_module
from . import score as score_module
from .candidates import Candidates, Plan
from .legal import _moved
from .model import PlaceError

PLACED_ONLY = "PLACED ONLY - not a result (HR-METHOD-01)"
Place = Tuple[float, float, float, str]
# v2, task A-010: the switch its changes stand behind (pcbx.place.placer.MEMORY_SWITCH is the same name: with no
# memory rule every block's copper stands, and an anchor needs its kept place back - `Loop._anchor`)
BACK_SWITCH = "V2-PLACE-NO-MEMORY-STOP"
BACK = "kept place"                 # `PartRecord.how` of an anchor that went back to the place the floor plan kept

# the stages of a block: name -> (the kinds of parts (pcbx.place.candidates.Plan.kind), placed as a set)
STAGE = {
    "large": (("ic", "fet", "inductor", "transistor"), False),
    "crystal": (("crystal",), False),
    "decoupling": (("decoupling", "bridge_cap"), True),
    "load_cap": (("load_cap",), True),
    "bulk": (("bulk",), True),
    "gate": (("gate_part", "snubber", "shunt"), True),
    "rest": ((), False),
}
# the order of the stages: the capacitors with a 1.0 mm rule before the crystal (5.0 mm: it has more room to
# give), and the other way round - what a block is tried with when the first order leaves a fault at the rim
CAPACITORS_FIRST = ("large", "decoupling", "crystal", "load_cap", "bulk", "gate", "rest")
CRYSTAL_FIRST = ("large", "crystal", "decoupling", "load_cap", "bulk", "gate", "rest")


@dataclass
class Options:
    """The numbers of the loop. ASSUMED unless a source is named; none is tuned to a benchmark board."""
    step_mm: float = candidates.STEP_MM            # grid of the candidate places of a part
    margin_mm: float = candidates.MARGIN_MM        # room added to every clearance for a place pcbx chooses
    anchor_step_mm: float = 1.0                    # grid of the places of an anchor
    anchor_tries: int = 3                          # places of an anchor that are tried when the block finds no room
    anchor_apart_mm: float = 3.0                   # two places of an anchor nearer than this are one place
    block_room: float = 2.0                        # free board asked round an anchor: this x the courtyards of its parts
    spreads_mm: Tuple[float, ...] = (0.25, 0.5)    # room between the parts of a starving block when it is placed again
    attempts_max: int = 5                          # tries per block
    sets: bool = True                              # False: every part on its own (what CASE-054 measured: 9 of 12)
    set_trials: int = 6                            # places tried for one need of a set: the best of every rotation and
    #                                                side first, then the best ones at all; one more that serves most pins
    apart_mm: float = 0.25                         # two such places nearer than this are one place
    repair: bool = True                            # take a place back for a part that ends over its limit
    repair_tries: int = 3                          # parts lifted, one at a time, for one such part
    wide_mm: float = 8.0                           # a part without a place round what it belongs to: this far round the anchor
    anywhere_points: int = 60000                   # the finest grid of the whole board that is tried as the last resort
    anywhere_work: float = 3.0e6                   # ... and the most places x pads of the part on such a grid (a large
    #                                                IC on a large board: about 12 us per pad and place, 4 rotations)
    hurry_points: int = candidates.POINTS_MAX      # ... and its most places when the time limit is near: a place,
    #                                                quickly (video_4layer: 18 parts in the last resort, 9 s each)
    measure: bool = True                           # pcbx.congestion after every block
    cell_mm: float = 1.0                           # its cells
    one_side_fill: float = 0.95                    # courtyards of all parts / board area above which the back is used
    #                                                as well (the benchmark's unplaced inputs come with every part on
    #                                                the front; the human layouts of the full boards use both sides)
    floorplan: bool = True                         # before the first block: a place is kept for the large anchors
    floorplan_min_mm2: float = 20.0                # ... an anchor with a courtyard of this area or more (a small IC finds
    #                                                a place later, and better: it then knows what stands round it)
    hurry_share: float = 0.8                       # of the time limit: from here on plain placing only
    measure_share: Optional[float] = None          # None: the measure is made after EVERY block, however near the limit
    #                                                (it is cheap: the estimate is kept, pcbx.place.measure). A number:
    #                                                from that share of the time limit on not even the measure is made
    verbose: bool = False                          # log every step of a set


@dataclass
class Pool:
    """Members of a set that are alike (same footprint, same nets, same rules): each can take any of the places."""
    refs: List[str]                 # the members that have no place yet
    found: Candidates               # the places of one of them, the other members of the set off the board
    alive: np.ndarray               # per place: still legal with what the set has placed
    within: np.ndarray              # per place: a member keeps every limit there
    rank: np.ndarray                # per place: 0 = the best
    pins: List[str]                 # the supply pins a member may serve ('U3.44'): decoupling capacitors, else none
    covers: np.ndarray              # [pin, place]: a member at this place serves this pin
    reach: float                    # how far a member reaches from its own position


@dataclass
class PartRecord:
    ref: str
    kind: str
    how: str                        # anchor | set | one | near the anchor | anywhere | breaks a hard rule | '' (no place)
    place: Optional[Place]
    over: float = 0.0               # cost over its limits at the end of the try
    reject: bool = False            # the place breaks a hard rule a judge measures on the placement
    measured: Dict[str, float] = field(default_factory=dict)
    spare: bool = False             # a decoupling capacitor no supply pin needs (more capacitors than pins)

    @property
    def faulty(self) -> bool:
        """Over a limit that counts: a spare capacitor beyond 1.0 mm is where it can be, not a fault."""
        return self.placed and self.over > 1e-6 and not self.spare

    @property
    def placed(self) -> bool:
        return self.place is not None


@dataclass
class Measure:
    """pcbx.congestion on the board as it stands."""
    via_sites: float
    without: frozenset              # pads that need a via FOR CERTAIN (their net lives on a plane or a supply
    #                                 region) and have no site within reach: what a block is judged by
    cost: float
    overfull: int
    overfull_via: int
    seconds: float
    fields: Optional[object] = None             # the via sites of every cell at that moment (pcbx.place.measure.Sites:
    #                                             what the notes on the supply regions read); dropped when the block is done
    may_need: int = 0               # all pads without a site that MAY need a via (the estimate's 1 - 1/n)

    def numbers(self) -> dict:
        return {"via_sites": round(self.via_sites, 1), "pads_without_via_site": len(self.without),
                "pads_that_may_need_one": self.may_need,
                "cost": round(self.cost, 2), "overfull": self.overfull, "overfull_via": self.overfull_via}


@dataclass
class Way:
    """How a block is tried: where its anchor goes (None: it stands already), the room between its parts and
    whether the crystal comes before the capacitors with a 1.0 mm rule."""
    anchor_place: Optional[Place]
    margin: float
    text: str
    crystal_first: bool = False


@dataclass
class Attempt:
    number: int
    way: str
    margin: float
    anchor_place: Optional[Place]
    parts: List[PartRecord] = field(default_factory=list)
    poses: Dict[str, Place] = field(default_factory=dict)
    unplaced: List[str] = field(default_factory=list)
    rejects: List[str] = field(default_factory=list)
    over: List[str] = field(default_factory=list)
    starved: List[str] = field(default_factory=list)
    cramped: List[str] = field(default_factory=list)        # faulty parts that parts of OTHER blocks or the edge hem in
    open_pins: List[str] = field(default_factory=list)      # supply pins without a capacitor within the limit
    crystal_first: bool = False
    measure: Optional[Measure] = None
    routed: Optional[bool] = None               # None: no router
    route: Optional[dict] = None                # what route_block said, when it said more than yes or no
    open_connections: int = 0                   # ... the connections of the block it left open
    retry: bool = True                          # ... False: another place is not worth a try for the routing's sake
    seconds: float = 0.0
    hurried: bool = False                       # placed in a hurry (the time limit was near): one by one, no sets,
    #                                             no repair, no second try
    hurried_at: float = 0.0                     # ... the seconds of the loop that had passed when its parts stood
    unmeasured: bool = False                    # the loop measures, but this try was not measured (the limit was too near)

    @property
    def fine(self) -> bool:
        return not (self.unplaced or self.rejects or self.over or self.starved) and self.routed is not False

    @property
    def why(self) -> str:
        """What is wrong with the try, in words ('' = nothing)."""
        said = []
        if self.unplaced:
            said.append(f"{len(self.unplaced)} without a place ({', '.join(self.unplaced[:4])})")
        if self.rejects:
            said.append(f"{len(self.rejects)} break a hard rule ({', '.join(self.rejects[:4])})")
        if self.over:
            said.append(f"{len(self.over)} over a limit ({', '.join(self.over[:4])})")
        if self.open_pins:
            said.append(f"{len(self.open_pins)} supply pins without a capacitor ({', '.join(self.open_pins[:4])})")
        if self.starved:
            said.append(f"{len(self.starved)} pads lost their via site ({', '.join(self.starved[:4])})")
        if self.routed is False:
            said.append("not routed" + (f": {self.open_connections} connections open" if self.open_connections else ""))
        if self.hurried:
            said.append("placed in a hurry")
        if self.unmeasured:
            said.append("not measured")
        return "; ".join(said)

    def key(self) -> tuple:
        """Smaller is better: what decides between the tries of a block."""
        return (0 if self.routed is not False else 1, self.open_connections if self.routed is False else 0,
                len(self.unplaced), len(self.rejects), len(self.starved),
                len(self.open_pins), len(self.over), round(sum(part.over for part in self.parts if part.faulty), 3),
                round(self.measure.cost, 2) if self.measure is not None else 0.0, self.number)

    def as_dict(self) -> dict:
        out = {"number": self.number, "way": self.way, "margin_mm": self.margin,
               "anchor_place": list(self.anchor_place) if self.anchor_place else None,
               "unplaced": list(self.unplaced), "break_a_hard_rule": list(self.rejects), "over_a_limit": list(self.over),
               "starved": list(self.starved), "cramped": list(self.cramped), "open_pins": list(self.open_pins),
               "crystal_first": self.crystal_first, "routed": self.routed, "seconds": round(self.seconds, 2),
               "parts": [{"ref": part.ref, "kind": part.kind, "how": part.how,
                          "place": list(part.place) if part.place else None, "over": round(part.over, 3),
                          "reject": part.reject, "spare": part.spare, "measured": part.measured}
                         for part in self.parts]}
        out["placed_in_a_hurry"] = self.hurried
        if self.hurried:
            out["hurried_at_s"] = round(self.hurried_at, 1)
        out["without_its_measure"] = self.unmeasured
        if self.measure is not None:
            out["measure"] = self.measure.numbers()
        if self.route is not None:
            out["route"] = self.route
        return out


@dataclass
class BlockRecord:
    id: str
    anchor: str
    kind: str
    parts: int
    to_place: int
    attempts: List[Attempt] = field(default_factory=list)
    kept: int = 0                               # number of the try that stands (0: nothing was to be placed)
    regions: List[dict] = field(default_factory=list)
    routed: Optional[bool] = None
    route: Optional[dict] = None                # what route_block said about the block as it stands (a dict, or None)
    seconds: float = 0.0

    @property
    def standing(self) -> Optional[Attempt]:
        for attempt in self.attempts:
            if attempt.number == self.kept:
                return attempt
        return None

    @property
    def hurried(self) -> bool:
        """The try that stands was placed in a hurry - one by one, without sets, repairs or a second try: the block
        is not an accepted block (D-208)."""
        standing = self.standing
        return bool(standing is not None and standing.hurried)

    @property
    def unmeasured(self) -> bool:
        """The try that stands has no measure although the loop measures: the via sites left and the pads without
        one are not known after this block - it is never locked (HR-METHOD-06, B-504R)."""
        standing = self.standing
        return bool(standing is not None and standing.unmeasured)

    def as_dict(self) -> dict:
        out = {"id": self.id, "anchor": self.anchor, "kind": self.kind, "parts": self.parts, "to_place": self.to_place,
               "kept": self.kept, "routed": self.routed, "placed_in_a_hurry": self.hurried,
               "without_its_measure": self.unmeasured,
               "seconds": round(self.seconds, 2), "regions": self.regions,
               "attempts": [attempt.as_dict() for attempt in self.attempts]}
        if self.route is not None:
            out["route"] = self.route
        return out


class Loop:
    """The block loop over one board. `run()` -> Outcome."""

    def __init__(self, project, classes: dict, blocks: Optional[dict] = None,
                 route_block: Optional[Callable] = None, time_limit_s: Optional[float] = None, *,
                 rules: Optional[dict] = None, layer_plan: Optional[dict] = None, netlist=None,
                 options: Optional[Options] = None, log: Optional[Callable[[str], None]] = None,
                 before_block: Optional[Callable] = None, after_anchor: Optional[Callable] = None,
                 model=None, sides: Optional[Sequence[str]] = None, next_way: Optional[Callable] = None):
        # `model` (v2, task A-102): a placement model the caller made - pcbx.area.place hands in one whose parts
        # outside the selection are fixed and whose selected parts are kept in their area. None: v1's own model.
        # `sides` (v2, A-102): the sides the parts may take ('F', 'B') - an area names them. None: v1's own choice.
        self.project, self.classes = project, classes or {}
        self.route_block = route_block
        self.before_block = before_block          # before_block(block, loop): called before a block is tried at all
        self.after_anchor = after_anchor          # after_anchor(block, loop): in every try, when the anchor stands
        # next_way(block, attempts, ways) -> Way | None (v2, task A-110): the caller says how a block is tried next -
        # `ways.after(attempts)` is v1's own answer and what a caller returns where it has nothing to add. None (the
        # default): v1's answer alone. pcbx.place.bundled asks for the SAME place once more, without its bundle
        self.next_way = next_way
        self.time_limit_s = float(time_limit_s) if time_limit_s else None
        self.options = options or Options()
        self._given = {"blocks": blocks, "rules": rules, "layer_plan": layer_plan, "netlist": netlist, "model": model,
                       "sides": tuple(sides) if sides else None}
        self._log = log
        self.lines: List[str] = []
        self.notes: List[str] = []
        self.records: List[BlockRecord] = []
        self.leftovers: List[PartRecord] = []
        self.mounting_holes: List[dict] = []         # B-374: the mounting-hole parts of the schematic, placed first
        self.first: List[PartRecord] = []            # ... and their records as they stand at the end (pcbx.place.holes)
        self.began = time.perf_counter()
        self.measure_seconds = 0.0
        self.before: Optional[Measure] = None
        self.start: Optional[Measure] = None
        self.set_searches: List[dict] = []           # one entry per set: members, pools, pins, steps, trials
        self._room = None
        self._route_takes_loop: Optional[bool] = None
        self.reserved: Dict[str, Place] = {}         # anchors of blocks to come, standing on the place kept for them
        self.claims: Dict[str, Tuple[float, float, float, float]] = {}      # ... and the room kept for their blocks
        self.kept_of: Dict[str, Place] = {}          # v2, A-010: anchor -> the place that was kept for it, from its turn on
        self.came_back: List[str] = []               # ... the anchors that went back to it: no other place was left
        self.back_refused: List[dict] = []           # ... and those of them the model refuses there: {"ref", "why"}
        self._searched: set = set()                  # ... and those whose own search has ended without a place
        self._kept: Optional[measure_module.Kept] = None     # the estimate of the last measure, kept for the next one
        self.before_of: Optional[str] = None         # the block `before` was measured after (None: before the first block)
        self.in_a_hurry = False                      # the try whose routing is asked for was placed in a hurry (D-208)
        self.not_measured = False                    # ... and it has no measure although the loop measures (B-504R)

    # ------------------------------------------------------------------ small things
    def say(self, text: str) -> None:
        self.lines.append(text)
        if self._log is not None:
            self._log(text)

    @property
    def elapsed(self) -> float:
        return time.perf_counter() - self.began

    @property
    def hurried(self) -> bool:
        return self.time_limit_s is not None and self.elapsed > self.options.hurry_share * self.time_limit_s

    @property
    def at_the_limit(self) -> bool:
        """So near the time limit that not even the measure after a block is made - only where the caller named a
        share of the limit for that (`Options.measure_share`; None, the default: never)."""
        share = self.options.measure_share
        return share is not None and self.time_limit_s is not None and self.elapsed > share * self.time_limit_s

    # ------------------------------------------------------------------ the run
    def run(self) -> "Outcome":
        self._prepare()
        for block_id in self.plan.blocks["order"]:
            self.records.append(self._block(block_id))
        self._leftovers()
        self.first = [self._record(entry["ref"], "mounting hole: " + entry["name"])     # B-374: as they stand at the end
                      for entry in self.mounting_holes if entry["place"] is not None]
        return Outcome(self)

    def _prepare(self) -> None:
        from .. import layerplan
        from .. import netlist as netlist_module
        from .. import rules as rules_module
        from ..rules import currents
        given = self._given
        self.layer_plan = given["layer_plan"]
        if self.layer_plan is None:
            self.layer_plan = layerplan.plan(self.project, self.classes)
        if not (self.layer_plan or {}).get("layers"):
            raise PlaceError("no layer plan: no part is placed without one (HR-METHOD-02)")
        self.rules = given["rules"]
        if self.rules is None:
            try:
                amps = currents.estimate(self.project, self.classes)
                self.rules = rules_module.derive(self.project, self.classes, amps, plan=self.layer_plan)
            except Exception as error:                   # the estimate then counts with the profile's design minima
                self.rules = None
                self.notes.append(f"no rules.json ({type(error).__name__}: {str(error)[:120]}): the via sites are "
                                  f"counted with the design minima of the manufacturing profile")
        netlist = given["netlist"]
        if netlist is None:
            try:
                netlist = netlist_module.load(self.project)
            except Exception as error:                   # no schematic: the pin types of the board file are used
                self.notes.append(f"no netlist ({type(error).__name__}): pin types are read from the board file")
        self.plan = Plan(self.project, self.classes, blocks=given["blocks"], layer_plan=self.layer_plan, netlist=netlist,
                         model=given["model"], sides=given["sides"])
        self.model = self.plan.model
        self._tie_thermal()
        self.origin: Dict[str, Place] = {ref: part.pose for ref, part in self.model.parts.items()}
        if given["sides"] is None and self.model.allowed is not None and len(self.plan.sides) == 1 \
                and len(self.model.board.copper_layers) > 1:
            courtyards = sum(part.area for part in self.model.parts.values() if not part.fixed or part.on_board)
            fill = courtyards / max(self.model.allowed.area, 1e-9)
            if fill > self.options.one_side_fill:
                self.plan.sides = ("F", "B")
                self.say(f"the courtyards of the parts are {fill:.2f} of the board: one side cannot hold them, "
                         f"parts may go to the back as well")
        layers = ", ".join(f"{layer.get('name')} {layer.get('role')}" for layer in self.layer_plan.get("layers") or [])
        self.say(f"layer plan: {layers}; power layer {self.layer_plan.get('power_layer') or 'none'}")
        self.say(f"{len(self.plan.blocks['order'])} blocks, {len(self.model.unplaced)} of {len(self.model.movable)} "
                 f"movable parts to place, sides {'/'.join(self.plan.sides)}")
        self._mounting_holes()                       # B-374: before the first block, the first measure and the floor plan
        if self.options.measure:
            self.start = self.before = self._measure()
            self.say(f"before the first block: {self.before.via_sites:.0f} via sites; pads that need a via and "
                     f"have no site: {len(self.before.without)}")
        if self.options.floorplan:
            self._floorplan()

    def _mounting_holes(self) -> None:
        """B-374 (the owner's order of 2026-12-06 11:16, D-427): the mounting-hole parts that come from the schematic and
        are still off the board are placed BEFORE the first block - at the corners of the outline, then along its edges,
        each with its whole courtyard on the board (pcbx.place.holes: there the rule for 'a mounting-hole part' and for
        its place stands). From then on they stand like any placed part: a block takes up only what has no place, and
        nothing is placed or laid inside their courtyards and clearances. A board without such a part: nothing is said,
        nothing is moved. No footprint is added."""
        from . import holes
        self.mounting_holes = holes.first(self.model, self.options.margin_mm, self.say)

    def _tie_thermal(self) -> None:
        """Say which pads the thermal reliefs of the model (pcbx.place.thermal, where a starved one is an error) do
        not judge: the pads a rule distance ties to a pad of their own net. The plan has told the model which
        (pcbx.place.candidates.Plan.tied_pads); `Thermal.tie` says why."""
        thermal = getattr(self.model, "thermal", None)
        if thermal is None:
            return
        tied = thermal.tied
        if tied:
            self.say(f"thermal reliefs: {len(tied)} pads that a rule distance ties to a pad of their own net (a capacitor's "
                     f"supply pad and the pin it stands at ...) are joined by a track of their own and not judged; every "
                     f"other pad a pour joins by a thermal relief keeps the spokes the project asks for")

    def _floorplan(self) -> None:
        """Keep a place for the LARGE anchors before the first block is placed (courtyard of `floorplan_min_mm2`
        or more) and for the SENSITIVE ones (an IMU that noisy copper has to keep 3.0 mm away from, HR-SI-05:
        standing there, it keeps the converters of the earlier blocks off): they are put on the board in the
        order of the blocks, each where it has the room for its block, and stand there as obstacles until their
        block's turn comes - then the anchor is lifted and
        placed for good, with what stands by then. Without this a large IC of a late block finds the board built
        over by the small parts of the early ones (H743: the 28-pin OSD chip of the sixth block had no legal
        place left on either side). Small anchors are not kept a place: measured on the H743, a place kept for
        every anchor left 11 parts over a limit (35 of 46 decoupling capacitors within 1.0 mm) where the board
        without a floor plan had 2 (42 of 46) - a small IC is better placed when its turn comes.
        The parts of a block are still placed, routed and locked block by block (HR-METHOD-01): a kept place is
        a floor plan, no placement."""
        plan, model, options = self.plan, self.model, self.options
        kept = []
        for block_id in plan.blocks["order"]:
            if self.hurried:                             # the time limit is near: the blocks themselves come first
                self.say("floor plan: no more places are kept - the time limit is near")
                break
            anchor = plan.block[block_id]["anchor"]
            if anchor not in model.parts or model.parts[anchor].fixed or plan.is_placed(anchor):
                continue
            if model.parts[anchor].area < options.floorplan_min_mm2 and anchor not in getattr(plan, "sensitive", ()):
                continue                                 # small, and no part that noisy copper must keep away from
            places = self._anchor_places(block_id)
            if places and self._put(anchor, places[0], options.margin_mm):
                self.reserved[anchor] = places[0]
                box_of_block = self._room_box(block_id, places[0])
                if box_of_block is not None:
                    self.claims[anchor] = box_of_block
                kept.append(anchor)
            else:
                self.say(f"floor plan: no place can be kept for {anchor} ({block_id})")
        if kept:
            self.say(f"floor plan: a place is kept for {len(kept)} anchors ({', '.join(kept[:12])}"
                     + (" ..." if len(kept) > 12 else "") + ")")

    # ------------------------------------------------------------------ one block
    def _block(self, block_id: str) -> BlockRecord:
        begun = time.perf_counter()
        plan, model = self.plan, self.model
        block = plan.block[block_id]
        if self.before_block is not None:
            self.before_block(block, self)
        kept: Optional[Place] = None
        if block["anchor"] in self.reserved:              # its turn has come: the anchor is placed for good now
            anchor = block["anchor"]
            kept = self.reserved.pop(anchor)
            self.kept_of[anchor] = kept                   # (A-010: where it stood while the earlier blocks were laid)
            model.move(anchor, *self.origin[anchor], check=False)
            self.claims.pop(anchor, None)
        todo = [ref for ref in plan.order(block_id)
                if ref in model.parts and not model.parts[ref].fixed and not plan.is_placed(ref)]
        record = BlockRecord(id=block_id, anchor=block["anchor"], kind=str(block.get("kind") or ""),
                             parts=len(block["parts"]), to_place=len(todo))
        if not todo:
            record.routed = self._route(block, record)
            record.regions = self._regions(block, self.before)
            record.seconds = time.perf_counter() - begun
            self.say(f"{block_id}: nothing to place" + ("" if record.routed is None else f", routed: {record.routed}"))
            return record
        ways = _Ways(self, block_id, todo, kept)
        mark = model.mark()
        attempts: List[Attempt] = []
        way = ways.first()
        while True:
            attempt = self._attempt(block, todo, way, len(attempts) + 1)
            attempts.append(attempt)
            if attempt.fine or self.hurried:
                break
            way = ways.after(attempts) if self.next_way is None else self.next_way(block, attempts, ways)
            if way is None:
                break
            self.say(f"{block_id}: try {attempt.number} is taken back ({attempt.why}); placed again {way.text}")
            model.take_back(mark)
        best = min(attempts, key=lambda entry: entry.key())
        if best is not attempts[-1]:
            self.say(f"{block_id}: try {attempts[-1].number} is taken back ({attempts[-1].why}); "
                     f"try {best.number} stands")
            model.take_back(mark)
            for ref, pose in best.poses.items():
                if pose != model.parts[ref].pose:
                    model.move(ref, *pose, check=False)
            if self.after_anchor is not None:             # the anchor stands where that try had it
                self.after_anchor(block, self)
            if self.route_block is not None:              # the copper of that try went with it: route it again
                best.routed = self._route(block, best)
        record.attempts, record.kept, record.routed, record.route = attempts, best.number, best.routed, best.route
        if best.measure is not None:
            self.before, self.before_of = best.measure, block_id
        record.regions = self._regions(block, best.measure)
        for attempt in attempts:
            if attempt.measure is not None and attempt.measure is not self.before:
                attempt.measure.fields = None
        record.seconds = time.perf_counter() - begun
        placed = sum(1 for part in best.parts if part.placed)
        numbers = "" if best.measure is None else \
            f"; {best.measure.via_sites:.0f} via sites left, {len(best.measure.without)} pads that need one without"
        self.say(f"{block_id}: {placed} of {len(todo)} parts placed in {len(attempts)} "
                 f"{'try' if len(attempts) == 1 else 'tries'}" + (f" - {best.why}" if best.why else "") + numbers
                 + f" ({record.seconds:.1f} s)")
        limit = self.time_limit_s
        if best.hurried:
            near = (f"{best.hurried_at:.0f} s of the {limit:.0f} s had passed (from "
                    f"{self.options.hurry_share * limit:.0f} s on parts are only placed)") if limit else "the time limit was near"
            self.say(f"{block_id}: PLACED IN A HURRY - {near}: one by one, without sets, repairs or a second try - not an "
                     f"accepted block" + ("" if best.unmeasured or best.measure is None else "; the via sites after it are measured"))
        if best.unmeasured:
            share = self.options.measure_share
            near = (f"from {share * limit:.0f} s of the {limit:.0f} s on not even the measure is made"
                    if limit and share is not None else "the time limit was too near")
            self.say(f"{block_id}: PLACED WITHOUT ITS MEASURE - {near}: the via sites left and the pads without one are "
                     f"not known after this block - it is never locked")
        return record

    def _attempt(self, block: dict, todo: Sequence[str], way: Way, number: int) -> Attempt:
        begun = time.perf_counter()
        model, options = self.model, self.options
        attempt = Attempt(number=number, way=way.text, margin=way.margin, anchor_place=way.anchor_place,
                          crystal_first=way.crystal_first)
        anchor = block["anchor"]
        how: Dict[str, str] = {}
        if anchor in todo:
            how[anchor] = self._anchor(block, way)
        if self.after_anchor is not None:             # the anchor stands, no other part of the block does
            self.after_anchor(block, self)
        self._stages([ref for ref in todo if ref != anchor], way.margin, how,
                     CRYSTAL_FIRST if way.crystal_first else CAPACITORS_FIRST, anchor)
        if options.repair and not self.hurried:
            self._repair(block, todo, way.margin, how)
        attempt.parts = [self._record(ref, how.get(ref, "")) for ref in todo]
        attempt.poses = {ref: model.parts[ref].pose for ref in todo}
        attempt.unplaced = [part.ref for part in attempt.parts if not part.placed]
        attempt.rejects = [part.ref for part in attempt.parts if part.placed and part.reject]
        attempt.over = [part.ref for part in attempt.parts if part.faulty]
        attempt.open_pins = self._open_pins(block)
        attempt.cramped = [part.ref for part in attempt.parts
                           if (not part.placed or part.faulty or part.how in ("near the anchor", "anywhere"))
                           and self._hemmed_in(part.ref, todo)]
        if self.hurried:                             # the time only grows: asked once, when the parts of the try stand
            attempt.hurried, attempt.hurried_at = True, self.elapsed
        if options.measure and not self.at_the_limit:    # a block placed in a hurry keeps its measure (B-504R)
            attempt.measure = self._measure()
            attempt.starved = self._starved(attempt.measure, todo)
        elif options.measure:
            attempt.unmeasured = True
        attempt.routed = self._route(block, attempt)
        attempt.seconds = time.perf_counter() - begun
        return attempt

    def _anchor(self, block: dict, way: Way) -> str:
        """Place the anchor of a block in a try -> how ('' = it has no place). v1: at the way's place, else as one
        part is placed (`_one`). v2 (task A-010, behind V2-PLACE-NO-MEMORY-STOP; the module text says why): an anchor
        the floor plan kept a place for, that ends these steps without a place, goes back to that place at the
        distances of the rules (margin 0) - tested by the model like every place; and where the model refuses it
        even so, it goes back all the same, with the reasons said (the board is what it was while it stood there:
        AN ANCHOR THAT HAD A PLACE IS NEVER LEFT OFF THE BOARD). The search of one part is made once a block: a
        later try of the same block starts from the board the first one started from (the try before it was taken
        back), so the search would end as it did."""
        anchor, options = block["anchor"], self.options
        if self._put(anchor, way.anchor_place, options.margin_mm):
            return "anchor"
        kept = self.kept_of.get(anchor) if improve.on(BACK_SWITCH) else None
        found = "" if kept is not None and anchor in self._searched else self._one(anchor, options.margin_mm)
        if found or kept is None:
            return found
        first = anchor not in self._searched
        self._searched.add(anchor)
        if self._put(anchor, kept, 0.0):
            if first:
                self.came_back.append(anchor)
                self.say(f"{block['id']}: {anchor} finds no place at its turn - it goes back to the place the floor plan "
                         f"kept for it ({kept[0]:.2f}, {kept[1]:.2f}), where the earlier blocks were laid round it: the "
                         f"distances of the rules hold there, the placement's own margin of {options.margin_mm:.2f} mm is "
                         f"not asked of a place it already had")
            return BACK
        # the model refuses that place even at the distances of the rules. Nothing was placed and nothing laid since
        # the anchor was lifted: the board is what it was while the anchor stood there - so it stands there again, the
        # reasons are said and kept with the outcome, and KiCad's DRC judges the board as it judges every board
        why = self.model.legal(anchor, *kept, margin=0.0).text(3)
        self.model.move(anchor, *kept, check=False)
        if first:
            self.came_back.append(anchor)
            self.back_refused.append({"ref": anchor, "why": why})
            self.say(f"{block['id']}: {anchor} finds no place at its turn - it goes back to the place the floor plan kept "
                     f"for it ({kept[0]:.2f}, {kept[1]:.2f}) ALTHOUGH THE MODEL REFUSES IT THERE ({why}): it stood there "
                     f"while everything round it was placed and laid, nothing has changed since it was lifted, and a part "
                     f"left off the board is the worse result - KiCad's DRC is the judge of what stands there")
        return BACK

    def _route(self, block: dict, holder=None) -> Optional[bool]:
        """Call the router that was plugged in: route_block(block) - or route_block(block, loop) when it takes
        two arguments. True / a dict with "ok": the block is routed where it stands. What a dict says besides is
        kept with `holder` (the try, or the record of a block that had nothing to place): `route`, and on a try
        `open_connections` and `retry`. `in_a_hurry` says whether this try was placed in a hurry (D-208),
        `not_measured` whether it has no measure although the loop measures (B-504R)."""
        self.in_a_hurry = bool(getattr(holder, "hurried", False))
        self.not_measured = bool(getattr(holder, "unmeasured", False))
        if self.route_block is None:
            return None
        if self._route_takes_loop is None:
            import inspect
            try:
                wanted = [entry for entry in inspect.signature(self.route_block).parameters.values()
                          if entry.kind in (entry.POSITIONAL_ONLY, entry.POSITIONAL_OR_KEYWORD, entry.VAR_POSITIONAL)]
                self._route_takes_loop = len(wanted) >= 2 or any(entry.kind == entry.VAR_POSITIONAL for entry in wanted)
            except (TypeError, ValueError):
                self._route_takes_loop = False
        result = self.route_block(block, self) if self._route_takes_loop else self.route_block(block)
        if not isinstance(result, dict):
            return bool(result)
        if holder is not None:
            holder.route = {key: value for key, value in result.items()
                            if isinstance(value, (str, int, float, bool, list, dict, type(None)))}
            if isinstance(holder, Attempt):
                holder.open_connections = int(result.get("open") or 0)
                holder.retry = bool(result.get("retry", True))
        return bool(result.get("ok"))

    def _record(self, ref: str, how: str) -> PartRecord:
        plan = self.plan
        if not plan.is_placed(ref):
            return PartRecord(ref, plan.kind(ref), "", None)
        scores = score_module.here(plan, ref)
        over = float(scores.over[0])
        return PartRecord(ref, plan.kind(ref), how, self.model.parts[ref].pose, over=over,
                          reject=bool(scores.reject[0]), measured=scores.measured(0),
                          spare=over > 1e-6 and plan.is_spare(ref))

    def _over(self, ref: str) -> float:
        """Cost of a part over its limits where it stands; infinite without a place or on a place that breaks a
        hard rule."""
        if not self.plan.is_placed(ref):
            return math.inf
        scores = score_module.here(self.plan, ref)
        return math.inf if bool(scores.reject[0]) else float(scores.over[0])

    # ------------------------------------------------------------------ one part
    def _put(self, ref: str, place: Optional[Place], margin: float) -> bool:
        """Move a part to a place; the model tests the place once more. False: it refused (or no place given)."""
        if place is None:
            return False
        try:
            self.model.move(ref, *place, margin=margin)
        except PlaceError:
            return False
        return True

    def _one(self, ref: str, margin: float, side: Optional[str] = None) -> str:
        """Place one part on its best place: round what it belongs to, else near the anchor of its block, else
        anywhere on the board. `side`: the side it takes when it keeps every limit there (a large part stays on
        the side of its anchor - an inductor under its converter on the other side would put the switch node
        through vias). -> how it was placed ('' = no legal place at all)."""
        plan, options = self.plan, self.options
        ruled = bool(plan.targets(ref) or plan.loops(ref))       # only a rule distance needs the 0.05 mm grid
        if side is not None and len(candidates.sides_of(plan, ref)) > 1:
            found = candidates.around(plan, ref, step=options.step_mm, margin=margin, fine=ruled, sides=(side,))
            picks = found.distinct(1) if len(found) else []
            if picks and float(found.scores.over[picks[0]]) <= 1e-9 and self._put(ref, found.place(picks[0]), margin):
                return "one"
        searches = (
            ("one", lambda: candidates.around(plan, ref, step=options.step_mm, margin=margin, fine=ruled)),
            ("near the anchor", lambda: self._near_the_anchor(ref, margin)),
            ("anywhere", lambda: self._anywhere(ref, margin)),
        )
        second_best: Optional[Place] = None
        for how, search in searches:
            found = search()
            if found is None or not len(found):
                continue
            picks = found.distinct(1)
            if picks:
                if self._put(ref, found.place(picks[0]), margin):
                    return how
            elif second_best is None:
                picks = found.distinct(1, allow_reject=True)
                if picks:
                    second_best = found.place(picks[0])
        if second_best is not None and self._put(ref, second_best, margin):
            return "breaks a hard rule"
        if margin > options.margin_mm + 1e-9:
            return self._one(ref, options.margin_mm)
        return ""

    def _near_the_anchor(self, ref: str, margin: float) -> Optional[Candidates]:
        """The places round the anchor of the part's block (`wide_mm` round it), for a part that found none round
        what it belongs to - or belongs to nothing that has a place."""
        plan, model, options = self.plan, self.model, self.options
        if model.outline is None:
            return None
        block = plan.block.get(plan.block_of.get(ref, ""))
        anchor = block["anchor"] if block is not None else None
        if anchor is None or anchor == ref or anchor not in model.parts or not plan.is_placed(anchor):
            return None
        x0, y0, x1, y1 = self._extent(anchor)
        grow = options.wide_mm
        ox0, oy0, ox1, oy1 = candidates.search_box(model, ref)        # the outline's box, or the box of the part's area (v2)
        windows = [(max(x0 - grow, ox0), max(y0 - grow, oy0), min(x1 + grow, ox1), min(y1 + grow, oy1))]
        return candidates.around(plan, ref, step=2.0 * options.step_mm, margin=margin, windows=windows, fine=False,
                                 grow=())

    def _anywhere(self, ref: str, margin: float) -> Optional[Candidates]:
        """The last resort: every place of the board, on a grid that gets finer until a place is legal (1 mm,
        0.5 mm, 0.25 mm). A grid of more than `anywhere_points` places, or of more than `anywhere_work` places x
        pads of the part, is not tried; where the 1 mm grid itself is too large (a large board, a large IC) the
        first wider grid that is not (2, 4, 8 ... mm) is tried instead. When the time limit is near a grid has
        `hurry_points` places at most."""
        plan, model, options = self.plan, self.model, self.options
        if model.outline is None:
            return None
        bounds = candidates.search_box(model, ref)        # the outline's box, or the box of the part's area (v2, A-102)
        area = (bounds[2] - bounds[0]) * (bounds[3] - bounds[1])
        pads = max(len(model.parts[ref].fp.pads), 1)
        points_max = min(options.anywhere_points, options.hurry_points) if self.hurried else options.anywhere_points

        def fits(step: float) -> bool:
            points = area / (step * step)
            return points <= points_max and points * pads <= options.anywhere_work

        steps: Tuple[float, ...] = (1.0, 0.5, 0.25)
        if not fits(1.0):
            wide = 2.0
            while not fits(wide) and wide < 64.0:
                wide *= 2.0
            steps = (wide,)
        for step in steps:
            if not fits(step):
                break
            xs, ys = candidates._grid([bounds], step)
            found = candidates.at(plan, ref, xs, ys, candidates.ROTATIONS, candidates.sides_of(plan, ref), margin,
                                  [bounds], with_room=False)
            if len(found):
                return found
        return None

    def _extent(self, ref: str) -> Tuple[float, float, float, float]:
        """Bounds of a part where it stands: its courtyards, else its pads."""
        part = self.model.parts[ref]
        shapes = list(self.model.courts_now(part).values()) or [pad.polygon() for pad in part.fp.pads]
        shapes = [shape for shape in shapes if shape is not None and not shape.is_empty]
        if not shapes:
            return (part.fp.x, part.fp.y, part.fp.x, part.fp.y)
        return tuple(unary_union(shapes).bounds)

    # ------------------------------------------------------------------ the parts of a block, stage by stage
    def _stages(self, refs: Sequence[str], margin: float, how: Dict[str, str], order: Sequence[str],
                anchor: str = "") -> None:
        kinds = {ref: self.plan.kind(ref) for ref in refs}
        staged: set = set()
        home = self.model.parts[anchor].fp.side if anchor in self.model.parts and self.plan.is_placed(anchor) else None
        for name in order:
            stage_kinds, as_set = STAGE[name]
            members = [ref for ref in refs if (kinds[ref] in stage_kinds if stage_kinds else ref not in staged)]
            staged.update(members)
            if not members:
                continue
            if as_set and len(members) > 1 and self.options.sets and not self.hurried:
                self._set(members, margin, how)
                continue
            waiting = list(members)
            while waiting:
                # a part is placed when something it connects to stands (a LED after its resistor or before it,
                # whichever of the two leads to a part that has a place): else it would be placed blind
                ready = next((ref for ref in waiting if self.plan.targets(ref) or self.plan.links(ref)), waiting[0])
                waiting.remove(ready)
                how[ready] = self._one(ready, margin, side=home if name in ("large", "crystal") else None)

    # ------------------------------------------------------------------ a set: its places are chosen together
    def _alike(self, ref: str) -> tuple:
        """What makes two members of a set interchangeable: kind, footprint geometry, nets and rules."""
        plan, model = self.plan, self.model
        shape = model.shape(ref, 0.0, model.parts[ref].fp.side)
        pads = tuple(sorted((pad.number, pad.net, tuple(round(value, 3) for value in pad.bounds or ()))
                            for pad in shape.pads))
        rules = tuple((target.kind, target.other, tuple(target.other_pads), target.net,
                       tuple((other, tuple(numbers)) for other, numbers in target.also))
                      for target in plan.targets(ref))
        return (plan.kind(ref), shape.side, tuple(round(value, 3) for value in shape.bounds), pads, rules)

    def _pools(self, members: Sequence[str], margin: float) -> List[Pool]:
        plan, options = self.plan, self.options
        groups: Dict[tuple, List[str]] = {}
        for ref in members:
            groups.setdefault(self._alike(ref), []).append(ref)
        pools = []
        for refs in groups.values():
            found = candidates.around(plan, refs[0], step=options.step_mm, margin=margin, with_room=False)
            count = len(found)
            rank = np.empty(count, dtype=np.int64)
            rank[found.order] = np.arange(count)
            usable = ~found.scores.reject if count else np.zeros(0, dtype=bool)
            names, gaps, limit = self._pins(refs[0], found, len(refs))
            covers = ((gaps <= limit + 1e-9) & usable[None, :]) if gaps is not None else np.zeros((0, count), dtype=bool)
            within = (usable & (found.scores.over <= 1e-9)) if count else np.zeros(0, dtype=bool)
            if len(names):
                within = within | covers.any(axis=0)
            pools.append(Pool(refs=list(refs), found=found, alive=usable.copy(), within=within, rank=rank, pins=names,
                              covers=covers, reach=self._radius(refs[0])))
        return pools

    def _set(self, members: Sequence[str], margin: float, how: Dict[str, str]) -> None:
        """Place the members of a set: always the need that has the fewest places left - a supply pin without a
        capacitor, a member that has to keep a limit of its own -, and for it the place that leaves the other
        needs their places (each of a few places is tried in the model and the places of the others are tested
        again); members no need is left for are placed on their own afterwards."""
        pools = self._pools(members, margin)
        pin_of: Dict[str, List[Tuple[int, int]]] = {}              # pin -> [(pool, row of its covers)]
        for number, pool in enumerate(pools):
            for row, name in enumerate(pool.pins):
                pin_of.setdefault(name, []).append((number, row))
        open_pins = set(pin_of)
        lost: List[str] = []
        steps = trials_made = 0

        def places_of(pin: str, alive: Sequence[Optional[np.ndarray]]) -> int:
            return sum(int((alive[number] & pools[number].covers[row]).sum()) for number, row in pin_of[pin]
                       if alive[number] is not None)

        while True:
            alive_now = [pool.alive if pool.refs else None for pool in pools]
            needs = []                                             # (places left, pins before members, name, pool)
            for pin in sorted(open_pins):
                count = places_of(pin, alive_now)
                if count:
                    needs.append((count, 0, pin, -1))
                else:
                    lost.append(pin)
                    open_pins.discard(pin)
            for number, pool in enumerate(pools):
                if pool.refs and not pool.pins:
                    count = int((pool.alive & pool.within).sum())
                    if count:
                        needs.append((count, 1, pool.refs[0], number))
                    else:
                        pool.refs = []                             # no place within its limits: on its own, afterwards
            if not needs:
                break
            _count, _kind, name, pool_number = min(needs)
            if self.options.verbose:
                self.say("      needs " + ", ".join(f"{entry[2]}:{entry[0]}" for entry in sorted(needs)))
            best = None
            for number, index in self._trials(pools, pin_of, name, pool_number, open_pins):
                key, alive_after = self._look_ahead(pools, pin_of, number, index, open_pins, margin, places_of)
                trials_made += 1
                if best is None or key < best[0]:
                    best = (key, number, index, alive_after)
            if best is None:
                break
            _key, number, index, alive_after = best
            pool = pools[number]
            ref = pool.refs.pop(0)
            steps += 1
            if not self._put(ref, pool.found.place(index), margin):
                pool.alive[index] = False                           # the model refuses it after all: not a place
                pool.refs.insert(0, ref)
                continue
            how[ref] = "set"
            if self.options.verbose:
                self.say(f"      {name}: {ref} at {pool.found.place(index)} key {_key[:4]}")
            for other, alive in zip(pools, alive_after):
                if alive is not None:
                    other.alive = alive
            open_pins -= {pin for row, pin in enumerate(pool.pins) if pool.covers[row, index]}
        for ref in members:
            if ref not in how or not self.plan.is_placed(ref):
                how[ref] = self._one(ref, margin)
        self.set_searches.append({"members": len(members), "pools": len(pools), "pins": len(pin_of),
                                  "pins_without_a_place": sorted(lost), "steps": steps, "trials": trials_made,
                                  "alone": [ref for ref in members if how.get(ref) != "set"]})

    def _trials(self, pools: Sequence[Pool], pin_of: Dict[str, List[Tuple[int, int]]], name: str, pool_number: int,
                open_pins: set) -> List[Tuple[int, int]]:
        """The places that are tried for a need: [(pool, candidate)] - the best of every rotation, then the best
        ones at all, then the ones that serve the most open pins; two places nearer than `apart_mm` count once."""
        options = self.options
        entries = []                                    # (rank, pool, candidate, open pins it serves)
        if pool_number >= 0:
            pool = pools[pool_number]
            entries = [(int(pool.rank[index]), pool_number, int(index), 0)
                       for index in np.flatnonzero(pool.alive & pool.within)]
        else:
            for number, row in pin_of[name]:
                pool = pools[number]
                if not pool.refs:
                    continue
                rows = [other for other, pin in enumerate(pool.pins) if pin in open_pins]
                for index in np.flatnonzero(pool.alive & pool.covers[row]):
                    entries.append((int(pool.rank[index]), number, int(index), int(pool.covers[rows, index].sum())))
        entries.sort()
        taken: List[Tuple[int, int]] = []

        def add(wanted: Sequence[tuple], count: int) -> None:
            added = 0
            for _rank, number, index, _serves in wanted:
                if added >= count:
                    break
                found = pools[number].found
                same = any(other_number == number and found.sides[other] == found.sides[index]
                           and found.rots[other] == found.rots[index]
                           and math.hypot(found.xs[other] - found.xs[index], found.ys[other] - found.ys[index]) < options.apart_mm
                           for other_number, other in taken)
                if not same:
                    taken.append((number, index))
                    added += 1

        seen_poses = set()
        firsts = []
        for entry in entries:
            found = pools[entry[1]].found
            pose = (entry[1], float(found.rots[entry[2]]), str(found.sides[entry[2]]))
            if pose not in seen_poses:
                seen_poses.add(pose)
                firsts.append(entry)
        add(firsts[:options.set_trials], options.set_trials)
        add(entries, max(options.set_trials - len(taken), 1))
        add(sorted(entries, key=lambda entry: (-entry[3], entry[0])), 1)
        return taken

    def _look_ahead(self, pools: Sequence[Pool], pin_of: Dict[str, List[Tuple[int, int]]], pool_number: int, index: int,
                    open_pins: set, margin: float, places_of: Callable) -> Tuple[tuple, List[Optional[np.ndarray]]]:
        """What a place costs the other needs: the member is put there in the model, the places of the others
        near it are tested again, the member is taken back. -> (key - smaller is better -, the places of every
        pool that are still legal with the member there)."""
        model = self.model
        pool = pools[pool_number]
        x, y, rot, side = pool.found.place(index)
        slack = model.clearance_max + model.courtyard_clearance + margin + 0.1
        mark = model.mark()
        model.move(pool.refs[0], x, y, rot, side, check=False)
        alive_after: List[Optional[np.ndarray]] = []
        for number, other in enumerate(pools):
            left = len(other.refs) - (1 if number == pool_number else 0)
            if left <= 0:
                alive_after.append(None)
                continue
            alive = other.alive.copy()
            if number == pool_number:
                alive[index] = False
            found = other.found
            # only the places that can meet a need are kept up to date (within a limit, serving a pin)
            near = np.flatnonzero(alive & other.within
                                  & (np.hypot(found.xs - x, found.ys - y) <= pool.reach + other.reach + slack))
            if near.size:
                tester = other.refs[1] if number == pool_number else other.refs[0]
                places = [found.place(int(entry)) for entry in near]
                alive[near] = self._legal_places(tester, places, margin)
            alive_after.append(alive)
        model.take_back(mark)
        served = {pin for row, pin in enumerate(pool.pins) if pool.covers[row, index]}
        still_open = open_pins - served
        counts = [places_of(pin, alive_after) for pin in sorted(still_open)]
        fewest = min([count for count in counts if count] or [99])
        unserved = 0
        for number, other in enumerate(pools):
            if alive_after[number] is None or other.pins:
                continue
            count = int((alive_after[number] & other.within).sum())
            if count == 0:                              # members that have to keep a limit of their own and cannot
                unserved += len(other.refs) - (1 if number == pool_number else 0)
            else:
                fewest = min(fewest, count)
        left = [len(other.refs) - (1 if number == pool_number else 0) if alive_after[number] is not None else 0
                for number, other in enumerate(pools)]
        unserved += self._pins_left_open(pools, alive_after, left, still_open)
        key = (unserved, 0 if pool.within[index] else 1, -min(fewest, 3), int(pool.rank[index]), pool_number, index)
        return key, alive_after

    @staticmethod
    def _pins_left_open(pools: Sequence[Pool], alive: Sequence[Optional[np.ndarray]], left: Sequence[int],
                        still_open: set) -> int:
        """How many of the open pins will stay without a capacitor, at best: per group of pools that share pins,
        the pins that the capacitors still to place cannot reach - each capacitor takes the place that serves most
        of the pins that are still open (places are counted as if they did not get in each other's way)."""
        group_of = list(range(len(pools)))               # pools that share a pin are one group

        def find(number: int) -> int:
            while group_of[number] != number:
                number = group_of[number]
            return number

        owner: Dict[str, int] = {}
        for number, pool in enumerate(pools):
            for pin in pool.pins:
                if pin in owner:
                    group_of[find(number)] = find(owner[pin])
                else:
                    owner[pin] = number
        total = 0
        for group in sorted({find(number) for number, pool in enumerate(pools) if pool.pins}):
            members = [number for number, pool in enumerate(pools) if pool.pins and find(number) == group]
            pins = sorted({pin for number in members for pin in pools[number].pins if pin in still_open})
            if not pins:
                continue
            if len(pins) > 60:                           # more pins than a 64-bit pattern holds: one capacitor a pin
                total += max(0, len(pins) - sum(left[number] for number in members if alive[number] is not None))
                continue
            bit = {pin: 1 << position for position, pin in enumerate(pins)}
            patterns = set()
            capacitors = 0
            for number in members:
                if alive[number] is None or left[number] <= 0:
                    continue
                capacitors += left[number]
                pool = pools[number]
                weights = np.array([bit.get(pin, 0) for pin in pool.pins], dtype=np.int64)
                codes = (pool.covers[:, alive[number]].astype(np.int64) * weights[:, None]).sum(axis=0)
                patterns.update(int(code) for code in np.unique(codes) if code)
            covered = 0
            for _ in range(capacitors):
                gain = max(patterns, key=lambda code: (bin(code & ~covered).count("1"), -code), default=0)
                if not gain & ~covered:
                    break
                covered |= gain
            total += len(pins) - bin(covered).count("1")
        return total

    def _pins(self, ref: str, found: Candidates, members: int = 1) -> Tuple[List[str], Optional[np.ndarray], float]:
        """The supply pins a decoupling capacitor may serve and its gap to each of them at every candidate place:
        (pin names, gaps [pin, candidate] in mm, the limit). No pins for a part without such a rule.
        When there are more `members` than supply input pins, the other power pins of the same ICs on the rail
        are added, one per spare member (the output pin of a regulator inside the IC wants its capacitor too,
        though check E4 does not ask for it)."""
        plan, model = self.plan, self.model
        targets = [target for target in plan.targets(ref) if target.kind == "decoupling"]
        if not targets or not len(found):
            return [], None, 0.0
        target = targets[0]
        asked = [(holder, str(number)) for holder, numbers in target.everything() for number in numbers]
        spare = members - len(asked)
        if spare > 0:
            more = [(holder, number) for holder, _numbers in target.everything()
                    for number in plan.supply_pins(holder, target.net, candidates.POWER_PIN_TYPES, strict=True)
                    if (holder, number) not in asked]
            asked += more[:spare]
        names, copper = [], []
        for holder, number in asked:
            if holder not in model.parts or not plan.is_placed(holder):
                continue
            pads = [pad.polygon() for pad in model.parts[holder].fp.pads
                    if pad.number == number and pad.net == target.net and pad.copper_layers]
            pads = [pad for pad in pads if not pad.is_empty]
            if pads:
                names.append(f"{holder}.{number}")
                copper.append(unary_union(pads) if len(pads) > 1 else pads[0])
        if not names:
            return [], None, 0.0
        gaps = np.full((len(names), len(found)), np.inf)
        poses = sorted({(float(rot), str(side)) for rot, side in zip(found.rots, found.sides)})
        for rot, side in poses:
            here = (found.rots == rot) & (found.sides == side)
            own, _positions = score_module._own(model.shape(ref, rot, side), target.pads)
            if own is None:
                continue
            moved = _moved(own, found.xs[here], found.ys[here])
            for number, pin in enumerate(copper):
                gaps[number, here] = shapely.distance(moved, pin)
        return names, gaps, float(target.limit_mm)

    def _legal_places(self, ref: str, places: Sequence[Place], margin: float) -> np.ndarray:
        """Which of these places the model calls legal for a part, the board as it stands."""
        ok = np.zeros(len(places), dtype=bool)
        groups: Dict[Tuple[float, str], List[int]] = {}
        for number, (_x, _y, rot, side) in enumerate(places):
            groups.setdefault((rot, side), []).append(number)
        for (rot, side), numbers in groups.items():
            xs = np.array([places[number][0] for number in numbers])
            ys = np.array([places[number][1] for number in numbers])
            ok[numbers] = self.model.legal_many(ref, xs, ys, rot=rot, side=side, margin=margin).ok
        return ok

    def _radius(self, ref: str) -> float:
        """How far a part reaches from its own position, in any rotation."""
        x0, y0, x1, y1 = self.model.shape(ref).bounds
        return max(math.hypot(x, y) for x in (x0, x1) for y in (y0, y1))

    # ------------------------------------------------------------------ what is wrong with a block as it stands
    def _open_pins(self, block: dict) -> List[str]:
        """The supply pins of the block's ICs that have no capacitor of 1 uF or less within the limit (what check
        E4 asks), on the rails the block has such capacitors for."""
        plan, model = self.plan, self.model
        limit = plan.limits.decoupling_mm
        rails: Dict[str, List[str]] = {}
        for ref in block["parts"]:
            if ref in model.parts and plan.kind(ref) == "decoupling":
                serves = (block.get("serves") or {}).get(ref)
                if serves:
                    known = rails.setdefault(serves["net"], [])
                    known.extend(holder for holder in plan.holders(ref) if holder not in known)
        out = []
        for rail in sorted(rails):
            copper = []
            for other in plan.on_net(rail):
                if plan.part_class(other) != "capacitor" or not plan.is_placed(other):
                    continue
                farad = candidates.farads(model.parts[other].fp.value)
                if farad is not None and farad > candidates.SMALL_CAP_MAX_F:
                    continue
                copper.extend(pad.polygon() for pad in model.parts[other].fp.pads if pad.net == rail and pad.copper_layers)
            there = unary_union(copper) if copper else None
            for holder in rails[rail]:
                if holder not in model.parts or not plan.is_placed(holder):
                    continue
                for number in plan.supply_pins(holder, rail):
                    pads = [pad.polygon() for pad in model.parts[holder].fp.pads
                            if pad.number == number and pad.net == rail and pad.copper_layers]
                    if pads and (there is None or unary_union(pads).distance(there) > limit + 1e-9):
                        out.append(f"{holder}.{number}")
        return out

    def _wanted(self, ref: str):
        """Where a part wants to be: the pads its rules name, grown by the limit and the size of the part."""
        wanted = []
        for target in self.plan.targets(ref):
            shapes, _points = score_module.pads_there(self.plan, target.everything())
            if shapes is not None:
                wanted.append(unary_union(shapes).buffer(target.limit_mm + 2.0 * self._radius(ref)))
        return unary_union(wanted) if wanted else None

    def _hemmed_in(self, ref: str, todo: Sequence[str]) -> bool:
        """A faulty part whose fault another place of the ANCHOR could mend: it has no place at all, or parts
        that do not belong to this try, or the board edge, take the room where it wants to be."""
        plan, model = self.plan, self.model
        if not plan.is_placed(ref):
            return True
        there = []
        for target in plan.targets(ref):
            shapes, _points = score_module.pads_there(plan, target.everything())
            if shapes is not None:
                there.extend(shapes)
        if not there:
            return True                                  # no rule names a place: it found none round its block
        # what lies between the part and the pads it has to be near: the hull of both, a little grown
        own_courts = [court for court in model.courts_now(model.parts[ref]).values() if not court.is_empty]
        between = unary_union(there + own_courts).convex_hull.buffer(0.5)
        if model.allowed is not None and between.difference(model.allowed).area > 1e-3:
            return True                                  # the board edge
        mine = set(todo) | {ref}
        for other in sorted(plan.placed()):
            if other in mine:
                continue
            courts = [court for court in model.courts_now(model.parts[other]).values() if not court.is_empty]
            if courts and unary_union(courts).intersects(between):
                return True
        return False

    # ------------------------------------------------------------------ a place is taken back
    def _in_the_way(self, ref: str, others: Sequence[str]) -> List[str]:
        """The parts that stand where `ref` wants to be: round the pads its rules name, nearest first."""
        model = self.model
        zone = self._wanted(ref)
        if zone is None:
            return []
        found = []
        for other in others:
            courts = [court for court in model.courts_now(model.parts[other]).values() if not court.is_empty]
            if courts and unary_union(courts).intersects(zone):
                found.append((round(float(unary_union(courts).distance(zone.centroid)), 4), other))
        return [other for _distance, other in sorted(found)]

    def _repair(self, block: dict, todo: Sequence[str], margin: float, how: Dict[str, str]) -> None:
        plan, model, options = self.plan, self.model, self.options
        anchor = block["anchor"]
        for ref in todo:
            if ref == anchor or self._over(ref) <= 1e-6 or plan.is_spare(ref):
                continue
            others = [other for other in todo if other not in (ref, anchor) and plan.is_placed(other)]
            for blocker in self._in_the_way(ref, others)[:options.repair_tries]:
                mark = model.mark()
                blocker_before = self._over(blocker)
                for name in (ref, blocker):
                    if model.parts[name].pose != self.origin[name]:
                        model.move(name, *self.origin[name], check=False)
                first = self._one(ref, margin)
                second = self._one(blocker, margin)
                if first and second and self._over(ref) <= 1e-6 and self._over(blocker) <= blocker_before + 1e-6:
                    how[ref], how[blocker] = first, second
                    self.say(f"{block['id']}: the place of {blocker} was taken back for {ref} "
                             f"(it was over its limit or had no place); both keep their limits now")
                    break
                model.take_back(mark)

    # ------------------------------------------------------------------ the anchor
    def _free_board(self):
        """(x0, y0, cell, summed-area table) of the free board: inside the outline less the edge clearance, in
        no courtyard of a part that has a place (either side) and not in the room kept for a block to come."""
        model = self.model
        key = (model._parts_key(), tuple(sorted(self.claims.items())))
        if self._room is not None and self._room[0] == key:
            return self._room[1:]
        cell = 0.5
        x0, y0, x1, y1 = model.outline.bounds
        nx, ny = max(1, int(math.ceil((x1 - x0) / cell))), max(1, int(math.ceil((y1 - y0) / cell)))
        xs, ys = x0 + (np.arange(nx) + 0.5) * cell, y0 + (np.arange(ny) + 0.5) * cell
        grid_x, grid_y = np.meshgrid(xs, ys)
        free = shapely.contains_xy(model.allowed if model.allowed is not None else model.outline, grid_x, grid_y)
        room = getattr(model, "area_room", None)        # v2 (A-102): the parts to place are kept in one area -
        if room is not None:                             # only what lies inside it is room for a block
            free &= shapely.contains_xy(room, grid_x, grid_y)
        placed = self.plan.placed()
        for ref, part in model.parts.items():
            if ref not in placed:
                continue
            for court in model.courts_now(part).values():
                if court.is_empty:
                    continue
                bx0, by0, bx1, by1 = court.bounds
                ix0, ix1 = max(int((bx0 - x0) // cell), 0), min(int((bx1 - x0) // cell) + 1, nx)
                iy0, iy1 = max(int((by0 - y0) // cell), 0), min(int((by1 - y0) // cell) + 1, ny)
                if ix1 > ix0 and iy1 > iy0:
                    free[iy0:iy1, ix0:ix1] &= ~shapely.contains_xy(court, grid_x[iy0:iy1, ix0:ix1], grid_y[iy0:iy1, ix0:ix1])
        for bx0, by0, bx1, by1 in self.claims.values():
            ix0, ix1 = max(int((bx0 - x0) // cell), 0), min(int((bx1 - x0) // cell) + 1, nx)
            iy0, iy1 = max(int((by0 - y0) // cell), 0), min(int((by1 - y0) // cell) + 1, ny)
            if ix1 > ix0 and iy1 > iy0:
                free[iy0:iy1, ix0:ix1] = False
        # where the project counts a part on a silkscreen drawing of the BOARD as an error, the box of such a drawing
        # is no room for a block (Model.silk_drawings; public_rp2040_minimal: the controller was put beside the label
        # 'Outer Row GND' and one of its capacitors found no place within its limit - CASE-054)
        for drawing in getattr(model, "silk_drawings", None) or []:
            bx0, by0, bx1, by1 = drawing["shape"].bounds
            ix0, ix1 = max(int((bx0 - x0) // cell), 0), min(int((bx1 - x0) // cell) + 1, nx)
            iy0, iy1 = max(int((by0 - y0) // cell), 0), min(int((by1 - y0) // cell) + 1, ny)
            if ix1 > ix0 and iy1 > iy0:
                free[iy0:iy1, ix0:ix1] = False
        table = np.zeros((ny + 1, nx + 1))
        table[1:, 1:] = np.cumsum(np.cumsum(free, axis=0), axis=1)
        self._room = (key, x0, y0, cell, table)
        return self._room[1:]

    def _room_need(self, block_id: str) -> float:
        """The free board asked round the anchor of a block: `block_room` x the courtyards of its parts to place."""
        plan, model = self.plan, self.model
        block = plan.block[block_id]
        return self.options.block_room * sum(model.parts[ref].area for ref in block["parts"]
                                             if ref != block["anchor"] and ref in model.parts
                                             and not model.parts[ref].fixed and not plan.is_placed(ref))

    def _room_box(self, block_id: str, place: Place) -> Optional[Tuple[float, float, float, float]]:
        """The box round an anchor at a place that holds the room of its block (the anchor's courtyard grown)."""
        model = self.model
        need = self._room_need(block_id)
        if need <= 0:
            return None
        shape = model.shape(self.plan.block[block_id]["anchor"], place[2], place[3])
        courts = [court for court in shape.courts_full.values() if not court.is_empty]
        bx0, by0, bx1, by1 = unary_union(courts).bounds if courts else shape.bounds
        width, height = bx1 - bx0, by1 - by0
        grow = (-(width + height) + math.sqrt((width + height) ** 2 + 4.0 * need)) / 4.0
        return (place[0] + bx0 - grow, place[1] + by0 - grow, place[0] + bx1 + grow, place[1] + by1 + grow)

    def _lack_of_room(self, block_id: str, found: Candidates) -> np.ndarray:
        """Per place of the anchor: how much free board is missing round it for the parts of its block, as a
        share of what is asked (0 = enough)."""
        plan, model, options = self.plan, self.model, self.options
        block = plan.block[block_id]
        anchor = block["anchor"]
        need = self._room_need(block_id)
        lack = np.zeros(len(found))
        if need <= 0 or model.outline is None:
            return lack
        x0, y0, cell, table = self._free_board()
        ny, nx = table.shape[0] - 1, table.shape[1] - 1
        for rot, side in sorted({(float(rot), str(side)) for rot, side in zip(found.rots, found.sides)}):
            here = (found.rots == rot) & (found.sides == side)
            shape = model.shape(anchor, rot, side)
            courts = [court for court in shape.courts_full.values() if not court.is_empty]
            bx0, by0, bx1, by1 = unary_union(courts).bounds if courts else shape.bounds
            width, height = bx1 - bx0, by1 - by0
            grow = (-(width + height) + math.sqrt((width + height) ** 2 + 4.0 * need)) / 4.0
            asked = width * height + need
            xs, ys = found.xs[here], found.ys[here]
            ix0 = np.clip(np.floor((xs + bx0 - grow - x0) / cell).astype(np.int64), 0, nx)
            ix1 = np.clip(np.ceil((xs + bx1 + grow - x0) / cell).astype(np.int64), 0, nx)
            iy0 = np.clip(np.floor((ys + by0 - grow - y0) / cell).astype(np.int64), 0, ny)
            iy1 = np.clip(np.ceil((ys + by1 + grow - y0) / cell).astype(np.int64), 0, ny)
            free = (table[iy1, ix1] - table[iy0, ix1] - table[iy1, ix0] + table[iy0, ix0]) * cell * cell
            lack[here] = np.maximum(asked - free, 0.0) / asked
        return lack

    def _anchor_places(self, block_id: str) -> List[Place]:
        """The places an anchor is tried at, best first: enough room for its block, then the tiers of the score.
        Where the whole-board search had to take a wider grid than asked (candidates.ANCHOR_WORK_MAX), the asked
        grid is searched round the places it leads to and they are chosen again. Finer grids (and the other
        side) are the last resort of an anchor that finds no place: bounded by `anywhere_work` like every last
        resort."""
        plan, options = self.plan, self.options
        step = options.anchor_step_mm
        found = candidates.anchor_places(plan, block_id, step=step, margin=options.margin_mm)
        if not len(found):                                # a finer grid, when the bound of the work allows one
            finer = candidates.anchor_step(plan, block_id, step / 4.0, options.anywhere_work)
            if finer < (found.step_mm or step) - 1e-9:
                found = candidates.anchor_places(plan, block_id, step=step / 4.0, margin=options.margin_mm,
                                                 work_max=options.anywhere_work)
        if not len(found) and len(plan.sides) > 1:        # no room on the front: the anchor may go to the back
            found = candidates.anchor_places(plan, block_id, step=step / 2.0, margin=options.margin_mm,
                                             sides=plan.sides, work_max=options.anywhere_work)
        if not len(found):
            return []
        places = self._best_places(block_id, found)
        searched = found.step_mm or step
        if places and searched > step + 1e-9:
            found = candidates.anchor_closer(plan, block_id, places, step, searched, options.margin_mm, coarse=found)
            places = self._best_places(block_id, found)
        return places

    def _best_places(self, block_id: str, found: Candidates) -> List[Place]:
        """Of the legal places of an anchor the `anchor_tries` best different ones: no hard rule broken, enough
        room for its block, then the tiers of the score."""
        plan, options = self.plan, self.options
        lack = np.floor(self._lack_of_room(block_id, found) / 0.1).astype(np.int64)       # a tenth short is not short
        keys = score_module.bins(found.scores, plan.limits.tier_tolerance)
        columns = [np.arange(len(found))] + [keys[:, column] for column in range(keys.shape[1] - 1, 0, -1)]
        order = np.lexsort(tuple(columns) + (lack, keys[:, 0]))
        places: List[Place] = []
        for index in order:
            if found.scores.reject[index] and places:
                break
            place = found.place(int(index))
            if all(other[3] != place[3] or math.hypot(other[0] - place[0], other[1] - place[1]) >= options.anchor_apart_mm
                   for other in places):
                places.append(place)
            if len(places) >= options.anchor_tries:
                break
        return places

    # ------------------------------------------------------------------ via sites after a block
    def _measure(self) -> Measure:
        """pcbx.congestion of the board as it stands. The estimate is kept from one measure to the next and only what
        a change can reach is drawn again (pcbx.place.measure.Kept: the same numbers as a fresh estimate, to the last
        bit - B-504R); a measure itself keeps the via sites of its moment only."""
        begun = time.perf_counter()
        board, kept = self.model.board, self._kept
        if kept is not None and kept.same(board, self.classes, self.rules, self.layer_plan, self.options.cell_mm):
            kept.blocks = self.plan.blocks or {}
            kept.again()
        else:
            kept = self._kept = measure_module.Kept(board, self.classes, self.rules, self.layer_plan,
                                                    cell_mm=self.options.cell_mm, blocks=self.plan.blocks)
        seconds = time.perf_counter() - begun
        self.measure_seconds += seconds
        return Measure(via_sites=float(kept.via_capacity[kept.on_board].sum()),
                       without=frozenset(kept.no_via_site_sure), cost=float(kept.cost),
                       overfull=int(kept.overfull.sum()), overfull_via=int(kept.overfull_via.sum()),
                       seconds=seconds, fields=kept.sites(), may_need=len(kept.no_via_site))

    def _starved(self, after: Measure, todo: Sequence[str]) -> List[str]:
        """The pads this block starves: pads of earlier blocks that had a via site before it and have none now,
        and pads of the block itself that have none while copper of another part lies within reach of them (a
        pad that its own part alone leaves without a site - the pad under a QFN - is nobody's fault)."""
        before = self.before.without if self.before is not None else frozenset()
        own = set(todo)
        model = self.model
        reach = congestion_module.VIA_REACH_MM + model.clearance_max
        pads = model.scene().pads
        out = []
        for name in sorted(after.without - before):
            ref = name.rsplit(".", 1)[0]
            if ref not in own:
                out.append(name)
                continue
            pad = next((pad for pad in model.parts[ref].fp.pads if pad.name == name), None)
            if pad is None or pads is None or not len(pads):
                continue
            _asked, there = pads.near(np.array([Point(pad.pos)], dtype=object), reach)
            if any(pads.owner[int(index)] != ref for index in there):
                out.append(name)
        return out

    # ------------------------------------------------------------------ where the supply regions of a block would go
    def _regions(self, block: dict, measure: Optional[Measure]) -> List[dict]:
        """Per supply net of the block that has no board-wide plane on the power layer: where its region would go
        and the via sites it would close to the other nets - as a TRUNK along the shortest tree of the block's pads
        on the net (how pcbx.route.power draws a region: a corridor as wide as twice what the current needs, 1.6
        to 4 mm), and as the HULL of those pads grown by 1.5 mm for comparison. An estimate from the cells of
        pcbx.congestion; nothing is drawn."""
        layer = (self.layer_plan or {}).get("power_layer")
        if not layer or measure is None or measure.fields is None:
            return []
        from ..route import power
        width_min = float(getattr(power, "REGION_WIDTH_MIN_MM", 1.6))
        width_max = float(getattr(power, "REGION_WIDTH_MAX_MM", 4.0))
        drop = float(getattr(power, "REGION_DROP_MM", 1.5))
        plan, model, fields = self.plan, self.model, measure.fields
        nets = self.classes.get("nets") or {}
        supply = {net for net, entry in nets.items()
                  if isinstance(entry, dict) and entry.get("class") in ("power_rail", "high_current")}
        supply |= set(self.classes.get("supply_nets") or [])
        supply -= plan.ground
        planes = set(model.board.supply_planes(layer, supply))
        inside = model.outline.buffer(-(model.edge_clearance + 0.1)) if model.outline is not None else None
        centre_x = fields.x0 + (np.arange(fields.nx) + 0.5) * fields.cell
        centre_y = fields.y0 + (np.arange(fields.ny) + 0.5) * fields.cell
        grid_x, grid_y = np.meshgrid(centre_x, centre_y)
        sites = np.where(fields.on_board, fields.via_capacity, 0.0)

        def closed_by(shape) -> Tuple[float, float]:
            if inside is not None:
                shape = shape.intersection(inside)
            if shape.is_empty:
                return 0.0, 0.0
            return float(shape.area), float(sites[shapely.contains_xy(shape, grid_x, grid_y)].sum())

        out = []
        for net in sorted(supply - planes):
            points = sorted({(round(pad.pos[0], 4), round(pad.pos[1], 4))
                             for ref in block["parts"] if ref in model.parts and plan.is_placed(ref)
                             for pad in model.parts[ref].fp.pads if pad.net == net and pad.copper_layers})
            if len(points) < 2:
                continue
            need = float((((self.rules or {}).get("nets") or {}).get(net, {}).get("width_min_mm") or {}).get(layer) or 0.0)
            width = min(width_max, max(width_min, 2.0 * need))
            joined, edges = [points[0]], []                  # the shortest tree of the pads (Prim)
            waiting = points[1:]
            while waiting:
                length, start, end = min((math.hypot(a[0] - b[0], a[1] - b[1]), a, b) for a in joined for b in waiting)
                edges.append((start, end))
                joined.append(end)
                waiting.remove(end)
            trunk = shapely.MultiLineString(edges).buffer(width / 2.0, 8)
            hull = MultiPoint(points).convex_hull.buffer(drop, 8)
            trunk_area, trunk_closed = closed_by(trunk)
            hull_area, hull_closed = closed_by(hull)
            out.append({"net": net, "layer": layer, "pads": len(points), "width_mm": round(width, 2),
                        "trunk_mm2": round(trunk_area, 1), "via_sites_closed": round(trunk_closed, 1),
                        "share_of_sites_left": round(trunk_closed / measure.via_sites, 3) if measure.via_sites > 0 else None,
                        "hull_mm2": round(hull_area, 1), "hull_via_sites_closed": round(hull_closed, 1),
                        "bounds": [round(value, 2) for value in trunk.bounds]})
        return out

    # ------------------------------------------------------------------ what no block placed
    def _leftovers(self) -> None:
        """Movable parts that are still off the board when every block is done: each gets the best legal place
        there is."""
        left = [ref for ref in self.model.unplaced if not self.model.parts[ref].duplicate]
        for ref in left:
            how = self._one(ref, self.options.margin_mm)
            self.leftovers.append(self._record(ref, how))
        if left:
            placed = sum(1 for part in self.leftovers if part.placed)
            self.say(f"left over after the blocks: {len(left)} parts, {placed} of them placed now")


class _Ways:
    """The ways a block is tried, one after the other, as long as it has faults and a way has helped."""

    def __init__(self, loop: Loop, block_id: str, todo: Sequence[str], kept: Optional[Place] = None):
        self.loop = loop
        plan = loop.plan
        anchor = plan.block[block_id]["anchor"]
        self.places: List[Optional[Place]]
        if anchor not in todo:
            self.places = [None]
        elif kept is not None and loop.hurried:
            self.places = [kept]            # the time limit is near: the place the floor plan kept for the anchor
            #                                 is taken as it is - no second search of the whole board
        else:
            self.places = loop._anchor_places(block_id)
        if not self.places:
            self.places = [None]
        self.next_place = 1
        self.spreads = list(loop.options.spreads_mm)
        kinds = {plan.kind(ref) for ref in todo}
        self.other_order = "crystal" in kinds and bool(kinds & {"decoupling", "bridge_cap"})
        self.last_kind = ""

    def first(self) -> Way:
        return Way(self.places[0], self.loop.options.margin_mm, "as it comes")

    def after(self, attempts: Sequence[Attempt]) -> Optional[Way]:
        options = self.loop.options
        last = attempts[-1]
        best = min(attempts, key=lambda entry: entry.key())
        if len(attempts) >= options.attempts_max:
            return None
        helped = last is best                           # the way tried last is the best so far
        # (0) a block that could not be routed where it stands is never accepted there (HR-METHOD-07): the next
        #     place of its anchor, then more room between its parts
        if last.routed is False:
            if not last.retry:                          # the router says another place will not help, or has no time
                return None
            if self.next_place < len(self.places):
                place = self.places[self.next_place]
                self.next_place += 1
                self.last_kind = "place"
                return Way(place, options.margin_mm,
                           f"at the next place of its anchor ({place[0]:.2f}, {place[1]:.2f})",
                           crystal_first=last.crystal_first)
            if self.spreads:
                margin = self.spreads.pop(0)
                self.last_kind = "spread"
                return Way(best.anchor_place, margin, f"with {margin:.2f} mm of room between its parts",
                           crystal_first=best.crystal_first)
            return None
        # (1) the same parts in the other order (CASE-054: a limit that a different order would keep) - once
        rim = [part for part in last.parts if part.kind in ("crystal", "load_cap") and (not part.placed or part.faulty)]
        if self.other_order and rim and self.last_kind == "":
            self.other_order = False
            self.last_kind = "order"
            return Way(last.anchor_place, options.margin_mm, "with the crystal before the capacitors", crystal_first=True)
        # (2) elsewhere: where its anchor stands the block finds no room - as long as another place helps
        if best.cramped and self.next_place < len(self.places) and (self.last_kind != "place" or helped):
            place = self.places[self.next_place]
            self.next_place += 1
            self.last_kind = "place"
            return Way(place, options.margin_mm, f"at the next place of its anchor ({place[0]:.2f}, {place[1]:.2f})",
                       crystal_first=best.crystal_first)
        # (3) pads lost their via site. Pads of parts that stood before the block: its anchor is in their way -
        #     elsewhere, as long as another place helps. Pads of the block itself: more room between its parts,
        #     as long as more room leaves fewer of them
        if best.starved:
            own = {part.ref for part in best.parts}
            earlier = [name for name in best.starved if name.rsplit(".", 1)[0] not in own]
            fewer = len(attempts) < 2 or len(last.starved) < min(len(entry.starved) for entry in attempts[:-1])
            if earlier and self.next_place < len(self.places) and (self.last_kind != "place" or fewer):
                place = self.places[self.next_place]
                self.next_place += 1
                self.last_kind = "place"
                return Way(place, options.margin_mm,
                           f"at the next place of its anchor ({place[0]:.2f}, {place[1]:.2f})",
                           crystal_first=best.crystal_first)
            if len(earlier) < len(best.starved) and self.spreads and (self.last_kind != "spread" or fewer):
                margin = self.spreads.pop(0)
                self.last_kind = "spread"
                return Way(best.anchor_place, margin, f"with {margin:.2f} mm of room between its parts",
                           crystal_first=best.crystal_first)
        return None


class Outcome:
    """What a run of the loop left: the model with every move, the records, the report."""

    def __init__(self, loop: Loop):
        self.loop = loop
        self.project, self.plan, self.model = loop.project, loop.plan, loop.model
        self.records, self.leftovers = loop.records, loop.leftovers
        self.first = list(getattr(loop, "first", ()))        # B-374: the mounting holes placed before the first block
        self.layer_plan, self.rules = loop.layer_plan, loop.rules
        self.placed_only = loop.route_block is None
        self.seconds = loop.elapsed
        self.lines, self.notes = loop.lines, loop.notes
        self.start, self.end = loop.start, loop.before
        self.end_block = loop.before_of              # the block `end` was measured after (None: before the first block)
        if self.end is not None:
            self.end.fields = None
        if self.start is not None:
            self.start.fields = None

    @property
    def mark(self) -> str:
        return PLACED_ONLY if self.placed_only else ""

    @property
    def unplaced(self) -> List[str]:
        return list(self.model.unplaced)

    def moves(self) -> List[dict]:
        return self.model.moves()

    def parts(self) -> List[PartRecord]:
        """The record of every part that was to be placed, as it stands."""
        later = {part.ref: part for part in self.leftovers}
        out = [later.pop(part.ref, part) for record in self.records if record.standing is not None
               for part in record.standing.parts]
        rest = out + list(later.values())
        named = {part.ref for part in rest}
        return [part for part in self.first if part.ref not in named] + rest

    def kept(self, kind: str) -> Tuple[int, int]:
        """(parts of a kind that keep every limit, parts of that kind that were to be placed)."""
        parts = [part for part in self.parts() if part.kind == kind]
        return sum(1 for part in parts if part.placed and part.over <= 1e-6 and not part.reject), len(parts)

    def spares(self) -> List[str]:
        """Decoupling capacitors beyond 1.0 mm that no supply pin needs: every pin has another one."""
        return [part.ref for part in self.parts() if part.placed and part.spare]

    def measured(self) -> dict:
        """What the summary of every place report says of the blocks (D-208, B-504R), counted over the blocks that had
        parts to place: which have their measure - the via sites left and the pads without one, after the block -,
        which were placed without it, and which were placed in a hurry (one by one, without sets, repairs or a second
        try). `end_after` is the block the numbers of `end` were measured after (None: no block was measured - `end`
        is the measure from before the first block). `measure_asked` False: the loop was run without the measure
        (`Options.measure`) - then no block has one. `said` is the sentence of the reports (`said_of_the_blocks`)."""
        with_parts = [record for record in self.records if record.standing is not None]
        limit, options = self.loop.time_limit_s, self.loop.options
        out = {"blocks": len(self.records), "with_parts_to_place": len(with_parts),
               "measured": [record.id for record in with_parts if record.standing.measure is not None],
               "without_their_measure": [record.id for record in with_parts if record.standing.measure is None],
               "placed_in_a_hurry": [{"block": record.id, "at_s": round(record.standing.hurried_at, 1)}
                                     for record in with_parts if record.hurried],
               "nothing_to_place": [record.id for record in self.records if record.standing is None],
               "end_after": self.end_block, "measure_asked": bool(options.measure), "time_limit_s": limit,
               "in_a_hurry_from_s": round(options.hurry_share * limit, 1) if limit else None,
               "no_measure_from_s": (round(options.measure_share * limit, 1)
                                     if limit and options.measure_share is not None else None)}
        out["without_measure_sets_or_second_try"] = sorted(
            set(out["without_their_measure"]) | {entry["block"] for entry in out["placed_in_a_hurry"]},
            key=[record.id for record in self.records].index)
        out["said"] = said_of_the_blocks(out)
        return out

    def assert_result(self) -> None:
        """Raises unless the run may be published as a result: every block was routed by the router that was
        plugged in (HR-METHOD-01, HR-METHOD-07) and every part has a place."""
        if self.placed_only:
            raise PlaceError(PLACED_ONLY + ": no router was plugged in, the board is not a `pcbx place` result")
        unrouted = [record.id for record in self.records if record.routed is False]
        if unrouted:
            raise PlaceError(f"{len(unrouted)} blocks stand where they could not be routed ({', '.join(unrouted[:4])}) "
                             f"(HR-METHOD-07)")
        if self.unplaced:
            raise PlaceError(f"{len(self.unplaced)} parts have no place ({', '.join(self.unplaced[:4])})")

    def save(self, path, report: bool = True) -> Path:
        """Write the board with the moves as a NEW file (KiCad's own code moves the footprints, the result is read
        back and compared with the model) and the report beside it as <name>.loop.md. Never the input."""
        path = self.model.save(path)
        if report:
            path.with_name(path.stem + ".loop.md").write_text(self.report(), encoding="utf-8")
        return path

    def as_dict(self) -> dict:
        parts = self.parts()
        kinds = sorted({part.kind for part in parts})
        data = {
            "schema": 1, "mark": self.mark, "placed_only": self.placed_only,
            "board": self.model.board.path.name if getattr(self.model.board, "path", None) else "",
            "seconds": round(self.seconds, 1), "measure_seconds": round(self.loop.measure_seconds, 1),
            "time_limit_s": self.loop.time_limit_s,
            "movable": len(self.model.movable), "to_place": len(parts),
            "placed": sum(1 for part in parts if part.placed), "unplaced": self.unplaced,
            "over_a_limit": [part.ref for part in parts if part.faulty],
            "spare_capacitors_beyond_the_limit": [part.ref for part in parts if part.placed and part.spare],
            "break_a_hard_rule": [part.ref for part in parts if part.placed and part.reject],
            "kept": {kind: list(self.kept(kind)) for kind in kinds},
            "tries": sum(len(record.attempts) for record in self.records),
            "blocks_placed_again": [record.id for record in self.records if len(record.attempts) > 1],
            "start": self.start.numbers() if self.start is not None else None,
            "end": self.end.numbers() if self.end is not None else None,
            "measured": self.measured(),
            "layer_plan": {"layers": [{"name": layer.get("name"), "role": layer.get("role")}
                                      for layer in (self.layer_plan or {}).get("layers") or []],
                           "power_layer": (self.layer_plan or {}).get("power_layer"),
                           "source": (self.layer_plan or {}).get("source")},
            "set_searches": list(self.loop.set_searches),
            "notes": list(self.notes), "blocks": [record.as_dict() for record in self.records],
            "leftovers": [{"ref": part.ref, "how": part.how, "place": list(part.place) if part.place else None}
                          for part in self.leftovers],
        }
        if self.loop.mounting_holes:                 # B-374: the key stands only where the board has such parts
            data["mounting_holes"] = [dict(entry) for entry in self.loop.mounting_holes]
        if self.loop.came_back:                      # A-010: ... and these only where an anchor went back
            data["anchors_back_on_their_kept_place"] = list(self.loop.came_back)
        if self.loop.back_refused:                   # (of them: back although the model refuses the place)
            data["anchors_back_where_the_model_refuses"] = [dict(entry) for entry in self.loop.back_refused]
        return data

    def report(self) -> str:
        data = self.as_dict()
        lines = []
        if self.placed_only:
            lines += [f"# {PLACED_ONLY}", "",
                      "No router was plugged into the block loop: the parts stand where the loop would place them, "
                      "nothing was routed, no block was locked. This board is not a result of `pcbx place`.", ""]
        else:
            lines += ["# Block loop", ""]
        lines.append(f"Board {data['board']}: {data['placed']} of {data['to_place']} parts placed in "
                     f"{data['seconds']} s ({data['measure_seconds']} s of it measuring), {data['tries']} tries for "
                     f"{len(self.records)} blocks.")
        plan = data["layer_plan"]
        lines.append("Layer plan (decided before the first part was placed, HR-METHOD-02): "
                     + ", ".join(f"{layer['name']} {layer['role']}" for layer in plan["layers"])
                     + f"; power layer {plan['power_layer'] or 'none'}.")
        measured = data["measured"]
        count, of = len(measured["measured"]), measured["with_parts_to_place"]
        if data["start"] and data["end"] and not count:
            lines.append(f"Via sites (estimate, pcbx.congestion): {data['start']['via_sites']} before the first block; NO "
                         f"block was measured after it. Pads that need a via (their net lives on a plane) without a site "
                         f"within 1.6 mm, before the first block: {data['start']['pads_without_via_site']}; pads that may "
                         f"need one: {data['start']['pads_that_may_need_one']}.")
        elif data["start"] and data["end"]:
            after = (f"after the last block ({measured['end_after']}); each of the {of} blocks that had parts to place has "
                     f"its measure" if count == of else
                     f"after block {measured['end_after']}, the LAST BLOCK THAT WAS MEASURED: {count} of the {of} blocks "
                     f"that had parts to place have their measure")
            lines.append(f"Via sites (estimate, pcbx.congestion): {data['start']['via_sites']} before the first block, "
                         f"{data['end']['via_sites']} {after}; pads that need a via (their net lives on a "
                         f"plane) without a site within 1.6 mm: {data['start']['pads_without_via_site']} -> "
                         f"{data['end']['pads_without_via_site']}; pads that may need one: "
                         f"{data['start']['pads_that_may_need_one']} -> {data['end']['pads_that_may_need_one']}.")
        lines.append(measured["said"])
        kept = ", ".join(f"{kind} {within} of {total}" for kind, (within, total) in data["kept"].items())
        lines.append(f"Parts within their limits, by kind: {kept}.")
        for name, key in (("Without a place", "unplaced"), ("Over a limit", "over_a_limit"),
                          ("On a place that breaks a hard rule", "break_a_hard_rule"),
                          ("Spare capacitors beyond 1.0 mm (every supply pin has another one)",
                           "spare_capacitors_beyond_the_limit")):
            if data[key]:
                lines.append(f"{name}: {', '.join(data[key])}.")
        lines += [f"Note: {note}" for note in self.notes]
        lines += [f"Mounting hole, placed before the first block: {entry['said']}." for entry in data.get("mounting_holes") or []]
        lines += ["", "| block | anchor | parts placed | tries | via sites left | pads without a site | faults of the try that stands | s |",
                  "|---|---|---|---|---|---|---|---|"]
        for record in self.records:
            standing = record.standing
            if standing is None:
                lines.append(f"| {record.id} | {record.anchor} | - | 0 | | | nothing to place | {record.seconds:.1f} |")
                continue
            measure = standing.measure.numbers() if standing.measure is not None else {}
            blank = "not measured" if standing.measure is None and measured["measure_asked"] else ""
            lines.append(f"| {record.id} | {record.anchor} | {sum(1 for part in standing.parts if part.placed)} of "
                         f"{record.to_place} | {len(record.attempts)} | {measure.get('via_sites', blank)} | "
                         f"{measure.get('pads_without_via_site', blank)} | {standing.why or '-'} | {record.seconds:.1f} |")
        regions = [(record.id, region) for record in self.records for region in record.regions]
        if regions:
            lines += ["", "Supply regions (not drawn: on a placed-only board pcbx draws none, D-127) - where each "
                          "would go on the power layer, as a trunk along the shortest tree of the block's pads, and "
                          "the via sites it would close to the other nets (the hull of the pads + 1.5 mm beside it):", "",
                      "| block | net | layer | pads | width mm | trunk mm2 | via sites closed | share of the sites left "
                      "| hull mm2 | the hull would close |",
                      "|---|---|---|---|---|---|---|---|---|---|"]
            for block_id, region in regions:
                lines.append(f"| {block_id} | {region['net']} | {region['layer']} | {region['pads']} | "
                             f"{region['width_mm']} | {region['trunk_mm2']} | {region['via_sites_closed']} | "
                             f"{region['share_of_sites_left']} | {region['hull_mm2']} | {region['hull_via_sites_closed']} |")
        lines += ["", "Log:", ""] + [f"    {line}" for line in self.lines]
        return "\n".join(lines) + "\n"


def said_of_the_blocks(measured: dict) -> str:
    """THE sentence every place report has in its summary (the owner's order of 2026-12-02, B-504R (a)) - the loop's
    own report, report.md of `pcbx place` and `pcbx all` - from `Outcome.measured()`: how many blocks were placed
    without their measure, sets or second try, ALSO WHEN NONE WAS, and which."""
    of = measured["with_parts_to_place"]
    without = list(measured["without_their_measure"])
    hurried = list(measured["placed_in_a_hurry"])
    either = list(measured["without_measure_sets_or_second_try"])
    limit = measured.get("time_limit_s")
    if not either:
        return (f"Blocks placed without their measure, sets or second try: 0 of {of} - every block that had parts to "
                f"place was placed with its sets, its repairs and a second try where it needed one, and has its measure "
                f"(the via sites left and the pads without one, after the block).")
    text = f"Blocks placed without their measure, sets or second try: {len(either)} of {of}."
    if limit:
        near = (f"from {measured['in_a_hurry_from_s']:.0f} s of the time limit of {limit:.0f} s on the parts of a block are "
                f"only placed, so that every part still gets a place")
    else:
        near = "the time limit was near" if hurried else "there was no time limit"
    text += f" IN A HURRY - one by one, without sets, repairs or a second try ({near}): {len(hurried)}"
    if hurried:
        text += (" - " + ", ".join(f"{entry['block']} (placed at {entry['at_s']:.0f} s)" for entry in hurried)
                 + "; none of them is an accepted block")
    if not measured.get("measure_asked", True):
        why = "the loop was run without the measure"
    elif limit and measured.get("no_measure_from_s") is not None:
        why = f"from {measured['no_measure_from_s']:.0f} s on not even the measure is made"
    elif without:
        why = "the time limit was too near"
    else:
        why = "the measure is made after every block, however near the time limit" if limit else "there was no time limit"
    text += f". WITHOUT THEIR MEASURE ({why}): {len(without)}"
    if without:
        text += " - " + ", ".join(without) + "; a block without its measure is never locked (HR-METHOD-06)"
    return text + "."


def loop(project, classes: dict, blocks: Optional[dict] = None, route_block: Optional[Callable] = None,
         time_limit_s: Optional[float] = None, **more) -> Outcome:
    """Place the board block by block (see the module text). `route_block(block) -> bool` is called when the
    parts of a block stand; without it the outcome is PLACED ONLY. Nothing is written: Outcome.save(copy).
    More by keyword: rules (rules.json), layer_plan, netlist, options (Options), log (a function for the lines),
    before_block (called before a block is tried), after_anchor (called in every try when the anchor stands),
    next_way (asked how a block is tried next; None: v1's own ways)."""
    return Loop(project, classes, blocks, route_block, time_limit_s, **more).run()
