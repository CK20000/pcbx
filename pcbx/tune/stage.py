"""
pcbx.tune.stage - the length tuning as a step of `pcbx route` (F4-2, task B-402; swarm/INTERFACES.md B.3 and B.7
"UNDER A ROUTER"). pcbx.route.run.lay calls it between its step 5 (the other nets and the retry list) and the
settle: the judge sees the board WITH its meanders.
THE STEP HAS A SWITCH OF ITS OWN, V2-MEANDERS (the coordinator, 2026-12-08): the groups, their rules and `pcbx tune
groups | rules | run` stand behind V2-LENGTH-TUNE, which is kept since B-401; meanders laid INSIDE a route are judged
row by row behind this one. The step works only where BOTH are in force - what it calls is V2-LENGTH-TUNE's.

    record = after_the_nets(run, router, board, project, classes, rules, plan, time_left, wanted=(), brought=())
    shape = off_the_room(router, kept, net, track, zone)   what the router's own word takes off a track's room
    account(run, record, final, open_by_net, project)       after the settle: what stands on the board that is published
    account_of(run, record, board_path)                     ... once more, where another board became the result later
    is_on()                                                 is the switch in force - asked without noting it as used

WHAT THE STEP DOES: the groups of the board (pcbx.tune.groups: every one a named interface with a sourced budget);
`pcbx.tune.meander.tune` on the router's own board with the router's own exact index - the plan in numbers, the nets
one at a time, each meander judged by the exact check before it is laid; then the router's books follow what was
replaced (BUILDER-B's list, INTERFACES B.7 R4): `router.laid` loses the tracks that went and gets the pieces,
`router.capacity` hands a track's current on to its pieces, every index is built again ONCE from the board
(pcbx.route.ripup.refresh), the reference under the pieces of a fast net is guarded (`router.guard_reference`) and
`router.results[net]["items"]` of every tuned net is what the router has laid for it now.
  ONLY THE RUN'S OWN COPPER IS BENT (`router.laid`) - also the critical nets the run locked itself: they are the
  groups' nets, and their pieces are laid locked again. Copper the input brought stays as it came, and so does the
  copper another stage of this run laid before the route (`brought`: the blocks of `pcbx place` / `pcbx all` -
  the route declares them and never rips them).
  A MEANDER IS JUDGED AS THE ROUTER JUDGES ITS OWN COPPER: `Router._problems` - the exact check and then the router's
  guards (a pad that new copper would cut off its pour, CASE-005; a place KiCad named). And A FAST NET STAYS OVER ITS
  REFERENCE (HR-SI-02): the cells `Router._unreferenced` closes for it - no ground copper of the reference layer
  under the full track width - go off the room of each of its stretches (`reference_closed`), each as its own
  square: a meander lies where the router's search could have laid a track, within half a cell.
  AND A MEANDER KEEPS OFF WHAT THE ROUTER KEEPS FREE (`kept_free`): the copper that is in the router's fields only -
  two thermal spokes of every pad in a pour (CASE-041), a piece of fill KiCad calls isolated (HR-OUT-03), the
  reference under another fast net - and the courtyards of the crystals a net is foreign to (HR-SI-06). The exact
  check knows none of them; the router's search does, through its fields - so they go off the room, exactly.
  A GROUP WITH A NET THAT IS NOT ROUTED THROUGH is not tuned: a net with an open connection has no length to match.
  THE TIME is the run's time for copper: a net whose turn comes after it ended is said with what it misses.
  A FAULT OF THE STEP never costs the route: the board is taken back to what the router laid, every index is built
  again, and the record says the fault.
With the switch off, with `--nets`, or on a board without a group that has a rule, the step asks nothing and writes
nothing: such a run's run.json is what it was (the switch is noted as used only where the step works).

AFTER THE SETTLE (`account`): the judge may have taken copper of a tuned net off, or laid a net again. What is said
at the end is read from the board that is published: every group's lengths by pcbx.tune.length (KiCad's own count
within 0.001 mm, task B-403), its spread against its tolerance, each net inside or with the millimetres it misses,
and the nets whose length changed after the tuning. A GROUP THAT IS HELD AGAINST ITS BASE (B-414: a clocked bus,
pcbx.tune.groups `compared_to_base`) is held so here too: a net more than the tolerance below its base is
`missing`, one more than the tolerance above it `over`, and its rules are written round the base's length ON THE
BOARD THAT IS PUBLISHED (`clocks_of`): the window of the others, and the base's own. THE GROUPS' RULES are written
into the copy's .kicad_dru
(pcbx.tune.groups.write_rules): the project that is published carries them, and KiCad's DRC on it checks length and
skew. The rule of a group that STANDS WELL INSIDE on that board - every net routed through, inside its tolerance or
window by PUBLISH_MARGIN_MM and more - is an error rule, as KiCad writes them. The rule of a group that stands
outside, has an open net, or is nearer to its limit than pcbx's count is sure of is written with `(severity
warning)` (the coordinator's D-066): the owner sees in KiCad's own DRC which groups are outside, and it is no error
the run has added for a group it could not help; the summary names each with why (`rules_as_warnings`).
(No count of the judge reads the copy's rules at all - bench/score.py, pcbx.checker.gate and the area's
drc_compare judge a result under the rules of the run's INPUT, and count severity `error` alone.)
The whole account goes into <out>/length_tuning.json; the run's summary gets the short form under `length_tuning`.

NOT YET (said, not hidden): the nets are not tuned a second time after the settle (it would cost a judgement of its
own); KiCad's DRC is not asked for the lengths inside the route - that is `pcbx tune run` and the feature test.
"""
from __future__ import annotations

import time
from typing import Callable, Dict, Iterable, List, Optional

from shapely.geometry import LineString, box
from shapely.ops import unary_union

from .. import improve, params
from . import meander
from . import room as room_module
from .groups import SWITCH, clocks_of, groups as find_groups, write_rules
from .length import height_counts, lengths as lengths_of
from .standing import rows as standing_rows

FILE = "length_tuning.json"
STEP_SWITCH = "V2-MEANDERS"   # the step's own switch (module text); SWITCH is V2-LENGTH-TUNE, the one of what it calls
CHANGED_MM = 0.001        # B-403: pcbx's length of a net is KiCad's within this - a net whose length on the published board
#                           differs by more from what the tuning left is said as changed after the tuning
CRYSTAL_HAIR_MM = 0.01    # a meander's centre line stays this far outside a crystal's grown courtyard (the router closes a
#                           whole cell round it for its search; a meander's points are exact to the micrometre)
SPINE_HAIR_MM = 0.01      # what stays in the room round a stretch's own line beside half a cell (off_the_room)
PUBLISH_MARGIN_MM = 0.002 # a group's rule is an ERROR rule in the published copy only where the group stands inside its
#                           tolerance or window by at least this (twice CHANGED_MM: a difference of two lengths, each
#                           within 0.001 mm); else it is written with (severity warning) - D-066


def is_on() -> bool:
    """Is the step in force - its own switch V2-MEANDERS AND V2-LENGTH-TUNE, the switch of what it calls? Read WITHOUT
    asking them: improve.on() notes a switch as used by the run, and a run that has nothing to tune shall not name
    one (its run.json is what it was)."""
    active = improve.active()
    in_force = list(active["kept"]) + list(active["trying"])
    return STEP_SWITCH in in_force and SWITCH in in_force


def reference_closed(router, kept: dict, net: str, track, zone):
    """Where `net` may not lie on the track's layer inside `zone` because it is a FAST net and no reference copper lies
    under its full width there (HR-SI-02) - the router's own cells (`Router._unreferenced`, asked once a net and width:
    `kept`), each as its own square: a meander's centre line lies where the router's search could have laid one,
    within half a cell (the rule itself allows a millimetre without reference) -> a shapely geometry to take off a
    room, None where there is nothing (a net that is not fast, a layer without a reference, no closed cell in the
    zone)."""
    layer = router.fields.layer_index.get(track.layer)
    if layer is None:
        return None
    key = (net, round(float(track.width), 4))
    if key not in kept:
        kept[key] = router._unreferenced(net, [float(track.width) / 2.0] * len(router.layers), ())
    closed = kept[key]
    if closed is None:
        return None
    grid = router.grid
    window = grid.window(*zone.bounds)
    if window is None:
        return None
    iy0, iy1, ix0, ix1 = window
    part = closed[layer, iy0:iy1, ix0:ix1]
    if not part.any():
        return None
    half = grid.step / 2.0
    squares = []
    for row in range(part.shape[0]):                      # the runs of closed cells of a row, each one rectangle
        cells = part[row]
        column, count = 0, int(cells.shape[0])
        while column < count:
            if not cells[column]:
                column += 1
                continue
            first = column
            while column < count and cells[column]:
                column += 1
            x0, y = grid.xy(ix0 + first, iy0 + row)
            x1, _y = grid.xy(ix0 + column - 1, iy0 + row)
            squares.append(box(x0 - half, y - half, x1 + half, y + half))
    return unary_union(squares) if squares else None


def kept_free(router, net: str, track, zone):
    """What the router keeps free for reasons its exact index does not hold, as far as the centre line of a track of
    `net` on the track's layer has to stay off it inside `zone` -> a shapely geometry to take off a room, None where
    there is nothing:
      * the copper that is in the router's FIELDS only (`router.fields.extras`) and belongs to another net - two
        thermal spokes of every pad in a pour (CASE-041: KiCad's next fill must still find them, or the pad is
        `starved_thermal`), a piece of fill KiCad calls isolated (HR-OUT-03: copper across it parts it and every part
        counts), the reference under another fast net (HR-SI-02) - each grown by its radius + the net's clearance +
        half the track's width, as the fields keep a track off it (Fields.passable);
      * the courtyard of every crystal the net is foreign to, as the router has grown it (HR-SI-06: nothing of
        another net under a crystal - the judge measures the centre line of a track).
    The router's own search never lays a track there; a meander is judged by the exact check and the guards, which
    know neither - so the room must."""
    number = router.fields.layer_index.get(track.layer)
    if number is None:
        return None
    half = float(track.width) / 2.0
    parts = []
    extras = [entry for entry in (getattr(router.fields, "extras", None) or ())
              if entry[2] != net and int(entry[3]) <= number <= int(entry[4])]
    if extras:
        clearance = float(router.parameters(net)["clearance"])
        for geometry, radius, _net, _lo, _hi, *_cache in extras:
            distance = float(radius) + clearance + half
            if geometry.distance(zone) < distance:
                parts.append(room_module.grown(geometry, distance))
    for area, allowed in (getattr(router, "crystals", None) or ()):
        if net not in allowed and area.intersects(zone):
            parts.append(room_module.grown(area, CRYSTAL_HAIR_MM))
    return unary_union(parts) if parts else None


def off_the_room(router, kept: dict, net: str, track, zone):
    """Everything the router's own word takes off the room of a track: `reference_closed` and `kept_free` -> a
    shapely geometry | None (what pcbx.tune.meander.tune calls `closed`)."""
    parts = [part for part in (reference_closed(router, kept, net, track, zone), kept_free(router, net, track, zone))
             if part is not None and not part.is_empty]
    if not parts:
        return None
    # THE STRETCH'S OWN LINE IS NEVER CLOSED OFF FROM ITS FREE SIDE: the router laid the track where its fields let it -
    # within half a cell of a limit (the slack of its search) - so what is kept free may reach over the line by that
    # much, and a bump that rises on the OTHER side would have to cross it. A spine of half a cell (and a hair) round
    # the line stays in the room: a bump TOWARDS what is kept free still ends in it beyond the spine
    start, end = (float(track.start[0]), float(track.start[1])), (float(track.end[0]), float(track.end[1]))
    spine = LineString([start, end]).buffer(float(router.grid.step) / 2.0 + SPINE_HAIR_MM, cap_style=2)
    return unary_union(parts).difference(spine)


def _well_inside(group: dict, lengths: Dict[str, float], lanes: Optional[Dict[str, dict]] = None) -> bool:
    """Does the group stand inside its tolerance or window by PUBLISH_MARGIN_MM and more, with these lengths? `lanes`
    (B-418): pcbx.tune.groups.lane_state on them - a leg of a lane is held to what its rule is written to (`cap_mm`)."""
    values = [lengths[net] for net in group["nets"]]
    if group["kind"] in meander.SKEW:
        clock = meander._held_to(group)
        if clock is not None:                             # B-414: every net against the base, either way
            return (max(abs(lengths[net] - lengths[clock]) for net in group["nets"] if net != clock)
                    <= float(group["tolerance_mm"]) - PUBLISH_MARGIN_MM)
        leg = (lanes or {}).get(group["id"])
        if leg is not None and all(row["inside"] for row in leg["rows"]):
            return max(values) - min(values) <= float(leg["cap_mm"]) - PUBLISH_MARGIN_MM
        return max(values) - min(values) <= float(group["tolerance_mm"]) - PUBLISH_MARGIN_MM
    window = group.get("window_mm") or {}
    least, most = window.get("min"), window.get("max")
    return ((least is None or min(values) >= float(least) + PUBLISH_MARGIN_MM)
            and (most is None or max(values) <= float(most) - PUBLISH_MARGIN_MM))


def _short(row: dict) -> dict:
    """A net's row of the tuning in the summary's short form."""
    out = {"net": row["net"], "before_mm": round(float(row["before_mm"]), 4), "after_mm": round(float(row["after_mm"]), 4),
           "state": row["state"], "bumps": row["bumps"]}
    if row["state"] == "missing":
        out.update(missing_mm=row["missing_mm"], reason=str(row["reason"])[:300])
    if row["state"] == "over":
        out.update(over_mm=row["over_mm"])
    return out


def _summary(found: List[dict], result: Optional[dict]) -> dict:
    out = {"groups": len(found), "tuned": 0, "nets_lengthened": 0, "nets_missing": 0, "out_of_time": False, "seconds": 0.0,
           "file": FILE, "rows": []}
    if result is None:
        return out
    out.update(tuned=len(result["groups"]), nets_lengthened=result["nets_lengthened"], nets_missing=result["nets_missing"],
               out_of_time=result["out_of_time"], seconds=result["seconds"])
    for group in result["groups"]:
        out["rows"].append({"id": group["id"], "kind": group["kind"], "tolerance_mm": group["tolerance_mm"],
                            "window_mm": group["window_mm"], "target_net": group["target_net"],
                            "spread_mm": group["spread_mm"], "not_tuned": group["not_tuned"],
                            "nets": [_short(row) for row in group["nets"]],
                            **{key: group[key] for key in ("compared", "base_added_mm") if key in group}})      # (B-414)
    return out


def _said(run, result: dict) -> None:
    """One line a group into the run's log."""
    for group in result["groups"]:
        rows = group["nets"]
        missing = [row for row in rows if row["state"] == "missing"]
        over = [row for row in rows if row["state"] == "over"]
        gained = [row for row in rows if row["added_mm"] > 0.0]
        against = group.get("compared") == "base"         # B-414: held against its base, either way
        limit = (f"tolerance {group['tolerance_mm']:g} mm either way of its base {group['target_net']} {group['target_mm']:.3f} mm"
                 if against else
                 f"tolerance {group['tolerance_mm']:g} mm, longest {group['target_net']} {group['target_mm']:.3f} mm"
                 if group["tolerance_mm"] is not None else f"window {group['window_mm']}")
        text = f"length tuning: {group['id']} ({len(rows)} nets, {limit}): "
        if group["not_tuned"]:
            text += f"NOT TUNED - {group['not_tuned']}"
        else:
            text += f"{len(gained)} lengthened by {sum(row['bumps'] for row in gained)} bump(s)"
            text += ", every net inside" if not missing and not over else ""
            if against and group.get("base_added_mm"):
                text += f"; {group['base_added_mm']:g} mm were laid on its base {group['target_net']}"
        if missing:
            text += f"; {len(missing)} MISSING: " + "; ".join(f"{row['net']} lacks {row['missing_mm']:g} mm" for row in missing[:4])
            text += f" - {missing[0]['reason'][:240]}"
        if over:
            text += (f"; {len(over)} {'MORE THAN THE TOLERANCE ABOVE THE BASE' if against else 'longer than the window'}: "
                     + ", ".join(f"{row['net']} +{row['over_mm']:g} mm" for row in over[:4]))
        run.log(text)


def after_the_nets(run, router, board, project, classes: dict, rules: dict, plan: Optional[dict],
                   time_left: Optional[Callable[[], float]] = None, wanted: Iterable[str] = (),
                   brought: Iterable[object] = ()) -> Optional[dict]:
    """The step of pcbx.route.run.lay (module text) -> None where it has nothing to do, else its record: {"found":
    the groups, "unnamed", "parameters", "tuning": the result of pcbx.tune.meander.tune | None, "error": what went
    wrong | None, "summary": the short form for run.json (`account` completes it), "use_height": do the project's
    vias count in a length (its `use_height_for_length_calcs`)}."""
    if not is_on():
        return None
    if list(wanted or ()):
        run.log("length tuning: not run - --nets lays single nets; the groups are tuned when the board is routed whole")
        return None
    from ..route import ripup
    from ..route.connectivity import Connectivity
    context = params.Context(project=project, board=board, rules=rules, classes=classes, layer_plan=plan)
    unnamed: List[dict] = []
    try:
        found = find_groups(project, classes, rules, board=board, context=context, unnamed=unnamed)
    except Exception as error:                            # the groups are the step's too: their fault does not cost the route
        improve.on(STEP_SWITCH)
        said = f"{type(error).__name__}: {error}"
        run.log(f"length tuning: A FAULT OF THE STEP - the groups of the board could not be found ({said}); no net is tuned")
        return {"found": [], "unnamed": [], "parameters": [], "tuning": None, "error": said,
                "summary": dict(_summary([], None), error=said)}
    if not any(meander._is_tuned(group) for group in found):
        return None                                       # nothing to tune: the switch is not asked, nothing is written
    improve.on(STEP_SWITCH)                               # from here the run works behind the switch: noted as used
    improve.on(SWITCH)                                    # (and behind the one of the groups and of `tune`)
    use_height = height_counts(project)                   # the project's own word: do its vias count? (KiCad's default: yes)
    record = {"found": found, "unnamed": unnamed, "parameters": [], "tuning": None, "error": None, "summary": {},
              "use_height": use_height}
    with run.stage("length tuning"):
        started = time.time()
        opens = router.connectivity.by_net() if router.connectivity is not None else Connectivity(board).by_net()
        skip = {net: f"{count} of its connections are open - a net that is not routed through has no length to match"
                for net, count in opens.items() if count}
        mark = board.mark()
        laid_before, capacity_before = list(router.laid), dict(router.capacity)
        items_before = {net: list(entry["items"]) for net, entry in router.results.items()
                        if isinstance(entry, dict) and isinstance(entry.get("items"), list)}
        changes: List[tuple] = []
        cells: dict = {}                                  # the reference cells of a fast net, asked once a net
        as_it_came = {item.uuid for item in brought or ()}       # the blocks of the placement: declared, never ripped - nor bent
        try:
            result = meander.tune(board, found, rules, router.rules, context=context, exact=router.exact,
                                  may_bend={item.uuid for item in router.laid
                                            if type(item).__name__ == "Track" and item.uuid not in as_it_came},
                                  time_left=time_left, skip=skip, changes=changes, use_height=use_height,
                                  judge=lambda net, candidates, ignore: router._problems(list(candidates)),
                                  closed=lambda net, track, zone: off_the_room(router, cells, net, track, zone))
            if changes:                                   # the router's books follow (INTERFACES B.7 R4)
                gone = {old.uuid for old, _pieces in changes}
                new = [piece for _old, pieces in changes for piece in pieces]
                for old, pieces in changes:
                    amps = router.capacity.pop(old.uuid, None)
                    if amps is not None:
                        for piece in pieces:
                            router.capacity[piece.uuid] = amps
                router.laid[:] = [item for item in router.laid if item.uuid not in gone] + new
                ripup.refresh(router)                     # every index built again from the board, once
                router.guard_reference(new)               # HR-SI-02: the reference under the pieces of a fast net stays whole
                for net in sorted({piece.net for piece in new}):
                    entry = router.results.get(net)
                    if isinstance(entry, dict) and isinstance(entry.get("items"), list):
                        entry["items"] = [item for item in router.laid if item.net == net]
            record["tuning"] = result
        except Exception as error:                        # a fault of this step never costs the route (module text)
            board.undo(mark)
            router.laid[:] = laid_before
            router.capacity.clear()
            router.capacity.update(capacity_before)
            for net, items in items_before.items():
                if isinstance(router.results.get(net), dict):
                    router.results[net]["items"] = items
            ripup.refresh(router)
            record["error"] = f"{type(error).__name__}: {error}"
            run.log(f"length tuning: A FAULT OF THE STEP - {record['error']}; the board is as the router laid it, no net is tuned")
        if record["tuning"] is not None:
            try:
                _said(run, record["tuning"])
            except Exception as error:                    # (a line of the log is not worth the tuning)
                run.log(f"length tuning: its lines for the log could not be written - {type(error).__name__}: {error}")
        record["parameters"] = [entry.as_dict() for entry in context.records() if entry.key.startswith("tune.")]
        record["summary"] = _summary(found, record["tuning"])
        record["summary"]["seconds"] = round(time.time() - started, 3)
        if record["error"]:
            record["summary"]["error"] = record["error"]
    return record


def account(run, record: Optional[dict], final, open_by_net: Optional[Dict[str, int]] = None, project=None) -> Optional[dict]:
    """After the settle: what stands on the board that is published (module text). `final`: that board (a
    pcbx.board.Board); `open_by_net`: {net: open connections} on it; `project`: the run's copy - the groups' rules
    are written into its .kicad_dru, the rule of a group that does not stand well inside on `final` as a warning
    (`summary["rules_as_warnings"]`, module text). Completes `record["summary"]` (-> it) and writes
    <out>/length_tuning.json."""
    if record is None:
        return None
    from ..run import write_json
    summary = record["summary"]
    tuned = [group for group in record["found"] if meander._is_tuned(group)]
    nets = sorted({net for group in tuned for net in group["nets"]})
    measured = lengths_of(final, nets, bool(record.get("use_height", True))) if nets else {}
    lengths = {net: float(measured[net]["total_mm"]) for net in nets}
    left = {row["net"]: float(row["after_mm"]) for group in (record["tuning"] or {}).get("groups", []) for row in group["nets"]}
    opens = dict(open_by_net or {})
    as_warnings: List[dict] = []                          # the groups whose rule the copy gets as a warning, each with why
    # C-742: WHERE THE GROUPS STAND is told by pcbx.tune.standing - the one arithmetic `pcbx tune groups` reads a board as
    # routed by (a pair against its longest net, a clocked bus against its base either way: B-414; a leg of a lane by
    # the sum over its lane: B-418). The step adds what is its own: what changed after the tuning, and whether a
    # group's rule is an error rule in the published copy
    told, lanes = standing_rows(tuned, lengths, opens)
    rows, good, bad, unmeasured = [], 0, 0, 0
    for group, stands in zip(tuned, told):
        entry = {"id": stands["id"], "kind": stands["kind"], "lengths_mm": stands["lengths_mm"],
                 "changed_after_tuning": [net for net in group["nets"] if net in left and abs(lengths[net] - left[net]) > CHANGED_MM]}
        entry.update((key, value) for key, value in stands.items() if key not in entry)
        if entry["open"]:                                 # a net that is not routed through has no length to match
            unmeasured += 1
            held = "a net of the group is not routed through: it has no length to match"
        else:
            good, bad = good + (1 if entry["ok"] else 0), bad + (0 if entry["ok"] else 1)
            if not entry["ok"]:
                held = ("the group stands outside its " + ("tolerance" if group["kind"] in meander.SKEW else "window")
                        + " on the board that is published")
            elif not _well_inside(group, lengths, lanes):
                held = (f"the group stands inside by less than {PUBLISH_MARGIN_MM:g} mm - nearer to its limit than pcbx's count "
                        f"of a length is sure of against KiCad's")
            else:
                held = None
        entry["rule_as_warning"] = held                     # None: the group's rule is an error rule in the published copy
        if held is not None:
            as_warnings.append({"id": group["id"], "why": held})
        rows.append(entry)
    summary["final"] = {"groups_inside": good, "groups_outside": bad, "groups_with_an_open_net": unmeasured, "rows": rows}
    written = None
    if project is not None:
        summary["rules_as_warnings"] = as_warnings
        try:
            # B-414: a group held against its base is written round the base's length ON THIS BOARD (the window of the
            # others, the base's own rule); a board without such a base gets the call it always got
            clocks = clocks_of(final, record["found"], bool(record.get("use_height", True)), opens)
            written = dict(write_rules(project, record["found"], warn=[entry["id"] for entry in as_warnings],
                                       **({"clocks": clocks} if clocks else {})), why=as_warnings)
            if clocks:
                written["clocks"] = {net: round(length, 4) for net, length in sorted(clocks.items())}
            summary["rules"] = list(written["rules"])
        except Exception as error:                        # the rules are an offer to the reader of the result, not the result
            summary["rules"] = []
            summary["rules_error"] = f"{type(error).__name__}: {error}"
            run.log(f"length tuning: the groups' rules were not written into the copy - {summary['rules_error']}")
    run.log(f"length tuning: on the board that is published {good} group(s) stand inside their tolerance, {bad} outside"
            + (f", {unmeasured} have a net that is not routed through" if unmeasured else "")
            + (f"; {len(summary.get('rules') or [])} length and skew rule(s) are in the copy's .kicad_dru" if written else "")
            + (f", {len(as_warnings)} of them as a warning ({', '.join(entry['id'] for entry in as_warnings[:4])}): the board "
               f"does not keep them, and KiCad's DRC of the copy says so" if written and as_warnings else ""))
    for entry in rows:
        if entry["ok"] is False or entry["changed_after_tuning"]:
            run.log(f"length tuning: {entry['id']} at the end: "
                    + ("; ".join(f"{row['net']} lacks {row['missing_mm']:g} mm" for row in entry["missing"][:6])
                       or ("no net too short" if entry.get("compared") == "base" and entry.get("over") else "inside"))
                    + (("; more than the tolerance above the base: " if entry.get("compared") == "base" else "; longer than the window: ")
                       + ", ".join(row["net"] for row in entry.get("over") or []) if entry.get("over") else "")
                    + (f"; changed after the tuning: {', '.join(entry['changed_after_tuning'][:6])}" if entry["changed_after_tuning"] else ""))
    run.wrote(write_json(run.out / FILE, {"groups": record["found"], "unnamed": record["unnamed"], "parameters": record["parameters"],
                                         "tuning": record["tuning"], "error": record["error"], "final": summary["final"],
                                         "rules": written}))
    return summary


def account_of(run, record: Optional[dict], board_path) -> Optional[dict]:
    """The account once more, for ANOTHER board that became the result after `account` was made - pcbx.route.run.command
    names a second router's board the candidate when `lay` has ended (L-702). The board is loaded, its open connections
    are counted, `account` is made on it with the run's copy (the lengths, the rules of the copy, length_tuning.json)
    and the run's summary gets the new short form. A fault is said and costs nothing. -> the summary | None"""
    if record is None:
        return None
    try:
        from ..board import Board
        from ..route.connectivity import Connectivity
        board = Board.load(board_path)
        summary = account(run, record, board, Connectivity(board).by_net(), getattr(run, "work", None))
        run.fact(length_tuning=summary)
        return summary
    except Exception as error:
        run.log(f"length tuning: the account of the board that became the result could not be made - "
                f"{type(error).__name__}: {error}")
        return None
