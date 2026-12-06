"""
pcbx.checker.limits - the numbers the judge uses, read from the FROZEN knowledge snapshot.

ACCEPTANCE.md section 6: "Limits come from knowledge/hard_rules.yaml and knowledge/preferences.yaml as they stand
in the frozen copy bench/frozen/knowledge_snapshot/ (later changes of the knowledge base do not change the
judge)." Every check takes its limit through this module, never from knowledge/ directly.

    limits.hard_param("HR-SI-03", "max_parallel_mm")      -> 3.0
    limits.pref("placement", "distances_mm", "decoupling_to_pin_max")   -> 1.0
    limits.net_class("high_speed")                        -> {"fast": True, "sensitive": False, "noisy": True, "via_budget": 2, ...}
    limits.fast_classes() / sensitive_classes() / noisy_classes()
    limits.source()                                       -> "bench/frozen/knowledge_snapshot" (written into check.json)

If the snapshot folder is missing (somebody copied pcbx/ alone) the live knowledge/ folder is read instead and
source() says so: the result is then not a judge's result.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from .. import ROOT

SNAPSHOT = ROOT / "bench" / "frozen" / "knowledge_snapshot"
LIVE = ROOT / "knowledge"

# The eleven classes of the task brief, in the order of preferences.yaml net_classes.
NET_CLASSES = ("gnd", "power_rail", "high_current", "switch_node", "gate_drive", "current_sense", "analog",
               "clock_crystal", "high_speed", "diff_pair", "slow_digital")

_cache: Optional[dict] = None


def _folder() -> Path:
    return SNAPSHOT if (SNAPSHOT / "hard_rules.yaml").is_file() and (SNAPSHOT / "preferences.yaml").is_file() else LIVE


def _load() -> dict:
    global _cache
    if _cache is None:
        folder = _folder()
        with open(folder / "hard_rules.yaml", "r", encoding="utf-8") as handle:
            hard = {rule["id"]: rule for rule in yaml.safe_load(handle)["rules"]}
        with open(folder / "preferences.yaml", "r", encoding="utf-8") as handle:
            prefs = yaml.safe_load(handle)
        _cache = {"hard": hard, "pref": prefs, "folder": folder}
    return _cache


def source() -> str:
    """Where the limits came from, relative to ES."""
    folder = _load()["folder"]
    try:
        return folder.relative_to(ROOT).as_posix()
    except ValueError:
        return str(folder)


def is_frozen() -> bool:
    return _load()["folder"] == SNAPSHOT


def hard_rule(rule_id: str) -> dict:
    return _load()["hard"][rule_id]


def hard_rules() -> Dict[str, dict]:
    return _load()["hard"]


def hard_param(rule_id: str, name: str, default: Any = None) -> Any:
    """A numeric parameter of a hard rule. A missing rule or parameter raises KeyError unless `default` is given."""
    try:
        return _load()["hard"][rule_id]["params"][name]
    except KeyError:
        if default is not None:
            return default
        raise


def pref(*keys: str, default: Any = None) -> Any:
    """A value of preferences.yaml by its path of keys."""
    node: Any = _load()["pref"]
    for key in keys:
        if not isinstance(node, dict) or key not in node:
            if default is not None:
                return default
            raise KeyError("preferences.yaml: " + " / ".join(keys))
        node = node[key]
    return node


def net_class(name: str) -> dict:
    return _load()["pref"]["net_classes"][name]


def fast_classes() -> List[str]:
    """clock_crystal, high_speed, diff_pair: the "fast nets" of ACCEPTANCE.md section 6."""
    return [name for name, entry in _load()["pref"]["net_classes"].items() if entry.get("fast")]


def sensitive_classes() -> List[str]:
    return [name for name, entry in _load()["pref"]["net_classes"].items() if entry.get("sensitive")]


def noisy_classes() -> List[str]:
    return [name for name, entry in _load()["pref"]["net_classes"].items() if entry.get("noisy")]


def via_budget(class_name: str) -> Optional[int]:
    """Via budget of a net class (None = no budget: supply and ground nets)."""
    return _load()["pref"]["net_classes"].get(class_name, {}).get("via_budget")
