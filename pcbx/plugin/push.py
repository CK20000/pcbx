"""
pcbx.plugin.push - put the tracks and vias of a finished `pcbx route` run into the board that is OPEN in KiCad,
through KiCad's IPC API (task B-601; swarm/INTERFACES.md 8; hard rule HR-TOOL-03, CASE-021).

    .venv\\Scripts\\python.exe -m pcbx.plugin.push <run folder> [--dry-run]

    wanted = plan(run_folder)                 what would be pushed, read from the run folder alone (no KiCad)
    done = push(run_folder, kicad=None)       -> {"tracks": n, "vias": m, "message": "..."}; one undo step in KiCad
    push(run_folder, dry_run=True)            the checks of the run folder only - KiCad is not asked

It runs in the Python of ES (kipy = the package kicad-python), as a process of its own that the plugin's button
starts - the result of a run stays the COPY in the run folder; the push only saves the user opening that copy.

WHAT IS PUSHED: the tracks and through vias that the result board has and the run's input has not - found by
comparing the two files, checked against `new_items` of run.json. Each is created as a new item (KiCad gives it an
id of its own), all in ONE commit: one Undo takes the whole push back.

WHAT IS NEVER DONE (HR-TOOL-03: "Footprint moves, locks and property changes are written to the saved file and
reloaded. Through the live IPC API only tracks and vias are added or removed." CASE-021: on KiCad 9.0.6 an
update_items on 205 footprints moved them into one group and dropped properties): no footprint, pad, zone, text or
board setting is read for writing or written; nothing is updated in place; nothing is saved. Of KiCad's board API
this module calls: get_board, name, get_project, get_nets, get_tracks, get_vias, begin_commit, create_items,
push_commit, drop_commit - a test reads the sources of pcbx/plugin and fails on any other.

THE PUSH IS REFUSED (exit code 2, with the reason) when it could put copper on a board it was not made for:
  * the run moved parts (`pcbx place` / `pcbx all`), added or changed zones, took copper of the input off, or
    laid a blind / buried via: open the result board instead;
  * the board file was saved again since the run (its SHA-256 is not the run's input any more);
  * the board open in KiCad is another file, or does not hold exactly the tracks and vias of the saved file (unsaved
    changes: KiCad does not tell a client whether a board is modified, the copper is counted instead);
  * a net of the new copper does not exist in the open board.
After a push the zones of the open board are NOT refilled here (a refill changes zones): press B in KiCad.

A KiCad THAT ANSWERS BUT REFUSES (task B-602): KiCad takes no API call while a tool other than the selection tool is
active, while a zone fill runs or while a box is open - it answers 'busy' (and 'not ready' while it starts). The
FIRST request - the open board; the client library dials inside it - is asked through `_open_board`, every call
after it through `_ask`: a refusal ends the push with ONE sentence and exit code 5, an open commit is dropped first
(the sentence says so when KiCad refuses the drop too); nothing is tried a second time - the user pushes again.

Exit codes: 0 pushed (or, with --dry-run, would be), 2 refused, 3 KiCad's API cannot be reached (KiCad is not
running, or Preferences > Plugins > "Enable KiCad API" is off - it is off in a fresh KiCad -, or kicad-python is not
installed in ES) or KiCad stopped answering during the push, 4 a bug, 5 KiCad was reached and answered but refuses
the call now (busy): nothing was created.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional


class PushRefused(Exception):
    """The push is not made; the text says why and what to do instead."""


class NoKiCad(Exception):
    """KiCad's IPC API cannot be reached."""


class KiCadLost(NoKiCad):
    """KiCad was reached and then stopped answering (exit code 3 as well); the text is a whole sentence."""


class KiCadBusy(Exception):
    """KiCad was reached and answered, but refuses the call now - busy with a tool, a zone fill or an open box."""


BUSY_EXIT = 5
BUSY_STATES = ("AS_BUSY", "AS_NOT_READY")


def _kind_of(error: BaseException) -> str:
    """What an exception of a call to KiCad is: 'refused' - KiCad answered with an error (the client library's ApiError);
    'lost' - no answer came (its ConnectionError, or the built-in one, or a timeout); '' - anything else. Told by the class
    NAMES: the client library is imported only where KiCad is asked, and its classes moved between its versions."""
    names = {base.__name__ for base in type(error).__mro__}
    if "ApiError" in names:
        return "refused"
    if "ConnectionError" in names or isinstance(error, (ConnectionError, TimeoutError)):
        return "lost"
    return ""


def _status_of(error: BaseException) -> str:
    """The name of the status KiCad answered with ('AS_BUSY', ...), '' when it cannot be told."""
    code = getattr(error, "code", None)
    if code is None:
        return ""
    try:
        from kipy.proto.common import ApiStatusCode
        return str(ApiStatusCode.Name(code))
    except Exception:
        return ""


def _words_of(error: BaseException) -> str:
    """KiCad's own words of a refusal, on one line."""
    said = getattr(error, "raw_message", "") or str(error)
    return " ".join(str(said).split())[:200] or type(error).__name__


def _drop(board, commit) -> str:
    """Drop an open commit. -> '' when KiCad took the drop, else why it did not (nothing more can be done from here)."""
    try:
        board.drop_commit(commit)
        return ""
    except Exception as error:
        return f"{type(error).__name__}: {_words_of(error)}"


def _ask(board, what: str, call, commit=None, closing: bool = False):
    """ONE call of KiCad's API after the connect (B-602). `what` names it for the user; `commit` is the commit that is open
    while it is made; `closing` marks the call that closes the commit. A refusal -> KiCadBusy and a lost connection ->
    KiCadLost, each a whole sentence that says what to do; an open commit is dropped first, so that nothing of the run
    stays in the board. Anything else is passed on as it is (a bug stays visible), the open commit dropped as well."""
    try:
        return call()
    except Exception as error:
        kind = _kind_of(error)
        if kind == "lost" and closing:           # no answer to the commit itself: KiCad may have taken it or not
            raise KiCadLost(f"KiCad stopped answering while it took the commit ({_words_of(error)}) - LOOK AT THE BOARD: if "
                            f"the new tracks and vias are there, one Undo in KiCad takes them back; if not, nothing was "
                            f"created and you can push again")
        left = "nothing was created in the board"
        if commit is not None:
            failed = _drop(board, commit)
            left = ("the open commit was dropped, nothing was created in the board" if not failed else
                    f"KiCad did not take the drop of the open commit either ({failed}) - look at the board before you save it: "
                    f"one Undo in KiCad takes back what a push created")
        if kind == "refused":
            status = _status_of(error)
            lead = ("KiCad is busy - end the tool or close the box, then press the button again"
                    if status in BUSY_STATES or not status or "busy" in _words_of(error).lower() else
                    "KiCad refuses the call - press the button again; if it says the same, open the result board of the run "
                    "folder instead")
            raise KiCadBusy(f"{lead} (KiCad said at {what}: '{_words_of(error)}'; {left})")
        if kind == "lost":
            raise KiCadLost(f"not pushed: KiCad stopped answering at {what} ({_words_of(error)}; {left}) - is KiCad still "
                            f"running with the board open? Push again when it answers")
        raise


def _open_board(kicad):
    """The FIRST request: the board that is open in KiCad - the client library dials inside it (B-602). A KiCad that
    answers this very request 'busy' or 'not ready' WAS reached: KiCadBusy, the same sentence and exit code 5 as at
    every later call. Every other failure is passed on as it is and stays the caller's exit code 3: no KiCad, its API
    switched off, no board open."""
    try:
        return kicad.get_board()
    except Exception as error:
        if _kind_of(error) == "refused" and (_status_of(error) in BUSY_STATES or "busy" in _words_of(error).lower()):
            raise KiCadBusy(f"KiCad is busy - end the tool or close the box, then press the button again (KiCad said at "
                            f"the open board: '{_words_of(error)}'; nothing was created in the board)")
        raise


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _nm(value_mm: float) -> int:
    """Millimetres of the board file -> KiCad's nanometres, ROUNDED - as KiCad itself reads a file. The client library's
    from_mm() cuts instead (int(mm * 1e6)): 133.45 mm became 133449999 nm, a track end 1 nm beside its via (B-602;
    measured by CHECKER-B on a route run of synth_led_6layer, 2026-12-04)."""
    return int(round(float(value_mm) * 1_000_000))


def _input_board(run: dict, run_folder: Path) -> Path:
    """The board file the run was made from. run.json names it as pcbx.run.rel_path writes it: relative to ES when it
    lies inside ES, else relative to the run folder, else (another drive) absolute. A run folder that was made by an
    engine in another folder is found as well: the name is tried from every folder above the run folder."""
    named = Path(str(run.get("input") or "no input board named in run.json"))
    if named.is_absolute():
        return named
    home = Path(__file__).resolve().parents[2]
    above = list(Path(run_folder).resolve().parents)
    for folder in [home, Path(run_folder).resolve(), Path.cwd()] + above:
        if (folder / named).is_file():
            return (folder / named).resolve()
    return home / named


def plan(run_folder) -> dict:
    """What a push of this run would create - from run.json, the run's input board and its result board.
    -> {"input": Path, "input_sha256", "result": Path, "tracks": [{net, layer, start, end, width, locked, uuid}],
        "vias": [{net, at, size, drill, locked, uuid}]}. Raises PushRefused."""
    from ..board import Board
    run_folder = Path(run_folder)
    record = run_folder / "run.json"
    if not record.is_file():
        raise PushRefused(f"{run_folder} is no finished run folder of pcbx (no run.json)")
    run = json.loads(record.read_text(encoding="utf-8"))
    if run.get("exit_code") not in (0, 1) or not run.get("result"):
        raise PushRefused(f"this run has no result board (exit code {run.get('exit_code')}): nothing to push")
    if run.get("moved_parts"):
        raise PushRefused(f"the run moved {len(run['moved_parts'])} parts: footprints are never changed through KiCad's live "
                          f"API (HR-TOOL-03) - open the result board of the run folder instead")
    source, result = _input_board(run, run_folder), run_folder / str(run["result"])
    if not source.is_file() or not result.is_file():
        raise PushRefused(f"the input board ({source}) or the result board ({result}) is not there any more")
    before, after = Board.load(source), Board.load(result)
    moved = [fp.ref for fp in after.footprints
             if any(other.ref == fp.ref and other.pose != fp.pose for other in before.fps(fp.ref))]
    if moved or len(after.footprints) != len(before.footprints):
        raise PushRefused(f"the result board has parts where the input does not ({', '.join(moved[:6]) or 'another number of parts'}): "
                          f"open the result board instead (HR-TOOL-03)")
    old = {item.uuid for item in list(before.tracks) + list(before.vias)}
    new = {item.uuid for item in list(after.tracks) + list(after.vias)}
    gone = old - new
    if gone:
        raise PushRefused(f"the run took {len(gone)} tracks or vias of the input off: open the result board instead")
    if {zone.uuid for zone in after.zones} != {zone.uuid for zone in before.zones}:
        raise PushRefused("the run added or took off zones: zones are not pushed - open the result board instead")
    outer = {after.copper_layers[0], after.copper_layers[-1]}
    tracks, vias = [], []
    for track in after.tracks:
        if track.uuid in old:
            continue
        if getattr(track, "kind", "segment") == "arc":
            raise PushRefused("the run laid an arc track: arcs are not pushed - open the result board instead")
        tracks.append({"net": track.net, "layer": track.layer, "start": [float(track.start[0]), float(track.start[1])],
                       "end": [float(track.end[0]), float(track.end[1])], "width": float(track.width),
                       "locked": bool(track.locked), "uuid": track.uuid})
    for via in after.vias:
        if via.uuid in old:
            continue
        if via.layer_pair and set(via.layer_pair) != outer:
            raise PushRefused(f"the run laid a blind or buried via ({'-'.join(via.layer_pair)}): only through vias are pushed - "
                              f"open the result board instead")
        vias.append({"net": via.net, "at": [float(via.x), float(via.y)], "size": float(via.size), "drill": float(via.drill),
                     "locked": bool(via.locked), "uuid": via.uuid})
    declared = run.get("new_items") or {}
    named = set(declared.get("tracks") or []) | set(declared.get("vias") or [])
    found = {item["uuid"] for item in tracks + vias}
    if named and named != found:
        raise PushRefused(f"run.json names {len(named)} new tracks and vias, the result board has {len(found)} that the input "
                          f"has not: the run folder is not consistent - open the result board instead")
    return {"input": source, "input_sha256": str(run.get("input_sha256") or ""), "result": result, "command": run.get("command"),
            "tracks": tracks, "vias": vias, "old_copper": len(old)}


def _same_file(name: str, folder: Optional[str], source: Path) -> bool:
    if os.path.normcase(name) != os.path.normcase(source.name):
        return False
    if not folder:
        return True
    return os.path.normcase(os.path.abspath(folder)) == os.path.normcase(str(source.parent.resolve()))


def push(run_folder, kicad=None, dry_run: bool = False) -> dict:
    """Create the new tracks and vias of the run in the board that is open in KiCad, in one commit.
    `kicad`: a kipy.KiCad (default: connect to the running KiCad). Raises PushRefused / NoKiCad / KiCadBusy (KiCad
    answered and refuses a call now: nothing was created) / KiCadLost (it stopped answering after the connect)."""
    wanted = plan(run_folder)
    source = wanted["input"]
    if wanted["input_sha256"] and _sha256(source) != wanted["input_sha256"]:
        raise PushRefused(f"{source.name} was saved again since the run: its copper belongs to the file as it was then - "
                          f"run pcbx again on the board as it is now")
    if not wanted["tracks"] and not wanted["vias"]:
        return {"tracks": 0, "vias": 0, "message": "the run laid no track and no via: nothing to push"}
    message = f"pcbx {wanted['command'] or 'route'}: {len(wanted['tracks'])} tracks, {len(wanted['vias'])} vias"
    if dry_run:                                               # the run folder alone: KiCad is not asked
        return {"tracks": len(wanted["tracks"]), "vias": len(wanted["vias"]),
                "message": message + " would be created (dry run: KiCad was not asked, nothing was created)"}
    try:
        from kipy.board_types import BoardLayer, Net, Track, Via, ViaType
        from kipy.geometry import Vector2
    except ImportError as error:
        raise NoKiCad(f"kicad-python (kipy) is not installed in the Python of ES: {error}")
    if kicad is None:
        try:
            from kipy import KiCad
            kicad = KiCad(timeout_ms=5000)
            board = _open_board(kicad)
        except KiCadBusy:                                     # reached, and busy at the first request already
            raise
        except Exception as error:
            raise NoKiCad(f"KiCad's API cannot be reached ({type(error).__name__}: {str(error)[:160]}) - is KiCad running with "
                          f"the board open, and is Preferences > Plugins > 'Enable KiCad API' on?")
    else:
        board = _open_board(kicad)
    # from here on KiCad has answered once: every further call goes through _ask (B-602)
    folder = None
    try:
        folder = getattr(_ask(board, "the project of the open board", board.get_project), "path", None)
    except (KiCadBusy, NoKiCad):
        raise
    except Exception:
        folder = None
    name = str(_ask(board, "the name of the open board", lambda: board.name))
    if not _same_file(name, folder, source):
        raise PushRefused(f"the board open in KiCad is {name}, the run was made from {source}: open that board")
    live = (len(list(_ask(board, "the tracks of the open board", board.get_tracks)))
            + len(list(_ask(board, "the vias of the open board", board.get_vias))))
    if live != wanted["old_copper"]:
        raise PushRefused(f"the open board holds {live} tracks and vias, the saved file the run was made from {wanted['old_copper']}: "
                          f"the board has changes that are not in the file - save it and run pcbx again")
    nets = {net.name: net for net in _ask(board, "the nets of the open board", board.get_nets)}
    missing = sorted({item["net"] for item in wanted["tracks"] + wanted["vias"]} - set(nets))
    if missing:
        raise PushRefused(f"the open board has no net {missing[0]!r} ({len(missing)} nets of the new copper are not there)")
    items = []
    for entry in wanted["tracks"]:
        track = Track()
        track.start = Vector2.from_xy(_nm(entry["start"][0]), _nm(entry["start"][1]))
        track.end = Vector2.from_xy(_nm(entry["end"][0]), _nm(entry["end"][1]))
        track.width = _nm(entry["width"])
        track.layer = BoardLayer.Value("BL_" + entry["layer"].replace(".", "_"))
        track.net = nets[entry["net"]]
        track.locked = entry["locked"]
        items.append(track)
    for entry in wanted["vias"]:
        via = Via()
        via.position = Vector2.from_xy(_nm(entry["at"][0]), _nm(entry["at"][1]))
        via.type = ViaType.VT_THROUGH
        via.diameter = _nm(entry["size"])
        via.drill_diameter = _nm(entry["drill"])
        via.net = nets[entry["net"]]
        via.locked = entry["locked"]
        items.append(via)
    commit = _ask(board, "the start of the commit", board.begin_commit)
    created = _ask(board, "the creation of the tracks and vias", lambda: board.create_items(items), commit=commit)
    _ask(board, "the commit", lambda: board.push_commit(commit, message), commit=commit, closing=True)
    return {"tracks": len(wanted["tracks"]), "vias": len(wanted["vias"]), "created": len(created or []),
            "message": message + " - one Undo in KiCad takes them back; press B to refill the zones"}


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry-run" in arguments
    folders = [word for word in arguments if not word.startswith("--")]
    if len(folders) != 1:
        print("usage: python -m pcbx.plugin.push <run folder of a pcbx route run> [--dry-run]")
        return 2
    try:
        done = push(folders[0], dry_run=dry)
    except PushRefused as error:
        print(f"not pushed: {error}")
        return 2
    except KiCadBusy as error:                                # KiCad answered and refuses now: one sentence, nothing created
        print(f"not pushed: {error}")
        return BUSY_EXIT
    except KiCadLost as error:                                # it stopped answering after the connect: a whole sentence
        print(str(error))
        return 3
    except NoKiCad as error:
        print(f"not pushed: {error}")
        return 3
    except Exception as error:                                # a bug of pcbx, or an answer of KiCad this code does not know
        import traceback
        traceback.print_exc()
        print(f"not pushed (or not pushed whole): {type(error).__name__}: {error} - look at the board in KiCad; "
              f"one Undo takes back what a push created")
        return 4
    print(done["message"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
