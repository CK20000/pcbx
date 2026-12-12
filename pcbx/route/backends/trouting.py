"""
pcbx.route.backends.trouting - Trouting as a routing backend (BUILDER-B, task B-302).

    NAME = "trouting"      LICENSE = "MIT"      available() -> (bool, why)
    run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path) -> dict

The program: Trouting 0.4.8 (https://github.com/TommyHolt/trouting, tag v0.4.8, MIT), an autorouter for KiCad 9
and 10 that routes all nets at once by negotiated congestion (the PathFinder idea) and is written for dense
two-layer boards with ground pours. Python (numpy, scipy, shapely - all in pcbx's environment) with a small C
core that ships prebuilt for Windows x64 (`trouting/prebuilt/core-<hash>-win32-amd64.dll`), so no compiler is
needed. It reads and writes the board through KiCad's own Python (`trouting_kicad.py`, started by its command
line) and takes the design rules from the .kicad_pro / .kicad_dru beside the board.

How it is called (its `cli.py`):

    python -m trouting.cli in.kicad_pcb -o out.kicad_pcb --keep-tracks --no-suggest --max-minutes M

  --keep-tracks   the copper on the board stays; only what is open is routed
  --no-suggest    no search for parts to move or rotate (pcbx's placer decides placement, not a router)
  --max-minutes   its own wall-clock budget: every router set-up keeps its best try when the time is up - but a
                  set-up that is running is not interrupted: on public_devobordo (57 nets, 200 pads) the first
                  set-up was not done after 145 s, so a limit of a few minutes gives no result there. pcbx ends
                  the tool in time for the call to keep its own limit.

What pcbx does around it:
  * The tool has no net selection: it routes every open connection. pcbx takes only the NEW tracks and vias of
    the nets that were asked for (by uuid, laid on pcbx's own board model); copper it laid for other nets is not
    taken. Zones, footprints and the copper that was there stay byte for byte.
  * It starts KiCad's Python itself; pcbx gives it the KiCad pcbx uses (environment variable KICAD_PYTHON) and a
    temp folder inside the scratch of the call.
  * Thermal spokes are held by guard tracks in the routing copy and the result goes through `_adopt.salvage`,
    as for every external router.
  * THE WORKERS ARE pcbx's OWN (task C-607, FIX-2; switch V2-TROUTING-WORKERS). The tool cuts `--jobs` to what
    fits in 70 % of the RAM that is free when it starts (its `cli.fit_jobs` -> `parallel.fit_jobs`): in v1's floor
    multichannel_mixer.route ran '2 at a time instead of 3: each needs about 984 MB and 4002 MB of memory is free'
    and the tool wrote no board inside its limit. v2 has no memory rule (FIX-2): what else runs on the PC must not
    decide how a board is routed. With the switch on the tool's own `main` is started with its memory question
    answered 'cannot be told' - `python -c "...; parallel.free_memory = lambda: None; sys.exit(cli.main(...))"`
    in place of `python -m trouting.cli` (START_AS_ASKED) -, and its fit_jobs then gives the workers that were
    asked for. The third party's files stay as pcbx/ext/MANIFEST.json pins them: nothing of the tool is edited,
    the answer is given in the process pcbx starts. (No script of ours is started for it: a script in this
    folder would put the folder first on the path, and its trouting.py - this module - would hide the tool.)
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import time
from pathlib import Path
from typing import List, Tuple

from ... import kfile, kicad
from ...board import Board
from . import _adopt, _common

NAME = "trouting"
LICENSE = "MIT"
VERSION = "0.4.8"
FOLDER = _common.EXT / "trouting"
PACKAGE = FOLDER / "trouting"
NEEDS = ("numpy", "scipy", "shapely")
SWITCH_WORKERS = "V2-TROUTING-WORKERS"      # task C-607 (FIX-2): the tool's workers never follow the free memory
MAIN_MODULE = "trouting.cli"
MEMORY_CANNOT_BE_TOLD = "from trouting import cli, parallel; parallel.free_memory = lambda: None"
#   the tool's own words for 'the free memory can't be told' (parallel.free_memory -> None): its fit_jobs then
#   returns the workers it was asked for and logs no 'n at a time instead of m'
START_AS_ASKED = "import sys; " + MEMORY_CANNOT_BE_TOLD + "; sys.exit(cli.main(sys.argv[1:]))"

DEFAULTS = {
    "lock_existing": True,
    "seed": 0,
    "reserve_s": None,            # seconds kept back for the gate; None: _common.gate_reserve (20 %, 30 ... 240 s)
    "salvage_rounds": 6,
    "check_manufacturing": True,
    "keep_work": False,
    "guard_spokes": 2,
    "tries": None,                # --tries N: router set-ups to try (the tool's default: 12)
    "jobs": 3,                    # --jobs N: set-ups run at the same time; 3 as measured in the benchmark of the
                                  # backends (K-300); None = the tool's default, every core
    "plane_cost": None,           # --plane-cost C
    "grace_s": 90.0,              # after its own budget the tool gets this long (it applies and checks with KiCad)
    "extra_args": [],
}


def workers_as_asked() -> bool:
    """C-607: is the switch on (pcbx.improve.on)? Off - or in a build without that module - the tool is started
    as v1.0.0 starts it."""
    try:
        from ... import improve
        return bool(improve.on(SWITCH_WORKERS))
    except Exception:                                        # no switch can be read: off
        return False


def start_words(as_asked: bool) -> List[str]:
    """What stands between the interpreter and the tool's own arguments: `-m trouting.cli` - or, with the workers
    as asked, the same `main` behind the answer to its memory question (sys.argv[1:] are the tool's arguments
    either way; `-c` leaves the path as `-m` does)."""
    return ["-c", START_AS_ASKED] if as_asked else ["-m", MAIN_MODULE]


def _core() -> List[Path]:
    return sorted((PACKAGE / "prebuilt").glob("core-*-win32-amd64.dll"))


def available() -> Tuple[bool, str]:
    if sys.platform != "win32":
        return False, "the shipped C core is the Windows x64 build"
    if not (PACKAGE / "cli.py").is_file() or not (FOLDER / "trouting_kicad.py").is_file():
        return False, f"no Trouting in {FOLDER} (see pcbx/ext/LICENSES.md for the download)"
    if not _core():
        return False, f"the prebuilt core is missing in {PACKAGE / 'prebuilt'} (without it the tool needs a C compiler)"
    missing = [name for name in NEEDS if importlib.util.find_spec(name) is None]
    if missing:
        return False, f"the Python environment lacks {', '.join(missing)} (vendor/wheels, setup_env.bat)"
    try:
        found = kicad.find()
    except kicad.KiCadError as error:
        return False, f"KiCad is needed (the tool reads and writes the board through KiCad's Python): {error}"
    if found.python is None:
        return False, f"{found} has no Python beside kicad-cli"
    return True, f"Trouting {VERSION}; board I/O through KiCad {found.version}"


def run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, judge=None) -> dict:
    """Route `nets` of the board copy `board_path` with Trouting; write the adopted result to `out_path`.
    Arguments and result as pcbx.route.backends.freerouting.run (see _dsnflow for the keys of the result);
    `backend_options["trouting"]` in `rules` overrides the DEFAULTS of this module."""
    started = time.time()
    notes: List[str] = []
    result = {"ok": False, "routed_nets": [], "failed_nets": sorted(nets or []), "seconds": 0.0, "notes": notes,
              "backend": NAME, "new_items": {"tracks": [], "vias": []}, "stripped_nets": [], "breaks": [],
              "seconds_router": 0.0, "seconds_check": 0.0, "timed_out": False, "candidate": None, "raw": None}
    ok, why = available()
    if not ok:
        notes.append(f"trouting cannot run: {why}")
        return result
    settings = _common.options(NAME, DEFAULTS, rules)
    board_path, out_path = Path(board_path), Path(out_path)
    if board_path.resolve() == out_path.resolve():
        raise _common.BackendError("a backend never writes over the board it was given (HR-OUT-01)")
    if out_path.exists():
        out_path.unlink()
    log = _common.Log(log_path, NAME)
    work = _common.work_folder(out_path, NAME)
    keep_work = bool(settings.get("keep_work"))
    try:
        board = Board.load(board_path)
        board.seed_uuids(settings.get("seed", 0))
        wanted = _common.wanted_nets(board, nets, protected)
        result["failed_nets"] = list(wanted)
        if not wanted:
            notes.append("no net to route: the request holds no unprotected net with two or more pads")
            shutil.copyfile(board_path, out_path)
            result["ok"] = True
            return result
        before = _adopt.before_state(board_path, work, _adopt.the_judges_way(judge, board_path, board)[0])   # B-318R
        reserve = _common.gate_reserve(settings, time_limit_s, float(before.get("seconds") or 0.0))
        reserve = _adopt.reserve_with_asks(judge, reserve, float(before.get("seconds") or 0.0), time_limit_s)
        guards = _common.spoke_guards(before["filled_board"], int(settings.get("guard_spokes") or 0), board_path, wanted)
        kept_clear = _adopt.keep_guards(board_path, board, before["filled_board"], wanted, rules,
                                        layer_plan)                             # B-318 (3): none with the switch off
        copy, locks = _common.routing_copy(board_path, work / "in", protected, bool(settings.get("lock_existing", True)),
                                           guards=list(guards) + kept_clear)
        produced = work / "out" / board_path.name
        produced.parent.mkdir(parents=True, exist_ok=True)
        kicad.copy_project_context(board_path.parent, produced.parent, board_path.stem, with_schematic=False)
        budget = float(time_limit_s) - (time.time() - started) - reserve - float(settings.get("grace_s") or 0.0) / 2.0
        if budget < 20.0:
            notes.append(f"the time limit of {float(time_limit_s):.0f} s leaves no time for the router")
            return result
        found = kicad.find()
        environment = _common.sandbox_env(work / "sandbox", {
            "KICAD_PYTHON": str(found.python), "PYTHONPATH": str(FOLDER), "PYTHONPYCACHEPREFIX": str(work / "pycache"),
            "PATH": str(found.cli.parent) + os.pathsep + os.environ.get("PATH", "")})
        environment.pop("PYTHONDONTWRITEBYTECODE", None)
        as_asked = workers_as_asked()                                           # C-607: asked once per call
        command = [sys.executable, "-u"] + start_words(as_asked) + [str(copy), "-o", str(produced), "--keep-tracks",
                                                                  "--no-suggest", "--max-minutes", f"{budget / 60.0:.2f}"]
        for key, flag in (("tries", "--tries"), ("jobs", "--jobs"), ("plane_cost", "--plane-cost")):
            if settings.get(key) is not None:
                command += [flag, str(settings[key])]
        command += [str(arg) for arg in settings.get("extra_args") or []]
        log(f"{board_path.name}: {len(wanted)} net(s) asked for (the tool routes every open connection), "
            f"{locks['locked_now']} item(s) locked, {locks['guards']} spoke guard(s), budget {budget:.0f} s"
            + (f"; its workers are the {settings.get('jobs') or 'tool default'} asked for, whatever memory is free "
               f"({SWITCH_WORKERS})" if as_asked else ""))
        input_hash = kfile.sha256_of(copy)
        output = work / "trouting.out.txt"
        outcome = _common.run_program(command, work, environment, output,
                                      min(budget + float(settings.get("grace_s") or 90.0),
                                          max(20.0, _common.hard_stop(time_limit_s, started, float(before.get("seconds") or 0.0)))))
        result["seconds_router"] = outcome["seconds"]
        result["timed_out"] = bool(outcome["timed_out"])
        log(f"router ended: exit {outcome['exit_code']}, {outcome['seconds']:.0f} s"
            + (", ENDED at the hard limit" if outcome["timed_out"] else ""))
        if log_path:
            try:
                shutil.copyfile(output, Path(log_path).with_name(Path(log_path).stem + f".{NAME}.out.txt"))
            except OSError:
                pass
        if kfile.sha256_of(copy) != input_hash:
            notes.append("the tool changed its input file; its output is not used")
            return result
        if not outcome["started"] or not produced.is_file():
            notes.append(f"the tool wrote no board (exit {outcome['exit_code']}"
                         + (", ended at the hard limit" if outcome["timed_out"] else "") + "); last output: "
                         + " | ".join(_common.tail(output, 3, 150)))
            return result
        taken = _common.take_new_copper(board, Board.load(produced), _common.snapshot(Board.load(copy), everything=True),
                                        wanted)
        if "discard" in taken:
            notes.append(f"the tool's output is not used: {taken['discard']}")
            return result
        new_items = {"tracks": taken["tracks"], "vias": taken["vias"]}
        if taken["foreign_nets"]:
            notes.append(f"the tool also laid copper for {len(taken['foreign_nets'])} net(s) that were not asked for "
                         f"({', '.join(taken['foreign_nets'][:5])}); not taken")
        if taken["arcs"]:
            notes.append(f"{taken['arcs']} arc(s) of the tool were laid as short segments")
        log(f"taken: {len(new_items['tracks'])} tracks, {len(new_items['vias'])} vias")
        if not new_items["tracks"] and not new_items["vias"]:
            notes.append("the tool laid no copper for the requested nets")
            shutil.copyfile(board_path, out_path)
            result["ok"] = True
            return result
        if _adopt.conclude(result, board, board_path, out_path, new_items, wanted, protected, layer_plan, work,
                           settings, before, log, deadline=started + float(time_limit_s) - 2.0, rules=rules,
                           ask=judge):
            keep_work = True
        return result
    except (_common.BackendError, kicad.KiCadError, OSError, ValueError) as error:
        notes.append(f"{type(error).__name__}: {str(error).strip()[:400]}")
        log(f"failed: {type(error).__name__}: {str(error).strip()[:200]}")
        if out_path.exists():
            out_path.unlink()
        result["ok"] = False
        return result
    finally:
        result["seconds"] = round(time.time() - started, 1)
        result["program"] = f"Trouting {VERSION}"
        _common.close_work(result, work, keep_work)
