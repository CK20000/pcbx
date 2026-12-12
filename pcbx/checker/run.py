"""
pcbx.checker.run - all checks on one board, the check.json writer and the entry behind `python -m pcbx check`.

    check = pcbx.checker.run(board_path, classes, currents, out_dir, reference=None, layer_plan=None, before=None)
    code  = pcbx.checker.cli_check(["board.kicad_pcb", "--classes", "classes.json", "--out", "dir"])

check.json (swarm/INTERFACES.md section 5.8) is what the frozen bench/score.py reads: per check its id,
`applicable` and the items with `pass`. A check that is not implemented yet is NOT listed (the scorer counts a
missing check as "not reported", never as passed) and the file says "complete": false.

With `before` (the input board of the run that made the result) the hard-rule gate runs too: `hard_rules` has one
entry per gate rule and `gate` says what the run laid, what it broke and what it inherited (pcbx.checker.gate).

Exit codes (CASE-004): 0 every check passed, 1 at least one failed (a result), 2 the checker could not run.

This module is callable: `pcbx.checker.run(...)` is the function `run` below (the package attribute `run` is this
module, so `pcbx.checker.run.cli_check` works as well).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import shutil
import sys
import time
import types
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .. import ROOT
from . import EXIT_CANNOT_RUN, EXIT_FAIL, EXIT_PASS, CheckerError, __version__, drc, limits

# id -> (name, critical) in the order of ACCEPTANCE.md section 6
CATALOGUE = {
    "E1": ("ground under fast nets", True),
    "E2": ("fast nets on layers without a reference", True),
    "E3": ("parallel runs on adjacent signal layers", True),
    "E4": ("decoupling distance", False),
    "E5": ("crystal", True),
    "E6": ("sensitive parts away from noisy copper", False),
    "E7": ("converter switch node and hot loop", False),
    "E8": ("commutation loop", True),
    "E9": ("Kelvin sense", True),
    "E10": ("track width for the current", True),
    "E11": ("vias for the current", False),
    "E12": ("power rail in one piece", True),
    "E13": ("ground pours on signal layers", False),
    "E14": ("return via at a layer change", False),
    "E15": ("manufacturing", False),
    "E16": ("route quality", False),
    "E17": ("gate-drive parts at the FET", False),
    "E18": ("signals across a ground split", False),
    "E19": ("switching parts under the controller", False),
    "E20": ("bus length targets", False),
    "E21": ("escape (diagnostic)", False),
}
# modules that implement checks: each has CHECKS = {"E1": function(context) -> check entry}
CHECK_MODULES = ("checks_si", "checks_place", "checks_power", "checks_current", "checks_misc")


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def relative(path) -> Optional[str]:
    """A path as text, relative to ES when it lies inside (paths in files: INTERFACES section 5)."""
    if path is None:
        return None
    path = Path(path)
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def implemented() -> Dict[str, Callable]:
    """{check id: function} of every check that exists in this version of the checker."""
    found: Dict[str, Callable] = {}
    for name in CHECK_MODULES:
        try:
            module = importlib.import_module(f"{__package__}.{name}")
        except ModuleNotFoundError as error:
            if error.name and error.name.endswith(name):
                continue                         # the module is not written yet
            raise
        found.update(getattr(module, "CHECKS", {}))
    return {check_id: found[check_id] for check_id in CATALOGUE if check_id in found}


def run(board_path, classes=None, currents=None, out_dir=None, reference=None, layer_plan=None, before=None,
        new_items=None, moved_parts=(), declared_regions=(), keep_work: bool = False, only=None, planes=None,
        profile=None) -> dict:
    """Judge one board: KiCad's DRC after a fill, then every engineering check of ACCEPTANCE.md section 6.

    board_path   the .kicad_pcb to judge (never written; KiCad works on a copy)
    classes      classes.json of the judge inputs (path or dict); None: checks that need classes have no item
    currents     currents.json / currents.yaml of the judge inputs (path or dict); None: no net has a current
    out_dir      where check.json is written (and the scratch of this run, removed afterwards)
    reference    check.json of the human original of the board: the "human reference" limits
    layer_plan   layer_plan.json: accepted and named in check.json, read by NO check (ACCEPTANCE_NOTES N-021a: the
                 power layers of E12 are found on the board itself, never taken from the engine's plan)
    planes       planes.json of the judge inputs: the ground plane layers of the board (ACCEPTANCE_NOTES.md N-001);
                 default: planes.json in the folder of `classes`; without one the judged board itself is measured
    before       the input board of the run that produced `board_path`: fills `hard_rules` (the gate's verdict).
                 The result is then judged under the project of that input (its rules file and net classes), as
                 bench/score.py judges it; what the run laid and moved is found by comparing the two boards
                 (new_items / moved_parts / declared_regions: what the caller names in addition)
    profile      the manufacturing profile the board is judged under in the gate: a profile.json of the judge
                 inputs (path or content), a profile name, or None: profile.json in the folder of `classes` when
                 there is one (the owner's profile for the board is a judge input), else the default profile
    only         iterable of check ids to run (tests); default all implemented checks

    Returns the content of check.json. Raises CheckerError when the board cannot be judged at all.
    """
    started = time.time()
    board_path = Path(board_path)
    if out_dir is None:
        raise CheckerError("pcbx.checker.run needs an output folder (out_dir)")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "check_work"
    if before is not None and not Path(before).is_file():
        raise CheckerError(f"no board file {before} (the input of the run)")
    result = drc.run(board_path, parity=True, refill=True, work_dir=work / "result" if before is not None else work,
                     context_of=before)
    before_result = None
    try:
        checks: List[dict] = []
        functions = implemented()
        context = None
        listed_opens = None
        if functions:
            from .context import Context
            context = Context(board_path=board_path, filled_board=result["filled_board"], drc=result,
                              classes=classes, currents=currents, reference=reference, layer_plan=layer_plan,
                              planes=planes, rules_from=before)
            if result["capped"]["unconnected"]:
                # KiCad's list of unconnected items is cut off (N-018): which net is open is read from the copper
                from .checks_current import open_connections
                listed_opens = result["unconnected_by_net"]
                result["unconnected_by_net"] = open_connections(context)
            for check_id, function in functions.items():
                if only is not None and check_id not in only:
                    continue
                entry = function(context)
                name, critical = CATALOGUE[check_id]
                entry = {"id": check_id, "name": entry.get("name", name), "critical": critical,
                         "applicable": bool(entry.get("items")), **{k: v for k, v in entry.items()
                                                                    if k not in ("id", "name", "applicable")}}
                checks.append(entry)
        hard_rules: List[dict] = []
        gate_part = None
        if before is not None:
            from . import gate as gate_module
            gate_part = {"ok": None, "input": relative(before), "input_sha256": sha256_of(before)}
            if profile is None and context is not None and context.classes_path is not None:
                beside = context.classes_path.parent / "profile.json"
                if beside.is_file():
                    profile = beside                  # the judge input of the board
            gate_part["profile_from"] = (relative(profile) if isinstance(profile, (str, Path))
                                         and str(profile).lower().endswith(".json") else
                                         "given by the caller" if profile is not None else "the default profile")
            try:
                before_result = drc.run(before, parity=False, refill=True, work_dir=work / "input")
                verdict = gate_module.gate(before, board_path, classes, currents, new_items or {},
                                           moved_parts=moved_parts, declared_regions=declared_regions,
                                           profile=profile, before_drc=before_result, after_drc=result,
                                           after_checks=checks, planes=planes, after_context=context)
            except CheckerError:
                raise                                 # a wrong input (an unknown profile, no such board)
            except Exception as error:                # noqa: BLE001 - the checks above are what is scored
                # the gate could not run on this pair of boards: said here, and check.json is written all the same
                gate_part["error"] = f"{type(error).__name__}: {str(error).splitlines()[0][:300] if str(error) else ''}"
            else:
                hard_rules = verdict["hard_rules"]
                gate_part.update({
                    "ok": verdict["ok"], "profile": verdict["profile"], "changes": verdict["changes"],
                    "breaks": verdict["breaks"], "not_judged": verdict["not_judged"],
                    "inherited": verdict["inherited"][:60], "inherited_total": verdict["inherited_total"],
                    "drc": verdict["drc"], "new_open_nets": verdict["new_open_nets"],
                    "regions_changed": verdict["regions_changed"],
                    # HR-SI-08 after the owner's decision (N-023): the necks of the regions as judged, the vias of
                    # other nets that pass through zones, and - with no effect on the verdict - the numbers of the
                    # rule as it was written before (N-023e)
                    "region_necks": verdict.get("region_necks"),
                    "vias_through_zones": verdict.get("vias_through_zones"),
                    "literal_rule": verdict.get("literal_rule"),
                    # N-023f: what the supply zones lost outside the antipads of the run's vias (a cut breaks the
                    # rule); N-023g: the ground plane layers of the judge inputs as they are in the result
                    "zone_cuts": verdict.get("zone_cuts"),
                    "ground_planes": verdict.get("ground_planes"),
                    "declared_regions": [str(entry) for entry in declared_regions or ()]})
        items = sum(len(c["items"]) for c in checks)
        passed = sum(1 for c in checks for item in c["items"] if item.get("pass") is True)
        check = {
            "schema": 1, "board": relative(board_path), "board_sha256": sha256_of(board_path),
            "checker_version": __version__, "generated": now(),
            "complete": set(CATALOGUE) - {"E21"} <= {c["id"] for c in checks},
            "checks_missing": [check_id for check_id in CATALOGUE if check_id not in functions],
            "limits_from": limits.source(),
            "judge_inputs": context.judge_inputs() if context is not None else {
                "classes": relative(classes) if isinstance(classes, (str, Path)) else None, "classes_sha256": None,
                "currents": relative(currents) if isinstance(currents, (str, Path)) else None,
                "currents_sha256": None,
                "reference": relative(reference) if isinstance(reference, (str, Path)) else None},
            "kicad": {"errors": result["errors"], "errors_by_type": result["errors_by_type"],
                      "scored_errors": result["scored_errors"],
                      "unconnected": result["unconnected"], "unconnected_by_net": result["unconnected_by_net"],
                      "parity": result["parity"], "warnings": result["warnings"],
                      "zones": result["zones"], "zones_filled": result["zones_filled"],
                      "version": result["kicad_version"],
                      # N-018: KiCad lists at most 499 unconnected items and 199 (clearance: 499) violations of
                      # a type. At a cap the number means "at least"; the opens per net then come from the copper
                      "capped": result["capped"],
                      "unconnected_counted": (sum(result["unconnected_by_net"].values())
                                              if listed_opens is not None else result["unconnected"]),
                      "unconnected_by_net_from": ("the copper itself (KiCad's list is cut off: N-018)"
                                                  if listed_opens is not None else "KiCad's list"),
                      "judged_under": relative(before) if before is not None else relative(board_path)},
            # N-001b: with `union`, the set HR-PWR-01 and HR-SI-01 were judged with, beside plane_layers and measured_here
            "planes": context.planes_report(union=True) if context is not None else None,
            "checks": checks,
            "hard_rules": hard_rules,
            "gate": gate_part,
            "totals": {"items": items, "passed": passed},
            "seconds": round(time.time() - started, 1),
        }
        (out_dir / "check.json").write_text(json.dumps(check, indent=1, ensure_ascii=False, default=str),
                                            encoding="utf-8")
        return check
    finally:
        if not keep_work:
            shutil.rmtree(work, ignore_errors=True)


def verdict_of(check: dict) -> int:
    """Exit code of a finished check: 0 when KiCad reports no error and no open connection, every item of every
    check passes and no hard rule is broken; otherwise 1."""
    kicad_part = check.get("kicad", {})
    if kicad_part.get("errors") or kicad_part.get("unconnected"):
        return EXIT_FAIL
    if check["totals"]["passed"] != check["totals"]["items"]:
        return EXIT_FAIL
    if any(rule.get("status") == "fail" for rule in check.get("hard_rules", [])):
        return EXIT_FAIL
    return EXIT_PASS


def summary_lines(check: dict) -> List[str]:
    """What `pcbx check` prints: counts only (never a report or a board)."""
    kicad_part = check["kicad"]
    lines = [f"board   {check['board']}",
             f"KiCad   {kicad_part['version']}: {kicad_part['errors']} errors, {kicad_part['unconnected']} unconnected, "
             f"parity {kicad_part['parity']}"]
    for entry in check["checks"]:
        if not entry["items"]:
            lines.append(f"{entry['id']:<4} {entry['name']}: not applicable")
            continue
        passed = sum(1 for item in entry["items"] if item.get("pass") is True)
        lines.append(f"{entry['id']:<4} {entry['name']}: {passed}/{len(entry['items'])}")
    for finding in (check.get("planes") or {}).get("findings", []):
        lines.append("finding: " + finding)
    broken = [rule["id"] for rule in check.get("hard_rules", []) if rule.get("status") == "fail"]
    if check.get("hard_rules"):
        judged = sum(1 for rule in check["hard_rules"] if rule.get("status") != "not_applicable")
        lines.append(f"hard rules ({judged} of {len(check['hard_rules'])} apply) broken: "
                     + (", ".join(broken) if broken else "none"))
        for rule in check["hard_rules"]:
            if rule.get("status") == "fail":
                lines.append(f"  {rule['id']}: {rule.get('detail', '')[:230]}")
    gate_part = check.get("gate") or {}
    if gate_part.get("error"):
        lines.append("the hard-rule gate could not run: " + gate_part["error"])
    for entry in gate_part.get("not_judged") or []:
        lines.append(f"  {entry['rule']}: {entry['detail'][:230]}")
    if (kicad_part.get("capped") or {}).get("unconnected"):
        lines.append(f"KiCad's list of unconnected items is cut off at {kicad_part['unconnected']}: "
                     f"{kicad_part.get('unconnected_counted')} open connections counted from the copper (N-018)")
    if (kicad_part.get("capped") or {}).get("types"):
        lines.append("error counts at the cap of KiCad's report (at least): "
                     + ", ".join(kicad_part["capped"]["types"]))
    if check.get("checks_missing"):
        lines.append("checks not in this version of the checker: " + ", ".join(check["checks_missing"]))
    lines.append(f"TOTAL   {check['totals']['passed']}/{check['totals']['items']}")
    return lines


# --------------------------------------------------------------------------------------------- command line
def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pcbx check", description="Judge a board: KiCad DRC after a zone fill "
                                     "and the engineering checks of ACCEPTANCE.md section 6. Writes check.json.")
    parser.add_argument("target", help="project.kicad_pro or board.kicad_pcb")
    parser.add_argument("--out", help="output folder (default: <project folder>/pcbx_out/check_<date>_<time>/)")
    parser.add_argument("--classes", help="classes.json (default: classes.json beside the board, if there is one)")
    parser.add_argument("--currents", help="currents.yaml or currents.json (default: beside the board)")
    parser.add_argument("--reference", help="check.json of the human original (limits 'the human reference')")
    parser.add_argument("--before", help="the input board of the run: fills the hard-rule section (the result is "
                                         "then judged under the rules of that input)")
    parser.add_argument("--profile", help="manufacturing profile of the hard-rule gate: a profile.json or a profile "
                                          "name (default: profile.json in the folder of --classes, else jlcpcb)")
    parser.add_argument("--layer-plan", dest="layer_plan", help="layer_plan.json (no check reads it: the judge "
                                                                "finds the layers on the board itself)")
    parser.add_argument("--planes", help="planes.json: the ground plane layers of the board (judge input; default: "
                                         "planes.json in the folder of --classes)")
    parser.add_argument("--escape", action="store_true", help="also run the diagnostic escape check E21")
    parser.add_argument("--quiet", action="store_true", help="print nothing but errors")
    return parser


def _board_of(target: str) -> Path:
    path = Path(target)
    if path.is_dir():
        boards = sorted(path.glob("*.kicad_pcb"))
        if len(boards) != 1:
            raise CheckerError(f"{path} holds {len(boards)} boards: name the .kicad_pcb or the .kicad_pro")
        return boards[0]
    if path.suffix.lower() in (".kicad_pro", ".kicad_sch"):
        path = path.with_suffix(".kicad_pcb")
    if path.suffix.lower() != ".kicad_pcb":
        raise CheckerError(f"not a KiCad project or board: {target}")
    if not path.is_file():
        raise CheckerError(f"no board file {path}")
    return path


def _beside(board: Path, names) -> Optional[Path]:
    for name in names:
        candidate = board.parent / name
        if candidate.is_file():
            return candidate
    return None


def cli_check(args=None) -> int:
    """The command `pcbx check`. `args`: the argument list after `check`, or an argparse.Namespace with the
    attributes target (or project / board / path), out, classes, currents, reference, before, layer_plan,
    escape. Returns 0, 1 or 2; a bad input gives one line on stderr and 2, never a traceback."""
    try:
        if args is None:
            args = sys.argv[1:]
        if isinstance(args, argparse.Namespace):
            values = vars(args)
            target = next((values[key] for key in ("target", "project", "board", "path", "input")
                           if values.get(key)), None)
            if target is None:
                raise CheckerError("pcbx check: no project or board given")
            options = argparse.Namespace(
                target=str(target), out=values.get("out"), classes=values.get("classes"),
                currents=values.get("currents"), reference=values.get("reference"), before=values.get("before"),
                layer_plan=values.get("layer_plan"), escape=bool(values.get("escape")),
                quiet=bool(values.get("quiet")), planes=values.get("planes"), profile=values.get("profile"))
        else:
            try:
                options = _parser().parse_args(list(args))
            except SystemExit as stop:               # argparse printed its own message
                return EXIT_PASS if stop.code == 0 else EXIT_CANNOT_RUN
        board = _board_of(options.target)
        for label in ("classes", "currents", "reference", "before", "layer_plan", "planes"):
            value = getattr(options, label)
            if value and not Path(value).is_file():
                raise CheckerError(f"--{label.replace('_', '-')}: no file {value}")
        if options.profile and str(options.profile).lower().endswith(".json") and not Path(options.profile).is_file():
            raise CheckerError(f"--profile: no file {options.profile}")
        classes = options.classes or _beside(board, ("classes.json",))
        currents = options.currents or _beside(board, ("currents.json", "currents.yaml"))
        layer_plan = options.layer_plan or _beside(board, ("layer_plan.json",))
        out_dir = Path(options.out) if options.out else (
            board.parent / "pcbx_out" / f"check_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
        only = None if options.escape else [check_id for check_id in CATALOGUE if check_id != "E21"]
        check = run(board, classes, currents, out_dir, reference=options.reference, layer_plan=layer_plan,
                    before=options.before, only=only, planes=options.planes, profile=options.profile)
        if not options.quiet:
            print("\n".join(summary_lines(check)))
            print(f"check.json: {relative(out_dir / 'check.json')}")
        return verdict_of(check)
    except CheckerError as error:
        print(f"pcbx check: {str(error).splitlines()[0][:400]}", file=sys.stderr)
        return EXIT_CANNOT_RUN
    except (OSError, ValueError, KeyError, PermissionError) as error:
        print(f"pcbx check: could not run ({type(error).__name__}: {str(error).splitlines()[0][:300] if str(error) else ''})",
              file=sys.stderr)
        return EXIT_CANNOT_RUN


# `pcbx.checker.run(...)` must be the function although `pcbx.checker.run` is this module: make the module callable.
class _CallableModule(types.ModuleType):
    def __call__(self, *args, **kwargs):
        return run(*args, **kwargs)


sys.modules[__name__].__class__ = _CallableModule
