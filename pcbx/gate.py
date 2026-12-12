"""
pcbx.gate - the engine asks the judge before a board is published (INTERFACES 4 and 6).

    verdict = gate.judge(before_board, after_board, classes, currents, new_items, moved_parts, ..., planes=...)
    before = gate.before_state(before_board, work_dir)      KiCad's fill and DRC of the input, shared with judge()
    verdict["ok"]        False = the result is refused (exit code 3, no result board)
    verdict["breaks"]    [{"rule": "HR-OUT-03", "detail": "clearance: 0 -> 2"}]
    verdict["kind"]      "gate" (the CHECKER's pcbx.checker.gate) | "drc only"
    verdict["by"]        which code judged

The judge is the CHECKER's `pcbx.checker.gate`, fed with `pcbx.checker.drc.run` of both boards. Where a build has
no gate function, `pcbx.checker.drc.run` + `pcbx.checker.regress.compare_opens` judge ("drc only"); where it has
no checker package at all, KiCad's DRC is run from here (`drc_filled`) and compared per net and per violation
type (HR-OUT-02, HR-OUT-03). In every case KiCad fills the zones and KiCad's DRC decides - the engine never
passes a board on its own word. `covers` and `complete` say which hard rules the judge decided.

Both boards are judged under the rules of the INPUT project: the candidate is staged beside a copy of the input's
.kicad_pro / .kicad_dru, so rules pcbx itself wrote into its working copy cannot change the comparison.

`planes` (owner's rulings D-190 / D-194, ACCEPTANCE_NOTES N-028): the benchmark's judge knows the ground plane
layers of a board from its judge inputs; the engine's own call has none and hands in what its run PROMISED -
{"plane_layers": [...], "frees": False} of pcbx.rules.planes.commitment: each of these layers has to be a ground
plane on the result by the judge's measure, and none of them frees a layer under a crystal. So the engine's last
call is never milder than the benchmark's judge on a plane its own plan relied on.
"""
from __future__ import annotations

import inspect
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Dict, Optional, Sequence

from . import kicad
from .kfile import sha256_of

_NET_IN_DESCRIPTION = re.compile(r"\[(.*)\]")
_before_cache: Dict[tuple, dict] = {}
_KICAD_READS = tuple(kicad.PROJECT_SUFFIXES) + (".kicad_mod",)


def _beside(folder, board_name: str) -> Dict[str, str]:
    """{relative path: sha256} of what KiCad reads beside the board `board_name` in `folder`: project file, rules
    file, schematic sheets, symbol and footprint libraries, library tables. The board itself is left out."""
    folder = Path(folder)
    found: Dict[str, str] = {}
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or (path.parent == folder and path.name == board_name):
            continue
        if path.name in kicad.PROJECT_NAMES or path.suffix.lower() in _KICAD_READS:
            found[path.relative_to(folder).as_posix()] = sha256_of(path)
    return found


def checked_already(checked: Optional[dict], after_board, staged, before: Optional[dict] = None) -> dict:
    """B-318R: may a fill and a check of `after_board` that the caller has made already - a pcbx.checker.drc.run
    result, the adoption gate's own round for a board an external router brought - stand for the judge's own?
    Only where their inputs are the board's as it stands:

      the board   checked["checked"]["sha256"], the sha256 of the bytes that were filled, is the sha256 of
                  `after_board` now; KiCad saw them under the file name the judge stages the board under
      the rules   every file KiCad reads beside the filled copy - project file, rules file, schematic sheets,
                  libraries, library tables - has the sha256 of the same file beside `staged`, the judge's own
                  staging of the INPUT's project; none is missing there and none is more
      the way     KiCad filled the zones for it; it held the board against the schematic where the input has one;
                  it is the KiCad that judged the input: the result and the input's check (`before`) BOTH name
                  their KiCad version and the two are equal
      the files   the filled board and the report are the files the caller's round made: each has the sha256 the
                  result recorded for it (checked["checked"]["filled_sha256"], ["report_sha256"]). The checker's
                  gate reads both again - its Context is built from the filled board, the report is loaded from
                  its file, its refills start from that fill - so files that are merely THERE do not do: a
                  round's folder written again under the same names holds another candidate's copper

    (The last two as CHECKER-V asked for them, 2026-12-04 19:32; `pcbx check` and the benchmark's check of a
    published result never come here - they always fill and check the board themselves.)
    -> {"used": bool, "why": text}; not used = the judge fills and checks the board itself, as always."""
    def no(why: str) -> dict:
        return {"used": False, "why": why}

    try:
        if not isinstance(checked, dict):
            return no("nothing was handed in")
        filled, report = Path(str(checked.get("filled_board") or "")), Path(str(checked.get("report") or ""))
        if not filled.is_file() or not report.is_file():
            return no("the filled board or the report that was handed in is not there any more")
        made_of = checked.get("checked") or {}
        if not made_of.get("sha256"):
            return no("the result does not say which bytes were filled")
        if made_of["sha256"] != sha256_of(after_board):
            return no("other bytes were filled than the board has now")
        for key, path, what in (("filled_sha256", filled, "the filled board"), ("report_sha256", report, "the report")):
            if not made_of.get(key):
                return no(f"{what} is not the file that was checked: the result does not name its sha256")
            if made_of[key] != sha256_of(path):
                return no(f"{what} is not the file that was checked: it has other bytes now")
        staged = Path(staged)
        if filled.name != staged.name:
            return no(f"KiCad saw the board as {filled.name}, the judge stages it as {staged.name}")
        if not checked.get("refilled"):
            return no("the zones were not filled for it")
        has_schematic = (staged.parent / f"{staged.stem}.kicad_sch").is_file()
        if has_schematic and checked.get("parity") is None:
            return no("it was checked without the schematic parity")
        version, made_by = (before or {}).get("kicad_version"), checked.get("kicad_version")
        if not made_by:
            return no("the result does not name the KiCad that made it")
        if not version:
            return no("the check of the input does not name its KiCad")
        if made_by != version:
            return no(f"KiCad {made_by} made it, KiCad {version} judged the input")
        ours, theirs = _beside(staged.parent, staged.name), _beside(filled.parent, filled.name)
        if ours != theirs:
            other = sorted(name for name in set(ours) | set(theirs) if ours.get(name) != theirs.get(name))
            return no(f"{len(other)} project file(s) beside the filled copy are not the input's: " + ", ".join(other[:4]))
        return {"used": True, "why": f"the sha256 of the board ({made_of['sha256'][:12]}) and of {len(ours)} project "
                                     f"file(s) are the judge's own; the filled board and the report are the files "
                                     f"that were checked; filled, with{'' if has_schematic else 'out'} parity, by "
                                     f"KiCad {version}"}
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        return no(f"it could not be read ({type(error).__name__}: {str(error).strip()[:120]})")


def net_of_item(description: str) -> str:
    """The net KiCad names in a DRC item: 'Pad 1 [+9V] of R1 on F.Cu' -> '+9V' ('' when it names none)."""
    found = _NET_IN_DESCRIPTION.search(description or "")
    return found.group(1) if found else ""


def unconnected_by_net(report: dict) -> Dict[str, int]:
    """Unconnected items of a KiCad DRC report per net (excluded items left out)."""
    counts: Dict[str, int] = {}
    for entry in report.get("unconnected_items", []):
        if entry.get("excluded"):
            continue
        net = ""
        for item in entry.get("items", []):
            net = net_of_item(item.get("description", ""))
            if net:
                break
        counts[net or "?"] = counts.get(net or "?", 0) + 1
    return counts


def drc_filled(board_path, work_dir, context_dir=None, context_stem=None, parity: bool = False,
               keep_report: bool = True) -> dict:
    """KiCad's verdict on a board: zones filled by KiCad on a copy, then KiCad's DRC on the filled file.

    The copy stands beside the project files of `context_dir` / `context_stem` (default: those beside the board),
    because the fill and the DRC take their rules from the .kicad_pro and .kicad_dru beside the board.
    -> {"errors", "errors_by_type", "warnings", "unconnected", "unconnected_by_net", "parity", "filled_board",
        "report", "kicad_version"}
    """
    board_path = Path(board_path)
    context_dir = Path(context_dir) if context_dir else board_path.parent
    context_stem = context_stem or board_path.stem
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    kicad.copy_project_context(context_dir, work_dir, context_stem, context_stem, with_schematic=parity)
    filled = work_dir / f"{context_stem}.kicad_pcb"
    kicad.refill_zones(board_path, filled)
    report_path = work_dir / "drc.json"
    report = kicad.drc(filled, out_json=report_path, parity=parity)
    summary = kicad.drc_summary(report)
    if not keep_report:
        try:
            report_path.unlink()
        except OSError:
            pass
    return {"errors": summary["errors"], "errors_by_type": summary["errors_by_type"],
            "warnings": summary["warnings"], "unconnected": summary["unconnected"],
            "unconnected_by_net": unconnected_by_net(report), "parity": summary["parity"],
            "filled_board": filled, "report": report_path, "kicad_version": summary["kicad_version"]}


def compare(before: dict, after: dict) -> dict:
    """HR-OUT-02 and HR-OUT-03 on two `drc_filled` results: no net with more open items, no error type with
    more errors. -> {"ok", "breaks", "new_open_nets", "closed_nets", "new_errors"}"""
    breaks = []
    new_errors = {}
    for kind, count in sorted(after["errors_by_type"].items()):
        was = before["errors_by_type"].get(kind, 0)
        if count > was:
            new_errors[kind] = count - was
            breaks.append({"rule": "HR-OUT-03", "detail": f"KiCad DRC {kind}: {was} -> {count} errors"})
    new_open = sorted(net for net, count in after["unconnected_by_net"].items()
                      if count > before["unconnected_by_net"].get(net, 0))
    closed = sorted(net for net, count in before["unconnected_by_net"].items()
                    if after["unconnected_by_net"].get(net, 0) < count)
    for net in new_open:
        breaks.append({"rule": "HR-OUT-02", "detail": f"net {net}: {before['unconnected_by_net'].get(net, 0)} -> "
                                                      f"{after['unconnected_by_net'][net]} unconnected items"})
    return {"ok": not breaks, "breaks": breaks, "new_open_nets": new_open, "closed_nets": closed,
            "new_errors": new_errors}


def _short(result: dict) -> dict:
    return {"errors": result.get("errors"), "errors_by_type": dict(result.get("errors_by_type", {})),
            "unconnected": result.get("unconnected"),
            "unconnected_by_net": dict(result.get("unconnected_by_net", {}))}


def before_state(before_board, work_dir) -> dict:
    """KiCad's fill and DRC of the INPUT of a run, as the judge takes them (pcbx.checker.drc.run, else drc_filled):
    {"errors_by_type", "unconnected", "unconnected_by_net", "filled_board": Path, "report": Path, "seconds", ...}.
    Kept for `judge` (same board, same scratch folder): a stage that needs the filled input before it lays copper -
    the router reads what the pours already join - pays for this check once, not twice."""
    before_board, work_dir = Path(before_board), Path(work_dir)
    key = (str(before_board.resolve()), before_board.stat().st_mtime_ns, before_board.stat().st_size)
    checker = _checker()
    drc_module = getattr(checker, "drc", None) if checker is not None else None
    kind = "checker" if drc_module is not None and callable(getattr(drc_module, "run", None)) else "own"
    before = _before_cache.get((kind,) + key)
    if before is None or not Path(before.get("filled_board", "")).is_file():
        started = time.time()
        if kind == "checker":
            before = drc_module.run(before_board, work_dir=work_dir / "before")
        else:
            before = drc_filled(before_board, work_dir / "before")
        before.setdefault("seconds", round(time.time() - started, 1))
        _before_cache.clear()
        _before_cache[(kind,) + key] = before
    return before


def judge(before_board, after_board, classes=None, currents=None, new_items: Optional[dict] = None,
          moved_parts: Sequence[str] = (), profile=None, declared_regions: Sequence[str] = (),
          work_dir=None, planes: Optional[dict] = None, after_checked: Optional[dict] = None) -> dict:
    """Ask the best judge there is whether `after_board` may be published as the result of `before_board`.

    planes   what the run promised about its ground planes: {"plane_layers": [layer, ...], "frees": False}
             (pcbx.rules.planes.commitment). Handed to the CHECKER's gate when it takes `planes`; None hands in
             nothing and leaves the set to the judge. "planes_handed_in" of the verdict says what was handed in.
    after_checked  (B-318R: the adoption gate of an external router, INTERFACES 7) a pcbx.checker.drc.run result of
             `after_board` that the caller has made already - KiCad's fill of the board and KiCad's report of it. It is
             used instead of a fill and a check made here where its inputs are the board's as it stands
             (`checked_already`: the sha256 of the board, the sha256 of every project file it was checked under,
             the sha256 of the filled board and of the report as the caller made them, filled, with parity, by the
             KiCad that judged the input); otherwise the board is filled and checked here, as always. Only the
             engine's own ask hands one in: `pcbx check` and the benchmark's check of a published result always
             fill and check the board themselves. "after_checked" of the verdict says which - {"used": bool,
             "why": text}; None when nothing was handed in.
    -> {"ok", "breaks": [{"rule", "detail"}], "inherited": [...], "drc": {"before": {...}, "after": {...}},
        "new_open_nets": [...], "kind": "gate" | "drc only", "by": "<the code that judged>",
        "covers": [rule ids] | None, "complete": bool | None}
    drc["after"]["unconnected_by_net"] is KiCad's list of the nets that are still open in the result.
    "after_filled_board" / "after_report" and "before_filled_board" / "before_report": the boards as KiCad filled them
    for this judgement and KiCad's DRC reports of them (paths) - what a stage needs to see WHERE a finding is new.
    An exception of the judge is passed on: a result is never published because its judge failed.
    """
    before_board, after_board = Path(before_board), Path(after_board)
    remove_after = work_dir is None
    work_dir = Path(work_dir) if work_dir else kicad.TMP / f"gate_{uuid.uuid4().hex[:10]}"
    new_items = new_items or {"tracks": [], "vias": [], "zones": []}
    try:
        staged_dir = work_dir / "candidate"
        if staged_dir.exists():
            shutil.rmtree(staged_dir)
        staged_dir.mkdir(parents=True)
        kicad.copy_project_context(before_board.parent, staged_dir, before_board.stem, before_board.stem)
        staged = staged_dir / before_board.name
        shutil.copyfile(after_board, staged)
        key = (str(before_board.resolve()), before_board.stat().st_mtime_ns, before_board.stat().st_size)

        checker = _checker()
        drc_module = getattr(checker, "drc", None) if checker is not None else None
        regress = getattr(checker, "regress", None) if checker is not None else None
        if drc_module is not None and callable(getattr(drc_module, "run", None)):
            before = _before_cache.get(("checker",) + key)
            if before is None or not Path(before.get("filled_board", "")).is_file():
                before = drc_module.run(before_board, work_dir=work_dir / "before")
                _before_cache.clear()
                _before_cache[("checker",) + key] = before
            checked = checked_already(after_checked, after_board, staged, before) if after_checked is not None else None
            if checked is not None and checked["used"]:
                after = after_checked                       # B-318R: the caller's fill and check of these very bytes
            else:
                after = drc_module.run(staged, work_dir=work_dir / "after")
            gate_function = getattr(checker, "gate", None)
            if callable(gate_function):
                extra = {}
                target = getattr(gate_function, "gate", gate_function)       # a callable module wraps the function
                try:
                    parameters = inspect.signature(target).parameters
                except (TypeError, ValueError):
                    parameters = {}
                if "before_drc" in parameters and "after_drc" in parameters:
                    extra = {"before_drc": before, "after_drc": after}       # saves two KiCad runs
                handed_in = None
                if planes is not None and "planes" in parameters:
                    handed_in = dict(planes)                              # every key of the promise travels as it is
                    handed_in["plane_layers"] = [str(layer) for layer in planes.get("plane_layers") or []]
                    handed_in["frees"] = bool(planes.get("frees", False))  # D-194: what the run promised, never freer
                    extra["planes"] = dict(handed_in)
                verdict = dict(gate_function(before_board, staged, classes, currents, new_items,
                                             moved_parts=tuple(moved_parts), profile=profile,
                                             declared_regions=tuple(declared_regions), **extra))
                verdict.setdefault("breaks", [])
                verdict.setdefault("inherited", [])
                verdict.setdefault("new_open_nets", [])
                verdict["ok"] = bool(verdict.get("ok")) and not verdict["breaks"]
                verdict["drc"] = {"before": _short(before), "after": _short(after)}
                verdict["after_filled_board"] = str(after.get("filled_board") or "")     # the fill the judge counted on
                verdict["after_report"] = str(after.get("report") or "")
                verdict["before_filled_board"] = str(before.get("filled_board") or "")   # ... and what it compared with
                verdict["before_report"] = str(before.get("report") or "")
                verdict["planes_handed_in"] = handed_in
                verdict["after_checked"] = checked
                verdict["kind"], verdict["by"] = "gate", "pcbx.checker.gate"
                verdict.setdefault("covers", None)
                verdict.setdefault("complete", None)
                return verdict
            if regress is not None and callable(getattr(regress, "compare_opens", None)):
                opens = regress.compare_opens(before, after)
                verdict = compare({"errors_by_type": before.get("errors_by_type", {}), "unconnected_by_net": {}},
                                  {"errors_by_type": after.get("errors_by_type", {}), "unconnected_by_net": {}})
                for net in opens.get("new_open_nets", []):
                    verdict["breaks"].append({"rule": "HR-OUT-02", "detail": f"net {net}: new open connection"})
                return {"ok": not verdict["breaks"], "breaks": verdict["breaks"], "inherited": [],
                        "drc": {"before": _short(before), "after": _short(after)},
                        "after_filled_board": str(after.get("filled_board") or ""), "after_report": str(after.get("report") or ""),
                        "before_filled_board": str(before.get("filled_board") or ""), "before_report": str(before.get("report") or ""),
                        "after_checked": checked,
                        "new_open_nets": list(opens.get("new_open_nets", [])), "kind": "drc only",
                        "by": "pcbx.checker.drc.run + pcbx.checker.regress.compare_opens",
                        "covers": ["HR-OUT-02", "HR-OUT-03"], "complete": False}

        before = _before_cache.get(("own",) + key)
        if before is None:
            before = drc_filled(before_board, work_dir / "before")
            _before_cache.clear()
            _before_cache[("own",) + key] = before
        after = drc_filled(staged, work_dir / "after")
        verdict = compare(before, after)
        return {"ok": verdict["ok"], "breaks": verdict["breaks"], "inherited": [],
                "drc": {"before": _short(before), "after": _short(after)},
                "after_filled_board": str(after.get("filled_board") or ""), "after_report": str(after.get("report") or ""),
                "before_filled_board": str(before.get("filled_board") or ""), "before_report": str(before.get("report") or ""),
                "new_open_nets": verdict["new_open_nets"], "kind": "drc only",
                "by": "pcbx.gate.drc_filled (KiCad DRC after a refill; no pcbx.checker in this build)",
                "covers": ["HR-OUT-02", "HR-OUT-03"], "complete": False}
    finally:
        if remove_after:
            shutil.rmtree(work_dir, ignore_errors=True)


def _checker():
    """The CHECKER's package, or None while it does not exist (it is written by another role)."""
    try:
        import importlib
        return importlib.import_module("pcbx.checker")
    except ImportError:
        return None
