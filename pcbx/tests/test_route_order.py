"""
B-323 - the router's result does not follow memory addresses. `Router._components` walks the pieces of a net in the
order of pcbx.route.connectivity's graph - the order of the board file - where it used to pop them from a SET of keys
that are id(item): the pieces of a net, and with them the ends a search starts from, came in the order of memory
addresses, which moves with everything a module holds (public_rp2040_minimal.route: 18 or 21 open connections by
which files lay in the folder; BUILDER-B's trace of 2026-12-02).
  * the pieces come in the graph's own order, whatever a set of the same keys would hand out - this fails on the
    file before the repair (a set of small integers hands them out by value);
  * the same board in processes whose heaps differ gives the groups of a net in the same order, the board file's.
No KiCad is needed.
"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from pcbx.designrules import Rules
from pcbx.route.connectivity import Connectivity
from pcbx.route.core import Router
from pcbx.tests.test_route_core import tiny_board

ENGINE = Path(__file__).resolve().parents[2]
PADS = [("P1", 12, 12, "A"), ("P2", 16, 12, "A"), ("P3", 14, 16, "A"), ("P4", 18, 18, "A"),
        ("P5", 12, 18, "A"), ("P6", 18, 12, "A"), ("P7", 15, 14, "A"), ("P8", 13, 15, "A")]

IN_ANOTHER_PROCESS = """
import json, shutil, sys
from pathlib import Path
seed = int(sys.argv[1])
if seed:                                                    # the heap of this process differs from the next one's: blocks of many
    import random                                           # sizes are freed in a shuffled order, so what is allocated next comes
    junk = ([tuple(range(number % 24)) for number in range(40000)] + [[None] * (number % 16) for number in range(20000)]     # back
            + [{"key": number} for number in range(20000)] + [object() for _ in range(20000)])                            # scattered
    random.Random(seed).shuffle(junk)
    del junk[: len(junk) * 3 // 4]
from pcbx.designrules import Rules
from pcbx.route.connectivity import Connectivity
from pcbx.route.core import Router
from pcbx.tests.test_route_core import tiny_board
board = tiny_board(json.loads(sys.argv[2]), "order_process")
try:
    router = Router(board, Rules(board, None, None))
    if router.connectivity is None:
        router.connectivity = Connectivity(board)
    router.fragile = {"F.Cu", "B.Cu"}
    router._groups.clear()
    print(json.dumps([[pad.name for pad in group["pads"]] for group in router.groups("A")]))
finally:
    shutil.rmtree(Path(board.path).parent, True)
"""


class ThePiecesOfANetComeInTheGraphsOwnOrder(unittest.TestCase):
    def router(self) -> Router:
        board = tiny_board(PADS, "order")
        self.addCleanup(shutil.rmtree, Path(board.path).parent, True)
        router = Router(board, Rules(board, None, None))
        if router.connectivity is None:
            router.connectivity = Connectivity(board)
        router.fragile = {"F.Cu", "B.Cu"}                     # a board without a ground plane: the walk of _components itself
        router._groups.clear()
        return router

    def test_the_walk_follows_the_graph_and_not_a_set_of_its_keys(self):
        router = self.router()
        names = {3: "third key, first in the file", 1: "first key", 2: "second key", 9: "ninth", 5: "fifth, joined to the ninth"}
        graph = {3: [], 1: [], 9: [5], 2: [], 5: [9]}         # the keys as the board file gives them; a set of them begins with 1
        router.connectivity = mock.Mock()
        router.connectivity.graph.return_value = graph
        router.connectivity.item.side_effect = names.get
        self.assertEqual(list({3, 1, 9, 2, 5})[0], 1)         # (what `left.pop()` handed out first: the smallest, not the first)
        self.assertEqual(router._components("A"),
                         [[names[3]], [names[1]], [names[9], names[5]], [names[2]]])

    def test_the_groups_of_a_net_come_in_the_order_of_the_board_file(self):
        router = self.router()
        self.assertEqual([[pad.name for pad in group["pads"]] for group in router.groups("A")],
                         [[f"{ref}.1"] for ref, _x, _y, _net in PADS])

    def test_the_same_board_in_processes_whose_heaps_differ_gives_the_same_order(self):
        orders = []
        for seed in (0, 1, 2, 3):                             # 0: the heap as Python starts it; else scattered, each seed another way
            done = subprocess.run([sys.executable, "-c", IN_ANOTHER_PROCESS, str(seed), json.dumps(PADS)], cwd=str(ENGINE),
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-600:])
            orders.append(json.loads(done.stdout.strip().splitlines()[-1]))
        self.assertEqual(orders[0], [[f"{ref}.1"] for ref, _x, _y, _net in PADS])
        for other in orders[1:]:
            self.assertEqual(other, orders[0])


if __name__ == "__main__":
    unittest.main()
