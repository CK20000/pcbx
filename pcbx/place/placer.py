"""
pcbx.place.placer - the block placer: place a block, route it, look at its escapes, lock it - then the next one
(task B-502; docs/TASK_BRIEF.md "Method"; hard rules HR-METHOD-01 ... 07).

    placer = Placer(project_copy, classes, rules, layer_plan, blocks=None, log=print, time_limit_s=None, seed=0)
    result = placer.run()                  # Result: the loop's outcome, what was moved and laid, block by block
    board_path = placer.save(new_path)     # KiCad's own moves and the copper of the blocks, as a NEW file

`project_copy` is the working COPY of a run with the rules of pcbx written into it (pcbx.rules.emit): nothing here
touches an input. The placement itself is pcbx.place.loop (the block loop of B-504: floor plan, anchors, sets of
capacitors, places taken back); this module is what makes it the owner's METHOD:

  HR-METHOD-02  the layer plan is there before the first part is placed (the loop refuses to start without one) and is
                the first line of the log.
  HR-METHOD-01  no block is placed while the one before it is not routed: `route_block` of the loop is the router
  HR-METHOD-05  (pcbx.route.core.Router on the board of the placement model, pcbx.route.critical.route_critical for
                the block's crystal, pairs, fast nets, supplies and gate drives, pcbx.route.backends.own.lay for its
                other nets). What is routed for a block: its internal nets and its connections to everything that
                stands already - the pads of parts that have no place yet are held back (`Router.held`). The copper
                of a block that is routed completely is LOCKED (Board.set_locked): nothing later may take it up.
  HR-METHOD-07  a block whose connections cannot all be made where it stands is taken back - copper and parts - and
                placed at the next place of its anchor (`Settings.route_tries` places are tried for the routing's
                sake, while the time allows); the place with the fewest open connections stands.
  HR-METHOD-06  before a block is locked every pad of it that still has to leave - its net has ends that are not
                placed or not joined yet - is asked for a legal via site within 1.6 mm or a free lane, on the router's
                own fields (pcbx.escape.Escape.leaving). A pad that is boxed in counts like an open connection: the
                block is not locked as it stands, another place is tried.
  HR-METHOD-03  the block of the main controller comes first (pcbx.place.blocks orders it so). Its routing is the
                FAN-OUT: every pin whose other end stands is routed to it; for every other pin a via site or lane is
                looked for and RESERVED - after each later block these pins are asked again, and a block that took
                the last site of one is taken back like a block that cannot be routed. The same for every other
                fine-pitch IC with more than 32 pins when its block has been routed.
  HR-METHOD-04  the corridors of blocks.json (one per bus: from, to, layer, width) are announced before the first
                block after the controller's is placed (CASE-020); pcbx.congestion keeps the nets of a corridor on
                the corridor's layer when it counts the room each block leaves.

WHAT THIS IS NOT, plainly. (1) A supply net that gets a REGION on the power layer in the final routing (a rail
above 1 A on a board with a power layer and no zone of that net there yet) is not joined block by block: its
region is drawn when every pad of it stands (pcbx.route.critical in the last stage) - the block's log names these
nets. (2) A block that cannot be routed completely at any place tried is NOT left off the board: it stands at the
place with the fewest open connections, is logged NOT LOCKED with what is open, and those connections go to the
final routing (the owner's own block 9 stood so: partial, not frozen). (3) The fan-out lays copper only where the
other end of a pin's net stands; for the other pins it reserves the place, it does not lay a dangling via.
(4) A block is routed on a COPY of the board that KiCad has filled (two KiCad jobs per try of a block: the parts
moved by KiCad's own code, then every zone filled on that file loaded afresh - `filled_copy` says why not one job) -
the router needs the fill for what the pours join, for the thermal spokes it must leave free and for the reference
copper under the fast nets; a first version routed on the unfilled board of the model and the judge refused the
result (public_devobordo: `starved_thermal` 2 -> 4, five fast nets without reference). What is laid on the copy is laid again, piece by piece, on the board of the model. The judge of
the run decides in the end, on KiCad's fill of the whole result.

L-703 (task B-508; behind pcbx.improve.on("L-703"), OFF by default): THE FAN-OUT COMES BEFORE THE PARTS OF THE
BLOCK - HR-METHOD-03 as the owner wrote it ("... before any other part is placed within its breakout zone; the via
sites and lanes of that fan-out are reserved"). As built (above) the capacitors of a controller are placed first and
the block is routed afterwards; measured on public_devobordo, 13 of the controller's 57 pins then have no way out:
a pad of one of the block's own capacitors stands 0.45 - 0.55 mm in front of each of them, or a via or track of its
supply net. With the switch, when the anchor of such a block stands and before any other part of it is placed, every
pin that has to leave the block gets its WAY OUT (`ways_out`): a straight lane from the pad, as wide as a track of
its net with its clearance, as long as the lane the escape check asks for. No pad of another part may stand in a
way (the placement model keeps it like a rule area). In the router of the IC's own block the ways are copper of
their pins' nets WHILE THE NETS THAT ARE LAID FIRST ARE LAID (pcbx.route.critical: the supplies of the block's own
capacitors among them) - that copper keeps its distance; before the other nets are laid the ways are let go again
(`WAYS_HELD`). Held through the whole routing, as this was first built, the ways box in the pins beside them:
measured on the placed board of public_devobordo, 1 pin of the controller has no way out as the tree reads that
board and 4 with the ways held (a supply pin between two ways; a pair beside one). A capacitor that finds no place
inside its limit beside the ways stands at the nearest place outside them and is logged with its distance. A way is
given up when its pin is joined to something. THE SWITCH NEVER COSTS A ROW ITS BOARD: an error while the ways are
looked for, held or let go (a footprint this code has not met, a field of the router that has changed) is logged,
what was begun is taken back, and the block is placed and routed as without the switch.

Time: with `time_limit_s` the blocks may use that much in all - placing and routing; every block gets a share of
what is left for its routing, a block that runs out of it is left to the final routing. Without a limit a block
may route for `Settings.block_seconds`. A block the loop only PLACED IN A HURRY (pcbx.place.loop: the limit was near,
its parts were placed one by one, without sets, repairs or a second try) is not an accepted block (D-208), and neither
is a block the loop placed WITHOUT ITS MEASURE (the via sites left and the pads without one are not known after it:
HR-METHOD-06, B-504R): what its routing lays may stand, but the block is never locked, and the log, run.json and
report.md name it. The summary counts both kinds, also when there is none.
"""
from __future__ import annotations

import gc
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .. import escape as escape_module
from .. import improve
from . import loop as loop_module
from .model import PlaceError

MEMORY_SWITCH = "V2-PLACE-NO-MEMORY-STOP"    # v2, task A-010 (D-004: no memory rules): `_memory_over` measures and never stops
FINE_PITCH_PADS = 32               # HR-METHOD-03: "every other fine-pitch IC with more than 32 pins" (the rule's own number)
REGION_MIN_A = 1.0                 # a supply net above this gets a region on the power layer (pcbx.route.critical, CASE-036)
WAY_REACH_MM = escape_module.LANE_REACH_MM   # L-703: how far from the middle of a pin its way out is kept free - what
#                                              pcbx.escape calls a lane (free copper that reaches this far from a pad)
WAY_MIN_MM = 0.5                   # ... a way shorter than this is none: something stands in front of the pin already (ASSUMED)
WAYS_HELD = "first"                # L-703: when the ways that are kept are copper of their pins' nets in a block's router -
#                                    "first": in the IC's own block, while the nets that are laid first are laid (the
#                                    supplies among them), and let go before the others; "all": in every block, through
#                                    its whole routing (as first built); "none": never - the placement alone keeps them


def filled_copy(board, project, folder: Path) -> Path:
    """`board` (a pcbx Board that may hold moves) as a file in `folder`, the parts moved by KiCad's own code and every
    zone filled by KiCad UNDER THE PROJECT'S RULES -> the path of that file (the project's own file name).

    Two KiCad jobs, each on a file that has the project's name and the project beside it: the moves into
    `folder`/moved, then the fill of that file loaded afresh. One job would do - pcbx.board.Board.save(fill=True) -
    but measured on esc_rev1.place with KiCad 9.0.6 (2026-12-02) its fill is not the one the judge sees:
      * KiCad is given a stage file, '<name>.pcbx-stage.kicad_pcb': no project of that name lies beside it, and the
        zones are filled under KiCad's default rules (1383.8 instead of 1440.3 mm2 on F.Cu, 2055.0 instead of 2115.2
        on the two ground planes);
      * a fill in the job that moved the footprints removes, as islands, the pours that only pads of MOVED parts
        join (KiCad's connectivity still has those pads where they were): after the first block not one polygon on
        B.Cu, where a fresh load fills 2035.8 mm2 round the eleven ground pads placed there.
    The router of a block then guarded no spoke of a pad on the back side and took the pour's connections for open:
    of the six `starved_thermal` the judge found on the placed board with the copper of the blocks, four were pads
    whose own block had laid tracks through their spokes."""
    from .. import kicad
    folder = Path(folder)
    name = project.pcb_path.name
    kicad.copy_project_context(project.dir, folder, project.name, with_schematic=False)
    kicad.copy_project_context(project.dir, folder / "moved", project.name, with_schematic=False)
    moved = board.save(folder / "moved" / name, apply_moves=True)        # KiCad's own moves; no fill in that job
    kicad.refill_zones(moved, folder / name)                             # loaded afresh, with the project beside it
    return folder / name


class _Kept:
    """A piece of the board that the placement model keeps free of pads - read by pcbx.place.model like a rule area
    that a custom rule of the project closes (`Model.custom_keepouts`): an outline and the layers it holds."""

    def __init__(self, outline, layers: Sequence[str], name: str):
        self.outline, self.active_layers, self.name, self.footprint = outline, list(layers), name, ""


def _free_along(start, direction, length: float, room: float, obstacles: Sequence[object]) -> float:
    """How far a lane that begins at `start` and runs `length` mm along `direction` is free: up to the nearest of
    `obstacles` (shapes) that comes nearer than `room` to its middle line, less that room."""
    from shapely.geometry import LineString, Point
    line = LineString([start, (start[0] + direction[0] * length, start[1] + direction[1] * length)])
    origin = Point(start)
    free = float(length)
    for shape in obstacles:
        if shape is None or shape.is_empty or shape.distance(line) >= room - 1e-9:
            continue
        free = min(free, origin.distance(shape) - room)
    return max(0.0, free)


def ways_out(model, anchor: str, rules: Optional[dict] = None, margin: float = 0.0,
             reach: float = WAY_REACH_MM) -> List[dict]:
    """HR-METHOD-03: the WAY OUT of every pin of an IC that has a net and lies at the rim of its pad field - a straight
    lane from the outer end of the pad, at right angles to its row, as wide as a track of its net, reaching `reach`
    from the middle of the pad (the lane of pcbx.escape). It is cut short where something of another net stands in
    it already - a pad of a part that stands, copper - and at the edge of the board.
    -> [{"pad", "net", "layer", "side", "start", "end", "direction", "half_mm", "clearance_mm", "free_mm",
         "wanted_mm", "area"}]; `area`: the lane with the clearance of its net and `margin` on both sides - what no pad
    of another part may enter - or None where less than WAY_MIN_MM of the way is free (no way to keep).
    Pads inside the field (an exposed pad, the inner balls of a grid array) have none, and an IC that stands at an
    angle other than a quarter turn has none (its rows do not run along the grid)."""
    from shapely import STRtree
    from shapely.geometry import LineString, Point
    part = model.parts.get(anchor)
    if part is None or not part.placed:
        return []
    fp = part.fp
    if abs(((float(fp.rot) + 45.0) % 90.0) - 45.0) > 1e-6:
        return []
    board = model.board
    layer = board.copper_layers[0] if fp.side == "F" else board.copper_layers[-1]
    field = []
    for pad in fp.pads:
        if layer in (pad.copper_layers or ()):
            poly = pad.polygon(layer)
            if poly is not None and not poly.is_empty:
                field.append((pad, poly))
    if not field:
        return []
    x0 = min(poly.bounds[0] for _pad, poly in field)
    y0 = min(poly.bounds[1] for _pad, poly in field)
    x1 = max(poly.bounds[2] for _pad, poly in field)
    y1 = max(poly.bounds[3] for _pad, poly in field)
    standing = []                                         # (net, shape) of what stands on that layer already
    for other in model.parts.values():
        if other.ref == anchor or not other.placed:
            continue
        for pad in other.fp.pads:
            if layer in (pad.copper_layers or ()):
                standing.append((pad.net or "", pad.polygon(layer)))
    standing += [(track.net or "", track.shape) for track in board.tracks if track.layer == layer]
    standing += [(via.net or "", via.shape) for via in board.vias if layer in via.layers]
    standing = [(net, shape) for net, shape in standing if shape is not None and not shape.is_empty]
    tree = STRtree([shape for _net, shape in standing]) if standing else None      # a large IC on a full board: thousands
    nets = (rules or {}).get("nets") or {}
    allowed = model.allowed
    towards = {"left": (-1.0, 0.0), "right": (1.0, 0.0), "top": (0.0, -1.0), "bottom": (0.0, 1.0)}
    out = []
    for pad, poly in field:
        if not pad.net:
            continue
        bx0, by0, bx1, by1 = poly.bounds
        wide, high = bx1 - bx0, by1 - by0
        at_rim = [name for name, gap in (("left", bx0 - x0), ("right", x1 - bx1), ("top", by0 - y0), ("bottom", y1 - by1))
                  if gap <= 0.02]
        if not at_rim:
            continue                                      # inside the field
        if len(at_rim) > 1:                               # a corner of the field: the pad leaves along its own length
            at_rim = [name for name in at_rim if (name in ("left", "right")) == (wide >= high)] or at_rim
        side = at_rim[0]
        direction = towards[side]
        cx, cy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
        start = {"left": (bx0, cy), "right": (bx1, cy), "top": (cx, by0), "bottom": (cx, by1)}[side]
        across = high if direction[0] else wide
        entry = nets.get(pad.net) or {}
        width = (entry.get("width_mm") or {}).get(layer)
        half = min(across, float(width) if width else across) / 2.0
        clearance = max(float(entry.get("clearance_mm") or 0.0), float(model.clearance(pad.net, "", layer)))
        wanted = max(0.0, reach - (wide if direction[0] else high) / 2.0)
        room = half + clearance + margin
        near = ()                                         # what stands near the lane at all (by its box), of other nets
        if tree is not None and wanted > 0:
            lane = LineString([start, (start[0] + direction[0] * wanted, start[1] + direction[1] * wanted)])
            near = [standing[int(number)] for number in tree.query(lane.buffer(room))]
        free = _free_along(start, direction, wanted, room, [shape for net, shape in near if net != pad.net])
        if allowed is not None and free > 0:
            beyond = LineString([start, (start[0] + direction[0] * free, start[1] + direction[1] * free)]).difference(allowed)
            if not beyond.is_empty:
                free = max(0.0, float(Point(start).distance(beyond)))
        end = (round(start[0] + direction[0] * free, 4), round(start[1] + direction[1] * free, 4))
        start = (round(start[0], 4), round(start[1], 4))
        area = LineString([start, end]).buffer(room, cap_style="flat") if free >= WAY_MIN_MM else None
        out.append({"pad": pad.name, "net": pad.net, "layer": layer, "side": side, "start": start, "end": end,
                    "direction": direction, "half_mm": round(half, 4), "clearance_mm": round(clearance, 4),
                    "free_mm": round(free, 3), "wanted_mm": round(wanted, 3), "area": area})
    return out


def keep_noise_off(router, classes: dict, parts=(), repeat=None) -> int:
    """B-413 (HR-SI-05 in a router's fields; v1's B-351): pcbx.route.noise.keep_noise_off under the name the last
    stage looks for here (pcbx.route.run `_noise_keeper`, and the router it makes anew). The module is loaded when
    a router asks, not with the placer. -> the number of sensitive parts that are kept off."""
    from ..route import noise
    return noise.keep_noise_off(router, classes, parts, repeat)


@dataclass
class Settings:
    """The numbers of the placer. ASSUMED unless a source is named; none is tuned to a benchmark board."""
    block_seconds: float = 90.0            # routing of one block when the run has no time limit
    block_seconds_min: float = 6.0         # the least a block gets for its routing while any time is left
    block_seconds_max: float = 150.0       # ... and the most, however much time the run has (measured on the two QFN
    #                                        boards of tier 1: 230 s made no more connections than 90 s had)
    route_share: float = 0.6               # of the time the blocks have left: what the routing of the blocks may use
    route_tries: int = 2                   # places of a block that are tried for the routing's sake (HR-METHOD-07)
    retry_factor: float = 2.5              # another place is tried only when this x the time of the try is left
    escape: bool = True                    # HR-METHOD-06: ask every pad that still has to leave before the block is locked
    reserved_near_mm: float = 6.0          # a reserved pin is asked again after a block that stands this near to it
    retry_list: bool = True                # the router's retry list inside a block (necks at pads, rip-up of its own copper)


@dataclass
class BlockRoute:
    """What the routing of one block at one place gave."""
    block: str
    ok: bool = False
    nets: int = 0
    connections: int = 0
    routed: int = 0
    open: int = 0                          # connections of the block left open (internal and to what stands)
    open_nets: Dict[str, str] = field(default_factory=dict)        # net -> the router's first reason
    later: List[str] = field(default_factory=list)                 # supply nets that wait for their region
    leaving: int = 0                       # pads of the block that still have to leave
    boxed: List[str] = field(default_factory=list)                 # ... without a via site or a lane (HR-METHOD-06)
    lost: List[str] = field(default_factory=list)                  # reserved pins of earlier blocks that lost their site
    tracks: int = 0
    vias: int = 0
    seconds: float = 0.0
    budget: float = 0.0
    out_of_time: bool = False
    hurried: bool = False                  # its block was placed in a hurry (pcbx.place.loop): never locked (D-208)
    unmeasured: bool = False               # ... or without its measure: never locked either (HR-METHOD-06, B-504R)
    retry: bool = True
    copper: List[dict] = field(default_factory=list)               # the items laid, as they can be laid again
    uuids: List[str] = field(default_factory=list)                 # ... and their uuids on the board as it stands
    entries: List[dict] = field(default_factory=list)              # the escape entries of the pads that still leave
    note: str = ""

    @property
    def faults(self) -> int:
        return self.open + len(self.boxed) + len(self.lost)

    def as_dict(self) -> dict:
        return {"ok": self.ok, "open": self.faults, "retry": self.retry, "nets": self.nets, "connections": self.connections,
                "routed": self.routed, "open_connections": self.open, "open_nets": dict(self.open_nets),
                "wait_for_their_region": list(self.later), "pads_that_leave": self.leaving, "boxed_in": list(self.boxed),
                "reserved_pins_lost": list(self.lost), "tracks": self.tracks, "vias": self.vias,
                "seconds": round(self.seconds, 1), "budget_s": round(self.budget, 1), "out_of_time": self.out_of_time,
                "placed_in_a_hurry": self.hurried, "without_its_measure": self.unmeasured, "note": self.note}


@dataclass
class Result:
    outcome: object                        # pcbx.place.loop.Outcome
    moved: List[str]                       # references the placer gave a place (for the judge: moved_parts)
    laid: Dict[str, List[str]]             # {"tracks": [uuid], "vias": [uuid]}: the copper of the blocks that stands
    blocks: List[dict]                     # one entry per block, in the order they were placed
    fan_out: List[dict]                    # one entry per fanned-out IC
    corridors: List[dict]
    seconds: float
    lines: List[str]

    def as_dict(self) -> dict:
        return {"schema": 1, "seconds": round(self.seconds, 1), "moved": list(self.moved),
                "laid": {key: len(value) for key, value in self.laid.items()}, "blocks": list(self.blocks),
                "fan_out": list(self.fan_out), "corridors": list(self.corridors)}


class Placer:
    """The block placer of one run. `run()` -> Result."""

    def __init__(self, project, classes: dict, rules: Optional[dict], layer_plan: Optional[dict],
                 blocks: Optional[dict] = None, *, log: Optional[Callable[[str], None]] = None,
                 time_limit_s: Optional[float] = None, seed: int = 0, in_pad: bool = False,
                 settings: Optional[Settings] = None, options: Optional[loop_module.Options] = None,
                 route: bool = True, work_dir=None, fills_as=None):
        """`work_dir`: a scratch folder of the run for the filled copies of the board the blocks are routed on (needed
        when `route` is on; nothing else is written). `route=False`: the loop without the router - PLACED ONLY, not a
        result (pcbx.place.loop). `fills_as`: the project whose rules KiCad fills those copies under - the INPUT as
        it came, where `project` is a copy that carries the rules of pcbx in its files: the judge fills under the
        input's rules, and the fill a block is routed on is meant to be the judge's (the last stage does the same,
        pcbx.route.run). Without it: `project`."""
        if route and work_dir is None:
            raise PlaceError("the placer needs a scratch folder (work_dir=) for the boards KiCad fills before a block is routed")
        self.work_dir = Path(work_dir) if work_dir is not None else None
        self.project, self.classes, self.rules, self.plan = project, classes or {}, rules, layer_plan
        self.fills_as = fills_as if fills_as is not None else project
        self.blocks = blocks
        self.time_limit_s = float(time_limit_s) if time_limit_s else None
        self.seed, self.in_pad = int(seed), bool(in_pad)
        self.settings = settings or Settings()
        self.options = options
        self.route = bool(route)
        self._log = log
        self.lines: List[str] = []
        self.began = time.perf_counter()
        self.loop: Optional[loop_module.Loop] = None
        self.outcome = None
        self.routes: Dict[str, BlockRoute] = {}              # block id -> the routing of the try that was made last
        self._cache: Dict[tuple, BlockRoute] = {}            # (block id, poses of its parts) -> its routing there
        self._tries: Dict[str, int] = {}
        self._order: List[str] = []                          # blocks in the order their turn came
        self._closed: set = set()                            # blocks whose state is final (locked or not)
        self.reserved: Dict[str, dict] = {}                  # pad name -> its escape entry when it was reserved
        self.fan_outs: List[dict] = []
        self.ways: Dict[str, List[dict]] = {}                # L-703: IC -> the ways out that are kept free for its pins
        self._held_in: Optional[tuple] = None                # ... (the router whose fields hold ways now, their entries there)
        self.corridors: List[dict] = []
        self._corridors_said = False
        self._noise_said: tuple = ()                         # B-413: the sensitive parts the log has named as kept off
        self.router_seconds = 0.0
        self.fill_seconds = 0.0
        self._fills = 0
        self._last_fill = 0.0
        self._last_build = 0.0                               # seconds the router took to build its fields for the last block
        self.memory_peak_mb = 0.0
        self.memory_stopped_at: Optional[float] = None       # MB held when the routing of blocks was given up for memory

    # ------------------------------------------------------------------ small things
    def say(self, text: str) -> None:
        self.lines.append(text)
        if self._log is not None:
            self._log(text)

    @property
    def elapsed(self) -> float:
        return time.perf_counter() - self.began

    def _left(self) -> Optional[float]:
        return None if self.time_limit_s is None else self.time_limit_s - self.elapsed

    # ------------------------------------------------------------------ the run
    def run(self) -> Result:
        board = self.project.board()
        board.seed_uuids(self.seed)
        self.loop = loop_module.Loop(self.project, self.classes, self.blocks,
                                     route_block=self._route_block if self.route else None,
                                     time_limit_s=self.time_limit_s, rules=self.rules, layer_plan=self.plan,
                                     log=self.say, options=self.options, before_block=self._before_block,
                                     after_anchor=self._fan_out_first if improve.on("L-703") else None)
        self.outcome = self.loop.run()
        self._close_blocks()
        self._say_fan_out_and_corridors()                     # a board whose only block is the controller's
        model = self.loop.model
        moved = sorted(ref for ref, pose in self.loop.origin.items() if model.parts[ref].pose != pose)
        live = {item.uuid: type(item).__name__ for item in list(model.board.tracks) + list(model.board.vias)}
        laid = {"tracks": [], "vias": []}
        for block_id in self._order:
            done = self.routes.get(block_id)
            for uuid in (done.uuids if done is not None else []):
                if uuid in live:
                    laid["tracks" if live[uuid] == "Track" else "vias"].append(uuid)
        blocks = []
        for record in self.outcome.records:
            done = self.routes.get(record.id)
            standing = record.standing
            entry = {"id": record.id, "anchor": record.anchor, "kind": record.kind, "to_place": record.to_place,
                     "placed": sum(1 for part in standing.parts if part.placed) if standing is not None else 0,
                     "tries": len(record.attempts), "seconds": round(record.seconds, 1),
                     "locked": bool(done is not None and done.ok), "placed_in_a_hurry": bool(record.hurried),
                     "without_its_measure": bool(record.unmeasured)}
            if done is not None:
                entry["route"] = done.as_dict()
            blocks.append(entry)
        locked = sum(1 for entry in blocks if entry["locked"])
        hurried = sum(1 for entry in blocks if entry["placed_in_a_hurry"])
        unmeasured = sum(1 for entry in blocks if entry["without_its_measure"])
        self.say(f"blocks: {len(blocks)} placed and routed in turn, {locked} locked, {len(blocks) - locked} not locked"
                 f" ({hurried} placed in a hurry, {unmeasured} without their measure); "
                 f"{len(laid['tracks'])} tracks and {len(laid['vias'])} vias of the blocks stand; "
                 f"{len(moved)} parts were given a place ({self.elapsed:.0f} s; {self.router_seconds:.0f} s of it for the "
                 f"routing of the blocks, {self.fill_seconds:.0f} s of that in {self._fills} fills by KiCad"
                 + (f"; at most {self.memory_peak_mb:.0f} MB held" if self.memory_peak_mb else "") + ")")
        return Result(self.outcome, moved, laid, blocks, list(self.fan_outs), list(self.corridors), self.elapsed, self.lines)

    def save(self, path) -> Path:
        """The board as it stands - KiCad's own code moves the footprints, the copper of the blocks is in the file -
        as a NEW file (never the one that was loaded)."""
        if self.outcome is None:
            raise PlaceError("nothing to save: run() first")
        return self.outcome.save(path, report=False)

    # ------------------------------------------------------------------ between two blocks
    def _before_block(self, block: dict, loop) -> None:
        self._close_blocks()
        if block.get("kind") != "mcu":
            self._say_fan_out_and_corridors()
        self._order.append(block["id"])

    def _close_blocks(self) -> None:
        """The blocks whose turn is over: their state is final now. A block that is routed completely is locked."""
        if self.loop is None:
            return
        board = self.loop.model.board
        by_uuid = None
        for block_id in self._order:
            if block_id in self._closed:
                continue
            self._closed.add(block_id)
            done = self.routes.get(block_id)
            if done is None:
                continue
            if done.ok:
                if by_uuid is None:
                    by_uuid = {item.uuid: item for item in list(board.tracks) + list(board.vias)}
                count = 0
                for uuid in done.uuids:
                    item = by_uuid.get(uuid)
                    if item is not None and not item.locked:
                        board.set_locked(item, True)
                        count += 1
                self.say(f"{block_id}: LOCKED - {done.routed} of {done.connections} connections, {done.tracks} tracks, "
                         f"{done.vias} vias; {done.leaving} pads still leave the block, each with a via site or a lane")
            else:
                why = []
                if done.hurried:
                    why.append("placed in a hurry (the time limit was near: its parts were placed one by one, without "
                               "sets, repairs or a second try) - such a block is not accepted (D-208)")
                if done.unmeasured:
                    why.append("placed without its measure (the via sites left and the pads without one are not known "
                               "after it) - such a block is never locked (HR-METHOD-06)")
                if done.open:
                    names = ", ".join(f"{net} ({reason[:70]})" for net, reason in list(done.open_nets.items())[:4])
                    why.append(f"{done.open} connections open: {names}")
                if done.boxed:
                    why.append(f"{len(done.boxed)} pads boxed in ({', '.join(done.boxed[:6])})")
                if done.lost:
                    why.append(f"{len(done.lost)} reserved pins lost their site ({', '.join(done.lost[:6])})")
                if done.note:
                    why.append(done.note)
                self.say(f"{block_id}: NOT LOCKED - {'; '.join(why) or 'not routed'}; left to the final routing")
            block = self.loop.plan.block[block_id]
            if self._fans_out(block):
                self._reserve(block, done)

    def _fans_out(self, block: dict) -> bool:
        if block.get("kind") == "mcu":
            return True
        anchor = self.loop.model.parts.get(block.get("anchor"))
        return anchor is not None and len(anchor.fp.pads) > FINE_PITCH_PADS

    def _reserve(self, block: dict, done: BlockRoute) -> None:
        """HR-METHOD-03: what the fan-out of a controller (or fine-pitch IC) left - per pin joined, reserved or
        without a way; the reserved sites are asked again after every later block."""
        anchor = block["anchor"]
        own = [entry for entry in done.entries if entry["pad"].rsplit(".", 1)[0] == anchor]
        reserved = [entry for entry in own if entry["ok"]]
        without = [entry["pad"] for entry in own if not entry["ok"]]
        for entry in reserved:
            self.reserved[entry["pad"]] = entry
        part = self.loop.model.parts.get(anchor)
        pins = sum(1 for pad in part.fp.pads if pad.net and pad.copper_layers) if part is not None else 0
        ways = len(self.ways.get(anchor) or [])
        if ways:                                              # L-703: a pin that has left needs no way any more
            if done.entries or not done.out_of_time:          # (a block that was not routed at all keeps every way)
                self._forget_ways(anchor, self.loop.model, keep={entry["pad"] for entry in own})
            self.say(f"{block['id']}: {len(self.ways.get(anchor) or [])} of the {ways} ways out of {anchor} stay kept - "
                     f"the pins that have not left yet; later blocks may not stand in them")
            try:
                self._say_over_the_limit(block)
            except Exception as error:                        # a line of the log is not worth a run
                self.say(f"{block['id']}: the capacitors over their limit could not be listed - {type(error).__name__}: "
                         f"{str(error)[:90]}")
        record = {"ic": anchor, "block": block["id"], "pins_with_a_net": pins, "joined_or_no_end_yet_needed": pins - len(own),
                  "reserved": len(reserved), "by_via_site": sum(1 for entry in reserved if entry["via_site"] is not None
                                                                  and (entry["via_site_distance_mm"] or 9.9) <= escape_module.VIA_REACH_MM),
                  "by_lane_only": sum(1 for entry in reserved if not (entry["via_site"] is not None
                                                                      and (entry["via_site_distance_mm"] or 9.9) <= escape_module.VIA_REACH_MM)),
                  "without": without}
        if ways:
            record["ways_kept_first"], record["ways_still_kept"] = ways, len(self.ways.get(anchor) or [])
            record["ways_held"] = WAYS_HELD
        self.fan_outs.append(record)
        what = "MCU fan-out" if block.get("kind") == "mcu" else "fan-out"
        self.say(f"{what}: {anchor} ({pins} pins with a net) - {record['joined_or_no_end_yet_needed']} joined to their ends or "
                 f"with nothing left to leave for, {record['by_via_site']} with a reserved via site within "
                 f"{escape_module.VIA_REACH_MM} mm, {record['by_lane_only']} with a reserved lane"
                 + (f", {len(without)} WITHOUT a way out ({', '.join(without[:8])})" if without else "")
                 + "; later blocks may not take these places (they are asked again after every block)")

    def _say_fan_out_and_corridors(self) -> None:
        """Before the first block that is not the controller's (CASE-020): the fan-out is done or the board has no
        controller, and the corridors of the buses are announced with layer and width."""
        if self._corridors_said or self.loop is None:
            return
        self._corridors_said = True
        plan = self.loop.plan
        if not any(plan.block[block_id].get("kind") == "mcu" for block_id in plan.blocks.get("order") or []):
            self.say("MCU fan-out: this board has no controller block - nothing to fan out first")
        corridors = list(plan.blocks.get("corridors") or [])
        if not corridors:
            self.say("corridors: the classifier names no bus on this board - none to reserve")
        for corridor in corridors:
            entry = {"bus": corridor.get("bus"), "from": corridor.get("from"), "to": corridor.get("to"),
                     "layer": corridor.get("layer"), "width_mm": corridor.get("width_mm"),
                     "nets": len(corridor.get("nets") or []), "fast": bool(corridor.get("fast"))}
            self.corridors.append(entry)
            self.say(f"corridor reserved: {entry['bus']} {entry['from']} -> {entry['to']} on {entry['layer']}, "
                     f"{entry['width_mm']} mm wide ({entry['nets']} nets{', fast' if entry['fast'] else ''})")

    # ------------------------------------------------------------------ L-703: the fan-out before the parts of the block
    def _fan_out_first(self, block: dict, loop) -> None:
        """The loop's call (`after_anchor`): `_fan_out_first_now` - and never the end of a run. Should the ways of a
        block not be found, every way of its anchor is given up, the log says why, and the block is placed as without
        the switch."""
        try:
            self._fan_out_first_now(block, loop)
        except Exception as error:                            # the switch must not cost a row its board
            anchor, model = block.get("anchor"), loop.model
            self.ways.pop(anchor, None)
            stale = [area for area in model.custom_keepouts
                     if area.get("rule") == "L-703" and anchor in (area.get("exempt") or ())]
            if stale:
                gone = {area.get("label") for area in stale}
                model.custom_keepouts[:] = [area for area in model.custom_keepouts if area.get("label") not in gone]
                for label in gone:
                    model.custom_exempt.pop(label, None)
                model.touch()
            self.say(f"{block.get('id')}: fan-out first NOT MADE - {type(error).__name__}: {str(error)[:90]}; the block is "
                     f"placed as without the switch L-703")

    def _fan_out_first_now(self, block: dict, loop) -> None:
        """HR-METHOD-03 as written (task B-508): the anchor of a block that is fanned out stands, no other part of the
        block does - every pin of it that has to leave the block gets its way out now (`ways_out`), and the placement
        model keeps the ways free: no pad of another part may stand in one. Called by the loop in every try of the
        block (the anchor may stand elsewhere than before); the ways of the try before are forgotten first."""
        anchor = block.get("anchor")
        model = loop.model
        self._forget_ways(anchor, model)
        if not self._fans_out(block) or anchor not in model.parts or not model.parts[anchor].placed:
            return
        supply = set(self.classes.get("supply_nets") or []) | set(self.classes.get("ground_nets") or [])
        own = set(block["parts"])
        pads = model.board.net_pads()

        def leaves(net: str) -> bool:                         # a signal with an end outside the block
            return net not in supply and any(pad.fp.ref not in own for pad in pads.get(net, []))

        rules = self.rules if self.rules is not None else getattr(loop, "rules", None)
        found = [way for way in ways_out(model, anchor, rules, loop.options.margin_mm) if leaves(way["net"])]
        kept = [way for way in found if way["area"] is not None]
        for way in kept:
            way["label"] = f"the way out of {way['pad']} ({way['net']}) that is kept free for its fan-out"
            model.custom_keepouts.append({"rule": "L-703", "zone": _Kept(way["area"], [way["layer"]], way["label"]),
                                          "flags": {"pad"}, "exempt": {anchor}, "label": way["label"]})
            model.custom_exempt[way["label"]] = {anchor}
        if kept:
            model.touch()
        self.ways[anchor] = kept
        short = [way for way in found if way["area"] is None]
        cut = [way for way in kept if way["free_mm"] < way["wanted_mm"] - 1e-6]
        self.say(f"{block['id']}: fan-out first - {len(found)} pins of {anchor} have to leave the block; a way out is kept "
                 f"free for {len(kept)} of them before any other part of the block is placed ({WAY_REACH_MM:.1f} mm straight "
                 f"from the pin, a track of its net with its clearance wide: no pad of another part may stand in it)"
                 + (f"; {len(cut)} of the ways are shorter - something stands there already" if cut else "")
                 + (f"; {len(short)} pins have less than {WAY_MIN_MM} mm free in front of them and get none "
                    f"({', '.join(way['pad'] for way in short[:8])})" if short else ""))

    def _forget_ways(self, anchor: str, model, keep: Optional[set] = None) -> int:
        """Give the ways out of `anchor` up - all of them, or all but those of the pads named in `keep`."""
        ways = self.ways.get(anchor) or []
        gone = {way["label"] for way in ways if keep is None or way["pad"] not in keep}
        if not gone:
            return 0
        model.custom_keepouts[:] = [area for area in model.custom_keepouts if area.get("label") not in gone]
        for label in gone:
            model.custom_exempt.pop(label, None)
        model.touch()
        left = [way for way in ways if way["label"] not in gone]
        if left:
            self.ways[anchor] = left
        else:
            self.ways.pop(anchor, None)
        return len(gone)

    def _hold_ways(self, router, board, block: Optional[dict] = None) -> int:
        """The ways out that are kept are copper of their nets in the router's fields (not on the board): tracks and
        vias of other nets keep their distance - the supply copper of the block's own capacitors first of all
        (public_devobordo: vias of GND and +3V3 stood 0.2 - 0.4 mm in front of four of the 13 pins without a way
        out). `board`: the filled copy the block is routed on. A way is cut where copper or a pad of another net
        stands on the copy by now; a pin that is joined to something has none. Which ways: `WAYS_HELD` - "first": those
        of the anchor of `block` alone (they are let go again before the general nets, `_let_ways_go`); "all": those of
        every IC, for the whole routing; "none": no way is held. -> the ways held. An error on the way (a field of the
        router that is not what this code knows): what was put in is taken out again, the log says why, and the block
        is routed without a hold -> 0."""
        if not self.ways or WAYS_HELD == "none":
            return 0
        before = None
        try:
            before = len(router.fields.extras)
            return self._hold_ways_now(router, board, block, before)
        except Exception as error:                            # the switch must not cost a block its routing: what was
            self._held_in = None                              # put in is taken out again, the block is routed without
            try:
                if before is not None and len(router.fields.extras) > before:
                    del router.fields.extras[before:]
                    from ..route import ripup as ripup_module
                    ripup_module.refresh(router)
            except Exception:
                pass
            self.say(f"{(block or {}).get('id', 'a block')}: the ways out could NOT be held in the router's fields - "
                     f"{type(error).__name__}: {str(error)[:90]}; it is routed without them")
            return 0

    def _hold_ways_now(self, router, board, block: Optional[dict], before: int) -> int:
        from shapely import STRtree
        from shapely.geometry import LineString
        index = router.fields.layer_index
        standing: Dict[str, tuple] = {}
        held = 0
        own = (block or {}).get("anchor")
        for anchor, ways in self.ways.items():
            if WAYS_HELD == "first" and anchor != own:
                continue
            fp = board.fp(anchor)
            if fp is None:
                continue
            by_name = {pad.name: pad for pad in fp.pads}
            for way in ways:
                pad, layer = by_name.get(way["pad"]), way["layer"]
                if pad is None or layer not in index or len(router.group_of(pad.net, pad)["items"]) > 1:
                    continue
                if layer not in standing:                     # (the part it belongs to, its net, its shape) on that layer
                    shapes = [(part.ref, other.net or "", other.polygon(layer)) for part in board.footprints
                              for other in part.pads if layer in (other.copper_layers or ())]
                    shapes += [("", track.net or "", track.shape) for track in board.tracks if track.layer == layer]
                    shapes += [("", via.net or "", via.shape) for via in board.vias if layer in via.layers]
                    shapes = [entry for entry in shapes if entry[2] is not None and not entry[2].is_empty]
                    standing[layer] = (shapes, STRtree([entry[2] for entry in shapes]) if shapes else None)
                shapes, tree = standing[layer]
                length = math.hypot(way["end"][0] - way["start"][0], way["end"][1] - way["start"][1])
                room = way["half_mm"] + way["clearance_mm"]
                near = [shapes[int(number)] for number in tree.query(LineString([way["start"], way["end"]]).buffer(room))] \
                    if tree is not None and length > 0 else []
                free = _free_along(way["start"], way["direction"], length, room,
                                   [shape for ref, net, shape in near if ref != anchor and net != way["net"]])
                if free < WAY_MIN_MM:
                    continue
                end = (way["start"][0] + way["direction"][0] * free, way["start"][1] + way["direction"][1] * free)
                router.fields.add_extra(LineString([way["start"], end]), way["half_mm"], way["net"], index[layer], index[layer])
                held += 1
        if held:
            self._held_in = (router, list(router.fields.extras[before:]))
        return held

    def _let_ways_go(self, router) -> int:
        """The ways that `_hold_ways` put into this router's fields are taken out again, and the router's indexes are
        built anew from its board (pcbx.route.ripup.refresh - what a rip-up does): from here on the ways are free
        room for every net, and the check of the pads that leave (pcbx.escape) reads the board as it is. Copper that
        was laid meanwhile stays. -> the ways let go (0: none were held in this router)"""
        owner, entries = self._held_in or (None, [])
        if owner is not router or not entries:
            return 0
        self._held_in = None
        mine = {id(entry) for entry in entries}
        router.fields.extras[:] = [entry for entry in router.fields.extras if id(entry) not in mine]
        from ..route import ripup as ripup_module
        ripup_module.refresh(router)
        return len(entries)

    def _say_let_go(self, block: dict, router) -> None:
        try:
            gone = self._let_ways_go(router)
        except Exception as error:                            # never the end of a run (see `_fan_out_first`)
            self._held_in = None
            self.say(f"{block['id']}: the ways could NOT be let go again - {type(error).__name__}: {str(error)[:90]}; in "
                     f"this block's router they stay copper of their nets")
            return
        if gone:
            self.say(f"{block['id']}: the {gone} ways are let go again before the other nets are laid - free room for "
                     f"every net from here on")

    def _say_over_the_limit(self, block: dict) -> None:
        """A capacitor that cannot keep both - its distance and the ways out of the IC's pins - is logged with its
        distance (task B-508): the capacitors of the block that stand over their limit, and the supply pins that have
        no capacitor inside theirs, each with the nearest capacitor of its net. Said once, when the block's turn is
        over, for the try that stands."""
        anchor = block.get("anchor")
        record = next((entry for entry in self.loop.records if entry.id == block["id"]), None)
        standing = record.standing if record is not None else None
        if standing is None:
            return
        why = f"no place inside the limit leaves the ways out of {anchor}'s pins free"
        capacitors = [part for part in standing.parts if part.placed and part.kind in ("decoupling", "bulk", "bridge_cap", "load_cap")]
        for part in capacitors:
            if part.faulty:
                measured = "; ".join(f"{key} {value:.2f} mm" for key, value in sorted((part.measured or {}).items())
                                     if isinstance(value, (int, float)))
                self.say(f"{block['id']}: {part.ref} ({part.kind}) stands over its limit - {measured or 'no distance measured'} - {why}")
        board = self.loop.model.board
        pins = {pad.name: pad for pad in board.fp(anchor).pads} if board.fp(anchor) is not None else {}
        for name in standing.open_pins:
            pin = pins.get(name)
            if pin is None:
                continue
            nearest = None
            for part in capacitors:
                for pad in board.fp(part.ref).pads:
                    if pad.net == pin.net:
                        distance = float(pad.polygon().distance(pin.polygon()))
                        if nearest is None or distance < nearest[0]:
                            nearest = (distance, part.ref)
            self.say(f"{block['id']}: supply pin {name} ({pin.net}) has no capacitor inside its distance - "
                     + (f"the nearest one of its net, {nearest[1]}, stands {nearest[0]:.2f} mm away" if nearest
                        else "no capacitor of its net stands in the block") + f" - {why}")

    # ------------------------------------------------------------------ the routing of a block
    def _poses(self, block: dict) -> tuple:
        parts = self.loop.model.parts
        return (block["id"],) + tuple((ref, parts[ref].pose) for ref in sorted(block["parts"]) if ref in parts)

    def _budget(self, block: Optional[dict] = None) -> Tuple[float, bool]:
        """(seconds this block may route, any time is left at all). The time the blocks have left is shared by the
        number of NETS each block still to come has to route - the controller's block of a small board holds nine
        tenths of the nets (public_rp2040_minimal: 49 of 51; with equal shares its routing ran out of time with 40
        connections not even tried)."""
        settings = self.settings
        left = self._left()
        if left is None:
            return settings.block_seconds, True
        if left <= 0:
            return 0.0, False
        plan = self.loop.plan

        def weight(block_id: str) -> int:
            entry = plan.block.get(block_id) or {}
            return 1 + len(entry.get("internal_nets") or []) + len(entry.get("external_nets") or [])

        to_come = [block_id for block_id in plan.blocks.get("order") or [] if block_id not in self._closed]
        total = sum(weight(block_id) for block_id in to_come)
        if block is not None and block.get("id") in to_come and total > 0:
            share = settings.route_share * left * weight(block["id"]) / total
        else:
            share = settings.route_share * left / max(1, len(to_come))
        return max(settings.block_seconds_min, min(settings.block_seconds_max, share)), True

    def _rules_of(self, board):
        from ..designrules import Rules
        return Rules(board, self.project.pro, self.project.dru)

    def _region_nets(self, router, plan: Optional[dict], rules: Optional[dict]) -> List[str]:
        """Supply nets that get their region in the final routing: above REGION_MIN_A on a board with a power layer,
        and no zone of the net on that layer yet (pcbx.route.critical step 1, pcbx.route.power.ensure_region)."""
        layer = (plan or {}).get("power_layer")
        if not layer or len(router.layers) < 4:
            return []
        nets = self.classes.get("nets") or {}
        have = {zone.net for zone in router.board.copper_zones if layer in zone.layers}
        out = []
        for net, entry in ((rules or {}).get("nets") or {}).items():
            if not entry.get("amps") or net in have:
                continue
            if (nets.get(net) or {}).get("class") in ("power_rail", "high_current") and float(entry["amps"]) > REGION_MIN_A:
                out.append(net)
        return sorted(out)

    def _route_block(self, block: dict, loop) -> dict:
        key = self._poses(block)
        cached = self._cache.get(key)
        if cached is not None:                                # the same block at the same place again: the loop took a
            self._relay(cached)                               # later try back - its copper is laid again as it was
            self.routes[block["id"]] = cached
            return cached.as_dict()
        self._tries[block["id"]] = self._tries.get(block["id"], 0) + 1
        begun = time.perf_counter()
        done = self._route_now(block, loop)
        done.seconds = time.perf_counter() - begun
        self.router_seconds += done.seconds
        if getattr(loop, "in_a_hurry", False):                # D-208: the block was placed in a hurry (the time limit was
            done.hurried, done.ok = True, False               # near) - its copper may stand, the block is never locked
        if getattr(loop, "not_measured", False):              # HR-METHOD-06, B-504R: nor is a block without its measure
            done.unmeasured, done.ok = True, False
        settings = self.settings
        left = self._left()
        done.retry = (not done.ok and not done.out_of_time and self._tries[block["id"]] < settings.route_tries
                      and (left is None or left > settings.retry_factor * done.seconds))
        self._cache[key] = done
        self.routes[block["id"]] = done
        number = self._tries[block["id"]]
        said = f"{done.routed} of {done.connections} connections routed ({done.nets} nets, {done.tracks} tracks, {done.vias} vias)"
        if done.later:
            said += f"; {len(done.later)} supply nets wait for their region ({', '.join(done.later[:4])})"
        if done.leaving:
            said += f"; {done.leaving} pads still leave the block, {len(done.boxed)} of them boxed in"
        if done.lost:
            said += f"; {len(done.lost)} reserved pins lost their site ({', '.join(done.lost[:4])})"
        if done.note:
            said += f"; {done.note}"
        self.say(f"{block['id']}: routed, try {number} - {said} ({done.seconds:.1f} s of {done.budget:.0f} s)")
        return done.as_dict()

    def _filled(self, block: dict, loop):
        """The board as it stands now - every part where the model has it, the copper of the blocks before this one -
        written with KiCad's own moves and KiCad's FILL into a folder of its own and read again. The router needs
        the fill: what the pours join already, the thermal spokes it has to leave free, the reference copper under
        the fast nets (pcbx.route.core)."""
        from ..board import Board
        self._fills += 1
        name = "".join(letter if letter.isalnum() or letter in "-_" else "_" for letter in block["id"])
        folder = self.work_dir / f"{self._fills:03d}_{name}"
        begun = time.perf_counter()
        path = filled_copy(loop.model.board, self.fills_as, folder)
        board = Board.load(path)
        board.seed_uuids(f"{self.seed}/{self._fills}")
        self._last_fill = time.perf_counter() - begun
        self.fill_seconds += self._last_fill
        return board

    def _route_now(self, block: dict, loop) -> BlockRoute:
        from ..route.backends import own as own_module
        from ..route.core import Router
        from ..route.critical import route_critical
        done = BlockRoute(block=block["id"])
        budget, any_time = self._budget(block)
        done.budget = budget
        prepare = self._last_fill + self._last_build          # what KiCad's fill and the router's fields cost last time
        if not any_time or (self.time_limit_s is not None and budget < 2.0 * prepare):
            done.out_of_time = True
            done.note = "no time left for its routing" if not any_time else \
                f"no time left to fill and route it ({budget:.0f} s; the fill and the router's fields take {prepare:.0f} s)"
            return done
        if self._memory_over():
            done.out_of_time = True                           # no other place is tried for the routing's sake either
            done.note = (f"not routed here: the process holds {self.memory_stopped_at:.0f} MB, more than the "
                         f"{self._memory_limit():.0f} MB the blocks may take")
            return done
        deadline = time.perf_counter() + budget

        def time_left() -> float:
            return deadline - time.perf_counter()

        board = self._filled(block, loop)                     # a COPY: what is laid on it is laid again on the model's board
        plan, rules = loop.layer_plan, loop.rules             # the loop's own when none were handed in
        begun = time.perf_counter()
        router = Router(board, self._rules_of(board), rules, plan, in_pad=self.in_pad)
        self._last_build = time.perf_counter() - begun
        router.keep_out_crystals(self.classes)
        # B-413 (HR-SI-05; v1's B-351): the noisy nets keep 3.0 mm from the pads of the sensitive parts that stand when this
        # block is routed - asked, and said, only where there is such a part and such a net (pcbx.route.noise)
        kept_off = keep_noise_off(router, self.classes, [ref for ref in loop.model.movable if loop.model.is_placed(ref)])
        if kept_off and router.noise_off.parts != self._noise_said:
            self._noise_said = router.noise_off.parts
            self.say(f"{block['id']}: {router.noise_off.said}")
        router.need_reference(self.classes)
        held = self._hold_ways(router, board, block)          # L-703: the ways out of fanned-out pins (none without the switch)
        if held:
            self.say(f"{block['id']}: {held} ways out of pins that have not left yet are held free in the router's fields"
                     + (" while the nets that are laid first are laid (the supplies of the block among them)"
                        if WAYS_HELD == "first" else ""))
        fields, grid = router.fields, router.grid

        # the anchors of blocks to come stand on a place that is only KEPT for them (the floor plan of the loop): when
        # their turn comes they may take another one. Their pads are obstacles here, not ends - copper laid to them
        # would be left behind (public_rp2040_minimal: a +3V3 track to the regulator's kept place, joined to nothing
        # after the regulator had moved 1 mm; the next block's router stopped on it)
        waiting = set(getattr(loop, "reserved", None) or ()) - set(block["parts"])

        def stands(pad) -> bool:
            if pad.fp.ref in waiting:
                return False
            ix, iy = grid.cell(*pad.pos)
            return grid.inside(ix, iy) and bool(fields.inside[iy, ix])

        pads = board.net_pads()
        away: Dict[str, int] = {}                             # net -> pads of it that have no place yet
        for net, members in pads.items():
            for pad in members:
                if pad.copper_layers and not stands(pad):
                    router.held.setdefault(net, {})[pad.name] = ("a place is only kept for its part" if pad.fp.ref in waiting
                                                                 else "its part has no place yet")
                    away[net] = away.get(net, 0) + 1
        wait = set(self._region_nets(router, plan, rules))
        names = sorted(set(block.get("internal_nets") or []) | set(block.get("external_nets") or []))
        done.later = [net for net in names if net in wait]
        nets = [net for net in names if net not in wait
                and sum(1 for pad in pads.get(net, []) if pad.copper_layers and stands(pad)) >= 2]
        done.nets = len(nets)
        stopped = ""
        if nets:
            try:
                critical = route_critical(router, self.classes, time_left, only=nets)
                rest = [net for net in nets if net not in critical["nets"]]
                if WAYS_HELD == "first":                     # L-703: the first nets are laid - the ways are free room again
                    self._say_let_go(block, router)
                if rest and time_left() > 0:
                    if self.settings.retry_list:
                        own_module.lay(router, rest, time_left)
                    else:
                        router.route_all(rest, time_left=time_left)
            except Exception as error:                        # the router is another module: one block it cannot take
                stopped = f"{type(error).__name__}: {str(error)[:90]}"          # is not the end of the run
                done.note = f"the router stopped with {stopped}"
        if WAYS_HELD == "first":                             # ... also when nothing was routed or the router stopped: the
            self._say_let_go(block, router)                  # check of the pads that leave reads the board as it is
        # copper that joins no pad by copper alone (a trunk laid inside a pour that nothing was joined to): the router
        # of the next block finds a group without a pad there, and where the pour is cut it is a dangling track
        live = {item.uuid for item in list(board.tracks) + list(board.vias)}
        orphans = self._orphans(board, [item for item in router.laid if item.uuid in live])
        for item in orphans:
            board.remove(item)
        if orphans:
            done.note = "; ".join(filter(None, [done.note, f"{len(orphans)} pieces of copper that joined no pad taken off again"]))
        # what stands of it on the copy (a rip-up takes some back) is laid on the board of the model, piece by piece
        target = loop.model.board
        live = {item.uuid for item in list(board.tracks) + list(board.vias)}
        for item in router.laid:
            if item.uuid not in live:
                continue
            if type(item).__name__ == "Track":
                done.tracks += 1
                done.copper.append({"kind": "track", "net": item.net, "layer": item.layer, "start": tuple(item.start),
                                    "end": tuple(item.end), "width": item.width, "locked": bool(item.locked)})
            else:
                done.vias += 1
                done.copper.append({"kind": "via", "net": item.net, "at": (item.x, item.y), "size": item.size,
                                    "drill": item.drill, "layers": tuple(item.layer_pair) if item.layer_pair else None,
                                    "locked": bool(item.locked)})
        done.uuids = [item.uuid for item in self._lay(target, done.copper)]
        unfinished = set()
        for net in nets:
            result = router.results.get(net)
            if result is None:                                # the time ran out before its turn (or the router stopped)
                try:
                    groups = len(router.groups(net))
                except Exception:
                    groups = 2
                if groups > 1:
                    done.connections += groups - 1
                    done.open += groups - 1
                    if stopped:
                        done.open_nets[net] = f"the router stopped before this net ({stopped})"
                    else:
                        done.open_nets[net] = "the block's time for routing ran out before this net"
                        done.out_of_time = True
                    unfinished.add(net)
                continue
            done.connections += int(result.get("connections") or 0)
            done.routed += int(result.get("routed") or 0)
            still = int(result.get("open") or 0)
            if still:
                done.open += still
                done.open_nets[net] = str((result.get("reasons") or ["no reason given"])[0])
                unfinished.add(net)
        # HR-METHOD-06: the pads of the block that still have to leave it
        if self.settings.escape:
            own = set(block["parts"])
            leave = []
            for net in names:
                if net not in unfinished and not away.get(net) and net not in wait:
                    continue                                  # every end of it stands and is joined
                for pad in pads.get(net, []):
                    if pad.fp.ref in own and pad.copper_layers and stands(pad) and len(router.group_of(net, pad)["items"]) <= 1:
                        leave.append(pad)
            checker = escape_module.Escape(board, self.classes, rules, plan, project_rules=router.rules,
                                           nets=[], fields=fields)
            done.entries = checker.leaving(leave)
            done.leaving = len(done.entries)
            done.boxed = sorted(entry["pad"] for entry in done.entries if not entry["ok"])
            done.lost = self._lost(block, board, router, checker)
        done.ok = done.faults == 0 and not done.out_of_time
        self._memory_over()                                   # the peak with this block's router still alive
        return done

    @staticmethod
    def _memory_limit() -> float:
        from ..route import run as route_run
        try:
            return float(os.environ.get("PCBX_MEMORY_LIMIT_MB") or route_run.MEMORY_LIMIT_MB)
        except ValueError:
            return float(route_run.MEMORY_LIMIT_MB)

    def _memory_over(self) -> bool:
        """Does the process hold more memory than the routing of blocks may take (the limit of the last stage,
        pcbx.route.run.MEMORY_LIMIT_MB / PCBX_MEMORY_LIMIT_MB; the PC ends a process above 3 GB, D-148)? Once over,
        the blocks that follow are placed and left to the final routing.
        v2 (task A-010, switch V2-PLACE-NO-MEMORY-STOP; decision D-004 of the v2 swarm: no memory rules): with the
        switch on the answer is always NO - what the process holds is measured and reported (`memory_peak_mb`) and
        no block's routing is given up for it."""
        if self.memory_stopped_at is not None:
            return True
        from ..route import run as route_run
        gc.collect()                                          # the router of the block before this one is garbage by now
        held = route_run.working_set_mb()
        if held is None:
            return False
        self.memory_peak_mb = max(self.memory_peak_mb, held)
        if improve.on(MEMORY_SWITCH):                         # a measure, never a stop
            return False
        if held > self._memory_limit():
            self.memory_stopped_at = held
            self.say(f"memory: the process holds {held:.0f} MB, more than the {self._memory_limit():.0f} MB the blocks may "
                     f"take: the blocks from here on are placed and left to the final routing")
            return True
        return False

    @staticmethod
    def _orphans(board, items: Sequence[object]) -> List[object]:
        """Those of `items` (tracks and vias of one board) that no copper joins to a pad - pours left out."""
        mine = {item.uuid for item in items}
        seen: set = set()
        out: List[object] = []
        for item in items:
            if item.uuid in seen:
                continue
            joined = list(board.connected_items(item, with_zones=False)) + [item]
            copper = {other.uuid: other for other in joined if type(other).__name__ in ("Track", "Via")}
            seen.update(copper)
            if not any(type(other).__name__ == "Pad" for other in joined):
                out.extend(other for uuid, other in copper.items() if uuid in mine)
        return out

    @staticmethod
    def _lay(board, copper: Sequence[dict]) -> List[object]:
        """Lay pieces of copper on a board as they were laid before (nothing is checked: they were, where they come from)."""
        items = []
        for piece in copper:
            if piece["kind"] == "track":
                items.append(board.add_track(piece["net"], piece["layer"], piece["start"], piece["end"], piece["width"],
                                             locked=piece["locked"]))
            else:
                items.append(board.add_via(piece["net"], piece["at"], piece["size"], piece["drill"], piece["layers"],
                                           locked=piece["locked"]))
        return items

    def _lost(self, block: dict, board, router, checker) -> List[str]:
        """Reserved pins of earlier blocks (HR-METHOD-03) that stand near this block and have no way out any more.
        `board`: the filled copy the block was routed on."""
        if not self.reserved:
            return []
        near = self.settings.reserved_near_mm
        own = set(block["parts"])
        boxes = [fp.bbox() for fp in board.footprints if fp.ref in own]
        if not boxes:
            return []
        x0 = min(box[0] for box in boxes) - near
        y0 = min(box[1] for box in boxes) - near
        x1 = max(box[2] for box in boxes) + near
        y1 = max(box[3] for box in boxes) + near
        by_name = {pad.name: pad for fp in board.footprints if fp.ref not in own for pad in fp.pads}
        asked = []
        for name in sorted(self.reserved):
            pad = by_name.get(name)
            if pad is None or not (x0 <= pad.pos[0] <= x1 and y0 <= pad.pos[1] <= y1):
                continue
            if len(router.group_of(pad.net, pad)["items"]) > 1:
                continue                                      # it has left: joined by copper now
            asked.append(pad)
        return sorted(entry["pad"] for entry in checker.leaving(asked) if not entry["ok"])

    def _relay(self, done: BlockRoute) -> None:
        """Lay the copper of a try again exactly as it was (the board is in the state it was routed in)."""
        done.uuids = [item.uuid for item in self._lay(self.loop.model.board, done.copper)]
        self.say(f"{done.block}: the copper of the try that stands is laid again ({done.tracks} tracks, {done.vias} vias)")
