"""
B-356's PLAIN LINES (the coordinator's way (a), 2026-12-06 03:59; no switch) - WHERE A SEARCH GAVE UP AT ITS CELLS THE
REASON SAYS SO (pcbx.route.core.Router.connect, pcbx.route.search.find_path).

`connect` kept 'no path: the pads cannot be reached on the allowed layers' also where `find_path` returned nothing
because it had opened its 1,500,000 cells (MAX_NODES) or the connection's 3,000,000 (NODE_BUDGET) were spent - on
video_4layer 116 of 487 open connections carry that sentence, and nobody can say for how many of them it is true. Now
the reason has a second sentence for that case; it still begins with 'no path:' (what `route_net`, pcbx.route.power
and pcbx.route.recovery read), and no copper moves by it.

Tested here:
  `find_path`
   * a search that ends at `max_nodes` says so in `stats["gave_up"]`; one that comes to the end of what it can reach,
     and one that finds its way, say False; the cells it opened are counted as before;
  `connect` (a board of 10 x 10 mm, a wall across the one allowed layer)
   * with the cells a search has, the wall is found: the sentence is the old one, word for word;
   * with a search cut short (MAX_NODES made small for the test) the reason is 'no path: the search gave up after N
     cells - whether the pads can be reached on the allowed layers is not known', N the cells this connection opened;
   * the same where the CONNECTION's cells are spent (NODE_BUDGET);
   * the new sentence begins with 'no path:' and holds none of the words another reason is known by;
   * a refusal of the exact check keeps its own sentence, whatever the searches behind it did;
   * a connection that is laid has no reason at all.

No KiCad is needed.
"""
import shutil
import unittest
from unittest import mock

import numpy as np

from pcbx.designrules import Rules
from pcbx.route import core
from pcbx.route.core import Router
from pcbx.route.search import find_path
from pcbx.tests import test_route_core
from pcbx.tests.test_route_core import tiny_board

OLD = "no path: the pads cannot be reached on the allowed layers"


def tearDownModule():
    shutil.rmtree(test_route_core.TMP, ignore_errors=True)


def walled():
    """Two pads of net A on F.Cu, a track of WALL across the whole board between them."""
    board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "wall")
    board.add_track("WALL", "F.Cu", (15.0, 10.7), (15.0, 19.3), 0.2)
    return board


def connect(board, allowed=("F.Cu",)):
    router = Router(board, Rules(board, None, None))
    parameters = router.parameters("A")
    parameters["allowed"] = list(allowed)
    groups = router.groups("A")
    return router.connect("A", router.cells(groups[0]), router.cells(groups[1]), parameters)


class TheSearchSaysWhetherItGaveUp(unittest.TestCase):
    def test_a_search_cut_short_one_that_ends_by_itself_and_one_that_finds_its_way(self):
        open_grid = np.ones((1, 60, 60), dtype=np.uint8)
        no_vias = np.zeros((60, 60), dtype=np.uint8)
        stats = {}
        self.assertIsNone(find_path(open_grid, no_vias, [(0, 5, 5)], [(0, 55, 55)], max_nodes=20, stats=stats))
        self.assertTrue(stats["gave_up"])                                         # it had 20 cells for 50 rows
        self.assertGreater(stats["expanded"], 20)
        walled_grid = open_grid.copy()
        walled_grid[0, :, 30] = 0                                                 # a wall: the target cannot be reached
        stats = {}
        self.assertIsNone(find_path(walled_grid, no_vias, [(0, 5, 5)], [(0, 55, 55)], max_nodes=1_000_000, stats=stats))
        self.assertFalse(stats["gave_up"])                                        # it came to the end of what it can reach
        self.assertGreater(stats["expanded"], 1000)
        stats = {}
        self.assertIsNotNone(find_path(open_grid, no_vias, [(0, 5, 5)], [(0, 55, 55)], max_nodes=1_000_000, stats=stats))
        self.assertFalse(stats["gave_up"])
        self.assertIsNone(find_path(walled_grid, no_vias, [(0, 5, 5)], [(0, 55, 55)], max_nodes=0, stats=None))     # no stats: as before


class TheReasonOfAConnection(unittest.TestCase):
    def test_a_wall_that_the_search_finds_keeps_the_old_sentence(self):
        done = connect(walled())
        self.assertFalse(done["ok"])
        self.assertEqual(done["reason"], OLD)

    def test_a_search_cut_short_says_that_it_gave_up_and_after_how_many_cells(self):
        with mock.patch.object(core, "MAX_NODES", 300):
            done = connect(walled())
        self.assertFalse(done["ok"])
        self.assertRegex(done["reason"], r"^no path: the search gave up after [\d,]+ cells - whether the pads can be reached on the "
                                         r"allowed layers is not known$")
        cells = int(done["reason"].split(" after ")[1].split(" cells")[0].replace(",", ""))
        self.assertGreater(cells, 300)                                            # every search of the connection, summed
        self.assertNotEqual(done["reason"], OLD)
        for words in ("exact check", "no copper of", "wider than a track can be", "pour_cut", "pour_squeezed", "cannot be reached"):
            self.assertNotIn(words, done["reason"])                               # the words another reason is known by
        self.assertTrue(done["reason"].startswith("no path"))                     # what route_net, power and recovery read

    def test_a_connection_whose_cells_are_spent_says_it_too(self):
        with mock.patch.object(core, "NODE_BUDGET", 1):                           # the first search spends more than the connection has
            done = connect(walled())
        self.assertFalse(done["ok"])
        self.assertIn("the search gave up after", done["reason"])
        self.assertTrue(done["reason"].startswith("no path: "))

    def test_a_refusal_of_the_exact_check_keeps_its_own_sentence(self):
        board = test_route_core.lane_board(centre_y=15.0, gap=0.59)               # a lane too narrow by 0.01 mm: offered, refused
        done = connect(board)
        self.assertFalse(done["ok"])
        self.assertTrue(done["reason"].startswith("exact check: clearance"), done["reason"])
        self.assertNotIn("gave up", done["reason"])

    def test_a_connection_that_is_laid_has_no_reason(self):
        board = tiny_board([("P1", 12, 15, "A"), ("P2", 18, 15, "A")], "free")
        with mock.patch.object(core, "MAX_NODES", 10 ** 9):
            done = connect(board)
        self.assertTrue(done["ok"])
        self.assertNotIn("reason", done)


if __name__ == "__main__":
    unittest.main()
