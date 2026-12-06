"""
pcbx.route.backends.kicadroutingtools - KiCadRoutingTools as a routing backend (BUILDER-B, task B-302).

    NAME = "kicadroutingtools"      LICENSE = "MIT"      available() -> (bool, why)
    run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path) -> dict

The program: KiCadRoutingTools 0.24.2 (https://github.com/drandyhaas/KiCadRoutingTools, tag v0.24.2, MIT) - the
add-on the owner tried on the H743 in version 0.22.1 (sources/FC/H743_FC/ROUTING_LESSONS.md:48). A grid A* router
with rip-up, written in Python with a Rust core. pcbx keeps the part that routes: `pcbx/ext/kicadroutingtools/`
with `py_router/` and the prebuilt Windows core `rust_router/grid_router.pyd` (built abi3 for Python 3.9 and
later). It reads and writes .kicad_pcb files itself and runs with the Python of pcbx's own environment (numpy,
scipy, shapely) - no KiCad Python, no compiler, no install. Its GUI plugin and its "AI" helpers are not shipped
and never called: only `py_router/route.py`, a search algorithm.

How it is called (`route.py --help` of that version), once per group of nets:

    python py_router/route.py in.kicad_pcb out.kicad_pcb --nets <names> --keep-input-copper
        --no-fix-drc-settings --escalation off --fab-tier standard --same-net-pad-clearance 0.05 --no-smoothing
        --track-width W --via-size D --via-drill d [--layers ... --layer-costs ...] --json-out summary.json

  --no-fix-drc-settings   by default the tool LOOSENS the Board Setup limits of the project it writes to match
                          what it routed. pcbx never lets a tool relax a rule (knowledge/recovery.yaml `never`).
  --escalation off        sizes and clearances are exact: a net that cannot be closed at them fails and is
                          reported. The default would retry with smaller vias (0.25 / 0.15), which HR-MFG-01 forbids.
  --same-net-pad-clearance  without it the tool puts its plane tap vias into the pads (measured: 3 of 3 on
                          synth_led_2layer); HR-MFG-03 forbids a via in a pad.
  --keep-input-copper     the copper that is on the board is read-only; locked copper is never ripped anyway
                          (the lesson of the H743 trial: HR-METHOD-08, CASE-011).

What pcbx does around it:
  * The tool has no time limit of its own. The nets are routed in groups, short connections first, each group in
    its own process with a hard limit; the output of one group is the input of the next ("one net group per
    call, chaining output to input": sources/FC/H743_FC/ROUTING_LESSONS.md:59). A group that is still running at
    its limit is ended and its nets stay open; what the earlier groups laid is kept.
  * Only NEW tracks and vias are taken from the file the tool writes (by uuid), and laid on pcbx's own board
    model: zones, footprints, text and the copper that was there stay byte for byte. A group whose output lacks
    or changes a piece of the input's copper is discarded as a whole.
  * The tool takes its widths from the Default net class only. pcbx groups the nets by the width and via of the
    rules in force (pcbx.designrules: net classes AND custom rules, HR-TOOL-02) and passes them per group.
  * Two thermal spokes of every pad in a pour are held by locked guard tracks in the copy the tool works on
    (_thermals): KiCad's DRC counts the spokes after the refill (`starved_thermal`), the tool does not.
  * The result is adopted only through `_adopt.salvage` (CASE-035: this tool's own gate once accepted a run that
    broke four power rails).
"""
from __future__ import annotations

import importlib.util
import math
import shutil
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from ... import kfile, kicad
from ...board import Board
from . import _adopt, _common

NAME = "kicadroutingtools"
LICENSE = "MIT"
VERSION = "0.24.2"
FOLDER = _common.EXT / "kicadroutingtools"
ROUTE = FOLDER / "py_router" / "route.py"
CORE = FOLDER / "rust_router" / "grid_router.pyd"
NEEDS = ("numpy", "scipy", "shapely")

DEFAULTS = {
    "lock_existing": True,        # lock every track and via that is already on the board
    "seed": 0,                    # uuids of the new items (Board.seed_uuids)
    "reserve_s": None,            # seconds kept back for the gate; None: _common.gate_reserve (20 %, 30 ... 240 s)
    "salvage_rounds": 6,
    "check_manufacturing": True,
    "keep_work": False,
    "use_layers": True,           # close the plane and supply-region layers of the layer plan (--layer-costs -1)
    "guard_spokes": 2,            # thermal spokes per pad held by locked guard tracks in the routing copy (0: none)
    "groups": None,               # number of net groups (processes); None: one per `nets_per_group`, at most `max_groups`
    "nets_per_group": 40,
    "max_groups": 6,
    "group_limit_factor": 1.6,    # a group may take this many times its even share of the time that is left
    "grid_step": None,            # --grid-step in mm (the tool's default 0.1)
    "via_cost": None,             # --via-cost (the tool's default 75)
    "max_ripup": None,            # --max-ripup (the tool's default 3; the owner's adopted run used 6)
    "same_net_pad_clearance": 0.05,
    "quick": None,                # --quick LEVEL: 1 = main pass only (no rescue, no escalation)
    "extra_args": [],
}


def available() -> Tuple[bool, str]:
    if sys.platform != "win32":
        return False, "the shipped core (grid_router.pyd) is the Windows x64 build"
    if not ROUTE.is_file():
        return False, f"no KiCadRoutingTools in {FOLDER} (see pcbx/ext/LICENSES.md for the download)"
    if not CORE.is_file():
        return False, f"the Rust core {CORE.name} is missing in {CORE.parent}"
    missing = [name for name in NEEDS if importlib.util.find_spec(name) is None]
    if missing:
        return False, f"the Python environment lacks {', '.join(missing)} (vendor/wheels, setup_env.bat)"
    if sys.version_info < (3, 9):
        return False, "the core needs Python 3.9 or later"
    return True, f"KiCadRoutingTools {VERSION} with {Path(sys.executable).name} {sys.version_info.major}.{sys.version_info.minor}"


# --------------------------------------------------------------------------------------------- helpers
def _pattern(net: str) -> str:
    """A net name as an exact fnmatch pattern of the tool's --nets option."""
    escaped = "".join(f"[{ch}]" if ch in "*?[" else ch for ch in net)
    return escaped


def _span(board: Board, net: str) -> float:
    """Half perimeter of the box round the pads of a net (mm): short connections are routed first."""
    points = [pad.pos for pad in board.pads(net)]
    if len(points) < 2:
        return 0.0
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (max(xs) - min(xs)) + (max(ys) - min(ys))


def _sizes(board_path: Path, rules: Optional[dict], nets: Sequence[str]) -> Dict[str, Tuple[float, float, float]]:
    """{net: (track width, via diameter, via drill)} in mm. Widths of rules.json win when they are wider than the
    net class asks (HR-PWR-01: never narrower than the current needs); the rest is what KiCad's DRC enforces."""
    found = _common.net_sizes(board_path, rules, nets)
    return {net: (entry["width"], entry["via"], entry["drill"]) for net, entry in found.items()}


def _groups(board: Board, wanted: Sequence[str], sizes: Dict[str, tuple], settings: dict) -> List[List[str]]:
    """The nets in groups of one size each (wide first), short spans first inside a size, cut to the group count."""
    by_size: Dict[tuple, List[str]] = {}
    for net in wanted:
        by_size.setdefault(sizes[net], []).append(net)
    count = settings.get("groups")
    per_group = max(1, int(settings.get("nets_per_group") or 40))
    limit = max(1, int(settings.get("max_groups") or 6))
    if count is None:
        count = min(limit, max(len(by_size), math.ceil(len(wanted) / per_group)))
    count = max(int(count), len(by_size))
    groups: List[List[str]] = []
    share = max(1, math.ceil(len(wanted) / count))
    for size in sorted(by_size, key=lambda item: (-item[0], -item[1], item)):
        ordered = sorted(by_size[size], key=lambda net: (_span(board, net), net))
        for start in range(0, len(ordered), share):
            groups.append(ordered[start:start + share])
    return groups


def _layer_arguments(board: Board, layer_plan: Optional[dict]) -> List[str]:
    closed = _adopt.closed_layers(board, layer_plan)
    if not closed:
        return []
    copper = list(board.copper_layers)
    costs = ["-1" if layer in closed else "1.0" for layer in copper]
    if all(cost == "-1" for cost in costs):
        return []
    return ["--layers", *copper, "--layer-costs", *costs]


# --------------------------------------------------------------------------------------------- the call
def run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, judge=None) -> dict:
    """Route `nets` of the board copy `board_path` with KiCadRoutingTools; write the adopted result to `out_path`.
    Arguments and result as pcbx.route.backends.freerouting.run (see _dsnflow for the keys of the result);
    `backend_options["kicadroutingtools"]` in `rules` overrides the DEFAULTS of this module."""
    started = time.time()
    notes: List[str] = []
    result = {"ok": False, "routed_nets": [], "failed_nets": sorted(nets or []), "seconds": 0.0, "notes": notes,
              "backend": NAME, "new_items": {"tracks": [], "vias": []}, "stripped_nets": [], "breaks": [],
              "seconds_router": 0.0, "seconds_check": 0.0, "timed_out": False, "candidate": None, "raw": None, "groups": []}
    ok, why = available()
    if not ok:
        notes.append(f"kicadroutingtools cannot run: {why}")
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
        sizes = _sizes(board_path, rules, wanted)
        groups = _groups(board, wanted, sizes, settings)
        before = _adopt.before_state(board_path, work, _adopt.the_judges_way(judge, board_path, board)[0])   # B-318R
        reserve = _common.gate_reserve(settings, time_limit_s, float(before.get("seconds") or 0.0))
        reserve = _adopt.reserve_with_asks(judge, reserve, float(before.get("seconds") or 0.0), time_limit_s)
        deadline = started + float(time_limit_s) - reserve
        log(f"{board_path.name}: {len(wanted)} net(s) in {len(groups)} group(s), {len(set(protected or ()))} protected, "
            f"limit {float(time_limit_s):.0f} s ({reserve:.0f} s kept for the gate)")
        layer_arguments = _layer_arguments(board, layer_plan) if settings.get("use_layers", True) else []
        # the tool's modules are compiled once per call, into the scratch of the call (never into pcbx/ext)
        environment = _common.sandbox_env(work / "sandbox", {"PYTHONPYCACHEPREFIX": str(work / "pycache")})
        environment.pop("PYTHONDONTWRITEBYTECODE", None)
        new_items = {"tracks": [], "vias": []}
        stage_input = board_path
        kept_clear = _adopt.keep_guards(board_path, board, before["filled_board"], wanted, rules,
                                        layer_plan)                             # B-318 (3): none with the switch off
        for number, group in enumerate(groups, 1):
            left = deadline - time.time()
            if left < 20.0:
                notes.append(f"no time left for group {number} of {len(groups)} ({len(group)} net(s) stay open)")
                result["groups"].append({"group": number, "nets": len(group), "state": "not started"})
                continue
            share = left / (len(groups) - number + 1)
            limit = min(left, share * float(settings.get("group_limit_factor") or 1.0))
            stage = work / f"group_{number}"
            guards = _common.spoke_guards(before["filled_board"], int(settings.get("guard_spokes") or 0), board_path,
                                          wanted, existing=list(board.tracks) + list(board.vias))
            copy, locks = _common.routing_copy(stage_input, stage / "in", protected,
                                               bool(settings.get("lock_existing", True)),
                                               guards=list(guards) + kept_clear)
            produced_path = stage / "out" / board_path.name
            produced_path.parent.mkdir(parents=True, exist_ok=True)
            kicad.copy_project_context(board_path.parent, produced_path.parent, board_path.stem, with_schematic=False)
            width, via, drill = sizes[group[0]]
            command = [sys.executable, "-u", str(ROUTE), str(copy), str(produced_path), "--nets",
                       *[_pattern(net) for net in group], "--keep-input-copper", "--no-fix-drc-settings",
                       "--escalation", "off", "--fab-tier", "standard", "--no-smoothing",
                       "--same-net-pad-clearance", str(settings.get("same_net_pad_clearance", 0.05)),
                       "--json-out", str(stage / "summary.json")]
            if width > 0.0:
                command += ["--track-width", f"{width:g}"]
            if via > 0.0 and drill > 0.0:
                command += ["--via-size", f"{via:g}", "--via-drill", f"{drill:g}"]
            for key, flag in (("grid_step", "--grid-step"), ("via_cost", "--via-cost"), ("max_ripup", "--max-ripup"),
                              ("quick", "--quick")):
                if settings.get(key) is not None:
                    command += [flag, str(settings[key])]
            command += layer_arguments + [str(arg) for arg in settings.get("extra_args") or []]
            input_hash = kfile.sha256_of(copy)
            output = stage / "route.out.txt"
            outcome = _common.run_program(command, stage, environment, output, limit)
            result["seconds_router"] = round(result["seconds_router"] + outcome["seconds"], 1)
            entry = {"group": number, "nets": len(group), "seconds": outcome["seconds"],
                     "exit_code": outcome["exit_code"], "width": width, "via": [via, drill]}
            if log_path:
                try:
                    shutil.copyfile(output, Path(log_path).with_name(Path(log_path).stem + f".{NAME}.{number}.out.txt"))
                except OSError:
                    pass
            if outcome["timed_out"]:
                result["timed_out"] = True
                entry["state"] = "ended at its limit"
                notes.append(f"group {number} ({len(group)} net(s)) was still running after {limit:.0f} s and was "
                             f"ended; its nets stay open")
            elif not outcome["started"] or outcome["exit_code"] not in (0, 4, 5) or not produced_path.is_file():
                entry["state"] = "no output"
                notes.append(f"group {number}: the tool wrote no board (exit {outcome['exit_code']}); last output: "
                             + " | ".join(_common.tail(output, 2, 140)))
            elif kfile.sha256_of(copy) != input_hash:
                entry["state"] = "input changed"
                notes.append(f"group {number}: the tool changed its input file; its output is not used")
            else:
                stage_board = Board.load(copy)
                taken = _common.take_new_copper(board, Board.load(produced_path),
                                                _common.snapshot(stage_board, everything=True), group)
                if "discard" in taken:
                    entry["state"] = "discarded"
                    notes.append(f"group {number} discarded: {taken['discard']}")
                else:
                    new_items["tracks"] += taken["tracks"]
                    new_items["vias"] += taken["vias"]
                    entry.update(state="taken", tracks=len(taken["tracks"]), vias=len(taken["vias"]))
                    if taken["foreign_nets"]:
                        notes.append(f"group {number}: the tool also laid copper for {len(taken['foreign_nets'])} net(s) "
                                     f"that were not asked for ({', '.join(taken['foreign_nets'][:4])}); not taken")
                    if taken["arcs"]:
                        notes.append(f"group {number}: {taken['arcs']} arc(s) of the tool were laid as short segments")
                    if number < len(groups) and (taken["tracks"] or taken["vias"]):
                        chained = work / "chain" / f"after_{number}" / board_path.name
                        chained.parent.mkdir(parents=True, exist_ok=True)
                        kicad.copy_project_context(board_path.parent, chained.parent, board_path.stem,
                                                   with_schematic=False)
                        stage_input = board.save(chained)
            result["groups"].append(entry)
            log(f"group {number}/{len(groups)}: {len(group)} net(s), {entry.get('state')}, {outcome['seconds']:.0f} s "
                f"of {limit:.0f} s, +{entry.get('tracks', 0)} tracks +{entry.get('vias', 0)} vias")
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
        result["program"] = f"KiCadRoutingTools {VERSION}"
        _common.close_work(result, work, keep_work)
