"""
B-311 - a differential pair laid AS A PAIR where v1's routine cannot take it, and the report of a connection a crystal's
keep-out closes (pcbx.route.pairs; switch V2-ROUTE-PAIR-LEGS, through pcbx.route.confined).

  * THE GEOMETRY: a pair whose solved width no pad takes (2.2 mm for pads of 0.3 mm) is laid with the width of its net
    class and the clearance of its nets, and says so with the impedance that results; a pair its pads take keeps its
    solution;
  * STATIONS AND LEGS: the ends of the two nets are matched in twos, nearest first, and joined by the shortest tree,
    the longest leg first;
  * IN LEGS (the scene of the card: a pair with a two-pad part in each line - the pins of a hub, an ESD diode on each
    line, the pads of a connector): every connection of the pair is joined, each leg as a pair, the second net beside
    the first on the long leg, every track at the class width; with the switch off the pair is what it was - open,
    and the result has no key of this task;
  * A PAIR WITHOUT A PART IN ITS LINES goes to v1's own routine: the same copper with the switch as without;
  * ONE MORE TRY, NEVER INSTEAD (D-077): in an area's round all of this is laid only INSIDE `pairs.routing()` - outside
    it the round is the plain one whatever the switch says (the same copper as with the switch off) and says
    `pair_lines`; `pairs.asks(result)` names the open rows of a pair's lines that no rule closed; the tests of this
    file run the try through `tried(...)`, which opens `routing()` as the proof does;
  * A SECOND CHANCE TURNS THE PAIR ROUND: where pcbx.route.confined lays a step again for a net that stayed open, a pair
    is laid with THAT line in front (the same step in the same order would end the same); without such a net, with
    the first line named and with the switch off the pair is handed on as it is; a pair laid twice is told once, as it
    was laid last;
  * B-317 (a fix, no switch, no copper changes): WITHOUT the pair switch the pad under the crystal is found and the
    connection that stays open on it says the rule - in pcbx.route.confined's failing rows and in the open rows of a
    full run (pcbx.route.recovery.open_rows) - while the copper is byte for byte what it is where the pad is not named;
    a pad beside the crystal is not named;
  * CLOSED BY THE RULE (D-059): a pad that stands under a crystal is held back, its connection is an open row with
    the rule's sentence and the class placement_infeasible, the rest of its net is joined round the crystal; a pad of
    the crystal's own net and a pad outside are not held; a pad under a crystal on a layer the rule does not count
    gets the other sentence.

The scenes are boards of 22 x 10 mm and 10 x 10 mm with two copper layers and KiCad's default rules (track 0.2 mm,
clearance 0.2 mm, via 0.6 / 0.3 mm); no KiCad is needed.
"""
import contextlib
import os
import shutil
import types
import unittest
import uuid
from pathlib import Path
from unittest import mock

import yaml
from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

from pcbx import improve
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import confined as confined_module
from pcbx.route import critical, pairs
from pcbx.route.confined import confined
from pcbx.rules import impedance
from pcbx.tests import test_route_confined as scenes

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_pairs_{uuid.uuid4().hex[:8]}"
CONFINED = "V2-ROUTE-CONFINED"
BOTH = f"{CONFINED},{pairs.SWITCH}"
NO_PAD_TAKES_IT = {"p": "A", "n": "B", "kind": "usb", "layer": "F.Cu", "reference": "B.Cu", "target_ohm": 90.0, "width_mm": 2.2,
                   "gap_mm": 1.2, "z_diff_ohm": 90.0, "h_mm": 1.51, "er": 4.5, "t_mm": 0.035,
                   "formula": impedance.FORMULAS["microstrip_zdiff"], "solved": True}
SENTENCE = "closed by HR-SI-06: pad P2.1 inside the keep-out of Y1"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


@contextlib.contextmanager
def tried(switches: str, inside: bool = True):
    """The switches on - and, where the pair's own switch is among them, INSIDE THE TRY (D-077: `pairs.routing()`), as the
    proof routes the round once more; `inside=False`: the plain round of that proof. WITHOUT the pair's switch among
    them the case needs it OFF: it reads a scratch improvements file too (PCBX_IMPROVEMENTS_FILE) - the kept list in
    force less the switch, its overrides as they are (B-510: the switch is kept since 2026-12-11)."""
    environment = {improve.ENV_TRY: switches}
    if pairs.SWITCH not in switches:
        state = improve.reload()
        less = {"kept": [name for name in state["kept"] if name != pairs.SWITCH], "reverted": list(state["reverted"]),
                "overrides": state["overrides"]}
        TMP.mkdir(parents=True, exist_ok=True)
        scratch = TMP / "improvements_less_the_pair_legs.yaml"
        scratch.write_text(yaml.safe_dump(less), encoding="utf-8")
        environment[improve.ENV_FILE] = str(scratch)
    with mock.patch.dict(os.environ, environment):
        if inside and pairs.SWITCH in switches:
            with pairs.routing():
                yield
        else:
            yield


def board_of(parts, size=(10.0, 10.0), name: str = "pairs") -> Board:
    """A two-layer board from (10, 10) to (10 + size) with these parts: (ref, x, y, layer, [(pad number, dx, dy, w, h,
    net)]) - the nets A, B, C and WALL of pcbx.tests.test_route_confined."""
    text = scenes.HEAD
    count = 0
    for ref, x, y, layer, pads in parts:
        count += 1
        text += (f'\t(footprint "T:{ref}" (layer "{layer}") (uuid "00000000-0000-4000-8000-0000000a{count:04d}") (at {x:g} {y:g})\n'
                 f'\t\t(property "Reference" "{ref}" (at 0 -2 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000b{count:04d}") '
                 f'(effects (font (size 1 1) (thickness 0.15))))\n'
                 f'\t\t(property "Value" "V" (at 0 2 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000c{count:04d}") '
                 f'(effects (font (size 1 1) (thickness 0.15))))\n'
                 f'\t\t(attr smd)\n')
        for number, dx, dy, w, h, net in pads:
            count += 1
            text += (f'\t\t(pad "{number}" smd rect (at {dx:g} {dy:g}) (size {w:g} {h:g}) (layers "{layer}") '
                     f'(net {scenes.NETS[net]} "{net}") (uuid "00000000-0000-4000-8000-0000000d{count:04d}"))\n')
        text += "\t)\n"
    text += (f'\t(gr_rect (start 10 10) (end {10 + size[0]:g} {10 + size[1]:g}) (stroke (width 0.1) (type solid)) (fill no) '
             f'(layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))\n)\n')
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "pairs.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def hub_scene(name: str = "hub") -> Board:
    """THE SCENE OF THE CARD, on one layer: the two pins of a hub (U1, 0.3 mm wide at a pitch of 0.5 mm), an ESD diode
    on each line 10 mm on (D1, D2: pads of 0.4 x 0.6 mm, the line pad and the pad on C), and the two pads of a
    connector 6 mm further (J1). Net A and net B have three ends each."""
    return board_of([
        ("U1", 12.0, 15.0, "F.Cu", [(1, 0.0, -0.25, 1.0, 0.3, "A"), (2, 0.0, 0.25, 1.0, 0.3, "B")]),
        ("D1", 22.0, 15.0, "F.Cu", [(1, 0.0, -0.8, 0.4, 0.6, "A"), (2, 0.0, -1.8, 0.4, 0.6, "C")]),
        ("D2", 22.0, 15.0, "F.Cu", [(1, 0.0, 0.8, 0.4, 0.6, "B"), (2, 0.0, 1.8, 0.4, 0.6, "C")]),
        ("J1", 28.0, 15.0, "F.Cu", [(1, 0.0, -0.5, 0.6, 0.6, "A"), (2, 0.0, 0.5, 0.6, 0.6, "B")]),
    ], size=(22.0, 10.0), name=name)


HUB_AREA = box(11.0, 11.0, 31.0, 19.0)


def a_router(board, rules=None):
    return confined_module._Router(board, Rules(board, None, None), rules or {"nets": {}}, None)


def lines_of(board, net: str):
    return [LineString([track.start, track.end]) for track in board.tracks if track.net == net]


class TheGeometry(unittest.TestCase):
    def test_a_solution_no_pad_takes_gives_way_to_the_class_width_and_says_what_the_pair_then_is(self):
        router = a_router(hub_scene("geometry"))
        laid = pairs.geometry(router, NO_PAD_TAKES_IT)
        self.assertEqual((laid["laid_as"], laid["width_mm"], laid["gap_mm"], laid["narrowest_pad_mm"]),
                         ("the width of its net class", 0.2, 0.2, 0.3))
        self.assertEqual(laid["solution"], {"width_mm": 2.2, "gap_mm": 1.2, "target_ohm": 90.0, "z_diff_ohm": 90.0})
        self.assertEqual(laid["z_diff_ohm"], round(impedance.microstrip_zdiff(0.2, 0.2, 1.51, 0.035, 4.5), 2))
        self.assertGreater(laid["z_diff_ohm"], 90.0)                                    # (no gap reaches 90 ohm at that width)
        for words in ("laid 0.2 mm wide with 0.2 mm between", "2.2 / 1.2 mm", "90 ohm", "0.3 mm", f"{laid['z_diff_ohm']:g} ohm"):
            self.assertIn(words, laid["said"])
        without_a_stack = {key: value for key, value in NO_PAD_TAKES_IT.items() if key not in ("h_mm", "er", "formula")}
        self.assertIsNone(pairs.geometry(router, without_a_stack)["z_diff_ohm"])        # (nothing to compute it from: said as unknown)

    def test_a_solution_its_pads_take_is_kept(self):
        router = a_router(hub_scene("kept"))
        for width in (0.2, 0.3):                                                        # the class width; the narrowest pad
            laid = pairs.geometry(router, dict(NO_PAD_TAKES_IT, width_mm=width, gap_mm=0.25))
            self.assertEqual((laid["laid_as"], laid["width_mm"], laid["gap_mm"], laid["said"]), ("its solution", width, 0.25, ""))


class StationsAndLegs(unittest.TestCase):
    def test_the_ends_are_matched_in_twos_and_joined_by_the_shortest_tree_the_longest_leg_first(self):
        router = a_router(hub_scene("stations"))
        found = pairs.stations(router, NO_PAD_TAKES_IT)
        self.assertEqual([(station["p"], station["n"], station["at"]) for station in found],
                         [(["U1.1"], ["U1.2"], (12.0, 15.0)), (["D1.1"], ["D2.1"], (22.0, 15.0)), (["J1.1"], ["J1.2"], (28.0, 15.0))])
        self.assertEqual([station["apart_mm"] for station in found], [0.5, 1.6, 1.0])
        self.assertEqual(pairs.legs(found), [(0, 1), (1, 2)])                           # 10 mm, then 6 mm
        self.assertEqual(pairs.legs(found[:1]), [])
        # nets that do not have the same number of ends are no pair of legs
        odd = board_of([("U1", 12.0, 15.0, "F.Cu", [(1, 0.0, -0.25, 1.0, 0.3, "A"), (2, 0.0, 0.25, 1.0, 0.3, "B")]),
                        ("D1", 16.0, 15.0, "F.Cu", [(1, 0.0, -0.8, 0.4, 0.6, "A")]),
                        ("J1", 18.0, 15.0, "F.Cu", [(1, 0.0, -0.5, 0.6, 0.6, "A"), (2, 0.0, 0.5, 0.6, 0.6, "B")])], name="odd")
        self.assertEqual(pairs.stations(a_router(odd), NO_PAD_TAKES_IT), [])


class InLegs(unittest.TestCase):
    def lay(self, board, switches: str, pair=None):
        rules = {"nets": {}, "pairs": [dict(pair or NO_PAD_TAKES_IT)]}
        with tried(switches):
            return confined(board, Rules(board, None, None), rules, {"nets": {}}, None, keep_in=HUB_AREA)

    def test_a_pair_with_a_part_in_each_line_is_laid_as_a_pair_leg_by_leg(self):
        board = hub_scene()
        result = self.lay(board, BOTH)
        for net in ("A", "B"):
            self.assertEqual(result["nets"][net], {"connections": 2, "joined": 2, "open": 0}, result["open"])
        self.assertEqual(len(result["pairs"]), 1)
        entry = result["pairs"][0]
        self.assertEqual((entry["laid_as"], entry["width_mm"], entry["gap_mm"], entry["as_nets"]),
                         ("the width of its net class", 0.2, 0.2, []))
        self.assertEqual([(station["p"], station["n"]) for station in entry["stations"]],
                         [(["U1.1"], ["U1.2"]), (["D1.1"], ["D2.1"]), (["J1.1"], ["J1.2"])])
        self.assertEqual([(leg["between"], leg["p"], leg["length_mm"]) for leg in entry["legs"]],
                         [(["U1.1", "D1.1"], "pair", 10.0), (["D1.1", "J1.1"], "pair", 6.0)])
        self.assertEqual(entry["legs"][0]["n"], "beside")                               # the long leg: N lies beside P
        self.assertIn(entry["legs"][1]["n"], ("beside", "free"))
        self.assertEqual({track.width for track in board.tracks if track.net in ("A", "B")}, {0.2})
        self.assertEqual(result["closed_by_rule"], [])                                  # (no crystal on this board)
        # ... BESIDE: in the middle of the long leg - more than 2 mm from its two ends, where N is free to leave the
        # pair - every piece of N lies within the corridor of P (width + gap + a few cells), and never nearer than
        # the clearance lets it
        first = unary_union(lines_of(board, "A"))
        # (v1's corridor is a SQUARE of width + gap + a few cells round the points of P: across a slanting piece its
        #  corner reaches 1.414 times as far)
        corridor = (0.2 + 0.2 + critical.PAIR_CORRIDOR_CELLS * float(result["grid_mm"])) * 2 ** 0.5 + float(result["grid_mm"])
        middle = box(14.5, 11.0, 19.5, 19.0)
        seen = 0
        for line in lines_of(board, "B"):
            inside = line.intersection(middle)
            if inside.is_empty or inside.length < 1e-6:
                continue
            for share in (0.0, 0.25, 0.5, 0.75, 1.0):
                point = inside.interpolate(share, normalized=True)
                seen += 1
                self.assertLessEqual(first.distance(point), corridor + 1e-6, (point.x, point.y))
                self.assertGreaterEqual(first.distance(point), 0.2 + 0.2 - 1e-4, (point.x, point.y))       # width + clearance, centre to centre
        self.assertGreater(seen, 0)

    def test_with_the_switch_off_the_pair_is_what_it_was(self):
        board = hub_scene("off")
        result = self.lay(board, CONFINED)
        self.assertNotIn("pairs", result)
        self.assertNotIn("closed_by_rule", result)
        self.assertGreaterEqual(result["nets"]["A"]["open"] + result["nets"]["B"]["open"], 1, result["nets"])       # 2.2 mm ends on no pad

    def test_a_pair_without_a_part_in_its_lines_is_laid_by_v1s_routine_the_same_copper_with_the_switch_as_without(self):
        laid = {}
        for switches in (CONFINED, BOTH):
            board = scenes.tiny_board([("P1", 12, 13, "A"), ("P2", 18, 13, "A"), ("P3", 12, 17, "B"), ("P4", 18, 17, "B")], "plain")
            pair = {"p": "A", "n": "B", "width_mm": 0.2, "gap_mm": 0.2, "layer": "F.Cu"}
            rules = {"nets": {}, "pairs": [pair]}
            with tried(switches):
                result = confined(board, Rules(board, None, None), rules, {"nets": {}}, None, keep_in=scenes.AREA)
            self.assertEqual((result["totals"]["joined"], result["totals"]["open"]), (2, 0))
            laid[switches] = (scenes.as_rows(board.tracks), sorted((via.net, via.x, via.y) for via in board.vias))
            if switches == BOTH:
                entry = result["pairs"][0]
                self.assertEqual((entry["laid_as"], len(entry["stations"]), entry["legs"], entry["as_nets"]), ("its solution", 2, [], []))
        self.assertEqual(laid[BOTH], laid[CONFINED])


class OneMoreTryNeverInstead(unittest.TestCase):
    """D-077: in an area's round the pair in legs is a try of the proof - only inside `pairs.routing()`."""

    def test_outside_the_try_the_round_is_the_plain_one_whatever_the_switch_says(self):
        laid, results = {}, {}
        for name, switches in (("off", CONFINED), ("on", BOTH)):
            board = hub_scene(f"plain_{name}")
            rules = {"nets": {}, "pairs": [dict(NO_PAD_TAKES_IT)]}
            with tried(switches, inside=False):
                self.assertFalse(pairs.in_a_try())
                results[name] = confined(board, Rules(board, None, None), rules, {"nets": {}}, None, keep_in=HUB_AREA)
            laid[name] = (scenes.as_rows(board.tracks), sorted((via.net, via.x, via.y) for via in board.vias))
        self.assertEqual(laid["on"], laid["off"])                                       # the same copper: v1's routine
        self.assertNotIn("pairs", results["on"])
        self.assertNotIn("closed_by_rule", results["on"])
        self.assertEqual(results["on"]["pair_lines"], [["A", "B"]])                     # ... and what the try can be asked for
        self.assertNotIn("pair_lines", results["off"])                                  # (with the switch off: the result of today)
        self.assertEqual(results["on"]["nets"], results["off"]["nets"])
        asked = pairs.asks(results["on"])                                               # the rows v1's routine left open
        self.assertEqual(len(asked), results["on"]["nets"]["A"]["open"] + results["on"]["nets"]["B"]["open"])
        self.assertTrue(asked and all(row.split(":")[0] in ("A", "B") for row in asked), asked)
        self.assertEqual(pairs.asks(results["off"]), [])

    def test_what_the_try_is_asked_for(self):
        result = {"pair_lines": [["A", "B"]],
                  "open": [{"net": "A", "ends": ["U1.1", "D1.1"], "reason": "ends_free_no_path"},
                           {"net": "B", "ends": ["P2.1", "J1.2"], "reason": pairs.RULED},          # closed by a rule: no try closes it
                           {"net": "C", "ends": ["D1.2", "D2.2"], "reason": "ends_free_no_path"}]}   # no line of a pair
        self.assertEqual(pairs.asks(result), ["A: U1.1 - D1.1"])
        self.assertEqual(pairs.asks(dict(result, pair_lines=[])), [])
        self.assertEqual(pairs.asks({"open": result["open"]}), [])
        self.assertEqual((pairs.asks({}), pairs.asks(None)), ([], []))
        self.assertEqual((pairs.TRY, pairs.RULED), ("pair_legs", "placement_infeasible"))

    def test_the_try_is_on_inside_routing_with_its_switch_and_nowhere_else(self):
        with mock.patch.dict(os.environ, {"PCBX_TRY": BOTH}):
            self.assertFalse(pairs.in_a_try())
            with pairs.routing():
                self.assertTrue(pairs.in_a_try())
                with pairs.routing():
                    self.assertTrue(pairs.in_a_try())
                self.assertTrue(pairs.in_a_try())
            self.assertFalse(pairs.in_a_try())
            with self.assertRaises(RuntimeError):
                with pairs.routing():
                    raise RuntimeError("a round that fails")
            self.assertFalse(pairs.in_a_try())                                          # ... also after a round that failed
        with tried(CONFINED), pairs.routing():
            self.assertFalse(pairs.in_a_try())                                          # the switch is asked too


class ASecondChanceTurnsThePairRound(unittest.TestCase):
    PAIR = {"p": "A", "n": "B", "width_mm": 0.2, "gap_mm": 0.2, "layer": "F.Cu"}

    def laid(self, switches: str, first):
        """pcbx.route.confined._lay for the pair's step, as `_step` calls it -> (the nets it names, what the pair routine
        of this task was handed, what v1's was handed)."""
        router, pours = mock.Mock(fast_nets=[]), mock.Mock()
        with tried(switches), mock.patch.object(pairs, "route_in_legs", return_value=[]) as in_legs, \
                mock.patch.object(critical, "route_pair", return_value=[]) as plain:
            nets = confined_module._lay(router, pours, "pair", dict(self.PAIR), {"nets": {}}, {}, first)
        return nets, (in_legs.call_args[0][1] if in_legs.called else None), (plain.call_args[0][1] if plain.called else None)

    def test_the_line_that_stayed_open_leads(self):
        nets, in_legs, plain = self.laid(BOTH, "B")
        self.assertEqual(nets, ["A", "B"])                                              # the step's nets, as the order has them
        self.assertEqual((in_legs["p"], in_legs["n"]), ("B", "A"))
        self.assertEqual({key: in_legs[key] for key in ("width_mm", "gap_mm", "layer")}, {"width_mm": 0.2, "gap_mm": 0.2, "layer": "F.Cu"})
        self.assertIsNone(plain)

    def test_without_such_a_net_and_with_the_first_line_named_the_pair_is_laid_as_it_is(self):
        for first in (None, "A", "another net"):
            nets, in_legs, plain = self.laid(BOTH, first)
            self.assertEqual((nets, in_legs["p"], in_legs["n"], plain), (["A", "B"], "A", "B", None), first)

    def test_with_the_switch_off_v1s_routine_gets_the_pair_as_it_is(self):
        nets, in_legs, plain = self.laid(CONFINED, "B")
        self.assertIsNone(in_legs)
        self.assertEqual((nets, plain["p"], plain["n"]), (["A", "B"], "A", "B"))

    def test_a_pair_laid_twice_is_told_once_as_it_was_laid_last(self):
        router = types.SimpleNamespace(pair_reports=[{"p": "A", "n": "B", "legs": ["the first time"]}, {"p": "C", "n": "D", "legs": []},
                                                     {"p": "B", "n": "A", "legs": ["turned round"]}])
        self.assertEqual([(entry["p"], entry["n"], entry["legs"]) for entry in pairs.report(router)],
                         [("B", "A", ["turned round"]), ("C", "D", [])])


class ClosedByTheRule(unittest.TestCase):
    def crystal_scene(self, name: str = "crystal") -> Board:
        """Y1 on the front in the middle of the board (its pads on C); net A has a pad left of it, one right of it - and
        one on the BACK of the board straight under it: a pad of another net inside the crystal's keep-out (the board
        has no ground plane: the rule counts both layers)."""
        return board_of([
            ("Y1", 15.0, 15.0, "F.Cu", [(1, -0.6, 0.0, 0.6, 0.6, "C"), (2, 0.6, 0.0, 0.6, 0.6, "C")]),
            ("P1", 12.0, 15.0, "F.Cu", [(1, 0.0, 0.0, 0.6, 0.6, "A")]),
            ("P2", 15.0, 15.0, "B.Cu", [(1, 0.0, 0.0, 0.6, 0.6, "A")]),
            ("P3", 18.0, 15.0, "F.Cu", [(1, 0.0, 0.0, 0.6, 0.6, "A")]),
        ], name=name)

    CLASSES = {"nets": {}, "crystals": [{"ref": "Y1", "nets": ["C"]}]}

    def test_a_pad_under_a_crystal_is_held_back_and_its_connection_is_reported_with_the_rules_sentence(self):
        board = self.crystal_scene()
        with tried(BOTH):
            result = confined(board, Rules(board, None, None), {"nets": {}}, dict(self.CLASSES), None, keep_in=scenes.AREA)
        self.assertEqual(result["closed_by_rule"], [{"net": "A", "pad": "P2.1", "crystal": "Y1", "said": SENTENCE}])
        self.assertEqual(result["nets"]["A"], {"connections": 2, "joined": 1, "open": 1})                  # open in the count
        rows = [row for row in result["open"] if row["net"] == "A"]
        self.assertEqual([(row["said"], row["reason"], "P2.1" in row["ends"]) for row in rows],
                         [(SENTENCE, "placement_infeasible", True)])              # (the row of the plain round: ONE COUNT)
        # the rest of the net is joined - round the crystal: no piece of A lies in the courtyard grown by 0.2 mm
        keep_out = board.fp("Y1").courtyard().buffer(0.2)
        self.assertTrue(lines_of(board, "A"))
        for line in lines_of(board, "A"):
            self.assertLess(line.intersection(keep_out).length, 1e-6)
        self.assertEqual(result["nets"]["C"]["open"], 0)                                 # the crystal's own net lies under it

    def test_the_rows_of_the_try_count_connections_as_the_plain_round_does(self):
        """CHECKER-2 on the first record (2026-12-08, area h743_memory: the same bytes of copper, 16 failing rows plain
        and 19 in the try): held PADS were counted, not connections. A connection BOTH of whose ends the rule closes is
        ONE row, and two pads of one part that lie on each other - nothing to be joined - have none: for the same
        copper the rows and the counts of the try are those of the plain round."""
        results, laid = {}, {}
        for name, inside in (("plain", False), ("try", True)):
            board = board_of([
                ("Y1", 15.0, 15.0, "F.Cu", [(1, -0.6, 0.0, 0.6, 0.6, "C"), (2, 0.6, 0.0, 0.6, 0.6, "C")]),
                ("P1", 12.0, 15.0, "F.Cu", [(1, 0.0, 0.0, 0.6, 0.6, "A")]),
                ("P3", 18.0, 15.0, "F.Cu", [(1, 0.0, 0.0, 0.6, 0.6, "A")]),
                ("Q1", 14.6, 14.9, "B.Cu", [(1, 0.0, 0.0, 0.3, 0.2, "B")]),              # both ends of B stand under Y1 ...
                ("Q2", 15.4, 14.9, "B.Cu", [(1, 0.0, 0.0, 0.3, 0.2, "B")]),
                ("Q3", 15.0, 15.3, "B.Cu", [(5, 0.0, 0.0, 0.3, 0.2, "WALL"), (5, 0.05, 0.0, 0.3, 0.2, "WALL")]),   # ... two pads '5' on each other
            ], name=f"count_{name}")
            with tried(BOTH, inside=inside):
                results[name] = confined(board, Rules(board, None, None), {"nets": {}}, dict(self.CLASSES), None, keep_in=scenes.AREA)
            laid[name] = (scenes.as_rows(board.tracks), sorted((via.net, via.x, via.y) for via in board.vias))
        self.assertEqual(laid["try"], laid["plain"])                                    # the same copper ...
        for key in ("open", "nets", "totals", "closed_by_rule"):                        # ... the same rows and counts
            self.assertEqual(results["try"][key], results["plain"][key], key)
        rows = results["try"]["open"]
        self.assertEqual([(row["net"], sorted(row["ends"]), row["reason"]) for row in rows], [("B", ["Q1.1", "Q2.1"], "placement_infeasible")])
        self.assertEqual(rows[0]["said"].count("closed by HR-SI-06"), 2)               # the sentence of each end
        self.assertEqual(results["try"]["nets"]["B"], {"connections": 1, "joined": 0, "open": 1})
        self.assertEqual(results["try"]["nets"]["WALL"], {"connections": 0, "joined": 0, "open": 0})
        self.assertEqual(sorted({row["pad"] for row in results["try"]["closed_by_rule"]}), ["Q1.1", "Q2.1", "Q3.5"])
        self.assertEqual(results["try"]["nets"]["A"]["open"], 0)                        # (the net beside the crystal is joined)

    def test_without_the_pair_switch_the_open_connection_says_the_rule_and_no_copper_changes(self):
        """B-317 (a fix, no switch): the row that said `no path` says the rule; the board is what it is where the pad is
        not named at all."""
        laid = {}
        for named in (True, False):
            board = self.crystal_scene("said" if named else "not_named")
            with tried(CONFINED), mock.patch.object(pairs, "closed_pads", wraps=pairs.closed_pads if named else (lambda *a, **k: [])):
                result = confined(board, Rules(board, None, None), {"nets": {}}, dict(self.CLASSES), None, keep_in=scenes.AREA)
            laid[named] = (scenes.as_rows(board.tracks), sorted((via.net, via.x, via.y) for via in board.vias))
            self.assertEqual(result["nets"]["A"], {"connections": 2, "joined": 1, "open": 1})
            self.assertNotIn("pairs", result)                                           # (the key of B-311: only with its switch)
            rows = [row for row in result["open"] if row["net"] == "A"]
            self.assertEqual(len(rows), 1)
            self.assertIn("P2.1", rows[0]["ends"])
            if named:
                self.assertEqual(result["closed_by_rule"], [{"net": "A", "pad": "P2.1", "crystal": "Y1", "said": SENTENCE}])
                self.assertEqual((rows[0]["said"], rows[0]["reason"], rows[0]["hemmed_by"], rows[0]["at"]),
                                 (SENTENCE, "placement_infeasible", [], None))
            else:
                self.assertNotIn("closed_by_rule", result)                              # (named only where a pad is closed)
                self.assertIn("no path", rows[0]["said"])
        self.assertEqual(laid[True], laid[False])                                       # NO COPPER CHANGES
        self.assertTrue(laid[True][0])

    def test_a_full_runs_open_row_says_the_rule_too(self):
        """pcbx.route.recovery.open_rows (open_nets.csv of `pcbx route`): the connection that ends on the pad under the
        crystal carries the sentence and the class placement_infeasible; the pad BESIDE the crystal does not."""
        from pcbx.route import recovery
        board = self.crystal_scene("stage")
        router = a_router(board)
        router.keep_out_crystals(self.CLASSES)
        rows = pairs.closed_pads(router, self.CLASSES)
        self.assertEqual([(row["net"], row["pad"], row["said"]) for row in rows], [("A", "P2.1", SENTENCE)])
        self.assertEqual(router.held.get("A"), None)                                    # found, not held: the search is what it was
        pairs.say_closed(router, rows)
        self.assertEqual(router.closed_by_rule, {"A": {"P2.1": SENTENCE}})
        self.assertEqual(pairs.ruled(router, "A", ["P1.1", "P2.1"]), SENTENCE)
        self.assertIsNone(pairs.ruled(router, "A", ["P1.1", "P3.1"]))                   # beside the crystal
        self.assertIsNone(pairs.ruled(router, "C", ["Y1.1", "Y1.2"]))
        other = SENTENCE.replace("P2.1", "P1.1")                                        # BOTH ends closed: each sentence, in the
        both = {"closed_by_rule": {"A": {"P2.1": SENTENCE, "P1.1": other}}}             # order of the ends (A-115's rows)
        self.assertNotEqual(other, SENTENCE)
        self.assertEqual(pairs.ruled(types.SimpleNamespace(**both), "A", ["P1.1", "P2.1"]), other + "; " + SENTENCE)
        self.assertEqual(pairs.ruled(types.SimpleNamespace(**both), "A", ["P2.1", "P1.1"]), SENTENCE + "; " + other)
        router.route_net("A")
        opened = [row for row in recovery.open_rows(router, {"nets": {}}) if row["net"] == "A"]
        self.assertEqual(len(opened), 1)
        self.assertIn("P2.1", (opened[0]["end_a"], opened[0]["end_b"]))
        self.assertEqual((opened[0]["blocker"], opened[0]["blocker_class"]), (SENTENCE, "placement_infeasible"))
        first_end = opened[0]["end_a"] if opened[0]["end_b"] == "P2.1" else opened[0]["end_b"]      # the row's other end closed
        router.closed_by_rule["A"][first_end] = other                                   # too: both sentences, in the row's order
        twice = [row for row in recovery.open_rows(router, {"nets": {}}) if row["net"] == "A"][0]
        self.assertEqual(twice["blocker"], "; ".join(other if end == first_end else SENTENCE for end in (twice["end_a"], twice["end_b"])))
        self.assertEqual(twice["blocker_class"], "placement_infeasible")
        del router.closed_by_rule["A"][first_end]
        plain = a_router(self.crystal_scene("stage_plain"))                             # the same run without the pad named
        plain.keep_out_crystals(self.CLASSES)
        plain.route_net("A")
        before = [row for row in recovery.open_rows(plain, {"nets": {}}) if row["net"] == "A"]
        self.assertEqual(len(before), 1)
        self.assertIn("no path", before[0]["blocker"])
        self.assertEqual(scenes.as_rows(router.board.tracks), scenes.as_rows(plain.board.tracks))      # the same copper

    def test_which_pad_is_closed_and_by_which_sentence(self):
        board = self.crystal_scene("which")
        router = a_router(board)
        keep_outs = pairs.crystal_keep_outs(router, self.CLASSES)
        self.assertEqual([(entry["ref"], entry["layers"], sorted(entry["allowed"])) for entry in keep_outs],
                         [("Y1", ["F.Cu", "B.Cu"], ["", "C"])])
        pad = {pad.name: pad for footprint in board.footprints for pad in footprint.pads}
        self.assertEqual(pairs.closed_by_a_crystal(pad["P2.1"], keep_outs), (SENTENCE, "Y1"))
        self.assertIsNone(pairs.closed_by_a_crystal(pad["P1.1"], keep_outs))             # outside
        self.assertIsNone(pairs.closed_by_a_crystal(pad["Y1.1"], keep_outs))             # the crystal's own net
        # a layer the rule does not count (a ground plane between): closed by the router's own keep-out, said as that
        front_only = [dict(keep_outs[0], layers=["F.Cu"])]
        said, crystal = pairs.closed_by_a_crystal(pad["P2.1"], front_only)
        self.assertEqual(crystal, "Y1")
        self.assertTrue(said.startswith("closed under Y1: pad P2.1 stands under it on B.Cu"), said)
        self.assertIn("HR-SI-06 itself counts F.Cu", said)
        # held: nothing starts from the pad or arrives at it, and a pad that is held already keeps its own reason
        rows = pairs.hold_under_crystals(router, self.CLASSES)
        self.assertEqual([(row["net"], row["pad"]) for row in rows], [("A", "P2.1")])
        self.assertEqual(router.held["A"], {"P2.1": SENTENCE})
        self.assertEqual(pairs.hold_under_crystals(router, self.CLASSES), [])
        self.assertEqual(sorted(pad.name for group in router.groups("A") for pad in group["pads"]), ["P1.1", "P3.1"])
