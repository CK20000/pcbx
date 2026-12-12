"""
AN EXIT OF A NET WITH A CURRENT IS A PIN WITH A RATING (D-076, task A-118; pcbx.area.pins, pcbx.area.prove).

  * THE RATING (`current_a` of a pin) is the area's OWN LOAD on the net - the sum of the currents of every pad of the
    net that stands in the polygon, the net's current where a pad has none - never more than the net's current and
    never more than what stands outside can pass (N-011, as the judge reads the bridge on the joined board); a net
    with its POUR over the area is no leaf: its exit is rated and sized for the whole net; the exit is as wide as the
    rating needs by the rules engine (`width_for_rating`: the same arithmetic for a layer the run changes to);
  * A GUEST ON THE AREA'S GROUND - a part that is not the area's with a pad in its polygon - is named (`guests_of`);
    its pad's current counts in the rating always; behind V2-AREA-GUESTS its pads ARE the area's: a net that only the
    guest has in the area gets its pin, a net whose two ends both stand in the polygon is internal;
  * THE COPPER BEHIND AN EXIT IS PROVEN FOR THE RATING (`_too_narrow_behind_the_exits`): the run from the exit's
    point back to the first pad or branch, through vias - a piece narrower than the rating needs is a failing row
    `exit_too_narrow` that names the track, where, the width and the amps; a stray piece at the exit's point is asked
    too; beyond a branch the copper is the gate's to read; a neck rules.json allows at a pad passes; such a row asks
    neither a nudge nor growth;
  * AN AREA ANSWERS FOR EVERY PAD ON ITS GROUND (D-079): the proof's JSON names the guests (`guests`), and where a
    guest's pad is on a net that leaves the area and no pin serves it, the area is NOT SOUND as a giant IC (`sound`
    false, `shut_in`: [{pad, net, part}]) - proven for its own parts at most, and the command does not lock it;
    with V2-AREA-GUESTS the guest's net has its pin and nothing is shut in.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import yaml
from shapely.geometry import box

from pcbx import improve, kicad
from pcbx import rules as rules_module
from pcbx.area import Area, AreaSet, grow, pins
from pcbx.area import place as place_module
from pcbx.area import prove as prove_module
from pcbx.area.select import Index
from pcbx.project import Project
from pcbx.tests import test_area_pins as base

try:
    from pcbx.route import confined as _confined
except ImportError:                # a tree without the router of an area (task B-304)
    _confined = None

ROOT = Path(__file__).resolve().parent.parent.parent
TMP = ROOT / "tmp"
QUICK = os.environ.get("PCBX_QUICK") == "1"
LAYER = "F.Cu"
# the fixture's controller U1 with the capacitor C1 beside it and the connector J1: both stand in this box, and
# neither is a part of the area below
BOTH = [(102, 110), (132, 110), (132, 126), (102, 126)]


def pad(name):
    return SimpleNamespace(name=name)


def net_rules(amps=10.0, width=2.0, pad_amps=(), project=0.25):
    """rules.json of ONE net `N` with a current: its own track for the whole of it and the inputs of a narrower one."""
    entry = {"width_mm": {LAYER: width, "B.Cu": width}, "clearance_mm": 0.2, "layers_allowed": [LAYER, "B.Cu"]}
    if amps is not None:
        inputs = dict(base.INPUTS, current_a=amps, project_width_mm=project)
        entry.update({"amps": amps, "width_min_mm": {LAYER: width, "B.Cu": width}, "pad_amps": dict(pad_amps),
                      "width_inputs": {LAYER: dict(inputs), "B.Cu": dict(inputs)}})
    return {"nets": {"N": entry}}


def switched(state):
    real = improve.on

    def on(change):
        return state if change == pins.GUESTS_SWITCH else real(change)

    return mock.patch.object(improve, "on", side_effect=on)


class TestTheRating(unittest.TestCase):
    def across(self, rules, inside, outside=(), away=0, **more):
        return pins._width_across(rules, "N", LAYER, [pad(name) for name in inside], [pad(name) for name in outside], away, **more)

    def test_the_areas_own_load_is_the_sum_of_its_pads(self):
        rules = net_rules(pad_amps={"R3.2": 0.0033, "R4.2": 0.0033, "U2.6": 0.02})
        width, clearance, rating = self.across(rules, ["R3.2", "R4.2"], ["U2.6", "C9.1"])
        self.assertAlmostEqual(rating, 0.0066, places=9)                         # not one pad's 0.0033 (V-002)
        self.assertEqual((width, clearance), (0.25, 0.2))                        # the project's own track: it needs less

    def test_a_pad_without_a_figure_counts_the_nets_current(self):
        width, _clearance, rating = self.across(net_rules(pad_amps={"R1.1": 0.01}), ["R1.1", "U1.3"], ["J1.1"])
        self.assertEqual((width, rating), (2.0, 10.0))                           # U1.3 may pass all of it: the net's own track

    def test_never_more_than_what_stands_outside_can_pass(self):
        rules = net_rules(pad_amps={"R9.1": 0.5})
        width, _clearance, rating = self.across(rules, ["Q1.3"], ["R9.1"])       # the source inside, a sense line outside
        self.assertAlmostEqual(rating, 0.5, places=9)
        self.assertEqual(width, max(0.25, rules_module.width_for(rules, "N", LAYER, 0.5)))
        self.assertLess(width, 2.0)
        _width, _clearance, rating = self.across(rules, ["Q1.3"], ["R9.1"], away=1)
        self.assertEqual(rating, 10.0)                                           # a pad has no place yet: the area's pads alone

    def test_a_net_with_its_pour_over_the_area_is_rated_for_the_net(self):
        rules = net_rules(pad_amps={"U8.4": 0.05, "J4.1": 0.0})
        self.assertEqual(self.across(rules, ["U8.4"], ["J4.1"], over_a_pour=True), (2.0, 0.2, 10.0))
        width, _clearance, rating = self.across(rules, ["U8.4"], ["J4.1"])       # ... where a leaf would be sized for 0 A
        self.assertEqual((width, rating), (0.25, 0.0))

    def test_a_net_without_a_current_has_no_rating(self):
        self.assertEqual(self.across(net_rules(amps=None, width=0.2), ["U1.1"], ["J1.1"]), (0.2, 0.2, None))

    def test_the_same_arithmetic_for_a_layer_the_run_changes_to(self):
        rules = net_rules(pad_amps={"R1.1": 0.3})
        for amps in (0.0, 0.0066, 0.3, 3.0, 10.0):
            listed = net_rules(pad_amps={"R1.1": amps})
            self.assertEqual(pins.width_for_rating(listed, "N", "B.Cu", amps), self.across(listed, ["R1.1"], [])[0])
        self.assertEqual(pins.width_for_rating(rules, "N", LAYER, None), 2.0)    # no rating: the net's own track
        self.assertEqual(pins.width_for_rating(rules, "N", LAYER, 25.0), 2.0)    # never wider than the net's own
        self.assertIsNone(pins.width_for_rating(rules, "N", "In1.Cu", 0.3))      # a layer rules.json does not name
        self.assertIsNone(pins.width_for_rating(rules, "M", LAYER, 0.3))


class TestAPourOverTheArea(unittest.TestCase):
    def test_a_zone_of_the_net_on_a_layer_of_the_area_over_its_ground(self):
        area = Area("x", [(0, 0), (10, 0), (10, 10), (0, 10)], ["F.Cu"], [])

        def board(*zones):
            return SimpleNamespace(copper_zones=[SimpleNamespace(net=net, layers=layers, outline=outline)
                                                 for net, layers, outline in zones])

        over = board(("GND", ["F.Cu"], box(-5, -5, 20, 20)))
        self.assertTrue(pins.pour_over(over, area, "GND"))
        self.assertFalse(pins.pour_over(over, area, "+5V"))                      # another net's pour
        self.assertFalse(pins.pour_over(board(("GND", ["B.Cu"], box(-5, -5, 20, 20))), area, "GND"))   # not the area's layer
        self.assertFalse(pins.pour_over(board(("GND", ["F.Cu"], box(10, 0, 20, 10))), area, "GND"))    # beside it: an edge
        self.assertTrue(pins.pour_over(board(("GND", ["F.Cu", "B.Cu"], box(9, 9, 20, 20))), area, "GND"))
        self.assertFalse(pins.pour_over(board(), area, "GND"))
        self.assertFalse(pins.pour_over(SimpleNamespace(), area, "GND"))         # a board without zones


class TestGuestsOnTheFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.board = Project.open(base.FIXTURE).board()
        cls.area = Area("u1", BOTH, ["F.Cu", "B.Cu"], ["U1"])

    def test_the_guests_are_named(self):
        self.assertEqual(pins.guests_of(self.board, self.area),
                         [{"ref": "C1", "pads": ["C1.1", "C1.2"], "nets": ["+3V3", "GND"],
                           "pad_nets": {"C1.1": "+3V3", "C1.2": "GND"}, "leaving": ["+3V3", "GND"]},
                          {"ref": "J1", "pads": ["J1.1", "J1.2", "J1.3", "J1.4"], "nets": ["/DM", "/DP", "GND", "VIN"],
                           "pad_nets": {"J1.1": "VIN", "J1.2": "/DM", "J1.3": "/DP", "J1.4": "GND"},
                           # /DM and /DP end on U1, in the polygon: they leave nowhere
                           "leaving": ["GND", "VIN"]}])
        alone = [(120, 113), (128.5, 113), (128.5, 123), (120, 123)]            # U1's pads, and nobody else's
        self.assertEqual(pins.guests_of(self.board, Area("u1", alone, ["F.Cu", "B.Cu"], ["U1"])), [])
        self.assertEqual([row["ref"] for row in pins.guests_of(self.board, Area("u1", base.U1_BOX, ["F.Cu", "B.Cu"], ["U1"]))],
                         ["C1"])                                                # the capacitor beside it stands in U1_BOX
        self.assertEqual(pins.guests_of(self.board, Area("u1", BOTH, ["F.Cu", "B.Cu"])), [])   # no part named: all its own

    def test_a_guests_pad_counts_in_the_rating_with_or_without_the_switch(self):
        for state in (False, True):
            rules = base.with_a_current(base.rules_for(self.board), "+3V3", 1.0, 0.5,
                                        {"U1.1": 0.01, "U1.8": 0.01, "C1.1": 0.002})
            with switched(state):
                found = pins.exits_of(self.board, self.area, rules, base.fixture_classes(), None)
            pin = next(one for one in found["pins"] if one["net"] == "+3V3")
            self.assertAlmostEqual(pin["current_a"], 0.022, places=9)            # U1.1 + U1.8 + the guest's C1.1
            self.assertEqual(found["nets"]["+3V3"]["guests"], ["C1.1"])

    def test_without_the_switch_a_guests_own_net_has_no_pin(self):
        with switched(False):
            found = pins.exits_of(self.board, self.area, base.rules_for(self.board), base.fixture_classes(), None)
        self.assertNotIn("VIN", found["nets"])                                   # only J1.1 in the polygon: not the area's
        self.assertNotIn("VIN", [pin["net"] for pin in found["pins"]])
        self.assertEqual((found["nets"]["/DP"]["kind"], found["nets"]["/DP"]["guests"]), ("outgoing", ["J1.3"]))
        self.assertNotIn("guests", found["nets"]["/XI"])                         # the key only where there is a guest

    def test_with_the_switch_a_guests_pad_is_a_pad_of_the_area(self):
        with switched(True):
            found = pins.exits_of(self.board, self.area, base.rules_for(self.board), base.fixture_classes(), None)
        pins_by_net = {pin["net"]: pin for pin in found["pins"]}
        self.assertEqual(pins_by_net["VIN"]["from"], "J1.1")                     # the guest's own net leaves by a pin
        self.assertEqual((found["nets"]["VIN"]["kind"], found["nets"]["VIN"]["inside"], found["nets"]["VIN"]["guests"]),
                         ("outgoing", ["J1.1"], ["J1.1"]))
        for net in ("/DP", "/DM"):                                               # both ends stand in the polygon: internal
            self.assertEqual(found["nets"][net]["kind"], "internal")
            self.assertNotIn(net, pins_by_net)
        self.assertEqual(found["nets"]["GND"]["inside"], ["C1.2", "J1.4", "U1.4"])
        self.assertEqual(found["unserved"], [])
        self.assertEqual(pins.gaps_hold(found["pins"], found["edge_mm"]), [])

    def test_an_area_that_names_no_part_has_no_guest_and_is_what_it_was(self):
        area = Area("u1", base.U1_BOX, ["F.Cu", "B.Cu"])
        with switched(False):
            before = pins.exits_of(self.board, area, base.rules_for(self.board), base.fixture_classes(), None)
        with switched(True):
            after = pins.exits_of(self.board, area, base.rules_for(self.board), base.fixture_classes(), None)
        self.assertEqual(before, after)
        self.assertTrue(all("guests" not in entry for entry in before["nets"].values()))


def track(start, end, width, layer=LAYER, uuid="t", net="5V"):
    return SimpleNamespace(net=net, layer=layer, width=width, start=tuple(start), end=tuple(end), uuid=uuid)


def board_of(tracks, pads=(), vias=()):
    """A board as the check reads one: `pads` [(name, x, y, layers)] of the net 5V, each a square of 0.6 mm."""
    made = [SimpleNamespace(name=name, copper_layers=list(layers),
                            polygon=lambda layer, x=x, y=y: box(x - 0.3, y - 0.3, x + 0.3, y + 0.3))
            for name, x, y, layers in pads]
    return SimpleNamespace(tracks=list(tracks), vias=list(vias), net_pads=lambda: {"5V": made})


def pin_of(amps=0.01, ok=True, width=0.29):
    return {"net": "5V", "layer": LAYER, "at": [0.0, 5.0], "width_mm": width, "current_a": amps, "ok": ok, "from": "R7.2"}


class TestTheCopperBehindAnExit(unittest.TestCase):
    RULES = {"nets": {"5V": {"width_mm": {LAYER: 0.29, "B.Cu": 0.5}, "clearance_mm": 0.2}}}
    PADS = [("R7.2", 4.0, 5.0, [LAYER])]

    def rows(self, tracks, pin=None, pads=None, vias=(), rules=None):
        return prove_module._too_narrow_behind_the_exits(board_of(tracks, self.PADS if pads is None else pads, vias),
                                                         [pin or pin_of()], self.RULES if rules is None else rules)

    def test_a_run_as_wide_as_the_pin_says(self):
        self.assertEqual(self.rows([track((0, 5), (2, 5), 0.29, uuid="a"), track((2, 5), (4, 5), 0.29, uuid="b")]), [])

    def test_a_narrow_piece_is_a_failing_row_that_names_it(self):
        rows = self.rows([track((0, 5), (2, 5), 0.29, uuid="a"), track((2, 5), (3, 5), 0.2, uuid="thin"),
                          track((3, 5), (4, 5), 0.29, uuid="c")])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["net"], row["reason"], row["track"], row["amps"], row["width_mm"], row["needs_mm"]),
                         ("5V", "exit_too_narrow", "thin", 0.01, 0.2, 0.29))
        self.assertEqual(row["ends"], ["R7.2", "exit:F.Cu@0.0,5.0"])
        self.assertEqual(row["said"], "HR-PWR-01: the copper behind the exit is 0.200 mm wide on F.Cu at (2.50, 5.00) "
                                      "where the exit's rating of 0.01 A needs 0.290 mm")
        self.assertEqual(row["cut"], {"between": ["rule:HR-PWR-01"], "room_mm": None, "needed_mm": None, "layer": LAYER,
                                      "at": [2.5, 5.0]})
        self.assertEqual(prove_module.EXIT_TOO_NARROW, "exit_too_narrow")

    def test_the_narrowest_piece_of_a_run_is_the_one_named(self):
        rows = self.rows([track((0, 5), (2, 5), 0.25, uuid="a"), track((2, 5), (4, 5), 0.2, uuid="b")])
        self.assertEqual([(row["track"], row["width_mm"]) for row in rows], [("b", 0.2)])

    def test_a_stray_piece_at_the_exits_point_is_copper_of_the_pin_too(self):
        # pw_foc_drive, 2026-12-08: the exit's own run 0.29 mm, and 0.0995 mm of 0.2 mm on the edge beside it
        rows = self.rows([track((0, 5), (2, 5), 0.29, uuid="run"), track((2, 5), (4, 5), 0.29, uuid="run2"),
                          track((0, 5), (0, 5.0995), 0.2, uuid="stray")])
        self.assertEqual([(row["track"], row["width_mm"]) for row in rows], [("stray", 0.2)])

    def test_beyond_a_branch_the_copper_is_the_gates_to_read(self):
        pads = self.PADS + [("R8.2", 2.0, 8.0, [LAYER])]
        rows = self.rows([track((0, 5), (2, 5), 0.29, uuid="run"), track((2, 5), (4, 5), 0.1, uuid="to R7"),
                          track((2, 5), (2, 8), 0.1, uuid="to R8")], pads=pads)
        self.assertEqual(rows, [])                                               # between pads: judged with their currents
        rows = self.rows([track((0, 5), (2, 5), 0.2, uuid="run"), track((2, 5), (4, 5), 0.1, uuid="to R7"),
                          track((2, 5), (2, 8), 0.1, uuid="to R8")], pads=pads)
        self.assertEqual([row["track"] for row in rows], ["run"])                # ... the run up to the branch is the pin's

    def test_through_a_via_the_other_layer_has_its_own_need(self):
        via = SimpleNamespace(net="5V", x=2.0, y=5.0, size=0.6, layers=[LAYER, "B.Cu"])
        pads = [("R7.2", 4.0, 5.0, ["B.Cu"])]
        run = [track((0, 5), (2, 5), 0.29, uuid="front")]
        self.assertEqual(self.rows(run + [track((2, 5), (4, 5), 0.5, layer="B.Cu", uuid="back")], pads=pads, vias=[via]), [])
        rows = self.rows(run + [track((2, 5), (4, 5), 0.3, layer="B.Cu", uuid="back")], pads=pads, vias=[via])
        self.assertEqual([(row["track"], row["needs_mm"], row["cut"]["layer"]) for row in rows], [("back", 0.5, "B.Cu")])

    def test_a_neck_that_the_rules_allow_at_a_pad_passes(self):
        run = [track((0, 5), (3, 5), 0.29, uuid="a"), track((3, 5), (4, 5), 0.15, uuid="neck")]
        self.assertEqual([row["track"] for row in self.rows(run)], ["neck"])
        rules = {"nets": {"5V": dict(self.RULES["nets"]["5V"], neck={"R7.2": {"width_mm": 0.15}})}}
        self.assertEqual(self.rows(run, rules=rules), [])
        rules = {"nets": {"5V": dict(self.RULES["nets"]["5V"], neck={"R7.2": {"width_mm": 0.2}})}}
        self.assertEqual([row["needs_mm"] for row in self.rows(run, rules=rules)], [0.2])

    def test_a_pin_without_a_rating_or_not_reached_is_not_walked(self):
        thin = [track((0, 5), (4, 5), 0.1, uuid="thin")]
        self.assertEqual(self.rows(thin, pin=pin_of(amps=None)), [])
        self.assertEqual(self.rows(thin, pin=pin_of(amps=0.0)), [])
        self.assertEqual(self.rows(thin, pin=pin_of(ok=False)), [])
        self.assertEqual(len(self.rows(thin)), 1)

    def test_copper_of_another_net_or_layer_at_the_exit_is_not_the_pins(self):
        rows = self.rows([track((0, 5), (4, 5), 0.29, uuid="run"), track((0, 5), (0, 9), 0.1, uuid="other net", net="GND"),
                          track((0, 5), (0, 1), 0.1, layer="B.Cu", uuid="other layer")])
        self.assertEqual(rows, [])

    def test_such_a_row_asks_neither_a_nudge_nor_growth(self):
        rows = self.rows([track((0, 5), (4, 5), 0.2, uuid="thin")])
        asked = grow.wanted(rows, box(0, 0, 10, 10), 0.05)
        self.assertEqual((asked["sides"], asked["around_mm"]), ([], 0.0))


class TestWhatTheProofSays(unittest.TestCase):
    def proof(self, **more):
        found = {"pins": [], "unserved": [], "budget": {}, "edge_mm": 48.0, "nets": {}}
        rounds = [{"number": 1, "seconds": 0.0, "nudges": [], "open": 0, "exits_missed": 0,
                   "result": {"open": [], "exits": [], "totals": {}}}]
        area = Area("x", [(0, 0), (10, 0), (10, 10), (0, 10)], ["F.Cu", "B.Cu"], [])
        return prove_module.Proof(area, None, None, found, rounds, 1, 0.0, [], [], **more)

    def test_the_guests_stand_in_the_json(self):
        guests = [{"ref": "R9", "pads": ["R9.1", "R9.2"], "nets": ["/SENSE", "Net-(J4-Pin_2)"]}]
        self.assertEqual(self.proof(guests=guests).as_dict()["guests"], guests)
        self.assertEqual(self.proof().as_dict()["guests"], [])

    def test_sound_unless_a_guests_pad_is_shut_in(self):
        plain = self.proof().as_dict()
        self.assertEqual((plain["sound"], plain["shut_in"], plain["state"]), (True, [], "proven"))
        shut = [{"pad": "R9.1", "net": "/SENSE", "part": "R9"}]
        proof = self.proof(shut_in=shut)
        told = proof.as_dict()
        self.assertEqual((told["sound"], told["shut_in"]), (False, shut))
        self.assertEqual((proof.sound, told["state"]), (False, "proven"))       # proven for its own parts - not sound

    def test_a_narrow_run_makes_the_area_not_proven(self):
        proof = self.proof()
        self.assertEqual(proof.state, "proven")
        proof.refuse(prove_module._too_narrow_behind_the_exits(
            board_of([track((0, 5), (4, 5), 0.2, uuid="thin")], [("R7.2", 4.0, 5.0, [LAYER])]), [pin_of()],
            TestTheCopperBehindAnExit.RULES))
        self.assertEqual((proof.state, [row["reason"] for row in proof.failing]), ("not_proven", ["exit_too_narrow"]))


class TestTheGuestPadsNoPinServes(unittest.TestCase):
    GUESTS = [{"ref": "R9", "pads": ["R9.1", "R9.2"], "nets": ["/SENSE", "Net-(J4-Pin_2)"],
               "pad_nets": {"R9.1": "/SENSE", "R9.2": "Net-(J4-Pin_2)"}, "leaving": ["/SENSE", "Net-(J4-Pin_2)"]}]

    def shut(self, pins_=(), by_region=(), planes=(), guests=None):
        found = {"pins": [{"net": net} for net in pins_], "by_region": [{"net": net} for net in by_region]}
        return prove_module._shut_in(self.GUESTS if guests is None else guests, found, planes)

    def test_a_net_that_leaves_without_a_pin_shuts_its_pad_in(self):
        # pw_foc_drive's J4_conn, 2026-12-08: R9.2's net has the area's pin, R9.1's has none
        self.assertEqual(self.shut(pins_=["Net-(J4-Pin_2)"]), [{"pad": "R9.1", "net": "/SENSE", "part": "R9"}])
        self.assertEqual([row["pad"] for row in self.shut()], ["R9.1", "R9.2"])

    def test_a_pin_or_a_region_of_its_own_serves_it(self):
        self.assertEqual(self.shut(pins_=["Net-(J4-Pin_2)", "/SENSE"]), [])
        self.assertEqual(self.shut(pins_=["Net-(J4-Pin_2)"], by_region=["/SENSE"]), [])

    def test_a_net_on_a_plane_leaves_by_its_via(self):
        self.assertEqual(self.shut(pins_=["Net-(J4-Pin_2)"], planes={"/SENSE"}), [])

    def test_a_net_that_stays_in_the_polygon_shuts_nothing_in(self):
        guests = [dict(self.GUESTS[0], leaving=["Net-(J4-Pin_2)"])]
        self.assertEqual(self.shut(pins_=["Net-(J4-Pin_2)"], guests=guests), [])

    def test_no_guest_nothing_shut_in(self):
        self.assertEqual(self.shut(guests=[]), [])


def proven(folder: Path, one: Area):
    """The fixture place_blocks with `one` proven where its parts stand -> the Proof (KiCad fills the board)."""
    project = Project.open(base.FIXTURE).copy_to(folder / "work")
    (folder / kicad.RUN_MARKER).write_text("a run folder of pcbx\n", encoding="utf-8")
    ready = place_module.prepare(project)
    index = Index(ready.project, classes=ready.classes)
    return prove_module.prove(ready.project, one, work_dir=folder / "work" / kicad.RUN_FOLDER_NAME / "prove", index=index,
                              classes=ready.classes, rules=ready.rules, layer_plan=ready.layer_plan, grow=False)


@unittest.skipIf(_confined is None, "pcbx.route.confined (task B-304) is not in this tree: the proof needs the router")
@unittest.skipIf(QUICK, "PCBX_QUICK: KiCad fills the fixture's board for three proofs")
class TestAProofWithGuests(unittest.TestCase):
    """place_blocks, the controller U1 the area's one part, in a box that also holds the capacitor C1 and the connector
    J1: two guests. J1.1 is on VIN, which goes on to Q1 and U2 outside - no pad of U1 is on it."""

    def setUp(self):
        TMP.mkdir(parents=True, exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(dir=TMP)
        self.addCleanup(self.folder.cleanup)
        self.home = Path(self.folder.name)
        self.before = os.environ.get(improve.ENV_TRY)
        self.file_before = os.environ.get(improve.ENV_FILE)
        self.addCleanup(self.restore)

    def restore(self):
        for name, value in ((improve.ENV_TRY, self.before), (improve.ENV_FILE, self.file_before)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        improve.reload()

    def without_the_switch(self) -> Path:
        """A scratch improvements file: the tree's own (or the one the environment names) less V2-AREA-GUESTS in `kept`.
        The switch was kept on 2026-12-11; its OFF side is what the code does where it is not kept, and a test of that
        side says so with this file - PCBX_TRY alone no longer switches it off."""
        source = Path(self.file_before) if self.file_before else improve.FILE
        raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
        raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != pins.GUESTS_SWITCH]
        off_file = self.home / "improvements_without_the_guests.yaml"
        off_file.write_text(yaml.safe_dump(raw), encoding="utf-8")
        return off_file

    def switch(self, state: bool):
        names = [name.strip() for name in (self.before or "").split(",") if name.strip() and name.strip() != pins.GUESTS_SWITCH]
        os.environ[improve.ENV_TRY] = ",".join(names + ([pins.GUESTS_SWITCH] if state else []))
        if not state:
            os.environ[improve.ENV_FILE] = str(self.without_the_switch())
        improve.reload()

    def area(self):
        return Area("u1", BOTH, ["F.Cu", "B.Cu"], ["U1"])

    def test_without_the_switch_the_guest_is_named_and_the_area_is_not_sound(self):
        self.switch(False)
        proof = proven(self.home, self.area())
        self.assertEqual([guest["ref"] for guest in proof.guests], ["C1", "J1"])
        self.assertEqual(proof.shut_in, [{"pad": "J1.1", "net": "VIN", "part": "J1"}])
        self.assertFalse(proof.sound)
        self.assertNotIn("VIN", [pin["net"] for pin in proof.pins])
        told = proof.as_dict()
        self.assertEqual((told["sound"], told["shut_in"]), (False, proof.shut_in))
        named = [note for note in told["notes"] if note.startswith("J1 stands on the area's ground")]
        self.assertEqual(len(named), 1, told["notes"])
        self.assertIn("a net that only it has in the area gets no pin", named[0])
        self.assertIn("it is never moved here", named[0])
        moved = [nudge for nudge in proof.nudges if set(nudge.get("moves") and [move["ref"] for move in nudge["moves"]] or []) & {"C1", "J1"}]
        self.assertEqual(moved, [])                                              # a guest is never moved

    def test_with_the_switch_the_guests_net_has_its_pin_and_nothing_is_shut_in(self):
        self.switch(True)
        proof = proven(self.home, self.area())
        self.assertEqual([guest["ref"] for guest in proof.guests], ["C1", "J1"])
        self.assertEqual((proof.shut_in, proof.sound), ([], True))
        pin = next(pin for pin in proof.pins if pin["net"] == "VIN")
        self.assertEqual(pin["from"], "J1.1")
        named = [note for note in proof.as_dict()["notes"] if note.startswith("J1 stands on the area's ground")]
        self.assertIn("its pads are read as the area's - its nets leave by the area's pins", named[0])

    def test_the_command_does_not_lock_an_area_that_is_not_sound(self):
        areas = self.home / "place_blocks.pcbx_areas.json"
        AreaSet("place_blocks", [self.area()]).save(areas)
        environment = dict(os.environ)
        environment[improve.ENV_TRY] = ",".join(
            name.strip() for name in (self.before or "").split(",") if name.strip() and name.strip() != pins.GUESTS_SWITCH)
        environment[improve.ENV_FILE] = str(self.without_the_switch())           # off for the command too, kept or not
        out = self.home / "out"
        done = subprocess.run([sys.executable, "-m", "pcbx.area", "prove", str(base.FIXTURE.with_suffix(".kicad_pro")), "--id", "u1",
                               "--areas", str(areas), "--out", str(out), "--no-grow"], cwd=str(ROOT), env=environment,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=1800,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        document = json.loads(done.stdout)
        result = document["result"]
        self.assertEqual((result["sound"], result["shut_in"]), (False, [{"pad": "J1.1", "net": "VIN", "part": "J1"}]))
        said = [text for text in document["warnings"] if "NOT SOUND as a giant IC" in text]
        self.assertEqual(len(said), 1, document["warnings"])
        self.assertIn("1 guest pad shut in (J1.1)", said[0])
        self.assertIn("the area is not locked", said[0])
        kept = AreaSet.load(out / "place_blocks.pcbx_areas.json").area("u1")
        self.assertFalse(kept.locked)                                            # whatever its state: not a giant IC
        self.assertEqual((kept.proof["sound"], kept.proof["shut_in"], [guest["ref"] for guest in kept.proof["guests"]]),
                         (False, result["shut_in"], ["C1", "J1"]))
        if not result["failing"]:
            self.assertIn("proven for its own parts - NOT SOUND", said[0])


if __name__ == "__main__":
    unittest.main()
