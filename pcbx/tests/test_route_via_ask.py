"""
C-615 - a pad that hangs on a pour and can hold no via of its own is passed at once (switch V2-HANGING-VIA-ASK).

What was found (BUILDER-B's reading of the row lumenpnp_mobo.route, 2026-12-08): GND has 338 pads that hang on a pour
which a plane holds already; the net's whole current fits no track, so each of them may only get a via that needs no
stub - in its own copper (pcbx.route.power.join_to_plane, `stub` False). For an SMD pad in a large pour that copper is
the pad itself, and no via stands in an SMD pad: every search flooded the pad's layer four times and ended 'no path';
the net's 180 s (HANGING_BUDGET_S) went by and not one via was laid.

What holds with the switch on:
  * `_a_via_may_stand` (with stand-ins for the router): the field is read only with the switch on - the field of the
    search itself, at the looser of its two slacks; no target cell free -> no; one free -> yes; a target on a layer of
    the connection itself -> yes without the field; the field is kept in the caller's memory for as long as
    `router.laid` is what it was, and read anew after one item more, one less, or another one last;
  * `route_power_net` on a four-layer board - a plane of GND on In1, two pours of GND on F.Cu, each tied to the plane
    by a via of the board, 30 A that no track can carry: pad B stands in a SMALL pour (a piece of the pad's own copper,
    with room for a via) and gets its via; pad D stands in a LARGE pour (its own copper is the pad) and is passed at
    once - no search is started for it, and the result and the log say so;
  * the SAME copper as without the switch, to the last via - there the search for D is started and ends 'no path';
  * a caller that hands in no memory (pcbx.route.power.release, the pads that do not hang) is never asked.
No KiCad is needed (the fills are written as KiCad would save them: the fixture of pcbx/tests/test_route_critical.py).
"""
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

import numpy as np

from pcbx import improve
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import power
from pcbx.route.core import Router
from pcbx.route.power import Pours, join_to_plane, release, route_power_net

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_via_ask_{uuid.uuid4().hex[:8]}"
SWITCH = "V2-HANGING-VIA-ASK"
NETS = {"GND": 1}
FOUR = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
SMALL = (10.7, 10.7, 14.7, 14.7)       # 16 mm2 of GND on F.Cu round pad B: a piece of the pad's own copper (up to 30 mm2)
LARGE = (10.7, 15.5, 19.3, 19.3)       # 32.7 mm2 of GND on F.Cu round pad D: a pour - the pad's own copper is the pad
PLANE = (10.7, 10.7, 19.3, 19.3)       # GND on In1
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
	(net 1 "GND")
"""


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def pads_board(pads) -> Board:
    """A 10 x 10 mm board (corner 10, 10) with one 0.6 mm SMD pad per entry (ref, x, y, net) on F.Cu."""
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
    folder = TMP / f"board_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "board.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def filled_zone(board: Board, net: str, layer: str, box) -> object:
    """A zone whose fill is its rectangle, written as KiCad would save it (the router reads a fill without KiCad)."""
    from pcbx import sexpr
    x0, y0, x1, y1 = box
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    zone = board.add_zone(net, [layer], ring, clearance=0.2, min_thickness=0.25, connect_pads="yes")
    zone.node.append(sexpr.build(["filled_polygon", ["layer", sexpr.Q(layer)], ["pts"] + [["xy", x, y] for x, y in ring]], indent=2))
    return zone


def current_rules(net: str, amps: float, wide: float, pad_amps=None, layers=("F.Cu", "B.Cu"), via=(0.6, 0.3), per_via: float = 10.0) -> dict:
    """rules.json as far as the router reads it for one net with a current: `wide` mm for the whole current on every
    layer, 0.2 mm (the project's own minimum) for a conductor that carries nothing; one via takes `per_via` A."""
    inputs = {"project_min_mm": 0.2, "project_width_mm": 0.2, "dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "plane_area_in2": None,
              "plane_dist_mm": None, "mode": "revised"}
    return {"nets": {net: {"class": "power_rail", "amps": amps, "pad_amps": dict(pad_amps or {}), "clearance_mm": 0.2,
                           "width_mm": {name: wide for name in layers}, "width_min_mm": {name: wide for name in layers},
                           "stub_width_mm": {name: 0.2 for name in layers}, "width_inputs": {name: dict(inputs) for name in layers},
                           "neck": {}, "via": {"diameter": via[0], "drill": via[1], "count": 1, "amps_per_via": per_via},
                           "layers_allowed": list(layers)}}}


def switched(on: bool):
    """The switch on or off for a block - whatever this process tries, and whatever the tree has kept by then."""
    TMP.mkdir(parents=True, exist_ok=True)
    nothing_kept = TMP / "improvements.yaml"
    nothing_kept.write_text("kept: []\n", encoding="utf-8")
    return mock.patch.dict(os.environ, {improve.ENV_TRY: SWITCH if on else "", improve.ENV_FILE: str(nothing_kept)})


def fixture(log=None):
    """Pads B (12, 12) and D (13, 17.4) of GND on F.Cu, each in a pour of GND that a via of the board ties to the plane
    of GND on In1. 30 A that need 4 mm - wider than a track can be - so a pad that hangs on its pour may only get a via
    without a stub; the pads themselves carry nothing, and one via takes 40 A (the judge's reading names nothing)."""
    board = pads_board([("B", 12, 12, "GND"), ("D", 13, 17.4, "GND")])
    filled_zone(board, "GND", "F.Cu", SMALL)
    filled_zone(board, "GND", "F.Cu", LARGE)
    filled_zone(board, "GND", "In1.Cu", PLANE)
    board.add_via("GND", (13.7, 13.7), 0.6, 0.3)             # the small pour to the plane
    board.add_via("GND", (17.0, 17.4), 0.6, 0.3)             # the large pour to the plane
    plan = {"layers": [{"name": name, "role": "gnd_plane" if name == "In1.Cu" else "signal", "supply_planes": []} for name in FOUR],
            "supply_nets": [], "reference_layers": ["In1.Cu"]}
    rules = current_rules("GND", 30.0, 4.0, {"B.1": 0.0, "D.1": 0.0}, FOUR, per_via=40.0)
    router = Router(board, Rules(board, None, None), rules, plan, log=log)
    pours = Pours(router)
    router.guards = [pours]
    router.release = lambda net, pad: release(router, pours, net, pad)
    return board, router, pours


def counted(router) -> list:
    """Every search from here on: [(net, joined?, the first seven letters of its reason)] - Router.connect, wrapped."""
    calls = []
    inner = router.connect

    def connect(net, sources, targets, parameters, **more):
        done = inner(net, sources, targets, parameters, **more)
        calls.append((net, bool(done["ok"]), str(done.get("reason") or "")[:7]))
        return done
    router.connect = connect
    return calls


class _Fields:
    """What `_a_via_may_stand` reads of the router's fields: the names of the layers and the via field - every reading
    of it is written down."""

    def __init__(self, free=()):
        self.layers = list(FOUR)
        self.free = list(free)                                # (iy, ix) where a via may stand
        self.read = []

    def via_ok(self, net, size, drill, clearance, slack=0.0, in_pad=False):
        self.read.append((net, size, drill, clearance, slack, in_pad))
        field = np.zeros((8, 8), dtype=np.uint8)
        for iy, ix in self.free:
            field[iy, ix] = 1
        return field


class _Grid:
    step = 0.05


class _Router:
    def __init__(self, free=()):
        self.fields, self.grid, self.in_pad, self.laid = _Fields(free), _Grid(), False, []


PARAMETERS = {"allowed": ["F.Cu"], "via": (0.6, 0.3), "clearance": 0.2, "widths": [0.2, 0.2, 0.2, 0.2]}
UNDER = {(1, 3, 3): None, (1, 3, 4): None, (1, 4, 3): None}       # cells of the plane on In1 under the pad's own copper


class TheQuestion(unittest.TestCase):
    """`_a_via_may_stand` with stand-ins for the router: what it reads, what it answers, how long it remembers."""

    def test_without_the_switch_the_field_is_not_read_and_the_search_decides(self):
        router = _Router()
        with switched(False):
            self.assertTrue(power._a_via_may_stand(router, "GND", PARAMETERS, UNDER, {}))
        self.assertEqual(router.fields.read, [])

    def test_no_free_cell_under_the_pad_is_no_and_one_free_cell_is_yes(self):
        with switched(True):
            router = _Router()
            self.assertFalse(power._a_via_may_stand(router, "GND", PARAMETERS, UNDER, {}))
            # the field of the search itself (Router.connect), at the looser of its two slacks: half a cell
            self.assertEqual(router.fields.read, [("GND", 0.6, 0.3, 0.2, 0.025, False)])
            self.assertTrue(power._a_via_may_stand(_Router(free=[(4, 3)]), "GND", PARAMETERS, UNDER, {}))
            self.assertFalse(power._a_via_may_stand(_Router(free=[(5, 5)]), "GND", PARAMETERS, UNDER, {}))    # free, but not under the pad

    def test_a_target_on_a_layer_of_the_connection_itself_needs_no_via(self):
        with switched(True):
            router = _Router()
            self.assertTrue(power._a_via_may_stand(router, "GND", PARAMETERS, {(0, 3, 3): None, (1, 3, 3): None}, {}))
        self.assertEqual(router.fields.read, [])

    def test_the_field_is_kept_for_as_long_as_the_routers_copper_is_what_it_was(self):
        with switched(True):
            router, asked = _Router(), {}
            first, second = object(), object()
            router.laid.append(first)
            for _pad in range(3):                                 # three pads in a row and nothing laid in between
                self.assertFalse(power._a_via_may_stand(router, "GND", PARAMETERS, UNDER, asked))
            self.assertEqual(len(router.fields.read), 1)
            router.laid.append(second)                            # one item more: read anew
            self.assertFalse(power._a_via_may_stand(router, "GND", PARAMETERS, UNDER, asked))
            self.assertEqual(len(router.fields.read), 2)
            router.laid.pop()                                     # ... and taken back: read anew
            self.assertFalse(power._a_via_may_stand(router, "GND", PARAMETERS, UNDER, asked))
            self.assertEqual(len(router.fields.read), 3)
            router.laid[-1] = second                              # as many items, another one last: read anew
            self.assertFalse(power._a_via_may_stand(router, "GND", PARAMETERS, UNDER, asked))
            self.assertEqual(len(router.fields.read), 4)
            self.assertFalse(power._a_via_may_stand(router, "VCC", PARAMETERS, UNDER, asked))     # another net has its own field
            self.assertEqual(len(router.fields.read), 5)
            self.assertIs(asked["last"], second)


class APadThatCanHoldNoVia(unittest.TestCase):
    """route_power_net on the fixture: B gets its via in the small pour; D, in the large one, can hold none."""

    def once(self, on: bool) -> dict:
        lines = []
        with switched(on):
            _board, router, pours = fixture(lines.append)
            self.assertEqual(len(router.groups("GND")), 1)        # the pours, their vias and the plane: one piece of copper
            calls = counted(router)
            result = route_power_net(router, pours, "GND")
        vias = sorted((round(item.x, 6), round(item.y, 6), item.size, item.drill) for item in router.laid if type(item).__name__ == "Via")
        tracks = [item for item in router.laid if type(item).__name__ == "Track"]
        return {"result": result, "calls": calls, "lines": lines, "vias": vias, "tracks": tracks, "released": set(pours.released)}

    def test_the_pad_in_the_large_pour_is_passed_at_once_and_the_other_gets_its_via(self):
        got = self.once(True)
        result = got["result"]
        self.assertEqual(result["passed_at_once"]["pads"], ["D.1"])
        self.assertIn("no via may stand", result["passed_at_once"]["reason"])
        self.assertEqual((result.get("stitched"), len(got["vias"]), got["tracks"], result["open"]), (1, 1, [], 0))
        x, y = got["vias"][0][:2]
        self.assertTrue(SMALL[0] < x < SMALL[2] and SMALL[1] < y < SMALL[3], got["vias"])        # in B's own copper: the small pour
        self.assertGreater(max(abs(x - 12.0), abs(y - 12.0)), 0.38, got["vias"])                 # ... its hole beside the SMD pad
        self.assertEqual(got["calls"], [("GND", True, "")])                                      # ONE search: none was started for D
        said = [line for line in got["lines"] if "passed at once" in line]
        self.assertEqual(len(said), 1, got["lines"])
        for words in ("power GND: 1 pad(s)", "D.1", "no via may stand", "no search was started"):
            self.assertIn(words, said[0])
        self.assertEqual(got["released"], {"B.1"})                                               # B's pour may be cut now, D's may not

    def test_the_same_copper_as_without_the_switch_where_the_search_for_d_is_started_and_finds_nothing(self):
        on, off = self.once(True), self.once(False)
        self.assertEqual(off["vias"], on["vias"])                                                # the same via, to the nanometre
        self.assertEqual((off["result"].get("stitched"), off["tracks"], off["result"]["open"]), (1, [], 0))
        self.assertEqual(off["released"], on["released"])
        self.assertNotIn("passed_at_once", off["result"])
        self.assertEqual(off["calls"], [("GND", True, ""), ("GND", False, "no path")])           # B's search, then D's
        self.assertEqual([line for line in off["lines"] if "passed at once" in line], [])

    def test_a_caller_that_hands_in_no_memory_is_not_asked(self):
        with switched(True):
            board, router, pours = fixture()
            calls = counted(router)
            pad = next(item for item in board.net_pads()["GND"] if item.name == "D.1")
            planes = pours.plane_layers("GND")
            plain = join_to_plane(router, pours, "GND", pad, count=1, only=planes, stub=False)
            self.assertEqual((plain["ok"], plain["vias"], len(calls)), (False, 0, 1))            # the search was started, as before
            self.assertNotIn("passed_at_once", plain)
            self.assertTrue(plain["reason"].startswith("no path"), plain["reason"])
            asked = join_to_plane(router, pours, "GND", pad, count=1, only=planes, stub=False, asked={})
            self.assertEqual((asked["ok"], asked["vias"], asked.get("passed_at_once"), len(calls)), (False, 0, True, 1))
            self.assertIn("no via may stand in the own copper of D.1", asked["reason"])


if __name__ == "__main__":
    unittest.main()
