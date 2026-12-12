"""
B-413 (switch V2-NOISE-KEPT-OFF; v1's B-351 / L-750 carried over) - HR-SI-05 IN A ROUTER'S FIELDS: the nets the judge
counts as noisy (switch nodes, USB, video) keep 3.0 mm from the pads of the sensitive parts the run has placed, in
what a router lays (pcbx.route.noise `keep_noise_off`, `NoiseOff`; called by pcbx.route.confined.confined(placed=),
by the block router `Placer._route_block` and - through the name pcbx.place.placer.keep_noise_off - by the last
stage of pcbx.route.run).

  * a noisy net's TRACK that would run past a placed sensitive part is laid 3.0 mm and more from its pads - measured by
    the judge's own check E6 on the board the router wrote; without the call the same search lays it beside the part;
  * a noisy net's VIA is not set within 3.0 mm either (a wall across the front side: the net has to change layers);
  * the mask is as wide as the THINNEST track the net is laid with (a net whose own width is 40 mm leaves the board
    open), and a wide track that comes too near outside it is sent round by the guard on the next search;
  * a part the run did not place, a part on the noisy net itself, and a quiet net are as before: the router's list of
    kept-out areas, its masks and what it lays;
  * the switch is asked by the function, and only where a sensitive part of `parts` and a noisy net it is not on are on
    the board; off, nothing of the router is changed; a router made anew repeats what the earlier one kept and does
    not ask again; an error is logged and the router stays as it was;
  * THE JUDGE'S OWN MEASURE AND THE FIELD, HELD AGAINST EACH OTHER ON ONE SCENE: for a track at one distance after
    another from the part, the number `NoiseOff.distance` gives is the number check E6 gets from the board with that
    track laid, to 1e-9 mm, and the guard refuses exactly what the judge fails - and the margin beyond it; the cells
    the router's mask leaves open are places where the judge passes a track, and the mask is closed no farther than
    one grid step beyond the limit;
  * THE ROUTE OF AN AREA (v2): confined(..., placed=[...]) keeps the noisy net off the sensitive part and says so in
    its result (`noise_kept_off`) and its log; without the argument, with a part that is not sensitive, or with the
    switch off, the area is routed as before - the same copper, no key, and the switch is asked only in the last case;
  * THE NAME THE LAST STAGE LOOKS FOR: pcbx.place.placer.keep_noise_off is there and is what pcbx.route.run's
    `_noise_keeper` returns;
  * the block router (needs KiCad: its fills; PCBX_QUICK=1 leaves the class out): the placer of the fixture routes every
    block with the call - behind keep_out_crystals, for the movable parts that stand -, says what it keeps off, and asks
    the switch with it on and off. THE FIXTURE NEVER BRINGS NOISY COPPER NEARER THAN 7.6 mm TO ITS TWO SENSITIVE PARTS:
    these tests show the call and that the blocks' copper is the same piece for piece with the switch - the EFFECT is
    what the classes above show on routers that are set up as the block router and the last stage set up theirs.

RED on the tree before the change: there is no pcbx.route.noise (the module cannot be imported).
"""
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

import numpy as np
import shapely
from shapely.geometry import box
from shapely.ops import unary_union

from pcbx import improve
from pcbx.board import Board
from pcbx.checker import checks_place
from pcbx.checker.context import Context
from pcbx.designrules import Rules
from pcbx.place import placer as placer_module
from pcbx.place.placer import Placer
from pcbx.project import Project
from pcbx.route.confined import confined
from pcbx.route.core import Router
from pcbx.route.noise import MARGIN_MM as NOISE_MARGIN_MM, SWITCH as NOISE_SWITCH, NoiseOff, keep_noise_off, noisy_kinds

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "tmp" / "builder" / f"test_noise_off_{uuid.uuid4().hex[:8]}"
QUICK = os.environ.get("PCBX_QUICK") == "1"
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_loop.kicad_pcb"
NOTHING_KEPT = OUT / "nothing_kept.yaml"
ON = {"PCBX_TRY": NOISE_SWITCH, "PCBX_IMPROVEMENTS_FILE": str(NOTHING_KEPT)}
OFF = {"PCBX_TRY": "", "PCBX_IMPROVEMENTS_FILE": str(NOTHING_KEPT)}
LIMIT = 3.0                                                   # knowledge/hard_rules.yaml HR-SI-05 sensitive_to_noisy_min_mm

NETS = ["VID", "Q", "QA", "QB", "SW", "DP", "DM", "WALL"]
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
""" + "".join(f'\t(net {number} "{name}")\n' for number, name in enumerate(NETS, start=1))


def setUpModule():
    OUT.mkdir(parents=True, exist_ok=True)
    NOTHING_KEPT.write_text("kept: []\nreverted: []\n", encoding="utf-8")


def tearDownModule():
    shutil.rmtree(OUT, ignore_errors=True)


def scene(parts, tracks=()) -> Board:
    """A two-layer board of 40 x 24 mm (corner 10, 10). `parts`: (reference, x, y, [(pad, dx, dy, net), ...]) - every
    pad an SMD square of 0.6 mm on the front; `tracks`: (net, layer, start, end, width). KiCad's defaults are its rules:
    track 0.2 mm, clearance 0.2 mm, via 0.6 / 0.3 mm."""
    text, number = HEAD, 0
    for ref, x, y, pads in parts:
        number += 1
        text += (f'\t(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-{number:012d}") (at {x} {y})\n'
                 f'\t\t(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8001-{number:012d}") '
                 f'(effects (font (size 1 1) (thickness 0.15))))\n'
                 f'\t\t(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8002-{number:012d}") '
                 f'(effects (font (size 1 1) (thickness 0.15))))\n\t\t(attr smd)\n')
        for pad, dx, dy, net in pads:
            number += 1
            text += (f'\t\t(pad "{pad}" smd rect (at {dx} {dy}) (size 0.6 0.6) (layers "F.Cu") (net {NETS.index(net) + 1} "{net}") '
                     f'(uuid "00000000-0000-4000-8003-{number:012d}"))\n')
        text += "\t)\n"
    text += ('\t(gr_rect (start 10 10) (end 50 34) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") '
             '(uuid "00000000-0000-4000-8000-000000009999"))\n)\n')
    folder = OUT / f"scene_{uuid.uuid4().hex[:8]}"
    folder.mkdir(parents=True)
    path = folder / "scene.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    for net, layer, start, end, width in tracks:
        board.add_track(net, layer, start, end, width)
    return board


S1 = ("S1", 30.0, 22.0, [("1", -0.5, 0.0, "QA"), ("2", 0.5, 0.0, "QB")])     # the sensitive part: its pads end at x 29.2 / 30.8, y 21.7 / 22.3
VIDEO_ENDS = [("P1", 16.0, 22.0, [("1", 0.0, 0.0, "VID")]), ("P2", 44.0, 22.0, [("1", 0.0, 0.0, "VID")])]
QUIET_ENDS = [("P3", 16.0, 23.5, [("1", 0.0, 0.0, "Q")]), ("P4", 44.0, 23.5, [("1", 0.0, 0.0, "Q")])]


def classes_of(sensitive=("S1",), **more) -> dict:
    classes = {"schema": 1,
               "nets": {"VID": {"class": "analog"}, "Q": {"class": "slow_digital"}, "QA": {"class": "analog"},
                        "QB": {"class": "analog"}, "SW": {"class": "switch_node"}, "DP": {"class": "diff_pair"},
                        "DM": {"class": "diff_pair"}, "WALL": {"class": "slow_digital"}},
               "parts": {ref: {"class": "resistor", "sensitive": ref in sensitive} for ref in ("S1", "S2", "P1", "P2", "P3", "P4")},
               "ground_nets": [], "supply_nets": [], "converters": [], "crystals": [], "decoupling": [],
               "buses": {"VIDEO": ["VID"]}, "pairs": [{"kind": "usb", "p": "DP", "n": "DM"}]}
    classes.update(more)
    return classes


def router_of(board) -> Router:
    return Router(board, Rules(board, None, None))


def judged(board, classes, part="S1", label="video copper"):
    """What the judge's check E6 says of `part` and the copper of `label` on this board: (its item or None, the
    distance as the check computes it before it rounds)."""
    context = Context(board.path, board=board, classes=classes, planes=[])
    check = checks_place.check_e6(context)
    item = next((entry for entry in check["items"] if entry["item"] == f"{part} - {label}"), None)
    nets = next(nets for name, nets in noisy_kinds(classes) if name == label)
    body = unary_union([pad.polygon() for pad in board.fp(part).pads])
    return item, float(body.distance(unary_union(checks_place.net_copper(context, nets))))


def laid_as_text(router) -> list:
    out = []
    for item in router.laid:
        if type(item).__name__ == "Via":
            out.append(("via", item.net, round(item.x, 4), round(item.y, 4)))
        else:
            out.append(("track", item.net, item.layer, tuple(round(value, 4) for value in item.start + item.end)))
    return out


class TestATrackAndAViaAreLaidOutside(unittest.TestCase):
    def test_a_noisy_track_keeps_three_millimetres_from_a_placed_sensitive_part(self):
        classes = classes_of()
        before = scene([S1] + VIDEO_ENDS)
        plain = router_of(before)
        plain.keep_out_crystals(classes)
        result = plain.route_net("VID")
        self.assertEqual((result["routed"], result["open"]), (1, 0), result["reasons"])
        item, distance = judged(before, classes)
        self.assertLess(distance, 1.0, "the scene: without the call the track runs past the part")
        self.assertFalse(item["pass"])

        board = scene([S1] + VIDEO_ENDS)
        router = router_of(board)
        router.keep_out_crystals(classes)
        with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
            self.assertEqual(keep_noise_off(router, classes, ["S1", "P1", "P2"]), 1)
            self.assertEqual(improve.used(), [NOISE_SWITCH])
        self.assertEqual(router.noise_off.parts, ("S1",))
        self.assertIn("S1", router.noise_off.said)
        self.assertIn("video copper", router.noise_off.said)
        result = router.route_net("VID")
        self.assertEqual((result["routed"], result["open"]), (1, 0), result["reasons"])
        item, distance = judged(board, classes)
        self.assertGreaterEqual(distance, LIMIT + NOISE_MARGIN_MM)
        self.assertTrue(item["pass"], item)
        self.assertLess(distance, LIMIT + 0.5, "it goes round the part, not round the board")
        self.assertEqual(router.noise_off.error, "")

    def test_a_noisy_via_is_not_set_within_three_millimetres(self):
        classes = classes_of()
        near = ("S1", 33.0, 22.0, [("1", -0.5, 0.0, "QA"), ("2", 0.5, 0.0, "QB")])
        wall = [("WALL", "F.Cu", (36.0, 10.7), (36.0, 33.3), 0.2)]

        def routed(with_the_call: bool):
            board = scene([near] + VIDEO_ENDS, wall)
            router = router_of(board)
            router.keep_out_crystals(classes)
            if with_the_call:
                with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
                    self.assertEqual(keep_noise_off(router, classes, ["S1"]), 1)
            result = router.route_net("VID")
            self.assertEqual((result["routed"], result["open"]), (1, 0), result["reasons"])
            vias = [item for item in router.laid if type(item).__name__ == "Via"]
            self.assertEqual(len(vias), 2, "over the wall on the other side, and back")
            body = unary_union([pad.polygon() for pad in board.fp("S1").pads])
            return board, min(float(body.distance(via.shape)) for via in vias)

        board, _nearest_via = routed(False)                              # the scene: without the call the net runs past
        self.assertFalse(judged(board, classes)[0]["pass"])               # the part or under it (the layer does not matter)
        board, nearest_via = routed(True)
        self.assertGreaterEqual(nearest_via, LIMIT + NOISE_MARGIN_MM)
        item, distance = judged(board, classes)
        self.assertTrue(item["pass"], item)                              # the track on the back side counts as well
        self.assertGreaterEqual(distance, LIMIT + NOISE_MARGIN_MM)

    def test_the_masks_close_the_centre_of_a_track_and_the_land_of_a_via(self):
        classes = classes_of()
        board = scene([S1] + VIDEO_ENDS)
        router = router_of(board)
        router.keep_out_crystals(classes)
        self.assertEqual(router._crystal_closed("VID", 0.6), (None, None))
        with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
            keep_noise_off(router, classes, ["S1"])
        no_track, no_via = router._crystal_closed("VID", 0.6)
        half = NoiseOff.thinnest(router, "VID") / 2.0
        self.assertEqual(half, max(router.parameters("VID")["widths"]) / 2.0, "no rules of pcbx here: the board's own width")
        grid, step = router.grid, router.grid.step

        def cell(x, y):
            ix, iy = grid.cell(x, y)
            return iy, ix

        edge = 30.8                                                       # the right edge of S1's pad 2, on y = 22
        self.assertTrue(no_track[cell(edge + LIMIT + half - 0.1, 22.0)])
        self.assertFalse(no_track[cell(edge + LIMIT + half + 2 * step + 0.02, 22.0)])
        self.assertTrue(no_via[cell(edge + LIMIT + 0.3 - 0.1, 22.0)])
        self.assertFalse(no_via[cell(edge + LIMIT + half + 0.3 + 2 * step + 0.02, 22.0)])


def rules_of(width: float, stub: float = 0.1, neck: float = 0.25) -> dict:
    """The rules pcbx writes for a net (rules.json): VID with its own width on both layers, the stub to a pad without a
    current and a neck at a pad - as a net of a current has them."""
    layers = {"F.Cu": width, "B.Cu": width}
    return {"nets": {"VID": {"class": "switch_node", "amps": 3.0, "pad_amps": {}, "clearance_mm": 0.2, "width_mm": dict(layers),
                             "width_min_mm": dict(layers), "stub_width_mm": {"F.Cu": stub, "B.Cu": stub},
                             "neck": {"P1.1": {"width_mm": neck, "length_mm": 2.0}},
                             "via": {"diameter": 0.6, "drill": 0.3, "count": 1, "amps_per_via": 3.0},
                             "layers_allowed": ["F.Cu", "B.Cu"]}}}


class TestTheMaskIsAsWideAsTheThinnestTrack(unittest.TestCase):
    """Found on the placements of v1's K-504 rows before any row ran: rules.json gives a phase net the width its
    current would need - 45.73 mm on esc_rev1 -, and no track is ever laid so. A mask grown by half of THAT closes
    the board for the net; grown by half the thinnest track it closes only where no track of the net could run."""

    def kept(self, rules: dict):
        board = scene([S1] + VIDEO_ENDS)
        router = Router(board, Rules(board, None, None), rules)
        router.keep_out_crystals(classes_of())
        with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
            self.assertEqual(keep_noise_off(router, classes_of(), ["S1"]), 1)
        return board, router

    def test_a_net_whose_own_width_no_track_has_is_closed_by_its_thinnest_track(self):
        board, router = self.kept(rules_of(40.0))
        self.assertEqual(NoiseOff.thinnest(router, "VID"), 0.1)             # the stub; the neck is 0.25, the net's own 40
        self.assertEqual(NoiseOff.thinnest(self.kept(rules_of(40.0, stub=0.3))[1], "VID"), 0.25)       # ... then the neck
        self.assertEqual(NoiseOff.thinnest(self.kept(rules_of(0.2, stub=0.3, neck=0.5))[1], "VID"), 0.2)
        no_track, _no_via = router._crystal_closed("VID", 0.6)
        grid, step = router.grid, router.grid.step
        body = unary_union([pad.polygon() for pad in board.fp("S1").pads])
        xs, ys = np.meshgrid((np.arange(grid.nx) + grid.ix0) * step, (np.arange(grid.ny) + grid.iy0) * step)
        distances = shapely.distance(body, shapely.points(xs.ravel(), ys.ravel())).reshape(grid.shape)
        self.assertLessEqual(float(distances[no_track].max()), LIMIT + 0.05 + 2 * step + 1e-6)     # not 3.0 + 20 mm
        self.assertLess(no_track.mean(), 0.1, "the board stays open for the net")
        for ref in ("P1", "P2"):                                             # its own pads keep their way out
            ix, iy = grid.cell(*board.fp(ref).pads[0].pos)
            self.assertFalse(no_track[iy - 2:iy + 3, ix - 2:ix + 3].any())

    def test_a_wide_track_that_comes_too_near_is_sent_round_by_the_guard(self):
        """The mask is 3.0 + 0.05 mm (+ the router's step) wide for this net; its own track is 1.0 mm: the first way the
        search finds runs along the mask with its copper inside the limit - the guard refuses it, the cells round it
        are closed and the next search lays it outside."""
        board, router = self.kept(rules_of(1.0))
        self.assertEqual(NoiseOff.thinnest(router, "VID"), 0.1)
        result = router.route_net("VID")
        self.assertEqual((result["routed"], result["open"]), (1, 0), result["reasons"])
        tracks = [item for item in router.laid if type(item).__name__ == "Track"]
        self.assertEqual({round(track.width, 3) for track in tracks}, {1.0})
        item, distance = judged(board, classes_of())
        self.assertGreaterEqual(distance, LIMIT + NOISE_MARGIN_MM)
        self.assertTrue(item["pass"], item)
        self.assertLess(distance, LIMIT + 1.0, "round the part, not round the board")
        self.assertGreater(result.get("tries", 2), 1, "the guard spoke at least once")
        self.assertEqual(router.noise_off.error, "")


class TestWhatIsAsBefore(unittest.TestCase):
    def kept(self, router, classes, parts, environment=ON):
        with mock.patch.dict(os.environ, environment), mock.patch.object(improve, "_used", []):
            count = keep_noise_off(router, classes, parts)
            return count, improve.used()

    def test_a_part_the_run_did_not_place_is_not_kept_off_and_the_switch_is_not_asked(self):
        classes = classes_of()
        for parts in ([], ["P1", "P2"], ["S2"], ["S9"]):
            board = scene([S1] + VIDEO_ENDS)
            router = router_of(board)
            router.keep_out_crystals(classes)
            self.assertEqual(self.kept(router, classes, parts), (0, []), parts)
            self.assertIsNone(router.noise_off)
            self.assertEqual((router.crystals, router.guards), ([], []))
            self.assertEqual(router._crystal_closed("VID", 0.6), (None, None))

    def test_a_part_that_is_not_sensitive_and_a_board_without_a_noisy_net_do_not_ask_either(self):
        board = scene([S1] + VIDEO_ENDS)
        router = router_of(board)
        self.assertEqual(self.kept(router, classes_of(sensitive=()), ["S1"]), (0, []))
        self.assertEqual(self.kept(router, classes_of(buses={}), ["S1"]), (0, []))        # VID is no video net there
        quiet = scene([S1] + QUIET_ENDS)
        self.assertEqual(self.kept(router_of(quiet), classes_of(), ["S1"]), (0, []))       # no noisy net on the board

    def test_a_part_on_the_noisy_net_itself_is_not_judged_against_it(self):
        own = ("S1", 30.0, 22.0, [("1", -0.5, 0.0, "VID"), ("2", 0.5, 0.0, "QB")])
        board = scene([own] + VIDEO_ENDS)
        router = router_of(board)
        self.assertEqual(self.kept(router, classes_of(), ["S1"]), (0, []))
        other = scene([own] + VIDEO_ENDS + [("P5", 16.0, 30.0, [("1", 0.0, 0.0, "SW")]), ("P6", 44.0, 30.0, [("1", 0.0, 0.0, "SW")])])
        router = router_of(other)
        self.assertEqual(self.kept(router, classes_of(), ["S1"]), (1, [NOISE_SWITCH]))      # ... but against the switch node
        self.assertEqual([place[1] for place in router.noise_off.places], ["switch node SW"])
        self.assertIsNone(router.noise_off.distance("VID", {"kind": "via", "at": (30.0, 23.0), "size": 0.6}))

    def test_with_the_switch_off_nothing_of_the_router_is_changed(self):
        classes = classes_of()
        board = scene([S1] + VIDEO_ENDS)
        router = router_of(board)
        router.keep_out_crystals(classes)
        self.assertEqual(self.kept(router, classes, ["S1"], OFF), (0, [NOISE_SWITCH]))       # asked - and off
        self.assertIsNone(router.noise_off)
        self.assertEqual((router.crystals, router.guards), ([], []))
        plain_board = scene([S1] + VIDEO_ENDS)
        plain = router_of(plain_board)
        plain.keep_out_crystals(classes)
        router.route_net("VID")
        plain.route_net("VID")
        self.assertEqual(laid_as_text(router), laid_as_text(plain))

    def test_a_quiet_net_is_laid_as_before(self):
        classes = classes_of()
        laid = []
        for with_the_call in (False, True):
            board = scene([S1] + VIDEO_ENDS + QUIET_ENDS)
            router = router_of(board)
            router.keep_out_crystals(classes)
            if with_the_call:
                self.assertEqual(self.kept(router, classes, ["S1"])[0], 1)
                self.assertEqual(router._crystal_closed("Q", 0.6), (None, None))
                self.assertEqual(router.noise_off.problems("Q", [{"kind": "via", "net": "Q", "at": (30.0, 23.0), "size": 0.6}]), [])
            result = router.route_net("Q")
            self.assertEqual((result["routed"], result["open"]), (1, 0), result["reasons"])
            laid.append(laid_as_text(router))
            body = unary_union([pad.polygon() for pad in board.fp("S1").pads])
            self.assertLess(min(float(body.distance(item.shape)) for item in router.laid), 1.5)     # it runs past the part
        self.assertEqual(laid[0], laid[1])

    def test_a_router_made_anew_repeats_it_and_does_not_ask_again(self):
        classes = classes_of()
        board = scene([S1] + VIDEO_ENDS)
        first = router_of(board)
        first.keep_out_crystals(classes)
        self.assertEqual(self.kept(first, classes, ["S1", "P1"]), (1, [NOISE_SWITCH]))
        second = router_of(scene([S1] + VIDEO_ENDS))
        second.keep_out_crystals(classes)
        with mock.patch.dict(os.environ, OFF), mock.patch.object(improve, "_used", []):       # not asked: off would not matter
            self.assertEqual(keep_noise_off(second, classes, repeat=first), 1)
            self.assertEqual(improve.used(), [])
        self.assertEqual(second.noise_off.parts, ("S1",))
        self.assertIsNot(second.noise_off, first.noise_off)
        self.assertEqual(len(second.crystals), 1)
        self.assertEqual(second.guards, [second.noise_off])
        plain = router_of(scene([S1] + VIDEO_ENDS))
        plain.keep_out_crystals(classes)
        third = router_of(scene([S1] + VIDEO_ENDS))
        with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
            self.assertEqual(keep_noise_off(third, classes, repeat=plain), 0)                   # the earlier router kept nothing
            self.assertEqual(improve.used(), [])
        self.assertIsNone(third.noise_off)

    def test_an_error_is_logged_and_the_router_stays_as_it_was(self):
        classes = classes_of()
        board = scene([S1] + VIDEO_ENDS)
        said = []
        router = Router(board, Rules(board, None, None), log=said.append)
        router.keep_out_crystals(classes)
        with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []), \
                mock.patch.object(Router, "parameters", side_effect=KeyError("widths")):
            self.assertEqual(keep_noise_off(router, classes, ["S1"]), 0)
        self.assertIsNone(router.noise_off)
        self.assertEqual((router.crystals, router.guards), ([], []))
        self.assertEqual(len(said), 1)
        self.assertIn("NOT kept off", said[0])
        guard = NoiseOff(board, classes, ["S1"])
        self.assertEqual(guard.problems("VID", [{"kind": "track", "net": "VID"}]), [])          # a piece it cannot read
        self.assertIn("KeyError", guard.error)

    def test_the_noisy_kinds_are_the_judges(self):
        classes = classes_of(buses={"VIDEO": ["VID"], "USB1": ["DP"], "SPI1": ["Q"]})
        self.assertEqual(noisy_kinds(classes), [("switch node SW", frozenset({"SW"})), ("USB copper", frozenset({"DP", "DM"})),
                                                ("video copper", frozenset({"VID"}))])
        board = scene([S1] + VIDEO_ENDS + [("P5", 16.0, 30.0, [("1", 0.0, 0.0, "SW")]), ("P6", 16.0, 14.0, [("1", 0.0, 0.0, "DP")])])
        context = Context(board.path, board=board, classes=classes, planes=[])
        self.assertEqual([entry["label"] for entry in checks_place.noisy_items(context)], [name for name, _nets in noisy_kinds(classes)])
        self.assertEqual({name: nets for name, nets in noisy_kinds(classes)},
                         {entry["label"]: frozenset(entry["nets"]) for entry in checks_place.noisy_items(context)})


class TestTheJudgesMeasureAndTheField(unittest.TestCase):
    """v1's accept (2), the coordinator's test: the two measures of ONE rule held against each other on one scene."""

    def test_the_guard_measures_what_check_e6_measures(self):
        classes = classes_of()
        top = 21.7                                                        # the upper edge of S1's pads; a track above it
        for gap in (2.5, 2.9, 2.99, 2.999, 2.9999, 3.0, 3.0005, 3.001 + 1e-6, 3.002, 3.05, 3.4):
            y = round(top - gap - 0.1, 6)                                 # the centre line of a 0.2 mm track at that gap
            piece = {"kind": "track", "net": "VID", "layer": "F.Cu", "start": (26.0, y), "end": (34.0, y), "width": 0.2}
            board = scene([S1] + VIDEO_ENDS, [("VID", "F.Cu", piece["start"], piece["end"], 0.2)])
            item, distance = judged(board, classes)
            guard = NoiseOff(scene([S1] + VIDEO_ENDS), classes, ["S1"])
            mine = guard.distance("VID", piece)
            self.assertAlmostEqual(mine, distance, delta=1e-9, msg=f"gap {gap}")        # ONE number
            self.assertAlmostEqual(distance, gap, delta=1e-6, msg=f"gap {gap}")
            self.assertEqual(item["value"], round(distance, 2))
            problems = guard.problems("VID", [piece])
            self.assertEqual(guard.error, "")
            self.assertEqual(bool(problems), distance < LIMIT + NOISE_MARGIN_MM, f"gap {gap}")
            if not item["pass"]:
                self.assertTrue(problems, f"gap {gap}: the judge fails it and the guard lets it pass")
            if not problems:
                self.assertTrue(item["pass"], f"gap {gap}: the guard lets it pass and the judge fails it")
            for problem in problems:
                self.assertEqual((problem["type"], problem["index"], problem["limit"], problem["layer"]), ("sensitive_part", 0, LIMIT, None))
                self.assertIn("S1 (video copper, HR-SI-05)", problem["other"])
                self.assertAlmostEqual(problem["value"], distance, delta=1e-4)
                self.assertGreater(problem["close"], 0.0)

    def test_a_via_is_measured_as_the_judge_measures_it(self):
        classes = classes_of()
        right = 30.8
        for gap in (2.6, 2.99, 3.002, 3.3):
            at = (round(right + gap + 0.3, 6), 22.0)                       # a via of 0.6 mm beside the part
            board = scene([S1] + VIDEO_ENDS)
            board.add_via("VID", at, 0.6, 0.3)
            item, distance = judged(board, classes)
            guard = NoiseOff(scene([S1] + VIDEO_ENDS), classes, ["S1"])
            piece = {"kind": "via", "net": "VID", "at": at, "size": 0.6, "drill": 0.3}
            self.assertAlmostEqual(guard.distance("VID", piece), distance, delta=1e-9, msg=f"gap {gap}")
            self.assertEqual(bool(guard.problems("VID", [piece])), not item["pass"], f"gap {gap}")

    def test_where_the_mask_is_open_the_judge_passes_and_it_is_closed_no_farther_than_a_step_beyond(self):
        classes = classes_of()
        board = scene([S1] + VIDEO_ENDS)
        router = router_of(board)
        router.keep_out_crystals(classes)
        with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
            keep_noise_off(router, classes, ["S1"])
        no_track, no_via = router._crystal_closed("VID", 0.6)
        grid, step = router.grid, router.grid.step
        half = NoiseOff.thinnest(router, "VID") / 2.0                     # here the board's own width: every track of the net
        body = unary_union([pad.polygon() for pad in board.fp("S1").pads])
        xs, ys = np.meshgrid((np.arange(grid.nx) + grid.ix0) * step, (np.arange(grid.ny) + grid.iy0) * step)
        distances = shapely.distance(body, shapely.points(xs.ravel(), ys.ravel())).reshape(grid.shape)      # of every cell's centre
        open_for_a_track = ~no_track
        # a track whose centre line lies in an open cell: its copper is half a width nearer - the judge's distance
        self.assertGreaterEqual(float((distances[open_for_a_track] - half).min()), LIMIT)
        self.assertGreaterEqual(float((distances[~no_via] - 0.3).min()), LIMIT)
        # ... and no cell is closed beyond the limit, half the track, the step the router adds and one cell of the raster
        self.assertLessEqual(float(distances[no_track].max()), LIMIT + half + 2 * step + 1e-6)
        self.assertLessEqual(float(distances[no_via].max()), LIMIT + half + 0.3 + 2 * step + 1e-6)
        self.assertGreater(float(distances[no_track].max()), LIMIT + half)


class TestTheRouteOfAnArea(unittest.TestCase):
    """v2: the route of an area (pcbx.route.confined, B-304) takes the parts the run has placed or moved - `placed` -
    and keeps the noisy nets off the sensitive ones among them. The scene of the first class, its whole board the area."""

    AREA = box(10.6, 10.6, 49.4, 33.4)
    BOTH = {"PCBX_TRY": f"V2-ROUTE-CONFINED,{NOISE_SWITCH}", "PCBX_IMPROVEMENTS_FILE": str(NOTHING_KEPT)}
    THE_AREA_ALONE = {"PCBX_TRY": "V2-ROUTE-CONFINED", "PCBX_IMPROVEMENTS_FILE": str(NOTHING_KEPT)}

    def laid(self, environment: dict, **what):
        """-> (the board, confined()'s result, the router's lines, the switches that were asked)."""
        board = scene([S1] + VIDEO_ENDS)
        lines = []
        with mock.patch.dict(os.environ, environment), mock.patch.object(improve, "_used", []):
            result = confined(board, Rules(board, None, None), {"nets": {}}, classes_of(), None, keep_in=self.AREA,
                              log=lines.append, **what)
            asked = improve.used()
        return board, result, lines, asked

    @staticmethod
    def rows(board) -> list:
        return sorted((track.net, track.layer, tuple(round(value, 4) for value in track.start + track.end), round(track.width, 4))
                      for track in board.tracks) + sorted((via.net, round(via.x, 4), round(via.y, 4)) for via in board.vias)

    def test_the_noisy_net_of_an_area_keeps_off_the_sensitive_part_the_run_placed(self):
        board, result, lines, asked = self.laid(self.BOTH, placed=["S1", "P1", "P2"])
        self.assertEqual(result["open"], [], result)
        kept = result["noise_kept_off"]
        self.assertEqual((kept["parts"], kept["limit_mm"], kept["copper"], kept["error"]), (["S1"], LIMIT, ["video copper"], None))
        self.assertIn(f"HR-SI-05 ({NOISE_SWITCH}): 1 sensitive part(s) that stand (S1)", kept["said"])
        self.assertTrue(any(line.startswith("confined: HR-SI-05") for line in lines), lines)
        self.assertIn(NOISE_SWITCH, asked)
        item, distance = judged(board, classes_of())
        self.assertGreaterEqual(distance, LIMIT + NOISE_MARGIN_MM)
        self.assertTrue(item["pass"], item)
        self.assertLess(distance, LIMIT + 0.5, "it goes round the part, not round the board")

    def test_without_the_parts_or_with_the_switch_off_the_area_is_routed_as_before(self):
        plain, result, lines, asked = self.laid(self.BOTH)                 # no `placed`: nothing is asked, nothing is kept off
        self.assertEqual(result["open"], [], result)
        self.assertNotIn("noise_kept_off", result)
        self.assertNotIn(NOISE_SWITCH, asked)
        self.assertFalse(any("HR-SI-05" in line for line in lines), lines)
        item, distance = judged(plain, classes_of())
        self.assertLess(distance, 1.0, "the scene: without the parts the track runs past the part")
        self.assertFalse(item["pass"])
        # a part of the run that is not sensitive: not asked either
        other, result, _lines, asked = self.laid(self.BOTH, placed=["P1", "P2"])
        self.assertNotIn("noise_kept_off", result)
        self.assertNotIn(NOISE_SWITCH, asked)
        self.assertEqual(self.rows(other), self.rows(plain))
        # the switch off: asked - and the same copper to the last track
        off, result, lines, asked = self.laid(self.THE_AREA_ALONE, placed=["S1"])
        self.assertNotIn("noise_kept_off", result)
        self.assertIn(NOISE_SWITCH, asked)
        self.assertFalse(any("HR-SI-05" in line for line in lines), lines)
        self.assertEqual(self.rows(off), self.rows(plain))


class TestTheNameTheLastStageLooksFor(unittest.TestCase):
    def test_the_placers_name_is_the_function_and_the_last_stage_finds_it(self):
        from pcbx.route import run as route_run
        self.assertIs(route_run._noise_keeper(), placer_module.keep_noise_off)
        classes = classes_of()
        board = scene([S1] + VIDEO_ENDS)
        router = router_of(board)
        router.keep_out_crystals(classes)
        with mock.patch.dict(os.environ, ON), mock.patch.object(improve, "_used", []):
            self.assertEqual(placer_module.keep_noise_off(router, classes, ["S1"]), 1)
            self.assertEqual(improve.used(), [NOISE_SWITCH])
        self.assertEqual(router.noise_off.parts, ("S1",))
        again = router_of(scene([S1] + VIDEO_ENDS))
        again.keep_out_crystals(classes)
        with mock.patch.dict(os.environ, OFF), mock.patch.object(improve, "_used", []):       # the router made anew
            self.assertEqual(placer_module.keep_noise_off(again, classes, repeat=router), 1)
            self.assertEqual(improve.used(), [])
        self.assertEqual(again.noise_off.told()["parts"], ["S1"])


@unittest.skipIf(QUICK, "PCBX_QUICK=1: the placer of the fixture runs twice on boards KiCad fills")
class TestTheBlockRouter(unittest.TestCase):
    """The placer of the fixture (pcbx/tests/fixtures/c/place_loop: Y1 and R1 are sensitive, /SW and /PH are switch
    nodes, /DP and /DM are USB) as `pcbx all` uses it - KiCad fills the board every block is routed on."""

    @classmethod
    def setUpClass(cls):
        import json
        import yaml
        cls.classes = json.loads(FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))
        # V2-NOISE-KEPT-OFF is KEPT since 2026-12-11, and a PCBX_TRY without it no longer turns it off: both runs read the
        # improvements file in force LESS the switch, as a scratch file (PCBX_IMPROVEMENTS_FILE) - what else the tree keeps,
        # and every override, stays on both sides (task C-759)
        in_force = improve._path()
        state = (yaml.safe_load(in_force.read_text(encoding="utf-8")) or {}) if in_force.is_file() else {}
        state["kept"] = [change for change in state.get("kept") or [] if str(change) != NOISE_SWITCH]
        less_the_switch = OUT / "kept_less_the_switch.yaml"
        less_the_switch.write_text(yaml.safe_dump(state, sort_keys=False), encoding="utf-8")
        cls.runs = {}
        for name, environment in (("on", {"PCBX_TRY": NOISE_SWITCH, "PCBX_IMPROVEMENTS_FILE": str(less_the_switch)}),
                                  ("off", {"PCBX_TRY": "", "PCBX_IMPROVEMENTS_FILE": str(less_the_switch)})):
            folder = OUT / f"placer_{name}"
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir(parents=True)
            project = Project.open(FIXTURE).copy_to(folder / "copy")
            lines, calls, order = [], [], []
            crystals_of_the_router = Router.keep_out_crystals

            def crystals_first(router, classes):
                order.append("crystals")
                return crystals_of_the_router(router, classes)

            def watched(router, classes, parts=(), repeat=None):
                """The call as `Placer._route_block` makes it: what stood in the router's list before, the parts, the count."""
                order.append("noise")
                before = len(router.crystals)
                count = keep_noise_off(router, classes, parts, repeat)
                calls.append({"areas_before": before, "areas_after": len(router.crystals), "parts": sorted(parts), "count": count,
                              "repeat": repeat, "guards": list(router.guards)})
                return count

            with mock.patch.dict(os.environ, environment), mock.patch.object(improve, "_used", []), \
                    mock.patch.object(placer_module, "keep_noise_off", side_effect=watched), \
                    mock.patch.object(Router, "keep_out_crystals", crystals_first):
                placer = Placer(project, cls.classes, None, None, log=lines.append, work_dir=folder / "blocks")
                result = placer.run()
                asked = improve.used()
            cls.runs[name] = (placer, result, lines, asked, calls, order)

    def nearest(self, name: str) -> dict:
        """{sensitive part - noisy copper: the judge's distance} on the board of the placement model."""
        placer = self.runs[name][0]
        board = placer.loop.model.board
        context = Context(board.path, board=board, classes=self.classes, planes=[])
        return {entry["item"]: entry["value"] for entry in checks_place.check_e6(context)["items"]
                if not entry["noisy"].startswith("inductor")}

    def test_every_block_is_routed_with_the_call_for_the_parts_that_stand(self):
        placer, result, lines, asked, calls, order = self.runs["on"]
        model = placer.loop.model
        self.assertEqual(len(calls), len(result.blocks), "one router a block on this fixture, one call each")
        self.assertEqual(order, ["crystals", "noise"] * len(calls), "behind keep_out_crystals: that call starts the list")
        for call in calls:
            self.assertIsNone(call["repeat"])
            self.assertTrue(set(call["parts"]) <= set(model.movable), call["parts"])
            self.assertTrue({"R1", "Y1"} <= set(call["parts"]), "the sensitive parts stand when the first block is routed")
            self.assertEqual(call["count"], 2)
            # R1 and Y1 against USB copper and the two switch nodes - Y1 not against a net it is on itself
            self.assertEqual(call["areas_after"] - call["areas_before"], len(call["guards"][-1].places))
            self.assertEqual(call["guards"][-1].parts, ("R1", "Y1"))
        off_calls = self.runs["off"][4]
        self.assertEqual([(call["count"], call["areas_after"] - call["areas_before"], call["guards"]) for call in off_calls],
                         [(0, 0, [])] * len(off_calls))

    def test_where_nothing_comes_near_the_switch_lays_the_same_copper(self):
        """The fixture never brings a switch node or USB nearer than 7.6 mm to R1 or Y1 (looked at in v1): the guard
        closes nothing those nets wanted, and the blocks' copper is the same piece for piece."""
        def copper(name: str) -> list:
            placer, result = self.runs[name][0], self.runs[name][1]
            laid = set(result.laid["tracks"]) | set(result.laid["vias"])
            board = placer.loop.model.board
            tracks = [(item.net, item.layer, tuple(round(value, 4) for value in item.start + item.end), round(item.width, 4))
                      for item in board.tracks if item.uuid in laid]
            vias = [(item.net, round(item.x, 4), round(item.y, 4), round(item.size, 4)) for item in board.vias if item.uuid in laid]
            return sorted(tracks), sorted(vias)

        self.assertEqual(copper("on"), copper("off"))
        self.assertGreaterEqual(min(self.nearest("off").values()), 6.0)

    def test_with_the_switch_the_blocks_keep_the_noisy_copper_off_and_say_so(self):
        placer, result, lines, asked = self.runs["on"][:4]
        self.assertIn(NOISE_SWITCH, asked)
        said = [line for line in lines if f"HR-SI-05 ({NOISE_SWITCH})" in line]
        self.assertTrue(said, lines)
        self.assertIn("sensitive part(s) that stand", said[0])
        self.assertFalse(any("NOT kept off" in line for line in lines), lines)
        near = self.nearest("on")
        self.assertTrue(near, "the fixture has pairs within the judge's 12 mm")
        self.assertEqual({name: value for name, value in near.items() if value < LIMIT}, {})
        self.assertGreaterEqual(len(result.laid["tracks"]), 30)

    def test_without_the_switch_it_is_asked_and_nothing_is_said(self):
        placer, result, lines, asked = self.runs["off"][:4]
        self.assertIn(NOISE_SWITCH, asked)                              # the fixture has such parts and such nets
        self.assertFalse(any("HR-SI-05" in line for line in lines), lines)
        self.assertEqual(placer._noise_said, ())

    def test_the_blocks_are_routed_as_far_with_the_switch_as_without(self):
        opened = {name: sum(entry["route"]["open_connections"] for entry in self.runs[name][1].blocks) for name in ("on", "off")}
        self.assertLessEqual(opened["on"], opened["off"], opened)


if __name__ == "__main__":
    unittest.main()
