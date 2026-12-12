"""
B-301 - the core of the own router: obstacle fields, multi-layer search, exact check before writing, transactions.

  * CASE-008: a polygon with a hole is rasterised with its hole; a rule area with a hole keeps its hole in the fields;
  * CASE-003: the fields of the H743 before routing (0.05 mm grid, all copper layers) are built in under 30 s and
    100 000 via questions are answered in under 1 s - nothing is rasterised inside a search;
  * CASE-010 / HR-TOOL-01: the search runs with margin 0 - a lane exactly track width + 2 x clearance wide is found
    and passes the exact check, with its centre on the grid and 0.02 mm beside it; a lane 0.01 mm narrower is not
    taken;
  * CASE-016: a transaction is all or nothing - rollback gives the board file back byte for byte;
  * CASE-017: rip-up follows the copper from one pad and leaves a second island of the same net alone;
  * pw_test1 and synth_led_2layer are routed completely; KiCad reports no unconnected item and no new DRC error.

Needs KiCad for the last group (pcbx.kicad.find).
"""
import contextlib
import os
import shutil
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

import numpy as np
import shapely
import yaml
from scipy.ndimage import label as ndimage_label

from pcbx import gate, improve
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.project import Project
from pcbx.route import grid as grid_module
from pcbx.route.core import Router, Transaction, plane_losses, rip, supply_zones
from pcbx.route.exact import Exact
from pcbx.route.grid import Fields, Grid, ViaField, rasterise
from pcbx.route.search import find_path, polyline

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_route_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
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
	(net 3 "B")
	(net 4 "WALL2")
"""
NETS = {"A": 1, "WALL": 2, "B": 3, "WALL2": 4}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


@contextlib.contextmanager
def kept_less(*switches: str, tried: str = ""):
    """The tree as it keeps its switches LESS these, PCBX_TRY as given: a scratch improvements file
    (PCBX_IMPROVEMENTS_FILE) with the kept list in force without them, its overrides as they are - B-510: a case that
    needs a switch OFF stays true after the switch is kept (V2-NO-MEMORY-BOUND: 2026-12-11)."""
    state = improve.reload()
    less = {"kept": [name for name in state["kept"] if name not in switches], "reverted": list(state["reverted"]),
            "overrides": state["overrides"]}
    folder = TMP / "kept_less"
    folder.mkdir(parents=True, exist_ok=True)
    scratch = folder / "improvements_less.yaml"
    scratch.write_text(yaml.safe_dump(less), encoding="utf-8")
    with mock.patch.dict(os.environ, {improve.ENV_TRY: tried, improve.ENV_FILE: str(scratch)}):
        yield


def tiny_board(pads, name: str = "tiny") -> Board:
    """A 10 x 10 mm two-layer board (corner 10, 10) with one 0.6 mm SMD pad per entry (ref, x, y, net).
    KiCad's defaults are its rules: track 0.2 mm, clearance 0.2 mm, edge clearance 0.5 mm, via 0.6 / 0.3 mm."""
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
    path = folder / "tiny.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def lane_board(centre_y: float, gap: float) -> Board:
    """Net A has a pad on each side of a wall of net WALL; the only way through is a channel 2 mm long, `gap` mm of
    free room between the copper of its two sides, centred on y = centre_y."""
    board = tiny_board([("P1", 12, 13, "A"), ("P2", 18, 17, "A")], "lane")
    upper, lower = centre_y - gap / 2.0 - 0.1, centre_y + gap / 2.0 + 0.1      # centre lines of the 0.2 mm wall tracks
    for net, start, end in (("WALL", (14, upper), (16, upper)), ("WALL", (14, upper), (14, 10.8)),      # two nets: each wall is one
                            ("WALL2", (14, lower), (16, lower)), ("WALL2", (14, lower), (14, 19.2))):   # piece of copper for KiCad
        board.add_track(net, "F.Cu", start, end, 0.2)
    return board


class Polygons(unittest.TestCase):
    def test_case_008_a_polygon_with_a_hole_keeps_its_hole(self):
        frame = shapely.Polygon([(0, 0), (10, 0), (10, 10), (0, 10)], [[(1, 1), (9, 1), (9, 9), (1, 9)]])
        grid = Grid((0, 0, 10, 10), step=0.1)
        mask = rasterise(frame, grid)
        ix, iy = grid.cell(5.0, 5.0)
        self.assertFalse(mask[iy, ix])                                   # the centre is free
        for x, y in ((0.5, 5.0), (9.5, 5.0), (5.0, 0.5), (5.0, 9.5), (0.5, 0.5), (9.5, 9.5)):
            ix, iy = grid.cell(x, y)
            self.assertTrue(mask[iy, ix], (x, y))                        # the 1 mm frame is blocked
        self.assertTrue(30.0 < mask.sum() * 0.01 <= 36.0)               # the frame has 36 mm2 (centres on its edge do not count)
        for x, y in ((1.5, 1.5), (8.5, 8.5), (3.0, 7.0)):
            ix, iy = grid.cell(x, y)
            self.assertFalse(mask[iy, ix], (x, y))
        # the same polygon as an obstacle of a field: the distance inside the hole is the distance to the frame
        board = tiny_board([("P1", 12, 15, "A")], "hole")
        fields = Fields(board, Rules(board, None, None))
        field = np.full(fields.grid.shape, grid_module.INF, dtype=np.float32)
        ring = shapely.Polygon([(11, 11), (19, 11), (19, 19), (11, 19)], [[(12, 12), (18, 12), (18, 18), (12, 18)]])
        fields._stamp2(field, ring, 0.0, 1.0)
        ix, iy = fields.grid.cell(15.0, 12.5)
        self.assertAlmostEqual(float(field[iy, ix]), 0.5, places=4)      # 0.5 mm inside the hole: that far from the frame
        ix, iy = fields.grid.cell(11.5, 15.0)
        self.assertLessEqual(float(field[iy, ix]), 0.0)                  # on the frame
        ix, iy = fields.grid.cell(15.0, 15.0)
        self.assertGreater(float(field[iy, ix]), 1.0)                    # the middle of the hole is far from it


class FieldsOnce(unittest.TestCase):
    def test_case_003_fields_are_built_once_and_indexed(self):
        project = Project.open(ROOT / "boards" / "h743_fc_checkpoints" / "pre_routing" / "H743_FC.kicad_pcb")
        board, rules = project.board(), project.rules()
        started = time.time()
        fields = Fields(board, rules, step=0.05, reach=1.0)
        via = ViaField(fields, "/SPI1_SCK", 0.4, 0.2, 0.1)
        built = time.time() - started
        self.assertLess(built, 30.0)
        self.assertEqual(fields.d1.shape[0], len(board.copper_layers))
        self.assertEqual(fields.grid.step, 0.05)
        rng = np.random.default_rng(1)
        minx, miny, maxx, maxy = board.outline.bounds
        xs, ys = rng.uniform(minx, maxx, 100000), rng.uniform(miny, maxy, 100000)
        started = time.time()
        free = via.free(xs, ys)
        self.assertLess(time.time() - started, 1.0)
        self.assertEqual(free.shape, (100000,))
        self.assertTrue(0.02 < free.mean() < 0.6)                        # some places take a via, most do not
        self.assertFalse(via.free([minx - 5.0], [miny - 5.0])[0])        # outside the board
        # the answers are exact distances: a via is free where it clears every pad of another net on every layer
        pad = next(pad for fp in board.footprints for pad in fp.pads if pad.net == "/SPI1_SCK")
        self.assertFalse(via.at(*pad.pos) and pad.smd)                   # not in an SMD pad, its own included

    def test_the_fields_are_exact_at_the_limit(self):
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 15, 15, "B")], "exact")
        rules = Rules(board, None, None)
        fields = Fields(board, rules)
        grid = fields.grid
        free = fields.passable("A", 0.1, 0.2)
        layer = fields.layer_index["F.Cu"]
        # pad P2 (net B) is 0.6 mm wide: its left edge is at x = 14.7; a 0.2 mm track of net A needs 0.1 + 0.2 = 0.3 mm
        ix, iy = grid.cell(14.4, 15.0)
        self.assertAlmostEqual(float(fields.foreign("A", layer)[iy, ix]), 0.3, places=5)
        self.assertEqual(free[layer, iy, ix], 1)                         # exactly at the limit: free (margin 0)
        self.assertEqual(free[layer, iy, ix + 1], 0)                     # 0.05 mm closer: not free
        self.assertEqual(fields.passable("B", 0.1, 0.2)[layer, iy, ix + 1], 1)       # the pad's own net may go there
        back = fields.layer_index["B.Cu"]
        self.assertEqual(free[back, iy, ix + 3], 1)                      # nothing on the other side of the board
        # the board edge at x = 10: 0.1 + 0.5 mm
        ix, iy = grid.cell(10.6, 15.0)
        self.assertEqual((free[layer, iy, ix], free[layer, iy, ix - 1]), (1, 0))
        self.assertEqual(fields.passable("A", 0.1, 0.2, layers=["B.Cu"])[layer].sum(), 0)    # a closed layer

    def test_a_via_finds_its_whole_need_inside_the_reach_of_the_fields(self):
        """The fields know the distance to the copper of other nets only within their reach - 1 mm unless a wide track
        asks for more. A via whose land plus clearance is more than that (2.0 mm here, 0.2 mm clearance: 1.2 mm) found
        every site between the reach and its need free, and the exact check refused each one: pic_programmer with its
        1.6 mm vias lost eight searches per connection that way (2026-12-01). The reach follows the largest via now:
        no site the fields call free is refused by the exact check, at any distance from a track of another net."""
        board = tiny_board([("P1", 11.5, 16.0, "A"), ("P2", 18.5, 16.0, "A")], "reach")
        board.add_track("WALL", "F.Cu", (11.0, 12.0), (19.0, 12.0), 0.2)
        entry = {"class": "slow_digital", "amps": None, "pad_amps": {}, "clearance_mm": 0.2,
                 "width_mm": {"F.Cu": 0.2, "B.Cu": 0.2}, "width_min_mm": {"F.Cu": 0.2, "B.Cu": 0.2},
                 "stub_width_mm": {"F.Cu": 0.2, "B.Cu": 0.2}, "neck": {}, "via": {"diameter": 2.0, "drill": 0.8, "count": 1},
                 "layers_allowed": ["F.Cu", "B.Cu"]}
        router = Router(board, Rules(board, None, None), {"nets": {"A": entry}})
        parameters = router.parameters("A")
        self.assertEqual(parameters["via"], (2.0, 0.8))
        need = 1.0 + parameters["clearance"]                                  # the land and the clearance: 1.2 mm
        self.assertGreater(router.fields.reach, need)
        free = router.fields.via_ok("A", 2.0, 0.8, parameters["clearance"])
        told, refused = [], []
        for number in range(28):                                              # centres 0.75 mm to 2.1 mm below the wall's centre line
            y = round(12.75 + 0.05 * number, 2)
            ix, iy = router.grid.cell(15.0, y)
            problems = router._problems([{"kind": "via", "net": "A", "at": (15.0, y), "size": 2.0, "drill": 0.8,
                                          "layers": ("F.Cu", "B.Cu")}])
            told.append(bool(free[iy, ix]))
            refused.append(bool(problems))
        self.assertEqual([y for y in range(28) if told[y] and refused[y]], [])    # free for the fields, refused by the exact check
        self.assertIn(True, refused)                                              # the wall is near enough to matter ...
        self.assertTrue(refused[10])                                              # ... 1.25 mm away: 0.15 mm between land and wall
        self.assertIn(True, told)                                                 # ... and far enough to leave sites
        self.assertEqual(told.index(True), refused.index(False))                  # the first free site is the first the check accepts

    def test_d148_the_cell_is_doubled_until_the_fields_of_a_large_board_fit_the_memory_budget(self):
        """Coordinator's rule D-148 (memory counts as load; the engine itself needs the bound): what grows with the
        board area is the grid of the fields. Its cell is 0.05 mm and is doubled until cells x copper layers fits
        CELL_LAYER_BUDGET - video_4layer (312 x 107 mm, 4 layers: 53.4 M cell-layers at 0.05 mm) gets 0.1 mm. The
        grid only proposes, the exact check decides: on the coarser grid the same connection is found and is clean.
        v2 (task B-010, switch V2-NO-MEMORY-BOUND: no memory rule): the budget is asked of no board that names no
        time - every size gets 0.05 mm here; what the TIME of a stage then decides is pcbx.tests.test_no_memory_bound's.
        Both answers are asked here, the switch on and off, whatever the tree keeps (B-510).
        The second half - a coarser grid that is handed in finds the same connection, clean - holds either way."""
        from pcbx.route.core import CELL_LAYER_BUDGET, GRID_STEP_MM, grid_step
        switch = "V2-NO-MEMORY-BOUND"

        class Sized:
            def __init__(self, width: float, height: float, layers: int):
                self.outline = shapely.box(0.0, 0.0, width, height)
                self.copper_layers = [f"L{number}" for number in range(layers)]

        self.assertEqual(GRID_STEP_MM, 0.05)
        # BOTH answers whatever the tree keeps (B-510: the switch is kept since 2026-12-11) - with it tried, and with a
        # scratch improvements file that is the kept list in force less the switch
        for by_time_alone in (True, False):
            with (mock.patch.dict(os.environ, {improve.ENV_TRY: switch}) if by_time_alone else kept_less(switch)):
                self.assertEqual(improve.on(switch), by_time_alone)
                for width, height, layers, expected in ((36.0, 36.0, 8, 0.05), (109.5, 65.0, 4, 0.05), (312.0, 107.0, 4, 0.1),
                                                        (500.0, 400.0, 6, 0.4), (10.0, 10.0, 2, 0.05)):
                    step = grid_step(Sized(width, height, layers))
                    if by_time_alone:                                    # no memory bound: the fine cell on every board
                        self.assertEqual(step, GRID_STEP_MM, (width, height, layers))
                        continue
                    self.assertEqual(step, expected, (width, height, layers))
                    self.assertLessEqual((width / step + 5) * (height / step + 5) * layers, CELL_LAYER_BUDGET)
                    if step > GRID_STEP_MM:                              # no coarser than the budget asks for
                        finer = step / 2.0
                        self.assertGreater((width / finer + 5) * (height / finer + 5) * layers, CELL_LAYER_BUDGET)
        board = tiny_board([("P1", 12, 13, "A"), ("P2", 18, 17, "A")], "step")
        self.assertEqual(Router(board, Rules(board, None, None)).grid.step, 0.05)     # a small board keeps the fine grid
        for step in (0.1, 0.2):
            board = lane_board(centre_y=15.0, gap=1.0)
            router = Router(board, Rules(board, None, None), step=step)
            self.assertEqual(router.grid.step, step)
            result = router.route_net("A")
            self.assertEqual((result["routed"], result["open"]), (1, 0), (step, result["reasons"]))
            laid = [{"kind": "track", "net": t.net, "layer": t.layer, "start": t.start, "end": t.end, "width": t.width}
                    for t in board.tracks if t.net == "A"]
            self.assertEqual(Exact(board, router.rules).check(laid, ignore=[item.uuid for item in router.laid]), [], step)


class MarginZero(unittest.TestCase):
    def route(self, board):
        rules = Rules(board, None, None)
        router = Router(board, rules)
        parameters = router.parameters("A")
        self.assertEqual((parameters["widths"][0], parameters["clearance"]), (0.2, 0.2))
        parameters["allowed"] = ["F.Cu"]
        groups = router.groups("A")
        self.assertEqual(len(groups), 2)
        done = router.connect("A", router.cells(groups[0]), router.cells(groups[1]), parameters)
        return router, done

    def test_case_010_a_lane_exactly_one_track_wide_is_found(self):
        board = lane_board(centre_y=15.0, gap=0.2 + 2 * 0.2)             # track width + 2 x clearance = 0.6 mm
        router, done = self.route(board)
        self.assertTrue(done["ok"], done.get("reason"))
        self.assertEqual(done["tries"], 1)                               # found at once, with margin 0
        inside = [c for c in done["candidates"] if c["kind"] == "track" and min(c["start"][0], c["end"][0]) <= 14.0
                  and max(c["start"][0], c["end"][0]) >= 16.0]
        self.assertEqual(len(inside), 1)
        self.assertEqual((inside[0]["start"][1], inside[0]["end"][1]), (15.0, 15.0))     # down the middle of the channel
        self.assertEqual(Exact(board, router.rules).check(done["candidates"], ignore=[item.uuid for item in done["items"]]), [])
        folder = Path(board.path).parent / "out"
        folder.mkdir()
        verdict = gate.drc_filled(board.save(folder / "tiny.kicad_pcb"), folder / "drc")
        self.assertEqual((verdict["errors"], verdict["unconnected"]), (0, 0), verdict["errors_by_type"])

    def test_a_lane_whose_centre_is_beside_the_grid_is_found_by_moving_the_track_by_what_is_missing(self):
        board = lane_board(centre_y=15.02, gap=0.6)
        rules = Rules(board, None, None)
        fields = Fields(board, rules)
        layer = fields.layer_index["F.Cu"]
        free = fields.passable("A", 0.1, 0.2)
        ix0, iy = fields.grid.cell(14.5, 15.0)
        self.assertEqual(free[layer, iy - 1:iy + 3, ix0].sum(), 0)        # no grid row has 0.3 mm to both sides
        router, done = self.route(board)
        self.assertTrue(done["ok"], done.get("reason"))
        inside = [c for c in done["candidates"] if c["kind"] == "track" and min(c["start"][0], c["end"][0]) <= 14.0
                  and max(c["start"][0], c["end"][0]) >= 16.0]
        self.assertEqual(len(inside), 1)
        self.assertAlmostEqual(inside[0]["start"][1], 15.02, places=5)
        self.assertAlmostEqual(inside[0]["end"][1], 15.02, places=5)
        fresh = Board.load(board.save(Path(board.path).parent / "moved.kicad_pcb"))
        mine = [track for track in fresh.tracks if track.net == "A"]
        others = Exact(fresh, Rules(fresh, None, None))
        for track in mine:                                              # what was written is clean against the wall
            others.remove(track)
        self.assertEqual(others.check([{"kind": "track", "net": "A", "layer": t.layer, "start": t.start, "end": t.end, "width": t.width}
                                       for t in mine]), [])

    def test_a_lane_that_is_too_narrow_is_not_taken(self):
        board = lane_board(centre_y=15.0, gap=0.59)
        _router, done = self.route(board)
        self.assertFalse(done["ok"])
        self.assertEqual([track for track in board.tracks if track.net == "A"], [])     # nothing was written

    def test_search_and_polyline(self):
        passable = np.ones((2, 40, 60), dtype=np.uint8)
        passable[0, :, 30] = 0
        vias = np.zeros((40, 60), dtype=np.uint8)
        self.assertIsNone(find_path(passable, vias, [(0, 5, 5)], [(0, 35, 55)]))         # a wall and no via allowed
        vias[:, :] = 1
        path = find_path(passable, vias, [(0, 5, 5)], [(0, 35, 55)])
        pieces = polyline(path)
        self.assertEqual([piece[0] for piece in pieces].count("via"), 2)                 # over the wall on the other layer
        self.assertEqual((tuple(path[0]), tuple(path[-1])), ((0, 5, 5), (0, 35, 55)))
        passable[0, 20, 30] = 1                                                          # one cell of the wall opens
        path = find_path(passable, vias, [(0, 5, 5)], [(0, 35, 55)])
        self.assertEqual([piece[0] for piece in polyline(path)], ["track"])
        self.assertIn((0, 20, 30), [tuple(cell) for cell in path])

    def test_a_net_with_more_source_cells_than_the_first_heap_holds_is_searched_and_cells_outside_are_no_sources(self):
        """public_motormonster.route, 2026-12-01: the rip-up asked for the way of Vdrive - a group with large pads and
        a trunk, more than 65 536 source cells - and the process ended with an access violation: the kernel pushed
        every source into a heap of 65 536 places without a look at its size (it is compiled without bounds checks).
        The heap now has room for all sources, and a cell outside the arrays is no source."""
        passable = np.ones((1, 300, 400), dtype=np.uint8)
        vias = np.zeros((300, 400), dtype=np.uint8)
        sources = [(0, iy, ix) for iy in range(300) for ix in range(300)]                # 90 000 cells
        self.assertGreater(len(sources), 1 << 16)
        for _again in range(3):                                                          # a heap overrun does not always show at once
            path = find_path(passable, vias, sources, [(0, 150, 399)])
            self.assertEqual(tuple(path[-1]), (0, 150, 399))
            self.assertEqual(len(path), 101)                                             # from the nearest source cell, straight
            self.assertEqual(tuple(path[0]), (0, 150, 299))
        outside = [(0, -5, 10), (0, 10, 4000), (3, 10, 10), (0, 300, 10)]
        self.assertIsNone(find_path(passable, vias, outside, [(0, 150, 399)], margin_cells=0))
        path = find_path(passable, vias, outside + [(0, 150, 390)], [(0, 150, 399)], margin_cells=0)
        self.assertEqual((tuple(path[0]), len(path)), ((0, 150, 390), 10))
        for margin in (0, 80):                                                           # and no target either
            self.assertIsNone(find_path(passable, vias, [(0, 150, 10)], [(0, -3, 20), (0, 150, 4000), (2, 5, 5)], margin_cells=margin))

    def test_a_net_whose_current_needs_a_group_of_vias_does_not_change_layers_on_one(self):
        """HR-PWR-01 / E11: a layer change of a conductor needs as many vias as its current asks for (rules.json:
        IPC-2152 on the barrel). The search lays single vias, so such a net stays on its layer and is left open with
        the reason - on public_motormonster (2026-12-01) 11 to 15 single vias of 3.5 A nets were laid, refused by the
        judge and taken off with their nets. Here: a wall across F.Cu, the only way round it is the other side."""
        def rules_for(amps: float) -> dict:
            return {"nets": {"A": {"class": "power_rail", "amps": amps, "pad_amps": {}, "clearance_mm": 0.2,
                                   "width_mm": {"F.Cu": 0.2, "B.Cu": 0.2}, "width_min_mm": {"F.Cu": 0.2, "B.Cu": 0.2},
                                   "via": {"diameter": 0.6, "drill": 0.3, "count": 1, "amps_per_via": 1.0},
                                   "layers_allowed": ["F.Cu", "B.Cu"]}}}

        def walled() -> Board:
            board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "wall")
            board.add_track("WALL", "F.Cu", (15.0, 10.7), (15.0, 19.3), 0.2)
            return board

        board = walled()
        router = Router(board, Rules(board, None, None), rules_for(0.5))
        self.assertEqual((router.vias_needed("A"), router.vias_needed("A", 2.5), router.vias_needed("WALL")), (1, 3, 1))
        result = router.route_net("A")
        self.assertEqual((result["routed"], result["open"]), (1, 0), result["reasons"])
        self.assertEqual(len([item for item in router.laid if type(item).__name__ == "Via"]), 2)      # down and up again
        board = walled()
        router = Router(board, Rules(board, None, None), rules_for(2.5))
        self.assertEqual(router.vias_needed("A"), 3)
        result = router.route_net("A")
        self.assertEqual((result["routed"], result["open"]), (0, 1))
        self.assertIn("its current needs 3 vias at one", result["reasons"][0])
        self.assertEqual(router.laid, [])                                                    # nothing was laid against the rule


class Transactions(unittest.TestCase):
    def test_case_016_a_rejected_route_leaves_nothing_behind(self):
        board = tiny_board([("P1", 12, 13, "A"), ("P2", 18, 17, "A")], "undo")
        router = Router(board, Rules(board, None, None))
        before = board.dumps()
        counts = (len(board.tracks), len(board.vias))
        clean = router.fields.passable("A", 0.1, 0.2).copy()
        transaction = Transaction(router)
        items = transaction.lay([
            {"kind": "track", "net": "A", "layer": "F.Cu", "start": (12, 13), "end": (14, 13), "width": 0.2},
            {"kind": "track", "net": "A", "layer": "F.Cu", "start": (14, 13), "end": (15, 14), "width": 0.2},
            {"kind": "via", "net": "A", "at": (15, 14), "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")},
            {"kind": "track", "net": "A", "layer": "B.Cu", "start": (15, 14), "end": (18, 17), "width": 0.2}])
        self.assertEqual((len(items), len(board.tracks), len(board.vias)), (4, 3, 1))
        self.assertEqual(transaction.rollback(), 4)
        self.assertEqual((len(board.tracks), len(board.vias)), counts)
        self.assertEqual(board.dumps(), before)                          # the file is the one at the mark, byte for byte
        self.assertTrue((router.fields.passable("A", 0.1, 0.2) == clean).all())          # fields and index never saw it
        self.assertEqual(router.exact.check([{"kind": "track", "net": "B", "layer": "F.Cu", "start": (13, 12.5), "end": (13, 13.5),
                                              "width": 0.2}]), [])
        # the same pieces committed: now they are copper for the index and for the fields
        transaction = Transaction(router)
        transaction.lay([{"kind": "track", "net": "A", "layer": "F.Cu", "start": (12, 13), "end": (14, 13), "width": 0.2}])
        transaction.commit()
        problems = router.exact.check([{"kind": "track", "net": "B", "layer": "F.Cu", "start": (13, 12.5), "end": (13, 13.5), "width": 0.2}])
        self.assertEqual([problem["type"] for problem in problems], ["shorting_items"])
        ix, iy = router.grid.cell(13.0, 13.0)
        self.assertEqual(router.fields.passable("B", 0.1, 0.2)[0, iy, ix], 0)
        with self.assertRaises(RuntimeError):
            transaction.rollback()

    def test_case_017_rip_up_follows_the_copper_not_a_rectangle(self):
        board = tiny_board([("P1", 12, 13, "A"), ("P2", 14, 13, "A"), ("P3", 12, 14, "A"), ("P4", 14, 14, "A")], "rip")
        first = [board.add_track("A", "F.Cu", (12, 13), (13, 13), 0.2), board.add_track("A", "F.Cu", (13, 13), (14, 13), 0.2)]
        second = [board.add_track("A", "F.Cu", (12, 14), (14, 14), 0.2)]          # 1 mm below, the same net, not joined
        start = next(pad for fp in board.footprints for pad in fp.pads if pad.name == "P1.1")
        joined = board.connected_items(start, with_zones=False)
        self.assertEqual({type(item).__name__ for item in joined}, {"Pad", "Track"})
        self.assertEqual(sorted(item.name for item in joined if type(item).__name__ == "Pad"), ["P1.1", "P2.1"])
        removed = rip(board, start)
        self.assertEqual(sorted(track.uuid for track in removed), sorted(track.uuid for track in first))
        self.assertEqual([track.uuid for track in board.tracks], [second[0].uuid])       # the other island is untouched
        self.assertEqual(len(board.footprints), 4)                                       # pads are never ripped


class WholeBoards(unittest.TestCase):
    def route(self, name: str):
        source = sorted((ROOT / "bench" / "boards" / name / "route").glob("*.kicad_pcb"))[0]
        folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
        project = Project.open(source).copy_to(folder / "work")
        board = project.board()
        board.seed_uuids(0)
        router = Router(board, project.rules())
        summary = router.route_all()
        result = board.save(folder / "work" / "routed" / source.name)
        for extra in project.dir.glob(f"{source.stem}.kicad_*"):
            if extra.suffix != ".kicad_pcb":
                shutil.copyfile(extra, result.parent / extra.name)
        before = gate.drc_filled(source, folder / "drc_before")
        after = gate.drc_filled(result, folder / "drc_after")
        return board, summary, before, after, result

    def check(self, name: str, connections: int):
        board, summary, before, after, result = self.route(name)
        self.assertEqual((summary["connections"], summary["routed"], summary["open"]), (connections, connections, 0), summary["nets"])
        self.assertEqual(before["unconnected"], connections)
        self.assertEqual(after["unconnected"], 0, after["unconnected_by_net"])
        self.assertEqual(after["errors_by_type"], before["errors_by_type"])              # no new DRC error of any kind
        self.assertGreaterEqual(len(board.tracks), connections)
        return board, result

    def test_synth_led_2layer_is_routed_completely(self):
        board, result = self.check("synth_led_2layer", 9)
        again, _summary, _before, _after, second = self.route("synth_led_2layer")
        self.assertEqual(result.read_bytes(), second.read_bytes())       # the same input gives the same file

    def test_pw_test1_is_routed_completely(self):
        self.check("pw_test1", 10)


class CopperText(unittest.TestCase):
    def test_case_061_text_on_a_copper_layer_is_copper_without_a_net_for_the_search_and_for_the_exact_check(self):
        """CASE-061 (D-141): KiCad's DRC counts text on a copper layer as copper without a net - a track across the
        board's name is a `clearance` error. Board.copper_graphics lists the text; the fields of the router keep every
        net off it by that net's clearance, and the exact check refuses the track."""
        source = sorted((ROOT / "bench" / "boards" / "complex_hierarchy" / "route").glob("*.kicad_pcb"))[0]
        project = Project.open(source).copy_to(TMP / f"text_{uuid.uuid4().hex[:6]}" / "work")
        board = project.board()
        texts = [graphic for graphic in board.copper_graphics if graphic.get("kind") == "text"]
        self.assertEqual(sorted(graphic["layer"] for graphic in texts), ["B.Cu", "F.Cu"])
        router = Router(board, project.rules())
        net = sorted(name for name, pads in board.net_pads().items() if name and len(pads) > 1)[0]
        parameters = router.parameters(net)
        halves = [width / 2.0 for width in parameters["widths"]]
        free = router.fields.passable(net, halves, parameters["clearance"], 0.0, router.layers).astype(bool)
        for graphic in texts:
            layer = router.fields.layer_index[graphic["layer"]]
            other = 1 - layer
            inside = rasterise(graphic["shape"], router.grid)
            self.assertGreater(int(inside.sum()), 1000)
            self.assertEqual(int((free[layer] & inside).sum()), 0, graphic["layer"])          # closed where the text is ...
            self.assertGreater(int((free[other] & inside).sum()), 0.5 * int(inside.sum()))    # ... and only on its own layer
            minx, miny, maxx, maxy = graphic["shape"].bounds
            middle = ((minx + maxx) / 2.0, (miny + maxy) / 2.0)
            across = {"kind": "track", "net": net, "layer": graphic["layer"], "width": parameters["widths"][layer],
                      "start": (middle[0] - 1.0, middle[1]), "end": (middle[0] + 1.0, middle[1])}
            found = router.exact.check([across])
            self.assertTrue(any(problem["type"] in ("clearance", "shorting_items") and not problem["other_net"] for problem in found), found[:2])


HEAD_FOUR_LAYERS = (HEAD.replace('\t\t(2 "B.Cu" signal)\n', '\t\t(4 "In1.Cu" signal)\n\t\t(6 "In2.Cu" signal)\n\t\t(2 "B.Cu" signal)\n')
                    + '\t(net 5 "R")\n\t(net 6 "P")\n\t(net 7 "G")\n')
FOUR_LAYERS = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]


def zoned_board(zones) -> Board:
    """A 10 x 10 mm four-layer board (corner 10, 10) with two pads of net A and one zone per entry (net, layer, box):
    a rectangle whose FILL is the rectangle itself, written into the file as KiCad would save it - so that the fields
    read a fill without KiCad. Zone clearance 0.2 mm, minimum thickness 0.25 mm; the rules are KiCad's defaults
    (track 0.2 mm, clearance 0.2 mm, via 0.6 / 0.3 mm, 0.5 mm to the edge)."""
    from pcbx import sexpr
    text = HEAD_FOUR_LAYERS
    for number, (ref, x, y) in enumerate((("P1", 11.2, 10.9), ("P2", 18.8, 10.9))):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size 0.4 0.4) (layers "F.Cu") (net 1 "A") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"zoned_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "zoned.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    for net, layer, (x0, y0, x1, y1) in zones:
        ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        zone = board.add_zone(net, [layer], ring, clearance=0.2, min_thickness=0.25)
        zone.node.append(sexpr.build(["filled_polygon", ["layer", sexpr.Q(layer)], ["pts"] + [["xy", x, y] for x, y in ring]], indent=2))
    return board


def plan_of(planes=(), supply=("R", "P"), reference=()) -> dict:
    return {"layers": [{"name": name, "role": "signal", "supply_planes": [net for net, layer in planes if layer == name]} for name in FOUR_LAYERS],
            "supply_nets": list(supply), "reference_layers": list(reference)}


def rules_of(width: float) -> dict:
    """rules.json as far as the router reads it: net R needs `width` mm for its current on every layer."""
    return {"nets": {"R": {"class": "power_rail", "amps": 1.0, "pad_amps": {}, "clearance_mm": 0.2,
                           "width_mm": {name: width for name in FOUR_LAYERS}, "width_min_mm": {name: width for name in FOUR_LAYERS},
                           "via": {"diameter": 0.6, "drill": 0.3, "count": 1}, "layers_allowed": list(FOUR_LAYERS)}}}


class ViasThroughSupplyZones(unittest.TestCase):
    """HR-SI-08 as the owner refined it on 2026-12-01 (ACCEPTANCE_NOTES N-023, task B-311), in the search: a via of
    another net passes a supply REGION where copper of the region as wide as its net's current needs (rules.json)
    plus the zone's minimum thickness lies all round its antipad, every via laid counts for the next one, a track of
    another net never lies in or beside the fill; through a PLANE (supply or ground) a via passes unless its antipad
    would join two gaps of the plane - a row of vias never cuts it (N-023f). Numbers of the fixture: via 0.6 mm
    (land 0.3), clearances 0.2 -> antipad 0.5 mm; region width 0.5 mm + minimum thickness 0.25 mm -> the centre of a
    via lies at least 1.25 mm deep in the copper (the fields are careful by one cell of 0.05 mm)."""

    def via(self, at) -> dict:
        return {"kind": "via", "net": "A", "at": (float(at[0]), float(at[1])), "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")}

    def site(self, router, at, net: str = "A") -> bool:
        ix, iy = router.grid.cell(*at)
        return bool(router.fields.via_ok(net, 0.6, 0.3, 0.2)[iy, ix])

    def lay(self, router, at):
        transaction = Transaction(router)
        transaction.lay([self.via(at)])
        return transaction.commit()

    def test_n023_a_via_passes_a_region_where_the_ring_of_copper_holds_and_each_via_counts_for_the_next(self):
        board = zoned_board([("R", "In1.Cu", (13.0, 11.0, 19.0, 19.0))])
        router = Router(board, Rules(board, None, None), rules_of(0.5), plan_of())
        self.assertEqual([(zone.net, zone.layers) for zone in router.regions], [("R", ["In1.Cu"])])
        self.assertEqual((router.planes, router.grounds), ([], []))
        area = router.fields.areas[0]
        self.assertEqual((area.kind, area.width, area.thickness, area.clearance), ("region", 0.5, 0.25, 0.2))
        # beside the fill: free where the antipad does not touch it; in the fill: only where 1.25 mm of copper lie round the centre
        self.assertTrue(self.site(router, (11.5, 15.0)))                 # 1.5 mm from the fill
        self.assertFalse(self.site(router, (12.7, 15.0)))                # 0.3 mm from the fill: the antipad (0.5) would cut into it
        self.assertFalse(self.site(router, (13.2, 15.0)))                # in the fill, 0.2 mm deep
        self.assertFalse(self.site(router, (14.2, 15.0)))                # 1.2 mm deep: not enough
        self.assertTrue(self.site(router, (14.4, 15.0)))                 # 1.4 mm deep
        self.assertTrue(self.site(router, (16.0, 15.0)))
        self.assertTrue(self.site(router, (13.2, 15.0), net="R"))        # the region's own net is at home
        inside = shapely.contains_xy(area.zone.fill("In1.Cu"), *router.grid.centres((0, router.grid.ny, 0, router.grid.nx)))
        sites = router.fields.via_ok("A", 0.6, 0.3, 0.2).astype(bool)
        self.assertGreater(int((sites & inside).sum()), 1000)
        ys, xs = np.nonzero(sites & inside)
        edge = area.zone.fill("In1.Cu").exterior
        for iy, ix in list(zip(ys, xs))[::97]:                           # every site keeps the ring: 1.25 mm to the edge of the copper
            self.assertGreaterEqual(edge.distance(shapely.Point(router.grid.xy(int(ix), int(iy)))), 1.25 - 1e-6)
        # the exact check names every land in a region; for a via the fields decide, for a track "region" stands
        self.assertIn("region", {problem["type"] for problem in router.exact.check([self.via((16.0, 13.5))])})
        self.assertEqual(router._problems([self.via((16.0, 13.5))]), [])
        refused = router._problems([self.via((13.2, 15.0))])
        self.assertEqual([problem["type"] for problem in refused], ["region"])
        self.assertIn("mm are needed for its current", refused[0]["other"])
        track = {"kind": "track", "net": "A", "layer": "In1.Cu", "start": (15.0, 14.0), "end": (17.0, 14.0), "width": 0.2}
        self.assertIn("region", {problem["type"] for problem in router._problems([track])})
        # a track of another net: not in the fill, not within the zone's clearance of it; free on the other layers
        tracks = router.fields.passable("A", 0.1, 0.2).astype(bool)
        layer = router.fields.layer_index["In1.Cu"]
        for at, free in (((16.0, 15.0), False), ((12.75, 15.0), False), ((12.7, 15.0), True), ((11.5, 15.0), True)):
            ix, iy = router.grid.cell(*at)
            self.assertEqual(bool(tracks[layer, iy, ix]), free, at)
        ix, iy = router.grid.cell(16.0, 15.0)
        self.assertTrue(tracks[router.fields.layer_index["F.Cu"], iy, ix])
        # every via laid changes the field for the next one - and stays so through a rebuild of the fields (a rip-up)
        self.lay(router, (16.0, 13.5))
        for _state in ("laid", "rebuilt"):
            self.assertFalse(self.site(router, (16.0, 14.6)))            # 1.1 mm from the first via: antipad to antipad 0.1 mm
            self.assertFalse(self.site(router, (16.0, 15.2)))            # 1.7 mm: 1.2 mm of copper round the antipad
            self.assertTrue(self.site(router, (16.0, 15.3)))             # 1.8 mm: 1.3 mm
            self.assertEqual(router._problems([self.via((16.0, 15.3))]), [])
            self.assertEqual([problem["type"] for problem in router._problems([self.via((16.0, 15.2))])], ["region"])
            router.exact.rebuild()
            router.fields.rebuild()
        # two vias of ONE connection: each is a site alone; together the second has no ring left
        first, second = self.via((15.0, 17.0)), self.via((15.0, 17.5))
        self.assertTrue(self.site(router, first["at"]) and self.site(router, second["at"]))
        both = [problem for problem in router._problems([first, second]) if problem["type"] == "region"]
        self.assertEqual([problem["index"] for problem in both], [1])

    def test_n023_without_the_width_of_its_net_no_via_passes_a_region(self):
        board = zoned_board([("R", "In1.Cu", (13.0, 11.0, 19.0, 19.0))])
        router = Router(board, Rules(board, None, None), None, plan_of())      # no rules.json: the width is not known
        self.assertIsNone(router.fields.areas[0].width)
        self.assertFalse(self.site(router, (16.0, 15.0)))
        self.assertTrue(self.site(router, (11.5, 15.0)))
        self.assertEqual([problem["type"] for problem in router._problems([self.via((16.0, 15.0))])], ["region"])
        wide = Router(zoned_board([("R", "In1.Cu", (13.0, 11.0, 19.0, 19.0))]), Rules(board, None, None), rules_of(3.0), plan_of())
        self.assertEqual(int(wide.fields.via_ok("A", 0.6, 0.3, 0.2).astype(bool)[:, wide.grid.cell(13.0, 15.0)[0]:].sum()), 0)   # 3 mm + 0.25 + 0.5: no room in 6 mm

    def pieces(self, area) -> int:
        return int(ndimage_label(area.solid, structure=np.ones((3, 3), dtype=bool))[1])

    def test_n023f_a_row_of_vias_through_a_plane_is_never_closed(self):
        for kind, zone, plan in (("plane", ("P", "In2.Cu", (10.5, 10.5, 19.5, 19.5)), plan_of(planes=[("P", "In2.Cu")])),
                                 ("ground", ("G", "In2.Cu", (10.5, 10.5, 19.5, 19.5)), plan_of(reference=["In2.Cu"]))):
            board = zoned_board([zone])
            router = Router(board, Rules(board, None, None), rules_of(0.5), plan)
            self.assertEqual(len(router.planes), 1 if kind == "plane" else 0)
            self.assertEqual(len(router.grounds), 1 if kind == "ground" else 0)
            area = router.fields.areas[0]
            self.assertEqual((area.kind, self.pieces(area)), (kind, 1))
            self.assertTrue(self.site(router, (15.0, 15.0)))
            self.assertTrue(self.site(router, (18.7, 15.0)))             # at the edge of the plane, alone: it only widens the edge
            row = [round(11.0 + 1.1 * number, 2) for number in range(7)]  # antipads 1.0 mm wide every 1.1 mm: webs of 0.1 mm
            for x in row:
                self.assertTrue(self.site(router, (x, 15.0)), (kind, x))  # each one grows the row from the left edge
                self.lay(router, (x, 15.0))
            self.assertEqual(row[-1], 17.6)
            self.assertFalse(self.site(router, (18.7, 15.0)), kind)       # the last one would close the row to the right edge
            self.assertEqual([problem["type"] for problem in router._problems([self.via((18.7, 15.0))])], ["region"])
            self.assertTrue(self.site(router, (18.7, 12.0)), kind)        # away from the row it is a site as before
            self.assertEqual(self.pieces(area), 1, kind)
            router.exact.rebuild()
            router.fields.rebuild()                                       # after a rip-up elsewhere: the row is still known
            self.assertFalse(self.site(router, (18.7, 15.0)), kind)
            self.assertEqual(self.pieces(router.fields.areas[0]), 1, kind)
            # tracks of another net: a supply plane takes none (N-021), a ground plane is no supply zone
            tracks = router.fields.passable("A", 0.1, 0.2).astype(bool)
            ix, iy = router.grid.cell(15.0, 12.0)
            self.assertEqual(bool(tracks[router.fields.layer_index["In2.Cu"], iy, ix]), kind == "ground", kind)

    def test_n023f_however_the_vias_fall_the_plane_stays_one_piece(self):
        """Vias at random legal sites until the board has none left (60 to 85 of them on 81 mm2 - far more than any
        layout has): the copper of the plane that is wider than its minimum thickness is one piece after every one
        of them. The ring that is asked is closed by edges and the gap of a via is everything inside its ring: no
        chain of copper cells gets past a via except along the copper of the ring."""
        for seed in (0, 4, 7):
            board = zoned_board([("P", "In2.Cu", (10.5, 10.5, 19.5, 19.5))])
            router = Router(board, Rules(board, None, None), rules_of(0.5), plan_of(planes=[("P", "In2.Cu")]))
            area = router.fields.areas[0]
            rng = np.random.default_rng(seed)
            laid = 0
            while laid < 400:
                ys, xs = np.nonzero(router.fields.via_ok("A", 0.6, 0.3, 0.2))
                if not len(ys):
                    break
                pick = int(rng.integers(len(ys)))
                self.lay(router, router.grid.xy(int(xs[pick]), int(ys[pick])))
                laid += 1
                self.assertEqual(self.pieces(area), 1, f"seed {seed}, after via {laid}")
            self.assertTrue(50 < laid < 400, laid)                        # until no site was left
            self.assertLess(float(area.solid.mean()), 0.3)                # most of the copper is gone - and still one piece


class SupplyRegionsAndPlanes(unittest.TestCase):
    """ACCEPTANCE_NOTES N-021 / HR-SI-08 (task B-309): a supply zone on an inner layer is a region unless its outline
    covers 80 % of the board: such a plane lets a through via of another net pass and takes no track of another net.
    These routers are built WITHOUT rules.json: the width a region's net needs is not known, so no via of another net
    passes a region (the state before the owner's refinement N-023; with rules.json: ViasThroughSupplyZones and
    RegionsOnRealBoards)."""

    def router_of(self, name: str):
        from pcbx import classify, kicad, layerplan
        source = sorted((ROOT / "bench" / "boards" / name / "route").glob("*.kicad_pcb"))[0]
        folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
        project = Project.open(source).copy_to(folder / "work")
        filled = folder / "filled" / source.name
        kicad.copy_project_context(project.dir, filled.parent, project.name, project.name, with_schematic=False)
        kicad.refill_zones(project.pcb_path, filled)          # regions and planes are KiCad's fill: the board comes filled
        project = Project.open(filled)
        board = project.board()
        board.seed_uuids(0)
        classes = classify.classify_nets(Project.open(source))
        plan = layerplan.plan(Project.open(source), classes)
        router = Router(board, project.rules(), None, plan)
        signal = sorted(net for net, record in classes["nets"].items()
                        if record["class"] == "slow_digital" and len(board.net_pads().get(net, [])) > 1)[0]
        return router, plan, signal, folder

    def inside(self, router, fill) -> np.ndarray:
        grid = router.grid
        return shapely.contains_xy(fill, *grid.centres((0, grid.ny, 0, grid.nx)))

    def via(self, router, net: str, at) -> dict:
        size, drill = router.parameters(net)["via"]
        return {"kind": "via", "net": net, "at": (float(at[0]), float(at[1])), "size": size, "drill": drill}

    def check_regions(self, router, signal: str, layer: str, nets) -> None:
        on_layer = [zone for zone in router.regions if layer in zone.layers]
        self.assertEqual(sorted(zone.net for zone in on_layer), sorted(nets))
        parameters = router.parameters(signal)
        sites = router.fields.via_ok(signal, parameters["via"][0], parameters["via"][1], parameters["clearance"]).astype(bool)
        self.assertGreater(int(sites.sum()), 0)                # the board is not closed for vias altogether
        for zone in on_layer:
            fill = zone.fill(layer)
            self.assertFalse(fill is None or fill.is_empty, zone.net)
            cells = self.inside(router, fill)
            self.assertGreater(int(cells.sum()), 100, zone.net)
            self.assertEqual(int((sites & cells).sum()), 0, f"a via site of {signal} in the fill of {zone.net}")      # in the search
            point = fill.representative_point()
            problems = router.exact.check([self.via(router, signal, (point.x, point.y))])
            self.assertIn("region", {problem["type"] for problem in problems}, zone.net)                           # and in the exact check
            number = router.fields.layer_index[layer]
            tracks = router.fields.passable(signal, 0.1, parameters["clearance"], 0.0, router.layers)[number].astype(bool)
            self.assertEqual(int((tracks & cells).sum()), 0, f"a track cell of {signal} in the fill of {zone.net}")

    def test_n021_motormonster_three_regions_on_in1_and_a_via_site_in_the_fill_of_12v_is_refused(self):
        router, plan, signal, _folder = self.router_of("public_motormonster")
        self.assertEqual(router.planes, [])
        self.assertEqual([entry["supply_planes"] for entry in plan["layers"]], [[], [], [], []])
        self.check_regions(router, signal, "In1.Cu", ["+12V", "+3V3", "Vdrive"])
        # the region's own net may use its copper: a via of +12V inside the fill of +12V is no "region" problem
        region = next(zone for zone in router.regions if zone.net == "+12V")
        point = region.fill("In1.Cu").representative_point()
        own = router.exact.check([self.via(router, "+12V", (point.x, point.y))])
        self.assertNotIn("region", {problem["type"] for problem in own})

    def test_n021_a_plane_lets_a_via_of_another_net_pass_and_takes_no_track_of_another_net(self):
        from pcbx import kicad
        router, plan, signal, folder = self.router_of("synth_g4_6layer")
        self.assertEqual(router.regions, [])
        self.assertEqual([(zone.net, layer) for zone, layer in router.planes], [("+3V3", "In2.Cu")])
        zone, layer = router.planes[0]
        number = router.fields.layer_index[layer]
        cells = self.inside(router, zone.fill(layer))
        parameters = router.parameters(signal)
        sites = router.fields.via_ok(signal, parameters["via"][0], parameters["via"][1], parameters["clearance"]).astype(bool)
        self.assertGreater(int((sites & cells).sum()), 0.5 * int(cells.sum()))        # through vias pass (antipad, as through ground)
        iy, ix = np.argwhere(sites & cells)[len(np.argwhere(sites & cells)) // 2]
        at = router.grid.xy(int(ix), int(iy))
        self.assertEqual(router.exact.check([self.via(router, signal, at)]), [])      # legal for the exact check as well
        other = router.fields.passable("+5V", 0.1, router.parameters("+5V")["clearance"], 0.0, router.layers)[number].astype(bool)
        self.assertEqual(int((other & cells).sum()), 0)                               # no track of another net in the plane
        own = router.fields.passable("+3V3", 0.1, router.parameters("+3V3")["clearance"], 0.0, router.layers)[number].astype(bool)
        self.assertGreater(int((own & cells).sum()), 0.9 * int(cells.sum()))
        # report.md names the area a plane lost: one via of another net through it, filled again by KiCad
        size, drill = parameters["via"]
        router.board.add_via(signal, at, size, drill)
        saved = router.board.save(folder / "via" / "synth_g4_6layer.kicad_pcb")
        kicad.copy_project_context(folder / "work", saved.parent, "synth_g4_6layer", "synth_g4_6layer", with_schematic=False)
        refilled = kicad.refill_zones(saved, folder / "refilled" / "synth_g4_6layer.kicad_pcb") and Board.load(folder / "refilled" / "synth_g4_6layer.kicad_pcb")
        rows = plane_losses(router.planes, refilled)
        self.assertEqual([row["plane"] for row in rows], ["+3V3 @ In2.Cu"])
        clearance = max(float(zone.clearance or 0.0), parameters["clearance"])
        antipad = np.pi * (size / 2.0 + clearance) ** 2
        self.assertAlmostEqual(rows[0]["lost_mm2"], antipad, delta=0.25 * antipad)
        self.assertEqual((rows[0]["pieces_before"], rows[0]["pieces_after"]), (1, 1))
        self.assertAlmostEqual(rows[0]["before_mm2"] - rows[0]["after_mm2"], rows[0]["lost_mm2"], places=2)

    def test_without_the_supply_nets_of_a_plan_nothing_is_a_region(self):
        board = tiny_board([("P1", 12, 13, "A"), ("P2", 18, 17, "A")])
        self.assertEqual(supply_zones(board, None), ([], []))
        self.assertEqual(supply_zones(board, {"layers": [], "supply_nets": ["A"]}), ([], []))

    @unittest.skipIf(QUICK, "slow: KiCad fills the H743")
    def test_n021_h743_the_six_in3_zones_are_regions(self):
        router, plan, signal, _folder = self.router_of("h743_fc")
        self.assertEqual(router.planes, [])
        self.assertTrue(all(entry["supply_planes"] == [] for entry in plan["layers"]))
        self.check_regions(router, signal, "In3.Cu", ["/10V_VTX", "/3V3_MCU", "/5V_BEC", "/5V_SYS", "/Power/10V_RAW", "/VBAT_PAD"])

    @unittest.skipIf(QUICK, "slow: KiCad fills video_4layer and the fields of a 312 mm board are built")
    def test_n021_video_plus5v_on_in2_is_a_plane_and_a_via_through_it_is_legal(self):
        router, plan, signal, _folder = self.router_of("video_4layer")
        self.assertEqual(router.regions, [])
        self.assertEqual([(zone.net, layer) for zone, layer in router.planes], [("+5V", "In2.Cu")])
        self.assertEqual(next(entry for entry in plan["layers"] if entry["name"] == "In2.Cu")["supply_planes"], ["+5V"])
        zone, layer = router.planes[0]
        cells = self.inside(router, zone.fill(layer))
        parameters = router.parameters(signal)
        sites = router.fields.via_ok(signal, parameters["via"][0], parameters["via"][1], parameters["clearance"]).astype(bool)
        found = np.argwhere(sites & cells)
        self.assertGreater(len(found), 0.5 * int(cells.sum()))
        iy, ix = found[len(found) // 2]
        self.assertEqual(router.exact.check([self.via(router, signal, router.grid.xy(int(ix), int(iy)))]), [])


class RegionsOnRealBoards(unittest.TestCase):
    """HR-SI-08 as refined (N-023, task B-311) on a board of the benchmark, with the router built as the route stage
    builds it (rules.json gives the width each region's net needs). public_motormonster: three supply regions fill
    81 % of In1 - before the refinement no through via of another net had a site in them (the board had 17.5 % of
    its area as via sites for a signal net, measured 2026-12-01), now each region takes vias where the ring holds."""

    @unittest.skipIf(QUICK, "slow: KiCad fills public_motormonster, the rules are derived")
    def test_n023_motormonster_each_in1_region_takes_vias_where_the_ring_of_copper_holds(self):
        from pcbx import classify, kicad, layerplan, rules as rules_module
        from pcbx.rules import currents as currents_module
        source = sorted((ROOT / "bench" / "boards" / "public_motormonster" / "route").glob("*.kicad_pcb"))[0]
        folder = TMP / f"regions_{uuid.uuid4().hex[:6]}"
        project = Project.open(source).copy_to(folder / "work")
        classes = classify.classify_nets(Project.open(source))
        currents = currents_module.estimate(Project.open(source), classes)
        plan = layerplan.plan(Project.open(source), classes)
        rules = rules_module.derive(Project.open(source), classes, currents, "jlcpcb", plan=plan)
        filled = folder / "filled" / source.name
        kicad.copy_project_context(project.dir, filled.parent, project.name, project.name, with_schematic=False)
        kicad.refill_zones(project.pcb_path, filled)
        project = Project.open(filled)
        board = project.board()
        board.seed_uuids(0)
        router = Router(board, project.rules(), rules, plan)
        self.assertEqual(sorted(zone.net for zone in router.regions if "In1.Cu" in zone.layers), ["+12V", "+3V3", "Vdrive"])
        self.assertEqual(sorted({layer for _zone, layer in router.grounds}), ["In2.Cu"])
        signal = sorted(net for net, record in classes["nets"].items()
                        if record["class"] == "slow_digital" and len(board.net_pads().get(net, [])) > 1)[0]
        parameters = router.parameters(signal)
        size, drill = parameters["via"]
        sites = router.fields.via_ok(signal, size, drill, parameters["clearance"]).astype(bool)
        grid = router.grid
        xs, ys = grid.centres((0, grid.ny, 0, grid.nx))
        number = router.fields.layer_index["In1.Cu"]
        tracks = router.fields.passable(signal, 0.1, parameters["clearance"], 0.0, router.layers)[number].astype(bool)
        self.assertGreater(float(sites.sum()) * grid.step ** 2, 3000.0)          # mm2 of via sites; 1247 mm2 before
        for area in [area for area in router.fields.areas if area.kind == "region" and area.number == number]:
            fill = area.zone.fill("In1.Cu")
            cells = shapely.contains_xy(fill, xs, ys)
            inside = sites & cells
            self.assertGreater(int(inside.sum()), 10000, area.net)               # more than 25 mm2 of sites in each region
            self.assertEqual(int((tracks & cells).sum()), 0, area.net)           # and still no track of another net in it
            need = size / 2.0 + max(parameters["clearance"], area.clearance) + area.width + area.thickness
            edge = fill.boundary
            found = np.argwhere(inside)
            for iy, ix in found[::max(1, len(found) // 300)]:                    # 300 of them: each keeps the ring to the real edge
                self.assertGreaterEqual(edge.distance(shapely.Point(grid.xy(int(ix), int(iy)))), need - 1e-6, area.net)
        # a via laid in a region takes its ring away from the next one
        area = next(area for area in router.fields.areas if area.kind == "region" and area.net == "+12V")
        iy0, _iy1, ix0, _ix1 = area.window
        deep = np.argwhere(area.depth >= float(area.depth.max()) - 1e-6)[0]
        at = grid.xy(int(deep[1]) + ix0, int(deep[0]) + iy0)
        candidate = {"kind": "via", "net": signal, "at": at, "size": size, "drill": drill, "layers": (router.layers[0], router.layers[-1])}
        if router._problems([candidate]) == []:                                  # the deepest place of the region, if nothing else is in the way
            transaction = Transaction(router)
            transaction.lay([candidate])
            transaction.commit()
            beside = dict(candidate, at=(round(at[0] + size + 0.5, 4), at[1]))
            self.assertIn("region", {problem["type"] for problem in router._problems([beside])})


if __name__ == "__main__":
    unittest.main()
