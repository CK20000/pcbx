"""Tests of pcbx.route.islands (BUILDER-B, task B-358; behind the switch L-756): a zone fill that hangs on nothing is
tied to its net by a via - where the board's profile lets a via stand and the judge's own reading asks no more than fit.

    python -m unittest pcbx.tests.test_route_islands            (PCBX_QUICK=1 leaves out the runs with KiCad)

Without KiCad (a four-layer board written with its fills, the real Router, the real exact check and transactions):
which copper hangs on nothing, where a via may stand, that a zone under an SMD pad waits for the profile's word, the
designer's larger via, the judge's count - laid where it fits, taken back where it does not - and that nothing else
of the board is touched. THE MEND OF 2026-12-06 (the row esc_rev1.route ON refuted the first form): a place on ONE
piece of the net's copper comes before a place between two (class OnePieceFirst), the judge's count is laid on the
copper the group's own vias meet (TheJudgesCount), the via that stays is locked (OneVia), no track of the net pays
for a via (NoTrackPaysForIt) - and the stage asks for the tie BEHIND the critical nets (TheStageAsksForIt).
With KiCad: KiCad itself calls the zone isolated and takes the tied board without that word (class KiCadSaysIt); and
`pcbx route` itself - the stage's ONE call: off, the run is what it was; on, the zone is tied and the run says so; on
a board without such a zone the switch is not even asked (class TheStageAsksForIt).
"""
import contextlib
import io
import json
import os
import shutil
import unittest
import uuid
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import shapely

from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import islands
from pcbx.route import power as power_module
from pcbx.route.core import Router

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder-b" / f"test_route_islands_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
ZONE_POUR = "00000000-0000-4000-8000-00000000a001"        # net P on F.Cu, round the tab: a pad holds it
ZONE_UNDER = "00000000-0000-4000-8000-00000000a002"       # net P on In1.Cu + In2.Cu, WHOLLY under the tab
ZONE_BESIDE = "00000000-0000-4000-8000-00000000a003"      # net P on In1.Cu + In2.Cu, under the pour, beside the tab
ZONE_EDGE = "00000000-0000-4000-8000-00000000a004"        # net P on In1.Cu + In2.Cu, ends 0.05 mm inside the tab's edge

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
	(net 1 "P")
	(net 2 "S")
"""


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def pad(ref: str, x: float, y: float, width: float, height: float, net: str, number: int) -> str:
    tail = f"{number:02d}"
    code = {"P": 1, "S": 2}[net]
    return f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -4 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 4 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
		(pad "1" smd rect (at 0 0) (size {width} {height}) (layers "F.Cu") (net {code} "{net}") (uuid "00000000-0000-4000-8000-0000000003{tail}"))
	)
"""


def zone(uuid_text: str, layers, box, filled: bool = True, priority: int = 0) -> str:
    x0, y0, x1, y1 = box
    points = f"(xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1})"
    names = " ".join(f'"{layer}"' for layer in layers)
    where = f'(layer "{layers[0]}")' if len(layers) == 1 else f"(layers {names})"
    text = f"""	(zone (net 1) (net_name "P") {where} (uuid "{uuid_text}") (hatch edge 0.5) (priority {priority})
		(connect_pads yes (clearance 0.2)) (min_thickness 0.2) (filled_areas_thickness no)
		(fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5))
		(polygon (pts {points}))
"""
    if filled:
        for layer in layers:
            text += f'		(filled_polygon (layer "{layer}") (pts {points}))\n'
    return text + "	)\n"


def board_with(zones, filled: bool = True, name: str = "isles") -> Path:
    """A 20 x 20 mm four-layer board (corner 10, 10): the tab Q1.1 of net P (6 x 5 mm at 20, 20) in a pour of P on
    F.Cu, a pad of net S far from it - and the zones asked for on the two inner layers."""
    boxes = {ZONE_UNDER: (17.4, 19.4, 22.6, 20.6), ZONE_BESIDE: (24.2, 15.0, 25.6, 25.0), ZONE_EDGE: (17.4, 21.2, 22.95, 22.2)}
    text = HEAD + pad("Q1", 20, 20, 6, 5, "P", 1) + pad("R1", 12, 28, 0.6, 0.6, "S", 2)
    text += zone(ZONE_POUR, ["F.Cu"], (14, 14, 26, 26), filled)
    for number, uuid_text in enumerate(zones):
        text += zone(uuid_text, ["In1.Cu", "In2.Cu"], boxes[uuid_text], filled, priority=number + 1)
    text += """	(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "isles.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    return path


ZONE_GAP = "00000000-0000-4000-8000-00000000a005"         # net P on In1.Cu + In2.Cu, 0.6 mm square under the gap of two pads


def board_of(pads: str, zones, name: str) -> Path:
    """A 20 x 20 mm four-layer board (corner 10, 10) with the pads given, a pad of net S far from them, NO pour on
    F.Cu - and the zones [(uuid, box)] on the two inner layers, filled."""
    text = HEAD + pads + pad("R1", 12, 28, 0.6, 0.6, "S", 9)
    for number, (uuid_text, box) in enumerate(zones):
        text += zone(uuid_text, ["In1.Cu", "In2.Cu"], box, True, priority=number + 1)
    text += """	(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "isles.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    return path


def pad_named(router, name: str):
    return next(pad_ for footprint in router.board.footprints for pad_ in footprint.pads if pad_.name == name)


def land_of(via):
    return shapely.Point(via.x, via.y).buffer(via.size / 2.0)


def router_on(path: Path, named, in_pad: bool = False) -> Router:
    board = Board.load(path)
    board.seed_uuids(0)
    router = Router(board, Rules(board, None, None), in_pad=in_pad)
    router.keep_islands(named)
    return router


def tab(router):
    return next(pad_ for footprint in router.board.footprints for pad_ in footprint.pads if pad_.name == "Q1.1")


class WhatHangsOnNothing(unittest.TestCase):
    def test_the_pour_round_the_tab_is_held_and_the_inner_zones_hang_on_nothing(self):
        router = router_on(board_with([ZONE_UNDER, ZONE_BESIDE]), {ZONE_UNDER, ZONE_BESIDE})
        view = islands._Net(router, "P")
        self.assertTrue(view.loose["F.Cu"].is_empty)
        self.assertFalse(view.held["F.Cu"].is_empty)
        for layer in ("In1.Cu", "In2.Cu"):
            self.assertEqual(len(islands._pieces(view.loose[layer])), 2, layer)
        by_uuid = {str(zone_.uuid): zone_ for zone_ in router.board.copper_zones}
        self.assertEqual(sorted(view.loose_of(by_uuid[ZONE_UNDER])), ["In1.Cu", "In2.Cu"])
        self.assertEqual(view.loose_of(by_uuid[ZONE_POUR]), {})

    def test_a_board_without_such_zones_is_not_touched(self):
        path = board_with([ZONE_BESIDE])
        router = router_on(path, set())
        told = islands.tie(router)
        self.assertEqual((told["zones"], told["vias"], told["tied"], told["left"]), (0, 0, [], []))
        self.assertEqual(router.laid, [])
        self.assertEqual(len(router.board.vias), 0)


class OneVia(unittest.TestCase):
    def test_a_zone_under_the_pour_gets_one_via_on_its_fill_and_on_the_pour(self):
        router = router_on(board_with([ZONE_BESIDE]), {ZONE_BESIDE})
        said = []
        told = islands.tie(router, log=said.append)
        self.assertEqual((told["zones"], told["pieces"], told["vias"], told["taken_back"], told["left"]), (1, 2, 1, 0, []))
        entry = told["tied"][0]
        self.assertEqual((entry["zone"], entry["net"], entry["vias"], entry["in_pads"]), (ZONE_BESIDE, "P", 1, []))
        via = router.board.vias[0]
        self.assertIs(router.laid[0], via)
        self.assertEqual(via.net, "P")
        land = shapely.Point(via.x, via.y).buffer(via.size / 2.0)
        self.assertTrue(shapely.box(24.2, 15.0, 25.6, 25.0).contains(land), (via.x, via.y))       # the whole land on the zone
        self.assertFalse(tab(router).polygon("F.Cu").intersects(shapely.Point(via.x, via.y).buffer(via.drill / 2.0)))
        self.assertEqual(islands._Net(router, "P").loose_of(next(z for z in router.board.copper_zones if str(z.uuid) == ZONE_BESIDE)), {})
        self.assertTrue(any("islands P" in line and "1 via(s) laid" in line and "L-756" in line for line in said), said)

    def test_the_via_that_stays_is_locked_as_the_critical_stages_copper_is(self):
        router = router_on(board_with([ZONE_BESIDE]), {ZONE_BESIDE})
        self.assertEqual(islands.tie(router)["vias"], 1)
        self.assertTrue(router.board.vias[0].locked)                     # no later step and no backend rips it

    def test_asked_again_it_lays_nothing_more(self):
        router = router_on(board_with([ZONE_BESIDE]), {ZONE_BESIDE})
        islands.tie(router)
        again = islands.tie(router)
        self.assertEqual((again["pieces"], again["vias"], again["tied"]), (0, 0, []))
        self.assertEqual(len(router.board.vias), 1)

    def test_two_zones_each_get_their_via_and_no_track_is_laid(self):
        router = router_on(board_with([ZONE_BESIDE, ZONE_EDGE]), {ZONE_BESIDE, ZONE_EDGE})
        router.rules.project = SimpleNamespace(data={"board": {"design_settings": {"via_dimensions": [
            {"diameter": 0.0, "drill": 0.0}, {"diameter": 1.0, "drill": 0.3}]}}})
        told = islands.tie(router)
        self.assertEqual(sorted(entry["zone"] for entry in told["tied"]), [ZONE_BESIDE, ZONE_EDGE])
        self.assertEqual(told["left"], [])
        self.assertEqual(len(router.board.tracks), 0)
        self.assertEqual(len(router.board.vias), 2)


class OnePieceFirst(unittest.TestCase):
    """Two pads of the net side by side (0.2 mm apart, no pour joins them) and a small zone under their gap: the
    deepest place of the room lies between the two - a via there is a way from one pad to the other, and on a net with
    a current the judge asks the current's count of it. A place on ONE of them is taken first: the zone is tied and
    nothing more is asked."""

    def board(self) -> Path:
        pads = pad("QA", 18.45, 20, 2.9, 2, "P", 1) + pad("QB", 21.55, 20, 2.9, 2, "P", 2)
        return board_of(pads, [(ZONE_GAP, (19.7, 19.7, 20.3, 20.3))], "gap")

    def test_the_via_stands_on_one_of_the_two_pads_not_between_them(self):
        router = router_on(self.board(), {ZONE_GAP}, in_pad=True)
        told = islands.tie(router)
        self.assertEqual((told["vias"], told["between"], told["left"]), (1, 0, []))
        land = land_of(router.board.vias[0])
        met = [name for name in ("QA.1", "QB.1") if pad_named(router, name).polygon("F.Cu").intersects(land)]
        self.assertEqual(len(met), 1, (router.board.vias[0].x, router.board.vias[0].y, met))
        self.assertEqual(islands._Net(router, "P").loose_of(next(z for z in router.board.copper_zones if str(z.uuid) == ZONE_GAP)), {})

    def test_the_room_between_two_pieces_is_known(self):
        router = router_on(self.board(), {ZONE_GAP}, in_pad=True)
        view = islands._Net(router, "P")
        by_uuid = {str(zone_.uuid): zone_ for zone_ in router.board.copper_zones}
        room = view.room(view.loose_of(by_uuid[ZONE_GAP]), 0.3, False)
        between = view.between(room, 0.3)
        self.assertTrue(between.contains(shapely.Point(20.0, 20.0)))      # the deepest place of the room: both pads
        self.assertFalse(between.buffer(1e-6).intersects(shapely.Point(19.6, 20.0)))    # one pad only
        self.assertGreater(room.difference(between).area, 0.0)

    def test_where_every_place_lies_between_two_pieces_the_via_is_laid_there_and_counted(self):
        pads = pad("QA", 18.475, 20, 2.95, 2, "P", 1) + pad("QB", 21.525, 20, 2.95, 2, "P", 2)     # 0.1 mm apart
        path = board_of(pads, [(ZONE_GAP, (19.96, 19.7, 20.04, 20.3))], "narrow")      # 0.08 mm wide, in the gap: a land
        #                                         that reaches 0.1 mm into it from one pad ends 0.01 mm before the other
        router = router_on(path, {ZONE_GAP}, in_pad=True)
        told = islands.tie(router)
        self.assertEqual((told["vias"], told["between"], told["left"]), (1, 1, []))
        land = land_of(router.board.vias[0])
        self.assertTrue(all(pad_named(router, name).polygon("F.Cu").intersects(land) for name in ("QA.1", "QB.1")))


class TheProfilesWord(unittest.TestCase):
    """A via with its hole on an SMD pad stands only where the board's manufacturing profile allows it."""

    def test_a_zone_wholly_under_the_tab_stays_as_it_came(self):
        router = router_on(board_with([ZONE_UNDER]), {ZONE_UNDER}, in_pad=False)
        told = islands.tie(router)
        self.assertEqual((told["vias"], told["tied"]), (0, []))
        self.assertEqual(len(told["left"]), 1)
        self.assertEqual(told["left"][0]["zone"], ZONE_UNDER)
        self.assertIn("SMD pad", told["left"][0]["why"])
        self.assertEqual(router.laid, [])
        self.assertEqual(len(router.board.vias), 0)

    def test_with_the_profiles_word_it_gets_its_via_in_the_tab(self):
        router = router_on(board_with([ZONE_UNDER]), {ZONE_UNDER}, in_pad=True)
        told = islands.tie(router)
        self.assertEqual((told["vias"], told["left"]), (1, []))
        self.assertEqual(told["tied"][0]["in_pads"], ["Q1.1"])
        via = router.board.vias[0]
        self.assertTrue(shapely.box(17.4, 19.4, 22.6, 20.6).contains(shapely.Point(via.x, via.y).buffer(via.size / 2.0)))

    def test_the_designers_larger_via_reaches_a_zone_from_beside_the_tab(self):
        path = board_with([ZONE_EDGE])
        router = router_on(path, {ZONE_EDGE})
        self.assertEqual(islands.tie(router)["vias"], 0)                 # the net's own via (0.6 / 0.3) finds no place off the pad
        router = router_on(path, {ZONE_EDGE})
        router.rules.project = SimpleNamespace(data={"board": {"design_settings": {"via_dimensions": [
            {"diameter": 0.0, "drill": 0.0}, {"diameter": 1.0, "drill": 0.3}, {"diameter": 1.2, "drill": 0.6}]}}})
        self.assertEqual(islands._via_sizes(router, "P"), [(0.6, 0.3), (1.0, 0.3)])      # the same drill only
        told = islands.tie(router)
        self.assertEqual((told["vias"], told["left"]), (1, []))
        self.assertEqual((told["tied"][0]["size"], told["tied"][0]["drill"], told["tied"][0]["in_pads"]), (1.0, 0.3, []))
        via = router.board.vias[0]
        hole = shapely.Point(via.x, via.y).buffer(via.drill / 2.0)
        self.assertFalse(tab(router).polygon("F.Cu").intersects(hole))   # its hole is off the tab
        self.assertGreater(via.x, 23.0)


class TheJudgesCount(unittest.TestCase):
    """HR-PWR-01 reads E11 on new copper: where the vias are the only way between two pieces that hold pads the judge
    wants the count of the net's current. The reading is pcbx.route.power.small_for_the_judge's; here it is a stand-in
    that asks `needs` vias of the group."""

    @staticmethod
    def asking(needs: int):
        def reading(router, net, items=None):
            vias = [via for via in router.board.vias if via.net == net]
            fresh = [via for via in vias if any(via is item for item in (items or []))]
            if fresh and len(vias) < needs:
                return [{"kind": "vias", "items": fresh, "all": len(vias), "amps": 24.7, "why": "the only way", "needs": needs}]
            return []
        return reading

    def test_the_count_is_laid_where_it_fits(self):
        router = router_on(board_with([ZONE_BESIDE]), {ZONE_BESIDE})
        with mock.patch.object(power_module, "small_for_the_judge", self.asking(5)):
            told = islands.tie(router)
        self.assertEqual((told["vias"], told["taken_back"], told["left"]), (5, 0, []))
        self.assertEqual(told["tied"][0]["vias"], 5)
        self.assertEqual(len(router.board.vias), 5)
        self.assertEqual(len(router.laid), 5)
        centres = [(via.x, via.y) for via in router.board.vias]
        for index, first in enumerate(centres):                           # hole to hole: the exact check's own answer
            for second in centres[index + 1:]:
                self.assertGreaterEqual(shapely.Point(first).distance(shapely.Point(second)), 0.3 + 0.25 - 1e-6)

    def test_where_the_count_does_not_fit_the_vias_go_again_and_the_zone_stays(self):
        router = router_on(board_with([ZONE_BESIDE]), {ZONE_BESIDE})
        said = []
        with mock.patch.object(power_module, "small_for_the_judge", self.asking(5000)):
            told = islands.tie(router, log=said.append)
        self.assertEqual((told["vias"], told["tied"]), (0, []))
        self.assertGreaterEqual(told["taken_back"], 1)
        self.assertEqual(len(told["left"]), 1)
        self.assertIn("24.7 A", told["left"][0]["why"])
        self.assertIn("5000 are needed", told["left"][0]["why"])
        self.assertEqual(router.laid, [])
        self.assertEqual(len(router.board.vias), 0)                       # the board is the board that came
        self.assertTrue(any("stay as they came" in line for line in said), said)

    def test_the_count_is_laid_on_the_copper_the_groups_own_vias_meet(self):
        """Two pads of the net over the two ends of one long zone: the first via ties the zone to one pad; the
        count the judge asks of that group is laid on THAT pad - a via under the other would be a way between the
        two pads, with a count of its own."""
        pads = pad("QA", 24.9, 16.5, 2, 2, "P", 1) + pad("QB", 24.9, 23.5, 2, 2, "P", 2)
        router = router_on(board_of(pads, [(ZONE_BESIDE, (24.2, 15.0, 25.6, 25.0))], "ends"), {ZONE_BESIDE}, in_pad=True)
        with mock.patch.object(power_module, "small_for_the_judge", self.asking(3)):
            told = islands.tie(router)
        self.assertEqual((told["vias"], told["taken_back"], told["left"]), (3, 0, []))
        first, other = pad_named(router, "QA.1").polygon("F.Cu"), pad_named(router, "QB.1").polygon("F.Cu")
        for via in router.board.vias:
            self.assertTrue(first.intersects(land_of(via)), (via.x, via.y))
            self.assertFalse(other.buffer(0.05).intersects(land_of(via)), (via.x, via.y))

    def test_a_group_still_short_behind_the_last_reading_goes(self):
        router = router_on(board_with([ZONE_BESIDE]), {ZONE_BESIDE})
        asked = []

        def never_enough(a_router, net, items=None):
            vias = [via for via in a_router.board.vias if via.net == net]
            fresh = [via for via in vias if any(via is item for item in (items or []))]
            asked.append(len(vias))
            return [{"kind": "vias", "items": fresh, "all": len(vias), "amps": 24.7, "why": "the only way",
                     "needs": len(vias) + 1}] if fresh else []

        with mock.patch.object(power_module, "small_for_the_judge", never_enough):
            told = islands.tie(router)
        self.assertEqual((told["vias"], told["tied"]), (0, []))
        self.assertEqual(len(router.board.vias), 0)                       # nothing the judge would refuse stays
        self.assertEqual(asked, [1, 2, 3, 4])                             # ROUNDS readings with their count, and the last

    def test_a_net_without_a_current_is_asked_and_keeps_its_one_via(self):
        router = router_on(board_with([ZONE_BESIDE]), {ZONE_BESIDE})
        asked = []
        real = power_module.small_for_the_judge

        def counting(a_router, net, items=None):
            asked.append(net)
            return real(a_router, net, items)

        with mock.patch.object(power_module, "small_for_the_judge", counting):
            told = islands.tie(router)
        self.assertEqual(asked, ["P"])
        self.assertEqual(told["vias"], 1)


class NoTrackPaysForIt(unittest.TestCase):
    """A via between two pieces gives the judge a second way round the tracks that join them - a track with a second
    way round it is read with the net's whole current (N-011). The tracks the judge would refuse are read before the
    net's vias and behind them (the reading is pcbx.route.power.small_for_the_judge's; here a stand-in)."""

    @staticmethod
    def with_a_current(router):
        own = router.parameters("P")
        router.rules_json["nets"]["P"] = {"amps": 5.0, "width_mm": dict(zip(router.layers, own["widths"])),
                                          "via": {"diameter": own["via"][0], "drill": own["via"][1]}}

    @staticmethod
    def a_track(name: str) -> dict:
        return {"kind": "track", "item": SimpleNamespace(uuid=name), "amps": 5.0, "why": "mesh", "needs": 1.0}

    def test_where_the_judge_would_refuse_a_track_more_the_vias_go_again(self):
        router = router_on(board_with([ZONE_BESIDE]), {ZONE_BESIDE})
        self.with_a_current(router)
        whole = []

        def reading(a_router, net, items=None):
            whole.append(items is None)
            if items is None and any(via.net == net for via in a_router.board.vias):
                return [self.a_track("a-track-of-P")]                     # refused only with the via on the board
            return []

        said = []
        with mock.patch.object(power_module, "small_for_the_judge", reading):
            told = islands.tie(router, log=said.append)
        self.assertEqual((told["vias"], told["tied"], told["taken_back"]), (0, [], 1))
        self.assertEqual(len(told["left"]), 1)
        self.assertIn("track", told["left"][0]["why"])
        self.assertIn("N-011", told["left"][0]["why"])
        self.assertEqual(len(router.board.vias), 0)
        self.assertEqual(router.laid, [])
        self.assertEqual(whole.count(True), 2)                            # before the net's vias and behind them
        self.assertTrue(any("1 laid and taken back" in line for line in said), said)

    def test_a_track_the_judge_refused_before_is_not_laid_at_the_vias_door(self):
        router = router_on(board_with([ZONE_BESIDE]), {ZONE_BESIDE})
        self.with_a_current(router)

        def reading(a_router, net, items=None):
            return [self.a_track("refused-all-along")] if items is None else []

        with mock.patch.object(power_module, "small_for_the_judge", reading):
            told = islands.tie(router)
        self.assertEqual((told["vias"], told["taken_back"], told["left"]), (1, 0, []))

    def test_a_net_without_a_current_is_not_asked_for_its_tracks(self):
        router = router_on(board_with([ZONE_BESIDE]), {ZONE_BESIDE})
        whole = []

        def reading(a_router, net, items=None):
            whole.append(items is None)
            return []

        with mock.patch.object(power_module, "small_for_the_judge", reading):
            self.assertEqual(islands.tie(router)["vias"], 1)
        self.assertEqual(whole, [False])


@contextlib.contextmanager
def the_switch_off():
    """L-756 OFF for a piece of a test, WHATEVER THE TREE HAS KEPT (B-378).
    Taking an id out of PCBX_TRY alone leaves a KEPT id on (L-702 showed it when it was kept, 2026-12-06 14:43): the
    day L-756 is kept, the tests that say 'off' that way would see the switch on.
    So: PCBX_TRY without it, AND pcbx.improve reads a scratch copy of the improvements file in force whose `kept`
    does not name it (PCBX_IMPROVEMENTS_FILE, the module's own door for tests; a child process inherits it). Both
    are as they were afterwards. As pcbx/tests/test_route_exact_mask.py does it for L-726 (B-360)."""
    import yaml
    from pcbx import improve
    switch = "L-756"
    had_try, had_file = os.environ.get(improve.ENV_TRY), os.environ.get(improve.ENV_FILE)
    source = Path(had_file) if had_file else improve.FILE
    raw = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}) if source.is_file() else {}
    raw["kept"] = [name for name in raw.get("kept") or [] if str(name) != switch]
    scratch = TMP / f"improvements_without_the_switch_{uuid.uuid4().hex[:8]}.yaml"
    scratch.parent.mkdir(parents=True, exist_ok=True)
    scratch.write_text(yaml.safe_dump(raw), encoding="utf-8")
    still = [name.strip() for name in (had_try or "").split(",") if name.strip() and name.strip() != switch]
    os.environ[improve.ENV_FILE] = str(scratch)
    if still:
        os.environ[improve.ENV_TRY] = ",".join(still)
    else:
        os.environ.pop(improve.ENV_TRY, None)
    try:
        yield
    finally:
        for name, value in ((improve.ENV_TRY, had_try), (improve.ENV_FILE, had_file)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        try:
            scratch.unlink()
        except OSError:
            pass


def run_command(argv):
    from pcbx import cli
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main([str(a) for a in argv])
        except SystemExit as leave:
            code = leave.code
    return code, out.getvalue(), err.getvalue()


def isolated(report: dict) -> int:
    return sum(1 for violation in report.get("violations", []) if violation.get("type") == "isolated_copper")


@unittest.skipIf(QUICK, "slow: KiCad fills and checks a board twice")
class KiCadSaysIt(unittest.TestCase):
    """KiCad itself: the zone beside the tab is `isolated_copper` on both inner layers; with the via it is not."""

    def test_kicad_calls_the_zone_isolated_and_takes_the_tied_board_without_that_word(self):
        from pcbx.checker import drc as checker_drc
        path = board_with([ZONE_BESIDE], filled=False, name="kicad")
        before = checker_drc.run(path, parity=False, refill=True, work_dir=TMP / f"before_{uuid.uuid4().hex[:6]}")
        report = json.loads(Path(before["report"]).read_text(encoding="utf-8"))
        self.assertEqual(isolated(report), 2, before.get("errors_by_type"))
        named = {str(item.get("uuid")) for violation in report["violations"] if violation.get("type") == "isolated_copper"
                 for item in violation.get("items", [])}
        self.assertEqual(named, {ZONE_BESIDE})
        board = Board.load(before["filled_board"])
        board.seed_uuids(0)
        router = Router(board, Rules(board, None, None))
        router.keep_islands(named)
        told = islands.tie(router)
        self.assertEqual((told["vias"], told["left"]), (1, []))
        tied = path.parent / "tied" / path.name
        tied.parent.mkdir()
        board.save(tied)
        after = checker_drc.run(tied, parity=False, refill=True, work_dir=TMP / f"after_{uuid.uuid4().hex[:6]}")
        report = json.loads(Path(after["report"]).read_text(encoding="utf-8"))
        self.assertEqual(isolated(report), 0, after.get("errors_by_type"))
        names = {violation.get("type") for violation in report.get("violations", []) if violation.get("severity") == "error"}
        self.assertEqual(names - {violation.get("type") for violation in json.loads(
            Path(before["report"]).read_text(encoding="utf-8")).get("violations", [])}, set())      # nothing new


@unittest.skipIf(QUICK, "slow: three runs through the stage with KiCad")
class TheStageAsksForIt(unittest.TestCase):
    """`pcbx route` itself, on the board with the zone beside the tab (KiCad fills the input and calls it isolated)."""

    @classmethod
    def setUpClass(cls):
        cls.had = os.environ.get("PCBX_TRY")
        # B-378: 'PCBX_TRY without the id' is not 'off' once the id is kept. For the whole class pcbx.improve reads a
        # file that does not keep L-756: OFF is off, ON is PCBX_TRY as `route` sets it
        off = contextlib.ExitStack()
        off.enter_context(the_switch_off())
        cls.addClassCleanup(off.close)
        os.environ.pop("PCBX_TRY", None)
        cls.source = board_with([ZONE_BESIDE], filled=False, name="stage")

    @classmethod
    def tearDownClass(cls):
        if cls.had is None:
            os.environ.pop("PCBX_TRY", None)
        else:
            os.environ["PCBX_TRY"] = cls.had

    def route(self, switch: bool):
        folder = TMP / f"run_{uuid.uuid4().hex[:6]}"
        if switch:
            os.environ["PCBX_TRY"] = "L-756"
        try:
            code, out, err = run_command(["route", self.source, "--out", folder, "--no-images", "--time-limit", "300"])
        finally:
            os.environ.pop("PCBX_TRY", None)
        record = json.loads((folder / "run.json").read_text(encoding="utf-8")) if (folder / "run.json").is_file() else {}
        return code, folder, record, (out + err)[-600:]

    def test_off_the_run_knows_nothing_of_it(self):
        code, folder, record, said = self.route(False)
        self.assertIn(code, (0, 1), said)
        self.assertNotIn("islands_tied", record)
        self.assertNotIn("L-756", record["improvements"]["trying"])      # asked on such a board, and off
        self.assertEqual(len(Board.load(folder / self.source.name).vias), 0)
        said_in_the_log = (folder / "log.txt").read_text(encoding="utf-8")
        self.assertNotIn("islands P:", said_in_the_log)                  # (the scratch folder's own name holds 'islands')
        self.assertNotIn("L-756", said_in_the_log)

    def test_a_board_without_such_a_zone_does_not_ask_the_switch(self):
        from pcbx import improve
        plain = board_with([], filled=False, name="plain")           # the tab and its pour alone: nothing hangs on nothing
        asked = []
        real = improve.on

        def recording(change_id):
            asked.append(change_id)
            return real(change_id)

        folder = TMP / f"run_{uuid.uuid4().hex[:6]}"
        os.environ["PCBX_TRY"] = "L-756"
        try:
            with mock.patch.object(improve, "on", recording), mock.patch.object(islands, "tie") as tie:
                code, out, err = run_command(["route", plain, "--out", folder, "--no-images", "--time-limit", "300"])
        finally:
            os.environ.pop("PCBX_TRY", None)
        self.assertIn(code, (0, 1), (out + err)[-600:])
        self.assertNotIn("L-756", asked)
        tie.assert_not_called()
        self.assertNotIn("islands_tied", json.loads((folder / "run.json").read_text(encoding="utf-8")))

    def test_the_tie_is_asked_behind_the_critical_nets(self):
        """The power stage first: what it ties itself is tied, what it laid and took back is gone - then the tie."""
        from pcbx.route import run as run_module
        order = []
        real_critical, real_tie = run_module.route_critical, islands.tie

        def critical(*args, **kwargs):
            order.append("critical nets")
            return real_critical(*args, **kwargs)

        def tie(*args, **kwargs):
            order.append("islands")
            return real_tie(*args, **kwargs)

        with mock.patch.object(run_module, "route_critical", critical), mock.patch.object(islands, "tie", tie):
            code, folder, record, said = self.route(True)
        self.assertIn(code, (0, 1), said)
        self.assertEqual(order[:2], ["critical nets", "islands"], order)
        self.assertEqual(record["islands_tied"]["vias"], 1)

    def test_on_the_zone_is_tied_and_the_run_says_so(self):
        code, folder, record, said = self.route(True)
        self.assertIn(code, (0, 1), said)
        self.assertIn("L-756", record["improvements"]["used"])
        fact = record["islands_tied"]
        self.assertEqual((fact["zones"], fact["vias"], fact["left"]), (1, 1, []), said)
        self.assertEqual(fact["tied"][0]["zone"], ZONE_BESIDE)
        self.assertEqual(record["gate"], {"ok": True, "breaks": []})
        board = Board.load(folder / self.source.name)
        self.assertEqual(len(board.vias), 1)
        self.assertIn(str(board.vias[0].uuid), record["new_items"]["vias"])                 # declared to the judge
        self.assertIn("islands P: 1 zone(s) of the input hang on nothing - 1 via(s) laid", (folder / "log.txt").read_text(encoding="utf-8"))
        from pcbx.checker import drc as checker_drc
        after = checker_drc.run(folder / self.source.name, parity=False, refill=True, work_dir=TMP / f"judged_{uuid.uuid4().hex[:6]}")
        self.assertEqual((after.get("errors_by_type") or {}).get("isolated_copper", 0), 0)


if __name__ == "__main__":
    unittest.main()
