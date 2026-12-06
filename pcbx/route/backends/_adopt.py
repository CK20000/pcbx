"""
pcbx.route.backends._adopt - the adoption gate for what an external router brings back (BUILDER-B; a helper).

    verdict = judge(before_path, candidate_path, protected, new_items, layer_plan=None, work=None, rules=None)
    result  = salvage(before_path, candidate_path, new_items, protected, layer_plan, work, rounds=4, rules=None)
    result  = adopt_raw(board_path, raw_path, out_path, nets, protected, rules, layer_plan, time_limit_s, log_path)

An external router's own verdict is never the gate (CASE-035: run A of KiCadRoutingTools connected 28 nets, broke
four power rails, and its own gate accepted it). A result is adopted only when, measured by KiCad on a filled copy
and by the board files themselves:

    locked copper      every locked track and via, and all copper of the protected nets, is identical: same uuid,
                       same geometry, same lock flag                                  HR-METHOD-08, CASE-011
    placement, zones   no footprint moved, no pad changed its net, no zone or rule area changed ("keep-outs intact")
    no net lost        no net has more open connections than before, per net          HR-OUT-02, CASE-001
                       (counted from the copper when KiCad's list is at its cap of 499: CASE-048)
    no new DRC error   no violation type has more errors than before; nothing excluded HR-OUT-03
    supply zones       HR-SI-08 as the owner refined it on 2026-12-01 (ACCEPTANCE_NOTES N-023). Every zone of a
                       supply net on an INNER layer is a PLANE (its outline covers 80 % of the board outline: the
                       foundation's board.supply_planes) or a REGION (`zone_kinds`). After KiCad's fill of the
                       candidate, for both: (1) no more pieces than the fill of the input had - a piece that is
                       the land of a via or pad of the zone's own net alone, in the hole a zone lying over it
                       keeps round it, is reported and not counted (N-023q); (2) every pad and
                       via of its net the input's fill held is still in it; (4) no TRACK of another net on or
                       beside the fill it had; (6) NO CUT - no connected part of the copper it lost outside the
                       antipads of the run's vias of other nets is larger than 0.1 mm2 (a part that the fill
                       deletes because vias fenced it off is a cut: N-023f; a pocket of at most 0.1 mm2 between
                       antipads is reported, and a part nowhere wider than 0.01 mm is a seam of the file and no
                       copper: N-023p). Not a cut: a whole piece of the input's fill without pad or via that
                       KiCad removes as an island once the zone is connected - never its largest piece (N-023m).
                       A zone WITHOUT fill on the input has no "before" there: one piece is its due, and where
                       the run laid copper of other nets at its outline it is measured against KiCad's fill of
                       the candidate without that copper (N-023o). Nothing is allowed for copper "lost to
                       another zone": KiCad takes a zone out of a zone of lower priority whether it has fill or
                       not (N-023n was withdrawn, D-159). For a REGION also (5): every neck that is the only way
                       between two sides of the net is at least the IPC-2152 width of rules.json for the current
                       that crosses it, or not narrower than in the input's fill (`_necks.region_necks`). A VIA of
                       another net may pass through a plane and through a region as long as these hold; where one
                       does not, only the copper AT the break is named - the fence, the vias that bound the neck
                       (N-023c). The zones of the plane layers of the layer plan (ground planes) are held to (1) -
                       the copper they had in no more pieces - and to (6) with 1.0 mm2 for a part.
                       What the rule as it was written before would have refused goes into the notes (N-023e).
                                                                                      HR-SI-08, CASE-007 / 023 / 024
    inside the board   every new track end and via lies inside the outline            ACCEPTANCE.md section 3
    manufacturing      no new via below the profile, none with its hole in an SMD pad, no track below the minimum
                       and no run of 2 mm or more narrower than the class width       HR-MFG-01 / 02 / 03
    crystals           no new track or via of another net under a crystal - inside its courtyard grown by
                       0.2 mm, on any layer; the crystal's own nets and ground may be there (`_crystals`: the
                       crystals of the caller's rules, else pcbx.classify of the input)    HR-SI-06

The widths for (5) come from the caller's rules.json; a caller that hands none (`rules` without "nets") gets them
derived from the input's project (pcbx.rules.derive, kept per input file), and the notes say so. Where that is
not possible the regions are held to the rule as it was written before: no via of another net on or beside them.

`judge` also names the NEW copper that is involved in each break. `salvage` takes exactly that copper off the
candidate - the connected piece each culprit belongs to, from pad to pad, not the whole net - and asks KiCad
again, so that five bad connections do not throw away sixteen good nets (the owner's lesson,
sources/FC/H743_FC/ROUTING_LESSONS.md:52 and :59), until the candidate passes or nothing is left to take.
A break that no new copper explains (locked copper changed, a part moved) rejects the whole result.
For a part of a pour that new copper cut off, the copper named is its FENCE: one shortest chain of new copper
between the part and the rest of the pour (`_cutters`). What else stands in the part's moat is kept apart and
goes only when fences have not let the pour close (`salvage`, FENCE_ROUNDS).
What needs no KiCad (`precheck`: manufacturing limits, copper of another net under a crystal, a track of another
net in a supply zone) is taken off before the first check, and the whole gate keeps to the time limit of the
call (`salvage`).

`adopt_raw` puts a board that a router returned earlier through the same end as every backend call (`conclude`):
the new copper is found by comparing the two boards (coordinator's ruling D-145: a second benchmark set under a
new gate needs no second routing).

B-318R (behind the switch of B-318): gate and judge do not ask KiCad under the same rules - the gate beside the
project of the board it was given (the engine's working copy, with what pcbx.rules.emit added) and without
parity, the judge under the project of the run's INPUT and with parity. Where the engine's question says how its
judgement asks KiCad (`ask.context_of`, `ask.parity`) and the copy's rules differ from the input's in least track
widths alone (`rules_apart`: the same fill, the same check but for `track_width`), the gate has KiCad fill and
check the judge's way - the board it was given and every candidate - and hands each round's result to the judge
with the ask (`checked=`): one fill and one check of a candidate, read by both. The widths the copy's rules ask
for beyond the input's it holds itself (`_least_widths`). Everywhere else - an emitted clearance, any other
difference, no question, the switch off - the gate asks KiCad beside the copy's project, as it always did.

The engine's own gate (pcbx.gate -> pcbx.checker.gate) still judges the published board; this one decides what
a backend may hand to the engine at all.
"""
from __future__ import annotations

import fnmatch
import inspect
import json
import math
import re
import shutil
import time
from collections import OrderedDict, deque
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import shapely
from shapely.geometry import LineString, Point
from shapely.ops import unary_union
from shapely.strtree import STRtree

from ... import kfile, kicad
from ...board import Board
from ...checker import drc as checker_drc
from ...checker import regress
from . import _common, _necks, _thermals

AREA_TOLERANCE_MM2 = 0.01           # HR-SI-08 params.area_tolerance_mm2: of the rule as it was written before
#                                     the owner's decision (N-023e) - reported, no longer a refusal
CUT_TOLERANCE_MM2 = 0.1             # HR-SI-08 params.cut_tolerance_mm2 (N-023f; ASSUMED there): copper a zone may
#                                     lose outside the antipads of the new vias before it counts as cut
MOAT_FLOOR_MM = 0.2                 # the least width of the moat that is searched round a piece of fill (a zone
#                                     with clearance 0 takes its net class's)
SUPPLY_LAYER_SHARE = 0.5            # ASSUMED: an inner layer whose supply zones cover this share of the board
#                                     outline is closed for the general nets of a backend (`closed_layers`)
GROUND_CUT_MM2 = 1.0                # HR-SI-04 params.island_area_min_mm2: what a ground plane may lose outside
#                                     the antipads before it counts as cut (`_tolerances`)
NEAR_MM = 1.5                       # how far from a finding new copper is looked for when KiCad names none
PLANE_ROLES = ("gnd_plane", "power_regions")
SWITCH = "L-702"                    # B-318 waits behind the switch of BUILDER-B's loop task (pcbx.improve):
#                                     off, this gate is the gate of B-314
ASKS = 3                            # ASSUMED: how often the engine's own question is put to the board of one call
ASK_FIRST = 3.0                     # ASSUMED: before the first answer, one judgement of the engine is taken to
#                                     last this many checks of the gate (K-301's logs: 34 s against 17 - 20 s on
#                                     royalblue54l_feather, 98 s against 28 s on h743_fc)
ASK_GROWTH = 1.3                    # ASSUMED: a judgement of the board with the router's copper against the
#                                     longest one the engine has made so far (`ask.seconds`: of the board with
#                                     its critical nets alone)
NOT_ASKED_ABOUT = ("HR-MFG-04",)    # the teardrop flags: the engine sets them itself after it took the board over
_before_cache: Dict[tuple, dict] = {}
_WAYS: "OrderedDict[tuple, dict]" = OrderedDict()    # B-318R: `rules_apart` of (the copy's rules, the input's rules)
_QUOTED = re.compile(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"")
_NETCLASS_WORD = re.compile(r"netclass", re.IGNORECASE)
_NETCLASS_TEST = re.compile(r"\b[AB]\.NetClass\s*(?:==|!=)\s*(?:'[^']*'|\"[^\"]*\")"
                            r"|\bhasNetclass\s*\(\s*(?:'[^']*'|\"[^\"]*\")\s*\)", re.IGNORECASE)
_PAD_IN_ITEM = re.compile(r"[Pp]ad (\S+) \[[^\]]*\] of (\S+)")
_LAYER_IN_TEXT = re.compile(r"layer ([^;)]+)")       # "(layer bottom_layer; zone min spoke count 2; actual 1)"
_NET_IN_ITEM = re.compile(r"\[(.*)\]")


def held_to_the_engine() -> bool:
    """B-318: is the switch of the loop task on (pcbx.improve.on)? Off - or in a build without that module -
    the gate never asks the engine's judge and behaves as before."""
    try:
        from ... import improve
        return bool(improve.on(SWITCH))
    except Exception:                                        # no switch can be read: off
        return False


def engine_names(ask, candidate_path, items: dict, checked: Optional[dict] = None) -> dict:
    """B-318 (1): put THE ENGINE'S OWN QUESTION to a candidate that passed this gate.

    ask    the callable a backend's run() was handed as `judge` (INTERFACES 7):
           ask(candidate path, {"tracks": [uuid], "vias": [uuid]} of the router's copper on that board)
           -> the verdict of the judgement the engine makes at the end of its stage (pcbx.gate.judge with its
           layer plan, classes, currents and profile; the engine counts its own copper of the run in)

    The verdict is read as pcbx.route.run reads it. When it carries `take_off` - among the uuids that were
    asked about, what the engine's own take-off would take for THIS refusal (BUILDER-A's side of the
    interface: one blame for both stages, e.g. only the largest takers of a ground plane the run promised
    and lost) - that is what goes. Without the key: the copper the breaks name in `uuids`, except for
    NOT_ASKED_ABOUT. Only the ROUTER'S copper is ever handed back - the gate takes those pieces off;
    copper of the engine's own is the engine's affair, and so is a break that names none. A judge that
    raises changes nothing: the gate's own verdict stands.

    checked (B-318R): the result of this gate's own fill and check of exactly this candidate, made the
    judge's way (`checked_by_kicad`). It goes to a question that takes the keyword `checked` (INTERFACES 7)
    and to no other; the judge uses it instead of a fill and a check of its own where its inputs are the
    candidate's as it stands, and says which in its verdict ("after_checked": {"used", "why"}).
    -> {"ok": the judge's word (None: it could not be asked), "items": [uuids of the router's copper to
        take off], "by": "the engine's take-off" | "the copper the breaks name", "breaks": [the breaks
        behind it, as text], "left": [the other breaks], "apart": [the breaks of NOT_ASKED_ABOUT, as
        "rule (findings)"], "error": str | None,
        "kicad": what the judge says about the check it was handed ({"used": bool, "why": text}) - None
        where nothing was handed over or the judge does not say}
    """
    mine = set(items.get("tracks", ())) | set(items.get("vias", ()))
    more = {"checked": checked} if checked is not None and _takes(ask, "checked") else {}
    try:
        verdict = ask(Path(candidate_path), {"tracks": list(items.get("tracks", ())),
                                             "vias": list(items.get("vias", ()))}, **more)
    except Exception as error:
        return {"ok": None, "items": [], "by": None, "breaks": [], "left": [], "apart": [], "kicad": None,
                "error": f"{type(error).__name__}: {str(error).strip()[:300]}"}
    verdict = verdict or {}
    chosen = verdict.get("take_off")
    by_engine = isinstance(chosen, (list, tuple, set))
    named: Set[str] = {str(uuid) for uuid in chosen} & mine if by_engine else set()
    said: List[str] = []
    left: List[str] = []
    apart: List[str] = []
    for entry in verdict.get("breaks") or []:
        rule = str(entry.get("rule"))
        if rule in NOT_ASKED_ABOUT:
            apart.append(f"{rule} ({entry.get('findings', '?')})")
            continue
        text = f"{rule} ({entry.get('findings', '?')}): {str(entry.get('detail', ''))[:200]}"
        copper = {str(uuid) for uuid in entry.get("uuids") or ()} & mine
        if by_engine:
            (said if copper & named else left).append(text)
        elif copper:
            named |= copper
            said.append(f"{text} - names {len(copper)} item(s) of the router's copper")
        else:
            left.append(text)
    if by_engine and named and not said:
        said.append(f"the engine's take-off chose {len(named)} item(s) of the router's copper")
    told = verdict.get("after_checked") if more else None
    return {"ok": bool(verdict.get("ok")), "items": sorted(named),
            "by": "the engine's take-off" if by_engine else "the copper the breaks name",
            "breaks": said, "left": left, "apart": apart, "error": None,
            "kicad": dict(told) if isinstance(told, dict) else None}


def _takes(function, name: str) -> bool:
    """Does a callable take the keyword `name` (by that name, or any keyword)?"""
    try:
        parameters = inspect.signature(function).parameters
    except (TypeError, ValueError):
        return False
    return name in parameters or any(entry.kind is inspect.Parameter.VAR_KEYWORD for entry in parameters.values())


def _nets_of(board: Board) -> List[str]:
    """Every net that has a pad, a track, a via or a zone on the board."""
    nets = {net for net in board.net_pads() if net}
    nets |= {item.net for item in list(board.tracks) + list(board.vias) if item.net}
    nets |= {zone.net for zone in board.copper_zones if zone.net}
    return sorted(nets)


def rules_apart(board_path, context_of, board: Optional[Board] = None) -> dict:
    """B-318R: what the rules beside `board_path` - the engine's working copy, in force after pcbx.rules.emit - ask
    of KiCad that the rules beside `context_of` - the INPUT of the run, the rules the engine's judge judges under -
    do not. Read from the two rule sets themselves (pcbx.designrules and the two project files); no KiCad.

    -> {"widths_only": bool, "why": text, "classes_added": [names], "rules_added": [names],
        "least_widths": the number of nets whose least track width is larger in the copy}

    widths_only is True when KiCad's FILL reads the same under both rule sets and KiCad's CHECK can differ in one
    thing only - a track outside the width limits of its net:
      1. the board set-up of the two project files is the same: every minimum, every severity, the defaults of
         zones and teardrops (the whole "board" block);
      2. every net class of the input stands in the copy as it was (the copy may have classes more);
      3. every custom rule of the input stands in the copy as it was and in its order; a rule the copy has more
         holds `track_width` constraints alone and no severity of its own;
      4. every net of the board has the same clearance and the same least via under both, on every copper layer,
         and the same pair gap wherever that gap is below the clearance (KiCad lets the two halves of a
         coupled pair come as near as the gap of their class when it is the smaller of the two);
      5. a net whose classes differ has only gained classes the copy added, and no rule of the input selects by
         one of the classes such a net has now - nor compares a net class with anything but a quoted name.
    Then one fill and one check under the input's rules say what KiCad says under the copy's, the widths apart;
    those the gate holds itself (`_least_widths`). In every other case False, with the first reason found."""
    def no(why: str) -> dict:
        return {"widths_only": False, "why": why, "classes_added": [], "rules_added": [], "least_widths": 0}

    try:
        mine, theirs = _rules_in_force(board_path), _rules_in_force(context_of)
        # 1. the board set-up
        set_up = [(rules.project.data if rules.project is not None else {}).get("board") for rules in (mine, theirs)]
        if set_up[0] != set_up[1]:
            return no("the board set-up of the two project files differs")
        # 2. the net classes
        added: List[str] = []
        for name, entry in mine.classes.items():
            if name not in theirs.classes:
                added.append(name)
            elif entry != theirs.classes[name]:
                return no(f"the net class {name} is not the input's any more")
        for name in theirs.classes:
            if name not in mine.classes:
                return no(f"the net class {name} of the input is not in the copy")
        # 3. the custom rules

        def shape(rule) -> tuple:
            return (rule.name, rule.layer, rule.condition, rule.severity,
                    json.dumps(rule.constraints, sort_keys=True, default=str))

        had = [shape(rule) for rule in theirs.custom]
        position = 0
        added_rules: List[str] = []
        for rule in mine.custom:
            if position < len(had) and shape(rule) == had[position]:
                position += 1
                continue
            kinds = {str(entry.get("type")) for entry in rule.constraints}
            if kinds != {"track_width"} or rule.severity:
                return no(f"the copy's rule '{rule.name}' asks for more than a track width "
                          f"({', '.join(sorted(kinds)) or 'no constraint'})")
            added_rules.append(rule.name)
        if position != len(had):
            return no("a custom rule of the input is not in the copy as it was")
        # 4. net by net, layer by layer
        board = board if board is not None else Board.load(board_path)
        nets, layers = _nets_of(board), list(board.copper_layers)
        raised = 0
        for net in nets + [""]:
            wider = False
            for layer in layers:
                new, old = mine.for_net(net, layer), theirs.for_net(net, layer)
                if abs(float(new.clearance) - float(old.clearance)) > 1e-9:
                    return no(f"the clearance of {net or 'copper without a net'} on {layer} is {float(new.clearance):g} mm "
                              f"in the copy and {float(old.clearance):g} mm in the input")
                if abs(float(new.via_diameter_min) - float(old.via_diameter_min)) > 1e-9 \
                        or abs(float(new.via_drill_min) - float(old.via_drill_min)) > 1e-9:
                    return no(f"the least via of {net or 'copper without a net'} is not the input's")
                gaps = [min(float(entry.diff_pair_gap or 0.0) or float(entry.clearance), float(entry.clearance))
                        for entry in (new, old)]
                if abs(gaps[0] - gaps[1]) > 1e-9:
                    return no(f"the pair gap of {net or 'copper without a net'} is below its clearance and is not the "
                              f"input's ({gaps[0]:g} mm in the copy, {gaps[1]:g} mm in the input)")
                wider = wider or float(new.track_width_min) > float(old.track_width_min) + 1e-9
            raised += 1 if wider else 0
        # 5. the nets whose classes differ, and the rules of the input that select by a net class
        changed = [net for net in nets if mine.net_classes(net) != theirs.net_classes(net)]
        for net in changed:
            now, was = mine.net_classes(net), theirs.net_classes(net)
            if [name for name in now if name not in added] != was:
                return no(f"the net {net} has not only gained a class of the copy ({', '.join(was)} -> {', '.join(now)})")
        if changed:
            theirs_now = sorted({name.lower() for net in changed for name in mine.net_classes(net)})
            for rule in theirs.custom:
                condition = rule.condition or ""
                if "netclass" not in condition.lower():
                    continue
                if len(_NETCLASS_WORD.findall(condition)) != len(_NETCLASS_TEST.findall(condition)):
                    return no(f"the input's rule '{rule.name}' compares a net class with more than a quoted name")
                for single, double in _QUOTED.findall(condition):
                    literal = (single or double).lower()
                    if any(name == literal or fnmatch.fnmatchcase(name, literal) for name in theirs_now):
                        return no(f"the input's rule '{rule.name}' selects by a net class of a net whose classes the "
                                  f"copy changed ('{single or double}')")
        return {"widths_only": True,
                "why": f"the copy's rules differ from the input's in least track widths alone ({len(added)} net "
                       f"class(es) and {len(added_rules)} width rule(s) more, {raised} net(s) with a larger least width)",
                "classes_added": added, "rules_added": added_rules, "least_widths": raised}
    except Exception as error:                               # two rule sets that cannot be compared are not the same
        return no(f"the two rule sets could not be compared ({type(error).__name__}: {str(error).strip()[:160]})")


def the_judges_way(ask, board_path, board: Optional[Board] = None) -> Tuple[Optional[dict], str]:
    """B-318R: may this gate have KiCad fill and check THE WAY THE ENGINE'S JUDGE DOES - so that one fill and one
    check of a candidate serve the gate's round and the judge's answer - and how is that way?

    ask         the engine's own question (the `judge` of a backend's run(), INTERFACES 7). It says how its
                judgement asks KiCad: `ask.context_of` - the board whose project it judges under, the INPUT of the
                run - and `ask.parity` (True where it is not said: with the schematic parity, where the input has
                a schematic)
    board_path  the board the backend was given, beside the project it works under (the engine's copy)
    board       its model, when the caller has it (else it is read once for its nets and layers)

    -> (way, why). way = {"context_of": Path, "parity": bool} when the switch is on, the question names its
    project and the copy's rules differ from that project's in least track widths alone (`rules_apart`). None in
    every other case: the gate asks KiCad as it always did - beside the copy's project, without parity - and an
    answer of the judge pays its own fill and check. `why` says which, in words for the notes ("" without a
    question or with the switch off)."""
    if ask is None or not held_to_the_engine():
        return None, ""
    context = getattr(ask, "context_of", None)
    if not context:
        return None, "the engine's question names no project it judges under: KiCad is asked under the copy's rules"
    context = Path(context)
    if not context.is_file():
        return None, f"the board the engine judges under is not there ({context.name}): KiCad is asked under the copy's rules"
    key = ("way",) + _cache_key(Path(board_path)) + _cache_key(context)
    apart = _remember(_WAYS, key, lambda: rules_apart(board_path, context, board))
    if not apart["widths_only"]:
        return None, "KiCad is asked under the copy's rules, an answer of the judge pays its own fill and check: " + apart["why"]
    return ({"context_of": context, "parity": bool(getattr(ask, "parity", True))},
            "KiCad is asked the judge's way - under the input's project, with the parity check - and each round's "
            "fill and check go to the judge with the ask: " + apart["why"])


def made_the_judges_way(result: Optional[dict], way: Optional[dict]) -> bool:
    """Was a check result made by `checked_by_kicad` in exactly this way (None = the gate's old way)?"""
    made_of = (result or {}).get("checked") or {}
    if way is None:
        return not made_of
    return made_of.get("context_of") == str(way["context_of"]) and bool(made_of.get("parity")) == bool(way.get("parity", True))


def checked_by_kicad(board_path, work_dir, way: Optional[dict] = None) -> dict:
    """One fill and one check of a board by KiCad (pcbx.checker.drc.run): the gate's own round.

    way None    beside the board's own project, without parity - as the gate has always asked
    way         (`the_judges_way`) under the project of way["context_of"] and with the parity check the judge
                makes. The result then says what it was made of, for the judge it is handed to (B-318R):
                "checked": {"sha256": of the bytes of the board that were filled, "context_of": the board whose
                project it was checked under, "parity": bool, "filled_sha256", "report_sha256": of the filled
                board and of the report as this round made them} - left out when the file changed while KiCad
                ran. The judge's gate reads the filled board and the report AGAIN (its Context, the report, its
                refills): it holds the two files against these two hashes when it takes them, so that a round's
                folder written again under the same names cannot pass (CHECKER-V's condition of 2026-12-04)."""
    if way is None:
        return checker_drc.run(board_path, parity=False, refill=True, work_dir=work_dir)
    board_path = Path(board_path)
    before = kfile.sha256_of(board_path)
    parity = bool(way.get("parity", True))
    result = checker_drc.run(board_path, parity=parity, refill=True, work_dir=work_dir, context_of=way["context_of"])
    if kfile.sha256_of(board_path) == before:
        result["checked"] = {"sha256": before, "context_of": str(way["context_of"]), "parity": parity}
        for key, name in (("filled_sha256", "filled_board"), ("report_sha256", "report")):
            made = result.get(name)
            if made and Path(made).is_file():
                result["checked"][key] = kfile.sha256_of(made)
    return result


def _least_widths(board_path, new_copper: Sequence[object]) -> Tuple[List[str], Set[str]]:
    """B-318R: the new tracks outside the width limits that the rules in force beside `board_path` hold for their
    net on their layer (pcbx.designrules: a custom rule of the engine's copy - `pcbx width <net>` -, else the
    board's minimum). Under those rules KiCad names such a track `track_width`. Where the gate asks KiCad under the
    INPUT's rules (`the_judges_way`) this is the check that still holds them. Widths are compared in whole
    nanometres, as KiCad compares them.
    -> ([one line per net and layer], {uuids of the tracks})"""
    rules = _rules_in_force(board_path)
    limits: Dict[tuple, tuple] = {}
    found: Dict[tuple, List[object]] = {}
    for track in (item for item in new_copper if hasattr(item, "start")):
        key = (track.net, track.layer)
        if key not in limits:
            entry = rules.for_net(track.net, track.layer)
            limits[key] = (int(round(float(entry.track_width_min or 0.0) * 1e6)),
                           None if entry.track_width_max is None else int(round(float(entry.track_width_max) * 1e6)),
                           str(entry.basis.get("track_width_min", "")))
        least, most, _basis = limits[key]
        width = int(round(float(track.width) * 1e6))
        if width < least or (most is not None and width > most):
            found.setdefault(key, []).append(track)
    said: List[str] = []
    items: Set[str] = set()
    for (net, layer), tracks in sorted(found.items()):
        least, most, basis = limits[(net, layer)]
        widths = sorted(track.width for track in tracks)
        said.append(f"{len(tracks)} of {net} on {layer}, {widths[0]:.3f} mm"
                    + (f" to {widths[-1]:.3f} mm" if widths[-1] - widths[0] > 1e-6 else "")
                    + f" where {basis or 'the rules in force'} asks for at least {least / 1e6:g} mm"
                    + (f" and at most {most / 1e6:g} mm" if most is not None else ""))
        items |= {track.uuid for track in tracks}
    return said, items


def _now() -> float:
    """The clock of the gate (a function of its own so that a test can put another one in its place)."""
    return time.time()


def _limits() -> dict:
    """The manufacturing limits of the hard rules (HR-MFG-01 / 02 / 03) with the defaults of the notes."""
    values = {"via_diameter_min_mm": 0.40, "via_drill_min_mm": 0.20, "min_track_mm": 0.10, "neck_run_max_mm": 2.0,
              "via_in_pad_allowed": False}
    try:
        from ... import knowledge
        kb = knowledge.load()
        for rule, names in (("HR-MFG-01", ("via_diameter_min_mm", "via_drill_min_mm")),
                            ("HR-MFG-02", ("min_track_mm", "neck_run_max_mm")),
                            ("HR-MFG-03", ("via_in_pad_allowed",))):
            for name in names:
                values[name] = kb.hard_param(rule, name)
    except Exception:                                        # the knowledge base is data: fall back to the notes
        pass
    # B-358: the key may hold a word one day (`tabs`, N-029) - what an external router lays is allowed in a pad only
    # by a plain `true`; every other value keeps its vias out of the pads, as `false` does
    values["via_in_pad_allowed"] = values["via_in_pad_allowed"] is True
    return values


def _cache_key(board_path: Path) -> tuple:
    parts = [kfile.sha256_of(board_path)]
    for suffix in (".kicad_pro", ".kicad_dru"):
        other = Path(board_path).with_suffix(suffix)
        parts.append(kfile.sha256_of(other) if other.is_file() else "")
    return tuple(parts)


def before_state(board_path, work: Path, way: Optional[dict] = None) -> dict:
    """KiCad's verdict on the board before the run (filled copy, DRC without parity). Kept per file content,
    so that several backend calls on the same input pay for it once.
    `way` (B-318R, `the_judges_way`): made under the project and with the parity check of the engine's judge
    instead - what the rounds of a gate that hands its checks to that judge are compared with. Kept apart."""
    board_path = Path(board_path)
    key = _cache_key(board_path)
    if way is not None:
        key += ("the judge's way", bool(way.get("parity", True))) + _cache_key(Path(way["context_of"]))
    cached = _before_cache.get(key)
    if cached is not None and Path(cached["filled_board"]).is_file() and Path(cached["report"]).is_file():
        return cached
    result = checked_by_kicad(board_path, Path(work) / ("judge_before" if way is None else "judge_before_as_the_judge"),
                              way)
    _before_cache[key] = result
    return result


# --------------------------------------------------------------------------------------------- pieces of the verdict
def _new_copper(board: Board, new_items: Optional[dict]) -> List[object]:
    wanted = set((new_items or {}).get("tracks", ())) | set((new_items or {}).get("vias", ()))
    return [item for item in list(board.tracks) + list(board.vias) if item.uuid in wanted]


def _items_near(new_copper: Sequence[object], x: float, y: float, radius: float = NEAR_MM,
                layer: Optional[str] = None) -> Set[str]:
    """uuids of the new copper within `radius` of a point (on `layer` when one is given)."""
    point = Point(x, y)
    found = set()
    for item in new_copper:
        if layer and layer not in item.layers:
            continue
        if item.shape.distance(point) <= radius:
            found.add(item.uuid)
    return found


def _layer_names(board: Board) -> Dict[str, str]:
    """{what KiCad's report calls a copper layer: its canonical name}. KiCad writes the name the BOARD gives a
    layer (pic_programmer: B.Cu is `bottom_layer`; complex_hierarchy, ecc83_tube_amp, video_4layer name theirs
    too): the canonical names and the board's own both lead to the canonical one."""
    names = {layer: layer for layer in board.copper_layers}
    for layer, user in (getattr(board, "layer_user_names", None) or {}).items():
        if layer in names and user:
            names.setdefault(str(user), layer)
    return names


def _layer_in(description: str, layers) -> Optional[str]:
    """The copper layer an item text of KiCad's report names (`... on B.Cu`, `... on bottom_layer`), as its
    canonical name. `layers`: the names of `_layer_names`, or a list of canonical names."""
    names = layers if isinstance(layers, dict) else {layer: layer for layer in layers}
    for name in sorted(names, key=len, reverse=True):       # the longest first: `In1.Cu` is no hit for `In10.Cu`
        at = description.find(f" on {name}")
        if at >= 0:
            after = description[at + 4 + len(name):at + 5 + len(name)]
            if not after or not (after.isalnum() or after in "._"):
                return names[name]
    return None


def _pad_at(board: Board, name: str, pos: Optional[dict] = None):
    """The pad `REF.NUMBER`. A part may have several pads of one number (public_motormonster: U3 has three numbered
    57; a reference may stand on two parts): then the one nearest to the place KiCad's report gives for it."""
    ref, _dot, number = name.rpartition(".")
    candidates = [pad for footprint in board.fps(ref) for pad in footprint.pads if str(pad.number) == number]
    if not candidates:
        return board.pad(name)
    if len(candidates) == 1 or not pos or "x" not in pos:
        return candidates[0]
    return min(candidates, key=lambda pad: math.hypot(pad.pos[0] - pos["x"], pad.pos[1] - pos["y"]))


def _drc_culprits(report: dict, added_types: Iterable[str], new_copper: Sequence[object],
                  board: Board) -> Tuple[Set[str], int]:
    """New copper involved in the violations of the types that grew: the items KiCad names, else the new copper
    beside the place it names. -> (uuids, findings not explained)"""
    known = {item.uuid for item in new_copper}
    kinds = set(added_types)
    names = _layer_names(board)
    found: Set[str] = set()
    unexplained = 0
    for violation in report.get("violations", []):
        if violation.get("excluded") or violation.get("severity") != "error" or violation.get("type") not in kinds:
            continue
        involved = {item["uuid"] for item in violation.get("items", []) if item.get("uuid") in known}
        if not involved:
            for item in violation.get("items", []):
                pos = item.get("pos") or {}
                if "x" in pos:
                    layer = _layer_in(item.get("description", ""), names)
                    involved |= _items_near(new_copper, pos["x"], pos["y"], layer=layer)
        if involved:
            found |= involved
        else:
            unexplained += 1
    return found, unexplained


def min_spokes(board_path: Path) -> int:
    """`min_resolved_spokes` of the project beside the board (KiCad's default 2)."""
    try:
        data = json.loads(Path(board_path).with_suffix(".kicad_pro").read_text(encoding="utf-8"))
        return int(data["board"]["design_settings"]["rules"].get("min_resolved_spokes", 2))
    except (OSError, ValueError, KeyError, TypeError):
        return 2


def _zone_fills(board: Board) -> Dict[Tuple[str, str], object]:
    """{(net, layer): the filled copper of all zones of the net on the layer}."""
    fills: Dict[Tuple[str, str], object] = {}
    for zone in board.copper_zones:
        if not zone.net or zone.teardrop:
            continue
        for layer in zone.layers:
            fill = zone.fill(layer)
            if fill is not None and not fill.is_empty:
                key = (zone.net, layer)
                fills[key] = fill if key not in fills else unary_union([fills[key], fill])
    return fills


def _pour_cutters(pad_shape, fill_after, fill_before, layer: str, foreign: Sequence[object], moat: float,
                  gap: float) -> Set[str]:
    """The new copper of other nets that parted the pour a pad hangs on from copper it was ONE PIECE with before
    the run - what starves a thermal relief without touching the pad:

      * a spoke of the pad ends on a small piece that new copper cut off further out than the pad's own ring
        (automation R4.2: an island of 0.21 mm2; multichannel_mixer C2.1: all three spokes on an island, the zone
        with clearance 0 - the moat that is searched is never narrower than 0.2 mm);
      * the piece the pad hangs on was cut somewhere else and lost a part (foc_g431 C37.1: one track 8 mm away).

    For each piece of the fill at the pad, the smallest first: the new copper in its moat that also lies at
    another part of the copper the pad hung on before - a piece of the pour that is separate now, or copper that is
    gone (more than the strip a track clears). An ISLAND - a piece that is smaller than another piece of the same
    copper - with nothing told to lie between: everything new that stands round it. The first piece that names
    something decides. Not fine yet where the piece at the pad is the large one: automation R4.2 - the pour the pad
    hangs on fell from 7612 to 4420 mm2 in 18 places - names 252 items of 56 nets (taking those within 10 mm of the
    pad first was tried: five rounds instead of three and 955 items instead of 811)."""
    reach = moat + 0.12
    ring = pad_shape.buffer(gap + 0.05)
    pieces = _thermals._polygons(fill_after)
    at_pad = sorted((piece for piece in pieces if piece.intersects(ring)), key=lambda piece: piece.area)
    if not at_pad:
        return set()
    homes = [former for former in _thermals._polygons(fill_before) if former.intersects(ring)]
    was = unary_union(homes) if homes else None
    home = was.buffer(0.01) if was is not None else None
    gone = []
    if was is not None:
        # copper that is gone for good - not the strip a track clears for itself (its width and twice the moat)
        gone = [part for part in _thermals._polygons(was.difference(fill_after))
                if not part.buffer(-(moat + 0.25)).is_empty]
    for piece in at_pad:
        siblings = [other for other in pieces if other is not piece
                    and (home is None or home.covers(other.representative_point()))]
        apart = siblings + gone
        if not apart:
            continue
        band = piece.buffer(reach)
        shapely.prepare(band)
        beside = [item for item in foreign if layer in item.layers and band.intersects(item.shape)]
        found = {item.uuid for item in beside if any(item.shape.distance(other) <= reach for other in apart)}
        if found:
            return found
        if beside and any(other.area > piece.area for other in siblings):
            return {item.uuid for item in beside}
    return set()


STARVED_REACH_MM = 3.0              # ASSUMED: how far from a starved pad the nearest new copper is still named when
#                                     nothing else explains the finding. Measured: public_devobordo J5.13 - the track
#                                     that does it is 2.65 mm away; automation R4.2 - three nets between 3.5 and 4.8
#                                     mm, none of them the cause (three rounds for nothing with 5 mm)


def _seams_at(zone, layer: str, outline) -> list:
    """The SEAMS of a zone's saved fill that cross `outline` (a closed line: the ring round a pad), as LineStrings.

    KiCad saves every piece of a fill as ONE closed point list; a hole is joined to it by a slit of no width - a
    line the list walks out and back, from the hole's leftmost corner to the next edge on its left, however far
    that is. Such a seam is no copper edge, but KiCad's test of the thermal spokes counts where the list crosses a
    ring round the pad, and a seam that runs through a spoke is counted with it. Measured 2026-12-01 on automation
    R4.2 (zone GND on F.Cu, the file's own numbers): ONE spoke 0.5 mm wide, and a seam 23.6 mm long from a hole at
    x = 138.92 to the pad at x = 115.32 through the middle of that spoke - KiCad reports nothing on the input; a
    new track that crosses the seam's line 21 mm from the pad makes the seam end there, and KiCad reports 'zone
    min spoke count 2; actual 1' with the copper within 3 mm of the pad the same to 0.0000 mm2."""
    found = []
    for ring in zone.fill_rings(layer):
        points = [(round(float(x), 6), round(float(y), 6)) for x, y in ring]
        if len(points) < 4:
            continue
        walked = set(zip(points, points[1:] + points[:1]))
        for start, end in walked:
            if start < end and (end, start) in walked:           # the same line out and back: a seam (once)
                seam = LineString([start, end])
                if seam.intersects(outline):
                    found.append(seam)
    return found


def _seam_cutters(zone_before, zone_after, layer: str, pad_shape, gap: float, foreign: Sequence[object],
                  moat: float) -> Set[str]:
    """The new copper of other nets that cut a seam KiCad counted as a spoke of the pad: every seam of the INPUT's
    fill that crosses the ring round the pad (the pad grown by half the thermal gap, where KiCad counts) and no
    longer does on the result - and, for each, the new copper whose moat lies on the seam's line between the pad
    and the hole the seam comes from (its right end: KiCad draws the slit from the hole's leftmost corner to the
    left). All of it: each one alone would end the seam before the pad."""
    outline = pad_shape.buffer(gap / 2.0).exterior
    was = _seams_at(zone_before, layer, outline)
    if not was:
        return set()
    now = _seams_at(zone_after, layer, outline) if zone_after is not None else []
    lost = [seam for seam in was
            if not any(abs(other.coords[0][1] - seam.coords[0][1]) < 1e-3 and other.intersects(seam.intersection(outline).buffer(1e-3))
                       for other in now)]
    found: Set[str] = set()
    for seam in lost:
        (ax, ay), (bx, by) = seam.coords[0], seam.coords[-1]
        part = seam
        if abs(ay - by) < 1e-6:
            # the slit runs from the hole (its right end) to the left: what can cut it off the pad lies between the
            # last place where it crosses the ring and the hole
            crossing = seam.intersection(outline)
            xs = [point.x for point in getattr(crossing, "geoms", [crossing]) if hasattr(point, "x")]
            if xs and max(xs) < max(ax, bx) - 1e-6:
                part = LineString([(max(xs), ay), (max(ax, bx), ay)])
        found |= {item.uuid for item in foreign if layer in item.layers and item.shape.distance(part) <= moat + 0.01}
    return found


def _nearest_net(shape, foreign: Sequence[object], reach: float = STARVED_REACH_MM) -> Set[str]:
    """The new copper of the ONE net that comes nearest to `shape` (a pad on its layer), as far as it lies within
    `reach` of it; nothing when no copper does. Equal distances: the net whose name sorts first."""
    near = [(round(item.shape.distance(shape), 6), item.net, item.uuid) for item in foreign]
    near = [entry for entry in near if entry[0] <= reach]
    if not near:
        return set()
    nearest = min(near)[1]
    return {uuid for _distance, net, uuid in near if net == nearest}


def _starved_pads(report: Optional[dict], names: Dict[str, str]) -> Set[tuple]:
    """{(REF.PAD, layer, x, y)} of the pads a report of KiCad calls starved (the place to 0.01 mm: a part may
    have several pads of one number)."""
    found: Set[tuple] = set()
    for violation in (report or {}).get("violations", []):
        if violation.get("excluded") or violation.get("type") != "starved_thermal":
            continue
        layer_match = _LAYER_IN_TEXT.search(violation.get("description", ""))
        layer = names.get(layer_match.group(1).strip()) if layer_match else None
        for item in violation.get("items", []):
            pad_match = _PAD_IN_ITEM.search(item.get("description", ""))
            if pad_match:
                pos = item.get("pos") or {}
                found.add((f"{pad_match.group(2)}.{pad_match.group(1)}", layer,
                           round(float(pos.get("x", 0.0)), 2), round(float(pos.get("y", 0.0)), 2)))
    return found


def _thermal_culprits(report: dict, before_filled: Board, after_filled: Board, new_copper: Sequence[object],
                      need_spokes: int, class_clearance: Optional[Dict[str, float]] = None,
                      before_report: Optional[dict] = None) -> Tuple[Set[str], int]:
    """The new copper that took the thermal spokes of a pad (`starved_thermal`), as little as will do.

    KiCad names the zone and the pad, never the track that did it. The spokes of every pad are known from KiCad's
    fill BEFORE the run (_thermals.spoke_regions); a spoke is lost when the fill after the run no longer has it.
    For a pad with too few spokes left, the lost spokes whose keep-out holds the fewest foreign nets are given
    back, just enough of them. Where the spokes are all there and the pour behind them was cut - a spoke that ends
    on an island, a piece that lost a part - the copper that parted the pour is taken (`_pour_cutters`); at last
    the new copper round the pad. The pad's own net is never a culprit. The pad is found by its name AND the place
    the report gives (a part may have several pads of one number), the layer by the name the board gives it.

    A pad that KiCad's report of the INPUT (`before_report`) calls starved already is the input's own and is left
    alone. Where nothing at the pad explains a NEW finding: (1) the new copper that cut a SEAM of the input's fill
    which ran through the pad's ring - KiCad counted it as a spoke (`_seam_cutters`; automation R4.2: the copper
    within 3 mm of the pad the same before and after, the one net that does it 17.6 mm away on the seam's line);
    (2) the nearest new copper of another net on the layer, one net a round, no further than STARVED_REACH_MM
    (public_devobordo J5.13 inside `pcbx route`, where a whole Freerouting result was rejected: the fill within
    2 mm of the pad the same, and KiCad feeds the pad again without ONE new track 2.65 mm away).
    -> (uuids of new copper, findings not explained)"""
    regions: Dict[Tuple[str, str], List[dict]] = {}
    for region in _thermals.spoke_regions(before_filled):
        regions.setdefault((region["pad"], region["layer"]), []).append(region)
    fills = _zone_fills(after_filled)
    fills_before: Optional[Dict[Tuple[str, str], object]] = None
    names = _layer_names(after_filled)
    inherited = _starved_pads(before_report, _layer_names(before_filled)) if before_report else set()
    chosen_nets: Set[str] = set()
    chosen: Set[str] = set()
    unexplained = 0
    for violation in report.get("violations", []):
        if violation.get("excluded") or violation.get("severity") != "error" or violation.get("type") != "starved_thermal":
            continue
        text = violation.get("description", "")
        layer_match = _LAYER_IN_TEXT.search(text)
        pad_name, pad_pos = None, None
        for item in violation.get("items", []):
            pad_match = _PAD_IN_ITEM.search(item.get("description", ""))
            if pad_match:
                pad_name, pad_pos = f"{pad_match.group(2)}.{pad_match.group(1)}", item.get("pos")
        layer = names.get(layer_match.group(1).strip()) if layer_match else None
        if pad_name is None or layer is None:
            unexplained += 1
            continue
        if (pad_name, layer, round(float((pad_pos or {}).get("x", 0.0)), 2),
                round(float((pad_pos or {}).get("y", 0.0)), 2)) in inherited:
            continue                                         # starved on the input already: not this run's
        try:
            pad = _pad_at(after_filled, pad_name, pad_pos)
        except Exception:
            unexplained += 1
            continue
        candidates = regions.get((pad_name, layer), [])
        region = min(candidates, key=lambda entry: math.hypot(entry["pos"][0] - pad.pos[0], entry["pos"][1] - pad.pos[1])
                     ) if candidates else None
        own = pad.net
        foreign = [item for item in new_copper if layer in item.layers and item.net != own]
        gap = region["gap"] if region else _thermals.DEFAULT_GAP_MM
        clearance = max(region["clearance"] if region else 0.2, float((class_clearance or {}).get(own, 0.0)))
        moat = max(clearance, MOAT_FLOOR_MM)
        fill = fills.get((own, layer))
        found: Set[str] = set()
        if "island" not in text and region is not None:
            lost = [index for index, bar in enumerate(region["bars"])
                    if fill is None or fill.intersection(bar).area < 0.5 * bar.area]
            options = []
            for index in lost:
                items = [item for item in foreign if item.shape.intersects(region["parts"][index])]
                if items:
                    options.append(({item.net for item in items}, {item.uuid for item in items}))
            still = len(region["bars"]) - len(lost)
            for _ in range(max(1, need_spokes - still)):
                if not options:
                    break
                options.sort(key=lambda option: (len(option[0] - chosen_nets), sorted(option[0])))
                nets, uuids = options.pop(0)
                found |= uuids
                chosen_nets |= nets
        if not found:
            # every spoke is still there: was a SEAM of the input's fill through the pad's ring counted as one, and
            # did new copper cut it? Then that copper is the whole explanation, wherever on the board it lies
            named = {item.get("uuid") for item in violation.get("items", [])}       # KiCad names the zone
            zones = [zone for zone in before_filled.copper_zones if zone.net == own and layer in zone.layers]
            for zone in [zone for zone in zones if zone.uuid in named] or zones:
                twin = next((other for other in after_filled.copper_zones if other.uuid == zone.uuid), None)
                found |= _seam_cutters(zone, twin, layer, pad.polygon(layer), gap, foreign, moat)
        if not found and fill is not None:
            if fills_before is None:
                fills_before = _zone_fills(before_filled)
            found = _pour_cutters(pad.polygon(layer), fill, fills_before.get((own, layer)), layer, foreign, moat, gap)
        if not found and "island" in text and fill is not None:
            # the spokes end on an island and nothing could be told to lie between it and the rest of the pour: the
            # net of other copper that borders the island most
            ring = pad.polygon(layer).buffer(gap + 0.05)
            islands = [piece for piece in _thermals._polygons(fill) if piece.intersects(ring)]
            if islands:
                band = unary_union(islands).buffer(moat + 0.08)
                weight: Dict[str, float] = {}
                touching: Dict[str, Set[str]] = {}
                for item in foreign:
                    if item.shape.intersects(band):
                        weight[item.net] = weight.get(item.net, 0.0) + item.shape.intersection(band).area
                        touching.setdefault(item.net, set()).add(item.uuid)
                already = sorted(net for net in weight if net in chosen_nets)
                net = already[0] if already else (max(sorted(weight), key=weight.get) if weight else None)
                if net is not None:
                    found = touching[net]
                    chosen_nets.add(net)
        if not found:
            ring = pad.polygon(layer).buffer(gap + moat + 0.3)
            found = {item.uuid for item in foreign if item.shape.intersects(ring)}
        if not found:
            # still nothing: the nearest new copper of another net on the layer, one net a round
            found = _nearest_net(pad.polygon(layer), foreign)
        if found:
            chosen |= found
        else:
            unexplained += 1
    return chosen, unexplained


_MODELS: "OrderedDict[tuple, Board]" = OrderedDict()      # filled boards read in this process, the last few
_WHOLE: "OrderedDict[tuple, dict]" = OrderedDict()        # open connections counted from their copper
_IN_FORCE: "OrderedDict[tuple, object]" = OrderedDict()   # the rules KiCad's DRC enforces, per input
_DERIVED: "OrderedDict[tuple, dict]" = OrderedDict()      # rules.json derived for an input that came without
_JOINED: "OrderedDict[tuple, object]" = OrderedDict()     # pcbx.route.connectivity of a filled board
_KEPT = 4


def _file_key(path) -> tuple:
    stat = Path(path).stat()
    return str(Path(path)), stat.st_size, stat.st_mtime_ns


def _remember(store: OrderedDict, key: tuple, make):
    """`store[key]`, made once; the least recently used entry goes when more than _KEPT are held."""
    if key in store:
        store.move_to_end(key)
        return store[key]
    value = store[key] = make()
    while len(store) > _KEPT:
        store.popitem(last=False)
    return value


def _filled_model(result: dict) -> Board:
    """The filled board of one KiCad check as a board model, read once (5 s for h743_fc). The model is kept in
    this module, by the file - never in `result`: that dict is the caller's (BUILDER-A hands the gate the check
    result of its own input and may write it into a JSON file afterwards)."""
    return _remember(_MODELS, _file_key(result["filled_board"]), lambda: Board.load(result["filled_board"]))


REPORT_CAP = 499                    # KiCad's DRC lists no more unconnected items than this (CASE-048)


def _uncapped(result: dict) -> dict:
    """A check result whose open connections are whole. KiCad's report ends at 499 unconnected items (the unrouted
    video_4layer has 1345): at the cap the nets beyond it read 0 open and "appear" as new open connections once a
    router has closed others. Then the count per net is taken from the copper of the filled board
    (pcbx.route.connectivity - KiCad's own count on every board it was compared on)."""
    if int(result.get("unconnected") or 0) < REPORT_CAP:
        return result

    def count() -> dict:
        from ..connectivity import Connectivity
        by_net = Connectivity(_filled_model(result)).by_net()
        return {"unconnected": sum(by_net.values()), "unconnected_by_net": by_net}

    return dict(result, **_remember(_WHOLE, _file_key(result["filled_board"]), count))


def _pad_label(pad) -> tuple:
    return pad.name, round(pad.pos[0], 3), round(pad.pos[1], 3)


def _weight(group: Sequence[object], joined) -> tuple:
    """How much of a net one of its pieces is: its pads, then the copper of its fill (mm2), then its items. When
    a net falls apart, the heaviest piece is "the rest" and the others are what was cut off; equal ones are
    taken in the order of the board file (the order `Connectivity` answers in)."""
    pads = sum(1 for item in group if hasattr(item, "number"))
    fill = sum(joined.shape(item).area for item in group if isinstance(item, tuple))
    return pads, round(float(fill), 3), len(group)


FENCE_ROUNDS = 2                    # ASSUMED: in this many rounds of `salvage` a part of a pour that was cut off loses
#                                     only its fence; from then on everything in its moat as well (a fence that does
#                                     not let the pour close must not cost the whole result its rounds)


class _Walls:
    """The new copper of other nets on one layer, as the walls between the pieces of a pour's fill.

    An item is AT a piece of fill when it is closer to it than the zone's clearance plus half its minimum thickness
    (KiCad leaves no web of fill thinner than that); two items are LINKED when no fill can stand between them
    (closer than twice the clearance plus the minimum thickness)."""

    def __init__(self, foreign: Sequence[object], layer: str):
        self.items = [item for item in foreign if layer in item.layers]
        self.shapes = [item.shape for item in self.items]
        self.tree = STRtree(self.shapes) if self.items else None
        self.known: Dict[object, Set[int]] = {}

    def at(self, shape, reach: float, key=None) -> Set[int]:
        """The items (by index) at a piece of fill. With `key` the answer is kept: the fill of the rest of a pour
        is asked for again by every part that was cut off it."""
        if self.tree is None:
            return set()
        if key is None or key not in self.known:
            found = {int(index) for index in self.tree.query(shape, predicate="dwithin", distance=reach)}
            if key is None:
                return found
            self.known[key] = found
        return self.known[key]

    def chain(self, starts: Set[int], goals: Set[int], link: float) -> Set[str]:
        """The fewest items, each linked to the next, from one of `starts` to one of `goals` (of equal chains the
        one whose items come first in the board file). -> uuids; empty when there is no such chain."""
        if not starts or not goals:
            return set()
        came: Dict[int, int] = {index: -1 for index in sorted(starts)}
        queue = deque(sorted(starts))
        end = next((index for index in queue if index in goals), None)
        while queue and end is None:
            index = queue.popleft()
            near = self.tree.query(self.shapes[index], predicate="dwithin", distance=link)
            for other in sorted(int(hit) for hit in near):
                if other not in came:
                    came[other] = index
                    if other in goals:
                        end = other
                        break
                    queue.append(other)
        found: Set[str] = set()
        while end is not None and end != -1:
            found.add(self.items[end].uuid)
            end = came[end]
        return found


def _fence(part: Sequence[object], others: Sequence[object], layer: str, foreign: Sequence[object],
           clearance: float, thickness: float = 0.25) -> Set[str]:
    """ONE shortest chain of new copper of other nets from a piece of fill that was cut off (`part`: its polygons on
    `layer`) to another part of the copper it was one piece with (`others`): what stands BETWEEN them where the
    least stands between them. With the connections of that chain gone the pour can close there again; the other
    copper round the piece may stay.
    -> uuids; empty when no chain of new copper alone reaches another part (old copper closes the gap, or the
    other parts have no fill on this layer)."""
    walls = _Walls(foreign, layer)
    reach = clearance + thickness / 2.0 + 0.02
    starts: Set[int] = set()
    for piece in part:
        starts |= walls.at(piece, reach)
    goals: Set[int] = set()
    for piece in others:
        goals |= walls.at(piece, reach)
    return walls.chain(starts, goals, 2.0 * clearance + thickness + 0.02)


def _cutters(joined, fills: Sequence[tuple], main: Sequence[tuple], rest: Sequence[tuple], foreign: Sequence[object],
             clearance_of: Dict[str, float], thickness_of: Optional[Dict[str, float]] = None, fence: bool = True,
             walls: Optional[Dict[str, "_Walls"]] = None, spare: Optional[Set[str]] = None) -> Set[str]:
    """The new copper of other nets that cut a part of a pour off. `fills`: the part's pieces of fill
    (`Connectivity` items: (kind, zone uuid, layer, ...)); `main`: the pieces of the heaviest part - the rest of
    the pour; `rest`: the pieces of the other parts that were cut off.

    For every piece its FENCE on its layer (`_Walls.chain`): the shortest chain of new copper to the main part,
    else to another part that was cut off (that one has a fence of its own). Where no piece of the part has a
    fence - old copper closes the gap, no other part has fill on that layer, or `fence` is off - all the new
    copper in the moat round the part's pieces is named, as the gate did before B-314. `spare` takes what the
    moats hold beyond the fences: `salvage` takes that off as well once fences have not let the pour close."""
    moat: Set[str] = set()
    for item in fills:
        moat |= set(_moat_makers(joined.shape(item), item[2], foreign, clearance_of.get(item[1], 0.2)))
    if not fence:
        return moat
    walls = {} if walls is None else walls
    thickness_of = thickness_of or {}

    def reach(piece: tuple) -> float:
        return clearance_of.get(piece[1], 0.2) + (thickness_of.get(piece[1]) or 0.25) / 2.0 + 0.02

    found: Set[str] = set()
    for item in fills:
        layer = item[2]
        if layer not in walls:
            walls[layer] = _Walls(foreign, layer)
        wall = walls[layer]
        starts = wall.at(joined.shape(item), reach(item), item)
        link = 2.0 * clearance_of.get(item[1], 0.2) + (thickness_of.get(item[1]) or 0.25) + 0.02
        for others in (main, rest):
            goals: Set[int] = set()
            for piece in others:
                if piece[2] == layer:
                    goals |= wall.at(joined.shape(piece), reach(piece), piece)
            chain = wall.chain(starts, goals, link)
            if chain:
                found |= chain
                break
    if not found:
        return moat
    if spare is not None:
        spare |= moat - found
    return found


def _split_culprits(net: str, before_joined, after_joined, new_copper: Sequence[object],
                    clearance_of: Dict[str, float], thickness_of: Optional[Dict[str, float]] = None,
                    fence: bool = True, spare: Optional[Set[str]] = None) -> Set[str]:
    """The new copper behind the new open connections of `net`, from the pieces of the net on the two filled
    boards (pcbx.route.connectivity - the count KiCad's DRC reports):
      * a piece of the net that holds no pad but new copper of the net: that copper (a stretch or a via the
        router left hanging - KiCad counts it as one more thing to connect);
      * a piece of BEFORE that is several pieces now: for every part but the heaviest (`_weight`), the FENCE -
        one shortest chain of new copper of other nets between the part's fill and the fill of the rest
        (`_cutters`; `spare` takes what else stands in the part's moat; with `fence` off, or where there is
        no such chain, all the new copper in the moat is named); a part without fill (a pad whose spokes
        were cut) is blamed on the new copper of other nets round the pad."""
    by_uuid = {item.uuid: item for item in new_copper}
    foreign = [item for item in new_copper if item.net != net]
    home: Dict[tuple, int] = {}
    for number, group in enumerate(before_joined.components(net)):
        for item in group:
            if hasattr(item, "number"):
                home[_pad_label(item)] = number
    parts: Dict[int, List[list]] = {}
    found: Set[str] = set()
    walls: Dict[str, _Walls] = {}
    for group in after_joined.components(net):
        pads = [item for item in group if hasattr(item, "number")]
        if not pads:
            found |= {item.uuid for item in group if not isinstance(item, tuple) and item.uuid in by_uuid}
            continue
        for origin in {home.get(_pad_label(pad)) for pad in pads}:
            if origin is not None:
                parts.setdefault(origin, []).append(group)
    for groups in parts.values():
        if len(groups) < 2:
            continue
        kept = max(groups, key=lambda group: _weight(group, after_joined))
        main = [item for item in kept if isinstance(item, tuple)]
        for group in groups:
            if group is kept:
                continue
            fills = [item for item in group if isinstance(item, tuple)]
            if fills:
                rest = [item for other in groups if other is not group and other is not kept
                        for item in other if isinstance(item, tuple)]
                found |= _cutters(after_joined, fills, main, rest, foreign, clearance_of, thickness_of, fence,
                                  walls, spare)
            if not fills:
                for pad in (item for item in group if hasattr(item, "number")):
                    for layer in pad.copper_layers:
                        ring = pad.polygon(layer).buffer(0.65)
                        found |= {item.uuid for item in foreign if layer in item.layers and item.shape.intersects(ring)}
    return found


def _moat_makers(piece, layer: str, foreign: Sequence[object], clearance: float) -> Dict[str, float]:
    """{uuid: area of overlap} of the new foreign copper on `layer` that lies in the moat round a piece of fill
    (closer to it than the zone clearance): the copper that cuts that piece off."""
    band = piece.buffer(clearance + 0.1)
    found: Dict[str, float] = {}
    for item in foreign:
        if layer in item.layers and item.shape.intersects(band):
            found[item.uuid] = item.shape.intersection(band).area
    return found


def _open_culprits(report: dict, worse_nets: Iterable[str], new_copper: Sequence[object], names: Dict[str, str],
                   after_filled: Optional[Board] = None, before_filled: Optional[Board] = None,
                   class_clearance: Optional[Dict[str, float]] = None, fence: bool = True,
                   spare: Optional[Set[str]] = None) -> Set[str]:
    """The new copper behind the connections that opened on nets which were better before. -> uuids

    The usual cause is a pour cut in pieces by new tracks: the net looks routed to the router, and after KiCad's
    refill a pad sits on a piece of the pour that no longer reaches the rest (CASE-005, CASE-007).

    With both filled boards the answer comes from the pieces of the net before and after (`_split_culprits`;
    `fence` and `spare` go on to it: the fence of a part that was cut off, and what else is in its moat).
    Where that names nothing - or a filled board is missing - KiCad's list is read, for each open connection of
    such a net:
      1. the pieces of its fill that hold the two ends are looked up, and the new copper of OTHER nets in the moat
         round the smaller of them is taken;
      2. else, when an end is itself new copper of the net (a stretch the router left hanging because it counted
         on the pour), that stretch is taken;
      3. else, when an end is a zone (KiCad then gives a corner of the zone's outline as the place, which says
         nothing): a pour fell into pieces. pcbx.route.connectivity names the pieces of the net on the filled
         board; for every piece but the one with the most pads, the new copper of other nets in the moat round
         its zone fill is taken;
      4. else the new copper of other nets near the two ends is taken."""
    worse = set(worse_nets)
    by_uuid = {item.uuid: item for item in new_copper}
    foreign = [item for item in new_copper if item.net not in worse]
    pieces: Dict[str, List[tuple]] = {}
    if after_filled is not None:
        for zone in after_filled.copper_zones:
            if zone.net in worse and not zone.teardrop:
                for layer in zone.layers:
                    for piece in _thermals._polygons(zone.fill(layer)):
                        pieces.setdefault(zone.net, []).append((layer, piece, _moat(zone, class_clearance)))
    found: Set[str] = set()
    cut_pours: Dict[str, Set[str]] = {}                      # net -> culprits, worked out once
    picture: Dict[str, object] = {}
    explained: Set[str] = set()
    if after_filled is not None and before_filled is not None:
        from ..connectivity import Connectivity
        picture["joined"] = Connectivity(after_filled)
        picture["clearance"] = {zone.uuid: _moat(zone, class_clearance) for zone in after_filled.copper_zones}
        before_joined = Connectivity(before_filled)
        thickness = {zone.uuid: float(getattr(zone, "min_thickness", 0.0) or 0.0)
                     for zone in after_filled.copper_zones}
        for net in sorted(worse):
            blamed = _split_culprits(net, before_joined, picture["joined"], new_copper, picture["clearance"],
                                     thickness, fence, spare)
            if blamed:
                found |= blamed
                explained.add(net)

    def cut_pour(net: str) -> Set[str]:
        if net not in cut_pours:
            makers: Set[str] = set()
            if "joined" not in picture:
                from ..connectivity import Connectivity
                picture["joined"] = Connectivity(after_filled)
                picture["clearance"] = {zone.uuid: _moat(zone, class_clearance) for zone in after_filled.copper_zones}
            joined = picture["joined"]
            groups = joined.components(net)
            if len(groups) > 1:
                main = max(groups, key=lambda group: _weight(group, joined))
                for group in groups:
                    if group is main:
                        continue
                    for item in group:
                        if isinstance(item, tuple):
                            makers |= set(_moat_makers(joined.shape(item), item[2], foreign,
                                                       picture["clearance"].get(item[1], 0.2)))
            cut_pours[net] = makers
        return cut_pours[net]

    for entry in report.get("unconnected_items", []):
        if entry.get("excluded"):
            continue
        ends = entry.get("items", [])
        net = None
        for end in ends:
            named = _NET_IN_ITEM.search(end.get("description", ""))
            if named:
                net = names.get(named.group(1), named.group(1))
                break
        if net not in worse or net in explained:
            continue
        holders = []
        for end in ends:
            text, pos = end.get("description", ""), end.get("pos") or {}
            if "x" not in pos or text.startswith("Zone"):
                continue                                     # a zone's position is a corner of its outline
            spot, layers = Point(pos["x"], pos["y"]).buffer(0.5), None
            pad_match = _PAD_IN_ITEM.search(text)
            if pad_match and after_filled is not None:
                try:
                    pad = _pad_at(after_filled, f"{pad_match.group(2)}.{pad_match.group(1)}", pos)
                    layers = set(pad.copper_layers)
                    spot = unary_union([pad.polygon(layer) for layer in pad.copper_layers]).buffer(0.65)
                except Exception:
                    pass
            holders += [(layer, piece, clearance) for layer, piece, clearance in pieces.get(net, [])
                        if (layers is None or layer in layers) and piece.intersects(spot)]
        if holders:
            layer, piece, clearance = min(holders, key=lambda holder: holder[1].area)
            makers = _moat_makers(piece, layer, foreign, clearance)
            if makers:
                found |= set(makers)
                continue
        own = {end["uuid"] for end in ends if end.get("uuid") in by_uuid and by_uuid[end["uuid"]].net == net}
        if own:
            found |= own
            continue
        cut: Set[str] = set()
        if after_filled is not None and any(end.get("description", "").startswith("Zone") for end in ends):
            cut = cut_pour(net)
        if cut:
            found |= cut
            continue
        for end in ends:
            pos = end.get("pos") or {}
            if "x" in pos and not end.get("description", "").startswith("Zone"):
                found |= _items_near(foreign, pos["x"], pos["y"], radius=2 * NEAR_MM)
    return found


def _plane_layers(layer_plan: Optional[dict], before_board: Board) -> Dict[str, str]:
    """{layer: role} of the layers whose zones must stay whole. From the layer plan when there is one; else the
    inner layers that carry zones and no track in the input (planes by use), as "gnd_plane"."""
    if layer_plan and layer_plan.get("layers"):
        return {entry["name"]: entry.get("role", "") for entry in layer_plan["layers"]
                if entry.get("role") in PLANE_ROLES}
    with_tracks = {track.layer for track in before_board.tracks}
    zone_layers = {layer for zone in before_board.copper_zones for layer in zone.layers}
    inner = before_board.copper_layers[1:-1]
    return {layer: "gnd_plane" for layer in inner if layer in zone_layers and layer not in with_tracks}


def zone_kinds(board: Board, layers: Dict[str, str], supply_nets: Optional[Iterable[str]] = None) -> Dict[tuple, str]:
    """{(net, layer): "plane" | "region" | "ground"} for every zone the gate judges (HR-SI-08 as refined by the
    owner, ACCEPTANCE_NOTES N-023; INTERFACES 5.4).

    A zone of a SUPPLY net on an inner layer is a PLANE when the zone outlines of its net cover at least 80 % of
    the board outline on that layer - the foundation's one measure, `board.supply_planes` - and a REGION otherwise.
    `supply_nets` (layer_plan.json names them) says which nets are supplies; then the supply zones of EVERY inner
    layer are judged, whatever role the plan gives the layer (h743_fc: three small supply zones on In4.Cu, a
    signal layer - the judge looks at them too). Without `supply_nets` every zone of a `power_regions` layer
    counts as a supply, and no other layer is looked at for supplies.
    A zone of another net on a layer the plan gives to planes (`layers`: roles gnd_plane / power_regions) is
    "ground": it may not fall into more pieces and may not be cut.

                                    region                                      plane             ground
      new via of another net        may pass: pieces, pads and vias, necks      may pass          may pass
                                    and "no cut" are judged on KiCad's fill
      new track of another net      not on or beside the fill                   the same          (no cut)
      after KiCad's fill            no more pieces, the same pads and vias,     the same without  no more pieces,
                                    no cut, no neck made too narrow for its     the necks         no cut
                                    current
    """
    kinds: Dict[tuple, str] = {}
    supplies = None if supply_nets is None else set(supply_nets)
    inner = set(board.copper_layers[1:-1])
    on_layer: Dict[str, Set[str]] = {}
    for zone in board.copper_zones:
        if zone.net and not zone.teardrop:
            for layer in zone.layers:
                on_layer.setdefault(layer, set()).add(zone.net)
    for layer in board.copper_layers:
        nets = sorted(on_layer.get(layer, ()))
        role = layers.get(layer)
        if role == "power_regions":
            fed = [net for net in nets if supplies is None or net in supplies]
        elif supplies is not None and layer in inner:
            fed = [net for net in nets if net in supplies]
        else:
            fed = []
        planes = set(board.supply_planes(layer, fed)) if fed else set()
        for net in nets:
            if net in fed:
                kinds[(net, layer)] = "plane" if net in planes else "region"
            elif role is not None:
                kinds[(net, layer)] = "ground"
    return kinds


def closed_layers(board: Board, layer_plan: Optional[dict]) -> Set[str]:
    """The copper layers no general net is sent to by a backend: the layers the layer plan gives to planes and
    supply regions and - because the gate judges the supply zones of EVERY inner layer (N-023), and a track of
    another net is never laid in the fill of one - an inner layer whose supply zones cover half the board outline
    or more, whatever the plan calls it. public_motormonster: In1.Cu is `signal` for the plan and holds three
    supply regions over 82 % of the board; Freerouting laid 90 tracks through them, and the gate took them all off
    again (K-300 v2's raw board, 2026-12-01). The supplies are the nets the plan names (`supply_nets`)."""
    closed = {entry["name"] for entry in (layer_plan or {}).get("layers", []) if entry.get("role") in PLANE_ROLES}
    supplies = set(_supply_nets(layer_plan) or ())
    if supplies:
        for layer in board.copper_layers[1:-1]:
            if layer in closed:
                continue
            zones = [zone for zone in board.copper_zones
                     if zone.net in supplies and not zone.teardrop and layer in zone.layers]
            if zones and board.outline_cover(zones) >= SUPPLY_LAYER_SHARE:
                closed.add(layer)
    return closed


def _supply_nets(layer_plan: Optional[dict]) -> Optional[List[str]]:
    """The supply nets a layer plan names (`supply_nets`, since N-021), or None when it does not say."""
    given = (layer_plan or {}).get("supply_nets")
    return list(given) if given is not None else None


def _cut_off(before_fill, after_fill) -> Tuple[List[object], List[object]]:
    """(cut, pieces): the pieces of a fill that are new parts of a piece it had before - of every old piece that
    is several pieces now, all but the largest - and all its pieces as they are now."""
    old, new = _thermals._polygons(before_fill), _thermals._polygons(after_fill)
    grown = [former.buffer(0.01) for former in old]
    parts: Dict[int, List[object]] = {}
    for piece in new:
        point = piece.representative_point()
        home = next((number for number, former in enumerate(grown) if former.covers(point)), None)
        parts.setdefault(-1 if home is None else home, []).append(piece)
    cut: List[object] = []
    for home, pieces in parts.items():
        if home >= 0 and len(pieces) > 1:
            largest = max(pieces, key=lambda piece: piece.area)
            cut += [piece for piece in pieces if piece is not largest]
    if not cut and len(new) > len(old) and new:
        largest = max(new, key=lambda piece: piece.area)
        cut = [piece for piece in new if piece is not largest]
    return cut, new


def _parted(cut: Sequence[object], pieces: Sequence[object], layer: str, foreign: Sequence[object], moat: float
            ) -> Tuple[Set[str], Set[str]]:
    """(fence, makers) for the pieces a fill fell into. `makers`: the new copper of other nets in the moat round a
    cut-off piece. `fence`: those of them that also bound ANOTHER piece of the fill - the copper that lies between
    two pieces and parts them (N-023c: only what stands at the break is taken off)."""
    fence: Set[str] = set()
    makers: Set[str] = set()
    by_uuid = {item.uuid: item for item in foreign}
    for piece in cut:
        found = set(_moat_makers(piece, layer, foreign, moat))
        makers |= found
        others = [other for other in pieces if other is not piece]
        for uuid in found:
            shape = by_uuid[uuid].shape
            if any(shape.distance(other) <= moat + 0.1 for other in others):
                fence.add(uuid)
    return fence, makers


def _tolerances() -> dict:
    """The tolerances of HR-SI-08 (knowledge/hard_rules.yaml params), with the values of ACCEPTANCE_NOTES N-023.
    `ground_cut_mm2`: what a GROUND plane may lose outside the antipads before the gate calls it cut - the size of
    an island the owner's rule for ground pours has removed anyway (HR-SI-04 island_area_min_mm2, 1.0 mm2). For a
    ground plane the judge asks for 80 % of the fillable outline under ground (N-023g) and only reports point (6);
    the gate takes a fence across one off all the same, and does not take a via off for a thermal spoke of 0.2 mm2
    (video_4layer with fastroute: two nets for 0.20 mm2 of a plane of 23 458 mm2).
    Both cut tolerances hold for each connected part of lost copper, not for their sum (N-023p)."""
    values = {"area_tolerance_mm2": AREA_TOLERANCE_MM2, "cut_tolerance_mm2": CUT_TOLERANCE_MM2,
              "neck_tolerance_mm": _necks.NECK_TOLERANCE_MM, "ground_cut_mm2": GROUND_CUT_MM2}
    try:
        from ... import knowledge
        kb = knowledge.load()
        for name in ("area_tolerance_mm2", "cut_tolerance_mm2", "neck_tolerance_mm"):
            try:
                values[name] = float(kb.hard_param("HR-SI-08", name))
            except Exception:                                # an older knowledge base: the value of the notes
                pass
        try:
            values["ground_cut_mm2"] = float(kb.hard_param("HR-SI-04", "island_area_min_mm2"))
        except Exception:
            pass
    except Exception:
        pass
    return values


def _rules_in_force(board_path):
    """The rules KiCad's DRC enforces for the board (project + rules file beside it), read once per content."""
    def read():
        from ...project import Project
        return Project.open(board_path).rules()

    return _remember(_IN_FORCE, _cache_key(Path(board_path)), read)


def _class_clearances(board_path, nets: Iterable[str]) -> Dict[str, float]:
    """{net: the clearance of its net class} from the rules in force; {} when the project cannot be read."""
    try:
        rules = _rules_in_force(board_path)
        return {net: float(rules.for_net(net).clearance or 0.0) for net in nets}
    except Exception:
        return {}


def _reach(zone, class_clearance: Optional[Dict[str, float]] = None) -> float:
    """The clearance the fill of a zone keeps to copper of other nets: the zone's own, or that of its net class
    where it is larger (a zone with clearance 0 takes the class's: multichannel_mixer)."""
    return max(float(zone.clearance or 0.0), float((class_clearance or {}).get(zone.net, 0.0)))


def _moat(zone, class_clearance: Optional[Dict[str, float]] = None) -> float:
    """How wide the moat round a piece of a zone's fill is searched for the copper that cut it: `_reach`, and never
    less than 0.2 mm."""
    return max(_reach(zone, class_clearance), MOAT_FLOOR_MM)


def _antipads(in_force, zone, layer: str, reach: float):
    """via -> the copper it may take out of `zone` before KiCad prunes the webs beside it, as the judge measures it
    (CHECKER-V's K-215, pcbx/checker/gate.py `_holes_of_the_run`): its land with the larger of the zone's clearance
    and the clearance the rules in force ask between the two nets, and its hole with the hole clearance.
    None without rules in force: the land with the zone's clearance."""
    if in_force is None:
        return None
    try:
        hole_clearance = float(in_force.hole_clearance())
    except Exception:
        hole_clearance = 0.0
    gaps: Dict[str, float] = {}

    def room(via):
        if via.net not in gaps:
            try:
                asked = float(in_force.clearance(zone.net, via.net, layer))
            except Exception:
                asked = 0.0
            gaps[via.net] = max(reach, asked)
        shape = via.shape.buffer(gaps[via.net])
        if hole_clearance > 0:
            try:
                shape = unary_union([shape, via.hole().buffer(hole_clearance)])
            except Exception:                                # a stand-in without a hole: the land decides
                pass
        return shape

    return room


def _rules_for(before_path, rules: Optional[dict], layer_plan: Optional[dict]) -> Tuple[Optional[dict], str]:
    """The rules.json the necks of the supply regions are judged by -> (rules | None, a note for the result).

    The caller's `rules` when it holds nets. A caller that hands none (the benchmark of the backends alone passes
    only `backend_options`) gets them derived from the project of the INPUT with the engine's own stage -
    pcbx.classify, pcbx.rules.currents, pcbx.rules.derive with the layer plan that stage makes itself, profile
    jlcpcb - once per input file (6 s on h743_fc); `layer_plan` is not used for it, so that the widths of an input
    are the same whatever plan a caller holds. None when that cannot be done (no schematic beside the input, the
    derivation fails): the regions are then held to the rule as it was written before."""
    if rules and rules.get("nets"):
        return rules, ""

    def derive() -> dict:
        try:
            from ... import rules as rules_module
            from ...project import Project
            from ...rules import currents as currents_module
            project = Project.open(before_path)
            if not project.has_schematic:
                return {"error": "the input has no schematic beside it"}
            classes = _classes_for(before_path)                  # the same ones HR-SI-06 reads
            if classes.get("error"):
                return {"error": classes["error"]}
            return {"rules": rules_module.derive(project, classes, currents_module.estimate(project, classes),
                                                 "jlcpcb")}
        except Exception as error:
            return {"error": f"{type(error).__name__}: {str(error).strip()[:160]}"}

    schematic = Path(before_path).with_suffix(".kicad_sch")      # the same board with and without it: two answers
    key = _cache_key(Path(before_path)) + (kfile.sha256_of(schematic) if schematic.is_file() else "",)
    found = _remember(_DERIVED, key, derive)
    if found.get("rules"):
        return found["rules"], ("the caller gave no rules.json: the widths the necks of the supply regions are judged "
                                "by were derived from the input's project (pcbx.rules.derive, profile jlcpcb)")
    return None, (f"no rules.json was given and none could be derived ({found.get('error')}): the supply regions are "
                  f"held to the rule as it was written before the owner's decision - no via of another net on or "
                  f"beside them")


def _joined_model(result: dict):
    """pcbx.route.connectivity on the filled board of one KiCad check, built once per file."""
    def build():
        from ..connectivity import Connectivity
        return Connectivity(_filled_model(result))

    return _remember(_JOINED, _file_key(result["filled_board"]), build)


def _held(board: Board, zone, layer: str) -> Dict[tuple, object]:
    """The pads and vias of the zone's net that its fill on `layer` holds:
    {("pad", name, x, y) | ("via", x, y): its copper there}. A pad is told by its name AND its place - a part may
    have several pads of one number (public_motormonster U3 has three numbered 57)."""
    fill = zone.fill(layer)
    if fill is None or fill.is_empty:
        return {}
    shapely.prepare(fill)
    held: Dict[tuple, object] = {}
    for pad in board.pads(zone.net):
        if layer in pad.copper_layers:
            shape = pad.polygon(layer)
            if fill.intersects(shape.buffer(0.01)):
                position = getattr(pad, "pos", None) or (shape.centroid.x, shape.centroid.y)
                held[("pad", pad.name, round(position[0], 3), round(position[1], 3))] = shape
    for via in board.vias:
        if via.net == zone.net and layer in via.layers and fill.intersects(via.shape.buffer(0.01)):
            held[("via", round(via.x, 3), round(via.y, 3))] = via.shape
    return held


def _lands_alone(board: Board, zone, layer: str, input_fill, reach: float) -> List[object]:
    """The pieces of a zone's fill that are the land of a via or pad of the zone's own net and nothing more
    (ACCEPTANCE_NOTES N-023q): (a) none of the piece was fill of the zone on the input, (b) it holds a via or a
    pad of its net, (c) it lies wholly inside the land of that via or the copper of that pad, grown by the zone's
    clearance. KiCad takes a zone out of a zone of lower priority by its fill as it stands before its islands are
    removed; where that fill keeps a hole round a via of the LOWER zone's net, the lower zone fills what the
    clearance leaves of the hole - the via's land (measured: 0.2741 mm2 under a 0.6 mm via by the judge, 0.323 mm2
    at the fixture of test_backend_necks.APourUnderARegion). Such a piece is reported; it is no piece of the zone
    for point (1), and none towards the one piece of a zone without fill on the input (N-023o)."""
    pieces = _thermals._polygons(zone.fill(layer))
    if len(pieces) < 2:
        return []
    lands = [via.shape for via in board.vias if via.net == zone.net and layer in via.layers]
    lands += [pad.polygon(layer) for pad in board.pads(zone.net) if layer in pad.copper_layers]
    rooms = [(land, land.buffer(reach + 0.01)) for land in lands if land is not None and not land.is_empty]
    known = input_fill is not None and not input_fill.is_empty
    found = []
    for piece in pieces:
        if not any(room.covers(piece) and land.intersects(piece) for land, room in rooms):
            continue                                         # (b) and (c)
        if known and piece.intersection(input_fill).area > _necks.TINY_MM2:
            continue                                         # (a): copper the zone had
        found.append(piece)
    return found


def _rails(before_filled: Board, after_filled: Board, kinds: Dict[tuple, str], new_copper: Sequence[object],
           routed_nets: Iterable[str] = (), rules: Optional[dict] = None,
           class_clearance: Optional[Dict[str, float]] = None, joined=None, cut_ground: bool = True,
           in_force=None, stand_ins: Optional[Dict[tuple, tuple]] = None) -> dict:
    """The zones of `kinds` before and after, by KiCad's own fills (HR-SI-08 as the owner refined it: ACCEPTANCE_NOTES
    N-023; `zone_kinds`). For every zone: (1) no more pieces than the input's fill - a zone WITHOUT fill in the
    input that has one piece now is no split (foc_g431: the zone of +BATT on In1.Cu comes alive with the first via
    of its net); in several pieces it is one, as it is for the judge ("a new zone in several pieces"). KiCad
    gives a zone of lower priority a piece under the land of each via of its net that passes a zone lying over
    it: for a supply plane or region such a piece - the land alone, `_lands_alone` - is reported and not counted
    (N-023q); for a ground plane only the pieces of the copper it had are counted. Any other new piece with no
    copper of another net at it counts, and the run's own copper of the zone's net that holds it is named;
    (2) plane / region: the pads and vias of its net it held; (6) no cut (`_necks.between`; for the zones of
    another net only with `cut_ground`: when a layer plan names the plane layers) - no connected part of the
    copper it lost outside the antipads is above the tolerance; the parts at most that large are pockets and
    are reported (N-023p); and with `rules` (5) the necks of the regions (`_necks.region_necks`). Culprits are
    only the new copper AT the break (N-023c).

    rules     rules.json with "nets" (the widths for the necks), or None: the necks are not judged here
    joined    pcbx.route.connectivity.Connectivity of `after_filled`, or a function that makes it (when needed)
    stand_ins {(zone uuid, layer): (board, zone)} for zones WITHOUT fill in the input at whose outline the run
              laid copper of other nets: KiCad's fill of the result without that copper is their "before"
              (N-023o; `_alive`, `_second_fill`) - so a fence across such a zone is still a cut
    in_force  the rules KiCad's DRC enforces (pcbx.designrules.Rules): the antipad of a via is its land with the
              larger of the zone's clearance and the clearance between the two nets, and its hole with the hole
              clearance - the judge's measure; without it the land with the zone's clearance

    -> {"ok", "checked", "changed": [{"net", "layer", "kind", "what", "checks", "pieces", "area_mm2", "culprits"}],
        "breaks": [{"check", "detail"}], "culprits": uuids, "necks": {...} | None,
        "planes" / "regions": [{"net", "layer", "area_mm2": [before, after], "pieces": [before, after]}] - the
        supply zones whose filled area changed (allowed; written into the notes),
        "literal_areas": [regions whose area changed although their own net was not routed] (N-023e),
        "islands": [{"net", "layer", "pieces", "area_mm2"}] - whole pieces KiCad removed (N-023m),
        "pockets": [{"net", "layer", "kind", "pockets", "area_mm2", "largest_mm2", "limit_mm2"}] - lost parts
        of 0.01 mm2 to the tolerance each (N-023p),
        "lands": [{"net", "layer", "pieces", "area_mm2"}] - pieces that are the land of a via or pad of the
        zone's net alone (N-023q; in "pieces" above they are not counted)}"""
    tolerance = _tolerances()
    routed = set(routed_nets)
    after_by_uuid = {zone.uuid: zone for zone in after_filled.copper_zones}
    changed, culprits, planes, regions, literal_areas, islands, pockets, lands = [], set(), [], [], [], [], [], []
    checked = 0
    for zone in before_filled.copper_zones:
        if not zone.net or zone.teardrop:
            continue
        other = after_by_uuid.get(zone.uuid)
        for layer in zone.layers:
            kind = kinds.get((zone.net, layer))
            if kind is None:
                continue
            checked += 1
            # what the zone was: KiCad's fill of the input - or, for a zone that had none there, of the result
            # without the run's copper of other nets at it (N-023o)
            was_board, was = (stand_ins or {}).get((zone.uuid, layer), (before_filled, zone))
            fill = was.fill(layer)
            fill_after = other.fill(layer) if other is not None else None
            pieces_before, area_before = was.pieces(layer), was.filled_area(layer)
            pieces_after = other.pieces(layer) if other is not None else 0
            area_after = other.filled_area(layer) if other is not None else 0.0
            reach = _reach(zone, class_clearance)
            moat = max(reach, MOAT_FLOOR_MM)
            thickness = float(getattr(zone, "min_thickness", 0.0) or 0.0)
            foreign = [item for item in new_copper if layer in item.layers and item.net != zone.net]
            what: List[str] = []
            checks: Set[str] = set()
            blamed: Set[str] = set()
            held_before = _held(was_board, was, layer) if kind in ("plane", "region") else {}
            room = _antipads(in_force, zone, layer, reach)
            # the tolerance of point (6) holds for each connected part of lost copper (N-023p)
            limit = tolerance["ground_cut_mm2"] if kind == "ground" else tolerance["cut_tolerance_mm2"]
            # (nothing is allowed for copper "lost to another zone": KiCad takes a zone out of a zone of lower
            # priority whether it has fill or not, so a via that fills it takes nothing - N-023n was withdrawn)
            found = _necks.between(fill, fill_after, foreign, reach, thickness, limit, antipad=room,
                                   held=list(held_before.values()))
            if found["islands"]:
                islands.append({"net": zone.net, "layer": layer, "pieces": len(found["islands"]),
                                "area_mm2": round(sum(found["islands"]), 3)})
            shown = [area for area in found["pockets"] if area >= _necks.POCKET_SHOWN_MM2]
            if shown and (kind != "ground" or cut_ground):
                pockets.append({"net": zone.net, "layer": layer, "kind": kind, "pockets": len(shown),
                                "area_mm2": round(sum(shown), 3), "largest_mm2": round(shown[0], 3),
                                "limit_mm2": limit})
            # N-023q: a piece that is the land of a via or pad of the zone's own net alone is no piece of a supply
            # zone - on the result, and in a stand-in for the input's fill (N-023o) the same
            if kind in ("plane", "region") and other is not None and pieces_after > 1:
                alone = _lands_alone(after_filled, other, layer, zone.fill(layer), reach)
                if alone:
                    pieces_after -= len(alone)
                    lands.append({"net": zone.net, "layer": layer, "pieces": len(alone),
                                  "area_mm2": round(sum(piece.area for piece in alone), 3)})
                if was is not zone and pieces_before > 1:
                    pieces_before -= len(_lands_alone(was_board, was, layer, zone.fill(layer), reach))
            # (1) no more pieces than before
            if kind == "ground" and pieces_after > pieces_before > 0:
                # a piece made only of copper the pour GAINED parts nothing: KiCad gives a pour of lower priority
                # a piece under the land of every via of its own net that passes a zone lying over it. For a
                # ground plane the pieces of the copper it HAD are counted (the judge counts none for ground)
                pieces_after = sum(1 for piece in _thermals._polygons(fill_after)
                                   if piece.intersection(fill).area > _necks.TINY_MM2)
            if pieces_after > pieces_before:
                cut, pieces = _cut_off(fill, fill_after)
                fence, makers = _parted(cut, pieces, layer, foreign, moat)
                if pieces_before > 0 or pieces_after > 1:
                    what.append(f"pieces {pieces_before} -> {pieces_after}")
                    checks.add("rails one piece")
                    blamed |= found["split"] or fence or makers
                    if not blamed:
                        # nothing of another net lies between the pieces: copper of the zone's OWN net that
                        # this run laid holds a new piece (its via inside a zone of higher priority) - that
                        # connection is named, so that not the whole result is refused for it
                        blamed |= {item.uuid for item in new_copper if item.net == zone.net
                                   and layer in item.layers
                                   and any(item.shape.distance(piece) <= 0.01 for piece in cut)}
            # (2) the pads and vias of its net that the fill held
            if kind in ("plane", "region") and other is not None:
                lost = set(held_before) - set(_held(after_filled, other, layer))
                if lost:
                    names = sorted(entry[1] if entry[0] == "pad" else f"via at ({entry[1]}, {entry[2]})" for entry in lost)
                    what.append(f"{len(lost)} pad(s) / via(s) of the net no longer in the fill: " + ", ".join(names[:4]))
                    checks.add("rails one piece")
                    for entry in lost:
                        spot = held_before[entry].buffer(moat + (0.45 if entry[0] == "pad" else 0.8))
                        blamed |= {item.uuid for item in foreign if item.shape.intersects(spot)}
            # (6) no cut: a via takes its antipad out of the zone and nothing more
            if (kind != "ground" or cut_ground) and found["parts"]:
                largest = max(part.area for part in found["parts"])
                what.append(f"{found['gone']:.2f} mm2 of the fill gone outside the antipads of the new vias in "
                            f"{len(found['parts'])} part(s) of more than {limit:g} mm2, the largest {largest:.2f} mm2 "
                            f"(filled area {area_before:.2f} -> {area_after:.2f} mm2): cut off by new copper of "
                            f"other nets")
                checks.add("no cut")
                blamed |= found["cut"] or _necks.bound(found["parts"], foreign, reach + thickness)
            if abs(area_after - area_before) > tolerance["area_tolerance_mm2"] and kind in ("plane", "region"):
                entry = {"net": zone.net, "layer": layer, "area_mm2": [round(area_before, 3), round(area_after, 3)],
                         "pieces": [pieces_before, pieces_after]}
                (planes if kind == "plane" else regions).append(entry)
                if kind == "region" and zone.net not in routed:
                    literal_areas.append(f"{zone.net} on {layer}")
            if not what:
                continue
            changed.append({"net": zone.net, "layer": layer, "kind": kind, "what": "; ".join(what),
                            "checks": sorted(checks), "pieces": [pieces_before, pieces_after],
                            "area_mm2": [round(area_before, 3), round(area_after, 3)], "culprits": len(blamed)})
            culprits |= blamed
    # (5) the necks of the regions
    necks = None
    if rules is not None and "region" in kinds.values():
        if joined is None:
            from ..connectivity import Connectivity
            joined = Connectivity(after_filled)
        elif callable(joined):
            joined = joined()
        found = _necks.region_necks(before_filled, after_filled, kinds, new_copper, rules, joined,
                                    lambda zone: _reach(zone, class_clearance))
        culprits |= found["culprits"]
        necks = {"judged": found["judged"], "below": found["below"],
                 "breaks": [entry["detail"] for entry in found["breaks"]], "inherited": found["inherited"],
                 "no_current": found["no_current"]}
    breaks: List[dict] = []
    for check, said in (("rails one piece", "no longer whole"), ("no cut", "cut")):
        entries = [entry for entry in changed if check in entry["checks"]]
        if entries:
            first = entries[0]
            breaks.append({"check": check, "detail": f"{len(entries)} zone(s) {said}, first: the {first['kind']} of "
                                                     f"{first['net']} on {first['layer']}: {first['what']}"})
    if necks and necks["breaks"]:
        breaks.append({"check": "narrowest part",
                       "detail": f"{len(necks['breaks'])} neck(s) of supply regions made too narrow for their current, "
                                 f"first: {necks['breaks'][0]}"})
    return {"ok": not breaks, "checked": checked, "changed": changed, "breaks": breaks, "culprits": culprits,
            "planes": planes, "regions": regions, "necks": necks, "literal_areas": literal_areas, "islands": islands,
            "pockets": pockets, "lands": lands}


def _alive(before_filled: Board, after_filled: Board, kinds: Dict[tuple, str], new_copper: Sequence[object],
           class_clearance: Optional[Dict[str, float]] = None) -> Dict[tuple, Set[str]]:
    """{(zone uuid, layer): uuids} for the judged zones that have NO fill in the input and fill on the result, with
    the new copper of other nets on or beside their outline (N-023o): such a zone has no "before" on the input.
    Where the run laid nothing of another net at it, the zone is taken as it is (one piece)."""
    after_by_uuid = {zone.uuid: zone for zone in after_filled.copper_zones}
    found: Dict[tuple, Set[str]] = {}
    for zone in before_filled.copper_zones:
        if not zone.net or zone.teardrop:
            continue
        other = after_by_uuid.get(zone.uuid)
        for layer in zone.layers:
            if kinds.get((zone.net, layer)) is None or other is None or zone.pieces(layer) or not other.pieces(layer):
                continue
            reach = _reach(zone, class_clearance)
            outline = zone.outline
            near = {item.uuid for item in new_copper if item.net != zone.net and layer in item.layers
                    and item.shape.distance(outline) <= reach}
            if near:
                found[(zone.uuid, layer)] = near
    return found


def _second_fill(before_path, candidate_path, uuids: Iterable[str], work) -> Board:
    """The candidate without the items `uuids`, filled by KiCad under the project of the input - the "before" of
    the zones of one net that have no fill on the input (N-023o). One KiCad job (`_second_fills`)."""
    work = Path(work)
    (work / "filled").mkdir(parents=True, exist_ok=True)
    drop = set(uuids)
    board = Board.load(candidate_path)
    for item in [item for item in list(board.tracks) + list(board.vias) if item.uuid in drop]:
        board.remove(item)
    stem = Path(before_path).stem
    kicad.copy_project_context(Path(before_path).parent, work, stem, with_schematic=False)
    bare = board.save(work / Path(candidate_path).name)
    kicad.copy_project_context(Path(before_path).parent, work / "filled", stem, with_schematic=False)
    filled = work / "filled" / Path(candidate_path).name
    kicad.refill_zones(bare, filled)
    return Board.load(filled)


def _second_fills(before_path, candidate_path, alive: Dict[tuple, Set[str]], before_filled: Board, work,
                  fill=None) -> Tuple[Optional[Dict[tuple, tuple]], str]:
    """The stand-ins for the zones `_alive` named, and what the notes say about them:
    ({(zone uuid, layer): (board, zone)} | None, text). One fill PER NET that has such a zone - the candidate
    without the run's copper of other nets at the zones of THAT net. Taken off in one go for the whole board,
    a via of net B that stands at a zone of net A can be the only tie of a zone of B: that zone then comes up
    empty in the fill it is compared with, and a fence across it passes (CHECKER-V's measurement on the judge,
    K-217). A zone that has no fill in the second fill of its own net is left to point (1), and named.
    `fill`: the function that makes one fill (`_second_fill`; a test hands its own)."""
    fill = fill or _second_fill
    net_of = {zone.uuid: zone.net for zone in before_filled.copper_zones}
    by_net: Dict[str, Set[str]] = {}
    for key, uuids in alive.items():
        by_net.setdefault(net_of[key[0]], set()).update(uuids)
    stand_ins: Dict[tuple, tuple] = {}
    failed: List[str] = []
    for number, (net, uuids) in enumerate(sorted(by_net.items())):
        keys = [key for key in sorted(alive) if net_of[key[0]] == net]
        try:
            second = fill(before_path, candidate_path, uuids, Path(work) / f"without_{number}")
        except Exception as error:
            failed.append(f"{net} ({type(error).__name__}: {str(error).strip()[:120]})")
            continue
        zones_there = {zone.uuid: zone for zone in second.copper_zones}
        empty = [key for key in keys if key[0] not in zones_there or not zones_there[key[0]].pieces(key[1])]
        stand_ins.update({key: (second, zones_there[key[0]]) for key in keys if key not in empty})
        if empty:
            failed.append(f"{net} (no fill on {', '.join(sorted({key[1] for key in empty}))} without the run's "
                          f"copper of other nets)")
    said = []
    if stand_ins:
        said.append(f"{len(stand_ins)} zone(s) without fill on the input were measured against KiCad's fill of the "
                    f"result without the run's copper of other nets at them (N-023o; one fill for each of "
                    f"{len(by_net)} net(s))")
    if failed:
        said.append("zone(s) without fill on the input of which only the pieces are judged: " + "; ".join(failed))
    return (stand_ins or None), "; ".join(said)


def _region_touches(before_filled: Board, kinds: Dict[tuple, str], new_copper: Sequence[object],
                    class_clearance: Optional[Dict[str, float]] = None) -> Dict[str, Dict[str, Set[str]]]:
    """The new copper of ANOTHER net that lies on or beside a supply zone - closer than the zone's clearance to the
    fill the zone had before the run:

        {"region": {net: uuids of TRACKS}, "plane": {net: uuids of TRACKS}, "vias": {net: uuids of VIAS at a region}}

    A track of another net is never laid in the fill of a supply zone (HR-SI-08, point (4) of N-023): "region" and
    "plane" are breaks. A via of another net passes a plane with its antipad and, since the owner's decision, a
    region as well: "vias" is the count of the rule as it was written before (N-023e: "its land plus the zone
    clearance stays outside") - a break only where the necks cannot be judged for want of currents.
    Needs no new fill: the zone as it was is the measure. (A zone of another net that lies over the region is
    out of the region's fill already, filled or not: a track in it is not at the region's fill.)"""
    found: Dict[str, Dict[str, Set[str]]] = {"region": {}, "plane": {}, "vias": {}}
    for zone in before_filled.copper_zones:
        if not zone.net or zone.teardrop:
            continue
        for layer in zone.layers:
            kind = kinds.get((zone.net, layer))
            if kind not in ("plane", "region"):
                continue                                     # no supply: the rule about supply zones is not for it
            fill = zone.fill(layer)
            if fill is None or fill.is_empty:
                continue
            reach = _reach(zone, class_clearance)
            minx, miny, maxx, maxy = fill.bounds
            shapely.prepare(fill)
            for item in new_copper:
                if item.net == zone.net or layer not in item.layers:
                    continue
                track = hasattr(item, "start")
                if not track and kind == "plane":
                    continue                                 # a via of another net passes a plane with its antipad
                shape = item.shape
                left, bottom, right, top = shape.bounds
                if right < minx - reach or left > maxx + reach or top < miny - reach or bottom > maxy + reach:
                    continue
                if fill.intersects(shape) or shape.distance(fill) < reach - 1e-6:
                    found[kind if track else "vias"].setdefault(zone.net, set()).add(item.uuid)
    return found


def _touch_breaks(touches: Dict[str, Dict[str, Set[str]]], literal: bool = False) -> List[tuple]:
    """[(check, detail, uuids)] for what `_region_touches` found: one entry for the tracks at regions, one for the
    tracks in planes and - `literal`: no currents to judge the necks by - one for the vias at regions."""
    found = []
    for kind, check, text in (("region", "supply regions", "{count} new track(s) of other nets on or beside the region(s) of "),
                              ("plane", "supply planes", "{count} new track(s) of other nets in the plane(s) of ")):
        if touches.get(kind):
            uuids = set().union(*touches[kind].values())
            found.append((check, text.format(count=len(uuids)) + ", ".join(sorted(touches[kind])[:6]), uuids))
    if literal and touches.get("vias"):
        uuids = set().union(*touches["vias"].values())
        found.append(("supply regions", f"{len(uuids)} new via(s) of other nets on or beside the region(s) of "
                      + ", ".join(sorted(touches["vias"])[:6]) + " - without currents their necks cannot be judged: "
                      "the rule as it was written before holds", uuids))
    return found


def _zone_notes(rails: dict, touches: Dict[str, Dict[str, Set[str]]], literal: bool, rules_note: str) -> List[str]:
    """What a result says about its supply zones: the filled area each plane and region lost, the necks that are
    below their width without this run having made them, and - for comparison only - what the rule as it was
    written before the owner's decision would have refused (ACCEPTANCE_NOTES N-023e)."""
    notes: List[str] = []
    for key, label, passage in (("planes", "supply plane", "through vias of other nets pass a plane with their "
                                                           "antipads (N-021, N-023a)"),
                                ("regions", "supply region", "vias of other nets may pass through a region "
                                                             "(N-023b)")):
        for entry in rails.get(key) or []:
            area_before, area_after = entry["area_mm2"]
            notes.append(f"{label} {entry['net']} on {entry['layer']}: filled area {area_before:.2f} -> "
                         f"{area_after:.2f} mm2 ({area_after - area_before:+.2f}) - {passage}; it is in no more pieces "
                         f"than before ({entry['pieces'][1]}) and holds the pads and vias it held")
    necks = rails.get("necks") or {}
    for entry in rails.get("islands") or []:
        notes.append(f"{entry['pieces']} piece(s) of the fill of {entry['net']} on {entry['layer']} that held no pad and "
                     f"no via ({entry['area_mm2']:.2f} mm2) are gone: islands that KiCad removes once the zone is "
                     f"connected - no new copper of another net lies at them, so it is no cut (N-023f)")
    for entry in rails.get("lands") or []:
        notes.append(f"{entry['pieces']} piece(s) of the fill of {entry['net']} on {entry['layer']} are the land of a "
                     f"via or pad of the net alone ({entry['area_mm2']:.2f} mm2, none of it fill on the input), in "
                     f"the hole a zone lying over it keeps round it: reported, not counted as pieces (N-023q)")
    for entry in rails.get("pockets") or []:
        notes.append(f"{entry['pockets']} pocket(s) of the fill of {entry['net']} on {entry['layer']} are gone between "
                     f"the antipads of the new vias: {entry['area_mm2']:.2f} mm2 together, the largest "
                     f"{entry['largest_mm2']:.2f} mm2 - each at most {entry.get('limit_mm2', CUT_TOLERANCE_MM2):g} mm2, "
                     f"so it is reported and no cut (N-023p)")
    if necks.get("inherited"):
        notes.append(f"{len(necks['inherited'])} neck(s) of supply regions are below the IPC-2152 width of their "
                     f"current and were not made by this run (N-023c), first: {necks['inherited'][0]}")
    if necks.get("no_current"):
        notes.append("supply regions of nets without a current in rules.json - their necks are not judged: "
                     + ", ".join(necks["no_current"][:6]))
    vias = touches.get("vias") or {}
    count = len(set().union(*vias.values())) if vias else 0
    areas = rails.get("literal_areas") or []
    if (count or areas) and not literal:
        said = []
        if count:
            said.append(f"{count} via(s) of other nets on or beside the supply region(s) of " + ", ".join(sorted(vias)[:6]))
        if areas:
            said.append(f"the changed filled area of {len(areas)} region(s) whose own net was not routed ("
                        + ", ".join(areas[:4]) + ")")
        notes.append("for comparison only (N-023e): the rule as it was written before the owner's decision of "
                     "2026-12-01 would have refused " + " and ".join(said))
    if rules_note:
        notes.append(rules_note)
    return notes


_CLASSES: "OrderedDict[tuple, dict]" = OrderedDict()      # pcbx.classify of an input, per input


def _classes_for(before_path) -> dict:
    """classes.json of the INPUT's project (pcbx.classify.classify_nets), worked out once per input file -
    {"error": text} when it cannot be. A backend inside `pcbx route` is handed the board without its schematic:
    the classes then come from the board's own netlist. Measured 2026-12-02 on the nine boards of the twelve raw
    results of external_k300_v2 (tmp/builder-b/look_crystals.py): the crystals and the ground nets are the same
    with the schematic and without it on all nine; 0.1 to 2.9 s from the board alone, 1.1 to 6.5 s with the
    schematic."""
    def derive() -> dict:
        try:
            from ... import classify
            from ...project import Project
            return classify.classify_nets(Project.open(before_path))
        except Exception as error:
            return {"error": f"{type(error).__name__}: {str(error).strip()[:160]}"}

    schematic = Path(before_path).with_suffix(".kicad_sch")      # the same board with and without it: two answers
    key = _cache_key(Path(before_path)) + (kfile.sha256_of(schematic) if schematic.is_file() else "",)
    return _remember(_CLASSES, key, derive)


def _crystal_growth() -> float:
    """knowledge/hard_rules.yaml HR-SI-06 params.courtyard_growth_mm (0.2 mm, ASSUMED there)."""
    try:
        from ... import knowledge
        return float(knowledge.load().hard_param("HR-SI-06", "courtyard_growth_mm"))
    except Exception:                                        # the knowledge base is data: the value of the notes
        return 0.2


def _crystals(before_path, board: Board, rules: Optional[dict]) -> Tuple[List[tuple], str]:
    """The crystals HR-SI-06 keeps free -> ([(reference, area, nets allowed in it)], where they were taken from).

    The area is the part's courtyard grown by 0.2 mm; allowed are the crystal's own nets, the ground nets and
    copper without a net - what the judge measures (pcbx.checker.checks_place.crystal_foreign) and what the
    engine's own router keeps to (Router.keep_out_crystals). The crystals and the ground nets are the caller's
    when its rules name them ("crystals": [{"ref", "nets"}] and "ground_nets", as in classes.json); otherwise
    pcbx.classify is asked for the input's project (`_classes_for`). A crystal that is not populated is skipped,
    as by the judge."""
    if rules and isinstance(rules.get("crystals"), list) and isinstance(rules.get("ground_nets"), list):
        listed, ground, source = rules["crystals"], set(rules["ground_nets"]), "the rules of the call"
    else:
        classes = _classes_for(before_path)
        if classes.get("error"):
            return [], f"the crystals of the input could not be told ({classes['error']}): HR-SI-06 was not checked"
        listed = classes.get("crystals") or []
        ground = set(classes.get("ground_nets") or ())
        ground |= {net for net, entry in (classes.get("nets") or {}).items()
                   if isinstance(entry, dict) and entry.get("class") == "gnd"}
        source = "pcbx.classify of the input's project"
    growth = _crystal_growth()
    found: List[tuple] = []
    for entry in listed:
        try:
            footprint = board.fp(entry.get("ref"))
            area = None if footprint.dnp else footprint.courtyard()
        except Exception:                                    # a crystal of the classes that the board does not hold
            area = None
        if area is None or area.is_empty:
            continue
        found.append((entry.get("ref"), area.buffer(growth), set(entry.get("nets") or ()) | ground | {""}))
    return found, source


def _under_crystals(new_copper: Sequence[object], crystals: Sequence[tuple]) -> Tuple[List[str], Set[str]]:
    """HR-SI-06 on the new copper: a track of another net whose centre line runs inside the area of a crystal, a
    via of another net whose land reaches into it - the judge's own measure. On EVERY layer: the rule frees the
    layers below the first solid ground plane, but which layer is such a plane is measured by the judge on the
    filled result; the gate keeps all layers free, as the engine's own router does.
    -> ([one text per crystal with such copper], uuids)"""
    texts: List[str] = []
    found: Set[str] = set()
    for ref, area, allowed in crystals:
        frame = area.bounds
        tracks, vias = [], []
        for item in new_copper:
            if item.net in allowed:
                continue
            reach = item.shape.bounds
            if reach[0] > frame[2] or reach[2] < frame[0] or reach[1] > frame[3] or reach[3] < frame[1]:
                continue
            if hasattr(item, "start"):
                if LineString(item.points).intersection(area).length > 1e-6:
                    tracks.append(item)
            elif item.shape.intersects(area):
                vias.append(item)
        if tracks or vias:
            nets = sorted({item.net for item in tracks + vias})
            texts.append(f"{len(tracks)} new track(s) and {len(vias)} new via(s) of {len(nets)} other net(s) under "
                         f"{ref}: {', '.join(nets[:4])}" + (f" and {len(nets) - 4} more" if len(nets) > 4 else ""))
            found |= {item.uuid for item in tracks + vias}
    return texts, found


FAST_CLASSES = ("clock_crystal", "high_speed", "diff_pair")     # the judge's fast nets (pcbx.checker.context)
GUARD_WIDTH_MM = 0.15               # ASSUMED: a guard of the fence round a crystal (the narrowest track of the
#                                     manufacturing profiles is 0.1 mm)
GUARD_GAP_MM = 0.25                 # ASSUMED: between two guards of the hatch in a crystal's area - less than the
#                                     narrowest track with its clearances (0.1 + 2 x 0.1 mm), and than any via
GUARD_MIN_MM = 0.1                  # a guard shorter than this is not laid
GUARD_SLACK_MM = 0.02               # beyond the clearance, between a guard and copper of another net


def _lines_of(shape) -> List[LineString]:
    """The line strings in what an intersection gave back."""
    if shape is None or shape.is_empty:
        return []
    if shape.geom_type == "LineString":
        return [shape]
    return [part for part in getattr(shape, "geoms", ()) for part in _lines_of(part)]


def keep_guards(before_path, board: Board, filled_board_path, wanted: Iterable[str], rules: Optional[dict],
                layer_plan: Optional[dict], zone_clearance: bool = False) -> List[dict]:
    """B-318 (3), behind SWITCH: where the router that gets a copy of `board` is to lay NOTHING - as GUARD
    TRACKS that exist only in that copy (`_common.routing_copy(guards=...)`, the way the thermal spokes are
    held: locked copper of a ground net, which every router keeps its clearance to). Rule areas would say it
    more plainly, but a keep-out of the DSN is not kept by Freerouting or fastroute (ROUTER_SURVEY finding 4:
    5 tracks inside six boxes). Today such copper is laid, found by the gate or by the engine's judge, and
    taken off with its whole piece; with the guards the router goes round.

      * THE REFERENCE UNDER THE FAST TRACKS that are on the board already (the engine lays them before a
        backend is called): on the reference layer of the track's layer (layer plan: `reference`), where
        KiCad's fill of the input has ground copper under the whole width of the track, a guard of that
        ground net with the track's width. A track or via of another net there would open the ground under
        the fast net - HR-SI-02 measures it, and the judge names the fast net for it, not the copper that
        took its ground.
      * UNDER A CRYSTAL, on every copper layer: its area as HR-SI-06 draws it (`_crystals`: the courtyard
        grown by 0.2 mm) is fenced and hatched with guards of a ground net - ground may be there, by the
        rule - wherever they keep the clearance to the copper of other nets. A crystal with a pad of a net
        the router is asked for gets none: the router has to reach that pad, and the gate takes foreign
        copper under it off afterwards, as before.

    filled_board_path   the input as KiCad filled it (the gate's `before_state`)
    zone_clearance      B-365 (the backend's option `guard_zone_clearance`, set by the route stage's flow behind
                        L-761): the guard under a fast track is as wide as THE GROUND ZONE's OWN CLEARANCE asks. A
                        via of another net cuts its hole into the plane with the zone's clearance, the routers keep
                        the net class's to the guard: where the zone's is the larger, a guard of the track's width
                        lets a via stand where its hole takes the ground from under the track (video_4layer: the
                        zone 0.4 mm, the class 0.2 mm - one via of the router 0.746 mm beside each of two fast nets
                        where 0.945 keeps the plane whole, HR-SI-02 on both). The guard is wider by twice the
                        difference (and two slacks) where the fill holds that width, the track's width where it
                        holds only that.
    Fast and ground nets: the classes of rules.json (`nets[net]["class"]`), else pcbx.classify of the
    input (`_classes_for`).
    No guard is ever of a net the router is asked for. The guards exist ONLY in the router's copy: its answer
    comes onto the model of the input by net, layer and coordinate, and `_common.without_guards` takes off
    what a router hands back of them.
    -> [{"net", "layer", "start", "end", "width", "pad": what it guards}] - empty with the switch off."""
    if not held_to_the_engine():
        return []
    asked = set(wanted or ())
    listed = (rules or {}).get("nets")
    if isinstance(listed, dict) and listed:
        classes = {net: (entry or {}).get("class") for net, entry in listed.items() if isinstance(entry, dict)}
    else:
        found = _classes_for(before_path)
        classes = {net: (entry or {}).get("class") for net, entry in (found.get("nets") or {}).items()
                   if isinstance(entry, dict)}
    fast = {net for net, kind in classes.items() if kind in FAST_CLASSES}
    ground = {net for net, kind in classes.items() if kind == "gnd"}
    layers = list(board.copper_layers)
    filled = Board.load(filled_board_path)
    fills: Dict[str, List[tuple]] = {}                    # layer -> [(ground net, its fill, the zone's clearance)]
    for zone in filled.copper_zones:
        if zone.net not in ground:
            continue
        for layer in zone.layers:
            shape = zone.fill(layer)
            if not shape.is_empty:
                fills.setdefault(layer, []).append((zone.net, shape, float(zone.clearance or 0.0)))
    guards: List[dict] = []
    seen: Set[tuple] = set()

    def clearance_of(net: str) -> float:
        entry = listed.get(net) if isinstance(listed, dict) else None
        try:
            return max(MOAT_FLOOR_MM, float((entry or {}).get("clearance_mm") or 0.0))
        except (TypeError, ValueError):
            return MOAT_FLOOR_MM

    def lay(net: str, layer: str, line: LineString, width: float, what: str) -> None:
        if net in asked:                                 # the router lays copper of this net itself: a guard
            return                                       # of it could not be told from what it brings back
        corners = list(line.coords)                      # a guard is a straight track: one per stretch
        for start, end in zip(corners, corners[1:]):
            if math.hypot(end[0] - start[0], end[1] - start[1]) < GUARD_MIN_MM:
                continue
            key = (net, layer, round(start[0], 3), round(start[1], 3), round(end[0], 3), round(end[1], 3))
            if key in seen:
                continue
            seen.add(key)
            guards.append({"net": net, "layer": layer, "start": (round(start[0], 4), round(start[1], 4)),
                           "end": (round(end[0], 4), round(end[1], 4)), "width": round(width, 4), "pad": what})

    # the reference under the fast tracks
    reference = {entry.get("name"): entry.get("reference") for entry in (layer_plan or {}).get("layers") or []
                 if entry.get("reference") in layers}
    eroded: Dict[tuple, object] = {}
    broad: Dict[tuple, Optional[tuple]] = {}              # B-365: (the wide guard's width, where the fill holds it)
    for track in board.tracks:
        under = reference.get(track.layer)
        if track.net not in fast or not under or under not in fills:
            continue
        width = round(float(track.width), 4)
        points = list(track.points)
        for index, (net, shape, gap) in enumerate(fills[under]):
            key = (under, index, width)
            if key not in eroded:
                # a fill keeps its ZONE's clearance to other copper; the routers keep the net class's to the guard
                more = max(0.0, clearance_of(net) - gap) if gap > 0.0 else 0.0
                eroded[key] = shape.buffer(-(width / 2.0 + more + GUARD_SLACK_MM))
                if not eroded[key].is_empty:
                    shapely.prepare(eroded[key])
                # B-365: where the zone's own clearance is larger than the one the routers keep to the guard, the guard
                # that keeps a via's hole off the ground under the track is wider by twice the difference
                wider = 2.0 * (gap - clearance_of(net)) if zone_clearance and gap > clearance_of(net) + 1e-9 else 0.0
                broad[key] = None
                if wider > 0.0:
                    room = shape.buffer(-(width / 2.0 + wider / 2.0 + 2.0 * GUARD_SLACK_MM))
                    if not room.is_empty:
                        broad[key] = (round(width + wider + 2.0 * GUARD_SLACK_MM, 4), room)
            inside = eroded[key]
            if inside.is_empty:
                continue
            for start, end in zip(points, points[1:]):
                segment = LineString([start, end])
                if segment.length >= GUARD_MIN_MM and inside.intersects(segment):
                    held = segment.intersection(inside)
                    if broad[key] is not None:               # the wide guard where the fill holds it ...
                        wide = segment.intersection(broad[key][1])
                        for line in _lines_of(wide):
                            lay(net, under, line, broad[key][0], f"the reference under {track.net}")
                        held = held.difference(wide.buffer(1e-6)) if not wide.is_empty else held
                    for line in _lines_of(held):             # ... and the track's own width where only that fits
                        lay(net, under, line, width, f"the reference under {track.net}")

    # the crystals
    crystals = [(ref, area) for ref, area, _allowed in _crystals(before_path, board, rules)[0]]
    on_board = set(board.net_pads())
    fence_net = next((net for net in sorted(ground) if net in on_board and net not in asked), None)
    if crystals and fence_net is not None:
        reach = clearance_of(fence_net) + GUARD_WIDTH_MM / 2.0 + GUARD_SLACK_MM    # a guard's centre line to foreign copper
        for ref, area in crystals:
            try:
                pads = {pad.net for pad in board.fp(ref).pads if pad.net}
            except Exception:
                pads = set()
            if pads & asked:
                continue
            x0, y0, x1, y1 = area.bounds
            near = area.buffer(reach + 1.0)
            ring = area.buffer(-GUARD_WIDTH_MM / 2.0).simplify(GUARD_WIDTH_MM / 5.0)
            pattern = [] if ring.is_empty else [LineString(list(part.exterior.coords))
                                                 for part in _thermals._polygons(ring)]
            pitch = GUARD_WIDTH_MM + GUARD_GAP_MM
            level = y0 + pitch
            while level < y1 - pitch / 2.0:
                pattern.extend(_lines_of(LineString([(x0 - 1.0, level), (x1 + 1.0, level)]).intersection(ring)))
                level += pitch
            for layer in layers:
                foreign = [pad.polygon(layer) for pad in filled.pads() if pad.net not in ground and pad.on_layer(layer)]
                foreign += [item.shape for item in list(filled.tracks) + list(filled.vias)
                            if item.net not in ground and layer in item.layers]
                foreign += [zone.fill(layer) for zone in filled.copper_zones
                            if zone.net not in ground and layer in zone.layers]
                foreign = [shape for shape in foreign if shape is not None and not shape.is_empty
                           and shape.intersects(near)]
                blocked = unary_union(foreign).buffer(reach) if foreign else None
                for line in pattern:
                    free = line if blocked is None else line.difference(blocked)
                    for part in _lines_of(free):
                        lay(fence_net, layer, part, GUARD_WIDTH_MM, f"the crystal {ref}")
    return guards


def precheck(before_path, candidate_path, new_items: dict, layer_plan: Optional[dict], before: dict,
             check_manufacturing: bool = True, rules: Optional[dict] = None) -> dict:
    """What can be said about the new copper WITHOUT asking KiCad, so that the first check (half a minute on a
    board like h743_fc) is not spent on finding it: the manufacturing limits of the hard rules (HR-MFG-01 / 02 /
    03), new copper of another net under a crystal (HR-SI-06) and a new track of another net on or beside a
    supply zone (HR-SI-08; a via beside a region too where no currents are to be had for its necks). The fast
    path only: `judge` makes the same tests itself, so the rules hold on every way into the gate.
    -> {"breaks": [text], "culprit_items": [uuid], "culprits": [net]}"""
    after_board = Board.load(candidate_path)
    new_copper = _new_copper(after_board, new_items)
    breaks: List[str] = []
    culprits: Set[str] = set()
    if check_manufacturing:
        manufacturing = _manufacturing(after_board, new_copper, Path(before_path))
        for finding in manufacturing["findings"]:
            breaks.append(f"{finding['rule']} manufacturing: {finding['detail']}")
        culprits |= manufacturing["culprits"]
    under, crystal_items = _under_crystals(new_copper, _crystals(before_path, after_board, rules)[0])
    breaks += [f"HR-SI-06 crystals: {entry}" for entry in under]
    culprits |= crystal_items
    filled = _filled_model(before)
    kinds = zone_kinds(filled, _plane_layers(layer_plan, Board.load(before_path)), _supply_nets(layer_plan))
    if any(kind in ("plane", "region") for kind in kinds.values()):
        touches = _region_touches(filled, kinds, new_copper,
                                  _class_clearances(before_path, {net for net, _layer in kinds}))
        literal = bool(touches["vias"]) and _rules_for(before_path, rules, layer_plan)[0] is None
        for check, detail, uuids in _touch_breaks(touches, literal):
            breaks.append(f"HR-SI-08 {check}: {detail}")
            culprits |= uuids
    by_uuid = {item.uuid: item for item in new_copper}
    culprits &= set(by_uuid)
    return {"breaks": breaks, "culprit_items": sorted(culprits),
            "culprits": sorted({by_uuid[uuid].net for uuid in culprits})}


def _outside(board: Board, new_copper: Sequence[object]) -> Tuple[int, Set[str]]:
    outline = board.outline
    if outline is None or outline.is_empty:
        return 0, set()
    grown = outline.buffer(0.001)
    count, found = 0, set()
    for item in new_copper:
        points = [item.pos] if not hasattr(item, "start") else [item.start, item.end]
        if any(not grown.covers(Point(p)) for p in points):
            count += 1
            found.add(item.uuid)
    return count, found


def _manufacturing(board: Board, new_copper: Sequence[object], board_path: Path) -> dict:
    """HR-MFG-01 / 02 / 03 on the new copper. Class widths come from the rules KiCad's DRC enforces.
    -> {"ok", "findings": [{"rule", "count", "detail"}], "culprits": uuids, "longest_neck_mm"}"""
    limits = _limits()
    findings, culprits = [], set()
    small = [item for item in new_copper if not hasattr(item, "start")
             and (item.size < limits["via_diameter_min_mm"] - 1e-6 or item.drill < limits["via_drill_min_mm"] - 1e-6)]
    if small:
        findings.append({"rule": "HR-MFG-01", "count": len(small),
                         "detail": f"{len(small)} new via(s) below {limits['via_diameter_min_mm']:.2f} / "
                                   f"{limits['via_drill_min_mm']:.2f} mm, smallest "
                                   f"{min(v.size for v in small):.2f} / {min(v.drill for v in small):.2f} mm"})
        culprits |= {item.uuid for item in small}
    if not limits["via_in_pad_allowed"]:
        smd = [pad for pad in board.pads() if pad.smd]
        in_pad = []
        for via in (item for item in new_copper if not hasattr(item, "start")):
            centre, hole_radius = Point(via.x, via.y), via.drill / 2.0
            for pad in smd:
                px, py = pad.pos
                reach = 0.5 * math.hypot(pad.w, pad.h) + via.drill
                if abs(px - via.x) > reach or abs(py - via.y) > reach:
                    continue
                # the measure of pcbx.route.exact (via_in_pad), so that the router's check and the gate agree: the
                # distance of the hole's centre from the pad's copper less the hole's radius; a hole whose edge
                # only touches the pad's edge is not in it (tolerance 1e-6 mm, as there)
                if any(layer in via.layers and centre.distance(pad.polygon(layer)) - hole_radius < -1e-6
                       for layer in pad.copper_layers):
                    in_pad.append(via)
                    break
        if in_pad:
            findings.append({"rule": "HR-MFG-03", "count": len(in_pad),
                             "detail": f"{len(in_pad)} new via(s) with the hole in an SMD pad, first at "
                                       f"({in_pad[0].x:.3f}, {in_pad[0].y:.3f}) on {in_pad[0].net}"})
            culprits |= {item.uuid for item in in_pad}
    tracks = [item for item in new_copper if hasattr(item, "start")]
    thin = [track for track in tracks if track.width < limits["min_track_mm"] - 1e-6]
    if thin:
        findings.append({"rule": "HR-MFG-02", "count": len(thin),
                         "detail": f"{len(thin)} new track(s) below {limits['min_track_mm']:.2f} mm, narrowest "
                                   f"{min(t.width for t in thin):.3f} mm"})
        culprits |= {track.uuid for track in thin}
    class_width = _class_widths(board_path, {track.net for track in tracks})
    runs = _narrow_runs(tracks, class_width)
    long_runs = [run for run in runs if run["length"] >= limits["neck_run_max_mm"] - 1e-6]
    if long_runs:
        worst = max(long_runs, key=lambda run: run["length"])
        findings.append({"rule": "HR-MFG-02", "count": len(long_runs),
                         "detail": f"{len(long_runs)} run(s) of {limits['neck_run_max_mm']:.1f} mm or more narrower than "
                                   f"the class width, longest {worst['length']:.2f} mm on {worst['net']}"})
        for run in long_runs:
            culprits |= set(run["uuids"])
    return {"ok": not findings, "findings": findings, "culprits": culprits,
            "longest_neck_mm": round(max((run["length"] for run in runs), default=0.0), 3)}


def _class_widths(board_path: Path, nets: Iterable[str]) -> Dict[str, float]:
    """{net: the track width of its net class} from the rules in force; {} when the project cannot be read."""
    try:
        rules = _rules_in_force(board_path)
        return {net: float(rules.for_net(net).track_width or 0.0) for net in nets}
    except Exception:
        return {}


def _narrow_runs(tracks: Sequence[object], class_width: Dict[str, float]) -> List[dict]:
    """Continuous runs of new track narrower than the class width of their net:
    [{"net", "length": mm, "uuids": [...]}] (segments joined end to end on one layer)."""
    narrow = [t for t in tracks if class_width.get(t.net, 0.0) and t.width < class_width[t.net] - 1e-6]
    parent = list(range(len(narrow)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    ends: Dict[tuple, int] = {}
    for index, track in enumerate(narrow):
        for point in (track.start, track.end):
            key = (track.net, track.layer, round(point[0], 4), round(point[1], 4))
            if key in ends:
                parent[find(index)] = find(ends[key])
            else:
                ends[key] = index
    runs: Dict[int, dict] = {}
    for index, track in enumerate(narrow):
        run = runs.setdefault(find(index), {"net": track.net, "length": 0.0, "uuids": []})
        run["length"] += track.length
        run["uuids"].append(track.uuid)
    return list(runs.values())


def pieces_of(board: Board, new_copper: Sequence[object]) -> Dict[str, Set[str]]:
    """{uuid: the uuids of the connected piece of NEW copper it belongs to}. Two new items of a net are joined
    where an end of one meets an end (or the via) of the other - but not through a pad: a net routed pad to pad
    to pad falls into one piece per stretch, so that taking one stretch off leaves the others."""
    by_net: Dict[str, List[object]] = {}
    for item in new_copper:
        by_net.setdefault(item.net, []).append(item)
    result: Dict[str, Set[str]] = {}
    for net, items in by_net.items():
        pads = board.pads(net)
        parent = list(range(len(items)))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def on_pad(point, layer) -> bool:
            spot = Point(point)
            return any(pad.on_layer(layer) and abs(pad.pos[0] - point[0]) <= max(pad.w, pad.h)
                       and abs(pad.pos[1] - point[1]) <= max(pad.w, pad.h) and pad.polygon(layer).covers(spot)
                       for pad in pads)

        seen: Dict[tuple, int] = {}
        for index, item in enumerate(items):
            if hasattr(item, "start"):
                keys = [(item.layer, round(p[0], 4), round(p[1], 4)) for p in (item.start, item.end)
                        if not on_pad(p, item.layer)]
            else:
                keys = [(layer, round(item.x, 4), round(item.y, 4)) for layer in item.layers]
            for key in keys:
                if key in seen:
                    parent[find(index)] = find(seen[key])
                else:
                    seen[key] = index
        groups: Dict[int, Set[str]] = {}
        for index, item in enumerate(items):
            groups.setdefault(find(index), set()).add(item.uuid)
        for group in groups.values():
            for uuid in group:
                result[uuid] = group
    return result


# --------------------------------------------------------------------------------------------- the gate
def judge(before_path, candidate_path, protected: Optional[Iterable[str]] = None, new_items: Optional[dict] = None,
          layer_plan: Optional[dict] = None, work=None, before: Optional[dict] = None,
          check_manufacturing: bool = True, rules: Optional[dict] = None, fence: bool = True,
          way: Optional[dict] = None, kept: Optional[dict] = None) -> dict:
    """Decide whether `candidate_path` (the board an external router brought back) may replace `before_path`.

    protected     nets whose copper had to stay as it was (locked copper is always compared)
    new_items     {"tracks": [uuid], "vias": [uuid]} of what the backend laid; default: every track and via of
                  the candidate whose uuid the input does not have
    layer_plan    layer_plan.json dict (roles gnd_plane / power_regions name the plane layers, `supply_nets` the
                  supplies whose zones on the inner layers are planes or regions: `zone_kinds`)
    rules         rules.json dict: its widths judge the necks of the supply regions (N-023b); without "nets"
                  they are derived from the input's project (`_rules_for`)
    fence         True: a part of a pour that new copper cut off names only its fence - one shortest chain
                  of new copper between it and the rest (`_cutters`) - and "moat_items" holds what else
                  stands in its moat; False: everything in the moat is a culprit, as before B-314
    work          scratch folder (KiCad fills and checks copies there); default: beside the candidate
    before        a pcbx.checker.drc.run() result of the input, when the caller has one
    way           B-318R (`the_judges_way`): KiCad fills and checks the candidate under the project and with the
                  parity check of the engine's judge instead of beside the candidate's own project; `before`
                  has to be made the same way (`before_state(..., way)`). The track widths the rules in force
                  ask for beyond the input's are then held here ("the least width in force", `_least_widths`)
    kept          a dict that takes "after": KiCad's check of the candidate as `checked_by_kicad` returned it -
                  what the gate hands the engine's judge with its ask

    -> {"ok", "breaks": [{"rule", "check", "detail"}],
        "culprit_items": [uuids of the new copper involved in the breaks], "culprits": [their nets],
        "moat_items": [uuids of the further new copper in the moats of the parts of pours that named a fence],
        "salvageable": bool, "locked", "opens", "errors", "rails", "manufacturing", "before", "after",
        "crystals": {"checked": [references], "from": where they were taken from, "items_under": n},
        "nets_open_before", "nets_open_after": {net: n}, "seconds",
        "notes": [what the result says about its supply zones - areas lost to antipads, necks not made by
                  this run, the count of the rule as it was written before (N-023e)]}
    """
    before_path, candidate_path = Path(before_path), Path(candidate_path)
    work = Path(work) if work else candidate_path.parent / f"{candidate_path.stem}.adopt_work"
    work.mkdir(parents=True, exist_ok=True)
    before_board, after_board = Board.load(before_path), Board.load(candidate_path)
    breaks: List[dict] = []
    culprits: Set[str] = set()
    spare: Set[str] = set()  # what stands in the moats of cut pours beyond their fences (`_cutters`)
    salvageable = True       # False: a break that taking new copper off cannot mend (locked copper, placement, zones)
    # A break for which no new copper could be blamed does not end the salvage as long as another break names
    # some: the copper is taken off and KiCad is asked again (h743_fc with Freerouting, 2026-12-01: the ground
    # pour's new open connections had no culprit of their own, the 199 width errors and the cut supply regions
    # had 457) - with no culprit at all the result is rejected as before.

    # 1. locked and protected copper
    locked = _common.compare(_common.snapshot(before_board, protected), after_board)
    if not locked["ok"]:
        salvageable = False
        breaks.append({"rule": "HR-METHOD-08", "check": "locked copper",
                       "detail": f"{locked['missing']} missing, {locked['changed']} changed of {locked['checked']} "
                                 f"locked / protected items; " + "; ".join(locked["examples"][:3])})
    # 2. placement, netlist, zones and rule areas
    old_poses, new_poses = _common.footprint_poses(before_board), _common.footprint_poses(after_board)
    if old_poses != new_poses:
        salvageable = False
        moved = sorted(ref for ref in set(old_poses) | set(new_poses) if old_poses.get(ref) != new_poses.get(ref))
        breaks.append({"rule": "HR-TOOL-03", "check": "placement and netlist",
                       "detail": f"{len(moved)} footprint(s) differ: {', '.join(moved[:8])}"})
    if _common.zone_outlines(before_board) != _common.zone_outlines(after_board):
        salvageable = False
        breaks.append({"rule": "HR-SI-07", "check": "zones and rule areas",
                       "detail": "a zone or rule area of the input was changed, removed or added"})

    if new_items is None:
        had = {item.uuid for item in list(before_board.tracks) + list(before_board.vias)}
        new_items = {"tracks": [t.uuid for t in after_board.tracks if t.uuid not in had],
                     "vias": [v.uuid for v in after_board.vias if v.uuid not in had]}
    new_copper = _new_copper(after_board, new_items)
    guarded = set(protected or ())
    touched_protected = sorted({item.net for item in new_copper if item.net in guarded})
    if touched_protected:
        culprits |= {item.uuid for item in new_copper if item.net in guarded}
        breaks.append({"rule": "HR-METHOD-08", "check": "protected nets",
                       "detail": f"new copper on {len(touched_protected)} protected net(s): "
                                 + ", ".join(touched_protected[:6])})
    routed_nets = {item.net for item in new_copper}
    # the clearance of the net class of every net that has a zone (a zone with clearance 0 takes it)
    moats = _class_clearances(before_path, {zone.net for zone in before_board.copper_zones if zone.net})

    # 3 + 4. KiCad: opens per net, errors per type
    before = before or before_state(before_path, work, way)
    after = checked_by_kicad(candidate_path, work / "judge_after", way)
    if kept is not None:
        kept["after"] = after
    after_report = checker_drc.load_report(after)
    capped = max(int(before.get("unconnected") or 0), int(after.get("unconnected") or 0)) >= REPORT_CAP
    before, after = _uncapped(before), _uncapped(after)
    opens = regress.compare_opens(before, after)
    if not opens["ok"]:
        names = checker_drc.net_names_of_file(after["filled_board"])
        involved = _open_culprits(after_report, opens["new_open_nets"], new_copper, names,
                                  _filled_model(after), _filled_model(before), class_clearance=moats,
                                  fence=fence, spare=spare)
        culprits |= involved
        changes = ", ".join(f"{net} {opens['by_net'][net][0]} -> {opens['by_net'][net][1]}"
                            for net in opens["new_open_nets"][:6])
        breaks.append({"rule": "HR-OUT-02", "check": "no net lost",
                       "detail": f"{len(opens['new_open_nets'])} net(s) with more open connections: {changes}"})
    errors = regress.compare_errors(before, after)
    if not errors["ok"]:
        involved, unexplained = _drc_culprits(after_report, set(errors["added"]) - {"starved_thermal"}, new_copper,
                                              after_board)
        if "starved_thermal" in errors["added"]:
            try:                                             # which pads were starved on the input already
                before_report = checker_drc.load_report(before)
            except Exception:                                # a caller's "before" without its report
                before_report = None
            starving, missed = _thermal_culprits(after_report, _filled_model(before), _filled_model(after),
                                                 new_copper, min_spokes(before_path), moats, before_report)
            involved |= starving
            unexplained += missed
        culprits |= involved
        changes = ", ".join(f"{kind} {b} -> {a}" for kind, (b, a) in errors["added"].items())
        breaks.append({"rule": "HR-OUT-03", "check": "no new DRC error", "detail": changes})

    if way is not None:
        # B-318R: KiCad was asked under the INPUT's rules - the track widths that the rules in force of the copy
        # ask for beyond them (`pcbx width <net>`) are held here: what KiCad names `track_width` under the copy's
        narrow, narrow_items = _least_widths(before_path, new_copper)
        if narrow:
            culprits |= narrow_items
            breaks.append({"rule": "HR-OUT-03", "check": "the least width in force",
                           "detail": f"{len(narrow_items)} new track(s) outside the width limits of the rules in "
                                     f"force: " + "; ".join(narrow[:3])})

    # 5. the zones of the inner layers by KiCad's fills of both boards: supply planes and regions, ground planes
    #    (HR-SI-08 as the owner refined it on 2026-12-01: ACCEPTANCE_NOTES N-023a ... g)
    layers = _plane_layers(layer_plan, before_board)
    kinds = zone_kinds(before_board, layers, _supply_nets(layer_plan))
    rails = {"ok": True, "checked": 0, "changed": [], "breaks": [], "culprits": set(), "planes": [], "regions": [],
             "necks": None, "literal_areas": [], "islands": [], "pockets": [], "lands": []}
    notes: List[str] = []
    if kinds:
        with_regions = "region" in kinds.values()
        clearances = _class_clearances(before_path, {net for net, _layer in kinds})
        widths, rules_note = _rules_for(before_path, rules, layer_plan) if with_regions else (None, "")
        try:
            in_force = _rules_in_force(before_path)
        except Exception:                                    # no project beside the input: a via's land and the
            in_force = None                                  # zone's clearance are its antipad
        # a track of another net on or beside a supply zone: measured against the fill the zone had BEFORE (after
        # the refill a plane with a track in it is still one piece with all its pads - only this test sees the
        # track; CHECKER-B's verification of B-308). A via beside a region only where its necks cannot be judged
        touches = _region_touches(_filled_model(before), kinds, new_copper, clearances)
        literal = with_regions and widths is None
        for check, detail, uuids in _touch_breaks(touches, literal):
            culprits |= uuids
            breaks.append({"rule": "HR-SI-08", "check": check, "detail": detail})
        # a zone without fill on the input, with copper of other nets of this run at its outline: its "before" is
        # KiCad's fill of the candidate without that copper (N-023o) - one more fill per net that has such a
        # zone, made only then
        stand_ins, second_note = None, ""
        alive = _alive(_filled_model(before), _filled_model(after), kinds, new_copper, clearances)
        if alive:
            stand_ins, second_note = _second_fills(before_path, candidate_path, alive, _filled_model(before), work)
        rails = _rails(_filled_model(before), _filled_model(after), kinds, new_copper, routed_nets, widths, clearances,
                       joined=lambda: _joined_model(after), cut_ground=bool(layer_plan and layer_plan.get("layers")),
                       in_force=in_force, stand_ins=stand_ins)
        culprits |= rails["culprits"]
        for entry in rails["breaks"]:
            breaks.append({"rule": "HR-SI-08", "check": entry["check"], "detail": entry["detail"]})
        notes = _zone_notes(rails, touches, literal, rules_note)
        if second_note:
            notes.append(second_note)
    rails = {key: (len(value) if isinstance(value, set) else value) for key, value in rails.items()}

    # 6. new copper inside the outline
    outside, outside_items = _outside(after_board, new_copper)
    if outside:
        culprits |= outside_items
        breaks.append({"rule": "ACCEPTANCE-3", "check": "inside the board",
                       "detail": f"{outside} new item(s) with an end outside the board outline"})

    # 7. manufacturing limits of the hard rules
    manufacturing = {"ok": True, "findings": [], "culprits": 0, "longest_neck_mm": 0.0}
    if check_manufacturing:
        manufacturing = _manufacturing(after_board, new_copper, before_path)
        for finding in manufacturing["findings"]:
            breaks.append({"rule": finding["rule"], "check": "manufacturing", "detail": finding["detail"]})
        culprits |= manufacturing["culprits"]
        manufacturing["culprits"] = len(manufacturing["culprits"])

    # 8. HR-SI-06: nothing of another net under a crystal
    crystals, crystals_from = _crystals(before_path, after_board, rules)
    under, crystal_items = _under_crystals(new_copper, crystals)
    for entry in under:
        breaks.append({"rule": "HR-SI-06", "check": "crystals", "detail": entry})
    culprits |= crystal_items
    if not crystals and "could not be told" in crystals_from:
        notes.append(crystals_from)

    by_uuid = {item.uuid: item for item in new_copper}
    culprits &= set(by_uuid)
    return {"ok": not breaks, "breaks": breaks, "culprit_items": sorted(culprits),
            "moat_items": sorted((spare & set(by_uuid)) - culprits),
            "culprits": sorted({by_uuid[uuid].net for uuid in culprits}),
            "salvageable": bool(breaks) and salvageable and bool(culprits), "report_capped": capped,
            "locked": locked, "opens": opens, "errors": errors, "rails": rails, "manufacturing": manufacturing,
            "crystals": {"checked": [ref for ref, _area, _allowed in crystals], "from": crystals_from,
                         "items_under": len(crystal_items)},
            "new_items": {"tracks": len(new_items.get("tracks", ())), "vias": len(new_items.get("vias", ()))},
            "before": {"errors_by_type": before["errors_by_type"], "unconnected": before["unconnected"]},
            "after": {"errors_by_type": after["errors_by_type"], "unconnected": after["unconnected"]},
            "nets_open_after": {net: n for net, n in after["unconnected_by_net"].items() if n},
            "nets_open_before": {net: n for net, n in before["unconnected_by_net"].items() if n},
            "notes": notes, "seconds": round(after.get("seconds", 0.0), 1)}


def strip(candidate_path, out_path, new_items: dict, items: Iterable[str], whole_nets: bool = False) -> dict:
    """Write `candidate_path` to `out_path` without the connected pieces of NEW copper that hold `items` (uuids);
    with `whole_nets` without all new copper of their nets. Only uuids of `new_items` are ever removed - by item
    and by what is joined to it, never by a coordinate band (HR-TOOL-04).
    -> {"tracks": [...], "vias": [...]} the new items that remain, plus "removed": n and "nets": [...]"""
    board = Board.load(candidate_path)
    wanted = set(new_items.get("tracks", ())) | set(new_items.get("vias", ()))
    new_copper = [item for item in list(board.tracks) + list(board.vias) if item.uuid in wanted]
    seeds = set(items) & wanted
    drop: Set[str] = set()
    if whole_nets:
        nets = {item.net for item in new_copper if item.uuid in seeds}
        drop = {item.uuid for item in new_copper if item.net in nets}
    else:
        pieces = pieces_of(board, new_copper)
        for uuid in seeds:
            drop |= pieces.get(uuid, {uuid})
    nets_hit = sorted({item.net for item in new_copper if item.uuid in drop})
    for item in [i for i in new_copper if i.uuid in drop]:
        board.remove(item)
    board.save(out_path)
    return {"tracks": [u for u in new_items.get("tracks", ()) if u not in drop],
            "vias": [u for u in new_items.get("vias", ()) if u not in drop],
            "removed": len(drop), "nets": nets_hit}


def salvage(before_path, candidate_path, new_items: dict, protected: Optional[Iterable[str]] = None,
            layer_plan: Optional[dict] = None, work=None, rounds: int = 6, before: Optional[dict] = None,
            log=None, check_manufacturing: bool = True, deadline: Optional[float] = None,
            rules: Optional[dict] = None, ask=None) -> dict:
    """Judge the candidate; while it fails for reasons that new copper explains, take that copper off - the
    connected piece of each culprit, from pad to pad - and judge again (at most `rounds` times). When a net is
    a culprit for the third time, the culprits of that round lose ALL the new copper of their nets, not only
    the pieces (`strip(..., whole_nets=True)`).

    A part of a pour that new copper cut off loses only its fence (`_cutters`) in the first FENCE_ROUNDS
    rounds; from then on - and in the last round that fits the time - everything in its moat goes as well
    (the verdict's "moat_items").

    Before the first check, the copper that breaks a rule KiCad is not needed for (`precheck`: manufacturing
    limits, a track of another net in a supply zone) is taken off - one check by KiCad less.
    `rules` (rules.json) goes on to `judge`: the widths for the necks of the supply regions.

    `deadline` (time.time() value) keeps the gate inside the time limit of the call: a round is started only
    when the time left covers one more check (the LAST check, plus 15 % and 2 s); in the last round that fits,
    the culprits lose all their new copper, not only the piece - the best chance that the one check left
    passes. A candidate that could not be checked again is not adopted (`out_of_time`). Why the last check
    and not the longest: the candidate only gets smaller, and the first check also pays for everything that
    is worked out once for the input. Measured 2026-12-01 on the 22 later rounds of the twelve raw boards of
    external_k300_v2 (tmp/builder-b/time_rounds.py): the check after the first took 42 to 89 % of the first,
    and no check took longer than the one before it by more than 3 s (27 s after 24 s) - inside the 15 % and
    2 s. A credit for the copper taken off was tried and dropped: the time does not follow the share that
    stays (automation / kicadroutingtools: 27 % of the items left, 74 % of the time).

    `ask` (B-318, behind SWITCH): the engine's own question (`engine_names`). A candidate that passes this
    gate is put to it - at most ASKS times in one call, and only while the time left covers the answer AND
    one more check of what is left; the pieces of the router's copper it names go, and the gate checks
    again. A board the engine's judge still names copper on when the asks or the time are used up is
    adopted as this gate passed it - the engine's last judgement is still to come - and "asked" says so.

    B-318R: where the engine's question says how its judgement asks KiCad and the copy's rules differ from the
    input's in least track widths alone (`the_judges_way`), every round's fill and check are made that way and
    go to the judge with the ask (`engine_names(..., checked=)`): an ask adds no KiCad run to the round's two.
    "hand_over" says whether that was so, and why not where it was not.

    -> {"ok", "board": Path of the candidate that passed (or the last one judged), "new_items", "verdict",
        "stripped_nets": [nets that lost new copper], "stripped_items": n, "rounds": n, "out_of_time": bool,
        "history": [{"round", "breaks", "culprits", "culprit_items": [the uuids of the new copper the round
                     named - what pieces went for; BUILDER-A's take-off prunes by branch from them]}],
        "hand_over": {"judges_way": bool, "why": text},
        "asked": [{"round", "asked": bool, "ok", "seconds", "named_items", "taken_off": bool, "by", "breaks",
                   "left", "why"}] - one entry per ask of the engine's judge (empty without `ask`)}
    """
    candidate_path = Path(candidate_path)
    work = Path(work) if work else candidate_path.parent / f"{candidate_path.stem}.adopt_work"
    work.mkdir(parents=True, exist_ok=True)
    current = candidate_path
    items = {"tracks": list(new_items.get("tracks", ())), "vias": list(new_items.get("vias", ()))}
    stripped: Dict[str, int] = {}
    removed = 0
    history: List[dict] = []
    verdict: dict = {}
    out_of_time = False
    asking = ask is not None and held_to_the_engine()
    asked: List[dict] = []
    ask_s = 0.0
    check_s = float((before or {}).get("seconds") or 0.0)
    # B-318R: one fill and one check a candidate, made the judge's way and handed to it with the ask - only with a
    # check of the input that was made the same way (a before and an after under ONE set of rules)
    way, way_note = the_judges_way(ask, before_path) if asking else (None, "")
    if way is not None and before is not None and not made_the_judges_way(before, way):
        way, way_note = None, ("KiCad is asked under the copy's rules, an answer of the judge pays its own fill and "
                               "check: the check of the input this gate was handed was made under the copy's rules")
    kept: Dict[str, dict] = {}
    the_way = {} if way is None else {"way": way, "kept": kept}
    if before is not None and (items["tracks"] or items["vias"]):
        known = precheck(before_path, current, items, layer_plan, before, check_manufacturing, rules)
        if known["culprit_items"]:
            folder = work / "stripped_0"
            folder.mkdir(parents=True, exist_ok=True)
            kicad.copy_project_context(Path(before_path).parent, folder, Path(before_path).stem, with_schematic=False)
            left = strip(current, folder / candidate_path.name, items, known["culprit_items"])
            for net in left["nets"]:
                stripped[net] = stripped.get(net, 0) + 1
            removed += left["removed"]
            items = {"tracks": left["tracks"], "vias": left["vias"]}
            current = folder / candidate_path.name
            history.append({"round": "before the first check", "breaks": known["breaks"],
                            "culprits": known["culprits"], "culprit_items": list(known["culprit_items"])})
            if log is not None:
                log(f"before the first check: {left['removed']} new item(s) of {len(left['nets'])} net(s) taken off - "
                    + "; ".join(known["breaks"])[:300])
    for number in range(rounds + 1):
        check_started = _now()
        verdict = judge(before_path, current, protected, items, layer_plan, work=work / f"round_{number}",
                        before=before, check_manufacturing=check_manufacturing, rules=rules, **the_way)
        last_s = _now() - check_started
        check_s = max(check_s, last_s)
        history.append({"round": number, "breaks": [f"{b['rule']} {b['check']}: {b['detail']}" for b in verdict["breaks"]],
                        "culprits": verdict["culprits"], "culprit_items": list(verdict.get("culprit_items") or ())})
        if log is not None:
            state = "passes" if verdict["ok"] else (f"{len(verdict['breaks'])} break(s), {len(verdict['culprit_items'])} "
                                                    f"culprit item(s) on {len(verdict['culprits'])} net(s)")
            log(f"adoption round {number}: {state}; open after {verdict['after']['unconnected']}, "
                f"errors {verdict['after']['errors_by_type']}")
        named: List[str] = []
        if verdict["ok"] and asking and number < rounds and sum(1 for entry in asked if entry["asked"]) < ASKS:
            # B-318: the board passes this gate - now the engine's own question, while the time covers its
            # answer and one more check of what is left once it has named copper
            known = float(getattr(ask, "seconds", 0.0) or 0.0)         # the engine's own word, when it has one
            wait = ask_s if ask_s else (ASK_GROWTH * known if known else ASK_FIRST * last_s)
            if deadline is not None and deadline - _now() < 1.15 * (wait + last_s) + 4.0:
                asked.append({"round": number, "asked": False,
                              "why": f"no time: {max(deadline - _now(), 0.0):.0f} s of the call's limit left, the "
                                     f"engine's judgement is taken to last {wait:.0f} s and one more check of "
                                     f"this gate {last_s:.0f} s"})
                asking = False
            else:
                ask_started = _now()
                answer = engine_names(ask, current, items, **({} if way is None else {"checked": kept.get("after")}))
                ask_s = max(ask_s, _now() - ask_started)
                named = list(answer["items"])
                asked.append({"round": number, "asked": True, "ok": answer["ok"],
                              "seconds": round(_now() - ask_started, 1), "named_items": len(named),
                              "taken_off": False, "by": answer["by"], "breaks": answer["breaks"],
                              "left": answer["left"], "apart": answer["apart"], "why": answer["error"],
                              "kicad": answer.get("kicad")})
                if answer["error"]:
                    asking = False                           # a judge that cannot answer is not asked again
                if log is not None:
                    log(f"adoption round {number}: the engine's judge "
                        + (f"could not be asked ({answer['error']})" if answer["error"] else
                           f"names {len(named)} item(s) of the router's copper in {len(answer['breaks'])} "
                           f"break(s), {len(answer['left'])} more break(s) name none of it"
                           if answer["breaks"] or answer["left"] else
                           "names nothing but " + ", ".join(answer["apart"]) if answer["apart"] else
                           "accepts the board")
                        + f" ({asked[-1]['seconds']:.0f} s"
                        + ("; KiCad was not asked again - the judge read this round's fill and check"
                           if (asked[-1].get("kicad") or {}).get("used") else "") + ")")
        if named and deadline is not None and deadline - _now() < 1.15 * last_s + 2.0:
            asked[-1]["why"] = "named copper stays: no time left to check the board without it"
            named = []
        if named:
            # what the engine's judge names goes piece by piece; then this gate checks what is left
            folder = work / f"stripped_{number + 1}"
            folder.mkdir(parents=True, exist_ok=True)
            kicad.copy_project_context(Path(before_path).parent, folder, Path(before_path).stem, with_schematic=False)
            following = folder / candidate_path.name
            left = strip(current, following, items, named)
            for net in left["nets"]:
                stripped[net] = stripped.get(net, 0) + 1
            removed += left["removed"]
            items = {"tracks": left["tracks"], "vias": left["vias"]}
            current = following
            asked[-1]["taken_off"] = True
            asked[-1]["removed"] = left["removed"]
            asked[-1]["nets"] = left["nets"]
            history[-1]["engine"] = asked[-1]["breaks"]
            if log is not None:
                log(f"adoption round {number}: {left['removed']} new item(s) of {len(left['nets'])} net(s) taken "
                    f"off for the engine's judge - " + "; ".join(asked[-1]["breaks"])[:300])
            if not items["tracks"] and not items["vias"]:
                verdict = dict(verdict, ok=False, salvageable=False)
                history.append({"round": number + 1, "breaks": ["nothing of the result is left"], "culprits": []})
                break
            continue
        if verdict["ok"] or not verdict["salvageable"] or number == rounds:
            break
        last_that_fits = False
        if deadline is not None:
            left, needed = deadline - _now(), 1.15 * last_s + 2.0
            if left < needed:
                out_of_time = True
                history.append({"round": number + 1, "culprits": [],
                                "breaks": [f"no time left for another check by KiCad ({max(left, 0.0):.0f} s of the "
                                           f"call's limit left, the last check of this board took {last_s:.0f} s)"]})
                if log is not None:
                    log(f"adoption stopped after round {number}: {history[-1]['breaks'][0]}")
                break
            last_that_fits = left < 2.0 * needed
        folder = work / f"stripped_{number + 1}"
        folder.mkdir(parents=True, exist_ok=True)
        kicad.copy_project_context(Path(before_path).parent, folder, Path(before_path).stem, with_schematic=False)
        following = folder / candidate_path.name
        repeat = last_that_fits or any(stripped.get(net, 0) >= 2 for net in verdict["culprits"])
        chosen = list(verdict["culprit_items"])
        moats = list(verdict.get("moat_items") or ())
        if moats and (number >= FENCE_ROUNDS or last_that_fits):
            chosen += moats      # fences have not let the pours close, or no round is left to try one
        if moats and log is not None:
            log(f"adoption round {number}: cut pours named their fences; {len(moats)} more new item(s) in their "
                f"moats {'go as well' if len(chosen) > len(verdict['culprit_items']) else 'stay for now'}")
        left = strip(current, following, items, chosen, whole_nets=repeat)
        for net in left["nets"]:
            stripped[net] = stripped.get(net, 0) + 1
        removed += left["removed"]
        items = {"tracks": left["tracks"], "vias": left["vias"]}
        current = following
        if not items["tracks"] and not items["vias"]:
            verdict = dict(verdict, ok=False, salvageable=False)
            history.append({"round": number + 1, "breaks": ["nothing of the result is left"], "culprits": []})
            break
    return {"ok": bool(verdict.get("ok")), "board": current, "new_items": items, "verdict": verdict,
            "stripped_nets": sorted(stripped), "stripped_items": removed, "rounds": len(history) - 1,
            "out_of_time": out_of_time, "history": history, "asked": asked,
            "hand_over": {"judges_way": way is not None, "why": way_note}}


def conclude(result: dict, board: Board, board_path: Path, out_path: Path, new_items: dict, wanted: Sequence[str],
             protected: Optional[Iterable[str]], layer_plan: Optional[dict], work: Path, settings: dict,
             before: dict, log=None, deadline: Optional[float] = None, rules: Optional[dict] = None,
             ask=None) -> bool:
    """The end of every backend call: save the board model with the new copper as the candidate, put it through
    `salvage`, and either publish it to `out_path` or leave nothing there. Fills `result` (ok, routed_nets,
    failed_nets, new_items, stripped_nets, breaks, adoption, candidate, notes, seconds_check).
    `ask`: the `judge` a backend's run() was handed - the engine's own question (B-318, `salvage`).
    -> True when the scratch folder must be kept (it holds the rejected candidate)."""
    notes = result["notes"]
    candidate_dir = Path(work) / "candidate"
    candidate_dir.mkdir(parents=True, exist_ok=True)
    kicad.copy_project_context(board_path.parent, candidate_dir, board_path.stem, with_schematic=False)
    candidate = board.save(candidate_dir / board_path.name)
    result["raw"] = str(candidate)
    started = _now()
    saved = salvage(board_path, candidate, new_items, protected, layer_plan, work=Path(work) / "adopt",
                    rounds=int(settings.get("salvage_rounds", 6)), before=before, log=log,
                    check_manufacturing=bool(settings.get("check_manufacturing", True)), deadline=deadline,
                    rules=rules, ask=ask)
    result["seconds_check"] = round(_now() - started, 1)
    verdict = saved["verdict"]
    result["stripped_nets"] = saved["stripped_nets"]
    result["breaks"] = saved["history"][0]["breaks"] if saved["history"] else []
    result["adoption"] = {"ok": saved["ok"], "rounds": saved["rounds"], "stripped_items": saved["stripped_items"],
                          "opens": [verdict["before"]["unconnected"], verdict["after"]["unconnected"]],
                          "errors_before": verdict["before"]["errors_by_type"],
                          "errors_after": verdict["after"]["errors_by_type"],
                          "locked_checked": verdict["locked"]["checked"],
                          "longest_neck_mm": verdict["manufacturing"].get("longest_neck_mm", 0.0),
                          "out_of_time": bool(saved.get("out_of_time")), "history": saved["history"]}
    if saved.get("asked"):                            # B-318: what the engine's own judge said at adoption
        result["adoption"]["asked"] = saved["asked"]
        notes.append(asked_note(saved["asked"]))
    if (saved.get("hand_over") or {}).get("why"):     # B-318R: under which rules KiCad was asked at the gate, and why
        result["adoption"]["hand_over"] = saved["hand_over"]
        notes.append(saved["hand_over"]["why"])
    if saved["ok"]:
        notes.extend(verdict.get("notes") or [])      # the supply zones: areas, necks, the literal count
    if verdict.get("report_capped"):
        notes.append("KiCad's list of unconnected items was at its cap of 499: the open connections were counted "
                     "from the copper of the filled boards instead (CASE-048)")
    if saved["stripped_nets"]:
        notes.append(f"the gate took {saved['stripped_items']} new item(s) of {len(saved['stripped_nets'])} net(s) off "
                     f"again: " + ", ".join(saved["stripped_nets"][:10]) + " - " + "; ".join(result["breaks"][:3]))
    if not saved["ok"]:
        result["ok"] = False
        result["candidate"] = str(saved["board"])
        notes.append("REJECTED by the adoption gate: "
                     + "; ".join(f"{b['rule']} {b['check']}: {b['detail']}" for b in verdict["breaks"][:4])
                     + (" - and the time limit of the call left no room for taking more copper off and checking "
                        "again" if saved.get("out_of_time") else ""))
        if log is not None:
            log("result rejected; the board before the run is kept")
        return True
    publish(saved["board"], out_path)
    final = Board.load(out_path)
    kept = set(saved["new_items"]["tracks"]) | set(saved["new_items"]["vias"])
    result["new_items"] = saved["new_items"]
    result["routed_nets"], result["failed_nets"] = net_results(
        wanted, verdict, {item.net for item in list(final.tracks) + list(final.vias) if item.uuid in kept})
    result["ok"] = True
    if log is not None:
        log(f"adopted: {len(result['routed_nets'])} net(s) routed, {len(result['failed_nets'])} still open, "
            f"{len(saved['new_items']['tracks'])} tracks and {len(saved['new_items']['vias'])} vias kept")
    return False


ASK_IN_CHECKS = 9.0                 # ASSUMED: one judgement of the engine in checks of the INPUT by KiCad, while
#                                     the engine has not said how long its judgements take (`ask.seconds`)
ROUND_IN_CHECKS = 3.0               # one round of this gate in checks of the input (measured 2026-12-01 on the
#                                     twelve raw boards of external_k300_v2: the first two rounds took 4 to 8.5
#                                     checks of the input - _common.gate_reserve)
ASK_SHARE = 0.10                    # ASSUMED: at most this share of a call's limit is kept back for the question.
#                                     Every second kept back is taken from the router, and the question can
#                                     wait: a board that is not asked about is adopted as today. Measured
#                                     2026-12-02 on royalblue54l_feather inside `pcbx route` (limit 786 s, a
#                                     loaded PC): with two answers and two rounds kept back at the engine's own
#                                     figure (103 s a judgement) the router had 252 s, the gate was done after
#                                     92 s with one answer of 25 s, and 366 s of the call were never used


def reserve_with_asks(ask, reserve: float, check_s: float, time_limit_s: float) -> float:
    """B-318: the seconds of a call that are kept back for the gate when the engine's judge is asked as well -
    `reserve` (_common.gate_reserve) plus ONE answer and the round that follows it, but never more than
    ASK_SHARE of the limit on top. What the gate's own rounds leave of its reserve pays for further asks
    (`salvage` asks only while the time left covers the answer and one more check). Unchanged without `ask`
    or with the switch off."""
    if ask is None or not held_to_the_engine():
        return reserve
    known = float(getattr(ask, "seconds", 0.0) or 0.0)
    answer = ASK_GROWTH * known if known else ASK_IN_CHECKS * float(check_s)
    return float(reserve) + min(answer + ROUND_IN_CHECKS * float(check_s), ASK_SHARE * float(time_limit_s))


def asked_note(asked: Sequence[dict]) -> str:
    """One line of the notes of a call about the asks of the engine's judge (`salvage`, "asked")."""
    put = [entry for entry in asked if entry.get("asked")]
    took = [entry for entry in put if entry.get("taken_off")]
    said = (f"the engine's judge was asked {len(put)} time(s) at adoption "
            f"({sum(float(entry.get('seconds') or 0.0) for entry in put):.0f} s)")
    if took:
        said += (f": {sum(int(entry.get('removed') or 0) for entry in took)} new item(s) went for what it named - "
                 + "; ".join(text for entry in took for text in entry.get("breaks", [])[:2])[:400])
    last = put[-1] if put else None
    if last is not None and not last.get("taken_off"):
        if last.get("why") and last.get("named_items"):
            said += f"; {last['named_items']} item(s) it names stay ({last['why']})"
        elif last.get("why"):
            said += f"; it could not answer ({last['why']})"
        elif last.get("left"):
            said += (f"; in the end it names nothing of the router's copper - {len(last['left'])} break(s) are the "
                     f"engine's own: " + "; ".join(last["left"][:2])[:300])
        elif last.get("apart"):
            said += ("; in the end it names nothing but " + ", ".join(last["apart"])
                     + " - left to the engine (it sets the teardrop flags itself)")
        else:
            said += "; in the end it accepts the board"
    elif last is not None:
        said += "; what is left was not put to it again (the asks of one call are used up)"
    for entry in asked:
        if not entry.get("asked"):
            said += f"; not asked in round {entry.get('round')}: {entry.get('why')}"
    told = [entry["kicad"] for entry in put if isinstance(entry.get("kicad"), dict)]
    if told:                                          # B-318R: did an answer pay a fill and a check of its own?
        used = sum(1 for entry in told if entry.get("used"))
        said += f"; {used} of {len(put)} answer(s) read the gate's own fill and check - KiCad was not asked again for them"
        refused = next((entry.get("why") for entry in told if not entry.get("used")), None)
        if refused:
            said += f" (not read: {refused})"
    return said


RAW_DEFAULTS = {
    "salvage_rounds": 6,          # how often the gate may take copper off and ask KiCad again
    "check_manufacturing": True,  # HR-MFG-01 / 02 / 03 on the new copper
    "keep_work": False,           # keep the scratch folder (the gate's copies)
}


def adopt_raw(board_path, raw_path, out_path, nets=None, protected=None, rules: Optional[dict] = None,
              layer_plan: Optional[dict] = None, time_limit_s: float = 600.0, log_path=None,
              name: str = "raw", judge=None) -> dict:
    """A board that a router returned EARLIER, through the gate exactly as a backend's run() ends (coordinator's
    ruling D-145: the second benchmark set of the external routers is judged under the new gate without routing
    again; the raw boards of a run are kept in results/runs/<run>/<backend>/<row>/raw/).

    board_path     the input of the row (its project and rules files beside it: the candidate is judged under them)
    raw_path       the board as the router's call left it BEFORE the gate (`result["raw"]` of a backend call)
    out_path       where the adopted board goes; nothing is written there when the gate rejects the result
    nets           the nets the router was asked for (None: every net with two pads that is not protected) - for
                   `routed_nets` / `failed_nets` only; the new copper is FOUND by comparing the two boards: every
                   track and via of the raw board whose uuid the input does not have
    protected      nets whose copper had to stay as it was
    rules          rules.json dict (its widths judge the necks of the supply regions; without "nets" they are
                   derived from the input's project); rules["backend_options"][name] may set the options above.
                   The rules of the call that made the raw board can be handed in as they were: the options of
                   its router (threads, passes, ...) mean nothing here and are left out
    layer_plan     layer_plan.json dict
    time_limit_s   the time the gate may take in all: rounds of taking copper off and asking KiCad again are only
                   started while one more check fits (`salvage`)
    name           the label of the call in the log and of its scratch folder `<out stem>.<name>_work`
    judge          the engine's own question, as a backend's run() gets it (B-318, `salvage`)

    -> the result of a backend's run() (INTERFACES 7): {"ok", "routed_nets", "failed_nets", "seconds", "notes"} and
       "new_items", "stripped_nets", "breaks", "adoption", "seconds_check", "candidate", "raw", "backend": name."""
    started = time.time()
    board_path, raw_path, out_path = Path(board_path), Path(raw_path), Path(out_path)
    log = _common.Log(log_path, name)
    notes: List[str] = []
    result = {"ok": False, "routed_nets": [], "failed_nets": [], "seconds": 0.0, "notes": notes, "backend": name,
              "new_items": {"tracks": [], "vias": []}, "stripped_nets": [], "breaks": [], "seconds_router": 0.0,
              "seconds_check": 0.0, "timed_out": False, "candidate": None, "raw": None}
    if out_path.resolve() in (board_path.resolve(), raw_path.resolve()):
        raise _common.BackendError("the adopted board is never written over the input or the raw board (HR-OUT-01)")
    if out_path.exists():
        out_path.unlink()
    given = dict(((rules or {}).get("backend_options") or {}).get(name) or {})
    left_out = sorted(key for key in given if key not in RAW_DEFAULTS)
    settings = _common.options(name, RAW_DEFAULTS, {"backend_options": {name: {
        key: value for key, value in given.items() if key in RAW_DEFAULTS}}})
    if left_out:
        log(f"option(s) of the earlier call that belong to its router were left out: {', '.join(left_out)}")
    work = _common.work_folder(out_path, name)
    keep_work = bool(settings.get("keep_work"))
    try:
        input_board = Board.load(board_path)
        board = Board.load(raw_path)
        had = {item.uuid for item in list(input_board.tracks) + list(input_board.vias)}
        new_items = {"tracks": [track.uuid for track in board.tracks if track.uuid not in had],
                     "vias": [via.uuid for via in board.vias if via.uuid not in had]}
        wanted = _common.wanted_nets(input_board, nets, protected)
        result["failed_nets"] = list(wanted)
        log(f"{raw_path.name} against {board_path.name}: {len(new_items['tracks'])} new tracks and "
            f"{len(new_items['vias'])} new vias, {len(wanted)} net(s) asked for, limit {float(time_limit_s):.0f} s")
        if not new_items["tracks"] and not new_items["vias"]:
            notes.append("the raw board holds no track and no via that the input does not have")
            shutil.copyfile(board_path, out_path)
            result["ok"] = True
            return result
        try:
            before = before_state(board_path, work, the_judges_way(judge, board_path, input_board)[0])
        except Exception as error:
            notes.append(f"KiCad could not judge the input, so nothing could be adopted: {type(error).__name__}: {error}")
            return result
        if conclude(result, board, board_path, out_path, new_items, wanted, protected, layer_plan, work, settings,
                    before, log, deadline=started + float(time_limit_s) - 2.0, rules=rules, ask=judge):
            keep_work = True
        return result
    except (_common.BackendError, kicad.KiCadError, OSError, ValueError) as error:
        notes.append(f"{type(error).__name__}: {str(error).strip()[:400]}")
        log(f"failed: {type(error).__name__}: {str(error).strip()[:200]}")
        if out_path.exists():
            out_path.unlink()
        result["ok"] = False
        return result
    finally:
        result["seconds"] = round(time.time() - started, 1)
        _common.close_work(result, work, keep_work)


def publish(candidate: Path, out_path) -> Path:
    """Copy the adopted candidate to the caller's `out_path` (a plain file copy: nothing is rewritten)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if Path(candidate).resolve() != out_path.resolve():
        shutil.copyfile(candidate, out_path)
    return out_path


def net_results(wanted: Iterable[str], verdict: dict, new_items_nets: Iterable[str]) -> Tuple[List[str], List[str]]:
    """(routed, failed) among the nets the backend was asked for, by KiCad's list of open connections after the
    run: routed = no open connection left; failed = still open."""
    still_open = verdict.get("nets_open_after", {})
    was_open = verdict.get("nets_open_before", {})
    touched = set(new_items_nets)
    routed = sorted(net for net in wanted if not still_open.get(net) and (was_open.get(net) or net in touched))
    failed = sorted(net for net in wanted if still_open.get(net))
    return routed, failed
