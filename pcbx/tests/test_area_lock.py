"""
What a proven area HOLDS (pcbx.area.lock) - task A-103 (the proof writes the fingerprint into the area) and A-104
(the before / after compare of the board-level job): facts that can be compared, no KiCad.

On fixtures/a/area_neck (U1, R1 and C7 stand in the box, the connector J1 outside it):
  * the parts are the selected ones and every other footprint that stands in the polygon; a track counts where its
    centre line runs INSIDE the polygon on a layer of the area - one that only touches the edge from outside, and one
    on a layer the area does not name, are no items of the area; a via counts where its centre lies inside;
  * the same board gives the same facts and the same fingerprint, read twice; copper outside changes neither;
  * `changed` names in a sentence each what is new, what is gone and what moved - and nothing where nothing did;
  * `copper` gives the tracks and vias the area holds as the board's own items (task A-104: their uuids are the copper
    the board-level job is handed as locked) - the items the facts tell, in the board's order.
"""
import unittest
from pathlib import Path

from pcbx.area import Area
from pcbx.area import lock
from pcbx.board import Board

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "a" / "area_neck.kicad_pcb"
BOX = [(106.5, 100.5), (159.5, 100.5), (159.5, 139.5), (106.5, 139.5)]
PARTS = ["C7", "R1"]                                   # U1 is not selected: it stands in the polygon all the same


def area() -> Area:
    return Area("box", BOX, ["F.Cu"], PARTS, selection={"refs": PARTS})


class TestWhatAnAreaHolds(unittest.TestCase):
    def setUp(self):
        self.board = Board.load(FIXTURE)
        self.empty = lock.facts(self.board, area())

    def test_the_parts_are_the_selected_ones_and_whatever_else_stands_inside(self):
        self.assertEqual([entry[0] for entry in self.empty["parts"]], ["C7", "R1", "U1"])        # not J1 at 104, 120
        placed = {fp.ref: fp for fp in self.board.footprints}
        for key, x, y, rot, side in self.empty["parts"]:
            self.assertEqual((x, y, side), (round(placed[key].x * 1e6), round(placed[key].y * 1e6), placed[key].side), key)
        self.assertEqual((self.empty["area"], self.empty["tracks"], self.empty["vias"]), ("box", [], []))

    def test_copper_counts_where_it_lies_inside_on_a_layer_of_the_area(self):
        board = self.board
        board.add_track("/SENSE", "F.Cu", (115.0, 110.0), (118.0, 110.0), 0.2)       # inside
        board.add_track("/SENSE", "B.Cu", (115.0, 112.0), (118.0, 112.0), 0.2)       # inside, on a layer the area does not name
        board.add_track("/SENSE", "F.Cu", (103.0, 114.0), (106.5, 114.0), 0.2)       # from outside, ending ON the edge
        board.add_track("/SENSE", "F.Cu", (102.0, 116.0), (105.0, 116.0), 0.2)       # outside
        board.add_track("/SENSE", "F.Cu", (104.0, 118.0), (110.0, 118.0), 0.2)       # across the edge: part of it is inside
        board.add_via("/SENSE", (120.0, 110.0), 0.6, 0.3)                            # inside
        board.add_via("/SENSE", (103.0, 110.0), 0.6, 0.3)                            # outside
        found = lock.facts(board, area())
        self.assertEqual([(entry[0], entry[2], entry[3]) for entry in found["tracks"]],
                         [("F.Cu", [104000000, 118000000], [110000000, 118000000]),
                          ("F.Cu", [115000000, 110000000], [118000000, 110000000])])
        self.assertEqual([(entry[0], entry[1], entry[2]) for entry in found["vias"]], [("/SENSE", 120000000, 110000000)])
        self.assertEqual(found["parts"], self.empty["parts"])

    def test_copper_gives_the_boards_own_items_that_the_facts_tell(self):
        board = self.board
        inside = board.add_track("/SENSE", "F.Cu", (115.0, 110.0), (118.0, 110.0), 0.2)
        board.add_track("/SENSE", "B.Cu", (115.0, 112.0), (118.0, 112.0), 0.2)       # a layer the area does not name
        board.add_track("/SENSE", "F.Cu", (103.0, 114.0), (106.5, 114.0), 0.2)       # from outside, ending ON the edge
        across = board.add_track("/SENSE", "F.Cu", (104.0, 118.0), (110.0, 118.0), 0.2)
        via = board.add_via("/SENSE", (120.0, 110.0), 0.6, 0.3)
        board.add_via("/SENSE", (103.0, 110.0), 0.6, 0.3)                            # outside
        tracks, vias = lock.copper(board, area())
        self.assertEqual(([track.uuid for track in tracks], [item.uuid for item in vias]),
                         ([inside.uuid, across.uuid], [via.uuid]))
        self.assertIs(tracks[0], inside)                                             # the board's own items, in its order
        found = lock.facts(board, area())
        self.assertEqual((len(found["tracks"]), len(found["vias"])), (2, 1))         # ... the items the facts tell
        self.assertEqual(lock.copper(Board.load(FIXTURE), area()), ([], []))

    def test_the_same_board_gives_the_same_fingerprint_and_copper_outside_changes_nothing(self):
        first = lock.fingerprint(self.board, area())
        self.assertEqual(lock.fingerprint(Board.load(FIXTURE), area()), first)
        self.assertEqual(len(first), 64)
        self.board.add_track("/SENSE", "F.Cu", (102.0, 116.0), (105.0, 116.0), 0.2)   # outside the area
        self.assertEqual(lock.fingerprint(self.board, area()), first)
        self.board.add_track("/SENSE", "F.Cu", (115.0, 110.0), (118.0, 110.0), 0.2)   # inside it
        self.assertNotEqual(lock.fingerprint(self.board, area()), first)

    def test_changed_names_what_is_new_what_is_gone_and_what_moved(self):
        board = self.board
        self.assertEqual(lock.changed(self.empty, lock.facts(Board.load(FIXTURE), area())), [])
        track = board.add_track("/SENSE", "F.Cu", (115.0, 110.0), (118.0, 110.0), 0.2)
        board.add_via("/SENSE", (120.0, 110.0), 0.6, 0.3)
        with_copper = lock.facts(board, area())
        said = lock.changed(self.empty, with_copper)
        self.assertEqual(len(said), 2)
        self.assertIn("the track of /SENSE on F.Cu (115.0000, 110.0000) - (118.0000, 110.0000), 0.2 mm is new", said)
        self.assertIn("the via of /SENSE at (120.0000, 110.0000), 0.6 / 0.3 mm is new", said)
        self.assertEqual(sorted(lock.changed(with_copper, self.empty)),
                         sorted(sentence.replace("is new", "is gone") for sentence in said))
        board.remove(track)
        moved = dict(with_copper, parts=[[key, x + 150000, y, rot, side] if key == "C7" else [key, x, y, rot, side]
                                         for key, x, y, rot, side in with_copper["parts"]])
        said = lock.changed(with_copper, moved)
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith("part C7 moved: (125.0000, 120.0000)"), said)
        self.assertIn("-> (125.1500, 120.0000)", said[0])


if __name__ == "__main__":
    unittest.main()
