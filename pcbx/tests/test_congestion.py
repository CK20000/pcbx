"""
The congestion estimate (pcbx.congestion) - task B-402.

  * the grid, the capacity of a cell border (free length / pitch, half a pitch per closed end), what lies there
    (pads, a track, a via, the board edge), plane layers carry no signal - on the fixture place_blocks, with the
    numbers worked out by hand;
  * demand: the shortest tree of every net, pads that copper already joins count once, a net on a plane asks for
    vias and no tracks, a corridor of blocks.json holds its nets to its layer;
  * the verdict: a wall with one gap - the connections are searched through the gap and overfill it;
  * deterministic, a JSON dict (swarm/INTERFACES.md 3: pcbx.congestion.estimate(board, classes, rules, layer_plan, cell_mm));
  * supply regions (ACCEPTANCE_NOTES.md N-021 / N-023, task B-403): a region is the pool of sites of its own pads; a
    via of another net passes it by the owner's refined rule - beside its copper, or inside it where the ring of
    copper holds (`pcbx.route.grid.via_passes_region`: ONE function for the router's fields, pcbx.escape and this
    estimate; the estimate on its raster is compared with Fields.via_ok cell by cell) - `supply_regions='literal'`
    is the rule before it (closed to every other net), False no rule at all; a plane lets vias through and takes
    its layer's tracks;
  * MEASURED on the H743 checkpoints (boards/h743_fc_checkpoints, the 6-layer board of 2026-11-26), nothing tuned.
    First the board as physics alone sees it (`supply_regions=False`):
      `pre_routing`  (placed, no track): 60 of 1 328 cells overfull (15 by tracks, 46 by vias), 184 tight. Of the
          122 ends of the 61 connections that later stayed open (ROUTING_BLOCKERS.csv) 3 lie in an overfull cell
          and 40 within one cell of one (24 % of the board; of ALL 442 connection ends: 31 and 207). So the estimate
          BEFORE routing does not say where the routing will get stuck. The connections of the 48 nets that
          stayed open cross an overfull cell more often than the others (48 of 88 against 53 of 133).
      `routed_61_open` (the stuck board itself): the estimate has exactly the owner's 48 nets and 61 connections
          left to join; 1 041 via sites before routing, 147 left; 76 cells overfull, 66 of them by vias, and 54 of
          the 122 open ends lie in them; 54 pads have no via site within 1.6 mm. That is the owner's finding
          ("via-starved, not track-starved", ROUTING_LESSONS.md:12) - seen when the estimate is asked DURING the
          work, block by block, not once before it.
      capacity against copper really laid (channel of `pre_routing`, thin tracks of `routed_61_open`): no border
          of an inner layer carries more than the estimate allows (0 of 467 used), 18 of 272 on the outer layers.
      demand against copper really laid: 1 924 border crossings estimated, 1 654 laid (73 % of the connections);
          cell by cell r = 0.33, in 3 x 3 mm blocks r = 0.51; vias: 358 expected, 253 added (r = 0.33 / 0.50).
    Then with the rule for supply regions AS IT STOOD BEFORE 2026-12-01 10:27 (`supply_regions='literal'`):
      `pre_routing`: the five regions of In3.Cu fill 79 % of the board - 34 via sites are left outside them
          (1 041 without the rule) for the vias of every signal and ground pad: 393 pads without a site, 325 cells
          overfull; 100 of the 122 later open ends lie in them, and so do 413 of all 442 connection ends. Under
          HR-SI-08 this placement with these regions cannot be routed at all - the owner routed it by cutting the
          regions (22 % of the board on `routed_61_open`), and drew them small on the 8-layer board.
      `routed_61_open`: 101 sites left outside the regions; 86 cells overfull (78 by vias) holding 74 of the 122
          open ends; 78 pads without a via site.
    And with the owner's refined rule (N-023, the DEFAULT since B-403; measured 2026-12-01 17:10):
      `pre_routing`: 465 via sites - 431 of them inside the regions, where copper of the width of the region's
          current (0.4 / 0.8 / 1.12 mm) plus its minimum thickness lies all round the antipad -, 133 pads without
          a site (literal 393, no rule 6), 169 cells overfull (155 by vias). 270 of the opened points checked
          against the saved fill with shapely: every one has its ring. Against the exact fields of the router
          (Fields.via_ok, B-311): of 10 688 places that are free without regions in both, the region rule decides
          the same in 10 567 (98.9 %); 23 are open only in the estimate, 98 only in the exact fields.
      `routed_61_open`: the same as 'literal' (101 sites, 78 pads) - no region has a place deep enough left.
      h743_fc route input (8 layers, no fills): 475 sites / 63 pads against 473 / 64 literal and 1 132 / 6 without
          the rule - the regions of the 8-layer board are drawn narrower than the ring their 3 A rails ask for
          (2.33 mm on the 15 um inner copper): 2 sites. public_motormonster route input: 5 324 sites / 10 pads
          against 1 520 / 166 literal and 6 347 / 0 without the rule - three wide regions, 4 131 sites in them.
    h743_fc (8 layers, benchmark input): 2.7 s; pre_routing 3.4 s; routed_61_open 5.4 s (limit: 60 s). On that
    board (placed by the designer, routed by him completely) the estimate still counts 63 pads without a via site
    and 145 via-overfull cells (64 / 146 under the literal rule): 209 of his 470 vias lie inside the outline of a
    supply region of another net - where the sufficient condition of N-023 finds 2 sites, his regions being
    narrower than the ring of their rails -, 95 beside a pad of their own net: places the estimate does not count.

PCBX_QUICK=1 (run_tests.py --quick) measures `pre_routing` only.
"""
import csv
import json
import os
import re
import shutil
import time
import unittest
import uuid
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Point

import pcbx.congestion
from pcbx.board import Board
from pcbx.congestion import Congestion, via_passes_region
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_blocks.kicad_pcb"
CHECKPOINTS = ROOT / "boards" / "h743_fc_checkpoints"
BLOCKERS = ROOT / "sources" / "FC" / "H743_FC" / "validation" / "ROUTING_BLOCKERS.csv"


def fixture():
    """(board, classes, rules, plan) of place_blocks: two signal layers, 0.2 mm tracks, 0.2 mm clearance, 0.6 / 0.3 vias."""
    board = Board.load(FIXTURE)
    classes = json.loads(FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))
    nets = {}
    for net, entry in classes["nets"].items():
        nets[net] = {"class": entry["class"], "width_mm": {"F.Cu": 0.2, "B.Cu": 0.2}, "clearance_mm": 0.2,
                     "via": {"diameter": 0.6, "drill": 0.3}, "layers_allowed": ["F.Cu", "B.Cu"]}
    rules = {"schema": 1, "profile": "jlcpcb", "nets": nets}
    plan = {"schema": 1, "layers": [{"name": "F.Cu", "role": "signal"}, {"name": "B.Cu", "role": "signal"}]}
    return board, classes, rules, plan


def ground_plane(plan: dict) -> dict:
    return {"schema": 1, "layers": [plan["layers"][0], {"name": "B.Cu", "role": "gnd_plane"}]}


class TestFixture(unittest.TestCase):
    def test_a_via_passes_a_region_beside_it_or_where_the_ring_holds(self):
        """The sufficient condition of N-023 (B-403): antipad 0.4 mm, the region's net needs 0.8 mm, the zone's
        minimum thickness is 0.25 mm - so 1.45 mm of copper from the via's centre to the nearest edge or hole."""
        antipad, width, thickness = 0.4, 0.8, 0.25
        beside = via_passes_region([0.39, 0.4, 2.0], [0.0, 0.0, 0.0], antipad, width, thickness)
        self.assertEqual(beside.tolist(), [False, True, True])               # the antipad does not touch the copper
        inside = via_passes_region([0.0, 0.0, 0.0], [1.44, 1.45, 3.0], antipad, width, thickness)
        self.assertEqual(inside.tolist(), [False, True, True])               # the ring holds from 1.45 mm on
        unknown = via_passes_region([0.0, 0.4], [9.0, 0.0], antipad, None, thickness)
        self.assertEqual(unknown.tolist(), [False, True])                    # the width is not known: only beside
        self.assertTrue(bool(via_passes_region(0.0, 1.45, antipad, width, thickness)))       # numbers work as well
        with self.assertRaises(ValueError):
            Congestion(*fixture(), supply_regions="some")
        board, classes, rules, plan = fixture()
        for setting, name in ((True, "refined"), ("refined", "refined"), ("literal", "literal"), (False, "none")):
            fields = Congestion(board, classes, rules, plan, supply_regions=setting)
            self.assertEqual((fields.region_rule, fields.to_dict()["supply_regions"]), (name, name))
            self.assertEqual(fields.regions, [])                             # two layers: no inner layer, no region

    def test_grid_and_numbers(self):
        board, classes, rules, plan = fixture()
        fields = Congestion(board, classes, rules, plan)
        self.assertEqual((fields.x0, fields.y0, fields.nx, fields.ny, fields.fine), (100.0, 100.0, 60, 40, 20))
        self.assertAlmostEqual(fields.step, 0.05)
        self.assertEqual((fields.width, fields.clearance, fields.via_diameter, fields.via_drill), (0.2, 0.2, 0.6, 0.3))
        self.assertAlmostEqual(fields.pitch, 0.4)
        self.assertAlmostEqual(fields.via_pitch, 0.8)
        # the owner's numbers: the profile's hole and edge distances, the congestion weights of preferences.yaml
        self.assertEqual((fields.hole_to_copper, fields.hole_to_hole, fields.edge), (0.20, 0.25, 0.50))
        self.assertEqual((fields.usage_target, fields.overflow_weight, fields.via_site_weight), (0.70, 1000.0, 50.0))
        self.assertEqual(fields.cell_of(150.5, 130.5), (50, 30))
        self.assertEqual(fields.cell_of(99.0, 500.0), (0, 39))
        self.assertTrue(fields.on_board.all())
        self.assertEqual(fields.signal, [True, True])

    def test_capacity_of_a_border(self):
        board, classes, rules, plan = fixture()
        fields = Congestion(board, classes, rules, plan)
        # nothing near: the whole border (1.0 mm) is channel, on both layers
        for layer in (0, 1):
            self.assertAlmostEqual(fields.border_x[layer, 30, 50], 1.0)
            self.assertAlmostEqual(fields.border_y[layer, 30, 50], 1.0)
        # the last column / row has no border to the right / below
        self.assertEqual(float(fields.border_x[0, :, -1].max()), 0.0)
        self.assertEqual(float(fields.border_y[0, -1, :].max()), 0.0)
        # at the board edge: copper keeps 0.5 mm from the edge, a track centre 0.6 mm: 8 of the 20 raster points of
        # the border line between rows 30 and 31 in the first column are free (0.4 mm), and the stretch ends at
        # an obstacle (half a pitch more: it holds floor(0.4 / 0.4) + 1 tracks at most)
        self.assertAlmostEqual(fields.border_y[0, 30, 0], 0.4 + 0.5 * 0.4, places=6)
        # under U1 (an SMD part on the front): the front is blocked, the back is free
        self.assertLess(fields.border_y[0, 18, 22], 0.3)             # x 122 .. 123 between rows 118 and 119: pins 2 / 3
        self.assertAlmostEqual(fields.border_y[1, 18, 22], 1.0)
        # via sites: a free cell has room for 1 / 0.8^2 = 1.5625 of them, a cell on U1's pads for none
        self.assertAlmostEqual(fields.via_capacity[30, 50], 1.0 / 0.64, places=6)
        self.assertEqual(fields.via_capacity[18, 22], 0.0)

    def test_what_already_lies_there(self):
        board, classes, rules, plan = fixture()
        before = Congestion(board, classes, rules, plan)
        board.add_track("/EN", "F.Cu", (148.0, 130.5), (153.0, 130.5), 0.2)
        board.add_via("/EN", (156.5, 135.5), 0.6, 0.3)
        after = Congestion(board, classes, rules, plan)
        # the track lies across the border x = 151 in row 30: track centres keep 0.2 + 0.1 mm from its copper, so of
        # the 20 raster points 2 stay free above and 2 below (0.2 mm), each stretch closed at one end: 0.2 + 2 x 0.2
        self.assertAlmostEqual(before.border_x[0, 30, 50], 1.0)
        self.assertAlmostEqual(after.border_x[0, 30, 50], 0.6, places=6)
        self.assertAlmostEqual(after.border_x[1, 30, 50], 1.0)       # nothing on the back
        # the via (0.6 mm, in the middle of cell 56 / 35) takes the sites of its cell on every layer ...
        self.assertAlmostEqual(before.via_capacity[35, 56], 1.5625, places=6)
        self.assertLess(after.via_capacity[35, 56], 1.01)
        # ... and channel on both layers: a track centre keeps 0.3 + 0.2 + 0.1 mm from the via centre
        for layer in (0, 1):
            self.assertAlmostEqual(before.border_x[layer, 35, 55], 1.0)
            self.assertLess(after.border_x[layer, 35, 55], 0.8)
        self.assertEqual(Board.load(FIXTURE).tracks, [])             # the file is as it was: all of this was in memory

    def test_planes_carry_no_signal(self):
        board, classes, rules, plan = fixture()
        both = Congestion(board, classes, rules, plan)
        fields = Congestion(board, classes, rules, ground_plane(plan))
        self.assertEqual(fields.signal, [True, False])
        self.assertEqual(float(fields.border_x[1].max()), 0.0)
        self.assertEqual(float(fields.border_y[1].max()), 0.0)
        self.assertEqual([sorted(layer_set) for layer_set in fields.sets], [[0]])
        # GND now lives on the plane: no track joins its pads, each SMD pad goes down by a via of its own
        self.assertEqual((both.nets_on_planes, fields.nets_on_planes), (0, 1))
        self.assertNotIn("GND", {item[1] for item in fields.connections})
        self.assertIn("GND", {item[1] for item in both.connections})
        ground_pads = [pad for fp in board.footprints for pad in fp.pads if pad.net == "GND" and pad.copper_layers]
        on_board = [pad for pad in ground_pads if 100.0 <= pad.pos[0] <= 160.0]
        self.assertEqual(sorted(pad.name for pad in on_board), ["C1.2", "J1.4", "Q2.2", "U1.4", "U2.2"])
        self.assertEqual(len(ground_pads), 14)                       # the other nine belong to parts without a place
        self.assertEqual(fields.plane_pads, 5)                       # each an SMD pad on the front
        # the back is no layer for tracks any more: every connection of a front pad has to stay on the front, so the
        # signal pads ask for no via - the vias wanted are those of the ground pads on the board
        self.assertAlmostEqual(fields.vias_wanted, 5.0, places=6)
        self.assertGreater(both.vias_wanted, 0.0)

    def test_connections(self):
        board, classes, rules, plan = fixture()
        fields = Congestion(board, classes, rules, plan)
        pads = {}
        for fp in board.footprints:
            for pad in fp.pads:
                if pad.net and pad.copper_layers and 100.0 <= pad.pos[0] <= 160.0:        # a part off the board asks for nothing
                    pads.setdefault(pad.net, []).append(pad)
        expected = sum(len(found) - 1 for found in pads.values() if len(found) > 1)
        self.assertEqual(len(fields.connections), expected)          # a tree: pads - 1 for every net, no plane here
        self.assertEqual(expected, 11)                               # GND 4, +3V3 2, VIN 2, /PH 1, /DP 1, /DM 1
        self.assertEqual(fields.nets_routed, sum(1 for found in pads.values() if len(found) > 1))
        self.assertTrue(all(100.0 <= value <= 160.0 for item in fields.connections for value in (item[2], item[4])))
        lengths = [item[0] for item in fields.connections]
        self.assertEqual(lengths, sorted(lengths))                   # short connections first
        usb = [item for item in fields.connections if item[1] == "/DP"]
        self.assertEqual(len(usb), 1)
        self.assertAlmostEqual(usb[0][0], abs(127.7 - 104.0) + abs(119.905 - 120.5), places=3)       # U1.5 - J1.3
        # copper that joins two pads already: one connection less
        board.add_track("/DP", "F.Cu", (104.0, 120.5), (127.7, 119.905), 0.2)
        joined = Congestion(board, classes, rules, plan)
        self.assertEqual(len(joined.connections), expected - 1)
        self.assertNotIn("/DP", {item[1] for item in joined.connections})

    def test_vias_wanted(self):
        board, classes, rules, plan = fixture()
        fields = Congestion(board, classes, rules, plan)
        # /DP: two SMD pads on the front, two layers to choose from: each end leaves its layer with chance 1/2
        only_usb = {"schema": 1, "profile": "jlcpcb", "nets": {"/DP": rules["nets"]["/DP"]}}
        one = Congestion(board, {"nets": {"/DP": {"class": "diff_pair"}}}, only_usb, plan)
        usb = [item for item in one.connections if item[1] == "/DP"]
        self.assertEqual(len(usb), 1)
        ends = {one.cell_of(usb[0][2], usb[0][3]), one.cell_of(usb[0][4], usb[0][5])}
        self.assertEqual(len(ends), 2)
        self.assertGreater(fields.vias_wanted, 2.0)
        self.assertAlmostEqual(float(fields.via_demand.sum()), fields.vias_wanted, places=6)        # every via is asked of some cell
        # a corridor of blocks.json holds its nets to its layer: on the back, both front pads need a via for sure
        blocks = {"corridors": [{"bus": "USB", "from": "U1", "to": "J1", "layer": "B.Cu", "width_mm": 1.0, "nets": ["/DP", "/DM"]}]}
        held = Congestion(board, classes, rules, plan, blocks=blocks)
        self.assertIn(frozenset({1}), held.sets)
        self.assertEqual({item[7] for item in held.connections if item[1] in ("/DP", "/DM")}, {frozenset({1})})
        self.assertAlmostEqual(held.vias_wanted - fields.vias_wanted, 4 * 0.5, places=6)          # four pads: 1.0 instead of 0.5

    def test_a_wall_with_one_gap(self):
        """Locked copper across the board with one opening: the connections are searched through it and overfill it."""
        board, classes, rules, plan = fixture()
        plan = ground_plane(plan)                                    # tracks on the front only
        board.add_track("/EN", "F.Cu", (113.0, 100.0), (113.0, 119.5), 0.2)
        board.add_track("/EN", "F.Cu", (113.0, 120.5), (113.0, 140.0), 0.2)
        fields = Congestion(board, classes, rules, plan)
        wall = fields.border_x[0, :, 12]                             # the borders x = 113
        self.assertEqual(int((wall > 1e-9).sum()), 2)                # only the two rows that meet at y = 120 are open
        # the opening: the round ends of the wall reach y 119.6 and 120.4, track centres keep 0.3 mm from them:
        # 2 raster points on each side of y = 120, each stretch closed at one end: 0.1 + 0.2 mm a row
        self.assertAlmostEqual(float(wall[19]), 0.3, places=6)
        self.assertAlmostEqual(float(wall[20]), 0.3, places=6)
        crossing = [item for item, path in zip(fields.connections, fields.paths)
                    if min(x for x, _y in path) <= 12 < max(x for x, _y in path)]
        self.assertEqual(sorted(item[1] for item in crossing), ["/DM", "/DP", "VIN"])         # J1 is left of the wall
        for item, path in zip(fields.connections, fields.paths):
            if item in crossing:                                     # each of them goes through the opening
                rows = {y for (x0, y), (x1, _y) in zip(path[:-1], path[1:]) if min(x0, x1) <= 12 < max(x0, x1)}
                self.assertTrue(rows <= {19, 20}, (item[1], path))
        self.assertGreaterEqual(fields.searched, 1)
        # three connections of 0.4 mm want 1.2 mm of an opening that has 0.6 mm: 0.6 mm = 1.5 tracks too many
        self.assertAlmostEqual(float(fields.use_x[0][:, 12].sum()), 1.2, places=6)
        self.assertAlmostEqual(fields.overflow, 1.5, places=6)
        self.assertTrue(fields.overfull_track[19:21, 12:14].any())
        result = fields.to_dict()
        self.assertGreater(result["summary"]["overfull_track"], 0)
        self.assertGreater(result["summary"]["cost"], 1000.0 * 0.5)
        self.assertEqual(result["overfull"][0]["cell"][0] in (12, 13), True)
        self.assertTrue(fields.near_overfull(113.0, 120.0, cells=1))
        self.assertFalse(fields.near_overfull(150.5, 130.5))
        # without the wall nothing is overfull
        board, classes, rules, _plan = fixture()
        free = Congestion(board, classes, rules, plan)
        self.assertEqual((int(free.overfull_track.sum()), free.overflow, free.searched), (0, 0.0, 0))
        self.assertLess(free.cost, fields.cost)

    def test_the_dict_and_twice_the_same(self):
        board, classes, rules, plan = fixture()
        first = pcbx.congestion.estimate(board, classes, rules, plan)
        second = pcbx.congestion.estimate(Board.load(FIXTURE), classes, rules, plan, cell_mm=1.0)
        self.assertEqual(first, second)
        self.assertEqual(json.loads(json.dumps(first)), first)
        self.assertEqual(sorted(first), ["board", "cell_mm", "layers", "nets", "origin", "overfull", "pads_without_via_site",
                                         "plane_pads_without_via_site", "region_widths_mm", "schema", "shape", "summary",
                                         "supply_regions", "track", "via"])
        # the rule for supply regions the estimate was made under (B-403); the fixture has no region
        self.assertEqual((first["supply_regions"], first["region_widths_mm"]), ("refined", {}))
        self.assertEqual([pcbx.congestion.estimate(board, classes, rules, plan, supply_regions=setting)["supply_regions"]
                          for setting in ("refined", "literal", False)], ["refined", "literal", "none"])
        with self.assertRaises(ValueError):
            pcbx.congestion.estimate(board, classes, rules, plan, supply_regions="strict")
        # the pads that need a via for certain (their net lives on a plane) are some of the pads that may need one
        self.assertLessEqual(set(first["plane_pads_without_via_site"]), set(first["pads_without_via_site"]))
        self.assertEqual((first["schema"], first["board"], first["cell_mm"], first["origin"], first["shape"]),
                         (1, "place_blocks", 1.0, [100.0, 100.0], [40, 60]))
        self.assertEqual(sorted(first["summary"]), ["cells", "cost", "max_utilisation", "max_via_utilisation", "overflow",
                                                    "overfull", "overfull_track", "overfull_via", "pads_without_via_site",
                                                    "tight", "via_overflow", "via_sites", "via_sites_in_regions",
                                                    "via_sites_through_regions"])
        self.assertEqual(first["summary"]["cells"], 2400)
        self.assertEqual([(layer["name"], layer["signal"]) for layer in first["layers"]], [("F.Cu", True), ("B.Cu", True)])
        # larger cells: the same board, fewer of them
        coarse = pcbx.congestion.estimate(board, classes, rules, plan, cell_mm=2.0)
        self.assertEqual((coarse["shape"], coarse["summary"]["cells"]), ([20, 30], 600))
        # no rules, no plan, no classes: the profile's numbers, every layer a signal layer
        bare = pcbx.congestion.estimate(board, None, None, None)
        self.assertEqual((bare["track"], bare["via"]["diameter"]), ({"width_mm": 0.15, "clearance_mm": 0.1}, 0.4))


# ============================================================================================= the H743 checkpoints
class Work:
    """A scratch folder in ES/tmp that is removed afterwards."""

    def __enter__(self):
        self.path = ROOT / "tmp" / f"test_c_{uuid.uuid4().hex[:8]}"
        self.path.mkdir(parents=True)
        return self.path

    def __exit__(self, *_exc):
        shutil.rmtree(self.path, ignore_errors=True)


def checkpoint(folder: Path, label: str):
    """(board, classes, rules, plan) of a checkpoint of the 6-layer H743: a working copy under another name (the
    owner's board file knowledge/boards/H743_FC.yaml describes the 8-layer board), everything derived from it."""
    import pcbx.layerplan
    import pcbx.rules
    from pcbx import classify
    from pcbx.rules import currents
    work = folder / label
    work.mkdir(parents=True)
    shutil.copyfile(CHECKPOINTS / label / "H743_FC.kicad_pcb", work / "H743_6L.kicad_pcb")
    for suffix in (".kicad_pro", ".kicad_dru"):
        shutil.copyfile(CHECKPOINTS / "routed_61_open" / f"H743_FC{suffix}", work / f"H743_6L{suffix}")
    project = Project.open(work / "H743_6L.kicad_pro")
    classes = classify.classify_nets(project)
    plan = pcbx.layerplan.plan(project, classes)
    rules = pcbx.rules.derive(project, classes, currents.estimate(project, classes), plan=plan)
    return project.board(), classes, rules, plan


def open_ends():
    """[(x, y, net, class)] - both ends of the 61 connections that stayed open (the owner's ROUTING_BLOCKERS.csv)."""
    point = re.compile(r"\(([-0-9.]+), ([-0-9.]+)\)")
    out = []
    with BLOCKERS.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            for key in ("End A", "End B"):
                x, y = map(float, point.search(row[key]).groups())
                out.append((x, y, row["Net"], row["Class"]))
    return out


def inside(fields: Congestion, points, mask, cells: int = 0) -> int:
    grown = mask.copy()
    for _ in range(cells):
        wider = grown.copy()
        wider[1:, :] |= grown[:-1, :]
        wider[:-1, :] |= grown[1:, :]
        grown = wider.copy()
        grown[:, 1:] |= wider[:, :-1]
        grown[:, :-1] |= wider[:, 1:]
    return sum(1 for x, y, *_rest in points if grown[fields.cell_of(x, y)[1], fields.cell_of(x, y)[0]])


class TestH743Checkpoints(unittest.TestCase):
    """The numbers of the module text, measured again. The classes, the layer plan and the rules come from the
    live engine of BUILDER-A, so the assertions leave room; what was measured on 2026-12-01 is in the comments."""

    def test_pre_routing_against_the_61_opens(self):
        """CASE-059 on `pre_routing`. WHICH SETTING: the numbers of the case (what the estimate says before routing)
        are physics alone, `supply_regions=False`; then the same board under the rule for supply regions as it
        stood before (`'literal'`, N-021) and under the owner's refined rule (the default, N-023 - task B-403)."""
        ends = open_ends()
        self.assertEqual((len(ends), len({net for _x, _y, net, _class in ends})), (122, 48))
        with Work() as folder:
            board, classes, rules, plan = checkpoint(folder, "pre_routing")
            started = time.perf_counter()
            refined = Congestion(board, classes, rules, plan)        # the default: the owner's refined rule (N-023)
            spent = time.perf_counter() - started
            ruled = Congestion(board, classes, rules, plan, supply_regions="literal")    # the rule before it (N-021)
            fields = Congestion(board, classes, rules, plan, supply_regions=False)       # physics alone
            again = Congestion(board, classes, rules, plan, supply_regions=False).to_dict()
            exact = self.exact_fields(board, classes, rules, plan, refined)
        result = fields.to_dict()
        self.assertEqual(result, again)                              # deterministic
        self.assertLess(spent, 60.0)                                 # measured: 3.4 s
        self.assertEqual((result["shape"], result["summary"]["cells"]), ([36, 37], 1328))
        self.assertEqual([layer["name"] for layer in result["layers"] if layer["signal"]], ["F.Cu", "In2.Cu", "B.Cu"])
        self.assertEqual(result["track"], {"width_mm": 0.15, "clearance_mm": 0.1})
        self.assertEqual((result["via"]["diameter"], result["via"]["drill"]), (0.4, 0.2))
        summary = result["summary"]
        cells = summary["cells"]
        in_overfull = inside(fields, ends, fields.overfull)
        near_overfull = inside(fields, ends, fields.overfull, cells=1)
        all_ends = [(item[2], item[3]) for item in fields.connections] + [(item[4], item[5]) for item in fields.connections]
        print(f"\npre_routing: {spent:.1f} s; overfull {summary['overfull']} of {cells} cells (track {summary['overfull_track']}, "
              f"via {summary['overfull_via']}), tight {summary['tight']}; open ends in an overfull cell {in_overfull} of {len(ends)}, "
              f"within one cell {near_overfull}; all connection ends {inside(fields, all_ends, fields.overfull)} / "
              f"{inside(fields, all_ends, fields.overfull, cells=1)} of {len(all_ends)}; via sites {summary['via_sites']}, "
              f"vias wanted {result['nets']['vias']}, connections {result['nets']['connections']}")
        # measured: 60 overfull (15 track, 46 via), 184 tight, 221 connections, 1 040.6 via sites, 358 vias wanted
        self.assertTrue(20 <= summary["overfull"] <= 150, summary)
        self.assertTrue(summary["overfull_via"] > summary["overfull_track"], summary)       # via-starved, not track-starved
        self.assertTrue(180 <= result["nets"]["connections"] <= 260, result["nets"])
        self.assertTrue(900 <= summary["via_sites"] <= 1300, summary)
        # measured: 3 of the 122 open ends in an overfull cell, 40 within one cell - no better than chance: the estimate
        # before routing does NOT find where the routing got stuck (the numbers are kept, nothing was tuned to them)
        self.assertLessEqual(in_overfull, 30)
        self.assertLessEqual(near_overfull, 90)
        # the same board under the rule for supply regions AS IT STOOD BEFORE (N-021, 'literal'): the regions of
        # In3.Cu are closed to the vias of every other net. Measured: five regions, 34 via sites left of 1 041,
        # 393 pads without a site, 325 cells overfull holding 100 of the 122 open ends - and 413 of all 442
        # connection ends
        with_rule = ruled.to_dict()
        regions = [layer["supply_regions"] for layer in with_rule["layers"] if layer["name"] == "In3.Cu"][0]
        print(f"'literal', supply regions {regions}: via sites {with_rule['summary']['via_sites']} outside them, in them "
              f"{with_rule['summary']['via_sites_in_regions']}; pads without a via site {with_rule['summary']['pads_without_via_site']}; "
              f"overfull {with_rule['summary']['overfull']}; open ends in an overfull cell {inside(ruled, ends, ruled.overfull)} of "
              f"{len(ends)}, all connection ends {inside(ruled, all_ends, ruled.overfull)} of {len(all_ends)}")
        self.assertEqual((with_rule["supply_regions"], result["supply_regions"]), ("literal", "none"))
        self.assertEqual(regions, ["/10V_VTX", "/3V3_MCU", "/5V_BEC", "/5V_SYS", "/VBAT_PAD"])
        self.assertEqual([layer["supply_planes"] for layer in with_rule["layers"]], [[]] * 6)
        self.assertLess(with_rule["summary"]["via_sites"], 0.2 * summary["via_sites"])
        self.assertGreater(sum(with_rule["summary"]["via_sites_in_regions"].values()), 500.0)
        self.assertGreater(with_rule["summary"]["pads_without_via_site"], 200)
        self.assertEqual(result["summary"]["via_sites_in_regions"], {})
        self.assertEqual(with_rule["summary"]["via_sites_through_regions"], {})
        # ... and under the owner's REFINED rule (N-023, the default): a via of another net passes a region where
        # the ring of its copper holds. Measured: 465 via sites, 431 of them inside the regions (widths 0.4 / 0.8 /
        # 1.12 mm), 133 pads without a site, 169 cells overfull
        by_rule = refined.to_dict()
        opened = sum(by_rule["summary"]["via_sites_through_regions"].values())
        print(f"'refined' (N-023): via sites {by_rule['summary']['via_sites']}, {opened:.1f} of them inside regions "
              f"{by_rule['summary']['via_sites_through_regions']}; widths {by_rule['region_widths_mm']}; pads without a via "
              f"site {by_rule['summary']['pads_without_via_site']}; overfull {by_rule['summary']['overfull']}")
        self.assertEqual(by_rule["supply_regions"], "refined")
        self.assertEqual(int((ruled.via_free & ~refined.via_free).sum()), 0)       # no site of the literal rule is lost
        self.assertGreater(by_rule["summary"]["via_sites"], 3.0 * with_rule["summary"]["via_sites"])
        self.assertLess(by_rule["summary"]["via_sites"], summary["via_sites"])     # ... and the rule still costs sites
        self.assertGreater(opened, 100.0)
        self.assertLess(by_rule["summary"]["pads_without_via_site"], with_rule["summary"]["pads_without_via_site"])
        self.assertGreaterEqual(by_rule["summary"]["pads_without_via_site"], summary["pads_without_via_site"])
        self.assertTrue(all(width for width in by_rule["region_widths_mm"].values()), by_rule["region_widths_mm"])
        # (a) the geometry itself: round every opened point the saved fill holds a disc of antipad + width + minimum
        #     thickness (two raster steps of slack for the raster); measured: 270 points, none without its ring
        checked = 0
        for number, net, zone in refined.regions:
            layer = refined.layers[number]
            fill, width = zone.fill(layer), refined.region_widths[(net, layer)]
            need = (refined.via_diameter / 2.0 + max(float(zone.clearance or 0.0), refined.clearance) + width
                    + float(zone.min_thickness or 0.0))
            ys, xs = np.nonzero(refined.via_free_through[net])
            for index in (np.linspace(0, len(xs) - 1, min(len(xs), 40)).astype(int) if len(xs) else []):
                spot = Point(float(refined.xs[xs[index]]), float(refined.ys[ys[index]]))
                if fill.covers(spot):                                              # a point of this zone of the net
                    checked += 1
                    self.assertTrue(fill.covers(spot.buffer(need - 2 * refined.step, 32)), f"{net} at {spot.wkt}")
        self.assertGreater(checked, 60)
        # (b) against the exact fields of the router (pcbx.route.grid.Fields.via_ok - the function that decides for
        #     pcbx.route and pcbx.escape): among the places free in both models when regions are left out, the
        #     region rule decides the same. Measured: 10 688 places, the same in 10 567 (98.9 %), 23 open only in
        #     the estimate, 98 only in the exact fields
        both, same, only_estimate, only_exact = exact
        print(f"against Fields.via_ok: {both} places free in both without regions, the region rule decides the same in "
              f"{same} ({100.0 * same / max(both, 1):.1f} %); open only in the estimate {only_estimate}, only in the exact "
              f"fields {only_exact}")
        self.assertGreater(both, 5000)
        self.assertGreaterEqual(same, 0.97 * both)
        self.assertLessEqual(only_estimate, 0.01 * both)                           # the estimate errs to the careful side

    @staticmethod
    def exact_fields(board, classes, rules, plan, refined: Congestion):
        """(places free for a via in the estimate and in pcbx.route.grid.Fields when regions are left out, how many
        of them the region rule decides alike, open only in the estimate, open only in the exact fields)."""
        import pcbx.escape
        from pcbx.route.grid import Fields
        project_rules = Project.open(board.path).rules()
        regions, planes = pcbx.escape.supply_zones(board, classes, plan)
        with_regions = Fields(board, project_rules, step=0.05, reach=1.0, regions=regions, planes=planes, rules_json=rules)
        without = Fields(board, project_rules, step=0.05, reach=1.0, regions=(), planes=planes, rules_json=rules)
        net = sorted(name for name, entry in rules["nets"].items() if entry.get("class") == "slow_digital")[0]
        clearance = float(rules["nets"][net].get("clearance_mm") or refined.clearance)
        ok_with = with_regions.via_ok(net, refined.via_diameter, refined.via_drill, clearance).astype(bool)
        ok_without = without.via_ok(net, refined.via_diameter, refined.via_drill, clearance).astype(bool)
        grid = with_regions.grid
        bare_free = Congestion(board, classes, rules, plan, supply_regions=False).via_free
        both = same = only_estimate = only_exact = 0
        ys, xs = np.nonzero(bare_free)
        for iy, ix in zip(ys[::7], xs[::7]):                                       # every seventh raster point
            cx, cy = grid.cell(float(refined.xs[ix]), float(refined.ys[iy]))
            if not grid.inside(cx, cy) or not ok_without[cy, cx]:
                continue
            both += 1
            estimate, exact = bool(refined.via_free[iy, ix]), bool(ok_with[cy, cx])
            same += estimate == exact
            only_estimate += estimate and not exact
            only_exact += exact and not estimate
        return both, same, only_estimate, only_exact

    @unittest.skipIf(QUICK, "PCBX_QUICK=1: the stuck board and the 8-layer board take another half minute")
    def test_the_stuck_board(self):
        """CASE-059 on `routed_61_open`. WHICH SETTING: the default - the owner's refined rule for supply regions
        (N-023, B-403). On this board it gives what the rule before it gave ('literal'): no region has a place
        deep enough left for the via of another net. The numbers without any rule are in the comment below."""
        ends = open_ends()
        with Work() as folder:
            board, classes, rules, plan = checkpoint(folder, "routed_61_open")
            started = time.perf_counter()
            fields = Congestion(board, classes, rules, plan)
            spent = time.perf_counter() - started
            literal = Congestion(board, classes, rules, plan, supply_regions="literal").to_dict()
        result = fields.to_dict()
        self.assertEqual(result["supply_regions"], "refined")
        # measured: 101.0 sites, 78 pads without one, 86 cells overfull (78 by vias) under both rules, 0.0 sites
        # inside regions - the live engine's widths leave room for a few
        gained = result["summary"]["via_sites"] - literal["summary"]["via_sites"]
        self.assertTrue(0.0 <= gained <= 10.0, gained)
        self.assertLessEqual(sum(result["summary"]["via_sites_through_regions"].values()), 10.0)
        self.assertLessEqual(result["summary"]["pads_without_via_site"], literal["summary"]["pads_without_via_site"])
        self.assertLess(spent, 60.0)                                 # measured: 4.2 s
        # what is left to join is exactly what the owner listed: 61 connections of 48 nets
        self.assertEqual(sorted({item[1] for item in fields.connections}), sorted({net for _x, _y, net, _class in ends}))
        self.assertEqual(len(fields.connections), 61)
        summary = result["summary"]
        in_overfull = inside(fields, ends, fields.overfull)
        print(f"\nrouted_61_open: {spent:.1f} s; overfull {summary['overfull']} of {summary['cells']} cells (track "
              f"{summary['overfull_track']}, via {summary['overfull_via']}); open ends in an overfull cell {in_overfull} of "
              f"{len(ends)}; via sites left {summary['via_sites']}; pads without a via site {summary['pads_without_via_site']}")
        # measured (with the rule for supply regions, the default): 86 overfull cells, 78 of them by vias; 74 of the
        # 122 open ends in them; 101 via sites left outside the regions; 78 pads without a site within 1.6 mm
        # (without the rule: 76 / 66 cells, 54 ends, 147 sites, 54 pads)
        self.assertGreater(summary["overfull_via"], 3 * summary["overfull_track"])
        self.assertGreaterEqual(in_overfull, 35)
        self.assertGreaterEqual(summary["pads_without_via_site"], 25)
        self.assertLess(summary["via_sites"], 400.0)

    def test_a_supply_plane_lets_vias_through(self):
        """synth_led_6layer: +9V on In2.Cu is drawn over 89 % of the board - a plane (N-021), no region."""
        import pcbx.layerplan
        import pcbx.rules
        from pcbx import classify
        from pcbx.rules import currents
        rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
        row = next(row for row in rows if row["board"] == "synth_led_6layer" and row["stage"] == "route")
        with Work() as folder:
            project = Project.open(ROOT / row["input"]).copy_to(folder / "work")
            classes = classify.classify_nets(project)
            plan = pcbx.layerplan.plan(project, classes)
            rules = pcbx.rules.derive(project, classes, currents.estimate(project, classes), plan=plan)
            board = project.board()
            fields = Congestion(board, classes, rules, plan)
            bare = Congestion(board, classes, rules, plan, supply_regions=False)
        result = fields.to_dict()
        layer = next(entry for entry in result["layers"] if entry["name"] == "In2.Cu")
        self.assertEqual((layer["supply_planes"], layer["supply_regions"], layer["signal"]), (["+9V"], [], False))
        self.assertGreaterEqual(board.outline_cover([zone for zone in board.copper_zones if zone.net == "+9V"]), 0.80)
        self.assertEqual(fields.regions, [])
        self.assertEqual(result["summary"]["via_sites_in_regions"], {})
        self.assertEqual(result["summary"]["via_sites"], bare.to_dict()["summary"]["via_sites"])      # the plane closes no via site
        self.assertEqual(result["summary"]["overfull"], 0)           # nine connections on a 40 x 30 mm board

    @unittest.skipIf(QUICK, "PCBX_QUICK=1")
    def test_h743_fc_under_a_minute(self):
        import pcbx.layerplan
        import pcbx.place
        import pcbx.rules
        from pcbx import classify
        from pcbx.rules import currents
        rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
        row = next(row for row in rows if row["board"] == "h743_fc" and row["stage"] == "route")
        with Work() as folder:
            project = Project.open(ROOT / row["input"]).copy_to(folder / "work")
            classes = classify.classify_nets(project)
            plan = pcbx.layerplan.plan(project, classes)
            rules = pcbx.rules.derive(project, classes, currents.estimate(project, classes), plan=plan)
            blocks = pcbx.place.blocks(project, classes, layer_plan=plan)
            started = time.perf_counter()
            result = pcbx.congestion.estimate(project.board(), classes, rules, plan, blocks=blocks)
            spent = time.perf_counter() - started
            again = pcbx.congestion.estimate(project.board(), classes, rules, plan, blocks=blocks)
        self.assertEqual(result, again)
        self.assertLess(spent, 60.0)                                 # measured: 2.0 s
        self.assertEqual(result["summary"]["cells"], 1328)
        self.assertEqual([layer["role"] for layer in result["layers"]],
                         ["signal", "gnd_plane", "signal", "power_regions", "signal_no_fast", "signal", "gnd_plane", "signal"])
        print(f"\nh743_fc (8 layers, placed, no tracks): {spent:.1f} s; {result['nets']}; {result['summary']}")


if __name__ == "__main__":
    unittest.main()
