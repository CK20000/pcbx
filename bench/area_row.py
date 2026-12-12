"""
A ROW OF THE BENCHMARK THROUGH THE AREAS AND THE BOARD-LEVEL JOB (tasks A-104, A-106; this tool: A-126) - the F1 flow as
commands, measured as the bench measures a row:

    python bench/area_row.py <row id> <out folder> [--engine DIR] [--results DIR] [--order large|small] [--strangers-ok]
                             [--min-areas N] [--most N] [--margin MM] [--room MM] [--strip] [--replace] [--no-before]
                             [--prove-limit S] [--place-limit S] [--list]

The row's stage folder is copied to <out>/in. A ROUTE row: the designer's placement, his copper taken off. A PLACE
row: its parts are placed first by v1's place stage (`pcbx place`, <out>/placed; --place-limit: its seconds, default a
third of the row's; --strip: the copper that stage laid for its blocks is taken off again - <out>/placed_bare - so
that every area is routed by its proof alone). Areas are drawn as boxes round v1's blocks where their parts stand -
the largest block first (--order small: the smallest box first), each box clear of the ones taken before, none with
a pad of another block's part in it (--strangers-ok: such a box is taken too - those parts are the area's GUESTS,
D-079: with V2-AREA-GUESTS tried each gets its exits) -, each is proven where it stands (`pcbx area prove`, one run
folder handed on to the next; --replace: its parts are placed AGAIN inside its box by `pcbx area place` before the
proof - on a place row with --strip; --room MM: every box grows first into the ground that is free round it, at most
MM a side), then `pcbx area join --before <the row's input>`: v1's whole route stage under the closure, the giant ICs
locked. The board the job published is checked and scored as the bench does it (`pcbx check`, bench/score.py row) and
stands beside the floor's row.

--engine DIR   the tree whose pcbx is run (the commands' working directory and PYTHONPATH) and whose bench/manifest.json
               and boards are read - default: the tree this file lies in.
--results DIR  the results folder the floor and the judge's inputs are read from (floor.json, judge/<board>/,
               baseline/<row>/check.json) - default: <the tree this file lies in>/results. Nothing is written there.
THE SWITCHES come with the environment (PCBX_TRY), as for every command: V2-AREA-JOIN, V2-ROUTE-CLOSURE and
V2-AREA-GUESTS are what the flow itself stands behind.

ONE JSON DOCUMENT ON STDOUT - the summary, which is also <out>/summary.json: {row, try, areas, floor, proofs: {area:
{exit, state, sound, failing, waits, pins, seconds}}, placed_again, giants, no_giants: {area: why}, join: {exit,
state, connections, between_areas, pins, copper, stage, areas, closure, seconds}, score: {score, routed_pct,
unconnected, drc_errors, hard_rule_breaks, invalid, time_s}, said, seconds}. What the flow does is said line by line
on STDERR (PROGRESS ..., PROVE ..., JOIN ...). NOTHING IS WRITTEN OUTSIDE <out folder>.
EXIT 0: the job published a board and it is scored; 3: no result of the flow - `said` says why (fewer areas than
--min-areas can be drawn; no area is a giant IC: the job has nothing to close and the row is v1's own; v1's place
stage wrote no board; the job published no board); 2: usage. A holdout board is opened by nobody.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOLDOUT = ("librevna", "bitaxe_ultra")
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FLAGS = ("--strangers-ok", "--strip", "--replace", "--no-before", "--list")
VALUES = {"--engine": None, "--results": None, "--order": "large", "--min-areas": "3", "--most": "12", "--margin": "1.0",
          "--room": "0.0", "--prove-limit": None, "--place-limit": None}


class Usage(Exception):
    """The command line cannot be read."""


def options_of(words):
    """The command line -> (row id, out folder, {option: value}); Usage where it cannot be read."""
    found = {name: False for name in FLAGS}
    found.update(VALUES)
    plain = []
    at = 0
    while at < len(words):
        word = words[at]
        if word in FLAGS:
            found[word] = True
        elif word in VALUES:
            if at + 1 >= len(words):
                raise Usage(f"{word} needs a value")
            found[word] = words[at + 1]
            at += 1
        elif word.startswith("--"):
            raise Usage(f"unknown option {word}")
        else:
            plain.append(word)
        at += 1
    if len(plain) != 2:
        raise Usage("a row id and an out folder are needed")
    if found["--order"] not in ("large", "small"):
        raise Usage("--order is large or small")
    try:
        found["--min-areas"], found["--most"] = int(found["--min-areas"]), int(found["--most"])
        found["--margin"], found["--room"] = float(found["--margin"]), float(found["--room"])
    except ValueError as error:
        raise Usage(f"a number is needed: {error}") from error
    return plain[0], Path(plain[1]).resolve(), found


def say(text: str) -> None:
    """A line of the flow's own telling: stderr - stdout carries the ONE document."""
    print(text, file=sys.stderr, flush=True)


def how_many(value) -> int:
    """A count of a command's result that is a list in one command and a number in another (`area place`: `placed`)."""
    if isinstance(value, (list, tuple, dict, set)):
        return len(value)
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def commands_of(engine: Path):
    """-> command(*words, keep=None): a `python -m ...` command of the engine as a process of its own, hidden ->
    (exit code, its ONE document or None, the end of stderr). `keep`: a file that gets what the command printed on
    stdout, byte for byte."""
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(engine) + (os.pathsep + environment["PYTHONPATH"] if environment.get("PYTHONPATH") else "")

    def command(*words, keep=None):
        done = subprocess.run([sys.executable, "-m", *map(str, words)], cwd=str(engine), env=environment,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              creationflags=HIDDEN)
        if keep is not None:
            Path(keep).write_text(done.stdout or "", encoding="utf-8")
        try:
            document = json.loads(done.stdout)
        except ValueError:
            document = None
        return done.returncode, document, (done.stderr or "")[-1500:]

    return command


def grown(taken, pads, outline, most: float, step: float = 0.25, gap: float = 0.5, clear: float = 0.2):
    """THE BOXES GROWN INTO THE FREE GROUND ROUND THEM (--room) -> [(block id, part keys, (x0, y0, x1, y1))] in the order
    given. `taken`: the boxes as drawn; `pads`: [(x0, y0, x1, y1, part key)] - the bounds of every pad that stands on the
    board; `outline`: the board's shape. In rounds, box after box and side after side, a side moves out by `step` where
    the box then still lies in the outline (0.3 mm inside its bounds), comes no nearer than `gap` to another box and
    comes no nearer than `clear` to a pad of a part that is not its own - a pad the box held as it was drawn (a guest,
    --strangers-ok) is no wall. At most `most` mm a side. Pure: no board is read or written here."""
    from shapely.geometry import box as shapely_box
    bx0, by0, bx1, by1 = outline.bounds
    boxes = [list(span) for _block, _keys, span in taken]
    walls = []
    for (_block, keys, span) in taken:
        mine = set(keys)
        walls.append([(pad[0] - clear, pad[1] - clear, pad[2] + clear, pad[3] + clear) for pad in pads if pad[4] not in mine
                      and not (pad[0] <= span[2] and pad[2] >= span[0] and pad[1] <= span[3] and pad[3] >= span[1])])
    gone = [[0.0, 0.0, 0.0, 0.0] for _entry in taken]

    def fits(number: int, trial) -> bool:
        x0, y0, x1, y1 = trial
        if x0 < bx0 + 0.3 or y0 < by0 + 0.3 or x1 > bx1 - 0.3 or y1 > by1 - 0.3 or not outline.contains(shapely_box(x0, y0, x1, y1)):
            return False
        for other, (ox0, oy0, ox1, oy1) in enumerate(boxes):
            if other != number and x0 - gap < ox1 and x1 + gap > ox0 and y0 - gap < oy1 and y1 + gap > oy0:
                return False
        return not any(px0 < x1 and px1 > x0 and py0 < y1 and py1 > y0 for px0, py0, px1, py1 in walls[number])

    moving = most > 0.0 and step > 0.0
    while moving:
        moving = False
        for number in range(len(boxes)):
            for side in range(4):                          # x0, y0 move down; x1, y1 move up
                if gone[number][side] + step > most + 1e-9:
                    continue
                trial = list(boxes[number])
                trial[side] += -step if side < 2 else step
                if fits(number, trial):
                    boxes[number] = trial
                    gone[number][side] += step
                    moving = True
    return [(block, keys, tuple(round(value, 3) for value in box)) for (block, keys, _span), box in zip(taken, boxes)]


def boxes_of_blocks(project, margin: float = 1.0, most: int = 12, order: str = "large", strangers_ok: bool = False,
                    room: float = 0.0):
    """-> (the project's index, [(block id, [part keys], (x0, y0, x1, y1))]) - the blocks with two parts or more and one
    that may move, each box (the parts' own boxes and `margin` round them, cut to the board's box) clear of the boxes
    taken before it: the largest block first (`order` "small": the smallest box first), at most `most`. A box that holds
    a pad of another block's part is not taken - with `strangers_ok` it is (the part is the area's guest, D-079).
    `room`: every box that is taken grows into the free ground round it, at most that many mm a side (`grown`)."""
    from shapely.geometry import box as shapely_box

    from pcbx.area import Index
    from pcbx.area.place import body_of, stands_inside
    from pcbx.place.model import Model

    index = Index(project)
    board = project.board()
    outline = board.outline
    bx0, by0, bx1, by1 = outline.bounds
    model = Model.open(project, classes=index.classes)
    found, skipped = [], []
    for block_id, block in index.blocks.items():
        keys = [key for key in block["parts"] if key in model.parts and model.parts[key].on_board]
        if len(keys) < 2 or all(index.parts[key]["fixed"] for key in keys):
            continue
        bodies = [body_of(model, key) for key in keys]
        spans = [body.bounds for body in bodies if body is not None and not body.is_empty]
        if not spans:
            continue
        span = None
        for more in (0.0, 0.5, 1.0, 2.0):              # the box holds every part as the proof reads 'stands inside'
            x0, y0 = min(one[0] for one in spans) - margin - more, min(one[1] for one in spans) - margin - more
            x1, y1 = max(one[2] for one in spans) + margin + more, max(one[3] for one in spans) + margin + more
            x0, y0, x1, y1 = max(x0, bx0 + 0.3), max(y0, by0 + 0.3), min(x1, bx1 - 0.3), min(y1, by1 - 0.3)
            ground = shapely_box(x0, y0, x1, y1)
            if outline.contains(ground) and all(stands_inside(model, key, ground) for key in keys):
                span = (round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3))
                break
        if span is None:
            continue                                   # no box on the board holds the block: not taken
        ground = shapely_box(*span)
        mine = set(keys)
        strangers = sorted({key for key, part in model.parts.items() if key not in mine and part.on_board
                            and any(ground.intersects(pad.polygon()) for pad in part.fp.pads)})
        if strangers and not strangers_ok:
            skipped.append((block_id, len(keys), strangers))
            continue
        if strangers:
            say(f"    BOX OF {block_id} HOLDS PADS OF {len(strangers)} PARTS OF OTHER BLOCKS: {', '.join(strangers)}")
        found.append((block_id, keys, span))
    for block_id, count, strangers in skipped:
        say(f"    NOT AN AREA {block_id} ({count} parts): {len(strangers)} parts of other blocks have pads in its box "
            f"({', '.join(strangers[:8])})")
    if order == "small":                               # the small boxes first: more areas, the largest block may get none
        found.sort(key=lambda entry: ((entry[2][2] - entry[2][0]) * (entry[2][3] - entry[2][1]), entry[0]))
    else:
        found.sort(key=lambda entry: (-len(entry[1]), entry[0]))
    taken = []
    for block_id, keys, span in found:
        mine = shapely_box(*span)
        if any(mine.buffer(0.5).intersects(shapely_box(*other[2])) for other in taken):
            continue
        taken.append((block_id, keys, span))
        if len(taken) == most:
            break
    if room > 0.0 and taken:                           # every box grows into the ground that is free round it
        pads = []
        for key, part in model.parts.items():
            if part.on_board:
                pads.extend((*pad.polygon().bounds, key) for pad in part.fp.pads if not pad.polygon().is_empty)
        wider = grown(taken, pads, outline, room)
        for (block_id, _keys, was), (_block, _same, now) in zip(taken, wider):
            if now != was:
                say(f"    BOX OF {block_id} GREW by {was[0] - now[0]:.2f} / {was[1] - now[1]:.2f} / {now[2] - was[2]:.2f} / "
                    f"{now[3] - was[3]:.2f} mm (left / up / right / down in KiCad's y): {now[2] - now[0]:.1f} x "
                    f"{now[3] - now[1]:.1f} mm")
        taken = wider
    return index, taken


def judged_as_the_bench(engine: Path, results: Path, command, row_id: str, board: Path, came: Path, out: Path, seconds: float) -> dict:
    """The board the job published, checked and scored as the bench does a row: `pcbx check` with the judge's inputs of
    the board and the baseline's check as reference, then bench/score.py row -> the score's own fields, or {"error"}."""
    name = row_id.split(".")[0]
    code, _document, said = command("pcbx", "check", board, "--classes", results / "judge" / name / "classes.json",
                                    "--currents", results / "judge" / name / "currents.json", "--out", out / "check",
                                    "--reference", results / "baseline" / row_id / "check.json", "--before", came)
    say(f"check exit {code} {said[-400:]}")
    done = subprocess.run([sys.executable, "bench/score.py", "row", row_id, "--board", str(board), "--seconds", f"{seconds:.0f}",
                           "--check", str(out / "check" / "check.json"), "--out", str(out / "score.json")], cwd=str(engine),
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, creationflags=HIDDEN)
    say(f"score exit {done.returncode} {(done.stderr or '')[-400:]}")
    try:
        scored = json.loads((out / "score.json").read_text(encoding="utf-8"))
        return {key: scored.get(key) for key in ("row", "score", "routed_pct", "unconnected", "drc_errors", "hard_rule_breaks",
                                                 "invalid", "time_s")}
    except (OSError, ValueError) as error:
        return {"error": f"score.json could not be read: {error}"}


def floor_of(results: Path, row_id: str) -> dict:
    """The floor's row (results/floor.json) - {} where there is none."""
    try:
        row = json.loads((results / "floor.json").read_text(encoding="utf-8"))["rows"].get(row_id) or {}
    except (OSError, ValueError, KeyError):
        row = {}
    return {key: row.get(key) for key in ("routed_pct", "unconnected", "drc_errors", "hard_breaks", "score", "time_s")}


def through_the_areas(row: dict, out: Path, options: dict, engine: Path, results: Path, command=None, judged=None,
                      clock=time.time):
    """THE FLOW for one row ({"id", "input", "stage", "time_limit_s"}, as bench/manifest.json has it) into `out` ->
    (exit code, the summary). `command`, `judged`: the engine's commands and the bench's judgement (`commands_of`,
    `judged_as_the_bench`) - handed in by a test."""
    from pcbx.area import Area, AreaSet
    from pcbx.area import join as join_module
    from pcbx.project import Project

    command = command if command is not None else commands_of(engine)
    judged = judged if judged is not None else judged_as_the_bench
    row_id = row["id"]
    stage, stem = (engine / row["input"]).parent, Path(row["input"]).stem
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(stage, out / "in")
    start = out / "in" / f"{stem}.kicad_pro"
    if not start.is_file():                            # a stage folder without a project file: the board is the project
        start = out / "in" / f"{stem}.kicad_pcb"
    came = out / "in" / f"{stem}.kicad_pcb"
    began = clock()
    summary = {"row": row_id, "try": os.environ.get("PCBX_TRY"), "areas": 0, "floor": floor_of(results, row_id)}

    def end(code: int, said: str = ""):
        if said:
            summary["said"] = said
        summary["seconds"] = round(clock() - began, 1)
        (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
        return code, summary

    if row["stage"] == "place":                        # v1's place stage first: the parts stand, its blocks have copper
        limit = options["--place-limit"] or str(int(float(row["time_limit_s"]) / 3))
        say(f"PROGRESS {row_id}: v1's place stage ({limit} s)")
        placed = out / "placed"
        code, _document, said = command("pcbx", "place", start, "--out", placed, "--time-limit", limit)
        say(f"PLACE exit {code} ({clock() - began:.0f} s) {said[-300:] if code not in (0, 1) else ''}")
        if not (placed / f"{stem}.kicad_pcb").is_file():
            summary["place"] = {"exit": code}
            return end(3, "v1's place stage wrote no board")
        start = placed / f"{stem}.kicad_pro" if (placed / f"{stem}.kicad_pro").is_file() else placed / f"{stem}.kicad_pcb"
        if options["--strip"]:                         # the blocks' copper off again: every area is its proof's alone
            from pcbx import kicad
            from pcbx.board import Board
            bare_folder = out / "placed_bare"
            kicad.copy_project_context(placed, bare_folder, stem)
            before = Board.load(came)
            known = {item.uuid for item in (*before.tracks, *before.vias)}
            bare = Board.load(placed / f"{stem}.kicad_pcb")
            laid = [item for item in (*bare.tracks, *bare.vias) if item.uuid not in known]
            for item in laid:
                bare.remove(item)
            bare.save(bare_folder / f"{stem}.kicad_pcb", apply_moves=False)
            say(f"STRIPPED {len(laid)} tracks and vias of the place stage's blocks")
            start = bare_folder / f"{stem}.kicad_pro" if (bare_folder / f"{stem}.kicad_pro").is_file() else bare_folder / f"{stem}.kicad_pcb"
    say(f"PROGRESS {row_id}: the areas, PCBX_TRY={os.environ.get('PCBX_TRY')!r}")
    index, taken = boxes_of_blocks(Project.open(start), options["--margin"], options["--most"], options["--order"],
                                   options["--strangers-ok"], options["--room"])
    say(f"AREAS {len(taken)} of {len(index.blocks)} blocks:")
    areas = []
    for block_id, keys, (x0, y0, x1, y1) in taken:
        area_id = "".join(letter if letter.isalnum() or letter in "_.-" else "_" for letter in block_id)[:40]
        say(f"    {area_id}: {len(keys)} parts, {x1 - x0:.1f} x {y1 - y0:.1f} mm at ({x0}, {y0})")
        areas.append(Area(area_id, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], ["F.Cu", "B.Cu"], keys, selection={"refs": keys}))
    summary["areas"] = len(areas)
    if options["--list"]:
        summary["boxes"] = [{"id": area.id, "parts": len(area.parts), "polygon": [list(point) for point in area.polygon]}
                            for area in areas]
        return end(0)
    least = options["--min-areas"]                     # A-104's accept speaks of three areas or more; a measure may ask for fewer
    if len(areas) < least:
        return end(3, f"fewer than {least} areas can be drawn: this board is no case of the flow"
                      + ("" if least != 3 else " (three areas or more)"))
    # the area file lies beside the project the first command reads: the row's input (a route row), the board v1's place
    # stage wrote or its stripped copy (a place row)
    AreaSet(stem, areas).save(Path(start).parent / f"{stem}.pcbx_areas.json")
    project, states, replaced = start, {}, {}
    limit = options["--prove-limit"]
    for number, one in enumerate(areas, start=1):
        if options["--replace"]:                       # the area's parts placed AGAIN inside its box
            folder = out / f"place_{number:02d}_{one.id}"
            step = clock()
            say(f"PROGRESS {row_id}: place {number} of {len(areas)} ({one.id})")
            code, document, said = command("pcbx.area", "place", project, "--id", one.id, "--out", folder)
            result = (document or {}).get("result") or {}
            replaced[one.id] = {"exit": code, "state": result.get("state"), "placed": how_many(result.get("placed")),
                                "unplaced": how_many(result.get("unplaced")), "seconds": round(clock() - step, 1)}
            say(f"PLACE {one.id}: exit {code}, {result.get('state')}, unplaced {result.get('unplaced')} ({clock() - step:.0f} s)")
            if code == 0 and (folder / f"{stem}.kicad_pcb").is_file() and (folder / f"{stem}.pcbx_areas.json").is_file():
                project = folder / f"{stem}.kicad_pro"     # (else the area stays as v1's place stage left it)
            else:
                say(f"    NOT PLACED AGAIN: {said[-400:]} {json.dumps((document or {}).get('errors'))[:400]}")
        folder = out / f"prove_{number:02d}_{one.id}"
        step = clock()
        say(f"PROGRESS {row_id}: prove {number} of {len(areas)} ({one.id})")
        words = ["pcbx.area", "prove", project, "--id", one.id, "--out", folder] + (["--time-limit", limit] if limit else [])
        code, document, said = command(*words)
        result = (document or {}).get("result") or {}
        states[one.id] = {"exit": code, "state": result.get("state"), "sound": result.get("sound"),
                          "failing": len(result.get("failing") or []),
                          "waits": sum(len(entry["pads"]) for entry in result.get("waits") or []),
                          "pins": len(result.get("pins") or []), "seconds": round(clock() - step, 1)}
        say(f"PROVE {one.id}: exit {code}, {result.get('state')}, failing "
            f"{[(entry['net'], entry['reason']) for entry in (result.get('failing') or [])][:6]}, waits "
            f"{[(entry['net'], len(entry['pads'])) for entry in (result.get('waits') or [])][:6]}, pins "
            f"{len(result.get('pins') or [])}, grown {(result.get('growth') or {}).get('stands')}, moved "
            f"{result.get('moved_parts')} ({clock() - step:.0f} s)")
        if document is None or not (folder / f"{stem}.kicad_pcb").is_file() or not (folder / f"{stem}.pcbx_areas.json").is_file():
            say(f"    NO RESULT: {said[-600:]} {json.dumps((document or {}).get('errors'))[:600]}")
            continue                                   # the area stays as it was drawn: no proof, open ground for the job
        project = folder / f"{stem}.kicad_pro"
    summary["proofs"] = states
    if replaced:
        summary["placed_again"] = replaced
    kept = AreaSet.load(Path(project).parent / f"{stem}.pcbx_areas.json")
    found, why_not = join_module.giants(kept.areas)
    summary["giants"], summary["no_giants"] = [one.id for one in found], why_not
    say(f"GIANT ICs {len(found)} of {len(kept.areas)}: {[one.id for one in found]}; the others: {json.dumps(why_not)}")
    if not found:
        return end(3, "no area is a giant IC: the job has nothing to close - this row is v1's own")
    step = clock()
    say(f"PROGRESS {row_id}: the board-level job (v1's route stage under the closure)")
    job = out / "join"
    words = ["pcbx.area", "join", project, "--out", job, "--time-limit", row["time_limit_s"]]
    if not options["--no-before"]:
        words += ["--before", came]
    code, document, said = command(*words, keep=out / "join_stdout.json")       # the command's ONE document, as printed
    result = (document or {}).get("result") or {}
    seconds = clock() - began
    say(f"JOIN exit {code}: {result.get('state')}, connections {result.get('connections')}, between areas "
        f"{sum(1 for entry in result.get('between_areas') or [] if entry['routed'])} of {len(result.get('between_areas') or [])} "
        f"routed, pins met {sum(1 for entry in result.get('exits') or [] if entry['ok'])} of {len(result.get('exits') or [])}, "
        f"copper {json.dumps(result.get('copper'))} ({clock() - step:.0f} s)")
    if document is None:
        say(f"    NO DOCUMENT: {said[-1200:]}")
    for entry in (document or {}).get("errors") or []:
        say(f"    ERROR {json.dumps(entry)[:600]}")
    for entry in result.get("exits") or []:
        if not entry["ok"]:
            say(f"    PIN NOT MET {json.dumps(entry)[:300]}")
    closure = result.get("closure") or {}
    summary["join"] = {"exit": code, "state": result.get("state"), "connections": result.get("connections"),
                       "between_areas": [len(result.get("between_areas") or []),
                                         sum(1 for entry in result.get("between_areas") or [] if entry["routed"])],
                       "pins": [len(result.get("exits") or []), sum(1 for entry in result.get("exits") or [] if entry["ok"])],
                       "copper": result.get("copper"), "stage": result.get("stage"),
                       "areas": [{key: entry.get(key) for key in ("id", "giant", "why_not", "unchanged", "pins", "pins_reached")}
                                 for entry in result.get("areas") or []],
                       "closure": {key: (len(closure.get(key) or []) if isinstance(closure.get(key), list) else closure.get(key))
                                   for key in ("inside", "through", "unserved", "blamed", "locked", "open")},
                       "seconds": round(clock() - step, 1)}
    board = job / f"{stem}.kicad_pcb"
    if not board.is_file():
        return end(3, "the job published no board")
    say(f"PROGRESS {row_id}: check and score")
    summary["score"] = judged(engine, results, command, row_id, board, came, out, seconds)
    return end(0)


def main(words=None) -> int:
    try:
        row_id, out, options = options_of(list(sys.argv[1:] if words is None else words))
    except Usage as error:
        print(json.dumps({"error": str(error), "usage": "python bench/area_row.py <row id> <out folder> [options]"}))
        return 2
    if row_id.split(".")[0] in HOLDOUT:
        print(json.dumps({"row": row_id, "error": "a holdout board is opened by nobody"}))
        return 2
    engine = Path(options["--engine"]).resolve() if options["--engine"] else ROOT
    results = Path(options["--results"]).resolve() if options["--results"] else ROOT / "results"
    sys.path.insert(0, str(engine))                     # the flow's own reading (blocks, boxes, giants) is the engine's too
    manifest = json.loads((engine / "bench" / "manifest.json").read_text(encoding="utf-8"))
    row = next((entry for entry in manifest["rows"] if entry["id"] == row_id), None)
    if row is None:
        print(json.dumps({"row": row_id, "error": "no row of bench/manifest.json has this id"}))
        return 2
    code, summary = through_the_areas(row, out, options, engine, results)
    print(json.dumps(summary, default=str))
    return code


if __name__ == "__main__":
    sys.exit(main())
