"""
pcbx.area.runfolder - the run folder of a v2 command that writes a board, and KiCad's word on that board
(used by `pcbx area place`, `pcbx area prove`, `pcbx nudge`).

    out = run_folder(project, args.out, "area_place_power", "area_power.place.json")
    asked = drc_compare(out, "area_power", input_board, written_board)

`run_folder`: the folder a command writes into - `out` when it is given, else <project folder>/pcbx_out/<name>/.
NEVER the project folder (HR-OUT-01: the input is never written). An existing folder is taken when it is empty or
holds an earlier run of pcbx (its marker `.pcbx_run`): the scratch of that run is removed and the files its `record`
lists (`files` of the JSON the command wrote there) - nothing else. The marker is written: pcbx never takes a run
folder for the context of a project (pcbx.kicad.copy_project_context), and pcbx.rules.emit writes its rules only
below one.

`drc_compare`: KiCad's own DRC, the judge's way (pcbx.checker.drc: on copies, after KiCad's fill), of the input and
of the board that was written - that board under the project of the INPUT, as the benchmark judges a result - and
the errors compared PER TYPE (pcbx.checker.regress.compare_errors: HR-OUT-03, pcbx adds no DRC error). KiCad's two
reports are kept in the run folder as <name>.drc_before.json / <name>.drc_after.json.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Optional

from .. import kicad
from .model import AreaError

SCRATCH = ("work", "drc")         # what a run leaves behind besides the files it lists: removed before the next run


def run_folder(project, out: Optional[str], name: str, record: str) -> Path:
    """The run folder of a command (see the module text). AreaError where the folder cannot be the run folder."""
    home = Path(project.dir).resolve()
    path = Path(out).resolve() if out else home / kicad.RUN_FOLDER_NAME / name
    if path == home:
        raise AreaError("--out may not be the project folder itself: the board that is written would overwrite the input "
                        "(HR-OUT-01)")
    if path.is_file():
        raise AreaError(f"--out is a file, not a folder: {path}")
    if path.is_dir():
        entries = sorted(entry.name for entry in path.iterdir())
        if entries and kicad.RUN_MARKER not in entries:
            raise AreaError(f"--out folder is not empty and holds no earlier pcbx run: {path}")
        try:
            listed = json.loads((path / record).read_text(encoding="utf-8")).get("files") or []
        except (OSError, ValueError, AttributeError):
            listed = []
        for old in [str(entry) for entry in listed] + [record]:
            target = (path / old).resolve()
            if path in target.parents and target.is_file():
                target.unlink()
        for scratch in SCRATCH:
            shutil.rmtree(path / scratch, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)
    (path / kicad.RUN_MARKER).write_text("a run folder of pcbx: results and scratch, not project context\n", encoding="utf-8")
    return path


def exits_dangling(report: dict, board, pins) -> list:
    """D-039 (1): the dangling track ends of a DRC report that are EXITS OF THIS AREA. An exit is a track end that
    stands on the area's edge and waits there for the board-level job - open by design. KiCad calls it
    `track_dangling`; most projects count that as a warning, some (esc_rev1, foc_g431) as an error - there every
    proven area would add one DRC error per exit. Such an end is NAMED and not counted where
      * KiCad names the track in a `track_dangling` of severity error that is not excluded,
      * one end of the track lies on an exit of the proof that the router REACHED (`pins`: the proof's own, each
        with net, layer, at, ok) - of the track's net, on the track's layer, at the exit's place to the digit it is
        written with (pcbx.area.pins.PLACE_MM), and
      * that end is FREE: no other track of the net ends there, no via and no pad of the net stands on it.
    Every other dangling end counts as the error it is, and a board after the board-level job has no exits left:
    `pcbx area join` hands in no pins. -> [{"net", "at", "layer", "track"}] (the judge's own reading of the same:
    bench/features/measures.py, exits_dangling)."""
    import math
    from .pins import PLACE_MM
    reached = [pin for pin in pins or [] if pin.get("ok")]
    if not reached:
        return []
    tracks = {track.uuid: track for track in board.tracks}

    def free(track, end) -> bool:
        for other in board.tracks:
            if other is not track and other.net == track.net and other.layer == track.layer and min(
                    math.hypot(other.start[0] - end[0], other.start[1] - end[1]),
                    math.hypot(other.end[0] - end[0], other.end[1] - end[1])) <= PLACE_MM:
                return False
        if any(via.net == track.net and math.hypot(via.x - end[0], via.y - end[1]) <= via.size / 2.0 for via in board.vias):
            return False
        from shapely.geometry import Point
        here = Point(end)
        for pad in board.net_pads().get(track.net, []):
            if track.layer in (pad.copper_layers or ()):
                shape = pad.polygon(track.layer)
                if shape is not None and not shape.is_empty and shape.distance(here) <= PLACE_MM:
                    return False
        return True

    found = []
    for entry in report.get("violations") or []:
        if entry.get("type") != "track_dangling" or entry.get("severity") != "error" or entry.get("excluded"):
            continue
        track = next((tracks[item.get("uuid")] for item in entry.get("items") or [] if item.get("uuid") in tracks), None)
        if track is None:
            continue
        for end in (track.start, track.end):
            pin = next((pin for pin in reached if pin["net"] == track.net and pin["layer"] == track.layer
                        and math.hypot(end[0] - pin["at"][0], end[1] - pin["at"][1]) <= PLACE_MM), None)
            if pin is not None and free(track, end):
                found.append({"net": track.net, "at": [pin["at"][0], pin["at"][1]], "layer": track.layer, "track": track.uuid})
                break
    return found


def drc_compare(out: Path, name: str, before_board: Path, after_board: Path, exits=None,
                again: Optional[dict] = None) -> dict:
    """KiCad's DRC of the input and of the board that was written, compared per type (see the module text).
    `exits` (an area's PROOF alone, D-039): the proof's pins - a dangling track end that is an exit of this area is
    named in `exits_dangling` and is no added error (`exits_dangling` above); without `exits` every dangling end
    counts.
    `again` (task A-113): a dict the caller keeps for a SECOND question about the same input under the same `name` -
    `area place` asks once more about a board whose starved thermal reliefs were mended. The first call puts KiCad's
    reading of the input there (`again["before"]`); a call that finds it does not ask KiCad about the input again -
    the input is never written (HR-OUT-01) and its report stands in the run folder. Where the caller names a path
    as `again["filled"]`, every call copies the board KiCad FILLED for the result there (the judge's scratch is
    removed before this function returns, and a mend reads that fill).
    -> {"asked": True, "ok", "courtyards_overlap": [before, after], "errors": [before, after] (KiCad's own totals,
        the exits among them), "added", "removed", "undecided", "unconnected": [before, after], "kicad_version",
        "reports": [the two file names]; with `exits`: "exits_dangling": [{"net", "at", "layer", "track"}]}."""
    from ..checker import drc as judge_drc, regress
    scratch = Path(out) / "drc"
    found, reports = {}, []
    for when, board, context in (("before", before_board, None), ("after", after_board, before_board)):
        report = f"{name}.drc_{when}.json"
        reports.append(report)
        if when == "before" and again is not None and again.get("before") is not None and (Path(out) / report).is_file():
            found[when] = again["before"]                    # the input was asked before: its reading and its report stand
            continue
        found[when] = judge_drc.run(board, parity=False, refill=True, work_dir=scratch / when, context_of=context)
        shutil.copyfile(found[when]["report"], Path(out) / report)
    if again is not None:
        again["before"] = found["before"]
        if again.get("filled"):
            Path(again["filled"]).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(found["after"]["filled_board"], again["filled"])
    shutil.rmtree(scratch, ignore_errors=True)
    compared = regress.compare_errors(found["before"], found["after"])
    added = {kind: list(counts) for kind, counts in compared["added"].items()}
    apart = None
    if exits is not None:
        from ..board import Board
        said = json.loads((Path(out) / reports[1]).read_text(encoding="utf-8"))
        apart = exits_dangling(said, Board.load(after_board), exits)
        if apart and "track_dangling" in added:              # the exits are no error the area added
            before, after = added["track_dangling"]
            if after - len(apart) > before:
                added["track_dangling"] = [before, after - len(apart)]
            else:
                del added["track_dangling"]
    overlap = "courtyards_overlap"
    result = {"asked": True, "ok": not added,
              "courtyards_overlap": [found["before"]["errors_by_type"].get(overlap, 0),
                                     found["after"]["errors_by_type"].get(overlap, 0)],
              "errors": [compared["total_before"], compared["total_after"]],
              "added": added, "removed": compared["removed"], "undecided": compared["undecided"],
              "unconnected": [found["before"]["unconnected"], found["after"]["unconnected"]],
              "kicad_version": found["after"]["kicad_version"], "reports": reports}
    if apart is not None:
        result["exits_dangling"] = apart
    return result


__all__ = ["drc_compare", "exits_dangling", "run_folder"]
