"""
The exits of an area on its edge (pcbx.area.pins) - the boundary pins of tasks A-103 / A-104.

  * exits on one stretch of edge stand side by side in the order of their ideal places, each as near to its ideal
    place as its neighbours allow (least squares; unequal widths; between two neighbours the LARGER of their two
    clearances; the ends of the stretch held);
  * a ring that is usable all round is cut where no exit wants to be - exits round its closing corner stay together;
  * a stretch that is over-asked gives exits to the nearest stretch with room (the shorter way round the ring); a net
    no stretch has room for is named, never dropped;
  * the usable stretches of an edge: the whole ring inside the board, the part that keeps off the board's own edge,
    what a closed shape leaves;
  * on the placement fixture (place_blocks: the controller and the USB connector stand): the nets of an area round
    the controller are told apart - internal, outgoing (also towards a part that has no place yet), on a plane -,
    every outgoing net has ONE exit ON the edge, towards where it goes, no two exits of a layer nearer than their
    needs, and the same call gives the same pins;
  * an exit is as wide as what crosses the edge carries: the smaller of the two sums of pad currents on its two sides
    (the sense line of a 25 A net is a signal track); a conductor that no stretch of the edge can hold is set aside,
    named, and takes no room from the exits that can be placed;
  * what stands at the edge (pads, holes, rule areas without tracks: `standing`) keeps every exit of its layer half
    ITS OWN track and its clearance away - the widest exits are set first, each width with the places its own reach
    leaves, a narrow exit beside a wide one stands where the narrow one may;
  * a stretch of places for the MIDDLE of an exit (what bounds it is grown by the exit's reach already) is not asked
    for the exit's width a second time: an exit stands at its very ends, one exit anywhere in it - only where the
    ring of the edge closes, the first exit behind that point and the last before it are neighbours.
"""
import json
import math
import unittest
from pathlib import Path

from shapely.geometry import LineString, Point, box

from pcbx import rules as rules_module
from pcbx.area import Area, AreaError
from pcbx.area import pins
from pcbx.project import Project

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "pcbx" / "tests" / "fixtures" / "c" / "place_blocks.kicad_pcb"
# the fixture's board is (100, 100) - (160, 140); U1 stands at (125, 118), the USB connector J1 at (104, 120)
U1_BOX = [(118, 110), (132, 110), (132, 126), (118, 126)]


def fixture_classes() -> dict:
    return json.loads(FIXTURE.with_suffix(".classes.json").read_text(encoding="utf-8"))


def rules_for(board, width=0.2, clearance=0.2, wide=()) -> dict:
    """A rules.json of the test's own: every net of the board with one width on every layer (`wide`: {net: width})."""
    wide = dict(wide)
    return {"nets": {net: {"width_mm": {layer: wide.get(net, width) for layer in board.copper_layers},
                           "clearance_mm": clearance, "layers_allowed": list(board.copper_layers)}
                     for net in board.net_pads() if net}}


# what rules.json holds of a net WITH a current (esc_rev1, 2026-12-07: 24.7 A are 83.73 mm of outer copper)
INPUTS = {"dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "plane_layer": None, "plane_dist_mm": None,
          "plane_area_in2": None, "mode": "revised", "project_width_mm": 0.25, "project_min_mm": 0.1}


def with_a_current(rules: dict, net: str, amps: float, width: float, pad_amps=()) -> dict:
    """`rules` with `net` as rules.json has a net that carries a current: its width for the whole of it on every
    layer, what that was calculated from, and the pads that source or sink less (`pad_amps`)."""
    entry = rules["nets"][net]
    layers = list(entry["width_mm"])
    entry.update({"amps": amps, "width_mm": {layer: width for layer in layers}, "width_min_mm": {layer: width for layer in layers},
                  "pad_amps": dict(pad_amps), "width_inputs": {layer: dict(INPUTS, current_a=amps) for layer in layers}})
    return rules


def exit_(ideal, width, clearance, net=None) -> dict:
    """A request as pins.assign and pins._side_by_side take it."""
    entry = {"ideal": ideal, "width": width, "clearance": clearance}
    if net is not None:
        entry["net"] = net
    return entry


class TestSideBySide(unittest.TestCase):
    def places(self, items, low=0.0, high=10.0):
        found = pins._side_by_side(items, low, high)
        return None if found is None else [round(place, 6) for place in found]

    def test_exits_keep_their_ideal_places_where_they_do_not_meet(self):
        self.assertEqual(self.places([exit_(2.0, 0.6, 0.2), exit_(5.0, 0.6, 0.2)]), [2.0, 5.0])
        self.assertEqual(self.places([]), [])

    def test_exits_that_meet_stand_side_by_side_round_their_ideal_places(self):
        # two tracks of 0.6 mm with 0.2 mm between their copper: 0.8 mm from middle to middle
        self.assertEqual(self.places([exit_(5.0, 0.6, 0.2), exit_(5.0, 0.6, 0.2)]), [4.6, 5.4])

    def test_between_two_neighbours_the_larger_clearance_counts(self):
        """A net with a wide clearance among signals: its neighbours keep ITS clearance, not the mean of the two."""
        places = self.places([exit_(5.0, 0.2, 0.2), exit_(5.0, 0.2, 0.5), exit_(5.0, 0.2, 0.2)])
        self.assertEqual(places, [4.3, 5.0, 5.7])                     # 0.1 + 0.1 + 0.5 from middle to middle, both ways
        self.assertAlmostEqual(pins._apart(exit_(0, 0.2, 0.2), exit_(0, 1.0, 0.6)), 0.1 + 0.5 + 0.6, places=9)
        self.assertAlmostEqual(pins._span([exit_(0, 0.2, 0.2), exit_(0, 1.0, 0.6)]), (0.1 + 0.2) + 1.2 + (0.5 + 0.6), places=9)

    def test_the_ends_of_the_stretch_are_held(self):
        # the first exit keeps half its track and its clearance from the low end, the last one from the high end
        self.assertEqual(self.places([exit_(0.1, 0.6, 0.2), exit_(0.2, 1.6, 0.2)]), [0.5, 1.8])
        self.assertEqual(self.places([exit_(9.9, 0.6, 0.2), exit_(9.95, 0.6, 0.2)]), [8.7, 9.5])
        self.assertIsNone(pins._side_by_side([exit_(1.0, 5.6, 0.2), exit_(2.0, 5.6, 0.2)], 0.0, 10.0))


class TestAssign(unittest.TestCase):
    def slots(self, served):
        return {entry["net"]: round(entry["slot"], 3) for entry in served}

    def test_a_whole_ring_is_cut_where_no_exit_wants_to_be(self):
        """Three exits round the closing corner of a ring of 40 mm: they stay together, 0.4 mm apart."""
        served, unserved = pins.assign([exit_(39.9, 0.2, 0.2, "A"), exit_(0.1, 0.2, 0.2, "B"), exit_(0.2, 0.2, 0.2, "C")],
                                       40.0, [(0.0, 40.0)])
        self.assertEqual(unserved, [])
        self.assertEqual(self.slots(served), {"A": 39.667, "B": 0.067, "C": 0.467})
        self.assertEqual([entry["net"] for entry in served], ["B", "C", "A"])          # sorted by their slot
        for entry in served:                                           # the ideal places are told as they were given
            self.assertAlmostEqual(entry["ideal"], {"A": 39.9, "B": 0.1, "C": 0.2}[entry["net"]], places=9)
        one, _none = pins.assign([exit_(0.0, 0.6, 0.4, "A")], 40.0, [(0.0, 40.0)])
        self.assertEqual(self.slots(one), {"A": 0.0})
        same, _none = pins.assign([exit_(7.0, 0.6, 0.4, name) for name in "ABC"], 40.0, [(0.0, 40.0)])
        self.assertEqual(self.slots(same), {"A": 6.0, "B": 7.0, "C": 8.0})

    def test_an_over_asked_stretch_gives_exits_to_the_nearest_one_with_room(self):
        requests = [exit_(1.0, 1.6, 0.4, "A"), exit_(1.5, 1.6, 0.4, "B"), exit_(2.0, 1.6, 0.4, "C"), exit_(30.0, 0.6, 0.4, "D")]
        served, unserved = pins.assign(requests, 40.0, [(0.0, 5.0), (20.0, 35.0)])
        self.assertEqual(unserved, [])
        # three tracks of 1.6 mm take 6.4 mm of edge, the stretch has 5: A lies farthest from its middle and goes to
        # the other stretch - by the shorter way round the ring, to its near end (half its track and its clearance in)
        self.assertEqual(self.slots(served), {"B": 1.2, "C": 3.2, "D": 30.0, "A": 33.8})
        self.assertAlmostEqual(next(entry["moved"] for entry in served if entry["net"] == "A"), 7.2, places=9)
        # an exit between two stretches goes to the nearer one
        served, _none = pins.assign([exit_(39.0, 0.6, 0.4, "A"), exit_(12.0, 0.6, 0.4, "B")], 40.0, [(0.0, 5.0), (20.0, 30.0)])
        self.assertEqual(self.slots(served), {"A": 0.7, "B": 4.3})

    def test_a_net_the_edge_has_no_room_for_is_named(self):
        served, unserved = pins.assign([exit_(1.0, 8.6, 0.4, "A")], 40.0, [(0.0, 5.0), (20.0, 25.0)])
        self.assertEqual(served, [])
        self.assertEqual([(entry["net"], entry["width"]) for entry in unserved], [("A", 8.6)])
        self.assertIn("no room left", unserved[0]["why"])
        served, unserved = pins.assign([exit_(0.0, 0.6, 0.4, "A")], 40.0, [])
        self.assertEqual((served, unserved[0]["net"]), ([], "A"))
        self.assertIn("no stretch", unserved[0]["why"])
        self.assertEqual(pins.assign([], 40.0, [(0.0, 40.0)]), ([], []))

    def test_a_stretch_of_places_for_the_middle_of_an_exit_is_not_asked_for_its_width_again(self):
        """esc_rev1, the CHECKER's proof by KiCad (2026-12-07): what bounds these stretches was grown by the exit's reach
        already; a track of 0.98 mm with 0.15 mm clearance crosses the edge clean in the middle of each of them."""
        wide = exit_(0.0, 0.98, 0.15, "5V")
        for start, length_of_it in ((10.0, 1.158), (10.0, 0.695), (10.0, 0.66), (10.0, 0.565), (10.0, 0.0)):
            stretch = [(start, start + length_of_it)]
            middle = start + length_of_it / 2.0
            served, unserved = pins.assign([dict(wide, ideal=middle)], 40.0, stretch, soft=True)
            self.assertEqual((unserved, self.slots(served)), ([], {"5V": round(middle, 3)}), length_of_it)
            # ... and it may stand at the stretch's very ends: an ideal place beyond them is brought to the end
            served, _none = pins.assign([dict(wide, ideal=start - 3.0)], 40.0, stretch, soft=True)
            self.assertEqual(self.slots(served), {"5V": round(start, 3)})
            served, _none = pins.assign([dict(wide, ideal=start + 5.0)], 40.0, stretch, soft=True)
            self.assertEqual(self.slots(served), {"5V": round(start + length_of_it, 3)})
        # asked the old way - each end a wall the exit keeps half its track and its clearance from - 1.158 mm are no room
        served, unserved = pins.assign([dict(wide, ideal=10.5)], 40.0, [(10.0, 11.158)])
        self.assertEqual((served, [entry["net"] for entry in unserved]), ([], ["5V"]))
        # two exits in one such stretch keep their distance from EACH OTHER, no more: 0.2 + 0.2 between their middles
        pair = [exit_(10.3, 0.2, 0.2, "A"), exit_(10.3, 0.2, 0.2, "B")]
        served, unserved = pins.assign(pair, 40.0, [(10.0, 10.4)], soft=True)
        self.assertEqual((unserved, self.slots(served)), ([], {"A": 10.0, "B": 10.4}))
        served, unserved = pins.assign(pair, 40.0, [(10.0, 10.39)], soft=True)             # one hundredth short: one of them goes
        self.assertEqual((len(served), len(unserved)), (1, 1))

    def test_where_the_ring_closes_the_first_and_the_last_exit_are_neighbours(self):
        """A stretch that runs through the ring's closing point comes as two - (36, 40) and (0, 4) of a ring of 40 mm:
        an exit at 40 and one at 0 would be ONE place. Each keeps half its track and its clearance from that point."""
        pair = [exit_(39.9, 0.2, 0.2, "A"), exit_(0.1, 0.2, 0.2, "B")]
        served, unserved = pins.assign(pair, 40.0, [(0.0, 4.0), (36.0, 40.0)], soft=True)
        self.assertEqual((unserved, self.slots(served)), ([], {"A": 39.7, "B": 0.3}))
        made = [{"net": entry["net"], "layer": "F.Cu", "slot": entry["slot"], "width_mm": 0.2, "clearance_mm": 0.2} for entry in served]
        self.assertEqual(pins.gaps_hold(made, 40.0), [])
        # the other ends of the two stretches are free: an exit stands on them
        served, _none = pins.assign([exit_(10.0, 0.2, 0.2, "A"), exit_(30.0, 0.2, 0.2, "B")], 40.0, [(0.0, 4.0), (36.0, 40.0)], soft=True)
        self.assertEqual(self.slots(served), {"A": 4.0, "B": 36.0})
        self.assertEqual(pins._hard(0.0, 4.0, 40.0, True), (True, False))
        self.assertEqual(pins._hard(36.0, 40.0, 40.0, True), (False, True))
        self.assertEqual(pins._hard(10.0, 11.0, 40.0, True), (False, False))
        self.assertEqual(pins._hard(10.0, 11.0, 40.0, False), (True, True))

    def test_what_is_given_is_not_changed_and_the_answer_is_the_same_again(self):
        requests = [exit_(3.0, 0.6, 0.4, "N2"), exit_(3.0, 0.6, 0.4, "N10")]
        before = json.dumps(requests)
        first = pins.assign(requests, 40.0, [(0.0, 40.0)])
        self.assertEqual(json.dumps(requests), before)
        self.assertEqual(pins.assign(list(reversed(requests)), 40.0, [(0.0, 40.0)]), first)
        self.assertEqual([entry["net"] for entry in first[0]], ["N2", "N10"])       # equal ideal places: natural order

    def test_a_net_with_a_wide_clearance_keeps_it_to_both_neighbours(self):
        """Signals of 0.2 mm clearance round a net that asks for 0.6 mm: KiCad counts the larger of two clearances."""
        requests = [exit_(10.0, 0.2, 0.2, "S1"), exit_(10.0, 1.0, 0.6, "HV"), exit_(10.0, 0.2, 0.2, "S2"), exit_(10.1, 0.2, 0.2, "S3")]
        served, unserved = pins.assign(requests, 60.0, [(0.0, 60.0)])
        self.assertEqual(unserved, [])
        row = sorted(served, key=lambda entry: entry["slot"])
        self.assertEqual([entry["net"] for entry in row], ["HV", "S1", "S2", "S3"])
        for first, second in zip(row, row[1:]):
            copper_gap = (second["slot"] - first["slot"]) - first["width"] / 2.0 - second["width"] / 2.0
            self.assertGreaterEqual(copper_gap, max(first["clearance"], second["clearance"]) - 1e-9, (first["net"], second["net"]))
        made = [{"net": entry["net"], "layer": "F.Cu", "slot": entry["slot"], "width_mm": entry["width"],
                 "clearance_mm": entry["clearance"]} for entry in served]
        self.assertEqual(pins.gaps_hold(made, 60.0), [])
        made[1]["slot"] = made[0]["slot"] + 0.9                        # S1 only 0.9 mm from HV: 1.2 mm are needed
        wrong = pins.gaps_hold(made, 60.0)
        self.assertEqual(len(wrong), 1)
        self.assertIn("HV", wrong[0])
        self.assertIn("1.200 mm", wrong[0])


class TestUsableStretches(unittest.TestCase):
    def test_a_ring_inside_the_board_is_usable_all_round(self):
        area = Area("a", [(10, 10), (20, 10), (20, 20), (10, 20)], ["F.Cu"])
        self.assertEqual(pins.usable_stretches(area, box(0, 0, 50, 50), 0.5), [(0.0, 40.0)])
        self.assertEqual(pins.usable_stretches(area, None, 0.5), [(0.0, 40.0)])

    def test_the_part_at_the_boards_own_edge_is_no_place_for_an_exit(self):
        """An area in the corner of the board: its two sides on the board's edge are closed."""
        area = Area("a", [(0, 0), (10, 0), (10, 10), (0, 10)], ["F.Cu"])      # the ring: top, right, bottom, left side
        found = pins.usable_stretches(area, box(0, 0, 50, 50), 0.5)
        # the right side from 0.5 mm below the board's edge, and the bottom side to 0.5 mm before it
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0][0], 10.5, places=6)
        self.assertAlmostEqual(found[0][1], 29.5, places=6)

    def test_a_closed_shape_cuts_the_edge(self):
        area = Area("a", [(10, 10), (20, 10), (20, 20), (10, 20)], ["F.Cu"])
        found = pins.usable_stretches(area, box(0, 0, 50, 50), 0.5, closed=[box(14, 9, 16, 11)])
        self.assertEqual(len(found), 2)                                # the top side lost 14 .. 16
        self.assertAlmostEqual(found[0][0], 0.0, places=6)
        self.assertAlmostEqual(found[0][1], 4.0, places=6)
        self.assertAlmostEqual(found[1][0], 6.0, places=6)
        self.assertAlmostEqual(found[1][1], 40.0, places=6)
        self.assertEqual(pins.usable_stretches(area, box(100, 100, 150, 150), 0.5), [])      # an area off the board

    def test_no_exit_stands_at_a_corner(self):
        """Two exits on the two sides of a corner are nearer to each other than along the edge: round a corner where the
        edges meet at the angle phi a disc of apart / (2 sin(phi / 2)) is closed."""
        area = Area("a", [(10, 10), (20, 10), (20, 20), (10, 20)], ["F.Cu"])
        discs = pins.corner_room(area, 0.4)
        self.assertEqual(len(discs), 4)
        radius = 0.4 / math.sqrt(2.0)
        found = pins.usable_stretches(area, box(0, 0, 50, 50), 0.5, closed=discs)
        self.assertEqual(len(found), 4)                                # the four sides, each less its two corners
        for number, (start, end) in enumerate(found):
            # the disc is drawn a hair wider than the formula (over the chords of the drawn circle and the last digit
            # of a place): an exit may stand ON its edge, and is then `apart` from the one round the corner in fact
            self.assertGreaterEqual(start, 10.0 * number + radius)
            self.assertLessEqual(start, 10.0 * number + radius * 1.002 + 0.0002)
            self.assertLessEqual(end, 10.0 * (number + 1) - radius)
            self.assertGreaterEqual(end, 10.0 * (number + 1) - radius * 1.002 - 0.0002)
        apart = Point(10.0 + found[0][0], 10.0).distance(Point(10.0, 20.0 - (found[3][1] - 30.0)))
        self.assertGreaterEqual(apart, 0.4)                            # the first place of the top side, the last of the left
        # a vertex where the edge runs straight on is no corner; a sharp corner keeps the exits farther off
        odd = Area("odd", [(0, 0), (10, 0), (20, 0), (20, 10), (10, 3)], ["F.Cu"])
        at = [(round(disc.centroid.x, 3) + 0.0, round(disc.centroid.y, 3) + 0.0) for disc in pins.corner_room(odd, 0.4)]
        self.assertEqual(at, [(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (10.0, 3.0)])
        sharp, square = pins.corner_room(odd, 0.4)[0], pins.corner_room(odd, 0.4)[1]
        self.assertGreater(sharp.area, 4.0 * square.area)


class TestTheControllersArea(unittest.TestCase):
    """place_blocks: U1 with its capacitor C1 stands; the USB connector J1 stands at the left edge of the board."""

    @classmethod
    def setUpClass(cls):
        cls.board = Project.open(FIXTURE).board()
        cls.area = Area("u1", U1_BOX, ["F.Cu", "B.Cu"])
        cls.rules = rules_for(cls.board)
        cls.found = pins.exits_of(cls.board, cls.area, cls.rules, fixture_classes(), None)

    def test_the_nets_of_the_area_are_told_apart(self):
        nets = self.found["nets"]
        self.assertEqual(nets["/DP"]["kind"], "outgoing")              # U1 to the connector outside
        self.assertEqual(nets["/DM"]["kind"], "outgoing")
        self.assertTrue(nets["/DP"]["outside"] and all(name.startswith("J1.") for name in nets["/DP"]["outside"]))
        self.assertEqual(nets["/DP"]["away"], 0)
        # a net whose other pads have no place yet leaves all the same (the judge asks every net that leaves for its
        # exit): the crystal's legs, the supply with its capacitors that are still off the board
        self.assertEqual((nets["/XI"]["kind"], nets["/XI"]["outside"]), ("outgoing", []))
        self.assertGreaterEqual(nets["/XI"]["away"], 1)
        self.assertEqual(nets["+3V3"]["kind"], "outgoing")
        self.assertNotIn("/SW", nets)                                  # no pad of it inside
        for net, entry in nets.items():
            self.assertTrue(entry["inside"], net)
            for name in entry["inside"]:
                self.assertIn(name.split(".")[0], ("U1", "C1"), net)   # no part named: the pads that lie in the polygon
        # named by its parts, the controller's supply with all its capacitors is the area's own: internal - also
        # while two of the capacitors have no place yet; what leaves the selection still leaves
        own = Area("u1", U1_BOX, ["F.Cu", "B.Cu"], ["U1", "C1", "C2", "C3"])
        mine = pins.nets_of(self.board, own, fixture_classes(), None)
        self.assertEqual(mine["+3V3"]["kind"], "internal")
        self.assertEqual(sorted({pad.fp.ref for pad in mine["+3V3"]["inside"]}), ["C1", "C2", "C3", "U1"])
        self.assertEqual(mine["/DP"]["kind"], "outgoing")
        self.assertEqual(mine["/XI"]["kind"], "outgoing")
        # with a ground plane in the plan the ground net lives on it: no pin
        plan = {"layers": [{"name": "F.Cu", "role": "signal"}, {"name": "B.Cu", "role": "gnd_plane"}]}
        planned = pins.exits_of(self.board, self.area, self.rules, fixture_classes(), plan)
        self.assertEqual(planned["nets"]["GND"]["kind"], "plane")
        self.assertNotIn("GND", [pin["net"] for pin in planned["pins"]])
        self.assertTrue(all(pin["layer"] == "F.Cu" for pin in planned["pins"]))      # the plane's layer carries no exit

    def test_every_outgoing_net_has_one_exit_on_the_edge_towards_where_it_goes(self):
        found = self.found
        ring = LineString(list(self.area.shape().exterior.coords))
        outgoing = sorted(net for net, entry in found["nets"].items() if entry["kind"] == "outgoing")
        self.assertEqual(sorted(pin["net"] for pin in found["pins"]), outgoing)
        self.assertEqual(found["unserved"], [])
        for pin in found["pins"]:
            self.assertLessEqual(ring.distance(Point(pin["at"])), 1e-4, pin["net"])       # ON the edge
            self.assertAlmostEqual(ring.project(Point(pin["at"])), pin["slot"], places=3)
            self.assertEqual((pin["width_mm"], pin["clearance_mm"], pin["need_mm"], pin["kind"]), (0.2, 0.2, 0.4, "track"))
            self.assertTrue(pin["from"].startswith(("U1.", "C1.")), pin)
            self.assertTrue(pin["to"] is None or pin["to"].startswith("part:"), pin)
        by_net = {pin["net"]: pin for pin in found["pins"]}
        for net in ("/DP", "/DM"):                                     # the connector stands to the left of the area
            self.assertAlmostEqual(by_net[net]["at"][0], 118.0, places=3, msg=net)
            self.assertEqual(by_net[net]["to"], "part:J1")
            self.assertEqual(by_net[net]["layer"], "F.Cu")
        # a net whose partner has no place yet: its exit lies at the point of the edge nearest to its pad
        leg = by_net["/XI"]
        self.assertIsNone(leg["to"])
        pad = next(pad for pad in self.board.fp("U1").pads if pad.net == "/XI")
        nearest = ring.interpolate(ring.project(Point(pad.pos)))
        self.assertLessEqual(Point(leg["ideal"]).distance(nearest), 1e-3)
        self.assertEqual(pins.gaps_hold(found["pins"], ring.length), [])
        self.assertEqual(found["edge_mm"], 60.0)
        budget = found["budget"]["F.Cu"]
        # the whole ring less its four corners: two exits round a corner must be 0.4 mm apart in fact
        self.assertEqual((budget["nets"], budget["served"]), (len(found["pins"]), len(found["pins"])))
        self.assertLessEqual(budget["usable_mm"], round(60.0 - 8 * 0.4 / math.sqrt(2.0), 3))
        self.assertGreaterEqual(budget["usable_mm"], round(60.0 - 8 * 0.4 / math.sqrt(2.0), 3) - 0.01)
        for pin in found["pins"]:                                      # ... so none stands nearer to a corner than that
            for corner in U1_BOX:
                self.assertGreaterEqual(Point(pin["at"]).distance(Point(corner)), 0.4 / math.sqrt(2.0) - 1e-4, pin["net"])
        for index, pin in enumerate(found["pins"]):                    # and every two of a layer are apart IN FACT
            for other in found["pins"][index + 1:]:
                if other["layer"] == pin["layer"]:
                    self.assertGreaterEqual(Point(pin["at"]).distance(Point(other["at"])), 0.4 - 1e-4, (pin["net"], other["net"]))
        self.assertAlmostEqual(budget["asked_mm"], 0.4 * len(found["pins"]), places=6)

    def test_the_exits_as_the_router_takes_them(self):
        exits = pins.for_router(self.found["pins"])
        self.assertEqual(len(exits), len(self.found["pins"]))
        for exit_, pin in zip(exits, self.found["pins"]):
            self.assertEqual(sorted(exit_), ["at", "layer", "net", "width_mm"])
            self.assertEqual((exit_["net"], exit_["at"], exit_["layer"]), (pin["net"], pin["at"], pin["layer"]))
        json.dumps(self.found)

    def test_a_wide_net_asks_for_its_width_and_is_a_segment(self):
        rules = rules_for(self.board, wide={"/DP": 2.0})
        found = pins.exits_of(self.board, self.area, rules, fixture_classes(), None)
        wide = next(pin for pin in found["pins"] if pin["net"] == "/DP")
        self.assertEqual((wide["width_mm"], wide["need_mm"], wide["kind"]), (2.0, 2.2, "segment"))
        ring = LineString(list(self.area.shape().exterior.coords))
        self.assertEqual(pins.gaps_hold(found["pins"], ring.length), [])     # its neighbours keep off its whole width
        narrow = next(pin for pin in found["pins"] if pin["net"] == "/DM")
        apart = abs(narrow["slot"] - wide["slot"])
        self.assertGreaterEqual(min(apart, ring.length - apart), (2.2 + 0.4) / 2.0 - 1e-6)

    def test_the_same_call_gives_the_same_pins(self):
        again = pins.exits_of(Project.open(FIXTURE).board(), Area("u1", U1_BOX, ["F.Cu", "B.Cu"]), self.rules,
                              fixture_classes(), None)
        self.assertEqual(json.dumps(again), json.dumps(self.found))

    def test_an_exit_is_as_wide_as_what_crosses_the_edge_carries(self):
        inside = list(self.found["nets"]["/DP"]["inside"])              # the controller's pad; the connector J1 is outside
        outside = list(self.found["nets"]["/DP"]["outside"])
        plain = {pin["net"]: pin for pin in self.found["pins"]}
        self.assertTrue(all(pin["current_a"] is None for pin in plain.values()))        # no net of the fixture has a current

        def exits(pad_amps):
            rules = with_a_current(rules_for(self.board), "/DP", 24.7, 83.73, pad_amps)
            return rules, pins.exits_of(self.board, self.area, rules, fixture_classes(), None)

        # a sense line: the pads inside can sink 0.1 mA of the net's 24.7 A - the project's own track, no 84 mm
        rules, found = exits({name: 0.0001 for name in inside})
        sense = next(pin for pin in found["pins"] if pin["net"] == "/DP")
        self.assertEqual((sense["width_mm"], sense["need_mm"], sense["kind"]), (0.25, 0.45, "track"))
        self.assertAlmostEqual(sense["current_a"], 0.0001 * len(inside), places=9)
        self.assertEqual(found["unserved"], [])
        # the side that carries less decides: here the pads OUTSIDE (0.5 A in all), the pad inside is not listed
        rules, found = exits({name: 0.5 / len(outside) for name in outside})
        bridge = next(pin for pin in found["pins"] if pin["net"] == "/DP")
        needed = rules_module.width_for(rules, "/DP", bridge["layer"], 0.5)
        self.assertAlmostEqual(bridge["current_a"], 0.5, places=9)
        self.assertEqual(bridge["width_mm"], max(0.25, needed))
        self.assertLess(bridge["width_mm"], 2.0)
        self.assertEqual(found["unserved"], [])
        # a net with a pad that has no place yet: what stands outside is not known - the pads inside alone bound it
        leg_inside = list(self.found["nets"]["/XI"]["inside"])
        rules = with_a_current(rules_for(self.board), "/XI", 2.0, 0.98, {name: 0.01 for name in leg_inside})
        leg = next(pin for pin in pins.exits_of(self.board, self.area, rules, fixture_classes(), None)["pins"] if pin["net"] == "/XI")
        self.assertEqual((leg["width_mm"], round(leg["current_a"], 9)), (0.25, round(0.01 * len(leg_inside), 9)))
        rules = with_a_current(rules_for(self.board), "/XI", 2.0, 0.98)
        leg = next(pin for pin in pins.exits_of(self.board, self.area, rules, fixture_classes(), None)["pins"] if pin["net"] == "/XI")
        self.assertEqual((leg["width_mm"], leg["current_a"]), (0.98, 2.0))              # every pad may carry all of it

    def test_a_conductor_no_stretch_can_hold_is_set_aside_and_takes_no_room_from_the_others(self):
        # the whole of a 24.7 A net across the edge: 83.73 mm of copper on a ring whose longest side has 16 mm
        rules = with_a_current(rules_for(self.board), "/DP", 24.7, 83.73)
        found = pins.exits_of(self.board, self.area, rules, fixture_classes(), None)
        self.assertEqual([entry["net"] for entry in found["unserved"]], ["/DP"])
        row = found["unserved"][0]
        self.assertEqual((row["layer"], row["need_mm"], row["room_mm"]), ("F.Cu", 83.93, 0.0))
        self.assertIn("83.730 mm is wider than the longest side of the area's edge (16.000 mm)", row["why"])
        self.assertIn("region", row["why"])
        # every other net has its exit, exactly where it has it on a board without that net's rule
        without = rules_for(self.board)
        del without["nets"]["/DP"]
        others = pins.exits_of(self.board, self.area, without, fixture_classes(), None)
        self.assertEqual(json.dumps(found["pins"]), json.dumps(others["pins"]))
        self.assertEqual(len(found["pins"]), len(self.found["pins"]) - 1)
        self.assertEqual(found["budget"]["F.Cu"]["usable_mm"], others["budget"]["F.Cu"]["usable_mm"])
        self.assertEqual((found["budget"]["F.Cu"]["nets"], found["budget"]["F.Cu"]["served"]),
                         (len(self.found["pins"]), len(self.found["pins"]) - 1))
        ring = LineString(list(self.area.shape().exterior.coords))
        self.assertEqual(pins.gaps_hold(found["pins"], ring.length), [])
        # a track that a side holds: 10 mm keep 7.2 mm from each corner, 1.57 mm of the left side are places for its
        # middle - it is SET FIRST, with its own reach, and the narrow exits take theirs beside it
        wide = pins.exits_of(self.board, self.area, rules_for(self.board, wide={"/DP": 10.0}), fixture_classes(), None)
        self.assertEqual(wide["unserved"], [])
        self.assertEqual(sorted(pin["net"] for pin in wide["pins"]), sorted(pin["net"] for pin in self.found["pins"]))
        fat = next(pin for pin in wide["pins"] if pin["net"] == "/DP")
        self.assertEqual((fat["width_mm"], fat["need_mm"], fat["kind"]), (10.0, 10.2, "segment"))
        self.assertAlmostEqual(fat["at"][0], 118.0, places=3)           # on the left side, towards the connector
        for corner in U1_BOX:                                           # its copper keeps to its side of the edge
            self.assertGreaterEqual(Point(fat["at"]).distance(Point(corner)), (10.0 + 0.2) / math.sqrt(2.0))
        self.assertEqual(pins.gaps_hold(wide["pins"], ring.length), [])
        for pin in wide["pins"]:                                        # the narrow ones keep THEIR room from the corners
            if pin["net"] != "/DP":
                self.assertEqual((pin["width_mm"], pin["kind"]), (0.2, "track"))
        # with their own reach the narrow exits have the whole ring less its corners - the wide one took none of it
        self.assertGreaterEqual(wide["budget"]["F.Cu"]["usable_mm"], round(60.0 - 8 * 0.4 / math.sqrt(2.0), 3) - 0.01)

    def test_what_stands_at_the_edge_keeps_the_exits_of_its_layer_off(self):
        plain = {pin["net"]: pin for pin in self.found["pins"]}
        at = plain["/DP"]["at"]
        pad = Point(at).buffer(0.25)                                    # a pad of another part, right where /DP leaves
        found = pins.exits_of(self.board, self.area, self.rules, fixture_classes(), None, standing={"F.Cu": [pad]})
        moved = {pin["net"]: pin for pin in found["pins"]}
        self.assertEqual(sorted(moved), sorted(plain))                  # every net still has its exit
        ring = LineString(list(self.area.shape().exterior.coords))
        for pin in found["pins"]:                                       # half the track and the clearance from the pad
            if pin["layer"] == "F.Cu":
                self.assertGreaterEqual(Point(pin["at"]).distance(pad), 0.2 / 2.0 + 0.2 - 1e-4, pin["net"])
        self.assertGreater(Point(moved["/DP"]["at"]).distance(Point(at)), 0.5)
        self.assertEqual(pins.gaps_hold(found["pins"], ring.length), [])
        self.assertLess(found["budget"]["F.Cu"]["usable_mm"], self.found["budget"]["F.Cu"]["usable_mm"])
        # on another layer it closes nothing here; far from the edge it closes nothing at all
        self.assertEqual(json.dumps(pins.exits_of(self.board, self.area, self.rules, fixture_classes(), None,
                                                  standing={"B.Cu": [pad]})["pins"]), json.dumps(self.found["pins"]))
        far = Point(125.0, 118.0).buffer(0.25)                          # in the middle of the area
        self.assertEqual(json.dumps(pins.exits_of(self.board, self.area, self.rules, fixture_classes(), None,
                                                  standing={"F.Cu": [far]})["pins"]), json.dumps(self.found["pins"]))
        # A NARROW EXIT BESIDE A WIDE ONE KEEPS ITS OWN ROOM from the pad: with /DM 0.98 mm wide (clearance 0.2), the pad
        # right where /DP leaves keeps /DM's middle 0.69 mm off and /DP's 0.3 mm - each half its own track and the clearance
        beside = pins.exits_of(self.board, self.area, rules_for(self.board, wide={"/DM": 0.98}), fixture_classes(), None,
                               standing={"F.Cu": [pad]})
        self.assertEqual(beside["unserved"], [])
        own = {pin["net"]: pin for pin in beside["pins"]}
        self.assertEqual(sorted(own), sorted(plain))
        self.assertGreaterEqual(Point(own["/DM"]["at"]).distance(pad), 0.98 / 2.0 + 0.2 - 1e-4)
        self.assertGreaterEqual(Point(own["/DP"]["at"]).distance(pad), 0.2 / 2.0 + 0.2 - 1e-4)
        self.assertLess(Point(own["/DP"]["at"]).distance(pad), 0.98 / 2.0 + 0.2)        # nearer than the wide one may stand
        self.assertEqual(pins.gaps_hold(beside["pins"], ring.length), [])
        # the conductor that is set aside does not widen what the others keep off: the same exits as without its rule
        fat = with_a_current(rules_for(self.board), "/DM", 24.7, 83.73)
        without = rules_for(self.board)
        del without["nets"]["/DM"]
        self.assertEqual(json.dumps(pins.exits_of(self.board, self.area, fat, fixture_classes(), None, standing={"F.Cu": [pad]})["pins"]),
                         json.dumps(pins.exits_of(self.board, self.area, without, fixture_classes(), None,
                                                  standing={"F.Cu": [pad]})["pins"]))

    def test_some_exits_are_set_again_and_the_others_stay(self):
        """A-109: `only` with `fixed` - the exits of the named nets are set again, beside the pins that keep their
        places."""
        plain = {pin["net"]: pin for pin in self.found["pins"]}
        ring = LineString(list(self.area.shape().exterior.coords))
        was = plain["/DP"]
        closed = Point(was["at"]).buffer(was["need_mm"] / 2.0)          # the place /DP stood on is closed to it
        stay = [pin for pin in self.found["pins"] if pin["net"] != "/DP"]
        again = pins.exits_of(self.board, self.area, self.rules, fixture_classes(), None,
                              standing={was["layer"]: [closed]}, only={"/DP"}, fixed=stay)
        self.assertEqual([pin["net"] for pin in again["pins"]], ["/DP"])             # it speaks of the nets of `only` alone
        self.assertEqual(again["unserved"], [])
        new = again["pins"][0]
        self.assertLess(ring.distance(Point(new["at"])), 1e-3)                       # on the edge ...
        self.assertGreater(Point(new["at"]).distance(Point(was["at"])), was["need_mm"] / 2.0)      # ... off its old place
        # beside the others, which are where they were: the whole set keeps the pins' promise
        together = stay + [new]
        self.assertEqual(pins.gaps_hold(together, ring.length), [])
        for pin in stay:
            if pin["layer"] != new["layer"]:
                continue
            apart = min((new["slot"] - pin["slot"]) % ring.length, (pin["slot"] - new["slot"]) % ring.length)
            needed = new["width_mm"] / 2.0 + pin["width_mm"] / 2.0 + max(new["clearance_mm"], pin["clearance_mm"])
            self.assertGreaterEqual(apart + 1e-6, needed, pin["net"])
        # the same call gives the same place; what was handed in is not changed
        once_more = pins.exits_of(self.board, self.area, self.rules, fixture_classes(), None,
                                  standing={was["layer"]: [closed]}, only={"/DP"}, fixed=stay)
        self.assertEqual(json.dumps(once_more["pins"]), json.dumps(again["pins"]))
        self.assertEqual(json.dumps(stay), json.dumps([pin for pin in self.found["pins"] if pin["net"] != "/DP"]))
        # WITHOUT `fixed` the net is set as if it left alone: on its ideal place, whoever stands there
        alone = pins.exits_of(self.board, self.area, self.rules, fixture_classes(), None, only={"/DP"})
        self.assertEqual(([pin["net"] for pin in alone["pins"]], alone["pins"][0]["moved_mm"]), (["/DP"], 0.0))
        # a net that is not asked for has no exit and is no `unserved` row either
        self.assertEqual(sorted(alone["nets"]), sorted(self.found["nets"]))          # the nets of the area are all told
        self.assertEqual(alone["unserved"], [])

    def test_a_net_without_a_rule_and_an_area_that_is_none(self):
        rules = rules_for(self.board)
        del rules["nets"]["/DM"]
        found = pins.exits_of(self.board, self.area, rules, fixture_classes(), None)
        self.assertNotIn("/DM", [pin["net"] for pin in found["pins"]])
        self.assertEqual([entry["net"] for entry in found["unserved"]], ["/DM"])
        self.assertIn("rules.json", found["unserved"][0]["why"])
        with self.assertRaises(AreaError):
            pins.exits_of(self.board, Area("off", [(300, 300), (310, 300), (310, 310)], ["F.Cu"]), rules)


if __name__ == "__main__":
    unittest.main()
