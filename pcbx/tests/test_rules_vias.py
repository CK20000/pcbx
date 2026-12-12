"""
C-804 (switch V2-L728; v1's task B-326, its switch there L-728): the key `via.single` of rules.json - the ONE via that
carries a net's whole current - and who lays it in v2.

CARRIED OVER FROM v1: the classes Single, Switch and RulesJson are v1's test file of 2026-12-05 (its builder's; the
switch has its v2 name, and it is asked only where there is such a via). NEW IN v2 - where v1 let Router.parameters
and Router.vias_needed answer with the single via for every caller, v2 lays it NARROWER:
  * class TheSearchLaysIt: the single via is the search's alone - Router.single_via, read by Router.route_net and by
    pcbx.route.power.route_power_net - and only where a layer change of that conductor's current needs a group and one
    single via carries it; the fields reach as far as the larger via needs;
  * class EverybodyElseKeepsTheClassVia: Router.parameters and Router.vias_needed(net, amps) are the class via and its
    count with the key as without it (what a group that is built, the fan-out before the router and the confined
    route read); whoever COUNTS vias that are laid says their drill, and a count of 1 stands beside the single via
    alone - the engine's own reading before the judge (pcbx.route.power.small_for_the_judge) names a class via that
    stands alone as before; nobody but the two searches asks for the single via;
  * class TheRecord: the via is a record of the registry with its reason (`route.via_single`, pcbx.params.values); a
    net that keeps its count has none; an owner's via or width of the net takes it out.
No KiCad. The fixtures of the search are those of pcbx/tests/test_route_via_groups.py (two pads, a wall between them).
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx import classify, improve, layerplan, params, rules as rules_module
from pcbx.designrules import Rules
from pcbx.params import values
from pcbx.project import Project
from pcbx.route.core import Router, Transaction
from pcbx.route.power import Pours, route_power_net, small_for_the_judge
from pcbx.rules import currents as currents_module, ipc2152, vias
from pcbx.tests import test_route_via_groups as via_groups_fixture

ROOT = Path(classify.__file__).resolve().parents[1]         # the engine's folder (this file may be run from a copy beside it)
TMP = ROOT / "tmp" / "builder-c" / "tests" / f"vias_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "V2-L728"

_spec = importlib.util.spec_from_file_location("reference_calc", ROOT / "bench" / "reference_calc.py")
reference = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reference)


current_rules, pads_board = via_groups_fixture.current_rules, via_groups_fixture.pads_board


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)
    shutil.rmtree(via_groups_fixture.TMP, ignore_errors=True)     # (the boards of its `pads_board` are made in its folder)


def kept_less_the_switch() -> Path:
    """The improvements file in force LESS V2-L728 in `kept`, as a scratch file (pcbx.improve reads
    PCBX_IMPROVEMENTS_FILE): what else the tree keeps, and every override, stays. Since 2026-12-11 the tree KEEPS the
    switch, and a PCBX_TRY without it no longer turns it off (task C-759)."""
    import yaml
    in_force = improve._path()
    state = (yaml.safe_load(in_force.read_text(encoding="utf-8")) or {}) if in_force.is_file() else {}
    state["kept"] = [change for change in state.get("kept") or [] if str(change) != SWITCH]
    TMP.mkdir(parents=True, exist_ok=True)
    target = TMP / "kept_less_the_switch.yaml"
    target.write_text(yaml.safe_dump(state, sort_keys=False), encoding="utf-8")
    return target


class switch:
    """`with switch(True):` - V2-L728 on (or off) for a block WHATEVER THE TREE KEEPS: PCBX_TRY names it or nothing, and
    the kept list is the one in force less this switch (`kept_less_the_switch`); the environment as it was afterwards."""

    def __init__(self, on: bool):
        self.on = on

    def __enter__(self):
        self.patch = mock.patch.dict(os.environ, {improve.ENV_TRY: SWITCH if self.on else "",
                                                 improve.ENV_FILE: str(kept_less_the_switch())})
        self.patch.start()

    def __exit__(self, *_):
        self.patch.stop()


def nothing_on():
    """No switch kept and none tried for a block - whatever this process tries, and whatever the tree has kept by then
    (the search of these tests is v1's: no group of vias, no current behind a connection)."""
    TMP.mkdir(parents=True, exist_ok=True)
    nothing_kept = TMP / "improvements.yaml"
    nothing_kept.write_text("kept: []\n", encoding="utf-8")
    return mock.patch.dict(os.environ, {improve.ENV_TRY: "", improve.ENV_FILE: str(nothing_kept)})


class Single(unittest.TestCase):
    """The rule: ONE drill step above the class drill, where one via of that drill carries the current, with the
    class via's ring, and only where its land is no wider than the net's narrowest track."""

    def test_the_via_of_the_benchmark(self):
        one = vias.single(1.2, 0.4, 0.2, {"F.Cu": 0.8, "In1.Cu": 0.8, "B.Cu": 0.8})
        self.assertEqual((one["diameter"], one["drill"], one["count"]), (0.45, 0.25, 1))
        self.assertEqual(one["in_place_of"], {"diameter": 0.4, "drill": 0.2, "count": 2})
        self.assertGreaterEqual(one["amps_per_via"], 1.2)
        self.assertEqual(one["track_mm"], 0.8)
        self.assertIn("ASSUMED", one["limit"])
        self.assertEqual(one["inputs"]["steps_above"], 1)

    def test_no_hole_more_than_one_drill_step_above_the_class_via(self):
        """Measured 2026-12-05 on v1's rows (the module text): 0.45 / 0.25 mm beside 0.4 / 0.2 gained on h743_fc.route,
        0.95 / 0.65 mm beside 0.6 / 0.3 and 0.7 / 0.4 cost esc_rev1.route 47 connections. A current the next drill
        does not carry keeps its count."""
        self.assertEqual(vias.STEPS_ABOVE, 1)
        wide = {"F.Cu": 50.0}
        self.assertIsNone(vias.single(2.0, 0.6, 0.3, wide), "2 A beside 0.6 / 0.3: the hole of 0.65 mm is seven steps above")
        self.assertIsNone(vias.single(2.0, 0.7, 0.4, wide), "2 A beside 0.7 / 0.4: five steps above")
        self.assertIsNone(vias.single(2.0, 0.6, 0.3, {"F.Cu": 0.98, "B.Cu": 0.98}), "the four nets of esc_rev1.route")
        self.assertIsNone(vias.single(3.0, 0.4, 0.2, wide))
        next_step = ipc2152.via_current_a(0.35)
        found = vias.single(next_step, 0.6, 0.3, wide)
        self.assertEqual((found["diameter"], found["drill"]), (0.65, 0.35), "exactly what the next drill carries: one via")
        self.assertIsNone(vias.single(next_step + 0.001, 0.6, 0.3, wide), "a milliampere more: the count stays")
        self.assertEqual((vias.single(1.7, 0.8, 0.4, wide) or {}).get("drill"), 0.45)
        self.assertEqual((vias.single(1.45, 0.62, 0.32, wide) or {}).get("drill"), 0.35, "a class drill between two steps")

    def test_no_single_via_wider_than_the_narrowest_track(self):
        self.assertIsNone(vias.single(1.2, 0.4, 0.2, {"F.Cu": 0.8, "In2.Cu": 0.44}),
                          "one layer with a track of 0.44 mm: the land of 0.45 mm is wider there")
        self.assertIsNotNone(vias.single(1.2, 0.4, 0.2, {"F.Cu": 0.45}), "a land exactly as wide as the track is allowed")
        self.assertIsNone(vias.single(1.45, 0.6, 0.3, {"F.Cu": 0.64}), "0.65 mm beside 0.64 mm")
        self.assertIsNotNone(vias.single(1.45, 0.6, 0.3, {"F.Cu": 0.65}))

    def test_nothing_where_nothing_is_to_replace(self):
        self.assertIsNone(vias.single(0.5, 0.6, 0.3, {"F.Cu": 2.0}), "one class via carries 0.5 A: the count is 1")
        self.assertIsNone(vias.single(ipc2152.via_current_a(0.3), 0.6, 0.3, {"F.Cu": 2.0}), "exactly what one class via carries")
        self.assertIsNone(vias.single(0.0, 0.6, 0.3, {"F.Cu": 2.0}))
        self.assertIsNone(vias.single(None, 0.6, 0.3, {"F.Cu": 2.0}))
        self.assertIsNone(vias.single(2.0, 0.6, 0.3, {}), "a net without a width")
        self.assertIsNone(vias.single(40.0, 0.6, 0.3, {"F.Cu": 99.0}))
        self.assertIsNone(vias.single(9.0, 2.6, 2.0, {"F.Cu": 99.0}), "no hole above MAX_DRILL_MM is tried")

    def test_the_ring_is_the_class_vias_and_never_below_the_boards_minimum(self):
        thin = vias.single(1.45, 0.5, 0.3, {"F.Cu": 2.0})
        self.assertEqual((thin["drill"], thin["diameter"]), (0.35, 0.55), "the class via's ring of 0.1 mm on both sides")
        held = vias.single(1.45, 0.5, 0.3, {"F.Cu": 2.0}, min_ring=0.13)
        self.assertEqual((held["drill"], held["diameter"]), (0.35, 0.61), "the board's minimum annular width of 0.13 mm")

    def test_it_is_one_via_by_the_judges_own_formula_and_one_step_above_the_class_drill(self):
        """Every current from 0.30 to 8.00 A in hundredths, the three class vias of the benchmark, a track wide
        enough: a single via is named exactly where the judge's count is above 1 for the class drill and 1 for the
        next drill step; it is that step, with the class via's ring."""
        count = 0
        for hundredths in range(30, 801):
            amps = hundredths / 100.0
            for diameter, drill in ((0.4, 0.2), (0.6, 0.3), (0.8, 0.4)):
                found = vias.single(amps, diameter, drill, {"F.Cu": 50.0})
                step = round(drill + vias.DRILL_STEP_MM, 4)
                if reference.via_count(amps, drill) <= 1:
                    self.assertIsNone(found, f"{amps} A, drill {drill}: one class via is enough")
                    continue
                if reference.via_count(amps, step) > 1:
                    self.assertIsNone(found, f"{amps} A, drill {drill}: the next drill does not carry it - the count stays")
                    continue
                self.assertIsNotNone(found, f"{amps} A, drill {drill}")
                count += 1
                self.assertEqual(found["drill"], step, f"{amps} A: {found}")
                self.assertEqual(reference.via_count(amps, found["drill"]), 1, f"{amps} A: {found}")
                self.assertAlmostEqual(found["diameter"] - found["drill"], diameter - drill, places=6)
                self.assertEqual(found["in_place_of"]["count"], reference.via_count(amps, drill))
        self.assertGreater(count, 30)


class Switch(unittest.TestCase):
    ENTRY = {"diameter": 0.6, "drill": 0.3, "count": 2, "amps_per_via": 1.381}

    def test_without_the_switch_nothing_is_named(self):
        with switch(False):
            self.assertIsNone(vias.single_for(1.45, self.ENTRY, {"F.Cu": 0.98}))

    def test_with_the_switch_the_entry_of_rules_json_gets_its_single_via(self):
        with switch(True):
            found = vias.single_for(1.45, self.ENTRY, {"F.Cu": 0.98})
            self.assertEqual((found["diameter"], found["drill"]), (0.65, 0.35))
            self.assertIsNone(vias.single_for(2.0, self.ENTRY, {"F.Cu": 0.98}), "2 A: no drill one step above carries it")
            self.assertIsNone(vias.single_for(1.45, dict(self.ENTRY, count=1), {"F.Cu": 0.98}), "a count of 1: nothing to replace")
            self.assertIsNone(vias.single_for(1.45, {}, {"F.Cu": 0.98}))

    def test_the_switch_is_asked_only_for_a_net_that_would_get_one(self):
        """NEW in v2 (v1 asked the switch for every net with a current): a row whose run.json names the switch in
        `improvements.used` is a row whose rules.json it can change."""
        with mock.patch("pcbx.improve.on", return_value=True) as asked:
            self.assertIsNone(vias.single_for(2.0, self.ENTRY, {"F.Cu": 0.98}))                    # no drill one step above carries it
            self.assertIsNone(vias.single_for(1.45, dict(self.ENTRY, count=1), {"F.Cu": 0.98}))    # nothing to replace
            self.assertIsNone(vias.single_for(1.45, self.ENTRY, {"F.Cu": 0.5}))                    # its land would be wider than the track
            self.assertIsNone(vias.single_for(1.45, {}, {"F.Cu": 0.98}))
            self.assertEqual(asked.call_args_list, [])
            self.assertIsNotNone(vias.single_for(1.45, self.ENTRY, {"F.Cu": 0.98}))
            self.assertEqual([call.args[0] for call in asked.call_args_list], [SWITCH])


def derived(board: str, stage: str, on: bool) -> dict:
    """rules.json of a row's input, derived on a copy as `pcbx rules` derives it - without or with V2-L728."""
    source = sorted((ROOT / "bench" / "boards" / board / stage).glob("*.kicad_pcb"))[0]
    with switch(on):
        project = Project.open(source).copy_to(TMP / f"{board}_{stage}_{'on' if on else 'off'}" / "work")
        classes = classify.classify_nets(project)
        currents = currents_module.estimate(project, classes)
        plan = layerplan.plan(project, classes)
        return rules_module.derive(project, classes, currents, plan=plan)


def without_single(rules: dict) -> dict:
    """The same rules.json without the key C-804 adds and without the stamp of its making."""
    plain = copy.deepcopy(rules)
    plain.pop("generated", None)
    for entry in plain["nets"].values():
        entry["via"].pop("single", None)
    return plain


class RulesJson(unittest.TestCase):
    """rules.json of the rows where v1's measurement found connections open for their via count."""

    def compare(self, board: str, stage: str, expected: dict) -> None:
        off, on = derived(board, stage, False), derived(board, stage, True)
        self.assertEqual([net for net, entry in off["nets"].items() if "single" in entry["via"]], [],
                         "without the switch rules.json has no `single` key")
        named = {net: (entry["via"]["single"]["diameter"], entry["via"]["single"]["drill"])
                 for net, entry in on["nets"].items() if "single" in entry["via"]}
        self.assertEqual(named, expected)
        self.assertEqual(json.dumps(without_single(on), sort_keys=True), json.dumps(without_single(off), sort_keys=True),
                         "nothing else of rules.json moves with the switch")
        for net in named:
            entry = on["nets"][net]
            self.assertGreater(entry["via"]["count"], 1, "the class via and its count stay")
            self.assertLessEqual(entry["via"]["single"]["diameter"], min(entry["width_mm"].values()) + 1e-9)
            self.assertEqual(reference.via_count(entry["amps"], entry["via"]["single"]["drill"]), 1, "ONE via by the judge's formula")
        more = [net for net, entry in on["nets"].items() if entry["via"]["count"] > 1 and net not in named]
        for net in more:               # a count above 1 and no single via: the next drill does not carry it, or its land is wider
            entry = on["nets"][net]
            self.assertIsNone(vias.single(entry["amps"], entry["via"]["diameter"], entry["via"]["drill"], entry["width_mm"]), net)

    def test_automation_route_the_nets_of_two_amps_keep_their_count(self):
        """The row with 19 of the 97 connections v1 counted: 5v, GND and the switch node carry 2.0 A, their class via
        0.6 / 0.3 mm carries 1.381 A and the next drill 1.497 A - no single via; rules.json with the switch is
        rules.json without it."""
        self.compare("automation", "route", {})

    @unittest.skipIf(QUICK, "a board of eight layers: some seconds")
    def test_h743_fc_route_the_nets_of_1_2_amps_and_not_those_of_three(self):
        """1.2 A beside a class via of 0.4 / 0.2 mm (1.122 A): ONE via of 0.45 / 0.25 mm, one drill step above. The
        nets of 3 A would need a hole of 1.3 mm: none."""
        off, on = derived("h743_fc", "route", False), derived("h743_fc", "route", True)
        named = {net: (entry["via"]["single"]["diameter"], entry["via"]["single"]["drill"])
                 for net, entry in on["nets"].items() if "single" in entry["via"]}
        self.assertEqual(named.get("/10V_VTX"), (0.45, 0.25))
        self.assertEqual(named.get("/Power/10V_RAW"), (0.45, 0.25))
        for net in ("/5V_BEC", "/VBAT_PAD"):
            self.assertNotIn(net, named)
            self.assertEqual(on["nets"][net]["via"]["count"], 3)
        self.assertEqual(json.dumps(without_single(on), sort_keys=True), json.dumps(without_single(off), sort_keys=True))


# ====================================================================================== who lays it (new in v2)
AMPS, WIDE, CLASS_VIA, ONE_VIA = 1.45, 0.7, (0.6, 0.3), (0.65, 0.35)
PER_CLASS_VIA = round(ipc2152.via_current_a(CLASS_VIA[1]), 3)       # 1.381 A: two class vias for 1.45 A; the next drill: 1.497 A
SENTENCE = "without a layer change: its current needs 2 vias at one and the router lays single vias"


def rules_for(with_key: bool) -> dict:
    """rules.json as far as the router reads it: N1 carries 1.45 A on tracks of 0.7 mm, its class via 0.6 / 0.3 mm
    carries 1.381 A (a count of 2) - and, with the key, `via.single` as pcbx.rules.vias names it: 0.65 / 0.35 mm."""
    rules = current_rules("N1", AMPS, WIDE, via=CLASS_VIA, per_via=PER_CLASS_VIA)
    via = rules["nets"]["N1"]["via"]
    via["count"] = 2
    if with_key:
        via["single"] = vias.single(AMPS, CLASS_VIA[0], CLASS_VIA[1], {"F.Cu": WIDE, "B.Cu": WIDE})
    return rules


def walled(with_key: bool, layers=("F.Cu",)):
    """Pads A and C of N1, 6 mm apart on F.Cu, and a track of another net between them from edge to edge on `layers`:
    on F.Cu there is no way, under it on B.Cu there is."""
    board = pads_board([("A", 12, 15, "N1"), ("C", 18, 15, "N1")])
    for layer in layers:
        board.add_track("WALL", layer, (15.0, 10.7), (15.0, 19.3), 0.2)
    router = Router(board, Rules(board, None, None), rules_for(with_key))
    pours = Pours(router)
    router.guards = [pours]
    return board, router, pours


def vias_laid(board) -> list:
    return sorted((round(via.x, 3), round(via.y, 3), round(via.size, 3), round(via.drill, 3)) for via in board.vias if via.net == "N1")


def way(via) -> list:
    """A connection of N1 laid by hand: F.Cu to (13.5, 15), a via, B.Cu under the wall to (16.5, 15), a via, F.Cu to
    the other pad - each layer change ONE via of the size `via` (diameter, drill)."""
    return [{"kind": "track", "net": "N1", "layer": "F.Cu", "start": (12.0, 15.0), "end": (13.5, 15.0), "width": WIDE},
            {"kind": "via", "net": "N1", "at": (13.5, 15.0), "size": via[0], "drill": via[1], "layers": ("F.Cu", "B.Cu")},
            {"kind": "track", "net": "N1", "layer": "B.Cu", "start": (13.5, 15.0), "end": (16.5, 15.0), "width": WIDE},
            {"kind": "via", "net": "N1", "at": (16.5, 15.0), "size": via[0], "drill": via[1], "layers": ("F.Cu", "B.Cu")},
            {"kind": "track", "net": "N1", "layer": "F.Cu", "start": (16.5, 15.0), "end": (18.0, 15.0), "width": WIDE}]


class TheSearchLaysIt(unittest.TestCase):
    def test_the_fixture_is_what_the_rule_names(self):
        self.assertEqual(PER_CLASS_VIA, 1.381)
        single = rules_for(True)["nets"]["N1"]["via"]["single"]
        self.assertEqual((single["diameter"], single["drill"], single["in_place_of"]["count"]), (0.65, 0.35, 2))
        self.assertGreaterEqual(single["amps_per_via"], AMPS)
        self.assertNotIn("single", rules_for(False)["nets"]["N1"]["via"])

    def test_it_is_named_for_a_conductor_that_needs_a_group_and_for_no_other(self):
        with nothing_on():
            _board, router, _pours = walled(True)
            self.assertEqual(router.single_via("N1"), ONE_VIA)               # the net's whole current: two class vias, or this one
            self.assertEqual(router.single_via("N1", 1.4), ONE_VIA)          # a conductor of 1.4 A: more than one class via carries
            self.assertIsNone(router.single_via("N1", PER_CLASS_VIA))        # exactly what one class via carries: the class via
            self.assertIsNone(router.single_via("N1", 0.5))                  # a stub of a pad that needs little keeps the class via
            self.assertIsNone(router.single_via("N1", 1.6))                  # beyond the single via: the group, as before
            self.assertIsNone(router.single_via("WALL"))                     # a net without an entry
            _board, router, _pours = walled(False)
            self.assertIsNone(router.single_via("N1"))                       # rules.json names none (the switch is off)

    def test_the_fields_reach_as_far_as_the_larger_via_needs(self):
        with nothing_on():
            with_it, without = walled(True)[1], walled(False)[1]
        self.assertAlmostEqual(with_it._via_need() - without._via_need(), (ONE_VIA[0] - CLASS_VIA[0]) / 2.0, places=6)
        self.assertGreaterEqual(with_it.fields.reach, with_it._via_need())

    def test_the_search_of_a_net_with_a_current_changes_layers_with_it(self):
        with nothing_on():
            board, router, pours = walled(False)
            result = route_power_net(router, pours, "N1")
            self.assertEqual((result["routed"], result["open"]), (0, 1))                       # v1: the net stays on its layer
            self.assertIn(SENTENCE, result["reasons"][0])
            self.assertEqual(vias_laid(board), [])
            board, router, pours = walled(True)
            result = route_power_net(router, pours, "N1")
        self.assertEqual((result["routed"], result["open"], result["reasons"]), (1, 0, []))
        self.assertEqual([entry[2:] for entry in vias_laid(board)], [ONE_VIA, ONE_VIA])        # down under the wall, and up again
        self.assertEqual(small_for_the_judge(router, "N1"), [])                               # the engine's reading of the judge: enough
        self.assertEqual(len(router.groups("N1")), 1)
        self.assertNotIn("via_groups", result)

    def test_route_net_changes_layers_with_it_too(self):
        with nothing_on():
            board, router, _pours = walled(False)
            result = router.route_net("N1")
            self.assertEqual((result["routed"], result["open"]), (0, 1))
            self.assertIn(SENTENCE, result["reasons"][0])
            board, router, _pours = walled(True)
            result = router.route_net("N1")
        self.assertEqual((result["routed"], result["open"], result["reasons"]), (1, 0, []))
        self.assertEqual([entry[2:] for entry in vias_laid(board)], [ONE_VIA, ONE_VIA])
        self.assertEqual(router.parameters("N1")["via"], CLASS_VIA)                           # ... and the router's answer is the class via still

    def test_where_no_way_leads_there_with_a_via_either_it_does_not_speak_of_single_vias(self):
        with nothing_on():
            board, router, pours = walled(True, layers=("F.Cu", "B.Cu"))
            result = route_power_net(router, pours, "N1")
        self.assertEqual((result["routed"], result["open"]), (0, 1))
        self.assertIn("no path", result["reasons"][0])
        self.assertNotIn("the router lays single vias", result["reasons"][0])                 # it may change layers: v1's sentence is not true
        self.assertEqual((vias_laid(board), router.laid), ([], []))


class EverybodyElseKeepsTheClassVia(unittest.TestCase):
    def test_the_router_s_two_answers_are_the_class_via_and_its_count_with_the_key_as_without(self):
        """What a group that is built (pcbx.route.power.join_to_plane, connect_with_groups), the fan-out before the
        router (pcbx.fanout.inward) and the confined route (pcbx.route.confined) read."""
        with nothing_on():
            for with_key in (False, True):
                _board, router, _pours = walled(with_key)
                self.assertEqual(router.parameters("N1")["via"], CLASS_VIA, with_key)
                self.assertEqual(router.vias_needed("N1"), 2, with_key)
                self.assertEqual(router.vias_needed("N1", 0.5), 1, with_key)
                self.assertEqual(router.vias_needed("N1", 1.4), 2, with_key)
                self.assertEqual(router.vias_needed("N1", 5.0), 4, with_key)
                self.assertEqual(router.vias_needed("WALL"), 1, with_key)

    def test_whoever_counts_vias_that_are_laid_says_their_drill(self):
        with nothing_on():
            _board, router, _pours = walled(True)
            self.assertEqual(router.vias_needed("N1", drill=ONE_VIA[1]), 1)           # each of them is the single via: one carries it
            self.assertEqual(router.vias_needed("N1", drill=0.4), 1)                  # a larger hole carries no less
            self.assertEqual(router.vias_needed("N1", drill=CLASS_VIA[1]), 2)         # A CLASS VIA IS NEVER TOLD 1
            self.assertEqual(router.vias_needed("N1", 1.6, drill=ONE_VIA[1]), 2)      # more than the single via carries: the class count
            self.assertEqual(router.vias_needed("N1", 0.5, drill=CLASS_VIA[1]), 1)    # a current one class via carries
            _board, router, _pours = walled(False)
            self.assertEqual(router.vias_needed("N1", drill=ONE_VIA[1]), 2)           # rules.json names no single via: as before

    def test_a_class_via_that_stands_alone_is_named_by_the_engines_own_reading_as_before(self):
        """pcbx.route.power.small_for_the_judge counts a group as the judge does, by its smallest drill: the single via
        alone is enough, a class via alone is a via short - with the key as without it."""
        with nothing_on():
            for with_key, via, expected in ((True, CLASS_VIA, {("vias", 2)}), (True, ONE_VIA, set()),
                                            (False, CLASS_VIA, {("vias", 2)}), (False, ONE_VIA, {("vias", 2)})):
                _board, router, _pours = walled(with_key)
                transaction = Transaction(router)
                transaction.lay(way(via))
                transaction.commit()
                found = {(entry["kind"], entry["needs"]) for entry in small_for_the_judge(router, "N1")}
                self.assertEqual(found, expected, (with_key, via))

    def test_nobody_but_the_two_searches_asks_for_the_single_via(self):
        """The contract of C-804 in v2: `Router.single_via` is read by Router.route_net and by route_power_net's
        `base_parameters` / `via_cost_for` - a new caller that builds a group or lays a via of another size has to be
        read against E11 first, and then named here."""
        allowed = {"pcbx/route/core.py", "pcbx/route/power.py"}
        callers = set()
        for path in sorted((ROOT / "pcbx").rglob("*.py")):
            relative = path.relative_to(ROOT).as_posix()
            if "/tests/" in relative or "/ext/" in relative:
                continue
            if "single_via(" in path.read_text(encoding="utf-8"):
                callers.add(relative)
        self.assertEqual(callers, allowed)


# ====================================================================================== the record (new in v2)
def a_net(amps, via: dict, width: float) -> dict:
    layers = ("F.Cu", "B.Cu")
    return {"class": "power_rail", "amps": amps, "width_mm": {name: width for name in layers}, "width_min_mm": {name: width for name in layers},
            "stub_width_mm": {name: 0.2 for name in layers}, "pad_amps": {}, "neck": {}, "width_inputs": {}, "via": via,
            "clearance_mm": 0.2, "clearance_reason": "", "layers_allowed": list(layers), "via_budget": None,
            "project": {"netclass": "Default", "netclasses": ["Default"], "track_width": 0.2,
                        "track_width_min": {name: 0.0 for name in layers}, "clearance": 0.2}}


def rules_with_a_single_via() -> dict:
    """h743_fc's case written by hand: /10V carries 1.2 A on tracks of 0.8 mm, its class via 0.4 / 0.2 mm carries
    1.122 A (a count of 2), and rules.json names ONE via of 0.45 / 0.25 mm; /3V3 keeps its one class via."""
    small = {"diameter": 0.4, "drill": 0.2}
    single = vias.single(1.2, 0.4, 0.2, {"F.Cu": 0.8, "B.Cu": 0.8})
    nets = {"/10V": a_net(1.2, {"diameter": 0.4, "drill": 0.2, "count": 2, "amps_per_via": 1.122, "smallest": dict(small),
                                "count_smallest": 2, "single": single}, 0.8),
            "/3V3": a_net(0.5, {"diameter": 0.4, "drill": 0.2, "count": 1, "amps_per_via": 1.122, "smallest": dict(small),
                                "count_smallest": 1}, 0.3)}
    return {"nets": nets, "dt_k": 10.0, "profile": "jlcpcb", "pairs": []}


class TheRecord(unittest.TestCase):
    def test_the_single_via_is_a_record_with_its_reason(self):
        rules = rules_with_a_single_via()
        context = params.Context(rules=rules)
        record = params.resolve("route.via_single", context, net="/10V")
        self.assertEqual((record.value, record.unit, record.origin), ({"diameter": 0.45, "drill": 0.25}, "", "calculated"))
        self.assertIn("ONE via of 0.45 / 0.25 mm carries 1.2 A", record.reason)
        self.assertIn("in place of 2 class vias of 0.4 / 0.2 mm", record.reason)
        self.assertIn("no wider than the net's narrowest track (0.8 mm)", record.reason)
        self.assertIn(SWITCH, record.reason)
        single = rules["nets"]["/10V"]["via"]["single"]
        self.assertEqual([entry["value"] for entry in record.trail], [2, single["amps_per_via"], 0.8])
        self.assertEqual(record.trail[1]["inputs"]["drill"], {
            "value": 0.25, "unit": "mm", "origin": "assumed",
            "source": "1 step of 0.05 mm above the class drill (code.rules.vias.steps_above, code.rules.vias.drill_step_mm)"})
        self.assertEqual(record.trail[1]["formula"], ipc2152.FORMULA_VIA)
        self.assertEqual(params.problems(context.records()), [])
        json.dumps(record.as_dict())

    def test_a_net_that_keeps_its_count_has_none_and_the_list_names_the_others(self):
        context = params.Context(rules=rules_with_a_single_via())
        with self.assertRaises(params.ParamError) as none:
            params.resolve("route.via_single", context, net="/3V3")
        self.assertIn("/3V3: no single via", str(none.exception))
        self.assertEqual(values.scopes(context)["route.via_single"], [{"net": "/10V"}])
        plain = rules_with_a_single_via()
        del plain["nets"]["/10V"]["via"]["single"]                                    # the switch off: no key, nothing listed
        self.assertEqual(values.scopes(params.Context(rules=plain))["route.via_single"], [])

    def test_the_owner_s_word_for_it_stands_with_the_via_and_the_widths(self):
        context = params.Context(rules=rules_with_a_single_via(), owner={"route.via_single@net=/10V": 1})
        with self.assertRaises(params.ParamError) as elsewhere:
            params.resolve("route.via_single", context, net="/10V")
        self.assertIn("route.via_diameter, route.via_drill, route.via_count and route.track_width", str(elsewhere.exception))

    def test_an_owner_s_via_or_width_of_the_net_takes_it_out(self):
        for owner in ({"route.track_width@net=/10V": 1.0}, {"route.via_count@net=/10V": 3}):
            rules = rules_with_a_single_via()
            context = params.Context(rules=rules, owner=owner, owner_source="the owner's value in the test")
            said = values.Honoured(context).nets(rules["nets"], 10.0)
            self.assertNotIn("single", rules["nets"]["/10V"]["via"], owner)
            self.assertTrue([line for line in said if "no single via is named in the place of a group" in line], (owner, said))
        rules = rules_with_a_single_via()                                             # a clearance is no word about the via
        context = params.Context(rules=rules, owner={"route.clearance@net=/10V": 0.3}, owner_source="the owner's value in the test")
        said = values.Honoured(context).nets(rules["nets"], 10.0)
        self.assertIn("single", rules["nets"]["/10V"]["via"])
        self.assertFalse([line for line in said if "single via" in line], said)


if __name__ == "__main__":
    unittest.main()
