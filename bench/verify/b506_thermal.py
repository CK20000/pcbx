"""B-506 verified by CHECKER-B's own measurement: the placement model's prediction of starved thermal reliefs.

    python bench/verify/b506_thermal.py humans [--boards a,b,...]   the model against KiCad's fill, the human layouts
    python bench/verify/b506_thermal.py placed --result BOARD [--board esc_rev1]
    python bench/verify/b506_thermal.py report

The accept text (N-026): a place is refused (legal kind 'thermal') when a pad that a pour of its own net joins by a
thermal relief would keep fewer spokes than the project's minimum - KiCad's own rule, predicted without a fill.
MEASURED against KiCad's fill: (1) every pad KiCad calls starved is predicted (a border case is 'uncertain' and
refused); (2) on the designers' own layouts the model refuses no position that KiCad does not name - count the false
alarms; (3) esc_rev1.place: `starved_thermal` no longer above the input by the placement; (4) the tier 1 place rows
no worse than before.

HOW IT IS MEASURED HERE - not with the BUILDER's tests and not with pcbx's fill:
  humans   for every place row's board: its frozen ROUTE input (the human placement, every track and via removed) is
           copied with its project; KiCad itself fills the zones (its own Python: pcbnew.ZONE_FILLER, the project
           beside the board) and runs its DRC (kicad-cli), and the pads it names in `starved_thermal` (as errors)
           are the truth. The model is opened on the same copy (pcbx.place.model.Model.open) and asked for its survey
           (model.thermal.survey(): per pad with a thermal relief the spokes it is sure of, the unsure ones, and
           `may_starve`). MISS = a pad KiCad names that the model does not say may starve (the accept allows none);
           FALSE ALARM = a pad the model says may starve that KiCad does not name (counted). A board where the model
           judges nothing (model.thermal is None: the project does not count the type as an error, or asks for
           fewer than two spokes, or has no such zone) is listed with KiCad's own count.
  placed   KiCad's count of `starved_thermal` on a result board of `pcbx all` (under the input's own project and
           rules, KiCad's own fill) against the count on the place input, pad by pad.
One process; KiCad's children run one after the other. Start it through tools/job.py.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
DATA = ROOT / "results" / "verify_data" / "B-506"
WORK = ROOT / "tmp" / "checker-b" / "verify_b506"
TYPE = "starved_thermal"


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S") + "+05:30"


def rows() -> List[dict]:
    return json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]


def copy_project(source_board: Path, folder: Path) -> Path:
    if folder.exists():
        shutil.rmtree(folder)
    shutil.copytree(source_board.parent, folder)
    return folder / source_board.name


# KiCad's own Python fills every zone of the board file (the project beside it gives the rules: KiCad pairs board and
# project by name) and saves it; KiCad 9.0.6's command line has no fill of its own before the DRC.
_FILL = r'''
import sys, json, pcbnew
board = pcbnew.LoadBoard(sys.argv[1])
zones = list(board.Zones())
filler = pcbnew.ZONE_FILLER(board)
filler.Fill(board.Zones())
pcbnew.SaveBoard(sys.argv[1], board)
print("RESULT " + json.dumps({"zones": len(zones), "filled": sum(1 for zone in board.Zones() if zone.IsFilled())}))
'''


def kicad_starved(board_path: Path) -> dict:
    """KiCad fills the zones of the board and runs its DRC -> the pads of `starved_thermal`, as KiCad names them."""
    from pcbx import kicad
    output = kicad.run_python(_FILL, [str(board_path)], timeout=1800.0)
    line = next((text for text in output.splitlines() if text.startswith("RESULT ")), None)
    filled = json.loads(line[7:]) if line else {"error": output[-300:]}
    cli = Path(kicad.find().cli)
    report = board_path.with_suffix(".drc.json")
    done = subprocess.run([str(cli), "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm",
                           "--output", str(report), str(board_path)], capture_output=True, text=True, timeout=1800)
    data = read_json(report) or {}
    pads, texts, severities = set(), [], set()
    for entry in data.get("violations") or []:
        if entry.get("type") != TYPE:
            continue
        severities.add(str(entry.get("severity", "")).lower())
        if str(entry.get("severity", "")).lower() != "error":
            continue
        texts.append(str(entry.get("description", "")))
        for item in entry.get("items") or []:
            text = str(item.get("description", ""))
            if text.startswith("Pad ") and " of " in text:
                pads.add(f"{text.split(' of ')[1].split(' on ')[0].strip()}.{text.split()[1]}")
    return {"pads": sorted(pads), "findings": sum(1 for entry in data.get("violations") or [] if entry.get("type") == TYPE),
            "severities": sorted(severities), "exit": done.returncode, "report": bool(data), "fill": filled,
            "all_errors": sum(1 for entry in data.get("violations") or [] if str(entry.get("severity", "")).lower() == "error")}


def command_humans(boards: List[str]) -> int:
    from pcbx.place.model import Model
    from pcbx.project import Project
    wanted = [row for row in rows() if row["stage"] == "place" and (not boards or row["board"] in boards)]
    by_board = {row["board"]: row for row in rows() if row["stage"] == "route"}
    results, misses_total = {}, 0
    for place_row in wanted:
        board = place_row["board"]
        source = ROOT / by_board[board]["input"]              # the human placement without tracks and vias
        started = time.time()
        target = copy_project(source, WORK / "humans" / board)
        truth = kicad_starved(target)
        entry = {"input": str(source.relative_to(ROOT)), "kicad": truth}
        try:
            model = Model.open(Project.open(str(target)))
            thermal = model.thermal
        except Exception as error:                            # a board the model cannot open is a finding, not a crash
            thermal, entry["error"] = None, f"{type(error).__name__}: {str(error)[:200]}"
        if thermal is None:
            entry.update({"judged": False, "pads": 0, "misses": sorted(truth["pads"]) if "error" in entry else [],
                          "not_judged_but_named_by_kicad": sorted(truth["pads"])})
        else:
            survey = thermal.survey()
            names = {}
            for pad in survey:
                key = str(pad["pad"]) if "." in str(pad["pad"]) else f"{pad['ref']}.{pad['pad']}"
                slot = names.setdefault(key, {"may_starve": False, "tied": False, "layers": []})
                slot["may_starve"] = slot["may_starve"] or bool(pad["may_starve"])
                slot["tied"] = slot["tied"] or bool(pad["tied"])
                slot["layers"].append({"layer": pad["layer"], "sure": pad["sure"], "unsure": pad["unsure"],
                                       "may_starve": bool(pad["may_starve"]), "tied": bool(pad["tied"])})
            named = set(truth["pads"])
            predicted = {name for name, slot in names.items() if slot["may_starve"]}
            misses = sorted(named - predicted)
            entry.update({
                "judged": True, "minimum": thermal.minimum, "pads": len(names), "entries": len(survey),
                "tied": sorted(name for name, slot in names.items() if slot["tied"]),
                "predicted_may_starve": len(predicted), "named_and_predicted": sorted(named & predicted),
                "misses": misses, "misses_detail": {name: names.get(name, "the model has no thermal relief for this pad")
                                                    for name in misses},
                "false_alarms": sorted(predicted - named),
            })
        entry["seconds"] = round(time.time() - started, 1)
        results[board] = entry
        misses_total += len(entry.get("misses") or [])
        print(f"  {board:24s} KiCad starves {len(truth['pads'])} pad(s) (severities {truth['severities']}); the model: "
              + (f"{entry['pads']} pads with a thermal relief, {entry['predicted_may_starve']} may starve, misses "
                 f"{entry['misses']}, false alarms {len(entry['false_alarms'])}, tied {len(entry['tied'])}"
                 if entry.get("judged") else f"judges nothing ({entry.get('error', 'model.thermal is None')})")
              + f"  {entry['seconds']} s", flush=True)
        write_json(DATA / "humans.json", {"time": now(), "boards": results})
    judged = [entry for entry in results.values() if entry.get("judged")]
    named = sum(len(entry["kicad"]["pads"]) for entry in judged)
    print(f"humans: {len(results)} boards, the model judges {len(judged)}; on them {sum(entry['pads'] for entry in judged)} pads "
          f"with a thermal relief, KiCad starves {named}, the model says 'may starve' for "
          f"{sum(len(entry['named_and_predicted']) for entry in judged)} of them; MISSES {misses_total}; false alarms "
          f"{sum(len(entry['false_alarms']) for entry in judged)} -> {(DATA / 'humans.json').relative_to(ROOT).as_posix()}")
    shutil.rmtree(WORK / "humans", ignore_errors=True)
    return 0 if misses_total == 0 else 1


def command_placed(board: str, result: Path) -> int:
    place_row = next(row for row in rows() if row["board"] == board and row["stage"] == "place")
    source = ROOT / place_row["input"]
    work = WORK / "placed" / board
    before = kicad_starved(copy_project(source, work / "input"))
    target = copy_project(source, work / "result")
    shutil.copyfile(result, target)                           # the result under the input's own project and rules
    after = kicad_starved(target)
    data = {"board": board, "time": now(), "result": str(result), "input": before, "result_board": after,
            "added": sorted(set(after["pads"]) - set(before["pads"])), "gone": sorted(set(before["pads"]) - set(after["pads"]))}
    write_json(DATA / f"placed_{board}.json", data)
    print(f"{board}: KiCad starves {len(before['pads'])} pad(s) on the place input ({before['pads']}) and {len(after['pads'])} on "
          f"the result ({after['pads']}); added {data['added']}; gone {data['gone']}")
    shutil.rmtree(work, ignore_errors=True)
    return 0 if len(after["pads"]) <= len(before["pads"]) else 1


def command_report() -> int:
    humans = read_json(DATA / "humans.json") or {}
    for board, entry in (humans.get("boards") or {}).items():
        print(f"  {board}: KiCad {len(entry['kicad']['pads'])}, judged {entry.get('judged')}, misses {entry.get('misses')}, "
              f"false alarms {len(entry.get('false_alarms') or [])}")
    for path in sorted(DATA.glob("placed_*.json")):
        data = read_json(path) or {}
        print(f"  {path.name}: input {len(data['input']['pads'])}, result {len(data['result_board']['pads'])}, added {data['added']}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("humans", "placed", "report"))
    parser.add_argument("--boards")
    parser.add_argument("--board")
    parser.add_argument("--result")
    arguments = parser.parse_args(argv)
    if arguments.command == "humans":
        return command_humans([name.strip() for name in (arguments.boards or "").split(",") if name.strip()])
    if arguments.command == "placed":
        if not arguments.result:
            parser.error("placed needs --result BOARD")
        return command_placed(arguments.board or "esc_rev1", Path(arguments.result))
    return command_report()


if __name__ == "__main__":
    sys.exit(main())
