"""
pcbx.place.run - `python -m pcbx place <project>` and `python -m pcbx all <project>` end to end (task B-502;
swarm/INTERFACES.md 0.1, 3, 5.6).

    command_all(run)        the stage behind `pcbx all`: layer plan and rules, then the blocks one after the other -
                            place, route, lock (pcbx.place.placer) -, then the routing of what the blocks left
                            (pcbx.route.run.lay); what the benchmark runs on its place rows
    command_place(run)      the same without the last step: the nets between the blocks stay open, each with its row
                            in open_nets.csv - a board for `pcbx route` to finish
    place(project_copy, classes=None, rules=None, options=None) -> RunResult       from Python (pcbx.place.place)

What the stage does, in this order (the lines of the run's log.txt follow it: HR-METHOD-01 ... 07, CASE-020):
  1. classes, currents, LAYER PLAN and rules of the working copy (pcbx.classify, pcbx.layerplan, pcbx.rules), written
     to the run folder; the net classes and custom rules of pcbx into the copy's project files (pcbx.rules.emit).
     No part is placed without a layer plan (HR-METHOD-02).
  2. the blocks (pcbx.place.blocks -> blocks.json): what is placed, routed and locked together, the controller first,
     and the corridors of the buses.
     Where the project counts KiCad's library comparison as an error, KiCad is asked once which poses of which
     footprint would add such a finding (pcbx.place.poses, ruling N-027); the placement model closes them.
  3. the block placer (pcbx.place.placer.Placer): MCU fan-out, corridors, then block by block - place, route, look
     at the escapes, lock. It works in memory on the board of the copy.
  4. the board is written with KiCad's own moves (pcbx.board.Board.save) - parts and the copper of the blocks -,
     silkscreen texts that KiCad's DRC now finds on a pad or on another part are hidden where the project counts
     that as an error (pcbx.place.silk), and the JUDGE of the run is asked about the board (pcbx.run.Run.judge: the
     hard-rule gate, KiCad's fill and DRC). What it finds is answered and it is asked again (`_prejudge`): a starved
     thermal relief gets a manual spoke (pcbx.place.mend), copper of a block that the judge names is taken off net
     by net, a part whose finding nothing else answers is taken back to where the input has it. What stands then
     is the board the routing goes on from.
  5. `pcbx all`: pcbx.route.run.lay(run, moved_parts) routes what is left, asks the judge, logs every open
     connection and names the candidate. `pcbx place`: the same call with the nets of the blocks only.
     A run whose placed board the judge had accepted never ends without a board: where the last stage ends on a
     board the judge refuses, the placed board as it was accepted is the result (`_the_accepted_board_instead`).
     And a run that has had NO accepted placed board (task B-512): there the result is the board as it came, byte
     for byte, with exit 1 - nothing of the run is in it, and the run says so (`_the_board_as_it_came_instead`).
     v2, task A-121 (D-065; behind V2-PLACE-NEVER-NO-BOARD): THE RUN ENDS ON ITS BOARD WITHIN ITS TIME. What one
     judgement of the placed board took is handed to the last stage (`options["judgement_s"]`: it holds back its last
     judgement, a mend and a second one from its first second - not five checks of the board before a part was
     placed); where the time left does not hold that end beside some copper the last stage is NOT STARTED and the
     accepted placed board is the result (`_plan_of_the_last_stage`); and a last stage that gives back the board it
     was given ends the run on the placed board as it was accepted AT ONCE - those very bytes are not judged a second
     time under the stage's promise (`_the_accepted_board_at_once`; system76_launch.place, 2026-12-09: 114 s were
     left, that judgement takes 235 s, the runner ended the run in it - no board after an hour).
  6. the run frame publishes through pcbx.run.Run.finish() - never this module.

`--time-limit`: the blocks get `BLOCK_SHARE` of it, the judgement of step 4 and the routing of step 5 the rest (the
route stage holds back what its own last judgement needs).
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from .. import classify as classify_module, improve, kicad, layerplan as layerplan_module, rules as rules_module
from ..board import Board
from ..project import Project
from ..rules import currents as currents_module
from ..run import Run, need_outline, sha256_of, write_json
from . import placer as placer_module
from . import poses as poses_module
from . import silk as silk_module
from .blocks import blocks as blocks_of          # the function (pcbx.place.blocks is the function too: INTERFACES 3)

BLOCK_SHARE = 0.5               # of --time-limit: placing and routing the blocks (ASSUMED; the rest is the final routing)
PREJUDGE_ROUNDS = 8             # how often the judge is asked about the placed board (each refusal is answered once)
PREJUDGE_MIN_LEFT_S = 60.0      # with less time left than this (and a limit) the judge is not asked before the routing
PREJUDGE_FITS = 3.0             # ... or than this many times the judge's last answer (ASSUMED: this one, the answer to it, the end)
TAKEN_BACK_SHARE = 0.05         # at most this share of the placed parts (and at least 2) is taken back for the judge (ASSUMED)
TAKEN_BACK_PADS = 2             # ... and only parts with no more pads than this: on a larger part other parts hang (a
#                                 FET that is taken back leaves its gate resistor 14 mm from "its FET": HR-PWR-03, measured
#                                 on esc_rev1)
# task B-510, in force without a switch (the owner's order of 2026-12-03 19:46, D-310): the last stage always starts
# from an ACCEPTED placed board - where nothing else answers the judge, parts are taken back (THE LAST RESORT) - and a
# run that has had an accepted placed board never ends without a board (`_the_accepted_board_instead`)
LAST_RESORT_ANSWERS = 3         # the last resort: in at most this many steps, each judged (ASSUMED: the parts whose place
#                                 the finding points at; every part that touches the fill it names; ALL parts - the board
#                                 as it came is what the judge compares with)
SPLIT_SLACK_MM = 0.05           # ... a pad parts two pieces of a fill when it comes this near both, beyond the zone's
#                                 clearance and least width (ASSUMED: KiCad's fill is cut back by both)
KEEPOUT_ON_FILL_MM2 = 0.01      # ... a pour keep-out lies on a fill from this much shared area on (ASSUMED: a tenth of
#                                 the 0.1 mm2 the judge lets a plane lose in one piece)
STARVED_BY_BLOCKS = "L-735"     # the switch of task B-511 (pcbx.improve; off by default): a pad the copper of the blocks
#                                 starves NEWLY - by its name, against the input - is answered before the last stage
STARVED_ANSWERS = 2             # ... in at most this many answers, each judged (ASSUMED: one for every pad the judged
#                                 board names, one more for what the first left; a judgement takes 15 - 200 s)
ISLAND_TOUCH_MM = 0.02          # ... the piece of a pour that comes this near a pad is the one its spokes end on
STITCH_STEP_MM = 0.1            # ... the grid on which a place for a stitching via is looked for inside it (ASSUMED)
STITCH_POINTS = 2000            # ... and how many places are asked of the router's exact check at most (ASSUMED)
# task B-512, without a switch (a repair of the same worst end, D-328): where NO placed board of the run was accepted and
# the last stage ends on a board the judge refuses, the result is the board as it came (`_the_board_as_it_came_instead`)
NOTHING_OF_THIS_RUN = "NOTHING OF THIS RUN IS IN THE RESULT"      # said in the log, report.md, run.json and deviations.csv
# task B-357, behind pcbx.improve.on("L-755") (off by default): the ground planes the last stage promises the judge are
# measured on the PLACED board as well as on the board as it came (`_promise_on_the_placed_board`)
PROMISE_ON_THE_PLACED_BOARD = "L-755"
# findings no placement decides: KiCad compares a footprint with its library copy, a text with the size rules ...
# (lib_footprint_mismatch comes and goes with the ROTATION of a part: esc_rev1, TO-252-2 at a quarter turn)
BLIND_PREFIXES = ("lib_", "text_", "footprint_", "missing_footprint", "extra_footprint", "duplicate_footprints", "net_conflict",
                  "unresolved_variable", "invalid_outline", "malformed_courtyard")
# v2, task A-011 (v1's B-345, prepared there and never judged; the sister of B-342 in pcbx.route.run), behind
# pcbx.improve.on("V2-PLACE-FIXED-ORDER"): the placement walks KiCad's findings in an order of pcbx's own (`_ordered`)
FIXED_ORDER = "V2-PLACE-FIXED-ORDER"
# v2, task A-121 (D-065), behind pcbx.improve.on("V2-PLACE-NEVER-NO-BOARD"): a place row ends on its board within its time
# (the module text, step 5) - `_plan_of_the_last_stage`, `_the_accepted_board_at_once`
NEVER_NO_BOARD = "V2-PLACE-NEVER-NO-BOARD"
LAST_STAGE_WORTH_S = 60.0       # ... the last stage is started where at least this much is left for its copper beside its
#                                 own end (ASSUMED: its fill and its fields alone take half a minute on a large board)
END_ROUNDS = 3.0                # ... and its end is counted as the stage itself counts it once it has seen a judgement
END_EXTRA_S = 30.0              #     (pcbx.route.run._Clock.learn: the last judgement and room for one more after refused
END_MOST_OF_THE_LIMIT = 0.5     #     copper was taken off - 3 judgements + 30 s, at most half of the limit)


def _blind(kind: str) -> bool:
    return str(kind).startswith(BLIND_PREFIXES)


def command_place(run: Run) -> None:
    _stage(run, finish=False)


def command_all(run: Run) -> None:
    _stage(run, finish=True)


def _stage(run: Run, finish: bool) -> dict:
    project = run.work
    need_outline(project.board())           # task B-372: no part is placed without ONE closed outline (NoOutline, exit 5)
    options = run.options
    seed = int(options.get("seed") or 0)
    owner = classify_module.user_file(project)[0].get("manufacturing")
    owner = dict(owner) if isinstance(owner, dict) else None
    profile = (owner or {}).get("profile") or options.get("profile") or "jlcpcb"
    judged_as = owner or profile
    # B-358 (BUILDER-B): the owner's word has a third value, `tabs` (N-029). It is no `true` for the placer, with the
    # switch L-756 on or off: a part it moves has no fill round its pads yet, and a tab is measured in its fill
    from ..route import tabs as tabs_module
    in_pad = tabs_module.plain(owner)
    limit = options.get("time_limit")

    # 1. what the board is and what its nets need: the layer plan comes before the first part
    with run.stage("rules"):
        classes = options.get("classes") or classify_module.classify_nets(project)
        currents = currents_module.estimate(project, classes)
        plan = layerplan_module.plan(project, classes)
        if not (plan or {}).get("layers"):
            raise RuntimeError("no layer plan: no part is placed without one (HR-METHOD-02)")
        rules = options.get("rules") or rules_module.derive(project, classes, currents, profile, plan=plan)
        rules_module.emit(project, rules)
        run.wrote(write_json(run.out / "classes.json", classes))
        run.wrote(currents_module.write(currents, run.out / "currents.yaml"))
        run.wrote(layerplan_module.write(plan, run.out / "layer_plan.json"))
        run.wrote(write_json(run.out / "rules.json", rules))
    in_force = Project.open(project.pcb_path)                  # the copy with the rules of pcbx in its project files

    # 2. the blocks
    with run.stage("blocks"):
        blocks = blocks_of(in_force, classes)
        run.wrote(write_json(run.out / "blocks.json", blocks))
    order = blocks.get("order") or []
    run.log(f"place: {len(order)} blocks in this order: {', '.join(order[:12])}{' ...' if len(order) > 12 else ''}; "
            f"{len(blocks.get('corridors') or [])} corridors; {len(blocks.get('fixed') or [])} fixed parts")

    # 2b. the poses KiCad's library comparison does not accept (asked once per project; only where the project counts
    #     `lib_footprint_mismatch` as an error - N-027): the placement model closes them
    closed_note = None
    if poses_module.judged(in_force):
        with run.stage("library comparison by pose"):
            asked = poses_module.ask(in_force, log=run.log)
        closed = asked["closed"]
        closed_note = {"parts": len(closed), "poses": sum(len(found) for found in closed.values()),
                       "named_as_the_board_came": len(asked["input"]), "kicad_jobs": asked["jobs"], "asked_in_s": asked["seconds"],
                       "by_part": {ref: [f"{side}/{rot:g}" for side, rot in found] for ref, found in sorted(closed.items())}}
        run.log(f"library comparison: this project counts lib_footprint_mismatch as an error; KiCad names {len(asked['input'])} "
                f"footprints as the board came, and {closed_note['poses']} poses of {closed_note['parts']} parts would add one - "
                f"they are closed to the placer" + (f" ({', '.join(sorted(closed)[:10])}{' ...' if len(closed) > 10 else ''})" if closed else ""))

    # 3. block by block: place, route, lock
    stage_limit = None
    if limit is not None:
        stage_limit = max(1.0, BLOCK_SHARE * float(run.time_left() or 0.0))
    with run.stage("blocks: place, route, lock"):
        placer_class = placer_module.Placer
        if improve.on("V2-BUNDLE-ESCAPE"):
            # A-110 (F1-6; off by default): the anchor of a block whose pins stand too close for a track to turn beside
            # its neighbour gets its BUNDLE out of the part - its ground kept free before the block's other parts are
            # placed, its copper laid with the block's router (pcbx.place.bundled, pcbx.bundle)
            from .. import bundle as bundle_module
            from . import bundled as bundled_module
            placer_class = bundled_module.Placer
        placer = placer_class(in_force, classes, rules, plan, blocks, log=run.log, time_limit_s=stage_limit,
                              seed=seed, in_pad=in_pad, work_dir=run.scratch("blocks"), fills_as=run.project)
        result = placer.run()
    bundles = []                                               # what pcbx.bundle.escape said per part (block copper already)
    if improve.on("V2-BUNDLE-ESCAPE"):
        bundles = list(getattr(placer, "bundles", {}).values())

    # 3b. the thermal reliefs as the placement left them (pcbx.place.thermal; only where the project counts a
    #     starved one as an error): the pads that may still have fewer spokes than the project asks for
    thermal_note = thermal_reliefs(getattr(result.outcome.model, "thermal", None))
    if thermal_note is not None:
        may, tied = thermal_note["may_starve_after_the_placement"], thermal_note["tied_pads_that_may_starve"]
        run.log(f"thermal reliefs: this project counts a relief with fewer than {thermal_note['minimum_spokes']} spokes as an "
                f"error; {thermal_note['pads_with_a_thermal_relief']} pads are joined to a pour by one "
                f"({thermal_note['zone_layers']} zone layers); a place that would starve one was closed to the placer; after "
                f"the placement (judged without the copper of the blocks) {len(may)} may starve"
                + (f" ({', '.join(may[:8])}{' ...' if len(may) > 8 else ''})" if may else "")
                + (f"; {len(tied)} more are tied to their partner by a rule distance and joined by a track of their own "
                   f"({', '.join(tied[:6])}{' ...' if len(tied) > 6 else ''})" if tied else ""))

    # 4. the board as a file: KiCad's own moves, the copper of the blocks - and the judge's word on it
    with run.stage("the placed board"):
        folder = run.scratch("placed")
        kicad.copy_project_context(project.dir, folder, project.name)      # KiCad moves the parts with the project beside the board
        placed = placer.save(folder / project.pcb_path.name)
        run.wrote(write_json(run.out / "placement.json", {**result.as_dict(), "loop": result.outcome.as_dict()}))
        outcome = result.outcome.as_dict()
        _deviations(run, result)
    laid = result.laid
    with run.stage("silkscreen"):
        placed = _silk(run, in_force, placed, result.moved)
    with run.stage("the judge on the blocks"):
        anchors = [block.get("anchor") for block in blocks.get("blocks") or [] if block.get("anchor")]
        placed, laid, moved, judged = _prejudge(run, in_force, placed, laid, result.moved, classes, currents, judged_as,
                                                seed, keep=anchors, rules=rules)
    # B-510 (2): the placed board AS THE JUDGE ACCEPTED IT - the file, the copper of this run on it (the blocks', a
    # manual spoke, a stitching via) and the parts that stand moved: what the judge was asked about, word for word
    accepted = None
    if judged.get("accepted") is True:
        accepted = {"board": Path(placed), "moved_parts": list(moved), "classes": classes, "currents": currents,
                    "new_items": {"tracks": list(laid["tracks"]), "vias": list(laid["vias"]), "zones": []},
                    "profile": judged_as, "manual_spokes": [entry["pad"] for entry in judged.get("manual_spokes") or []]}
    shutil.copyfile(placed, project.pcb_path)                  # the working copy now holds the placed board
    back = [entry["ref"] for entry in judged["parts_taken_back"]]
    # B-512: the parts this run was to place - every one of them is NOT PLACED where the result is the board as it came
    try:
        to_place = sorted({part.ref for part in result.outcome.parts()} | set(result.moved) | set(outcome["unplaced"]))
    except Exception:                                          # the placer's own list cannot be read: what it moved
        to_place = sorted(set(result.moved) | set(back))
    not_locked = _not_locked(result.blocks)
    measured = outcome.get("measured") or {}
    run.fact(placement={"blocks": len(result.blocks), "locked": sum(1 for entry in result.blocks if entry["locked"]),
                        "not_locked": not_locked,
                        # the summary of the blocks (B-504R): how many were placed without their measure, sets or
                        # second try - also when none was - and which
                        "without_measure_sets_or_second_try": {
                            "count": len(measured.get("without_measure_sets_or_second_try") or []),
                            "of": measured.get("with_parts_to_place", 0),
                            "blocks": list(measured.get("without_measure_sets_or_second_try") or []),
                            "said": measured.get("said", "")},
                        "placed_in_a_hurry": [entry["id"] for entry in result.blocks if entry.get("placed_in_a_hurry")],
                        "without_their_measure": list(measured.get("without_their_measure") or []),
                        "measured_after_the_block": outcome.get("measured"),
                        "placed": outcome["placed"] - len(back), "to_place": outcome["to_place"],
                        "unplaced": sorted(set(outcome["unplaced"]) | set(back)),
                        "over_a_limit": outcome["over_a_limit"], "break_a_hard_rule": outcome["break_a_hard_rule"],
                        "tracks_of_the_blocks": len(laid["tracks"]), "vias_of_the_blocks": len(laid["vias"]),
                        "fan_out": result.fan_out, "corridors": result.corridors,
                        "the_judge_on_the_blocks": judged, "closed_poses": closed_note,
                        "thermal_reliefs": thermal_note, "seconds": round(result.seconds, 1)})
    if outcome.get("mounting_holes"):                           # B-374: only where the board has such parts
        run.fact(mounting_holes=[{key: entry.get(key) for key in ("ref", "why", "where", "name", "place", "from_the_box_mm")}
                                 for entry in outcome["mounting_holes"]])
    _report(run, result, outcome, laid, judged, closed_note, thermal_note)

    # 5. what is left: the nets between the blocks, the supply regions, the retry list - and the judge
    from ..route import run as route_run
    options["classes"], options["rules"] = classes, rules
    if not finish:
        own = sorted({net for block in blocks.get("blocks") or []
                      for net in (block.get("internal_nets") or [])})
        if own:
            options["nets"] = own
            run.log(f"pcbx place: the last stage lays only the {len(own)} nets inside the blocks; the nets between the "
                    f"blocks stay open for `pcbx route`")
    _promise_on_the_placed_board(options, plan, moved, run.log)      # L-755 (off by default): where the stage measures its promise
    ways_out = None
    if improve.on("V2-BUNDLE-ESCAPE"):
        # A-110 with B-309, behind a switch of its own - V2-BUNDLE-LAST-LAY, off by default: BEFORE THE LAST STAGE every
        # pin of a bundle that still waits gets its way out again, on the placed board (a pin whose via nobody took in
        # its block lost it there: KiCad calls such a via dangling). The bundles are then WAYS OUT - copper of this run
        # that the last stage sweeps at its own end where no net took it. Only where the route stage knows the word:
        # without its sweep the ways nobody took would stay. WHY IT IS NOT ON WITH THE BUNDLE (measured 2026-12-07, by
        # day): public_devobordo.place 26 open connections with it where 24 are open without, public_rp2040_minimal.place
        # 18 and 18 - the nets of the pins that wait end `no path` beyond the fan (two layers, copper of other nets
        # across both), and what was laid again is swept again
        import inspect
        if improve.on("V2-BUNDLE-LAST-LAY") and "ways_out" in inspect.signature(route_run.lay).parameters:
            from ..board import Board
            with run.stage("the bundles before the last stage"):
                last = bundle_module.standing(project, classes, rules, plan, blocks, work_dir=run.scratch("bundles"), log=run.log)
            if last is not None:
                bundles = bundles + list(last["parts"])
            if bundles:
                on_board = bundle_module.items_on(Board.load(project.pcb_path), bundles)
                ways_out = on_board["tracks"] + on_board["vias"]
                run.log(f"bundles: {len(on_board['tracks'])} track pieces and {len(on_board['vias'])} vias of the bundles "
                        f"stand on the placed board - ways out the last stage sweeps at its end where no net took them")
        said = bundle_module.told(bundles)
        if said is not None:
            run.fact(bundles=said)
    # A-121 (behind V2-PLACE-NEVER-NO-BOARD): the last stage is told what one judgement of the placed board took - and it
    # is not started where the time left does not hold its end beside some copper: the accepted placed board is the
    # result then, at once (where that board cannot be named the stage runs as it always did)
    summary = None
    if improve.on(NEVER_NO_BOARD):
        measured = float(getattr(run, "_judged_in_s", 0.0) or 0.0)     # (`_prejudge` noted it on the run)
        if measured > 0.0:
            judged["judged_in_s"] = measured                   # run.json: placement.the_judge_on_the_blocks.judged_in_s
        kept_for_the_end = _plan_of_the_last_stage(run, options, judged, accepted)
        if kept_for_the_end is not None and not kept_for_the_end["start"] and _the_accepted_board_at_once(
                run, accepted, classes, kept_for_the_end["said"], rows_stand=False, last_stage="not started"):
            summary = {"last_stage_not_started": kept_for_the_end}
    not_started = summary is not None
    if summary is None:
        summary = route_run.lay(run, moved_parts=moved, ways_out=ways_out) if ways_out is not None else \
            route_run.lay(run, moved_parts=moved)
    nothing = False
    if not not_started and not _the_accepted_board_instead(run, accepted, classes, summary):      # B-510 (2): never without a board after an accepted one
        nothing = _the_board_as_it_came_instead(run, classes, summary, to_place, judged)      # B-512: nor where none was accepted
    _starved_after_the_last_stage(run, judged)                # L-735: what the last stage did with what was taken off
    resort = [entry["ref"] for entry in judged["parts_taken_back"] if entry.get("last_resort")]
    if resort and not nothing:                                 # (with the board as it came EVERY part is not placed, and said)
        # B-510 (3), D-204: a placement that is not whole never ends with exit 0 - the parts the last resort took back
        # are NOT PLACED, whatever the last stage closed of their connections where the input has them
        run.checks_failed(len(resort) + int(getattr(run, "_checks_failed", 0) or 0))
        run.log(f"the placement is not whole: {len(resort)} part(s) taken back in the last resort are not placed "
                f"({', '.join(resort[:12])}{' ...' if len(resort) > 12 else ''}) - the run does not end with exit 0 (D-204)")
    return summary


def _promise_on_the_placed_board(options: dict, plan: Optional[dict], moved: Sequence[str], log=None) -> bool:
    """Task B-357, behind pcbx.improve.on("L-755") (off by default): tell the last stage that this run PLACED - its promise
    of ground planes is to hold on the placed board as well.

    The last stage promises the judge the ground planes of its layer plan that it can keep (D-194; pcbx.rules.planes.
    commitment: an inner plane of a derived plan from 86 % of ground on) and measures that on the judge's fill of the
    run's INPUT. The input of a run that places has its movable parts outside the board, and their pads take the ground
    of a plane wherever they are placed - a through-hole pad its antipad out of every inner plane. video_4layer.place
    (K-504): In1.Cu has 94.5 % of ground on the input and about 83.7 % once the 177 parts stand, as on the designer's
    placement, where the stage does not promise it. The run that placed did; every via of the last stage took 0.0077
    point more; the one judgement at the end named all 27 fast nets (HR-SI-01: 'the plane beside it is no ground plane in
    the result') - for a plane the judge's own set of that board does not hold - and the board with every net was lost.

    With the switch on `options["promise_on"] = "placed"` goes to pcbx.route.run.lay with the run's options: the stage
    then promises a plane only where it is one, with its margin, on KiCad's fill of the PLACED board too (the smaller
    of the two shares decides: the switch takes a promise away, it never adds one).
    The switch is asked only where it can move something: parts were placed and the layer plan relies on a ground plane
    (pcbx.layerplan.carrying). An error here is never the end of a run: the stage then reads the input as before.
    -> whether the option was set."""
    try:
        if not moved or not layerplan_module.carrying(plan or {}):
            return False
        if not improve.on(PROMISE_ON_THE_PLACED_BOARD):
            return False
        options["promise_on"] = "placed"
    except Exception as error:                                 # the switch must not cost a run its board
        if log is not None:
            log(f"pcbx place: where the last stage measures its promise of ground planes was NOT SAID "
                f"({PROMISE_ON_THE_PLACED_BOARD}) - {type(error).__name__}: {str(error)[:120]}; it reads the input as before")
        return False
    if log is not None:
        log(f"pcbx place: {len(moved)} parts were placed - the last stage promises the judge a ground plane only where it "
            f"is one on the placed board as well ({PROMISE_ON_THE_PLACED_BOARD}; the pads of the parts take the ground of a "
            f"plane wherever they stand)")
    return True


def _not_locked(blocks: Sequence[dict]) -> List[dict]:
    """The blocks that are not locked, each with what kept it from being locked (D-204 (2): run.json and report.md name
    them): placed in a hurry (D-208), placed without its measure (HR-METHOD-06, B-504R), or not routed completely in
    its turn."""
    out = []
    for entry in blocks:
        if entry.get("locked"):
            continue
        route = entry.get("route") or {}
        why = []
        if entry.get("placed_in_a_hurry"):
            why.append("placed in a hurry: the time limit was near, its parts were placed one by one, without sets, "
                       "repairs or a second try")
        if entry.get("without_its_measure"):
            why.append("placed without its measure: the via sites left and the pads without one are not known after it")
        if route.get("open_connections"):
            why.append(f"{route['open_connections']} of its {route.get('connections')} connections open after its routing")
        if route.get("boxed_in"):
            why.append(f"{len(route['boxed_in'])} pads boxed in")
        if route.get("reserved_pins_lost"):
            why.append(f"{len(route['reserved_pins_lost'])} reserved pins lost their site")
        if route.get("note"):
            why.append(str(route["note"]))
        elif route.get("out_of_time"):
            why.append("its routing ran out of its time")
        out.append({"block": entry["id"], "why": "; ".join(why) or ("not routed completely" if route else "not routed")})
    return out


def _deviations(run: Run, result) -> None:
    """One row of deviations.csv for every part that stands over a limit of the owner, without a place, or on a
    place that breaks a hard rule the judge measures - what a reader has to know about the placement."""
    for part in result.outcome.parts():
        if not part.placed:
            run.deviation("place", part.ref, "other", item=part.kind, reason="no legal place was found: the part is not on the board",
                          recovery_step="place it by hand, or give the board more room")
        elif part.reject:
            run.deviation("place", part.ref, "part_move", item=part.kind, value=_measured(part),
                          reason="stands on a place that breaks a hard rule (no other place was found)")
        elif part.faulty:
            run.deviation("place", part.ref, "part_move", item=part.kind, value=_measured(part),
                          reason="stands over a limit of the owner's placement rules (no place within it was found)")


def _silk(run: Run, project, placed: Path, moved: Sequence[str]) -> Path:
    """HR-OUT-03 on the silkscreen (pcbx.place.silk): where the project counts silkscreen findings as errors, the
    texts KiCad's DRC names on the placed board - and did not name on the input - are hidden, each with its row in
    deviations.csv. -> the board to go on with."""
    from .. import gate as gate_module
    types = silk_module.judged(project)
    if not types:
        return placed
    inherent = set()
    try:
        before = gate_module.before_state(run.project.pcb_path, run.scratch("gate"))
        report = json.loads(Path(before["report"]).read_text(encoding="utf-8")) if before.get("report") else {}
        inherent = {silk_module.key_of(entry) for entry in silk_module.findings(report, types)}
    except (OSError, ValueError, KeyError) as error:
        run.log(f"silkscreen: the input's own findings could not be read ({type(error).__name__}): every finding counts as new")
    done = silk_module.tidy(placed, run.scratch("silk"), moved, inherent, types, log=run.log)
    for entry in done["hidden"]:
        run.deviation("place", entry["ref"], "other", item=f"{entry['what']} '{entry['text'][:24]}' hidden on the silkscreen",
                      other=entry["against"][:90], reason=f"KiCad's DRC ({entry['type']}) after the part was placed: the "
                      f"project counts it as an error (HR-OUT-03)", recovery_step="move the text by hand and show it again")
    run.fact(silkscreen={"judged": list(types), "inherent": len(inherent), "texts_hidden": len(done["hidden"]),
                         "left_without_a_text": done["left"], "drc_runs": done["rounds"], "seconds": done["seconds"]})
    run.log(f"silkscreen: the project counts {', '.join(types)} as errors; {len(done['hidden'])} texts of the placed board "
            f"hidden ({done['rounds']} DRC runs, {done['seconds']:.0f} s)"
            + (f"; {sum(done['left'].values())} findings name no text and stay" if done["left"] else ""))
    return Path(done["path"])


def _measured(part) -> str:
    return "; ".join(f"{key} {value:.2f}" for key, value in sorted((part.measured or {}).items())
                     if isinstance(value, (int, float)))[:120]


_FILL_NAMED = re.compile(r"\b(?:plane|region) (.+?) @ ([A-Za-z0-9]+\.Cu)")


def _named_fills(breaks: Sequence[dict]) -> List[tuple]:
    """The last resort (B-510): (net, layer) of every supply plane or region a break of HR-SI-08 names in its text - 'plane +5V @ In2.Cu:
    pieces 1 -> 3', 'plane VDD @ In2.Cu: cut - 12.32 mm2 of its fill is gone ...' (pcbx.checker.gate) - in the order
    they are named, each once."""
    found: List[tuple] = []
    for entry in breaks or ():
        if str(entry.get("rule")) != "HR-SI-08":
            continue
        for net, layer in _FILL_NAMED.findall(str(entry.get("detail") or "")):
            if (net, layer) not in found:
                found.append((net, layer))
    return found


def _placement_alone(breaks: Sequence[dict]) -> bool:
    """The last resort (B-510): is this a refusal that only the PLACE of a part can answer? A supply plane or region the judge finds
    cut or in pieces (HR-SI-08) on a board whose block copper has been taken off, or a part the judge blames by name
    under another rule. NOT a refusal by HR-OUT-02 or HR-OUT-03 alone - more open connections or more findings of
    KiCad's than the input has: the last stage lays the copper that answers those (a net routed, a spoke for a
    starved thermal relief), and such a row can end with a board from a placed board the judge refused here."""
    for entry in breaks or ():
        rule = str(entry.get("rule"))
        if rule == "HR-SI-08" or (entry.get("parts") and rule not in ("HR-OUT-02", "HR-OUT-03")):
            return True
    return False


def _fill_suspects(filled, moved: Sequence[str], fills: Sequence[tuple]) -> tuple:
    """The last resort (B-510): the placed parts whose PLACE may be what breaks a fill the judge names. `filled`: the judged board as
    KiCad filled it (pcbx.board.Board); `moved`: the parts that stand placed; `fills`: [(net, layer)] of `_named_fills`.
    -> (narrow, wide), each in the order of the board's footprints, no part in both:
      narrow   a part with a rule area of its own that allows no pour and lies on a zone of the net on that layer
               (an antenna: royalblue54l_feather, 12.32 mm2 of the VDD plane), and a part whose pads of other nets on
               that layer come within the zone's clearance and least width of TWO pieces of the fill (a row of drilled
               pads between them: video_4layer, 'plane +5V @ In2.Cu: pieces 1 -> 3');
      wide     every other part with a pad of another net on that layer, or a pour keep-out, inside the outline of a
               zone of the net there - its antipads take copper of the fill wherever they stand.
    Geometry only: nothing is asked of KiCad here, the judge is asked after the parts are taken back."""
    from shapely.ops import unary_union
    wanted = set(moved)
    narrow: List[str] = []
    wide: List[str] = []
    for net, layer in fills:
        zones = [zone for zone in filled.copper_zones if zone.net == net and layer in (zone.layers or ())]
        outlines = [zone.outline for zone in zones if zone.outline is not None and not zone.outline.is_empty]
        if not outlines:
            continue
        outline = unary_union(outlines)
        pieces = []
        for zone in zones:
            fill = zone.fill(layer)
            if fill is not None and not fill.is_empty:
                pieces += list(fill.geoms) if hasattr(fill, "geoms") else [fill]
        reach = max(float(getattr(zone, "clearance", 0.0) or 0.0) + float(getattr(zone, "min_thickness", 0.0) or 0.0)
                    for zone in zones) + SPLIT_SLACK_MM
        keepouts: Dict[str, list] = {}
        for area in filled.keepouts:
            ref = area.footprint or ""
            if ref in wanted and (area.keepout or {}).get("copperpour") == "not_allowed" and layer in (area.active_layers or ()):
                shape = area.outline
                if shape is not None and not shape.is_empty:
                    keepouts.setdefault(ref, []).append(shape)
        for fp in filled.footprints:
            if fp.ref not in wanted or fp.ref in narrow:
                continue
            kept = keepouts.get(fp.ref) or []
            if kept and unary_union(kept).intersection(outline).area > KEEPOUT_ON_FILL_MM2:
                narrow.append(fp.ref)
                continue
            shapes = [pad.polygon(layer) for pad in fp.pads if layer in (pad.copper_layers or ()) and (pad.net or "") != net]
            shapes = [shape for shape in shapes if shape is not None and not shape.is_empty]
            if not shapes:
                continue
            grown = unary_union(shapes).buffer(reach)
            if sum(1 for piece in pieces if piece.intersects(grown)) >= 2:
                narrow.append(fp.ref)
            elif fp.ref not in wide and grown.intersects(outline):
                wide.append(fp.ref)
    return narrow, [ref for ref in wide if ref not in narrow]


def _polygons(shape) -> list:
    """The polygons of a shapely geometry (a polygon, a multipolygon, a collection), the empty ones left out."""
    if shape is None or shape.is_empty:
        return []
    return [piece for piece in getattr(shape, "geoms", [shape]) if piece.geom_type == "Polygon" and not piece.is_empty]


# KiCad's words for a pad in its report: 'Pad 2 [GND] of C6 on F.Cu' for a pad on one side, 'PTH pad 8 [GND] of J5' for a
# through-hole pad - with a small p (as pcbx.route.run reads them)
_NAMED_PAD = re.compile(r"[Pp]ad (\S+) \[(.*)\] of (\S+)")
_NOWHERE = (float("inf"), float("inf"))


def _place_in(holder) -> Optional[tuple]:
    """Where KiCad puts a finding or one of its items ('pos': x, y), to a tenth of a micrometre - None where it names no
    place (or one that is no number: an order has to be an order)."""
    pos = holder.get("pos") if isinstance(holder, dict) else None
    try:
        x, y = float(pos["x"]), float(pos["y"])
    except (KeyError, TypeError, ValueError):
        return None
    return (round(x, 4), round(y, 4)) if x == x and y == y else None


def _in_fixed_order(entries: Iterable[dict]) -> List[dict]:
    """KiCad's findings in an order of pcbx's own BEFORE THE PLACEMENT WALKS THEM - by the pad a finding names, then by
    that pad's place, then by the finding's kind, its own place and its words (v1's B-345; the sister of B-342 in
    pcbx.route.run). KiCad lists the violations of one board in an order that is its own from run to run. The
    placement laid its manual spokes as the list came, and there the order decides more than the order of the items in
    the file: of two pads that can serve each other the first one listed got the track (`served`), and the parts a
    finding sends back went in that order too. So a place row that lays two or more spokes could publish the same
    copper under other ids - or OTHER copper - from run to run of one state. A finding that names no pad comes behind
    those that do. Nothing is dropped and nothing is added: the same findings, each once, in ONE order whatever order
    they came."""
    def key(entry: dict) -> tuple:
        name, place = "", _NOWHERE
        items = [item for item in entry.get("items") or [] if isinstance(item, dict)]
        for item in items:
            found = _NAMED_PAD.search(str(item.get("description", "")))
            if found:
                name = f"{found.group(3)}.{found.group(1)}"
                place = _place_in(item) or _NOWHERE
                break
        return (0 if name else 1, name, place, str(entry.get("type", "")), _place_in(entry) or _NOWHERE,
                str(entry.get("description", "")), tuple(str(item.get("description", "")) for item in items),
                tuple(str(item.get("uuid", "")) for item in items))

    return sorted(entries, key=key)


def _ordered(entries: Iterable[dict]) -> List[dict]:
    """KiCad's findings as the placement walks them: in pcbx's own order with the switch V2-PLACE-FIXED-ORDER (task
    A-011: the same input gives the same output, whatever order KiCad's report has), as the report lists them without
    it (v1.0.0)."""
    try:
        fixed = improve.on(FIXED_ORDER)
    except Exception:                                          # a switch that cannot be asked is a switch that is off:
        fixed = False                                          # the order of the report, and never the end of a run
    return _in_fixed_order(entries) if fixed else list(entries)


def _starved_names(report: dict, board) -> Dict[tuple, dict]:
    """L-735: (pad name, layer) -> KiCad's finding, for every starved thermal relief a DRC report names. THE PAD'S NAME
    is what makes a starved pad of the input and one of the placed board the same pad - the gate compares how MANY
    there are (HR-OUT-03), and a board that mends two of the input and starves two others passes it. (A-011: where two
    findings name one pad on one layer - two pours of its net - the one that stands for it is the last in pcbx's own
    order, not the last KiCad happened to list.)"""
    from . import mend as mend_module
    found = [entry for entry in mend_module.errors_of(report) if entry.get("type") == "starved_thermal"]
    out: Dict[tuple, dict] = {}
    if not found:                                              # most boards: nothing is asked of the board
        return out
    pads = mend_module.pads_by_uuid(board)
    for entry in _ordered(found):
        pad, layer, _zone = mend_module.starved_pad(entry, pads, board)
        if pad is not None and layer is not None:
            out[(pad.name, layer)] = entry
    return out


def _island(filled, pad, layer: str, zone_uuid: Optional[str] = None) -> tuple:
    """L-735: the piece of the pour a pad's thermal spokes end on. `filled`: the judged board as KiCad filled it.
    -> (the zones of the pad's net on that layer - the one the finding names where it names one -, the fill piece(s)
    that touch the pad as one geometry or None, the other pieces of that fill as one geometry)."""
    from shapely.ops import unary_union
    found = [zone for zone in filled.copper_zones if zone.net == pad.net and layer in (zone.layers or ())]
    zones = [zone for zone in found if zone_uuid and str(zone.uuid) == str(zone_uuid)] or found
    pieces: list = []
    for zone in zones:
        pieces += _polygons(zone.fill(layer))
    shape = pad.polygon(layer)
    if not pieces or shape is None or shape.is_empty:
        return zones, None, unary_union([])
    at_pad = [piece for piece in pieces if piece.distance(shape) <= ISLAND_TOUCH_MM]
    if not at_pad:
        return zones, None, unary_union(pieces)
    return zones, unary_union(at_pad), unary_union([piece for piece in pieces if all(piece is not mine for mine in at_pad)])


def _stitch_place(filled, exact, pad, layer: str, zone_uuid: Optional[str], size: float, drill: float) -> Optional[tuple]:
    """L-735: where a STITCHING VIA of the pad's net joins the island its spokes end on to the rest of the net - a
    place where the whole via lies on the island's copper AND on the fill of the net on another layer, and the
    router's exact check (pcbx.route.exact: clearances on every layer the via passes, holes, the edge, rule areas)
    finds nothing against it. The fill on the other layer counts only where it is itself joined to the net (it holds
    a pad of the net besides this pad, or a via or track of the net). KiCad then no longer reads the piece as an
    isolated island: the spokes count again
    (measured on public_devobordo.place with L-703, 2026-12-03: 2 starved thermals -> 0 with one via each, no
    connection lost). Places are tried from the middle of the room outwards, on a grid of STITCH_STEP_MM, at most
    STITCH_POINTS of them. -> (x, y), or None: no island, no fill of the net on another layer, or no room."""
    from shapely.geometry import Point
    from shapely.ops import unary_union
    _zones, island, _rest = _island(filled, pad, layer, zone_uuid)
    if island is None:
        return None
    # the fill of the net on ANOTHER layer, only its pieces that are themselves joined to the net - a piece that
    # holds a pad of the net besides this pad, or a via or a track of the net (two islands joined are still an island)
    mates = [other for other in (filled.net_pads().get(pad.net) or []) if other is not pad and other.name != pad.name]
    vias = [item for item in list(filled.vias) + list(filled.tracks) if item.net == pad.net]      # and the tracks of the net
    elsewhere = []
    for zone in filled.copper_zones:
        if zone.net != pad.net:
            continue
        for other in zone.layers or ():
            if other == layer:
                continue
            for piece in _polygons(zone.fill(other)):
                joined = any(other in (mate.copper_layers or ()) and float(piece.distance(mate.polygon(other))) <= ISLAND_TOUCH_MM
                             for mate in mates) \
                    or any(other in via.layers and float(piece.distance(via.shape)) <= ISLAND_TOUCH_MM for via in vias)
                if joined:
                    elsewhere.append(piece)
    if not elsewhere:
        return None
    radius = float(size) / 2.0
    room = island.buffer(-radius).intersection(unary_union(elsewhere).buffer(-radius))
    room = room.difference(pad.polygon(layer).buffer(radius))    # the via does not touch the pad itself
    points = []
    for piece in _polygons(room):
        x0, y0, x1, y1 = piece.bounds
        rows = int((y1 - y0) / STITCH_STEP_MM) + 1
        columns = int((x1 - x0) / STITCH_STEP_MM) + 1
        for row in range(rows + 1):
            for column in range(columns + 1):
                point = Point(round(x0 + column * STITCH_STEP_MM, 4), round(y0 + row * STITCH_STEP_MM, 4))
                if piece.contains(point):
                    points.append((-float(point.distance(piece.exterior)), point.x, point.y))
    for _depth, x, y in sorted(points)[:STITCH_POINTS]:
        if exact.clean([{"kind": "via", "net": pad.net, "at": (x, y), "size": float(size), "drill": float(drill)}]):
            return x, y
    return None


def _fill_layers_at(filled, net: str, at) -> List[str]:
    """L-735: the copper layers on which a fill of `net` lies at the point `at` - what a via there joins (the island
    on the pad's layer, the net's fill on the others). In the board's own order of layers."""
    from shapely.geometry import Point
    spot = Point(float(at[0]), float(at[1]))
    found = set()
    for zone in filled.copper_zones:
        if zone.net != net:
            continue
        for layer in zone.layers or ():
            if layer not in found and any(piece.distance(spot) <= ISLAND_TOUCH_MM for piece in _polygons(zone.fill(layer))):
                found.add(layer)
    order = list(getattr(filled, "copper_layers", None) or [])
    return sorted(found, key=lambda layer: (order.index(layer) if layer in order else len(order), layer))


def _island_closers(filled, pad, layer: str, zone_uuid: Optional[str], own, supply: Sequence[str] = ()) -> dict:
    """L-735, where no stitching via fits: the copper of the blocks that closes the island a pad's spokes end on -
    the tracks and vias of OTHER nets on that layer that the blocks laid in this run (`own`: their uuids) and that lie
    along the border of the fill piece at the pad (within the zone's clearance and half its least width).
    -> {"island_mm2", "nets": {net: {"items", "mm", "uuids"}}, "take": the nets whose block copper is taken off - every
    signal net among them; a supply or ground net (`supply`) only where no signal net lies there}."""
    zones, island, _rest = _island(filled, pad, layer, zone_uuid)
    out = {"island_mm2": None, "nets": {}, "take": []}
    if island is None:
        return out
    out["island_mm2"] = round(float(island.area), 3)
    reach = max(float(getattr(zone, "clearance", 0.0) or 0.0) + float(getattr(zone, "min_thickness", 0.0) or 0.0) / 2.0
                for zone in zones) + SPLIT_SLACK_MM
    for item in list(filled.tracks) + list(filled.vias):
        if str(item.uuid) not in own or (item.net or "") == pad.net or layer not in item.layers:
            continue
        if float(item.shape.distance(island)) <= reach:
            entry = out["nets"].setdefault(item.net, {"items": 0, "mm": 0.0, "uuids": []})
            entry["items"] += 1
            entry["mm"] = round(entry["mm"] + float(getattr(item, "length", 0.0) or 0.0), 3)
            entry["uuids"].append(str(item.uuid))
    names = sorted(out["nets"], key=lambda net: out["nets"][net]["mm"])
    out["take"] = [net for net in names if net not in set(supply)] or names
    return out


def _starved_said(starved: dict) -> str:
    """L-735: the sentence of the report (beside the summary of the blocks) about the pads the copper of the blocks
    starved newly - every pad by its name, what it got, and whether the answer was kept."""
    rows = starved.get("pads") or []
    parts = []
    for row in rows:
        what = str(row.get("answer") or "nothing")
        if row.get("via"):
            span = row["via"].get("layers") or []
            onto = [layer for layer in row["via"].get("on_the_fill_of") or [] if layer != row["layer"]]
            what = (f"a stitching via of {row['net']} at ({row['via']['at'][0]:.2f}, {row['via']['at'][1]:.2f}), "
                    f"{row['via']['size_mm']:g}/{row['via']['drill_mm']:g} mm"
                    + (f", {span[0]} - {span[-1]}" if span else "") + ", into the island its spokes end on"
                    + (f", onto the net's fill on {', '.join(onto)}" if onto else ""))
        elif row.get("taken_off"):
            what = "the copper of the blocks that closes its island taken off - " + ", ".join(
                f"{net}: {entry['items']} items, {entry['mm']:.1f} mm"
                + ("" if entry.get("closed_again_by_the_last_stage") is None else
                   (", closed again by the last stage" if entry["closed_again_by_the_last_stage"] else ", left open by the last stage"))
                for net, entry in sorted(row["taken_off"].items()))
            if row.get("the_via_of_the_answer_before"):
                what += "; the via of the answer before " + str(row["the_via_of_the_answer_before"])
        parts.append(f"{row['pad']} ({row.get('net')}, {row['layer']}): {what}"
                     + ("" if row.get("kept") is None else (" - kept" if row["kept"] else " - NOT kept")))
    after = starved.get("newly_starved_after")
    why = str(starved.get("why") or "")
    judged = int(starved.get("answers_judged") or 0)           # how many answers the judge saw (CHECKER-V2's stamp of B-511:
    asked = "The judge was asked once more" if judged <= 1 else f"The judge was asked {judged} times more"     # 'once' was said for two)
    if starved.get("kept"):
        end = (f"{asked}: the answer is kept, {len(after or [])} pad(s) are newly starved now"
               + (f" ({', '.join(after[:6])})" if after else "")
               + (f"; a second answer was not kept - {why}" if why else ""))
    elif judged:
        end = f"{asked}: the board stands as it was accepted before - {why or 'the answer was not kept'}"
    else:                                                      # nothing was laid, or what was laid could not be judged
        end = f"No answer was judged - {why or 'nothing was laid'}: the board stands as it was accepted"
    return (f"Starved thermal reliefs the copper of the blocks made NEWLY - told by the pad's name, not by the count (the input "
            f"has {len(starved.get('starved_on_the_input') or [])}: {', '.join((starved.get('starved_on_the_input') or [])[:6]) or 'none'}): "
            f"{', '.join((starved.get('newly_starved_before') or [])[:12])}. {starved.get('switch')}: "
            + ("; ".join(parts[:12]) if parts else "nothing was laid") + ". " + end + ".")


def _starved_after_the_last_stage(run: Run, judged: Optional[dict]) -> None:
    """L-735: after the last stage - for the copper of the blocks that was taken off for a newly starved pad, whether
    the last stage closed the connection again (the net is not among the open nets of the run). Written into the notes
    the run's facts hold (run.json: placement.the_judge_on_the_blocks.starved_newly) and said in the report. An error
    here is logged: the run has its board by now."""
    starved = (judged or {}).get("starved_newly")
    if not starved:
        return
    try:
        opened = (getattr(run, "_connections", None) or {}).get("nets_open")      # what the last stage told the run (Run.connections)
        told = []
        for row in starved.get("pads") or []:
            for net, entry in sorted((row.get("taken_off") or {}).items()):
                if row.get("kept") and isinstance(opened, (list, tuple, set)):
                    entry["closed_again_by_the_last_stage"] = net not in set(opened)
                    told.append(f"{net} ({row['pad']}): {'closed again' if entry['closed_again_by_the_last_stage'] else 'left open'}")
        if told and run.report is not None:
            run.report.text(f"The copper of the blocks taken off for newly starved pads ({starved.get('switch')}), after the last "
                            f"stage: {'; '.join(told[:12])}.")
    except Exception as error:
        run.log(f"what the last stage did with the copper taken off for newly starved pads could not be said "
                f"({type(error).__name__}: {str(error)[:80]})")


class _NoRouter:
    """What pcbx.route.recovery.open_rows reads of a router, for a board no router stands on: the board, no result of
    any net (each gets the reason it is handed) and no pad held back."""

    def __init__(self, board, connectivity):
        self.board, self.connectivity = board, connectivity
        self.results: Dict[str, dict] = {}
        self.held: Dict[str, dict] = {}


def _refused_at_the_end(run: Run) -> Optional[dict]:
    """B-510 (2): the verdict `Run.finish()` will take for the candidate the last stage named, where it is a REFUSAL -
    read the way finish() reads it (pcbx.run: the candidate, and the verdict the run keeps for exactly those bytes and
    arguments). A candidate no verdict is kept for - the last stage ran out of time and names the board it was given,
    with what it promised the judge - is judged here, once: the judgement finish() would pay for, which it then takes
    over. -> None: no candidate, the input itself, or a board the judge accepts - the run ends as it always did."""
    candidate = getattr(run, "_candidate", None)
    if not candidate or candidate.get("unchanged"):
        return None
    arguments = run._judge_arguments(candidate["new_items"], candidate["moved_parts"], candidate["declared_regions"],
                                     candidate["profile"], candidate.get("planes"))
    verdict = run._verdicts.get((sha256_of(candidate["board"]), arguments))
    if verdict is None:
        verdict = run.judge(candidate["board"], new_items=candidate["new_items"], moved_parts=candidate["moved_parts"],
                            classes=candidate["classes"], currents=candidate["currents"],
                            declared_regions=candidate["declared_regions"], profile=candidate["profile"],
                            planes=candidate.get("planes"))
    return None if verdict.get("ok") else verdict


def _open_rows_of(run: Run, board_path: Path, items: dict, classes: dict, reason: str, filled: Optional[Path] = None) -> tuple:
    """B-510 (2): the open connections of the accepted placed board as the last stage would count them - on KiCad's
    fill of the board that stage was given (pcbx.route.run.lay keeps it in the run's scratch `filled`; filled here
    where that file is not this board's) - and their rows for open_nets.csv, each with its blocker class and two fixes
    (HR-OUT-04): pcbx.route.recovery.open_rows, every net with `reason`.
    `filled` (B-512: the board as it came - no item of the run tells it from the board the last stage filled): KiCad's
    fill of `board_path` where the caller holds it; nothing is looked for in the scratch then and nothing is filled here.
    -> (rows, {net: open connections}, the connections the pads need by the board's own count)"""
    from ..route import recovery as recovery_module
    from ..route.connectivity import Connectivity
    name = Path(board_path).name
    wanted = {str(uuid) for uuid in list(items.get("tracks") or []) + list(items.get("vias") or [])}
    board = Board.load(Path(filled)) if filled is not None else None
    filled = run.scratch("filled") / name
    if board is None and filled.is_file():
        board = Board.load(filled)
        if not wanted <= {str(item.uuid) for item in list(board.tracks) + list(board.vias)}:
            board = None                                       # another board's fill lies there
    if board is None:
        filled = run.scratch("accepted") / name
        kicad.refill_zones(Path(board_path), filled)
        board = Board.load(filled)
    connectivity = Connectivity(board)
    by_net = {str(net): int(count) for net, count in connectivity.by_net().items() if net and count}
    rows = recovery_module.open_rows(_NoRouter(board, connectivity), classes, None, connectivity=connectivity,
                                     reasons={net: reason for net in by_net})
    for row in rows:
        if not (row.get("blocker_class") and row.get("blocker") and row.get("fix_1") and row.get("fix_2")):
            raise ValueError(f"the row of {row.get('net')} lacks its blocker or a fix (HR-OUT-04)")
    return rows, by_net, int(board.connections_total())


def _plan_of_the_last_stage(run: Run, options: dict, judged: Optional[dict], accepted: Optional[dict]) -> Optional[dict]:
    """Task A-121 (1), behind V2-PLACE-NEVER-NO-BOARD: THE TIME PLAN OF A PLACE ROW KEEPS A MEND AND A SECOND JUDGEMENT.
    The placement's own judge has just been asked about the placed board (`_prejudge`): what ONE judgement of this
    board takes is a measured number (`judged["judged_in_s"]`: the longest of them), where the last stage can only
    guess from KiCad's check of the run's INPUT - the board before a part was placed (system76_launch.place,
    2026-12-09: 60 s held back where a judgement took 143, 153 and 353 s; refused at 3486 s of 3600 with 114 s left).
      * the number is handed to the last stage (`options["judgement_s"]`; pcbx.route.run._known_judgement): it holds
        back its end - the last judgement and room for one more after refused copper was taken off - from its first
        second, as it does once it has seen a judgement of its own;
      * and where an ACCEPTED placed board stands and the time left does not hold that end beside LAST_STAGE_WORTH_S
        for copper, the stage is not started: copper that cannot be judged twice is not laid, the accepted placed
        board is the result (`start` False, `said` says the numbers).
    -> None: no time limit, or no judgement of the placed board was measured - nothing is planned, nothing is handed
       on; else {"judgement_s", "left_s", "needed_for_its_end_s", "start", "said"} (also a fact of run.json)."""
    limit = options.get("time_limit")
    seconds = float((judged or {}).get("judged_in_s") or 0.0)
    if limit is None or seconds <= 0.0:
        return None
    options["judgement_s"] = round(seconds, 1)
    left = float(run.time_left() or 0.0)
    needed = min(END_MOST_OF_THE_LIMIT * float(limit), END_EXTRA_S + END_ROUNDS * seconds)
    plan = {"judgement_s": round(seconds, 1), "left_s": round(left, 1), "needed_for_its_end_s": round(needed, 1),
            "start": True, "said": ""}
    if accepted is not None and left - needed < LAST_STAGE_WORTH_S:
        plan["start"] = False
        plan["said"] = (f"the last stage is not started: {left:.0f} s of the time limit are left and its own end needs "
                        f"{needed:.0f} s - one judgement of this board took {seconds:.0f} s, and the end is the last judgement, "
                        f"a mend and a second one")
        run.log(f"{plan['said']} (A-121)")
    else:
        run.log(f"the last stage is told that one judgement of this board took {seconds:.0f} s: of the {left:.0f} s left it "
                f"holds back {needed:.0f} s for its end - the last judgement, a mend and a second one (A-121)")
    run.fact(plan_of_the_last_stage=dict(plan))
    return plan


def _given_back(run: Run, accepted: dict, summary: Optional[dict]) -> bool:
    """A-121: did the last stage end by GIVING BACK THE BOARD IT WAS GIVEN (`returned_unchanged`: its time ended on a
    board the judge refused, or no judgement of its board fitted) - and is the candidate it named, which nobody has
    judged under what the stage promised, BYTE FOR BYTE the placed board the judge accepted before it, whose verdict
    the run still keeps? Only then is there nothing a judge could add. Any doubt, any error: False - the run goes on
    as it always did."""
    try:
        if not (summary or {}).get("returned_unchanged"):
            return False
        candidate = getattr(run, "_candidate", None)
        if not candidate or candidate.get("unchanged"):
            return False
        arguments = run._judge_arguments(candidate["new_items"], candidate["moved_parts"], candidate["declared_regions"],
                                         candidate["profile"], candidate.get("planes"))
        if run._verdicts.get((sha256_of(candidate["board"]), arguments)) is not None:
            return False                                       # it was judged: that verdict is read as it always was
        board_path = Path(accepted["board"])
        if not board_path.is_file() or sha256_of(candidate["board"]) != sha256_of(board_path):
            return False
        kept = run._verdicts.get((sha256_of(board_path), run._judge_arguments(
            accepted["new_items"], accepted["moved_parts"], (), accepted["profile"], None)))
        return kept is not None and bool(kept.get("ok"))
    except Exception:
        return False


def _said_of_the_last_stage(run: Run) -> tuple:
    """A-121: what the last stage ended on, in the judge's words -> (the sentence, the refusal | None). The run's last
    verdict is the stage's own where it is a refusal (the placed board's own last verdict was its acceptance); else
    the stage asked no judge - its time ended first, or no judgement of its board fitted."""
    last = (getattr(run, "_judged", None) or {}).get("verdict")
    if isinstance(last, dict) and last.get("ok") is False:
        return "; ".join(f"{entry.get('rule')}: {str(entry.get('detail', ''))[:120]}" for entry in (last.get("breaks") or [])[:2]), last
    return "its time ended before a board with its copper was judged", None


def _whose_copper(refusal: Optional[dict], accepted: dict) -> List[dict]:
    """A-121 (3): THE REFUSAL, READ - for every break of the last stage's last verdict, how much of the copper it names
    is COPPER OF THE BLOCKS (what the accepted placed board holds of this run: the blocks' tracks and vias, the manual
    spokes) and how much the last stage laid itself. -> [{"rule", "findings", "copper_named", "of_the_blocks",
    "of_the_last_stage", "named_in_full", "nets"}] - `named_in_full` false where the judge cut its list."""
    own = {str(uuid) for key in ("tracks", "vias") for uuid in (accepted.get("new_items") or {}).get(key) or []}
    read: List[dict] = []
    for entry in (refusal or {}).get("breaks") or []:
        named = {str(uuid) for uuid in entry.get("uuids") or []}
        for row in entry.get("rows") or []:
            named |= {str(uuid) for uuid in row.get("uuids") or []}
        blocks = len(named & own)
        read.append({"rule": entry.get("rule"), "findings": entry.get("findings"), "copper_named": len(named),
                     "of_the_blocks": blocks, "of_the_last_stage": len(named) - blocks,
                     "named_in_full": not entry.get("items_capped"),
                     "nets": sorted({str(net) for net in entry.get("nets") or []})[:12]})
    return read


def _the_accepted_board_at_once(run: Run, accepted: Optional[dict], classes: dict, said: str, rows_stand: bool,
                                last_stage: str, summary: Optional[dict] = None, refusal: Optional[dict] = None) -> bool:
    """Task A-121 (2), behind V2-PLACE-NEVER-NO-BOARD: THE PLACED BOARD AS THE JUDGE ACCEPTED IT IS NAMED THE RESULT AT
    ONCE - no judge is asked. `Run.finish()` finds the verdict the run keeps for exactly those bytes under the
    arguments they were accepted with, as it does after `_the_accepted_board_instead`.
    Two ends of a run come here:
      * `last_stage` "gave the board back" (`rows_stand` True): the last stage ended without a board the judge
        accepts and named the board it was given - byte for byte the accepted placed board (`_given_back`). Its
        rows of open_nets.csv and its count ARE this board's (it counted them on its fill of it) and stand;
      * `last_stage` "not started" (`rows_stand` False): the time left did not hold the stage's end
        (`_plan_of_the_last_stage`). The open connections are counted on KiCad's fill of the accepted board and
        their rows written here (`_open_rows_of`), and a net only KiCad's report names gets its row as the stage
        would give it - where the rows cannot be written NOTHING is named and the caller starts the stage.
    `said`: why, in a sentence; `refusal`: the last stage's last verdict where it is one (`_whose_copper` reads it).
    run.json says it (`returned_accepted_placement`, with `last_stage` and `judged_again: false`), the log, the
    report and one row of deviations.csv as well. -> True where the accepted placed board was named the candidate."""
    if not accepted:
        return False
    board_path = Path(accepted["board"])
    rounds = (summary or {}).get("settle_rounds")
    prepared = None
    if not rows_stand:
        try:
            prepared = _open_rows_of(run, board_path, accepted["new_items"], classes,
                                     f"not laid: {said}; the result is the placed board as the judge accepted it")
        except Exception as error:
            run.log(f"the open connections of the accepted placed board could not be written ({type(error).__name__}: "
                    f"{str(error)[:120]}): it is not named the result here")
            return False
    try:
        run.candidate(board_path, new_items=accepted["new_items"], moved_parts=accepted["moved_parts"],
                      classes=accepted["classes"], currents=accepted["currents"], profile=accepted["profile"])
    except Exception as error:
        run.log(f"the accepted placed board could not be named the result ({type(error).__name__}: {str(error)[:120]})")
        return False
    try:                                                       # the board is the result from here on, whatever follows
        if prepared is not None:
            rows, by_net, needed = prepared
            for net in sorted({row["net"] for row in run.open_nets}):
                run.closed_net(net)
            for row in rows:
                run.open_net(row["net"], row["class"], row["gap_mm"], row["end_a"], row["end_b"], row["layer_a"],
                             row["layer_b"], row["blocker_class"], row["blocker"], row["fix_1"], row["fix_1_cost"],
                             row["fix_2"], row["fix_2_cost"], tries=row["tries"])
            total = (getattr(run, "_connections", None) or {}).get("total")
            opened = sum(by_net.values())
            run.connections(needed if total is None else total, opened, sorted(by_net))
            if getattr(run, "rows_for_open", None) is None:    # a net only KiCad's report names: its row, as the stage writes it
                run.rows_for_open = lambda nets: _rows_only_kicad_names(run, board_path, classes, nets)
        else:
            opened = (getattr(run, "_connections", None) or {}).get("open")
        parts = len(accepted["moved_parts"])
        tracks, vias = len(accepted["new_items"]["tracks"]), len(accepted["new_items"]["vias"])
        spokes = list(accepted.get("manual_spokes") or [])
        run.fact(returned_accepted_placement={
            "why": said, "last_stage": last_stage, "judged_again": False, "judgements_of_the_last_stage": rounds,
            "parts_placed": parts, "tracks": tracks, "vias": vias, "manual_spokes": spokes, "connections_open": opened,
            "open_rows": "as the last stage left them" if rows_stand else "written for this board",
            "refusal_read": _whose_copper(refusal, accepted)})
        begun = (f"the last stage gave back the board it was given ({said[:300]})" if rows_stand else said[:400])
        run.log(f"{begun}: THE RESULT IS THE PLACED BOARD AS THE JUDGE ACCEPTED IT before the last stage - {parts} parts placed, "
                f"{tracks} tracks and {vias} vias of this run"
                + (f" (manual spokes: {', '.join(spokes[:8])})" if spokes else "")
                + (f", {opened} connections open" if opened is not None else "")
                + "; these very bytes were accepted before and are not judged a second time (A-121)")
        run.deviation("place", "*", "other", item="the copper of the last stage",
                      reason=(f"not in the result: the last stage ended without a board the judge accepts ({said[:150]})"
                              if rows_stand else f"not laid: {said[:200]}")
                             + "; the result is the placed board as the judge accepted it before the last stage",
                      recovery_step="route the open connections with `pcbx route` on the result, or by hand")
        if run.report is not None:
            run.report.text(
                "THE RESULT IS THE PLACED BOARD AS THE JUDGE ACCEPTED IT BEFORE THE LAST STAGE: "
                + (f"the last stage ended without a board the judge accepts ({said[:300]}) and gave back the board it was "
                   f"given" if rows_stand else said[:400])
                + f". The result holds the {parts} parts as they were placed and the copper the placed board was accepted "
                  f"with - {tracks} tracks, {vias} vias"
                + (f", among them the manual spokes of {', '.join(spokes[:8])}" if spokes else "")
                + "; nothing of the last stage is in it, and it was not judged a second time"
                + (f". {opened} connections are open (open_nets.csv)." if opened is not None else "."))
    except Exception as error:
        run.log(f"what the result is could not be written down completely ({type(error).__name__}: {str(error)[:120]}): "
                f"the placed board as the judge accepted it is the result all the same")
    return True


def _rows_only_kicad_names(run: Run, board_path: Path, classes: dict, nets: Sequence[str]) -> None:
    """A-121: the rows of nets that only KiCad's report lists as open, for a run whose last stage was not started - as
    that stage writes them (pcbx.route.run._rows_kicad_names: a disagreement of the two counts is a fault of the tool,
    written down as one, HR-OUT-04)."""
    from ..route import run as route_run
    route_run._rows_kicad_names(run, Board.load(board_path), classes, nets)


def _the_accepted_board_instead(run: Run, accepted: Optional[dict], classes: dict, summary: Optional[dict] = None) -> bool:
    """Task B-510, clause (2) by its letter (D-300; in force without a switch, D-310): A RUN THAT HAS HAD AN ACCEPTED
    PLACED BOARD NEVER ENDS WITHOUT A BOARD. Called when the last stage has named its candidate. `accepted`: what
    `_stage` kept of the placed board the judge accepted before that stage - the file, the copper of this run on it
    and the parts that stand moved, as the judge was asked about them - or None where it accepted none.

    Where the candidate of the last stage is a board the judge REFUSES (`_refused_at_the_end`) the run would end with
    exit 3 and no board: the last stage declares the copper the placed board came with 'copper of this run', takes it
    off with everything it laid itself when nothing can be blamed, and what it ends on is the placement WITHOUT the
    manual spoke or stitching via it was accepted with (esc_rev1.place with L-703 + L-735, 2026-12-03: the spoke of
    C23.2 gone, starved thermal reliefs 1 -> 2, 'no accepted board to fall back to'). Then THE ACCEPTED FILE is the
    candidate, with the copper and under the arguments it was accepted with - `Run.finish()` finds the verdict the
    run keeps for exactly those bytes and pays for no second judgement. The open connections are counted on that
    board and their rows written again (`_open_rows_of`); run.json says it (`returned_accepted_placement`), the log,
    the report and one row of deviations.csv as well.

    It acts ONLY where the run ends without a board otherwise: a candidate the judge accepts, the input itself, a run
    without an accepted placed board - nothing is read further and no byte of the run moves (accept (5)). Every step
    is guarded: an error here - a name of pcbx.run or pcbx.route that is no longer there - is logged and the run ends
    as the last stage left it; rows that could not be written again stay those of the last stage (a net KiCad then
    lists without a row gets one from that stage's own `rows_for_open`), the board is published all the same.
    -> True where the accepted placed board was named the candidate."""
    if not accepted:
        return False
    if improve.on(NEVER_NO_BOARD) and _given_back(run, accepted, summary):
        # A-121: the last stage gave back the board it was given, and that board IS the accepted placed board, byte for
        # byte - the run ends on it at once, under the arguments it was accepted with: nobody asks the judge about the
        # same bytes again (where it cannot be named the run goes on below, as it always did)
        said, last = _said_of_the_last_stage(run)
        if _the_accepted_board_at_once(run, accepted, classes, said, rows_stand=True, last_stage="gave the board back",
                                       summary=summary, refusal=last):
            return True
    try:
        board_path = Path(accepted["board"])
        if not board_path.is_file():
            return False
        refusal = _refused_at_the_end(run)
        if refusal is None:
            return False
        kept = run._verdicts.get((sha256_of(board_path), run._judge_arguments(
            accepted["new_items"], accepted["moved_parts"], (), accepted["profile"], None)))
        if kept is not None and not kept.get("ok"):           # cannot be: `_prejudge` called this file accepted
            raise RuntimeError("the run holds a refusal for the placed board that was called accepted")
    except Exception as error:
        run.log(f"whether the last stage ends on a board the judge refuses could not be read ({type(error).__name__}: "
                f"{str(error)[:120]}): the run ends as the last stage left it")
        return False
    said = "; ".join(f"{entry.get('rule')}: {str(entry.get('detail', ''))[:120]}" for entry in (refusal.get("breaks") or [])[:2])
    rounds = (summary or {}).get("settle_rounds")
    taken_off = "taken off again"
    try:
        from ..route import recovery as recovery_module
        taken_off = recovery_module.TAKEN_OFF
    except Exception:                                          # the word alone: the rows below say the rest
        pass
    reason = (f"{taken_off}: {f'after {rounds} judgements ' if rounds else ''}no board with the copper of the last stage "
              f"passed the judge ({said}); the result is the placed board as the judge accepted it before the last stage")
    prepared = None
    try:
        prepared = _open_rows_of(run, board_path, accepted["new_items"], classes, reason)
    except Exception as error:
        run.log(f"the open connections of the accepted placed board could not be written again ({type(error).__name__}: "
                f"{str(error)[:120]}): the rows of open_nets.csv stay those of the last stage")
    try:
        run.candidate(board_path, new_items=accepted["new_items"], moved_parts=accepted["moved_parts"],
                      classes=accepted["classes"], currents=accepted["currents"], profile=accepted["profile"])
    except Exception as error:
        run.log(f"the accepted placed board could not be named the result ({type(error).__name__}: {str(error)[:120]}): "
                f"the run ends as the last stage left it")
        return False
    try:                                                       # the board is the result from here on, whatever follows
        opened = None
        if prepared is not None:
            rows, by_net, needed = prepared
            for net in sorted({row["net"] for row in run.open_nets}):       # the rows of the board the judge refused
                run.closed_net(net)
            for row in rows:
                run.open_net(row["net"], row["class"], row["gap_mm"], row["end_a"], row["end_b"], row["layer_a"],
                             row["layer_b"], row["blocker_class"], row["blocker"], row["fix_1"], row["fix_1_cost"],
                             row["fix_2"], row["fix_2_cost"], tries=row["tries"])
            total = (getattr(run, "_connections", None) or {}).get("total")
            opened = sum(by_net.values())
            run.connections(needed if total is None else total, opened, sorted(by_net))
        parts = len(accepted["moved_parts"])
        tracks, vias = len(accepted["new_items"]["tracks"]), len(accepted["new_items"]["vias"])
        spokes = list(accepted.get("manual_spokes") or [])
        run.fact(returned_accepted_placement={
            "why": said, "judgements_of_the_last_stage": rounds, "parts_placed": parts, "tracks": tracks, "vias": vias,
            "manual_spokes": spokes, "connections_open": opened,
            "open_rows": "written again for this board" if prepared is not None else "as the last stage left them"})
        run.log(f"the last stage ends on a board the judge refuses ({said[:300]}): THE RESULT IS THE PLACED BOARD AS THE "
                f"JUDGE ACCEPTED IT before the last stage - {parts} parts placed, {tracks} tracks and {vias} vias of this run"
                + (f" (manual spokes: {', '.join(spokes[:8])})" if spokes else "")
                + (f", {opened} connections open" if opened is not None else "")
                + "; a run that has had an accepted board does not end without one (B-510)")
        run.deviation("place", "*", "other", item="the copper of the last stage",
                      reason=f"not in the result: the judge refused every board with it ({said[:150]}); the result is the "
                             f"placed board as the judge accepted it before the last stage",
                      recovery_step="route the open connections with `pcbx route` on the result, or by hand")
        if run.report is not None:
            run.report.text(
                "THE RESULT IS THE PLACED BOARD AS THE JUDGE ACCEPTED IT BEFORE THE LAST STAGE: the last stage ended"
                + (f", after {rounds} judgements," if rounds else "")
                + f" on a board the judge refuses ({said[:300]}), and a run that has had an accepted board does not end "
                  f"without one. The result holds the {parts} parts as they were placed and the copper the placed board "
                  f"was accepted with - {tracks} tracks, {vias} vias"
                + (f", among them the manual spokes of {', '.join(spokes[:8])}" if spokes else "")
                + "; nothing the last stage laid is in it"
                + (f". {opened} connections are open (open_nets.csv)." if opened is not None else "."))
    except Exception as error:
        run.log(f"what the result is could not be written down completely ({type(error).__name__}: {str(error)[:120]}): "
                f"the placed board as the judge accepted it is the result all the same")
    return True


def _the_board_as_it_came_instead(run: Run, classes: dict, summary: Optional[dict] = None, to_place: Sequence[str] = (),
                                  judged: Optional[dict] = None) -> bool:
    """Task B-512 (the hole B-510 left; without a switch - a repair of the same worst end, D-328): A RUN OF `pcbx all`
    OR `pcbx place` DOES NOT END WITHOUT A BOARD BECAUSE THE JUDGE REFUSED WHAT IT MADE. Called when the last stage has
    named its candidate and `_the_accepted_board_instead` has not named another: no placed board of this run was ever
    accepted - the judge refused it to the end for more open connections or for findings of KiCad's alone (HR-OUT-02,
    HR-OUT-03: `_prejudge` leaves those to the copper of the last stage and takes no part back for them), or it was
    not asked - or the accepted one could not be named the result. `judged`: the notes of `_prejudge`.

    Where that candidate is a board the judge REFUSES (`_refused_at_the_end`: read as `Run.finish()` reads it; a
    candidate no verdict is kept for is judged once - the judgement finish() would pay for) the run would end with
    exit 3 and no board. Then THE BOARD AS IT CAME is the result: a copy of the input, byte for byte, named the way
    `pcbx route` names it when its time ends on a refused board (`Run.candidate(unchanged=True)` - finish() checks the
    bytes and needs no judge); the project files of the working copy go beside it as beside every result. NOTHING
    OF THIS RUN IS IN THE RESULT, and the run says so: the log, report.md, one row of deviations.csv and run.json
    (`returned_as_it_came`; `returned_unchanged` true; placement.placed 0 with every part under placement.unplaced,
    what the run had reached under placement.reached_before_the_end). EVERY PART the run was to place (`to_place`)
    COUNTS AS NOT PLACED - `Run.checks_failed`: exit 1 also where the input lacks no connection, never exit 0 and
    never exit 3. The open connections are those of the input, counted on the judge's own fill of it
    (pcbx.gate.before_state - what `pcbx route` counts on when the board it ends on is the input), each with its row
    (`_open_rows_of`). It is a board that says nothing was done - not a result to be proud of; the board the judge
    refused stays in the run's scratch and is named.

    It acts ONLY where the run ends without a board otherwise (exit 3): a candidate the judge accepts, the input
    itself, no candidate - nothing is read further and no byte of the run moves. Every step is guarded: an error
    here is logged and the run ends as the last stage left it; rows that could not be written for the input stay
    those of the last stage, the board is published all the same.
    -> True where the board as it came was named the candidate."""
    try:
        refusal = _refused_at_the_end(run)
        if refusal is None:
            return False
        refused = Path(run._candidate["board"])
        came = run.scratch("as_it_came") / run.work.pcb_path.name
        shutil.copyfile(run.project.pcb_path, came)
        if not run.input_sha256 or sha256_of(came) != run.input_sha256:
            raise RuntimeError("the copy of the input is not the board the run was started with")
        parts = sorted({str(ref) for ref in to_place})
    except Exception as error:
        run.log(f"whether the run ends without a board could not be read, or the input not be copied ({type(error).__name__}: "
                f"{str(error)[:120]}): the run ends as the last stage left it (B-512)")
        return False
    said = "; ".join(f"{entry.get('rule')}: {str(entry.get('detail', ''))[:120]}" for entry in (refusal.get("breaks") or [])[:2])
    rounds = (summary or {}).get("settle_rounds")
    taken_off = "taken off again"
    try:
        from ..route import recovery as recovery_module
        taken_off = recovery_module.TAKEN_OFF
    except Exception:                                          # the word alone: the rows below say the rest
        pass
    reason = (f"{taken_off}: {f'after {rounds} judgements ' if rounds else ''}no board of this run passed the judge ({said}); "
              f"the result is the board as it came, nothing of this run is in it")
    prepared = None
    try:
        from .. import gate as gate_module
        before = gate_module.before_state(run.project.pcb_path, run.scratch("gate"))     # kept since the run first asked
        prepared = _open_rows_of(run, came, {}, classes, reason, filled=Path(before["filled_board"]))
    except Exception as error:
        run.log(f"the open connections of the board as it came could not be written ({type(error).__name__}: "
                f"{str(error)[:120]}): the rows of open_nets.csv stay those of the last stage")
    try:
        failed = int(getattr(run, "_checks_failed", 0) or 0)
        run.checks_failed(failed + max(1, len(parts)))         # every part is NOT PLACED: exit 1, whatever the input lacks
        run.candidate(came, unchanged=True)
    except Exception as error:
        run.log(f"the board as it came could not be named the result ({type(error).__name__}: {str(error)[:120]}): "
                f"the run ends as the last stage left it (B-512)")
        return False
    try:                                                       # the board as it came is the result from here on, whatever follows
        opened = None
        if prepared is not None:
            rows, by_net, needed = prepared
            for net in sorted({row["net"] for row in run.open_nets}):       # the rows of the board the judge refused
                run.closed_net(net)
            for row in rows:
                run.open_net(row["net"], row["class"], row["gap_mm"], row["end_a"], row["end_b"], row["layer_a"],
                             row["layer_b"], row["blocker_class"], row["blocker"], row["fix_1"], row["fix_1_cost"],
                             row["fix_2"], row["fix_2_cost"], tries=row["tries"])
            total = (getattr(run, "_connections", None) or {}).get("total")
            opened = sum(by_net.values())
            run.connections(needed if total is None else total, opened, sorted(by_net))
        placement = run.facts.get("placement")
        if isinstance(placement, dict):
            reached = {"placed": placement.get("placed"), "unplaced": list(placement.get("unplaced") or [])}
            run.fact(placement={**placement, "placed": 0, "unplaced": parts, "reached_before_the_end": reached})
        asked = (judged or {}).get("accepted")
        on_the_placed = ("refused" if asked is False else "not asked" if asked is None
                         else "accepted - but that board could not be named the result")
        try:
            where = refused.resolve().relative_to(run.out.resolve()).as_posix()
        except ValueError:
            where = str(refused)
        run.fact(returned_unchanged=True, returned_as_it_came={
            "said": NOTHING_OF_THIS_RUN, "why": said, "judgements_of_the_last_stage": rounds,
            "the_judge_on_the_placed_board": on_the_placed, "judgements_of_the_placed_board": (judged or {}).get("judgements"),
            "parts_not_placed": len(parts), "connections_open": opened,
            "open_rows": "written for the board as it came" if prepared is not None else "as the last stage left them",
            "the_board_the_judge_refused": where})
        run.log(f"the last stage ends on a board the judge refuses ({said[:300]}) and no placed board of this run was accepted "
                f"(the judge on the placed board: {on_the_placed}): {NOTHING_OF_THIS_RUN} - the result is THE BOARD AS IT CAME, "
                f"byte for byte; {len(parts)} parts are not placed"
                + (f", {opened} connections open" if opened is not None else "")
                + f"; a run does not end without a board for a refusal (exit 1, not exit 3 - B-512). The board the judge "
                  f"refused: {where}")
        run.deviation("place", "*", "other", item="everything this run placed and laid",
                      reason=f"{NOTHING_OF_THIS_RUN}: the judge refused every board of it ({said[:150]}); the result is the "
                             f"board as it came, byte for byte",
                      recovery_step=f"look at the board the judge refused ({where}) and at its finding; the result itself "
                                    f"is placed by hand or by another run")
        if run.report is not None:
            run.report.text(
                f"{NOTHING_OF_THIS_RUN}: THE RESULT IS THE BOARD AS IT CAME, byte for byte. The judge "
                + ("refused the placed board to the end" if asked is False else "was not asked about the placed board"
                   if asked is None else "had accepted a placed board that could not be named the result")
                + ", and the last stage ended"
                + (f", after {rounds} judgements," if rounds else "")
                + f" on a board the judge refuses ({said[:300]}): no board of this run passed the judge. A run does not end "
                  f"without a board for that - but this one says that nothing was done: every one of the {len(parts)} parts "
                  f"counts as NOT PLACED and no track or via of the run is in the result"
                + (f"; {opened} connections are open (open_nets.csv)" if opened is not None else "")
                + f". The board the judge refused is kept in the run's scratch: {where}.")
    except Exception as error:
        run.log(f"what the result is could not be written down completely ({type(error).__name__}: {str(error)[:120]}): "
                f"the board as it came is the result all the same")
    return True


def _prejudge(run: Run, project, placed: Path, laid: Dict[str, List[str]], moved: Sequence[str], classes: dict,
              currents: dict, judged_as, seed: int = 0, keep: Sequence[str] = (), rules: Optional[dict] = None) -> tuple:
    """Ask the judge about the placed board with the copper of the blocks BEFORE the last stage routes on it: that
    stage protects every piece of copper it finds and can take off only what it laid itself, so a placement or a
    piece of block copper that breaks a hard rule would make the whole run a refused one. What the judge finds is
    answered here, a step at a time, and the judge is asked again (at most PREJUDGE_ROUNDS times):

      1. copper of the blocks that the judge names, or that a new finding of KiCad names, is taken off - all the
         copper the blocks laid on those nets;
      2. else a STARVED THERMAL RELIEF that the input does not have gets a manual spoke - a track from the pad to a
         pad of its net beside it, or into the pour (pcbx.place.mend: why a placement brings these findings with it);
      3. else, for a finding of KiCad nothing above answers (a pad that no spoke can be found for, a pad opening on
         a drawing of the board), the PART the run placed there is taken back to where the input has it, with the
         block copper joined to its pads: one part less on the board, one row in deviations.csv - and a result
         instead of a refused run. The anchor of a block (`keep`) is never taken back: its whole block hangs on it;
      4. else all the copper of the blocks comes off once (the placement stands; not when starved reliefs are all
         that is left - tracks at a pad ARE spokes); after that the parts the judge itself blames (never the anchor
         of a block, a part with more than TAKEN_BACK_PADS pads, or more than TAKEN_BACK_SHARE of the parts);
      5. else, for a refusal that only the place of a part can answer (`_placement_alone`: a supply plane the parts
         break, a part the judge blames - not more open connections or findings of KiCad's alone, which the last
         stage's copper answers: such a board goes on as it is, refused - and where the last stage ends refused as
         well, the result is the board as it came, task B-512): THE LAST RESORT (task B-510; in force
         without a switch since 2026-12-03, D-310 - a run whose last stage starts from a board refused for its
         placement can only end without one: K-501, royalblue54l_feather.place and video_4layer.place, exit 3
         and no board). Parts are taken
         back to where the input has them - whatever their size, the anchor of a block as well - in at most
         LAST_RESORT_ANSWERS steps, each judged: the parts whose PLACE the finding points at (`_fill_suspects`: a
         pour keep-out of the part on the fill the judge names, drilled pads between two pieces of it; and the
         parts the judge blames), then every part that touches that fill, then ALL parts that still stand - the
         board as it came is what the judge compares with. A part that is taken back counts as NOT PLACED: it
         is named in the report and in run.json, and the run ends with exit 1 and a board (`_stage` tells the
         run so - `Run.checks_failed` -, whatever the last stage closes of the part's connections).
      6. behind pcbx.improve.on("L-735") (task B-511), on a board the judge ACCEPTS: the gate counts KiCad's findings
         per type (HR-OUT-03) - a placed board that mends two starved thermal reliefs of the input and starves two
         OTHER pads passes it, and the score takes 7.5 points for the first (public_devobordo.place with L-703:
         the first block's own tracks to the header pins close the pour round a ground pin between them - its
         spokes end on an island; the last stage has no answer to an island). So the starved pads are told apart
         BY THEIR NAME: every pad the placed board starves and the input does not gets an answer - into the
         island a STITCHING VIA of the pad's net, onto the net's fill on another layer (`_stitch_place`: KiCad
         counts the spokes again, no connection is lost, and the last stage keeps it; of the size rules.json gives
         the net, else of its smallest); where no via fits - or the one the pad got did not help: that one comes
         off again -, the copper of the blocks that closes the island comes off and is left to the last stage
         (`_island_closers`); a pad starved without an island gets the manual spoke of step 2. Only copper this
         run laid is touched, no part moves. The board is judged once more and the answer is kept only if FEWER
         pads are newly starved and the judge still accepts it - else the board stands as it was accepted, and
         deviations.csv gets no row of it. No answer is laid that the time limit leaves no judgement for. At
         most STARVED_ANSWERS answers. `rules`: rules.json of the run (the sizes of a via of the net).
         Which pads are newly starved is read on EVERY accepted board, the switch on or off (it is asked only
         where there is one): an error in that reading is logged and the stage goes on as without it.
    One kind of answer per judgement: what the copper of step 1 caused is gone with it, and the next judgement says
    what is left.

    Before every judgement the teardrop flags of the pads and vias the blocks' signal tracks end on are set
    (HR-MFG-04, pcbx.route.teardrops - the last stage sets them for its own tracks only).
    -> (board path, the copper of the blocks that stands, the parts that stand moved, notes for run.json)"""
    from .. import gate as gate_module
    from ..designrules import Rules
    from ..route import teardrops as teardrops_module
    from . import mend as mend_module
    laid = {"tracks": list(laid["tracks"]), "vias": list(laid["vias"])}
    moved = list(moved)
    notes = {"judgements": 0, "accepted": None, "manual_spokes": [], "parts_taken_back": [], "nets_taken_off": [],
             "all_block_copper_taken_off": False, "anchors_not_taken_back": [], "last_resort": []}
    anchors = set(keep)
    if not moved and not laid["tracks"] and not laid["vias"]:
        return placed, laid, moved, notes
    state = {"board": Board.load(placed), "flagged": [], "loads": 0}
    state["board"].seed_uuids(f"{seed}/judge")
    origin = {fp.ref: fp.pose for fp in run.project.board().footprints}
    before_report: dict = {}
    try:
        before = gate_module.before_state(run.project.pcb_path, run.scratch("gate"))
        before_report = json.loads(Path(before["report"]).read_text(encoding="utf-8")) if before.get("report") else {}
    except (OSError, ValueError, KeyError) as error:
        run.log(f"the input's own findings could not be read ({type(error).__name__}): findings are not told apart")
    tried_parts: set = set()
    tried: Dict[str, set] = {}                                 # pad -> the kinds of manual spoke tried for it
    spoke_of: Dict[str, str] = {}                              # uuid of a manual spoke -> the pad it was laid for
    back_most = max(2, int(TAKEN_BACK_SHARE * len(moved)))

    def mine() -> set:
        return set(laid["tracks"]) | set(laid["vias"])

    def forget(items) -> None:
        gone = {item.uuid for item in items}
        for item in items:
            state["board"].remove(item)
        laid["tracks"] = [uuid for uuid in laid["tracks"] if uuid not in gone]
        laid["vias"] = [uuid for uuid in laid["vias"] if uuid not in gone]

    def write(name: str) -> Path:
        """The board as it stands now, with the flags of what stands, as a new file (a part that was taken back is
        moved by KiCad's own code)."""
        board = state["board"]
        own = mine()
        tracks = [item for item in board.tracks if item.uuid in own]
        vias = [item for item in board.vias if item.uuid in own]
        state["flagged"] = teardrops_module.unflag(board, state["flagged"], tracks, classes)
        state["flagged"] = state["flagged"] + teardrops_module.flag(board, tracks, vias, classes)["items"]
        path = run.scratch("placed") / name / placed.name
        kicad.copy_project_context(placed.parent, path.parent, placed.stem)
        back = bool(board.pending_moves())
        board.save(path, apply_moves=True)
        if back:                                               # KiCad wrote the file: the model is read again from it
            state["loads"] += 1
            state["board"] = Board.load(path)
            state["board"].seed_uuids(f"{seed}/judge/{state['loads']}")
            state["flagged"] = []
        return path

    def take_back(ref: str, why: str, last: bool = False) -> bool:
        """`last` (the last resort, B-510): no bound holds - an anchor, a part of any size, any number of them."""
        board = state["board"]
        pose = origin.get(ref)
        if pose is None or ref not in moved or (ref in tried_parts and not last):
            return False
        tried_parts.add(ref)
        pads = sum(1 for pad in board.fp(ref).pads if pad.copper_layers)
        if not last and (ref in anchors or pads > TAKEN_BACK_PADS or len(notes["parts_taken_back"]) >= back_most):
            reason = ("the anchor of a block" if ref in anchors else f"a part with {pads} pads: other parts hang on it"
                      if pads > TAKEN_BACK_PADS else f"{back_most} parts were taken back already")
            notes["anchors_not_taken_back"].append({"ref": ref, "why": why[:200], "kept_because": reason})
            run.log(f"{ref} is not taken back ({reason}): {why[:140]}")
            return False
        own = mine()
        doomed = {}
        for pad in board.fp(ref).pads:
            for item in board.connected_items(pad, with_zones=False):
                if getattr(item, "uuid", None) in own:
                    doomed[item.uuid] = item
        for uuid in doomed:
            spoke_of.pop(uuid, None)
        forget(list(doomed.values()))
        board.move_footprint(ref, pose[0], pose[1], pose[2], pose[3])
        moved.remove(ref)
        notes["parts_taken_back"].append({"ref": ref, "why": why[:200], "copper_items_taken_off": len(doomed)})
        if last:
            notes["parts_taken_back"][-1]["last_resort"] = True
        run.deviation("place", ref, "other", item="taken back to where the input has it", other=f"{len(doomed)} pieces of block copper at its pads taken off",
                      reason=why[:200], recovery_step="place it by hand")
        return True

    # L-735 (task B-511): pads the blocks' copper starves newly. "pending": the board as it was accepted before an answer
    # that is being judged; "deviations": the rows of deviations.csv of that answer - written when it is kept, never for
    # one that is not; "vias": (pad, layer) -> the stitching via it got (a second answer for that pad is another kind)
    starve = {"pending": None, "answers": 0, "input": None, "deviations": [], "vias": {}, "said": False}

    def newly_starved(verdict: dict) -> Optional[Dict[tuple, dict]]:
        """L-735: {(pad, layer): KiCad's finding} - the starved thermal reliefs of the judged board that the INPUT does
        not have, told apart BY THE PAD'S NAME (never by how many there are); None where KiCad's reports are not at hand."""
        path = verdict.get("after_report")
        if not before_report or not path:
            return None
        try:
            report = json.loads(Path(path).read_text(encoding="utf-8"))
            if starve["input"] is None:
                starve["input"] = set(_starved_names(before_report, run.project.board()))
            return {key: entry for key, entry in _starved_names(report, state["board"]).items() if key not in starve["input"]}
        except Exception as error:                             # this is asked on every accepted board, with the switch off
            if not starve["said"]:                             # as well: it may never cost a run its board
                starve["said"] = True
                run.log(f"the starved thermal reliefs of the placed board could not be told apart by their pads "
                        f"({type(error).__name__}: {str(error)[:80]}): they are counted, as before")
            return None

    def starved_given_up(why: str) -> tuple:
        """L-735: the answer is not kept - what `_prejudge` returns is the board as the judge accepted it before. No row
        of deviations.csv is written for it: the copper it took off stands on that board."""
        kept = starve["pending"]
        starve["pending"] = None
        starve["deviations"] = []
        record = notes["starved_newly"]
        for row in record["pads"]:
            if row["round"] == starve["answers"]:
                row["kept"] = False
        if record["kept"] is None:
            record["kept"] = False
        record["why"] = why
        notes["manual_spokes"] = kept["manual_spokes"]
        notes["accepted"] = True
        run.log(f"starved thermal reliefs the copper of the blocks made newly ({STARVED_BY_BLOCKS}): answer {starve['answers']} is "
                f"NOT kept - {why}; the board stands as the judge accepted it before")
        return kept["target"], {"tracks": list(kept["tracks"]), "vias": list(kept["vias"])}, moved, notes

    def answer_starved(newly: Dict[tuple, dict], filled) -> List[str]:
        """L-735: one answer per pad, laid on the board of this stage - a STITCHING VIA into the island its spokes end
        on (of the size rules.json gives the net; where that one finds no room, of the net's smallest size); where none
        fits - or the via the pad got did not make KiCad count its spokes: that one comes off again -, the copper of
        the blocks that closes the island comes off (left to the last stage); a pad that is starved without an island
        gets the manual spoke of step 2. The rows of deviations.csv wait until the answer is kept.
        -> what was done, in words."""
        board = state["board"]
        spokes = mend_module.Spokes(filled, Rules(filled, project.pro, project.dru), classes)
        supply = set((classes or {}).get("supply_nets") or []) | set((classes or {}).get("ground_nets") or [])
        record = notes["starved_newly"]
        done_here: List[str] = []
        for (name, layer), entry in sorted(newly.items()):
            pad, _layer, zone = mend_module.starved_pad(entry, spokes.pads, filled)
            row = {"pad": name, "net": getattr(pad, "net", None), "layer": layer, "round": starve["answers"],
                   "island": "isolated island" in str(entry.get("description", "")), "answer": None, "kept": None}
            record["pads"].append(row)
            if pad is None:
                row["answer"] = "none: the pad KiCad names was not found on the judged board"
                continue
            if not row["island"]:
                spoke = spokes.mend(pad, layer, zone, skip=tried.get(pad.name, ()))
                if spoke is None:
                    row["answer"] = "none: no manual spoke fits"
                    continue
                tried.setdefault(pad.name, set()).add(spoke["how"])
                for piece in spoke["pieces"]:
                    track = board.add_track(piece["net"], piece["layer"], piece["start"], piece["end"], piece["width"], locked=False)
                    laid["tracks"].append(track.uuid)
                    spoke_of[track.uuid] = pad.name
                notes["manual_spokes"].append({"pad": pad.name, "net": pad.net, "layer": layer, "how": spoke["how"],
                                               "to": spoke["to"], "tracks": len(spoke["pieces"])})
                if spoke["how"] == "along the pour's spoke":      # as in step 2: a reader has to know about this one
                    starve["deviations"].append((("place", pad.name, "other"), {
                        "item": "manual spoke along the pour's own spoke", "other": pad.net,
                        "reason": "the pad has one way out of its pour and KiCad wants two spokes (starved_thermal, "
                                  "HR-OUT-03): the track is counted as the second, the copper is hardly more than one",
                        "recovery_step": "join the pad to its capacitor by a track, or give it a solid zone connection"}))
                row["answer"] = f"a manual spoke ({spoke['how']})"
                done_here.append(f"{name}: a manual spoke")
                continue
            first_via = starve["vias"].get((name, layer))      # the via it got in the answer before - and it is starved still
            place = None
            if first_via is None:
                limits = spokes.rules.for_net(pad.net, layer)
                asked = (((rules or {}).get("nets") or {}).get(pad.net) or {}).get("via") or {}
                sizes = [(float(asked.get("diameter") or limits.via_diameter), float(asked.get("drill") or limits.via_drill))]
                least = asked.get("smallest") or {}
                if least.get("diameter") and least.get("drill"):   # ... where that one finds no room: the net's smallest via
                    sizes.append((float(least["diameter"]), float(least["drill"])))
                for size, drill in dict.fromkeys(sizes):
                    place = _stitch_place(filled, spokes.exact, pad, layer, zone, size, drill)
                    if place is not None:
                        break
            if place is not None:
                via = board.add_via(pad.net, place, size, drill)
                laid["vias"].append(via.uuid)
                spokes.exact.add(via)                          # the next via keeps its distance to this one
                starve["vias"][(name, layer)] = via.uuid
                row["answer"] = "a stitching via"
                row["via"] = {"at": [round(place[0], 4), round(place[1], 4)], "size_mm": size, "drill_mm": drill,
                              "layers": list(via.layers), "on_the_fill_of": _fill_layers_at(filled, pad.net, place),
                              "uuid": str(via.uuid)}
                done_here.append(f"{name}: a stitching via of {pad.net} at ({place[0]:.2f}, {place[1]:.2f})")
                continue
            own = mine()
            closers = _island_closers(filled, pad, layer, zone, own, sorted(supply))
            doomed = [item for item in list(board.tracks) + list(board.vias) if item.uuid in own and item.net in closers["take"]]
            if not doomed:
                row["answer"] = ("none: the stitching via it got did not make KiCad count its spokes, and no copper of the blocks "
                                 "lies along the island" if first_via is not None else
                                 "none: no room for a stitching via, and no copper of the blocks lies along the island")
                continue
            if first_via is not None:                          # the via that did not answer it goes with the answer that
                doomed += [item for item in board.vias if item.uuid == first_via]              # replaces it
                starve["vias"].pop((name, layer), None)
                row["the_via_of_the_answer_before"] = "taken off again: KiCad did not count the spokes with it"
            taken: Dict[str, dict] = {}
            for item in doomed:
                spoke_of.pop(item.uuid, None)
                if item.net == pad.net:                        # (the pad's own via: not copper that closed the island)
                    continue
                counted = taken.setdefault(item.net, {"items": 0, "mm": 0.0, "closed_again_by_the_last_stage": None})
                counted["items"] += 1
                counted["mm"] = round(counted["mm"] + float(getattr(item, "length", 0.0) or 0.0), 3)
            forget(doomed)
            for net in sorted(taken):
                starve["deviations"].append((("place", net, "other"), {
                    "item": "copper of its block",
                    "reason": f"taken off again: it closes the island of the pour that the thermal relief of {name} ends "
                              f"on (starved_thermal; no stitching via answers it; {STARVED_BY_BLOCKS})",
                    "recovery_step": "routed again by the last stage"}))
            row["answer"] = "the copper of the blocks that closes its island taken off"
            row["taken_off"] = taken
            done_here.append(f"{name}: the copper of the blocks on {', '.join(sorted(taken))} taken off "
                             f"({sum(entry['items'] for entry in taken.values())} items)")
        return done_here

    def starved_answer(verdict: dict, target: Path) -> object:
        """L-735 (task B-511), step 6 of the text above - asked on a board the judge ACCEPTS, and on the judgement
        after an answer. -> None: nothing of it here, the stage goes on as without the switch; "again": the board was
        changed and is judged once more; a tuple: what `_prejudge` returns (the board as it was accepted before)."""
        pending = starve["pending"]
        if pending is None and not verdict.get("ok"):
            return None
        newly = newly_starved(verdict) if verdict.get("ok") else None
        if pending is not None:
            record = notes["starved_newly"]
            record["answers_judged"] += 1
            if not verdict.get("ok"):
                told = "; ".join(f"{entry.get('rule')}: {str(entry.get('detail', ''))[:110]}" for entry in (verdict.get("breaks") or [])[:3])
                return starved_given_up(f"the judge refuses the board after it ({told})")
            if newly is None:
                return starved_given_up("KiCad's report of the board after it could not be read")
            if len(newly) >= len(pending["newly"]):
                return starved_given_up(f"{len(newly)} pads are newly starved after it, {len(pending['newly'])} before")
            record["kept"] = True
            record["newly_starved_after"] = sorted(f"{name} on {layer}" for name, layer in newly)
            for row in record["pads"]:
                if row["round"] == starve["answers"]:
                    row["kept"] = True
            starve["pending"] = None
            rows, starve["deviations"] = starve["deviations"], []
            for arguments, named in rows:                      # deviations.csv: what the answer that is KEPT changed
                run.deviation(*arguments, **named)
            run.log(f"starved thermal reliefs the copper of the blocks made newly ({STARVED_BY_BLOCKS}): answer {starve['answers']} is "
                    f"kept - {len(pending['newly'])} pads were newly starved, {len(newly)} are now"
                    + (f" ({', '.join(record['newly_starved_after'][:6])})" if newly else ""))
            if not newly or starve["answers"] >= STARVED_ANSWERS:
                return None
        else:
            if not newly or not improve.on(STARVED_BY_BLOCKS):  # asked only where a pad is newly starved: else no byte moves
                return None
            notes["starved_newly"] = {"switch": STARVED_BY_BLOCKS,
                                      "starved_on_the_input": sorted(f"{name} on {layer}" for name, layer in starve["input"]),
                                      "newly_starved_before": sorted(f"{name} on {layer}" for name, layer in newly),
                                      "newly_starved_after": None, "pads": [], "kept": None, "why": "", "answers_judged": 0}
        record = notes["starved_newly"]
        path = verdict.get("after_filled_board")
        if not path or not Path(path).is_file():
            if record["kept"] is None:
                record["kept"], record["why"] = False, "the judged board as KiCad filled it is not at hand"
            return None
        left = run.time_left()                                 # an answer needs a judgement of its own: none is laid that
        if left is not None and left < max(PREJUDGE_MIN_LEFT_S, PREJUDGE_FITS * judged_in):        # could not be judged
            if record["kept"] is None:
                record["kept"], record["why"] = False, "the time limit was too near for the judgement an answer needs"
            run.log(f"starved thermal reliefs the copper of the blocks made newly ({STARVED_BY_BLOCKS}): "
                    f"{', '.join(sorted(f'{name} on {layer}' for name, layer in newly)[:6])} - no answer is laid: the time limit "
                    f"is too near for one more judgement ({left:.0f} s left, the judge's last answer took {judged_in:.0f} s)")
            return None
        snapshot = {"target": target, "tracks": list(laid["tracks"]), "vias": list(laid["vias"]), "newly": dict(newly),
                    "manual_spokes": list(notes["manual_spokes"])}
        starve["pending"] = snapshot                          # from here on the board of this stage may differ from the file
        starve["answers"] += 1                                # the judge accepted: whatever happens, that file stands
        try:
            done_here = answer_starved(newly, Board.load(path))
        except Exception as error:                            # a board this was never asked of: the accepted board stands
            return starved_given_up(f"the answer could not be laid ({type(error).__name__}: {str(error)[:80]})")
        if not done_here:                                     # nothing was changed
            starve["pending"] = None
            starve["answers"] -= 1
            if record["kept"] is None:
                record["kept"], record["why"] = False, "nothing was found to do for them"
            run.log(f"starved thermal reliefs the copper of the blocks made newly ({STARVED_BY_BLOCKS}): "
                    f"{', '.join(sorted(f'{name} on {layer}' for name, layer in newly)[:6])} - nothing was found to do for them here")
            return None
        run.log(f"starved thermal reliefs the copper of the blocks made newly ({STARVED_BY_BLOCKS}; by the pad's name: the input has "
                f"{len(starve['input'])}, not these): {'; '.join(done_here[:8])} - the judge is asked once more")
        return "again"

    def starved_broke(error: Exception) -> object:
        """L-735: an error in the switch's own code is not the end of the run (a board it has not met, a field of another
        module that changed). It is logged and the board goes on as the judge accepted it last - the one before an answer
        that was being laid or judged -, as without the switch. -> as `starved_answer`: None, or what `_prejudge` returns."""
        kept = starve["pending"]
        starve["pending"] = None
        starve["deviations"] = []
        run.log(f"starved thermal reliefs the copper of the blocks made newly ({STARVED_BY_BLOCKS}): NOT ANSWERED - an error in the "
                f"switch's own code ({type(error).__name__}: {str(error)[:120]}); the board goes on as the judge accepted it")
        record = notes.get("starved_newly")
        if isinstance(record, dict):
            if record.get("kept") is None:
                record["kept"] = False
            record["why"] = f"an error in the switch's own code ({type(error).__name__}: {str(error)[:80]})"
            for row in record.get("pads") or []:
                if kept is not None and row.get("round") == starve["answers"]:
                    row["kept"] = False
        if kept is None:
            return None
        notes["manual_spokes"] = kept["manual_spokes"]
        notes["accepted"] = True
        return kept["target"], {"tracks": list(kept["tracks"]), "vias": list(kept["vias"])}, moved, notes

    resort = {"answers": 0, "step": 0}

    def last_resort(verdict: dict, breaks: Sequence[dict], said: str) -> str:
        """Step 5 (B-510): the next step of the last resort that takes a part back -> what was done, '' when no step
        is left (or none of them finds a part that still stands) - and '' for a refusal that copper can still
        answer (`_placement_alone`): that board goes on as it is, refused."""
        if not _placement_alone(breaks):
            return ""
        names = ("whose place the finding points at", "that touch the fill the judge names", "- ALL that still stood -")
        while resort["step"] < len(names) and resort["answers"] < LAST_RESORT_ANSWERS:
            step = resort["step"]
            resort["step"] += 1
            if step == 2:
                refs = list(moved)
            else:
                narrow: List[str] = []
                wide: List[str] = []
                fills = _named_fills(breaks)
                path = verdict.get("after_filled_board")
                if fills and path and Path(path).is_file():
                    try:
                        narrow, wide = _fill_suspects(Board.load(path), moved, fills)
                    except Exception as error:               # a board this geometry was never asked of: the next
                        run.log(f"the last resort: the parts at the fill the judge names could not be told "     # step is wider
                                f"({type(error).__name__}: {str(error)[:80]})")
                blamed = [ref for entry in breaks for ref in (entry.get("parts") or []) if ref in moved]
                refs = list(dict.fromkeys(narrow + blamed)) if step == 0 else wide
            back = [ref for ref in refs if take_back(ref, f"the last resort (nothing else answered the judge) - {said[:150]}",
                                                     last=True)]
            if back:
                resort["answers"] += 1
                notes["last_resort"].append({"step": step + 1, "what": names[step].strip("- "), "parts": back})
                return (f"THE LAST RESORT, step {step + 1} of {len(names)}: {len(back)} part(s) {names[step]} taken back to their "
                        f"place in the input ({', '.join(back[:8])}{' ...' if len(back) > 8 else ''}) - they count as not placed")
        return ""

    target = placed
    judged_in = 0.0                                            # seconds the judge's last answer took
    # the last resort (B-510) has rounds of its own (each of its answers is judged, the last one too). They are given
    # when it is first needed - a refusal that only a part's place can answer and nothing else has answered, or the
    # rounds used up on such a refusal: a row whose placed board is accepted, or refused for what copper answers,
    # is judged exactly as often as before (accept (5))
    rounds = PREJUDGE_ROUNDS
    number = 0
    while number < rounds:
        number += 1
        target = write(f"judged_{number}")
        left = run.time_left()
        # the last stage needs a judgement of its own at its end: with a limit, the judge is asked here only while
        # three times its last answer fits (esc_rev1: one judgement of the placed board took 160 - 200 s)
        if left is not None and left < max(PREJUDGE_MIN_LEFT_S, PREJUDGE_FITS * judged_in):
            run.log(f"the judge is not asked before the routing: the time limit is too near ({left:.0f} s left"
                    + (f", its last answer took {judged_in:.0f} s)" if judged_in else ")"))
            if starve["pending"] is not None:               # L-735: an answer that is not judged is not kept
                return starved_given_up("the time limit was too near to judge the board after it")
            return target, laid, moved, notes
        started = time.time()
        verdict = run.judge(target, new_items={"tracks": laid["tracks"], "vias": laid["vias"], "zones": []},
                            moved_parts=moved, classes=classes, currents=currents, profile=judged_as)
        seconds = time.time() - started
        judged_in = seconds
        notes["judgements"] = number
        # A-121: what one judgement of this board takes (the longest) - noted ON THE RUN: in no fact, and NO SWITCH IS ASKED
        # for it here (B-510 is in force without one; `_stage` reads the number behind V2-PLACE-NEVER-NO-BOARD)
        run._judged_in_s = round(max(float(getattr(run, "_judged_in_s", 0.0) or 0.0), seconds), 1)
        if verdict.get("ok") or starve["pending"] is not None:  # 6. pads the blocks' copper starves newly (L-735)
            try:
                answer = starved_answer(verdict, target)
            except Exception as error:                         # the switch's own code never costs a run its board
                answer = starved_broke(error)
            if answer == "again":
                rounds = max(rounds, number + 1)           # the answer has a judgement of its own
                continue
            if answer is not None:
                return answer
        if verdict.get("ok"):
            notes["accepted"] = True
            run.log(f"the judge accepts the placed board with the copper of the blocks ({len(moved)} parts placed, "
                    f"{len(laid['tracks'])} tracks, {len(laid['vias'])} vias; judgement {number}, {seconds:.0f} s)")
            return target, laid, moved, notes
        notes["accepted"] = False
        board = state["board"]
        breaks = verdict.get("breaks") or []
        said = "; ".join(f"{entry.get('rule')}: {str(entry.get('detail', ''))[:110]}" for entry in breaks[:3])
        did: List[str] = []
        fresh: List[dict] = []
        try:
            after_report = json.loads(Path(verdict["after_report"]).read_text(encoding="utf-8")) if verdict.get("after_report") else {}
            if before_report and after_report:                 # A-011: in pcbx's own order, never as KiCad's report came -
                fresh = _ordered(mend_module.new_findings(before_report, after_report))            # every walk below is of it
        except (OSError, ValueError) as error:
            run.log(f"KiCad's report of the placed board could not be read ({type(error).__name__})")

        if number > PREJUDGE_ROUNDS:                           # the answers below have had their rounds - only
            answer = last_resort(verdict, breaks, said)        # the last resort is left
            if not answer:
                run.log(f"the judge refuses the placed board ({said}) and nothing more is tried here: the board goes on "
                        f"as it is (judgement {number}, {seconds:.0f} s)")
                return target, laid, moved, notes
            run.log(f"the judge refuses the placed board ({said}): {answer} (judgement {number}, {seconds:.0f} s)")
            continue

        # 1. the copper of the blocks that the judge names, and what KiCad's new findings name of it
        own = mine()
        items = [item for item in list(board.tracks) + list(board.vias) if item.uuid in own]
        blamed = {str(uuid) for entry in breaks for uuid in (entry.get("uuids") or [])}
        blamed |= {str(item.get("uuid")) for entry in fresh for item in entry.get("items") or []}
        blamed &= own
        nets = {item.net for item in items if item.uuid in blamed}
        if not nets:                                           # no copper of the blocks is named: the nets the breaks name
            nets = {net for entry in breaks for net in (entry.get("nets") or [])} & {item.net for item in items}
        if blamed and blamed <= set(spoke_of):
            # only manual spokes are named (one ran under a crystal, one is too thin for the current the judge gives a
            # track from pad to pad): they go, with the other piece of the same spoke - not the whole net. Their pads
            # may get a spoke of another KIND (`tried` keeps the kind that was refused)
            pads_named = {spoke_of[uuid] for uuid in blamed}
            doomed = [item for item in items if spoke_of.get(item.uuid) in pads_named]
            for item in doomed:
                spoke_of.pop(item.uuid, None)
            forget(doomed)
            notes["manual_spokes"] = [entry for entry in notes["manual_spokes"] if entry["pad"] not in pads_named]
            did.append(f"{len(doomed)} track(s) of the manual spokes of {', '.join(sorted(pads_named))} taken off again: the judge names them")
        elif nets:
            doomed = [item for item in items if item.net in nets]
            for item in doomed:                                # a spoke that went with its net may be laid again as it was;
                pad_name = spoke_of.pop(item.uuid, None)       # one that was named itself is not laid in that kind again
                if pad_name and item.uuid not in blamed:
                    kind = next((entry["how"] for entry in notes["manual_spokes"] if entry["pad"] == pad_name), None)
                    tried.get(pad_name, set()).discard(kind)
                    notes["manual_spokes"] = [entry for entry in notes["manual_spokes"] if entry["pad"] != pad_name]
            forget(doomed)
            notes["nets_taken_off"] += sorted(nets)
            for net in sorted(nets):
                run.deviation("place", net, "other", item="copper of its block", reason=f"taken off again: the judge refused it ({said[:150]})",
                              recovery_step="routed again by the last stage")
            did.append(f"the copper of the blocks on {len(nets)} nets taken off ({len(doomed)} items: {', '.join(sorted(nets)[:6])})")

        # 2. starved thermal reliefs: a manual spoke (in a round of its own: copper that went may have been the cause)
        starved = [entry for entry in fresh if entry.get("type") == "starved_thermal"]
        unanswered = [entry for entry in fresh if entry.get("type") != "starved_thermal"
                      and not ({str(item.get("uuid")) for item in entry.get("items") or []} & own)]
        if not did and starved and verdict.get("after_filled_board") and Path(verdict["after_filled_board"]).is_file():
            filled = Board.load(verdict["after_filled_board"])
            spokes = mend_module.Spokes(filled, Rules(filled, project.pro, project.dru), classes)
            served: set = set()
            laid_now = 0
            for entry in starved:
                pad, layer, zone = mend_module.starved_pad(entry, spokes.pads, filled)
                if pad is None or layer is None:
                    unanswered.append(entry)
                    continue
                if pad.name in served:                         # the spoke of its neighbour ends on it: the next judgement says
                    continue
                standing = [item for item in list(board.tracks) if spoke_of.get(item.uuid) == pad.name]
                if standing:                                   # it has a spoke and KiCad still counts too few: that one goes
                    for item in standing:
                        spoke_of.pop(item.uuid, None)
                    forget(standing)
                    notes["manual_spokes"] = [note for note in notes["manual_spokes"] if note["pad"] != pad.name]
                done = spokes.mend(pad, layer, zone, skip=tried.get(pad.name, ()))
                if done is None:
                    unanswered.append(entry)
                    continue
                tried.setdefault(pad.name, set()).add(done["how"])
                served.add(pad.name)
                if done["to"]:
                    served.add(done["to"])
                for piece in done["pieces"]:
                    track = board.add_track(piece["net"], piece["layer"], piece["start"], piece["end"], piece["width"], locked=False)
                    laid["tracks"].append(track.uuid)
                    spoke_of[track.uuid] = pad.name
                    laid_now += 1
                where = f"to {done['to']}" if done["to"] else f"({done['how']})"
                notes["manual_spokes"].append({"pad": pad.name, "net": pad.net, "layer": layer, "how": done["how"],
                                               "to": done["to"], "tracks": len(done["pieces"])})
                if done["how"] == "along the pour's spoke":
                    run.deviation("place", pad.name, "other", item="manual spoke along the pour's own spoke", other=pad.net,
                                  reason="the pad has one way out of its pour and KiCad wants two spokes (starved_thermal, "
                                         "HR-OUT-03): the track is counted as the second, the copper is hardly more than one",
                                  recovery_step="join the pad to its capacitor by a track, or give it a solid zone connection")
                run.log(f"starved thermal relief of {pad.name} ({pad.net}, {layer}): a manual spoke {where}, "
                        f"{len(done['pieces'])} track(s)")
            if laid_now:
                did.append(f"{laid_now} track(s) laid as manual spokes")
        elif starved and not did:
            unanswered += starved

        # 3. a finding nothing above answers: the part the run placed there goes back (never the anchor of a block)
        if not did:
            owner_of = mend_module.owners(board) if unanswered else {}
            back = []
            for entry in unanswered:
                if _blind(entry.get("type")):                  # no placement decides it: no part leaves the board for it
                    continue
                ref = mend_module.part_of(board, entry, moved, owner_of=owner_of)
                if entry.get("type") == "starved_thermal":
                    pad = mend_module.starved_pad(entry, mend_module.pads_by_uuid(board), board)[0]
                    ref = pad.fp.ref if pad is not None and pad.fp.ref in moved else ref
                where = mend_module.position_of(entry)
                at = f" at ({where[0]:.2f}, {where[1]:.2f})" if where else ""
                if ref and take_back(ref, f"KiCad's DRC: {entry.get('type')}{at} - {str(entry.get('description', ''))[:80]} (HR-OUT-03); "
                                          f"nothing of the part or of the blocks' copper could answer it"):
                    back.append(ref)
            if back:
                did.append(f"{len(back)} part(s) taken back to their place in the input ({', '.join(back[:8])})")

        # 4. nothing found to do: the blocks' copper once (not for starved reliefs alone: tracks at a pad ARE spokes),
        #    then the parts the judge itself blames
        if not did:
            own = mine()
            items = [item for item in list(board.tracks) + list(board.vias) if item.uuid in own]
            # not for starved reliefs alone (tracks at a pad ARE spokes) and not for findings no copper decides
            no_use = bool(fresh) and all(entry.get("type") == "starved_thermal" or _blind(entry.get("type")) for entry in fresh) \
                and all(str(entry.get("rule")) == "HR-OUT-03" for entry in breaks)
            if items and not notes["all_block_copper_taken_off"] and not no_use:
                notes["all_block_copper_taken_off"] = True
                spoke_of.clear()
                tried.clear()
                notes["manual_spokes"] = []
                forget(items)
                run.deviation("place", "*", "other", item="all copper of the blocks", reason=f"taken off again: the judge refused the "
                              f"placed board and named no copper ({said[:150]})", recovery_step="routed again by the last stage")
                did.append(f"ALL the copper of the blocks taken off ({len(items)} items): no piece of it was named")
            else:
                named = [ref for entry in breaks for ref in (entry.get("parts") or []) if ref in moved]
                back = [ref for ref in dict.fromkeys(named) if take_back(ref, f"the judge blames the part ({said[:150]})")]
                if back:
                    did.append(f"{len(back)} part(s) the judge blames taken back to their place in the input ({', '.join(back[:8])})")
        if not did and _placement_alone(breaks):               # 5. the last resort (task B-510)
            rounds = PREJUDGE_ROUNDS + LAST_RESORT_ANSWERS + 1
            answer = last_resort(verdict, breaks, said)
            if answer:
                did.append(answer)
        if not did:
            run.log(f"the judge refuses the placed board ({said}) and nothing here can answer it: the board goes on as it "
                    f"is (judgement {number}, {seconds:.0f} s)")
            return target, laid, moved, notes
        run.log(f"the judge refuses the placed board ({said}): {'; '.join(did)} (judgement {number}, {seconds:.0f} s)")
        if number == rounds == PREJUDGE_ROUNDS and _placement_alone(breaks):
            rounds = PREJUDGE_ROUNDS + LAST_RESORT_ANSWERS + 1     # the answers above have had their rounds: the last resort's
    if starve["pending"] is not None:                         # L-735: no judgement was left for the answer
        return starved_given_up("no judgement was left for the board after it")
    return write("after_the_judge"), laid, moved, notes


def thermal_reliefs(thermal_model) -> Optional[dict]:
    """run.json `placement.thermal_reliefs`: what the thermal model (pcbx.place.thermal; None where the project does not
    count a starved relief as an error) says of THE PLACEMENT ALONE - the parts where they stand, WITHOUT the tracks and
    vias the blocks laid (`survey(alone=True)`): the pads that may have fewer spokes than the project asks for when
    KiCad fills the placed board, the judged ones and - apart - the ones a rule distance ties to a pad of their own net,
    which the placer does not judge. With the copper of the blocks in the survey a tied pad whose last spoke a track
    of its block crosses fell out of the list - no spoke at all is no starved relief - although KiCad starves it on
    the placement (B-506R (3), public_rp2040_minimal U1.2); `with_the_copper_of_the_blocks` keeps those two counts."""
    if thermal_model is None:
        return None

    def names(surveyed, tied: bool) -> List[str]:
        return sorted({f"{entry['pad']} on {entry['layer']}" for entry in surveyed
                       if entry["may_starve"] and bool(entry["tied"]) == tied})

    surveyed = thermal_model.survey(alone=True)
    routed = thermal_model.survey()
    return {"minimum_spokes": thermal_model.minimum, "zone_layers": len(thermal_model.layers),
            "pads_with_a_thermal_relief": len(surveyed),
            "pads_tied_by_a_rule_distance": len({entry["pad"] for entry in surveyed if entry["tied"]}),
            "judged_as": "the placement alone: the parts where they stand, without the tracks and vias of the blocks",
            "may_starve_after_the_placement": names(surveyed, False), "tied_pads_that_may_starve": names(surveyed, True),
            "with_the_copper_of_the_blocks": {"may_starve": len(names(routed, False)),
                                              "tied_pads_that_may_starve": len(names(routed, True))}}


def _report(run: Run, result, outcome: dict, laid: Dict[str, List[str]], judged: Optional[dict] = None,
            closed: Optional[dict] = None, thermal: Optional[dict] = None) -> None:
    report = run.report
    if report is None:
        return
    judged = judged or {}
    report.heading("Placement: block by block (place, route, lock)")
    if thermal is not None:
        left = thermal["may_starve_after_the_placement"]
        report.text(f"This project counts a thermal relief with fewer than {thermal['minimum_spokes']} spokes as an error "
                    f"(starved_thermal). {thermal['pads_with_a_thermal_relief']} pads are joined to a pour by a thermal "
                    f"relief; a place at which a pad of the part, or of a neighbour, could be left with fewer spokes was "
                    f"closed to the placer (judged from distances, before any fill). "
                    + (f"After the placement {len(left)} pads may still starve: {', '.join(left[:12])}"
                       f"{' ...' if len(left) > 12 else ''} - KiCad's fill decides." if left
                       else "After the placement no pad may starve by that judgement.")
                    + (f" Not judged: {thermal['pads_tied_by_a_rule_distance']} pads that a rule distance ties to a pad of "
                       f"their own net (a capacitor's supply pad and the pin it stands at): they are joined by a track of "
                       f"their own; {len(thermal['tied_pads_that_may_starve'])} of them may have fewer spokes than asked."
                       if thermal.get("pads_tied_by_a_rule_distance") else ""))
    if closed is not None:
        report.text(f"This project counts KiCad's library comparison (lib_footprint_mismatch) as an error, and that finding "
                    f"depends on the pose of a part. KiCad was asked for every quarter turn on both sides "
                    f"({closed['kicad_jobs']} jobs, once per project): {closed['poses']} poses of {closed['parts']} parts "
                    f"would add a finding and were closed to the placer"
                    + (": " + "; ".join(f"{ref} {', '.join(found)}" for ref, found in list(closed["by_part"].items())[:16])
                       if closed["by_part"] else "") + ".")
    report.text(f"{outcome['placed']} of {outcome['to_place']} movable parts were given a place in {result.seconds:.0f} s, "
                f"in {len(result.blocks)} blocks; {sum(1 for entry in result.blocks if entry['locked'])} blocks are routed "
                f"completely and locked. The copper of the blocks that stands after the judge's first look: "
                f"{len(laid['tracks'])} tracks, {len(laid['vias'])} vias.")
    if outcome.get("mounting_holes"):                           # B-374
        report.text("Mounting holes of the schematic, placed before the first block - corners first, then edges; pcbx adds "
                    "none of its own: " + "; ".join(entry["said"] for entry in outcome["mounting_holes"]) + ".")
    measured = outcome.get("measured") or {}
    if measured.get("said"):                                    # the summary of the blocks, also when it counts none (B-504R)
        count, of = len(measured.get("measured") or []), measured.get("with_parts_to_place", 0)
        report.text(measured["said"] + (f" After a block the via sites left and the pads without one are measured "
                                        f"(pcbx.congestion): {count} of the {of} blocks that had parts to place have "
                                        f"that measure"
                                        + (f", the last one is the measure after block {measured.get('end_after')}"
                                           if count and count < of else "") + "." if of else ""))
    not_locked = _not_locked(result.blocks)
    if not_locked:
        report.text(f"NOT LOCKED, {len(not_locked)} of {len(result.blocks)} blocks: "
                    + "; ".join(f"{entry['block']} - {entry['why'][:200]}" for entry in not_locked[:16])
                    + (" ..." if len(not_locked) > 16 else "")
                    + ". A block that is not locked is not an accepted block: its connections are left to the last stage.")
    if judged.get("judgements"):
        spokes = judged.get("manual_spokes") or []
        back = judged.get("parts_taken_back") or []
        report.text(f"The judge was asked about the placed board {judged['judgements']} time(s) before the last stage: "
                    + ("accepted" if judged.get("accepted") else "NOT accepted - the last stage goes on from a refused board")
                    + (f"; {len(spokes)} starved thermal reliefs got a manual spoke ({', '.join(entry['pad'] for entry in spokes[:10])})" if spokes else "")
                    + (f"; copper of the blocks taken off on {len(judged.get('nets_taken_off') or [])} nets" if judged.get("nets_taken_off") else "")
                    + ("; ALL the copper of the blocks taken off" if judged.get("all_block_copper_taken_off") else "")
                    + (f"; {len(back)} part(s) TAKEN BACK to their place in the input: "
                       + "; ".join(f"{entry['ref']} ({entry['why'][:90]})" for entry in back[:8]) if back else "")
                    + (f"; {sum(len(entry['parts']) for entry in judged['last_resort'])} of them in THE LAST RESORT (nothing "
                       f"else answered the judge): "
                       + "; ".join(f"step {entry['step']}, the parts {entry['what']}: {len(entry['parts'])}"
                                   for entry in judged["last_resort"]) if judged.get("last_resort") else "")
                    + ".")
    starved = judged.get("starved_newly")
    if starved:                                                # L-735 (B-511): pads the blocks' copper starved newly
        try:
            report.text(_starved_said(starved))
        except Exception as error:                             # the sentence never costs a run its board
            report.text(f"Starved thermal reliefs the copper of the blocks made newly ({starved.get('switch')}): see run.json, "
                        f"placement.the_judge_on_the_blocks.starved_newly ({type(error).__name__}).")
    plan = outcome.get("layer_plan") or {}
    report.text("Layer plan (decided before the first part was placed, HR-METHOD-02): "
                + ", ".join(f"{layer['name']} {layer['role']}" for layer in plan.get("layers") or [])
                + f"; power layer {plan.get('power_layer') or 'none'}.")
    for entry in result.fan_out:
        report.text(f"Fan-out of {entry['ic']} ({entry['pins_with_a_net']} pins with a net): {entry['joined_or_no_end_yet_needed']} "
                    f"joined or with nothing left to leave for, {entry['reserved']} with a reserved via site or lane"
                    + (f", {len(entry['without'])} without a way out: {', '.join(entry['without'][:12])}" if entry["without"] else "")
                    + ".")
    if result.corridors:
        report.table(["bus", "from", "to", "layer", "width mm", "nets"],
                     [[entry["bus"], entry["from"], entry["to"], entry["layer"], entry["width_mm"], entry["nets"]]
                      for entry in result.corridors], limit=30)
    rows = []
    for entry in result.blocks:
        route = entry.get("route") or {}
        state = "locked" if entry["locked"] else ("not locked" if route else "not routed")
        what = "; ".join(filter(None, [
            "placed in a hurry" if entry.get("placed_in_a_hurry") else "",
            "without its measure" if entry.get("without_its_measure") else "",
            f"{route.get('open_connections')} open" if route.get("open_connections") else "",
            f"boxed in: {', '.join(route.get('boxed_in') or [])[:60]}" if route.get("boxed_in") else "",
            f"reserved pins lost: {', '.join(route.get('reserved_pins_lost') or [])[:60]}" if route.get("reserved_pins_lost") else "",
            route.get("note") or ""]))
        rows.append([entry["id"], entry["anchor"], f"{entry['placed']} of {entry['to_place']}", entry["tries"],
                     f"{route.get('routed', '')} of {route.get('connections', '')}" if route else "",
                     state, what, entry["seconds"]])
    report.table(["block", "anchor", "parts placed", "tries", "connections routed", "state", "what is open", "s"], rows, limit=80)
    for name, key in (("Without a place", "unplaced"), ("Over a limit of the placement rules", "over_a_limit"),
                      ("On a place that breaks a hard rule", "break_a_hard_rule")):
        if outcome.get(key):
            report.text(f"{name}: {', '.join(outcome[key][:40])}.")


def place(project_copy, classes: Optional[dict] = None, rules: Optional[dict] = None, options: Optional[dict] = None):
    """pcbx.place.place(project_copy, classes, rules, options) -> RunResult (INTERFACES 3): `pcbx place` from Python.
    `options`: 'out' (the run folder), 'time_limit', 'seed', 'profile', 'backend'; `classes` / `rules` are used
    instead of deriving them when given; options['all'] = True runs `pcbx all`."""
    from ..cli import run_command
    options = dict(options or {})
    out = options.pop("out", None)
    command = "all" if options.pop("all", False) else "place"
    if classes is not None:
        options["classes"] = classes
    if rules is not None:
        options["rules"] = rules
    path = getattr(project_copy, "pcb_path", None) or project_copy
    return run_command(command, path, out=out, options=options)
