"""
pcbx.route.backends._dsnflow - one call of a Specctra router, from the board copy to the adopted result
(BUILDER-B; a helper shared by `freerouting.py` and `fastroute.py`).

    result = route(NAME, settings, build_command, board_path, out_path, nets, protected, rules, layer_plan,
                   time_limit_s, log_path)

What one call does, and what each step is for:

    0  before           KiCad fills and checks the input: the "before" of the gate, and where the thermal spokes
                        of the pads in the pours are.
    1  routing copy     the input board with the copper of the protected nets locked (and, by default, all copper
                        that is already there): KiCad exports locked copper as `fix`, which the routers never
                        rip (HR-METHOD-08). Two thermal spokes per pad are held by locked guard tracks that exist
                        only in this copy (_thermals). The input file itself is only read (HR-OUT-01).
    2  KiCad -> DSN     pcbx.kicad.export_dsn on the copy, with the project's rules files beside it.
    3  nets             every net that is NOT to be routed moves into a copy of its net class, and the router is
                        told to ignore those classes: its pads stay obstacles with their clearances. Allowed
                        layers of a net (rules.json `layers_allowed`) become (use_layer ...) of its class.
    4  the router       an external process with a wall-clock budget of its own (it stops and writes its best
                        state) and a hard limit behind it.
    5  SES -> board     pcbx reads the session itself and lays the copper through the board model: what was on
                        the board stays byte for byte, the uuids of the new items are known and repeatable.
    6  adoption gate    _adopt.salvage: KiCad fills and checks the candidate; copper that breaks a rule is taken
                        off net by net; the candidate is published only when it passes (CASE-011, CASE-035).

The result dict (swarm/INTERFACES.md section 7, with more keys):

    ok            True: `out_path` holds a board that passed the adoption gate (it may hold no new copper when
                  the router gained nothing). False: no file at `out_path`; the caller's board is as it was.
    routed_nets   nets of the request without an open connection now (KiCad's list after a fill)
    failed_nets   nets of the request that still have one
    seconds       wall clock of the whole call; `seconds_router`, `seconds_check` say where it went
    notes         what happened, in sentences
    new_items     {"tracks": [uuid], "vias": [uuid]} of the copper the backend laid and that was kept
    stripped_nets nets whose new copper was taken off again by the gate, with `breaks` saying why
    adoption      the gate's verdict in short;  candidate: the rejected board when ok is False (in the work folder)
    raw           the board with ALL the copper the router laid, before the gate took anything off - a path while
                  the work folder exists (option keep_work, or a rejected result), else None. None as well when
                  the router laid nothing (the raw board is then the input).
    work_dir      the scratch folder of the call, only when it was kept
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from ... import kicad
from ...board import Board
from . import _adopt, _common, _specctra

DEFAULTS = {
    "lock_existing": True,        # lock every track and via that is already on the board, not only the protected nets
    "seed": 0,                    # uuids of the new items (Board.seed_uuids) and, where a router has one, its seed
    "reserve_s": None,            # seconds kept back for reading the session and for the gate; None: 20 % of the
                                  # limit (30 ... 240 s) and at least four KiCad checks of this board
                                  # (_common.gate_reserve)
    "grace_s": 45.0,              # after its own budget the router gets this long to write before it is ended
    "salvage_rounds": 6,          # how often the gate may take copper off and ask KiCad again
    "check_manufacturing": True,  # HR-MFG-01 / 02 / 03 on the new copper
    "keep_work": False,           # keep the scratch folder (DSN, SES, the router's output, the gate's copies)
    "use_layers": True,           # pass `layers_allowed` of rules.json and the plane layers of the layer plan on
    "use_sizes": True,            # write width, clearance and via of the rules in force into the DSN's classes
                                  # (KiCad exports the net-class numbers only, not the custom rules: HR-TOOL-02)
    "guard_spokes": 2,            # thermal spokes per pad held by locked guard tracks in the routing copy (0: none)
    "guard_zone_clearance": False,    # B-365: the guard under a fast track as wide as the ground ZONE's own clearance
                                  # asks (`_adopt.keep_guards`); set by the route stage's flow for a board with two
                                  # signal layers beside planes (pcbx.route.run, behind L-761)
    "extra_args": [],             # more command-line arguments for the router, appended as they are
}


def _layers_of_nets(rules: Optional[dict], layer_plan: Optional[dict], copper: List[str], wanted: Iterable[str],
                    closed: Optional[Iterable[str]] = None) -> Dict[str, List[str]]:
    """{net: allowed layers} for the nets to route: `layers_allowed` of rules.json, less the layers no general net
    is laid on - `closed` (`_adopt.closed_layers`: the layers the layer plan gives to planes and supply regions,
    and every inner layer that supply zones cover by half or more); without `closed` the plane and region layers
    of the plan. Only nets with a real restriction."""
    if closed is None:
        closed = {entry["name"] for entry in (layer_plan or {}).get("layers", [])
                  if entry.get("role") in _adopt.PLANE_ROLES}
    closed = set(closed)
    per_net = (rules or {}).get("nets") or {}
    result: Dict[str, List[str]] = {}
    for net in wanted:
        allowed = (per_net.get(net) or {}).get("layers_allowed") or copper
        allowed = [layer for layer in copper if layer in allowed and layer not in closed]
        if allowed and len(allowed) < len(copper):
            result[net] = allowed
    return result


def route(name: str, settings: dict, build_command: Callable[[dict], List[str]], board_path, out_path,
          nets, protected, rules, layer_plan, time_limit_s, log_path, judge=None) -> dict:
    """One call of a DSN / SES router (see the module text). `build_command(context)` returns the command line;
    `context` holds: dsn, ses, work, budget_s, ignore_classes, project_files, board_copy, report, settings."""
    started = time.time()
    board_path, out_path = Path(board_path), Path(out_path)
    log = _common.Log(log_path, name)
    notes: List[str] = []
    result = {"ok": False, "routed_nets": [], "failed_nets": [], "seconds": 0.0, "notes": notes, "backend": name,
              "new_items": {"tracks": [], "vias": []}, "stripped_nets": [], "breaks": [], "seconds_router": 0.0,
              "seconds_check": 0.0, "timed_out": False, "candidate": None, "raw": None}
    if board_path.resolve() == out_path.resolve():
        raise _common.BackendError("a backend never writes over the board it was given (HR-OUT-01)")
    if out_path.exists():
        out_path.unlink()
    work = _common.work_folder(out_path, name)
    keep_work = bool(settings.get("keep_work"))
    before_box: Dict[str, object] = {}
    try:
        board = Board.load(board_path)
        board.seed_uuids(settings.get("seed", 0))
        wanted = _common.wanted_nets(board, nets, protected)
        result["failed_nets"] = list(wanted)
        log(f"{board_path.name}: {len(wanted)} net(s) to route, {len(set(protected or ()))} protected, "
            f"limit {float(time_limit_s):.0f} s")
        if not wanted:
            notes.append("no net to route: the request holds no unprotected net with two or more pads")
            shutil.copyfile(board_path, out_path)
            result["ok"] = True
            return result

        # 0: KiCad's verdict on the input (the "before" of the gate) and the thermal spokes its fill has
        try:
            # B-318R: made the judge's way where the gate will hand its checks to the engine's judge (else as always)
            before_box["result"] = _adopt.before_state(board_path, work,
                                                       _adopt.the_judges_way(judge, board_path, board)[0])
        except Exception as error:
            notes.append(f"KiCad could not judge the input, so nothing could be adopted: {type(error).__name__}: {error}")
            return result
        guards = _common.spoke_guards(before_box["result"]["filled_board"], int(settings.get("guard_spokes") or 0),
                                      board_path, wanted)
        kept_clear = _adopt.keep_guards(board_path, board, before_box["result"]["filled_board"], wanted, rules,
                                        layer_plan,                             # B-318 (3): none with the switch off
                                        zone_clearance=bool(settings.get("guard_zone_clearance")))
        guards = list(guards) + kept_clear

        # 1 + 2: the copy with its locks and guards, and KiCad's DSN of it
        copy, locks = _common.routing_copy(board_path, work, protected, bool(settings.get("lock_existing", True)),
                                           guards=guards)
        renamed = _common.own_references(copy)               # two parts of one name: KiCad would write no DSN
        if renamed:
            log(f"{renamed} footprint(s) share a reference with another one: named apart in the routing copy")
        dsn, ses = work / f"{board_path.stem}.dsn", work / f"{board_path.stem}.ses"
        if not kicad.export_dsn(copy, dsn) or not dsn.is_file():
            notes.append("KiCad wrote no Specctra DSN for the board: " + (kicad.last_stderr or "").strip()[-300:])
            return result
        dsn_text = dsn.read_text(encoding="utf-8", errors="replace")

        # 3: which nets the router may touch, with which sizes, and on which layers
        in_classes = _specctra.class_of_nets(dsn_text)
        names = _specctra.layer_names(dsn_text, list(board.copper_layers))       # the file's name -> the board's
        in_file = {layer: name for name, layer in names.items()}
        size_classes: List[str] = []
        if settings.get("use_sizes", True):
            dsn_text, size_classes = _specctra.set_sizes(dsn_text, _common.net_sizes(board_path, rules, wanted))
        skip = sorted(net for net in in_classes if net and net not in set(wanted))
        dsn_text, ignore_classes = _specctra.split_classes(dsn_text, skip)
        layer_classes: List[str] = []
        if settings.get("use_layers", True):
            per_net = _layers_of_nets(rules, layer_plan, list(board.copper_layers), wanted,
                                      closed=_adopt.closed_layers(board, layer_plan))
            per_net = {net: [in_file.get(layer, layer) for layer in allowed] for net, allowed in per_net.items()}
            if per_net:
                dsn_text, layer_classes = _specctra.restrict_layers(dsn_text, per_net)
        with open(dsn, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(dsn_text)
        seen = _specctra.describe(dsn_text)
        missing = sorted(net for net in wanted if net not in in_classes)
        if missing:
            notes.append(f"{len(missing)} net(s) of the request are not in KiCad's DSN: {', '.join(missing[:6])}")
        log(f"DSN: {seen['nets']} nets, {len(seen['layers'])} layers, {seen['planes']} planes, wiring {seen['wiring']}; "
            f"locked {locks['locked_now']} of {locks['tracks'] + locks['vias']} items, "
            f"{locks['guards'] - len(kept_clear)} spoke guard(s)"
            + (f", {len(kept_clear)} guard(s) for the reference of the fast tracks and round the crystals" if kept_clear else "")
            + "; "
            f"{len(skip)} net(s) left alone "
            f"in {len(ignore_classes)} class(es); {len(layer_classes)} layer class(es), {len(size_classes)} size "
            f"class(es)" + ("" if list(names) == list(names.values()) else f"; layer names of the board: "
                            + ", ".join(f"{name} = {layer}" for name, layer in names.items())))

        # 4: the router
        reserve = _common.gate_reserve(settings, time_limit_s, float(before_box["result"].get("seconds") or 0.0))
        reserve = _adopt.reserve_with_asks(judge, reserve, float(before_box["result"].get("seconds") or 0.0),
                                           time_limit_s)
        budget = float(time_limit_s) - (time.time() - started) - reserve
        if budget < 5.0:
            notes.append(f"the time limit of {float(time_limit_s):.0f} s leaves no time for the router "
                         f"({reserve:.0f} s are kept for the gate; one check of this board by KiCad takes "
                         f"{float(before_box['result'].get('seconds') or 0.0):.0f} s)")
            return result
        context = {"dsn": dsn, "ses": ses, "work": work, "budget_s": budget, "ignore_classes": ignore_classes,
                   "project_files": _common.project_files(copy), "board_copy": copy,
                   "report": work / f"{name}_report.json", "settings": settings}
        command = build_command(context) + [str(arg) for arg in settings.get("extra_args") or []]
        output = work / f"{name}.out.txt"
        judge_s = float(before_box["result"].get("seconds") or 0.0)
        outcome = _common.run_program(command, work, _common.sandbox_env(work / "sandbox"), output,
                                      min(budget + float(settings.get("grace_s", 45.0)),
                                          max(5.0, _common.hard_stop(time_limit_s, started, judge_s))))
        result["seconds_router"] = outcome["seconds"]
        result["timed_out"] = bool(outcome["timed_out"])
        log(f"router ended: exit {outcome['exit_code']}, {outcome['seconds']:.0f} s of {budget:.0f} s budget"
            + (", ENDED at the hard limit" if outcome["timed_out"] else "")
            + (f", could not start: {outcome['error']}" if not outcome["started"] else ""))
        if log_path:
            saved = Path(log_path).with_name(Path(log_path).stem + f".{name}.out.txt")
            try:
                shutil.copyfile(output, saved)
            except OSError:
                pass
        if not outcome["started"]:
            notes.append(f"the router could not be started: {outcome['error']}")
            result["crashed"] = {"exit": None, "last": str(outcome["error"])[:200], "what": "could not be started"}      # (B-335)
            return result
        if not ses.is_file() or ses.stat().st_size == 0:
            notes.append(f"the router wrote no session file (exit {outcome['exit_code']}"
                         + (", ended at the hard limit" if outcome["timed_out"] else "") + "); last output: "
                         + " | ".join(_common.tail(output, 3, 160)))
            if not outcome["timed_out"] and outcome["exit_code"] not in (0, None):
                # B-335: a program that ends by itself with an error and without a session has CRASHED - said as that,
                # so that `best` and the run can name it loudly (a run cut by the clock is the clock's, not a crash)
                result["crashed"] = {"exit": outcome["exit_code"], "last": (_common.tail(output, 1, 200) or [""])[-1],
                                     "what": "no session file"}
            return result
        if outcome["timed_out"]:
            notes.append("the router was ended at the hard limit; the session it had written before is used")

        # 5: the session onto the board model
        session = _specctra.read_session(ses)
        replace = not settings.get("lock_existing", True)
        applied = _specctra.apply_session(board, session, only_nets=None if replace else wanted,
                                          replace_unlocked=replace, layer_names=names)
        new_items = {"tracks": applied["tracks"], "vias": applied["vias"]}
        back = _common.without_guards(board, new_items, kept_clear)             # B-318 (3): only in the copy
        if kept_clear:
            result["guards"] = {"laid": len(kept_clear), "came_back": back}
            notes.append(f"{len(kept_clear)} guard track(s) in the router's copy only (the reference under the fast "
                         f"tracks, the crystals); {back} came back with its answer and were not laid")
        if back:
            log(f"{back} guard track(s) of the routing copy came back with the session and were not laid")
        log(f"session: {session.summary()['segments']} segments, {len(session.vias)} vias on {len(session.nets())} nets; "
            f"laid {len(applied['tracks'])} tracks ({applied['length_mm']:.0f} mm) and {len(applied['vias'])} vias on "
            f"{len(applied['nets'])} nets; duplicates {applied['duplicates']}, removed {applied['removed']}")
        for key, label in (("unknown_nets", "net(s) of the session are not on the board"),
                           ("unknown_layers", "layer(s) of the session are not copper layers of the board")):
            if applied[key]:
                notes.append(f"{len(applied[key])} {label}: {', '.join(applied[key][:5])}")
        if session.unknown_shapes:
            notes.append(f"wire shapes not read: {session.unknown_shapes}")
        if applied["via_without_size"]:
            notes.append(f"{applied['via_without_size']} via(s) without a size in the session got 0.6 / 0.3 mm (ASSUMED)")
        if not new_items["tracks"] and not new_items["vias"]:
            notes.append("the router laid no copper for the requested nets")
            shutil.copyfile(board_path, out_path)
            result["ok"] = True
            return result
        # 6: the adoption gate
        if _adopt.conclude(result, board, board_path, out_path, new_items, wanted, protected, layer_plan, work,
                           settings, before_box["result"], log, deadline=started + float(time_limit_s) - 2.0, rules=rules,
                           ask=judge):
            keep_work = True
        return result
    except (_common.BackendError, _specctra.SpecctraError, kicad.KiCadError, OSError, ValueError) as error:
        notes.append(f"{type(error).__name__}: {str(error).strip()[:400]}")
        log(f"failed: {type(error).__name__}: {str(error).strip()[:200]}")
        if out_path.exists():
            out_path.unlink()
        result["ok"] = False
        return result
    finally:
        result["seconds"] = round(time.time() - started, 1)
        _common.close_work(result, work, keep_work)
