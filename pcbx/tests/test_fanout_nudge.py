"""
B-501 (F5-2, switch V2-NUDGE-FANOUT) - the inward fan-out asks the nudge: pcbx.fanout.inward `fan_out_board(nudge=)`,
`nudge_with`, `_nudge_round`, `_nudge_need`, `_clear_of`, `_pad_named`, and `lay_again` with a part that moved.

THE SCENE: the SOIC-8 of the fan-out's tests (U1 at (20, 20), pin 4 on GND, pin 8 on VCC) and under it, on B.Cu, a
decoupling capacitor C1 of two pads whose VCC pad stands 0.3 mm from the first via site of pin 4 - a through via of
ground needs 0.5 mm there (0.3 of land, 0.2 of clearance). Tracks of another net on B.Cu close every other site of
the pin. So the pin is `unserved`, `first_failed` names `pad C1.1` - and 0.2 mm of room is what it lacks.

  * THE NUDGE DECIDES: without the switch (and without `nudge=`) the pin is unserved and nothing moves; with it C1 is
    moved by ONE step of the placer's fine grid away from the site (0.25 mm for the 0.21 that are missing), the pin
    takes its first site, the other pin keeps its own; KiCad's DRC counts no error more on the board with the move
    applied; the same board gives the same move and the same copper; a second call finds nothing to do;
  * WHAT DOES NOT MOVE IS SAID AND THE BOARD IS AS IT WAS: a part the placement model keeps; a part the caller does
    not let move; a part on whose pad copper ends already (the fan-out lays no net again); a move after which the
    pin still has no site (taken back with the copper of the second pass);
  * `apply=False` returns the same rows and leaves the board as it was; `lay_again` moves the part on another
    picture of the board before it lays the copper;
  * the small readings: which pad a `first_failed.by` names, and whether copper keeps its clearance to a part.

KiCad is needed for one test (its DRC); the others ask pcbx's own exact check.
"""
import os
import unittest
from pathlib import Path

from shapely.geometry import Point

from pcbx import kicad
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.fanout import inward
from pcbx.place.model import Model
from pcbx.tests import test_fanout_inward as scenes

QUICK = os.environ.get("PCBX_QUICK") == "1"
SITE = (18.9, 21.905)                                           # the first via site of pin 4
BOTH = f"{inward.SWITCH},{inward.NUDGE_SWITCH}"


def setUpModule():
    scenes.setUpModule()
    os.environ["PCBX_TRY"] = BOTH


def tearDownModule():
    scenes.tearDownModule()


def with_capacitor(board: Board, at=(17.85, 21.905), nets=("VCC", "GND")) -> Board:
    """The same board with C1 on the BOTTOM side: two pads of 0.5 x 0.5 mm, 1.0 mm apart along X - pad 1 (the first
    net) towards the middle of the IC."""
    path = Path(board.path)
    drawn = path.read_text(encoding="utf-8")
    codes = [next(line.split()[1] for line in drawn.splitlines() if line.strip().startswith("(net ") and line.strip().endswith(f'"{net}")'))
             for net in nets]
    part = (f'\t(footprint "T:C" (layer "B.Cu") (uuid "00000000-0000-4000-8000-0000000009aa") (at {at[0]:g} {at[1]:g})\n'
            f'\t\t(property "Reference" "C1" (at 0 -1 0) (layer "B.Fab") (uuid "00000000-0000-4000-8000-0000000009ab") '
            f'(effects (font (size 1 1) (thickness 0.15))))\n'
            f'\t\t(property "Value" "C" (at 0 1 0) (layer "B.Fab") (uuid "00000000-0000-4000-8000-0000000009ac") '
            f'(effects (font (size 1 1) (thickness 0.15))))\n'
            f'\t\t(attr smd)\n'
            f'\t\t(pad "1" smd rect (at 0.5 0) (size 0.5 0.5) (layers "B.Cu") (net {codes[0]} "{nets[0]}") '
            f'(uuid "00000000-0000-4000-8000-0000000009ad"))\n'
            f'\t\t(pad "2" smd rect (at -0.5 0) (size 0.5 0.5) (layers "B.Cu") (net {codes[1]} "{nets[1]}") '
            f'(uuid "00000000-0000-4000-8000-0000000009ae"))\n'
            f'\t)\n')
    outline = "\t(gr_rect (start 10 10)"
    assert drawn.count(outline) == 1, outline
    path.write_text(drawn.replace(outline, part + outline), encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def scene(name: str = "nudge") -> Board:
    """The scene of the module text."""
    board = with_capacitor(scenes.part_board(name=name))
    board.add_track("WALL", "B.Cu", (19.65, 21.905), (21.4, 21.905), 0.2)     # behind the first site, on the pin's axis
    for y in (21.27, 20.635):                                                 # ... and under the sites beside it
        board.add_track("WALL", "B.Cu", (18.6, y), (21.4, y), 0.2)
    return board


def fan(board, **what):
    return inward.fan_out_board(board, {"nets": {}}, Rules(board, None, None), classes=scenes.CLASSES, **what)


def a_nudge(board, **what) -> dict:
    return inward.nudge_with(board, Rules(board, None, None), classes=scenes.CLASSES, **what)


def pad_at(board, name: str):
    ref, _, number = name.rpartition(".")
    return [round(float(value), 4) for value in board.fp(ref).pad(number).pos]


class TheNudgeDecides(unittest.TestCase):
    def test_without_the_switch_or_without_a_model_the_pin_is_unserved_and_nothing_moves(self):
        board = scene("plain")
        self.assertEqual(pad_at(board, "C1.1"), [18.35, 21.905])                # its edge 0.3 mm from the site's centre
        result = fan(board)                                                     # nobody handed a model in
        self.assertNotIn("nudged", result)
        self.assertNotIn("nudged", result["totals"])
        part = result["parts"][0]
        self.assertEqual((part["served"], [row["pad"] for row in part["unserved"]]), (["U1.8"], ["U1.4"]))
        self.assertEqual(part["unserved"][0]["first_failed"], {"test": "foreign_copper", "by": "pad C1.1", "at": list(SITE)})
        plain = board.dumps()
        os.environ["PCBX_TRY"] = inward.SWITCH                                  # the fan-out alone: the nudge's switch is off
        try:
            other = scene("off")
            again = fan(other, nudge=a_nudge(other))
        finally:
            os.environ["PCBX_TRY"] = BOTH
        self.assertNotIn("nudged", again)
        self.assertEqual(other.dumps(), plain)                                  # the same board, byte for byte
        self.assertEqual(other.pending_moves(), [])

    def test_the_capacitor_gives_way_by_one_step_and_the_pin_takes_its_first_site(self):
        told = []
        for _again in range(2):                                                 # the same board: the same move, the same copper
            board = scene()
            result = fan(board, nudge=a_nudge(board))
            self.assertEqual(result["totals"]["nudged"], 1)
            self.assertEqual((result["totals"]["served"], result["totals"]["unserved"]), (2, 0))
            row = result["nudged"][0]
            self.assertEqual((row["pad"], row["net"], row["part"], row["by"], row["served"], row["also"]),
                             ("U1.4", "GND", "C1", "C1.1", True, []))
            self.assertEqual(len(row["moves"]), 1)
            move = row["moves"][0]
            self.assertEqual((move["id"], move["how"], move["from"], move["to"], move["mm"]),
                             ("C1", "moved", [17.85, 21.905, 0.0, "B"], [17.6, 21.905, 0.0, "B"], 0.25))
            self.assertIn("0.210 mm were missing", row["why"])                  # 0.3 + 0.2 + the spare 0.01, less the 0.3 that are there
            self.assertEqual(pad_at(board, "C1.1"), [18.1, 21.905])             # straight away from the site, on the fine grid
            self.assertEqual(board.pending_moves(), [{"ref": "C1", "x": 17.6, "y": 21.905, "rot": 0.0, "side": "B"}])
            part = result["parts"][0]
            self.assertEqual(part["served"], ["U1.4", "U1.8"])
            vias = scenes.by_pad(part["vias"])
            self.assertEqual((vias["U1.4"]["at"], vias["U1.4"]["rung"], vias["U1.4"]["aside"]), (list(SITE), 0, 0))
            self.assertEqual(vias["U1.8"]["rung"], 0)                           # the other pin: as ever
            land = Point(SITE).buffer(0.3)
            self.assertGreaterEqual(board.fp("C1").pad("1").polygon().distance(land), 0.2 - 1e-6)
            self.assertEqual(inward._clear_of(board, inward._router_for(board, Rules(board, None, None), {"nets": {}}, scenes.CLASSES,
                                                                        None, False), "C1"), "")
            told.append((row["moves"], sorted((via.net, via.x, via.y) for via in board.vias)))
            scenes.OnePart.assert_clean(self, board)                            # (it takes the copper off the board: last)
        self.assertEqual(told[0], told[1])

    def test_a_second_call_finds_nothing_to_do(self):
        board = scene("twice")
        fan(board, nudge=a_nudge(board))
        again = fan(board, nudge=a_nudge(board))
        self.assertEqual((again["nudged"], again["totals"]["nudged"], again["totals"]["kept"]), ([], 0, 2))

    @unittest.skipIf(QUICK, "KiCad's DRC")
    def test_kicads_drc_counts_no_error_more_on_the_board_with_the_move(self):
        board = scene("drc")
        folder = Path(str(board.path)).parent
        before = kicad.drc_summary(kicad.drc(board.save(folder / "before.kicad_pcb"), parity=False))
        result = fan(board, nudge=a_nudge(board))
        self.assertEqual(result["totals"]["nudged"], 1)
        saved = board.save(folder / "after.kicad_pcb")                          # KiCad's own code moves C1 (pending_moves)
        after = kicad.drc_summary(kicad.drc(saved, parity=False))
        self.assertEqual(after["errors_by_type"], before["errors_by_type"])
        read_back = Board.load(saved)
        self.assertEqual(pad_at(read_back, "C1.1"), [18.1, 21.905])
        self.assertEqual(sorted((via.net, via.x, via.y) for via in read_back.vias), [("GND", 18.9, 21.905), ("VCC", 21.1, 18.095)])


class WhatDoesNotMoveIsSaid(unittest.TestCase):
    def left_alone(self, board, before: str, result: dict) -> dict:
        """The one row of a nudge that did not stand - and the board as it was before the call but for pin 8's copper."""
        self.assertEqual(result["totals"]["nudged"], 0)
        self.assertEqual(len(result["nudged"]), 1)
        row = result["nudged"][0]
        self.assertEqual((row["pad"], row["by"], row["served"], row["moves"]), ("U1.4", "C1.1", False, []))
        self.assertEqual(pad_at(board, "C1.1"), [18.35, 21.905])
        self.assertEqual(board.pending_moves(), [])
        part = result["parts"][0]
        self.assertEqual((part["served"], [entry["pad"] for entry in part["unserved"]]), (["U1.8"], ["U1.4"]))
        self.assertEqual(sorted(via.net for via in board.vias), ["VCC"])
        self.assertEqual(board.dumps(), before)
        return row

    def plain_of(self, name: str, change=None) -> str:
        """What the board is after the fan-out alone (nobody asks the nudge): the bytes a refused nudge has to leave."""
        board = scene(name)
        if change:
            change(board)
        fan(board)
        return board.dumps()

    def test_a_part_the_placement_model_keeps(self):
        board = scene("fixed")
        design = Rules(board, None, None)
        nudge = {"model": Model(board, rules=design, fixed=["C1"], classes=scenes.CLASSES), "plan": None, "parts": None, "context": None}
        row = self.left_alone(board, self.plain_of("fixed_plain"), fan(board, nudge=nudge))
        self.assertIn("it keeps its place", row["why"])

    def test_a_part_the_caller_does_not_let_move(self):
        board = scene("not_allowed")
        row = self.left_alone(board, self.plain_of("not_allowed_plain"), fan(board, nudge=a_nudge(board, parts=["U1"])))
        self.assertEqual(row["why"], "C1 is not a part the caller lets move")

    def test_a_part_on_whose_pad_copper_ends_already(self):
        def a_track(board):
            board.add_track("VCC", "B.Cu", (18.2, 22.1), (18.2, 23.5), 0.15)    # ends on C1.1, clear of the site
        board = scene("copper")
        a_track(board)
        row = self.left_alone(board, self.plain_of("copper_plain", a_track), fan(board, nudge=a_nudge(board)))
        self.assertEqual(row["why"], "copper of VCC ends on C1: the fan-out lays no net again, the part stays")

    def test_a_move_after_which_the_pin_still_has_no_site_is_taken_back(self):
        def a_wall(board):
            board.add_track("WALL", "B.Cu", (19.0, 22.45), (19.2, 22.45), 0.2)  # 0.445 mm from the site: it closes it as well
        board = scene("still")
        a_wall(board)
        row = self.left_alone(board, self.plain_of("still_plain", a_wall), fan(board, nudge=a_nudge(board)))
        self.assertEqual(row["why"], "C1 moved by 0.250 mm and the pin still has no site (foreign_copper by track of WALL on B.Cu): "
                                     "taken back")

    def test_a_model_on_another_board_object_is_refused(self):
        board, other = scene("mine"), scene("other")
        with self.assertRaises(inward.FanoutError) as caught:
            fan(board, nudge=a_nudge(other))
        self.assertIn("another board object", str(caught.exception))


class TheCallAndTheOtherPicture(unittest.TestCase):
    def test_apply_false_says_the_same_and_leaves_the_board_as_it_was(self):
        board = scene("dry")
        before = board.dumps()
        result = fan(board, nudge=a_nudge(board), apply=False)
        self.assertEqual((result["totals"]["nudged"], result["totals"]["served"]), (1, 2))
        self.assertEqual(result["nudged"][0]["moves"][0]["to"], [17.6, 21.905, 0.0, "B"])
        self.assertEqual(board.dumps(), before)
        self.assertEqual((board.pending_moves(), len(board.vias), pad_at(board, "C1.1")), ([], 0, [18.35, 21.905]))

    def test_the_part_is_moved_on_the_other_picture_before_its_copper_is_laid(self):
        board, came = scene("picture"), scene("as_it_came")
        result = fan(board, nudge=a_nudge(board))
        twin = inward.lay_again(came, result)
        self.assertEqual(pad_at(came, "C1.1"), [18.1, 21.905])
        self.assertEqual(came.pending_moves(), [{"ref": "C1", "x": 17.6, "y": 21.905, "rot": 0.0, "side": "B"}])
        self.assertEqual(sorted((via.net, via.x, via.y) for via in came.vias), [("GND", 18.9, 21.905), ("VCC", 21.1, 18.095)])
        self.assertEqual(len(twin), len(result["parts"][0]["vias"]) + len(result["parts"][0]["stubs"]))
        scenes.OnePart.assert_clean(self, came)

    def test_which_pad_the_words_of_a_first_site_name(self):
        board = scene("named")
        footprint, pad = inward._pad_named(board, "pad C1.1")
        self.assertEqual((footprint.ref, pad.name, pad.net), ("C1", "C1.1", "VCC"))
        own = inward._pad_named(board, "its land would lie on pad C1.2 of its own net, and no via may stand in a pad on this board "
                                       "(manufacturing: via_in_pad)")
        self.assertEqual(own[1].name, "C1.2")
        for words in ("track of WALL on B.Cu", "pad Q9.1", "pad C1.7", "hole of C1.1", "no site on the pin's axis", "outward", ""):
            self.assertIsNone(inward._pad_named(board, words), words)

    def test_what_the_first_site_lacks_is_measured_on_the_copper(self):
        board = scene("need")
        design = Rules(board, None, None)
        result = fan(board, apply=False)
        part = result["parts"][0]
        router = inward._router_for(board, design, {"nets": {}}, scenes.CLASSES, None, False)
        need, why = inward._nudge_need(board, router, {"nets": {}}, design, part, part["unserved"][0], False)
        self.assertEqual(why, "")
        self.assertEqual((need["part"], need["pad"], need["layer"], need["at"]), ("C1", "C1.1", "B.Cu", SITE))
        self.assertEqual((need["needed_mm"], need["room_mm"]), (0.51, 0.3))     # land 0.3 + clearance 0.2 + spare 0.01 | 0.3 there
        # a pin whose first site names no pad of a two-pad part asks for nothing
        other = dict(part["unserved"][0], first_failed={"test": "foreign_copper", "by": "track of WALL on B.Cu", "at": list(SITE)})
        self.assertEqual(inward._nudge_need(board, router, {"nets": {}}, design, part, other, False), (None, ""))
        far = dict(part["unserved"][0], first_failed={"test": "foreign_copper", "by": "pad C1.1", "at": [19.7, 21.905]})
        nothing, said = inward._nudge_need(board, router, {"nets": {}}, design, part, far, False)
        self.assertIsNone(nothing)
        self.assertIn("is not what it lacks room for", said)

    def test_copper_that_would_stand_too_near_the_part_is_named(self):
        board = scene("near")
        router = inward._router_for(board, Rules(board, None, None), {"nets": {}}, scenes.CLASSES, None, False)
        self.assertEqual(inward._clear_of(board, router, "C1"), "")
        board.add_via("GND", (19.05, 21.905), 0.6, 0.3)                         # its land 0.15 mm from C1.1 (VCC)
        said = inward._clear_of(board, router, "C1")
        self.assertIn("a via of GND at (19.05, 21.905) would stand 0.150 mm from pad C1.1 where 0.2 mm are kept", said)


if __name__ == "__main__":
    unittest.main()
