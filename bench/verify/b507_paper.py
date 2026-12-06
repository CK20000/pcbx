"""B-507 verified on paper (read-only, no run): the numbers of BUILDER-C's report against what its jobs left.

    python bench/verify/b507_paper.py [--json FILE]

B-507 was closed on its measurement ('no gain; not proposed for the loop'; nothing of it in the tree). What can be
checked without running a row (coordinator 2026-12-02 11:24):
  1. the tree's three files are the ones the note names (untouched), the copy's three files are the ones it names;
  2. what differs between the tree and the copy in those files - and that the engine's change asks the switch L-703;
  3. the status files of its jobs (tmp/builder-c/jobs/b507_*.json): exit, seconds, memory held, the limit of 1000 MB;
  4. the run folders (tmp/builder-c/b507_off | b507_onA | b507_on /<board>): exit code, open connections, blocks
     locked, seconds, the switch that was used, the gate's verdict;
  5. 'every part stands where it stands without the switch': the result boards compared part by part
     (position, rotation, side) - public_devobordo with against without; the four complete tier 1 rows with the
     switch against the tree's runs (tmp/builder-c/all_b506/<board>);
  6. the counts of the conclusion from open_nets.csv and placement.json of the run without the switch: open rows with
     a pin of U1 at an end, rows of the class end_boxed_in, pins of U1 without a way out.
"""
import csv
import difflib
import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
BUILDER = ROOT / "tmp" / "builder-c"
COPY = BUILDER / "engine_b507"
FILES = {
    "pcbx/place/placer.py": ("781d5bd91d9d", "6b42dd64a44e"),
    "pcbx/place/loop.py": ("bd4b6223c011", "47bdc95af970"),
    "pcbx/tests/test_placer.py": ("0e832ac187fb", "8bcf3d98d8da"),
}
# the report's table of section 3 and its note: (folder, board) -> exit, open, total, locked, blocks, seconds
REPORTED = {
    ("b507_off", "public_devobordo"): {"exit": 1, "open": 35, "total": 136, "locked": 2, "blocks": 5, "seconds": 395, "job_mb": 726},
    ("b507_onA", "public_devobordo"): {"exit": 1, "open": 34, "total": 136, "locked": 1, "blocks": 5, "seconds": 597, "job_mb": 748},
    ("b507_on", "public_devobordo"): {"exit": 1, "open": 35, "total": 136, "locked": 2, "blocks": 5, "seconds": 557, "job_mb": 738},
    ("b507_on", "public_rp2040_minimal"): {"exit": 1, "open": 34, "total": 148, "locked": 2, "blocks": 4, "seconds": 766, "job_mb": 669},
    ("b507_on", "synth_led_2layer"): {"exit": 0, "open": 0, "total": 9, "seconds": 30},
    ("b507_on", "synth_led_6layer"): {"exit": 0, "open": 0, "total": 9, "seconds": 35},
    ("b507_on", "ecc83_tube_amp"): {"exit": 0, "open": 0, "total": 20, "seconds": 75},
    ("b507_on", "synth_g4_6layer"): {"exit": 0, "open": 0, "total": 33, "seconds": 96},
}
JOB_OF = {
    ("b507_off", "public_devobordo"): "b507_off_public_devobordo",
    ("b507_onA", "public_devobordo"): "b507_onA_public_devobordo",
    ("b507_on", "public_devobordo"): "b507_on_public_devobordo",
    ("b507_on", "public_rp2040_minimal"): "b507_on_public_rp2040_minimal",
    ("b507_on", "synth_led_2layer"): "b507_on_synth_led_2layer",
    ("b507_on", "synth_led_6layer"): "b507_on_synth_led_6layer",
    ("b507_on", "ecc83_tube_amp"): "b507_on_ecc83_tube_amp",
    ("b507_on", "synth_g4_6layer"): "b507_on_synth_g4_6layer",
}
TIER1_COMPLETE = ("synth_led_2layer", "synth_led_6layer", "ecc83_tube_amp", "synth_g4_6layer")


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def sha12(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except OSError:
        return None


def blocks_of(text, head):
    """The top-level '(head ...' expressions of a KiCad file, by counting brackets (strings are stepped over)."""
    start = 0
    needle = "(" + head
    while True:
        start = text.find(needle, start)
        if start < 0:
            return
        if text[start + len(needle)] not in " \n\t\r":
            start += len(needle)
            continue
        depth, index, in_string = 0, start, False
        while index < len(text):
            char = text[index]
            if in_string:
                if char == "\\":
                    index += 1
                elif char == '"':
                    in_string = False
            elif char == '"':
                in_string = True
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    break
            index += 1
        yield text[start:index + 1]
        start = index + 1


AT = re.compile(r"\(at\s+(-?[0-9.]+)\s+(-?[0-9.]+)(?:\s+(-?[0-9.]+))?\)")
REFERENCE = re.compile(r'\(property\s+"Reference"\s+"([^"]*)"')
LAYER = re.compile(r'\(layer\s+"([^"]+)"\)')


def parts_of(board_path):
    """reference -> (x, y, rotation, layer) of every footprint of a board file, read as text."""
    text = board_path.read_text(encoding="utf-8")
    parts = {}
    for block in blocks_of(text, "footprint"):
        reference = REFERENCE.search(block)
        at = AT.search(block)
        layer = LAYER.search(block)
        if not reference or not at:
            continue
        parts[reference.group(1)] = (float(at.group(1)), float(at.group(2)), float(at.group(3) or 0.0) % 360.0,
                                      layer.group(1) if layer else None)
    return parts


def board_in(folder):
    found = sorted(folder.glob("*.kicad_pcb"))
    return found[0] if found else None


def compare_parts(first, second):
    a, b = parts_of(first), parts_of(second)
    moved = sorted(ref for ref in set(a) & set(b) if a[ref] != b[ref])
    return {"parts": [len(a), len(b)], "only_first": sorted(set(a) - set(b)), "only_second": sorted(set(b) - set(a)),
            "at_another_place": moved, "examples": {ref: [a[ref], b[ref]] for ref in moved[:6]}}


def row_facts(folder):
    run = read(folder / "run.json") or {}
    placement = read(folder / "placement.json") or {}
    blocks = placement.get("blocks") or []
    return {
        "exit": run.get("exit_code"), "seconds": run.get("seconds"), "total": run.get("connections_total"),
        "open": run.get("connections_open"), "blocks": len(blocks),
        "locked": sum(1 for block in blocks if block.get("locked")),
        "locked_by_run_json": (run.get("placement") or {}).get("locked"),
        "tries": {block.get("id"): block.get("tries") for block in blocks},
        "over_a_limit": (run.get("placement") or {}).get("over_a_limit"),
        "gate_ok": (run.get("gate") or {}).get("ok"), "gate_breaks": len((run.get("gate") or {}).get("breaks") or []),
        "switch_used": (run.get("improvements") or {}).get("used"), "switch_trying": (run.get("improvements") or {}).get("trying"),
        "blocks_stage_s": (run.get("times") or {}).get("blocks: place, route, lock"),
        "started": run.get("started"), "time_limit": (run.get("options") or {}).get("time_limit"),
    }


def main(argv):
    out = pathlib.Path(argv[argv.index("--json") + 1]) if "--json" in argv else None
    problems, result = [], {}

    print("1. THE FILES (sha256, first 12)")
    result["files"] = {}
    for name, (tree_hash, copy_hash) in FILES.items():
        tree_now, copy_now = sha12(ROOT / name), sha12(COPY / name)
        result["files"][name] = {"tree": [tree_hash, tree_now], "copy": [copy_hash, copy_now]}
        print(f"   {name:28s} the tree {tree_now} (the note: {tree_hash}) {'ok' if tree_now == tree_hash else 'DIFFERS'}; "
              f"the copy {copy_now} (the note: {copy_hash}) {'ok' if copy_now == copy_hash else 'DIFFERS'}")
        if tree_now != tree_hash:
            problems.append(f"the tree's {name} is {tree_now}, the note says {tree_hash}")
        if copy_now != copy_hash:
            problems.append(f"the copy's {name} is {copy_now}, the note says {copy_hash}")

    print("\n2. WHAT THE COPY CHANGES IN THEM")
    result["diff"] = {}
    for name in FILES:
        tree_lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
        copy_lines = (COPY / name).read_text(encoding="utf-8").splitlines()
        added = [line[1:] for line in difflib.unified_diff(tree_lines, copy_lines, lineterm="", n=0)
                 if line.startswith("+") and not line.startswith("+++")]
        removed = [line[1:] for line in difflib.unified_diff(tree_lines, copy_lines, lineterm="", n=0)
                   if line.startswith("-") and not line.startswith("---")]
        switch_lines = [line.strip() for line in added if "L-703" in line]
        result["diff"][name] = {"lines_added": len(added), "lines_removed": len(removed), "lines_that_name_the_switch": switch_lines}
        print(f"   {name:28s} + {len(added)} lines, - {len(removed)} lines; lines that name L-703: {len(switch_lines)}")
        for line in switch_lines[:6]:
            print(f"        {line[:150]}")
    if not any(entry["lines_that_name_the_switch"] for name, entry in result["diff"].items() if "tests" not in name):
        problems.append("no line of the engine's two files names the switch L-703")

    print("\n3. THE JOBS (tmp/builder-c/jobs/b507_*.json)")
    result["jobs"] = {}
    for path in sorted((BUILDER / "jobs").glob("b507_*.json")):
        job = read(path) or {}
        result["jobs"][path.stem] = {key: job.get(key) for key in ("started", "ended", "why", "exit_code", "seconds", "peak_mb",
                                                                    "limit_s", "max_mb", "in_a_job_of_its_own")}
        print(f"   {path.stem:34s} {str(job.get('started'))[11:19]}  exit {job.get('exit_code')}  {job.get('seconds')} s  held "
              f"{job.get('peak_mb')} MB of {job.get('max_mb')}  ({job.get('why')})")
        if job.get("max_mb") and job.get("peak_mb") and job["peak_mb"] > job["max_mb"]:
            problems.append(f"job {path.stem} held {job['peak_mb']} MB, above its limit")

    print("\n4. THE ROWS (run.json and placement.json of each run folder) AGAINST THE REPORT")
    result["rows"] = {}
    for (folder_name, board), said in REPORTED.items():
        folder = BUILDER / folder_name / board
        facts = row_facts(folder)
        job = result["jobs"].get(JOB_OF[(folder_name, board)], {})
        differences = []
        for key in ("exit", "open", "total", "locked", "blocks"):
            if key in said and facts.get(key) != said[key]:
                differences.append(f"{key}: the report {said[key]}, the folder {facts.get(key)}")
        if "seconds" in said and (facts.get("seconds") is None or abs(facts["seconds"] - said["seconds"]) > 1.0):
            differences.append(f"seconds: the report {said['seconds']}, run.json {facts.get('seconds')}")
        if "job_mb" in said and (job.get("peak_mb") is None or abs(job["peak_mb"] - said["job_mb"]) > 1.0):
            differences.append(f"memory: the report {said['job_mb']} MB, the job {job.get('peak_mb')}")
        # run.json improvements: `trying` = what PCBX_TRY switched on for this run; `used` = the switches the code MET
        # (asked about) on its way, on or off (INTERFACES 10.1) - the copy's code asks about L-703 in every run
        wanted_switch = [] if folder_name == "b507_off" else ["L-703"]
        if (facts.get("switch_trying") or []) != wanted_switch:
            differences.append(f"switched on: {facts.get('switch_trying')}, expected {wanted_switch}")
        if "L-703" not in (facts.get("switch_used") or []):
            differences.append(f"the run never met the switch L-703 (used: {facts.get('switch_used')})")
        result["rows"][f"{folder_name}/{board}"] = {"folder": facts, "report": said, "differences": differences}
        print(f"   {folder_name + '/' + board:38s} exit {facts['exit']}  open {facts['open']} of {facts['total']}  locked "
              f"{facts['locked']} of {facts['blocks']}  {facts['seconds']} s (blocks {facts['blocks_stage_s']} s)  switched on "
              f"{facts['switch_trying']}, met {facts['switch_used']}  gate ok {facts['gate_ok']}  over a limit "
              f"{facts['over_a_limit']}  -> "
              f"{'as the report says' if not differences else '; '.join(differences)}")
        problems += [f"{folder_name}/{board}: {text}" for text in differences]
        if facts.get("gate_ok") is not True:
            problems.append(f"{folder_name}/{board}: the gate's verdict is {facts.get('gate_ok')}")

    print("\n5. PART BY PART (position, rotation, side of every footprint of the result boards)")
    result["parts"] = {}
    pairs = [("public_devobordo: with the switch as it stands against without", BUILDER / "b507_on" / "public_devobordo",
              BUILDER / "b507_off" / "public_devobordo", True),
             ("public_devobordo: the first version against without", BUILDER / "b507_onA" / "public_devobordo",
              BUILDER / "b507_off" / "public_devobordo", False)]
    pairs += [(f"{board}: with the switch against the tree's run", BUILDER / "b507_on" / board, BUILDER / "all_b506" / board, True)
              for board in TIER1_COMPLETE]
    pairs.append(("public_rp2040_minimal: with the switch against the tree's run (no fair pair, the report says)",
                  BUILDER / "b507_on" / "public_rp2040_minimal", BUILDER / "all_b506" / "public_rp2040_minimal", False))
    for label, first, second, must_be_equal in pairs:
        first_board, second_board = board_in(first), board_in(second)
        if first_board is None or second_board is None:
            print(f"   {label}: a board is missing ({first_board}, {second_board})")
            result["parts"][label] = {"missing": True}
            if must_be_equal:
                problems.append(f"{label}: a result board is missing")
            continue
        compared = compare_parts(first_board, second_board)
        result["parts"][label] = compared
        same = not compared["at_another_place"] and not compared["only_first"] and not compared["only_second"]
        print(f"   {label}: {compared['parts'][0]} and {compared['parts'][1]} parts; at another place "
              f"{len(compared['at_another_place'])}{' ' + str(compared['at_another_place'][:12]) if compared['at_another_place'] else ''}")
        if must_be_equal and not same:
            problems.append(f"{label}: {len(compared['at_another_place'])} parts stand elsewhere")

    print("\n6. THE COUNTS OF THE CONCLUSION (public_devobordo without the switch)")
    folder = BUILDER / "b507_off" / "public_devobordo"
    with open(folder / "open_nets.csv", newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    with_u1 = sum(1 for row in rows if row.get("end_a", "").startswith("U1.") or row.get("end_b", "").startswith("U1."))
    boxed = sum(1 for row in rows if row.get("blocker_class") == "end_boxed_in")
    fan_out = ((read(folder / "placement.json") or {}).get("fan_out") or [{}])[0]
    result["conclusion"] = {"open_rows": len(rows), "with_a_pin_of_U1": with_u1, "end_boxed_in": boxed,
                            "pins_with_a_net": fan_out.get("pins_with_a_net"), "pins_without_a_way": len(fan_out.get("without") or [])}
    print(f"   open_nets.csv: {len(rows)} rows (the report: 35); a pin of U1 at an end: {with_u1} (the report: 28); class "
          f"end_boxed_in: {boxed} (the report: 20); placement.json fan_out of U1: {fan_out.get('pins_with_a_net')} pins with a net, "
          f"{len(fan_out.get('without') or [])} without a way out (the report: 13 of 57)")
    for name, found, said in (("open rows", len(rows), 35), ("rows with a pin of U1", with_u1, 28), ("rows end_boxed_in", boxed, 20),
                              ("pins of U1 with a net", fan_out.get("pins_with_a_net"), 57),
                              ("pins of U1 without a way out", len(fan_out.get("without") or []), 13)):
        if found != said:
            problems.append(f"the conclusion's count '{name}': the report {said}, the files {found}")

    print("\n" + ("NOTHING DIFFERS FROM THE REPORT" if not problems else "DIFFERENCES: " + " | ".join(problems)))
    result["problems"] = problems
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"written: {out}")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
