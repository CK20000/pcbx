"""
B-202 (F2-2) - the power regions of a board, shaped from the vias of its rails and re-shaped when they move
(pcbx.power.regions; swarm/INTERFACES.md B.2; switch V2-POWER-REGIONS).

  * the terminals of a rail on a layer are its vias and through-hole pads, each with the current of the copper that
    hangs on it (the pads of one part once, never above the net's own current); copper that joins two of them
    elsewhere makes them one group;
  * `build` lays ONE zone per rail on its layer, named `pcbx region <net>`, solid, every via of the rail inside its
    outline, the zones of two rails a clearance apart; `apply=False` leaves the board as it was; a rail whose zone
    the designer drew is kept as it is; a rail that is a plane takes the board's outline;
  * with currents the branches are as wide as the registry's `region.width` says for what flows through them;
  * a via no region can reach is `uncovered`, with the cut that stops it: where, how much room, how much is needed,
    what stands there;
  * `follow` (B-204): after a via moved its rail's region KEEPS what it has and reaches the via by a corridor; another
    rail's region gives way only where it has the copper to spare, and what a cut takes off it is joined again; no
    via that had copper is bare after; nothing moved, nothing done;
  * `Reach` says where a via of a rail can still be joined - not inside a pocket that copper of another net closes;
  * a reserved via site stays a hole; with the switch off nothing is built.

The classes above `Filled` need no KiCad: the zones are judged as outlines. KiCad's own fill of the result - the
feature test `power region under every via` on three boards of the registry (the owner's H743, video_4layer,
royalblue54l_feather), with the DRC of each board before and after and a via that moves - is the class `Filled`
(about four minutes; PCBX_QUICK=1 leaves it out).
"""
import json
import math
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from shapely.geometry import Point, Polygon

from pcbx import params
from pcbx import rules as rules_module
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.power import regions
from pcbx.power.regions import Reach, RegionError, SwitchOff, build, follow, terminals

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_regions_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "V2-POWER-REGIONS"
LAYERS = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
_env_before = None

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(4 "In1.Cu" signal)
		(6 "In2.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "A")
	(net 2 "WALL")
	(net 3 "P")
	(net 4 "R")
"""
NETS = {"A": 1, "WALL": 2, "P": 3, "R": 4}


def setUpModule():
    global _env_before
    _env_before = os.environ.get("PCBX_TRY")
    os.environ["PCBX_TRY"] = SWITCH


def tearDownModule():
    if _env_before is None:
        os.environ.pop("PCBX_TRY", None)
    else:
        os.environ["PCBX_TRY"] = _env_before
    shutil.rmtree(TMP, ignore_errors=True)


def four_layer_board(pads=(), vias=(), name: str = "four") -> Board:
    """A 10 x 10 mm four-layer board (corners 10, 10 and 20, 20). `pads`: (ref, x, y, net) - one 0.6 mm SMD pad on
    F.Cu each; `vias`: (net, x, y) - a through via 0.6 / 0.3 mm each. KiCad's defaults are its rules (clearance
    0.2 mm, 0.5 mm to the edge)."""
    text = HEAD
    for number, (ref, x, y, net) in enumerate(pads):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {NETS[net]} "{net}") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "four.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    for net, x, y in vias:
        board.add_via(net, (x, y), 0.6, 0.3)
    return board


def entry_of(width: float = 0.4, amps=None, pad_amps=None) -> dict:
    """rules.json of one rail as far as the regions read it."""
    entry = {"class": "power_rail", "amps": amps, "pad_amps": dict(pad_amps or {}), "clearance_mm": 0.2,
             "clearance_reason": "the test's clearance", "width_mm": {name: width for name in LAYERS},
             "width_min_mm": {name: width for name in LAYERS}, "stub_width_mm": {name: min(width, 0.4) for name in LAYERS},
             "neck": {}, "via": {"diameter": 0.6, "drill": 0.3, "count": 1}, "layers_allowed": list(LAYERS),
             "project": {"track_width_min": {name: 0.2 for name in LAYERS}}}
    if amps:
        entry["width_inputs"] = {name: {"dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "plane_area_in2": None,
                                        "plane_dist_mm": None, "mode": "revised", "project_min_mm": 0.2} for name in LAYERS}
    return entry


def plan_of(rails, kind: str = "region", layer: str = "In2.Cu") -> dict:
    """The part of pcbx.power.layers' result the regions read."""
    return {"rails": [{"net": net, "as": kind, "layer": layer} for net in rails], "region_order": list(rails), "power_layers": [layer]}


def zones_of(board, net=None):
    return [zone for zone in board.copper_zones if (zone.name or "").startswith("pcbx region") and (net is None or zone.net == net)]


P_VIAS = [("P", 12.0, 12.0), ("P", 18.0, 12.0), ("P", 15.0, 17.0)]
R_VIAS = [("R", 12.0, 18.0), ("R", 18.0, 18.0)]
OTHERS = [("X1", 11.0, 15.0, "A"), ("X2", 19.0, 15.0, "A")]


class Terminals(unittest.TestCase):
    def test_the_vias_of_a_rail_with_the_current_of_what_hangs_on_them(self):
        pads = [("U1", 12.0, 12.0, "P"), ("S1", 18.0, 12.0, "P"), ("S2", 15.0, 17.0, "P"), ("S3", 16.0, 14.0, "P")]
        board = four_layer_board(pads, P_VIAS + [("A", 14.0, 14.0)], "terminals")
        board.add_track("P", "B.Cu", (18.0, 12.0), (15.0, 17.0), 0.2)           # S1's via and S2's via are one piece of copper
        rules = {"nets": {"P": entry_of(1.0, amps=2.0, pad_amps={"S1.1": 0.5, "S2.1": 0.25, "S3.1": 0.1})}}
        found = terminals(board, "P", "In2.Cu", rules)
        self.assertEqual([terminal["name"] for terminal in found], ["via@12,12", "via@15,17", "via@18,12"])
        self.assertEqual([terminal["kind"] for terminal in found], ["via"] * 3)
        self.assertEqual([terminal["radius_mm"] for terminal in found], [0.3] * 3)
        source, second, first = found
        self.assertEqual((source["amps"], source["pads"]), (2.0, ["U1.1"]))      # no entry in pad_amps: the net's own current
        self.assertEqual(first["group"], second["group"])                       # joined on B.Cu: one sink
        self.assertNotEqual(first["group"], source["group"])
        self.assertEqual((first["amps"], first["pads"]), (0.75, ["S1.1", "S2.1"]))
        # B-203: U1.1 has no current of its own and was read with the net's whole - said; S1 and S2 have theirs
        self.assertEqual((source["assumed"], first["assumed"], second["assumed"]), (True, False, False))
        self.assertEqual(terminals(board, "P", "In2.Cu", {"nets": {"P": entry_of()}})[0]["amps"], None)    # no current known
        self.assertEqual(terminals(board, "P", "In2.Cu", {"nets": {"P": entry_of()}})[0]["assumed"], False)     # ... and nothing assumed
        self.assertEqual(terminals(board, "A", "In2.Cu", rules)[0]["name"], "via@14,14")
        self.assertEqual(terminals(board, "R", "In2.Cu", rules), [])


class Build(unittest.TestCase):
    def setUp(self):
        self.board = four_layer_board(OTHERS, P_VIAS + R_VIAS + [("A", 15.0, 14.0)], "build")
        self.design = Rules(self.board, None, None)
        self.rules = {"nets": {"P": entry_of(), "R": entry_of()}}
        self.plan = plan_of(["P", "R"])

    def test_one_zone_per_rail_with_every_via_inside(self):
        result = build(self.board, self.plan, self.rules, self.design)
        self.assertEqual(result["uncovered"], [])
        self.assertEqual(sorted(zone["net"] for zone in result["zones"]), ["P", "R"])
        made = {zone.net: zone for zone in zones_of(self.board)}
        self.assertEqual(sorted(made), ["P", "R"])
        for net, vias in (("P", P_VIAS), ("R", R_VIAS)):
            zone = made[net]
            self.assertEqual((zone.name, zone.layers, zone.connect_pads), (f"pcbx region {net}", ["In2.Cu"], "yes"))
            for _net, x, y in vias:
                self.assertTrue(zone.outline.buffer(0.02).contains(Point(x, y).buffer(0.3)), (net, x, y))     # the whole land
        self.assertNotEqual(made["P"].priority, made["R"].priority)
        self.assertGreaterEqual(made["P"].outline.distance(made["R"].outline), 0.2 - 1e-6)                    # a clearance apart
        foreign = Point(15.0, 14.0).buffer(0.3)                             # the via of net A: no region over it
        self.assertGreaterEqual(min(made[net].outline.distance(foreign) for net in made), 0.2 - 0.05)
        rows = {row["net"]: row for row in result["rails"]}
        self.assertEqual((rows["P"]["terminals"], rows["P"]["covered"], rows["R"]["terminals"], rows["R"]["covered"]), (3, 3, 2, 2))
        self.assertEqual((rows["P"]["as"], rows["P"]["layer"], rows["P"]["amps"], rows["P"]["neck_mm"]), ("region", "In2.Cu", None, None))
        self.assertAlmostEqual(rows["R"]["tree_mm"], 6.0, places=2)         # the straight way between its two vias
        self.assertEqual(rows["R"]["widest_mm"], 0.4)
        self.assertEqual(result["judge"]["filled_by"], None)                # no project, no folder: KiCad was not asked

    def test_apply_false_leaves_the_board_and_the_same_input_gives_the_same_zones(self):
        before = self.board.dumps()
        first = build(self.board, self.plan, self.rules, self.design, apply=False)
        self.assertEqual(self.board.dumps(), before)
        second = build(self.board, self.plan, self.rules, self.design)
        self.assertEqual([(zone["net"], zone["outline"], zone["priority"]) for zone in first["zones"]],
                         [(zone["net"], zone["outline"], zone["priority"]) for zone in second["zones"]])
        third = build(self.board, self.plan, self.rules, self.design)       # once more on the board that has them: drawn again, not twice
        self.assertEqual(len(zones_of(self.board)), 2)
        self.assertEqual([zone["outline"] for zone in third["zones"]], [zone["outline"] for zone in second["zones"]])

    def test_only_the_rails_that_are_named(self):
        result = build(self.board, self.plan, self.rules, self.design, nets=["R"])
        self.assertEqual([zone.net for zone in zones_of(self.board)], ["R"])
        self.assertEqual([row["net"] for row in result["rails"]], ["R"])

    def test_a_zone_the_designer_drew_is_kept(self):
        self.board.add_zone("P", ["In2.Cu"], [(11.0, 11.0), (19.0, 11.0), (19.0, 13.0), (11.0, 13.0)], name="hand drawn")
        result = build(self.board, self.plan, self.rules, self.design)
        self.assertEqual([entry["net"] for entry in result["kept"]], ["P"])
        self.assertIn("did not draw", result["kept"][0]["why"])
        self.assertEqual([zone.net for zone in zones_of(self.board)], ["R"])
        r_zone = zones_of(self.board, "R")[0]
        self.assertGreaterEqual(r_zone.outline.distance(Polygon([(11.0, 11.0), (19.0, 11.0), (19.0, 13.0), (11.0, 13.0)])), 0.2)

    def test_a_rail_that_is_a_plane_takes_the_boards_outline(self):
        result = build(self.board, plan_of(["P"], kind="plane", layer="In1.Cu"), self.rules, self.design)
        zone = zones_of(self.board, "P")[0]
        self.assertEqual(zone.layers, ["In1.Cu"])
        self.assertAlmostEqual(zone.outline.area, 81.0, delta=0.5)          # the outline less 0.5 mm to the edge
        self.assertEqual((result["rails"][0]["as"], result["rails"][0]["covered"], result["uncovered"]), ("plane", 3, []))

    def test_a_reserved_via_site_stays_a_hole(self):
        site = {"at": [15.0, 18.0], "diameter_mm": 0.6}                     # on the straight way of rail R
        result = build(self.board, self.plan, self.rules, self.design, reserved_sites=[site])
        self.assertEqual(result["uncovered"], [])
        zone = zones_of(self.board, "R")[0]
        self.assertGreaterEqual(zone.outline.distance(Point(15.0, 18.0).buffer(0.3)), 0.2 - 0.05)
        with self.assertRaises(RegionError):
            build(self.board, self.plan, self.rules, self.design, reserved_sites=[{"diameter_mm": 0.6}])

    def test_with_the_switch_off_nothing_is_built(self):
        from pcbx import improve
        nothing_kept = TMP / "improvements_nothing_kept.yaml"
        nothing_kept.parent.mkdir(parents=True, exist_ok=True)
        nothing_kept.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
        file_before = os.environ.get(improve.ENV_FILE)
        os.environ["PCBX_TRY"] = ""
        os.environ[improve.ENV_FILE] = str(nothing_kept)
        try:
            with self.assertRaises(SwitchOff):
                build(self.board, self.plan, self.rules, self.design)
            with self.assertRaises(SwitchOff):
                follow(self.board, self.plan, self.rules, self.design)
        finally:
            os.environ["PCBX_TRY"] = SWITCH
            if file_before is None:
                os.environ.pop(improve.ENV_FILE, None)
            else:
                os.environ[improve.ENV_FILE] = file_before
        self.assertEqual(zones_of(self.board), [])


class TheBoardsOwnZonesStand(unittest.TestCase):
    """B-316: A ZONE PCBX DID NOT DRAW IS NEVER GIVEN UP - one rule (regions.left_to_the_board), read by `build`, `follow`
    and `Reach` (and by the hook of the route stage, pcbx.fanout.first): a rail the board carries itself is kept, no plane
    is laid over another net's zone, and `Reach` takes the designer's zones as the home of a rail the board carries."""
    HAND = [(11.0, 11.0), (19.0, 11.0), (19.0, 13.0), (11.0, 13.0)]
    WHOLE = [(10.5, 10.5), (19.5, 10.5), (19.5, 19.5), (10.5, 19.5)]

    def setUp(self):
        self.board = four_layer_board(OTHERS, P_VIAS + R_VIAS + [("A", 15.0, 14.0)], "stand")
        self.design = Rules(self.board, None, None)
        self.rules = {"nets": {"P": entry_of(), "R": entry_of()}}
        self.plan = plan_of(["P", "R"])                                         # both as regions on In2.Cu

    def as_drawn(self, name: str):
        return [(zone.net, list(zone.layers), zone.priority, list(zone.outline.exterior.coords))
                for zone in self.board.copper_zones if zone.name == name]

    def test_a_rail_the_board_carries_on_another_inner_layer_is_kept(self):
        self.board.add_zone("P", ["In1.Cu"], self.HAND, name="hand drawn")
        before = self.as_drawn("hand drawn")
        left = regions.left_to_the_board(self.board, regions.rails_of(self.plan))
        self.assertEqual([(row["net"], row["layer"], row["as"], row["carried"], row["on_its_layer"]) for row in left],
                         [("P", "In2.Cu", "region", ["In1.Cu"], False)])
        result = build(self.board, self.plan, self.rules, self.design)
        self.assertEqual([(entry["net"], entry["layer"]) for entry in result["kept"]], [("P", "In2.Cu")])
        self.assertIn("the board brings a zone of P that pcbx did not draw (on In1.Cu)", result["kept"][0]["why"])
        self.assertEqual([zone.net for zone in zones_of(self.board)], ["R"])     # R is drawn, P is not
        self.assertEqual([row["net"] for row in result["rails"]], ["R"])
        self.assertEqual([entry for entry in result["uncovered"] if entry["net"] == "P"], [])     # P is served: by its designer
        self.assertEqual(self.as_drawn("hand drawn"), before)

    def test_no_plane_is_laid_over_another_nets_zone_and_its_terminals_are_named(self):
        self.board.add_zone("A", ["In1.Cu"], self.WHOLE, name="the designer's plane")
        before = self.as_drawn("the designer's plane")
        plan = plan_of(["P"], kind="plane", layer="In1.Cu")
        left = regions.left_to_the_board(self.board, regions.rails_of(plan))
        self.assertEqual([(row["net"], row["carried"], row["on_its_layer"]) for row in left], [("P", [], False)])
        result = build(self.board, plan, self.rules, self.design)
        self.assertEqual((zones_of(self.board), result["zones"], result["rails"]), ([], [], []))
        self.assertIn("In1.Cu carries the board's own zone of A", result["kept"][0]["why"])
        self.assertIn("never given up", result["kept"][0]["why"])
        self.assertEqual(self.as_drawn("the designer's plane"), before)
        named = sorted((entry["net"], tuple(entry["at"])) for entry in result["uncovered"])
        self.assertEqual(named, sorted((net, (x, y)) for net, x, y in P_VIAS))   # named as not served, each with the reason
        self.assertTrue(all(entry["reason"].startswith("no plane is laid for its rail: In1.Cu carries") and entry["cut"] is None
                            for entry in result["uncovered"]))
        # a REGION beside that zone is not left to the board: it is shaped in the room the zone leaves (here: none)
        self.assertEqual(regions.left_to_the_board(self.board, regions.rails_of(plan_of(["P"], layer="In1.Cu"))), [])

    def test_a_pour_on_an_outer_layer_alone_keeps_no_rail_and_pcbxs_own_regions_are_no_zones_of_the_board(self):
        self.board.add_zone("P", ["F.Cu"], self.HAND, name="a pour under a regulator")
        self.assertEqual(regions.left_to_the_board(self.board, regions.rails_of(self.plan)), [])
        build(self.board, self.plan, self.rules, self.design)
        self.assertEqual(sorted(zone.net for zone in zones_of(self.board)), ["P", "R"])
        self.assertEqual(regions.left_to_the_board(self.board, regions.rails_of(self.plan)), [])       # with pcbx's own regions

    def test_the_zone_on_the_plans_own_layer_keeps_its_old_sentence(self):
        self.board.add_zone("P", ["In2.Cu"], self.HAND, name="hand drawn")
        left = regions.left_to_the_board(self.board, regions.rails_of(self.plan))
        self.assertEqual([(row["net"], row["carried"], row["on_its_layer"]) for row in left], [("P", ["In2.Cu"], True)])
        result = build(self.board, self.plan, self.rules, self.design)
        self.assertEqual(result["kept"], [{"net": "P", "layer": "In2.Cu", "why": "the board has a zone of this rail on the layer "
                                           "that pcbx did not draw: it is kept as it is"}])

    def test_reach_takes_the_designers_zone_as_the_home_of_a_rail_the_board_carries(self):
        self.board.add_zone("P", ["In1.Cu"], self.HAND, name="hand drawn")      # x 11 .. 19, y 11 .. 13
        build(self.board, self.plan, self.rules, self.design)
        reach = Reach(self.board, self.plan, self.rules, self.design)
        self.assertEqual(sorted(reach.rails), ["P", "R"])
        self.assertEqual((reach.rails["P"]["layer"], reach.rails["P"]["carried"]), ("In2.Cu", ["In1.Cu"]))
        self.assertTrue(reach.ok("P", 15.0, 12.0))                              # inside its designer's zone
        self.assertFalse(reach.ok("P", 15.0, 16.0))                             # free ground of In2.Cu: no region of P comes here
        near = reach.nearest("P", 15.0, 16.0)
        self.assertEqual((round(near[0], 3), round(near[1], 3)), (15.0, 13.0))
        self.assertTrue(reach.ok("R", 15.0, 18.0))                              # a region of pcbx: answered as before

    def test_reach_has_no_answer_for_a_plane_that_is_not_drawn(self):
        self.board.add_zone("A", ["In1.Cu"], self.WHOLE, name="the designer's plane")
        plan = plan_of(["P"], kind="plane", layer="In1.Cu")
        reach = Reach(self.board, plan, self.rules, self.design)
        self.assertEqual(reach.rails, {})
        self.assertFalse(reach.ok("P", 15.0, 15.0))
        self.assertIsNone(reach.nearest("P", 15.0, 15.0))
        self.board.remove(next(zone for zone in self.board.copper_zones if zone.name == "the designer's plane"))
        free = Reach(self.board, plan, self.rules, Rules(self.board, None, None))                     # the same plan on the board
        self.assertEqual(sorted(free.rails), ["P"])                                                     # without that zone: a plane
        self.assertTrue(free.ok("P", 15.0, 15.0))

    def test_a_follow_leaves_a_rail_the_board_carries_out(self):
        self.board.add_zone("P", ["In1.Cu"], self.HAND, name="hand drawn")
        build(self.board, self.plan, self.rules, self.design)                   # R has its region
        before = self.as_drawn("hand drawn")
        result = follow(self.board, self.plan, self.rules, self.design, moved=[{"net": "P"}])
        self.assertEqual([(entry["net"], entry["layer"]) for entry in result["kept"]], [("P", "In2.Cu")])
        self.assertEqual((result["followed"], result["rebuilt"], result["extended"]), ("nothing to do", [], []))
        self.assertEqual([entry for entry in result["uncovered"] if entry["net"] == "P"], [])
        self.assertEqual((zones_of(self.board, "P"), self.as_drawn("hand drawn")), ([], before))

    def test_a_count_of_the_boards_outline_is_not_held_against_copper(self):
        self.assertEqual(regions.NOT_OF_COPPER, ("invalid_outline",))
        self.assertEqual(regions.of_copper({"clearance": 2, "invalid_outline": 1}), ({"clearance": 2}, {"invalid_outline": 1}))
        self.assertEqual(regions.of_copper({"invalid_outline": 3}), ({}, {"invalid_outline": 3}))
        self.assertEqual(regions.of_copper({}), ({}, {}))


class Currents(unittest.TestCase):
    def test_a_branch_is_as_wide_as_the_registry_says_for_its_current(self):
        pads = [("U1", 12.0, 12.0, "P"), ("S1", 18.0, 12.0, "P"), ("S2", 15.0, 17.0, "P")]
        board = four_layer_board(pads, P_VIAS, "currents")
        rules = {"nets": {"P": entry_of(1.0, amps=2.0, pad_amps={"S1.1": 0.5, "S2.1": 0.5})}}
        context = params.Context(board=board, rules=rules)
        result = build(board, plan_of(["P"]), rules, Rules(board, None, None), context=context)
        self.assertEqual(result["uncovered"], [])
        row = result["rails"][0]
        self.assertEqual((row["amps"], row["covered"]), (2.0, 3))
        half_amp = max(rules_module.width_for(rules, "P", "In2.Cu", 0.5), 0.4)      # never below the rail's least width (0.4 mm)
        one_amp = max(rules_module.width_for(rules, "P", "In2.Cu", 1.0), 0.4)
        self.assertLess(half_amp, 1.0)                                      # a sink's branch is thinner than the rail's 2 A
        self.assertIn(row["widest_mm"], (round(half_amp, 4), round(one_amp, 4)))    # two branches from the source, or one that carries both
        asked = [record for record in context.records() if record.key == "region.width"]
        self.assertTrue(asked)
        self.assertTrue(all(record.origin == "calculated" and "IPC-2152" in record.reason for record in asked))
        self.assertEqual(params.problems(context.records()), [])

    def test_a_neck_is_judged_against_what_the_current_alone_asks(self):
        """B-203 (F2-3, D-025): the table KiCad's fill is measured against (`widths`) holds, for every current that
        flows in the rail, what IPC-2152 ALONE asks for it (`region.neck_width`) - without the least width of the
        net's conductors, which `region.width`, the width a piece is DRAWN with, keeps. Nothing is drawn by it."""
        from pcbx.rules import ipc2152
        pads = [("U1", 12.0, 12.0, "P"), ("S1", 18.0, 12.0, "P"), ("S2", 15.0, 17.0, "P")]
        rules = {"nets": {"P": entry_of(1.0, amps=2.0, pad_amps={"S1.1": 0.05, "S2.1": 0.05})}}
        board = four_layer_board(pads, P_VIAS, "neck_width")
        context = params.Context(board=board, rules=rules)
        result = build(board, plan_of(["P"]), rules, Rules(board, None, None), context=context)
        row = result["rails"][0]
        table = {amps: width for amps, width in row["widths"]}
        alone = ipc2152.width_mm(0.05, 10.0, 35.0, 1.6, None, None, "revised")["width_mm"]
        expected = round(math.ceil(float(alone) / 0.01 - 1e-9) * 0.01, 4)
        self.assertEqual(table[0.05], expected)                               # IPC-2152 alone, rounded up to 0.01 mm
        self.assertLess(table[0.05], 0.2)                                     # ... below the project's least track width (0.2 mm),
        self.assertGreaterEqual(rules_module.width_for(rules, "P", "In2.Cu", 0.05), 0.2)     # which what is DRAWN keeps
        self.assertEqual([(end["amps"], end["assumed"]) for end in row["ends"]], [(0.05, False), (0.05, False)])
        asked = [record for record in context.records() if record.key == "region.neck_width"]
        self.assertTrue(asked)
        self.assertTrue(all("IPC-2152 alone" in record.reason for record in asked if record.origin == "calculated"))
        self.assertEqual(params.problems(context.records()), [])
        # what is DRAWN does not read it: a branch of 0.05 A is as wide as the rail's least width (0.4 mm), as before
        self.assertEqual((row["widest_mm"], row["neck_mm"], result["uncovered"]), (0.4, None, []))

    def test_the_width_a_neck_needs_rises_with_the_current_and_stops_at_the_nets_whole(self):
        from pcbx.power import values
        rules = {"nets": {"P": entry_of(1.0, amps=2.0), "Q": entry_of(0.4)}}
        board = four_layer_board([], P_VIAS, "neck_values")
        context = params.Context(board=board, rules=rules)

        def neck(net: str, amps: float) -> float:
            return float(values.number("region.neck_width", context, net=net, layer="In2.Cu", amps=amps))
        self.assertLess(neck("P", 0.5), neck("P", 2.0))
        self.assertEqual(neck("P", 5.0), neck("P", 2.0))                      # never above what the net's whole current asks
        self.assertEqual((neck("P", 0.0), neck("Q", 1.0)), (0.0, 0.0))        # no current through it / none known: nothing is asked


class Uncovered(unittest.TestCase):
    def setUp(self):
        vias = [("P", 12.0, 12.0), ("P", 14.0, 12.0), ("P", 17.5, 17.5)]
        self.board = four_layer_board(OTHERS, vias, "ring")
        for start, end in (((16.5, 16.5), (18.5, 16.5)), ((18.5, 16.5), (18.5, 18.5)), ((18.5, 18.5), (16.5, 18.5)),
                           ((16.5, 18.5), (16.5, 16.5))):                   # copper of another net all round the third via
            self.board.add_track("WALL", "In2.Cu", start, end, 0.2)
        self.design = Rules(self.board, None, None)
        self.rules = {"nets": {"P": entry_of()}}
        self.plan = plan_of(["P"])

    def test_a_via_no_region_can_reach_is_named_with_its_cut(self):
        result = build(self.board, self.plan, self.rules, self.design)
        self.assertEqual([(entry["net"], entry["name"]) for entry in result["uncovered"]], [("P", "via@17.5,17.5")])
        entry = result["uncovered"][0]
        self.assertIn("no way", entry["reason"])
        cut = entry["cut"]
        self.assertEqual((cut["layer"], cut["between"], cut["open"]), ("In2.Cu", ["net:WALL"], False))
        self.assertEqual((cut["needed_mm"], cut["room_mm"]), (0.8, 0.0))    # 0.4 mm of copper with 0.2 mm on each side; through copper
        self.assertEqual(result["rails"][0]["covered"], 2)
        zone = zones_of(self.board, "P")[0]
        self.assertTrue(zone.outline.contains(Point(14.0, 12.0)))
        self.assertFalse(zone.outline.contains(Point(17.5, 17.5)))

    def test_reach_says_where_a_via_can_still_be_joined(self):
        build(self.board, self.plan, self.rules, self.design)
        reach = Reach(self.board, self.plan, self.rules, self.design)
        self.assertTrue(reach.ok("P", 13.0, 12.0))                          # in its region
        self.assertTrue(reach.ok("P", 13.0, 15.0))                          # free ground that hangs on it
        self.assertFalse(reach.ok("P", 17.5, 17.0))                         # in the pocket the other net closes
        self.assertFalse(reach.ok("P", 17.5, 16.5))                         # on that net's copper
        self.assertFalse(reach.ok("WALL", 13.0, 15.0))                      # no rail of the plan
        near = reach.nearest("P", 17.5, 17.0)
        self.assertTrue(reach.ok("P", *near))
        self.assertGreater(Point(near).distance(Point(17.5, 17.0)), 0.5)    # outside the pocket


class Margins(unittest.TestCase):
    """B-213 (switch V2-REGION-MARGIN): the MARGIN of a region is a zone of its own - `pcbx region <net> margin`, the
    same net and layer, over the lean region - grown into the room no rail needs. The lean region is not touched;
    `follow` takes the margins off first and grows them again last."""
    BOTH = f"{SWITCH},{regions.MARGIN_SWITCH}"
    RAILS = [{"net": "P", "layer": "In2.Cu", "as": "region"}, {"net": "R", "layer": "In2.Cu", "as": "region"}]

    def setUp(self):
        self.board = four_layer_board(OTHERS, P_VIAS + R_VIAS, "margins")
        self.design = Rules(self.board, None, None)
        self.rules = {"nets": {"P": entry_of(), "R": entry_of()}}
        self.plan = plan_of(["P", "R"])
        self.context = params.Context(board=self.board, rules=self.rules)
        build(self.board, self.plan, self.rules, self.design, context=self.context)

    def lean(self, net: str):
        return next(zone for zone in self.board.copper_zones if (zone.name or "") == f"pcbx region {net}")

    def margins(self, net=None):
        return [zone for zone in self.board.copper_zones
                if (zone.name or "").endswith(" margin") and (net is None or zone.net == net)]

    def grow(self, wanted):
        """`_margins` on the board as it stands, as `follow` calls it: from the lean outlines of the two rails."""
        fields = regions._fields(self.board, self.design, self.rules, self.RAILS, None, self.context)
        planned = {rail["net"]: regions._planner_rail(self.board, fields, self.rules, rail, self.context)[0] for rail in self.RAILS}
        gap = max(float(rail.clearance) for rail in planned.values()) + 3 * fields.grid.step
        shapes = {net: self.lean(net).outline for net in ("P", "R")}
        rows = regions._margins(self.board, fields.grid, "In2.Cu", ["P", "R"], planned, shapes, wanted, gap,
                                {net: int(self.lean(net).priority) for net in ("P", "R")}, self.context)
        return rows, shapes, gap, fields.grid.step

    def test_a_rail_that_is_wanted_grows_a_zone_of_its_own_and_keeps_clear_of_the_other_rail(self):
        rows, shapes, gap, step = self.grow(["P"])
        self.assertEqual([(row["net"], row["layer"], row["margin"], row["limit_mm"]) for row in rows], [("P", "In2.Cu", True, 0.5)])
        self.assertEqual([zone.name for zone in self.margins()], ["pcbx region P margin"])       # R was not wanted: it stands as it is
        zone = self.margins("P")[0]
        self.assertTrue(zone.outline.buffer(1.5 * step).contains(shapes["P"]))      # the lean region lies in it: one piece of fill
        self.assertGreater(rows[0]["grown_mm2"], 0.0)
        self.assertGreater(zone.outline.area, shapes["P"].area)
        self.assertGreaterEqual(zone.outline.distance(shapes["R"]), gap - step - 1e-6)     # clear of the other rail by construction
        self.assertTrue(self.lean("P").outline.equals(shapes["P"]))                 # the lean region is not touched
        self.assertEqual(int(zone.priority), int(self.lean("P").priority) + regions.MARGIN_PRIORITY)
        self.assertEqual(self.grow([])[0], [])                                      # nobody is wanted: nothing is laid

    def test_a_build_lays_a_margin_only_where_a_neck_is_below_and_takes_an_old_one_off(self):
        self.assertFalse(regions.margins_on())
        with mock.patch.dict(os.environ, {"PCBX_TRY": self.BOTH}):
            self.assertTrue(regions.margins_on())
            self.grow(["P"])                                                        # as if an earlier build had laid one
            self.assertEqual(len(self.margins("P")), 1)
            result = build(self.board, self.plan, self.rules, self.design)          # no neck of this board is below: none again
        self.assertEqual(self.margins(), [])                                        # ... and the old one went with its region
        self.assertEqual([zone for zone in result["zones"] if zone.get("margin")], [])
        self.assertTrue(all("margin_mm2" not in row for row in result["rails"]))

    def test_with_the_switch_the_regions_are_numbered_two_apart_and_a_margins_number_is_its_own(self):
        """MEASURED with KiCad (scratch\\b213\\two_zones_scene.py, 2026-12-10): zones that cross want distinct priorities
        (equal: KiCad's error `zones_intersect`); a margin BELOW its region is filled with it as one piece and the
        lean region keeps its whole fill. So that the number below a region is its margin's alone on the layer, the
        build numbers the regions two apart while the switch is on - and one apart, as ever, while it is off."""
        self.assertEqual(regions.MARGIN_PRIORITY, -1)
        plain = sorted(int(self.lean(net).priority) for net in ("P", "R"))
        self.assertEqual(plain[1] - plain[0], 1)
        with mock.patch.dict(os.environ, {"PCBX_TRY": self.BOTH}):
            build(self.board, self.plan, self.rules, self.design)
        apart = sorted(int(self.lean(net).priority) for net in ("P", "R"))
        self.assertEqual(apart[1] - apart[0], 2)
        taken = {int(zone.priority or 0) for zone in self.board.copper_zones if "In2.Cu" in zone.layers}
        for net in ("P", "R"):
            self.assertNotIn(int(self.lean(net).priority) + regions.MARGIN_PRIORITY, taken)
            self.assertGreaterEqual(int(self.lean(net).priority) + regions.MARGIN_PRIORITY, 0)

    def test_follow_takes_the_margins_off_first_and_grows_them_again_last(self):
        self.grow(["P"])
        margin_before = self.margins("P")[0].uuid
        lean_before = self.lean("P").outline
        with mock.patch.dict(os.environ, {"PCBX_TRY": self.BOTH}):
            still = follow(self.board, self.plan, self.rules, self.design)
            self.assertEqual(still["followed"], "nothing to do")
            self.assertEqual([zone.uuid for zone in self.margins("P")], [margin_before])     # as it came: the margin stands
            via = next(via for via in self.board.vias if via.net == "P" and (via.x, via.y) == (18.0, 12.0))
            self.board.remove(via)
            self.board.add_via("P", (18.0, 14.5), 0.6, 0.3)
            result = follow(self.board, self.plan, self.rules, Rules(self.board, None, None))
        self.assertEqual((result["followed"], result["margins"]["taken_off"], result["margins"]["again"]), ("rails", ["P"], ["P"]))
        self.assertEqual(len(self.margins("P")), 1)
        self.assertNotEqual(self.margins("P")[0].uuid, margin_before)               # grown again, from the region as it stands now
        self.assertTrue(self.lean("P").outline.buffer(1e-6).contains(lean_before))  # the LEAN region gave up nothing: its tolerance
        self.assertTrue(self.lean("P").outline.buffer(0.02).contains(Point(18.0, 14.5).buffer(0.3)))     # ... and came to the via
        self.assertEqual([row["net"] for row in result["zones"] if row.get("margin")], ["P"])

    def test_without_the_switch_follow_is_what_it_was(self):
        self.grow(["P"])                                                            # a margin on the board, and the switch off
        with mock.patch.object(regions, "_follow_lean", return_value={"followed": "nothing to do"}) as lean:
            self.assertEqual(follow(self.board, self.plan, self.rules, self.design), {"followed": "nothing to do"})
        self.assertEqual(lean.call_count, 1)
        self.assertEqual(len(self.margins("P")), 1)                                 # nobody took it off

    def test_the_judge_names_the_margins_that_kicads_errors_name(self):
        self.grow(["P"])
        margin = self.margins("P")[0]
        report = {"violations": [
            {"type": "connection_width", "severity": "error", "items": [{"uuid": margin.uuid, "description": "Zone"}]},
            {"type": "connection_width", "severity": "error",      # by its name in the item's text, the lean zone beside it
             "items": [{"description": "Zone 'pcbx region P' [P] on In2.Cu, priority 4"},
                       {"description": "Zone 'pcbx region P margin' [P] on In2.Cu, priority 3"}]},
            {"type": "clearance", "severity": "error", "items": [{"description": "Zone 'pcbx region P' [P] on In2.Cu"}]},
            {"type": "starved_thermal", "severity": "warning", "items": [{"uuid": margin.uuid}]},
            {"type": "clearance", "severity": "error", "excluded": True, "items": [{"uuid": margin.uuid}]}]}
        self.assertEqual(regions._margins_named(report, self.board), {"P": {"connection_width": 2}})
        self.assertEqual(regions._margins_named({"violations": report["violations"][2:]}, self.board), {})   # the lean region alone,
        self.board.remove(margin)                                                   # a warning, an excluded finding: none
        self.assertEqual(regions._margins_named(report, self.board), {})            # no margin on the board: nothing is named

    def test_a_margin_that_kicad_names_in_an_error_is_taken_off_and_the_board_is_judged_again(self):
        """CHECKER-2, 2026-12-10: thunderscope without its own rail zones - the margin of +VUSB was filled with six
        connections under the board's minimum connection width (KiCad's `connection_width` 0 -> 6). `follow` had the
        rule, `build` had not."""
        rows = self.grow(["P"])[0]
        lean = self.lean("P").outline
        result = {"zones": [{"net": "P", "layer": "In2.Cu", "uuid": self.lean("P").uuid}] + rows,
                  "rails": [{"net": "P", "layer": "In2.Cu", "as": "region", "margin_mm2": rows[0]["grown_mm2"], "grow_limit_mm": 0.5},
                            {"net": "R", "layer": "In2.Cu", "as": "region"}],
                  "judge": {"filled_by": "kicad", "errors_by_type": {"connection_width": 6, "solder_mask_bridge": 1}, "unconnected": 6,
                            "errors_before": {"solder_mask_bridge": 1}, "unconnected_before": 77,
                            "errors_new": {"connection_width": 6}, "margin_errors": {"P": {"connection_width": 6}}}}
        again = {"filled_by": "kicad", "errors_by_type": {"solder_mask_bridge": 1, "invalid_outline": 9}, "unconnected": 8}
        with mock.patch.object(regions, "judge", return_value=again) as judge:
            regions._refused_margins_off("project", self.board, "work", result)
        judge.assert_called_once_with("project", self.board, "work", result, before=False)
        self.assertEqual(self.margins(), [])                                        # the margin is off the board ...
        self.assertTrue(self.lean("P").outline.equals(lean))                        # ... and the lean region is what it was
        self.assertEqual([row["net"] for row in result["zones"]], ["P"])
        self.assertEqual([row for row in result["zones"] if row.get("margin")], [])
        self.assertEqual((result["rails"][0]["margin_mm2"], result["rails"][0]["margin_refused"]), (0.0, {"connection_width": 6}))
        self.assertNotIn("margin_refused", result["rails"][1])
        self.assertIs(result["judge"], again)                                       # KiCad's reading of the board as it stands
        self.assertEqual((again["errors_before"], again["unconnected_before"], again["errors_new"], again["errors_not_theirs"]),
                         ({"solder_mask_bridge": 1}, 77, {}, {"invalid_outline": 9}))
        self.assertEqual(result["margins"], {
            "taken_off": ["P"], "refused": {"P": {"connection_width": 6}},
            "with_them": {"errors_by_type": {"connection_width": 6, "solder_mask_bridge": 1}, "unconnected": 6}, "rounds": 1,
            "said": "the margin of P is not laid: with it KiCad's DRC finds connection_width (6)"})

    def test_a_margin_no_error_names_stands_and_nothing_is_judged_again(self):
        rows = self.grow(["P"])[0]
        result = {"zones": list(rows), "rails": [{"net": "P", "layer": "In2.Cu", "as": "region", "margin_mm2": 1.0}],
                  "judge": {"filled_by": "kicad", "errors_by_type": {"solder_mask_bridge": 1}, "unconnected": 0}}
        before = json.dumps(result, sort_keys=True)
        unfilled = {"zones": list(rows), "rails": [], "judge": {"filled_by": None, "said": "not filled"}}
        with mock.patch.object(regions, "judge") as judge:
            regions._refused_margins_off("project", self.board, "work", result)
            regions._refused_margins_off(None, self.board, None, unfilled)
        judge.assert_not_called()
        self.assertEqual(json.dumps(result, sort_keys=True), before)                # no key more, no row less
        self.assertNotIn("margins", unfilled)
        self.assertEqual(len(self.margins("P")), 1)

    def test_after_two_rounds_every_margin_left_goes(self):
        """Each round is one more fill and check of the whole board: the rails KiCad names lose their margins twice,
        then the rest goes with them (MARGIN_ROUNDS)."""
        self.assertEqual(regions.MARGIN_ROUNDS, 2)
        rows = [{"net": net, "layer": "In2.Cu", "margin": True, "uuid": f"margin of {net}"} for net in "ABCD"]
        result = {"zones": list(rows), "rails": [{"net": net, "layer": "In2.Cu", "as": "region", "margin_mm2": 2.0} for net in "ABCD"],
                  "judge": {"filled_by": "kicad", "errors_by_type": {"connection_width": 1}, "unconnected": 0,
                            "margin_errors": {"A": {"connection_width": 1}}}}
        answers = [{"errors_by_type": {"clearance": 2}, "margin_errors": {"B": {"clearance": 2}}},
                   {"errors_by_type": {"connection_width": 3}, "margin_errors": {"C": {"connection_width": 3}}},
                   {"errors_by_type": {}}]
        standing = []

        def judged(_project, _board, _work, told, before):
            standing.append("".join(row["net"] for row in told["zones"]))
            return answers[len(standing) - 1]
        with mock.patch.object(regions, "judge", side_effect=judged):
            regions._refused_margins_off("project", self.board, "work", result)
        self.assertEqual(standing, ["BCD", "CD", ""])                              # A, then B, then C and D with it
        self.assertEqual(result["margins"]["taken_off"], ["A", "B", "C", "D"])
        self.assertEqual(result["margins"]["refused"], {"A": {"connection_width": 1}, "B": {"clearance": 2},
                                                        "C": {"connection_width": 3}, "D": {}})
        self.assertEqual(result["margins"]["rounds"], 3)
        self.assertIn("the margin of D is not laid: it went with the rest after 2 rounds", result["margins"]["said"])
        self.assertEqual([row["margin_mm2"] for row in result["rails"]], [0.0] * 4)
        self.assertIs(result["judge"], answers[2])

    def test_build_asks_for_the_take_off_after_its_judge(self):
        order = []
        judged = {"filled_by": "kicad", "rails": {}}
        with mock.patch.dict(os.environ, {"PCBX_TRY": self.BOTH}), \
                mock.patch.object(regions, "judge", side_effect=lambda *_a, **_k: order.append("judge") or judged), \
                mock.patch.object(regions, "_refused_margins_off", side_effect=lambda *_a: order.append("take-off")) as off:
            result = build(self.board, self.plan, self.rules, self.design, project="project", work="work", context=self.context)
        self.assertEqual(order, ["judge", "take-off"])
        self.assertEqual(off.call_args[0][:3], ("project", self.board, "work"))
        self.assertIs(off.call_args[0][3], result)


class Follow(unittest.TestCase):
    """B-204: a region FOLLOWS its vias and gives up no copper. A rail that has its region keeps it; a terminal that
    stands outside gets a corridor from the region as it stands; another rail's region gives way only where it has
    the copper to spare, and what a cut takes off it is joined to it again."""

    def setUp(self):
        self.board = four_layer_board(OTHERS, P_VIAS + R_VIAS, "follow")
        self.design = Rules(self.board, None, None)
        self.rules = {"nets": {"P": entry_of(), "R": entry_of()}}
        self.plan = plan_of(["P", "R"])
        build(self.board, self.plan, self.rules, self.design)

    def move(self, net: str, old, new):
        via = next(via for via in self.board.vias if via.net == net and (via.x, via.y) == tuple(old))
        self.board.remove(via)
        self.board.add_via(net, tuple(new), 0.6, 0.3)
        self.design = Rules(self.board, None, None)

    def holds(self, net: str, x: float, y: float) -> bool:
        return zones_of(self.board, net)[0].outline.buffer(0.02).contains(Point(x, y).buffer(0.3))

    def test_after_a_via_moved_its_region_reaches_it_and_what_stood_stays(self):
        board, plan, rules = self.board, self.plan, self.rules
        r_before = zones_of(board, "R")[0].uuid
        p_before = zones_of(board, "P")[0].outline
        self.assertEqual(follow(board, plan, rules, self.design)["followed"], "nothing to do")
        self.move("P", (18.0, 12.0), (18.0, 14.5))
        result = follow(board, plan, rules, self.design)
        self.assertEqual((result["followed"], result["rebuilt"], result["uncovered"], result["stood"]), ("rails", [], [], []))
        self.assertEqual([(entry["net"], entry["name"], entry["through"], entry["necked"]) for entry in result["extended"]],
                         [("P", "via@18,14.5", [], False)])
        self.assertEqual(result["extended"][0]["width_mm"], result["extended"][0]["needed_mm"])
        self.assertEqual(len(zones_of(board, "P")), 1)                      # laid again, not twice
        self.assertTrue(self.holds("P", 18.0, 14.5))                        # the region came to the via
        for _net, x, y in P_VIAS[:1] + P_VIAS[2:]:
            self.assertTrue(self.holds("P", x, y), (x, y))                  # ... and holds what it held
        now = zones_of(board, "P")[0].outline
        self.assertTrue(now.buffer(1e-6).contains(p_before))                # NOTHING that stood was given up (the old lobe too)
        self.assertLess(now.area - p_before.area, 3.0)                      # a corridor was added, not a new region
        self.assertEqual(zones_of(board, "R")[0].uuid, r_before)            # the other rail's zone is the same object
        self.assertEqual(result["follow"]["bare_before"], {"P": ["via@18,14.5"]})
        self.assertEqual(follow(board, plan, rules, self.design)["followed"], "nothing to do")
        named = follow(board, plan, rules, self.design, moved=[{"net": "R", "from": [12.0, 18.0], "to": [12.0, 18.0]}])
        self.assertEqual((named["followed"], named["rebuilt"], named["extended"]), ("nothing to do", [], []))    # named, and nothing stands outside

    def test_apply_false_leaves_the_board_as_it_came(self):
        self.move("P", (18.0, 12.0), (18.0, 14.5))
        before = [(zone.uuid, list(zone.outline_pts[0])) for zone in zones_of(self.board)]
        result = follow(self.board, self.plan, self.rules, self.design, apply=False)
        self.assertEqual(result["followed"], "rails")
        self.assertEqual([(zone.uuid, list(zone.outline_pts[0])) for zone in zones_of(self.board)], before)

    def test_a_rail_without_a_region_is_built_among_the_others_as_they_stand(self):
        board = four_layer_board(OTHERS, P_VIAS + R_VIAS, "follow_new")
        design = Rules(board, None, None)
        rules = {"nets": {"P": entry_of(), "R": entry_of()}}
        build(board, plan_of(["P"]), rules, design)                         # R has no region yet
        p_before = zones_of(board, "P")[0].uuid
        result = follow(board, plan_of(["P", "R"]), rules, design)
        self.assertEqual((result["followed"], result["rebuilt"], result["extended"], result["uncovered"]), ("rails", ["R"], [], []))
        self.assertEqual(zones_of(board, "P")[0].uuid, p_before)
        self.assertEqual(len(zones_of(board, "R")), 1)

    def wall(self, *pieces):
        for start, end in pieces:
            self.board.add_track("WALL", "In2.Cu", start, end, 0.2)
        self.design = Rules(self.board, None, None)

    def crossing(self, walls):
        """P's region lies along the top (y = 12), R's between its two vias along y = 18; a new via of P comes below
        R's region, at 15, 19.2 - and copper of another net closes the ways round R's region that `walls` names."""
        board = four_layer_board(OTHERS, [("P", 12.0, 12.0), ("P", 18.0, 12.0)] + R_VIAS, "cross")
        self.board, self.design = board, Rules(board, None, None)
        self.plan, self.rules = plan_of(["P", "R"]), {"nets": {"P": entry_of(), "R": entry_of()}}
        build(board, self.plan, self.rules, self.design)
        self.wall(*walls)
        board.add_via("P", (15.0, 19.2), 0.6, 0.3)
        self.design = Rules(board, None, None)

    def test_a_region_in_the_way_gives_way_and_is_joined_again(self):
        """Left and right of R's region the way is closed: P's corridor can only cross it. That cuts R's region in
        two - the half that is cut off is joined to the other again by a way of R's own, round P's copper (the long
        way round P's region: there is no other)."""
        self.crossing([((10.6, 18.0), (11.3, 18.0)), ((18.7, 18.0), (19.4, 18.0))])
        r_before = zones_of(self.board, "R")[0].outline
        result = follow(self.board, self.plan, self.rules, self.design)
        self.assertEqual((result["followed"], result["uncovered"], result["stood"]), ("rails", [], []), result["follow"])
        entry = result["extended"][0]
        self.assertEqual((entry["net"], entry["name"], entry["through"]), ("P", "via@15,19.2", ["R"]))
        self.assertEqual([(again["net"], again["width_mm"]) for again in entry["rejoined"]], [("R", entry["needed_mm"])])
        self.assertTrue(self.holds("P", 15.0, 19.2))
        for _net, x, y in R_VIAS:
            self.assertTrue(self.holds("R", x, y), (x, y))                  # R holds both its vias: nothing was given up
        p_now, r_now = zones_of(self.board, "P")[0].outline, zones_of(self.board, "R")[0].outline
        self.assertGreaterEqual(p_now.distance(r_now), 0.2 - 1e-6)          # a clearance apart
        self.assertEqual((p_now.geom_type, r_now.geom_type), ("Polygon", "Polygon"))
        self.assertFalse(r_now.equals(r_before))

    def test_a_region_that_cannot_give_way_is_not_cut_and_the_via_is_named(self):
        """... and with the ways round P's own region closed as well, R's cut-off via cannot be joined again: R gives up
        nothing, P's new via stays bare and is named with the reason; no zone is touched."""
        self.crossing([((10.6, 18.0), (11.3, 18.0)), ((18.7, 18.0), (19.4, 18.0)),
                       ((10.6, 12.0), (11.3, 12.0)), ((18.7, 12.0), (19.4, 12.0))])
        before = [(zone.net, zone.uuid) for zone in zones_of(self.board)]
        result = follow(self.board, self.plan, self.rules, self.design)
        self.assertEqual((result["followed"], result["extended"], result["rebuilt"]), ("kept", [], []))
        self.assertEqual([(entry["net"], entry["name"]) for entry in result["uncovered"]], [("P", "via@15,19.2")])
        self.assertIn("R cannot spare", result["uncovered"][0]["reason"])
        self.assertEqual([(zone.net, zone.uuid) for zone in zones_of(self.board)], before)


class Spares(unittest.TestCase):
    """`_spares`: a region has the copper to spare where, at every width up to what its whole current asks, the same
    terminals hang together as before - no neck between two of them gets narrower than its current needs."""

    def setUp(self):
        from shapely.geometry import box
        self.body = box(0.0, 0.0, 10.0, 4.0).union(box(10.0, 1.0, 14.0, 3.0)).union(box(14.0, 0.0, 24.0, 4.0))   # a neck 2 mm wide
        self.spots = [(Point(2.0, 2.0), 0.3), (Point(22.0, 2.0), 0.3)]
        self.box = box

    def test_copper_no_terminal_needs_can_go(self):
        after = self.body.difference(self.box(0.0, 3.5, 10.0, 4.0))          # a strip off the wide part, away from the neck
        self.assertTrue(regions._spares(self.body, after, self.spots, regions._widths_of(0.2, 2.0)))
        self.assertTrue(regions._spares(self.body, after, self.spots, regions._widths_of(0.2, 3.0)))

    def test_a_neck_that_gets_narrower_than_the_current_needs_cannot(self):
        after = self.body.difference(self.box(11.0, 2.0, 13.0, 3.0))         # the neck from 2 mm to 1 mm
        self.assertTrue(regions._spares(self.body, after, self.spots, regions._widths_of(0.2, 0.8)))     # its current asks 0.8 mm: spared
        self.assertFalse(regions._spares(self.body, after, self.spots, regions._widths_of(0.2, 1.6)))    # ... 1.6 mm: not
        cut = self.body.difference(self.box(11.0, 0.0, 13.0, 4.0))           # the neck cut through
        self.assertFalse(regions._spares(self.body, cut, self.spots, regions._widths_of(0.2, 0.2)))

    def test_the_widths_asked_run_from_what_the_fill_keeps_to_what_the_current_asks(self):
        self.assertEqual(regions._widths_of(0.2, 0.2), [0.2])
        self.assertEqual(regions._widths_of(0.2, 1.0), [0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0])
        self.assertEqual(regions._widths_of(0.25, 0.1), [0.25])               # never below what the fill keeps


# --------------------------------------------------------------------------------------------- with KiCad's own fill
def board_scene(name: str, work: Path):
    """A board of the registry as the feature test takes it: a working copy of its project, the zones of the plan's
    rails taken off the inner layers and every zone off the layer of a plane (the vias stay where the designer put
    them), pcbx's rules in force.
    -> (the project in force, board, plan, rules, design)"""
    from pcbx import classify, layerplan, power
    from pcbx.project import Project
    from pcbx.rules import currents
    entry = next(item for item in json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8")) if item["name"] == name)
    work.mkdir(parents=True, exist_ok=True)
    (work / ".pcbx_run").write_text("a test's run folder\n", encoding="utf-8")
    project = Project.open(ROOT / entry["pcb"]).copy_to(work / "work")
    board = project.board()
    classes = classify.classify_nets(project)
    amps = currents.estimate(project, classes)
    plan = power.layers(project, classes, amps)
    rails = [rail for rail in plan["rails"] if rail["as"] in ("region", "plane")]
    inner = set(list(board.copper_layers)[1:-1])
    planes = {rail["layer"] for rail in rails if rail["as"] == "plane"}
    for zone in list(board.copper_zones):                 # THE PLAN IS MEASURED ON A BOARD WITHOUT THESE ZONES (B-316: with
        if zone.is_rule_area:                             # them `build` keeps the board's own - TheBoardsOwnZonesStand)
            continue
        its_own = any(zone.net == rail["net"] and (rail["layer"] in zone.layers or inner & set(zone.layers)) for rail in rails)
        if its_own or planes & set(zone.layers):          # a rail's own zones on the inner layers; any zone on a plane's layer
            board.remove(zone)
    rules = rules_module.derive(project, classes, amps, plan=layerplan.plan(project, classes))
    rules_module.emit(project, rules)
    in_force = Project.open(project.pcb_path)
    return in_force, board, plan, rules, Rules(board, in_force.pro, in_force.dru)


@unittest.skipIf(QUICK, "PCBX_QUICK=1: KiCad's fill of three boards takes minutes")
class Filled(unittest.TestCase):
    """The feature test `power region under every via` on KiCad's OWN fill (F2-2's acceptance), on three boards of the
    registry with the designer's supply zones taken off their layers and his vias left where they stand: the owner's
    H743 (six rails share In3.Cu as regions), video_4layer and royalblue54l_feather (one rail each, a plane).
    WHAT IS HELD: KiCad's DRC finds no error the board did not have; a region is one piece and no piece of a plane is
    without a terminal; every via of a rail stands in KiCad's fill of its zone or is NAMED in `uncovered`; on the two
    planes that is every via with no open connection left; on the H743 at least nine tenths of the 97 vias - its
    designer's own six regions hold 76 of 95 (the others hang on tracks of other layers; measured 2026-12-07,
    work/BUILDER-B/scratch/b202_designer_probe.py) - and after a via moved its region follows it."""
    BOARDS = ("h743_fc", "video_4layer", "royalblue54l_feather")
    PLANES = ("video_4layer", "royalblue54l_feather")

    @classmethod
    def setUpClass(cls):
        cls.made = {}
        for name in cls.BOARDS:
            work = TMP / f"filled_{name}"
            project, board, plan, rules, design = board_scene(name, work)
            result = build(board, plan, rules, design, project=project, work=work / "kicad", before=True)
            cls.made[name] = {"project": project, "board": board, "plan": plan, "rules": rules, "design": design,
                              "result": result, "work": work}

    def judged(self, name: str) -> dict:
        return self.made[name]["result"]["judge"]

    def test_kicad_finds_no_error_the_board_did_not_have(self):
        for name in self.BOARDS:
            judged = self.judged(name)
            self.assertEqual(judged["filled_by"], "kicad", name)
            self.assertEqual(judged["errors_new"], {}, (name, judged["errors_by_type"], judged["errors_before"]))

    def test_a_region_is_one_piece_and_no_piece_of_a_plane_is_without_a_terminal(self):
        for name in self.BOARDS:
            made = self.made[name]
            filled = Board.load(self.judged(name)["board"])
            for rail in made["result"]["rails"]:
                net, layer = rail["net"], rail["layer"]
                zone = next((zone for zone in filled.copper_zones if zone.net == net and (zone.name or "") == f"pcbx region {net}"), None)
                if zone is None:
                    self.assertEqual(rail["covered"], 0, (name, net))        # no second terminal was joined: no zone, and said
                    continue
                fill = zone.fill(layer)
                pieces = list(getattr(fill, "geoms", [fill]))
                if rail["as"] == "region":
                    self.assertEqual(len(pieces), 1, (name, net))
                listed = terminals(filled, net, layer, {})
                for piece in pieces:                                         # KiCad drops an island; what it keeps holds a terminal
                    self.assertTrue(any(piece.distance(Point(terminal["at"])) <= terminal["radius_mm"] + 1e-3 for terminal in listed),
                                    (name, net, round(piece.area, 3)))

    def test_every_via_of_a_rail_stands_in_kicads_fill_or_is_named(self):
        for name in self.BOARDS:
            result, judged = self.made[name]["result"], self.judged(name)
            for net, measured in judged["rails"].items():
                self.assertEqual(measured["in_fill"] + len(measured["outside"]), measured["terminals"], (name, net))
                named = sorted(entry["name"] for entry in result["uncovered"] if entry["net"] == net)
                self.assertEqual(sorted(terminal["name"] for terminal in measured["outside"]), named, (name, net))
            for entry in result["uncovered"]:
                self.assertTrue(entry["reason"], (name, entry["name"]))

    def test_on_a_plane_every_via_is_in_the_fill_and_nothing_stays_open(self):
        for name in self.PLANES:
            result, judged = self.made[name]["result"], self.judged(name)
            self.assertTrue(result["rails"], name)
            self.assertEqual(result["uncovered"], [], name)
            for net, measured in judged["rails"].items():
                self.assertEqual((measured["in_fill"], measured["outside"]), (measured["terminals"], []), (name, net))
                self.assertGreater(measured["terminals"], 1, (name, net))
            self.assertEqual(sum(judged["unconnected_on_rails"].values()), 0, (name, judged["unconnected_on_rails"]))

    def test_on_the_h743_six_rails_share_one_layer(self):
        result, judged = self.made["h743_fc"]["result"], self.judged("h743_fc")
        with_zone = [rail for rail in result["rails"] if rail["covered"]]
        self.assertGreaterEqual(len(with_zone), 6)
        self.assertEqual({rail["layer"] for rail in with_zone}, {"In3.Cu"})
        terminals_all = sum(measured["terminals"] for measured in judged["rails"].values())
        in_fill = sum(measured["in_fill"] for measured in judged["rails"].values())
        self.assertGreaterEqual(terminals_all, 95)
        self.assertGreaterEqual(in_fill, 0.9 * terminals_all, judged["rails"])              # measured 92 of 97; the designer's regions 76 of 95
        self.assertLessEqual(sum(judged["unconnected_on_rails"].values()), 3, judged["unconnected_on_rails"])
        for entry in result["uncovered"]:                                    # what stays bare says why, and where it has a cut: where
            self.assertTrue(entry["reason"], entry["name"])
            if entry["cut"] is not None:
                self.assertTrue({"at", "room_mm", "needed_mm", "between"} <= set(entry["cut"]), entry["name"])

    def test_after_a_via_moved_its_region_follows_it(self):
        from pcbx.route.exact import Exact
        made = self.made["h743_fc"]
        board, plan, rules, design, project = made["board"], made["plan"], made["rules"], made["design"], made["project"]
        judged = self.judged("h743_fc")
        whole = sorted((net for net, measured in judged["rails"].items() if measured["terminals"] > 2 and not measured["outside"]),
                       key=lambda net: (judged["rails"][net]["terminals"], net))
        self.assertTrue(whole, "no rail of the H743 has all its vias in its region")
        reach = Reach(board, plan, rules, design)
        exact = Exact(board, design)
        moved = None
        for net in whole:
            layer = judged["rails"][net]["layer"]
            zone = next(zone for zone in board.copper_zones if zone.net == net and (zone.name or "") == f"pcbx region {net}")
            row = next(rail for rail in made["result"]["rails"] if rail["net"] == net)
            for terminal in terminals(board, net, layer, rules):
                if terminal["kind"] != "via" or terminal["name"] == row.get("source_name"):
                    continue
                via = next(via for via in board.vias if via.net == net and abs(via.x - terminal["at"][0]) < 1e-6
                           and abs(via.y - terminal["at"][1]) < 1e-6)
                for radius in (0.8, 1.0, 1.2, 1.5):
                    for step in range(16):
                        angle = 2.0 * math.pi * step / 16.0
                        x, y = round(via.x + radius * math.cos(angle), 3), round(via.y + radius * math.sin(angle), 3)
                        if zone.outline.distance(Point(x, y)) < via.size / 2.0 + 0.1 or not reach.ok(net, x, y):
                            continue                                         # a place its region does not hold yet, and can come to
                        candidate = {"kind": "via", "net": net, "at": (x, y), "size": via.size, "drill": via.drill}
                        if exact.clean([candidate], ignore=[via.uuid]):
                            moved = (net, layer, via, (x, y))
                            break
                    if moved:
                        break
                if moved:
                    break
            if moved:
                break
        self.assertIsNotNone(moved, "no via of a covered rail has a free place within 1.5 mm")
        net, layer, via, (x, y) = moved
        size, drill, old = via.size, via.drill, (via.x, via.y)
        board.remove(via)
        board.add_via(net, (x, y), size, drill)
        design = Rules(board, project.pro, project.dru)
        result = follow(board, plan, rules, design, moved=[{"net": net, "from": list(old), "to": [x, y]}],
                        project=project, work=made["work"] / "kicad_follow")
        self.assertEqual(result["followed"], "rails", result["follow"])
        name = f"via@{x:g},{y:g}"
        self.assertIn((net, name), [(entry["net"], entry["name"]) for entry in result["extended"]], result["follow"])
        self.assertEqual(result["rebuilt"], [])                              # B-204: nothing that stood is drawn again
        measured = result["judge"]["rails"][net]
        self.assertNotIn(name, [terminal["name"] for terminal in measured["outside"]], measured)      # KiCad's fill holds it there
        self.assertEqual(measured["pieces"], 1)
        self.assertEqual(result["judge"]["errors"], judged["errors"], result["judge"]["errors_by_type"])  # and no error came with it
        self.assertEqual(result["judge"]["errors_new"], {})
        zones = [zone for zone in board.copper_zones if zone.net == net and (zone.name or "") == f"pcbx region {net}"]
        self.assertEqual(len(zones), 1)                                      # laid again, not twice
        self.assertTrue(zones[0].outline.buffer(0.02).contains(Point(x, y)))
        # B-204, THE RULE: no via that stood under its rail's region before is bare after - asked of EVERY rail, on KiCad's fill
        for other, was in judged["rails"].items():
            bare_before = {terminal["name"] for terminal in was["outside"]} | {f"via@{old[0]:g},{old[1]:g}"}
            now = result["judge"]["rails"][other]
            lost = [terminal["name"] for terminal in now["outside"] if terminal["name"] not in bare_before]
            self.assertEqual(lost, [], (other, now))
            self.assertEqual(now["pieces"], was["pieces"], other)
        named = {(entry["net"], entry["name"]) for entry in result["uncovered"]}
        for other, now in result["judge"]["rails"].items():
            for terminal in now["outside"]:
                self.assertIn((other, terminal["name"]), named)              # ... and what is bare is named


if __name__ == "__main__":
    unittest.main()
