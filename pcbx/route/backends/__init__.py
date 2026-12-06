"""
pcbx.route.backends - the routers pcbx can hand the general nets to (swarm/INTERFACES.md section 7).

SHARED FILE (coordinator): it is the contract between the router (BUILDER-A: `own.py` and everything that calls a
backend) and the external backends (BUILDER-B: every other module of this folder). Nobody registers anything
here. A backend is ONE module in this folder that has these four names:

    NAME = "freerouting"                     the value of --backend
    LICENSE = "GPL-3.0-or-later"             licence of the program behind it ("own" for pcbx's router)
    def available() -> (bool, str)           can it run on this PC now, and why not
    def run(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path) -> dict
        {"ok": bool, "routed_nets": [...], "failed_nets": [...], "seconds": float, "notes": [...]}

    backends.names()            -> ["own", "freerouting", ...]      module names found, "own" first
    backends.load("freerouting") -> the module (BackendError when it is missing or incomplete)
    backends.describe()         -> [{"name", "license", "available", "why"}, ...]      never raises
    backends.best(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, names=None) -> dict
                                the external backends one after the other inside ONE time limit; the adopted
                                board with the fewest open connections is written to out_path (BUILDER-B, B-310)
    backends.adopt_raw(board_path, raw_path, out_path, nets=None, protected=None, rules=None, layer_plan=None,
                       time_limit_s=600.0, log_path=None, name="raw") -> dict
                                the adoption gate on a board a router returned EARLIER (its raw result, kept
                                by a benchmark run): the same gate as at the end of run() (BUILDER-B, B-312)

A backend works on a COPY and returns a board file; whether its result is adopted is decided by pcbx's own gate,
never by the backend (CASE-035). Modules whose name starts with "_" are helpers, not backends.
"""
from __future__ import annotations

import importlib
import pkgutil
from types import ModuleType
from typing import List

REQUIRED = ("NAME", "LICENSE", "available", "run")


class BackendError(Exception):
    """A backend that does not exist or does not keep the contract."""


def names() -> List[str]:
    found = sorted(info.name for info in pkgutil.iter_modules(__path__) if not info.name.startswith("_"))
    return [name for name in found if name == "own"] + [name for name in found if name != "own"]


def load(name: str) -> ModuleType:
    if name not in names():
        raise BackendError(f"no routing backend {name!r}; found: {', '.join(names()) or 'none'}")
    try:
        module = importlib.import_module(f"{__name__}.{name}")
    except Exception as error:                               # a broken backend must not take the others down
        raise BackendError(f"backend {name!r} cannot be imported: {type(error).__name__}: {error}") from error
    missing = [attribute for attribute in REQUIRED if not hasattr(module, attribute)]
    if missing:
        raise BackendError(f"backend {name!r} lacks {', '.join(missing)} (swarm/INTERFACES.md section 7)")
    if module.NAME != name:
        raise BackendError(f"backend module {name!r} calls itself {module.NAME!r}: file name and NAME must agree")
    return module


def describe() -> List[dict]:
    rows = []
    for name in names():
        try:
            module = load(name)
            ok, why = module.available()
            rows.append({"name": name, "license": str(module.LICENSE), "available": bool(ok), "why": str(why)})
        except Exception as error:
            rows.append({"name": name, "license": "", "available": False, "why": f"{type(error).__name__}: {error}"})
    return rows


def best(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path=None, names=None,
         judge=None) -> dict:
    """The external backends tried one after the other inside ONE time limit, each in a process of its own; the
    adopted board with the fewest open connections is written to `out_path` (pcbx/route/backends/_best.py,
    task B-310, BUILDER-B). Result: the winner's run() result with 'backend' and 'tried'.
    `judge` (optional; B-318, behind pcbx.improve "L-702"): the engine's own question, put to the WINNER in this
    process (swarm/INTERFACES.md 7). It is handed on only when it is given, so a call without it reaches the
    helper exactly as before.
    The import is made here, so that loading the package costs nothing and cannot go in a circle."""
    from ._best import best as _best
    if judge is None:
        return _best(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, names=names)
    return _best(board_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, names=names,
                 judge=judge)


def adopt_raw(board_path, raw_path, out_path, nets=None, protected=None, rules=None, layer_plan=None,
              time_limit_s=600.0, log_path=None, name="raw") -> dict:
    """The adoption gate on a board a router returned earlier (pcbx/route/backends/_adopt.py, task B-312,
    BUILDER-B; decision D-145). `board_path`: the input of the row with its project files beside it; `raw_path`:
    the board as the router's call left it BEFORE the gate (a run's `raw/` folder). The new copper is found by
    comparing the two (uuids the input lacks), the gate runs exactly as at the end of a backend's run()
    (`_adopt.conclude`); the adopted board goes to `out_path` or nothing does; neither input file is written.
    Result: the dict of a backend's run() with 'backend': name.
    The import is made here, so that loading the package costs nothing and cannot go in a circle."""
    from ._adopt import adopt_raw as _adopt_raw
    return _adopt_raw(board_path, raw_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path, name)
