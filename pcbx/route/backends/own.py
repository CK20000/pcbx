"""
pcbx.route.backends.own - the own router of pcbx as a routing backend (BUILDER-A; swarm/INTERFACES.md section 7).

    NAME = "own"      LICENSE = "own"      available() -> (True, why)
    run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path) -> dict
    lay(router, nets, time_left=None, run=None) -> dict       the same work on a router that is already there

`pcbx route` does not go through `run`: the stage holds the router that laid the critical nets and calls `lay` on
it, so that the general nets, the retry list and the rip-up share one picture of the board (pcbx.route.run). `run`
is the same work for a caller that has only a board file - the contract of every backend: it works on a COPY, lays
nothing on the protected nets, never takes up copper that was on the board, and writes a board file.

What `lay` does: the nets in the order of their size (short nets first: they have the fewest ways), then the retry
list of pcbx.route.recovery - again, a neck at the pad, rip-up of what lies across the way.

Whether the result is published is decided by the judge of the run (pcbx.run.Run -> pcbx.checker.gate), as for
every backend - never here.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

NAME = "own"
LICENSE = "own"


def available() -> Tuple[bool, str]:
    return True, "the router of pcbx itself (pcbx.route.core): always there"


def lay(router, nets: Sequence[str], time_left: Optional[Callable[[], float]] = None, run=None, stage: str = "route",
        retry_also: Sequence[str] = ()) -> dict:
    """The general nets on a router that exists: route_all, then the retry list. `retry_also`: nets laid earlier (supply
    nets of the critical stage) whose open connections go on the retry list as well.
    -> {"routed_nets", "failed_nets", "tries": {net: n}, "closed": [...], "necks": n, "ripped": [...], "seconds"} and,
    only where the retry list made a group rip-up (B-329, V2-ROUTE-GROUP-RIPUP), "group_ripups": its attempts."""
    from .. import recovery as recovery_module, ripup as ripup_module
    started = time.time()
    base = ripup_module.Base(router)                       # what the rip-up may go back to: the board before these nets
    router.route_all(list(nets), time_left=time_left)
    recovered = {"tried": [], "closed": [], "necks": 0, "ripped": [], "tries": {}}
    if time_left is None or time_left() > 0:
        recovered = recovery_module.recover(router, base, nets=list(nets) + list(retry_also), run=run, time_left=time_left, stage=stage)
    routed = sorted(net for net in nets if net in router.results and not router.results[net].get("open"))
    failed = sorted(net for net in nets if net not in router.results or router.results[net].get("open"))
    return {"routed_nets": routed, "failed_nets": failed, "tries": dict(recovered.get("tries", {})),
            "closed": list(recovered.get("closed", [])), "necks": int(recovered.get("necks", 0)),
            "ripped": list(recovered.get("ripped", [])), "seconds": round(time.time() - started, 2),
            **({"group_ripups": list(recovered["group_ripups"])} if recovered.get("group_ripups") else {})}      # (B-329)


def run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path) -> dict:
    """Route `nets` of the board copy `board_path` with the own router and write the board to `out_path`.

    nets        names of the nets to route (None: every net with two or more pads that is not protected)
    protected   names of the nets that get no new copper (what is on the board is never taken up anyway)
    rules       the rules.json dict or None (None: every net at the width of its net class)
    layer_plan  the layer_plan.json dict or None
    The router counts on the zone fill saved in the file: have KiCad fill the copy first, or every pad in a pour
    gets a track of its own.
    -> {"ok", "routed_nets", "failed_nets", "seconds", "notes", "new_items": {"tracks", "vias"}, "backend": "own"}
    """
    from ...project import Project
    from ..core import Router
    started = time.time()
    board_path, out_path = Path(board_path), Path(out_path)
    notes: List[str] = []
    lines: List[str] = []

    def log(text: str) -> None:
        lines.append(f"{time.time() - started:8.1f}s  {text}")

    def time_left() -> float:
        return 1e9 if not time_limit_s else float(time_limit_s) - (time.time() - started)

    result: Dict[str, object] = {"ok": False, "routed_nets": [], "failed_nets": sorted(nets or []), "seconds": 0.0,
                                 "notes": notes, "new_items": {"tracks": [], "vias": []}, "backend": NAME}
    try:
        project = Project.open(board_path)
        board = project.board()
        board.seed_uuids(int(((rules or {}).get("backend_options") or {}).get(NAME, {}).get("seed", 0)))
        try:                                                # C-702: a text on copper is kept clear by its letters, not its box
            board.use_text_outlines()
        except Exception as error:                          # KiCad could not be asked: the boxes stay (never less than KiCad asks)
            notes.append(f"texts on copper keep their boxes ({type(error).__name__}: {str(error)[:120]})")
        guarded = set(protected or ())
        pads = board.net_pads()
        wanted = [net for net in (nets if nets is not None else sorted(pads)) if net and net not in guarded and len(pads.get(net, [])) > 1]
        if not any(zone.is_filled for zone in board.copper_zones) and board.copper_zones:
            notes.append("the board came without zone fills: the pours join nothing for the router")
        router = Router(board, project.rules(), rules, layer_plan, log=log)
        done = lay(router, wanted, time_left)
        board.save(out_path)
        result.update(ok=True, routed_nets=done["routed_nets"], failed_nets=done["failed_nets"],
                      new_items={"tracks": [item.uuid for item in router.laid if type(item).__name__ == "Track"],
                                 "vias": [item.uuid for item in router.laid if type(item).__name__ == "Via"]})
        notes.append(f"{len(done['routed_nets'])} of {len(wanted)} nets joined, {len(router.laid)} items laid, "
                     f"{len(done['tries'])} nets on the retry list, {len(done['ripped'])} rip-ups kept")
        if time_left() <= 0:
            notes.append("the time limit of the call ended the routing")
    except Exception as error:                              # a backend reports, it does not raise
        notes.append(f"{type(error).__name__}: {error}")
    result["seconds"] = round(time.time() - started, 1)
    if log_path:
        try:
            Path(log_path).parent.mkdir(parents=True, exist_ok=True)
            Path(log_path).write_text("\n".join(lines + [str(note) for note in notes]) + "\n", encoding="utf-8")
        except OSError:
            pass
    return result
