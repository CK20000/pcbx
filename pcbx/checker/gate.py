"""
pcbx.checker.gate - the hard-rule gate: may a result be published? (swarm/INTERFACES.md sections 4 and 6)

    verdict = pcbx.checker.gate(before_board, after_board, classes, currents, new_items, moved_parts=(),
                                profile=None, declared_regions=())
    verdict["ok"]             False: the engine must not publish the board (exit code 3 of the pcbx command)
    verdict["breaks"]         [{"rule": "HR-OUT-02", "detail": "...", "findings": n, "items": [every finding text],
                                "items_capped": bool, "nets": [...], "uuids": [...], "parts": [...],
                                "squeezed": [...], "rows": [one per finding]}]
                              what the run broke: `detail` names the first six findings for people; `items` is
                              the complete list; `nets` / `uuids` / `parts` are the nets, the copper of this run
                              (tracks, vias, zones) and the parts the findings blame - what to take off;
                              `squeezed` (N-025d) are the nets whose zone fill a finding of HR-PWR-01 is about -
                              the victims of a squeezed pour: never among `nets`, never to take off for it;
                              `rows` (K-024) says the same FINDING BY FINDING, in the order of `items` and cut
                              where `items` is cut: {"text", "kind", "nets", "uuids", "parts", "squeezed"} -
                              what THAT finding blames. `kind` is None where a rule has one kind of finding;
                              HR-PWR-01 says "track" (a piece of new track too narrow for its current), "neck"
                              (a neck of a zone fill) or "vias" (a layer change with too few vias), and a
                              "vias" row carries its numbers: "at" [x, y] (mm), "vias" (how many there are),
                              "drill" (mm), "amps", "needs" (how many the current needs), "why"
    verdict["inherited"]      findings that were in the input already: reported, never blocking
    verdict["drc"]            KiCad's numbers of the input and of the result
    verdict["new_open_nets"]  nets with more open connections than in the input
    verdict["hard_rules"]     [{"id", "status": pass | fail | not_applicable, "detail"}]  for check.json
    verdict["changes"]        what the run laid and moved, as the gate itself found it by comparing the two boards

How a rule is judged (knowledge/hard_rules.yaml `judged_on`, blame policy):
    no_regress   HR-OUT-02, HR-OUT-03, HR-SI-08: the whole board before and after; the result may not be worse.
                 HR-SI-08 as the owner refined it on 2026-12-01 (ACCEPTANCE_NOTES N-023), on KiCad's fill of the
                 result, for every supply zone on an inner layer: no more pieces than the input's fill had and
                 no new island; every pad and via of its net it held; no added KiCad error on the run's copper
                 there; no track of another net in its fill; no cut - the zone lost no connected part of more
                 than 0.1 mm2 outside the antipads of the run's vias of other nets (N-023f, N-023p,
                 verdict["zone_cuts"]); and for a region (a zone that is not a board-wide plane) no neck made
                 narrower than the IPC-2152 width of its current by a via of another net of this run - measured
                 against KiCad's fill of the result without those vias. What the rule as it was written before
                 would have refused is in verdict["literal_rule"], with no effect.
                 On a STRIPPED input an inner supply zone is unconnected and KiCad fills it differently; what
                 follows from that is not held against the run (N-023m: islands that go at the zone's first
                 connection; N-023o: a zone without fill on the input is compared with KiCad's fill of the
                 result without the run's copper of other nets - one more fill per net that needs it,
                 verdict["refills_without_vias"]).
    new_copper   HR-SI-01/02/03/04/06/07, HR-PWR-01/02/04, HR-MFG-01..05: only tracks, vias and zones the run laid
                 or changed. A finding breaks the rule when it lies on such copper; where the measure belongs to
                 a whole net (reference under a fast net, a parallel run, a crossing of a ground split) it breaks
                 the rule when new copper has a part in it and the net is worse than it was in the input.
                 HR-SI-01 takes the ground plane layers of the judge inputs as they are in the RESULT (N-023g): a
                 layer whose ground covers less than 80 % of the fillable outline after the run is no reference
                 any more (verdict["ground_planes"]).
                 A GROUND PLANE THE RESULT HAS counts for the two rules that give credit for one (N-001b): a layer
                 whose LARGEST piece of ground copper covers at least 80 % of the fillable outline on KiCad's fill
                 of the result, with at most 5 % of the signal track length on it (verdict["ground_planes"]
                 ["result_planes"], measured by the judge). HR-PWR-01 reads the plane beside a conductor from the
                 union of the board's set and these layers; HR-SI-01 applies as the board's set says and, where it
                 applies, takes such a layer as one more reference. Every other rule and every E-check keeps the
                 board's set; an engine's own call of the gate is judged with the list it hands in.
                 HR-PWR-01 also judges what new copper does to the fills of the input (N-025, N-025b): the neck
                 of a zone fill that is below the width of its current and narrower than the copper was AT THE
                 SAME PLACE on the fill of the input (the comparison of HR-SI-08 (5): the same pads, vias and
                 track ends, ruler 0.001 mm, tolerance 0.01 mm) breaks the rule for EVERY net with a current
                 that has zone fill on the input, with or without new copper of its own; the finding names the
                 run's copper of OTHER nets at the neck (on its layer; within the width the copper had there -
                 at most the width its current needs - plus the zone's clearance of the narrowest place, and for
                 the copper that reaches a pad, via or track end within the 0.6 mm of the rings round it plus
                 the clearance), or says that there is none. Since N-025d a way inside the fill names first
                 the copper that lies ACROSS the way it had on the input (_across_the_way), wherever that is,
                 and every such finding gives the squeezed net in `squeezed`: `nets` and `uuids` hold only what
                 is blamed. Where the input has no fill at that place the neck is
                 compared with KiCad's fill of the result without the run's copper of other nets at the zone
                 (N-023o). One defect, one rule: a neck of a supply region that HR-SI-08 (5) names, or finds
                 as narrow on the input, is not judged a second time.
                 HR-MFG-03 reads the profile's `via_in_pad` (ACCEPTANCE_NOTES N-029): false - no new via with its
                 hole on an SMD pad; true - any; "tabs" - only a via of the pad's own net in a pad that is a tab
                 on its own pour (checks_misc.tab_pad: smaller side at least `tab_min_side_mm`, 3.0 mm, and at
                 least 0.9 of the pad in zone fill of its own net on its layer, on the fill of the result). Any
                 other word is an error of the profile (profile_of), not 'true'.
    moved_parts  HR-SI-05, HR-PWR-03: only footprints the run placed or moved.
Findings on copper and parts that were in the input already are "inherited".

What the run laid is not taken on trust: the two boards are compared (a track, via or zone of the result that the
input does not have with the same net, layer, geometry and size is new; a footprint with another pose has moved),
and what the caller names in `new_items` / `moved_parts` is added to that.

Both boards are judged under the project of the INPUT (its rules file and net classes): what pcbx writes into
its own copy of the project cannot loosen what a result is measured against (INTERFACES 5.6).

KiCad's report is capped (ACCEPTANCE_NOTES N-018): where the list of unconnected items is cut off, the open
connections per net are counted from the copper itself; a violation type that stands at its cap before and after
cannot be compared and is named as undecided - it does not block.

A count KiCad does not repeat on one saved board (task K-027; drc.NOT_REPEATED_TYPES: `invalid_outline` on a malformed
outline - 8, 8, 9, 8, 8, 9 in six checks of one file) is not compared for HR-OUT-03 where the INPUT has such errors
already: more or fewer cannot be told from KiCad's own wander. The rule's detail names the type and its two counts
(verdict["drc"]["errors_not_compared"]) and says whether the drawings on Edge.Cuts are the input's (`edge_drawings`).
From none to some the type is compared like every other: a sound outline counts 0 in every check.

`judge()` is the part without KiCad: it works on two pcbx.checker.context.Context objects and is what the tests
drive. `gate()` fills and checks both boards with KiCad first.

This module is callable: `pcbx.checker.gate(...)` is the function `gate` below.
"""
from __future__ import annotations

import math
import sys
import types
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

from . import CheckerError, drc, limits, regress

# KiCad violation types that are a hard rule of their own when they sit on copper the run laid
KICAD_RULES = {"items_not_allowed": "HR-SI-07", "hole_clearance": "HR-MFG-05", "hole_to_hole": "HR-MFG-05"}
# every rule the gate decides, in the order of knowledge/hard_rules.yaml
COVERS = ["HR-OUT-02", "HR-OUT-03", "HR-SI-01", "HR-SI-02", "HR-SI-03", "HR-SI-04", "HR-SI-05", "HR-SI-06",
          "HR-SI-07", "HR-SI-08", "HR-PWR-01", "HR-PWR-02", "HR-PWR-03", "HR-PWR-04", "HR-MFG-01", "HR-MFG-02",
          "HR-MFG-03", "HR-MFG-04", "HR-MFG-05"]
EPS_MM = 0.05                    # mm: one sample of the 0.05 mm sampling; less new length than this is no part
SHOWN = 6                        # findings named in a detail line
KEPT = 200                       # inherited findings kept in the verdict
ITEMS_MAX = 2000                 # findings listed in full in a break entry (`items`); beyond it `items_capped` says so


class _Finding(str):
    """The text of one finding, with what it blames: the nets, the copper of this run (uuids of tracks, vias,
    zones) and the parts. An engine that takes refused copper off reads these, not the text. `squeezed`
    (ACCEPTANCE_NOTES N-025d): the nets whose zone fill the finding is about - the VICTIMS of a squeezed pour; they
    are never among `nets`, and no copper of theirs is to take off for it. `kind` (K-024): which of a rule's kinds
    of finding this is, where a rule has more than one (HR-PWR-01: 'track' | 'neck' | 'vias'); `numbers`: what a
    reader of the break would otherwise parse out of the sentence (a via count). Both go into the break's `rows`."""
    nets: tuple = ()
    uuids: tuple = ()
    parts: tuple = ()
    squeezed: tuple = ()
    kind: Optional[str] = None
    numbers: Optional[dict] = None


ROW_KEYS = ("text", "kind", "nets", "uuids", "parts", "squeezed")       # of every entry of a break's `rows`


def _f(text: str, net=None, nets=(), uuid=None, uuids=(), parts=(), squeezed=(), kind=None, numbers=None) -> _Finding:
    finding = _Finding(text)
    finding.kind = str(kind) if kind else None
    finding.numbers = dict(numbers) if numbers else None
    if finding.numbers and set(finding.numbers) & set(ROW_KEYS):
        raise ValueError(f"a finding's numbers may not be named like a key of its row: {sorted(finding.numbers)}")
    finding.nets = tuple(dict.fromkeys(str(name) for name in ([net] if net else []) + list(nets) if name))
    finding.uuids = tuple(dict.fromkeys(str(item) for item in ([uuid] if uuid else []) + list(uuids) if item))
    finding.parts = tuple(dict.fromkeys(str(ref) for ref in parts if ref))
    finding.squeezed = tuple(dict.fromkeys(str(name) for name in squeezed if name))
    return finding


# --------------------------------------------------------------------------------------------- what the run changed
def _xy(point) -> Tuple[float, float]:
    return round(float(point[0]), 4), round(float(point[1]), 4)


def track_key(track) -> tuple:
    ends = tuple(sorted((_xy(track.start), _xy(track.end))))
    mid = _xy(track.mid) if track.kind == "arc" and track.mid is not None else None
    return "track", track.net, track.layer, ends, mid, round(float(track.width), 4)


def via_key(via) -> tuple:
    return ("via", via.net, _xy((via.x, via.y)), round(float(via.size), 4), round(float(via.drill), 4),
            tuple(via.layer_pair))


def zone_key(zone) -> tuple:
    rings = tuple(tuple(_xy(point) for point in ring) for ring in zone.outline_pts)
    return ("zone", zone.net, tuple(sorted(zone.layers)), zone.priority,
            None if zone.clearance is None else round(float(zone.clearance), 4),
            None if zone.min_thickness is None else round(float(zone.min_thickness), 4),
            str(zone.island_mode), str(zone.island_area_min), str(zone.connect_pads), rings)


def changes(before_board, after_board) -> dict:
    """What a run did to a board, found by comparing the two files' models:
    {"tracks": [uuid], "vias": [uuid], "zones": [uuid]} of the result that the input does not have (same net,
    layer, geometry and size - the uuid alone decides nothing: a tool may renumber what it did not touch),
    "moved_parts": [ref] with another position, rotation or side (or not in the input at all),
    "removed": {"tracks": n, "vias": n, "zones": n} of the input that the result no longer has."""
    out: Dict[str, object] = {}
    removed = {}
    for label, key_of, old_items, new_items in (
            ("tracks", track_key, before_board.tracks, after_board.tracks),
            ("vias", via_key, before_board.vias, after_board.vias),
            ("zones", zone_key, before_board.copper_zones, after_board.copper_zones)):
        had = Counter(key_of(item) for item in old_items)
        fresh = []
        for item in new_items:
            key = key_of(item)
            if had.get(key, 0) > 0:
                had[key] -= 1
            else:
                fresh.append(str(item.uuid))
        out[label] = fresh
        removed[label] = sum(count for count in had.values() if count > 0)
    poses: Dict[str, list] = {}
    for fp in before_board.footprints:
        poses.setdefault(fp.ref, []).append(fp.pose)
    moved = []
    for fp in after_board.footprints:
        known = poses.get(fp.ref)
        same = False
        if known:
            for pose in known:
                turn = abs((fp.pose[2] - pose[2] + 180.0) % 360.0 - 180.0)
                if (abs(fp.pose[0] - pose[0]) <= 1e-4 and abs(fp.pose[1] - pose[1]) <= 1e-4 and turn <= 1e-4
                        and fp.pose[3] == pose[3]):
                    same = True
                    break
        if not same:
            moved.append(fp.ref)
    out["moved_parts"] = sorted(set(moved))
    out["removed"] = removed
    return out


PROFILE_KEYS_BESIDE = ("tab_min_side_mm",)       # what a profile may say beside the design minima of the frozen file


def _profile_words(values: Mapping) -> None:
    """The words of a profile that are no plain number (ACCEPTANCE_NOTES N-029): `via_in_pad` is false, true or
    "tabs", `tab_min_side_mm` a length above 0. Anything else is refused here, WITH THE PROFILE - a word nobody knows
    was once read as true, and a run that laid no via would never have shown it."""
    from . import checks_misc
    checks_misc.via_in_pad_of(values)
    checks_misc.tab_min_side_of(values)


def profile_of(profile) -> Tuple[str, dict]:
    """(name, design minima) of the manufacturing profile a board is judged under:
      None                 the default profile of the frozen knowledge/preferences.yaml (jlcpcb)
      a profile name       of that file
      a profile.json       of the judge inputs (path or its content): the owner's profile for the board
                           (pcbx.checker.judge.profile_document - e.g. the H743 with via_in_pad true)
      another mapping      values laid over the default profile ({"via_in_pad": True})
    `via_in_pad` is false, true or "tabs" (ACCEPTANCE_NOTES N-029: a via of the run in an SMD pad that is a tab on
    its own pour - rule_mfg_03, checks_misc.tab_pad; `tab_min_side_mm` beside it replaces the 3.0 mm of that
    measure). ANY OTHER WORD IS AN ERROR OF THE PROFILE (CheckerError), whether or not the run laid a via."""
    name, values = _profile_as_given(profile)
    _profile_words(values)
    return name, values


def _profile_as_given(profile) -> Tuple[str, dict]:
    import json as json_module
    profiles = limits.pref("manufacturing", "profiles")
    default = limits.pref("manufacturing", "default_profile")
    if profile is None:
        return default, dict(profiles[default]["design_min"])
    if isinstance(profile, Path) or (isinstance(profile, str) and profile.lower().endswith(".json")):
        try:
            profile = json_module.loads(Path(profile).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise CheckerError(f"profile: {profile} cannot be read ({type(error).__name__})") from error
    if isinstance(profile, str):
        if profile not in profiles:
            raise CheckerError(f"unknown manufacturing profile '{profile}' (the frozen preferences.yaml has: "
                               f"{', '.join(profiles)})")
        return profile, dict(profiles[profile]["design_min"])
    if isinstance(profile, Mapping):
        _profile_words(profile)                      # as written: 0 is no word for false, though it equals it
        base = str(profile.get("profile") or profile.get("base") or default)
        values = dict(profiles[base if base in profiles else default]["design_min"])
        if isinstance(profile.get("design_min"), Mapping):
            _profile_words(profile["design_min"])
            changed = {key: value for key, value in profile["design_min"].items() if values.get(key) != value}
            values.update(profile["design_min"])
        else:
            changed = {key: value for key, value in profile.items()
                       if (key in values or key in PROFILE_KEYS_BESIDE) and values.get(key) != value}
            values.update(changed)
        name = base + "".join(f" + {key}: {str(value).lower() if isinstance(value, bool) else value}"
                              for key, value in sorted(changed.items()))
        return name, values
    raise CheckerError("profile: a profile name, a profile.json, a mapping or None")


def teardrops_on(item) -> bool:
    """Has this pad or via its teardrop flag set (`(teardrops ... (enabled yes))` in the board file)?"""
    node = getattr(item, "node", None)
    tear = node.child("teardrops") if node is not None else None
    if tear is None:
        return False
    enabled = tear.child("enabled")
    return enabled is not None and str(enabled.value()).lower() in ("yes", "true")


def kicad_findings_on(report: dict, uuids: Iterable[str], types: Optional[Iterable[str]] = None) -> List[dict]:
    """KiCad's violations (severity error, not excluded) that involve at least one of the given item uuids."""
    wanted = set(uuids)
    kinds = None if types is None else set(types)
    found = []
    for violation in report.get("violations", []):
        if violation.get("excluded") or violation.get("severity") != "error":
            continue
        if kinds is not None and violation.get("type") not in kinds:
            continue
        items = violation.get("items", [])
        if any(item.get("uuid") in wanted for item in items):
            pos = (items[0].get("pos") or {}) if items else {}
            found.append({"type": violation.get("type"), "description": violation.get("description", ""),
                          "items": [item.get("description", "") for item in items][:2],
                          "uuids": [str(item.get("uuid")) for item in items if item.get("uuid") in wanted],
                          "x": pos.get("x"), "y": pos.get("y")})
    return found


def _at(x: float, y: float) -> str:
    return f"({x:.2f}, {y:.2f})"


def _middle(track) -> str:
    return _at((track.start[0] + track.end[0]) / 2.0, (track.start[1] + track.end[1]) / 2.0)


class _Numbers:
    """Stand-in for a Context where only KiCad's numbers of a state are known (no board model): the gate then
    decides the rules that need nothing else - HR-OUT-02, HR-OUT-03 and KiCad's findings on the named copper."""

    def __init__(self, result: Optional[dict]):
        self.drc = result or {}
        self.board = types.SimpleNamespace(tracks=[], vias=[], copper_zones=[], footprints=[])


class _State:
    """One judgement: the two boards, what the run changed, and the verdict as it grows."""

    def __init__(self, after, before, new_items, moved_parts, profile, declared_regions, after_checks,
                 before_checks):
        self.after, self.before = after, before
        new_items = new_items or {}
        self.track_ids = {str(uuid) for uuid in new_items.get("tracks") or []}
        self.via_ids = {str(uuid) for uuid in new_items.get("vias") or []}
        self.zone_ids = {str(uuid) for uuid in new_items.get("zones") or []}
        self.tracks = [track for track in after.board.tracks if str(track.uuid) in self.track_ids]
        self.vias = [via for via in after.board.vias if str(via.uuid) in self.via_ids]
        self.zones = [zone for zone in after.board.copper_zones if str(zone.uuid) in self.zone_ids]
        self.tracks_by_net: Dict[str, list] = {}
        for track in self.tracks:
            self.tracks_by_net.setdefault(track.net, []).append(track)
        self.vias_by_net: Dict[str, list] = {}
        for via in self.vias:
            self.vias_by_net.setdefault(via.net, []).append(via)
        self.nets = set(self.tracks_by_net) | set(self.vias_by_net) | {zone.net for zone in self.zones}
        self.moved = {str(ref) for ref in moved_parts or ()}
        self.profile_name, self.profile = profile_of(profile)
        self.declared = list(declared_regions or ())
        self._checks = {"after": self._index(after_checks), "before": self._index(before_checks)}
        self.status: Dict[str, dict] = {}
        self.breaks: List[dict] = []
        self.inherited: List[dict] = []
        self.undecided: List[dict] = []              # rules that could not be judged: the verdict is then not ok
        self.report: Optional[dict] = None           # KiCad's DRC report of the result
        self.errors_added: Dict[str, list] = {}      # violation types with more errors than in the input
        self.without_vias = None                     # callable([uuid]) -> {(zone uuid, layer): fill} (N-023c)
        self._refilled: Dict[str, dict] = {}         # net -> KiCad's fill of the result without `second_fill[net]`
        self.refills = 0
        self.second_fill: Optional[Dict[str, list]] = None      # net -> uuids of the run's copper of OTHER nets at
        #                                              the zones of that net: what its second fill is made without
        self.region_necks: Dict[tuple, str] = {}     # N-025b: the necks HR-SI-08 (5) judged (_neck_key) -> "named" |
        #                                              "as narrow in the input" | "not by a via of this run"
        self.empties: Dict[Tuple[str, str], dict] = {}          # N-023o, from HR-SI-08: (net, layer) -> the zones
        #                                              without fill on the input (_without_a_before), "second_fill"
        self._necks_refilled: Dict[str, dict] = {}   # N-025b: net -> KiCad's fill of the result without the run's
        #                                              copper of other nets at zones HR-SI-08 made no second fill for
        self._placed_fills: Optional[dict] = None    # N-025e: KiCad's fill of the placed board without the run's copper
        self._ground_planes: Optional[dict] = None   # N-023g: the plane layers of the judge inputs on the result
        self._ground_parts: Dict[str, tuple] = {}    # layer -> (ground lost outside the antipads, clearance, grow)
        self._ground_takers: Dict[str, list] = {}    # layer -> the run's copper that takes its ground (the blame)

    def the_board_the_placement_left(self) -> dict:
        """ACCEPTANCE_NOTES N-025e (D-196): KiCad's fill of the result WITHOUT the run's copper - its tracks, its vias,
        the zones it created -, the board the placement left: {(zone uuid, layer): fill}. The reference of HR-PWR-01
        (b) for a neck at a pad of a part the run moved. ONE fill per judgement, made when the first such neck has
        to be compared."""
        if self._placed_fills is None:
            if self.without_vias is None:
                raise CheckerError("HR-PWR-01 needs KiCad's fill of the placed board without the run's copper "
                                   "(ACCEPTANCE_NOTES N-025e: a neck at a pad of a part the run moved): judge through "
                                   "pcbx.checker.gate.gate(), or give judge() `without_vias`")
            uuids = sorted({str(item.uuid) for item in list(self.tracks) + list(self.vias) + list(self.zones)})
            self._placed_fills = dict(self.without_vias(uuids))
            self.refills += 1
        return self._placed_fills

    def fills_without(self, net: str, uuids: Optional[Iterable[str]] = None) -> dict:
        """KiCad's fill of the result WITHOUT the run's copper of OTHER nets at the zones of `net` - "the same zone
        filled without the run's vias of other nets" (N-023c); for a zone without fill on the input its tracks and
        new zones of other nets as well (N-023o): {(zone uuid, layer): fill}. Made once per net and judgement, and
        only for a net that needs it: rule_si_08 names the set of every net (`second_fill`) before the first call.

        One fill per NET, not one for the board: a via of net A that passes a zone of net B is "of another net"
        there and the only tie of A's own zone elsewhere. Taken off for both, A's zone would lose its connection in
        the fill it is compared with (measured, K-217: a zone on two layers came up empty)."""
        if net not in self._refilled:
            if self.without_vias is None:
                raise CheckerError("HR-SI-08 needs KiCad's fill of the result without the run's copper of other "
                                   "nets (ACCEPTANCE_NOTES N-023c, N-023o): judge through pcbx.checker.gate.gate(), "
                                   "or give judge() `without_vias`")
            if uuids is None:
                uuids = (self.second_fill or {}).get(net, [])
            self._refilled[net] = dict(self.without_vias(sorted({str(uuid) for uuid in uuids})))
            self.refills += 1
        return self._refilled[net]

    def ground_planes(self) -> dict:
        """ACCEPTANCE_NOTES N-023g: a ground plane layer of the judge inputs (planes.json, N-001) has to be a plane
        in the RESULT as well - ground copper over at least 80 % of the fillable outline, the definition of
        ACCEPTANCE section 6 re-measured on KiCad's fill of the result. A layer that is not is no reference any
        more: HR-SI-01 is judged without it, and the loss is named.

        {"plane_layers": the set of the judge inputs - or the layers an engine handed in for its own call, or, where
         neither is there, what the judged board itself measures ("source" says which) -, "kept": the layers of it
         that are planes in the result, "lost": the others, "never_a_plane": [] - see below -, "minimum": 0.8,
         "measured": {layer: {"result", "input"}} - the ground share, 0 .. 1, "cuts": point (6) of N-023f measured
         on the ground of each plane layer - reported, never judged here,
         "result_planes": {layer: {...}} - N-001b: the layers that are a ground plane on the result IN ONE PIECE
         (Context.one_piece_planes), "union": plane_layers and those - the set HR-PWR-01 is judged with, and whose
         layers beyond plane_layers are one more reference for HR-SI-01}
        A board model without any fill (a state KiCad has not filled) measures nothing: "measured" is None and
        every layer of the set is kept.

        AN ENGINE'S OWN CALL (N-028, D-194) hands in the layers its layer plan COMMITTED to - `planes={"plane_layers":
        [...], "frees": False}`. They carry as the judge's do: a layer that is a plane on KiCad's fill of the input
        and none on the result is lost. A layer handed in that is NO plane on the fill of the input either (a zone
        nothing reaches yet, a pour below 80 %) is "never_a_plane": neither kept nor lost - the run could not lose
        what was not there, HR-SI-01 takes it as the reference the plan named and says so. A layer that is a plane
        on the result is kept, whatever the input had."""
        if self._ground_planes is None:
            from .context import PLANE_COVERAGE_MIN
            after, before = self.after, self.before
            layers = list(after.plane_layers)
            committed = after.planes.get("frees", True) is False       # an engine's own call: what its plan committed to
            out = {"plane_layers": layers, "kept": list(layers), "lost": [], "never_a_plane": [],
                   "minimum": PLANE_COVERAGE_MIN, "measured": None, "cuts": [],
                   "source": (PLANES_OF_THE_RUN if committed else
                              "the judge inputs" if after.planes_from_judge_input else PLANES_OF_THE_BOARD),
                   "width_planes": list(getattr(after, "width_planes", layers))}
            if committed:
                # task K-037: the AREA an engine's own call named for a width plane (B-333: what its rules sized with),
                # the ground copper the judged board has on that layer, and what counts for the widths - the smaller
                # (checks_current.plane_area). Said only where an area was named; a layer named with an area that is
                # no width plane gets none and is named as that. A call without `layers` has the keys it always had.
                from .checks_current import plane_area
                areas = {}
                for layer in out["width_planes"]:
                    named, measured, granted = plane_area(after, layer)
                    if named is not None:
                        areas[layer] = {"named_mm2": round(named, 3),
                                        "measured_mm2": None if measured is None else round(measured, 3),
                                        "granted_mm2": round(granted, 3)}
                if areas:
                    out["width_plane_areas"] = areas
                no_width = sorted(layer for layer, entry in (after.planes.get("layers") or {}).items()
                                  if layer not in out["width_planes"] and isinstance(entry, dict) and entry.get("ground_mm2"))
                if no_width:
                    out["areas_of_no_width_plane"] = no_width
            if layers and _has_fill(after):
                key = ("ground_share_of_allowed" if after.plane_coverage_reference == "allowed"
                       else "ground_share_of_outline")
                input_filled = before is not None and _has_fill(before)
                shares, shares_before = after.coverage(), before.coverage() if input_filled else {}
                out["measured"] = {}
                for layer in layers:
                    share = float(shares[layer][key])
                    was = float(shares_before[layer][key]) if layer in shares_before else None
                    out["measured"][layer] = {"result": round(share, 4), "input": None if was is None else round(was, 4)}
                    if share < PLANE_COVERAGE_MIN:
                        # D-194 (a2): only what is a plane on the fill of the input can be lost by a run
                        if committed and was is not None and was < PLANE_COVERAGE_MIN:
                            out["never_a_plane"].append(layer)
                        else:
                            out["lost"].append(layer)
                out["kept"] = [layer for layer in layers if layer not in out["lost"] and layer not in out["never_a_plane"]]
                if input_filled:
                    out["cuts"] = _ground_cuts(self, layers)
                if out["lost"]:
                    # what to take off: the copper of other nets this run laid that takes the ground of the layer
                    out["takers"] = {}
                    for layer in out["lost"]:
                        items = _takers_of_ground(self, layer)
                        self._ground_takers[layer] = items
                        out["takers"][layer] = {
                            "vias": sum(1 for item in items if hasattr(item, "drill")),
                            "tracks": sum(1 for item in items if hasattr(item, "width")),
                            "zones": sum(1 for item in items if hasattr(item, "outline")),
                            "nets": sorted({item.net for item in items})}
            # ACCEPTANCE_NOTES N-001b: the ground planes the RESULT has in one piece (the largest piece of a layer's
            # ground copper over at least 80 % of the fillable outline, at most 5 % of the signal track length on the
            # layer - measured on KiCad's fill of the result) and the UNION with the set above: what HR-PWR-01 reads
            # the plane beside a conductor from, and what adds a reference for HR-SI-01 where that rule applies. An
            # engine's own call (`committed`) is judged with the list it handed in: nothing is added.
            out["union"], out["result_planes"] = list(layers), {}
            if not committed and hasattr(after, "one_piece_planes") and _has_fill(after):
                out["result_planes"] = {layer: {"largest_piece_share": round(float(entry["largest_piece_share"]), 4),
                                                "pieces": entry["pieces"],
                                                "signal_track_share": round(float(entry["signal_track_share"]), 4),
                                                "in_the_set": layer in layers}
                                        for layer, entry in after.one_piece_planes().items() if entry["plane"]}
                out["union"] = list(after.planes_union)
            self._ground_planes = out
        return self._ground_planes

    def ground_takers(self, layer: str) -> list:
        """The tracks, vias and zones of other nets this run laid that take the ground of a plane layer that is no
        plane any more (N-023g) - what an engine takes off to get the plane back. [] for a layer that is kept."""
        self.ground_planes()
        return list(self._ground_takers.get(layer, []))

    # ------------------------------------------------------------------ the verdict
    def fail(self, rule: str, findings: List[str], what: str) -> None:
        """`findings`: one text per finding on what the run laid or moved (made with _f(): then the break also
        names the nets, the copper of this run and the parts each finding blames).

        The break entry: "detail" - the first SHOWN findings as text, for people; "items" - EVERY finding text
        (up to ITEMS_MAX, "items_capped" says when the list is cut); "nets", "uuids", "parts" - what the findings
        blame, each once: the complete data for an engine that takes the refused copper off; "squeezed" - the
        nets whose fill was squeezed (N-025d), which no engine takes off; "rows" (K-024) - the same finding by
        finding, in the order of "items" and cut where it is cut: its text, its kind where the rule names one,
        the nets, copper and parts THAT finding blames, the nets it found squeezed, and its numbers."""
        detail = f"{len(findings)} {what}: " + "; ".join(findings[:SHOWN]) + (
            f"; {len(findings) - SHOWN} more" if len(findings) > SHOWN else "")
        entry = self.status.setdefault(rule, {"id": rule, "status": "fail", "detail": ""})
        entry["status"] = "fail"
        entry["detail"] = (entry["detail"] + " | " if entry["detail"] and entry.get("_failed") else "") + detail
        entry["_failed"] = True

        def blamed(name: str) -> List[str]:
            return sorted({value for finding in findings for value in getattr(finding, name, ())})

        def row(finding) -> dict:
            said = {"text": str(finding), "kind": getattr(finding, "kind", None)}
            for name in ROW_KEYS[2:]:
                said[name] = list(getattr(finding, name, ()))
            said.update(getattr(finding, "numbers", None) or {})
            return said

        self.breaks.append({"rule": rule, "detail": detail, "findings": len(findings),
                            "items": [str(finding) for finding in findings[:ITEMS_MAX]],
                            "items_capped": len(findings) > ITEMS_MAX,
                            "nets": blamed("nets"), "uuids": blamed("uuids"), "parts": blamed("parts"),
                            "squeezed": blamed("squeezed"),
                            "rows": [row(finding) for finding in findings[:ITEMS_MAX]]})

    def passed(self, rule: str, detail: str) -> None:
        entry = self.status.setdefault(rule, {"id": rule, "status": "pass", "detail": detail})
        if entry["status"] == "not_applicable":
            entry.update(status="pass", detail=detail)

    def not_applicable(self, rule: str, detail: str) -> None:
        self.status.setdefault(rule, {"id": rule, "status": "not_applicable", "detail": detail})

    def inherit(self, rule: str, detail: str) -> None:
        self.inherited.append({"rule": rule, "detail": detail})

    def settle(self, rule: str, findings: List[str], what: str, passed: str) -> None:
        if findings:
            self.fail(rule, findings, what)
        else:
            self.passed(rule, passed)

    # ------------------------------------------------------------------ check entries, computed when asked for
    @staticmethod
    def _index(checks) -> Dict[str, dict]:
        if checks is None:
            return {}
        if isinstance(checks, Mapping):
            checks = checks.get("checks", [])
        return {entry.get("id"): entry for entry in checks if isinstance(entry, Mapping)}

    def entry(self, check_id: str, which: str = "after") -> Optional[dict]:
        """The entry of one check on the result ("after") or on the input ("before"); None without that board."""
        context = self.after if which == "after" else self.before
        if context is None:
            return None
        known = self._checks[which]
        if check_id not in known:
            from .run import implemented
            known[check_id] = implemented()[check_id](context)
        return known[check_id]

    def item(self, check_id: str, name: str, which: str = "after") -> Optional[dict]:
        entry = self.entry(check_id, which)
        if entry is None:
            return None
        for item in entry.get("items", []):
            if item.get("item") == name:
                return item
        return None

    def had_copper(self, net: str) -> bool:
        """Did the input have a track or via of this net?"""
        return self.before is not None and bool(self.before.tracks_of(net) or self.before.vias_of(net))


# --------------------------------------------------------------------------------------------- no_regress
def _opens(context) -> Tuple[Dict[str, int], str]:
    """Open connections per net of one state and where the count comes from."""
    result = context.drc or {}
    if (result.get("capped") or {}).get("unconnected") and not isinstance(context, _Numbers):
        from .checks_current import open_connections
        return open_connections(context), "copper"
    return regress.opens_of(result), "kicad"


def rule_out_02(state: _State) -> dict:
    rule = "HR-OUT-02"
    if state.before is None:
        state.not_applicable(rule, "no input board to compare with")
        return {"new_open_nets": [], "closed_nets": [], "by_net": {}, "total_before": None, "total_after": None,
                "ok": True, "from": None}
    old, old_from = _opens(state.before)
    new, new_from = _opens(state.after)
    if ("copper" in (old_from, new_from) and old_from != new_from
            and not isinstance(state.before, _Numbers) and not isinstance(state.after, _Numbers)):
        # one list is cut off at KiCad's cap: both states are counted the same way (N-018)
        from .checks_current import open_connections
        old, new = open_connections(state.before), open_connections(state.after)
        old_from = new_from = "copper"
    opens = regress.compare_opens(old, new)
    opens["from"] = ("the copper itself (KiCad's list is cut off at 499: N-018)" if old_from == "copper"
                     else "KiCad's list of unconnected items")
    cut_off = regress.list_is_cut_off(state.before.drc) or regress.list_is_cut_off(state.after.drc)
    if cut_off and old_from != "copper":
        # only numbers were given and a list is cut off: a net may look worse because the list did not name it
        said = ("NOT JUDGED - KiCad's list of unconnected items is cut off at 499 (N-018) and no board was given "
                "to count the open connections from")
        state.status[rule] = {"id": rule, "status": "not_applicable", "detail": said}
        state.undecided.append({"rule": rule, "detail": said})
        opens.update(new_open_nets=[], ok=True, reliable=False)
        return opens
    if opens["ok"]:
        state.passed(rule, f"open connections {opens['total_before']} -> {opens['total_after']}, no net with more "
                           f"than in the input (counted from {opens['from']})")
    else:
        state.fail(rule, [_f(f"{net} {opens['by_net'][net][0]} -> {opens['by_net'][net][1]}", net=net)
                          for net in opens["new_open_nets"]],
                   "net(s) with more open connections than in the input")
    return opens


def edge_drawings(board) -> Optional[list]:
    """Task K-027: what is drawn on Edge.Cuts of a board model - every drawing of the board itself and of its
    footprints, in board coordinates, to the nanometre, in a fixed order. None where there is no board model (only
    KiCad's numbers of a state are known): nothing can then be said about the outline."""
    lines = getattr(board, "edge_lines", None)
    if lines is None:
        return None
    return sorted(tuple((round(float(x), 6), round(float(y), 6)) for x, y in line) for line in lines)


def _edge_drawings_said(state: _State) -> str:
    """Task K-027, for the reader of HR-OUT-03's detail: are the drawings on Edge.Cuts of the result those of the
    input? '' where a state has no board model. It decides nothing: the count is not compared either way."""
    was, now = edge_drawings(state.before.board), edge_drawings(state.after.board)
    if was is None or now is None:
        return ""
    if was == now:
        return " - the drawings on Edge.Cuts are the input's"
    moved = len([line for line in now if line not in was]) or len([line for line in was if line not in now])
    return (f" - {moved} drawing(s) on Edge.Cuts are NOT the input's (a part that draws there moved): whether the "
            f"outline is worse cannot be told from KiCad's count")


def rule_out_03(state: _State) -> dict:
    rule = "HR-OUT-03"
    if state.before is None:
        state.not_applicable(rule, "no input board to compare with")
        return {"added": {}, "removed": {}, "undecided": [], "not_compared": {}, "ok": True, "new_errors": 0}
    # K-027: a count KiCad does not repeat on one saved board (drc.NOT_REPEATED_TYPES) is not compared where the
    # input has such errors already; from none to some it is compared like every other type (regress.compare_errors)
    errors = regress.compare_errors(state.before.drc or {}, state.after.drc or {},
                                    not_repeated=drc.NOT_REPEATED_TYPES)
    undecided = (f"; cannot be compared, at the cap of KiCad's report before and after (N-018): "
                 f"{', '.join(errors['undecided'])}" if errors["undecided"] else "")
    if errors["not_compared"]:
        undecided += ("; not compared, the input has such errors already and KiCad does not repeat its count of them "
                      "on one saved board (K-027): "
                      + ", ".join(f"{kind} {b} -> {a}" for kind, (b, a) in errors["not_compared"].items())
                      + _edge_drawings_said(state))
    state.errors_added = dict(errors["added"])
    if errors["ok"]:
        state.passed(rule, f"DRC errors {errors['total_before']} -> {errors['total_after']}, no type with more "
                           f"than in the input" + undecided)
    else:
        # the copper of this run that KiCad names in errors of the types that rose: what an engine can take off
        new_uuids = state.track_ids | state.via_ids | state.zone_ids
        nets_of = {str(item.uuid): item.net for item in state.tracks + state.vias + state.zones}
        named: Dict[str, set] = {}
        if state.report is not None and new_uuids:
            for finding in kicad_findings_on(state.report, new_uuids, errors["added"]):
                named.setdefault(finding["type"], set()).update(finding["uuids"])
        state.fail(rule, [_f(f"{kind} {b} -> {a}" + (f" ({len(named[kind])} item(s) of this run named by KiCad)"
                                                      if named.get(kind) else ""),
                             uuids=sorted(named.get(kind, ())),
                             nets=sorted({nets_of[uuid] for uuid in named.get(kind, ()) if nets_of.get(uuid)}))
                          for kind, (b, a) in errors["added"].items()],
                   "violation type(s) with more DRC errors than in the input" + undecided)
    return errors


def rule_kicad_on_new_copper(state: _State, report: Optional[dict]) -> None:
    """HR-SI-07 and HR-MFG-05: KiCad's own findings on the copper the run laid."""
    rules = sorted(set(KICAD_RULES.values()))
    new_uuids = state.track_ids | state.via_ids | state.zone_ids
    if report is None:
        for rule in rules:
            state.not_applicable(rule, "no KiCad report of the result")
        return
    by_rule: Dict[str, List[str]] = {rule: [] for rule in rules}
    nets_of = {str(item.uuid): item.net for item in state.tracks + state.vias + state.zones}
    for finding in kicad_findings_on(report, new_uuids, KICAD_RULES) if new_uuids else []:
        by_rule[KICAD_RULES[finding["type"]]].append(_f(
            f"{finding['type']} at ({finding['x']}, {finding['y']}) {finding['items'][0] if finding['items'] else ''}",
            uuids=finding["uuids"], nets=[nets_of[uuid] for uuid in finding["uuids"] if nets_of.get(uuid)]))
    for rule in rules:
        state.settle(rule, by_rule[rule], "KiCad finding(s) on copper of this run",
                     "no KiCad finding of this kind on copper of this run")
    for violation in report.get("violations", []):
        if (violation.get("severity") == "error" and not violation.get("excluded")
                and violation.get("type") in KICAD_RULES
                and not any(item.get("uuid") in new_uuids for item in violation.get("items", []))):
            pos = (violation["items"][0].get("pos") or {}) if violation.get("items") else {}
            state.inherit(KICAD_RULES[violation["type"]],
                          f"{violation['type']} at ({pos.get('x')}, {pos.get('y')}): not on copper of this run")


def _without_a_before(state: _State, layers: List[str]) -> Dict[Tuple[str, str], dict]:
    """ACCEPTANCE_NOTES N-023o: the supply zones of the input that have NO FILL there on a layer and have one on
    the result. (On a stripped input a zone on several layers is tied to its net on one of them, and KiCad deletes
    its copper on the others as islands until the run lays the first via.) Such a zone has no "before" on the
    input. -> {(net, layer): {"zones": the zones of the result, "outline", "clearance", and the copper of OTHER
    nets this run laid on or beside the outline - "vias", "tracks", "new_zones"}}"""
    from shapely.ops import unary_union
    before, after = state.before, state.after
    supply = after.supply_nets
    empty: Dict[tuple, set] = {}
    for zone in before.board.copper_zones:
        if zone.net not in supply:
            continue
        for layer in zone.layers:
            if layer in layers:
                fill = zone.fill(layer)
                if fill is None or fill.is_empty:
                    empty.setdefault(zone_key(zone), set()).add(layer)
    out: Dict[Tuple[str, str], dict] = {}
    if not empty:
        return out
    for zone in after.board.copper_zones:
        if str(zone.uuid) in state.zone_ids:
            continue
        for layer in sorted(empty.get(zone_key(zone), ())):
            fill = zone.fill(layer)
            if fill is not None and not fill.is_empty:
                out.setdefault((zone.net, layer), {"zones": []})["zones"].append(zone)
    for (net, layer), entry in out.items():
        zones = entry["zones"]
        clearance = max(float(zone.clearance) if zone.clearance is not None
                        else float(before.rules.for_net(net, layer).clearance) for zone in zones)
        outline = unary_union([zone.outline for zone in zones])
        reach = outline.buffer(clearance)
        entry.update(outline=outline, clearance=clearance,
                     vias=[via for via in state.vias
                           if via.net != net and layer in via.layers and reach.intersects(via.shape)],
                     tracks=[track for track in state.tracks
                             if track.net != net and track.layer == layer and reach.intersects(track.shape)],
                     new_zones=[zone for zone in state.zones
                                if zone.net != net and layer in zone.layers and reach.intersects(zone.outline)])
    return out


def _beside_the_zones(state: _State, layers: List[str], planes: set,
                      second: Optional[Dict[Tuple[str, str], dict]] = None) -> Dict[Tuple[str, str], dict]:
    """For every supply net and inner layer with a fill BEFORE: that fill, and what this run laid of OTHER nets
    there - {"kind", "fill", "vias": on or beside the fill (land + zone clearance), "tracks": the same,
    "tracks_in": tracks whose copper lies in the fill itself, "clearance"}.

    The fill before is the fill of the INPUT. For a zone without fill on the input that the run laid copper of
    other nets at (`second`, the entries of _without_a_before with their "second_fill": {zone uuid: fill}) it is
    KiCad's fill of the result without that copper (N-023o); "second_fill" is then in the entry."""
    from shapely.ops import unary_union
    before = state.before
    supply = state.after.supply_nets
    second = second or {}
    out: Dict[Tuple[str, str], dict] = {}
    for layer in layers:
        by_net: Dict[str, list] = {}
        for zone in before.board.copper_zones:
            if zone.net in supply and layer in zone.layers:
                by_net.setdefault(zone.net, []).append(zone)
        for net in sorted(set(by_net) | {name for name, where in second if where == layer}):
            zones = by_net.get(net, [])
            fills = [zone.fill(layer) for zone in zones]
            fills = [fill for fill in fills if fill is not None and not fill.is_empty]
            again = second.get((net, layer)) or {}
            fills_again = [fill for fill in (again.get("second_fill") or {}).values()
                           if fill is not None and not fill.is_empty]
            if not fills and not fills_again:
                continue
            clearances = [float(zone.clearance) if zone.clearance is not None
                          else float(before.rules.for_net(net, layer).clearance) for zone in zones]
            if fills_again:
                clearances.append(float(again["clearance"]))
            clearance = max(clearances)
            fill = unary_union(fills + fills_again)
            beside = fill.buffer(clearance)
            entry = {"kind": "plane" if (net, layer) in planes else "region", "fill": fill, "clearance": clearance,
                     "vias": [via for via in state.vias
                              if via.net != net and layer in via.layers and beside.intersects(via.shape)],
                     "tracks": [], "tracks_in": [], "fill_on_the_input": bool(fills)}
            if fills_again:
                entry["second_fill"] = dict(again["second_fill"])
            for track in state.tracks:
                if track.net == net or track.layer != layer or not beside.intersects(track.shape):
                    continue
                entry["tracks"].append(track)
                if track.shape.intersection(fill).area >= float(track.width) * EPS_MM:
                    entry["tracks_in"].append(track)
            out[(net, layer)] = entry
    return out


def _input_fill(kept: dict, zone, layer: str):
    """The fill of an input zone on a layer, built ONCE (K-022): Zone.fill builds its geometry at every call, and the
    comparison of the necks asked for it once a neck. That every neck of the zone gets the same object is also what
    lets checks_current.necks_on search them together."""
    key = (id(zone), layer)
    if key not in kept:
        kept[key] = zone.fill(layer)
    return kept[key]


def _region_necks(state: _State, layers: List[str], planes: set, beside: Dict[Tuple[str, str], dict],
                  findings: list) -> dict:
    """Point (5) of ACCEPTANCE_NOTES N-023b with the blame of N-023c, for the REGIONS: the necks E10 judges on a
    fill (pcbx.checker.checks_current.measured_necks: the copper that reaches a side of the net, and the widest
    way through the fill between two sides the zone joins as their only way), measured on KiCad's fill of the
    result. One that is below the IPC-2152 width for the current that crosses it
      * is INHERITED when the same neck - the same pads, vias and track ends - is as narrow (to 0.01 mm) on the
        fill of the input: the designer's own outline;
      * else, when this run laid vias of other nets in the zone, the zone is filled AGAIN by KiCad without the
        run's vias of other nets: narrower with them than without them breaks the rule, and the vias that bound
        the neck are named;
      * else it is reported: no via of another net of this run can have made it.
    What was decided for each neck is kept in state.region_necks (N-025b): HR-PWR-01 (b) does not judge a second
    time a neck that is named here or is as narrow on the input; one that is narrower than it was and not by a via
    of this run is left to it (a track or a zone of another net can squeeze a region as well)."""
    from . import checks_current
    after, before = state.after, state.before
    tolerance = float(limits.hard_param("HR-SI-08", "neck_tolerance_mm", default=NECK_TOLERANCE_MM))
    ruler = NECK_RULER_MM
    supply = after.supply_nets
    numbers = {"below_width": 0, "as_narrow_in_the_input": 0, "not_by_vias_of_this_run": 0, "broken": 0,
               "filled_again_without_vias": 0, "nets_judged": 0, "tolerance_mm": tolerance, "ruler_mm": ruler,
               "listed": []}
    region_nets = sorted({zone.net for zone in after.board.copper_zones if zone.net in supply
                          and any(layer in layers and (zone.net, layer) not in planes for layer in zone.layers)})
    with_current = set(after.nets_with_current())
    input_zone = {zone_key(zone): zone for zone in before.board.copper_zones}
    result_zone = {str(zone.uuid): zone for zone in after.board.copper_zones}
    pending = []
    input_fills: dict = {}                            # K-022: (input zone, layer) -> its fill, built once
    for net in region_nets:
        if net not in with_current:
            continue
        graph = checks_current.copper_graph(after, net)
        if not graph.pieces:
            continue
        numbers["nets_judged"] += 1
        judged = [neck for neck in checks_current.located_necks(after, graph)
                  if not (neck.get("at_least") or neck["ratio"] >= 1.0 - 1e-6 or neck["layer"] not in layers
                          or (net, neck["layer"]) in planes
                          or neck.get("zone") in state.zone_ids)]          # a zone of this run: HR-PWR-01 judges its necks
        # the three widths that are compared are measured with ONE ruler (NECK_RULER_MM), on the same two
        # groups of pads, vias and track ends: on the fill of the result, of the input, and (below) of the
        # result without the run's vias of other nets. K-022: all necks of the net at once (necks_on: the same
        # numbers, each erosion of a piece once), and the input zone's fill built once a layer
        olds = []
        for neck in judged:
            zone = result_zone.get(str(neck.get("zone")))
            olds.append(input_zone.get(zone_key(zone)) if zone is not None else None)
        nows = checks_current.necks_on([(neck, neck["_piece"]) for neck in judged], ruler=ruler)
        wases = checks_current.necks_on([(neck, _input_fill(input_fills, old, neck["layer"]) if old is not None else None)
                                         for neck, old in zip(judged, olds)], ruler=ruler)
        for neck, now, was in zip(judged, nows, wases):
            layer = neck["layer"]
            numbers["below_width"] += 1
            now = neck["width_mm"] if now is None else now
            at = neck.get("at") or neck["where"]
            said = (f"region {net} @ {layer}: {neck['kind']} at {_at(*at)} is {now:.3f} mm wide for "
                    f"{neck['amps']:g} A, needs {neck['required_mm']:.3f} mm")
            record = {"region": f"{net} @ {layer}", "kind": neck["kind"], "at": list(at),
                      "width_mm": round(now, 3), "required_mm": round(neck["required_mm"], 3),
                      "amps": neck["amps"], "in_the_input_mm": None if was is None else round(was, 3)}
            numbers["listed"].append(record)
            if was is not None and now >= was - tolerance:
                numbers["as_narrow_in_the_input"] += 1
                record["verdict"] = "inherited: as narrow in the input"
                state.region_necks[_neck_key(net, neck)] = "as narrow in the input"
                state.inherit("HR-SI-08", said + f"; {was:.3f} mm in the input: the designer's own outline (N-023c)")
                continue
            foreign = (beside.get((net, layer)) or {}).get("vias") or []
            if not foreign:
                numbers["not_by_vias_of_this_run"] += 1
                record["verdict"] = "inherited: no via of another net of this run in the zone"
                state.region_necks[_neck_key(net, neck)] = "not by a via of this run"
                state.inherit("HR-SI-08", said + (f"; {was:.3f} mm in the input" if was is not None else "")
                              + ": no via of another net of this run lies in this zone (N-023c)")
                continue
            pending.append((net, layer, neck, now, was, said, foreign, record))
    if pending:
        # one more fill by KiCad for each net with such a neck: the result without every via of another net this
        # run laid on or beside a zone of THAT net (rule_si_08 names the set; for a zone without fill on the input
        # it holds the run's tracks and new zones of other nets at it as well, N-023o)
        taken_off: Dict[str, int] = {}
        for net, layer, neck, now, was, said, foreign, record in pending:
            if net not in taken_off:
                removed = ((state.second_fill or {}).get(net) if state.second_fill is not None
                           else sorted({str(via.uuid) for (name, _layer), entry in beside.items() if name == net
                                        for via in entry["vias"]}))
                state.fills_without(net, removed or [])
                taken_off[net] = len(removed or [])
        numbers["filled_again_without_vias"] = sum(taken_off.values())
        numbers["second_fills"] = {net: count for net, count in sorted(taken_off.items())}
        # K-022: the third width of all these necks at once (necks_on: the same numbers)
        withouts = checks_current.necks_on([(neck, state.fills_without(net).get((str(neck.get("zone")), layer)))
                                            for net, layer, neck, _now, _was, _said, _foreign, _record in pending], ruler=ruler)
        for (net, layer, neck, now, was, said, foreign, record), without in zip(pending, withouts):
            record["without_the_runs_vias_mm"] = None if without is None else round(without, 3)
            if without is None or now >= without - tolerance:
                numbers["not_by_vias_of_this_run"] += 1
                record["verdict"] = "inherited: as narrow without the run's vias of other nets"
                state.region_necks[_neck_key(net, neck)] = "not by a via of this run"
                state.inherit("HR-SI-08", said + ": as narrow when the zone is filled without the run's vias of other "
                                                 "nets (N-023c)")
                continue
            # the vias that bound it: those whose antipad reaches the narrowest place
            from shapely.geometry import Point
            spot = Point(neck.get("at") or neck["where"])
            clearance = (beside.get((net, layer)) or {}).get("clearance", 0.2)
            near = sorted(((via.shape.distance(spot), via) for via in foreign), key=lambda pair: pair[0])
            if neck["kind"].startswith("fill at"):
                side = neck["_side"]
                bound = [via for _distance, via in near if via.shape.distance(side) <= RING_REACH + clearance + 0.1]
            else:
                bound = [via for distance, via in near if distance <= clearance + now / 2.0 + 0.25]
            if not bound:
                bound = [via for _distance, via in near[:2]]
            numbers["broken"] += 1
            record["verdict"] = "breaks the rule"
            state.region_necks[_neck_key(net, neck)] = "named"
            record["bounded_by"] = [f"via of {via.net} at {_at(via.x, via.y)}" for via in bound]
            wide = (f"{without:.3f} mm" if without < neck["_below"] - 1e-6 or neck["kind"].startswith("fill at")
                    else "wide enough")
            findings.append(_f(said + f"; {wide} without the run's vias of other nets - bounded by "
                               + ", ".join(record["bounded_by"][:4])
                               + (f" and {len(bound) - 4} more" if len(bound) > 4 else ""),
                               nets=[via.net for via in bound], uuids=[via.uuid for via in bound]))
    numbers["listed"] = numbers["listed"][:60]
    return numbers


RING_REACH = 0.6                 # mm: the widest ring checks_current.ring_neck lays round a side (RINGS[-1])
NECK_TOLERANCE_MM = 0.01         # ACCEPTANCE_NOTES N-023b: "not narrower than before (to 0.01 mm)". The frozen
#                                  knowledge snapshot the judge reads its limits from predates the owner's decision
#                                  of 2026-12-01; knowledge/hard_rules.yaml HR-SI-08 neck_tolerance_mm says the same.
NECK_RULER_MM = 0.001            # the ruler of that comparison: every width that is compared (the neck on the fill
#                                  of the result, of the input, of the result without the run's vias) is searched to
#                                  0.001 mm - ten times finer than the tolerance. E10's own search (7 halvings: 0.018
#                                  mm on 2.3 mm) is too coarse to decide 0.01 mm (coordinator's observation, 14:43).
CUT_TOLERANCE_MM2 = 0.1          # ACCEPTANCE_NOTES N-023f (ASSUMED there): a connected part of the copper a zone lost
#                                  outside the antipads of the run's vias above this is a cut; knowledge/
#                                  hard_rules.yaml cut_tolerance_mm2.
LOST_SHOWN_MM2 = 0.01            # a zone that lost less than this is not listed among the cuts at all
LAND_HAD_MM2 = 0.001             # N-023q (a): "none of it was fill of the zone before" - to a thousandth of a mm2
GROW_FLOOR_MM = 0.01             # an antipad is grown by the zone's minimum thickness, and at least by this: KiCad
#                                  draws an arc as a polygon whose corners lie up to 0.005 mm outside the circle
SLIVER_MM = 0.01                 # lost "copper" that is nowhere wider than this is a seam of the file, not copper:
#                                  KiCad writes a piece of fill with its holes as ONE ring, each hole hung on the
#                                  outline by a slit whose foot is an extra corner on an edge, at a whole nanometre.
#                                  Two fills have other slits; their difference holds a triangle a few nm high per
#                                  slit (measured on video_4layer, K-217: 1538 parts, 0.4 to 3.7 nm high, 0.0001 mm2
#                                  in all - the smallest part that was copper is 0.05 mm wide)


def lost_outside(was, now, holes, grow: float) -> dict:
    """ACCEPTANCE_NOTES N-023f, point (6), as geometry: the copper a zone had in the fill `was` and has no more in
    the fill `now`, and how much of it lies OUTSIDE what holes take. `holes`: the antipads as shapes; each is grown
    by `grow`, the zone's minimum thickness - the thin webs KiCad's fill prunes beside an antipad - and at least by
    GROW_FLOOR_MM: KiCad draws an arc as a polygon up to 0.005 mm outside the circle. A part of the difference that
    is nowhere wider than SLIVER_MM is a seam of the file and no copper (N-023p) and is not counted.
    -> {"lost_mm2", "cut_mm2", "parts": the lost copper outside the antipads in connected parts, the largest
        first} - "cut_mm2" is the sum of all the parts; which of them is a cut is decided per part (_zone_cuts)"""
    from shapely.ops import unary_union
    from . import copper
    if was is None or was.is_empty:
        return {"lost_mm2": 0.0, "cut_mm2": 0.0, "parts": []}
    if not was.is_valid:
        was = was.buffer(0)
    if now is not None and not now.is_empty and not now.is_valid:
        now = now.buffer(0)
    lost = was if now is None or now.is_empty else was.difference(now)
    outside = lost
    holes = [hole for hole in holes or [] if hole is not None and not hole.is_empty]
    if holes and not lost.is_empty:
        outside = lost.difference(unary_union(holes).buffer(max(float(grow), GROW_FLOOR_MM)))
    parts = [part for part in copper._polygons(outside) if not part.buffer(-SLIVER_MM / 2.0).is_empty]
    parts.sort(key=lambda part: -part.area)
    return {"lost_mm2": float(lost.area), "cut_mm2": float(sum(part.area for part in parts)), "parts": parts}


def _holes_of_the_run(state: _State, own: set, layer: str, clearance: float, thermal_gap: float) -> Tuple[list, list]:
    """What the holes this run made may take out of a zone of the nets `own` on `layer` (ACCEPTANCE_NOTES N-023f:
    "a via takes its antipad out of the zone and nothing more"): (antipads, the vias).
      * every via of another net the run laid that has the layer: its land with the clearance KiCad's fill keeps
        (the zone's own or the one the rules in force ask between the two nets, the larger) and its hole with the
        hole clearance;
      * every pad and hole of a part the run MOVED or placed: a through-hole part that is placed takes its antipads
        like a via, a pad of the zone's own net its thermal relief. (N-023f speaks of vias; without this a `place`
        run could not set a through-hole part into a plane. CHECKER-V's reading, sent to the coordinator.)
    A TRACK of another net is given nothing: it is never laid in the fill (point 4), and what it takes from beside
    counts as lost."""
    after = state.after
    rules = after.rules
    try:
        hole_clearance = float(rules.hole_clearance())
    except Exception:                                 # noqa: BLE001 - a board without rules: the land decides
        hole_clearance = 0.0
    zone_net = sorted(own)[0] if own else ""
    gaps: Dict[str, float] = {}

    def gap(other: str) -> float:
        if other not in gaps:
            try:
                asked = float(rules.clearance(zone_net, other, layer))
            except Exception:                         # noqa: BLE001
                asked = 0.0
            gaps[other] = max(clearance, asked)
        return gaps[other]

    shapes, vias = [], []
    for via in state.vias:
        if via.net in own or layer not in via.layers:
            continue
        vias.append(via)
        shapes.append(via.shape.buffer(gap(via.net)))
        if hole_clearance > 0:
            shapes.append(via.hole().buffer(hole_clearance))
    for ref in sorted(state.moved):
        for fp in after.board.fps(ref):
            for pad in fp.pads:
                if layer in pad.copper_layers:
                    room = max(clearance, thermal_gap) if pad.net in own else max(gap(pad.net), thermal_gap)
                    shapes.append(pad.polygon(layer).buffer(room))
                hole = pad.hole()
                if hole is not None and hole_clearance > 0:
                    shapes.append(hole.buffer(hole_clearance))
    return shapes, vias


def _pieces_before(state: _State, net: str, layer: str, there: Optional[dict] = None) -> list:
    """The fill BEFORE, piece by piece (ACCEPTANCE_NOTES N-023m): [(piece, is_body, holds)] for the zones of `net`
    on `layer` - the fill of the INPUT; and, for a zone without fill on the input that the run laid copper of other
    nets at, KiCad's fill of the result without that copper (N-023o: `there["second_fill"]`). The largest piece of
    a zone is its BODY; `holds`: a pad or a via of the net touches the piece (on the input; on the result for a
    second fill) - a piece that holds none is an island (N-023a)."""
    from . import copper

    def own_copper(context) -> list:
        return ([pad.polygon() for fp in context.board.footprints if not fp.dnp for pad in fp.pads
                 if pad.net == net and layer in pad.copper_layers]
                + [via.shape for via in context.vias_of(net) if layer in via.layers])

    before = state.before
    fills = [(zone.fill(layer), "input") for zone in before.board.copper_zones
             if zone.net == net and layer in zone.layers]
    fills += [(fill, "result") for fill in ((there or {}).get("second_fill") or {}).values()]
    own: Dict[str, list] = {}
    found = []
    for fill, which in fills:
        pieces = copper._polygons(fill)
        if not pieces:
            continue
        if which not in own:
            own[which] = own_copper(before if which == "input" else state.after)
        body = max(pieces, key=lambda piece: piece.area)
        for piece in pieces:
            near = piece.buffer(0.01)
            found.append((piece, piece is body, any(near.intersects(shape) for shape in own[which])))
    return found


def _lost_from_the_second_fill(state: _State, net: str, layer: str, empty: dict) -> Tuple[list, list]:
    """Point (2) for a zone without fill on the input (ACCEPTANCE_NOTES N-023o): the pads and the vias of its net
    that KiCad's fill of the result WITHOUT the run's copper of other nets holds and the fill of the result does
    not - (pad names, via ids), as checks_current.regions names them."""
    from shapely.geometry import Point
    from shapely.ops import unary_union
    from .checks_current import via_id
    after = state.after
    again = [fill for fill in (empty.get("second_fill") or {}).values() if fill is not None and not fill.is_empty]
    if not again:
        return [], []
    again = unary_union(again)
    fills = [zone.fill(layer) for zone in after.board.copper_zones if zone.net == net and layer in zone.layers]
    fills = [fill for fill in fills if fill is not None and not fill.is_empty]
    now = unary_union(fills) if fills else None
    outline = empty["outline"]

    def lost(shape) -> bool:
        near = shape.buffer(0.01)
        return again.intersects(near) and not (now is not None and now.intersects(near))

    pads = [pad.name for fp in after.board.footprints if not fp.dnp for pad in fp.pads
            if pad.net == net and layer in pad.copper_layers and outline.contains(Point(pad.pos))
            and lost(pad.polygon())]
    vias = [via_id(via) for via in after.vias_of(net)
            if layer in via.layers and outline.contains(Point(via.x, via.y)) and lost(via.shape)]
    return sorted(pads), sorted(vias)


def _zone_cuts(state: _State, beside: Dict[Tuple[str, str], dict], findings: list) -> dict:
    """Point (6) of ACCEPTANCE_NOTES N-023f, for planes and regions alike: NO CUT. KiCad's fill deletes the part of
    a zone that is left without a pad of its net, so a fence of vias can take half a plane away while the zone
    stays "one piece", loses no pad and DRC adds nothing. Measured piece by piece of the fill BEFORE (N-023m; the
    fill of the input - for a zone without fill on the input that the run laid copper of other nets at, KiCad's
    fill of the result without that copper, N-023o):
      (a) a piece that still has copper on the fill of the result: the copper it lost outside the antipads of the
          holes this run made (_holes_of_the_run, each grown by the zone's minimum thickness) counts - the fence;
      (b) a piece that is gone entirely and held no pad and no via of its net is an island that KiCad's own rule
          deletes at the zone's first connection (on a stripped input every supply zone without a through-hole pad
          is unconnected and keeps all its scraps): reported, no cut - unless it is the BODY of its zone, the
          largest piece: the body may not vanish (a run that ties the net to a scrap);
      (c) a piece that held a pad or a via and is gone is point (2).
    Another zone gets no allowance, a zone of the input as little as one the run created (N-023n was withdrawn,
    D-159: KiCad takes a zone out of a lower one by its OUTLINE whether it has fill or not, so a zone of the input
    never takes copper from another once its net is connected - measured, K-217).
    What is counted is taken in CONNECTED PARTS (N-023p), and the tolerance (0.1 mm2) is held against each: a part above it
    is a cut, and the vias of other nets (and the tracks, the new zones) of this run that lie at it are named. A
    pocket of at most the tolerance - an island KiCad's fill deletes between the antipads of new vias and of pads -
    is reported with its count and sum ("pockets"): their sum grows with the number of vias, the part behind a
    fence does not. (Measured on video_4layer, K-217: 10 pockets of 0.002 to 1.30 mm2 on 681 vias through a
    plane, six of them at most 0.1 mm2 and 0.13 mm2 together.)"""
    from shapely.ops import unary_union
    after, before = state.after, state.before
    tolerance = float(limits.hard_param("HR-SI-08", "cut_tolerance_mm2", default=CUT_TOLERANCE_MM2))
    numbers = {"tolerance_mm2": tolerance, "tolerance_is": "per connected part", "zones_compared": 0, "cut": 0,
               "islands_gone": 0, "islands_gone_mm2": 0.0, "pockets": 0, "pockets_mm2": 0.0,
               "listed": [],
               "what": "N-023f (6) as N-023m reads it, piece by piece of the input's fill: copper a piece lost outside "
                       "the antipads of the run's vias of other nets (land + clearance, hole + hole clearance; the pads "
                       "of moved parts the same; each grown by the zone's minimum thickness) counts, in connected "
                       "parts: a part above the tolerance is a cut, a pocket of at most the tolerance between "
                       "antipads is reported (a seam of the file - nowhere wider than 0.01 mm - is no copper); a whole "
                       "piece without a pad or via that is gone is an island KiCad deletes at the zone's first "
                       "connection - reported, no cut, unless it is the largest piece of its zone. "
                       "N-023o: a zone without fill on the input is compared with KiCad's fill of the result without "
                       "the run's copper of other nets, where the run laid such copper on or beside its outline"}
    for (net, layer), there in sorted(beside.items()):
        zones_now = [zone for zone in after.board.copper_zones if zone.net == net and layer in zone.layers]
        fills = [zone.fill(layer) for zone in zones_now]
        fills = [fill for fill in fills if fill is not None and not fill.is_empty]
        if not fills:
            continue                                  # the zone is gone: point (1) says so
        now = unary_union(fills)
        zones = zones_now + [zone for zone in before.board.copper_zones if zone.net == net and layer in zone.layers]
        grow = max([float(zone.min_thickness or 0.0) for zone in zones] or [0.0])
        thermal = max([float(getattr(zone, "thermal_gap", 0.0) or 0.0) for zone in zones] or [0.0])
        holes, vias = _holes_of_the_run(state, {net}, layer, float(there["clearance"]), thermal)
        numbers["zones_compared"] += 1
        lost = outside = islands_mm2 = with_pads_mm2 = 0.0
        parts, islands, bodies_gone = [], 0, 0
        for piece, is_body, holds in _pieces_before(state, net, layer, there):
            left = float(piece.intersection(now).area)
            if left > max(1e-4, 1e-6 * piece.area):                  # (a) the piece survives, at least in part
                measured = lost_outside(piece, now, holes, grow)
                lost += measured["lost_mm2"]
                outside += measured["cut_mm2"]
                parts += measured["parts"]
            elif holds:                                              # (c) point (2) names the pad or via it held
                lost += float(piece.area)
                with_pads_mm2 += float(piece.area)
            elif is_body:                                            # (b) ... unless it is the body of its zone
                measured = lost_outside(piece, None, holes, grow)
                lost += float(piece.area)
                outside += measured["cut_mm2"]
                parts += measured["parts"]
                bodies_gone += 1
            else:                                                    # (b) an island KiCad's own rule deletes
                lost += float(piece.area)
                islands_mm2 += float(piece.area)
                islands += 1
        numbers["islands_gone"] += islands
        numbers["islands_gone_mm2"] = round(numbers["islands_gone_mm2"] + islands_mm2, 3)
        # the tolerance is held against EACH connected part: a pocket of at most 0.1 mm2 that KiCad's fill deletes
        # between antipads is reported; a part above it is a cut
        parts.sort(key=lambda part: -part.area)
        pockets = [part for part in parts if part.area <= tolerance + 1e-9]
        parts = [part for part in parts if part.area > tolerance + 1e-9]
        cut = float(sum(part.area for part in parts))
        pockets_mm2 = float(sum(part.area for part in pockets))
        numbers["pockets"] += len(pockets)
        numbers["pockets_mm2"] = round(numbers["pockets_mm2"] + pockets_mm2, 3)
        if lost <= LOST_SHOWN_MM2:
            continue
        label = f"{there['kind']} {net} @ {layer}"
        record = {"zone": label, "fill_mm2": [round(float(there["fill"].area), 3), round(float(now.area), 3)],
                  "lost_mm2": round(lost, 3), "outside_the_antipads_mm2": round(outside, 3),
                  "in_parts_above_the_tolerance_mm2": round(cut, 3), "pockets": len(pockets),
                  "pockets_mm2": round(pockets_mm2, 3),
                  "islands_gone": islands, "islands_gone_mm2": round(islands_mm2, 3),
                  "pieces_gone_that_held_a_pad_or_via_mm2": round(with_pads_mm2, 3), "body_gone": bool(bodies_gone),
                  "vias_of_other_nets_of_this_run": len(vias), "minimum_thickness_mm": grow, "verdict": "no cut"}
        if there.get("second_fill"):
            record["before"] = ("KiCad's fill of the result without the run's copper of other nets: no fill on the "
                                "input (N-023o)" if not there.get("fill_on_the_input") else
                                "the fill of the input, and for the zone without fill there KiCad's fill of the "
                                "result without the run's copper of other nets (N-023o)")
        numbers["listed"].append(record)
        if not parts:
            continue
        largest = parts[0]
        spot = largest.representative_point()
        record.update(verdict="cut", parts=len(parts), largest_part_mm2=round(float(largest.area), 3),
                      at=[round(spot.x, 2), round(spot.y, 2)])
        numbers["cut"] += 1
        # whose copper lies at what is gone: the run's vias of other nets on the layer, its tracks of other nets on
        # or beside the zone, its new zones of other nets on the layer
        gone = unary_union(parts)
        reach = float(there["clearance"]) + grow + 0.6
        foreign = list(vias) + list(there.get("tracks") or []) + [zone for zone in state.zones
                                                                 if zone.net != net and layer in zone.layers]
        near = [item for item in foreign
                if (item.outline if hasattr(item, "outline") else item.shape).distance(gone) <= reach]
        blamed = near or foreign
        if bodies_gone and not blamed:
            # the body went because the run tied the net to a scrap: its own new copper of the net is what did it
            blamed = [item for item in state.vias + state.tracks if item.net == net]
        tracks = len(there.get("tracks") or [])
        findings.append(_f(
            f"{label}: cut - {cut:.2f} mm2 of its fill is gone outside the antipads of the run's vias of "
            f"other nets (fill {there['fill'].area:.2f} -> {now.area:.2f} mm2; {len(parts)} part(s), the "
            f"largest {largest.area:.2f} mm2 at {_at(spot.x, spot.y)}): a via takes its antipad and nothing more (N-023f)"
            + ("; the BODY of the zone - its largest piece on the input - is gone (N-023m)" if bodies_gone else "")
            + ("; the zone has no fill on the input: compared with KiCad's fill of the result without the run's "
               "copper of other nets (N-023o)" if there.get("second_fill") and not there.get("fill_on_the_input") else "")
            + (f"; {len(pockets)} pocket(s) of at most {tolerance:g} mm2 between antipads ({pockets_mm2:.2f} mm2 "
               f"together) are not counted" if pockets else "")
            + (f"; {tracks} track(s) of other nets of this run lie on or beside the zone" if tracks else ""),
            nets=[item.net for item in blamed], uuids=[item.uuid for item in blamed]))
    numbers["listed"] = numbers["listed"][:60]
    return numbers


def _has_fill(context) -> bool:
    """Has KiCad filled this board? (A board model built in memory, or stripped of its fills, has none: nothing
    that is measured on a fill can be said about it.)"""
    return any(zone.is_filled for zone in context.board.copper_zones)


def _ground_cuts(state: _State, layers: List[str]) -> List[dict]:
    """Point (6) of N-023f measured on the GROUND of the plane layers of the judge inputs (N-023g: "point (6) is
    measured on it and reported"): the ground copper a layer lost between the fill of the input and the fill of
    the result, outside the antipads of the holes this run made. Reported; what is judged is the 80 %."""
    after, before = state.after, state.before
    ground = set(after.ground_nets)
    found = []
    for layer in layers:
        zones = [zone for context in (before, after) for zone in context.board.copper_zones
                 if zone.net in ground and layer in zone.layers]
        if not zones:
            continue
        clearance = max(float(zone.clearance) if zone.clearance is not None
                        else float(before.rules.for_net(zone.net, layer).clearance) for zone in zones)
        grow = max(float(zone.min_thickness or 0.0) for zone in zones)
        thermal = max(float(getattr(zone, "thermal_gap", 0.0) or 0.0) for zone in zones)
        holes, vias = _holes_of_the_run(state, ground, layer, clearance, thermal)
        was, now = before.ground_copper(layer), after.ground_copper(layer)
        measured = lost_outside(was, now, holes, grow)
        if measured["lost_mm2"] <= LOST_SHOWN_MM2:
            continue
        record = {"layer": layer, "ground_mm2": [round(float(was.area), 3), round(float(now.area), 3)],
                  "lost_mm2": round(measured["lost_mm2"], 3), "outside_the_antipads_mm2": round(measured["cut_mm2"], 3),
                  "vias_of_other_nets_of_this_run": len(vias)}
        if measured["parts"]:
            spot = measured["parts"][0].representative_point()
            record.update(parts=len(measured["parts"]), largest_part_mm2=round(float(measured["parts"][0].area), 3),
                          at=[round(spot.x, 2), round(spot.y, 2)])
        found.append(record)
        state._ground_parts[layer] = (measured["parts"], clearance, grow)       # geometry for the blame only
    return found


def _takers_of_ground(state: _State, layer: str) -> list:
    """The copper of other nets this run laid that takes the ground of a plane layer (ACCEPTANCE_NOTES N-023g: what
    is to take off when the layer is no plane any more). Where KiCad's fill DELETED a part of the ground - more than
    1 mm2 gone outside every antipad, the work of a fence - the run's vias, tracks and zones of other nets at that
    part; else the run's tracks and zones of other nets on the layer (they take the ground by the millimetre);
    where there are none, its vias through the layer."""
    from shapely.ops import unary_union
    ground = set(state.after.ground_nets)
    vias = [via for via in state.vias if via.net not in ground and layer in via.layers]
    tracks = [track for track in state.tracks if track.net not in ground and track.layer == layer]
    zones = [zone for zone in state.zones if zone.net not in ground and layer in zone.layers]
    parts, clearance, grow = state._ground_parts.get(layer, ([], 0.2, 0.0))
    deleted = [part for part in parts if part.area > 1.0]
    if deleted:
        gone = unary_union(deleted)
        reach = clearance + grow + 0.6
        near = [item for item in vias + tracks + zones
                if (item.outline if hasattr(item, "outline") else item.shape).distance(gone) <= reach]
        if near:
            return near
    return (tracks + zones) or vias


def _pieces_now(context, zones, layer: str) -> int:
    """The pieces of the fill of these zones (one net) on a layer, taken together - the pieces of the RAIL: a piece
    that is nothing but the land of a via or pad of the net is none (N-023q, checks_current.lands_alone), and neither
    is one that is nothing but relief spokes between pads of the net (N-023s, checks_current.spokes_alone)."""
    from . import checks_current
    if not zones:
        return 0
    return len(checks_current.fill_parts(context, zones[0].net, layer, list(zones))["rail"])


def _lands_that_were_fill(state: _State, net: str, layer: str, there: Optional[dict]) -> int:
    """ACCEPTANCE_NOTES N-023q, condition (a): of the pieces of the result's fill that are lands alone, how many
    hold copper the zone HAD before (its fill on the input; for a zone without fill there that was filled a second
    time, that fill). Such a piece is made of the zone's own copper - a split - and is counted as a piece."""
    from . import checks_current
    if there is None:
        return 0                                      # the zone had no fill before: every land is gained copper
    before = there["fill"]
    _rail, lands = checks_current.fill_pieces(state.after, net, layer)
    return sum(1 for piece in lands if float(piece.intersection(before).area) > LAND_HAD_MM2)


def _ties_of_the_smaller_pieces(state: _State, net: str, layer: str, zones: list) -> list:
    """ACCEPTANCE_NOTES N-023o: a zone without fill on the input came up in several pieces. KiCad keeps a piece
    only when it is tied to a pad of the net, so the run's OWN vias and tracks of the net that touch a piece other
    than the largest are what made the second piece stay - they are named (all of the run's copper of the net when
    none touches)."""
    from . import checks_current
    own = [item for item in state.vias if item.net == net and layer in item.layers]
    own += [item for item in state.tracks if item.net == net and item.layer == layer]
    found = []
    for zone in zones:
        pieces = checks_current.fill_parts(state.after, net, layer, [zone])["rail"]
        for piece in pieces[1:]:
            near = piece.buffer(0.01)
            found += [item for item in own if near.intersects(item.shape) and item not in found]
    return found or [item for item in state.vias + state.tracks if item.net == net]


def _culprits(after, net: str, layer: str, there: dict, entry: dict) -> list:
    """The copper of other nets this run laid that lies at what a zone lost: at a piece of its fill that is not the
    largest one, at a pad or via that is no longer in the fill. All of the run's copper of other nets on or beside
    the zone when that cannot be told."""
    from shapely.geometry import Point
    from . import checks_current
    foreign = list(there.get("vias") or []) + list(there.get("tracks") or [])
    if not foreign:
        return []
    pieces = checks_current.fill_parts(after, net, layer)["rail"]      # the pieces of the rail, the largest first
    spots = list(pieces[1:])
    for name in entry.get("pads_lost") or []:
        try:
            spots.append(after.board.pad(name).polygon())
        except Exception:                             # noqa: BLE001 - a pad that cannot be found blames nothing
            continue
    for text in entry.get("vias_lost") or []:
        try:
            x, y = (float(value) for value in str(text).split(","))
        except ValueError:
            continue
        spots.append(Point(x, y).buffer(0.3))
    reach = float(there.get("clearance", 0.2)) + 0.6
    near = [item for item in foreign if any(item.shape.distance(spot) <= reach for spot in spots)]
    return near or foreign


def rule_si_08(state: _State) -> Optional[dict]:
    """HR-SI-08 as the owner refined it on 2026-12-01 (ACCEPTANCE_NOTES N-023; knowledge/hard_rules.yaml). Every
    zone of a supply net on an inner layer is judged on KiCad's own fill of the result. One whose outline covers
    80 % of the board outline or more is a PLANE, every other a REGION.
      (1)  no more pieces than the fill of the input had, and no new island (a piece that holds no pad and no via
           of its net); a zone that is gone, or new in several pieces, breaks the rule as well. A piece that is
           nothing but the land of a via or the copper of a pad of the zone's own net - it holds it, lies wholly
           inside it grown by the zone's clearance, and none of it was fill of the zone before - is no piece
           (N-023q: what the zone fills in the hole a zone of higher priority keeps round that via). A piece that is
           nothing but thermal relief spokes between pads or vias of the zone's own net - it lies wholly inside them
           grown by the relief gap and the clearance, and each of them has copper of the main piece at it - is no
           piece and no island either (N-023s: the two spokes that face each other between two pads of the net whose
           relief gaps meet; reported under cuts.spokes_alone)
      (2)  every pad and via of its net that the input's fill held is still in it
      (3)  KiCad's DRC names no additional error on copper of this run that lies on or beside the zone (the count
           of every violation type is HR-OUT-03)
      (4)  no TRACK of another net laid in its fill (measured on the fill of the input)
      (5)  REGION only: no neck made narrower than the IPC-2152 width of its current by a via of another net that
           this run laid (_region_necks: N-023b and the blame of N-023c)
      (6)  no cut (N-023f): a via takes its antipad out of the zone and nothing more - the copper a piece of the
           input's fill lost outside the antipads of the run's vias of other nets is at most 0.1 mm2; a whole piece
           without a pad or via that is gone is an island KiCad deletes at the zone's first connection and no cut,
           unless it is the largest piece of its zone (N-023m, _zone_cuts)
    A via of another net may pass through a plane and through a region as long as (1) to (6) hold.
    On a stripped input an inner supply zone is unconnected, and KiCad fills an unconnected zone differently; what
    follows from that is not held against the run:
      N-023m  an island of the input's fill that is gone (KiCad deletes it at the zone's first connection)
      N-023o  a zone WITHOUT FILL ON THE INPUT has no "before" there: it comes up as one piece (two or more break,
              as for a new zone); where the run laid copper of other nets on or beside its outline, points (2), (4),
              (5) and (6) are measured against KiCad's fill of the result without that copper (the second
              fill of its net), else the zone is taken as it is
    (N-023n - an allowance for copper that went to another zone of the input - was withdrawn, D-159: KiCad takes a
    zone out of a lower one by its outline whether it has fill or not; the case does not arise.)
    Reported, with no effect on the verdict (N-023e, key "literal"): what the rule as it was written before would
    have refused - the run's vias and tracks of other nets on or beside the fill of the input's regions, and the
    regions whose filled area changed by more than 0.01 mm2. The lost area of every zone is in the detail."""
    rule = "HR-SI-08"
    after, before = state.after, state.before
    if before is None:
        state.not_applicable(rule, "no input board to compare with")
        return None
    from . import checks_current
    layers = [layer for layer in after.layers
              if layer in set(checks_current.supply_layers(before)) | set(checks_current.supply_layers(after))]
    if not layers:
        state.not_applicable(rule, "the board has no zone of a supply net on an inner layer")
        return {"changed": [], "regions_before": 0, "regions_after": 0, "literal": None, "necks": None}
    regions_before = checks_current.regions(before, layers, with_islands=True)     # the input first, then the result
    regions_after = checks_current.regions(after, layers, with_islands=True)
    compared = regress.compare_regions(regions_before, regions_after)
    tolerance = compared["area_tolerance_mm2"]
    supply = after.supply_nets
    planes = {(net, layer) for layer in layers for net in after.board.supply_planes(layer, supply)}
    beside = _beside_the_zones(state, layers, planes)
    # N-023o: the zones without fill on the input. The SECOND FILL of a net - the result without the run's vias of
    # other nets on or beside its zones (the necks, N-023c) and without the run's copper of other nets on or beside
    # the outline of its zones that have no fill on the input. It is made here only for a net with such a zone and
    # such copper at it; that fill is then the zone's "before", and the zone is judged like every other.
    empties = _without_a_before(state, layers)
    second: Dict[str, set] = {}
    for (net, _layer), there in beside.items():
        second.setdefault(net, set()).update(str(via.uuid) for via in there["vias"])
    for (net, _layer), empty in empties.items():
        second.setdefault(net, set()).update(str(item.uuid)
                                             for item in empty["vias"] + empty["tracks"] + empty["new_zones"])
    state.second_fill = {net: sorted(uuids) for net, uuids in sorted(second.items()) if uuids}
    at_them = {key: empty for key, empty in sorted(empties.items())
               if empty["vias"] or empty["tracks"] or empty["new_zones"]}
    for (net, layer), empty in at_them.items():
        refilled = state.fills_without(net)
        empty["second_fill"] = {str(zone.uuid): refilled.get((str(zone.uuid), layer)) for zone in empty["zones"]}
    if at_them:
        beside = _beside_the_zones(state, layers, planes, at_them)
    state.empties = empties                          # N-025b: HR-PWR-01 (b) compares their necks with the same fill
    findings, reported = [], []
    lands: Dict[str, dict] = {}                      # N-023q: lands alone that are no piece of their zone
    literal = {"vias": 0, "tracks": 0, "by_region": {}, "area_changed": [], "would_refuse": False,
               "what": "the rule as written before the owner's decision of 2026-12-01 (N-023e): vias and tracks of "
                       "other nets laid by this run on or beside the fill of the input's regions, and regions whose "
                       "filled area changed by more than 0.01 mm2 - reported, no effect on the verdict"}
    # (1), (2): pieces, islands, pads and vias
    for entry in compared["changed"]:
        key = (entry["net"], entry["layer"])
        kind = "plane" if key in planes else "region"
        entry["kind"] = kind
        was, now = entry["pieces"]
        if now is not None and (entry.get("lands_alone") or [0, 0])[1]:
            # N-023q: a piece that is nothing but the land of a via or pad of the net is no piece of the zone -
            # unless copper of it was fill of the zone before (then the zone's own copper was split off)
            back = _lands_that_were_fill(state, entry["net"], entry["layer"], beside.get(key))
            if back:
                now += back
                entry["pieces"] = [was, now]
                entry["lands_alone_that_were_fill_before"] = back
            lands[f"{kind} {entry['region']}"] = {"pieces": entry["lands_alone"][1] - back,
                                                  "mm2": entry["lands_alone_mm2"][1],
                                                  "of_them_copper_the_zone_had": back}
        empty = empties.get(key)
        reasons, several = [], []
        if now is None:
            reasons.append("gone")
        elif was is None:
            if now > 1:
                reasons.append(f"new, in {now} pieces")
        elif empty is not None:
            # N-023o: a zone without fill on the input has no "before" there; it comes up as ONE piece, like a
            # new zone. (The zones of the net that had a fill on the input keep their count.)
            entry["no_fill_on_the_input"] = True
            entry["compared_with"] = ("KiCad's fill of the result without the run's copper of other nets"
                                      if empty.get("second_fill") else
                                      "nothing: no copper of other nets of this run on or beside its outline")
            for zone in empty["zones"]:
                count = _pieces_now(after, [zone], entry["layer"])
                if count > 1:
                    reasons.append(f"no fill on the input and {count} pieces on the result: a zone without a "
                                   f"'before' comes up as one piece (N-023o)")
                    several.append(zone)
            theirs = {str(zone.uuid) for zone in empty["zones"]}
            rest = _pieces_now(after, [zone for zone in after.board.copper_zones if zone.net == entry["net"]
                                       and entry["layer"] in zone.layers and str(zone.uuid) not in theirs],
                               entry["layer"])
            if rest > was:
                reasons.append(f"pieces {was} -> {rest} (the zones that had a fill on the input)")
            if empty.get("second_fill"):
                # point (2) against the second fill: the pads and vias it holds are in the fill of the result
                pads, vias = _lost_from_the_second_fill(state, entry["net"], entry["layer"], empty)
                entry["pads_lost"] = sorted(set(entry["pads_lost"]) | set(pads))
                entry["vias_lost"] = sorted(set(entry["vias_lost"]) | set(vias))
        elif now > was:
            reasons.append(f"pieces {was} -> {now}")
        islands = entry.get("islands")
        if islands and islands[0] is not None and islands[1] > islands[0]:
            reasons.append(f"islands (pieces without a pad or via of the net) {islands[0]} -> {islands[1]}")
        if entry["pads_lost"]:
            reasons.append(f"{len(entry['pads_lost'])} pad(s) no longer in the fill: " + ", ".join(entry["pads_lost"][:4]))
        if entry["vias_lost"]:
            reasons.append(f"{len(entry['vias_lost'])} via(s) no longer in the fill")
        area_was, area_now = entry["area_mm2"]
        if area_was is not None and area_now is not None and abs(area_now - area_was) > tolerance + 1e-9:
            reported.append(f"{kind} {entry['region']}: area {area_was:.2f} -> {area_now:.2f} mm2 "
                            f"({area_now - area_was:+.2f})")
            if kind == "region":
                literal["area_changed"].append({"region": entry["region"], "before_mm2": area_was, "after_mm2": area_now,
                                                "own_net_routed_in_this_run": entry["net"] in state.nets})
        entry["blocking"] = bool(reasons)
        # `declared_regions` names zones the run created: they have nothing in the input to be compared with
        entry["declared"] = bool(was is None and regress._declared(entry, entry["region"], state.declared))
        if reasons:
            blamed = _culprits(after, entry["net"], entry["layer"], beside.get(key) or {}, entry)
            if several and not blamed:
                # a zone without fill on the input that came up in several pieces with no copper of another net at
                # it: the run's own copper of the net tied the smaller pieces on - that is what is to take off
                blamed = _ties_of_the_smaller_pieces(state, entry["net"], entry["layer"], several)
            findings.append(_f(f"{kind} {entry['region']}: " + "; ".join(reasons),
                               nets=[item.net for item in blamed], uuids=[item.uuid for item in blamed]))
    # (4): a track of another net in a fill; and the numbers of the rule as it was written before
    for (net, layer), there in sorted(beside.items()):
        label = f"{there['kind']} {net} @ {layer}"
        if there["tracks_in"]:
            items = [f"track of {track.net} at {_middle(track)}" for track in there["tracks_in"]]
            findings.append(_f(f"{label}: {len(items)} track(s) of other nets laid in its fill ({'; '.join(items[:3])}"
                               + (f"; {len(items) - 3} more" if len(items) > 3 else "") + ")",
                               nets=[track.net for track in there["tracks_in"]],
                               uuids=[track.uuid for track in there["tracks_in"]]))
        if there["kind"] == "region" and there["fill_on_the_input"] and (there["vias"] or there["tracks"]):
            literal["by_region"][f"{net} @ {layer}"] = {"vias": len(there["vias"]), "tracks": len(there["tracks"])}
            literal["vias"] += len(there["vias"])
            literal["tracks"] += len(there["tracks"])
    literal["would_refuse"] = bool(literal["vias"] or literal["tracks"]
                                   or any(not entry["own_net_routed_in_this_run"] for entry in literal["area_changed"]))
    # (3): KiCad's own errors on the run's copper on or beside a zone
    if state.report is not None and state.errors_added:
        where: Dict[str, str] = {}
        nets_of: Dict[str, str] = {}
        for (net, layer), there in beside.items():
            for item in there["vias"] + there["tracks"]:
                where.setdefault(str(item.uuid), f"{there['kind']} {net} @ {layer}")
                nets_of[str(item.uuid)] = item.net
        for finding in kicad_findings_on(state.report, set(where), state.errors_added) if where else []:
            label = where[finding["uuids"][0]]
            findings.append(_f(f"{label}: KiCad reports {finding['type']} at ({finding['x']}, {finding['y']}) on copper "
                               f"of this run in the zone ({finding['items'][0] if finding['items'] else ''})",
                               uuids=finding["uuids"], nets=[nets_of[uuid] for uuid in finding["uuids"]]))
    # (6): no cut - a via takes its antipad out of a zone and nothing more (N-023f), planes and regions
    cuts = _zone_cuts(state, beside, findings)
    # (5): the necks of the regions
    necks = _region_necks(state, layers, planes, beside, findings)
    compared["planes"] = sorted(f"{net} @ {layer}" for net, layer in planes)
    compared["literal"] = literal
    compared["necks"] = necks
    compared["cuts"] = cuts
    # N-023q: the lands of a zone's own vias and pads in the hole of another zone - reported, no piece
    cuts["lands_alone"] = lands
    # N-023s: the bars of relief spokes between pads of a zone's own net on the result - reported, no piece, no island
    cuts["spokes_alone"] = {
        f"{'plane' if (entry['net'], entry['layer']) in planes else 'region'} {entry['key']}":
            {"pieces": entry["spokes_alone"], "mm2": entry["spokes_alone_mm2"], "at": entry["spokes_alone_at"]}
        for entry in regions_after if entry.get("spokes_alone")}
    # N-023o: the zones without fill on the input, and what they were compared with
    cuts["without_fill_on_the_input"] = [
        {"zone": f"{'plane' if key in planes else 'region'} {key[0]} @ {key[1]}",
         "pieces_on_the_result": [_pieces_now(after, [zone], key[1]) for zone in empty["zones"]],
         "copper_of_other_nets_of_this_run_at_its_outline": {"vias": len(empty["vias"]), "tracks": len(empty["tracks"]),
                                                             "zones": len(empty["new_zones"])},
         "filled_again_without_it": bool(empty.get("second_fill"))}
        for key, empty in sorted(empties.items())]
    compared["vias_of_other_nets"] = {f"{there['kind']} {net} @ {layer}": len(there["vias"])
                                      for (net, layer), there in sorted(beside.items()) if there["vias"]}
    passing = sum(len(there["vias"]) for there in beside.values() if there["kind"] == "region")
    shown = ("; reported, not blocking: " + "; ".join(reported[:SHOWN])
             + (f"; {len(reported) - SHOWN} more" if len(reported) > SHOWN else "")) if reported else ""
    regions_count = compared["regions_after"] - len(planes)
    if findings:
        state.fail(rule, findings, "finding(s) on the supply regions and planes of the inner layers")
        state.status[rule]["detail"] += shown
    else:
        said = (f"{max(regions_count, 0)} supply region(s) and {len(planes)} plane(s) on the inner layers: no more "
                f"pieces and no new island, the pads and vias they held, no track of another net in a fill")
        if cuts["zones_compared"]:
            said += ", nothing cut off beyond the antipads of new vias"
        if passing:
            said += f"; {passing} new via(s) of other nets pass through region(s) (N-023)"
        if lands:
            said += (f"; {sum(entry['pieces'] for entry in lands.values())} land(s) of a zone's own vias or pads in "
                     f"the hole of another zone are no piece of it (N-023q)")
        if cuts["spokes_alone"]:
            said += (f"; {sum(entry['pieces'] for entry in cuts['spokes_alone'].values())} bar(s) of relief spokes "
                     f"between pads of a zone's own net are no piece of it (N-023s)")
        if necks["below_width"]:
            said += (f"; {necks['below_width']} neck(s) of regions below the width of their current, none made by a "
                     f"via of another net of this run ({necks['as_narrow_in_the_input']} as narrow in the input)")
        elif necks["nets_judged"]:
            said += "; no neck of a region below the width of its current"
        state.passed(rule, said + shown)
    return compared


# --------------------------------------------------------------------------------------------- new copper: SI
def rule_si_01(state: _State) -> None:
    rule = "HR-SI-01"
    after = state.after
    if not after.plane_layers:
        state.not_applicable(rule, "the board has no ground plane layer")
        return
    # N-023g: a plane layer of the judge inputs that is no plane in the result (ground over less than 80 % of the
    # fillable outline on KiCad's fill of the result) is no reference any more - the rule is judged without it
    planes = state.ground_planes()
    never = list(planes.get("never_a_plane") or ())
    # D-194 (a2): a layer an engine's plan committed to that is no plane on the fill of the INPUT either breaks
    # nothing - it stays the reference the plan named for the layers beside it, and the verdict says what it is
    kept = set(planes["kept"]) | set(never)
    # ACCEPTANCE_NOTES N-001b (as corrected 2026-12-02 18:42): WHETHER the rule applies is decided by the board's set,
    # above. Where it applies, a ground plane the RESULT has in one piece is a reference as well as a kept layer of the
    # board's set - the union only ever ADDS a reference (never for an engine's own call: its union is its list)
    added = [layer for layer in planes.get("union") or () if layer not in planes["plane_layers"]]
    kept |= set(added)
    added_said = ""
    if added:
        said = planes.get("result_planes") or {}
        added_said = ("; ALSO A REFERENCE (N-001b: a ground plane the result has in one piece, not in the board's set): "
                      + "; ".join(f"{layer}: one piece of ground over "
                                  f"{100 * float((said.get(layer) or {}).get('largest_piece_share', 0.0)):.1f} % of the "
                                  f"fillable outline" for layer in added))
    lost_said = ""

    def share(layer: str) -> str:
        entry = planes["measured"][layer]
        return (f"{layer}: ground over {100 * entry['result']:.1f} % of the fillable outline"
                + (f", {100 * entry['input']:.1f} % in the input" if entry["input"] is not None else ""))
    if planes["lost"]:
        lost_said = (f"; NO GROUND PLANE ANY MORE in the result (N-023g, {100 * planes['minimum']:.0f} % asked): "
                     + "; ".join(share(layer) for layer in planes["lost"]))
    if never:
        lost_said += (f"; NEVER A PLANE (N-028: a layer the engine's plan committed to that has no "
                      f"{100 * planes['minimum']:.0f} % of ground on the fill of the input either - nothing the run "
                      f"could lose, taken as the reference the plan named): " + "; ".join(share(layer) for layer in never))
    fast = set(after.fast_nets)
    if not fast:
        state.not_applicable(rule, "no fast net in the judge inputs" + lost_said)
        return
    unreferenced = {layer for layer in after.layers if not any(other in kept for other in after.neighbours(layer))}
    by_loss = {layer for layer in unreferenced if after.has_plane_neighbour(layer)}     # had a plane beside it
    limit = float(limits.hard_param(rule, "fast_net_mm_on_unreferenced_layer_max"))
    laid: Dict[Tuple[str, str], float] = {}
    for track in state.tracks:
        if track.net in fast and track.layer in unreferenced:
            laid[(track.net, track.layer)] = laid.get((track.net, track.layer), 0.0) + track.length
    findings = []
    for (net, layer), length in sorted(laid.items()):
        if round(length, 2) <= limit:
            continue
        said = f"{net} {length:.2f} mm on {layer}"
        # a layer that lost its reference in this run: what is to take off is the copper that took the ground of
        # the plane beside it, not the fast net (which lies where the judge inputs have a reference)
        takers = [item for other in after.neighbours(layer) if other in planes["lost"]
                  for item in state.ground_takers(other)] if layer in by_loss else []
        if layer in by_loss:
            said += " (the plane beside it is no ground plane in the result)"
        if takers:
            findings.append(_f(said + f" - named: the {len(takers)} track(s) / via(s) / zone(s) of other nets of this run "
                                      f"that take the ground of the plane",
                               nets=[item.net for item in takers], uuids=[item.uuid for item in takers]))
        else:
            findings.append(_f(said, net=net, uuids=[track.uuid for track in state.tracks_by_net.get(net, [])
                                                     if track.layer == layer]))
    old: Dict[Tuple[str, str], float] = {}
    for net in fast:
        for track in after.tracks_of(net):
            if track.layer in unreferenced and str(track.uuid) not in state.track_ids:
                old[(net, track.layer)] = old.get((net, track.layer), 0.0) + track.length
    for (net, layer), length in sorted(old.items()):
        if round(length, 2) > limit:
            state.inherit(rule, f"{net} {length:.2f} mm on {layer}: track of the input")
    state.settle(rule, findings, "fast net(s) laid on a layer without a plane beside it "
                                 f"({', '.join(sorted(unreferenced, key=after.layers.index)) or 'none'})",
                 f"no new track of a fast net on a layer without a plane beside it "
                 f"({', '.join(sorted(unreferenced, key=after.layers.index)) or 'the board has none'})" + lost_said + added_said)
    if findings and (lost_said or added_said):
        state.status[rule]["detail"] += lost_said + added_said


def rule_si_02(state: _State) -> None:
    rule = "HR-SI-02"
    from . import checks_si
    after = state.after
    if not after.has_ground_zone:
        state.not_applicable(rule, "the board has no ground zone")
        return
    nets = sorted(net for net in after.fast_nets if state.tracks_by_net.get(net))
    if not nets:
        state.not_applicable(rule, "no new track of a fast net")
        return
    findings = []
    for net in nets:
        whole = checks_si.e1_measure(after, net)
        if whole["missing"] <= whole["allowance"] + 1e-9:
            continue
        new = checks_si.e1_measure(after, net, state.tracks_by_net[net])
        said = (f"{net}: {whole['missing']:.2f} mm without reference where {whole['allowance']:.2f} mm are allowed, "
                f"{new['missing']:.2f} mm of it on new track")
        if new["missing"] <= EPS_MM:
            state.inherit(rule, said)
            continue
        if state.before is not None and state.before.tracks_of(net):
            was = checks_si.e1_measure(state.before, net)
            if was["missing"] > was["allowance"] + 1e-9 and was["missing"] >= whole["missing"] - 0.01:
                state.inherit(rule, said + f"; the input had {was['missing']:.2f} mm: not worse")
                continue
        findings.append(_f(said, net=net, uuids=[track.uuid for track in state.tracks_by_net[net]]))
    state.settle(rule, findings, "fast net(s) with new track and too little reference copper under them",
                 f"{len(nets)} fast net(s) with new track: reference copper within the allowance")


def rule_si_03(state: _State) -> None:
    rule = "HR-SI-03"
    from . import checks_si
    after = state.after
    if not checks_si.has_inner_signal_layer(after):
        state.not_applicable(rule, "the board has no inner signal layer")
        return
    pairs = checks_si.coupled_layer_pairs(after)
    coupled = {layer for pair in pairs for layer in pair}
    ground = after.ground_nets
    movers = sorted(net for net, tracks in state.tracks_by_net.items()
                    if net and net not in ground and any(track.layer in coupled for track in tracks))
    if not pairs or not movers:
        state.not_applicable(rule, "no new track on two neighbouring signal layers" if pairs else
                             "no two neighbouring signal layers without a plane between them")
        return
    limit = float(limits.hard_param(rule, "max_parallel_mm"))
    layer_tracks = {layer: checks_si._LayerTracks(after, layer) for layer in sorted(coupled)}
    signal = set(after.signal_nets)
    new_part: Dict[tuple, float] = {}                # (signal net, other net, layer of the signal net, other layer)
    for net in movers:
        runs = checks_si.parallel_runs(after, net, layer_tracks, pairs, tracks=state.tracks_by_net[net])
        for (other, own_layer, other_layer), length in runs.items():
            if net in signal:
                key = (net, other, own_layer, other_layer)
            elif other in signal:
                key = (other, net, other_layer, own_layer)
            else:
                continue                              # neither of the two is a signal
            new_part[key] = new_part.get(key, 0.0) + length
    whole: Dict[str, dict] = {}
    before_runs: Dict[str, dict] = {}
    before_tracks = None
    findings, seen = [], set()
    for (net, other, own_layer, other_layer), fresh in sorted(new_part.items()):
        if fresh <= EPS_MM:
            continue
        if net not in whole:
            whole[net] = checks_si.parallel_runs(after, net, layer_tracks, pairs)
        length = whole[net].get((other, own_layer, other_layer), 0.0)
        if length <= limit + 1e-9:
            continue
        pair = (frozenset((net, other)), frozenset((own_layer, other_layer)))
        if pair in seen:
            continue
        seen.add(pair)
        said = (f"{net} beside {other} for {length:.2f} mm on {own_layer} / {other_layer} "
                f"({fresh:.2f} mm of it new track)")
        if state.before is not None and state.before.tracks_of(net) and state.before.tracks_of(other):
            if before_tracks is None:
                before_tracks = {layer: checks_si._LayerTracks(state.before, layer) for layer in sorted(coupled)}
            if net not in before_runs:
                before_runs[net] = checks_si.parallel_runs(state.before, net, before_tracks, pairs)
            was = before_runs[net].get((other, own_layer, other_layer), 0.0)
            if was > limit + 1e-9 and was >= length - 0.01:
                state.inherit(rule, said + f"; the input had {was:.2f} mm: not worse")
                continue
        fresh_tracks = [track for name, layer in ((net, own_layer), (other, other_layer))
                        for track in state.tracks_by_net.get(name, []) if track.layer == layer]
        findings.append(_f(said, nets=[name for name in (net, other) if name in state.tracks_by_net],
                           uuids=[track.uuid for track in fresh_tracks]))
    state.settle(rule, findings, f"parallel run(s) over {limit:g} mm on neighbouring signal layers with new track",
                 f"{len(movers)} net(s) with new track on neighbouring signal layers: no parallel run over "
                 f"{limit:g} mm that new track has a part in")


def rule_si_04(state: _State) -> None:
    rule = "HR-SI-04"
    from . import checks_misc
    after = state.after
    ground = after.ground_nets
    carrying = checks_misc.signal_layers(after)
    pours = [(zone, layer) for zone in state.zones if zone.net in ground for layer in zone.layers if layer in carrying]
    if not pours:
        state.not_applicable(rule, "no new or changed ground pour on a signal layer")
        return
    clearance_min = float(limits.hard_param(rule, "pour_clearance_min_mm"))
    area_min = float(limits.hard_param(rule, "island_area_min_mm2"))
    ground_vias = [via for via in after.board.vias if via.net in ground]
    ground_pads = [pad for fp in after.board.footprints if not fp.dnp for pad in fp.pads if pad.net in ground]
    findings = []
    for zone, layer in pours:
        label = f"{zone.name or zone.net + ' pour'} on {layer}"
        clearance, pieces, _reached, islands, small = checks_misc.pour_findings(after, zone, layer, ground_vias,
                                                                               ground_pads)
        if clearance < clearance_min - 1e-9:
            findings.append(_f(f"{label}: clearance {clearance:g} mm, at least {clearance_min:g} mm",
                               net=zone.net, uuid=zone.uuid))
        if small:
            findings.append(_f(f"{label}: {len(small)} island(s) below {area_min:g} mm2 left in the fill "
                               f"(the smallest {min(piece.area for piece in small):.3f} mm2)",
                               net=zone.net, uuid=zone.uuid))
        large = [piece for piece in islands if piece.area >= area_min]
        if large:
            findings.append(_f(f"{label}: {len(large)} island(s) of {area_min:g} mm2 or more that no ground via or "
                               f"pad touches (stitched or removed: neither)", net=zone.net, uuid=zone.uuid))
    state.settle(rule, findings, "finding(s) on ground pours this run made or changed",
                 f"{len(pours)} new or changed ground pour(s) on signal layers: clearance {clearance_min:g} mm or "
                 f"more, no island left")


def rule_si_06(state: _State) -> None:
    rule = "HR-SI-06"
    from . import checks_place
    after = state.after
    crystals = [entry for entry in after.classes.get("crystals") or []
                if after.footprint(entry.get("ref")) is not None and not after.footprint(entry.get("ref")).dnp]
    if not crystals:
        state.not_applicable(rule, "no crystal in the judge inputs")
        return
    findings = []
    for crystal in crystals:
        fp = after.footprint(crystal["ref"])
        nets = [net for net in crystal.get("nets") or [] if net]
        layers, under, vias = checks_place.crystal_foreign(after, fp, nets)
        for track, inside in under:
            said = f"{track.net} {inside:.2f} mm under {fp.ref} on {track.layer}"
            if str(track.uuid) in state.track_ids:
                findings.append(_f(said, net=track.net, uuid=track.uuid))
            else:
                state.inherit(rule, said + ": track of the input")
        for via in vias:
            said = f"via of {via.net} under {fp.ref} at {_at(via.x, via.y)}"
            if str(via.uuid) in state.via_ids:
                findings.append(_f(said, net=via.net, uuid=via.uuid))
            else:
                state.inherit(rule, said + ": via of the input")
    state.settle(rule, findings, "new track(s) or via(s) of another net under a crystal",
                 f"{len(crystals)} crystal(s): no new copper of another net under them")


# --------------------------------------------------------------------------------------------- new copper: power
def _neck_key(net: str, neck: dict) -> tuple:
    """One neck of the fill of the result. HR-SI-08 (5) and HR-PWR-01 (b) read it from the same measurement
    (checks_current.measured_necks on the graph of the net): the same key is the same neck."""
    return net, neck["layer"], neck["kind"], tuple(neck["where"]), str(neck.get("zone"))


SECOND_FILL = ("when KiCad fills the result without the run's copper of other nets at the zone (no fill there on the "
               "input, N-023o)")
PLACED_FILL = ("when KiCad fills the placed board without the run's copper (the pad came with a part this run placed: "
               "no such place on the input, N-025e)")
PLACED_NO_COPPER = ("no copper of the zone at this place when KiCad fills the placed board without the run's copper "
                    "(the pad came with a part this run placed, N-025e)")
PLACED_AND_ALONE = ("the pad came with a part this run placed (no such place on the input, N-025e), and no copper of "
                    "other nets of this run lies on or beside the outline of the zone")


def _placed_pads(state: _State, net: str) -> Dict[str, object]:
    """{layer: the copper of the pads of `net` on the parts this run moved}. A neck at such a pad has no place on the
    input: the pad stood elsewhere, and the fill of the input at this place is the bare pour."""
    from shapely.ops import unary_union
    shapes: Dict[str, list] = {}
    if not state.moved:
        return {}
    for footprint in state.after.board.footprints:
        if footprint.ref not in state.moved:
            continue
        for pad in footprint.pads:
            if pad.net != net:
                continue
            for layer in pad.copper_layers:
                shapes.setdefault(layer, []).append(pad.polygon(layer))
    return {layer: unary_union(found) for layer, found in shapes.items()}


def _necks_against_their_place(state: _State, net: str, necks: List[dict]) -> List[dict]:
    """ACCEPTANCE_NOTES N-025b: the necks of the fills of INPUT zones of `net` that are below the width of their
    current (entries of checks_current.measured_necks(..., locate=True)), each compared with the copper AT THE SAME
    PLACE on the reference fill - the comparison of HR-SI-08 (5): the same two groups of pads, vias and track ends,
    measured with one ruler (NECK_RULER_MM) on the fill of the result and on the reference; narrower by more than
    the tolerance (NECK_TOLERANCE_MM) is narrower. One number for the whole net - its smallest neck on the input -
    let a neck pass that the run squeezed from wide to too narrow while a thermal relief elsewhere was narrower as a
    share, and let every neck pass where the fill of the input joined nothing yet.

    The reference is the fill of the INPUT. Where the input has no copper of the zone at that place - a zone without
    fill on the input (N-023o), or a piece of fill that the input does not have - it is KiCad's fill of the result
    WITHOUT the run's copper of other nets on or beside the zone's outline on that layer: the second fill HR-SI-08
    made for the zone, or one made here (one more fill per net, and only when such copper lies there: without any,
    nothing of the run can have squeezed the zone, and the neck is the designer's own).

    A PAD OF A PART THE RUN MOVED has no place on the input either (ACCEPTANCE_NOTES N-025e, D-196; a place row,
    `pcbx all`): the pad stood elsewhere, and at this place the input's fill is the bare pour - against it every
    thermal relief of a placed pad was "narrower now", with no copper to name, and no result of a place row with
    copper could pass (BUILDER-C on esc_rev1.place, 2026-12-02: 32 findings; the designer's own placement refused the
    same way). For a neck one of whose two groups holds such a pad the reference is KiCad's fill of the PLACED board
    without the run's copper - its tracks, its vias, the zones it created: the board the placement left
    (_State.the_board_the_placement_left, one fill per judgement, and only when copper of other nets of this run
    lies on or beside the zone's outline on that layer). Narrower than there, the neck was squeezed by copper of
    this run, which is named as on a route row; else it is the zone's own way of joining a pad at the place the run
    chose - too few spokes are KiCad's starved_thermal (HR-OUT-03), and E10 judges the connection in check.json.

    -> one entry per neck: {"neck", "now": mm, "was": mm on the reference or None, "on": what it was compared with
                            (text), "narrower": bool}"""
    from . import checks_current
    after, before = state.after, state.before
    tolerance = float(limits.hard_param("HR-SI-08", "neck_tolerance_mm", default=NECK_TOLERANCE_MM))
    ruler = NECK_RULER_MM
    input_zone = {zone_key(zone): zone for zone in before.board.copper_zones}
    result_zone = {str(zone.uuid): zone for zone in after.board.copper_zones}
    out, without_a_place, at_placed_pads = [], [], []
    placed = _placed_pads(state, net)
    # K-022: the widths of all necks at once (checks_current.necks_on: the same numbers as neck by neck, each erosion
    # of a piece made once), and the fill of an input zone on a layer built once
    input_fills: dict = {}
    rows = []
    for neck in necks:
        layer = neck["layer"]
        zone = result_zone.get(str(neck.get("zone")))
        old = input_zone.get(zone_key(zone)) if zone is not None else None
        fill = _input_fill(input_fills, old, layer) if old is not None else None
        # N-025e: a pad of a part this run moved, on either side of the neck - the input has no such place
        came = placed.get(layer)
        came = came is not None and (neck["_side"].intersects(came) or neck["_rest"].intersects(came))
        rows.append((neck, zone, fill, came))
    nows = checks_current.necks_on([(neck, neck["_piece"]) for neck, _zone, _fill, _came in rows], ruler=ruler)
    wases = checks_current.necks_on([(neck, fill if fill is not None and not fill.is_empty and not came else None)
                                     for neck, _zone, fill, came in rows], ruler=ruler)
    second = []
    for (neck, zone, fill, came), now, was in zip(rows, nows, wases):
        layer = neck["layer"]
        now = neck["width_mm"] if now is None else now
        entry = {"neck": neck, "zone": zone, "now": now, "was": was, "on": "on the input", "narrower": False,
                 "reference": None if came else fill}
        out.append(entry)
        if came:
            at_placed_pads.append(entry)
            continue
        if was is not None:
            entry["narrower"] = now < was - tolerance
            continue
        # no copper of the zone at this place on the input
        empty = state.empties.get((net, layer))
        if empty is not None and zone is not None and str(zone.uuid) in {str(other.uuid) for other in empty["zones"]}:
            if empty.get("second_fill"):
                entry["reference"] = empty["second_fill"].get(str(zone.uuid))
                second.append(entry)
            else:
                entry["on"] = ("no fill on the input, and no copper of other nets of this run on or beside the "
                               "outline of the zone (N-023o)")
        else:
            without_a_place.append(entry)
    for entry, was in zip(second, checks_current.necks_on([(entry["neck"], entry["reference"]) for entry in second], ruler=ruler)):
        entry["was"] = was
        entry["on"] = SECOND_FILL
        entry["narrower"] = was is not None and entry["now"] < was - tolerance
    left = []
    for entry in at_placed_pads:
        zone, neck = entry["zone"], entry["neck"]
        layer = neck["layer"]
        entry["on"] = PLACED_AND_ALONE
        if zone is None:
            continue
        clearance = (float(zone.clearance) if zone.clearance is not None
                     else float(before.rules.for_net(net, layer).clearance))
        reach = zone.outline.buffer(clearance)
        if not (any(via.net != net and layer in via.layers and reach.intersects(via.shape) for via in state.vias)
                or any(track.net != net and track.layer == layer and reach.intersects(track.shape) for track in state.tracks)
                or any(other.net != net and layer in other.layers and reach.intersects(other.outline) for other in state.zones)):
            continue                                  # nothing of the run can have squeezed the zone on this layer
        entry["reference"] = state.the_board_the_placement_left().get((str(zone.uuid), layer))
        left.append(entry)
    for entry, was in zip(left, checks_current.necks_on([(entry["neck"], entry["reference"]) for entry in left], ruler=ruler)):
        entry["was"] = was
        entry["on"] = PLACED_FILL if was is not None else PLACED_NO_COPPER
        entry["narrower"] = was is not None and entry["now"] < was - tolerance
    if without_a_place:
        # the second fill of this rule: the result without the run's copper of other nets on or beside the outline
        # of these zones on these layers (as _without_a_before names it for the zones of HR-SI-08)
        taken = set()
        for entry in without_a_place:
            zone, layer = entry["zone"], entry["neck"]["layer"]
            if zone is None:
                continue
            clearance = (float(zone.clearance) if zone.clearance is not None
                         else float(before.rules.for_net(net, layer).clearance))
            reach = zone.outline.buffer(clearance)
            taken |= {str(via.uuid) for via in state.vias
                      if via.net != net and layer in via.layers and reach.intersects(via.shape)}
            taken |= {str(track.uuid) for track in state.tracks
                      if track.net != net and track.layer == layer and reach.intersects(track.shape)}
            taken |= {str(other.uuid) for other in state.zones
                      if other.net != net and layer in other.layers and reach.intersects(other.outline)}
        fills = None
        if taken:
            if net not in state._necks_refilled:
                if state.without_vias is None:
                    raise CheckerError("HR-PWR-01 needs KiCad's fill of the result without the run's copper of other "
                                       "nets (ACCEPTANCE_NOTES N-025b: a neck at a place without fill on the input): "
                                       "judge through pcbx.checker.gate.gate(), or give judge() `without_vias`")
                state._necks_refilled[net] = dict(state.without_vias(sorted(taken)))
                state.refills += 1
            fills = state._necks_refilled[net]
        refilled = []
        for entry in without_a_place:
            zone, neck = entry["zone"], entry["neck"]
            if fills is None or zone is None:
                entry["on"] = ("no fill at this place on the input, and no copper of other nets of this run on or "
                               "beside the outline of the zone")
                continue
            entry["reference"] = fills.get((str(zone.uuid), neck["layer"]))
            refilled.append(entry)
        for entry, was in zip(refilled, checks_current.necks_on([(entry["neck"], entry["reference"]) for entry in refilled],
                                                               ruler=ruler)):
            entry["was"] = was
            entry["on"] = SECOND_FILL
            entry["narrower"] = was is not None and entry["now"] < was - tolerance
    pinched: dict = {}
    for entry in out:
        # WHERE a neck inside the fill is narrowest, found with the width of the ruler: E10 searches the width in 7
        # halvings of the width the current needs - 0.66 mm steps where 35 A ask for 84 mm - and where that search
        # ends at 0 the place could not be told (the neck was then placed at the pads of its side).
        neck = entry["neck"]
        if entry["narrower"] and not neck["kind"].startswith("fill at"):
            place = checks_current.pinch(neck["_piece"], neck["_side"], neck["_rest"], entry["now"], kept=pinched)
            if place is not None:
                neck["at"] = place
    return out


def _named(distance: float, item) -> tuple:
    """(mm, text, item) for a track, via or zone of this run that a finding blames."""
    if hasattr(item, "drill"):
        return distance, f"via of {item.net} at {_at(item.x, item.y)}", item
    if hasattr(item, "outline"):
        return distance, f"zone of {item.net} ({item.name or 'no name'})", item
    return distance, f"track of {item.net} at {_middle(item)}", item


ACROSS_HAIR_MM = 0.005           # the way of the input is asked at its width less this (half the tolerance of the
#                                  comparison): still there on the reference, gone on the result
ACROSS_SLACK_MM = 0.05           # added to the clearance by which the run's copper is grown: KiCad's fill follows a
#                                  round antipad with chords and never keeps less than the clearance
ACROSS_JOIN_MM = 0.001           # two parts of the room border each other when they share this much of an edge


def _across_the_way(state: _State, net: str, entry: dict, clearance: float) -> list:
    """ACCEPTANCE_NOTES N-025d: the run's copper of OTHER nets that lies across the way a neck inside a fill had on
    its reference fill - [(mm from the neck's side, text, item)], the nearest first; [] for the copper that reaches a
    side (a length on rings: its squeezers are local, _squeezers), where the reference is not known, and where
    nothing of the run lies across that way.

    The corridor: the reference fill thinned by half the width the way had (a hair less, so that it is still a
    way) - the parts of it that both sides of the neck reach are the room where the centre line of such a way can
    run. The fill of the result, thinned alike, has less of that room: what is left of it, and what is gone. Every
    track, via and zone of another net this run laid takes its own copper, grown by the clearance the fill keeps
    from it and by half that width, out of the room. Through the room that is gone a way leads back from the one
    side to the other; it costs the copper whose grown shapes it has to pass, and room that is gone without any
    (the island behind a fence, the sliver KiCad drops between two antipads) costs nothing. Named is the copper
    on the way back that costs the LEAST - what has to go for the pour to have its way again, however far from the
    narrowest place of the result it stands (BUILDER-A's h743_fc case: a pour parted 3 to 7 mm from the pad, the
    widest way left is a sliver beside the pad whose copper is the same on both boards). A via in the middle of
    room the side still reaches is not on that way - the way goes round it -, nor is copper behind a fence, nor a
    second fence where one is enough (ESC, the ground pour on the back: of the 52 tracks and vias that stand round
    a neck of 0.5 mm the few on one side are named). A way back that passes no copper of the run at all: nothing
    of the run lies across the way, [] ."""
    import heapq
    from shapely.ops import polygonize, unary_union
    from shapely.strtree import STRtree
    from . import copper
    neck, reference = entry["neck"], entry.get("reference")
    if reference is None or neck["kind"].startswith("fill at") or entry.get("was") is None:
        return []
    layer = neck["layer"]
    width = float(entry["was"]) - ACROSS_HAIR_MM
    if width <= float(entry["now"]):
        return []
    mine, rest, piece = neck["_side"], neck["_rest"], neck["_piece"]
    half = width / 2.0
    at_mine, at_rest = mine.buffer(half + 0.05), rest.buffer(half + 0.05)
    there = [part for part in copper._polygons(reference) if part.intersects(piece)]
    if not there:
        return []
    room = [part for part in copper._polygons(unary_union(there).buffer(-half))
            if part.intersects(at_mine) and part.intersects(at_rest)]
    if not room:
        return []
    room = unary_union(room)                         # where the centre line of a way that wide ran on the reference
    left = piece.buffer(-half)                       # ... and where it can run on the result
    cells = [part for part in copper._polygons(room.intersection(left)) if part.area > 0.0]
    lost = room.difference(left)
    if lost.is_empty or lost.area <= 0.0:
        return []
    # the run's copper of other nets in the room that is gone
    rules = state.after.rules
    keeps: Dict[str, float] = {}
    c0, d0, c1, d1 = lost.bounds
    reach = clearance + half + ACROSS_SLACK_MM + 1.0
    taken_by: List[tuple] = []
    for item in list(state.tracks) + list(state.vias) + list(state.zones):
        if item.net == net:
            continue
        if hasattr(item, "drill"):
            if layer not in item.layers:
                continue
            shape = item.shape
        elif hasattr(item, "outline"):
            if layer not in item.layers:
                continue
            shape = item.fill(layer)
            if shape is None or shape.is_empty:
                continue
        else:
            if item.layer != layer:
                continue
            shape = item.shape
        x0, y0, x1, y1 = shape.bounds
        if x1 + reach < c0 or x0 - reach > c1 or y1 + reach < d0 or y0 - reach > d1:
            continue
        if item.net not in keeps:                    # what the fill keeps from copper of that net
            try:
                keeps[item.net] = max(clearance, float(rules.clearance(net, item.net)))
            except Exception:                        # noqa: BLE001 - a net the rules do not know: the zone's own
                keeps[item.net] = clearance
        taken = shape.buffer(keeps[item.net] + half + ACROSS_SLACK_MM).intersection(lost)
        if not taken.is_empty and taken.area > 0.0:
            taken_by.append((item, taken))
    if not taken_by:
        return []
    # the room that is gone, cut along the outlines of what the copper takes: every face knows whose copper it is
    lines = unary_union([lost.boundary] + [taken.boundary for _item, taken in taken_by])
    spots = [(face, face.representative_point()) for face in polygonize(lines) if face.area > 0.0]
    faces = [(face, spot) for face, spot in spots if lost.contains(spot)]
    if not faces:
        return []
    takes = STRtree([taken for _item, taken in taken_by])
    owners = [sorted(int(hit) for hit in takes.query(spot, predicate="intersects")) for _face, spot in faces]
    parts = cells + [face for face, _spot in faces]   # the nodes: room that is left, then the faces of room that is gone
    price = [0] * len(cells) + [len(found) for found in owners]
    tree = STRtree(parts)
    least = 3.0 * ACROSS_JOIN_MM * ACROSS_JOIN_MM
    links: List[set] = [set() for _part in parts]
    for number, part in enumerate(parts):
        grown = part.buffer(ACROSS_JOIN_MM)
        for other in tree.query(grown, predicate="intersects"):
            other = int(other)
            if other > number and grown.intersection(parts[other]).area > least:
                links[number].add(other)
                links[other].add(number)
    starts = [number for number, part in enumerate(parts) if part.intersects(at_mine)]
    ends = {number for number, part in enumerate(parts) if part.intersects(at_rest)}
    if not starts or not ends:
        return []
    cost = {number: price[number] for number in starts}
    came_from: Dict[int, Optional[int]] = {number: None for number in starts}
    queue = [(price[number], number) for number in starts]
    heapq.heapify(queue)
    last = None
    while queue:
        paid, number = heapq.heappop(queue)
        if paid > cost.get(number, paid):
            continue
        if number in ends:
            last = number
            break
        for other in sorted(links[number]):
            reached = paid + price[other]
            if reached < cost.get(other, reached + 1):
                cost[other] = reached
                came_from[other] = number
                heapq.heappush(queue, (reached, other))
    if last is None or cost[last] == 0:
        return []                                    # no way back at all, or one that passes no copper of this run
    on_the_way: set = set()
    number = last
    while number is not None:
        if number >= len(cells):
            on_the_way.update(owners[number - len(cells)])
        number = came_from[number]
    named: Dict[str, tuple] = {}
    for index in sorted(on_the_way):
        item, taken = taken_by[index]
        distance = float(taken.distance(mine)) if hasattr(item, "outline") else float(item.shape.distance(mine))
        named.setdefault(str(item.uuid), _named(distance, item))
    return sorted(named.values(), key=lambda triple: (triple[0], triple[1]))


def _squeezers(state: _State, net: str, neck: dict, reach: float) -> list:
    """ACCEPTANCE_NOTES N-025: the copper of OTHER nets this run laid that lies at a neck of a zone fill of `net` -
    [(mm from the neck, text, item)], the nearest first. On the neck's layer, within `reach` of its place: the pads,
    vias and track ends a "fill at ..." reaches (their copper), the narrowest place of a "neck in the fill"."""
    from shapely.geometry import Point
    layer = neck["layer"]
    place = neck["_side"] if neck["kind"].startswith("fill at") and neck.get("_side") is not None \
        else Point(neck.get("at") or neck["where"])
    found = []
    for track in state.tracks:
        if track.net != net and track.layer == layer:
            distance = float(track.shape.distance(place))
            if distance <= reach:
                found.append((distance, f"track of {track.net} at {_middle(track)}", track))
    for via in state.vias:
        if via.net != net and layer in via.layers:
            distance = float(via.shape.distance(place))
            if distance <= reach:
                found.append((distance, f"via of {via.net} at {_at(via.x, via.y)}", via))
    for zone in state.zones:
        if zone.net != net and layer in zone.layers:
            fill = zone.fill(layer)
            if fill is not None and not fill.is_empty and float(fill.distance(place)) <= reach:
                found.append((float(fill.distance(place)), f"zone of {zone.net} ({zone.name or 'no name'})", zone))
    return sorted(found, key=lambda entry: (entry[0], entry[1]))


def _with_spokes(neck: dict) -> str:
    """ACCEPTANCE_NOTES N-011c: said of a neck whose width counts manual spokes of the pad with the pour's own."""
    count = int(neck.get("manual_spokes") or 0)
    return f" with {count} manual spoke(s) of the pad (N-011c)" if count else ""


def rule_pwr_01(state: _State) -> None:
    rule = "HR-PWR-01"
    from . import checks_current
    after = state.after
    # ACCEPTANCE_NOTES N-001b: the width a current needs is read with the plane beside the conductor taken from the
    # UNION - the board's set and the ground planes the RESULT has in one piece (measured by the judge on KiCad's fill
    # of the result, never on the run's word). `wide` is the result read that way: state.after itself where the result
    # has no plane beyond the board's set, and in an engine's own call of the gate. Only the widths are asked of it;
    # where a neck lies and what squeezed it is geometry of the result and of the input, as before.
    wide = after.with_the_union() if hasattr(after, "with_the_union") else after
    union_said = ""
    if wide is not after:
        union_said = ("; the plane beside a conductor is taken from the union of the board's set and the ground "
                      "plane(s) the result has in one piece (N-001b): " + ", ".join(after.planes_only_of_the_result))
    with_current = sorted(after.nets_with_current())
    laid = [net for net in with_current if net in state.nets]
    # ACCEPTANCE_NOTES N-025: point (b) - the neck of a zone of the input that is narrower now than its current
    # needs - is asked for EVERY net with a current that has zone fill on the input, whether or not the net has new
    # copper: the copper of OTHER nets squeezes a pour. (Without copper of this run nothing was squeezed by it.)
    # N-025b: "narrower now" is asked of each neck at its own place (_necks_against_their_place), and a neck of a
    # supply region that HR-SI-08 (5) has named or found as narrow on the input is not judged again.
    squeezable: List[str] = []
    if state.before is not None and (state.tracks or state.vias or state.zones):
        filled_before = {zone.net for zone in state.before.board.copper_zones if zone.is_filled}
        squeezable = [net for net in with_current if net not in state.nets and net in filled_before]
    if not laid and not squeezable:
        state.not_applicable(rule, "no new copper on a net with a current in the judge inputs, and no copper of this "
                                   "run beside a zone fill of such a net")
        return
    calc = checks_current.reference_calc()
    findings = []
    pieces = groups = necks = left = spokes = 0
    result_zone = {str(zone.uuid): zone for zone in after.board.copper_zones}
    for net in sorted(set(laid) | set(squeezable)):
        graph = checks_current.copper_graph(wide, net)
        # (a) the track pieces the run laid - but not a manual spoke (N-011c): a track piece from a pad onto the fill
        #     its own spokes reach is part of that pad's connection to the pour and is judged with it under (b)
        for number, edge in enumerate(graph.edges):
            if edge["track"] is None or str(edge["uuid"]) not in state.track_ids:
                continue
            verdict = checks_current.piece_verdict(wide, graph, number)
            if verdict is None:
                spokes += 1 if number in graph.manual_spokes() else 0       # N-011c: judged under (b), with its pad
                continue
            pieces += 1
            if verdict["ratio"] < 1.0 - 1e-6:
                findings.append(_f(f"{net} on {verdict['layer']} at {_at(*verdict['where'])}: "
                                   f"{verdict['width_mm']:.3f} mm for {verdict['amps']:g} A ({verdict['why']}), needs "
                                   f"{verdict['required_mm']:.3f} mm", net=net, uuid=edge["uuid"], kind="track"))
        # (b) the necks of zone fills: of zones the run laid; and of the input's zones where the copper is narrower
        #     now than it was AT THE SAME PLACE (N-025b) - neck by neck, the comparison of HR-SI-08 (5)
        # K-022: ONE measurement of the net's necks, with the places (it was two: zone_necks, then the same again
        # with `locate`) - the entries carry the same numbers, and HR-SI-08 (5) has measured the same graph already
        # where the union adds no plane
        narrow = [neck for neck in checks_current.located_necks(wide, graph)
                  if not neck.get("at_least") and neck["ratio"] < 1.0 - 1e-6] if graph.pieces else []
        of_the_input = []
        for neck in narrow:
            necks += 1
            said = (f"{net} {neck['kind']} on {neck['layer']} at {_at(*neck['where'])}: {neck['width_mm']:.3f} mm"
                    f"{_with_spokes(neck)} for {neck['amps']:g} A, needs {neck['required_mm']:.3f} mm")
            if neck.get("zone") in state.zone_ids:
                findings.append(_f(said + " (zone of this run)", net=net, uuid=neck.get("zone"), kind="neck"))
            elif state.before is None:
                state.inherit(rule, said + ": zone of the input")
            elif state.region_necks.get(_neck_key(net, neck)) in ("named", "as narrow in the input"):
                left += 1                             # one defect, one rule: HR-SI-08 (5) has judged this neck
            else:
                of_the_input.append(neck)
        for entry in _necks_against_their_place(state, net, of_the_input) if of_the_input else []:
            neck, now, was = entry["neck"], entry["now"], entry["was"]
            said = (f"{net} {neck['kind']} on {neck['layer']} at {_at(*(neck.get('at') or neck['where']))}: "
                    f"{now:.3f} mm{_with_spokes(neck)} for {neck['amps']:g} A, needs {neck['required_mm']:.3f} mm")
            ring = neck["kind"].startswith("fill at")
            if was is None:
                had = None
            elif ring:
                had = f"the copper that reaches the same pads was {was:.3f} mm {entry['on']}"
            elif was >= neck["_below"] - 1e-6:
                had = f"the widest way between the same pads was at least {was:.3f} mm {entry['on']}"
            else:
                had = f"the widest way between the same pads was {was:.3f} mm {entry['on']}"
            if not entry["narrower"]:
                state.inherit(rule, said + f"; {entry['on'] if had is None else had}: zone of the input")
                continue
            # N-025 / N-025d: what is named is the copper of OTHER nets this run laid that squeezed the fill - that
            # is what has to go -, never the zone's own net: it is the victim and stands in `squeezed`.
            # WHERE that copper lies. The copper that reaches a side is measured on rings up to RING_REACH round
            # it: copper of another net farther away than that plus the clearance shortens none of them. A way
            # inside the fill is closed by the copper that lies ACROSS the way it had on the reference fill,
            # wherever that is (_across_the_way); only when that names nothing, the copper round the narrowest
            # place of the result - within the width the way had (at most the width its current needs: 35 A ask
            # for 154.7 mm, and "within the needed width" lay every track and via of the layer) plus the clearance.
            zone = result_zone.get(str(neck.get("zone")))
            clearance = float(zone.clearance or 0.0) if zone is not None else 0.0
            if ring:
                reach = RING_REACH + 0.1 + clearance
                squeezed_by = _squeezers(state, net, neck, reach)
                nobody = f"no copper of another net of this run lies within {reach:.2f} mm of them on {neck['layer']}"
            else:
                squeezed_by = _across_the_way(state, net, entry, clearance)
                reach = min(float(neck["required_mm"]), float(was)) + clearance
                if not squeezed_by:
                    squeezed_by = _squeezers(state, net, neck, reach)
                nobody = (f"no copper of another net of this run lies across that way, nor within {reach:.2f} mm of "
                          f"its narrowest place on {neck['layer']}")
            if squeezed_by:
                named = ", ".join(text for _distance, text, _item in squeezed_by[:4]) + (
                    f" and {len(squeezed_by) - 4} more" if len(squeezed_by) > 4 else "")
                blamed = f"squeezed by {named}"
            else:
                blamed = nobody
            findings.append(_f(said + f" (zone of the input, {had}: narrower now; {blamed})",
                               nets=[item.net for _distance, _text, item in squeezed_by],
                               uuids=[item.uuid for _distance, _text, item in squeezed_by], squeezed=[net],
                               kind="neck"))
        # (c) the layer changes with a via of this run
        if state.vias_by_net.get(net):
            judged, _idle = graph.judged_via_groups()
            for group in judged:
                vias = [graph.vias[number] for number in group["vias"]]
                fresh = sum(1 for via in vias if str(via.uuid) in state.via_ids)
                if not fresh:
                    continue
                groups += 1
                drill = min(via.drill for via in vias)
                needed = int(calc.via_count(group["amps"], drill, checks_current.PLATING_UM, checks_current.DT_K))
                if len(vias) >= needed:
                    continue
                x = sum(via.x for via in vias) / len(vias)
                y = sum(via.y for via in vias) / len(vias)
                said = (f"{net} at {_at(x, y)}: {len(vias)} via(s) of {drill:g} mm drill for {group['amps']:g} A "
                        f"({group['why']}), {needed} needed")
                if fresh == len(vias):
                    findings.append(_f(said, net=net, uuids=[via.uuid for via in vias], kind="vias", numbers={
                        "at": [round(float(x), 4), round(float(y), 4)], "vias": len(vias), "drill": float(drill),
                        "amps": float(group["amps"]), "needs": needed, "why": str(group["why"])}))
                else:
                    state.inherit(rule, said + f": a layer change of the input, {fresh} via(s) added by this run")
    state.settle(rule, findings, "conductor(s) too small for their current (E10 / E11 on new copper, and the necks of "
                                 "zone fills this run made narrower)" + union_said,
                 f"{len(laid)} net(s) with a current and new copper: {pieces} new track piece(s), {groups} layer "
                 f"change(s) with a new via, wide enough and enough vias for their current; {len(squeezable)} more "
                 f"net(s) with a current and zone fill on the input: no neck of a fill made narrower than its "
                 f"current needs (N-025)"
                 + (f"; {left} neck(s) of supply regions judged by HR-SI-08 (5) alone (N-025b)" if left else "")
                 + (f"; {spokes} manual spoke(s) of this run judged with the spokes the pour gives their pads (N-011c)"
                    if spokes else "") + union_said)


def rule_pwr_02(state: _State) -> None:
    rule = "HR-PWR-02"
    after = state.after
    shunts = [entry for entry in after.classes.get("shunts") or []
              if entry.get("ref") and after.footprint(entry["ref"]) is not None]
    if not shunts:
        state.not_applicable(rule, "no shunt in the judge inputs")
        return
    touched = []
    for shunt in shunts:
        nets = {net for net in shunt.get("sense_nets") or [] if net}
        nets |= {pad.net for pad in after.footprint(shunt["ref"]).pads if pad.net}
        if nets & set(state.tracks_by_net):
            touched.append((shunt["ref"], nets))
    if not touched:
        state.not_applicable(rule, "no new track on the nets of a shunt")
        return
    # All three clauses are judged as written on new copper: the taps in the shunt's pads, the two sense tracks
    # as a pair (the shorter one within 0.5 mm of the other on 80 % of its length), away from the power copper.
    # Where the copper leaves no way, the sense net stays open and is logged - it is never laid against the rule
    # (the coordinator's ruling of 09:17; the same line as N-017 for HR-PWR-01).
    findings = []
    for ref, nets in touched:
        had = any(state.had_copper(net) for net in nets)
        for item in (state.entry("E9") or {}).get("items", []):
            if item.get("shunt") != ref or item.get("pass") or item.get("value") is None:
                continue                              # passes, or not completely routed: an open net, not a break
            was = state.item("E9", item["item"], "before") if had else None
            said = f"{item['item']}: {item['value']} ({item.get('note', '')[:90]})"
            if was is not None and was.get("value") is not None and not was.get("pass"):
                if item["value"] >= was["value"] - 1e-9:               # taps, share and distance: larger is better
                    state.inherit(rule, said + f"; the input had {was['value']}: not worse")
                    continue
            findings.append(_f(said, nets=sorted(nets & set(state.tracks_by_net)),
                               uuids=[track.uuid for name in sorted(nets) for track in state.tracks_by_net.get(name, [])]))
    state.settle(rule, findings, "Kelvin finding(s) on shunts with new sense track",
                 f"{len(touched)} shunt(s) with new track: taps in the pads, the sense tracks as a pair and away "
                 f"from the power copper")


def rule_pwr_04(state: _State) -> None:
    rule = "HR-PWR-04"
    after = state.after
    if not after.has_ground_zone:
        state.not_applicable(rule, "the board has no ground zone")
        return
    entry = state.entry("E18") or {}
    judged = [item for item in entry.get("items", []) if item.get("item") in state.tracks_by_net]
    if not judged:
        state.passed(rule, "no new track crosses a split between two ground islands")
        return
    findings = []
    for item in judged:
        if item.get("pass") or item.get("value") is None:
            continue
        net = item["item"]
        said = f"{net}: crosses a ground split {item['value']} mm from the tie ({item.get('note', '')[:90]})"
        was = state.item("E18", net, "before") if state.had_copper(net) else None
        if (was is not None and was.get("value") is not None and not was.get("pass")
                and was["value"] >= item["value"] - 0.01 and was.get("crossings", 0) >= item.get("crossings", 0)):
            state.inherit(rule, said + f"; the input had {was['value']} mm: not worse")
            continue
        findings.append(_f(said, net=net, uuids=[track.uuid for track in state.tracks_by_net.get(net, [])]))
    state.settle(rule, findings, "net(s) with new track that cross a ground split far from the tie point",
                 f"{len(judged)} net(s) with new track cross a ground split: all near the tie point")


# --------------------------------------------------------------------------------------------- new copper: making
def rule_mfg_01(state: _State) -> None:
    rule = "HR-MFG-01"
    if not state.vias:
        state.not_applicable(rule, "no new via")
        return
    diameter = float(state.profile.get("via_diameter_mm", limits.hard_param(rule, "via_diameter_min_mm")))
    drill = float(state.profile.get("via_drill_mm", limits.hard_param(rule, "via_drill_min_mm")))
    findings = [_f(f"{via.net} at {_at(via.x, via.y)}: {via.size:g} / {via.drill:g} mm", net=via.net, uuid=via.uuid)
                for via in state.vias if via.size < diameter - 1e-9 or via.drill < drill - 1e-9]
    state.settle(rule, findings, f"new via(s) below {diameter:g} / {drill:g} mm (profile {state.profile_name})",
                 f"{len(state.vias)} new via(s), none below {diameter:g} / {drill:g} mm (profile {state.profile_name})")


def rule_mfg_02(state: _State) -> None:
    rule = "HR-MFG-02"
    from . import checks_misc
    if not state.tracks:
        state.not_applicable(rule, "no new track")
        return
    after = state.after
    minimum = float(state.profile.get("track_mm", limits.hard_param(rule, "min_track_mm")))
    run_max = float(limits.hard_param(rule, "neck_run_max_mm"))
    findings = [_f(f"{track.net} on {track.layer} at {_middle(track)}: {track.width:g} mm wide, the minimum is "
                   f"{minimum:g} mm", net=track.net, uuid=track.uuid)
                for track in state.tracks if track.net and track.width < minimum - 1e-9]
    for run in checks_misc.narrow_runs(after, with_tracks=True):
        fresh = [track for track in run["tracks"] if str(track.uuid) in state.track_ids]
        if run["length_mm"] < run_max:
            continue
        said = (f"{run['net']} on {run['layer']} near {_at(*run['at'])}: {run['length_mm']:.2f} mm of "
                f"{run['width_mm']:g} mm track in one run")
        if fresh:
            findings.append(_f(said + f" ({sum(track.length for track in fresh):.2f} mm of it new)", net=run["net"],
                               uuids=[track.uuid for track in fresh]))
        else:
            state.inherit(rule, said + ": track of the input")
    state.settle(rule, findings, f"new track(s) below the minimum or in a narrow run of {run_max:g} mm or more",
                 f"{len(state.tracks)} new track(s): none below {minimum:g} mm, no narrow run of {run_max:g} mm or "
                 f"more with new track in it")


def rule_mfg_03(state: _State) -> None:
    """HR-MFG-03 by the profile's `via_in_pad` (checks_misc.via_in_pad_of; another word was refused with the
    profile): true - every via in a pad is allowed; false - a new via with its hole on an SMD pad is a finding;
    "tabs" (ACCEPTANCE_NOTES N-029, D-413) - such a via is no finding when it is of the pad's own net and the pad is
    a tab on its own pour (checks_misc.tab_pad on the fill of the RESULT, with the profile's `tab_min_side_mm` or
    3.0 mm): every other one is a finding as under false, and says what its pad lacks."""
    rule = "HR-MFG-03"
    from . import checks_misc
    if not state.vias:
        state.not_applicable(rule, "no new via")
        return
    allowed = checks_misc.via_in_pad_of(state.profile)
    if allowed is True:
        state.passed(rule, f"the profile {state.profile_name} allows vias in pads")
        return
    tabs = allowed == "tabs"
    board, min_side = state.after.board, checks_misc.tab_min_side_of(state.profile)
    the_tabs = {id(pad) for pad in checks_misc.tab_pads(board, min_side)} if tabs else set()
    fills: Dict[str, dict] = {}

    def lacks(pad, via) -> str:
        """What keeps `pad` from being a tab for `via`: the three conditions of N-029 in their order."""
        if pad.net != via.net:
            return f"the pad is of {pad.net}" if pad.net else "the pad has no net"
        side = min(pad.w, pad.h)
        if side < min_side - 1e-9:
            return f"the pad's smaller side is {side:g} mm, a tab has {min_side:g} mm or more"
        if pad.net not in fills:
            fills[pad.net] = checks_misc.net_fill(board, pad.net)
        share = math.floor(checks_misc.pad_in_fill(pad, fills[pad.net]) * 100.0 + 1e-6) / 100.0     # never rounded up
        return (f"{share:.2f} of the pad lies in zone fill of its own net, a tab has "
                f"{checks_misc.TAB_IN_FILL:g} or more")

    findings, in_tabs = [], 0
    for entry in checks_misc.vias_in_pads(state.after, with_vias=True):
        via = entry["via"]
        said = f"{entry['net']} at {_at(*entry['at'])} in pad {entry['pad']}"
        if str(via.uuid) not in state.via_ids:
            state.inherit(rule, said + ": via of the input")
            continue
        if tabs:
            # every SMD pad the hole lies on must be a tab of the via's own net
            no_tab = [pad for pad in entry["pads"] if not (pad.net == via.net and id(pad) in the_tabs)]
            if not no_tab:
                in_tabs += 1
                continue
            if no_tab[0].name != entry["pad"]:
                said += f" and in pad {no_tab[0].name}"
            said += f" - {lacks(no_tab[0], via)}"
        findings.append(_f(said, net=entry["net"], uuid=via.uuid))
    if not tabs:
        state.settle(rule, findings, f"new via(s) with the hole on an SMD pad (profile {state.profile_name}: "
                                     f"via_in_pad false)",
                     f"{len(state.vias)} new via(s), none with its hole on an SMD pad")
        return
    refused = (f"new via(s) with the hole on an SMD pad that is no tab on its own pour (profile "
               f"{state.profile_name}: via_in_pad tabs" + (f"; {in_tabs} more in a tab" if in_tabs else "") + ")")
    passed = f"{len(state.vias)} new via(s), none with its hole on an SMD pad"      # the words of `false` where no tab
    if in_tabs:                                                                    # holds a via
        passed = (f"{len(state.vias)} new via(s): {in_tabs} in a tab on its own pour (profile {state.profile_name}: "
                  f"via_in_pad tabs), none other with its hole on an SMD pad")
    state.settle(rule, findings, refused, passed)


def rule_mfg_04(state: _State) -> None:
    rule = "HR-MFG-04"
    after = state.after
    if not after.has_classes:
        state.not_applicable(rule, "no net classes in the judge inputs: signal nets cannot be told from supply nets")
        return
    signal_tracks = [track for track in state.tracks if track.net and after.is_signal(track.net)]
    quiet_vias = [via for via in state.vias if via.net and not after.is_signal(via.net)]
    if not signal_tracks and not quiet_vias:
        state.not_applicable(rule, "no new signal track and no new via of a supply, ground or switch-node net")
        return
    pads_by_net: Dict[str, list] = {}
    for fp in after.board.footprints:
        if fp.dnp:
            continue
        for pad in fp.pads:
            if pad.net:
                pads_by_net.setdefault(pad.net, []).append(pad)
    from shapely.geometry import Point
    missing: Dict[str, str] = {}
    ends = 0
    for track in signal_tracks:
        for end in (track.start, track.end):
            for via in after.vias_of(track.net):
                if track.layer in via.layers and math.hypot(end[0] - via.x, end[1] - via.y) <= via.size / 2.0 + 1e-6:
                    ends += 1
                    if not teardrops_on(via):
                        missing[f"via {_at(via.x, via.y)}"] = _f(f"via of {track.net} at {_at(via.x, via.y)}",
                                                                 net=track.net, uuid=track.uuid)
                    break
            else:
                spot = Point(end)
                for pad in pads_by_net.get(track.net, []):
                    if track.layer in pad.copper_layers and pad.polygon().covers(spot):
                        ends += 1
                        if not teardrops_on(pad):
                            missing[f"pad {pad.name}"] = _f(f"pad {pad.name} ({track.net})", net=track.net,
                                                            uuid=track.uuid)
                        break
    findings = sorted(missing.values())
    surplus = [_f(f"via of {via.net} at {_at(via.x, via.y)} has teardrops (supply, ground and switch nodes get none)",
                  net=via.net, uuid=via.uuid) for via in quiet_vias if teardrops_on(via)]
    state.settle(rule, findings + surplus,
                 "pad(s) / via(s) at the ends of new signal tracks without their teardrop flag, or new supply "
                 "vias with one",
                 f"{ends} end(s) of new signal tracks on pads and vias: teardrop flags set; {len(quiet_vias)} new "
                 f"via(s) of supply, ground and switch-node nets without")


# --------------------------------------------------------------------------------------------- moved parts
def rule_si_05(state: _State) -> None:
    rule = "HR-SI-05"
    if not state.moved:
        state.not_applicable(rule, "no part placed or moved")
        return
    limit = float(limits.hard_param(rule, "sensitive_to_noisy_min_mm"))
    entry = state.entry("E6") or {}
    judged = [item for item in entry.get("items", []) if item.get("sensitive") in state.moved]
    findings = []
    for item in entry.get("items", []):
        if item.get("value") is None or item["value"] >= limit - 1e-9:
            continue
        said = f"{item['item']}: {item['value']} mm"
        if item.get("sensitive") in state.moved:
            findings.append(_f(said, parts=[item["sensitive"]]))
        else:
            state.inherit(rule, said + ": the part was not moved")
    if not judged:
        state.not_applicable(rule, "no sensitive part among the parts placed or moved")
        return
    state.settle(rule, findings, f"sensitive part(s) placed nearer than {limit:g} mm to switching, USB or video "
                                 f"copper",
                 f"{len({item['sensitive'] for item in judged})} sensitive part(s) placed or moved: {limit:g} mm or "
                 f"more to every switching node, USB and video copper")


def rule_pwr_03(state: _State) -> None:
    rule = "HR-PWR-03"
    if not state.moved:
        state.not_applicable(rule, "no part placed or moved")
        return
    entry = state.entry("E17") or {}
    judged = [item for item in entry.get("items", [])
              if item.get("item") in state.moved or item.get("fet") in state.moved]
    if not judged:
        state.not_applicable(rule, "no gate-source resistor, snubber or FET among the parts placed or moved")
        return
    findings = [_f(f"{item['item']} ({item.get('kind')}): {item['value']} mm to {item.get('fet')}, at most "
                   f"{item['limit']:g} mm",
                   parts=[ref for ref in (item["item"], item.get("fet")) if ref in state.moved])
                for item in judged if not item.get("pass")]
    for item in entry.get("items", []):
        if not item.get("pass") and item not in judged:
            state.inherit(rule, f"{item['item']} ({item.get('kind')}): {item['value']} mm: not moved")
    state.settle(rule, findings, "gate-source resistor(s) / snubber(s) placed away from their FET",
                 f"{len(judged)} gate-source resistor(s) / snubber(s) placed or moved: at their FET")


# --------------------------------------------------------------------------------------------- the judgement
# the rules that need the board models, in the order they are judged (HR-OUT-02 / -03 and KiCad's own findings on
# new copper - HR-SI-07, HR-MFG-05 - are decided from KiCad's numbers before these)
RULE_FUNCTIONS = (("HR-SI-08", rule_si_08), ("HR-SI-01", rule_si_01), ("HR-SI-02", rule_si_02),
                  ("HR-SI-03", rule_si_03), ("HR-SI-04", rule_si_04), ("HR-SI-06", rule_si_06),
                  ("HR-PWR-01", rule_pwr_01), ("HR-PWR-02", rule_pwr_02), ("HR-PWR-04", rule_pwr_04),
                  ("HR-MFG-01", rule_mfg_01), ("HR-MFG-02", rule_mfg_02), ("HR-MFG-03", rule_mfg_03),
                  ("HR-MFG-04", rule_mfg_04), ("HR-SI-05", rule_si_05), ("HR-PWR-03", rule_pwr_03))


PLANES_OF_THE_RUN = ("handed in by the caller as the layers its layer plan committed to - they carry and free "
                     "nothing (N-028, D-194)")
PLANES_OF_THE_BOARD = "measured on the judged board itself (no judge input planes.json, nothing handed in)"


def judge(after, before=None, new_items=None, moved_parts=(), profile=None, declared_regions=(), after_checks=None,
          before_checks=None, report: Optional[dict] = None, without_vias=None) -> dict:
    """The gate's verdict from two judged boards, without a call into KiCad.

    after, before   pcbx.checker.context.Context of the result and of the input (each with its `drc` result and
                    its filled board). `before` None: only the rules that need no comparison are decided.
    new_items       {"tracks": [uuid], "vias": [uuid], "zones": [uuid]} the caller names; what a comparison of the
                    two boards finds is added
    moved_parts     references the caller names; footprints with another pose than in the input are added
    report          KiCad's DRC report of the result (dict); default: read from after.drc["report"]
    without_vias    callable([uuid]) -> {(zone uuid, layer): fill}: KiCad's fill of the result WITHOUT those
                    vias (tracks and zones that are named are taken off as well). Asked at most once per supply
                    NET, and only for a net with a neck of a region below the width of its current, narrower than
                    in the input, where vias of other nets of this run lie in the zone (HR-SI-08, ACCEPTANCE_NOTES
                    N-023c), or with a zone that has no fill on the input where the run laid copper of other nets
                    on or beside its outline (N-023o); and once more per net by HR-PWR-01 (b) for a neck below its
                    width at a place without fill on the input that HR-SI-08 made no second fill for (N-025b).
                    gate() gives it; without it such a board is NOT JUDGED.
    """
    named = {key: [str(uuid) for uuid in (new_items or {}).get(key) or []] for key in ("tracks", "vias", "zones")}
    moved = {str(ref) for ref in moved_parts or ()}
    found = None
    numbers_only = isinstance(after, _Numbers) or isinstance(before, _Numbers)
    if before is not None and not numbers_only:
        found = changes(before.board, after.board)
        for key in named:
            named[key] = sorted(set(named[key]) | set(found[key]))
        moved |= set(found["moved_parts"])
    state = _State(after, before, named, moved, profile, declared_regions, after_checks, before_checks)
    if report is None and (after.drc or {}).get("report"):
        try:
            report = drc.load_report(after.drc)
        except (OSError, ValueError):
            report = None
    state.report = report
    state.without_vias = without_vias
    opens = rule_out_02(state)
    errors = rule_out_03(state)
    regions = None
    rule_kicad_on_new_copper(state, report)
    nothing_laid = not (state.tracks or state.vias or state.zones)
    not_judged: List[dict] = list(state.undecided)
    if numbers_only:
        nothing_laid = not (state.track_ids or state.via_ids or state.zone_ids)
        for rule in COVERS:
            state.not_applicable(rule, "not judged: only KiCad's numbers were given, no board")
    else:
        for rule, rule_function in RULE_FUNCTIONS:
            try:
                found_regions = rule_function(state)
                if rule == "HR-SI-08":
                    regions = found_regions
            except Exception as error:                # noqa: BLE001 - a rule the judge cannot decide is said so
                # A result is never passed because its judge failed: the rule is named as not judged and the
                # verdict is not ok. (It is not a break of the run either: check.json does not count it.)
                said = f"NOT JUDGED - the judge failed on this rule: {type(error).__name__}: {str(error)[:200]}"
                state.status[rule] = {"id": rule, "status": "not_applicable", "detail": said}
                not_judged.append({"rule": rule, "detail": said})
    hard_rules = []
    for rule in COVERS:
        entry = state.status.get(rule, {"id": rule, "status": "not_applicable", "detail": "not judged"})
        hard_rules.append({"id": rule, "status": entry["status"], "detail": entry["detail"][:900]})
    ground_planes = None
    if not numbers_only:
        try:
            ground_planes = state.ground_planes()
        except Exception as error:                    # noqa: BLE001 - a report, never a reason to lose the verdict
            ground_planes = {"error": f"{type(error).__name__}: {str(error)[:200]}"}

    def numbers(context):
        result = (context.drc or {}) if context is not None else {}
        return {key: result.get(key) for key in ("errors", "errors_by_type", "unconnected", "parity", "capped")}

    return {"ok": not state.breaks and not not_judged, "breaks": state.breaks, "not_judged": not_judged,
            "inherited": state.inherited[:KEPT], "inherited_total": len(state.inherited),
            "drc": {"before": numbers(before), "after": numbers(after), "errors_added": errors["added"],
                    "errors_undecided": errors.get("undecided", []),
                    "errors_not_compared": errors.get("not_compared", {}), "opens_by_net_changed": opens["by_net"],
                    "opens_counted_from": opens.get("from")},
            "new_open_nets": opens["new_open_nets"], "closed_nets": opens["closed_nets"],
            "regions_changed": [] if regions is None else regions["changed"],
            # HR-SI-08 (N-023): the necks of the regions as judged; the vias of other nets that pass through zones;
            # and - no effect on the verdict - what the rule as written before 2026-12-01 would have refused
            "region_necks": None if regions is None else regions.get("necks"),
            "vias_through_zones": {} if regions is None else regions.get("vias_of_other_nets", {}),
            "literal_rule": None if regions is None else regions.get("literal"),
            "refills_without_vias": state.refills,
            # N-023f (6): what every supply zone lost outside the antipads of the run's vias (a cut breaks HR-SI-08);
            # N-023g: the ground plane layers of the judge inputs as they are in the result (a layer that is no
            # plane any more is no reference for HR-SI-01), with point (6) measured on their ground - reported
            "zone_cuts": None if regions is None else regions.get("cuts"),
            "ground_planes": ground_planes,
            "changes": {"tracks": len(state.tracks), "vias": len(state.vias), "zones": len(state.zones),
                        "moved_parts": sorted(state.moved), "nothing_laid": nothing_laid,
                        "removed": None if found is None else found["removed"],
                        "found_by": "comparison of the two boards" if found is not None else "named by the caller"},
            "new_items": named,
            "profile": state.profile_name,
            "hard_rules": hard_rules, "covers": list(COVERS), "complete": True}


def refill_without(filled_board, via_uuids: Iterable[str], context_of=None, work_dir=None) -> dict:
    """KiCad's own fill of a board WITHOUT the named vias (ACCEPTANCE_NOTES N-023c: "the same zone filled without
    the run's vias of other nets"); a track or a zone that is named is taken off as well (N-023o: the result
    without the run's copper of other nets at a zone that has no fill on the input). `filled_board`: the copy of
    the result KiCad filled for the judgement - the uuids of the judged board model are its uuids. The copy
    without that copper is written to the scratch folder and filled by KiCad under the project of `context_of`
    (the input of the run).
    -> {"fills": {(zone uuid, layer): fill}, "removed": n, "drc": the drc.run() result (for cleanup)}"""
    import uuid as uuid_module
    from ..board import Board
    wanted = {str(uuid) for uuid in via_uuids}
    board = Board.load(filled_board)
    # vias - and, for the zones without fill on the input (N-023o), the run's tracks and new zones of other nets
    taken = [item for item in list(board.vias) + list(board.tracks) + list(board.zones) if str(item.uuid) in wanted]
    for item in taken:
        board.remove(item)
    owned = work_dir is None
    work = Path(work_dir) if work_dir is not None else drc.SCRATCH / f"without_vias_{uuid_module.uuid4().hex[:10]}"
    source = work / "board" / Path(filled_board).name
    source.parent.mkdir(parents=True, exist_ok=True)
    board.save(source, apply_moves=False)
    result = drc.run(source, parity=False, refill=True, work_dir=work / "drc", context_of=context_of)
    if owned:
        result["work_dir"], result["work_dir_owned"] = work, True        # cleanup() takes the whole folder
    filled = Board.load(result["filled_board"])
    fills = {(str(zone.uuid), layer): zone.fill(layer) for zone in filled.copper_zones for layer in zone.layers}
    return {"fills": fills, "removed": len(taken), "drc": result}


def gate(before_board, after_board, classes=None, currents=None, new_items=None, moved_parts=(), profile=None,
         declared_regions=(), before_drc: Optional[dict] = None, after_drc: Optional[dict] = None,
         before_checks=None, after_checks=None, work_dir=None, planes=None, after_context=None) -> dict:
    """Decide whether `after_board` may be published as the result of a run that started from `before_board`.

    new_items         {"tracks": [uuid], "vias": [uuid], "zones": [uuid]}: what pcbx laid in this run (the gate
                      adds what a comparison of the two boards finds)
    moved_parts       references of the footprints pcbx placed or moved (footprints with another pose are added)
    profile           the manufacturing profile in use: a name of knowledge/preferences.yaml, a mapping, or None
                      for the default profile (jlcpcb: vias 0.40 / 0.20 mm, track 0.10 mm, no via in a pad)
    declared_regions  the zones the run created (they are in new_items.zones anyway); a region the INPUT has is
                      never declared - its area may change only when its own net got new copper (D-127)
    before_drc, after_drc   results of pcbx.checker.drc.run() when the caller has them already (the result must
                      have been judged with context_of=before_board); otherwise both boards are filled and
                      checked here
    after_checks      the entries of the engineering checks of the result when the caller has them (check.json)
    planes            planes.json of the judge inputs (default: beside `classes`) - a path, its content, or a list of
                      layer names. AN ENGINE'S OWN CALL has no judge inputs (N-028, D-194) and hands in what its layer
                      plan COMMITTED to: {"plane_layers": [the layers of role gnd_plane and the reference of every
                      layer of role signal - not the reference of a mixed layer], "frees": False}. Each of these
                      layers that is a ground plane on KiCad's fill of the input has to be one on the result
                      (HR-SI-01, N-023g; one that is none on the input either is reported as never_a_plane and breaks
                      nothing), and none of them frees a layer under a crystal (HR-SI-06). The reference layer of
                      HR-SI-02 reads the list as it reads the judge's. The WIDTHS (the plane factor of IPC-2152 in
                      HR-PWR-01 / E10) count only on the layers the engine names beside it as "width_planes" - the
                      planes its rules.json sized its widths with; without that key no plane factor is given. A call
                      that hands in nothing and finds no planes.json is judged with the planes the judged board
                      itself measures, as before (verdict["ground_planes"]["source"] says which).
                      With the judge's set (not in an engine's own call) HR-PWR-01 and HR-SI-01 also count a ground
                      plane the RESULT has in one piece (N-001b; verdict["ground_planes"]["union"])
    after_context     the Context of the result when the caller has built it already
    """
    from .context import Context
    if before_board is None or after_board is None:
        if before_drc is None or after_drc is None:
            raise CheckerError("pcbx.checker.gate needs the two boards, or the DRC results of both")
        return judge(_Numbers(after_drc), _Numbers(before_drc), new_items, moved_parts, profile, declared_regions)
    owned: List[dict] = []
    try:
        # a result somebody handed in whose filled board is gone (a scratch folder cleaned up since) is made again
        if before_drc is not None and not Path(str(before_drc.get("filled_board"))).is_file():
            before_drc = None
        if after_drc is not None and not Path(str(after_drc.get("filled_board"))).is_file():
            after_drc = None
        if before_drc is None:
            before_drc = drc.run(before_board, work_dir=None if work_dir is None else Path(work_dir) / "before")
            owned.append(before_drc)
        if after_drc is None:
            after_drc = drc.run(after_board, work_dir=None if work_dir is None else Path(work_dir) / "after",
                                context_of=before_board)
            owned.append(after_drc)
        before = Context(board_path=before_board, filled_board=before_drc["filled_board"], drc=before_drc,
                         classes=classes, currents=currents, planes=planes)
        after = after_context
        if after is None:
            after = Context(board_path=after_board, filled_board=after_drc["filled_board"], drc=after_drc,
                            classes=classes, currents=currents, planes=planes, rules_from=before_board)

        fills_made: List[int] = []

        def without_vias(via_uuids) -> dict:
            fills_made.append(len(fills_made) + 1)                # one folder for each second fill (one per net)
            folder = "without_vias" if len(fills_made) == 1 else f"without_vias_{len(fills_made)}"
            result = refill_without(after_drc["filled_board"], via_uuids, context_of=before_board,
                                    work_dir=None if work_dir is None else Path(work_dir) / folder)
            owned.append(result["drc"])
            return result["fills"]

        return judge(after, before, new_items, moved_parts, profile, declared_regions, after_checks, before_checks,
                     without_vias=without_vias)
    finally:
        for result in owned:
            drc.cleanup(result)


# `pcbx.checker.gate(...)` must be the function although `pcbx.checker.gate` is this module: make it callable.
class _CallableModule(types.ModuleType):
    def __call__(self, *args, **kwargs):
        return gate(*args, **kwargs)


sys.modules[__name__].__class__ = _CallableModule
