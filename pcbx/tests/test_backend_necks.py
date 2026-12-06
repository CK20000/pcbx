"""
B-312 - the adoption gate after the owner's decision of 2026-12-01 on the region rule (HR-SI-08, ACCEPTANCE_NOTES
N-023a ... p): pcbx/route/backends/_necks.py and the zone part of pcbx/route/backends/_adopt.py.

  N-023b  a via of another net may pass through a supply REGION when, after KiCad's fill, the region is in no more
          pieces, holds its pads and vias and its narrowest part still carries its current (IPC-2152 width of
          rules.json)
  N-023c  blame: only the new copper AT the break is taken off - the vias that bound the neck, the fence
  N-023e  what the rule as it was written before would have refused is reported, not judged
  N-023f  no cut: a via takes its antipad out of a zone and nothing more (planes, regions, ground planes)
  N-023m  an island of the input's fill that KiCad deletes at the zone's first connection is no cut
  (N-023n, an allowance for copper "lost to another zone of the input", was withdrawn the same afternoon, D-159:
          KiCad takes a zone out of a zone of lower priority whether it has fill or not - nothing is lost to it)
  N-023o  a zone without fill on the input is measured against KiCad's fill of the result without the run's copper
  N-023p  a part of the difference of two fills nowhere wider than 0.01 mm is a seam of the file, no copper; the
          tolerance of 0.1 mm2 holds for each connected part - a pocket between antipads is reported
  N-023q  a piece of fill that is the land of a via or pad of the zone's own net alone, in the hole a zone lying
          over it keeps round it, is reported and is no piece of the zone

Measure (no KiCad): the functions of _necks on plain shapes. Necks (no KiCad): region_necks on a stand-in for
pcbx.route.connectivity with fills worked out the way KiCad does it (antipads, webs below the minimum thickness
pruned). Zones (no KiCad): _rails / zone_kinds. Refined (KiCad's fill; skipped with PCBX_QUICK=1): judge() called
directly on the six-layer synthetic board with a supply region drawn on In3.Cu - a via through the region adopted,
a neck made by two vias, a fence across the region, across a supply plane and across a ground plane, a track in the
region, no rules.json. APourUnderARegion / ASupplyPourUnderARegion (KiCad's fill): the same region lying over a
pour of lower priority - of GND, and of the supply net +9V.
"""
import math
import os
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

from shapely.geometry import MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

from pcbx import kicad
from pcbx.board import Board
from pcbx.route.backends import _adopt, _common, _necks

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder-b" / "tests"
QUICK = os.environ.get("PCBX_QUICK") == "1"
SYNTH6_ROW = ROOT / "bench" / "boards" / "synth_led_6layer" / "route"
LAYER = "In3.Cu"


def polygons(shape):
    if shape.is_empty:
        return []
    return list(shape.geoms) if isinstance(shape, MultiPolygon) else [shape]


def via(net, x, y, size=0.6, layer=LAYER, name=None):
    return SimpleNamespace(uuid=name or f"{net}@{x},{y}", net=net, x=x, y=y, size=size, drill=size / 2.0,
                           layers=[layer], shape=Point(x, y).buffer(size / 2.0))


def track(net, start, end, width=0.2, layer=LAYER, name=None):
    from shapely.geometry import LineString
    return SimpleNamespace(uuid=name or f"{net}:{start}-{end}", net=net, start=start, end=end, width=width,
                           layers=[layer], shape=LineString([start, end]).buffer(width / 2.0))


def ring(net, x, y, radius, count):
    """`count` vias of 0.6 mm on a circle round (x, y): their antipads run together and fence the middle off."""
    return [via(net, round(x + radius * math.cos(2 * math.pi * step / count), 4),
                round(y + radius * math.sin(2 * math.pi * step / count), 4)) for step in range(count)]


def filled(outline, holes, reach, thickness, keep=()):
    """The fill of a zone the way KiCad makes it: the outline less the antipads (land + reach) of `holes`, webs
    narrower than `thickness` pruned; of the pieces only those that touch one of the shapes in `keep` stay
    (islands are removed) - all of them when `keep` is empty."""
    copper = outline
    if holes:
        copper = copper.difference(unary_union([item.shape.buffer(reach) for item in holes]))
    if thickness:
        copper = copper.buffer(-thickness / 2.0).buffer(thickness / 2.0, join_style=2)
        copper = copper.intersection(outline)
    pieces = [piece for piece in polygons(copper) if not keep or any(piece.intersects(shape) for shape in keep)]
    return unary_union(pieces) if pieces else Polygon()


class Measure(unittest.TestCase):
    """The judge's measure of a neck (checks_current.ring_neck / widest_way / pinch / fill_groups) as _necks has it."""

    def test_the_spokes_of_a_thermal_relief_add_up(self):
        pad = box(-0.5, -0.5, 0.5, 0.5)
        spokes = unary_union([box(-0.25, -3, 0.25, 3), box(-3, -0.25, 3, 0.25)])
        fill = unary_union([box(-6, -6, 6, 6).difference(pad.buffer(1.0, join_style=2)), spokes])
        self.assertAlmostEqual(_necks.ring_neck(pad, fill), 4 * 0.5, delta=0.03)
        self.assertAlmostEqual(_necks.ring_neck(pad, box(-6, -6, 6, 6)), 4.19, delta=0.05, msg="solid: the ring at 0.03 mm")
        self.assertEqual(_necks.ring_neck(pad, box(10, 10, 12, 12)), 0.0, "no fill at the pad")
        self.assertIsNone(_necks.ring_neck(pad, fill, box(0.52, -0.5, 1.5, 0.5)), "another side closer than a ring")

    def test_the_widest_way_through_a_waist(self):
        fill = unary_union([box(0, 0, 6, 6), box(6, 2.4, 9, 3.6), box(9, 0, 15, 6)])            # a waist 1.2 mm wide
        left, right = Point(1, 3).buffer(0.3), Point(14, 3).buffer(0.3)
        self.assertAlmostEqual(_necks.widest_way(fill, left, right, 2.0), 1.2, delta=0.01)
        self.assertEqual(_necks.widest_way(fill, left, right, 1.0), 1.0, "searched up to the width that is asked")
        spot = _necks.pinch(fill, left, right, 1.2)
        self.assertTrue(6.0 <= spot[0] <= 9.0 and 2.4 <= spot[1] <= 3.6, spot)
        self.assertEqual(_necks.fill_groups(fill, [left, right], 2.0), [[0], [1]])
        self.assertEqual(_necks.fill_groups(fill, [left, right], 1.0), [[0, 1]])

    def test_pad_currents_of_one_part_count_once_and_a_part_that_is_not_populated_not_at_all(self):
        rules = {"nets": {"+5V": {"amps": 3.0, "pad_amps": {"U1.1": 0.5, "U1.2": 0.3, "C1.1": 0.0}}}}
        part = {ref: SimpleNamespace(ref=ref, dnp=ref == "J9") for ref in ("U1", "C1", "J1", "J9")}
        pads = [SimpleNamespace(name=name, fp=part[name.split(".")[0]]) for name in ("U1.1", "U1.2", "C1.1", "J1.1", "J9.1")]
        self.assertAlmostEqual(_necks.side_sum(rules, "+5V", pads), 0.5 + 0.0 + 3.0)
        self.assertEqual(_necks.net_amps(rules, "+5V"), 3.0)
        self.assertEqual(_necks.net_amps(rules, "MID"), 0.0)
        self.assertEqual(_necks.net_amps(None, "MID"), 0.0)


class NoCut(unittest.TestCase):
    """N-023f: what a zone lost outside the antipads of the new vias, and who stands between its parts."""

    REACH, THICKNESS = 0.3, 0.25

    def between(self, before, after, foreign):
        return _necks.between(before, after, foreign, self.REACH, self.THICKNESS, 0.1)

    def test_a_via_takes_its_antipad_and_nothing_more(self):
        plane = box(0, 0, 20, 10)
        lone = via("SIG", 10, 5)
        found = self.between(plane, filled(plane, [lone], self.REACH, self.THICKNESS), [lone])
        self.assertEqual((found["gone"], found["cut"], found["split"]), (0.0, set(), set()))
        edge = via("SIG", 10, 0.8)                           # 0.2 mm of copper left to the edge: KiCad prunes the web
        after = filled(plane, [edge], self.REACH, self.THICKNESS)
        self.assertGreater(plane.area - after.area, edge.shape.buffer(self.REACH).area)
        self.assertLess(self.between(plane, after, [edge])["gone"], 0.1, "the pruned web is part of the antipad")

    def test_a_fence_that_fences_a_part_off_is_named_and_the_vias_inside_the_lost_part_are_not(self):
        plane = box(0, 0, 20, 10)
        fence = [via("SIG", 10, 0.4 + 1.08 * step) for step in range(10)]
        inside, outside = via("OTHER", 15, 5), via("OTHER", 4, 5)
        new = fence + [inside, outside]
        # the left part holds a pad of the net, the right part nothing: KiCad deletes it (CHECKER-B's fixture on
        # synth_led_6layer: the +9V plane stays "one piece" and goes from 1049.9 to 264.4 mm2)
        after = filled(plane, new, self.REACH, self.THICKNESS, keep=[Point(1, 1).buffer(0.5)])
        self.assertEqual(len(polygons(after)), 1)
        found = self.between(plane, after, new)
        self.assertGreater(found["gone"], 80.0)
        self.assertEqual(found["cut"], {item.uuid for item in fence})
        self.assertEqual(found["split"], set())

    def test_a_fence_that_parts_the_fill_in_two_is_named_as_what_lies_between_the_pieces(self):
        plane = box(0, 0, 20, 10)
        fence = [via("SIG", 10, 0.4 + 1.08 * step) for step in range(10)]
        outside = via("OTHER", 4, 5)
        after = filled(plane, fence + [outside], self.REACH, self.THICKNESS)
        self.assertEqual(len(polygons(after)), 2)
        found = self.between(plane, after, fence + [outside])
        self.assertLess(found["gone"], 0.1, "nothing but antipads is gone")
        self.assertEqual(found["split"], {item.uuid for item in fence})
        self.assertEqual(found["cut"], set())

    def test_a_row_of_vias_along_a_neck_is_named_in_one_go(self):
        """h743_fc, /5V_BEC on In3.Cu (minimum thickness 0.8 mm, clearance 0.15): four vias in a neck 1 mm wide,
        the lobe behind it deleted - named one per round by a search that only looked beside the lost part."""
        region = unary_union([box(0, 0, 10, 10), box(10, 4.5, 16, 5.5), box(16, 2, 22, 8)])
        row = [via("SIG", x, 5.0, size=0.4) for x in (11.5, 13.0, 14.5)]
        elsewhere = via("OTHER", 5, 5, size=0.4)
        new = row + [elsewhere]
        after = filled(region, new, 0.15, 0.8, keep=[Point(1, 1).buffer(0.5)])
        found = _necks.between(region, after, new, 0.15, 0.8, 0.1)
        self.assertGreater(found["gone"], 30.0, "the lobe of 36 mm2 is gone")
        self.assertEqual(found["cut"], {item.uuid for item in row})

    def test_a_track_at_a_lost_part_is_named(self):
        plane = box(0, 0, 20, 10)
        cut = track("SIG", (10, -1), (10, 11))
        harmless = via("OTHER", 4, 5)
        after = filled(plane, [cut, harmless], self.REACH, self.THICKNESS)
        found = self.between(plane, after, [cut, harmless])
        self.assertAlmostEqual(found["gone"], 10 * (0.2 + 2 * self.REACH), delta=0.05)
        self.assertEqual((found["cut"], found["split"]), ({cut.uuid}, {cut.uuid}))

    def test_an_island_of_the_input_that_kicad_removes_is_no_cut(self):
        """public_motormonster, +12V on In1.Cu: 5 pieces in the unrouted input - KiCad keeps every piece of a zone
        that is connected to nothing - and 1 piece as soon as the net has a via: the 4 islands (1.56 mm2) are
        deleted. No copper of another net is at them; by the letter of N-023f it would be a 'cut' that nobody made."""
        main, island = box(0, 0, 20, 10), box(22, 2, 25, 8)
        before = MultiPolygon([main, island])
        elsewhere = via("SIG", 5, 5)
        found = self.between(before, filled(main, [elsewhere], self.REACH, self.THICKNESS), [elsewhere])
        self.assertEqual((found["gone"], found["cut"], found["islands"]), (0.0, set(), [18.0]))
        # ... but a piece of the input that is gone with new copper of another net standing at it counts
        at_it = via("SIG", 23.5, 5.0)
        found = self.between(before, filled(main, [elsewhere], self.REACH, self.THICKNESS), [elsewhere, at_it])
        self.assertEqual(found["islands"], [])
        self.assertGreater(found["gone"], 0.1)
        self.assertEqual(found["cut"] or _necks.bound(found["parts"], [elsewhere, at_it], self.REACH + self.THICKNESS),
                         {at_it.uuid})
        # an island removed AND a fence across the rest in the same fill: the island is no cut, the fence is one
        fence = [via("SIG", 10, 0.4 + 1.08 * step) for step in range(10)]
        after = filled(main, fence, self.REACH, self.THICKNESS, keep=[Point(1, 1).buffer(0.5)])
        found = self.between(before, after, fence)
        self.assertEqual((found["islands"], found["cut"]), ([18.0], {item.uuid for item in fence}))
        self.assertGreater(found["gone"], 80.0)
        # N-023m: the LARGEST piece of the input's fill is never an island - the body of a zone may not vanish
        found = self.between(before, island, [elsewhere])
        self.assertEqual(found["islands"], [])
        self.assertGreater(found["gone"], 190.0)
        # ... and a whole piece that is gone and HELD a pad or via is point (2) of the rule, not a cut (N-023m c)
        found = _necks.between(before, main, [elsewhere], self.REACH, self.THICKNESS, 0.1, held=[Point(23, 5).buffer(0.3)])
        self.assertEqual((found["gone"], found["islands"]), (0.0, []))

    def test_a_seam_between_two_fills_is_no_copper(self):
        """N-023p (i). KiCad writes a piece of fill with its holes as ONE ring, each hole hung on the outline by a
        slit, and two fills of the same copper have different slits (video_4layer with fastroute, K-300 v2: of the
        1115 parts +5V 'lost' on In2.Cu 938 are such seams, 0.00003 mm2 together). A part that is nowhere wider
        than 0.01 mm is no copper, however long it is."""
        self.assertTrue(_necks.seam(box(0, 0, 12, 0.008)))
        self.assertFalse(_necks.seam(box(0, 0, 0.3, 0.012)))
        plane = box(0, 0, 20, 10)
        old_hole = Point(5, 5).buffer(0.6)
        before = plane.difference(old_hole).difference(box(4.998, 5, 5.002, 10))        # its slit runs up ...
        new = via("SIG", 14, 5)
        after = plane.difference(old_hole).difference(box(0, 4.998, 5, 5.002))          # ... and now to the left
        after = after.difference(new.shape.buffer(self.REACH))
        slits = [box(x, 0, x + 0.004, 8) for x in (8, 9, 10, 11, 12)]                   # 0.032 mm2 each, 0.16 together
        after = after.difference(unary_union(slits))
        self.assertEqual(len(polygons(after)), 1)
        for tolerance in (0.0, 0.1):
            found = _necks.between(before, after, [new], self.REACH, self.THICKNESS, tolerance)
            self.assertEqual((found["gone"], found["parts"], found["pockets"], found["cut"]), (0.0, [], [], set()))

    def test_the_tolerance_holds_for_each_part_and_a_pocket_is_reported(self):
        """N-023p (ii): 'the tolerance of 0.1 mm2 holds for EACH part - a pocket of at most 0.1 mm2 is reported, a
        part above it is a cut', because a sum grows with the number of vias and a fence does not. Six vias on a
        circle of 1.0 mm leave a pocket of 0.08 mm2 outside their grown antipads (KiCad deletes 0.61 mm2 between
        them: an island without a pad); seven on a circle of 1.2 mm leave 0.43 mm2."""
        plane = box(0, 0, 40, 10)
        keep = [Point(1, 1).buffer(0.5)]
        rings = [ring("SIG", x, 5, 1.0, 6) for x in (8, 16, 24)]
        small = [item for group in rings for item in group]
        after = filled(plane, small, self.REACH, self.THICKNESS, keep)
        self.assertEqual(len(polygons(after)), 1)
        found = self.between(plane, after, small)
        self.assertEqual((found["gone"], found["parts"], found["cut"], found["split"]), (0.0, [], set(), set()))
        self.assertEqual(len(found["pockets"]), 3)
        self.assertTrue(all(0.07 < area <= 0.1 for area in found["pockets"]), found["pockets"])
        self.assertGreater(sum(found["pockets"]), 0.1, "their sum is above the tolerance: by the sum it was a cut")
        # with tolerance 0 every part that is no seam counts, as before the ruling
        self.assertEqual(len(_necks.between(plane, after, small, self.REACH, self.THICKNESS)["parts"]), 3)
        # one part above the tolerance is a cut - and only the vias round IT are named
        wide = ring("SIG", 32, 5, 1.2, 7)
        after = filled(plane, small + wide, self.REACH, self.THICKNESS, keep)
        found = self.between(plane, after, small + wide)
        self.assertEqual(len(found["parts"]), 1)
        self.assertAlmostEqual(found["gone"], 0.43, delta=0.02)
        self.assertEqual(len(found["pockets"]), 3)
        self.assertEqual(found["cut"], {item.uuid for item in wide})


class Necks(unittest.TestCase):
    """N-023b (5) / N-023c without KiCad: a region 20 x 6 mm of net MID on In3.Cu joins two vias of MID that are
    the only way between pad J1.1 and pad U1.1 (2 A each); vias of GND are laid into it."""

    REACH, THICKNESS = 0.3, 0.25
    OUTLINE = box(0, 0, 20, 6)

    def setUp(self):
        self.side_a, self.side_b = via("MID", 3, 3, size=0.8), via("MID", 17, 3, size=0.8)
        self.rules = {"nets": {"MID": {"amps": 2.0, "width_min_mm": {LAYER: 2.0}, "pad_amps": {}, "width_inputs": {}}}}

    def picture(self, outline, new):
        """(before, after, connectivity stand-in) for a region `outline` with the new vias `new` in it."""
        own = [self.side_a, self.side_b]
        keep = [item.shape for item in own]
        fills = {"before": filled(outline, [], self.REACH, self.THICKNESS, keep),
                 "after": filled(outline, new, self.REACH, self.THICKNESS, keep)}

        def zone(fill):
            pieces = polygons(fill)
            return SimpleNamespace(net="MID", teardrop=False, uuid="zone-1", layers=[LAYER], clearance=self.REACH,
                                   min_thickness=self.THICKNESS, outline=outline, fill=lambda _layer: fill,
                                   fill_rings=lambda _layer: [list(piece.exterior.coords) for piece in pieces],
                                   pieces=lambda _layer: len(pieces), filled_area=lambda _layer: fill.area)

        before = SimpleNamespace(copper_zones=[zone(fills["before"])])
        after = SimpleNamespace(copper_zones=[zone(fills["after"])])
        part = {ref: SimpleNamespace(ref=ref, dnp=False) for ref in ("J1", "U1")}
        pads = {"pad-a": SimpleNamespace(number="1", name="J1.1", fp=part["J1"], polygon=lambda _layer=None: Polygon()),
                "pad-b": SimpleNamespace(number="1", name="U1.1", fp=part["U1"], polygon=lambda _layer=None: Polygon())}
        items = dict(pads, **{"via-a": self.side_a, "via-b": self.side_b})
        graph = {"pad-a": ["via-a"], "pad-b": ["via-b"], "via-a": ["pad-a"], "via-b": ["pad-b"]}
        shapes = {}
        for number, piece in enumerate(polygons(fills["after"])):
            key = ("zone", "zone-1", LAYER, number)
            items[key], shapes[key] = key, piece
            graph[key] = [name for name in ("via-a", "via-b") if piece.intersects(items[name].shape)]
            for name in graph[key]:
                graph[name].append(key)
        joined = SimpleNamespace(graph=lambda _net: graph, item=lambda ident: items[ident],
                                 item_id=lambda key: key if key in items else None,
                                 shape=lambda ident: shapes[ident] if ident in shapes else items[ident].shape)
        return before, after, joined

    def necks(self, new, outline=None, rules=None):
        before, after, joined = self.picture(outline or self.OUTLINE, new)
        return _necks.region_necks(before, after, {("MID", LAYER): "region"}, new, rules or self.rules, joined,
                                   lambda zone: self.REACH)

    def test_a_via_that_leaves_the_width_of_the_current_is_no_neck(self):
        found = self.necks([via("GND", 10, 3)])              # 2.4 mm of copper above and below its antipad
        self.assertEqual((found["judged"], found["below"], found["breaks"], found["culprits"]), (1, 0, [], set()))

    def test_a_neck_made_by_two_vias_names_them_and_only_them(self):
        upper, lower, far = via("GND", 10, 1.6), via("GND", 10, 4.4), via("GND", 1.0, 5.0)
        found = self.necks([upper, lower, far])              # 1.0 / 1.6 / 1.0 mm of copper is left: 2.0 are needed
        self.assertEqual(found["culprits"], {upper.uuid, lower.uuid})
        self.assertEqual(len(found["breaks"]), 1, found["breaks"])
        detail = found["breaks"][0]["detail"]
        self.assertAlmostEqual(float(detail.split(" is ")[1].split(" mm")[0]), 1.6, delta=0.02)
        self.assertIn("for 2 A, needs 2.000 mm", detail)
        self.assertIn("bounded by 2 new item(s) of other nets", detail)
        # the input's way is the whole region, 6 mm wide; the search stops at the 2 mm the current needs
        # (CHECKER-B's verification of B-312: '0.980 mm in the fill of the input' where it was 1.88 mm)
        self.assertIn("; at least 2.000 mm in the fill of the input", detail)

    def test_a_second_fence_behind_the_first_is_named_in_the_same_round(self):
        first = [via("GND", 8, 1.6), via("GND", 8, 4.4)]
        second = [via("GND", 12, 1.6), via("GND", 12, 4.4)]
        found = self.necks(first + second)
        self.assertEqual(found["culprits"], {item.uuid for item in first + second})

    def test_a_neck_of_the_zones_own_outline_is_inherited(self):
        """N-023c: 'a neck the designer's own outline makes too narrow is inherited - reported, not blocking'."""
        waist = unary_union([box(0, 0, 8, 6), box(8, 2.25, 12, 3.75), box(12, 0, 20, 6)])       # 1.5 mm where 2.0 are asked
        found = self.necks([via("GND", 15, 1.2)], outline=waist)
        self.assertEqual((found["breaks"], found["culprits"]), ([], set()))
        self.assertEqual(found["below"], 1)
        self.assertEqual(len(found["inherited"]), 1)
        self.assertIn("the zone's own outline", found["inherited"][0])
        # ... and a via IN the waist makes it narrower than it was: that one breaks the rule
        inside = via("GND", 10, 2.6, size=0.4)
        found = self.necks([inside], outline=waist)
        self.assertEqual(found["culprits"], {inside.uuid})
        self.assertIn("; 1.500 mm in the fill of the input", found["breaks"][0]["detail"],
                      "the width it had before is named")
        self.assertNotIn("at least", found["breaks"][0]["detail"], "a way narrower than the current needs is measured")

    def test_a_region_whose_net_has_no_current_is_not_judged(self):
        found = self.necks([via("GND", 10, 1.6), via("GND", 10, 4.4)], rules={"nets": {"MID": {"amps": None}}})
        self.assertEqual((found["judged"], found["breaks"], found["no_current"]), (0, [], ["MID"]))


def fake_zone(net, fill, clearance=0.3, min_thickness=0.25, uuid="zone-1"):
    pieces = polygons(fill)
    return SimpleNamespace(net=net, teardrop=False, uuid=uuid, layers=[LAYER], clearance=clearance,
                           min_thickness=min_thickness, pieces=lambda _layer: len(pieces),
                           filled_area=lambda _layer: fill.area, fill=lambda _layer: fill)


def fake_board(zones):
    return SimpleNamespace(copper_zones=list(zones), vias=[], pads=lambda net=None: [])


class Zones(unittest.TestCase):
    """_rails and zone_kinds without KiCad."""

    def test_a_zone_without_fill_in_the_input_that_has_one_piece_now_is_no_split(self):
        """foc_g431, +BATT on In1.Cu in K-300 v2: 'pieces 0 -> 1' rejected a whole Freerouting result. The zone comes
        alive with the first via of its own net; nothing was parted. In several pieces it is a break, as for the
        judge (CHECKER-V's K-215: 'a new zone in several pieces'), and what lies between the pieces is named."""
        kinds = {("+BATT", LAYER): "region"}
        before = fake_board([fake_zone("+BATT", Polygon())])
        one = fake_board([fake_zone("+BATT", box(0, 0, 10, 10))])
        self.assertTrue(_adopt._rails(before, one, kinds, [via("SIG", 30, 30)])["ok"])
        two = MultiPolygon([box(0, 0, 4.6, 10), box(5.4, 0, 10, 10)])
        cut = track("SIG", (5, -1), (5, 11))
        result = _adopt._rails(before, fake_board([fake_zone("+BATT", two)]), kinds, [cut, via("SIG", 30, 30)])
        self.assertFalse(result["ok"])
        self.assertEqual(result["changed"][0]["what"], "pieces 0 -> 2")
        self.assertEqual(result["culprits"], {cut.uuid})

    def test_a_zone_without_fill_on_the_input_is_measured_against_the_fill_without_the_runs_copper(self):
        """N-023o: such a zone has no 'before' on the input. Where the run laid copper of other nets at its outline,
        KiCad's fill of the result WITHOUT that copper is its before - a fence across it is still a cut; where the
        run laid none, the zone is taken as it is."""
        kinds = {("+BATT", LAYER): "region"}
        outline = box(0, 0, 20, 10)
        fence = [via("SIG", 10, 0.4 + 1.08 * step) for step in range(10)]
        empty, alive_now, second = (fake_zone("+BATT", Polygon()),
                                    fake_zone("+BATT", filled(outline, fence, 0.3, 0.25, keep=[Point(1, 1).buffer(0.5)])),
                                    fake_zone("+BATT", outline))
        for zone in (empty, alive_now, second):
            zone.outline = outline
        before, after = fake_board([empty]), fake_board([alive_now])
        self.assertEqual(_adopt._alive(before, after, kinds, fence + [via("SIG", 40, 40)]),
                         {("zone-1", LAYER): {item.uuid for item in fence}})
        self.assertEqual(_adopt._alive(before, after, kinds, [via("SIG", 40, 40)]), {}, "nothing of another net at it")
        self.assertTrue(_adopt._rails(before, after, kinds, fence)["ok"], "without a second fill: 0 -> 1 piece, no more")
        result = _adopt._rails(before, after, kinds, fence, stand_ins={("zone-1", LAYER): (fake_board([second]), second)})
        self.assertFalse(result["ok"])
        self.assertEqual(result["changed"][0]["checks"], ["no cut"])
        self.assertEqual(result["culprits"], {item.uuid for item in fence})

    def test_the_second_fill_is_made_for_each_net_by_itself(self):
        """CHECKER-V's measurement on the judge (K-217, 16:51): with ONE second fill for the board - the result
        without the run's copper of other nets at every zone without a 'before' - a via of +5V that stood at a
        zone of +3V3 went as 'a via of another net'; it was the only tie of the +5V zone, which came up empty in
        the fill it was compared with, and the fence across it passed. One fill per net: only copper of OTHER nets
        at the zones of that net is taken off."""
        outline_a, outline_b = box(0, 0, 10, 10), box(10.5, 0, 20, 10)
        zone_a, zone_b = fake_zone("+BATT", Polygon(), uuid="zone-a"), fake_zone("/V", Polygon(), uuid="zone-b")
        before = fake_board([zone_a, zone_b])
        alive = {("zone-a", LAYER): {"via-of-V", "via-of-SIG"}, ("zone-b", LAYER): {"via-of-BATT"}}
        asked = []

        def fill(_before_path, _candidate_path, uuids, work):
            asked.append((set(uuids), Path(work).name))
            # a zone whose only tie - the via of its net at the other zone - is taken off comes up empty
            return fake_board([fake_zone("+BATT", Polygon() if "via-of-BATT" in uuids else outline_a, uuid="zone-a"),
                               fake_zone("/V", Polygon() if "via-of-V" in uuids else outline_b, uuid="zone-b")])

        stand_ins, note = _adopt._second_fills("in.kicad_pcb", "out.kicad_pcb", alive, before, TMP, fill=fill)
        self.assertEqual(asked, [({"via-of-V", "via-of-SIG"}, "without_0"), ({"via-of-BATT"}, "without_1")])
        self.assertEqual(sorted(stand_ins), [("zone-a", LAYER), ("zone-b", LAYER)])
        self.assertEqual([stand_ins[key][1].pieces(LAYER) for key in sorted(stand_ins)], [1, 1], "each has its fill")
        self.assertIn("one fill for each of 2 net(s)", note)
        # a zone that has no fill in the second fill of its own net is left to point (1), and the notes name it
        stand_ins, note = _adopt._second_fills("in.kicad_pcb", "out.kicad_pcb", {("zone-b", LAYER): {"via-of-V"}}, before,
                                               TMP, fill=fill)
        self.assertIsNone(stand_ins)
        self.assertIn("only the pieces are judged: /V (no fill on In3.Cu", note)

    def test_pockets_between_antipads_are_reported_and_a_part_above_the_tolerance_is_a_cut(self):
        """N-023p through the gate. video_4layer with fastroute (K-300 v2), measured on KiCad's fills: the plane
        +5V on In2.Cu lost 0.207 mm2 outside the antipads in 4 parts - one of 0.17 mm2 (a cut) and three pockets
        of 0.021, 0.008 and 0.003 mm2 (reported)."""
        kinds = {("+5V", LAYER): "plane"}
        plane = box(0, 0, 40, 10)
        keep = [Point(1, 1).buffer(0.5)]
        small = [item for x in (8, 16, 24) for item in ring("SIG", x, 5, 1.0, 6)]        # three pockets of 0.08 mm2
        before = fake_board([fake_zone("+5V", plane)])
        after = fake_board([fake_zone("+5V", filled(plane, small, 0.3, 0.25, keep))])
        result = _adopt._rails(before, after, kinds, small)
        self.assertTrue(result["ok"], result["breaks"])
        self.assertEqual(result["culprits"], set())
        self.assertEqual([(entry["net"], entry["layer"], entry["pockets"]) for entry in result["pockets"]], [("+5V", LAYER, 3)])
        self.assertAlmostEqual(result["pockets"][0]["area_mm2"], 0.24, delta=0.01)
        notes = _adopt._zone_notes(result, {}, False, "")
        pockets = [note for note in notes if note.startswith(f"3 pocket(s) of the fill of +5V on {LAYER}")]
        self.assertEqual(len(pockets), 1, notes)
        self.assertIn("each at most 0.1 mm2, so it is reported and no cut (N-023p)", pockets[0])
        wide = ring("SIG", 32, 5, 1.2, 7)                                               # 0.43 mm2 in one part
        after = fake_board([fake_zone("+5V", filled(plane, small + wide, 0.3, 0.25, keep))])
        result = _adopt._rails(before, after, kinds, small + wide)
        self.assertFalse(result["ok"])
        self.assertEqual(result["changed"][0]["checks"], ["no cut"])
        self.assertIn("in 1 part(s) of more than 0.1 mm2, the largest 0.43 mm2", result["changed"][0]["what"])
        self.assertEqual(result["culprits"], {item.uuid for item in wide}, "the vias round the pockets are left alone")
        self.assertEqual(result["pockets"][0]["pockets"], 3)

    def test_a_piece_that_is_the_land_of_a_via_of_the_zones_own_net_alone_is_no_piece(self):
        """N-023q. KiCad takes a zone out of a zone of lower priority by its fill as it stands before its islands
        are removed; in the hole that fill keeps round a via of the LOWER zone's net, the lower zone fills the
        via's land (measured with KiCad's fill: 0.323 mm2 under each GND via at `APourUnderARegion`, 0.2741 mm2 by
        the judge on a +5V region). Such a piece - none of it fill before, holding a via or pad of its net, wholly
        inside that land grown by the zone's clearance - is reported and not counted. Any other new piece counts,
        and the run's own copper of the net that holds it is named, so that one connection goes and not the whole
        result; a ground plane is held to the pieces of the copper it had."""
        frame = box(0, 0, 30, 12).difference(box(5, 3, 25, 9))        # the pour round the region that lies over it
        own, far = via("+9V", 15, 6), via("SIG", 28, 11)
        land = Point(15, 6).buffer(0.31)                              # what KiCad fills under the land of `own`
        before = fake_board([fake_zone("+9V", frame)])
        after = fake_board([fake_zone("+9V", MultiPolygon([frame, land]))])
        after.vias = [own, far]
        for kind in ("plane", "region"):
            result = _adopt._rails(before, after, {("+9V", LAYER): kind}, [own, far])
            self.assertTrue(result["ok"], result["breaks"])
            self.assertEqual([(entry["net"], entry["pieces"]) for entry in result["lands"]], [("+9V", 1)])
            self.assertAlmostEqual(result["lands"][0]["area_mm2"], land.area, places=2)
        notes = _adopt._zone_notes(result, {}, False, "")
        self.assertTrue(any(note.startswith(f"1 piece(s) of the fill of +9V on {LAYER} are the land of a via or pad")
                            and "(N-023q)" in note for note in notes), notes)
        # (c) a new piece that reaches beyond the land grown by the clearance is a piece: counted, the own via named
        wide = fake_board([fake_zone("+9V", MultiPolygon([frame, Point(15, 6).buffer(1.2)]))])
        wide.vias = [own, far]
        result = _adopt._rails(before, wide, {("+9V", LAYER): "plane"}, [own, far])
        self.assertFalse(result["ok"])
        self.assertEqual((result["changed"][0]["what"], result["lands"]), ("pieces 1 -> 2", []))
        self.assertEqual(result["culprits"], {own.uuid})
        # (b) a piece of the same size that holds no via and no pad of the net is a piece as well
        bare = fake_board([fake_zone("+9V", MultiPolygon([frame, land]))])
        result = _adopt._rails(before, bare, {("+9V", LAYER): "plane"}, [far])
        self.assertFalse(result["ok"])
        self.assertEqual(result["changed"][0]["what"], "pieces 1 -> 2")
        # (a) copper the zone HAD, parted from the rest, stays a split - whatever via stands on it
        had = box(0, 0, 30, 12).difference(box(5, 3, 25, 9)).union(land)
        split = MultiPolygon([frame, land])
        result = _adopt._rails(fake_board([fake_zone("+9V", had)]), after, {("+9V", LAYER): "plane"}, [own, far])
        self.assertEqual(len(polygons(had)), 2)
        self.assertTrue(result["ok"], "two pieces before, two now")
        joined_before = fake_board([fake_zone("+9V", box(0, 0, 30, 12).difference(box(5, 3, 14, 9)).difference(box(16, 3, 25, 9)))])
        result = _adopt._rails(joined_before, fake_board([fake_zone("+9V", split)]), {("+9V", LAYER): "plane"}, [far])
        self.assertFalse(result["ok"], "the land was part of the one piece the zone had")
        # a zone WITHOUT fill on the input comes up as its body and such a land: one piece (N-023o with N-023q)
        empty = fake_board([fake_zone("+9V", Polygon())])
        self.assertTrue(_adopt._rails(empty, after, {("+9V", LAYER): "region"}, [own, far])["ok"])
        # a ground plane of the plan's plane layers: the pieces of the copper it had, as before the ruling
        ground_after = fake_board([fake_zone("GND", MultiPolygon([frame, Point(15, 6).buffer(1.2)]))])
        self.assertTrue(_adopt._rails(fake_board([fake_zone("GND", frame)]), ground_after, {("GND", LAYER): "ground"},
                                      [via("GND", 15, 6), far])["ok"])
        cut = track("SIG", (15, -1), (15, 4))
        parted = frame.difference(cut.shape.buffer(0.3)).difference(box(14.6, 8.5, 15.4, 12.5))
        self.assertEqual(len(polygons(parted)), 2)
        result = _adopt._rails(fake_board([fake_zone("GND", frame)]), fake_board([fake_zone("GND", parted)]),
                               {("GND", LAYER): "ground"}, [cut])
        self.assertFalse(result["ok"])
        self.assertIn("pieces 1 -> 2", result["changed"][0]["what"])
        self.assertIn(cut.uuid, result["culprits"])

    def test_a_supply_zone_on_a_signal_layer_is_judged_when_the_plan_names_the_supplies(self):
        """h743_fc: In4.Cu is a signal layer for the layer plan and carries three small supply zones (/VBAT_PAD
        twice, /3V3_MCU). The judge looks at every inner layer with a supply zone; so does the gate."""
        board = Board.load(ROOT / "boards" / "h743_fc" / "H743_FC.kicad_pcb")
        layers = {"In1.Cu": "gnd_plane", "In3.Cu": "power_regions", "In6.Cu": "gnd_plane"}
        supplies = ["/3V3_MCU", "/VBAT_PAD", "/5V_BEC", "/5V_SYS", "/10V_VTX", "/Power/10V_RAW"]
        kinds = _adopt.zone_kinds(board, layers, supplies)
        self.assertEqual({key: kind for key, kind in kinds.items() if key[1] == "In4.Cu"},
                         {("/3V3_MCU", "In4.Cu"): "region", ("/VBAT_PAD", "In4.Cu"): "region"})
        self.assertEqual(sum(1 for key, kind in kinds.items() if key[1] == "In3.Cu" and kind == "region"), 6)
        self.assertEqual({kind for key, kind in kinds.items() if key[1] in ("In1.Cu", "In6.Cu")}, {"ground"})
        self.assertNotIn("In4.Cu", {key[1] for key in _adopt.zone_kinds(board, layers)},
                         "without the names of the supplies only the layers of the plan are looked at")

    def test_the_notes_say_no_more_pieces_than_before_and_give_the_literal_count(self):
        rails = {"planes": [{"net": "+5V", "layer": "In2.Cu", "area_mm2": [900.0, 880.0], "pieces": [3, 3]}],
                 "regions": [{"net": "MID", "layer": LAYER, "area_mm2": [90.0, 88.87], "pieces": [1, 1]}],
                 "necks": {"inherited": ["region MID on In3.Cu: ..."], "no_current": []}, "literal_areas": ["MID on In3.Cu"]}
        notes = _adopt._zone_notes(rails, {"vias": {"MID": {"a", "b"}}}, False, "")
        self.assertIn("no more pieces than before (3)", notes[0])        # CHECKER-B's remark on B-308
        self.assertTrue(notes[1].startswith("supply region MID on In3.Cu: filled area 90.00 -> 88.87 mm2 (-1.13)"))
        self.assertTrue(any("1 neck(s) of supply regions" in note for note in notes))
        literal = [note for note in notes if note.startswith("for comparison only (N-023e)")]
        self.assertEqual(len(literal), 1)
        self.assertIn("2 via(s) of other nets on or beside the supply region(s) of MID", literal[0])
        self.assertIn("1 region(s) whose own net was not routed", literal[0])


@unittest.skipIf(QUICK, "calls KiCad")
class Refined(unittest.TestCase):
    """judge() alone, with KiCad's fill, on the unrouted six-layer synthetic board (In1.Cu ground plane, In2.Cu the
    +9V plane) to which a supply REGION is added: net MID on In3.Cu, 15 x 6 mm, between a via of MID at R3.1 and one
    at TP1.1 - the only way between the two pads. rules.json: 2 A on MID, 1.8 mm on In3.Cu. The new copper is vias
    of GND (they are joined by the ground plane: nothing dangles) and of +9V."""

    PLAN = {"layers": [{"name": "In1.Cu", "role": "gnd_plane"}, {"name": "In2.Cu", "role": "power_regions"},
                       {"name": "In3.Cu", "role": "power_regions"}], "supply_nets": ["+9V", "MID"]}
    RULES = {"nets": {"MID": {"amps": 2.0, "pad_amps": {}, "width_inputs": {},
                              "width_min_mm": {layer: 1.8 for layer in ("F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu")}}}}

    @classmethod
    def setUpClass(cls):
        cls.work = TMP / f"necks_{uuid.uuid4().hex[:8]}"
        (cls.work / "in").mkdir(parents=True)
        board = Board.load(SYNTH6_ROW / "synth_led_6layer.kicad_pcb")
        board.add_zone("MID", ["In3.Cu"], [(122.0, 97.0), (137.0, 97.0), (137.0, 103.0), (122.0, 103.0)],
                       name="MID_REGION", clearance=0.3, min_thickness=0.25)
        board.add_track("MID", "F.Cu", (127.0, 96.0), (127.0, 98.5), 0.25)
        board.add_via("MID", (127.0, 98.5), 0.6, 0.3)
        board.add_track("MID", "F.Cu", (134.0, 104.0), (134.0, 101.5), 0.25)
        board.add_via("MID", (134.0, 101.5), 0.6, 0.3)
        kicad.copy_project_context(SYNTH6_ROW, cls.work / "in", "synth_led_6layer")
        cls.input = board.save(cls.work / "in" / "synth_led_6layer.kicad_pcb")
        cls.before = _adopt.before_state(cls.input, cls.work / "before")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def candidate(self, name, lay):
        """The input with the copper `lay(board)` adds, saved beside the project files. -> (path, items)"""
        board = Board.load(self.input)
        items = lay(board)
        folder = self.work / name
        folder.mkdir()
        kicad.copy_project_context(self.input.parent, folder, self.input.stem, with_schematic=False)
        return board.save(folder / self.input.name), items

    def judge(self, name, lay, rules=RULES):
        path, items = self.candidate(name, lay)
        verdict = _adopt.judge(self.input, path, [], None, self.PLAN, work=self.work / f"{name}_judge",
                               before=self.before, rules=rules)
        return verdict, items, path

    def si_08(self, verdict):
        return [(b["check"], b["detail"]) for b in verdict["breaks"] if b["rule"] == "HR-SI-08"]

    def test_the_input_is_as_the_tests_need_it(self):
        filled_board = Board.load(self.before["filled_board"])
        kinds = _adopt.zone_kinds(filled_board, _adopt._plane_layers(self.PLAN, filled_board), self.PLAN["supply_nets"])
        self.assertEqual(kinds, {("GND", "In1.Cu"): "ground", ("+9V", "In2.Cu"): "plane", ("MID", "In3.Cu"): "region"})
        region = next(zone for zone in filled_board.copper_zones if zone.net == "MID")
        self.assertEqual(region.pieces("In3.Cu"), 1)
        self.assertEqual(len(_adopt._held(filled_board, region, "In3.Cu")), 2, "the two vias of MID")

    def test_a_via_of_another_net_through_a_region_is_adopted(self):
        verdict, items, _path = self.judge("one_via", lambda board: [board.add_via("GND", (130.5, 98.6), 0.6, 0.3)])
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual(verdict["culprit_items"], [])
        self.assertEqual(verdict["rails"]["necks"]["judged"], 1, "the region is the only way between R3.1 and TP1.1")
        region = [note for note in verdict["notes"] if note.startswith("supply region MID on In3.Cu: filled area")]
        self.assertEqual(len(region), 1, verdict["notes"])
        self.assertIn("no more pieces than before (1)", region[0])
        literal = [note for note in verdict["notes"] if note.startswith("for comparison only (N-023e)")]
        self.assertEqual(len(literal), 1, verdict["notes"])
        self.assertIn("1 via(s) of other nets on or beside the supply region(s) of MID", literal[0])
        self.assertTrue(any(note.startswith("supply plane +9V on In2.Cu") for note in verdict["notes"]), verdict["notes"])

    def test_two_vias_that_make_a_neck_are_taken_off_and_only_they(self):
        def lay(board):
            return [board.add_via("GND", (130.5, 98.6), 0.6, 0.3), board.add_via("GND", (130.5, 101.4), 0.6, 0.3),
                    board.add_via("GND", (123.5, 100.0), 0.6, 0.3)]
        verdict, items, path = self.judge("neck", lay)       # 1.0 / 1.6 / 1.0 mm of copper is left: 1.8 are needed
        self.assertFalse(verdict["ok"])
        found = self.si_08(verdict)
        self.assertEqual([check for check, _detail in found], ["narrowest part"], found)
        self.assertIn("1 neck(s) of supply regions made too narrow for their current", found[0][1])
        self.assertIn("for 2 A, needs 1.800 mm", found[0][1])
        self.assertEqual(set(verdict["culprit_items"]), {items[0].uuid, items[1].uuid})
        new_items = {"tracks": [], "vias": [item.uuid for item in items]}
        saved = _adopt.salvage(self.input, path, new_items, [], self.PLAN, work=self.work / "neck_salvage",
                               before=self.before, rules=self.RULES)
        self.assertTrue(saved["ok"], saved["history"])
        self.assertEqual((saved["new_items"]["vias"], saved["stripped_items"]), ([items[2].uuid], 2))

    def test_a_fence_of_vias_across_a_region_is_a_break(self):
        ys = [97.3 + 1.08 * step for step in range(6)]
        verdict, items, _path = self.judge("fence_region", lambda board: [board.add_via("GND", (130.5, round(y, 3)), 0.6, 0.3)
                                                                          for y in ys])
        self.assertFalse(verdict["ok"])
        found = self.si_08(verdict)
        self.assertIn("rails one piece", [check for check, _detail in found], found)
        self.assertIn("the region of MID on In3.Cu: pieces 1 -> 2", dict(found)["rails one piece"])
        self.assertEqual(set(verdict["culprit_items"]), {item.uuid for item in items})

    def test_a_fence_across_a_supply_plane_cuts_it_although_it_stays_one_piece(self):
        """N-023f, on CHECKER-B's measurement: the right part of the +9V plane holds no pad and no via of +9V, KiCad
        deletes it - one piece as before, no pad lost, no DRC error, and three quarters of the plane gone."""
        ys = [81.3 + 1.08 * step for step in range(26)]
        verdict, items, _path = self.judge("fence_plane", lambda board: [board.add_via("GND", (111.5, round(y, 3)), 0.6, 0.3)
                                                                         for y in ys])
        self.assertFalse(verdict["ok"])
        found = dict(self.si_08(verdict))
        self.assertIn("no cut", found, found)
        self.assertIn("the plane of +9V on In2.Cu", found["no cut"])
        plane = next(entry for entry in verdict["rails"]["changed"] if entry["net"] == "+9V")
        self.assertEqual(plane["pieces"], [1, 1])
        self.assertLess(plane["area_mm2"][1], 0.35 * plane["area_mm2"][0])
        self.assertEqual(set(verdict["culprit_items"]), {item.uuid for item in items})

    def test_a_fence_across_a_ground_plane_is_a_cut_too(self):
        """N-023g: the ground plane of a layer the plan gives to planes has to stay a plane."""
        ys = [81.3 + 1.08 * step for step in range(26)]
        verdict, items, _path = self.judge("fence_ground", lambda board: [board.add_via("+9V", (111.5, round(y, 3)), 0.6, 0.3)
                                                                          for y in ys])
        self.assertFalse(verdict["ok"])
        found = dict(self.si_08(verdict))
        self.assertIn("no cut", found, found)
        self.assertIn("the ground of GND on In1.Cu", found["no cut"])
        self.assertTrue({item.uuid for item in items} <= set(verdict["culprit_items"]))

    def test_a_track_of_another_net_in_a_region_is_a_break(self):
        def lay(board):
            return [board.add_via("GND", (130.5, 98.6), 0.6, 0.3),
                    board.add_track("GND", "In3.Cu", (130.5, 98.6), (130.5, 100.6), 0.25)]
        verdict, items, _path = self.judge("track", lay)
        self.assertFalse(verdict["ok"])
        found = dict(self.si_08(verdict))
        self.assertIn("supply regions", found, found)
        self.assertIn("1 new track(s) of other nets on or beside the region(s) of MID", found["supply regions"])
        self.assertIn(items[1].uuid, verdict["culprit_items"])

    def test_without_a_rules_json_the_widths_are_derived_from_the_input(self):
        verdict, _items, _path = self.judge("derived", lambda board: [board.add_via("GND", (130.5, 98.6), 0.6, 0.3)],
                                            rules={"backend_options": {}})
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertTrue(any(note.startswith("the caller gave no rules.json") for note in verdict["notes"]), verdict["notes"])
        # MID is a signal for the engine: no current, so nothing asks a width of the region's necks
        self.assertTrue(any("without a current in rules.json" in note and "MID" in note for note in verdict["notes"]),
                        verdict["notes"])

    def test_where_no_currents_are_to_be_had_the_rule_as_it_was_written_before_holds(self):
        """An input without its schematic (BUILDER-A's scratch copies): no classification, no currents - a via of
        another net on or beside a region is refused as before the owner's decision, and the result says why."""
        bare = self.work / "bare"
        bare.mkdir()
        kicad.copy_project_context(self.input.parent, bare, self.input.stem, with_schematic=False)
        board = shutil.copyfile(self.input, bare / self.input.name)
        self.assertEqual(list(bare.glob("*.kicad_sch")), [])
        rules, note = _adopt._rules_for(board, None, self.PLAN)
        self.assertIsNone(rules)
        self.assertIn("no rules.json was given and none could be derived", note)
        path, items = self.candidate("literal", lambda model: [model.add_via("GND", (130.5, 98.6), 0.6, 0.3)])
        known = _adopt.precheck(board, path, {"tracks": [], "vias": [items[0].uuid]}, self.PLAN,
                                _adopt.before_state(board, self.work / "bare_before"))
        self.assertEqual(known["culprit_items"], [items[0].uuid])
        self.assertIn("1 new via(s) of other nets on or beside the region(s) of MID", known["breaks"][0])
        with_rules = _adopt.precheck(board, path, {"tracks": [], "vias": [items[0].uuid]}, self.PLAN,
                                     _adopt.before_state(board, self.work / "bare_before"), rules=self.RULES)
        self.assertEqual(with_rules["culprit_items"], [], "with widths for the necks the via waits for KiCad's fill")

    def test_a_board_a_router_returned_earlier_goes_through_the_gate_as_a_backend_call_ends(self):
        """Coordinator's ruling D-145: the second benchmark set of the external routers is judged under the new
        gate WITHOUT routing again - the kept raw board and the input go through `adopt_raw`, which finds the new
        copper by comparing the two and ends as every backend's run() does."""
        def lay(board):
            return [board.add_via("GND", (130.5, 98.6), 0.6, 0.3), board.add_via("GND", (130.5, 101.4), 0.6, 0.3),
                    board.add_via("GND", (123.5, 100.0), 0.6, 0.3)]
        raw, items = self.candidate("raw", lay)
        out = self.work / "adopted" / self.input.name
        log = self.work / "adopted.log"
        before_hash = (self.input.read_bytes(), raw.read_bytes())
        result = _adopt.adopt_raw(self.input, raw, out, None, [], self.RULES, self.PLAN, 120, log)
        self.assertEqual((self.input.read_bytes(), raw.read_bytes()), before_hash, "neither file is written")
        self.assertTrue(result["ok"], result["notes"])
        self.assertTrue(out.is_file())
        self.assertEqual(result["backend"], "raw")
        self.assertEqual(result["new_items"], {"tracks": [], "vias": [items[2].uuid]}, "found from the two boards")
        self.assertEqual(result["adoption"]["stripped_items"], 2, "the two vias that made the neck")
        self.assertEqual([via.uuid for via in Board.load(out).vias if via.net == "GND"], [items[2].uuid])
        self.assertTrue(any("narrowest part" in line for line in result["breaks"]), result["breaks"])
        self.assertTrue(any(note.startswith("supply region MID on In3.Cu") for note in result["notes"]), result["notes"])
        self.assertIn("adoption round", log.read_text(encoding="utf-8"))
        self.assertFalse((self.work / "adopted" / f"{self.input.stem}.raw_work").exists(), "the scratch folder is gone")
        with self.assertRaises(_common.BackendError):
            _adopt.adopt_raw(self.input, raw, raw, None, [], self.RULES, self.PLAN, 120)
        # a raw board that is the input: nothing new, the input comes back
        same = _adopt.adopt_raw(self.input, self.input, out, None, [], self.RULES, self.PLAN, 120)
        self.assertTrue(same["ok"])
        self.assertEqual(same["new_items"], {"tracks": [], "vias": []})
        self.assertEqual(out.read_bytes(), self.input.read_bytes())


@unittest.skipIf(QUICK, "calls KiCad")
class APourUnderARegion(unittest.TestCase):
    """KiCad's own fill of two zones that lie over each other (five of the 21 route inputs have such pairs on an
    inner layer: h743_fc In4.Cu, esc_rev1, foc_g431 In1.Cu / In2.Cu, royalblue54l_feather In2.Cu,
    public_motormonster In1.Cu). The region MID of `Refined` with priority 1 lies over a GND pour of priority 0
    on In3.Cu, which a GND via beside the region ties to its net on the input."""

    PLAN, RULES = Refined.PLAN, Refined.RULES

    @classmethod
    def setUpClass(cls):
        cls.work = TMP / f"pour_{uuid.uuid4().hex[:8]}"
        (cls.work / "in").mkdir(parents=True)
        board = Board.load(SYNTH6_ROW / "synth_led_6layer.kicad_pcb")
        board.add_zone("MID", ["In3.Cu"], [(122.0, 97.0), (137.0, 97.0), (137.0, 103.0), (122.0, 103.0)],
                       name="MID_REGION", priority=1, clearance=0.3, min_thickness=0.25)
        board.add_zone("GND", ["In3.Cu"], [(118.0, 94.0), (141.0, 94.0), (141.0, 106.0), (118.0, 106.0)],
                       name="GND_UNDER", priority=0, clearance=0.3, min_thickness=0.25)
        board.add_track("MID", "F.Cu", (127.0, 96.0), (127.0, 98.5), 0.25)
        board.add_via("MID", (127.0, 98.5), 0.6, 0.3)
        board.add_track("MID", "F.Cu", (134.0, 104.0), (134.0, 101.5), 0.25)
        board.add_via("MID", (134.0, 101.5), 0.6, 0.3)
        board.add_via("GND", (119.5, 95.0), 0.6, 0.3)
        kicad.copy_project_context(SYNTH6_ROW, cls.work / "in", "synth_led_6layer")
        cls.input = board.save(cls.work / "in" / "synth_led_6layer.kicad_pcb")
        cls.before = _adopt.before_state(cls.input, cls.work / "before")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def judge(self, name, lay):
        board = Board.load(self.input)
        items = lay(board)
        folder = self.work / name
        folder.mkdir()
        kicad.copy_project_context(self.input.parent, folder, self.input.stem, with_schematic=False)
        path = board.save(folder / self.input.name)
        verdict = _adopt.judge(self.input, path, [], None, self.PLAN, work=self.work / f"{name}_judge",
                               before=self.before, rules=self.RULES)
        filled_board = Board.load(next((self.work / f"{name}_judge").rglob("filled/*.kicad_pcb")))
        return verdict, items, filled_board

    def pour(self, board):
        return next(zone for zone in board.copper_zones if zone.net == "GND" and "In3.Cu" in zone.layers).fill("In3.Cu")

    def test_the_pour_gets_a_piece_under_its_own_via_in_the_region_and_that_parts_nothing(self):
        """A GND via through the region: KiCad gives the pour under the region a second piece, under the land of
        the via, none of it copper the pour had. The ground plane the pour is was not parted: adopted."""
        verdict, items, filled_board = self.judge("own_via", lambda board: [board.add_via("GND", (130.5, 98.6), 0.6, 0.3)])
        before_fill = self.pour(Board.load(self.before["filled_board"]))
        pieces = sorted(polygons(self.pour(filled_board)), key=lambda piece: -piece.area)
        self.assertEqual((len(polygons(before_fill)), len(pieces)), (1, 2), "KiCad's fill: one piece more")
        self.assertTrue(0.2 < pieces[1].area < 0.45, pieces[1].area)
        self.assertLess(pieces[1].intersection(before_fill).area, 1e-4, "made of gained copper only")
        self.assertTrue(pieces[1].buffer(0.01).intersects(Point(130.5, 98.6)), "it lies under the via")
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual([entry for entry in verdict["rails"]["changed"] if entry["net"] == "GND"], [])

    def test_a_fence_that_cuts_the_end_of_the_region_off_is_a_cut_of_all_that_is_gone(self):
        """Six GND vias across the region beyond its last via of MID: KiCad deletes the end (4.24 mm2 outside the
        grown antipads). The pour under it does NOT flow into what the region lost - it gains only the pieces under
        its own vias. All that is gone counts: with the allowance of N-023n (the result's fill of every other
        zone, grown by clearance and minimum thickness) the gate saw 2.57 mm2 of the 4.24 - the note was
        withdrawn (D-159)."""
        ys = [97.3 + 1.08 * step for step in range(6)]
        verdict, items, filled_board = self.judge("fence", lambda board: [board.add_via("GND", (135.5, round(y, 3)), 0.6, 0.3)
                                                                          for y in ys])
        self.assertFalse(verdict["ok"])
        found = [(b["check"], b["detail"]) for b in verdict["breaks"] if b["rule"] == "HR-SI-08"]
        self.assertEqual([check for check, _detail in found], ["no cut"], found)
        self.assertIn("the region of MID on In3.Cu", found[0][1])
        region = next(entry for entry in verdict["rails"]["changed"] if entry["net"] == "MID")
        self.assertEqual(region["pieces"], [1, 1])
        gone = float(region["what"].split(" mm2 of the fill gone")[0])
        self.assertAlmostEqual(gone, 4.24, delta=0.15, msg=region["what"])
        self.assertEqual(set(verdict["culprit_items"]), {item.uuid for item in items})
        self.assertLess(self.pour(filled_board).intersection(box(136.2, 97.4, 136.9, 102.6)).area, 0.01,
                        "the pour did not flow into the end the region lost")


@unittest.skipIf(QUICK, "calls KiCad")
class ASupplyPourUnderARegion(unittest.TestCase):
    """N-023q with KiCad's own fill at the gate: the region MID of `Refined` with priority 1 over a pour of the
    SUPPLY net +9V of priority 0 on In3.Cu (tied by a +9V via beside the region on the input) - for the gate a
    supply region of its own. A +9V via through MID gives the pour a second piece: its land in the hole MID keeps
    round it."""

    PLAN, RULES = Refined.PLAN, Refined.RULES

    @classmethod
    def setUpClass(cls):
        cls.work = TMP / f"supply_pour_{uuid.uuid4().hex[:8]}"
        (cls.work / "in").mkdir(parents=True)
        board = Board.load(SYNTH6_ROW / "synth_led_6layer.kicad_pcb")
        board.add_zone("MID", ["In3.Cu"], [(122.0, 97.0), (137.0, 97.0), (137.0, 103.0), (122.0, 103.0)],
                       name="MID_REGION", priority=1, clearance=0.3, min_thickness=0.25)
        board.add_zone("+9V", ["In3.Cu"], [(118.0, 94.0), (141.0, 94.0), (141.0, 106.0), (118.0, 106.0)],
                       name="V9_UNDER", priority=0, clearance=0.3, min_thickness=0.25)
        board.add_track("MID", "F.Cu", (127.0, 96.0), (127.0, 98.5), 0.25)
        board.add_via("MID", (127.0, 98.5), 0.6, 0.3)
        board.add_track("MID", "F.Cu", (134.0, 104.0), (134.0, 101.5), 0.25)
        board.add_via("MID", (134.0, 101.5), 0.6, 0.3)
        board.add_via("+9V", (119.5, 95.0), 0.6, 0.3)
        kicad.copy_project_context(SYNTH6_ROW, cls.work / "in", "synth_led_6layer")
        cls.input = board.save(cls.work / "in" / "synth_led_6layer.kicad_pcb")
        cls.before = _adopt.before_state(cls.input, cls.work / "before")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def test_the_land_of_its_own_via_in_the_region_is_reported_and_is_no_second_piece(self):
        board = Board.load(self.input)
        new = board.add_via("+9V", (130.5, 98.6), 0.6, 0.3)
        folder = self.work / "own_via"
        folder.mkdir()
        kicad.copy_project_context(self.input.parent, folder, self.input.stem, with_schematic=False)
        path = board.save(folder / self.input.name)
        verdict = _adopt.judge(self.input, path, [], None, self.PLAN, work=self.work / "own_via_judge",
                               before=self.before, rules=self.RULES)
        filled_before = Board.load(self.before["filled_board"])
        filled_after = Board.load(next((self.work / "own_via_judge").rglob("filled/*.kicad_pcb")))
        kinds = _adopt.zone_kinds(filled_before, _adopt._plane_layers(self.PLAN, filled_before), self.PLAN["supply_nets"])
        self.assertEqual(kinds.get(("+9V", "In3.Cu")), "region")

        def pour(model):
            return next(zone for zone in model.copper_zones if zone.net == "+9V" and "In3.Cu" in zone.layers)

        self.assertEqual((pour(filled_before).pieces("In3.Cu"), pour(filled_after).pieces("In3.Cu")), (1, 2),
                         "KiCad's fill: one piece more")
        self.assertTrue(verdict["ok"], verdict["breaks"])
        self.assertEqual([(entry["net"], entry["layer"], entry["pieces"]) for entry in verdict["rails"]["lands"]],
                         [("+9V", "In3.Cu", 1)])
        self.assertTrue(0.2 < verdict["rails"]["lands"][0]["area_mm2"] < 0.45, verdict["rails"]["lands"])
        self.assertTrue(any(note.startswith("1 piece(s) of the fill of +9V on In3.Cu are the land of a via or pad")
                            for note in verdict["notes"]), verdict["notes"])
        self.assertEqual(verdict["culprit_items"], [])
        self.assertIn(new.uuid, {via.uuid for via in filled_after.vias})


if __name__ == "__main__":
    unittest.main()
