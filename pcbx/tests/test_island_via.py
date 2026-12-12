"""Tests of task C-609 (v1's B-355; behind the switch V2-ISLAND-VIA): A PIECE OF POUR THAT HANGS ON ONE PAD GETS A VIA OF
ITS NET - pcbx.route.islands.join_pad, asked by pcbx.route.run._spoke_the_rest where KiCad says of a starved thermal
relief that its spokes are 'connected to isolated island'.

    python -m unittest pcbx.tests.test_island_via

KiCad calls a pad starved whose spokes end on a piece of its pour that nothing else holds; a track onto that piece
joins it to nothing more, so the manual spoke of the last stage is no cure and the pad was left with one line in the
log. What a designer does is ONE via of the net inside that piece, onto the net's copper on another layer. Measured
by hand on the floor's published boards (2026-12-07, work/BUILDER-C/research/c609_measurement.md):
public_devobordo.route J5.8 and aioc.place J2.5 - KiCad's finding gone, nothing new, every hard rule of the judge
passes, the rows' one DRC error gone.

Without KiCad.
* THE VIA (classes ThePieceOnOnePad, WhereNoViaStands, TheJudgesWord): a two-layer board written with its fills - the
  through-hole pad J1.1 of net G, whose spokes on B.Cu end on a piece of G's pour that only this pad touches, and G's
  pour on F.Cu, held by the pad C1.1 -, the real Router, the real exact check and transactions: the piece gets ONE
  via with its whole land on it and on the pour above; nothing else of the board is touched; where the piece lies
  under copper of another net, where the net has no copper on another layer that something else holds, where another
  pad holds the piece as well - no via, and the reason; the judge's own reading of the net (a stand-in for
  pcbx.route.power.small_for_the_judge) asks its count and it is laid in the piece - or the via goes again; no
  track of the net pays for the via.
* THE DECISION (class TheLastStageAsksForIt): pcbx.route.run._spoke_the_rest with stand-ins for KiCad's report, for
  pcbx.place.mend and for the judgement (as pcbx/tests/test_route_spokes_rest.py tests that step): with the switch
  off the pad is left as before and the switch is the only thing that was asked; with it on the pad gets its via
  inside the step's own mark, the ONE judgement is asked and decides - kept where the judge accepts the board and
  KiCad counts fewer starved reliefs, gone again with the reason where it does not; where no via stands the exit is
  as before, WITH its line; a starved pad that is no island is answered with a manual spoke as before and the switch
  is not even asked.
"""
import json
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import shapely

from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import islands
from pcbx.route import power as power_module
from pcbx.route import run as route_run
from pcbx.route.core import Router

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder-c" / f"test_island_via_{uuid.uuid4().hex[:8]}"
ZONE = "00000000-0000-4000-8000-00000000c609"
PIECE = (20.5, 19.0, 24.0, 21.0)                  # the piece of G's pour on B.Cu that J1.1 alone holds: its spokes end on it
ISLAND = "Thermal relief connection to zone incomplete (layer B.Cu; 4 spokes connected to isolated island)"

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
	(net 1 "G")
	(net 2 "S")
"""


def setUpModule():
    TMP.mkdir(parents=True, exist_ok=True)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def footprint(ref: str, x: float, y: float, pad_text: str, number: int, layer: str = "F.Cu") -> str:
    tail = f"{number:02d}"
    return f"""	(footprint "T:P" (layer "{layer}") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -4 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 4 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		{pad_text.replace("UUID", f"00000000-0000-4000-8000-0000000003{tail}")}
	)
"""


def through(ref: str, x: float, y: float, net: str, number: int) -> str:
    code = {"G": 1, "S": 2}[net]
    return footprint(ref, x, y, f'(attr through_hole)\n\t\t(pad "1" thru_hole circle (at 0 0) (size 1.7 1.7) (drill 1.0) '
                                f'(layers "*.Cu" "*.Mask") (net {code} "{net}") (uuid "UUID"))', number)


def smd(ref: str, x: float, y: float, width: float, height: float, net: str, number: int, layer: str = "F.Cu") -> str:
    code = {"G": 1, "S": 2}[net]
    return footprint(ref, x, y, f'(attr smd)\n\t\t(pad "1" smd rect (at 0 0) (size {width} {height}) (layers "{layer}") '
                                f'(net {code} "{net}") (uuid "UUID"))', number, layer)


def points(box) -> str:
    x0, y0, x1, y1 = box
    return f"(xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1})"


def board_with(more: str = "", front=((11, 11, 29, 29),), back=(PIECE, (11, 11, 29, 16)), name: str = "piece") -> Path:
    """A 20 x 20 mm two-layer board (corner 10, 10): the through-hole pad J1.1 of net G at 20, 20; the pad C1.1 of G on
    F.Cu at 13, 13; a pad of net S far from both; ONE zone of G on both layers, written with its fills - `front` on
    F.Cu (the whole pour: C1.1 holds it), `back` on B.Cu (the piece at J1.1 that only J1.1 touches, and a strip far
    from it) - and `more` footprints."""
    text = HEAD + through("J1", 20, 20, "G", 1) + smd("C1", 13, 13, 1.0, 1.0, "G", 2) + smd("R1", 27, 27, 0.6, 0.6, "S", 3) + more
    text += f"""	(zone (net 1) (net_name "G") (layers "F.Cu" "B.Cu") (uuid "{ZONE}") (hatch edge 0.5)
		(connect_pads (clearance 0.2)) (min_thickness 0.2) (filled_areas_thickness no)
		(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3))
		(polygon (pts {points((11, 11, 29, 29))}))
"""
    for layer, boxes in (("F.Cu", front), ("B.Cu", back)):
        for box in boxes:
            text += f'		(filled_polygon (layer "{layer}") (pts {points(box)}))\n'
    text += """	)
	(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "piece.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    return path


def on(path: Path):
    """-> (the run's router on the board, the board as KiCad filled it - here the same file -, its pad J1.1)."""
    board = Board.load(path)
    board.seed_uuids(0)
    router = Router(board, Rules(board, None, None))
    filled = Board.load(path)
    pad = next(one for part in filled.footprints for one in part.pads if one.name == "J1.1")
    return router, filled, pad


def land_of(via):
    return shapely.Point(via.x, via.y).buffer(via.size / 2.0)


class ThePieceOnOnePad(unittest.TestCase):
    def test_the_piece_that_hangs_on_the_pad_alone_gets_one_via_onto_the_pour_above(self):
        router, filled, pad = on(board_with())
        told = islands.join_pad(router, filled, pad, "B.Cu")
        self.assertEqual((told["pieces"], len(told["vias"]), told["why"]), (1, 1, ""))
        via = told["vias"][0]
        self.assertIs(router.board.vias[0], via)                          # laid on the run's board, as copper of this run
        self.assertIs(router.laid[0], via)
        self.assertEqual((via.net, len(router.board.vias), len(router.board.tracks)), ("G", 1, 0))
        self.assertTrue(shapely.box(*PIECE).contains(land_of(via)), (via.x, via.y))      # its whole land on the piece
        self.assertEqual(told["at"], [[round(via.x, 4), round(via.y, 4)]])
        self.assertEqual((told["size"], told["drill"]), (float(via.size), float(via.drill)))
        hole = shapely.Point(via.x, via.y).buffer(via.drill / 2.0)                      # ... and clear of the pad's own drill
        self.assertGreater(hole.distance(shapely.Point(20, 20).buffer(0.5)), 0.2)
        self.assertEqual(len(filled.vias), 0, "the board KiCad filled is only read")

    def test_the_view_counts_what_this_pad_alone_holds_as_loose_and_nothing_else(self):
        router, filled, pad = on(board_with())
        usual = islands._Net(router, "G")                                # as `tie` sees the net: the pad holds its piece
        self.assertEqual([round(piece.area, 3) for piece in islands._pieces(usual.loose["B.Cu"])], [90.0])     # the far strip alone
        alone = islands._PadAlone(filled, router.layers, "G", pad)
        self.assertEqual(sorted(round(piece.area, 3) for piece in islands._pieces(alone.loose["B.Cu"])), [7.0, 90.0])
        self.assertTrue(alone.loose["F.Cu"].is_empty, "the pour on F.Cu is held by C1.1")
        self.assertFalse(alone.held["F.Cu"].is_empty)

    def test_the_same_board_gives_the_same_via(self):
        first, second = on(board_with()), on(board_with())
        one, two = islands.join_pad(*first, "B.Cu"), islands.join_pad(*second, "B.Cu")
        self.assertEqual(one["at"], two["at"])


class WhereNoViaStands(unittest.TestCase):
    def left(self, router, filled, pad):
        told = islands.join_pad(router, filled, pad, "B.Cu")
        self.assertEqual((told["vias"], told["at"]), ([], []))
        self.assertEqual((router.laid, len(router.board.vias), len(router.board.tracks)), ([], 0, 0))       # the board that came
        return told

    def test_under_copper_of_another_net_no_via_stands(self):
        over = smd("R2", 22.25, 20.0, 5.0, 3.6, "S", 4)                   # a pad of net S on F.Cu, over the whole piece
        told = self.left(*on(board_with(over, name="under")))
        self.assertEqual(told["pieces"], 1)
        self.assertTrue(told["why"].startswith("no place for a via of its net with its land on a piece of the pour that hangs on "
                                               "the pad alone and on copper of the net on another layer"), told["why"])

    def test_without_copper_of_the_net_on_another_layer_no_via_stands(self):
        told = self.left(*on(board_with(front=(), name="bare")))        # no fill on F.Cu: nothing to join the piece to
        self.assertEqual(told["pieces"], 1)
        self.assertIn("no place for a via of its net", told["why"])

    def test_a_piece_that_another_pad_holds_as_well_is_not_the_pads_own(self):
        beside = smd("C2", 23.5, 20.0, 1.0, 1.0, "G", 4, layer="B.Cu")  # a pad of G on B.Cu, on the same piece
        told = self.left(*on(board_with(beside, name="held")))
        self.assertEqual(told["pieces"], 0)
        self.assertEqual(told["why"], "no piece of its pour at the pad hangs on this pad alone: other copper of the net holds them")

    def test_a_pad_without_a_pour_on_that_layer_is_left(self):
        router, filled, pad = on(board_with(name="other"))
        told = islands.join_pad(router, filled, next(one for part in filled.footprints for one in part.pads if one.name == "C1.1"), "B.Cu")
        self.assertEqual((told["vias"], told["pieces"]), ([], 0))
        self.assertEqual(told["why"], "the pad has no copper on B.Cu, or its net no pour there")
        self.assertEqual(router.laid, [])


class TheJudgesWord(unittest.TestCase):
    """HR-PWR-01 reads E11 on new copper: where the via is the only way between the pad and the rest the judge wants
    the count of the current it reads there. The reading is pcbx.route.power.small_for_the_judge's; here a stand-in."""

    @staticmethod
    def asking(needs: int):
        def reading(router, net, items=None):
            vias = [via for via in router.board.vias if via.net == net]
            fresh = [via for via in vias if any(via is item for item in (items or []))]
            if fresh and len(vias) < needs:
                return [{"kind": "vias", "items": fresh, "all": len(vias), "amps": 24.7, "why": "the only way", "needs": needs}]
            return []
        return reading

    def test_the_count_the_judge_asks_is_laid_in_the_piece(self):
        router, filled, pad = on(board_with(name="count"))
        with mock.patch.object(power_module, "small_for_the_judge", self.asking(3)):
            told = islands.join_pad(router, filled, pad, "B.Cu")
        self.assertEqual((len(told["vias"]), len(router.board.vias), len(router.laid), told["why"]), (3, 3, 3, ""))
        for via in router.board.vias:
            self.assertTrue(shapely.box(*PIECE).buffer(1e-6).contains(land_of(via)), (via.x, via.y))
        self.assertEqual(len(told["at"]), 3)

    def test_where_the_count_does_not_fit_the_via_goes_again(self):
        router, filled, pad = on(board_with(name="short"))
        with mock.patch.object(power_module, "small_for_the_judge", self.asking(5000)):
            told = islands.join_pad(router, filled, pad, "B.Cu")
        self.assertEqual((told["vias"], told["at"], router.laid, len(router.board.vias)), ([], [], [], 0))
        self.assertIn("24.7 A", told["why"])
        self.assertIn("5000 are needed", told["why"])

    def test_no_track_of_the_net_pays_for_the_via(self):
        router, filled, pad = on(board_with(name="track"))
        own = router.parameters("G")
        router.rules_json["nets"]["G"] = {"amps": 5.0, "width_mm": dict(zip(router.layers, own["widths"])),
                                          "via": {"diameter": own["via"][0], "drill": own["via"][1]}}

        def reading(a_router, net, items=None):                           # a track is refused only with the via on the board
            if items is None and any(via.net == net for via in a_router.board.vias):
                return [{"kind": "track", "item": SimpleNamespace(uuid="a-track-of-G"), "amps": 5.0, "why": "mesh", "needs": 1.0}]
            return []

        with mock.patch.object(power_module, "small_for_the_judge", reading):
            told = islands.join_pad(router, filled, pad, "B.Cu")
        self.assertEqual((told["vias"], router.laid, len(router.board.vias)), ([], [], 0))
        self.assertIn("the judge would refuse 1 track piece(s) of the net it takes without it", told["why"])
        self.assertIn("N-011", told["why"])


# ======================================================================================= the decision of the last stage
def verdict(ok: bool, starved: int, unconnected=35, **more) -> dict:
    by_type = dict(more)
    if starved:
        by_type["starved_thermal"] = starved
    return {"ok": ok, "breaks": [], "drc": {"after": {"errors": sum(by_type.values()), "errors_by_type": by_type, "unconnected": unconnected}},
            "after_report": str(TMP / "report.json"), "after_filled_board": str(TMP / "filled.kicad_pcb")}


class TheLastStageAsksForIt(unittest.TestCase):
    """pcbx.route.run._spoke_the_rest on a board the judge accepted with ONE starved relief left: J5.8 of GND on B.Cu.
    KiCad's report, pcbx.place.mend, the via itself (pcbx.route.islands.join_pad) and the judgement are stand-ins."""

    def setUp(self):
        self.switches = {"L-734"}                                         # kept: every pad that is left is named with its reason
        asked = mock.patch("pcbx.improve.on", side_effect=lambda change: change in self.switches)
        self.asked = asked.start()
        self.addCleanup(asked.stop)
        self.report(ISLAND)
        self.run = mock.Mock()
        self.run.time_left.return_value = 500.0
        self.router = mock.Mock()
        self.router.rules_json = {"nets": {"GND": {"amps": 0.5}}}
        self.router._problems.return_value = []
        self.board = mock.Mock()
        self.state = {"asked": 2}
        pad = self.pad = mock.Mock()
        pad.name, pad.net = "J5.8", "GND"
        self.found = {"how": "to a pad", "to": "C14.2",
                      "pieces": [{"kind": "track", "net": "GND", "layer": "B.Cu", "start": (1.0, 1.0), "end": (2.0, 1.0), "width": 0.3}]}
        spokes = mock.Mock()
        spokes.mend.side_effect = lambda *_arguments, **_named: self.found
        transaction = mock.Mock()
        transaction.commit.return_value = [object()]
        self.via = SimpleNamespace(x=55.7622, y=64.9803, size=0.6, drill=0.3, net="GND")
        self.told = {"vias": [self.via], "pieces": 4, "size": 0.6, "drill": 0.3, "at": [[55.7622, 64.9803]], "why": ""}
        patches = [mock.patch("pcbx.place.mend.Spokes", return_value=spokes),
                   mock.patch("pcbx.place.mend.starved_pad", return_value=(pad, "B.Cu", "z")),
                   mock.patch("pcbx.route.core.Transaction", return_value=transaction),
                   mock.patch.object(route_run.Board, "load", return_value=mock.Mock()),
                   mock.patch.object(route_run.ripup_module, "refresh"),
                   mock.patch("pcbx.route.islands.join_pad", side_effect=lambda *_arguments: self.told)]
        started = []
        for patch in patches:                                             # each one is stopped again, also where a later one cannot start
            started.append(patch.start())
            self.addCleanup(patch.stop)
        self.spokes, self.starved_pad, self.transaction, self.load, self.refresh, self.join = started

    @staticmethod
    def report(description: str) -> None:
        (TMP / "report.json").write_text(json.dumps({"violations": [
            {"type": "starved_thermal", "severity": "error", "description": description,
             "items": [{"description": "Zone [GND] on F.Cu and B.Cu, priority 0", "uuid": "z"},
                       {"description": "PTH pad 8 [GND] of J5", "uuid": "p"}]}]}), encoding="utf-8")

    def ask(self, again=None, fails: bool = False):
        def judged(*_arguments):
            self.assertTrue(self.state.get("ask_once"))                   # one judgement: nothing mended, nothing taken off
            if fails:
                raise RuntimeError("kicad-cli ended with code 3")
            self.state["asked"] += 1
            return {"verdict": again, "target": "new", "router": self.router, "board": self.board, "longest": 12.0}
        with mock.patch.object(route_run, "_settle", side_effect=judged) as settle:
            result = route_run._spoke_the_rest(self.run, self.router, self.board, mock.Mock(), None, {}, {}, {}, "jlcpcb", (), self.state,
                                               {"verdict": verdict(True, 1), "longest": 12.0})
        self.assertNotIn("ask_once", self.state)
        return result, settle

    def said(self) -> str:
        return " | ".join(str(call.args[0]) for call in self.run.log.call_args_list)

    def switches_asked(self):
        return sorted({call.args[0] for call in self.asked.call_args_list})

    def test_with_the_switch_off_the_pad_is_left_as_before(self):
        result, settle = self.ask()
        self.assertIsNone(result)
        settle.assert_not_called()
        self.join.assert_not_called()
        self.board.undo.assert_not_called()
        island = "its spokes end on an island of its pour - one more track onto that island joins it to nothing more"
        self.assertEqual(self.state["spokes_left"]["without"], [f"J5.8: {island}"])
        self.assertEqual(self.state["spokes_left"]["spokes"], [])
        self.assertIn(f"starved thermal relief of J5.8, as the input brought it: left without a spoke - {island} (KiCad: ", self.said())
        self.assertNotIn("V2-ISLAND-VIA", self.said())
        self.assertIn("V2-ISLAND-VIA", self.switches_asked(), "the switch is asked where such a pad is met")

    def test_with_the_switch_on_the_pad_gets_its_via_and_the_one_judgement_decides(self):
        self.switches.add("V2-ISLAND-VIA")
        result, settle = self.ask(again=verdict(True, 0))
        settle.assert_called_once()
        self.join.assert_called_once()
        self.assertEqual(self.join.call_args.args[0], self.router)        # the run's router lays it ...
        self.assertIs(self.join.call_args.args[1], self.load.return_value)       # ... on what KiCad's fill of the accepted board says
        self.assertEqual(self.join.call_args.args[2:], (self.pad, "B.Cu"))
        self.assertEqual(result["target"], "new")
        self.assertEqual(self.state["spokes"], [{"round": 2, "pads": ["J5.8"], "items": 1, "of_the_input": True}])
        self.assertEqual(self.state["spoked"], {"J5.8"})
        self.board.undo.assert_not_called()
        self.spokes.return_value.mend.assert_not_called()                 # no track is asked for such a pad
        self.transaction.assert_not_called()
        left = self.state["spokes_left"]
        self.assertTrue(left["kept"])
        self.assertEqual((left["errors_before"]["starved_thermal"], left["errors_after"].get("starved_thermal", 0)), (1, 0))
        row = left["spokes"][0]
        self.assertEqual((row["pad"], row["net"], row["layer"], row["tracks"], row["vias"], row["width_mm"], row["read_as"]),
                         ("J5.8", "GND", "B.Cu", 0, 1, 0.6, "a via, no spoke"))
        self.assertEqual(row["how"], "a via of the net at 55.7622, 64.9803 in the piece of its pour that hangs on this pad alone")
        self.assertEqual(left["without"], [])
        self.assertIn("starved thermal relief of J5.8 (GND, B.Cu), as the input brought it: its spokes end on a piece of its pour that "
                      "hangs on this pad alone - 1 via(s) of GND (0.6 / 0.3 mm) at (55.7622, 64.9803) join(s) that piece to the net's "
                      "copper on another layer (V2-ISLAND-VIA)", self.said())

    def test_the_via_goes_again_where_the_judgement_does_not_keep_it(self):
        self.switches.add("V2-ISLAND-VIA")
        cases = (({"again": verdict(False, 0)}, "the judge refuses the board with them"),
                 ({"again": verdict(True, 1)}, "KiCad counts 1 starved thermal relief(s) as before"),
                 ({"again": verdict(True, 0, clearance=1)}, "more errors of clearance"),
                 ({"again": verdict(True, 0, unconnected=36)}, "36 connections are open instead of 35"),
                 ({"fails": True}, "the judgement of the board with them failed (RuntimeError: kicad-cli ended with code 3)"))
        for named, why in cases:
            self.state = {"asked": 2}
            self.board.reset_mock()
            result, settle = self.ask(**named)
            self.assertIsNone(result, why)
            settle.assert_called_once()
            self.board.undo.assert_called_once_with(self.board.mark.return_value)       # the accepted board stands as it was
            left = self.state["spokes_left"]
            self.assertEqual((left["kept"], left["why"]), (False, why))
            self.assertEqual(left["without"], [f"J5.8: its via went again ({why})"])
            self.assertNotIn("spoked", {key for key, value in self.state.items() if value})

    def test_where_no_via_stands_the_exit_is_as_before_with_its_line(self):
        self.switches.add("V2-ISLAND-VIA")
        self.told = {"vias": [], "pieces": 4, "size": None, "drill": None, "at": [],
                     "why": "no place for a via of its net with its land on a piece of the pour that hangs on the pad alone"}
        result, settle = self.ask()
        self.assertIsNone(result)
        settle.assert_not_called()
        self.join.assert_called_once()
        self.board.undo.assert_not_called()
        line = ("J5.8: its spokes end on an island of its pour - one more track onto that island joins it to nothing more; no via "
                "joins it to the net either (V2-ISLAND-VIA): no place for a via of its net with its land on a piece of the pour "
                "that hangs on the pad alone")
        self.assertEqual(self.state["spokes_left"]["without"], [line])
        self.assertIn("starved thermal relief of J5.8, as the input brought it: left without a spoke - " + line[len("J5.8: "):], self.said())

    def test_a_starved_pad_that_is_no_island_is_answered_as_before(self):
        self.switches = {"V2-ISLAND-VIA"}                                 # this switch alone: the step as B-321 built it
        self.router.rules_json = {"nets": {}}
        self.report("Thermal relief connection to zone incomplete (layer B.Cu)")
        result, settle = self.ask(again=verdict(True, 0))
        self.assertIsNotNone(result)
        settle.assert_called_once()
        self.join.assert_not_called()
        self.spokes.return_value.mend.assert_called()                     # the manual spoke, as before
        self.assertEqual(self.state["spokes"], [{"round": 2, "pads": ["J5.8"], "items": 1, "of_the_input": True}])
        self.assertEqual(self.state["spokes_left"]["spokes"][0]["how"], "to C14.2")
        self.assertNotIn("V2-ISLAND-VIA", self.switches_asked(), "no such pad: the switch is not even asked")

    def test_a_pad_that_has_its_spoke_of_this_run_gets_no_via(self):
        self.switches.add("V2-ISLAND-VIA")
        self.state["spoked"] = {"J5.8"}
        result, settle = self.ask()
        self.assertIsNone(result)
        self.join.assert_not_called()
        settle.assert_not_called()
        self.assertEqual(self.state["spokes_left"]["without"],
                         ["J5.8: it has its manual spoke of this run already and KiCad still counts it starved"])


if __name__ == "__main__":
    unittest.main()
