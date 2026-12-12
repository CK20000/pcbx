"""
B-312 (switch V2-POUR-PAD-CURRENT; D-073, K-021's verdict) - KIRCHHOFF AT A CLOSED PART: the pad of a capacitor, a diode,
a regulator ... passes no more than the pads of its own part on its OTHER nets can pass together, and the figure
stands where every reader takes it from - `pads` of currents.yaml, `pad_amps` of rules.json.

What was found (the CHECKER's fifteen real-board areas, read by BUILDER-A on 2026-12-07): 9 connections stayed open as
`pour_squeezed` - "the fill that reaches pad C2.2 would be narrower than now, below the width for its 24.7 A (1 mm,
needs 83.73 mm)". C2 is the 10 uF output capacitor of the 5 V converter of esc_rev1; N-016 reads its ground pad with
its NET's current, and ground carries the motor's 24.7 A. No fill at a pad was ever 83.73 mm wide - so ANY copper
beside that pad was refused. K-021 (CHECKER-2, taken by the CHECKER): all five pads of the nine rows are dead ends of
their pour, and by the board's own netlist four of them can pass 2.0 / 2.0 / 2.0 / 1.3 A; for the fifth no bound can
be formed. THE JUDGE FOLLOWS (D-073, K-029) - and the engine's twin of that rule is this record:

  * class TheBound: `pcbx.rules.currents.closed_part_bounds`, the rule itself as a pure function - by CLASS, never by
    reference letter; the SUM of a part's pads on one other net, never above that net's current; only where EVERY
    other net of the part has a current, never by a guess; it never raises a figure; no order decides anything;
  * class TheSwitch: off, currents.yaml is what it was; on, `pads` holds the bound and `pads_bound` says whose it is;
    the switch is asked only where there is such a pad;
  * class TheJudgesFunction (C-620, K-029): the rule is THE JUDGE'S function - pcbx.checker.judge.closed_part_bounds;
    the engine calls it, keeps no list of closed classes of its own, and writes the judge's figure as it is (0.1 + 0.2
    is 0.3 in rules.json as in the judge's currents.json; five digits are not cut to the estimate's three);
  * class TheGuardReadsThePadsFigure: the pour guard (pcbx.route.power.Squeeze) has NO code of its own for this - with
    the pad's figure in rules.json the fill at the pad and a side of several terminals are sized for it, without one
    for the net's current. (Green on the tree as it is: this is the reading the record rests on.)
  * class OnTheBoards (slow): the verdict's five pads on esc_rev1 and h743_fc, by the engine's own estimate.
No KiCad is needed: the guard's boards are written here with their fill, as pcbx/tests/test_route_critical.py does.
"""
from __future__ import annotations

import copy
import os
import random
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from pcbx import classify, improve, layerplan, rules as rules_module
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.project import Project
from pcbx.route.core import Router
from pcbx.route.power import Pours
from pcbx.rules import currents as currents_module
from pcbx.rules.currents import closed_part_bounds

ROOT = Path(classify.__file__).resolve().parents[1]         # the engine's folder (this file may be run from a copy beside it)
TMP = ROOT / "tmp" / "builder-c" / "tests" / f"pad_bound_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SWITCH = "V2-POUR-PAD-CURRENT"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def switched(on: bool):
    """The switch on or off for a block - whatever this process tries, and whatever the tree has kept by then."""
    TMP.mkdir(parents=True, exist_ok=True)
    nothing_kept = TMP / "improvements.yaml"
    nothing_kept.write_text("kept: []\n", encoding="utf-8")
    return mock.patch.dict(os.environ, {improve.ENV_TRY: SWITCH if on else "", improve.ENV_FILE: str(nothing_kept)})


# ====================================================================================== the rule
# A small board in words: ground carries the motor's 24.7 A, 5V 2 A, the switch node 2 A, 3V3 0.8 A; the data lines
# and the gate have no current. U1 (an mcu) has its own figures (N-011: its typical supply current); the enable pin
# of the regulator carries nothing (N-019e).
PARTS = {"C2": {"class": "capacitor"}, "D17": {"class": "diode"}, "U201": {"class": "ldo"}, "U401": {"class": "protection"},
         "J1": {"class": "connector"}, "U1": {"class": "mcu"}, "X9": {"class": "unknown"}, "Q1": {"class": "mosfet"},
         "L1": {"class": "inductor"}, "C7": {"class": "capacitor"}, "R5": {"class": "resistor"}, "TP1": {"class": "test_point"}}
BOARD_NETS = {
    "GND": [("C2", "2"), ("D17", "2"), ("U201", "2"), ("U401", "2"), ("J1", "1"), ("U1", "5"), ("X9", "2"), ("C7", "2"),
            ("Q1", "3"), ("R5", "2"), ("TP1", "1")],
    "5V": [("C2", "1"), ("J1", "2"), ("U1", "1"), ("X9", "1"), ("U201", "1"), ("U201", "3"), ("L1", "2"), ("L1", "3"), ("R5", "1")],
    "SW": [("D17", "1"), ("L1", "1"), ("Q1", "2")],
    "3V3": [("U201", "5")],
    "USB_DP": [("U401", "1")],
    "USB_DM": [("U401", "3")],
    "GATE": [("Q1", "1")],
    "ONE": [("C7", "1")],
}


def the_nets() -> dict:
    return {"GND": {"amps": 24.7, "pads": {"U1.5": 0.05, "C7.2": 0.0, "R5.2": 0.0005, "TP1.1": 0.0}},
            "5V": {"amps": 2.0, "pads": {"U1.1": 0.05, "U201.3": 0.0, "R5.1": 0.0005}},
            "SW": {"amps": 2.0},
            "3V3": {"amps": 0.8}}


def figures(found: dict) -> dict:
    return {(net, pad): round(amps, 6) for net, pads in found.items() for pad, (amps, _why) in pads.items()}


class TheBound(unittest.TestCase):
    def test_a_capacitor_a_diode_and_a_regulator_pass_what_their_other_pads_can(self):
        found = closed_part_bounds(PARTS, BOARD_NETS, the_nets())
        self.assertEqual(figures(found), {("GND", "C2.2"): 2.0,        # the capacitor: the 2 A of its 5V pad
                                          ("GND", "D17.2"): 2.0,       # the diode: its cathode's net
                                          ("GND", "U201.2"): 2.8})     # the regulator: 5V 2.0 (pad 1; its enable 0) + 3V3 0.8
        self.assertEqual(found["GND"]["C2.2"][1], "capacitor C2 passes no more than its pads on its other nets (5V 2 A)")
        self.assertEqual(found["GND"]["U201.2"][1],
                         "ldo U201 passes no more than its pads on its other nets (3V3 0.8 A, 5V 2 A)")

    def test_the_pads_of_a_part_on_one_other_net_are_summed_and_never_above_that_nets_current(self):
        nets = the_nets()
        nets["5V"]["pads"].update({"U201.1": 0.5})                       # the regulator's input with a figure of its own
        found = closed_part_bounds(PARTS, BOARD_NETS, nets)
        self.assertEqual(figures(found)[("GND", "U201.2")], 1.3)         # 0.5 + 0.0 on 5V, 0.8 on 3V3: K-021's U201.2
        # an inductor with two pads on 5V: 2.0 + 2.0, but 5V carries 2 A - its SW pad stays at SW's own 2 A (no entry)
        self.assertNotIn(("SW", "L1.1"), figures(found))
        nets["SW"]["amps"] = 5.0
        self.assertEqual(figures(closed_part_bounds(PARTS, BOARD_NETS, nets))[("SW", "L1.1")], 2.0)

    def test_no_bound_where_another_net_of_the_part_has_no_current(self):
        """Never by a guess: the protection's data lines and the transistor's gate are in no currents file."""
        found = figures(closed_part_bounds(PARTS, BOARD_NETS, the_nets()))
        for pad in ("U401.2", "Q1.3"):
            self.assertNotIn(("GND", pad), found)
        self.assertNotIn(("SW", "Q1.2"), found)
        nets = the_nets()
        nets["GATE"] = {"amps": 0.02}                                    # ... a current for the gate, and the bound is there
        found = figures(closed_part_bounds(PARTS, BOARD_NETS, nets))
        self.assertEqual(found[("GND", "Q1.3")], 2.02)                   # SW 2 A + the gate's 0.02 A
        self.assertNotIn(("SW", "Q1.2"), found)                          # SW's own 2 A are below GND 24.7 + GATE 0.02

    def test_by_class_and_never_by_the_letters_of_a_reference(self):
        parts = {"C2": {"class": "connector"}, "J7": {"class": "capacitor"}}
        board_nets = {"GND": [("C2", "2"), ("J7", "2")], "5V": [("C2", "1"), ("J7", "1")]}
        nets = {"GND": {"amps": 24.7}, "5V": {"amps": 2.0}}
        self.assertEqual(figures(closed_part_bounds(parts, board_nets, nets)), {("GND", "J7.2"): 2.0})

    def test_who_is_left_out(self):
        """A connector, a test point, a part of unknown kind (current may leave the board), a part with a rule of its own
        (an mcu's typical current, a resistor's V / R), a part that is not fitted, a part on one net only."""
        found = figures(closed_part_bounds(PARTS, BOARD_NETS, the_nets()))
        for pad in ("J1.1", "U1.5", "X9.2", "R5.2", "TP1.1"):
            self.assertNotIn(("GND", pad), found)
        parts = dict(PARTS, C2={"class": "capacitor", "dnp": True}, C30={"class": "capacitor"})
        board_nets = dict(BOARD_NETS, GND=BOARD_NETS["GND"] + [("C30", "1"), ("C30", "2")])
        found = figures(closed_part_bounds(parts, board_nets, the_nets()))
        self.assertNotIn(("GND", "C2.2"), found)                         # not fitted
        self.assertFalse([key for key in found if key[1].startswith("C30.")])     # both pads on ground: no other net

    def test_it_never_raises_a_figure_and_a_net_without_a_current_gets_none(self):
        nets = the_nets()
        nets["GND"]["pads"]["C2.2"] = 0.5                                # a figure of its own below the bound: it stays
        found = figures(closed_part_bounds(PARTS, BOARD_NETS, nets))
        self.assertNotIn(("GND", "C2.2"), found)
        self.assertNotIn(("GND", "C7.2"), found)                         # 0 A already, and its other net has no current
        self.assertFalse([key for key in found if key[0] in ("ONE", "GATE", "USB_DP", "USB_DM")])
        for (net, pad), amps in found.items():
            was = nets[net].get("pads", {}).get(pad, nets[net]["amps"])
            self.assertLess(amps, was, (net, pad))

    def test_no_order_decides_anything(self):
        expected = figures(closed_part_bounds(PARTS, BOARD_NETS, the_nets()))
        shuffler = random.Random(7)
        for _round in range(6):
            names = list(BOARD_NETS)
            shuffler.shuffle(names)
            board_nets = {}
            for name in names:
                nodes = list(BOARD_NETS[name])
                shuffler.shuffle(nodes)
                board_nets[name] = nodes
            nets = the_nets()
            nets = {name: nets[name] for name in sorted(nets, key=lambda _name: shuffler.random())}
            self.assertEqual(figures(closed_part_bounds(PARTS, board_nets, nets)), expected)

    def test_the_figures_it_is_formed_from_are_those_that_came(self):
        """Two capacitors in a row between 24.7 A and 2 A: each pad is read against the figures as estimated, not
        against a bound made a moment ago - the middle net's own current is the bound of both."""
        parts = {"C1": {"class": "capacitor"}, "C2": {"class": "capacitor"}}
        board_nets = {"A": [("C1", "1")], "MID": [("C1", "2"), ("C2", "1")], "B": [("C2", "2")]}
        nets = {"A": {"amps": 24.7}, "MID": {"amps": 10.0}, "B": {"amps": 2.0}}
        self.assertEqual(figures(closed_part_bounds(parts, board_nets, nets)),
                         {("A", "C1.1"): 10.0, ("MID", "C2.1"): 2.0})


# ====================================================================================== the switch
def an_estimator(parts: dict, board_nets: dict):
    """The estimator as far as `_closed_parts` reads it: the parts, who stands on which net, the natural order."""
    made = currents_module._Estimator.__new__(currents_module._Estimator)
    made.parts, made.nets, made.classify = parts, board_nets, classify
    return made


class TheSwitch(unittest.TestCase):
    def test_off_nothing_moves(self):
        nets = the_nets()
        with switched(False):
            an_estimator(PARTS, BOARD_NETS)._closed_parts(nets)
        self.assertEqual(nets, the_nets())

    def test_on_the_pads_hold_the_bound_and_pads_bound_says_whose_it_is(self):
        nets = the_nets()
        with switched(True):
            an_estimator(PARTS, BOARD_NETS)._closed_parts(nets)
        ground = nets["GND"]
        self.assertEqual({pad: ground["pads"][pad] for pad in ("C2.2", "D17.2", "U201.2")}, {"C2.2": 2.0, "D17.2": 2.0, "U201.2": 2.8})
        self.assertEqual({pad: ground["pads"][pad] for pad in ("U1.5", "C7.2", "R5.2", "TP1.1")},
                         {"U1.5": 0.05, "C7.2": 0.0, "R5.2": 0.0005, "TP1.1": 0.0})       # what was there stays
        self.assertEqual(list(ground["pads"]), sorted(ground["pads"], key=classify._natural))   # in the natural order
        self.assertEqual(sorted(ground["pads_bound"]), ["C2.2", "D17.2", "U201.2"])
        self.assertIn("capacitor C2 passes no more than its pads on its other nets (5V 2 A)", ground["pads_bound"]["C2.2"])
        without = copy.deepcopy(nets)
        without["GND"].pop("pads_bound")
        for pad in ("C2.2", "D17.2", "U201.2"):
            without["GND"]["pads"].pop(pad)
        self.assertEqual(without, the_nets())                              # ... and nothing else of the estimate moved

    def test_the_switch_is_asked_only_where_there_is_such_a_pad(self):
        """`improvements.used` of a run names the switch exactly on the boards whose currents it can change."""
        parts = {"J1": {"class": "connector"}, "U1": {"class": "mcu"}, "C7": {"class": "capacitor"}}
        board_nets = {"GND": [("J1", "1"), ("U1", "5"), ("C7", "2")], "5V": [("J1", "2"), ("U1", "1")], "ONE": [("C7", "1")]}
        with mock.patch("pcbx.improve.on", return_value=True) as asked:
            nets = {"GND": {"amps": 24.7}, "5V": {"amps": 2.0}}
            an_estimator(parts, board_nets)._closed_parts(nets)
            self.assertEqual(asked.call_args_list, [])
            self.assertEqual(nets, {"GND": {"amps": 24.7}, "5V": {"amps": 2.0}})
            an_estimator(PARTS, BOARD_NETS)._closed_parts(the_nets())
            self.assertEqual([call.args[0] for call in asked.call_args_list], [SWITCH])


# ====================================================================================== the judge's function (C-620)
class TheJudgesFunction(unittest.TestCase):
    """C-620 (K-029, D-073): ONE function for judge and engine - pcbx.checker.judge.closed_part_bounds. The engine calls
    it under its own name and writes its figure as it is."""

    def test_the_engine_calls_the_judges_function_and_keeps_no_list_of_its_own(self):
        from pcbx.checker import judge as the_judge
        self.assertFalse(hasattr(currents_module, "CLOSED_PART_CLASSES"))          # the classes are the judge's CLOSED_CLASSES
        self.assertIn("capacitor", the_judge.CLOSED_CLASSES)
        told = {"GND": {"C2.2": (0.123456, "the judge's word")}}
        with mock.patch.object(the_judge, "closed_part_bounds", return_value=told) as asked:
            self.assertIs(closed_part_bounds(PARTS, BOARD_NETS, the_nets()), told)
            self.assertEqual(asked.call_args.args[:2], (PARTS, BOARD_NETS))
        self.assertEqual(closed_part_bounds(PARTS, BOARD_NETS, the_nets()),
                         the_judge.closed_part_bounds(PARTS, BOARD_NETS, the_nets()))

    def test_the_figure_in_pads_is_the_judges_as_it_is(self):
        """0.1 + 0.2 is 0.3 in both files, and a figure of six digits is not cut to the three the estimate rounds to."""
        from pcbx.checker import judge as the_judge
        parts = {"U9": {"class": "ldo"}}
        board_nets = {"GND": [("U9", "2")], "IN": [("U9", "1")], "OUT": [("U9", "3")]}
        for amps_in, amps_out, bound in ((0.1, 0.2, 0.3), (1.0, 0.23456, 1.23456)):
            with self.subTest(bound=bound):
                nets = {"GND": {"amps": 24.7}, "IN": {"amps": amps_in}, "OUT": {"amps": amps_out}}
                judged = the_judge.closed_part_bounds(parts, board_nets, copy.deepcopy(nets))
                self.assertEqual(judged["GND"]["U9.2"][0], bound)
                with switched(True):
                    an_estimator(parts, board_nets)._closed_parts(nets)
                self.assertEqual(nets["GND"]["pads"], {"U9.2": bound})
                self.assertEqual(nets["GND"]["pads_bound"], {"U9.2": judged["GND"]["U9.2"][1]})


# ====================================================================================== the guard reads the pad's figure
NETS = {"GND": 1, "5V": 2, "WALL": 3, "MOTOR": 4}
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
	(net 1 "GND")
	(net 2 "5V")
	(net 3 "WALL")
	(net 4 "MOTOR")
"""
# the fill of GND: pad 2 of the first part (x 11.7 to 12.3, y 14.7 to 15.3) lies at the end of a neck 1.4 mm wide
# (y 14.3 to 15.7) that reaches the body of the pour at x 14
NECK = [(11.7, 14.3), (14.0, 14.3), (14.0, 11.0), (19.3, 11.0), (19.3, 19.0), (14.0, 19.0), (14.0, 15.7), (11.7, 15.7)]
# ... and for a SIDE: two pads joined by a track stand in a pocket (x 11.5 to 12.5, y 14.5 to 16.7) that the same
# body reaches through a neck 1.4 mm wide (y 15.0 to 16.4)
POCKET = [(11.5, 14.5), (12.5, 14.5), (12.5, 15.0), (14.0, 15.0), (14.0, 11.0), (19.3, 11.0), (19.3, 19.0), (14.0, 19.0),
          (14.0, 16.4), (12.5, 16.4), (12.5, 16.7), (11.5, 16.7)]


def parts_board(parts) -> Board:
    """A 10 x 10 mm board (corner 10, 10): one footprint per entry (ref, x, y, [(pad number, dx, dy, net), ...]) with
    0.6 mm SMD pads on F.Cu."""
    text = HEAD
    count = 0
    for ref, x, y, pads in parts:
        tail = f"{count:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
"""
        for number, dx, dy, net in pads:
            count += 1
            text += (f'		(pad "{number}" smd rect (at {dx} {dy}) (size 0.6 0.6) (layers "F.Cu") (net {NETS[net]} "{net}") '
                     f'(uuid "00000000-0000-4000-8000-0000000003{count:02d}"))\n')
        text += "	)\n"
        count += 1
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


def filled_shape(board: Board, net: str, layer: str, ring) -> object:
    """A zone whose fill is the polygon `ring`, written as KiCad would save it."""
    from pcbx import sexpr
    zone = board.add_zone(net, [layer], list(ring), clearance=0.2, min_thickness=0.25, connect_pads="yes")
    zone.node.append(sexpr.build(["filled_polygon", ["layer", sexpr.Q(layer)], ["pts"] + [["xy", x, y] for x, y in ring]], indent=2))
    return zone


def net_rules(kind: str, amps, wide: float, pad_amps=None, layers=("F.Cu", "B.Cu")) -> dict:
    """One net of rules.json as far as the router reads it: `wide` mm for its whole current on every layer, 0.2 mm
    (the project's own minimum) for a conductor that carries nothing; `amps` None: a net without a current."""
    inputs = {"project_min_mm": 0.2, "project_width_mm": 0.2, "dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "plane_area_in2": None,
              "plane_dist_mm": None, "mode": "revised"}
    return {"class": kind, "amps": amps, "pad_amps": dict(pad_amps or {}), "clearance_mm": 0.2,
            "width_mm": {name: wide for name in layers}, "width_min_mm": {name: wide for name in layers},
            "stub_width_mm": {name: 0.2 for name in layers}, "width_inputs": {name: dict(inputs) for name in layers} if amps else {},
            "neck": {}, "via": {"diameter": 0.6, "drill": 0.3, "count": 1, "amps_per_via": 10.0}, "layers_allowed": list(layers)}


def the_rules(ground_pads=None) -> dict:
    """Ground with 10 A (20 mm for the whole of it), 5 V with 2 A, a motor net with 10 A."""
    return {"nets": {"GND": net_rules("gnd", 10.0, 20.0, ground_pads), "5V": net_rules("power_rail", 2.0, 0.98),
                     "MOTOR": net_rules("high_current", 10.0, 20.0)}}


def beside(y: float, x0: float = 12.5, x1: float = 13.7):
    """A track of WALL, 0.2 mm wide, along the neck (the zone keeps 0.2 mm from it: 0.3 mm from its centre line)."""
    return [{"kind": "track", "net": "WALL", "layer": "F.Cu", "start": (x0, y), "end": (x1, y), "width": 0.2}]


class TheGuardReadsThePadsFigure(unittest.TestCase):
    """The guard itself on a made board: C2 (pad 1 on 5 V, pad 2 on ground) at the end of a neck of ground's pour. No
    switch stands in these tests: the guard reads `pad_amps` of rules.json and nothing else - with the figure the
    bound puts there (2 A, what C2 can pass) as with the net's current where there is none."""

    def fixture(self, ground_pads, ring=NECK, more=(), tracks=()):
        board = parts_board([("C2", 12, 15, [("2", 0, 0, "GND"), ("1", 0, -1.6, "5V")]), ("K", 17, 15, [("1", 0, 0, "GND")])] + list(more))
        for net, start, end in tracks:                             # (before the router reads what hangs together)
            board.add_track(net, "F.Cu", start, end, 0.2)
        filled_shape(board, "GND", "F.Cu", ring)
        router = Router(board, Rules(board, None, None), the_rules(ground_pads))
        pours = Pours(router)
        router.guards = [pours]
        return board, router, pours

    def test_with_the_pads_figure_the_fill_at_the_pad_is_sized_for_it(self):
        needed = rules_module.width_for(the_rules(), "GND", "F.Cu", 2.0)
        self.assertTrue(0.9 < needed < 1.05, needed)                                           # IPC-2152 for 2 A: 0.98 mm
        _board, _router, pours = self.fixture({"K.1": 0.0, "C2.2": 2.0})
        spots = pours.squeeze.watched("GND")
        self.assertEqual([(spot["pad"].name, spot["amps"], spot["needs"]) for spot in spots], [("C2.2", 2.0, needed)])
        self.assertEqual(pours.problems("WALL", beside(14.1)), [])                             # 1.3 mm stay: enough for 2 A
        found = pours.problems("WALL", beside(14.6))                                           # 0.8 mm would stay
        self.assertEqual([(problem["type"], problem["other_net"], problem.get("pad")) for problem in found],
                         [("pour_squeezed", "GND", "C2.2")])
        self.assertIn("pad C2.2 would be narrower than now, below the width for its 2 A", found[0]["other"])
        self.assertEqual(found[0]["limit"], needed)
        self.assertTrue(0.7 < found[0]["value"] < 0.95, found[0]["value"])                   # (the rings cross the neck askew)

    def test_without_a_figure_the_pad_counts_with_its_nets_current(self):
        _board, _router, pours = self.fixture({"K.1": 0.0})
        spots = pours.squeeze.watched("GND")
        self.assertEqual([(spot["pad"].name, spot["amps"], spot["needs"]) for spot in spots], [("C2.2", 10.0, 20.0)])
        found = pours.problems("WALL", beside(14.1))                                           # ANY copper beside it is refused
        self.assertEqual([problem["type"] for problem in found], ["pour_squeezed"])
        self.assertTrue(found[0]["other"].endswith("below the width for its 10 A"), found[0]["other"])
        self.assertEqual(found[0]["limit"], 20.0)

    def test_a_side_of_several_terminals_is_sized_with_what_its_pads_carry(self):
        """C2.2 and R1.1 (0 A), joined by a track, hang on the pour together: without a figure for C2.2 that side
        carries the net's 10 A, with it the 2 A C2 can pass."""
        more = [("R1", 12, 16.2, [("1", 0, 0, "GND")])]
        for pads, amps in (({"R1.1": 0.0}, 10.0), ({"R1.1": 0.0, "C2.2": 2.0}, 2.0)):
            _board, _router, pours = self.fixture(pads, ring=POCKET, more=more, tracks=[("GND", (12.0, 15.0), (12.0, 16.2))])
            self.assertEqual([spot["pad"].name for spot in pours.squeeze.watched("GND")], ["K.1"])     # the two are no pads alone
            sides = pours.squeeze.sides("GND")
            needed = rules_module.width_for(the_rules(pads), "GND", "F.Cu", amps)
            self.assertEqual([(side["amps"], side["needs"]) for side in sides], [(amps, needed)], amps)
            reaches = min(sides[0]["saved"].values())
            self.assertTrue(1.3 < reaches < 1.5, reaches)                                      # the neck: 1.4 mm
            gentle = pours.problems("WALL", beside(14.75, 12.9, 13.7))                         # about 1.3 mm would stay
            hard = pours.problems("WALL", beside(15.4, 12.9, 13.7))                            # about 0.7 mm would stay
            self.assertEqual([problem["type"] for problem in hard], ["pour_squeezed"], amps)
            self.assertIn(f"below the width for its {amps:g} A", hard[0]["other"])
            self.assertEqual([problem["type"] for problem in gentle], [] if amps == 2.0 else ["pour_squeezed"], amps)


# ====================================================================================== the verdict's pads on the boards
def estimated(board: str, on: bool):
    """(the project copy, its classes, currents.yaml's content) of a row's route input - without or with the switch."""
    source = sorted((ROOT / "bench" / "boards" / board / "route").glob("*.kicad_pcb"))[0]
    with switched(on):
        project = Project.open(source).copy_to(TMP / f"{board}_{'on' if on else 'off'}" / "work")
        classes = classify.classify_nets(project)
        return project, classes, currents_module.estimate(project, classes)


def without_the_bound(currents: dict) -> dict:
    """The same currents without the pads the bound names, without `pads_bound`, and without the stamp of its making."""
    plain = copy.deepcopy(currents)
    plain.pop("generated", None)
    for entry in plain["nets"].values():
        for pad in entry.pop("pads_bound", {}):
            entry["pads"].pop(pad)
        if not entry.get("pads"):
            entry.pop("pads", None)
    return plain


@unittest.skipIf(QUICK, "slow: two boards classified and estimated twice")
class OnTheBoards(unittest.TestCase):
    """K-021's table (work/CHECKER-2/verify/k021_verdict.md), by the engine's own estimate of the rows' inputs."""

    def compare(self, board: str, ground: str, expected: dict, no_bound=()):
        _project, _classes, off = estimated(board, False)
        project, classes, on = estimated(board, True)
        before, after = off["nets"][ground], on["nets"][ground]
        self.assertNotIn("pads_bound", before)
        for pad, (was, now) in expected.items():
            self.assertEqual(before.get("pads", {}).get(pad, before["amps"]), was, pad)       # N-016: the net's current
            self.assertEqual(after["pads"][pad], now, pad)
            self.assertIn("passes no more than its pads on its other nets", after["pads_bound"][pad])
        for pad in no_bound:
            self.assertNotIn(pad, after.get("pads_bound", {}))
            self.assertEqual(after.get("pads", {}).get(pad, after["amps"]), before.get("pads", {}).get(pad, before["amps"]), pad)
        # nothing else of the estimate moves, and no figure is raised
        plain_off = copy.deepcopy(off)
        plain_off.pop("generated", None)
        self.assertEqual(without_the_bound(on), plain_off)
        for net, entry in on["nets"].items():
            for pad in entry.get("pads_bound", {}):
                was = off["nets"][net].get("pads", {}).get(pad, off["nets"][net]["amps"])
                self.assertLess(entry["pads"][pad], was, (net, pad))
        return project, classes, on

    def test_esc_rev1_the_capacitor_and_the_two_diodes_of_the_nine_rows(self):
        """C2 (10 uF on 5V), D17 and D1 (SS34): 24.7 A of the motor's return -> the 2 A their other net carries. And the
        figure reaches rules.json, where the pour guard, the widths and the via counts read it."""
        project, classes, on = self.compare("esc_rev1", "GND", {"C2.2": (24.7, 2.0), "D17.2": (24.7, 2.0), "D1.2": (24.7, 2.0)})
        with switched(True):
            rules = rules_module.derive(project, classes, on, plan=layerplan.plan(project, classes))
        for pad in ("C2.2", "D17.2", "D1.2"):
            self.assertEqual(rules_module.pad_amps(rules, "GND", pad), 2.0, pad)

    def test_h743_fc_the_regulator_and_no_bound_for_the_protection(self):
        """U201 (LDO): 3 A -> the 0.8 + 0.5 A of its two rails. U401 (USB protection): its data lines have no current -
        no bound, never a guess."""
        self.compare("h743_fc", "/GND", {"U201.2": (3.0, 1.3)}, no_bound=("U401.2",))


if __name__ == "__main__":
    unittest.main()
