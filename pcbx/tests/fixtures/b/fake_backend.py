"""
A stand-in routing backend for pcbx/tests/test_backend_best.py (BUILDER-B). It keeps the contract of a backend -
NAME, LICENSE, available(), run() with the eight arguments - and plays the part its caller gives it:

    rules["backend_options"]["fake"][<name of the job>] = {
        "close": 2,            connections it closes: one new track per connection, laid from pad to pad
        "vias": 1,             vias it adds (they join nothing; they only count)
        "stripped": 3,         what it says the gate took off
        "all": True,           report every net as routed (no net of the request left open)
        "sleep": 30,           seconds it takes before it answers (a router that hangs)
        "fail": "text",        answer ok False with this note and write no board
        "raise": "text",       raise an exception
    }

The name of the job comes from the environment (PCBX_BACKEND_NAME, set by pcbx.route.backends._worker) or, when the
test calls run() in its own process, from rules["backend_options"]["fake"]["_name"]. No KiCad is called: the numbers
of the "adoption" are what the part says, and the board it writes is the input with the new tracks.
"""
import os
import time
from pathlib import Path

from pcbx.board import Board

NAME = "fake"
LICENSE = "own"


def available():
    return True, "a stand-in for tests"


def run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path) -> dict:
    started = time.time()
    parts = ((rules or {}).get("backend_options") or {}).get("fake") or {}
    name = os.environ.get("PCBX_BACKEND_NAME") or parts.get("_name") or NAME
    part = parts.get(name) or {}
    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(f"fake backend {name}: limit {float(time_limit_s):.1f} s, part {part}\n")
    if part.get("sleep"):
        time.sleep(float(part["sleep"]))
    if part.get("raise"):
        raise RuntimeError(part["raise"])
    out_path = Path(out_path)
    result = {"ok": False, "routed_nets": [], "failed_nets": [], "seconds": 0.0, "notes": [], "backend": name,
              "new_items": {"tracks": [], "vias": []}, "stripped_nets": [], "time_limit_seen": float(time_limit_s)}
    if part.get("fail"):
        result["notes"].append(part["fail"])
        return result
    board = Board.load(board_path)
    guarded = set(protected or ())
    wanted = sorted(net for net in (board.nets() if nets is None else nets)
                    if net not in guarded and len(board.pads(net)) >= 2)
    open_before = sum(len(board.pads(net)) - 1 for net in board.nets())
    links = [(net, a, b) for net in wanted for a, b in zip(board.pads(net), board.pads(net)[1:])]
    closed = links[:int(part.get("close") or 0)]
    for net, a, b in closed:
        track = board.add_track(net, "F.Cu", tuple(a.pos), tuple(b.pos), 0.2)
        result["new_items"]["tracks"].append(track.uuid)
    for number in range(int(part.get("vias") or 0)):
        via = board.add_via(wanted[0], (101.0 + number, 81.0), 0.6, 0.3)
        result["new_items"]["vias"].append(via.uuid)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)
    still_open = {net for net, _, _ in links[len(closed):]}
    if part.get("all"):
        still_open = set()
    result.update({"ok": True, "routed_nets": sorted(set(wanted) - still_open), "failed_nets": sorted(still_open),
                   "adoption": {"ok": True, "opens": [open_before, open_before - len(closed)],
                                "stripped_items": int(part.get("stripped") or 0)},
                   "seconds": round(time.time() - started, 2)})
    return result
