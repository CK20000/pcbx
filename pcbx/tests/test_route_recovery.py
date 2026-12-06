"""
B-304 - rip-up and re-route, the recovery steps of knowledge/recovery.yaml, deviations.csv and open_nets.csv.

  * a net that lies across the only way of another is taken up, the other is laid, the first is laid again - both
    are joined afterwards; a rip-up that cannot help is not made and leaves the board byte for byte as it was;
    locked copper is never taken up;
  * HR-OUT-04: every open connection has a row with its two ends, a blocker class of recovery.yaml, the blocker in
    words and two fixes of that class's recipe;
  * a step marked `needs: user | placer | profile` is never applied: it is refused by apply_step and only proposed;
  * a pad that cannot leave at the nominal width leaves through a neck of at most 2 mm at the minimum width; every
    neck is a row of deviations.csv (kind neck, width, nominal width, step neck_down).

Needs KiCad for the final verdicts.
"""
import shutil
import unittest
import uuid
from pathlib import Path

from pcbx import gate, knowledge
from pcbx.board import Board
from pcbx.designrules import Rules
from pcbx.route import recovery, ripup
from pcbx.route.core import Router
from pcbx.route.critical import NO_VIA

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_recovery_{uuid.uuid4().hex[:8]}"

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


def tiny_board(pads, name: str) -> Board:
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


def lane_board() -> Board:
    """A wall with one lane exactly one track wide; nets A and B each have a pad on either side of it."""
    board = tiny_board([("A1", 12, 15, "A"), ("A2", 18, 15, "A"), ("B1", 12, 13, "B"), ("B2", 18, 17, "B")], "lane")
    for net, start, end in (("WALL", (15, 14.6), (15, 10.8)), ("WALL2", (15, 15.4), (15, 19.2))):
        board.add_track(net, "F.Cu", start, end, 0.2)
    return board


def boxed_board() -> Board:
    """Pad A1 in a box of another net whose only opening is a channel 0.5 mm wide and half a millimetre long: too
    narrow for the 0.2 mm track of the net (0.6 mm), wide enough for 0.1 mm."""
    board = tiny_board([("A1", 12, 15, "A"), ("A2", 18, 15, "A")], "box")
    for start, end in (((11.4, 14.4), (11.4, 15.6)), ((11.4, 14.4), (12.7, 14.4)), ((12.7, 14.4), (12.7, 14.65)), ((12.7, 14.65), (13.2, 14.65)),
                       ((11.4, 15.6), (12.7, 15.6)), ((12.7, 15.6), (12.7, 15.35)), ((12.7, 15.35), (13.2, 15.35))):
        board.add_track("WALL", "F.Cu", start, end, 0.2)
    return board


class Notes:
    """Stands in for pcbx.run.Run: keeps what the router writes down."""

    def __init__(self):
        self.deviations, self.open = [], []

    def deviation(self, stage, net_or_part, kind, **fields):
        self.deviations.append({"stage": stage, "net_or_part": net_or_part, "kind": kind, **fields})

    def open_net(self, net, net_class, gap_mm, end_a, end_b, layer_a, layer_b, blocker_class, blocker, fix_1, fix_1_cost, fix_2,
                 fix_2_cost, tries=1):
        self.open.append({"net": net, "class": net_class, "gap_mm": gap_mm, "end_a": end_a, "end_b": end_b, "layer_a": layer_a,
                          "layer_b": layer_b, "blocker_class": blocker_class, "blocker": blocker, "fix_1": fix_1,
                          "fix_1_cost": fix_1_cost, "fix_2": fix_2, "fix_2_cost": fix_2_cost, "tries": tries})


class RipUp(unittest.TestCase):
    def blocked(self):
        board = lane_board()
        router = Router(board, Rules(board, None, None))
        base = ripup.Base(router)
        self.assertEqual(router.route_net("B")["open"], 0)                # B takes the lane: it is the short way
        result = router.route_net("A", via_cost=NO_VIA)                   # A may not change layer: the lane is its only way
        self.assertEqual(result["open"], 1)
        return board, router, base

    @staticmethod
    def lay(router):
        return lambda net: router.route_net(net, via_cost=NO_VIA if net == "A" else 24.0)

    def test_the_net_across_the_way_is_taken_up_and_both_are_joined(self):
        board, router, base = self.blocked()
        self.assertEqual(ripup.blockers(router, "A", base), ["B"])
        done = ripup.rip_and_reroute(router, "A", base, route=self.lay(router))
        self.assertEqual((done["ok"], done["kept"], done["ripped"], done["open_before"], done["open_after"]), (True, True, ["B"], 1, 0))
        through = [track for track in board.tracks if track.net == "A" and track.layer == "F.Cu"
                   and min(track.start[0], track.end[0]) < 15.0 < max(track.start[0], track.end[0])]
        self.assertEqual([(track.start[1], track.end[1]) for track in through], [(15.0, 15.0)])       # A runs through the lane
        self.assertEqual(len([via for via in board.vias if via.net == "B"]), 2)                       # B changed to the other layer
        folder = Path(board.path).parent / "out"
        folder.mkdir()
        verdict = gate.drc_filled(board.save(folder / "tiny.kicad_pcb"), folder / "drc")
        self.assertEqual((verdict["errors"], verdict["unconnected"]), (0, 0), verdict["errors_by_type"])
        self.assertEqual(recovery.open_rows(router), [])

    def test_locked_copper_is_never_taken_up_and_a_useless_rip_up_leaves_the_board_as_it_was(self):
        board, router, base = self.blocked()
        for item in router.laid:
            board.set_locked(item, True)                                  # B is critical now
        before = board.dumps()
        self.assertEqual(ripup.blockers(router, "A", base), [])
        done = ripup.rip_and_reroute(router, "A", base, route=self.lay(router))
        self.assertEqual((done["ok"], done["kept"], done["ripped"]), (False, False, []))
        self.assertEqual(board.dumps(), before)
        # a rip-up that is tried and does not help is undone as a whole
        board, router, base = self.blocked()
        before = board.dumps()
        laid = [item.uuid for item in router.laid]
        done = ripup.rip_and_reroute(router, "A", base, route=lambda net: router.route_net(net, via_cost=NO_VIA))   # B cannot change layer either
        self.assertEqual((done["kept"], done["ripped"], done["open_before"], done["open_after"]), (False, ["B"], 1, 1))
        self.assertIn("undone", done["reason"])
        self.assertEqual(board.dumps(), before)
        self.assertEqual([item.uuid for item in router.laid], laid)
        self.assertEqual(router.exact.check([{"kind": "track", "net": "A", "layer": "F.Cu", "start": (14.0, 15.0), "end": (16.0, 15.0),
                                              "width": 0.2}])[0]["type"], "shorting_items")            # B is copper again for every index


class OpenRows(unittest.TestCase):
    def test_hr_out_04_every_open_connection_has_its_row_blocker_class_and_two_fixes(self):
        board = lane_board()
        router = Router(board, Rules(board, None, None))
        router.route_net("B")
        for item in router.laid:
            board.set_locked(item, True)
        router.route_net("A", via_cost=NO_VIA)
        notes = Notes()
        rows = recovery.log_open(notes, router, {"nets": {"A": {"class": "slow_digital"}}})
        self.assertEqual(rows, notes.open)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        known = knowledge.load().recovery
        self.assertEqual((row["net"], row["class"], {row["end_a"], row["end_b"]}), ("A", "slow_digital", {"A1.1", "A2.1"}))
        self.assertAlmostEqual(row["gap_mm"], 6.0, delta=0.7)
        self.assertEqual((row["layer_a"], row["layer_b"]), ("F.Cu", "F.Cu"))
        self.assertIn(row["blocker_class"], known["blocker_classes"])
        self.assertEqual(row["blocker_class"], "ends_free_no_path")
        self.assertGreater(len(row["blocker"]), 10)
        steps = {step["do"]: step for step in known["recipes"][row["blocker_class"]]}
        self.assertIn(row["fix_1"].split(" (")[0], steps)
        self.assertIn(row["fix_2"].split(" (")[0], steps)
        self.assertNotEqual(row["fix_1"], row["fix_2"])
        self.assertLessEqual(row["fix_1_cost"], row["fix_2_cost"])
        self.assertGreaterEqual(row["tries"], 1)

    def test_two_open_connections_between_pads_of_one_number_are_two_rows(self):
        """public_rp2040_minimal, 2026-12-02: the shell pads of the USB connector J3 all carry the number 6; two open GND
        connections between them were both 'J3.6 - J3.6', and pcbx.run.Run.open_net keeps ONE row for a pair of end
        names - 39 rows for the 40 open connections KiCad counted. A pad that shares its name with another pad of the
        net is named with its place; a name that is the pad's own stays as it is."""
        board = tiny_board([("J3", 12, 12, "A"), ("J3", 18, 12, "A"), ("J3", 12, 18, "A"), ("K1", 18, 18, "B"), ("K2", 15, 18, "B")], "shell")
        router = Router(board, Rules(board, None, None))
        notes = Notes()
        rows = recovery.log_open(notes, router, {"nets": {}})
        mine = [row for row in rows if row["net"] == "A"]
        self.assertEqual(len(mine), 2)
        self.assertEqual(len({frozenset((row["end_a"], row["end_b"])) for row in mine}), 2)       # two rows for Run.open_net too
        for row in mine:
            for end in (row["end_a"], row["end_b"]):
                self.assertRegex(end, r"^J3\.1 at \(1[28], 1[28]\)$")
        other = [row for row in rows if row["net"] == "B"]
        self.assertEqual(len(other), 1)
        self.assertEqual({other[0]["end_a"], other[0]["end_b"]}, {"K1.1", "K2.1"})

    def test_every_blocker_class_has_two_fixes_and_user_steps_are_never_applied(self):
        known = knowledge.load().recovery
        for name in known["blocker_classes"]:
            pair = recovery.fixes(name)
            self.assertEqual(len(pair), 2, name)
            for step, cost, _needs in pair:
                self.assertTrue(step and cost >= 0, name)
        self.assertEqual([step for step, _cost, _needs in recovery.fixes("ends_free_no_path")], ["rip_up_reroute", "other_layer_pair"])
        self.assertEqual(recovery.blocker_class(None, "X", "needs 83.73 mm of copper: wider than a track can be (more than 3 mm)"), "power_no_corridor")
        self.assertEqual(recovery.blocker_class(None, "X", "exact check: pour_cut against the pour of GND: C6.2 would lose it"), "cuts_ground_pour")
        self.assertEqual(recovery.blocker_class(None, "X", "exact check: clearance against pad U3.3 (0.17 mm, needs 0.2 mm)"), "short_of_room")
        board = lane_board()
        router = Router(board, Rules(board, None, None))
        base = ripup.Base(router)
        needing = [step["do"] for steps in known["recipes"].values() for step in steps if step.get("needs")]
        self.assertTrue({"add_layers", "relax_rule", "via_in_pad", "move_ic_block"} <= set(needing))
        for step in sorted(set(needing)):
            with self.assertRaises(recovery.RecoveryError, msg=step):
                recovery.apply_step(router, base, "A", step)
        with self.assertRaises(recovery.RecoveryError):
            recovery.apply_step(router, base, "A", "move_passive")       # known, but not a step the router applies itself
        self.assertEqual([track for track in board.tracks if track.net in ("A", "B")], [])       # nothing was done to the board


class Necks(unittest.TestCase):
    def test_a_boxed_in_pad_leaves_through_a_neck_and_the_neck_is_written_down(self):
        board = boxed_board()
        router = Router(board, Rules(board, None, None))
        base = ripup.Base(router)
        first = router.route_net("A")
        self.assertEqual(first["open"], 1)
        self.assertEqual(recovery.blocker_class(router, "A", first["reasons"][0]), "end_boxed_in")
        notes = Notes()
        summary = recovery.recover(router, base, run=notes)
        self.assertEqual((summary["closed"], summary["tried"]), (["A"], ["A"]))
        self.assertGreaterEqual(summary["necks"], 1)
        tracks = [track for track in board.tracks if track.net == "A"]
        narrow = [track for track in tracks if abs(track.width - 0.1) < 1e-9]
        self.assertTrue(narrow)
        self.assertLessEqual(sum(track.length for track in narrow), 2.0 + 1e-6)          # HR-MFG-02: a neck of at most 2 mm
        self.assertTrue(any(abs(track.width - 0.2) < 1e-9 for track in tracks))          # widened after the neck
        self.assertEqual(len(notes.deviations), len(narrow))
        for row in notes.deviations:
            self.assertEqual((row["kind"], row["net_or_part"], row["value"], row["limit"], row["recovery_step"]), ("neck", "A", 0.1, 0.2, "neck_down"))
            self.assertIn(row["item"], [track.uuid for track in narrow])
        folder = Path(board.path).parent / "out"
        folder.mkdir()
        verdict = gate.drc_filled(board.save(folder / "tiny.kicad_pcb"), folder / "drc")
        self.assertEqual((verdict["errors"], verdict["unconnected"]), (0, 0), verdict["errors_by_type"])
        self.assertEqual(recovery.open_rows(router), [])


if __name__ == "__main__":
    unittest.main()
