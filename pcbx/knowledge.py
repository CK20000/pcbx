"""
pcbx.knowledge - loads the knowledge base (knowledge/*.yaml) and checks its form.

    kb = knowledge.load()
    kb.hard["HR-SI-03"]["params"]["max_parallel_mm"]        # 3.0
    kb.pref["routing"]["cost_per_net"]["via"]                # 2.0
    kb.recovery["recipes"]["end_boxed_in"]                   # ordered steps
    kb.cases                                                 # list of case dicts
    knowledge.problems()                                     # [] when every entry has an id, a source, valid fields

The files are data the owner maintains (knowledge/README.md). Only the coordinator edits them.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import yaml

from . import ROOT, improve

# roles that may own the test of a case (owner's swarm change of 2026-12-01: three BUILDERs, two CHECKERs)
CASE_OWNERS = ("COORDINATOR", "BUILDER-A", "BUILDER-B", "BUILDER-C", "CHECKER-V", "CHECKER-B")

FOLDER = ROOT / "knowledge"
JUDGED_ON = ("new_copper", "moved_parts", "no_regress", "process", "model")
NET_CLASSES = ("gnd", "power_rail", "high_current", "switch_node", "gate_drive", "current_sense", "analog",
               "clock_crystal", "high_speed", "diff_pair", "slow_digital")


@dataclass
class Knowledge:
    hard: Dict[str, dict]
    pref: dict
    recovery: dict
    cases: List[dict]

    def hard_param(self, rule_id: str, name: str):
        return self.hard[rule_id]["params"][name]

    @property
    def fast_classes(self) -> List[str]:
        return [name for name, entry in self.pref["net_classes"].items() if entry.get("fast")]

    @property
    def sensitive_classes(self) -> List[str]:
        return [name for name, entry in self.pref["net_classes"].items() if entry.get("sensitive")]

    @property
    def noisy_classes(self) -> List[str]:
        return [name for name, entry in self.pref["net_classes"].items() if entry.get("noisy")]


_cache = None
_cache_key = None


def _read(name: str):
    with open(FOLDER / name, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load(refresh: bool = False) -> Knowledge:
    """The knowledge base as the engine uses it: preferences and recovery with the values that the kept changes of
    the improvement loop (and the one under test, PCBX_TRY) replace - see pcbx.improve. Hard rules never change."""
    global _cache, _cache_key
    if refresh:
        improve.reload()
    in_force = improve.active()
    key = (tuple(in_force["kept"]), tuple(in_force["trying"]))
    if _cache is None or refresh or key != _cache_key:
        hard = {rule["id"]: rule for rule in _read("hard_rules.yaml")["rules"]}
        cases = [yaml.safe_load(path.read_text(encoding="utf-8")) for path in sorted((FOLDER / "cases").glob("case_*.yaml"))]
        pref, recovery = _read("preferences.yaml"), _read("recovery.yaml")
        improve.apply_overrides(pref, "preferences")
        improve.apply_overrides(recovery, "recovery")
        _cache = Knowledge(hard=hard, pref=pref, recovery=recovery, cases=cases)
        _cache_key = key
    return _cache


def problems() -> List[str]:
    """Form errors of the knowledge base (empty list = fine). Used by tests/test_knowledge.py."""
    found: List[str] = list(improve.problems())
    raw = _read("hard_rules.yaml")
    ids = [rule.get("id") for rule in raw["rules"]]
    for rule_id in {i for i in ids if ids.count(i) > 1}:
        found.append(f"hard rule id used twice: {rule_id}")
    for rule in raw["rules"]:
        rid = rule.get("id", "?")
        for key in ("id", "title", "rule", "judged_on", "origin", "source"):
            if not rule.get(key):
                found.append(f"{rid}: missing '{key}'")
        if rule.get("judged_on") not in JUDGED_ON:
            found.append(f"{rid}: judged_on must be one of {JUDGED_ON}")
        if rule.get("origin") not in ("notes", "cited"):
            found.append(f"{rid}: origin must be 'notes' or 'cited'")
        if rule.get("judged_on") in ("new_copper", "moved_parts", "no_regress") and not rule.get("check"):
            found.append(f"{rid}: a rule measured on a board needs a 'check' id")
        for source in rule.get("source", []):
            path = str(source).split(":")[0].split(" ")[0].split("#")[0]
            if path.startswith(("sources/", "docs/", "knowledge/")) and not (ROOT / path).exists():
                found.append(f"{rid}: source file not found: {path}")
    kb = load(refresh=True)
    if tuple(kb.pref["net_classes"]) != NET_CLASSES:
        found.append("preferences.yaml: net_classes must be exactly the eleven classes of the task brief, in order")
    recipes, classes = kb.recovery["recipes"], kb.recovery["blocker_classes"]
    for name in recipes:
        if name not in classes:
            found.append(f"recovery.yaml: recipe '{name}' has no blocker class")
        steps = [step.get("step") for step in recipes[name]]
        if steps != list(range(1, len(steps) + 1)):
            found.append(f"recovery.yaml: steps of '{name}' are not numbered 1..n")
        for step in recipes[name]:
            if not step.get("source") or not step.get("do"):
                found.append(f"recovery.yaml: a step of '{name}' has no 'do' or no 'source'")
    seen = set()
    for case in kb.cases:
        cid = case.get("id", "?")
        if cid in seen:
            found.append(f"case id used twice: {cid}")
        seen.add(cid)
        for key in ("title", "failure", "fix", "lesson", "source", "test"):
            if not case.get(key):
                found.append(f"{cid}: missing '{key}'")
        test = case.get("test") or {}
        if test.get("owner") not in CASE_OWNERS:
            found.append(f"{cid}: test.owner must be a role")
        for rule_id in case.get("rules", []):
            if rule_id not in kb.hard:
                found.append(f"{cid}: unknown hard rule {rule_id}")
        board = case.get("board")
        if board and not (ROOT / board).exists():
            found.append(f"{cid}: board not found: {board}")
    return found
