"""
pcbx.tune.judge - what KiCad itself says about lengths (F4-3, task B-403): the judge of pcbx.tune.length and of
the tuning (F4-2, task B-402).

    said = kicad_lengths(project, nets, work,          {net: mm} - the length KiCad 9's DRC counts for each net;
                         silent=None)                  `silent` (a list) gets [{"net", "why"}] of the nets
                                                       KiCad printed no length for
    judged = judge(project, board, work, groups)       KiCad's DRC on a tuned board with the groups' rules: its length
                                                       and skew violations, and the errors the tuning added

THE VERDICT ON A TUNING (`judge`): the board is saved under `work` with the project's own stem beside a copy of the
project's rule files, the rules of the groups (pcbx.tune.groups.rules_text) are added to that copy's <stem>.kicad_dru,
KiCad fills the zones and its DRC judges. The same is done with the board as it was before the tuning (`untuned`;
the project's own board where none is given), so that `errors_new` is what the tuning added. A project that has
switched KiCad's length or skew check off (`rule_severities` "ignore") would be judged by nobody: in the COPY the
two are set to "error", and `severities_changed` says so.
A COUNT KiCad DOES NOT REPEAT (B-417, the engine's twin of K-027): `errors_new` holds the COUNT of each of KiCad's
error types on the tuned board against the board before. A type that no copper decides and whose count KiCad does
not repeat on ONE saved file is not held against the tuning - `invalid_outline` on a board whose outline is not
closed: buspirate5, 8 on the board before and 10 on the tuned one with not one track bent (2026-12-09), six checks
of one saved file 8, 8, 9, 8, 8, 9 - and stands beside as `errors_not_theirs`. Which types: the engine's ONE list,
pcbx.power.regions.NOT_OF_COPPER, split by its `of_copper` (the judge's own is pcbx.checker.drc; a test of the
checker holds the two equal). ONLY WHERE THE BOARD BEFORE HAS SUCH ERRORS ALREADY - the judge's reading: a sound
outline counts 0 on every check, so from none to some the type is an error like every other (`errors_added`).
A GROUP HELD AGAINST ITS BASE (B-414; pcbx.tune.groups: a clocked bus) is written round the ROUTED length of its base:
each of the two boards is judged under the rules written for ITS OWN lengths (`clocks_of` of the tuned board, and of
the board before) - the tuning may have lengthened a base, and the window of the board before stands round the base
as it was. So `rules` are the names of the tuned board's rules, `rules_before` those of the board before.

HOW: KiCad prints a net's length only in a violation. So a COPY of the project (under `work`; the project itself is
never written, HR-OUT-01) gets one rule more that no net can keep - `(constraint length (min 2000mm) (max 0.001mm))`
on the nets asked for - and `kicad-cli pcb drc` says for every one of them "Track length out of range (rule ... min
length 2000.0000 mm; actual 26.6478 mm)", four decimals, with a pad of the net among the items. THE MIN BESIDE THE
MAX (B-403, measured 2026-12-07): with the max alone a net whose length KiCad counts NEGATIVE got no answer - the
file of hackrf_one carries pad-to-die lengths of -1518.485687 mm, 130 of its 318 nets were silent -; under 2000 mm
the min is broken, from 2000 mm on the max. In the copy the length check is switched on where the project has
switched it off (`rule_severities` "ignore": KiCad then prints nothing at all). KiCad's DRC stops reporting a kind
of violation after 199: the nets are asked in runs of at most `PER_RUN`, and what a run leaves unanswered is asked
ONCE more (a project's own length rules can fill a run's report).

A NET'S NAME IN THE RULE: a quote or a backslash cannot stand in a condition - `?` stands for it there, and `*` and
`?` of a name stay as they are: KiCad's `==` takes both as wildcards, the net itself is among what the pattern
names, and every net KiCad prints comes back under its own name (`Net-(U501-QH')` of buspirate5 and
`/graphic/PROG*` of video_4layer got no answer before). A net without any track or via has no length for KiCad:
it is not in the result - `silent` names it.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Sequence

PER_RUN = 150                 # nets asked in one run of KiCad's DRC (it reports at most 199 violations of one kind)
PER_RULE = 30                 # nets named in one rule's condition
UNQUOTABLE = "'\"\\"           # these cannot stand in a rule condition: `?` (KiCad's wildcard for one character) does
PROBE = "(constraint length (min 2000mm) (max 0.001mm))"     # no net keeps it: KiCad prints the length of every one
RULE = "pcbx length probe"
ACTUAL = re.compile(r"actual\s+(-?[0-9]+(?:\.[0-9]+)?)\s*mm")
NET = re.compile(r"\[(.*?)\]")
LENGTH, SKEW = "length_out_of_range", "skew_out_of_range"       # KiCad 9's names of the two violations
# KiCad keeps some characters of a net's name in braces (the board file and a rule's condition have them so) and
# PRINTS the name without them - `/VPP{slash}MCLR` is "[/VPP/MCLR]" in a report (measured on pic_programmer)
ESCAPED = {"{slash}": "/", "{backslash}": "\\", "{lt}": "<", "{gt}": ">", "{colon}": ":", "{dblquote}": '"', "{quote}": "'",
           "{space}": " ", "{bar}": "|", "{comma}": ",", "{dollar}": "$", "{tab}": "\t", "{return}": "\n", "{brace}": "{"}


def shown(net: str) -> str:
    """A net's name as KiCad prints it in a report."""
    for word, character in ESCAPED.items():
        net = net.replace(word, character)
    return net


def _pattern(net: str) -> str:
    """A net's name as it stands in a rule condition: `?` for a character that cannot be quoted there."""
    return "".join("?" if character in UNQUOTABLE else character for character in net)


def probe_rules(nets: Sequence[str]) -> str:
    """The rules that make KiCad print the length of these nets (a block for the end of a .kicad_dru)."""
    lines: List[str] = []
    for number in range(0, len(nets), PER_RULE):
        condition = " || ".join(f"A.NetName == '{_pattern(net)}'" for net in nets[number:number + PER_RULE])
        lines.append(f'(rule "{RULE} {number // PER_RULE + 1}" (condition "{condition}") {PROBE})')
    return "\n".join(lines) + "\n"


def read_lengths(report: dict) -> Dict[str, float]:
    """{net: mm} from the violations of a DRC report that the probe rules made."""
    found: Dict[str, float] = {}
    for violation in report.get("violations") or []:
        if violation.get("type") != "length_out_of_range" or RULE not in str(violation.get("description") or ""):
            continue
        actual = ACTUAL.search(str(violation.get("description") or ""))
        net = next((match.group(1) for item in violation.get("items") or []
                    for match in [NET.search(str(item.get("description") or ""))] if match), None)
        if actual and net is not None:
            found[net] = float(actual.group(1))
    return found


def kicad_lengths(project, nets: Sequence[str], work, silent: Optional[List[dict]] = None) -> Dict[str, float]:
    """The length KiCad 9's DRC counts for each of the nets (module text). `project`: a pcbx.project.Project;
    `work`: a folder outside the project - a copy is made there for every run and judged. `silent`: a list that gets
    {"net", "why"} for every net asked that KiCad printed no length for (never silently fewer answers than nets)."""
    from .. import kicad
    work = Path(work)
    asked = [net for net in dict.fromkeys(nets) if net]
    named = {shown(net): net for net in asked}             # the report's name -> the board's own
    found: Dict[str, float] = {}
    left = list(asked)
    for again in ("", "again_"):                           # what a run left unanswered is asked once more (module text)
        for number in range(0, len(left), PER_RUN):
            folder = work / f"length_probe_{again}{number // PER_RUN + 1}"
            if folder.exists():
                shutil.rmtree(folder)
            copy = project.copy_to(folder)
            before = copy.dru_path.read_text(encoding="utf-8") if copy.dru_path.is_file() else "(version 1)\n"
            copy.dru_path.write_text(before.rstrip("\n") + "\n" + probe_rules(left[number:number + PER_RUN]), encoding="utf-8")
            _heed(Path(copy.dir), copy.name)               # a length check the project switched off is on in the copy
            said = read_lengths(kicad.drc(copy.pcb_path, parity=False))
            found.update({named[net]: value for net, value in said.items() if net in named})
        left = [net for net in asked if net not in found]
        if not left:
            break
    if silent is not None:
        silent.extend({"net": net, "why": "KiCad's DRC printed no length for it (a net without a track or a via has none)"}
                      for net in left)
    return found


def _add_rules(folder: Path, stem: str, block: str) -> None:
    """The groups' rules at the end of the copy's <stem>.kicad_dru (the designer's rules stand before them)."""
    path = folder / f"{stem}.kicad_dru"
    before = path.read_text(encoding="utf-8") if path.is_file() else "(version 1)\n"
    path.write_text(before.rstrip("\n") + "\n" + block, encoding="utf-8")


def _heed(folder: Path, stem: str) -> Dict[str, str]:
    """In the copy's <stem>.kicad_pro, a length or skew check that is switched off is switched on: {type: what it
    was}. A project file that cannot be read is left as it is (KiCad's default judges both as errors)."""
    path = folder / f"{stem}.kicad_pro"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
        severities = settings["board"]["design_settings"]["rule_severities"]
    except (OSError, KeyError, TypeError, ValueError):
        return {}
    changed = {kind: str(severities[kind]) for kind in (LENGTH, SKEW) if kind in severities and severities[kind] != "error"}
    if changed:
        for kind in changed:
            severities[kind] = "error"
        path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return changed


def _findings(report: dict, names: Sequence[str]) -> List[dict]:
    """The length and skew violations of a DRC report that the groups' own rules made: [{"type", "rule", "net",
    "text"}] (a violation of a rule of the designer's own is his, not the tuning's)."""
    longest_first = sorted(names, key=lambda name: (-len(name), name))
    rows: List[dict] = []
    for violation in report.get("violations") or []:
        if violation.get("type") not in (LENGTH, SKEW):
            continue
        text = str(violation.get("description") or "")
        rule = next((name for name in longest_first if name in text), None)
        if rule is None:
            continue
        net = next((match.group(1) for item in violation.get("items") or []
                    for match in [NET.search(str(item.get("description") or ""))] if match), None)
        rows.append({"type": violation["type"], "rule": rule, "net": net, "text": text})
    return rows


def _judged(project, source, folder: Path, block: str, names: Sequence[str]) -> dict:
    """One board (`source`: a saved .kicad_pcb) judged in `folder` with the groups' rules."""
    from .. import kicad
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    kicad.copy_project_context(project.dir, folder, project.name, project.name)
    if names:
        _add_rules(folder, project.name, block)
    changed = _heed(folder, project.name)
    filled = folder / f"{project.name}.kicad_pcb"
    source = Path(source)
    if source.parent.resolve() != Path(project.dir).resolve():
        # KiCad fills under the rules of the project beside the board it LOADS (without one: its default clearance)
        kicad.copy_project_context(project.dir, source.parent, project.name, project.name, with_schematic=False)
    kicad.refill_zones(source, filled)
    report = kicad.drc(filled, parity=False)
    summary = kicad.drc_summary(report)
    said = _findings(report, names)
    return {"board": str(filled), "errors": summary["errors"], "errors_by_type": summary["errors_by_type"],
            "unconnected": summary["unconnected"], "said": said, "severities_changed": changed,
            "length_violations": sum(1 for row in said if row["type"] == LENGTH),
            "skew_violations": sum(1 for row in said if row["type"] == SKEW)}


def errors_added(now: Dict[str, int], was: Dict[str, int]) -> tuple:
    """KiCad's error counts of the tuned board (`now`: {type: count}) held against those of the board before (`was`)
    -> (errors_new, errors_not_theirs): each {type: how many more}, only where the tuned board has more. The second
    holds the types whose count KiCad does not repeat on one saved file (module text: A COUNT KiCad DOES NOT REPEAT;
    the engine's one list, pcbx.power.regions.NOT_OF_COPPER) WHERE THE BOARD BEFORE HAS SUCH ERRORS ALREADY: they are
    said and not held against the tuning. From none to some such a type is an error like every other."""
    from ..power.regions import of_copper
    more = {name: int(count) - int(was.get(name, 0)) for name, count in sorted(now.items())
            if int(count) > int(was.get(name, 0))}
    _of_copper, wandering = of_copper(more)
    not_theirs = {name: count for name, count in wandering.items() if int(was.get(name, 0)) > 0}
    return {name: count for name, count in more.items() if name not in not_theirs}, not_theirs


def judge(project, board, work, found: Sequence[dict], untuned=None, before: bool = True) -> dict:
    """KiCad's verdict on a tuned board (module text). `board`: the pcbx.board.Board as tuned; `found`: the groups
    of pcbx.tune.groups; `untuned`: the board as it was before the tuning - a Board or the path of a saved one (the
    project's own board where None); `before=False` judges the tuned board alone.
    -> {"board", "rules": [names], "skipped", "length_violations", "skew_violations", "said": [{"type", "rule", "net",
        "text"}], "errors", "errors_by_type", "unconnected", "severities_changed", "length_violations_before",
        "skew_violations_before", "errors_before", "unconnected_before", "errors_new": {type: how many more},
        "errors_not_theirs": {type: how many more} of the types whose count KiCad does not repeat (`errors_added`);
        where a group is held against its base also "clocks": {base: its routed mm on the tuned board} and, with the
        board before, "rules_before", "clocks_before"}"""
    from .groups import clocks_of, compared_to_base, rules_text
    from .length import height_counts
    work = Path(work)
    use_height = height_counts(project)
    clocks = clocks_of(board, found, use_height)          # B-414: the routed length of every base a rule stands round
    block, names, skipped = rules_text(found, clocks=clocks) if clocks else rules_text(found)
    candidate = work / "candidate" / f"{project.name}.kicad_pcb"
    candidate.parent.mkdir(parents=True, exist_ok=True)
    board.save(candidate)
    judged = _judged(project, candidate, work / "judge", block, names)
    judged.update(rules=list(names), skipped=skipped, length_violations_before=None, skew_violations_before=None,
                  errors_before=None, unconnected_before=None, errors_new=None, errors_not_theirs=None)
    if clocks:
        judged["clocks"] = {net: round(length, 4) for net, length in sorted(clocks.items())}
    if before:
        source = project.pcb_path
        if untuned is not None and not isinstance(untuned, (str, Path)):
            source = work / "untuned" / f"{project.name}.kicad_pcb"
            source.parent.mkdir(parents=True, exist_ok=True)
            untuned.save(source)
        elif untuned is not None and Path(untuned).resolve() != Path(project.pcb_path).resolve():
            source = work / "untuned" / f"{project.name}.kicad_pcb"     # under the project's stem: its rules pair by name
            source.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path(untuned), source)
        if any(group.get("rule") and compared_to_base(group) for group in found):
            # B-414: the board before is judged under the rules of ITS OWN base lengths (module text)
            from ..board import Board
            earlier = untuned if untuned is not None and not isinstance(untuned, (str, Path)) else Board.load(source)
            clocks_before = clocks_of(earlier, found, use_height)
            if clocks_before or clocks:
                block, names, _skipped = rules_text(found, clocks=clocks_before) if clocks_before else rules_text(found)
                judged.update(rules_before=list(names),
                              clocks_before={net: round(length, 4) for net, length in sorted(clocks_before.items())})
        was = _judged(project, source, work / "before", block, names)
        new, not_theirs = errors_added(judged["errors_by_type"], was["errors_by_type"])        # B-417 (module text)
        judged.update(length_violations_before=was["length_violations"], skew_violations_before=was["skew_violations"],
                      errors_before=was["errors_by_type"], unconnected_before=was["unconnected"],
                      errors_new=new, errors_not_theirs=not_theirs)
    return judged
