"""
B-307 (F1-4, the board-level job) - v1's route stage under a closure (pcbx.route.closure; swarm/INTERFACES.md A.5 /
B.6; switch V2-ROUTE-CLOSURE).

  * a closure is read and checked: what is not well formed is said, and with the switch off a closure is refused -
    while a stage WITHOUT a closure asks no switch (off: a scratch improvements file, the kept list less the switch -
    the tree keeps it since 2026-12-11, B-510; the module tries V2-ROUTE-CONFINED too, whose code the closure is);
  * the router of a closure meets the copper of a proven area ON its exit and nowhere else: the run to the exit ends
    on the polygon's edge, no track of the run enters a polygon that closes its layer, no via stands in a closed
    polygon of any layer - whoever asks the exact check;
  * a pad in a closed polygon without an exit stays open, and nothing is laid towards it into the polygon;
  * the copper of the areas is LOCKED: in no `laid`, declared to the judge all the same (`_new_items`), never taken
    off - a refusal that names it leaves it, says it under `blamed`, and is read as one that names no copper;
  * the closure goes on with every router of the stage (`_router_on`);
  * `said`: an exit is ok when the piece of copper that ends on it reaches an end of its net outside; copper of the
    run in a closed polygon is measured (`inside`), not assumed;
  * B-326 (D-099): an exit nobody met is no pin of the result - its stub (the area's copper that ends on it in the
    air, back to the first pad, via or junction something still holds) is named, the board the judge is shown is the
    stage's board less it, the stage's own board keeps it, and `said` names what is not on the result
    (`exits[].taken_off`); an exit that is met keeps its stub, of a trunk with two exits only the branch nobody met
    goes, copper of the run that dangles and locked copper that hangs elsewhere are the judge's to count;
  * on synth_led_2layer the whole stage runs under a closure with KiCad: nothing of the run lies in the closed
    polygon, and run.json has the closure's word.

The unit tests need no KiCad; the last group does (PCBX_QUICK=1 leaves it out).
"""
import contextlib
import inspect
import json
import os
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import yaml
from shapely.geometry import LineString, Point, box

from pcbx import improve
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import closure as closure_module
from pcbx.route import confined as confined_module
from pcbx.route import ends as ends_module
from pcbx.route import run as run_module
from pcbx.route.core import Router as V1Router

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_closure_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "V2-ROUTE-CLOSURE"
CONFINED = confined_module.SWITCH                   # V2-ROUTE-CONFINED, whose code the closure is: `asked` wants both on
_env_before = None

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
	(net 2 "B")
	(net 3 "C")
"""
NETS = {"A": 1, "B": 2, "C": 3}
PROVEN = box(16.0, 13.0, 19.0, 17.0)                # the proven area: closed on F.Cu
EXIT = {"net": "A", "at": [16.0, 15.0], "layer": "F.Cu", "width_mm": 0.2}


def setUpModule():
    global _env_before
    _env_before = os.environ.get("PCBX_TRY")
    os.environ["PCBX_TRY"] = ",".join((SWITCH, CONFINED))           # both tried: the module needs nothing kept (B-510)


def tearDownModule():
    if _env_before is None:
        os.environ.pop("PCBX_TRY", None)
    else:
        os.environ["PCBX_TRY"] = _env_before
    shutil.rmtree(TMP, ignore_errors=True)


@contextlib.contextmanager
def kept_less(*switches: str, tried: str = ""):
    """The tree as it keeps its switches LESS these, PCBX_TRY as given: a scratch improvements file
    (PCBX_IMPROVEMENTS_FILE) with the kept list in force without them, its overrides as they are - B-510: a case that
    needs a switch OFF stays true after the switch is kept (V2-ROUTE-CLOSURE: 2026-12-11)."""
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
    """A 10 x 10 mm two-layer board (corners 10, 10 and 20, 20) with one 0.6 mm SMD pad on F.Cu per entry
    (ref, x, y, net); KiCad's defaults are its rules (the board of pcbx/tests/test_route_confined.py)."""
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


def between(more=(), exits=(EXIT,), closed=None, name: str = "between"):
    """Net A: a pad outside at (12, 15), a pad IN the proven area at (18, 15) with the area's own track to its exit on
    the edge (16, 15). -> (board, router under the closure, the area's track)."""
    board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")] + list(more), name)
    own = board.add_track("A", "F.Cu", (18.0, 15.0), (16.0, 15.0), 0.2)
    given = {"closed": closed if closed is not None else [{"layer": "F.Cu", "polygon": PROVEN}], "exits": list(exits)}
    router = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
    closure_module.lay_over(router, closure_module.read(board, closure_module.asked(None, given)))
    left = closure_module.lock(router, [own])
    assert left == []
    return board, router, own


def via(at, net="A"):
    return {"kind": "via", "net": net, "at": at, "size": 0.6, "drill": 0.3, "layers": ("F.Cu", "B.Cu")}


def track(start, end, net="A", layer="F.Cu"):
    return {"kind": "track", "net": net, "layer": layer, "start": start, "end": end, "width": 0.2}


class TheClosureIsRead(unittest.TestCase):
    def test_what_is_not_well_formed_is_said(self):
        board = tiny_board([("P1", 12, 15, "A")], "read")
        for given, word in (([1, 2], "no dict"),
                            ({"closed": [], "walls": []}, "walls"),
                            ({"closed": [{"layer": "F.Cu"}]}, "closed[0]"),
                            ({"closed": [{"layer": "In9.Cu", "polygon": PROVEN}]}, "In9.Cu"),
                            ({"closed": [{"layer": None, "polygon": [[0, 0], [1, 1]]}]}, "closed[0].polygon"),
                            ({"keep_in": [[0, 0]]}, "keep_in"),
                            ({"exits": [{"net": "A", "layer": "F.Cu"}]}, "exits[0]"),
                            ({"exits": [{"net": "NOPE", "at": [16, 15], "layer": "F.Cu"}]}, "NOPE"),
                            ({"exits": [{"net": "A", "at": [16, 15], "layer": "In9.Cu"}]}, "In9.Cu"),
                            ({"exits": [dict(EXIT, current_a="much")]}, "exits[0]"),
                            ({"exits": [dict(EXIT, current_a=-1)]}, "current_a")):
            with self.assertRaises(closure_module.ClosureError) as caught:
                closure_module.read(board, given)
            self.assertIn(word, str(caught.exception), given)
        read = closure_module.read(board, {"closed": [{"layer": None, "polygon": [[16, 13], [19, 13], [19, 17], [16, 17]]}],
                                           "exits": [dict(EXIT)]})
        self.assertEqual((read["keep_in"], read["closed"][0][0], read["exits"]),
                         (None, None, [{"net": "A", "at": (16.0, 15.0), "layer": "F.Cu", "width": 0.2, "current_a": None}]))
        rated = closure_module.read(board, {"exits": [dict(EXIT, current_a=0.5)]})          # D-076: the pin's rating, in A
        self.assertEqual(rated["exits"][0]["current_a"], 0.5)
        self.assertAlmostEqual(read["closed"][0][1].area, 12.0)

    def test_without_a_closure_no_switch_is_asked_and_with_the_switch_off_a_closure_is_refused(self):
        with kept_less(SWITCH, CONFINED):                                   # neither of the closure's switches
            self.assertIsNone(closure_module.asked({}, None))
            self.assertIsNone(closure_module.asked(None, None))
            with self.assertRaises(closure_module.SwitchOff):
                closure_module.asked({"closure": {"closed": []}}, None)
            with self.assertRaises(closure_module.SwitchOff):
                closure_module.asked({}, {"closed": []})
        with kept_less(SWITCH, tried=CONFINED):                             # the closure's OWN switch off, the other on
            self.assertTrue(improve.on(CONFINED))
            self.assertFalse(improve.on(SWITCH))
            with self.assertRaises(closure_module.SwitchOff) as refused:
                closure_module.asked({}, {"closed": []})
            self.assertIn(f"the switch {SWITCH} is off", str(refused.exception))
        given = {"closed": []}
        self.assertIs(closure_module.asked({"closure": {"exits": []}}, given), given)      # the argument wins over the option
        self.assertEqual(closure_module.asked({"closure": {"exits": []}}, None), {"exits": []})

    def test_lay_takes_the_closure(self):
        self.assertIn("closure", inspect.signature(run_module.lay).parameters)
        self.assertIsNone(inspect.signature(run_module.lay).parameters["closure"].default)


class TheRouterUnderAClosure(unittest.TestCase):
    def test_the_areas_copper_is_met_on_its_exit_and_nothing_enters_the_polygon(self):
        board, router, own = between()
        self.assertEqual(len(router.groups("A")), 2)
        inside = next(group for group in router.groups("A") if any(item is own for item in group["items"]))
        cells = router.cells(inside)                                 # the piece of the area has ONE place to be met: its exit
        self.assertEqual(sorted(set(cells.values())), [(16.0, 15.0)])
        result = router.route_net("A")
        self.assertEqual(result["open"], 0, result)
        self.assertEqual(len(router.groups("A")), 1)
        fresh = [item for item in board.tracks if item is not own]
        self.assertTrue(fresh)
        self.assertIn((16.0, 15.0), [tuple(point) for item in fresh for point in (item.start, item.end)])
        landing = Point(16.0, 15.0)
        for item in fresh:
            line = LineString([item.start, item.end])
            self.assertLessEqual(line.intersection(PROVEN).length, 1e-6, (item.start, item.end))         # never INTO it
            away = line.difference(landing.buffer(0.1 + 0.05 + 0.15 + 0.05))      # half a width, the margin, the end room, a cell
            if not away.is_empty:
                self.assertGreaterEqual(away.distance(PROVEN), item.width / 2.0 - 1e-6, (item.start, item.end))
        self.assertEqual([item for item in board.vias], [])
        self.assertIn(own, board.tracks)                             # the area's copper is where it was ...
        self.assertNotIn(own.uuid, {item.uuid for item in router.laid})          # ... and in no `laid`
        self.assertEqual(router.locked, {own.uuid: "Track"})
        word = closure_module.said(router, board)
        self.assertEqual([(row["net"], row["ok"], row["said"]) for row in word["exits"]], [("A", True, "")])
        self.assertEqual((word["inside"], word["blamed"], word["locked"]), ([], [], 1))
        self.assertEqual((word["through"], word["exits"][0]["current_a"], word["exits"][0]["leaf"]), ([], None, True))
        self.assertIn("not asked", word["second_router"])

    def test_an_area_is_entered_at_its_pin_only(self):
        """D-076: an exit is a pin, as on an IC. A stray piece of the area's copper that lies ON its edge is no end
        (pw_foc_drive, 2026-12-08: 0.1 mm of 0.2 mm track beside a 0.29 mm exit - the board's track ended on its far
        end and the judge read the net's 1 A on the thin piece)."""
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "pin")
        own = board.add_track("A", "F.Cu", (18.0, 15.0), (16.0, 15.0), 0.2)
        stray = board.add_track("A", "F.Cu", (16.0, 15.0), (16.0, 15.6), 0.2)           # along the edge, beside the exit
        given = {"closed": [{"layer": "F.Cu", "polygon": PROVEN}], "exits": [EXIT]}
        router = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
        closure_module.lay_over(router, closure_module.read(board, closure_module.asked(None, given)))
        self.assertEqual(closure_module.lock(router, [own, stray]), [])
        inside = next(group for group in router.groups("A") if any(item is own for item in group["items"]))
        self.assertTrue(any(item is stray for item in inside["items"]))
        self.assertEqual(sorted(set(router.cells(inside).values())), [(16.0, 15.0)])     # the pin - not the stray piece's cells
        unlocked = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)         # the same board, the
        closure_module.lay_over(unlocked, closure_module.read(board, closure_module.asked(None, given)))   # copper not locked:
        loose = next(group for group in unlocked.groups("A") if any(item is own for item in group["items"]))
        self.assertGreater(len(set(unlocked.cells(loose).values())), 1)                  # the edge's cells would be ends
        result = router.route_net("A")
        self.assertEqual(result["open"], 0, result)
        fresh = [item for item in board.tracks if item is not own and item is not stray]
        ends = [tuple(point) for item in fresh for point in (item.start, item.end)]
        self.assertIn((16.0, 15.0), ends)
        self.assertNotIn((16.0, 15.6), ends)

    def test_the_joint_at_an_exit_is_one_way_the_piece_that_ends_on_it_is_a_bridge_of_the_judges_graph(self):
        """V-002 (CHECKER-2, 2026-12-08): on pw_foc_drive the board's track began 0.02 mm beside the far end of 0.1 mm of
        thin copper that lay at an exit - three pieces lay on each other and the judge's graph read a MESH at the net's
        1 A. The job's track ends ON the exit's point: in the judge's own graph (pcbx.checker.checks_current) the piece
        that ends there is a BRIDGE, read at the area's own load, and no piece of the net is read as a mesh."""
        from pcbx.checker import checks_current
        from pcbx.checker.context import Context
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "bridge")
        own = board.add_track("A", "F.Cu", (18.0, 15.0), (16.0, 15.0), 0.29)             # the area's piece, as wide as its pin
        stray = board.add_track("A", "F.Cu", (16.0, 15.0), (16.0, 15.1), 0.2)             # 0.1 mm of thin copper ON the edge
        given = {"closed": [{"layer": "F.Cu", "polygon": PROVEN}], "exits": [dict(EXIT, width_mm=0.29, current_a=0.01)]}
        router = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
        closure_module.lay_over(router, closure_module.read(board, closure_module.asked(None, given)))
        self.assertEqual(closure_module.lock(router, [own, stray]), [])
        self.assertEqual(router.route_net("A")["open"], 0)
        currents = {"nets": {"A": {"amps": 1.0, "pads": {"P2.1": 0.01}}}}
        graph = checks_current.copper_graph(Context(None, board=board, currents=currents), "A")
        pieces = [number for number, edge in enumerate(graph.edges) if edge["track"] is not None]
        on_the_pin = [number for number in pieces if graph.edges[number]["uuid"] not in router.locked
                      and any(Point(point).distance(Point(16.0, 15.0)) < 1e-6 for point in graph.edges[number]["track"][1:3])]
        self.assertTrue(on_the_pin, [graph.edges[number]["track"] for number in pieces])
        for number in on_the_pin:
            self.assertIn(number, graph.bridges())
            self.assertEqual(graph.edge_current(number), (0.01, "bridge"))               # the area's own load, not the net's 1 A
        self.assertEqual({graph.edge_current(number)[1] for number in pieces}, {"bridge"})       # ONE way: no mesh anywhere
        self.assertEqual(closure_module.said(router, board)["through"], [])
        # THE JOINT AS IT WAS LAID BEFORE, by hand: the board's track begins 0.02 mm beside the far end of the thin piece,
        # inside the half width of the area's piece - the same judge reads the thin piece as a mesh, at the net's 1 A
        before = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "mesh")
        before.add_track("A", "F.Cu", (18.0, 15.0), (16.0, 15.0), 0.29)
        before.add_track("A", "F.Cu", (16.0, 15.0), (16.0, 15.1), 0.2)
        before.add_track("A", "F.Cu", (15.98, 15.1), (12.0, 15.0), 0.2)
        old = checks_current.copper_graph(Context(None, board=before, currents=currents), "A")
        self.assertIn((1.0, "mesh"), [old.edge_current(number) for number, edge in enumerate(old.edges) if edge["track"] is not None])

    def test_an_area_is_a_leaf_once_the_boards_copper_hangs_on_it(self):
        """D-076: no current of another part passes through an area's locked copper - a piece with two pins offers them
        only while nothing of the board is joined to it; the net's next connection ends on the board's own copper."""
        second = {"net": "A", "at": [16.0, 16.0], "layer": "F.Cu", "width_mm": 0.2}
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A"), ("P3", 12, 17, "A")], "leaf")
        own = [board.add_track("A", "F.Cu", (18.0, 15.0), (16.0, 15.0), 0.2),
               board.add_track("A", "F.Cu", (18.0, 15.0), (18.0, 16.0), 0.2),
               board.add_track("A", "F.Cu", (18.0, 16.0), (16.0, 16.0), 0.2)]
        given = {"closed": [{"layer": "F.Cu", "polygon": PROVEN}], "exits": [EXIT, second]}
        router = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
        closure_module.lay_over(router, closure_module.read(board, closure_module.asked(None, given)))
        self.assertEqual(closure_module.lock(router, own), [])
        inside = next(group for group in router.groups("A") if any(item is own[0] for item in group["items"]))
        self.assertEqual(sorted(set(router.cells(inside).values())), [(16.0, 15.0), (16.0, 16.0)])    # both pins: nothing joined yet
        result = router.route_net("A")
        self.assertEqual(result["open"], 0, result)
        self.assertEqual(len(router.groups("A")), 1)
        fresh = [item for item in board.tracks if item.uuid not in router.locked]
        pins = {tuple(point) for item in fresh for point in (item.start, item.end)} & {(16.0, 15.0), (16.0, 16.0)}
        self.assertEqual(len(pins), 1, pins)                                             # ONE pin took the board's copper
        self.assertEqual(closure_module.said(router, board)["through"], [])              # ... measured on the board

    def test_a_piece_the_boards_copper_meets_twice_is_measured(self):
        """D-076: `closure.through` is measured on the board, not assumed - copper of the board on BOTH pins of one piece
        of locked copper is a way through the area (laid by hand here: the router does not lay it)."""
        second = {"net": "A", "at": [16.0, 16.0], "layer": "F.Cu", "width_mm": 0.2, "current_a": 0.5}
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A"), ("P3", 12, 17, "A")], "through")
        own = [board.add_track("A", "F.Cu", (18.0, 15.0), (16.0, 15.0), 0.2),
               board.add_track("A", "F.Cu", (18.0, 15.0), (18.0, 16.0), 0.2),
               board.add_track("A", "F.Cu", (18.0, 16.0), (16.0, 16.0), 0.2)]
        given = {"closed": [{"layer": "F.Cu", "polygon": PROVEN}], "exits": [EXIT, second]}
        router = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
        closure_module.lay_over(router, closure_module.read(board, closure_module.asked(None, given)))
        self.assertEqual(closure_module.lock(router, own), [])
        board.add_track("A", "F.Cu", (12.0, 15.0), (16.0, 15.0), 0.2)                    # the board's copper on the first pin:
        one = closure_module.said(router, board)
        self.assertEqual(one["through"], [])                                             # a leaf
        self.assertEqual([(row["at"], row["current_a"], row["leaf"]) for row in one["exits"]],
                         [([16.0, 15.0], None, True), ([16.0, 16.0], 0.5, True)])
        board.add_track("A", "F.Cu", (15.0, 15.0), (15.0, 14.0), 0.2)                    # a branch of that copper: one place still
        self.assertEqual(closure_module.said(router, board)["through"], [])
        board.add_track("A", "F.Cu", (12.0, 17.0), (16.0, 16.0), 0.2)                    # ... and on the second pin: a way through
        two = closure_module.said(router, board)["through"]
        self.assertEqual([(row["net"], row["places"]) for row in two], [("A", 2)])
        for pin in ((16.0, 15.0), (16.0, 16.0)):
            self.assertLess(min(Point(spot).distance(Point(pin)) for spot in two[0]["at"]), 0.15, two)

    def test_a_pin_off_the_grid_is_an_end_also_after_the_forced_cells_were_cleared(self):
        """pw_foc_drive, 2026-12-08: five exits at x = 135.14 on an edge - the nearest cell lies 0.01 mm IN the polygon,
        so it is an end only as a forced cell; the power stage clears that set (pcbx.route.power, and a rip-up) and
        the five nets found `no path`. The exit's cell is forced at every asking, as v1 forces a pad's centre."""
        proven = box(15.99, 13.0, 19.0, 17.0)
        pin = {"net": "A", "at": [15.99, 15.0], "layer": "F.Cu", "width_mm": 0.2}
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "offgrid")
        own = board.add_track("A", "F.Cu", (18.0, 15.0), (15.99, 15.0), 0.2)
        given = {"closed": [{"layer": "F.Cu", "polygon": proven}], "exits": [pin]}
        router = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
        closure_module.lay_over(router, closure_module.read(board, closure_module.asked(None, given)))
        self.assertEqual(closure_module.lock(router, [own]), [])
        key = router.area.exit_cell(router.area.exits["A"][0])
        self.assertFalse(router.area.end_ok(key[0])[key[1], key[2]])          # the centre of the pin's cell lies IN the polygon
        router.forced.clear()                                                  # as the power stage and a rip-up do
        result = router.route_net("A")
        self.assertEqual(result["open"], 0, result)
        fresh = [item for item in board.tracks if item is not own]
        self.assertIn((15.99, 15.0), [tuple(point) for item in fresh for point in (item.start, item.end)])

    def test_the_exact_check_names_what_would_enter_a_closed_polygon_whoever_asks(self):
        board, router, own = between()
        kinds = lambda pieces: [problem["type"] for problem in router._problems(pieces)]
        self.assertEqual(kinds([via((17.5, 14.0))]), ["area_closed"])                 # a via IN it
        self.assertEqual(kinds([via((15.8, 16.5))]), ["area_closed"])                 # ... and one whose land reaches into it
        self.assertEqual(kinds([track((14.0, 14.0), (17.5, 14.0))]), ["area_closed"])     # a track into it on its layer
        self.assertEqual(kinds([track((14.0, 16.0), (15.95, 16.0))]), ["area_closed"])    # ... beside it, nearer than half its width
        self.assertEqual(kinds([track((14.0, 12.0), (17.5, 12.0))]), [])              # past it
        self.assertEqual(kinds([track((14.0, 14.0), (17.5, 14.0), layer="B.Cu")]), [])    # the other layer is free under it
        self.assertEqual(kinds([via((13.0, 12.0))]), [])
        self.assertEqual([problem["type"] for problem in router.edge_problems([track((14.0, 14.0), (17.5, 14.0))])], ["area_closed"])
        every = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
        closure_module.lay_over(every, closure_module.read(board, {"closed": [{"layer": None, "polygon": PROVEN}]}))
        self.assertEqual([problem["type"] for problem in every._problems([track((14.0, 14.0), (17.5, 14.0), layer="B.Cu")])],
                         ["area_closed"])                                # closed on every layer
        plain = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
        self.assertEqual(plain._problems([via((17.5, 14.0))]), [])      # without a closure laid over it: v1's Router
        self.assertEqual(plain.edge_problems([via((17.5, 14.0))]), [])

    def test_a_run_may_leave_an_exit_along_the_edge_but_not_into_the_polygon(self):
        """An exit that is not on the grid: the run leaves it ALONG the edge for its first step (pw_foc_drive: the exit
        of Net-(U4-A) at 116.4815 / 40.922). ON the edge is not IN the polygon - within the exit's reach only."""
        off_grid = {"net": "A", "at": [16.0, 14.978], "layer": "F.Cu", "width_mm": 0.2}
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "along")
        own = board.add_track("A", "F.Cu", (18.0, 15.0), (16.0, 14.978), 0.2)
        router = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
        closure_module.lay_over(router, closure_module.read(board, {"closed": [{"layer": "F.Cu", "polygon": PROVEN}],
                                                                    "exits": [off_grid]}))
        closure_module.lock(router, [own])
        kinds = lambda pieces: [problem["type"] for problem in router._problems(pieces)]
        self.assertEqual(kinds([track((16.0, 14.978), (16.0, 14.8))]), [])                # along the edge, near the exit
        self.assertEqual(kinds([track((16.0, 14.978), (16.0, 14.0))]), ["area_closed"])   # ... not all along it
        self.assertEqual(kinds([track((16.0, 14.978), (16.2, 14.978))]), ["area_closed"])     # ... and never into it
        self.assertEqual(router.route_net("A")["open"], 0)
        self.assertEqual(closure_module.said(router, board)["inside"], [])

    def test_the_way_out_of_an_exit_is_kept_for_its_net(self):
        """No via of another net may stand right in front of an exit before the exit's net has its turn (pw_foc_drive:
        a ground via 0.6 mm in front of the exit of Net-(U8-LO) left that connection open)."""
        board, router, own = between()
        exit_ = router.area.exits["A"][0]
        way = closure_module._way_out(router, router.area, exit_, 0.2)
        self.assertEqual([tuple(round(value, 6) for value in point) for point in way.coords], [(16.0, 15.0), (15.4, 15.0)])
        plain = V1Router(board, Rules(board, None, None), {"nets": {}}, None)
        spot = router.grid.cell(15.5, 15.45)                         # clear of the area's own track by 0.27 mm
        far = router.grid.cell(13.0, 13.0)
        for net in ("B", "C"):
            here = router.fields.via_ok(net, 0.6, 0.3, 0.2)
            there = plain.fields.via_ok(net, 0.6, 0.3, 0.2)
            self.assertTrue(there[spot[1], spot[0]])                 # v1 alone lets a via of another net stand there
            self.assertFalse(here[spot[1], spot[0]])                 # ... under the closure the way out is the exit's net's
            self.assertTrue(here[far[1], far[0]])
        own_net = router.fields.via_ok("A", 0.6, 0.3, 0.2)
        self.assertTrue(own_net[spot[1], spot[0]])                  # its own net is not kept off it
        lonely = closure_module.confined._Exit("A", (13.0, 13.0), "F.Cu", 0.2)       # on no closed polygon: no way out to keep
        self.assertIsNone(closure_module._way_out(router, router.area, lonely, 0.2))

    def test_a_pad_in_a_closed_polygon_without_an_exit_stays_open_and_nothing_is_laid_into_it(self):
        """pw_foc_drive, 2026-12-08: R9.1 - a pad of a part that is not the area's - stands in J4_conn's polygon; its
        connection said `no path` after six searches. Such a pad is HELD BACK and says why (`closure.unserved`)."""
        board, router, own = between(more=[("P3", 12, 18, "C"), ("P4", 17.5, 16.5, "C")])
        said = router.held["C"]["P4.1"]                                 # no search starts from it or arrives at it
        self.assertIn("pad P4.1 stands in a closed polygon (F.Cu) and no exit of its net serves it", said)
        self.assertNotIn("A", router.held)                              # the area's own pad has its copper and its exit
        word = closure_module.said(router, board)
        self.assertEqual(word["unserved"], [{"net": "C", "pad": "P4.1", "at": [17.5, 16.5], "said": said}])
        self.assertEqual(closure_module.hold_unserved(router), word["unserved"])        # asked again: found again, not lost
        result = router.route_net("C")
        self.assertEqual((result["open"], [item for item in board.tracks if item.net == "C"]), (0, []), result)   # nothing asked, nothing laid
        self.assertEqual(router.route_net("A")["open"], 0)              # ... and the net with its exit is still joined

    def test_only_a_pad_in_a_closed_polygon_is_held(self):
        both = [{"layer": "F.Cu", "polygon": PROVEN}, {"layer": "B.Cu", "polygon": PROVEN}]
        board, router, own = between(more=[("P3", 12, 18, "C"), ("P4", 17.5, 16.5, "C")], closed=both, name="both")
        self.assertIn("(F.Cu)", router.held["C"]["P4.1"])               # the layers of the PAD that are closed (an SMD pad)
        board, router, own = between(more=[("P3", 12, 18, "C"), ("P4", 12.0, 12.0, "C")], name="outside")
        self.assertEqual(router.held, {})                               # a pad outside every polygon is an end as always
        board, router, own = between(more=[("P3", 12, 18, "C"), ("P4", 17.5, 16.5, "C")],
                                     closed=[{"layer": "B.Cu", "polygon": PROVEN}], name="other_layer")
        self.assertEqual(router.held, {})                               # ... and so is one whose own layer the polygon leaves open

    def test_an_exit_no_copper_ends_on_is_said(self):
        lonely = {"net": "A", "at": [17.0, 13.0], "layer": "F.Cu", "width_mm": 0.2}
        board, router, own = between(exits=(EXIT, lonely))
        router.route_net("A")
        rows = {tuple(row["at"]): row for row in closure_module.said(router, board)["exits"]}
        self.assertTrue(rows[(16.0, 15.0)]["ok"])
        self.assertFalse(rows[(17.0, 13.0)]["ok"])
        self.assertIn("no copper of the area ends on this exit", rows[(17.0, 13.0)]["said"])

    def test_an_exit_whose_piece_reaches_nothing_outside_says_so(self):
        board, router, own = between()
        word = closure_module.said(router, board)                     # nothing routed yet: the area's piece ends on its exit
        self.assertEqual([row["ok"] for row in word["exits"]], [False])
        self.assertIn("not joined to the rest of its net outside", word["exits"][0]["said"])
        alone = tiny_board([("P2", 18, 15, "A"), ("P5", 17, 16, "A")], "alone")       # a net with nothing outside the area
        own = alone.add_track("A", "F.Cu", (18.0, 15.0), (16.0, 15.0), 0.2)
        router = closure_module.Router(alone, Rules(alone, None, None), {"nets": {}}, None)
        closure_module.lay_over(router, closure_module.read(alone, {"closed": [{"layer": "F.Cu", "polygon": PROVEN}],
                                                                    "exits": [dict(EXIT)]}))
        row = closure_module.said(router, alone)["exits"][0]
        self.assertEqual((row["ok"], row["said"]), (True, "the net has nothing outside this area"))

    def test_copper_of_the_run_in_a_closed_polygon_is_measured(self):
        board, router, own = between()
        stray = board.add_track("A", "F.Cu", (17.0, 14.0), (18.0, 14.0), 0.2)       # as if a pass had laid it there
        hole = board.add_via("A", (17.0, 16.0), 0.6, 0.3, None)
        beside = board.add_track("A", "B.Cu", (17.0, 14.0), (18.0, 14.0), 0.2)      # the other layer: not closed
        router.laid.extend([stray, hole, beside])
        found = closure_module.said(router, board)["inside"]
        self.assertEqual(sorted((row["kind"], row["uuid"]) for row in found), sorted([("track", stray.uuid), ("via", hole.uuid)]))


class APadOverTheEdge(unittest.TestCase):
    """B-323: a guest pad whose copper reaches over the edge of a closed polygon. ONE FUNCTION says whether a track can
    END on it from outside - `closure.served_from_outside` -, the board job holds a pad for which it says no
    (`closure.unserved`), and the area's proof asks the same function for `proof.shut_in`."""

    def pad_at(self, x: float, name: str):
        board = tiny_board([("P4", x, 16.5, "C")], name)
        return board.fp("P4").pad("1")

    def test_the_depth_of_the_copper_outside_decides(self):
        served = closure_module.served_from_outside
        closed = [("F.Cu", PROVEN)]                                         # its left edge at x = 16; a pad is 0.6 mm wide
        self.assertTrue(served(self.pad_at(12.0, "far"), closed, 0.1))      # outside every polygon
        self.assertFalse(served(self.pad_at(17.5, "in"), closed, 0.1))      # wholly inside
        over = self.pad_at(16.05, "over")                                   # 0.25 mm of it outside
        self.assertTrue(served(over, closed, 0.1))                          # a 0.2 mm track ends there: 0.1 + 0.1 deep
        self.assertFalse(served(over, closed, 0.25))                        # a 0.5 mm track does not
        sliver = self.pad_at(16.15, "sliver")                               # 0.15 mm outside: the end would touch the ground
        self.assertFalse(served(sliver, closed, 0.1))
        self.assertTrue(served(sliver, closed, 0.1, margin_mm=0.0))         # (the margin is the caller's: two cells of its grid)
        self.assertEqual(closure_module.MARGIN_MM, 0.1)
        self.assertTrue(served(sliver, [("B.Cu", PROVEN)], 0.1))            # the polygon leaves the pad's own layer open
        self.assertFalse(served(sliver, [(None, PROVEN)], 0.1))             # a polygon of every layer closes it too
        self.assertFalse(served(over, closed, 0.1, layers=["B.Cu"]))        # no copper of the pad on the layers asked

    def test_a_pad_with_only_a_sliver_outside_is_held_and_says_why(self):
        board, router, own = between(more=[("P3", 12, 18, "C"), ("P4", 16.15, 16.5, "C")], name="sliver")
        said = router.held["C"]["P4.1"]
        self.assertIn("pad P4.1 stands in a closed polygon (F.Cu) and no exit of its net serves it", said)
        self.assertIn("no place for the end of a track 0.2 mm wide", said)
        self.assertEqual([row["pad"] for row in closure_module.said(router, board)["unserved"]], ["P4.1"])
        result = router.route_net("C")
        self.assertEqual((result["open"], [item for item in board.tracks if item.net == "C"]), (0, []), result)

    def test_a_pad_that_reaches_over_the_edge_is_met_from_outside(self):
        board, router, own = between(more=[("P3", 12, 18, "C"), ("P4", 16.0, 16.5, "C")], name="over")     # half of it outside
        self.assertNotIn("C", router.held)
        self.assertEqual(closure_module.said(router, board)["unserved"], [])
        result = router.route_net("C")
        self.assertEqual(result["open"], 0, result)
        laid = [item for item in board.tracks if item.net == "C"]
        self.assertTrue(laid)
        self.assertEqual(closure_module.said(router, board)["inside"], [])  # nothing of it lies in the polygon


class TheCopperOfTheAreasIsLocked(unittest.TestCase):
    def run_of(self, logged):
        return SimpleNamespace(log=logged.append, deviation=lambda *a, **k: None, options={},
                               project=SimpleNamespace(pcb_path=None))

    def test_it_is_declared_to_the_judge_and_ways_out_stay_laid(self):
        board, router, own = between()
        router.route_net("A")
        declared = run_module._new_items(router, board)
        self.assertIn(own.uuid, declared["tracks"])
        self.assertEqual(sorted(declared["tracks"]), sorted(item.uuid for item in board.tracks))
        self.assertEqual(run_module._locked(router), {own.uuid: "Track"})
        self.assertEqual(run_module._locked(V1Router(board, Rules(board, None, None), {"nets": {}}, None)), {})
        self.assertEqual(run_module._locked(SimpleNamespace()), {})
        # a way out (B-309) among the copper that was brought is not locked: it goes on as `laid`
        other, router2, own2 = between(name="ways")
        stub = other.add_track("A", "F.Cu", (12.0, 15.0), (12.0, 16.0), 0.2)
        self.assertEqual(closure_module.lock(router2, [stub], ways_out=[stub.uuid]), [stub.uuid])      # (by uuid: the stage's `laid`)
        self.assertNotIn(stub.uuid, router2.locked)

    def test_a_router_built_as_v1s_becomes_the_closures_when_the_closure_is_laid_over_it(self):
        """pcbx.route.run builds its router with v1's own line (other tasks change that line) and lays the closure over
        it: from then on it is pcbx.route.closure.Router - the class has no state of its own."""
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "becomes")
        router = V1Router(board, Rules(board, None, None), {"nets": {}}, None)
        self.assertNotIsInstance(router, closure_module.Router)
        given = {"closed": [{"layer": "F.Cu", "polygon": PROVEN}], "exits": []}
        closure_module.lay_over(router, closure_module.read(board, closure_module.asked(None, given)))
        self.assertIsInstance(router, closure_module.Router)
        self.assertEqual(router.locked, {})
        self.assertTrue(router.edge_problems([via((18.0, 15.0))]))                      # a via in the closed polygon: refused

    def test_a_refusal_that_names_it_leaves_it_and_says_so(self):
        board, router, own = between()
        router.route_net("A")
        mine = [item.uuid for item in router.laid]
        self.assertTrue(mine)
        logged = []
        verdict = {"ok": False, "breaks": [{"rule": "HR-SI-02", "detail": "a fast net has no reference under it", "uuids": [own.uuid]}]}
        taken = run_module._take_off(self.run_of(logged), router, board, None, None, None, {}, verdict, {}, False,
                                     fall_back=True, state={})
        self.assertEqual(taken["items"], 0, logged)                    # read as a refusal that names no copper of the stage
        self.assertIn(own, board.tracks)
        self.assertEqual({item.uuid for item in board.tracks}, set(mine) | {own.uuid})
        self.assertEqual([(row["uuid"], row["kind"], row["rule"]) for row in router.closure["blamed"]],
                         [(own.uuid, "track", "HR-SI-02")])
        # without a board to fall back to everything THE STAGE laid goes - the area's copper stays
        taken = run_module._take_off(self.run_of(logged), router, board, None, None, None, {}, verdict, {}, False,
                                     fall_back=False, state={})
        self.assertEqual(taken["items"], len(mine))
        self.assertEqual([item.uuid for item in board.tracks], [own.uuid])
        self.assertEqual(len(router.closure["blamed"]), 1)             # the same finding is said once
        self.assertEqual(closure_module.said(router, board)["blamed"][0]["uuid"], own.uuid)

    def test_the_closure_goes_on_with_every_router_of_the_stage(self):
        board, router, own = between()
        logged = []
        later = run_module._router_on(self.run_of(logged), board, router, SimpleNamespace(pro=None, dru=None), {"nets": {}}, False)
        self.assertIs(type(later), closure_module.Router)
        self.assertIs(later.closure, router.closure)
        self.assertIsNot(later.area, router.area)
        self.assertEqual(later.locked, {own.uuid: "Track"})
        self.assertEqual([problem["type"] for problem in later._problems([via((17.5, 14.0))])], ["area_closed"])
        self.assertEqual(later.route_net("A")["open"], 0)
        plain = V1Router(board, Rules(board, None, None), {"nets": {}}, None)
        self.assertIs(type(run_module._router_on(self.run_of(logged), board, plain, SimpleNamespace(pro=None, dru=None),
                                                 {"nets": {}}, False)), V1Router)


class AnExitNobodyMet(unittest.TestCase):
    """B-326 (D-099): the stub of an exit that no copper of the board ends on is no copper of the result."""

    def area(self, lay, exits, closed=None, name="unmet"):
        """`between` with copper of the area's own: `lay(board)` -> the items, all locked."""
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], name)
        copper = lay(board)
        given = {"closed": closed if closed is not None else [{"layer": "F.Cu", "polygon": PROVEN}], "exits": list(exits)}
        router = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
        closure_module.lay_over(router, closure_module.read(board, closure_module.asked(None, given)))
        self.assertEqual(closure_module.lock(router, copper), [])
        return board, router, copper

    def written(self, board, name: str) -> Path:
        folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        return Path(board.save(folder / "tiny.kicad_pcb"))

    def less(self, board, stubs) -> Board:
        """The board the judge is shown, without KiCad: written, read back, the stubs off."""
        side = Board.load(self.written(board, "less"))
        for item in [item for item in list(side.tracks) + list(side.vias) if item.uuid in set(stubs)]:
            side.remove(item)
        return side

    def stage(self, logged):
        """What `_less_the_unmet` asks of a run and of a project, KiCad's fill stood in for by a copy of the file."""
        folder = TMP / f"stage_{uuid.uuid4().hex[:6]}"

        def scratch(name: str) -> Path:
            (folder / name).mkdir(parents=True, exist_ok=True)
            return folder / name
        return (SimpleNamespace(log=logged.append, scratch=scratch), SimpleNamespace(dir=folder, name="tiny"),
                mock.patch.object(run_module.kicad, "refill_zones", side_effect=lambda source, target: shutil.copyfile(source, target)),
                mock.patch.object(run_module.kicad, "copy_project_context"))

    def test_the_stub_is_named_the_board_keeps_it_and_the_result_says_what_is_not_on_it(self):
        board, router, own = between()                                      # nothing is routed: nobody met the exit
        self.assertEqual(closure_module.unmet_stubs(router, board), [own.uuid])
        self.assertIn(own, board.tracks)                                    # the stage's own board keeps it
        self.assertEqual(router.closure["stubs"], {own.uuid: [0]})
        word = closure_module.said(router, board)                           # while it is on the board nothing is said taken off
        self.assertEqual((word["exits"][0]["taken_off"], word["taken_off"], word["locked"]), ([], 0, 1))
        word = closure_module.said(router, self.less(board, [own.uuid]))    # the board the judge was shown
        row = word["exits"][0]
        self.assertEqual((row["ok"], row["taken_off"], word["taken_off"], word["locked"]), (False, [own.uuid], 1, 1))
        self.assertIn("not met", row["said"])
        self.assertIn("1 piece(s)", row["said"])

    def test_an_exit_that_is_met_keeps_its_stub(self):
        board, router, own = between()
        self.assertEqual(router.route_net("A")["open"], 0)
        self.assertEqual(closure_module.unmet_stubs(router, board), [])
        self.assertEqual(router.closure["stubs"], {})
        row = closure_module.said(router, board)["exits"][0]
        self.assertEqual((row["ok"], row["taken_off"]), (True, []))
        # ... also one that was named at an early judgement and met afterwards
        board, router, own = between(name="later")
        self.assertEqual(closure_module.unmet_stubs(router, board), [own.uuid])
        self.assertEqual(router.route_net("A")["open"], 0)
        self.assertEqual(closure_module.unmet_stubs(router, board), [])
        word = closure_module.said(router, board)
        self.assertEqual((word["exits"][0]["ok"], word["exits"][0]["taken_off"], word["taken_off"]), (True, [], 0))

    def test_the_stub_goes_whole_and_no_via_stays_on_one_layer(self):
        def lay(board):
            return [board.add_track("A", "F.Cu", (18.0, 15.0), (17.0, 15.0), 0.2),      # P2 - the via
                    board.add_via("A", (17.0, 15.0), 0.6, 0.3, None),
                    board.add_track("A", "B.Cu", (17.0, 15.0), (16.0, 15.0), 0.2)]      # the via - the exit, on the back
        back = {"net": "A", "at": [16.0, 15.0], "layer": "B.Cu", "width_mm": 0.2}
        board, router, (front, hole, behind) = self.area(lay, [back], closed=[{"layer": None, "polygon": PROVEN}])
        self.assertEqual(closure_module.unmet_stubs(router, board), [behind.uuid, hole.uuid, front.uuid])
        self.assertEqual(router.closure["stubs"], {behind.uuid: [0], hole.uuid: [0], front.uuid: [0]})
        shown = self.less(board, [behind.uuid, hole.uuid, front.uuid])
        self.assertEqual((list(shown.tracks), list(shown.vias)), ([], []))
        word = closure_module.said(router, shown)
        self.assertEqual((word["exits"][0]["taken_off"], word["taken_off"]), ([behind.uuid, hole.uuid, front.uuid], 3))

    def test_of_a_trunk_with_two_exits_only_the_branch_nobody_met_goes(self):
        def lay(board):
            return [board.add_track("A", "F.Cu", (18.0, 15.0), (17.0, 15.0), 0.2),      # P2 - the junction
                    board.add_track("A", "F.Cu", (17.0, 15.0), (16.0, 15.0), 0.2),      # the junction - the exit on the left edge
                    board.add_track("A", "F.Cu", (17.0, 15.0), (17.0, 13.0), 0.2)]      # the junction - the exit on the lower edge
        lower = {"net": "A", "at": [17.0, 13.0], "layer": "F.Cu", "width_mm": 0.2}
        board, router, (trunk, left, down) = self.area(lay, [EXIT, lower])
        # nobody met either: both branches go, and the trunk they hung on after them - it is of the stub of both exits
        self.assertEqual(closure_module.unmet_stubs(router, board), [left.uuid, down.uuid, trunk.uuid])
        self.assertEqual(router.closure["stubs"], {left.uuid: [0], down.uuid: [1], trunk.uuid: [0, 1]})
        self.assertEqual(router.route_net("A")["open"], 0)                  # of two pins on one piece the board takes one
        run_ends = {(round(end[0], 4), round(end[1], 4)) for item in router.laid if type(item).__name__ == "Track"
                    for end in (item.start, item.end)}
        took_left = (16.0, 15.0) in run_ends
        self.assertNotEqual(took_left, (17.0, 13.0) in run_ends)
        other = down if took_left else left
        self.assertEqual(closure_module.unmet_stubs(router, board), [other.uuid])       # the trunk is held by the branch that is met
        rows = {tuple(row["at"]): row for row in closure_module.said(router, self.less(board, [other.uuid]))["exits"]}
        met, unmet = (rows[(16.0, 15.0)], rows[(17.0, 13.0)]) if took_left else (rows[(17.0, 13.0)], rows[(16.0, 15.0)])
        self.assertEqual((met["ok"], met["taken_off"]), (True, []))
        self.assertEqual((unmet["ok"], unmet["taken_off"]), (False, [other.uuid]))
        self.assertIn("not met", unmet["said"])

    def test_a_dangling_end_of_the_run_is_the_judges_to_count(self):
        board, router, own = between()
        aside = board.add_track("A", "F.Cu", (14.0, 12.0), (13.0, 12.0), 0.2)       # copper of the run, in the air at both ends
        router.laid.append(aside)
        self.assertEqual(closure_module.unmet_stubs(router, board), [own.uuid])    # only copper of an area is a stub
        shown = self.less(board, [own.uuid])
        self.assertEqual([row["track"].uuid for row in ends_module.uncounted(shown)], [aside.uuid])     # KiCad still names it
        # ... and a piece of the run that ends ON the exit holds the stub, whatever its own other end does
        stray = board.add_track("A", "F.Cu", (16.0, 15.0), (14.0, 15.0), 0.2)       # from the exit into the air
        router.laid.append(stray)
        self.assertEqual(closure_module.unmet_stubs(router, board), [])
        self.assertEqual(sorted(row["track"].uuid for row in ends_module.uncounted(board)), sorted([aside.uuid, stray.uuid]))

    def test_locked_copper_that_hangs_elsewhere_is_no_stub(self):
        def lay(board):
            return [board.add_track("A", "F.Cu", (18.0, 15.0), (16.0, 15.0), 0.2),      # P2 - the exit
                    board.add_track("A", "F.Cu", (18.0, 15.0), (18.0, 16.5), 0.2)]      # P2 - the air, inside the area: no exit
        board, router, (own, spur) = self.area(lay, [EXIT])
        self.assertEqual(sorted(ends_module.loose_ends(board, router.locked)), sorted([own.uuid, spur.uuid]))
        self.assertEqual(closure_module.unmet_stubs(router, board), [own.uuid])     # they end on one pad, each for its own reason
        self.assertEqual(router.route_net("A")["open"], 0)
        self.assertEqual(closure_module.unmet_stubs(router, board), [])
        self.assertEqual(ends_module.loose_ends(board, router.locked), [spur.uuid])

    def test_the_stub_goes_back_to_the_pad_through_a_nub_kicad_would_call_dangling(self):
        """The shape of the GND stub of BUILDER-A's area J2_conn (2026-12-09): a run, a nub of 0.007 mm in the run's end
        cap, the piece that ends on the exit. The body of the run stands at the nub's far end - and KiCad's count
        names the nub once the last piece is off: the stub goes whole, by the count the judge reads."""
        def lay(board):
            return [board.add_track("A", "F.Cu", (18.0, 15.0), (16.1499, 15.0), 0.2),           # P2 - the run
                    board.add_track("A", "F.Cu", (16.1499, 15.0), (16.15495, 15.00505), 0.2),   # the nub: back beside the run's own end
                    board.add_track("A", "F.Cu", (16.15495, 15.00505), (16.0, 15.16), 0.2)]     # ... and on to the exit on the edge
        corner = {"net": "A", "at": [16.0, 15.16], "layer": "F.Cu", "width_mm": 0.2}
        board, router, (run, nub, last) = self.area(lay, [corner], name="nub")
        self.assertEqual(closure_module.unmet_stubs(router, board), [last.uuid, nub.uuid, run.uuid])
        self.assertEqual(router.closure["stubs"], {last.uuid: [0], nub.uuid: [0], run.uuid: [0]})
        without_the_last = self.less(board, [last.uuid])
        self.assertEqual([row["track"].uuid for row in ends_module.uncounted(without_the_last)], [nub.uuid])

    def test_a_stub_laid_on_to_the_next_grid_point_with_a_hair_back_onto_the_exit(self):
        """BUILDER-A, 2026-12-10: the edge of an area need not lie on the grid of its router - the stub runs THROUGH the
        exit's point to the next grid point and a hair comes back onto the point. Nobody met the exit: the two hold
        each other in the air and go together. Copper of the board that ends on the exit's point holds both; copper
        that ends on the run's grid point leaves the hair for KiCad to name - it goes alone, and the exit is met."""
        off_the_grid = box(16.02, 13.0, 19.0, 17.0)

        def lay(board):
            return [board.add_track("A", "F.Cu", (18.0, 15.0), (16.0, 15.0), 0.2),         # P2 - through the exit to the grid point
                    board.add_track("A", "F.Cu", (16.0, 15.0), (16.02, 15.0), 0.2)]        # the hair: back onto the exit's own point
        there = {"net": "A", "at": [16.02, 15.0], "layer": "F.Cu", "width_mm": 0.2}
        closed = [{"layer": "F.Cu", "polygon": off_the_grid}]
        board, router, (run, hair) = self.area(lay, [there], closed=closed, name="hair")
        self.assertEqual(ends_module.loose_ends(board, router.locked), [])              # each stands at the other's end
        self.assertEqual(closure_module.unmet_stubs(router, board), [hair.uuid, run.uuid])
        word = closure_module.said(router, self.less(board, [hair.uuid, run.uuid]))
        self.assertEqual((word["exits"][0]["ok"], word["exits"][0]["taken_off"], word["taken_off"]), (False, [hair.uuid, run.uuid], 2))
        # copper of the board ends ON the exit's point: both are held
        met, router_met, (run_met, hair_met) = self.area(lay, [there], closed=closed, name="hair_met")
        router_met.laid.append(met.add_track("A", "F.Cu", (12.0, 15.0), (16.02, 15.0), 0.2))
        self.assertEqual(closure_module.unmet_stubs(router_met, met), [])
        # copper of the board ends on the run's grid point, 0.02 mm before the exit's point: the hair alone hangs for KiCad
        short, router_short, (run_short, hair_short) = self.area(lay, [there], closed=closed, name="hair_short")
        router_short.laid.append(short.add_track("A", "F.Cu", (12.0, 15.0), (16.0, 15.0), 0.2))
        self.assertEqual(closure_module.unmet_stubs(router_short, short), [hair_short.uuid])
        row = closure_module.said(router_short, self.less(short, [hair_short.uuid]))["exits"][0]
        self.assertEqual((row["ok"], row["taken_off"]), (True, [hair_short.uuid]))      # the net is joined through the run
        self.assertIn("0.02 mm beyond the exit's point", row["said"])

    def test_without_a_closure_or_without_copper_of_an_area_nothing_is_asked(self):
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "plain")
        stray = board.add_track("A", "F.Cu", (12.0, 15.0), (14.0, 15.0), 0.2)
        plain = V1Router(board, Rules(board, None, None), {"nets": {}}, None)
        with mock.patch.object(ends_module, "loose_pieces") as walk:
            self.assertEqual(closure_module.unmet_stubs(plain, board), [])          # no closure
            under = closure_module.Router(board, Rules(board, None, None), {"nets": {}}, None)
            closure_module.lay_over(under, closure_module.read(board, {"closed": [{"layer": "F.Cu", "polygon": PROVEN}], "exits": []}))
            self.assertEqual(closure_module.unmet_stubs(under, board), [])          # a closure, and nothing is locked
            walk.assert_not_called()
        self.assertEqual(run_module._locked(plain), {})                             # ... and the stage asks only where it is
        source = inspect.getsource(run_module._settle)
        self.assertIn("if _locked(router):", source[source.index("B-326"):source.index("_less_the_unmet(")])
        self.assertIn(stray, board.tracks)

    def test_the_judge_is_shown_the_board_less_the_stub_and_a_board_without_one_as_it_is(self):
        logged = []
        run, pristine, fill, context = self.stage(logged)
        board, router, own = between()
        laid = self.written(board, "laid")
        items = run_module._new_items(router, board)
        self.assertIn(own.uuid, items["tracks"])
        with fill as filled, context:
            less = run_module._less_the_unmet(run, router, board, pristine, laid, laid, items, {"nets": {}}, {}, [], 3)
            self.assertEqual(filled.call_count, 1)                          # one fill more for this judgement
        written, judged, declared = less
        self.assertEqual((written.parent.name, judged.parent.name), ("laid_3_less", "result_3_less"))
        self.assertNotIn(own.uuid, {item.uuid for item in Board.load(judged).tracks})
        self.assertNotIn(own.uuid, declared["tracks"])                      # what is not on the board is not declared
        self.assertEqual(declared["zones"], items["zones"])
        self.assertIn(own, board.tracks)                                    # the stage's board and its file are what they were
        self.assertIn(own.uuid, {item.uuid for item in Board.load(laid).tracks})
        self.assertIn("1 exit(s)", logged[-1])
        # every exit met: the same files, the same items, KiCad is not asked again
        self.assertEqual(router.route_net("A")["open"], 0)
        laid = self.written(board, "met")
        items = run_module._new_items(router, board)
        run, pristine, fill, context = self.stage(logged)
        with fill as filled, context:
            self.assertEqual(run_module._less_the_unmet(run, router, board, pristine, laid, laid, items, {"nets": {}}, {}, [], 4),
                             (laid, laid, items))
            filled.assert_not_called()

    def test_the_board_as_it_came_goes_back_without_the_stubs(self):
        logged = []
        run, pristine, fill, context = self.stage(logged)
        board, router, own = between()
        came = Board.load(self.written(board, "came"))
        items = {"tracks": [own.uuid], "vias": [], "zones": []}
        with fill, context:
            less = run_module._came_less_the_unmet(run, router, pristine, came, items, {})
        self.assertEqual(less["new_items"], {"tracks": [], "vias": [], "zones": []})
        self.assertEqual(list(Board.load(less["target"]).tracks), [])
        self.assertEqual(len(came.tracks), 1)                               # (the board that was read is not changed)
        with mock.patch.object(run_module.kicad, "refill_zones", side_effect=RuntimeError("KiCad is not there")), context:
            self.assertIsNone(run_module._came_less_the_unmet(run, router, pristine, came, items, {}))
        self.assertIn("goes back with them", logged[-1])
        router.route_net("A")                                               # nothing hangs: nothing is written
        with fill as filled, context:
            self.assertIsNone(run_module._came_less_the_unmet(run, router, pristine, board, items, {}))
            filled.assert_not_called()


@unittest.skipIf(QUICK, "needs KiCad: left out of a quick run")
class TheWholeStage(unittest.TestCase):
    """`pcbx route` from Python with options["closure"]: v1's whole stage, with KiCad's fill and the judge."""

    @classmethod
    def setUpClass(cls):
        from pcbx import route as route_package
        from pcbx.project import Project
        source = ROOT / "bench" / "boards" / "synth_led_2layer" / "route"
        cls.folder = TMP / "stage"
        shutil.copytree(source, cls.folder / "in")
        cls.input = sorted((cls.folder / "in").glob("*.kicad_pcb"))[0]
        board = Board.load(cls.input)
        pads = [pad for footprint in board.footprints for pad in footprint.pads]
        xs, ys = [pad.pos[0] for pad in pads], [pad.pos[1] for pad in pads]
        middle = ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)
        spots = [Point(pad.pos) for pad in pads]
        best = None
        for column in range(int(min(xs)), int(max(xs)) - 5):          # a 6 x 6 mm square with no pad within 1.5 mm of it:
            for line in range(int(min(ys)), int(max(ys)) - 5):        # the one nearest to the middle of the pads
                square = box(column, line, column + 6.0, line + 6.0)
                if min(square.distance(spot) for spot in spots) < 1.5:
                    continue
                key = (round(square.centroid.distance(Point(middle)), 3), column, line)
                if best is None or key < best[0]:
                    best = (key, square)
        assert best is not None, "synth_led_2layer has no free 6 x 6 mm square between its pads"
        cls.square = best[1]
        cls.given = {"closed": [{"layer": None, "polygon": [list(point) for point in list(cls.square.exterior.coords)[:-1]]}],
                     "exits": []}
        cls.result = route_package.route(Project.open(cls.input), None, None,
                                         {"out": cls.folder / "out", "images": False, "closure": cls.given})
        cls.board = Board.load(cls.result.out / cls.input.name) if (cls.result.out / cls.input.name).is_file() else None

    def test_the_stage_ran_and_says_the_closures_word(self):
        self.assertEqual(self.result.exit_code, 0, self.result.run.get("error"))
        word = self.result.run.get("closure")
        self.assertIsInstance(word, dict, sorted(self.result.run)[:40])
        self.assertEqual((word["exits"], word["inside"], word["blamed"], word["locked"]), ([], [], [], 0))
        self.assertIn("not asked", word["second_router"])
        self.assertIn("under a closure", (self.result.out / "log.txt").read_text(encoding="utf-8"))

    def test_nothing_of_the_run_lies_in_the_closed_polygon(self):
        self.assertIsNotNone(self.board)
        before = {item.uuid for item in Board.load(self.input).tracks} | {item.uuid for item in Board.load(self.input).vias}
        fresh = [item for item in list(self.board.tracks) + list(self.board.vias) if item.uuid not in before]
        self.assertTrue(fresh)
        for item in fresh:
            if type(item).__name__ == "Track":
                line = LineString([item.start, item.end])
                self.assertGreaterEqual(line.distance(self.square), item.width / 2.0 - 1e-6, (item.net, item.start, item.end))
            else:
                self.assertGreaterEqual(Point(item.x, item.y).distance(self.square), item.size / 2.0 - 1e-6, (item.net, item.x, item.y))

    def test_the_board_is_routed_as_far_as_without_the_closure(self):
        # the square stands where no pad is: every connection still has its way round it (the floor of the row: 0 open)
        self.assertEqual(self.result.run["connections_open"], 0, self.result.run.get("open_nets"))


if __name__ == "__main__":
    unittest.main()
