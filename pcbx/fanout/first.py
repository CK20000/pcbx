"""
pcbx.fanout.first - the inward fan-out BEFORE the router of the route stage (F3-3, task B-303; swarm/INTERFACES.md
B.1; switch V2-FANOUT-FIRST, which presupposes V2-FANOUT-INWARD).

    fanned = before_the_router(run, project, pristine, classes, currents, plan, rules, seed, in_pad)
    on_the_fill(run, board, fanned)                       # the stage's own fill of the board with the fan-out: KiCad decides
    brought = with_its_copper(brought, board, fanned)
    path = as_it_came(run, fanned, pristine, before, same_board)
    answer = for_the_proof(board, refs, rules, design, ...)   # the area proof of F1 calls the fan-out first (A-107):
                                                           # the ICs' fan-out, then the other pads of the planes

WHAT IT DOES. `pcbx.route.run.lay` calls `before_the_router` once its rules stand and before KiCad fills the board:
  1. on KiCad's fill of the board the stage is about to route (the input: the judge's own fill of it; a board with
     its parts placed: filled here) EVERY IC gets its inward fan-out for its supply and ground pins
     (pcbx.fanout.fan_out_board, scope "supply"): pin, stub under the body, via - under the rules the router obeys
     (the copy's rules after pcbx.rules.emit), a via in a pad only where the stage's own router may set one (the
     owner's word). Then the copper is READ AS THE JUDGE WILL READ IT (HR-PWR-01, v1's own
     pcbx.route.power.small_for_the_judge): what it would refuse - a stub beside the pour its pad hangs on is read
     with the net's whole current (N-011) - is taken back with its whole piece, and its pin leaves outward as before
     (`taken_back`). What stays is laid again, item by item, on the board AS IT CAME (the file: what KiCad adds
     when it loads a board has no place in a board of the run);
  2. with V2-POWER-REGIONS on, THE REGIONS OF F2 ARE SHAPED FROM THESE VIAS: a supply pin takes only a site its
     rail's region can come to (pcbx.power.Reach), and after the fan-out pcbx.power.build draws the regions of the
     plan's rails from their terminals - the vias just set and the through-hole pads (a board that brings regions
     of pcbx: pcbx.power.follow keeps and extends them). KiCad fills and checks that board; regions with which it
     finds an error the board did not have are taken back, and the fan-out stays.
     THE BOARD'S OWN ZONES STAND (`_left_to_the_board`): the plan of F2 is made as for a board that has no zone yet,
     and a board of the stage may bring its designer's. A rail that has a zone of its own on an inner layer is the
     designer's - no region of pcbx is drawn for it, and its supply pins take a site where THAT copper lies (KiCad's
     fill of the board as it came, on any layer); a plane is not drawn on a layer that carries another net's zone (it
     would take that copper), and the pins of such a rail are fanned out as those of a rail carried by tracks. Step 1
     and step 2 ask the same question of the same board: no region is drawn where the fan-out was told none can come;
  3. the result is saved as a file of its own - <out>/work/pcbx_out/fanout/<board>, the input's own rule files beside
     it - and THE STAGE FILLS AND ROUTES THAT FILE. The working copy and `pristine` (the board as it came) are not
     written: every later question of the stage about "the board as it came" has the answer it had.

KICAD DECIDES (`on_the_fill`, as in `pcbx fanout run`): the sites are chosen on v1's estimate of a fill. On the fill
KiCad then makes of the board with the fan-out - the stage's own next step, no check more - a served pin whose via
stands on copper that nothing joins to its plane loses its copper again before the router is built (`cut_off`).
THE PLANE of a rail that has a region of pcbx is THAT REGION - the piece of copper with its largest filled island -
not the net's largest pour on the board: the region was shaped from these vias (pcbx.fanout.inward.reaches,
`regions`). AND A REGION IS NEVER LEFT WITHOUT ITS VIAS: one this hook drew that joins fewer than two vias and
through-hole pads of its net on that fill goes off the board again (`regions.taken_back`).

THE COPPER IS COPPER OF THIS RUN: `with_its_copper` adds it to what the stage calls brought along - declared to the
judge with the rest, taken off when the judge names it, never ripped up by the retry list (it lies in no net's
result). It is a WAY OUT in the words of B-309 (`ways_out` of pcbx.route.run.lay): what hangs on nothing once the
router is done - a via whose region was not drawn - is swept at the last settle, before the judge has to name it.
The regions are zones named `pcbx region <net>`: the stage declares every zone of that name as it does its
own. A run that ends without a board the judge accepted publishes the board as it came, WITHOUT this copper
(`as_it_came`; run.json `fanout_first.published` is then false).

THE PROOF OF AN AREA (`for_the_proof`) HAS A SECOND STEP the stage does not need: the pads of the area's parts that
live on a plane and are no pins with a way under a body - a capacitor's, a diode's - get v1's own stub and via to
their plane BEFORE the round (`_to_their_planes`, pcbx.route.power.join_to_plane). Inside the round v1's
route_power_net gives a pad that hangs on a pour the same via - and takes it back at once where the judge's COUNT
of the vias of that pour is not met (the CHECKER's area esc_gate_driver, 2026-12-07: 'six vias where the judge reads
24.7 A - 16 are needed', for a pour that runs over the whole board and has, on the proof's board, the vias of one
area). An area cannot meet that count and should not: it is read and said (`counts_put_off`), the copper is read
for everything else (the width of a stub, HR-PWR-01; the length of a neck, HR-MFG-02), and the count belongs to the
board that is whole.

ITS TIME is a share of what the run has left when the stage begins (`fanout.first_share`, with the regions and
KiCad's check of them): an IC that is not begun inside it leaves outward as before (`late`), regions that could not be
checked inside it are not drawn. A run whose share is under `fanout.first_least_s` goes to the router at once.

WHERE NOTHING IS DONE (None, and the stage is what it was, byte for byte): a switch is off; the stage lays chosen
nets only (`--nets`, `pcbx place` without its last stage); the run's time leaves no room for it; no IC of the board
takes an inward fan-out or no pin found a site; the fan-out raised - the stage's log and run.json (`fanout_first`)
say which.

    fanned = {"board": Path of the board with the fan-out, "came": Path of the board it was made from,
              "uuids": {uuid of every track and via laid}, "zones": [uuid of every region drawn or changed],
              "summary": what run.json says as `fanout_first`}
    run.json `fanout_first` = {"acted": bool, "why": text (where it did not act), "scope", "in_pad", "budget_s": its
              share of the run's time (None: the run has no limit), "parts", "pins", "served", "vias", "stubs",
              "unserved", "short", "late": [ICs not begun in time], "taken_back": [{"pad", "net", "why"}] the
              pins whose copper the judge would refuse, "cut_off": [pads taken back on KiCad's fill], "by_part": {ref: {"verdict", "pins", "served", "vias",
              "unserved"}}, "regions": None | {"how": build | follow | None, "kept": bool, "zones", "rails",
              "uncovered", "errors_new", "said", "left_to_the_board": [{"net", "layer", "why"}] the rails of the plan
              the board carries itself, "taken_back": [{"net", "layer", "joins", "why"}] the regions that joined nothing
              on the stage's fill (only where one was), "errors_not_theirs": {type: count} what KiCad counted more of
              the board's OUTLINE with the regions - not held against them, pcbx.power.regions.NOT_OF_COPPER (only
              where it did)},
              "published": is its copper on the result board (false
              where the run publishes the board as it came), "fan_out_s": the fan-out alone, "seconds": all of it}
    <out>/fanout.json: the whole result of pcbx.fanout.fan_out_board (and of pcbx.power.build / follow under
    `regions`), as the stage used it.
"""
from __future__ import annotations

import gc
import time
from pathlib import Path
from typing import List, Optional, Sequence

from .. import improve

SWITCH = "V2-FANOUT-FIRST"
NEEDS = "V2-FANOUT-INWARD"
REGIONS = "V2-POWER-REGIONS"
FOLDER = "fanout"                   # the scratch folder of the board with the fan-out
REGION_ZONE = "pcbx region"         # the name every region of pcbx starts with (pcbx.power.regions.ZONE_NAME, v1's own)
SCOPE = "supply"
# (a count of KiCad's check that no copper decides - `invalid_outline`, pcbx.power.regions.NOT_OF_COPPER - is not held
#  against the regions: `regions.errors_not_theirs` and the log say it)


def on() -> bool:
    """Both switches: this one and the fan-out's own."""
    return bool(improve.on(SWITCH)) and bool(improve.on(NEEDS))


def _said(run, summary: dict, why: str) -> None:
    summary.update(acted=False, why=why)
    run.fact(fanout_first=summary)
    run.log(f"fan-out first: nothing was laid before the router - {why}")


def _own_regions(board) -> List[object]:
    return [zone for zone in board.copper_zones if (zone.name or "").startswith(REGION_ZONE) and not zone.is_rule_area]


def _left_to_the_board(board, rails: Sequence[dict]) -> List[dict]:
    """THE BOARD'S OWN ZONES STAND: the rails of `rails` the stage does NOT draw, each with the reason - the ONE rule of
    pcbx.power (pcbx.power.regions.left_to_the_board, task B-316; it was written here first, after CHECKER-2's FAIL on
    royalblue54l_feather.route): a rail the board carries itself on the plan's layer or on another inner layer, and a
    PLANE whose layer carries a zone of another net. `pcbx power build` / `follow` and pcbx.power.Reach read the same.
    -> [{"net", "layer", "as", "why", "carried": [layers], "on_its_layer": is one of them the plan's layer}]"""
    from ..power import regions as regions_module
    return regions_module.left_to_the_board(board, rails)


def _for_the_stage(plan: dict, left: Sequence[dict]) -> dict:
    """The plan as the stage hands it to pcbx.power: without the rails left to the board (`_left_to_the_board`) that
    pcbx.power would draw all the same - those the board carries on ANOTHER layer than the plan's, and the planes over
    another net's zone. A rail the board carries on the plan's own layer stays in it: pcbx.power.build keeps such a
    rail itself, and pcbx.power.Reach knows where a via of it can be joined on that layer. (pcbx.power would keep the
    others as well - the one rule is its own since B-316 -; the stage says them itself, as `left_to_the_board`, and
    counts no terminal of them as uncovered.)"""
    gone = {row["net"] for row in left if not row["on_its_layer"]}
    if not gone:
        return plan
    out = dict(plan)
    out["rails"] = [rail for rail in plan.get("rails") or [] if rail.get("net") not in gone]
    out["region_order"] = [net for net in plan.get("region_order") or [] if net not in gone]
    return out


def _to_build(board, rails: Sequence[dict], left: Sequence[dict] = ()) -> List[dict]:
    """The rails pcbx.power.build will draw on this board for the stage: on a copper layer of it and not left to the
    board (`_left_to_the_board`: with it, no zone of the rail on the layer that pcbx did not draw - what
    pcbx.power.build keeps itself)."""
    kept = {row["net"] for row in left} | {row["net"] for row in _left_to_the_board(board, rails)}
    return [rail for rail in rails if rail["layer"] in board.copper_layers and rail["net"] not in kept]


def _regions(run, board, pristine, power_plan: dict, rules: dict, design, context, same_board: bool, until: Optional[float],
             left: Sequence[dict] = ()) -> Optional[dict]:
    """Step 2 of the module text on `board` (the fan-out lies on it). `power_plan`: the plan for the stage
    (`_for_the_stage`); `left`: the rails left to the board (`_left_to_the_board`) - they are not drawn, and said.
    `until`: the moment (time.time()) the hook's share of the run's time is used up, None where the run has no limit.
    -> None where the plan has no rail to draw and none was left to the board, else {"how": build | follow | None
    (nothing was asked of pcbx.power), "kept", "zones": [uuid], "rails", "uncovered", "errors_new", "said",
    "left_to_the_board": [{"net", "layer", "why"}], "result": the whole result of pcbx.power.build / follow} - and
    "errors_not_theirs" where KiCad counted more of pcbx.power.regions.NOT_OF_COPPER with the regions than without."""
    from .. import gate as gate_module
    from .. import power
    from ..power import regions as regions_module
    rails = power.rails_of(power_plan)
    own = _own_regions(board)
    stands = [{"net": row["net"], "layer": row["layer"], "why": row["why"]} for row in left]
    elsewhere = [row for row in left if not row["on_its_layer"]]        # (what pcbx.power.build does not say itself)
    as_it_came = "; ".join(f"{row['net']} on {row['layer']}: {row['why']}" for row in elsewhere[:3])
    if not own and not _to_build(board, rails, left):
        if not elsewhere:
            return None
        return {"how": None, "kept": True, "zones": [], "rails": 0, "uncovered": 0, "errors_new": {},
                "said": f"no region was drawn - left to the board as it came: {as_it_came}", "left_to_the_board": stands,
                "result": None}
    work = run.scratch("fanout_regions")
    mark = board.mark()
    known = {zone.uuid for zone in board.copper_zones}
    out = {"how": "follow" if own else "build", "kept": True, "zones": [], "rails": 0, "uncovered": 0, "errors_new": {},
           "said": "", "left_to_the_board": stands, "result": None}

    def no_time() -> str:
        """"" where KiCad's fill and check of the board fit into the hook's time: once more than the stage's own check
        of the input (twice where parts were placed first, with a half for the measure of the necks)."""
        if until is None:
            return ""
        judged = gate_module.before_state(run.project.pcb_path, run.scratch("gate"))      # (the stage's own first step: made once)
        needs = float(judged.get("seconds") or 0.0) * (1.5 if same_board else 3.0)
        left = until - time.time()
        return "" if needs <= left else (f"KiCad's check of them takes about {needs:.0f} s and {max(0.0, left):.0f} s of the "
                                         f"fan-out's share of the run's time are left")

    if own:                                               # the board brings regions of pcbx: they are kept and extended
        late = no_time()
        if late:
            out.update(kept=False, said=f"the regions the board brings were not followed: {late}")
            return out
        made = power.follow(board, power_plan, rules, design, project=pristine, work=work, context=context)
        new = dict((made.get("judge") or {}).get("errors_new") or {})              # (a follow has decided on them itself)
        not_theirs = dict((made.get("judge") or {}).get("errors_not_theirs") or {})
    else:
        made = power.build(board, power_plan, rules, design, context=context)      # the plan alone: KiCad is asked for zones that were drawn
        new, not_theirs = {}, {}
        if made.get("zones"):
            late = no_time()
            if late:
                board.undo(mark)
                out.update(kept=False, said=f"no region was drawn: {late}")
                return out
            judged = power.judge(pristine, board, work, made, before=not same_board)
            made["judge"] = judged
            regions_module._name_the_bare(made)           # (what KiCad's fill leaves bare is in `uncovered`, as after `build` with a project)
            if same_board:                                # the board as it came is the run's input: its check is made already
                had = gate_module.before_state(run.project.pcb_path, run.scratch("gate")).get("errors_by_type") or {}
                new, not_theirs = regions_module.of_copper(
                    {name: int(count) - int(had.get(name, 0)) for name, count in sorted((judged.get("errors_by_type") or {}).items())
                     if int(count) > int(had.get(name, 0))})
            else:
                new = dict(judged.get("errors_new") or {})
                not_theirs = dict(judged.get("errors_not_theirs") or {})
    drawn = [zone.uuid for zone in board.copper_zones if zone.uuid not in known]
    changed = sorted({str(row.get("uuid")) for row in made.get("zones") or [] if row.get("uuid")} | set(drawn))
    out.update(zones=changed, rails=len(made.get("rails") or []), uncovered=len(made.get("uncovered") or []), errors_new=new, result=made)
    if not_theirs:
        out["errors_not_theirs"] = not_theirs
    if not changed:
        kept = "; ".join(f"{entry['net']} on {entry['layer']}: {entry['why']}" for entry in (made.get("kept") or [])[:3])
        bare = sorted({entry["net"] for entry in made.get("uncovered") or []})
        out["said"] = ("no region was drawn"
                       + (f" - {', '.join(bare[:6])}: fewer than two terminals could be joined" if bare else "")
                       + (f" - kept: {kept}" if kept else "")
                       + (f" - left to the board as it came: {as_it_came}" if as_it_came else "")
                       + ("" if bare or kept or as_it_came else " - no rail of the plan has two terminals on its layer"))
    elif new and not own:                                 # (a follow has taken back what cost something itself)
        board.undo(mark)
        out.update(kept=False, zones=[],
                   said="the regions were taken back: with them KiCad's DRC finds errors the board did not have - "
                        + ", ".join(f"{name} ({count})" for name, count in sorted(new.items())))
    else:
        out["said"] = (f"{len(changed)} region(s) of {out['rails']} rail(s) shaped from the vias of the fan-out and the through-hole "
                       f"pads" + (f"; {out['uncovered']} terminal(s) stand in no region" if out["uncovered"] else "")
                       + (f"; left to the board as it came: {as_it_came}" if as_it_came else ""))
    if not_theirs and changed and out["kept"]:
        out["said"] += ("; KiCad counts " + ", ".join(f"{name} ({count})" for name, count in sorted(not_theirs.items()))
                        + " more than on the board as it came - the board's outline is not copper, and KiCad counts what is "
                          "wrong with one differently from check to check: not held against the regions")
    return out


def before_the_router(run, project, pristine, classes: dict, currents: dict, plan: dict, rules: dict, seed, in_pad: bool) -> Optional[dict]:
    """See the module text. `run`: the pcbx.run.Run of the stage; `project`: its working copy (run.work, the rules the
    router obeys beside the board); `pristine`: the board as it came with the input's own rule files; `classes`,
    `currents`, `plan` (pcbx.layerplan.plan), `rules` (rules.json): the stage's own; `seed`: the run's; `in_pad`: may
    the stage's router set a via in a pad. -> `fanned` or None."""
    if not on():
        return None
    from .. import params
    started = time.time()
    summary = {"acted": False, "why": "", "scope": SCOPE, "in_pad": bool(in_pad), "budget_s": None}
    if run.options.get("nets"):
        _said(run, summary, "the stage lays chosen nets only: a fan-out of every IC was not asked for")
        return None
    left = run.time_left()
    until = None                                          # the moment (time.time()) its share of the run's time is used up
    if left is not None:
        context = params.Context(project=project, rules=rules, classes=classes, layer_plan=plan)
        budget = float(params.resolve("fanout.first_share", context).value) * max(0.0, float(left))
        least = float(params.resolve("fanout.first_least_s", context).value)
        summary["budget_s"] = round(budget, 1)
        if budget < least:
            _said(run, summary, f"its share of the time the run has left is {budget:.0f} s, and {least:.0f} s is the least it is begun with")
            return None
        until = started + budget
    with run.stage("fan-out first"):
        try:
            fanned = _fan_out(run, project, pristine, classes, currents, plan, rules, seed, in_pad, summary, until)
        except Exception as error:                        # the fan-out never costs the run its board: said, and the stage goes on
            _said(run, summary, f"the fan-out raised {type(error).__name__}: {' '.join(str(error).split())[:300]}")
            return None
    summary["seconds"] = round(time.time() - started, 1)
    run.fact(fanout_first=summary)
    gc.collect()                                          # its router and fields are gone before the stage builds its own
    return fanned


def _as_the_judge_reads(router, result: dict, run) -> List[dict]:
    """The copper of the fan-out, read as the judge will read it BEFORE the stage begins (HR-PWR-01 through v1's own
    pcbx.route.power.small_for_the_judge, on KiCad's fill of the board): a stub that is no bridge - its pad hangs on a
    pour of its net as well - is read with the NET's whole current (N-011), a layer change with fewer vias than that
    current needs likewise. What would be refused goes with its whole piece from pad to pad (no end is left on
    nothing), and its pin leaves outward as before: v1 leaves such a pad on its pour. (Found on esc_rev1.route,
    2026-12-07: ten ground pins got their via, v1's judge-fit took 83 items of GND back by branches in two passes,
    the judge refused the board twice for 'GND 11 -> 14 open, track_dangling 0 -> 2', and the run fell back to its
    checkpoint.) And HR-MFG-02: a stub that is narrower than the
    width of its net - as narrow as a fine-pitch pad - and longer than ONE narrow run may be (2.0 mm; v1 lays 1.9) goes
    with its via (h743_fc.route, 2026-12-07: 3.10 mm of 0.1 mm track of /GND, a judgement of 87 s for three items). -> [{"pad", "net", "why"}] the pins that lost their way; the rows of `result` are settled."""
    from ..route import power as power_module
    from ..route.ripup import pieces_of
    from . import inward
    pours = next((guard for guard in router.guards if isinstance(guard, power_module.Pours)), None)
    why: dict = {}
    rule_of: dict = {}                                    # uuid -> the rule it would break (HR-PWR-01 where none is written)
    for _round in range(3):
        doomed: set = set()
        for net in sorted({item.net for item in router.laid}):
            for entry in power_module.small_for_the_judge(router, net):
                items = entry["items"] if entry["kind"] == "vias" else [entry["item"]]
                said = (f"{entry.get('all', len(items))} via(s) where the judge reads {entry['amps']:g} A ({entry['why']}) and "
                        f"{entry['needs']} are needed" if entry["kind"] == "vias" else
                        f"{items[0].width:g} mm where the judge reads {entry['amps']:g} A ({entry['why']}) and {entry['needs']:g} mm are needed")
                for item in items:
                    doomed.add(item.uuid)
                    why.setdefault(item.uuid, said)
        # HR-MFG-02: ONE run of track narrower than the width of its net stays below 2.0 mm - a stub that is as narrow as
        # its fine-pitch pad and runs further than that to its via is refused whole (h743_fc.route, 2026-12-07: '/GND on
        # F.Cu near (136.48, 94.14): 3.10 mm of 0.1 mm track in one run', one judgement of 87 s spent on three items)
        by_uuid = {item.uuid: item for item in router.laid}
        for part in result["parts"]:
            stubs: dict = {}
            for row in part["stubs"]:
                if row.get("uuid") in by_uuid:
                    stubs.setdefault(row["pad"], []).append(by_uuid[row["uuid"]])
            for pad in sorted(stubs, key=inward._pad_key):
                narrow = power_module.narrow_length(router, stubs[pad][0].net, stubs[pad])
                if narrow > power_module.NECK_RUN_MAX_MM + 1e-9:
                    for item in stubs[pad]:
                        doomed.add(item.uuid)
                        if item.uuid not in why:              # (what HR-PWR-01 named first keeps its own sentence and rule)
                            why[item.uuid] = (f"its stub is {narrow:.2f} mm of track narrower than the width of its net, and "
                                              f"one narrow run stays below 2 mm")
                            rule_of[item.uuid] = "HR-MFG-02"
        if not doomed:
            break
        whole = pieces_of(router, router.board, doomed)
        for uuid in whole:                                # the rest of a piece goes for the item that was named
            first_named = next(name for name in sorted(doomed) if name in why)
            why.setdefault(uuid, why[first_named])
            if first_named in rule_of:
                rule_of.setdefault(uuid, rule_of[first_named])
        power_module.take_back(router, pours, [item for item in router.laid if item.uuid in whole])
    alive = {item.uuid for item in router.laid}
    lost: List[dict] = []
    for part in result["parts"]:
        gone = [row for kind in ("vias", "stubs") for row in part[kind] if row.get("uuid") not in alive]
        if not gone:
            continue
        reason = {row["pad"]: why.get(row.get("uuid"), "its piece of copper was taken back") for row in gone}
        rules_named = {row["pad"]: rule_of.get(row.get("uuid"), "HR-PWR-01") for row in gone}
        part["vias"] = [row for row in part["vias"] if row.get("uuid") in alive]
        part["stubs"] = [row for row in part["stubs"] if row.get("uuid") in alive]
        part["shared"] = [row for row in part.get("shared") or [] if row.get("via") in alive]
        have = {row["pad"] for kind in ("vias", "stubs", "shared") for row in part[kind]}
        for entry in part.get("exposed") or []:           # an exposed pad: what is left of its own vias
            entry["vias"] = sum(1 for row in part["vias"] if row.get("exposed") and row["pad"] == entry["pad"])
        for name in [name for name in part["served"] if name not in have]:
            part["served"].remove(name)
            pad = next((pad for pad in router.board.fp(part["ref"]).pads if pad.name == name), None)
            said = reason.get(name) or next(iter(reason.values()))
            rule = rules_named.get(name) or next(iter(rules_named.values()))
            part["unserved"].append({"pad": name, "net": pad.net if pad is not None else None,
                                     "reason": f"taken back before the router: read as the judge will read it ({rule}), {said}",
                                     "first_failed": {"test": "current", "by": said,
                                                      "at": [round(float(pad.pos[0]), 4), round(float(pad.pos[1]), 4)] if pad is not None else None}})
            lost.append({"pad": name, "net": pad.net if pad is not None else None, "why": said, "rule": rule})
        part["unserved"].sort(key=lambda entry: inward._pad_key(entry["pad"]))
    if lost:
        parts = result["parts"]
        result["totals"].update(served=sum(len(part["served"]) for part in parts), vias=sum(len(part["vias"]) for part in parts),
                                unserved=sum(len(part["unserved"]) for part in parts))
        run.log(f"fan-out first: {len(lost)} pin(s) lose their way under the body again - read as the judge will read it "
                f"({', '.join(sorted({entry['rule'] for entry in lost}))}) their copper would be refused, and they stay as they were: "
                + "; ".join(f"{entry['pad']} ({entry['net']}): {entry['why']}" for entry in lost[:4]) + (" ..." if len(lost) > 4 else ""))
    return lost


def _fan_out(run, project, pristine, classes, currents, plan, rules, seed, in_pad, summary: dict, until: Optional[float]) -> Optional[dict]:
    from .. import gate as gate_module
    from .. import kicad, params
    from ..board import Board
    from ..designrules import Rules
    from ..project import Project
    from ..run import sha256_of, write_json
    from . import inward
    name = project.pcb_path.name
    in_force = Project.open(project.pcb_path)             # the copy's rules after emit(): what the router obeys
    same_board = sha256_of(project.pcb_path) == run.input_sha256
    # THE BOARD THE SITES ARE CHOSEN ON IS KICAD'S FILL OF THE BOARD AS IT CAME: the pours that already join a pad, the
    # fill a ground via has to land in and what the judge will read are known only there. The run's input: the judge's
    # own fill of it (the stage's first step - made once); a board with parts placed first: KiCad fills it here
    if same_board:
        came = Path(str(gate_module.before_state(run.project.pcb_path, run.scratch("gate"))["filled_board"]))
    else:
        came = run.scratch("fanout_came") / name
        kicad.refill_zones(pristine.pcb_path, came)
    filled = Board.load(came)
    filled.seed_uuids(f"{seed}:fan-out first, on the fill")
    design = Rules(filled, in_force.pro, in_force.dru)
    context = params.Context(project=project, board=filled, rules=rules, classes=classes, layer_plan=plan)
    reach, power_plan, left = None, None, []
    if improve.on(REGIONS):                               # F2 is on: a supply pin's via stands where its region can come (D-017)
        from .. import power
        chosen = power.layers(project, classes, currents)  # (made as for a board that has no zone yet)
        left = _left_to_the_board(filled, power.rails_of(chosen))     # THE BOARD'S OWN ZONES STAND
        power_plan = _for_the_stage(chosen, left)
        # (pcbx.power.Reach reads the same rule: a rail the board carries on a layer of its designer's choice has ITS
        #  zones as its home - KiCad's fill of the board as it came -, a plane that is not drawn has no reach)
        reach = power.Reach(filled, chosen, rules, design, context=context)
        if left:                                           # one line: which rails, and the first reason in full
            named = ", ".join(
                f"{row['net']} ("
                + ("its own zone on " + ", ".join(row["carried"]) if row["carried"] else "no plane over the zone on " + row["layer"])
                + ")" for row in left[:8])
            run.log(f"fan-out first, F2: {len(left)} rail(s) of the plan are left to the board as it came - {named}"
                    f"{' ...' if len(left) > 8 else ''}. {left[0]['net']}: {left[0]['why']}")
    router = inward._router_for(filled, design, rules, classes, plan, bool(in_pad))
    deadline = None if until is None else time.perf_counter() + (until - time.time())
    result = inward.fan_out_board(filled, rules, design, classes=classes, layer_plan=plan, scope=SCOPE, reach=reach,
                                  in_pad=bool(in_pad), router=router, context=context, deadline=deadline)
    late = list(result.get("late") or [])
    summary.update(late=late, fan_out_s=result["seconds"])
    if late:
        run.log(f"fan-out first: {len(late)} IC(s) were not begun inside its share of the run's time ({summary['budget_s']} s) and "
                f"leave outward: {', '.join(late[:12])}{' ...' if len(late) > 12 else ''}")
    taken_back = _as_the_judge_reads(router, result, run)
    totals = result["totals"]
    summary.update(parts=totals["parts"], pins=totals["pins"], served=totals["served"], vias=totals["vias"],
                   stubs=sum(len(part["stubs"]) for part in result["parts"]), unserved=totals["unserved"], short=totals["short"],
                   taken_back=taken_back, cut_off=[],
                   by_part={part["ref"]: {"verdict": part["verdict"], "pins": part["pins"], "served": len(part["served"]),
                                          "vias": len(part["vias"]), "unserved": len(part["unserved"])} for part in result["parts"]},
                   regions=None)
    if not router.laid:
        if totals["parts"]:
            why = (f"no pin of the {totals['parts']} IC(s) in scope has a way under its body ({totals['pins']} supply and ground "
                   f"pins asked" + (f", {len(taken_back)} taken back as the judge would read them" if taken_back else "") + ")")
        elif late:                                        # (CHECKER-2, 2026-12-08: every IC late was said as 'the board has no IC')
            why = (f"none of the {len(late)} IC(s) of the board was begun inside the fan-out's share of the run's time "
                   f"({summary['budget_s']} s): they leave outward as before")
        else:
            why = "the board has no IC"
        _said(run, summary, why)
        return None
    for part in result["parts"]:
        if not part["pins"]:
            continue
        failed: dict = {}
        for entry in part["unserved"]:
            test = (entry.get("first_failed") or {}).get("test") or "the decision"
            failed[test] = failed.get(test, 0) + 1
        run.log(f"fan-out first {part['ref']} ({part['verdict']}): {len(part['served'])} of {part['pins']} supply and ground pins "
                f"have their way under the body, {len(part['vias'])} via(s)"
                + (f"; {len(part['unserved'])} leave outward ({', '.join(f'{test} {count}' for test, count in sorted(failed.items()))})"
                   if part["unserved"] else ""))
    # THE COPPER IS LAID AGAIN ON THE BOARD AS IT CAME (the file, not KiCad's fill of it: what KiCad adds on load has no
    # place in a board of the run - B-333), in the order it was laid, under uuids of this board's own sequence
    board = Board.load(project.pcb_path)
    board.seed_uuids(f"{seed}:fan-out first")             # its own sequence: the router's uuids start from the filled board
    uuids = set(inward.lay_again(board, result).values())  # (the rows of `result` name the items of THIS board from here on)
    regions = None
    if power_plan is not None:
        mark = board.mark()
        try:
            regions = _regions(run, board, pristine, power_plan, rules, Rules(board, in_force.pro, in_force.dru),
                               params.Context(project=project, board=board, rules=rules, classes=classes, layer_plan=plan),
                               same_board, until, left)
        except Exception as error:                        # the regions never cost the run its fan-out
            board.undo(mark)
            regions = {"how": None, "kept": False, "zones": [], "rails": 0, "uncovered": 0, "errors_new": {},
                       "said": f"the regions raised {type(error).__name__}: {' '.join(str(error).split())[:300]}",
                       "left_to_the_board": [{"net": row["net"], "layer": row["layer"], "why": row["why"]} for row in left],
                       "result": None}
        if regions is not None:
            run.log(f"fan-out first, the regions of F2 ({regions['how'] or 'none drawn'}): {regions['said']}")
            summary["regions"] = {key: value for key, value in regions.items() if key != "result"}
    folder = run.scratch(FOLDER)
    kicad.copy_project_context(pristine.dir, folder, pristine.name, pristine.name, with_schematic=False)
    written = board.save(folder / name)
    document = {**result, "scope": SCOPE, "in_pad": bool(in_pad), "reach": "pcbx.power.Reach" if reach is not None else None,
                "taken_back": taken_back, "cut_off": [], "regions": None if regions is None else regions.get("result")}
    run.wrote(write_json(run.out / "fanout.json", document))
    summary.update(acted=True, published=True)
    run.log(f"fan-out first: {totals['served']} of {totals['pins']} supply and ground pins of {totals['parts']} IC(s) have their "
            f"stub and via under the body ({totals['vias']} vias) - copper of this run, laid before the router: declared to the "
            f"judge, taken off when it names it")
    return {"board": Path(written), "came": Path(project.pcb_path), "uuids": uuids,
            "zones": list((regions or {}).get("zones") or []), "summary": summary, "result": result, "document": document}


def on_the_fill(run, board, fanned: Optional[dict]) -> List[str]:
    """KICAD DECIDES, as in `pcbx fanout run`: the stage has just had KiCad fill the board that carries the fan-out
    (`board`: that fill, loaded). A served pin whose via stands there on copper that nothing joins to its plane - a
    cut-off island: the sites were chosen on v1's estimate of a fill, the fill is KiCad's - loses its copper again
    before the router is built (pcbx.fanout.inward.reaches / take_back) and leaves outward as before.
    -> the pins that lost their way; run.json `fanout_first.cut_off` names them."""
    if not fanned or not fanned.get("result"):
        return []
    from . import inward
    result, summary = fanned["result"], fanned["summary"]
    try:
        # (the regions of pcbx are the planes of the vias they were shaped from - not the net's largest pour)
        cut = list(inward.reaches(board, result, regions=_regions_by_net(board)).get("cut_off") or [])
    except Exception as error:                            # the reading never costs the run its board: said, the copper stays
        run.log(f"fan-out first: the reading of KiCad's fill raised {type(error).__name__}: {' '.join(str(error).split())[:200]} "
                f"- the copper stays as it was laid")
        return []
    if not cut:
        _regions_that_join_nothing(run, board, fanned)
        return []

    def laid_now() -> set:
        return {row["uuid"] for part in result["parts"] for kind in ("vias", "stubs") for row in part[kind] if row.get("uuid")}

    before = laid_now()
    lost = inward.take_back(board, result, cut, "on KiCad's fill its via stands on copper that nothing joins to its plane "
                                               "(a cut-off island)")
    fanned["uuids"] -= before - laid_now()
    totals = result["totals"]
    summary.update(served=totals["served"], vias=totals["vias"], unserved=totals["unserved"], cut_off=list(lost),
                   stubs=sum(len(part["stubs"]) for part in result["parts"]))
    for part in result["parts"]:
        if part["ref"] in summary.get("by_part", {}):
            summary["by_part"][part["ref"]].update(served=len(part["served"]), vias=len(part["vias"]), unserved=len(part["unserved"]))
    run.fact(fanout_first=summary)
    if fanned.get("document") is not None:                # <out>/fanout.json says it too
        from ..run import write_json
        fanned["document"]["cut_off"] = list(lost)
        write_json(run.out / "fanout.json", fanned["document"])
    run.log(f"fan-out first: {len(lost)} pin(s) lose their way under the body again - on KiCad's fill their via stands on a "
            f"piece of copper that nothing joins to its plane: {', '.join(lost[:8])}{' ...' if len(lost) > 8 else ''}")
    _regions_that_join_nothing(run, board, fanned)
    return lost


def _regions_by_net(board) -> dict:
    """{net: [uuid]} of the zones `pcbx region <net>` of a board: for pcbx.fanout.inward.reaches the planes of their rails."""
    found: dict = {}
    for zone in _own_regions(board):
        found.setdefault(zone.net, []).append(str(zone.uuid))
    return found


def _joined_by(board, zone) -> int:
    """How many vias and through-hole pads of its net a region joins: those that touch its copper on its layer -
    KiCad's fill where the board is filled, else its outline."""
    from shapely.geometry import Point
    count = 0
    for layer in zone.layers:
        copper = zone.fill(layer) if zone.is_filled else zone.outline
        if copper is None or copper.is_empty:
            continue
        for via in board.vias:
            if via.net == zone.net and layer in via.layers and copper.distance(Point(via.x, via.y)) <= float(via.size) / 2.0 + 1e-3:
                count += 1
        for pad in board.net_pads().get(zone.net, []):
            if layer in pad.copper_layers and len(pad.copper_layers) > 1 \
                    and copper.distance(Point(pad.pos)) <= min(float(pad.w), float(pad.h)) / 2.0 + 1e-3:
                count += 1
    return count


def _regions_that_join_nothing(run, board, fanned: dict) -> List[dict]:
    """A REGION IS NEVER LEFT WITHOUT ITS VIAS (CHECKER-2's second finding, 2026-12-08): a region this hook drew that
    joins fewer than two vias and through-hole pads of its net on the stage's fill - its vias were taken back, or
    KiCad's fill did not come to them - is no region: it goes off the board before the router is built, and run.json
    says so (`fanout_first.regions.taken_back`: [{"net", "layer", "joins", "why"}]). A region the board brought is
    not touched. -> what was taken back."""
    drawn = {str(uuid) for uuid in fanned.get("zones") or ()}
    gone: List[dict] = []
    for zone in [zone for zone in _own_regions(board) if str(zone.uuid) in drawn]:
        joins = _joined_by(board, zone)
        if joins >= 2:
            continue
        gone.append({"net": zone.net, "layer": ", ".join(zone.layers), "uuid": str(zone.uuid), "joins": joins,
                     "why": f"on the stage's fill it joins {joins} via(s) and through-hole pad(s) of {zone.net}: a region joins two "
                            f"or more"})
        board.remove(zone)
    if not gone:
        return []
    off = {row["uuid"] for row in gone}
    fanned["zones"] = [uuid for uuid in fanned.get("zones") or () if str(uuid) not in off]
    summary = fanned["summary"]
    word = summary.get("regions")
    if isinstance(word, dict):
        word["zones"] = list(fanned["zones"])
        word["taken_back"] = list(word.get("taken_back") or []) + [{key: row[key] for key in ("net", "layer", "joins", "why")} for row in gone]
    run.fact(fanout_first=summary)
    run.log(f"fan-out first, the regions of F2: {len(gone)} region(s) taken off the board again - "
            + "; ".join(f"{row['net']} on {row['layer']}: {row['why']}" for row in gone[:4]) + (" ..." if len(gone) > 4 else ""))
    return gone


class _InTheArea:
    """v1's Pours as pcbx.route.power.join_to_plane asks them, with ONE answer changed: the cells of a plane a via may
    arrive at are those where its land stays in the area and off what is reserved (`open_cells`: bool [ny, nx] of the
    router's grid). Everything else is the Pours' own."""

    def __init__(self, pours, open_cells):
        self._pours, self._open = pours, open_cells

    def targets(self, net, pad, *more, **named):
        found = self._pours.targets(net, pad, *more, **named)
        return {key: point for key, point in found.items() if self._open[key[1], key[2]]}

    def __getattr__(self, name):
        return getattr(self._pours, name)


def _to_their_planes(board, refs: Sequence[str], rules: dict, classes: Optional[dict], router, area, reserved: Sequence[object],
                     scope: str, deadline: Optional[float]) -> dict:
    """STEP 2 OF `for_the_proof` - THE PADS OF THE AREA'S PARTS THAT LIVE ON A PLANE AND HAVE NO VIA YET: the pad of a
    capacitor, of a diode, of a resistor on ground or on a supply, and the pin of an IC that found no way under its body.
    Each gets v1's own way to its plane (pcbx.route.power.join_to_plane, as the first step of route_power_net gives it):
    the search runs from the pad to the nearest cell of the plane, a stub sized for the pad's own current and a via - ONE
    via where the pad hangs on a pour that a plane holds already (the vias of one piece of copper share its current,
    N-019c), else as many as the pad's own current needs. The plane is a zone of the net on a layer that carries no
    tracks (v1's Pours.plane_layers: the plan's ground planes and power layers) and that the pad has no copper on.
    A sense pad of a shunt is left as v1 leaves it (HR-PWR-02: held back for its pair).

    A PAD THAT HANGS ON A POUR (KiCad's fill joins it, nothing else does - known on a board KiCad filled) gets its via
    IN THAT POUR, beside the pad: the stub to it is then one more spoke of the pad for the judge (N-011c, a "manual
    spoke": from the pad onto the copper its own spokes reach, no farther than the zone's thermal gap plus 2 mm) and
    never a second way beside the pour. v1's own choice is tried first (a via in the pad's own copper where the pour
    is tied to a plane already and the net's current fits no track), then the other one.

    WHAT IS READ BEFORE THE COPPER STAYS - as the judge will read it: a stub that is one narrow run of 2 mm or more
    (HR-MFG-02), and a stub narrower than the current the judge reads for it (HR-PWR-01, from the judge's own graph of
    the net, pcbx.checker.checks_current: a bridge carries the smaller sum of pad currents on its two sides, and may
    be as narrow as the pad it serves for 2 mm; a piece in fill of its own net and a manual spoke are no conductors).
    For a pad that hangs on a pour every other piece is read as what it WILL be once that pour has another via: a
    second way, the net's whole current (N-011). What would be refused goes with its via, and the pad stays as it was.
    WHAT IS NOT READ HERE, and said (`counts_put_off` of the answer): HOW MANY VIAS a piece of copper needs (E11 with
    N-019c: all the vias between one piece of copper and the rest count together). On the board of a proof nothing but
    the area is laid - the pour a pad hangs on has the vias of this area and of no other, and the count the judge
    would read there is that of a board nobody builds. v1 puts the same question off for a net whose own turn is
    still to come (pcbx.route.power.release). It belongs to the board that is whole.

    `area`: the area's polygon or None; `reserved`: polygons no via's land may reach; `deadline`: a value of
    time.perf_counter() - a pad that is not begun before it is named as such.
    -> {"rows": [{"pad", "net", "ok", "vias": n, "at": [[x, y]], "stub_mm", "hung": did it hang on a pour, "reason"}] -
        one row for every pad of a net that HAS a plane here and that had no via when its turn came, in the order they
        were tried (by net, then by pad);
        "no_plane": [{"net", "pads", "why"}] the pads without a via whose net LIVES on a plane or a region that is not on
        this board yet (pcbx.route.confined.waits_for_copper: the router lays no track for it) - nothing a via could
        arrive at; a net without a plane that the router joins by tracks is not this step's and is not named;
        "uuids": {uuid of every track and via laid}, "released": [the pads of the parts that have a via of their own
        now - those of step 1 and those the board brought, too]}"""
    import numpy as np
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union
    from .. import rules as rules_module
    from ..checker import checks_current
    from ..route import confined as confined_module
    from ..route import critical as critical_module
    from ..route import power as power_module
    from ..route.core import MAX_TRACK_MM
    from ..route.grid import rasterise
    from . import inward
    out = {"rows": [], "no_plane": [], "uuids": set(), "released": []}
    wanted, _supply, _ground = inward._scope(board, rules, classes, scope, None)
    names = {str(ref) for ref in refs}
    mine: dict = {}
    for footprint in board.footprints:
        if footprint.ref not in names:
            continue
        for pad in footprint.pads:
            if pad.net and pad.net in wanted and pad.copper_layers:
                mine.setdefault(pad.net, []).append(pad)
    if not mine:
        return out
    pours = next((guard for guard in router.guards if isinstance(guard, power_module.Pours)), None)
    if pours is None:                                     # (a caller's router without v1's guard of the pours: read here only)
        pours = power_module.Pours(router)
    try:
        kelvin = critical_module.kelvin_pads(board, classes or {}, rules)
    except (KeyError, TypeError):
        kelvin = {}
    to_come = confined_module.waits_for_copper(board, router.layers, router.plan, rules, classes or {})
    shut = unary_union(list(reserved)) if reserved else None
    roomy = None if area is None else area.buffer(1e-6)
    masks: dict = {}

    def open_cells(net: str):
        """bool [ny, nx]: where a via of this net may stand - its land inside the area, off what is reserved (one cell
        more: the exact check may move a via by less than a cell)."""
        size = float(router.parameters(net)["via"][0])
        if size not in masks:
            grow = size / 2.0 + router.grid.step
            cells = np.ones(router.grid.shape, dtype=bool) if area is None else rasterise(area.buffer(-grow), router.grid)
            if shut is not None and not shut.is_empty:
                cells &= ~rasterise(shut.buffer(grow), router.grid)
            masks[size] = cells
        return masks[size]

    def stays_inside(item) -> bool:
        if roomy is None:
            return True
        if type(item).__name__ == "Via":
            return bool(roomy.covers(Point(item.x, item.y).buffer(item.size / 2.0 - 1e-6)))
        start, end = tuple(item.start), tuple(item.end)
        line = Point(start) if start == end else LineString([start, end])
        return bool(roomy.covers(line.buffer(float(item.width) / 2.0)))

    def refusal(net: str, items: Sequence[object], hangs: bool) -> str:
        """"" where this copper may stay, else why not - read as the judge will read it (HR-MFG-02; HR-PWR-01 from the
        judge's own graph of the net, as pcbx.route.power.small_for_the_judge reads it - and with what the judge itself
        leaves out: a piece in fill of its own net, N-019a, and a MANUAL SPOKE, N-011c: a short piece from a pad onto the
        pour that pad hangs on is one more spoke of the pad, no conductor). For a pad that HANGS ON A POUR every other
        piece is read as what it will be once that pour has another via: a second way beside the pour, the net's whole
        current (N-011)."""
        if not all(stays_inside(item) for item in items):
            return "its via or its stub would leave the area the proof is made for"
        tracks = [item for item in items if type(item).__name__ == "Track"]
        if not tracks:
            return ""                                     # a via in the pad's own copper: nothing a reading could find narrow
        narrow = power_module.narrow_length(router, net, tracks)
        if narrow > power_module.NECK_RUN_MAX_MM + 1e-9:
            return (f"read as the judge will read it (HR-MFG-02): its stub is {narrow:.2f} mm of track narrower than the width "
                    f"of its net, and one narrow run stays below 2 mm")
        whole = float((router.rules_json["nets"].get(net) or {}).get("amps") or 0.0)
        if whole <= 0.0:
            return ""                                     # a net without a current: HR-PWR-01 reads nothing of it
        graph = checks_current.CopperGraph(power_module.JudgeView(router, net), net)
        spokes = graph.manual_spokes()
        mine_now = {item.uuid for item in tracks}
        for number, edge in enumerate(graph.edges):
            if edge["track"] is None or str(edge["uuid"]) not in mine_now:
                continue
            if graph.in_fill(number) or number in spokes:
                continue                                  # no conductor of its own: judged with the fill, with the pad's spokes
            layer, _start, _end, width, _length = edge["track"]
            amps, said = graph.edge_current(number)
            if hangs and amps < whole:
                amps, said = whole, "a second way beside the pour its pad hangs on, once that pour has another via"
            needs = float(rules_module.width_for(router.rules_json, net, layer, amps))
            if said == "bridge" and width < needs - 1e-9 and amps > 0:
                neck = graph.neck_at_a_pad(number)        # N-016 (5): as narrow as the pad it serves, for 2 mm
                if neck is not None:
                    floor = float(rules_module.width_for(router.rules_json, net, layer, 0.0))
                    allowed = max(min(float(neck[0].w), float(neck[0].h)), floor)
                    if allowed < needs:
                        needs, said = allowed, f"neck at pad {neck[0].name}"
            if width < needs - 1e-6:
                return (f"read as the judge will read it (HR-PWR-01): {width:g} mm where the judge reads {amps:g} A ({said}) and "
                        f"{needs:g} mm are needed")
        return ""

    def beside_its_pad(net: str, pad):
        """bool [ny, nx] for a pad that HANGS ON A POUR: the cells of that pour's own saved fill near the pad - where a via
        stands IN the pour and the stub to it is one more spoke of the pad for the judge (N-011c: it runs no farther
        from the pad's copper than the zone's thermal gap plus checks_current.SPOKE_BEYOND_GAP; half a millimetre of
        that is kept for the bends of the stub)."""
        cells = np.zeros(router.grid.shape, dtype=bool)
        if router.connectivity is None:
            return cells
        zones = {zone.uuid: zone for zone in board.copper_zones if zone.net == net}
        for piece in router.own_fills(net, pad):
            zone, layer = zones.get(piece[1]), piece[2]
            shape = router.connectivity.shape(piece)
            if zone is None or shape is None or shape.is_empty or layer not in pad.copper_layers:
                continue
            gap = float(getattr(zone, "thermal_gap", 0.0) or 0.0)
            near = shape.intersection(pad.polygon(layer).buffer(gap + checks_current.SPOKE_BEYOND_GAP - 0.5))
            parts = [part for part in getattr(near, "geoms", [near]) if part.geom_type in ("Polygon", "MultiPolygon") and not part.is_empty]
            if parts:
                cells |= rasterise(unary_union(parts), router.grid)
        return cells

    for net in sorted(mine):
        planes_only = pours.plane_layers(net)
        plane_names = {router.fields.layers[layer] for layer in planes_only}
        held = set((kelvin.get(net) or {}).get("sense") or ())
        hanging = power_module._hanging_pads(router, net, list(board.net_pads().get(net, [])), plane_names) if planes_only else set()
        full_is_a_track = max(power_module._widths(router, net, None), default=0.0) <= MAX_TRACK_MM
        without: List[str] = []
        for pad in sorted(mine[net], key=lambda item: inward._pad_key(item.name)):
            if set(pad.copper_layers) & plane_names:
                continue                                  # it has copper on the layer of its plane itself (a through-hole pad)
            joined = board.connected_items(pad, with_zones=False)
            if any(item is not pad and (type(item).__name__ == "Via" or (type(item).__name__ == "Pad" and item.plated))
                   for item in joined):
                pours.released.add(pad.name)              # it has its via: step 1 gave it one, or the board brought it
                out["released"].append(pad.name)
                continue
            if not planes_only:                           # no zone of the net on a layer without tracks
                if net in to_come:                        # ... and the plan gives it one that is still to come: said below
                    without.append(pad.name)
                continue                                  # (else it is a net the router joins by tracks: not this step's)
            hangs = pad.name in hanging
            row = {"pad": pad.name, "net": net, "ok": False, "vias": 0, "at": [], "stub_mm": 0.0, "hung": hangs, "reason": ""}
            out["rows"].append(row)
            if roomy is not None and not roomy.covers(Point(pad.pos)):
                row["reason"] = "the pad stands outside the area the proof is made for"
                continue
            if pad.name in held:
                row["reason"] = ("a sense pad of a shunt: v1 holds it back until its pair is built (HR-PWR-02) - it gets no via "
                                 "of its own here either")
                continue
            if deadline is not None and time.perf_counter() >= float(deadline):
                row["reason"] = "not begun: the caller's time was over"
                continue
            limited = _InTheArea(pours, open_cells(net))
            if not limited.targets(net, pad, only=planes_only):
                row["reason"] = (f"no copper of {net} on {', '.join(sorted(plane_names))} within {power_module.PLANE_WINDOW_MM:g} mm "
                                 f"of the pad where a via may stand" + (" inside the area" if area is not None else ""))
                continue
            group = router.group_of(net, pad)
            on_plane = hangs and any(piece[2] in plane_names for piece in group.get("fills") or ())
            if hangs:                                     # v1's own choice first (route_power_net, step 1), then the other one;
                in_the_pour = _InTheArea(pours, open_cells(net) & beside_its_pad(net, pad))      # a stub ends IN the pad's pour
                tries = [{"count": 1 if on_plane else None, "stub": bool(not on_plane or full_is_a_track)}]
                tries.append({"count": tries[0]["count"], "stub": not tries[0]["stub"]})
            else:
                in_the_pour = limited
                tries = [{"count": None, "stub": True}]
            why, done, items = "", None, []
            for attempt in tries:
                where = in_the_pour if attempt["stub"] else limited
                if not where.targets(net, pad, only=planes_only):
                    why = why or ("no place for a via in the pour the pad hangs on, near enough to the pad for its stub to be "
                                  "one more spoke of the pad (N-011c)")
                    continue
                done = power_module.join_to_plane(router, where, net, pad, count=attempt["count"], only=planes_only,
                                                  stub=attempt["stub"])
                items = list(done["items"])
                if not done["ok"]:
                    said = done["reason"] or f"{done['vias']} of the {done['wanted']} vias its current needs found room"
                else:
                    said = refusal(net, items, hangs)
                if not said:
                    why = ""
                    break
                why = why or said                         # the first try's sentence is the one that is told
                if items:
                    power_module.take_back(router, pours, items)
                items = []
            if why:
                row["reason"] = why
                continue
            tracks = [item for item in items if type(item).__name__ == "Track"]
            vias = [item for item in items if type(item).__name__ == "Via"]
            if done["vias"] >= done["own"]:               # its own current has its vias: its pour may be cut (v1's rule)
                pours.released.add(pad.name)
                out["released"].append(pad.name)
            out["uuids"] |= {item.uuid for item in items}
            row.update(ok=True, vias=len(vias), at=[[round(float(via.x), 4), round(float(via.y), 4)] for via in vias],
                       stub_mm=round(sum(float(track.length) for track in tracks), 4))
        if without:
            out["no_plane"].append({"net": net, "pads": without, "why": to_come[net]})
    return out


def _counts_put_off(router, uuids) -> List[dict]:
    """WHAT THE JUDGE WOULD SAY OF THE LAYER CHANGES ON THIS BOARD AS IT STANDS - read, never acted on (see
    `_to_their_planes`): the groups of vias among `uuids` that are fewer than the current the judge reads for them
    needs (E11 with N-019c, through v1's own pcbx.route.power.small_for_the_judge).
    -> [{"rule": "HR-PWR-01", "what": "via_count", "net", "at": the first via of the group, "vias": how many the group
    has, "amps", "needs", "owes": needs - vias (what the whole board still owes that piece: the number
    pcbx.power.stitch pays at the board job, B-314), "why"}] - the shape agreed with BUILDER-A for the list of what an area's proof puts off
    to the board job (D-063: one list, two users - this function and the gate's reading of the area, A-116)."""
    from ..route import power as power_module
    mine = [item for item in router.laid if item.uuid in uuids]
    found: List[dict] = []
    for net in sorted({item.net for item in mine}):
        for entry in power_module.small_for_the_judge(router, net, [item for item in mine if item.net == net]):
            if entry["kind"] != "vias":
                continue
            at = entry["items"][0]
            found.append({"rule": "HR-PWR-01", "what": "via_count", "net": net,
                          "at": [round(float(at.x), 4), round(float(at.y), 4)], "vias": int(entry["all"]),
                          "amps": float(entry["amps"]), "needs": int(entry["needs"]),
                          "owes": int(entry["needs"]) - int(entry["all"]), "why": entry["why"]})
    return found


def for_the_proof(board, refs: Sequence[str], rules: Optional[dict], design, classes: Optional[dict] = None,
                  layer_plan: Optional[dict] = None, router=None, reserved=None, inside=None, scope: str = SCOPE,
                  plane_pads: bool = True, deadline: Optional[float] = None, nudge: Optional[dict] = None) -> Optional[dict]:
    """THE AREA PROOF OF F1 CALLS THE FAN-OUT FIRST (B-303; pcbx.area.prove, BUILDER-A's A-107), on `board`, the proof's
    own board, before its first route round. TWO STEPS:
      1. the ICs among `refs` - every part of an area; the table decides which of them take a fan-out - get their
         inward fan-out: pin, stub under the body, via. A pin without a way under its body is `unserved`;
      2. (`plane_pads`) EVERY OTHER PAD of the parts that lives on a plane and has no via - the pad of a capacitor, a
         diode, a resistor on ground or on a supply, and the pins step 1 left - gets v1's own way to its plane, a stub
         and a via beside the pad (`_to_their_planes`; `plane_vias`). Without it such a pad hangs on a strip of pour
         or on nothing: the proof lists it under `waits`, and the tracks that would cut its strip are turned away
         (the CHECKER's area esc_gate_driver, 2026-12-07: six exits refused for 'pour_cut ... C4.2 would lose it').
    From then on the copper is the area's own (`uuids`: locked with it); pcbx.route.confined reads a pad that has its
    own via as v1 reads a released pad (behind V2-FANOUT-FIRST): the pour round it may be cut.
    `inside`: the area's polygon (a corner list or a shapely polygon) - no via stands outside it, and a pad whose stub
    would leave it loses its copper again; `reserved`: what has to stay free INSIDE (polygons, as for `fan_out`).
    `router`: a pcbx.route Router of the board where the caller has one; None = one is built here for all the parts,
    on the board as it stands - the parts of the area stand where the proof routes them. `deadline`: a value of
    time.perf_counter(); an IC or a pad that is not begun before it is left as it is and named. The fan-out of step 1
    needs no fill in the board file (a plane is read as its zone, v1's estimate of its fill); step 2 knows a pad that
    HANGS ON A POUR only on a board KiCad filled - the proof's round boards are. KiCad's fill of the round decides
    after that, as everywhere. The same board with the same seed of its uuids gives the same copper, byte for byte.
    `nudge` (B-501, behind V2-NUDGE-FANOUT): the proof's own placement model for step 1, as `inward.fan_out_board` takes
    it ({"model", "plan", "parts", "context"}; the model stands on `board`, its `keep_in` holds the parts in the area):
    a pin a two-pad part stopped asks for the smallest move of that part and is tried once more - the rows are
    `result["nudged"]`. None: nothing moves.
    -> None where V2-FANOUT-INWARD is off, or where no part of `refs` is an IC of the table and none has a pad on a
    supply or ground net (the proof is then what it is);
    else {"uuids": {uuid of every track and via laid on `board`}, "served": {ref: [pads]}, "unserved": {ref: [{pad,
    net, reason, first_failed, tried}]} (step 1: the pins without a way UNDER THE BODY), "vias", "stubs" (step 1's),
    "sites_judged": how many sites the exact check was asked (the same input gives the same number: a figure of work
    that is no time), "left_the_area": [pads taken back for a stub that left `inside`], "late": [ICs not begun in time],
    "plane_vias": [{pad, net, ok, vias, at, stub_mm, hung, reason}] (step 2: one row for every pad that had no via when
    its turn came), "no_plane": [{net, pads, why}] the pads whose net lives on a plane or region that is not on this
    board yet,
    "released": [the pads of the parts that have a via of their own now], "waiting": [the pads that still have none],
    "counts_put_off": [{rule, what, net, at, vias, amps, needs, owes, why}] what the judge would say of the NUMBER of vias on this board
    as it stands - read and not acted on: that count belongs to the board that is whole,
    "seconds", "result": the whole result of pcbx.fanout.fan_out_board}."""
    if not improve.on(NEEDS):
        return None
    from shapely.geometry import LineString, Polygon
    from . import inward
    from .decide import allows_in_pad, table              # (from the module itself: pcbx.fanout.decide is the function)
    started = time.perf_counter()
    rules = rules if rules is not None else {"nets": {}}
    rules.setdefault("nets", {})
    known = {row["ref"] for row in table(board, rules, classes=classes, design=design)}
    named = {str(ref) for ref in refs}
    mine = sorted(named & known)
    in_scope, _supply, _ground = inward._scope(board, rules, classes, scope, None)
    others = bool(plane_pads) and any(pad.net in in_scope and pad.copper_layers
                                      for footprint in board.footprints if footprint.ref in named for pad in footprint.pads)
    if not mine and not others:
        return None
    free = list(inward._polygons(reserved))
    shut = list(free)
    area = None
    if inside is not None:
        area = inside if hasattr(inside, "geom_type") else Polygon([(float(point[0]), float(point[1])) for point in inside])
        shut.append(area.envelope.buffer(1000.0).difference(area))      # everything that is not the area: no via's land reaches it
    if router is None:
        router = inward._router_for(board, design, rules, classes, layer_plan, allows_in_pad(rules))
    result = inward.fan_out_board(board, rules, design, classes=classes, layer_plan=layer_plan, scope=scope, refs=mine,
                                  reserved=shut, router=router, deadline=deadline, nudge=nudge)
    left: List[str] = []
    if area is not None:                                  # a stub lies under its part's body: it leaves the area only at a notch
        roomy = area.buffer(1e-6)
        out = sorted({row["pad"] for part in result["parts"] for row in part["stubs"]
                      if not roomy.covers(LineString([tuple(row["points"][0]), tuple(row["points"][1])]).buffer(float(row["width_mm"]) / 2.0))})
        if out:
            before = {item.uuid: item for item in list(board.vias) + list(board.tracks)}
            left = inward.take_back(board, result, out, "its stub would leave the area the proof is made for")
            alive = {item.uuid for item in list(board.vias) + list(board.tracks)}
            gone = [item for uuid, item in before.items() if uuid not in alive]
            if gone:                                      # the router forgets them too: step 2 goes on with it
                for item in gone:
                    router.exact.remove(item)
                    if router.connectivity is not None and hasattr(router.connectivity, "remove"):
                        router.connectivity.remove(item)
                dead = {id(item) for item in gone}
                router.laid[:] = [item for item in router.laid if id(item) not in dead]
                router.fields.rebuild()
                router._groups.clear()
                router.forced.clear()
                for guard in router.guards:
                    if hasattr(guard, "invalidate"):
                        guard.invalidate()
    parts = result["parts"]
    uuids = {row["uuid"] for part in parts for kind in ("vias", "stubs") for row in part[kind] if row.get("uuid")}
    planes = {"rows": [], "no_plane": [], "uuids": set(), "released": []}
    if plane_pads:
        planes = _to_their_planes(board, sorted(named), rules, classes, router, area, free, scope, deadline)
        uuids |= planes["uuids"]
    return {"uuids": uuids,
            "served": {part["ref"]: list(part["served"]) for part in parts if part["served"]},
            "unserved": {part["ref"]: list(part["unserved"]) for part in parts if part["unserved"]},
            "vias": sum(len(part["vias"]) for part in parts), "stubs": sum(len(part["stubs"]) for part in parts),
            "sites_judged": int(result.get("sites_judged") or 0), "left_the_area": left, "late": list(result.get("late") or []),
            "plane_vias": planes["rows"], "no_plane": planes["no_plane"],
            "released": sorted(set(planes["released"]), key=inward._pad_key),
            "waiting": [row["pad"] for row in planes["rows"] if not row["ok"]]
                       + [name for entry in planes["no_plane"] for name in entry["pads"]],
            "counts_put_off": _counts_put_off(router, uuids) if uuids else [],
            "seconds": round(time.perf_counter() - started, 3), "result": result}


def with_its_copper(brought: Sequence[object], board, fanned: Optional[dict]) -> List[object]:
    """`brought` (pcbx.route.run._brought_along) and the tracks and vias of the fan-out on the stage's `board`, each
    once, in the order of the board."""
    out = list(brought)
    if not fanned:
        return out
    known = {item.uuid for item in out}
    out += [item for item in list(board.tracks) + list(board.vias) if item.uuid in fanned["uuids"] and item.uuid not in known]
    return out


def as_it_came(run, fanned: dict, pristine, before: Optional[dict], same_board: bool) -> Path:
    """KiCad's fill of the board as it came - WITHOUT the fan-out: what a run publishes that ends with no board the
    judge accepted (said in the log; `fanout_first.published` of run.json becomes false). The run's input: the judge's
    own fill of it (`before`); a board with parts placed first: KiCad fills `pristine` once (scratch
    `filled_as_it_came`)."""
    from .. import kicad
    fanned["summary"]["published"] = False
    run.log("fan-out first: the run ends without a board the judge accepted - the result is the board as it came, without "
            "the fan-out")
    if same_board and before is not None and Path(str(before.get("filled_board") or "")).is_file():
        return Path(str(before["filled_board"]))
    target = run.scratch("filled_as_it_came") / pristine.pcb_path.name
    kicad.refill_zones(pristine.pcb_path, target)
    return target
