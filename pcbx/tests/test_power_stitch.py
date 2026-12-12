"""
B-314 - the board job pays the via debt of its pours (pcbx.power.stitch; switch V2-POUR-STITCH).

  * THE DEBT, read with the judge's own graph AND THE JUDGE'S OWN COUNT: an outer pour of ground that ONE via ties
    to its plane, on a net of 6 A - one via where the judge asks NEEDED (checks_current.check_e11's arithmetic:
    reference_calc().via_count at the via's drill; rules.json says 0.5 A a via here, twelve vias - that figure is NOT
    what is read) (`debts`: have 1, needs NEEDED, the judge's own `why`); the reading changes nothing on the board;
  * THE STITCHING: `stitch` adds the vias that are owed IN the pour's own fill - each with its land inside the
    pour and over the plane, in no pad, spread (the farthest place from the vias that stand first) -, the judge's
    reading afterwards owes nothing (`left` is empty, the row is `met`), and a second call adds nothing; the same
    board gives the same vias;
  * WHAT IT LEAVES AND SAYS: a layer change whose pieces have no fill of their own gets no site (`_sites`), and the
    order of the sites is the farthest first, equal distances by place; TWO DEBTS THAT SHARE THEIR FIRST VIA have a
    row each, with their own figures (CHECKER-2's finding on the designer's esc_rev1, 2026-12-10).

B-330 - a pour the run's copper parted is joined again by a via (`parted`, `rejoin`; switch V2-POUR-REJOIN; the last
class of this file): the rest of the net is the piece with the most pads; every other piece that has fill gets ONE via
where its fill lies over fill of another piece of the net - its land in its own piece, clear of the copper that parted
the pour -, the count of the new layer changes is paid by `stitch`, KiCad's own fill counts the net whole afterwards;
a piece nothing of the net lies over is said and left; a caller without time is told so. NO VIA IN ANOTHER NET'S POUR:
where a pour of another net lies on ANY layer under a piece, no via of a join or of its count stands in it or nearer
than its clearance (that pour is filled by KiCad afterwards exactly as before), and a piece that lies wholly over such
a pour is said and left. A JOIN THAT CANNOT PAY ITS COUNT IS TAKEN BACK: where the fills lie over each other for one
via only and the current asks for more, the join and the vias of its count go again, the board is as it was, the row
says `taken_back`, and a caller that names the piece in `skip` does not have it asked again.

The scene: a four-layer board of 20 x 20 mm, ground plane on In1.Cu, a pour of ground of 6 x 6 mm on F.Cu round an
SMD pad, a through-hole pad of ground elsewhere (it holds the plane), one via in the pour. KiCad fills it (the judge
reads fills): KiCad is needed.
"""
import os
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from shapely.geometry import LineString, Point, Polygon

from pcbx.board import Board
from pcbx.checker import checks_current
from pcbx.designrules import Rules
from pcbx.power import stitch
from pcbx.route import power as power_module
from pcbx.route.core import Router
from pcbx.tests import test_fanout_inward as scenes

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_stitch_{uuid.uuid4().hex[:8]}"
LAYERS = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
RING = [(10.6, 10.6), (29.4, 10.6), (29.4, 29.4), (10.6, 29.4)]
POUR = [(12.0, 22.0), (18.0, 22.0), (18.0, 28.0), (12.0, 28.0)]
PLAN = {"layers": [{"name": "F.Cu", "role": "signal", "reference": "In1.Cu"}, {"name": "In1.Cu", "role": "gnd_plane"},
                   {"name": "In2.Cu", "role": "signal"}, {"name": "B.Cu", "role": "signal"}],
        "reference_layers": ["In1.Cu"], "supply_nets": []}
AMPS = 6.0
RULES = {"nets": {"GND": {"class": "gnd", "amps": AMPS, "pad_amps": {}, "width_mm": {layer: 0.25 for layer in LAYERS},
                          "width_min_mm": {layer: 0.25 for layer in LAYERS},      # (what a pour's own guard reads: `pour_squeezed`)
                          "clearance_mm": 0.2, "layers_allowed": list(LAYERS),
                          "via": {"diameter": 0.6, "drill": 0.3, "amps_per_via": 0.5, "count": 12}}}}
# THE JUDGE'S OWN COUNT for that current at that drill (checks_current.check_e11) - what `stitch` pays to
NEEDED = int(checks_current.reference_calc().via_count(AMPS, 0.3, checks_current.PLATING_UM, checks_current.DT_K))


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def scene(name: str = "stitch") -> Board:
    """The board of the module text, as KiCad filled it."""
    text = scenes.HEAD_4 + '\t(net 1 "GND")\n'
    text += ('\t(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000e0001") (at 15 25)\n'
             '\t\t(property "Reference" "P1" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000e0002") '
             '(effects (font (size 1 1) (thickness 0.15))))\n'
             '\t\t(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000e0003") '
             '(effects (font (size 1 1) (thickness 0.15))))\n'
             '\t\t(attr smd)\n'
             '\t\t(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net 1 "GND") (uuid "00000000-0000-4000-8000-0000000e0004"))\n'
             '\t)\n'
             '\t(footprint "T:J" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000e0005") (at 25 15)\n'
             '\t\t(property "Reference" "J1" (at 0 -2 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000e0006") '
             '(effects (font (size 1 1) (thickness 0.15))))\n'
             '\t\t(property "Value" "J" (at 0 2 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000e0007") '
             '(effects (font (size 1 1) (thickness 0.15))))\n'
             '\t\t(attr through_hole)\n'
             '\t\t(pad "1" thru_hole circle (at 0 0) (size 1.6 1.6) (drill 0.8) (layers "*.Cu") (net 1 "GND") '
             '(uuid "00000000-0000-4000-8000-0000000e0008"))\n'
             '\t)\n'
             '\t(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") '
             '(uuid "00000000-0000-4000-8000-000000000999"))\n)\n')
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    drawn_path = folder / "drawn.kicad_pcb"
    drawn_path.write_text(text, encoding="utf-8")
    drawn = Board.load(drawn_path)
    drawn.seed_uuids(0)
    drawn.add_zone("GND", ["In1.Cu"], RING, name="ground plane", connect_pads="yes")
    drawn.add_zone("GND", ["F.Cu"], POUR, name="a pour of ground", priority=1)
    drawn.add_via("GND", (16.5, 25.0), 0.6, 0.3)                                        # the one via that ties the pour to its plane
    board = Board.load(drawn.save(folder / "filled.kicad_pcb", fill=True))
    board.seed_uuids("stitch")
    return board


def a_router(board, rules: dict = RULES) -> Router:
    router = Router(board, Rules(board, None, None), rules_json=rules, plan=PLAN)
    router.guards = [power_module.Pours(router)]
    return router


class TheDebt(unittest.TestCase):
    def test_the_judges_own_reading_names_the_pour_that_one_via_ties_to_its_plane(self):
        board = scene("debt")
        before = board.dumps()
        router = a_router(board)
        owed = stitch.debts(router)
        self.assertGreaterEqual(NEEDED, 3)                                              # (the scene owes at least two vias)
        self.assertNotEqual(NEEDED, router.vias_needed("GND", AMPS))                    # ... and the router's own figure is another
        self.assertEqual([(row["net"], row["at"], row["have"], row["needs"], row["amps"], row["bodies"], row["fills"]) for row in owed],
                         [("GND", [16.5, 25.0], 1, NEEDED, AMPS, 2, 2)])                # THE JUDGE'S count, not rules.json's twelve
        self.assertEqual(owed[0]["owes"], NEEDED - 1)
        self.assertEqual(owed[0]["why"], "the only way")                                # (the judge's own words for one group in series)
        self.assertEqual(board.dumps(), before)                                         # a reading: nothing is written
        self.assertEqual(stitch.debts(a_router(board), nets=["no such net"]), [])

    def test_the_switch(self):
        with mock.patch.dict(os.environ, {"PCBX_TRY": stitch.SWITCH}):
            self.assertTrue(stitch.on())


class TheStitching(unittest.TestCase):
    def test_the_vias_that_are_owed_are_added_in_the_pours_own_fill_and_the_judge_owes_nothing_afterwards(self):
        laid = []
        for _again in range(2):                                                         # the same board: the same vias
            board = scene()
            router = a_router(board)
            paid = stitch.stitch(router)
            self.assertEqual((paid["added"], paid["left"]), (NEEDED - 1, []), paid["rows"])
            self.assertEqual(len(paid["rows"]), 1)
            row = paid["rows"][0]
            self.assertEqual((row["net"], row["at"], row["had"], row["needs"], row["have"], row["met"], row["said"]),
                             ("GND", [16.5, 25.0], 1, NEEDED, NEEDED, True, ""))
            self.assertEqual(len(row["added"]), NEEDED - 1)
            self.assertEqual(len(board.vias), NEEDED)
            self.assertEqual(paid["uuids"], {via.uuid for via in board.vias if [round(via.x, 4), round(via.y, 4)] in row["added"]})
            pour, plane = Polygon(POUR), Polygon(RING)
            pad = board.fp("P1").pads[0].polygon()
            for x, y in row["added"]:
                land = Point(x, y).buffer(0.3 - 1e-6)
                self.assertTrue(pour.contains(land) and plane.contains(land), (x, y))   # IN the pour, over the plane
                self.assertGreater(pad.distance(Point(x, y)), 0.3)                      # in no pad
                self.assertGreater(Point(16.5, 25.0).distance(Point(x, y)), 1.0)        # spread: not beside the via that stood
            self.assertGreater(Point(row["added"][0]).distance(Point(row["added"][1])), 1.0)
            # a second call finds nothing owed and adds nothing
            again = stitch.stitch(router)
            self.assertEqual((again["added"], again["rows"], again["left"]), (0, [], []))
            self.assertEqual(len(board.vias), NEEDED)
            laid.append(sorted(row["added"]))
        self.assertEqual(laid[0], laid[1])

    def test_what_gets_no_site_and_the_order_of_the_sites(self):
        # a layer change one of whose pieces has no fill of its own: no site (it is a conductor's own group of vias)
        one_fill = {"shapes": [{"F.Cu": [Polygon(POUR)]}], "bodies": [1, 2]}
        self.assertEqual(stitch._sites(None, "GND", one_fill, 0.6), [])
        # the farthest from what stands first; what was laid counts from then on; equal distances by place (y, then x)
        chooser = stitch._farthest_first([(0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (3.0, 0.0)], [(0.0, 0.0)])
        self.assertEqual(next(chooser), (3.0, 0.0))
        self.assertEqual(chooser.send((3.0, 0.0)), (1.0, 0.0))                          # 1 and 2 are both 1 mm from a via: the smaller x
        self.assertEqual(chooser.send(None), (2.0, 0.0))
        self.assertEqual(chooser.send(None), (0.0, 0.0))
        with self.assertRaises(StopIteration):
            chooser.send(None)
        self.assertIsNone(next(stitch._farthest_first([], [(0.0, 0.0)]), None))

    def test_two_debts_that_share_their_first_via_have_a_row_each(self):
        """No KiCad (stand-ins for the judge's graph and its groups): CHECKER-2's finding on the designer's esc_rev1,
        2026-12-10 - GND 14 of 18 and 11 of 18 vias at one place, the first via in common, ONE row for the two."""
        def a_via(x: float, y: float):
            made = mock.Mock()
            made.x, made.y, made.drill = x, y, 0.3
            return made
        graph = mock.Mock()
        graph.vias = [a_via(1.0, 1.0), a_via(2.0, 1.0), a_via(3.0, 1.0)]
        groups = [{"vias": [0, 1, 2], "amps": 6.0, "why": "the only way", "pads": ["C2.2", "U9.2"]},
                  {"vias": [0, 1], "amps": 6.0, "why": "the only way", "pads": ["C14.2"]}]
        owed = [{"group": groups[0], "needs": 5, "nodes": [], "bodies": [1, 2], "shapes": [{}, {}]},
                {"group": groups[1], "needs": 5, "nodes": [], "bodies": [1, 2, 3], "shapes": [{}, {}, {}]}]
        left = [{"net": "GND", "owes": 2, "vias": [[1.0, 1.0], [2.0, 1.0], [3.0, 1.0]]},
                {"net": "GND", "owes": 3, "vias": [[1.0, 1.0], [2.0, 1.0]]}]
        router = mock.Mock()
        router.parameters.return_value = {"via": (0.6, 0.3)}
        router.board.vias = []
        with mock.patch.object(stitch, "_nets", return_value=["GND"]), mock.patch.object(stitch, "_graph", return_value=graph), \
                mock.patch.object(stitch, "_owed", return_value=owed), mock.patch.object(stitch, "_sites", return_value=[]), \
                mock.patch.object(stitch, "debts", return_value=left):
            paid = stitch.stitch(router)
        self.assertEqual([(row["at"], row["pads"], row["had"], row["have"], row["needs"], row["met"]) for row in paid["rows"]],
                         [([1.0, 1.0], ["C2.2", "U9.2"], 3, 3, 5, False), ([1.0, 1.0], ["C14.2"], 2, 2, 5, False)])
        self.assertTrue(paid["rows"][0]["said"].startswith("2 via(s) are owed and none is added here"), paid["rows"][0])
        self.assertTrue(paid["rows"][1]["said"].startswith("3 via(s) are owed and none is added here"), paid["rows"][1])
        self.assertEqual((paid["added"], paid["left"]), (0, left))
        # what names a debt: the vias its group had before the call - the places this call added are left out
        self.assertEqual(stitch._group_key("GND", graph, groups[1], {(2.0, 1.0)}), ("GND", frozenset({(1.0, 1.0)})))


# ----------------------------------------------------------------------------------- a parted pour (B-330, V2-POUR-REJOIN)
WIDE = [(12.0, 22.0), (24.0, 22.0), (24.0, 28.0), (12.0, 28.0)]           # the pour of ground a track will part


def parted_scene(name: str = "parted", plane=RING, hole_at=(25.0, 15.0), foreign=None) -> Board:
    """A pour of ground of 12 x 6 mm on F.Cu with an SMD pad of ground at each end, and a track of ANOTHER net across it
    from edge to edge: KiCad fills two pieces, each on its pad alone. The ground plane on In1.Cu (`plane`) lies under
    them and hangs on a through-hole pad of ground (`hole_at`); nothing joins the pour to it. `foreign`: the outline
    of a pour of a third net, PWR, on In2.Cu - it hangs on a through-hole pad of PWR at (27, 25). As KiCad filled it."""
    def footprint(ref: str, number: int, at, pad: str) -> str:
        base = 0xE0100 + 16 * number
        return (f'\t(footprint "T:{ref}" (layer "F.Cu") (uuid "00000000-0000-4000-8000-{base:012x}") (at {at[0]:g} {at[1]:g})\n'
                f'\t\t(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-{base + 1:012x}") '
                '(effects (font (size 1 1) (thickness 0.15))))\n'
                f'\t\t(property "Value" "{ref}" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-{base + 2:012x}") '
                '(effects (font (size 1 1) (thickness 0.15))))\n'
                + pad.format(uuid=f"00000000-0000-4000-8000-{base + 3:012x}") + '\t)\n')
    smd = '\t\t(attr smd)\n\t\t(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net 1 "GND") (uuid "{uuid}"))\n'
    hole = ('\t\t(attr through_hole)\n\t\t(pad "1" thru_hole circle (at 0 0) (size 1.6 1.6) (drill 0.8) (layers "*.Cu") '
            '(net 1 "GND") (uuid "{uuid}"))\n')
    text = scenes.HEAD_4 + '\t(net 1 "GND")\n\t(net 2 "SIG")\n' + ('\t(net 3 "PWR")\n' if foreign else "")
    text += footprint("P1", 1, (13.5, 25.0), smd) + footprint("P2", 2, (22.5, 25.0), smd) + footprint("J1", 3, hole_at, hole)
    if foreign:
        text += footprint("J2", 4, (27.0, 25.0), hole.replace('(net 1 "GND")', '(net 3 "PWR")'))
    text += ('\t(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") '
             '(uuid "00000000-0000-4000-8000-000000000999"))\n)\n')
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    drawn_path = folder / "drawn.kicad_pcb"
    drawn_path.write_text(text, encoding="utf-8")
    drawn = Board.load(drawn_path)
    drawn.seed_uuids(0)
    drawn.add_zone("GND", ["In1.Cu"], list(plane), name="ground plane", connect_pads="yes")
    drawn.add_zone("GND", ["F.Cu"], WIDE, name="a pour of ground", priority=1)
    if foreign:
        drawn.add_zone("PWR", ["In2.Cu"], list(foreign), name="a pour of another net", connect_pads="yes")
    drawn.add_track("SIG", "F.Cu", (18.0, 20.5), (18.0, 29.5), 0.25)                  # the copper that parts the pour
    board = Board.load(drawn.save(folder / "filled.kicad_pcb", fill=True))
    board.seed_uuids("rejoin")
    return board


class TheRejoining(unittest.TestCase):
    def test_the_rest_of_the_net_is_the_piece_with_the_most_pads_then_the_larger_fill(self):
        """No KiCad: the pieces of a net out of the judge's graph (a stand-in with what `_pieces_of_the_net` reads)."""
        def square(x: float, size: float) -> Polygon:
            return Polygon([(x, 0.0), (x + size, 0.0), (x + size, size), (x, size)])
        graph = mock.Mock()
        graph.pieces = [("F.Cu", square(0.0, 2.0), None), ("F.Cu", square(5.0, 3.0), None), ("In1.Cu", square(0.0, 10.0), None)]
        graph.index = {("piece", 0): 10, ("piece", 1): 11, ("piece", 2): 12}
        graph.pad_of = {number: mock.Mock() for number in range(4)}
        for number, name in enumerate(("A.1", "B.1", "D.1", "C.1")):
            graph.pad_of[number].name = name
        label = {0: 0, 10: 0, 1: 1, 11: 1, 2: 2, 3: 2, 12: 2}                           # three pieces; the third has two pads
        graph.components.return_value = (label, {0: [0], 1: [1], 2: [2, 3]})
        rest, pieces = stitch._pieces_of_the_net(graph)
        self.assertEqual(rest, 2)                                                       # the most pads
        self.assertEqual([(piece["pads"], sorted(piece["fill"]), piece["area"]) for piece in pieces],
                         [(["A.1"], ["F.Cu"], 4.0), (["B.1"], ["F.Cu"], 9.0), (["C.1", "D.1"], ["In1.Cu"], 100.0)])
        self.assertEqual(pieces[0]["key"], (("A.1",), ("F.Cu",), 4.0))                  # what names a piece from one reading to the next
        self.assertEqual(sorted(stitch._over(pieces, pieces[0])), ["F.Cu", "In1.Cu"])   # the fill of the OTHER pieces
        self.assertEqual([polygon.area for polygon in stitch._over(pieces, pieces[0])["F.Cu"]], [9.0])
        graph.components.return_value = (label, {0: [0], 1: [1], 2: [2]})               # one pad each: the larger fill
        self.assertEqual(stitch._pieces_of_the_net(graph)[0], 2)
        graph.pieces, graph.index = [], {}                                              # no fill at all: the first of equals
        graph.components.return_value = ({0: 0, 1: 1}, {0: [0], 1: [1]})
        rest, pieces = stitch._pieces_of_the_net(graph)
        self.assertEqual((rest, [piece["fill"] for piece in pieces]), (0, [{}, {}]))
        graph.components.return_value = ({}, {})
        self.assertEqual(stitch._pieces_of_the_net(graph), (None, []))

    def test_the_switch(self):
        with mock.patch.dict(os.environ, {"PCBX_TRY": stitch.REJOIN}):
            self.assertTrue(stitch.rejoin_on())

    def test_a_pour_a_track_parted_is_one_with_its_net_again_and_the_count_is_paid(self):
        laid = []
        for _again in range(2):                                                         # the same board: the same vias
            board = parted_scene()
            before = board.dumps()
            router = a_router(board)
            found = stitch.parted(router)
            self.assertEqual([(row["net"], row["pads"], row["layers"], row["over"]) for row in found],
                             [("GND", ["P1.1"], ["F.Cu"], True), ("GND", ["P2.1"], ["F.Cu"], True)])
            self.assertEqual(board.dumps(), before)                                     # a reading: nothing is written
            self.assertEqual(len(router.groups("GND")), 3)                              # the plane with its hole, and the two pieces
            done = stitch.rejoin(router)
            self.assertEqual((done["added"], done["joined"]), (2, {"GND": 2}), done["rows"])
            self.assertEqual([(row["pads"], row["layers"], row["said"]) for row in done["rows"]],
                             [(["P1.1"], ["F.Cu"], ""), (["P2.1"], ["F.Cu"], "")])
            self.assertEqual(stitch.parted(router), [])                                 # the judge's graph: one piece
            self.assertEqual(len(router.groups("GND")), 1)                              # ... and the router's own count
            pour, plane, track = Polygon(WIDE), Polygon(RING), LineString([(18.0, 20.5), (18.0, 29.5)]).buffer(0.125)
            for row, side in zip(done["rows"], (lambda x: x < 18.0, lambda x: x > 18.0)):
                x, y = row["at"]
                land = Point(x, y).buffer(0.3 - 1e-6)
                self.assertTrue(side(x), row)                                           # in ITS piece
                self.assertTrue(pour.contains(land) and plane.contains(land), row)      # the land in the pour, over the plane
                self.assertGreater(track.distance(land), 0.2 - 1e-6, row)               # clear of the track that parted the pour
            # the layer changes these vias make owe their count, and `rejoin` pays it: the judge owes nothing afterwards
            self.assertIsNotNone(done["stitched"])
            self.assertEqual((done["stitched"]["left"], stitch.debts(router)), ([], []))
            self.assertEqual(len(board.vias), 2 + done["stitched"]["added"])
            self.assertEqual(done["uuids"], {via.uuid for via in board.vias})
            # KiCad's own fill of the result counts the net whole (the count that goes into run.json: N-018)
            from pcbx.route.connectivity import Connectivity
            filled = Board.load(board.save(Path(str(board.path)).with_name("after.kicad_pcb"), fill=True))
            self.assertEqual(Connectivity(filled).by_net().get("GND", 0), 0)
            # a second call finds nothing parted and lays nothing
            again = stitch.rejoin(router)
            self.assertEqual((again["added"], again["rows"], again["joined"], again["stitched"]), (0, [], {}, None))
            laid.append(sorted(row["at"] for row in done["rows"]))
        self.assertEqual(laid[0], laid[1])

    def test_a_piece_no_fill_of_the_net_lies_over_is_said_and_left(self):
        half = [(10.6, 10.6), (17.0, 10.6), (17.0, 29.4), (10.6, 29.4)]                  # the plane ends before the track
        board = parted_scene("half", plane=half, hole_at=(13.0, 15.0))
        router = a_router(board)
        self.assertEqual([(row["pads"], row["over"]) for row in stitch.parted(router)], [(["P1.1"], True), (["P2.1"], False)])
        done = stitch.rejoin(router)
        self.assertEqual((done["added"], done["joined"]), (1, {"GND": 1}), done["rows"])
        rows = {tuple(row["pads"]): row for row in done["rows"]}
        self.assertEqual(sorted(rows), [("P1.1",), ("P2.1",)])
        self.assertIsNotNone(rows[("P1.1",)]["at"])
        self.assertIsNone(rows[("P2.1",)]["at"])
        self.assertIn("no fill of the net lies over this piece on another layer", rows[("P2.1",)]["said"])
        self.assertEqual([row["pads"] for row in stitch.parted(router)], [["P2.1"]])    # it is still parted, and named
        # a caller whose time is over: the piece is named as not begun, nothing is laid
        late = stitch.rejoin(a_router(parted_scene("late")), deadline=0.0)
        self.assertEqual((late["added"], late["stitched"]), (0, None))
        self.assertEqual([row["said"] for row in late["rows"]], ["not begun: the caller's time was over"] * 2)

    def test_a_row_says_the_reason_that_stopped_its_via(self):
        """B-338 (CHECKER-2 on B-330, the owner's H743: the piece of U207.3 has 0.247 mm2 where a via's land has room,
        103 cells of the grid and none of them a point of the 0.5 mm lattice - and its row said `no fill of the net lies
        over this piece`): the row names what stopped the via - no fill, no lattice point in the room, or the exact
        check with what it held against the first site. No copper is laid differently."""
        router = a_router(parted_scene("reason"))
        fill = {"F.Cu": [Polygon(WIDE)]}
        # room of 0.3 x 0.3 mm between the lattice's points (x 15.6 .. 15.9, y 25.6 .. 25.9): no site, and it is said
        told: dict = {}
        small = {"In1.Cu": [Polygon([(15.3, 25.3), (16.2, 25.3), (16.2, 26.2), (15.3, 26.2)])]}
        self.assertEqual(stitch._sites(router, "GND", {"shapes": [fill, small], "bodies": [0, 1]}, 0.6, told), [])
        self.assertAlmostEqual(told["lattice"], 0.09, delta=0.002)
        self.assertNotIn("foreign", told)
        # room that holds lattice points: they are the sites, and nothing is told
        told = {}
        wide = {"In1.Cu": [Polygon([(15.1, 24.6), (16.4, 24.6), (16.4, 25.9), (15.1, 25.9)])]}
        sites = stitch._sites(router, "GND", {"shapes": [fill, wide], "bodies": [0, 1]}, 0.6, told)
        self.assertEqual(sorted(sites), [(15.5, 25.0), (15.5, 25.5), (16.0, 25.0), (16.0, 25.5)])
        self.assertEqual(told, {})
        # no fill over each other at all: nothing is told (the old sentence is the true one then)
        told = {}
        apart = {"In1.Cu": [Polygon([(26.0, 12.0), (28.0, 12.0), (28.0, 14.0), (26.0, 14.0)])]}
        self.assertEqual(stitch._sites(router, "GND", {"shapes": [fill, apart], "bodies": [0, 1]}, 0.6, told), [])
        self.assertEqual(told, {})

        def no_lattice_point(_router, _net, _entry, _size, told=None):
            told["lattice"] = 0.2474
            return []
        before = sorted(via.uuid for via in router.board.vias)
        with mock.patch.object(stitch, "_sites", side_effect=no_lattice_point):
            done = stitch.rejoin(router)
        self.assertEqual((done["added"], sorted(via.uuid for via in router.board.vias)), (0, before))
        self.assertEqual({row["said"] for row in done["rows"]}, {
            "the fills lie over each other with room for a via's land (0.2474 mm2 outside every other net's pour), but no point "
            "of the 0.5 mm lattice the sites are asked on lies in it: no via was tried"})
        refused = [{"type": "via_in_pad", "other": "pad U207.3", "value": -0.1}]
        with mock.patch.object(router, "_problems", return_value=refused):
            done = stitch.rejoin(router)
        self.assertEqual(done["added"], 0)
        for row in done["rows"]:
            self.assertRegex(row["said"], r"^no place in the piece's own fill passes the exact check \(\d+ asked; the first: "
                                         r"via_in_pad against pad U207\.3\)$")
        self.assertEqual(stitch._first_problem(["odd"]), "odd")
        self.assertEqual(stitch._first_problem([]), "")

    def test_no_via_stands_in_another_nets_pour_on_any_layer_it_passes(self):
        """A pour of PWR on In2.Cu under the whole right piece and under the right edge of the left one."""
        under = [(17.0, 20.0), (29.0, 20.0), (29.0, 29.0), (17.0, 29.0)]
        board = parted_scene("foreign", foreign=under)
        router = a_router(board)
        other = next(zone for zone in board.copper_zones if zone.net == "PWR")
        pour_before = other.fill("In2.Cu")
        self.assertGreater(pour_before.area, 80.0)                                      # KiCad filled it (it hangs on J2)
        closed = stitch._foreign(router, "GND", 0.6)                                    # ... and round it no via of GND stands
        self.assertTrue(closed.contains(Point(22.0, 25.0)) and closed.contains(Point(16.6, 25.0)))
        self.assertFalse(closed.contains(Point(16.4, 25.0)))                            # 0.3 of land + 0.2 of clearance from x = 17
        self.assertIs(stitch._foreign(router, "GND", 0.6), closed)                      # read once for a router on its board
        self.assertEqual([(row["pads"], row["over"]) for row in stitch.parted(router)], [(["P1.1"], True), (["P2.1"], False)])
        done = stitch.rejoin(router)
        self.assertEqual((done["added"], done["joined"]), (1, {"GND": 1}), done["rows"])
        rows = {tuple(row["pads"]): row for row in done["rows"]}
        self.assertIsNotNone(rows[("P1.1",)]["at"])
        self.assertEqual((rows[("P2.1",)]["at"], rows[("P2.1",)]["taken_back"]), (None, False))
        self.assertIn("another net's pour lies on a layer the via would pass", rows[("P2.1",)]["said"])
        self.assertIn("no via in another net's pour", rows[("P2.1",)]["said"])
        self.assertEqual(stitch.debts(router), [])                                      # the count of the one join is paid
        self.assertGreaterEqual(len(board.vias), NEEDED)
        for via in board.vias:                                                          # the join and every via of its count
            self.assertGreaterEqual(pour_before.distance(Point(via.x, via.y)), 0.3 + 0.2 - 1e-6, (via.x, via.y))
            self.assertLess(via.x, 18.0)                                                # all of them in the left piece
        # KiCad's next fill leaves the other net's pour exactly as it was: nothing was cut out of it
        filled = Board.load(board.save(Path(str(board.path)).with_name("after.kicad_pcb"), fill=True))
        pour_after = next(zone for zone in filled.copper_zones if zone.net == "PWR").fill("In2.Cu")
        self.assertAlmostEqual(pour_after.area, pour_before.area, places=6)
        self.assertLess(pour_after.symmetric_difference(pour_before).area, 1e-6)

    def test_a_join_that_cannot_pay_its_count_is_taken_back_and_its_piece_not_asked_again(self):
        """The plane reaches under the left piece with a tab of 1.3 x 0.95 mm only: room for the land of ONE via where
        the judge asks NEEDED for the net's current."""
        tab = [(10.6, 10.6), (29.4, 10.6), (29.4, 21.0), (13.3, 21.0), (13.3, 22.95), (10.6, 22.95)]
        board = parted_scene("tab", plane=tab)
        router = a_router(board)
        before = board.dumps()
        self.assertEqual([(row["pads"], row["over"]) for row in stitch.parted(router)], [(["P1.1"], True), (["P2.1"], False)])
        done = stitch.rejoin(router)
        self.assertEqual((done["added"], done["joined"], done["stitched"], done["uuids"]), (0, {}, None, set()), done["rows"])
        rows = {tuple(row["pads"]): row for row in done["rows"]}
        row = rows[("P1.1",)]
        self.assertEqual((row["at"], row["taken_back"]), (None, True), row)
        self.assertIn("and taken back", row["said"])
        self.assertIn(f"needs {NEEDED} via(s) for {AMPS:g} A", row["said"])
        self.assertIn("HR-PWR-01 (c)", row["said"])
        self.assertIn("no fill of the net lies over this piece", rows[("P2.1",)]["said"])
        # the board is as it was before the piece was asked, and so is the router
        self.assertEqual(len(board.vias), 0)
        self.assertEqual(board.dumps(), before)
        self.assertEqual([item for item in router.laid if type(item).__name__ == "Via"], [])
        self.assertEqual(len(router.groups("GND")), 3)
        self.assertEqual([row["pads"] for row in stitch.parted(router)], [["P1.1"], ["P2.1"]])
        # the caller's memory: a piece named in `skip` is not asked again
        again = stitch.rejoin(router, skip=[["P1.1"]])
        self.assertEqual([row["pads"] for row in again["rows"]], [["P2.1"]])
        self.assertEqual(len(board.vias), 0)

    def test_which_layer_change_owes_more_than_before(self):
        """No KiCad: the debts of a net by the vias of each group, the new vias left out of the name."""
        rows = [{"net": "GND", "owes": 3, "vias": [[1.0, 1.0], [2.0, 2.0]]}, {"net": "GND", "owes": 1, "vias": [[9.0, 9.0]]},
                {"net": "5V", "owes": 7, "vias": [[5.0, 5.0]]}]
        before = stitch._owed_by_group(rows, "GND")
        self.assertEqual(before, {frozenset({(1.0, 1.0), (2.0, 2.0)}): 3, frozenset({(9.0, 9.0)}): 1})
        # a via was added to the first group and it owes one fewer; a group of new vias alone owes two
        after = stitch._owed_by_group([{"net": "GND", "owes": 2, "vias": [[1.0, 1.0], [2.0, 2.0], [3.0, 3.0]]},
                                       {"net": "GND", "owes": 2, "vias": [[4.0, 4.0], [3.5, 3.5]]}], "GND",
                                      without=[(3.0, 3.0), (4.0, 4.0), (3.5, 3.5)])
        self.assertEqual(after, {frozenset({(1.0, 1.0), (2.0, 2.0)}): 2, frozenset(): 2})
        self.assertEqual({key: owes for key, owes in after.items() if owes > before.get(key, 0)}, {frozenset(): 2})
