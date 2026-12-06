r"""
bench/verify/b502_placer.py - CHECKER-B's verification of task B-502 (BUILDER-C: the block placer with the
place-route-lock loop; `pcbx place`, `pcbx all`; hard rules HR-METHOD-01 ... 07).

    python bench\verify\b502_placer.py rows results\runs\verify_b502
        what a run of `bench\run_benchmark.py run --stage place --tier 1` left, row by row: the judge's numbers
        (frozen bench/score.py: every movable part inside the outline, parts that had to stay, validity), the order
        of the run log (layer plan -> the controller's block with its fan-out -> corridors -> block by block), and
        every block of placement.json against the published board (a LOCKED block has no open connection: its
        internal nets are closed in KiCad's own list of the judged result).
    python bench\verify\b502_placer.py --engine tmp\checker-b\kept_engine_b502 probes [--board ecc83_tube_amp]
        the block loop with a router of MINE plugged in (a stand-in that lays nothing and answers as I tell it):
        A - it refuses the first place of one block: the block has to be taken back and placed elsewhere;
        B - it refuses that block always: the block may never count as routed, `assert_result` refuses the run;
        C - no router at all: the run is marked PLACED ONLY and refused as a result;
        D - at every call: which parts stand - none of a later block may stand but the anchors the floor plan keeps.
    python bench\verify\b502_placer.py zone results\runs\verify_b502 [--reach 1.6]
        HR-METHOD-03 on the published boards (coordinator's ruling D-204): while the fan-out of the controller is
        incomplete (pins 'without a way out' in placement.json) no part of a LATER block may stand in its breakout
        zone. The rule gives the zone no size; taken here (ASSUMED, said in the report) as the reach in which the
        engine itself looks for a via site of a pin: 1.6 mm round the hull of the controller's pads. Geometry from
        KiCad's own pcbnew on the judged board: pad boxes of every footprint.

    python bench\verify\b502_placer.py --engine tmp\checker-b\kept_engine_b502 kept --board public_rp2040_minimal
            --run results\runs\verify_b502
        HR-METHOD-03 at the moment the controller's block is routed: the anchors of LATER blocks whose place the
        loop's floor plan keeps stand on the board then. Where - against the same zone? (my stand-in, the moves of
        each call applied to the copy by KiCad; beside it the start of the real run of the row.)

Data: results/verify_data/B-502/rows.json, zone.json, probes_<board>_<block>.json, kept_<board>.json. Scratch:
tmp/checker-b/verify_b502/ (removed after a probe).
Nothing here writes into an input: the probes work on a copy of the frozen place input.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "results" / "verify_data" / "B-502"
SCRATCH = ROOT / "tmp" / "checker-b" / "verify_b502"
EVIDENCE = ROOT / "results" / "verify" / "B-502.md"


def read_json(path: Path) -> Optional[dict]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# --------------------------------------------------------------------------------------------- the rows of a run
_PREFIX = re.compile(r"^\d\d:\d\d:\d\d\s+[\d.]+s\s\s")


def _said(line: str) -> str:
    """A line of the run log without its '<time> <seconds>s  ' in front."""
    return _PREFIX.sub("", line, count=1)


def log_order(lines: List[str], blocks: dict) -> dict:
    """Where the stages of the method stand in the run log. A block's lines begin '<time> <seconds>  <block id>: '."""
    order = list(blocks.get("order") or [])
    kinds = {block["id"]: block.get("kind") for block in blocks.get("blocks") or []}

    def first(marker: str) -> Optional[int]:
        return next((index for index, line in enumerate(lines) if marker in line), None)

    def block_lines(block_id: str) -> List[int]:
        return [index for index, line in enumerate(lines) if f"  {block_id}: " in line]

    corridor_lines = [index for index, line in enumerate(lines) if "  corridors: " in line or "  corridor reserved: " in line]
    found = {"layer_plan": first("  layer plan: "), "fan_out": first("  MCU fan-out: "),
             "corridors": corridor_lines[0] if corridor_lines else None, "blocks_summary": first("  blocks: "),
             "final_route": first("  route: ")}
    spans, closing = {}, {}
    for block_id in order:
        indexes = block_lines(block_id)
        spans[block_id] = [indexes[0], indexes[-1]] if indexes else None
        closed = [index for index in indexes if ": LOCKED - " in lines[index] or ": NOT LOCKED - " in lines[index]]
        closing[block_id] = closed[-1] if closed else None
    problems = []
    first_block_line = min((span[0] for span in spans.values() if span), default=None)
    if found["layer_plan"] is None:
        problems.append("no 'layer plan:' line")
    elif first_block_line is not None and found["layer_plan"] > first_block_line:
        problems.append("the layer plan line comes after a line of a block")
    controller = order[0] if order and kinds.get(order[0]) == "mcu" else None
    others = [block_id for block_id in order if block_id != controller and spans.get(block_id)]
    first_other = min((spans[block_id][0] for block_id in others), default=None)
    for name in ("fan_out", "corridors"):
        if found[name] is None:
            problems.append(f"no '{name}' line")
        elif first_other is not None and found[name] > first_other:
            problems.append(f"the '{name}' line comes after a block that is not the controller's")
    if controller and spans.get(controller) and found["fan_out"] is not None and found["fan_out"] < spans[controller][0]:
        problems.append("the fan-out line comes before the controller's block")
    previous_end = None
    for block_id in order:
        span = spans.get(block_id)
        if span is None:
            problems.append(f"block {block_id} has no line in the log")
            continue
        if previous_end is not None and span[0] < previous_end:
            problems.append(f"block {block_id} begins before the block before it was closed")
        if closing[block_id] is None:
            problems.append(f"block {block_id} is never said to be LOCKED or NOT LOCKED")
        previous_end = closing[block_id] if closing[block_id] is not None else span[1]
    if found["blocks_summary"] is not None and found["final_route"] is not None \
            and found["final_route"] < found["blocks_summary"]:
        problems.append("the final routing begins before the blocks are through")
    if corridor_lines and first_other is not None and corridor_lines[-1] > first_other:
        problems.append("a corridor line comes after a block that is not the controller's")
    return {"lines": len(lines), "found": found, "controller_block": controller, "spans": spans,
            "closing": closing, "problems": problems, "corridor_lines": len(corridor_lines),
            "text": {name: (_said(lines[index])[:420] if index is not None else None) for name, index in found.items()}}


def row_facts(row_dir: Path) -> dict:
    score = read_json(row_dir / "score.json") or {}
    record = read_json(row_dir / "row.json") or {}
    out = row_dir / "out"
    run = read_json(out / "run.json") or {}
    placement = read_json(out / "placement.json") or {}
    blocks = read_json(out / "blocks.json") or {}
    check = read_json(out / "check.json") or {}
    try:
        lines = (out / "log.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    open_by_net = ((check.get("kicad") or {}).get("unconnected_by_net")) or {}
    integrity = score.get("integrity") or {}
    facts = {
        "row": row_dir.name, "exit_code": record.get("exit_code"), "seconds": score.get("time_s"),
        "time_limit_s": score.get("time_limit_s"), "score": score.get("score"), "invalid": score.get("invalid"),
        "placed_pct": score.get("placed_pct"), "routed_pct": score.get("routed_pct"),
        "unconnected": score.get("unconnected"), "connections_total": score.get("connections_total"),
        "drc_errors": score.get("drc_errors"), "hard_rule_breaks": score.get("hard_rule_breaks"),
        "broken_rules": [rule.get("id") for rule in check.get("hard_rules") or [] if rule.get("status") == "fail"],
        "integrity": integrity, "board_sha256": score.get("board_sha256"),
        "input_unchanged": run.get("input_unchanged"), "engine_gate_ok": (run.get("gate") or {}).get("ok"),
        "placed_only": (placement.get("loop") or {}).get("placed_only"),
        "moved": len(placement.get("moved") or []), "to_place": (placement.get("loop") or {}).get("to_place"),
        "unplaced": (placement.get("loop") or {}).get("unplaced"),
        "blocks_in_order": list(blocks.get("order") or []),
        "fan_out": placement.get("fan_out"), "corridors_reserved": placement.get("corridors"),
        "corridors_of_blocks_json": len(blocks.get("corridors") or []),
        "layer_plan_file": (out / "layer_plan.json").is_file(),
        "order": log_order(lines, blocks),
    }
    internal = {block["id"]: list(block.get("internal_nets") or []) for block in blocks.get("blocks") or []}
    checked = []
    for block in placement.get("blocks") or []:
        route = block.get("route") or {}
        nets_open = {net: open_by_net[net] for net in internal.get(block["id"], []) if open_by_net.get(net)}
        entry = {"id": block["id"], "anchor": block.get("anchor"), "kind": block.get("kind"),
                 "to_place": block.get("to_place"), "placed": block.get("placed"), "tries": block.get("tries"),
                 "locked": block.get("locked"), "connections": route.get("connections"), "routed": route.get("routed"),
                 "open_connections": route.get("open_connections"), "boxed_in": route.get("boxed_in"),
                 "reserved_pins_lost": route.get("reserved_pins_lost"), "pads_that_leave": route.get("pads_that_leave"),
                 "out_of_time": route.get("out_of_time"), "note": route.get("note"),
                 "wait_for_their_region": route.get("wait_for_their_region"),
                 "internal_nets": len(internal.get(block["id"], [])),
                 "internal_nets_open_in_the_judged_board": nets_open}
        problems = []
        if block.get("locked"):
            if route.get("open_connections"):
                problems.append("LOCKED with open connections of its own")
            if route.get("boxed_in"):
                problems.append("LOCKED with a pad that is boxed in")
            if route.get("reserved_pins_lost"):
                problems.append("LOCKED although it took a reserved pin's place")
            if nets_open:
                problems.append("an internal net of a LOCKED block is open in the judged board")
        else:
            if not (route.get("open_connections") or route.get("boxed_in") or route.get("reserved_pins_lost")
                    or route.get("out_of_time") or route.get("note")):
                problems.append("NOT LOCKED without a reason")
        entry["problems"] = problems
        checked.append(entry)
    facts["blocks"] = checked
    # the acceptance, row by row
    inside = (score.get("placed_pct") == 100.0 and integrity.get("unplaced_parts") == 0
              and not integrity.get("problems") and integrity.get("fixed_moved") == 0
              and bool(integrity.get("outline_closed")) and not score.get("invalid"))
    facts["verdicts"] = {
        "a result that the frozen judge calls valid": bool(score) and not score.get("invalid") and record.get("exit_code") in (0, 1),
        "every movable part inside the outline (frozen judge: placed 100 %, 0 unplaced, no part that had to stay moved)": inside,
        "not a placed-only board": facts["placed_only"] is False,
        "the log shows the order of the method": not facts["order"]["problems"],
        "no LOCKED block with something open, no NOT LOCKED block without its reason": not any(entry["problems"] for entry in checked),
        "every block of blocks.json has its record": [entry["id"] for entry in checked] == facts["blocks_in_order"],
        "the input was not changed (run.json)": run.get("input_unchanged") is True,
    }
    return facts


def command_rows(run_dir: Path) -> int:
    info = read_json(run_dir / "run.json") or {}
    prints = {part: (value.get("sha256") or "")[:12] for part, value in (info.get("fingerprint_start") or {}).items()
              if isinstance(value, dict)}
    rows = [row_facts(run_dir / row_id) for row_id in info.get("rows") or [] if (run_dir / row_id / "score.json").is_file()]
    data = {"written": now(), "run": run_dir.name, "started": info.get("started"), "finished": info.get("finished"),
            "jobs": info.get("jobs"), "fingerprint": prints, "rows_of_the_run": info.get("rows"), "rows": rows}
    write_json(DATA / "rows.json", data)
    print(f"run {run_dir.name}: {info.get('started')} to {info.get('finished')}, engine {prints.get('engine')}, "
          f"judge {prints.get('judge')}; {len(rows)} of {len(info.get('rows') or [])} rows judged")
    for facts in rows:
        locked = sum(1 for entry in facts["blocks"] if entry["locked"])
        print(f"  {facts['row']:30} exit {facts['exit_code']}  S {facts['score']}  placed {facts['placed_pct']} %  "
              f"routed {facts['routed_pct']} % ({facts['unconnected']} of {facts['connections_total']} open)  DRC "
              f"{facts['drc_errors']}  hard-rule breaks {facts['hard_rule_breaks']} {facts['broken_rules']}  "
              f"{facts['seconds']} s of {facts['time_limit_s']}")
        print(f"      parts moved {facts['moved']} of {facts['to_place']}; unplaced {facts['unplaced']}; integrity "
              f"{facts['integrity']}")
        print(f"      blocks {len(facts['blocks'])}: {locked} locked; "
              + "; ".join(f"{entry['id']} {'LOCKED' if entry['locked'] else 'NOT LOCKED'} {entry['routed']} of "
                          f"{entry['connections']} in {entry['tries']} tries"
                          + (f" [{', '.join(entry['problems'])}]" if entry["problems"] else "")
                          for entry in facts["blocks"]))
        print(f"      log: {facts['order']['problems'] or 'the order holds'}; controller block "
              f"{facts['order']['controller_block']}; fan-out {len(facts['fan_out'] or [])} entries, corridors "
              f"{len(facts['corridors_reserved'] or [])} of {facts['corridors_of_blocks_json']}")
        failed = [name for name, value in facts["verdicts"].items() if not value]
        print(f"      {'ALL SEVEN POINTS HOLD' if not failed else 'FAILS: ' + '; '.join(failed)}")
    print(f"written: {(DATA / 'rows.json').relative_to(ROOT).as_posix()}")
    return 0


# --------------------------------------------------------------------------------------------- the probes
class StandIn:
    """A router of the checker: lays nothing, notes what stands when it is called, and answers as it is told."""

    def __init__(self, blocks: dict, refuse: Dict[str, int]):
        self.blocks = {block["id"]: block for block in blocks.get("blocks") or []}
        self.order = list(blocks.get("order") or [])
        self.fixed = set(blocks.get("fixed") or [])
        self.refuse = dict(refuse)                 # block id -> how many calls are refused (-1: every call)
        self.calls: List[dict] = []
        self.keep_moves = False

    def __call__(self, block: dict, loop) -> dict:
        block_id = block["id"]
        earlier = [call for call in self.calls if call["block"] == block_id]
        unplaced = set(loop.model.unplaced)
        movable = set(loop.model.movable)
        places = {move["ref"]: [round(float(move["x"]), 3), round(float(move["y"]), 3), float(move.get("rot") or 0.0),
                                move.get("side")] for move in loop.model.moves()}
        turn = self.order.index(block_id)
        allowed = set()
        for known in self.order[:turn + 1]:
            allowed |= set(self.blocks[known].get("parts") or [])
        later_anchors = {self.blocks[known].get("anchor") for known in self.order[turn + 1:]}
        standing = {ref for ref in movable if ref not in unplaced}
        strangers = sorted(standing - allowed)
        refuse = self.refuse.get(block_id, 0)
        ok = not (refuse < 0 or len(earlier) < refuse)
        self.calls.append({
            "block": block_id, "call": len(earlier) + 1, "answer": ok,
            "places_of_the_block": {ref: places.get(ref) for ref in block.get("parts") or [] if ref in places},
            "parts_of_the_block_without_a_place": sorted(set(block.get("parts") or []) & unplaced),
            "movable_parts_standing": len(standing),
            "standing_parts_of_later_blocks": strangers,
            "of_them_anchors_of_later_blocks": sorted(set(strangers) & later_anchors),
        })
        if self.keep_moves:                        # every move the model holds at this moment (the `kept` command)
            self.calls[-1]["moves"] = [dict(move) for move in loop.model.moves()]
        return {"ok": ok, "open": 0 if ok else 1, "retry": True}


def prepared(board: str, name: str):
    """A copy of the frozen place input of a board with the rules of pcbx written into the copy - what `pcbx place`
    prepares before its blocks (pcbx/place/run.py `_stage`, steps 1 and 2)."""
    from pcbx import classify, layerplan
    from pcbx import rules as rules_module
    from pcbx.place.blocks import blocks as blocks_of
    from pcbx.project import Project
    from pcbx.rules import currents as currents_module

    manifest = read_json(ROOT / "bench" / "manifest.json") or {}
    row = next(row for row in manifest["rows"] if row["id"] == f"{board}.place")
    source = (ROOT / row["input"]).parent
    folder = SCRATCH / name
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    # the engine writes its rules only into a run folder (marker .pcbx_run above the copy, HR-OUT-01): this is one
    (folder / ".pcbx_run").write_text("a scratch run folder of CHECKER-B's verification of B-502\n", encoding="utf-8")
    work = folder / "work"
    shutil.copytree(source, work)
    project = Project.open(work / Path(row["input"]).name)
    classes = classify.classify_nets(project)
    currents = currents_module.estimate(project, classes)
    plan = layerplan.plan(project, classes)
    rules = rules_module.derive(project, classes, currents, "jlcpcb", plan=plan)
    rules_module.emit(project, rules)
    in_force = Project.open(project.pcb_path)
    blocks = blocks_of(in_force, classes)
    return in_force, classes, rules, plan, blocks


def record_facts(outcome) -> List[dict]:
    found = []
    for record in outcome.records:
        found.append({"id": record.id, "anchor": record.anchor, "tries": len(record.attempts),
                      "routed": record.routed, "to_place": record.to_place,
                      "why_of_the_tries": [getattr(attempt, "why", None) for attempt in record.attempts]})
    return found


def result_refusal(outcome) -> Optional[str]:
    try:
        outcome.assert_result()
    except Exception as error:                                          # PlaceError of the engine
        return f"{type(error).__name__}: {error}"
    return None


def command_probes(board: str, limit: float, target: Optional[str] = None) -> int:
    import pcbx
    from pcbx.place import loop as loop_module

    data = {"written": now(), "board": board, "engine": str(Path(pcbx.__file__).resolve().parent.parent),
            "time_limit_s": limit, "probes": {}}
    print(f"engine: {data['engine']}; board {board}; limit per probe {limit:.0f} s")

    def run(name: str, refuse: Optional[Dict[str, int]], router: bool = True) -> dict:
        project, classes, rules, plan, blocks = prepared(board, name)
        stand_in = StandIn(blocks, refuse or {}) if router else None
        lines: List[str] = []
        started = time.time()
        outcome = loop_module.loop(project, classes, blocks, route_block=stand_in, time_limit_s=limit, rules=rules,
                                   layer_plan=plan, log=lines.append)
        facts = {"seconds": round(time.time() - started, 1), "order": list(blocks.get("order") or []),
                 "placed_only": outcome.placed_only, "mark": outcome.mark, "unplaced": outcome.unplaced,
                 "records": record_facts(outcome), "assert_result": result_refusal(outcome),
                 "first_line_of_the_report": outcome.report().splitlines()[0],
                 "calls": stand_in.calls if stand_in is not None else [], "log_lines": len(lines),
                 "log_about_taking_back": [line[:220] for line in lines if "taken back" in line or "not routed" in line
                                           or "placed again" in line][:12]}
        shutil.rmtree(SCRATCH / name, ignore_errors=True)
        return facts

    # which block to refuse: the one named, else the last block whose anchor may be moved
    project, classes, rules, plan, blocks = prepared(board, "look")
    order = list(blocks.get("order") or [])
    known = {block["id"]: block for block in blocks.get("blocks") or []}
    shutil.rmtree(SCRATCH / "look", ignore_errors=True)
    if target is None:
        target = next((block_id for block_id in reversed(order) if not known[block_id].get("fixed")), order[-1])
    anchor_fixed = bool(known[target].get("fixed"))
    data["target_block"] = target
    data["target_anchor_fixed"] = anchor_fixed
    data["target_parts"] = list(known[target].get("parts") or [])
    print(f"blocks in order: {order}; the block my router refuses: {target} (anchor {known[target].get('anchor')}, "
          f"{'FIXED' if anchor_fixed else 'movable'}; parts {data['target_parts']})")

    # 0 - my router accepts everything: the calls come block by block in the order of blocks.json
    facts = run("accept", {})
    calls = [call["block"] for call in facts["calls"]]
    in_turn = [block_id for index, block_id in enumerate(calls) if index == 0 or calls[index - 1] != block_id]
    facts["blocks_called_in_turn"] = in_turn
    facts["verdicts"] = {
        # a block may be asked more than once (the loop takes a try back for a part over a limit and places again);
        # what must hold: block after block in the order of blocks.json, none skipped, none asked again later
        "the router is asked block after block in the order of blocks.json": in_turn == order,
        "every block counts as routed": all(record["routed"] is True for record in facts["records"]),
        "the run may be a result (assert_result is silent)": facts["assert_result"] is None,
        "not marked PLACED ONLY": facts["placed_only"] is False and facts["mark"] == "",
        "D: when a block is routed no part of a later block stands, but anchors the floor plan keeps":
            all(call["standing_parts_of_later_blocks"] == call["of_them_anchors_of_later_blocks"] for call in facts["calls"]),
        "D: when a block is routed every part of it has a place": all(not call["parts_of_the_block_without_a_place"]
                                                                       for call in facts["calls"]),
    }
    data["probes"]["0 accept"] = facts
    print(f"  0 accept: calls {calls}; {facts['verdicts']} ({facts['seconds']} s)")
    for call in facts["calls"]:
        print(f"      call {call['block']} #{call['call']}: {call['movable_parts_standing']} movable parts stand; of later "
              f"blocks: {call['standing_parts_of_later_blocks']} (anchors among them: {call['of_them_anchors_of_later_blocks']})")

    # A - the first place of the target block is refused
    facts = run("refuse_once", {target: 1})
    mine = [call for call in facts["calls"] if call["block"] == target]
    record = next(record for record in facts["records"] if record["id"] == target)
    moved = (len(mine) >= 2 and mine[0]["places_of_the_block"] != mine[1]["places_of_the_block"])
    facts["verdicts"] = {
        "A: the refused block is asked again (at least two calls)": len(mine) >= 2,
        "A: it counts as routed only after my router said yes": record["routed"] is True and mine[-1]["answer"] is True
                                                                 and mine[0]["answer"] is False,
        "A: the run may be a result": facts["assert_result"] is None,
    }
    if not anchor_fixed:                 # a block whose anchor may move has to stand elsewhere at its second try
        facts["verdicts"]["A: at the second call its parts stand elsewhere than at the first"] = moved
    facts["observed"] = {"second try at another place": moved, "anchor of the block fixed": anchor_fixed}
    facts["places"] = {"first": mine[0]["places_of_the_block"] if mine else None,
                       "second": mine[1]["places_of_the_block"] if len(mine) > 1 else None}
    data["probes"]["A refuse the first place"] = facts
    print(f"  A refuse once: {len(mine)} calls for {target}; {facts['verdicts']} ({facts['seconds']} s)")
    print(f"      first place  {facts['places']['first']}")
    print(f"      second place {facts['places']['second']}")
    for line in facts["log_about_taking_back"][:4]:
        print(f"      log: {line}")

    # B - the target block is refused at every place
    facts = run("refuse_always", {target: -1})
    mine = [call for call in facts["calls"] if call["block"] == target]
    record = next(record for record in facts["records"] if record["id"] == target)
    places = [json.dumps(call["places_of_the_block"], sort_keys=True) for call in mine]
    facts["verdicts"] = {
        "B: more than one place is tried": len(mine) >= 2 and len(set(places)) >= 2,
        "B: the block never counts as routed": record["routed"] is False,
        "B: assert_result refuses the run and names HR-METHOD-07": bool(facts["assert_result"])
                                                                    and "HR-METHOD-07" in str(facts["assert_result"]),
        "B: the blocks before it still count as routed": all(other["routed"] is True for other in facts["records"]
                                                             if other["id"] != target),
    }
    facts["places_tried"] = len(set(places))
    data["probes"]["B refuse every place"] = facts
    print(f"  B refuse always: {len(mine)} calls, {facts['places_tried']} different places; {facts['verdicts']} "
          f"({facts['seconds']} s)")
    print(f"      assert_result: {facts['assert_result']}")

    # C - no router
    facts = run("no_router", None, router=False)
    facts["verdicts"] = {
        "C: marked PLACED ONLY": facts["placed_only"] is True and "PLACED ONLY" in facts["mark"],
        "C: the first line of its report is the mark": "PLACED ONLY" in facts["first_line_of_the_report"],
        "C: assert_result refuses it and names HR-METHOD-01": bool(facts["assert_result"])
                                                              and "HR-METHOD-01" in str(facts["assert_result"]),
    }
    data["probes"]["C no router"] = facts
    print(f"  C no router: {facts['verdicts']} ({facts['seconds']} s)")
    print(f"      assert_result: {facts['assert_result']}")

    write_json(DATA / f"probes_{board}_{target}.json", data)
    failed = [f"{probe}: {name}" for probe, facts in data["probes"].items()
              for name, value in facts["verdicts"].items() if not value]
    print("ALL PROBE POINTS HOLD" if not failed else "FAILS: " + " | ".join(failed))
    print(f"written: {(DATA / f'probes_{board}_{target}.json').relative_to(ROOT).as_posix()}")
    return 0 if not failed else 1


# --------------------------------------------------------------------------------------------- the breakout zone
_PADS = r'''
import sys, json, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
found = {}
for footprint in board.GetFootprints():
    pads = []
    for pad in footprint.Pads():
        box = pad.GetBoundingBox()
        pads.append({"name": pad.GetNumber(), "net": pad.GetNetname(),
                     "box": [box.GetLeft() / 1e6, box.GetTop() / 1e6, box.GetRight() / 1e6, box.GetBottom() / 1e6]})
    found[footprint.GetReference()] = {"side": "B" if footprint.IsFlipped() else "F",
                                       "at": [footprint.GetPosition().x / 1e6, footprint.GetPosition().y / 1e6],
                                       "pads": pads}
print("RESULT " + json.dumps(found))
'''


def pads_of(board_path: Path) -> dict:
    from pcbx import kicad
    output = kicad.run_python(_PADS, [str(board_path)], timeout=300.0)
    line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
    if line is None:
        raise ValueError(f"KiCad gave no pads for {board_path.name}: {output[-300:]}")
    return json.loads(line[7:])


def command_zone(run_dir: Path, reach: float) -> int:
    from shapely.geometry import box as box_of
    from shapely.ops import unary_union

    info = read_json(run_dir / "run.json") or {}
    data = {"written": now(), "run": run_dir.name, "reach_mm": reach, "rows": []}
    for row_id in info.get("rows") or []:
        out = run_dir / row_id / "out"
        placement = read_json(out / "placement.json") or {}
        blocks = read_json(out / "blocks.json") or {}
        score = read_json(run_dir / row_id / "score.json") or {}
        for fan in placement.get("fan_out") or []:
            without = list(fan.get("without") or [])
            entry = {"row": row_id, "ic": fan.get("ic"), "block": fan.get("block"), "pins_with_a_net": fan.get("pins_with_a_net"),
                     "joined": fan.get("joined_or_no_end_yet_needed"), "reserved": fan.get("reserved"),
                     "without_a_way_out": without}
            if not without:
                entry["verdict"] = "the fan-out is complete: nothing to measure"
                data["rows"].append(entry)
                print(f"  {row_id}: {fan.get('ic')} fan-out complete ({fan.get('pins_with_a_net')} pins)")
                continue
            board_path = Path(score.get("board_file") or "")
            pads = pads_of(board_path)
            order = list(blocks.get("order") or [])
            by_id = {block["id"]: block for block in blocks.get("blocks") or []}
            turn = order.index(fan["block"])
            later = {ref: block_id for block_id in order[turn + 1:] for ref in by_id[block_id].get("parts") or []}
            own = set(by_id[fan["block"]].get("parts") or [])
            fixed = set(blocks.get("fixed") or [])
            ic = pads[fan["ic"]]
            hull = unary_union([box_of(*pad["box"]) for pad in ic["pads"]]).envelope
            zone = hull.buffer(reach, join_style=2)
            stuck = {pad["name"]: box_of(*pad["box"]) for pad in ic["pads"] if f"{fan['ic']}.{pad['name']}" in without}
            inside, near_stuck, distances = [], [], []
            for ref, part in sorted(pads.items()):
                if ref == fan["ic"] or not part["pads"]:
                    continue
                shape = unary_union([box_of(*pad["box"]) for pad in part["pads"]])
                gap = round(shape.distance(hull), 3)
                group = ("later block " + later[ref]) if ref in later else ("its own block" if ref in own else "other")
                if ref in later:
                    distances.append({"ref": ref, "block": later[ref], "side": part["side"], "fixed": ref in fixed,
                                      "gap_to_the_hull_of_the_pads_mm": gap})
                if shape.intersects(zone):
                    inside.append({"ref": ref, "group": group, "side": part["side"], "fixed": ref in fixed, "gap_mm": gap})
                if ref in later:
                    close = sorted(name for name, pad_box in stuck.items() if shape.distance(pad_box) <= reach)
                    if close:
                        near_stuck.append({"ref": ref, "block": later[ref], "side": part["side"], "fixed": ref in fixed,
                                           "pins_without_a_way_out_within_reach": close})
            later_inside = [item for item in inside if item["group"].startswith("later block")]
            entry.update({
                "board": board_path.name, "board_sha256": score.get("board_sha256"), "ic_side": ic["side"],
                "hull_of_the_pads": [round(value, 3) for value in hull.bounds],
                "parts_in_the_zone": inside, "parts_of_later_blocks_in_the_zone": later_inside,
                "parts_of_later_blocks_within_reach_of_a_pin_without_a_way_out": near_stuck,
                "nearest_parts_of_later_blocks": sorted(distances, key=lambda item: item["gap_to_the_hull_of_the_pads_mm"])[:8],
                "verdict": ("no part of a later block stands in the zone" if not later_inside else
                            f"{len(later_inside)} part(s) of later blocks stand in the zone"),
            })
            data["rows"].append(entry)
            print(f"  {row_id}: {fan['ic']} ({ic['side']}) - {len(without)} of {fan.get('pins_with_a_net')} pins without a way "
                  f"out; hull of its pads {entry['hull_of_the_pads']}, zone = hull + {reach} mm")
            print(f"      parts in the zone: " + (", ".join(f"{item['ref']} ({item['group']}, {item['side']}, gap {item['gap_mm']})"
                                                              for item in inside) or "none"))
            print(f"      of later blocks in the zone: {[item['ref'] for item in later_inside] or 'NONE'}; within {reach} mm of a "
                  f"pin without a way out: {[(item['ref'], item['pins_without_a_way_out_within_reach']) for item in near_stuck] or 'NONE'}")
            print(f"      the nearest parts of later blocks: "
                  + ", ".join(f"{item['ref']} {item['gap_to_the_hull_of_the_pads_mm']} mm ({item['block']})"
                              for item in entry["nearest_parts_of_later_blocks"][:6]))
    write_json(DATA / "zone.json", data)
    print(f"written: {(DATA / 'zone.json').relative_to(ROOT).as_posix()}")
    return 0


# --------------------------------------------------------------------------------------------- the kept anchors
def command_kept(board: str, reach: float, run_dir: Optional[Path], limit: Optional[float]) -> int:
    """HR-METHOD-03 at the moment the controller's block is routed. The loop's floor plan keeps a place for the large
    anchors of LATER blocks before the first block is placed (pcbx/place/loop.py `_floorplan`): they stand on the
    board while the controller is fanned out. Where do they stand then - in its breakout zone (hull of its pads +
    `reach`, the size ASSUMED as in `zone`) or not? The published board cannot say: an anchor is lifted and placed
    for good when its block's turn comes. So: the loop once more with my stand-in (it accepts everything and notes
    every move the model holds at each call), the moves of each call applied to the copy of the input by KiCad's
    own code, the pad boxes read by KiCad's pcbnew. Beside it, what the real run of the row recorded - the floor
    plan line of its log and the place of the controller at its first try - to see that this is the same start."""
    import pcbx
    from pcbx import kicad
    from pcbx.place import loop as loop_module
    from shapely.geometry import box as box_of
    from shapely.ops import unary_union

    real = {}
    if run_dir is not None:
        out = run_dir / f"{board}.place" / "out"
        placement = read_json(out / "placement.json") or {}
        log_lines = (out / "log.txt").read_text(encoding="utf-8", errors="replace").splitlines()
        real = {"run": run_dir.name, "time_limit_s_of_the_loop": (placement.get("loop") or {}).get("time_limit_s"),
                "floor_plan_lines": [_said(line) for line in log_lines if "  floor plan: " in line],
                "first_tries": {block["id"]: (block.get("attempts") or [{}])[0].get("anchor_place")
                                for block in (placement.get("loop") or {}).get("blocks") or []},
                "fan_out_without_a_way_out": {fan.get("block"): list(fan.get("without") or [])
                                              for fan in placement.get("fan_out") or []}}
        if limit is None and real["time_limit_s_of_the_loop"]:
            limit = float(real["time_limit_s_of_the_loop"])
    limit = float(limit or 600.0)

    project, classes, rules, plan, blocks = prepared(board, "kept")
    order = list(blocks.get("order") or [])
    by_id = {block["id"]: block for block in blocks.get("blocks") or []}
    block_of = {ref: block_id for block_id in order for ref in by_id[block_id].get("parts") or []}
    stand_in = StandIn(blocks, {})
    stand_in.keep_moves = True
    lines: List[str] = []
    started = time.time()
    outcome = loop_module.loop(project, classes, blocks, route_block=stand_in, time_limit_s=limit, rules=rules,
                               layer_plan=plan, log=lines.append)
    data = {"written": now(), "board": board, "engine": str(Path(pcbx.__file__).resolve().parent.parent),
            "time_limit_s": round(limit, 1), "reach_mm": reach, "seconds_of_the_loop": round(time.time() - started, 1),
            "order": order, "kinds": {block_id: by_id[block_id].get("kind") for block_id in order},
            "floor_plan_lines": [line for line in lines if "floor plan: " in line],
            "placed_only": outcome.placed_only, "assert_result": result_refusal(outcome), "real_run": real, "calls": []}
    print(f"engine: {data['engine']}; board {board}; limit of the loop {limit:.0f} s; blocks {order}")
    for line in data["floor_plan_lines"]:
        print(f"  mine: {line}")
    for line in real.get("floor_plan_lines") or []:
        print(f"  real: {line}")
    controller = order[0] if order and by_id[order[0]].get("kind") == "mcu" else None
    stage = SCRATCH / "kept_boards"
    stage.mkdir(parents=True, exist_ok=True)
    for call in stand_in.calls:
        block = by_id[call["block"]]
        anchor = block.get("anchor")
        entry = {"block": call["block"], "call": call["call"], "anchor": anchor,
                 "place_of_the_anchor": (call["places_of_the_block"] or {}).get(anchor),
                 "movable_parts_standing": call["movable_parts_standing"],
                 "standing_parts_of_later_blocks": call["standing_parts_of_later_blocks"], "measured": []}
        if call["standing_parts_of_later_blocks"]:
            stood = stage / f"{board}_{call['block']}_{call['call']}.kicad_pcb"
            kicad.apply_placement(project.pcb_path, stood, call["moves"])
            pads = pads_of(stood)
            ic = pads[anchor]
            hull = unary_union([box_of(*pad["box"]) for pad in ic["pads"]]).envelope
            zone = hull.buffer(reach, join_style=2)
            entry["hull_of_the_pads_of_the_anchor"] = [round(value, 3) for value in hull.bounds]
            for ref in call["standing_parts_of_later_blocks"]:
                part = pads[ref]
                shape = unary_union([box_of(*pad["box"]) for pad in part["pads"]])
                entry["measured"].append({
                    "ref": ref, "block": block_of.get(ref), "at": [round(value, 3) for value in part["at"]],
                    "side": part["side"], "pads": len(part["pads"]),
                    "box_of_its_pads": [round(value, 3) for value in shape.bounds],
                    "gap_to_the_hull_of_the_pads_mm": round(shape.distance(hull), 3),
                    "in_the_zone": bool(shape.intersects(zone))})
        data["calls"].append(entry)
        print(f"  call {call['block']} #{call['call']}: anchor {anchor} at {entry['place_of_the_anchor']}; "
              f"{call['movable_parts_standing']} movable parts stand; of later blocks: "
              + (", ".join(f"{item['ref']} ({item['block']}) at {item['at']}, gap {item['gap_to_the_hull_of_the_pads_mm']} mm"
                           f"{' IN THE ZONE' if item['in_the_zone'] else ''}" for item in entry["measured"]) or "none"))
    shutil.rmtree(SCRATCH / "kept", ignore_errors=True)
    shutil.rmtree(stage, ignore_errors=True)

    of_the_controller = [entry for entry in data["calls"] if entry["block"] == controller]
    in_zone = [(entry["block"], entry["call"], item["ref"]) for entry in of_the_controller for item in entry["measured"]
               if item["in_the_zone"]]
    first = of_the_controller[0] if of_the_controller else None
    real_first = (real.get("first_tries") or {}).get(controller) if controller else None
    data["verdicts"] = {
        "no part of a later block stands in the breakout zone when the controller's block is routed": not in_zone,
    }
    data["same_start_as_the_real_run"] = {
        "floor plan lines equal": (data["floor_plan_lines"] == real.get("floor_plan_lines")) if real else None,
        # a controller the row fixes has no place of its own in either record (None on both sides)
        "place of the controller at its first try equal": (
            first is not None
            and ([round(float(value), 3) if not isinstance(value, str) else value for value in real_first]
                 if real_first is not None else None) == first["place_of_the_anchor"]) if real and controller else None,
        "mine": first["place_of_the_anchor"] if first else None, "real": real_first,
        "the controller is fixed by the row": bool(by_id[controller].get("fixed")) if controller else None,
    }
    print(f"  controller's block: {controller}; parts of later blocks in its zone (hull + {reach} mm) at a call: "
          f"{in_zone or 'NONE'}")
    print(f"  the same start as the real run: {data['same_start_as_the_real_run']}")
    write_json(DATA / f"kept_{board}.json", data)
    failed = [name for name, value in data["verdicts"].items() if not value]
    print("ALL KEPT POINTS HOLD" if not failed else "FAILS: " + " | ".join(failed))
    print(f"written: {(DATA / f'kept_{board}.json').relative_to(ROOT).as_posix()}")
    return 0 if not failed else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--engine", help="the folder that holds pcbx/ (default: the working tree)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("rows")
    p.add_argument("run_dir")
    p = sub.add_parser("probes")
    p.add_argument("--board", default="ecc83_tube_amp")
    p.add_argument("--limit", type=float, default=300.0)
    p.add_argument("--target", help="the block my router refuses (default: the last one whose anchor may be moved)")
    p = sub.add_parser("zone")
    p.add_argument("run_dir")
    p.add_argument("--reach", type=float, default=1.6)
    p = sub.add_parser("kept")
    p.add_argument("--board", required=True)
    p.add_argument("--reach", type=float, default=1.6)
    p.add_argument("--run", help="the run folder whose row of this board is laid beside the measurement")
    p.add_argument("--limit", type=float, help="time limit of the loop (default: the one of the real run)")
    args = parser.parse_args(argv)
    engine = Path(args.engine).resolve() if args.engine else ROOT
    sys.path.insert(0, str(engine))
    if args.command == "rows":
        return command_rows(Path(args.run_dir))
    if args.command == "probes":
        return command_probes(args.board, args.limit, args.target)
    if args.command == "zone":
        return command_zone(Path(args.run_dir), args.reach)
    if args.command == "kept":
        return command_kept(args.board, args.reach, Path(args.run) if args.run else None, args.limit)
    return 2


if __name__ == "__main__":
    sys.exit(main())
