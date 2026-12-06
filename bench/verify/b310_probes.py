"""
bench/verify/b310_probes.py - stand-in backends of CHECKER-B for the verification of task B-310
(`pcbx.route.backends.best`). NOT a backend of pcbx and not in its folder: `best()` is given entries
`{"name": ..., "module": "bench.verify.b310_probes"}` and its worker process imports this module instead of a router.

Which part a call plays is decided by the plan file of the scenario (environment variable B310_PLAN, written by
`bench/verify/b310_best.py`) under the name the worker was started for (PCBX_BACKEND_NAME):

    replay    copy a stored board to out_path and return a stored `run()` result (a real result of a real backend,
              kept by the K-300 run) - optionally with edited numbers (`edit`), said in the plan as constructed
    same      return the input board unchanged and say that nothing was closed
    worse     return the input board and claim more open connections than before
    claim     return the input board unchanged and claim that nothing is open any more (a run() without a gate)
    no_board  claim a result but write no board
    raise     raise an exception inside run()
    exit      end the process without a result
    sleep     start a child process that starts a grandchild, then sleep far beyond every limit (CASE-046)

Every call writes what it was given into `<record_dir>/<name>.call.json` before it does anything else: that file
is how the verification knows which backends were really started, with which limit and on which board.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

NAME = "b310_probes"
LICENSE = "none (a stand-in of the verification, no router)"

SLEEPER = (
    "import subprocess, sys, time\n"
    "depth = int(sys.argv[1])\n"
    "record = sys.argv[2]\n"
    "import os\n"
    "open(record, 'a', encoding='utf-8').write(str(os.getpid()) + '\\n')\n"
    "if depth > 0:\n"
    "    subprocess.Popen([sys.executable, '-c', sys.argv[3], str(depth - 1), record, sys.argv[3]])\n"
    "time.sleep(900)\n"
)


def available():
    return True, ""


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path) -> dict:
    name = os.environ.get("PCBX_BACKEND_NAME", "")
    plan = json.loads(Path(os.environ["B310_PLAN"]).read_text(encoding="utf-8"))
    part = plan["parts"][name]
    record_dir = Path(plan["record_dir"])
    record_dir.mkdir(parents=True, exist_ok=True)
    board_path, out_path = Path(board_path), Path(out_path)
    call = {"name": name, "kind": part["kind"], "pid": os.getpid(), "started": time.time(),
            "time_limit_s": time_limit_s, "board_path": str(board_path), "board_sha256": _sha256(board_path),
            "out_path": str(out_path), "nets": nets, "protected": list(protected or []),
            "rules_keys": sorted(rules) if isinstance(rules, dict) else rules, "layer_plan_given": layer_plan is not None,
            "log_path": log_path, "cwd": os.getcwd()}
    (record_dir / f"{name}.call.json").write_text(json.dumps(call, indent=1), encoding="utf-8")
    kind = part["kind"]
    before = part.get("open_before")
    if part.get("seconds"):
        time.sleep(float(part["seconds"]))
    if kind == "replay":
        result = json.loads(Path(part["result"]).read_text(encoding="utf-8"))
        edit = part.get("edit") or {}
        if "stripped_items" in edit:
            result.setdefault("adoption", {})["stripped_items"] = edit["stripped_items"]
        if "vias" in edit:
            vias = list((result.get("new_items") or {}).get("vias") or [])
            vias = (vias + [f"constructed-{index}" for index in range(edit["vias"])])[: edit["vias"]]
            result.setdefault("new_items", {})["vias"] = vias
        if "opens" in edit:
            result.setdefault("adoption", {})["opens"] = list(edit["opens"])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(part["board"], out_path)
        return result
    if kind == "same":
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(board_path, out_path)
        return {"ok": True, "routed_nets": [], "failed_nets": [], "seconds": 0.0, "notes": ["probe: nothing routed"],
                "new_items": {"tracks": [], "vias": []}, "adoption": {"ok": True, "opens": [before, before],
                                                                     "stripped_items": 0}}
    if kind == "worse":
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(board_path, out_path)
        return {"ok": True, "routed_nets": [], "failed_nets": [], "seconds": 0.0, "notes": ["probe: claims more open"],
                "new_items": {"tracks": [], "vias": []}, "adoption": {"ok": True, "opens": [before, before + 2],
                                                                     "stripped_items": 0}}
    if kind == "claim":
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(board_path, out_path)
        return {"ok": True, "routed_nets": ["every net"], "failed_nets": [], "seconds": 0.0,
                "notes": ["probe: no gate was called; the board is the input"],
                "new_items": {"tracks": [], "vias": []}, "adoption": {"ok": True, "opens": [before, 0],
                                                                     "stripped_items": 0}}
    if kind == "no_board":
        return {"ok": True, "routed_nets": ["a net"], "failed_nets": [], "seconds": 0.0,
                "notes": ["probe: claims a result, writes no board"], "new_items": {"tracks": [], "vias": []},
                "adoption": {"ok": True, "opens": [before, max(0, before - 5)], "stripped_items": 0}}
    if kind == "raise":
        raise RuntimeError("probe: run() raises")
    if kind == "exit":
        os._exit(3)
    if kind == "sleep":
        pids = record_dir / f"{name}.pids.txt"
        subprocess.Popen([sys.executable, "-c", SLEEPER, "1", str(pids), SLEEPER])
        time.sleep(900)
        return {"ok": False, "notes": ["probe: woke up - it should have been ended long before"]}
    raise ValueError(f"unknown probe kind {kind!r}")
