"""
pcbx.improve - the switches of the improvement loop (SHARED module: v1 - only the coordinator edits it; v2 -
BUILDER-C's, by the coordinator's word of 2026-12-07 01:00).

One loop task (L-7xx) is ONE change, and the full benchmark that judges it must see exactly the kept changes plus
the one under test. Three BUILDERs work on loop tasks at the same time, so a change stays behind a switch until
the coordinator has kept it:

    from pcbx import improve

    if improve.on("L-703"):
        ...the new behaviour...
    else:
        ...the behaviour of the kept state...

A change of v2 has a NAME instead of a loop task's number: V2-<NAME> in capitals, digits and dashes
(`improve.on("V2-OUTLINE-FP")`; the form is the one tools/swarm.py asks of `done --switch`, task C-006). The move
script writes it into `kept`. With no V2 switch kept or tried the engine is v1.0.0.

    improve.on(change_id) -> bool     True when the id is in `kept` of knowledge/improvements.yaml, or named in the
                                      environment variable PCBX_TRY of this process (comma separated)
    improve.active() -> {"kept": [...], "trying": [...]}       what is in force in this process (for run.json)
    improve.used() -> [...]                                    the switches this process really asked for
    improve.apply_overrides(tree, section) -> [ids]            used by pcbx.knowledge: values of preferences.yaml /
                                                               recovery.yaml that an active change replaces

A change that is only a number of the knowledge base (a weight, a cost, the order of recovery steps) needs no code:
its BUILDER sends the override to the coordinator, who writes it under `overrides` of knowledge/improvements.yaml:

    overrides:
      L-704:
        preferences:
          weights.via: 25              # dotted path to a value that EXISTS in preferences.yaml (lists by index)

With every switch off (no id kept, PCBX_TRY empty) pcbx behaves as if this module did not exist. The judge
(pcbx.checker, bench/score.py) never reads it: its limits come from the frozen knowledge snapshot.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List

import yaml

from . import ROOT

FILE = ROOT / "knowledge" / "improvements.yaml"
ENV_TRY = "PCBX_TRY"
ENV_FILE = "PCBX_IMPROVEMENTS_FILE"          # tests point this at a scratch file
# the id of a loop task of v1 (L-701), or the name of a v2 change (V2-OUTLINE-FP: the form of tools/swarm.py, C-006)
ID_FORM = re.compile(r"^(?:L-\d+|V2-[A-Z0-9][A-Z0-9-]{1,30})$")
SECTIONS = ("preferences", "recovery")

_state = None
_used: List[str] = []


class ImprovementError(Exception):
    """A switch id or an override that is not well formed."""


def _path() -> Path:
    return Path(os.environ[ENV_FILE]) if os.environ.get(ENV_FILE) else FILE


def reload() -> dict:
    """Read knowledge/improvements.yaml again (a missing file means: nothing kept, no override)."""
    global _state
    path = _path()
    raw = {}
    if path.is_file():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    _state = {"kept": [str(i) for i in raw.get("kept") or []],
              "reverted": [str(i) for i in raw.get("reverted") or []],
              "overrides": raw.get("overrides") or {},
              "path": str(path)}
    return _state


def _loaded() -> dict:
    if _state is None or _state["path"] != str(_path()):
        reload()
    return _state


def trying() -> List[str]:
    return [part.strip() for part in os.environ.get(ENV_TRY, "").split(",") if part.strip()]


def active() -> Dict[str, List[str]]:
    return {"kept": list(_loaded()["kept"]), "trying": trying()}


def on(change_id: str) -> bool:
    if not ID_FORM.match(str(change_id)):
        raise ImprovementError(f"a switch is the id of a loop task (L-701) or the name of a v2 change (V2-NAME), "
                               f"not {change_id!r}")
    if change_id not in _used:
        _used.append(change_id)
    return change_id in _loaded()["kept"] or change_id in trying()


def used() -> List[str]:
    return list(_used)


def _set(tree, dotted: str, value, where: str) -> None:
    parts = dotted.split(".")
    node = tree
    for depth, part in enumerate(parts):
        last = depth == len(parts) - 1
        if isinstance(node, list):
            if not part.lstrip("-").isdigit() or not -len(node) <= int(part) < len(node):
                raise ImprovementError(f"{where}: '{dotted}' - no item {part} in a list of {len(node)}")
            key = int(part)
        elif isinstance(node, dict):
            if part not in node:
                raise ImprovementError(f"{where}: '{dotted}' - there is no '{part}' (an override replaces an existing value)")
            key = part
        else:
            raise ImprovementError(f"{where}: '{dotted}' - '{part}' is below a plain value")
        if last:
            node[key] = value
        else:
            node = node[key]


def apply_overrides(tree, section: str) -> List[str]:
    """Replace values of `tree` (the loaded preferences or recovery data) by those of the active changes: first the
    kept ones in the order they were kept, then the ones under test. Returns the ids that changed something."""
    if section not in SECTIONS:
        raise ImprovementError(f"unknown section {section!r}")
    state = _loaded()
    changed = []
    for change_id in list(state["kept"]) + [i for i in trying() if i not in state["kept"]]:
        values = (state["overrides"].get(change_id) or {}).get(section) or {}
        for dotted, value in values.items():
            _set(tree, str(dotted), value, f"improvements.yaml {change_id} {section}")
        if values:
            changed.append(change_id)
    return changed


def problems() -> List[str]:
    """Form errors of knowledge/improvements.yaml (empty list = fine)."""
    found = []
    state = reload()
    for name in ("kept", "reverted"):
        for change_id in state[name]:
            if not ID_FORM.match(change_id):
                found.append(f"improvements.yaml {name}: {change_id!r} is not a loop task id")
    for change_id in set(state["kept"]) & set(state["reverted"]):
        found.append(f"improvements.yaml: {change_id} is both kept and reverted")
    for change_id, sections in state["overrides"].items():
        if not ID_FORM.match(str(change_id)):
            found.append(f"improvements.yaml overrides: {change_id!r} is not a loop task id")
        for section in sections or {}:
            if section not in SECTIONS:
                found.append(f"improvements.yaml overrides {change_id}: unknown section {section!r}")
    return found
