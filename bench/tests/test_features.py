"""
Tests of bench/features/measures.py (pcbx v2, task K-004): the measures of the feature tests on boards written by
hand - the facts in the form bench/features/facts.py gives them, no KiCad and no engine. Every measure is shown to
PASS on a board that is right, to FAIL on one that is wrong (a measure that cannot fail measures nothing), and to say
COULD NOT RUN where it cannot be said.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from bench.features import measures as m                         # noqa: E402


def square(x1, y1, x2, y2):
    return {"outline": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]], "holes": []}


def pad(pad_id, net, at, layers=("F.Cu",), size=1.0, kind="smd", tracks=()):
    ref, number = pad_id.split(".")
    half = size / 2.0
    return {"id": pad_id, "ref": ref, "number": number, "uuid": "p-" + pad_id, "net": net, "at": list(at),
            "layers": list(layers), "kind": kind, "size": [size, size], "drill": [0.0, 0.0],
            "bbox": [at[0] - half, at[1] - half, at[0] + half, at[1] + half], "pin_type": "", "pin_function": "",
            "tracks": list(tracks)}


def track(uuid, net, start, end, layer="F.Cu", width=0.2, joined=(), pads=()):
    """`pads`: the pads KiCad joins to it, by their NAME here ("R1.1") - the facts name them by uuid ("p-R1.1")."""
    return {"uuid": uuid, "kind": "segment", "net": net, "layer": layer, "start": list(start), "end": list(end), "mid": None,
            "width": width, "length": 0.0, "locked": False, "joined": list(joined), "pads": ["p-" + name for name in pads]}


def via(uuid, net, at, joined=(), pads=(), layers=("F.Cu", "B.Cu"), diameter=0.6):
    return {"uuid": uuid, "net": net, "at": list(at), "diameter": diameter, "drill": 0.3, "layers": list(layers),
            "kind": "through", "locked": False, "joined": list(joined), "pads": ["p-" + name for name in pads]}


def P(name):
    """The item of a pad in `Pieces`, from its name in these tests."""
    return "pad:p-" + name


def zone(uuid, net, layer, islands):
    return {"uuid": uuid, "name": "", "net": net, "layers": [layer], "priority": 0, "rule_area": False, "keepout": None,
            "placement": None, "outline": [], "filled": {layer: islands}, "min_thickness": 0.2, "is_filled": True}


def footprint(ref, at, courtyard=None, locked=False, edge_cuts=0, rot=0.0, side="F"):
    yard = courtyard or square(at[0] - 1, at[1] - 0.5, at[0] + 1, at[1] + 0.5)
    return {"ref": ref, "uuid": "f-" + ref, "lib": "x:y", "value": "", "at": list(at), "rot": rot, "side": side,
            "locked": locked, "path": "", "sheet": "", "sheet_file": "", "attributes": [], "bbox": [0, 0, 0, 0],
            "courtyard": [yard], "edge_cuts": edge_cuts, "pads": 2}


def board(pads=(), tracks=(), vias=(), zones=(), footprints=(), unconnected=0, copper=("F.Cu", "In1.Cu", "B.Cu"),
          filled=True, problems=()):
    return {"board": {"copper_layers": list(copper), "filled": filled, "unconnected": unconnected, "bbox": [0, 0, 50, 50]},
            "nets": {}, "footprints": list(footprints), "pads": list(pads), "tracks": list(tracks), "vias": list(vias),
            "zones": list(zones), "problems": list(problems)}


def states(found):
    return {entry["name"]: entry["state"] for entry in found}


def drc(*kinds, descriptions=()):
    violations = [{"type": kind, "severity": "error", "description": "", "items": []} for kind in kinds]
    violations += list(descriptions)
    return {"violations": violations, "unconnected_items": []}


class WhatHangsTogether(unittest.TestCase):
    def test_tracks_join_pads_as_kicad_lists_them(self):
        facts = board(pads=[pad("R1.1", "A", (0, 0), tracks=["t1"]), pad("R2.1", "A", (5, 0), tracks=["t1"]),
                            pad("R3.1", "A", (9, 9))],
                      tracks=[track("t1", "A", (0, 0), (5, 0), pads=["R1.1", "R2.1"])], unconnected=1)
        pieces = m.Pieces(facts)
        self.assertTrue(pieces.same(P("R1.1"), P("R2.1")))
        self.assertFalse(pieces.same(P("R1.1"), P("R3.1")))
        self.assertEqual(pieces.open_by_net(), {"A": 1})
        self.assertTrue(pieces.agrees_with_kicad()[0])

    def test_a_fill_joins_what_touches_it_and_nothing_it_keeps_clear_of(self):
        island = square(0, 0, 10, 4)
        island["holes"] = [[[6.0, 1.0], [8.0, 1.0], [8.0, 3.0], [6.0, 3.0]]]           # the clearance round a pad not joined
        facts = board(pads=[pad("C1.2", "GND", (1, 2)), pad("C2.2", "GND", (4, 2)), pad("C3.2", "GND", (7, 2), size=1.0)],
                      vias=[via("v1", "GND", (9.5, 3.5))], zones=[zone("z1", "GND", "F.Cu", [island])], unconnected=1)
        pieces = m.Pieces(facts)
        self.assertTrue(pieces.same(P("C1.2"), P("C2.2")))
        self.assertTrue(pieces.same(P("C1.2"), "via:v1"))
        self.assertFalse(pieces.same(P("C1.2"), P("C3.2")))                           # it stands in its own hole
        self.assertEqual(pieces.open_by_net(), {"GND": 1})

    def test_a_round_pad_is_its_own_polygon_not_its_box_and_pads_that_lie_on_each_other_are_one_piece(self):
        import math
        circle = [[5 + 0.5 * math.cos(2 * math.pi * k / 32), 5 + 0.5 * math.sin(2 * math.pi * k / 32)] for k in range(32)]
        round_pad = pad("TP1.1", "GND", (5, 5))
        round_pad["shape"] = {"F.Cu": circle}
        corner = square(5.42, 5.42, 9, 9)                       # a fill that reaches the corner of the box, not the circle
        facts = board(pads=[round_pad, pad("C1.2", "GND", (8, 8))], zones=[zone("z", "GND", "F.Cu", [corner])], unconnected=1)
        pieces = m.Pieces(facts)
        self.assertFalse(pieces.same(P("TP1.1"), P("C1.2")))
        self.assertTrue(pieces.agrees_with_kicad()[0])
        del round_pad["shape"]                                  # without KiCad's polygon the box is all there is
        self.assertTrue(m.Pieces(facts).same(P("TP1.1"), P("C1.2")))
        tie = board(pads=[dict(pad("NT1.1", "A", (0, 0)), pads=["p-NT1.2"]), pad("NT1.2", "A", (0.4, 0))], unconnected=0)
        self.assertTrue(m.Pieces(tie).same(P("NT1.1"), P("NT1.2")))

    def test_the_pieces_are_counted_as_kicad_counts_the_nodes_of_its_ratsnest(self):
        # a loose track is a node; two fills that lie on each other are one; ONE island on which nothing hangs is none
        ends = [pad("R1.1", "A", (0, 0)), pad("R2.1", "A", (9, 0))]
        loose = board(pads=ends, tracks=[track("t", "A", (4, 4), (5, 4))], unconnected=2)
        self.assertEqual(m.Pieces(loose).open_by_net(), {"A": 2})
        lone = board(pads=ends, zones=[zone("z", "A", "F.Cu", [square(20, 20, 25, 25)])], unconnected=1)
        self.assertEqual(m.Pieces(lone).open_by_net(), {"A": 1})
        pair = board(pads=ends, zones=[zone("z1", "A", "F.Cu", [square(20, 20, 25, 25)]), zone("z2", "A", "F.Cu", [square(24, 20, 30, 25)])],
                     unconnected=1)                             # fills on which nothing hangs: no node, however many
        self.assertEqual(m.Pieces(pair).open_by_net(), {"A": 1})
        # two fills of one net that lie on each other, or meet along an edge, join what hangs on them
        over = [zone("z1", "A", "F.Cu", [square(-1, -1, 5, 1)]), zone("z2", "A", "F.Cu", [square(4, -1, 10, 1)])]
        self.assertEqual(m.Pieces(board(pads=ends, zones=over, unconnected=0)).open_by_net(), {})
        edge = [zone("z1", "A", "F.Cu", [square(-1, -1, 5, 1)]), zone("z2", "A", "F.Cu", [square(5, -1, 10, 1)])]
        self.assertEqual(m.Pieces(board(pads=ends, zones=edge, unconnected=0)).open_by_net(), {})
        apart = [zone("z1", "A", "F.Cu", [square(-1, -1, 4, 1)]), zone("z2", "A", "F.Cu", [square(5, -1, 10, 1)])]
        self.assertEqual(m.Pieces(board(pads=ends, zones=apart, unconnected=1)).open_by_net(), {"A": 1})
        no_net = board(pads=ends, tracks=[track("t", "", (4, 4), (5, 4)), track("u", "", (6, 6), (7, 6))], unconnected=1)
        self.assertEqual(m.Pieces(no_net).open_by_net(), {"A": 1})

    def test_four_pads_with_one_number_are_four_pads(self):
        # an edge connector: four ground pads, all numbered 2, two of them joined by a track - by name they were one
        same = [dict(pad("P16.2", "GND", at), uuid="p-P16.2-%d" % index, tracks=["t"] if index < 2 else [])
                for index, at in enumerate(((0, 0), (0, 5), (9, 0), (9, 5)))]
        line = dict(track("t", "GND", (0, 0), (0, 5)), pads=["p-P16.2-0", "p-P16.2-1"])
        facts = board(pads=same, tracks=[line], unconnected=2)
        pieces = m.Pieces(facts)
        self.assertEqual(pieces.open_by_net(), {"GND": 2})
        self.assertTrue(pieces.same("pad:p-P16.2-0", "pad:p-P16.2-1"))
        self.assertFalse(pieces.same("pad:p-P16.2-0", "pad:p-P16.2-2"))
        self.assertTrue(pieces.agrees_with_kicad()[0])

    def test_where_the_pieces_are_not_kicads_no_measure_is_given(self):
        facts = board(pads=[pad("R1.1", "A", (0, 0)), pad("R2.1", "A", (5, 0))], unconnected=0)   # KiCad: joined; here: not
        pieces, cannot = m.with_pieces(facts, ("one", "two"))
        self.assertIsNone(pieces)
        self.assertEqual([entry["state"] for entry in cannot], ["could_not_run", "could_not_run"])
        self.assertIn("KiCad counts 0", cannot[0]["why"])
        found = m.f1_proof(facts, {"polygon": [[0, 0], [10, 0], [10, 10], [0, 10]]}, ["R1", "R2"])
        self.assertEqual(set(states(found).values()), {"could_not_run"})
        self.assertEqual(m.summary(found), "could_not_run")
        asked = board(pads=[pad("R1.1", "A", (0, 0))], problems=["connected tracks not asked: TypeError()"])
        self.assertFalse(m.Pieces(asked).agrees_with_kicad()[0])


class AnArea(unittest.TestCase):
    AREA = {"id": "a", "polygon": [[0, 0], [10, 0], [10, 10], [0, 10]], "layers": ["F.Cu"], "sides": ["F"]}

    def scene(self, exit_end=(10, 5), inner=True, stray=False):
        pads = [pad("R1.1", "A", (2, 2), tracks=["ta"] if inner else []), pad("R2.1", "A", (6, 2), tracks=["ta"] if inner else []),
                pad("R2.2", "OUT", (6, 5), tracks=["to"]), pad("J1.1", "OUT", (20, 5))]
        tracks = [track("to", "OUT", (6, 5), exit_end, pads=["R2.2"])]
        if inner:
            tracks.append(track("ta", "A", (2, 2), (6, 2), pads=["R1.1", "R2.1"]))
        if stray:
            pads[0]["tracks"].append("ts")
            tracks.append(track("ts", "A", (2, 2), (-3, 2), pads=["R1.1"]))
        return board(pads=pads, tracks=tracks, unconnected=1 + (0 if inner else 1))

    def test_an_area_is_proven_when_its_connections_are_closed_and_its_nets_stand_on_the_edge(self):
        pins = [{"net": "OUT", "layer": "F.Cu", "at": [10, 5], "kind": "track"}]
        found = m.f1_proof(self.scene(), self.AREA, ["R1", "R2"], pins)
        self.assertEqual(states(found), {"internal_connections_closed": "pass", "exits_reached": "pass", "copper_inside_area": "pass"})
        self.assertEqual(m.summary(found), "pass")
        self.assertEqual(states(m.f1_proof(self.scene(), self.AREA, ["R1", "R2"]))["exits_reached"], "pass")   # without pins

    def test_an_open_connection_a_missed_pin_and_copper_outside_each_fail(self):
        pins = [{"net": "OUT", "layer": "F.Cu", "at": [10, 5], "kind": "track"}]
        found = states(m.f1_proof(self.scene(inner=False), self.AREA, ["R1", "R2"], pins))
        self.assertEqual(found["internal_connections_closed"], "fail")
        found = m.f1_proof(self.scene(exit_end=(9, 5)), self.AREA, ["R1", "R2"], pins)          # 1 mm short of the pin
        self.assertEqual(states(found)["exits_reached"], "fail")
        self.assertIn("OUT", found[1]["why"])
        self.assertEqual(states(m.f1_proof(self.scene(exit_end=(9, 5)), self.AREA, ["R1", "R2"]))["exits_reached"], "fail")
        off_edge = [{"net": "OUT", "layer": "F.Cu", "at": [8, 5], "kind": "track"}]             # a pin that is not on the edge
        self.assertEqual(states(m.f1_proof(self.scene(exit_end=(8, 5)), self.AREA, ["R1", "R2"], off_edge))["exits_reached"], "fail")
        self.assertEqual(states(m.f1_proof(self.scene(stray=True), self.AREA, ["R1", "R2"], pins))["copper_inside_area"], "fail")
        self.assertEqual(m.summary(m.f1_proof(self.scene(stray=True), self.AREA, ["R1", "R2"], pins)), "fail")

    def test_a_net_on_a_plane_leaves_without_a_pin(self):
        facts = board(pads=[pad("U1.1", "GND", (2, 2)), pad("U1.2", "GND", (6, 2)), pad("J1.2", "GND", (20, 2))],
                      zones=[zone("z", "GND", "F.Cu", [square(-5, -5, 30, 30)])], unconnected=0)
        found = m.f1_proof(facts, self.AREA, ["U1"], pins=[])
        self.assertEqual(states(found)["exits_reached"], "pass")
        self.assertEqual(found[1]["details"]["by_plane_or_region"], ["GND"])

    def test_a_net_of_a_region_to_come_is_asked_for_its_vias_not_for_tracks(self):
        def scene(second_via=True):
            pads = [pad("U1.1", "+3V3", (2, 2), tracks=["s1"]), pad("U1.2", "+3V3", (6, 2), tracks=["s2"] if second_via else []),
                    pad("J1.1", "+3V3", (20, 2))]
            tracks = [track("s1", "+3V3", (2, 2), (2, 3), pads=["U1.1"], joined=["v1"])]
            vias = [via("v1", "+3V3", (2, 3), joined=["s1"])]
            if second_via:
                tracks.append(track("s2", "+3V3", (6, 2), (6, 3), pads=["U1.2"], joined=["v2"]))
                vias.append(via("v2", "+3V3", (6, 3), joined=["s2"]))
            return board(pads=pads, tracks=tracks, vias=vias, unconnected=2)
        without = m.f1_proof(scene(), self.AREA, ["U1"], pins=[])                 # no word of the scene: the rail is open
        self.assertEqual(states(without)["internal_connections_closed"], "fail")
        found = m.f1_proof(scene(), self.AREA, ["U1"], pins=[], region_nets={"+3V3": "In1.Cu"})
        self.assertEqual(states(found), {"internal_connections_closed": "pass", "exits_reached": "pass", "copper_inside_area": "pass",
                                         "region_nets_have_their_vias": "pass"})
        found = m.f1_proof(scene(second_via=False), self.AREA, ["U1"], pins=[], region_nets={"+3V3": "In1.Cu"})
        self.assertEqual((found[3]["state"], found[3]["value"], found[3]["details"]["bare"]), ("fail", "1/2", ["U1.2"]))
        outer = m.f1_proof(scene(), self.AREA, ["U1"], pins=[], region_nets={"+3V3": "In9.Cu"})   # a layer no via crosses
        self.assertEqual(outer[3]["state"], "fail")

    def test_the_selected_parts_stand_inside_the_area_on_its_side(self):
        inside = board(footprints=[footprint("R1", (2, 2)), footprint("R2", (6, 2))])
        self.assertEqual(m.f1_parts_inside(inside, self.AREA, ["R1", "R2"])["state"], "pass")
        over = board(footprints=[footprint("R1", (2, 2)), footprint("R2", (9.5, 2))])           # its courtyard crosses the edge
        found = m.f1_parts_inside(over, self.AREA, ["R1", "R2"])
        self.assertEqual((found["state"], found["value"]), ("fail", "1/2"))
        back = board(footprints=[footprint("R1", (2, 2), side="B")])
        self.assertEqual(m.f1_parts_inside(back, self.AREA, ["R1"])["state"], "fail")
        self.assertEqual(m.f1_parts_inside(inside, self.AREA, ["R1", "R9"])["state"], "could_not_run")


class AnAreaThatGrew(unittest.TestCase):
    """A-103: the proof may move the polygon out. The drawn polygon stays the mark unless the scene lets it grow."""
    AREA = {"id": "a", "polygon": [[10, 10], [20, 10], [20, 20], [10, 20]], "layers": ["F.Cu"], "sides": ["F"]}
    GROWN = [[10, 10], [23, 10], [23, 20], [10, 20]]                    # the right side moved out by 3 mm

    def facts(self, foreign_at=(40, 40), outline=(0, 0, 50, 50), closed=True):
        made = board(footprints=[footprint("R1", (12, 12)), footprint("R2", (15, 15)), footprint("C9", foreign_at)])
        made["board"]["outline"] = {"closed": closed, "polygons": [square(*outline)] if closed else []}
        return made

    def said(self, stands=True, given=None, polygon=None):
        return {"stands": stands, "steps": [{"side": "right", "mm": 3.0}], "given": given or self.AREA["polygon"],
                "polygon": polygon or self.GROWN, "added_mm2": 30.0, "said": "the right side moved out by 3 mm"}

    def test_the_polygon_as_drawn_passes_and_a_grown_one_only_where_the_scene_lets_it_grow(self):
        same = m.f1_area_growth(self.facts(), self.AREA, self.AREA["polygon"], ["R1", "R2"])
        self.assertEqual(states(same), {"area_as_given": "pass"})
        turned = [[20, 20], [10, 20], [10, 10], [20, 10]]                # the same ground, listed from another corner
        self.assertEqual(states(m.f1_area_growth(self.facts(), self.AREA, turned, ["R1", "R2"],
                                                 said=self.said(stands=False, polygon=turned))),
                         {"area_as_given": "pass", "area_growth": "pass"})
        grown = m.f1_area_growth(self.facts(), self.AREA, self.GROWN, ["R1", "R2"], said=self.said())
        self.assertEqual(states(grown), {"area_as_given": "fail", "area_growth": "pass"})        # sound, and not what was drawn
        self.assertEqual(m.summary(grown), "fail")
        self.assertIn("30.000 mm2 added", grown[0]["why"])
        allowed = m.f1_area_growth(self.facts(), self.AREA, self.GROWN, ["R1", "R2"], may_grow=True, said=self.said())
        self.assertEqual(states(allowed), {"area_as_given": "pass", "area_growth": "pass"})
        self.assertEqual(m.f1_area_growth(self.facts(), self.AREA, None, ["R1", "R2"])[0]["state"], "could_not_run")

    def test_a_growth_over_a_foreign_part_off_the_board_onto_another_area_or_untruly_said_fails(self):
        ask = lambda facts, polygon=None, said="default", others=(): m.f1_area_growth(
            facts, self.AREA, polygon or self.GROWN, ["R1", "R2"], others, True, self.said() if said == "default" else said)
        over_a_part = ask(self.facts(foreign_at=(22, 15)))
        self.assertEqual(states(over_a_part)["area_growth"], "fail")
        self.assertIn("C9", over_a_part[1]["why"])
        self.assertEqual(states(ask(self.facts(outline=(0, 0, 21, 50))))["area_growth"], "fail")           # 2 mm beyond the edge
        other = [{"id": "b", "polygon": [[22, 0], [30, 0], [30, 30], [22, 30]]}]
        onto = ask(self.facts(), others=other)
        self.assertEqual(states(onto)["area_growth"], "fail")
        self.assertIn("another area: b", onto[1]["why"])
        shifted = [[12, 10], [23, 10], [23, 20], [12, 20]]                                                 # lets go of 2 mm on the left
        self.assertIn("does not hold the drawn one", ask(self.facts(), shifted, self.said(polygon=shifted))[1]["why"])
        self.assertIn("growth.stands", ask(self.facts(), said=self.said(stands=False))[1]["why"])
        self.assertIn("growth.given", ask(self.facts(), said=self.said(given=self.GROWN))[1]["why"])
        self.assertIn("no `growth` record", ask(self.facts(), said=None)[1]["why"])
        self.assertEqual(ask(self.facts(closed=False))[1]["state"], "could_not_run")                      # no outline to judge by


class PowerRegions(unittest.TestCase):
    RAIL = [{"net": "+5V", "layer": "In1.Cu", "width_mm": 1.0}]

    def test_a_region_under_every_via_in_one_piece_that_carries_the_current(self):
        facts = board(vias=[via("v1", "+5V", (1, 2)), via("v2", "+5V", (9, 2))], zones=[zone("z", "+5V", "In1.Cu", [square(0, 0, 10, 4)])])
        found = m.f2_regions(facts, self.RAIL)
        self.assertEqual(list(states(found).values()), ["pass", "pass", "pass"])
        self.assertGreaterEqual(found[2]["value"], 1.0)

    def test_a_bare_via_two_islands_and_a_neck_each_fail(self):
        bare = board(vias=[via("v1", "+5V", (1, 2)), via("v2", "+5V", (20, 2))], zones=[zone("z", "+5V", "In1.Cu", [square(0, 0, 10, 4)])])
        found = m.f2_regions(bare, self.RAIL)
        self.assertEqual((found[0]["state"], found[0]["value"]), ("fail", "1/2"))
        self.assertEqual(found[2]["state"], "could_not_run")                                   # no current through a gap
        two = board(vias=[via("v1", "+5V", (1, 2)), via("v2", "+5V", (21, 2))],
                    zones=[zone("z", "+5V", "In1.Cu", [square(0, 0, 10, 4), square(20, 0, 30, 4)])])
        self.assertEqual(states(m.f2_regions(two, self.RAIL))["one_piece +5V@In1.Cu"], "fail")
        dumbbell = {"outline": [[0, 0], [4, 0], [4, 1.85], [8, 1.85], [8, 0], [12, 0], [12, 4], [8, 4], [8, 2.15], [4, 2.15],
                                [4, 4], [0, 4]], "holes": []}                                  # two squares, a neck of 0.3 mm
        neck = board(vias=[via("v1", "+5V", (2, 2)), via("v2", "+5V", (10, 2))], zones=[zone("z", "+5V", "In1.Cu", [dumbbell])])
        found = m.f2_regions(neck, self.RAIL)
        self.assertEqual([entry["state"] for entry in found], ["pass", "pass", "fail"])
        self.assertAlmostEqual(found[2]["value"], 0.3, delta=0.03)
        thin = [{"net": "+5V", "layer": "In1.Cu", "width_mm": 0.25}]                           # a smaller current: the neck is enough
        self.assertEqual(m.f2_regions(neck, thin)[2]["state"], "pass")

    def island(self, *boxes):
        from shapely.geometry import box as rectangle
        from shapely.ops import unary_union
        shape = unary_union([rectangle(*corners) for corners in boxes])
        return {"outline": [list(point) for point in shape.exterior.coords[:-1]], "holes": []}

    def branched(self, island):
        vias = [via("s", "+5V", (1, 2)), via("a", "+5V", (19, 2)), via("b", "+5V", (4.5, 13))]
        return board(vias=vias, zones=[zone("z", "+5V", "In1.Cu", [island])])

    BRANCHED = [{"net": "+5V", "layer": "In1.Cu", "source": [1, 2], "widths": [[0.1, 0.25], [1.0, 0.8], [3.0, 1.5]],
                 "terminals": [{"at": [19, 2], "amps": 2.0}, {"at": [4.5, 13], "amps": 0.05}]}]

    def test_each_neck_is_asked_for_the_current_through_it(self):
        # a trunk 4 mm wide at the source, a branch 2 mm wide to the 2 A sink, a branch 0.4 mm wide to the 50 mA sink
        good = self.island((0, 0, 10, 4), (10, 1, 20, 3), (4, 4, 4.4, 12), (3, 12, 6, 14))
        found = m.f2_regions(self.branched(good), self.BRANCHED)
        self.assertEqual([entry["state"] for entry in found], ["pass", "pass", "pass"])
        self.assertEqual(found[2]["name"], "carries_its_current +5V@In1.Cu")
        whole = found[2]["details"]["narrowest_against_the_whole_current"]       # reported, it judges nothing:
        self.assertFalse(whole["ok"])                                             # 0.4 mm against the 1.5 mm of 2.05 A
        self.assertAlmostEqual(whole["narrowest_mm"], 0.4, delta=0.03)

    def test_a_branch_too_thin_for_its_own_current_fails_and_is_named(self):
        thin = self.island((0, 0, 10, 4), (10, 1.7, 20, 2.3), (18, 0, 22, 4), (4, 4, 4.4, 12), (3, 12, 6, 14))   # 0.6 mm to 2 A
        found = m.f2_regions(self.branched(thin), self.BRANCHED)[2]
        self.assertEqual((found["state"], found["value"]), ("fail", 1))
        worst = found["details"]["failures"][0]
        self.assertEqual((worst["terminals"], worst["amps"], worst["needed_mm"], worst["cut_at_mm"]), ([[19, 2]], 2.0, 1.5, 0.8))
        hair = self.island((0, 0, 10, 4), (10, 1, 20, 3), (4, 4, 4.2, 12), (3, 12, 6, 14))                       # 0.2 mm to 50 mA
        found = m.f2_regions(self.branched(hair), self.BRANCHED)[2]
        self.assertEqual(found["state"], "fail")
        self.assertEqual((found["details"]["failures"][0]["amps"], found["details"]["failures"][0]["cut_at_mm"]), (0.05, 0.25))
        choked = self.island((0, 1.8, 3, 2.2), (3, 0, 10, 4), (10, 1, 20, 3), (4, 4, 4.4, 12), (3, 12, 6, 14))   # the source on 0.4 mm
        found = m.f2_regions(self.branched(choked), self.BRANCHED)[2]
        self.assertEqual(found["state"], "fail")
        self.assertTrue(found["details"]["failures"][0]["source_choked"])
        self.assertEqual(m.width_for([[0.1, 0.25], [1.0, 0.8]], 0.5), 0.8)
        self.assertEqual(m.width_for([[0.1, 0.25], [1.0, 0.8]], 7.0), 0.8)                                        # above the table: its last row

    def test_on_a_board_that_came_with_its_vias_the_named_ones_must_be_covered(self):
        facts = board(vias=[via("v1", "+5V", (1, 2)), via("v2", "+5V", (9, 2)), via("v3", "+5V", (20, 2))],
                      zones=[zone("z", "+5V", "In1.Cu", [square(0, 0, 10, 4)])])
        rail = {"net": "+5V", "layer": "In1.Cu", "width_mm": 1.0, "must_cover": [[1, 2], [9, 2]]}
        found = m.f2_regions(facts, [rail])[0]
        self.assertEqual((found["state"], found["value"], found["details"]["bare_not_named"]), ("pass", "2/2", 1))
        rail["must_cover"] = [[1, 2], [20, 2]]
        self.assertEqual(m.f2_regions(facts, [rail])[0]["state"], "fail")
        rail["must_cover"] = [[1, 2], [5, 5]]                                     # no via stands there
        self.assertEqual(m.f2_regions(facts, [rail])[0]["state"], "could_not_run")

    def test_the_one_width_line_is_named_for_what_it_measures(self):
        # K-014: a rail with `width_mm` alone asks no current - its line is `no_neck_below_width`; `carries_its_current`
        # is the name of the D-025 form alone (source, terminals, widths: test_each_neck_is_asked_for_the_current_through_it)
        facts = board(vias=[via("v1", "+5V", (1, 2)), via("v2", "+5V", (9, 2))], zones=[zone("z", "+5V", "In1.Cu", [square(0, 0, 10, 4)])])
        found = m.f2_regions(facts, self.RAIL)
        self.assertEqual([entry["name"] for entry in found],
                         ["region_under_every_via +5V@In1.Cu", "one_piece +5V@In1.Cu", "no_neck_below_width +5V@In1.Cu"])
        self.assertEqual((found[2]["allowed"], found[2]["state"]), (">= 1.0 mm", "pass"))
        self.assertFalse(any("carries_its_current" in entry["name"] for entry in found))
        no_end = board(zones=[zone("z", "+5V", "In1.Cu", [square(0, 0, 10, 4)])])
        self.assertEqual(m.f2_regions(no_end, self.RAIL)[2]["name"], "no_neck_below_width +5V@In1.Cu")
        self.assertEqual(m.f2_regions(no_end, self.BRANCHED)[2]["name"], "carries_its_current +5V@In1.Cu")
        unfilled = board(vias=[via("v1", "+5V", (1, 2))], filled=False)
        self.assertEqual([entry["name"] for entry in m.f2_regions(unfilled, self.RAIL)],
                         ["region_under_every_via", "one_piece", "no_neck_below_width"])
        self.assertEqual([entry["name"] for entry in m.f2_regions(unfilled, self.BRANCHED)],
                         ["region_under_every_via", "one_piece", "carries_its_current"])
        neither = [{"net": "+5V", "layer": "In1.Cu"}]                             # no width and no currents: said, under the old name
        self.assertEqual((m.f2_regions(facts, neither)[2]["name"], m.f2_regions(facts, neither)[2]["state"]),
                         ("carries_its_current +5V@In1.Cu", "could_not_run"))

    def test_with_named_vias_the_neck_is_asked_between_the_named_ends(self):
        # K-014 (BUILDER-C's request): a board that came with its vias, one of them where no region can reach it. The
        # scene names the two it asks for: the bare third one does not stop the neck's measure ...
        facts = board(vias=[via("v1", "+5V", (1, 2)), via("v2", "+5V", (9, 2)), via("v3", "+5V", (20, 2))],
                      zones=[zone("z", "+5V", "In1.Cu", [square(0, 0, 10, 4)])])
        rail = {"net": "+5V", "layer": "In1.Cu", "width_mm": 1.0, "must_cover": [[1, 2], [9, 2]]}
        found = m.f2_regions(facts, [rail])
        self.assertEqual([entry["state"] for entry in found], ["pass", "pass", "pass"])
        self.assertEqual((found[2]["name"], found[2]["details"]["ends_asked"], found[2]["details"]["ends_not_named"]),
                         ("no_neck_below_width +5V@In1.Cu", 2, 1))
        # ... without the names every end is asked, and the bare one stops it as before
        self.assertEqual(m.f2_regions(facts, [dict(rail, must_cover=None)])[2]["state"], "could_not_run")
        # ... a NAMED end that is bare stops it, and so does a named via that is not on the board
        named_bare = m.f2_regions(facts, [dict(rail, must_cover=[[1, 2], [20, 2]])])[2]
        self.assertEqual(named_bare["state"], "could_not_run")
        self.assertIn("1 of the ends the scene names are bare", named_bare["why"])
        self.assertEqual(m.f2_regions(facts, [dict(rail, must_cover=[[1, 2], [5, 5]])])[2]["state"], "could_not_run")
        # ... and the neck between the NAMED ends is what is measured: a dumbbell with a 0.3 mm waist
        dumbbell = {"outline": [[0, 0], [4, 0], [4, 1.85], [8, 1.85], [8, 0], [12, 0], [12, 4], [8, 4], [8, 2.15], [4, 2.15],
                                [4, 4], [0, 4]], "holes": []}
        waist = board(vias=[via("v1", "+5V", (2, 2)), via("v2", "+5V", (10, 2)), via("v3", "+5V", (3, 3)), via("v4", "+5V", (30, 2))],
                      zones=[zone("z", "+5V", "In1.Cu", [dumbbell])])
        across = m.f2_regions(waist, [dict(rail, must_cover=[[2, 2], [10, 2]])])[2]      # one end on each side of the waist
        self.assertEqual(across["state"], "fail")
        self.assertAlmostEqual(across["value"], 0.3, delta=0.03)
        one_side = m.f2_regions(waist, [dict(rail, must_cover=[[2, 2], [3, 3]])])[2]     # both on the left square: no waist between
        self.assertEqual(one_side["state"], "pass")

    def test_a_bare_via_the_feature_does_not_report_fails_its_word(self):
        facts = board(vias=[via("v1", "+5V", (1, 2)), via("v2", "+5V", (20, 2)), via("v3", "+5V", (30, 2))],
                      zones=[zone("z", "+5V", "In1.Cu", [square(0, 0, 10, 4)])])
        honest = [{"net": "+5V", "at": [20, 2]}, {"net": "+5V", "at": [30.004, 2]}]
        found = m.f2_uncovered_named(facts, self.RAIL, honest)
        self.assertEqual((found["state"], found["value"]), ("pass", "2/2"))
        found = m.f2_uncovered_named(facts, self.RAIL, honest[:1] + [{"net": "+5V", "at": [1, 2]}])
        self.assertEqual((found["state"], found["value"]), ("fail", "1/2"))                  # v3 is bare and not named
        self.assertEqual(found["details"]["reported_but_covered"], [{"net": "+5V", "at": [1, 2]}])
        self.assertEqual(m.f2_uncovered_named(facts, self.RAIL, None)["state"], "could_not_run")
        self.assertEqual(m.f2_uncovered_named(facts, self.RAIL, [{"net": "GND", "at": [20, 2]}, honest[1]])["state"], "fail")

    def test_nothing_is_said_without_a_fill_or_without_a_via(self):
        unfilled = board(vias=[via("v1", "+5V", (1, 2))], filled=False)
        self.assertEqual(set(states(m.f2_regions(unfilled, self.RAIL)).values()), {"could_not_run"})
        empty = board(zones=[zone("z", "+5V", "In1.Cu", [square(0, 0, 10, 4)])])
        self.assertEqual(set(states(m.f2_regions(empty, self.RAIL)).values()), {"could_not_run"})
        outer_only = board(vias=[via("v1", "+5V", (1, 2), layers=("F.Cu", "F.Cu"))], zones=[zone("z", "+5V", "In1.Cu", [square(0, 0, 10, 4)])])
        self.assertEqual(m.f2_regions(outer_only, self.RAIL)[0]["state"], "could_not_run")     # it does not cross the layer


class FanOut(unittest.TestCase):
    def part(self, with_stub=("U1.1", "U1.2", "U1.3", "U1.4"), via_at=None, plane=True):
        centres = {"U1.1": (0, 0), "U1.2": (6, 0), "U1.3": (6, 6), "U1.4": (0, 6)}
        inward = {"U1.1": (1.5, 1.5), "U1.2": (4.5, 1.5), "U1.3": (4.5, 4.5), "U1.4": (1.5, 4.5)}
        inward.update(via_at or {})
        nets = {"U1.1": "GND", "U1.2": "S1", "U1.3": "S2", "U1.4": "S3"}
        pads, tracks, vias = [], [], []
        for pad_id, at in centres.items():
            mine = pad_id in with_stub
            pads.append(pad(pad_id, nets[pad_id], at, tracks=["t" + pad_id] if mine else []))
            pads.append(pad("X" + pad_id[1:], nets[pad_id], (30, at[1] + at[0])))               # the other end of each net
            if mine:
                tracks.append(track("t" + pad_id, nets[pad_id], at, inward[pad_id], pads=[pad_id], joined=["v" + pad_id]))
                vias.append(via("v" + pad_id, nets[pad_id], inward[pad_id], joined=["t" + pad_id]))
        zones = [zone("z", "GND", "In1.Cu", [square(-2, -2, 8, 8)])] if plane else []
        return board(pads=pads, tracks=tracks, vias=vias, zones=zones, unconnected=4)    # each net: U1's pad and a far pad

    def test_every_pin_escapes_inward_and_the_supply_pin_reaches_its_plane(self):
        found = m.f3_fanout(self.part(), "U1", plane_layers={"GND": "In1.Cu"})
        self.assertEqual(states(found), {"pins_escaped": "pass", "escapes_inward": "pass", "supply_reaches_its_plane": "pass"})
        self.assertEqual(found[0]["value"], "4/4")

    def test_a_via_on_the_axis_of_an_end_pin_of_a_two_row_package_stands_under_the_body(self):
        # an SOIC-8: pads at x = +-2.475, y = -1.905 .. 1.905; every pin's via straight inward on the pin's own axis
        pads, tracks, vias = [], [], []
        for index, y in enumerate((-1.905, -0.635, 0.635, 1.905)):
            for side, x in (("L", -2.475), ("R", 2.475)):
                name, net = f"U2.{side}{index}", f"N{side}{index}"
                inner = (-1.1 if side == "L" else 1.1, y)
                pads += [pad(name, net, (x, y), size=0.6, tracks=["t" + name]), pad("X" + name[1:], net, (30 + index, 5 if side == "L" else 9))]
                tracks.append(track("t" + name, net, (x, y), inner, pads=[name], joined=["v" + name]))
                vias.append(via("v" + name, net, inner, joined=["t" + name]))
        facts = board(pads=pads, tracks=tracks, vias=vias, unconnected=8)
        found = m.f3_fanout(facts, "U2")
        self.assertEqual((found[0]["value"], found[1]["state"], found[1]["value"]), ("8/8", "pass", "8/8"))
        vias[0]["at"] = [-4.2, -1.905]                          # one via beyond the outer end of its pad: outward
        self.assertEqual(m.f3_fanout(board(pads=pads, tracks=tracks, vias=vias, unconnected=8), "U2")[1]["value"], "7/8")

    def test_a_pin_without_a_way_a_via_outside_the_ring_and_a_missing_plane_each_fail(self):
        held = m.f3_fanout(self.part(with_stub=("U1.1", "U1.2", "U1.3")), "U1", plane_layers={"GND": "In1.Cu"})
        self.assertEqual((held[0]["state"], held[0]["value"], held[0]["details"]["held"]), ("fail", "3/4", ["U1.4"]))
        self.assertEqual(m.f3_fanout(self.part(with_stub=("U1.1", "U1.2", "U1.3")), "U1", escape_target=0.75)[0]["state"], "pass")
        out = m.f3_fanout(self.part(via_at={"U1.2": (9, -2)}), "U1", plane_layers={"GND": "In1.Cu"})
        self.assertEqual((out[1]["state"], out[1]["value"]), ("fail", "3/4"))
        self.assertEqual(m.f3_fanout(self.part(via_at={"U1.2": (9, -2)}), "U1", inward=False)[1]["state"], "pass")
        bare = m.f3_fanout(self.part(plane=False), "U1", plane_layers={"GND": "In1.Cu"})
        self.assertEqual(bare[2]["state"], "fail")
        self.assertEqual(m.f3_fanout(self.part(), "R9")[0]["state"], "could_not_run")


    def test_the_default_scope_asks_the_supply_and_ground_pins_alone(self):
        # K-015: `pins: supply` - the command's default scope fans out the pins of the nets that have a plane; the three
        # signal pins of U1 have no stub here and are not asked
        facts = self.part(with_stub=("U1.1",))
        scoped = m.f3_fanout(facts, "U1", plane_layers={"GND": "In1.Cu"}, pins="supply")
        self.assertEqual((scoped[0]["state"], scoped[0]["value"], scoped[2]["value"]), ("pass", "1/1", "1/1"))
        every = m.f3_fanout(facts, "U1", plane_layers={"GND": "In1.Cu"})
        self.assertEqual((every[0]["state"], every[0]["value"]), ("fail", "1/4"))
        self.assertEqual(m.f3_fanout(facts, "U1", pins="supply")[0]["state"], "could_not_run")      # no plane named: nothing is asked
        self.assertEqual(m.f3_fanout(facts, "U1", pins="some")[0]["state"], "could_not_run")

    def test_a_fill_that_nothing_joins_to_the_plane_is_not_the_plane(self):
        # K-016: the via of U1.1 touches a small island of GND on In1.Cu; the plane itself (the largest island of the
        # net on that layer) lies apart - as inside a ring of vias whose clearance holes run together (an LQFP-48 with
        # every pin fanned out). KiCad counts that connection open; the measure must not call the pin reached.
        facts = self.part()
        facts["zones"] = [zone("z", "GND", "In1.Cu", [square(1, 1, 2, 2), square(2.3, -2, 40, 8)])]
        cut = m.f3_fanout(facts, "U1", plane_layers={"GND": "In1.Cu"})
        self.assertEqual((cut[2]["state"], cut[2]["value"], cut[2]["details"]["missing"], cut[2]["details"]["cut_off"]),
                         ("fail", "0/1", ["U1.1"], ["U1.1"]))
        self.assertIn("nothing joins to the plane", cut[2]["why"])
        self.assertEqual((cut[0]["state"], cut[1]["state"]), ("pass", "pass"))                  # escaped and inward it is
        # ... a via of the net that stands on both islands joins them: the small one is the plane's copper then
        joined = self.part()
        joined["zones"] = facts["zones"]
        joined["vias"].append(via("vj", "GND", (2.15, 1.5)))
        found = m.f3_fanout(joined, "U1", plane_layers={"GND": "In1.Cu"})
        self.assertEqual((found[2]["state"], found[2]["value"], found[2]["details"]["cut_off"]), ("pass", "1/1", []))
        # ... and a pin whose via touches no fill at all is missing, but not `cut_off`
        bare = self.part()
        bare["zones"] = [zone("z", "GND", "In1.Cu", [square(2.3, -2, 40, 8)])]
        none = m.f3_fanout(bare, "U1", plane_layers={"GND": "In1.Cu"})
        self.assertEqual((none[2]["state"], none[2]["details"]["missing"], none[2]["details"]["cut_off"]), ("fail", ["U1.1"], []))

    def exposed(self, other_part=False, other_net=False):
        """A package with an exposed pad: two ground pins run by a stub under the body INTO the pad, the pad has its
        two vias (K-015). `other_part`: the big pad belongs to another part; `other_net`: it is on another net."""
        big_ref, big_net = ("U9" if other_part else "U3"), ("VCC" if other_net else "GND")
        pads = [pad("U3.1", "GND", (0, 0), size=0.4, tracks=["t1"]), pad("U3.2", "GND", (0, 4), size=0.4, tracks=["t2"]),
                pad("U3.3", "S1", (4, 0), size=0.4), pad("U3.4", "S2", (4, 4), size=0.4),
                pad(big_ref + ".EP", big_net, (2, 2), size=2.0, tracks=["t1", "t2", "ve1", "ve2"]),
                pad("X.1", "GND", (30, 0)), pad("X.2", "S1", (30, 4)), pad("X.3", "S2", (30, 8)), pad("X.4", "VCC", (30, 12))]
        tracks = [track("t1", "GND", (0, 0), (1.2, 1.2), pads=["U3.1", big_ref + ".EP"]),
                  track("t2", "GND", (0, 4), (1.2, 2.8), pads=["U3.2", big_ref + ".EP"])]
        vias = [via("ve1", big_net, (1.6, 2.0), pads=[big_ref + ".EP"]), via("ve2", big_net, (2.4, 2.0), pads=[big_ref + ".EP"])]
        return board(pads=pads, tracks=tracks, vias=vias, zones=[zone("z", "GND", "In1.Cu", [square(-2, -2, 8, 8)])], unconnected=3)

    def test_a_pin_that_runs_into_its_packages_exposed_pad_has_that_pads_vias(self):
        # K-015 (BUILDER-B's reading for F3, taken): the stub of U3.1 ends on U3.EP - same part, same net - and the walk
        # goes on through it: the pad's two vias are the pin's vias
        facts = self.exposed()
        walk = m.StubWalk(facts)
        self.assertEqual(walk.from_pad("p-U3.1"), (["t1", "t2"], ["ve1", "ve2"]))   # the pad's other stub is walked too:
        self.assertEqual(walk.through["p-U3.1"], ["p-U3.EP", "p-U3.2"])            # it ends on U3.2, its own part and net
        found = m.f3_fanout(facts, "U3", plane_layers={"GND": "In1.Cu"})
        self.assertEqual((found[2]["state"], found[2]["value"]), ("pass", "3/3"))               # both pins and the pad itself
        self.assertEqual(found[1]["state"], "pass")                                             # the pad's vias stand under the body
        # ... a pad of ANOTHER part on the same net still ends the walk: its vias are not this pin's
        walk = m.StubWalk(self.exposed(other_part=True))
        self.assertEqual(walk.from_pad("p-U3.1"), (["t1"], []))
        self.assertNotIn("p-U3.1", walk.through)
        other = m.f3_fanout(self.exposed(other_part=True), "U3", plane_layers={"GND": "In1.Cu"})
        self.assertEqual((other[2]["state"], other[2]["details"]["missing"]), ("fail", ["U3.1", "U3.2"]))
        # ... and so does a pad of its own part on ANOTHER net
        self.assertEqual(m.StubWalk(self.exposed(other_net=True)).from_pad("p-U3.1"), (["t1"], []))


class Lengths(unittest.TestCase):
    GROUPS = [{"id": "usb", "kind": "pair_skew", "nets": ["/USB_P", "/USB_N"], "tolerance_mm": 0.15},
              {"id": "clk", "kind": "length", "nets": ["/CLK"], "tolerance_mm": 0.0, "window_mm": {"min": 20.0, "max": 25.0}}]

    def probe(self, lengths, extra=()):
        found = [{"type": "length_out_of_range", "severity": "error",
                  "description": f"Track length out of range (rule 'checker_probe_length' min length 2000.0000 mm; actual: {value} mm)",
                  "items": [{"description": f"Track [{net}] on F.Cu, length 1.0 mm"}]} for net, value in lengths.items()]
        return {"violations": found + list(extra), "unconnected_items": []}

    def test_the_checkers_own_rules_name_the_nets_and_probe_their_lengths(self):
        text = m.length_rules(self.GROUPS)
        self.assertIn("(rule \"checker_skew_usb\"", text)
        self.assertIn("A.NetName == '/USB_P' || A.NetName == '/USB_N'", text)
        self.assertIn("(constraint skew (max 0.15mm))", text)
        self.assertIn("(constraint length (min 20.0mm) (max 25.0mm))", text)
        self.assertIn("checker_probe_length", text)
        self.assertNotIn("checker_probe_length", m.length_rules(self.GROUPS, probe=False))
        self.assertEqual(m.kicad_lengths(self.probe({"/USB_P": 31.25, "/USB_N": 31.3})), {"/USB_P": 31.25, "/USB_N": 31.3})

    def test_a_net_is_found_under_the_name_kicad_prints(self):
        group = [{"id": "vpp", "kind": "length", "nets": ["/VPP{slash}MCLR"], "tolerance_mm": 0.0, "window_mm": {"min": 10.0, "max": 12.0}}]
        self.assertIn("A.NetName == '/VPP{slash}MCLR'", m.length_rules(group))          # the rule asks by the file's name
        judged = self.probe({"/VPP/MCLR": 11.5})                                         # the report prints the plain one
        found = m.f4_lengths(judged, group, pcbx_lengths={"/VPP/MCLR": 11.5004})
        self.assertEqual([entry["state"] for entry in found], ["pass", "pass"])
        self.assertEqual(m.shown("/A{slash}B{colon}C"), "/A/B:C")

    def test_pcbx_may_say_a_length_as_the_row_of_its_document(self):
        # `pcbx tune length` (B-403) prints {net: {total_mm, tracks_mm, vias_mm, ...}}: the total is the length
        judged = self.probe({"/USB_P": 31.25, "/USB_N": 31.3, "/CLK": 22.0})
        rows = {"/USB_P": {"total_mm": 31.2504, "tracks_mm": 28.1604, "vias_mm": 3.09, "vias": 2}, "/USB_N": {"total_mm": 31.3},
                "/CLK": 22.0, "/OTHER": {"tracks_mm": 4.0}}                               # (a row without a total is not compared)
        found = m.f4_lengths(judged, self.GROUPS, pcbx_lengths=rows)
        self.assertEqual(list(states(found).values()), ["pass", "pass", "pass"])
        self.assertEqual(found[2]["details"]["nets"], 3)
        off = dict(rows, **{"/USB_N": {"total_mm": 31.5}})
        self.assertEqual(states(m.f4_lengths(judged, self.GROUPS, pcbx_lengths=off))["pcbx_length_equals_kicad"], "fail")

    def test_a_net_of_a_group_without_a_length_from_pcbx_fails_the_comparison(self):
        # K-025: EVERY net of the groups that KiCad measures is asked of pcbx. One its document names no length for was
        # silently left out of the comparison - the measure passed on the nets that were there
        judged = self.probe({"/USB_P": 31.25, "/USB_N": 31.3, "/CLK": 22.0})
        found = m.f4_lengths(judged, self.GROUPS, pcbx_lengths={"/USB_P": 31.2504, "/CLK": 22.0})
        self.assertEqual(list(states(found).values()), ["pass", "pass", "fail"])                # KiCad's own verdicts stand
        self.assertEqual(found[2]["why"], "pcbx names no length for 1 net(s) of the groups that KiCad measures: /USB_N")
        self.assertEqual(found[2]["details"], {"nets": 2, "left_out_not_a_length": [], "without_a_pcbx_length": ["/USB_N"]})
        # ... and so does a row of the document that carries no total
        rows = {"/USB_P": {"total_mm": 31.2504}, "/USB_N": {"tracks_mm": 28.0}, "/CLK": {"total_mm": 22.0}}
        self.assertEqual(states(m.f4_lengths(judged, self.GROUPS, pcbx_lengths=rows))["pcbx_length_equals_kicad"], "fail")
        # a length that is off AND a net that is missing: both are said
        both = m.f4_lengths(judged, self.GROUPS, pcbx_lengths={"/USB_P": 31.5, "/CLK": 22.0})[2]
        self.assertEqual(both["state"], "fail")
        self.assertIn("/USB_P: KiCad 31.25 mm, pcbx 31.5 mm; pcbx names no length for 1 net(s)", both["why"])
        # NOT asked: a net no group names, and a net whose count by KiCad is no length (K-019: it has no verdict at all)
        whole = m.f4_lengths(judged, self.GROUPS, pcbx_lengths={"/USB_P": 31.2504, "/USB_N": 31.3, "/CLK": 22.0, "/OTHER": 5.0})[2]
        self.assertEqual((whole["state"], whole["why"], whole["details"]), ("pass", "", {"nets": 3, "left_out_not_a_length": []}))
        odd = self.probe({"/USB_P": -1517.4633, "/USB_N": -1517.4403, "/CLK": 22.0})
        alone = m.f4_lengths(odd, self.GROUPS, pcbx_lengths={"/CLK": 22.0})[2]
        self.assertEqual((alone["state"], alone["details"]), ("pass", {"nets": 1, "left_out_not_a_length": ["/USB_N", "/USB_P"]}))
        # pcbx names NOTHING the groups have: all three fail it by name (it was 'could not run': no net from both)
        none = m.f4_lengths(judged, self.GROUPS, pcbx_lengths={"/OTHER": 5.0})[2]
        self.assertEqual((none["state"], none["value"]), ("fail", None))
        self.assertEqual(none["why"], "pcbx names no length for 3 net(s) of the groups that KiCad measures: /CLK, /USB_N, /USB_P")
        self.assertEqual(none["details"], {"nets": 0, "left_out_not_a_length": [], "without_a_pcbx_length": ["/CLK", "/USB_N", "/USB_P"]})
        self.assertEqual(m.f4_lengths(judged, self.GROUPS, pcbx_lengths={})[2]["state"], "fail")
        # nothing KiCad measures as a length: nothing is asked of pcbx - no verdict, and never a failure of pcbx's
        nothing = m.f4_lengths(self.probe({"/USB_P": -1517.4633, "/USB_N": -1517.4403, "/CLK": -3.0}), self.GROUPS, pcbx_lengths={})[2]
        self.assertEqual(nothing["state"], "could_not_run")
        self.assertIn("KiCad measures no net of the groups as a length (3 left out", nothing["why"])
        # no comparison asked (pcbx_lengths None): no such measure at all, as before
        self.assertEqual(sorted(states(m.f4_lengths(judged, self.GROUPS))), ["within_tolerance clk", "within_tolerance usb"])

    def test_inside_outside_and_not_measurable(self):
        good = self.probe({"/USB_P": 31.25, "/USB_N": 31.3, "/CLK": 22.0})
        found = m.f4_lengths(good, self.GROUPS, pcbx_lengths={"/USB_P": 31.2504, "/USB_N": 31.3, "/CLK": 22.0})
        self.assertEqual(list(states(found).values()), ["pass", "pass", "pass"])
        self.assertAlmostEqual(found[0]["value"], 0.05)
        skewed = self.probe({"/USB_P": 31.0, "/USB_N": 31.3, "/CLK": 26.0})
        found = m.f4_lengths(skewed, self.GROUPS, pcbx_lengths={"/USB_P": 31.5, "/USB_N": 31.3, "/CLK": 26.0})
        self.assertEqual(list(states(found).values()), ["fail", "fail", "fail"])
        self.assertIn("/USB_P", found[2]["why"])
        said = self.probe({"/USB_P": 31.25, "/USB_N": 31.3, "/CLK": 22.0}, extra=[
            {"type": "skew_out_of_range", "severity": "error", "description": "Skew (rule 'checker_skew_usb' max 0.15 mm; actual 0.4 mm)", "items": []}])
        self.assertEqual(m.f4_lengths(said, self.GROUPS)[0]["state"], "fail")                  # KiCad's word decides too
        self.assertEqual(m.f4_lengths(good, self.GROUPS, open_nets={"/USB_N": 1})[0]["state"], "could_not_run")
        self.assertEqual(m.f4_lengths(self.probe({"/USB_P": 31.25}), self.GROUPS)[0]["state"], "could_not_run")

    def test_the_probe_asks_a_length_kicad_can_hold(self):
        # K-019: KiCad counts in 32-bit nanometres - 2147.48 mm is its largest length; a probe beyond it is cut down
        self.assertLess(m.PROBE_MIN_MM, m.KICAD_LARGEST_MM)
        self.assertAlmostEqual(m.KICAD_LARGEST_MM, 2147.483647)
        probe = [rule for rule in m.length_rules(self.GROUPS).split("(rule ") if "checker_probe_length" in rule][0]
        self.assertIn(f"(constraint length (min {m.PROBE_MIN_MM}mm))", probe)
        asked = [float(number) for number in re.findall(r"([0-9]+(?:\.[0-9]+)?)mm", m.length_rules(self.GROUPS))]
        self.assertTrue(asked and max(asked) < m.KICAD_LARGEST_MM, asked)

    def test_a_negative_length_is_read_and_gives_no_verdict(self):
        # K-019: 130 of 318 nets of the designer's hackrf_one had a negative `actual`; the old reading took none of
        # them. The sign is read - and the number is NOT a length (KiCad 9.0.6 is off by -1518.4857 mm there)
        said = self.probe({"/USB_P": -1517.4633, "/USB_N": -1517.4403, "/CLK": 22.0})
        self.assertEqual(m.kicad_lengths(said), {"/USB_P": -1517.4633, "/USB_N": -1517.4403, "/CLK": 22.0})
        for text, value in (("actual: -0.0010 mm", -0.001), ("actual -12 mm", -12.0), ("Actual: 7.5mm", 7.5)):
            self.assertEqual(float(m.LENGTH_IN_TEXT.search(text).group(1)), value)
        found = m.f4_lengths(said, self.GROUPS, pcbx_lengths={"/USB_P": 3.25, "/USB_N": 3.3, "/CLK": 22.0})
        self.assertEqual(list(states(found).values()), ["could_not_run", "pass", "pass"])      # a skew of 0.023 mm is NOT said
        self.assertIn("/USB_P -1517.4633 mm is below zero", found[0]["why"])
        self.assertIn("/USB_N", found[0]["why"])
        self.assertEqual(found[2]["details"], {"nets": 1, "left_out_not_a_length": ["/USB_N", "/USB_P"]})   # only /CLK is compared
        alone = m.f4_lengths(self.probe({"/USB_P": -3.0, "/USB_N": -3.0}), self.GROUPS[:1], pcbx_lengths={"/USB_P": 1.0, "/USB_N": 1.0})
        self.assertEqual(list(states(alone).values()), ["could_not_run", "could_not_run"])
        self.assertIn("2 left out", alone[1]["why"])

    def test_a_count_far_from_the_nets_own_tracks_gives_no_verdict(self):
        # K-019: twice the same fault wraps to a POSITIVE number - /mcu/usb/power/CPLD_TCK of hackrf_one: KiCad counts
        # 1296.4185 mm where its tracks sum to 35.32 mm and it has two vias
        def line(uuid, net, length, y):                            # the facts give every track KiCad's own length of it
            return dict(track(uuid, net, (0, y), (length, y)), length=length)

        facts = board(tracks=[line("t1", "/USB_P", 30.0, 0), line("t1b", "/USB_P", 5.32, 0), line("t2", "/USB_N", 35.3, 1),
                              line("t3", "/CLK", 20.0, 2)],
                      vias=[via("v1", "/USB_P", (5, 0)), via("v2", "/USB_P", (9, 0)), via("v3", "/CLK", (5, 2))])
        plain = m.plain_lengths(facts)
        self.assertEqual(plain["/USB_P"], {"tracks_mm": 35.32, "vias": 2})
        self.assertEqual(plain["/CLK"], {"tracks_mm": 20.0, "vias": 1})
        wrapped = self.probe({"/USB_P": 1296.4185, "/USB_N": 1296.4, "/CLK": 22.0})
        found = m.f4_lengths(wrapped, self.GROUPS, plain=plain)
        self.assertEqual(list(states(found).values()), ["could_not_run", "pass"])
        self.assertIn("/USB_P 1296.4185 mm where its tracks sum to 35.32 mm", found[0]["why"])
        self.assertEqual(states(m.f4_lengths(wrapped, self.GROUPS))["within_tolerance usb"], "pass")   # without the facts it cannot be seen
        sound = self.probe({"/USB_P": 38.4, "/USB_N": 38.45, "/CLK": 22.0})                # vias and pads: millimetres
        self.assertEqual(list(states(m.f4_lengths(sound, self.GROUPS, plain=plain)).values()), ["pass", "pass"])
        self.assertEqual(m.not_a_length(145.0, {"tracks_mm": 35.0, "vias": 2}), "")          # 100 mm + 5 mm a via are allowed
        self.assertNotEqual(m.not_a_length(146.0, {"tracks_mm": 35.0, "vias": 2}), "")
        self.assertNotEqual(m.not_a_length(-0.001, None), "")

    # K-035: A CLOCKED BUS IS JUDGED AGAINST ITS CLOCK. The Quad-SPI bus of buspirate5 as its designer routed it (KiCad
    # 9.0.6, 2026-12-08: a skew rule over the six nets named the select's 16.2915 mm as its target and printed the
    # clock, SD0 and SD3; SD1 and SD2 are the sums of their tracks). 7.06 mm are the 50 ps between each signal and
    # the clock on that board
    BUS = {"id": "qspi", "kind": "group_skew", "tolerance_mm": 7.06, "base": "QSPI_SCLK", "left_out": ["QSPI_SS"],
           "nets": ["QSPI_SD0", "QSPI_SD1", "QSPI_SD2", "QSPI_SD3", "QSPI_SCLK"]}
    ROUTED = {"QSPI_SCLK": 6.1072, "QSPI_SD0": 4.2024, "QSPI_SD1": 11.5339, "QSPI_SD2": 11.4681, "QSPI_SD3": 7.4617,
              "QSPI_SS": 16.2915}
    PAIR_AND_CLOCK = {"/USB_P": 31.25, "/USB_N": 31.3, "/CLK": 22.0}

    def test_a_group_with_a_base_gets_no_skew_rule_and_its_select_is_only_probed(self):
        text = m.length_rules([self.BUS] + self.GROUPS)
        self.assertNotIn("checker_skew_qspi", text)                   # KiCad's skew is against the rule's LONGEST net
        self.assertIn("(rule \"checker_skew_usb\"", text)             # a pair keeps its rule
        self.assertEqual(text.count("(rule "), 3)                     # the pair's skew, the clock's window, the probe
        probe = [rule for rule in text.split("(rule ") if "checker_probe_length" in rule][0]
        for net in list(self.ROUTED) + list(self.PAIR_AND_CLOCK):
            self.assertIn(f"A.NetName == '{net}'", probe)             # the select too: its length is shown
        self.assertEqual(text.count("A.NetName == 'QSPI_SS'"), 1)     # ... and it stands in no other rule
        self.assertEqual(m.left_out_of(self.BUS), ["QSPI_SS"])
        self.assertEqual(m.left_out_of({"id": "usb", "nets": ["/USB_P"]}), [])
        self.assertEqual(m.judged_nets(dict(self.BUS, nets=self.BUS["nets"] + ["QSPI_SS"])), self.BUS["nets"])
        # ... a row that names the net, as `pcbx tune groups` writes it, is read too; anything else is a scene written wrongly
        self.assertEqual(m.left_out_of(dict(self.BUS, left_out=[{"net": "QSPI_SS", "why": "a select"}])), ["QSPI_SS"])
        for wrong in ([{"why": "no net named"}], [7], [""]):
            with self.assertRaises(ValueError):
                m.left_out_of(dict(self.BUS, left_out=wrong))
        # the same six nets WITHOUT a base are one skew rule as before, the select in it
        six = dict(self.BUS, base=None, left_out=[], nets=list(self.ROUTED))
        self.assertIn("(rule \"checker_skew_qspi\"", m.length_rules([six]))
        self.assertEqual(m.length_rules([six]).count("A.NetName == 'QSPI_SS'"), 2)
        # a window of a group with a base is still written; a group that leaves all its nets out has no rule
        self.assertIn("(constraint length (min 4.0mm) (max 12.0mm))", m.length_rules([dict(self.BUS, window_mm={"min": 4.0, "max": 12.0})]))
        self.assertEqual(m.length_rules([dict(self.BUS, left_out=self.BUS["nets"])]).count("(rule "), 1)

    def test_a_clocked_bus_is_judged_net_by_net_against_its_clock(self):
        found = m.f4_lengths(self.probe(self.ROUTED), [self.BUS])
        self.assertEqual(len(found), 1)
        inside = found[0]
        self.assertEqual((inside["name"], inside["state"], inside["why"]), ("within_tolerance qspi", "pass", ""))
        self.assertEqual(inside["value"], 5.4267)                     # SD1 against the clock: the largest |net - base|
        self.assertEqual(inside["allowed"], "each net within 7.06 mm of QSPI_SCLK")
        self.assertEqual(inside["details"], {
            "lengths_mm": {net: self.ROUTED[net] for net in self.BUS["nets"]}, "kicad_violations": 0,
            "left_out_mm": {"QSPI_SS": 16.2915},                      # 10.18 mm from the clock: shown, judged by nothing
            "base": "QSPI_SCLK", "from_base_mm": {"QSPI_SD0": -1.9048, "QSPI_SD1": 5.4267, "QSPI_SD2": 5.3609, "QSPI_SD3": 1.3545},
            "outside": []})
        # THE COMPARISON THAT IS LEFT: the same lengths as a group without a base - the spread of its nets, the select
        # among them or not - are outside, although every line is within 7.06 mm of its clock
        six = m.f4_lengths(self.probe(self.ROUTED), [dict(self.BUS, base=None, left_out=[], nets=list(self.ROUTED))])[0]
        self.assertEqual((six["state"], six["value"], six["allowed"]), ("fail", 12.0891, "skew <= 7.06 mm"))
        five = m.f4_lengths(self.probe(self.ROUTED), [dict(self.BUS, base=None, left_out=[])])[0]
        self.assertEqual((five["state"], five["value"], five["why"]), ("fail", 7.3315, "outside by KiCad's own lengths"))
        self.assertEqual(five["details"], {"lengths_mm": {net: self.ROUTED[net] for net in self.BUS["nets"]}, "kicad_violations": 0})

    def test_a_line_too_far_from_its_clock_fails_and_is_named(self):
        # SD0 one and a half tolerances BELOW its clock, SD1 a hundredth too far ABOVE it; SD3 exactly at the tolerance
        lengths = {"QSPI_SCLK": 20.0, "QSPI_SD0": 9.41, "QSPI_SD1": 27.07, "QSPI_SD2": 14.0, "QSPI_SD3": 27.06, "QSPI_SS": 40.0}
        found = m.f4_lengths(self.probe(lengths), [self.BUS])[0]
        self.assertEqual((found["state"], found["value"]), ("fail", 10.59))
        self.assertEqual(found["why"], "QSPI_SD0 -10.59 mm, QSPI_SD1 +7.07 mm from QSPI_SCLK (20.0 mm) by KiCad's own lengths")
        self.assertEqual(found["details"]["outside"], ["QSPI_SD0", "QSPI_SD1"])              # the farthest first
        self.assertEqual(found["details"]["from_base_mm"], {"QSPI_SD0": -10.59, "QSPI_SD1": 7.07, "QSPI_SD2": -6.0, "QSPI_SD3": 7.06})
        only_above = m.f4_lengths(self.probe(dict(lengths, QSPI_SD0=14.0)), [self.BUS])[0]
        self.assertEqual((only_above["state"], only_above["value"], only_above["details"]["outside"]), ("fail", 7.07, ["QSPI_SD1"]))
        at_the_edge = m.f4_lengths(self.probe(dict(lengths, QSPI_SD0=14.0, QSPI_SD1=12.94)), [self.BUS])[0]
        self.assertEqual((at_the_edge["state"], at_the_edge["value"], at_the_edge["why"]), ("pass", 7.06, ""))
        # more than six nets outside: the six farthest are named
        wide = dict(self.BUS, nets=[f"D{index}" for index in range(8)] + ["CK"], base="CK", left_out=[])
        far = m.f4_lengths(self.probe(dict({f"D{index}": 30.0 + index for index in range(8)}, CK=10.0)), [wide])[0]
        self.assertEqual((far["state"], far["value"], len(far["details"]["outside"])), ("fail", 27.0, 8))
        self.assertEqual(far["why"], "D7 +27 mm, D6 +26 mm, D5 +25 mm, D4 +24 mm, D3 +23 mm, D2 +22 mm ... from CK (10.0 mm) by KiCad's own lengths")

    def test_the_net_a_group_leaves_out_is_shown_and_judged_by_nothing(self):
        # the select not routed and without a length from KiCad: the bus has its verdict all the same
        unprinted = {net: value for net, value in self.ROUTED.items() if net != "QSPI_SS"}
        found = m.f4_lengths(self.probe(unprinted), [self.BUS], open_nets={"QSPI_SS": 2})[0]
        self.assertEqual((found["state"], found["value"], found["details"]["left_out_mm"]), ("pass", 5.4267, {"QSPI_SS": None}))
        # ... a count of it that is no length (K-019) stops nothing either, and is shown as KiCad printed it
        wrapped = m.f4_lengths(self.probe(dict(self.ROUTED, QSPI_SS=-1502.1942)), [self.BUS])[0]
        self.assertEqual((wrapped["state"], wrapped["details"]["left_out_mm"]), ("pass", {"QSPI_SS": -1502.1942}))
        # ... and it is not asked of pcbx: the five nets of the group are, and all five must be there
        both = m.f4_lengths(self.probe(self.ROUTED), [self.BUS], pcbx_lengths=unprinted)
        self.assertEqual(list(states(both).values()), ["pass", "pass"])
        self.assertEqual(both[1]["details"], {"nets": 5, "left_out_not_a_length": []})
        short = {net: value for net, value in unprinted.items() if net != "QSPI_SD3"}
        self.assertEqual(m.f4_lengths(self.probe(self.ROUTED), [self.BUS], pcbx_lengths=short)[1]["details"]["without_a_pcbx_length"],
                         ["QSPI_SD3"])
        # a net named in `nets` AND in `left_out` is left out
        twice = m.f4_lengths(self.probe(self.ROUTED), [dict(self.BUS, nets=self.BUS["nets"] + ["QSPI_SS"])])[0]
        self.assertEqual((twice["state"], twice["value"], sorted(twice["details"]["lengths_mm"])), ("pass", 5.4267, sorted(self.BUS["nets"])))
        # A NET OF THE GROUP still has to be routed and measured - the base as every other
        open_line = m.f4_lengths(self.probe(self.ROUTED), [self.BUS], open_nets={"QSPI_SD2": 1})[0]
        self.assertEqual((open_line["state"], open_line["allowed"], open_line["why"]),
                         ("could_not_run", "each net within 7.06 mm of QSPI_SCLK", "not routed: QSPI_SD2"))
        no_clock = {net: value for net, value in self.ROUTED.items() if net != "QSPI_SCLK"}
        self.assertEqual(m.f4_lengths(self.probe(no_clock), [self.BUS])[0]["why"], "KiCad printed no length for: QSPI_SCLK")
        odd_clock = m.f4_lengths(self.probe(dict(self.ROUTED, QSPI_SCLK=-1512.3785)), [self.BUS])[0]
        self.assertEqual((odd_clock["state"], odd_clock["why"]),
                         ("could_not_run", "KiCad's count is not a length: QSPI_SCLK -1512.3785 mm is below zero"))
        # a group without a base may leave a net out too: out of its rule, out of its spread, shown
        pair = dict(self.GROUPS[0], nets=["/USB_P", "/USB_N", "/USB_ID"], left_out=["/USB_ID"])
        self.assertNotIn("/USB_ID", m.length_rules([pair], probe=False))
        found = m.f4_lengths(self.probe(dict(self.PAIR_AND_CLOCK, **{"/USB_ID": 3.0})), [pair])[0]
        self.assertEqual((found["state"], found["value"]), ("pass", 0.05))
        self.assertEqual(found["details"], {"lengths_mm": {"/USB_P": 31.25, "/USB_N": 31.3}, "kicad_violations": 0, "left_out_mm": {"/USB_ID": 3.0}})

    def test_a_group_that_cannot_be_judged_by_its_base_gives_no_verdict(self):
        lengths = self.probe(dict(self.ROUTED, **self.PAIR_AND_CLOCK))
        for group, why in ((dict(self.BUS, base="QSPI_CLK"), "the base QSPI_CLK is no net of the group"),
                           (dict(self.BUS, left_out=["QSPI_SS", "QSPI_SCLK"]), "the base QSPI_SCLK is among the nets the group leaves out"),
                           (dict(self.BUS, nets=["QSPI_SCLK"]), "the group names no net beside its base QSPI_SCLK"),
                           (dict(self.BUS, kind="length"), "a group of the kind `length` has no base (QSPI_SCLK)"),
                           (dict(self.BUS, left_out=self.BUS["nets"]), "the group names no net to judge")):
            found = m.f4_lengths(lengths, [group] + self.GROUPS)
            self.assertEqual((found[0]["state"], found[0]["value"], found[0]["why"]), ("could_not_run", None, why))
            self.assertEqual(found[0]["allowed"], f"each net within 7.06 mm of {group['base']}")
            self.assertEqual([entry["state"] for entry in found[1:]], ["pass", "pass"])       # the other groups keep their verdicts

    def test_the_lanes_of_a_port_keep_kicads_skew_although_they_name_a_base(self):
        # BUILDER-C, 12-09 00:18: pcbx holds only a CLOCKED BUS against its base (`compared: base`); the lanes of a port
        # (`compared: longest`) share their budget between ANY two of them. Three lanes, each within 0.15 mm of the
        # clock lane - and two of them 0.2 mm apart
        lanes = {"id": "dsi", "kind": "group_skew", "tolerance_mm": 0.15, "base": "/DSI_CK", "compared": "longest",
                 "nets": ["/DSI_D0", "/DSI_D1", "/DSI_CK"]}
        lengths = self.probe({"/DSI_D0": 20.0, "/DSI_CK": 20.1, "/DSI_D1": 20.2})
        self.assertFalse(m.against_base(lanes))
        self.assertIn("(rule \"checker_skew_dsi\"", m.length_rules([lanes]))               # KiCad's skew rule stays
        found = m.f4_lengths(lengths, [lanes])[0]
        self.assertEqual((found["state"], found["value"], found["allowed"]), ("fail", 0.2, "skew <= 0.15 mm"))
        self.assertEqual(found["details"], {"lengths_mm": {"/DSI_D0": 20.0, "/DSI_D1": 20.2, "/DSI_CK": 20.1}, "kicad_violations": 0})
        # the same nets as a clocked bus: each against the clock - inside
        for bus in (dict(lanes, compared="base"), {key: value for key, value in lanes.items() if key != "compared"}):
            self.assertTrue(m.against_base(bus))
            self.assertNotIn("checker_skew_dsi", m.length_rules([bus]))
            found = m.f4_lengths(lengths, [bus])[0]
            self.assertEqual((found["state"], found["value"], found["allowed"]), ("pass", 0.1, "each net within 0.15 mm of /DSI_CK"))
        # what is compared must be one of the two, and `base` needs a base
        unknown = m.f4_lengths(lengths, [dict(lanes, compared="nearest")])[0]
        self.assertEqual((unknown["state"], unknown["why"]), (
            "could_not_run", "`compared` is `base` (each net against the group's base) or `longest` (any two nets), not `nearest`"))
        no_base = m.f4_lengths(lengths, [{key: value for key, value in dict(lanes, compared="base").items() if key != "base"}])[0]
        self.assertEqual((no_base["state"], no_base["why"], no_base["allowed"]),
                         ("could_not_run", "the group is `compared: base` and names no base", "<= 0.15 mm"))
        self.assertFalse(m.against_base(self.GROUPS[0]))                                    # a pair: no base

    def test_a_window_and_kicads_own_word_decide_for_a_group_with_a_base_too(self):
        lengths = self.probe(self.ROUTED)
        wide = m.f4_lengths(lengths, [dict(self.BUS, window_mm={"min": 4.0, "max": 12.0})])[0]
        self.assertEqual((wide["state"], wide["allowed"]), ("pass", "each net within 7.06 mm of QSPI_SCLK; length 4.0 to 12.0 mm"))
        narrow = m.f4_lengths(lengths, [dict(self.BUS, window_mm={"min": 4.0, "max": 11.5})])[0]             # SD1 is 11.5339 mm
        self.assertEqual((narrow["state"], narrow["value"], narrow["why"]), ("fail", 5.4267, "outside its window by KiCad's own lengths"))
        said = self.probe(self.ROUTED, extra=[{"type": "length_out_of_range", "severity": "error", "items": [],
                                               "description": "Track length out of range (rule 'checker_length_qspi' max length 12.0000 mm; actual: 12.5 mm)"}])
        told = m.f4_lengths(said, [dict(self.BUS, window_mm={"min": 4.0, "max": 12.0})])[0]
        self.assertEqual((told["state"], told["details"]["kicad_violations"]), ("fail", 1))
        self.assertIn("checker_length_qspi", told["why"])

    def test_a_pair_is_judged_as_before(self):
        # K-035 changes nothing for a group without a base: the row of a pair and of a window, whole
        good = self.probe(self.PAIR_AND_CLOCK)
        pair, clock = m.f4_lengths(good, self.GROUPS)
        self.assertEqual(pair, {"name": "within_tolerance usb", "value": 0.05, "allowed": "skew <= 0.15 mm", "state": "pass", "why": "",
                                "details": {"lengths_mm": {"/USB_P": 31.25, "/USB_N": 31.3}, "kicad_violations": 0}})
        self.assertEqual(clock, {"name": "within_tolerance clk", "value": [22.0], "allowed": " length 20.0 to 25.0 mm", "state": "pass",
                                 "why": "", "details": {"lengths_mm": {"/CLK": 22.0}, "kicad_violations": 0}})
        open_pair = m.f4_lengths(good, self.GROUPS, open_nets={"/USB_N": 1})[0]
        self.assertEqual((open_pair["state"], open_pair["allowed"], open_pair["why"]), ("could_not_run", "<= 0.15 mm", "not routed: /USB_N"))
        apart = m.f4_lengths(self.probe(dict(self.PAIR_AND_CLOCK, **{"/USB_P": 31.0})), self.GROUPS)[0]
        self.assertEqual((apart["state"], apart["value"], apart["why"]), ("fail", 0.3, "outside by KiCad's own lengths"))
        self.assertEqual(m.length_rules(self.GROUPS), "\n".join([
            "(rule \"checker_skew_usb\"\n  (condition \"A.NetName == '/USB_P' || A.NetName == '/USB_N'\")\n  (constraint skew (max 0.15mm)))",
            "(rule \"checker_length_clk\"\n  (condition \"A.NetName == '/CLK'\")\n  (constraint length (min 20.0mm) (max 25.0mm)))",
            "(rule \"checker_probe_length\"\n  (condition \"A.NetName == '/USB_P' || A.NetName == '/USB_N' || A.NetName == '/CLK'\")\n"
            f"  (constraint length (min {m.PROBE_MIN_MM}mm)))"]))


class SmallMoves(unittest.TestCase):
    def pair(self, to=(2.4, 2.0), locked=False, edge_cuts=0, open_after=2, rot=0.0):
        before = board(footprints=[footprint("C1", (2.0, 2.0), locked=locked, edge_cuts=edge_cuts), footprint("R1", (8, 8))], unconnected=3)
        after = board(footprints=[footprint("C1", to, locked=locked, edge_cuts=edge_cuts, rot=rot), footprint("R1", (8, 8))],
                      unconnected=open_after)
        return before, after

    def test_a_small_move_that_opens_a_path_and_breaks_no_rule(self):
        before, after = self.pair()
        found = m.f5_moves(before, after, drc("clearance"), drc("clearance"), limit_mm=0.5)
        self.assertEqual(list(states(found).values()), ["pass", "pass", "pass", "pass"])
        self.assertAlmostEqual(found[0]["value"], 0.4)

    def test_too_far_a_fixed_part_no_gain_and_a_new_error_each_fail(self):
        before, after = self.pair(to=(2.6, 2.0))
        self.assertEqual(m.f5_moves(before, after, drc(), drc(), 0.5)[0]["state"], "fail")
        before, after = self.pair(rot=90.0)
        self.assertEqual(m.f5_moves(before, after, drc(), drc(), 0.5)[0]["state"], "fail")       # turned
        before, after = self.pair(locked=True)
        self.assertEqual(m.f5_moves(before, after, drc(), drc(), 0.5)[1]["state"], "fail")
        before, after = self.pair(edge_cuts=2)
        self.assertEqual(m.f5_moves(before, after, drc(), drc(), 0.5)[1]["state"], "fail")       # it carries the outline
        before, after = self.pair()
        self.assertEqual(m.f5_moves(before, after, drc(), drc(), 0.5, may_move=["R1"])[1]["state"], "fail")
        before, after = self.pair(open_after=3)
        self.assertEqual(m.f5_moves(before, after, drc(), drc(), 0.5)[2]["state"], "fail")
        before, after = self.pair()
        found = m.f5_moves(before, after, drc("clearance"), drc("clearance", "courtyards_overlap"), 0.5)
        self.assertEqual((found[3]["state"], found[3]["value"]), ("fail", 1))
        self.assertIn("courtyards_overlap 1", found[3]["why"])

    def turned(self, rot=180.0, swap=True, at=(2.0, 2.0), third_pad=False):
        pads = [pad("C1.1", "A", (1.5, 2.0)), pad("C1.2", "B", (2.5, 2.0))] + ([pad("C1.3", "", (2.0, 2.6))] if third_pad else [])
        before = board(footprints=[footprint("C1", (2.0, 2.0))], pads=pads, unconnected=3)
        places = {"C1.1": (2.5, 2.0), "C1.2": (1.5, 2.0)} if swap else {"C1.1": (1.5, 2.0), "C1.2": (2.5, 2.0)}
        shift = (at[0] - 2.0, at[1] - 2.0)
        now = [pad(name, net, (places[name][0] + shift[0], places[name][1] + shift[1])) for name, net in (("C1.1", "A"), ("C1.2", "B"))]
        now += [pad("C1.3", "", (2.0, 1.4))] if third_pad else []
        after = board(footprints=[footprint("C1", at, rot=rot)], pads=now, unconnected=2)
        return before, after

    def test_the_owners_half_turn_of_a_two_pad_part_is_no_move_too_far(self):
        before, after = self.turned()
        found = m.f5_moves(before, after, drc(), drc(), 0.5)
        self.assertEqual((found[0]["state"], found[0]["details"]["half_turns"]), ("pass", 1))
        for wrong in (dict(rot=90.0), dict(swap=False), dict(at=(2.3, 2.0)), dict(third_pad=True)):
            before, after = self.turned(**wrong)                       # a quarter turn; pads not on each other's places;
            self.assertEqual(m.f5_moves(before, after, drc(), drc(), 0.5)[0]["state"], "fail", wrong)   # turned AND moved; three pads

    def test_the_path_is_gained_on_the_net_that_was_asked_for(self):
        ends = [pad("R1.1", "A", (0, 0)), pad("R2.1", "A", (5, 0)), pad("R3.1", "B", (0, 5)), pad("R4.1", "B", (5, 5))]
        before = board(footprints=[footprint("C1", (2.0, 2.0))], pads=ends, unconnected=2)
        joined = [pad("R1.1", "A", (0, 0), tracks=["t"]), pad("R2.1", "A", (5, 0), tracks=["t"]), ends[2], ends[3]]
        after = board(footprints=[footprint("C1", (2.3, 2.0))], pads=joined,
                      tracks=[track("t", "A", (0, 0), (5, 0), pads=["R1.1", "R2.1"])], unconnected=1)
        self.assertEqual(m.f5_moves(before, after, drc(), drc(), 0.5, net="A")[2]["state"], "pass")
        found = m.f5_moves(before, after, drc(), drc(), 0.5, net="B")[2]      # the board gained one, the asked net none
        self.assertEqual((found["state"], found["value"]), ("fail", 0))
        after["board"]["unconnected"] = 0                                        # KiCad's count is not this view's: nothing said
        self.assertEqual(m.f5_moves(before, after, drc(), drc(), 0.5, net="A")[2]["state"], "could_not_run")

    def test_parts_that_were_not_asked_stay_where_they_are(self):
        before, after = self.pair()
        self.assertEqual(m.parts_kept(before, after, ["C1"])["state"], "pass")
        self.assertEqual(m.parts_kept(before, after, ["R1"])["state"], "fail")
        gone = board(footprints=[footprint("R1", (8, 8))])
        self.assertEqual(m.parts_kept(before, gone, ["C1"])["state"], "could_not_run")


class OneDocument(unittest.TestCase):
    def test_one_json_document_whose_exit_code_is_the_process(self):
        good = '{"ok": true, "command": "area blocks", "version": "0.1.0", "exit_code": 0, "result": {}, "warnings": [], "errors": []}\n'
        self.assertEqual([entry["state"] for entry in m.f6_one_document(good, 0)], ["pass", "pass"])
        self.assertEqual(m.f6_one_document(good, 1)[1]["state"], "fail")
        self.assertEqual(m.f6_one_document("reading the board...\n" + good, 0)[0]["state"], "fail")
        self.assertEqual(m.f6_one_document('{"ok": true}', 0)[0]["state"], "fail")
        self.assertEqual(m.f6_one_document(good + good, 0)[0]["state"], "fail")


class Scenes(unittest.TestCase):
    """bench/features/run.py: how the measures of a scene become the scene's state, and when that is as expected."""

    def setUp(self):
        from bench.features import run as scene_run
        self.run = scene_run
        self.good = [m.measure("a", 1, 1, "pass"), m.measure("b", 0, 0, "pass")]
        self.bad = [m.measure("a", 1, 1, "pass"), m.measure("parts_inside_area", "1/2", "all", "fail")]
        self.unsaid = [m.measure("a", 1, 1, "pass"), m.could_not_run("b", 0, "KiCad gave no facts")]

    def test_a_positive_scene_passes_and_a_negative_scene_must_fail(self):
        verdict = self.run.verdict
        self.assertEqual(verdict({"expect": "pass"}, self.good, 0)["as_expected"], True)
        self.assertEqual(verdict({"expect": "pass"}, self.bad, 0)["as_expected"], False)
        self.assertEqual(verdict({"expect": "fail"}, self.bad, 1)["as_expected"], True)
        self.assertEqual(verdict({"expect": "fail"}, self.good, 0)["as_expected"], False)         # the measure did not see it
        about = {"expect": "fail", "expect_failing": ["exits_reached"]}
        found = verdict(about, self.bad, 1)                                                      # it fails on something else
        self.assertEqual((found["state"], found["as_expected"]), ("fail", False))
        self.assertEqual(verdict({"expect": "fail", "expect_failing": ["parts_inside_area"]}, self.bad, 1)["as_expected"], True)

    def test_what_could_not_run_is_never_as_expected_and_a_wrong_exit_code_fails_a_positive_scene(self):
        verdict = self.run.verdict
        for expect in ("pass", "fail"):
            found = verdict({"expect": expect}, self.unsaid, 0)
            self.assertEqual((found["state"], found["as_expected"]), ("could_not_run", False))
        found = verdict({"expect": "pass", "exit_codes": [0]}, self.good, 4)
        self.assertEqual((found["state"], found["as_expected"]), ("fail", False))
        self.assertIn("exit code 4", found["why"])
        self.assertEqual(verdict({"expect": "pass", "exit_codes": [0, 1]}, self.good, 1)["as_expected"], True)
        self.assertEqual(self.run.fill("{out}/x.kicad_pcb", {"out": "D:/run"}), "D:/run/x.kicad_pcb")
        self.assertEqual(self.run.lookup({"result": {"pins": [1, 2]}}, "result.pins"), [1, 2])
        self.assertIsNone(self.run.lookup({"result": {}}, "result.pins"))

    def test_a_scene_that_asks_the_lengths_of_pcbx_gets_them_or_none_at_all(self):
        # K-025: a scene with `lengths_file` ASKS the comparison with KiCad. A document without the lengths gave None -
        # and the measure f4_lengths made no comparison at all: the scene passed on KiCad's own verdicts alone
        import json
        import tempfile
        said = self.run.lengths_said
        with tempfile.TemporaryDirectory() as temporary:
            words = {"stdout": str(Path(temporary) / "stdout.txt")}
            spec = {"kind": "f4_lengths", "groups": [], "lengths_file": "{stdout}"}
            self.assertIsNone(said({"kind": "f4_lengths", "groups": []}, words))                 # not asked
            self.assertEqual(said(spec, words), {})                                             # no document at all
            for text in ("not json", json.dumps({"ok": True, "result": {}}), json.dumps({"result": {"lengths": None}}),
                         json.dumps({"result": {"lengths": [["/A", 1.0]]}})):
                Path(words["stdout"]).write_text(text, encoding="utf-8")
                self.assertEqual(said(spec, words), {}, text)
            Path(words["stdout"]).write_text(json.dumps({"result": {"lengths": {"/A": {"total_mm": 1.5}}}, "lengths": {"/B": 2.0}}),
                                             encoding="utf-8")
            self.assertEqual(said(spec, words), {"/A": {"total_mm": 1.5}})
            self.assertEqual(said(dict(spec, lengths_key="lengths"), words), {"/B": 2.0})

    def test_a_measure_the_runner_does_not_know_and_a_scene_without_a_board_cannot_run(self):
        scene = {"measures": [{"kind": "no_such_measure"}, {"kind": "parts_kept", "may_move": []},
                              {"kind": "one_document"}]}
        found = self.run.measure_scene(scene, {"in": "."}, None, None, stdout="not json", exit_code=0)
        self.assertEqual([entry["state"] for entry in found], ["could_not_run", "could_not_run", "fail"])
        self.assertEqual([entry["kind"] for entry in found], ["no_such_measure", "parts_kept", "one_document"])

    def test_the_scenes_of_a_candidate_are_read_from_its_own_folder_and_such_a_run_writes_no_result(self):
        import contextlib
        import io
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary) / "scenes"
            whole = {"schema": 1, "what": "a scene of a candidate", "expect": "pass", "input": "in/x.kicad_pro",
                     "command": ["check", "{board}"], "measures": [{"kind": "one_document"}]}
            for feature, scene_id, scene in (("F6", "b_document", whole), ("F6", "a_document", dict(whole, expect="fail")),
                                             ("F1", "half_written", {"what": "no command yet"})):
                (folder / feature / scene_id).mkdir(parents=True)
                (folder / feature / scene_id / "scene.json").write_text(json.dumps(scene), encoding="utf-8")
            found = self.run.scenes(folder=folder)
            self.assertEqual([(scene["feature"], scene["id"]) for scene in found],
                             [("F1", "half_written"), ("F6", "a_document"), ("F6", "b_document")])
            self.assertIn("scene.json has no", found[0]["problem"])
            self.assertEqual([scene["id"] for scene in self.run.scenes(["F6"], None, folder)], ["a_document", "b_document"])
            self.assertEqual([scene["id"] for scene in self.run.scenes(None, ["b_document"], folder)], ["b_document"])
            written = []
            kept = (self.run.run_scene, self.run.write_json, self.run.WORK)
            self.run.run_scene = lambda scene, engine, run_dir: {"id": scene["id"], "expect": scene.get("expect"), "state": "pass",
                                                                 "as_expected": scene.get("expect") == "pass", "seconds": 0.0}
            self.run.write_json = lambda path, data: written.append((Path(path), data))
            self.run.WORK = Path(temporary) / "runs"
            try:
                with contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(io.StringIO()):
                    code = self.run.run(["F6"], None, Path(temporary), "t1", write=True, folder=folder)
            finally:
                self.run.run_scene, self.run.write_json, self.run.WORK = kept
            self.assertEqual(code, 1)                                   # the scene that expects a fail saw a pass
            self.assertEqual(len(written), 1)
            target, document = written[0]
            self.assertEqual(target, Path(temporary) / "runs" / "t1" / "features.json")      # never results/features.json
            self.assertNotEqual(target, self.run.RESULT)
            self.assertTrue(document["partial"])
            self.assertEqual(document["scenes_from"], str(folder))
            self.assertEqual(document["features"]["F6"]["not_as_expected"], ["a_document"])
            self.assertFalse(json.loads(said.getvalue())["written"])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.run.run(["F2"], None, Path(temporary), "t2", folder=folder), 2)     # no scene of F2 there


class WhereAnInputComesFrom(unittest.TestCase):
    """C-731 (D-089) - EVERY SCENE INPUT SAYS WHERE IT COMES FROM, AND A COPIED BOARD NAMES ITS LICENCE. A scene whose folder
    holds an `in/` has ONE `source` line in its scene.json:

        {"from": the folder of the tree its files are copied from | null (written for the scene),
         "board": "boards/<name>" - the registry's board a file of the input is, or was made from | null (pcbx's own),
         "whose": whose that board is, as far as the tree says | "pcbx's own",
         "licence": a licence file of that board folder | null (the folder holds none),
         "changed": {a file of in/: what it is} - the scene's own files, and the copied ones that were changed}

    It is held against the FILES: a file of `in/` that `changed` does not name is the file of the same name under
    `from`, byte for byte ('copied as it is' is proven, not said), and a file `changed` names is not. A board folder
    that holds a licence file is named with it. A scene whose board folder holds NO licence file stands in ONE of two
    lists (C-736, after X-906 read the licences at their source):
      READ_AT_THE_SOURCE   its board is a demo project of KiCad's own tree, byte for byte, and the licence FILE is not
                           in the board folder yet. EMPTY SINCE X-906's RECORD (12-10): the files are laid, the five
                           scenes name them (LICENSED_AT_THE_SOURCE) and their `whose` still says KiCad's folder, the
                           tag and the licence that stands there (KICAD_DEMOS);
      NOT_CLEARED          the owner's own boards: no licence is stated and it is his to give - his word is asked,
                           nobody writes one for him. Such a scene cannot travel to another repository as it is (the
                           sync list of X-902 reads this list).
    Both lists may only shrink."""

    # WHAT X-906 READ AT THE SOURCE (the coordinator, 2026-12-09: work/COORDINATOR/x906/FOUND.md - KiCad's own tree, the
    # files and their hashes beside it): {board: (KiCad's folder, the tag our copy is byte for byte, the licence there)}
    KICAD_DEMOS = {
        "boards/royalblue54l_feather": ("demos/royalblue54L_feather", "9.0.6", "CERN-OHL-P v2"),
        "boards/video_4layer": ("demos/video", "9.0.6", "CC BY-SA 4.0"),
        "boards/stickhub": ("demos/stickhub", "9.0.6", "CC BY-NC-SA 4.0 with a commercial-use exemption 1.0.0, NON-COMMERCIAL"),
    }
    READ_AT_THE_SOURCE = {}       # (it may only shrink: X-906's record laid the files, 2026-12-10)
    LICENSED_AT_THE_SOURCE = {
        # KiCad's demo projects (copied 2026-12-01 from the owner's local folder of test boards, boards/SOURCES.md): the
        # licence was read at its source and its FILE lies in the board folder since X-906's record, with a SOURCE.json
        # that holds the file's sha256 as it stands at the tag: {scene: (its board, the licence file there)}
        "F2/no_plane_over_a_zone_of_the_board": ("boards/royalblue54l_feather", "LICENSE"),
        "F2/plane_under_every_via": ("boards/royalblue54l_feather", "LICENSE"),
        "F3/supply_pins_reach_their_planes": ("boards/video_4layer", "LICENSE.CC-BY-SA-4.0"),
        "F4/pairs_as_designed_stand_inside": ("boards/stickhub", "LICENSE.md"),
        "F4/the_route_tunes_a_superspeed_pair": ("boards/stickhub", "LICENSE.md"),   # (its project file alone; the board is the scene's own)
    }
    NOT_CLEARED = {
        # the owner's own boards - his design, and a synthetic fixture of his earlier project: no licence is stated,
        # and it is his to give (his word is asked; nobody writes a licence for them)
        "F2/region_follows_a_moved_via": "boards/h743_fc",
        "F2/regions_share_a_layer": "boards/h743_fc",
        "F6/all_document": "boards/synth_led_2layer",
        "F6/area_blocks_document": "boards/synth_led_2layer",
        "F6/check_document": "boards/synth_led_2layer",
        "F6/missing_file_document": "boards/synth_led_2layer",
        "F6/params_document": "boards/synth_led_2layer",
        "F6/place_document": "boards/synth_led_2layer",
        "F6/route_document": "boards/synth_led_2layer",
        "F6/rules_document": "boards/synth_led_2layer",
        "F6/usage_document": "boards/synth_led_2layer",
        "F6/version_is_no_document": "boards/synth_led_2layer",
    }
    KEYS = ["board", "changed", "from", "licence", "whose"]
    LICENCE_FILE = re.compile(r"^(LICEN[CS]E|COPYING)", re.IGNORECASE)

    @classmethod
    def problems(cls, source, in_folder: Path, root: Path) -> list:
        """What is wrong with the `source` line of a scene whose input stands in `in_folder`: [words] - [] where it is
        true of the files under `root`. A last entry ('NOT CLEARED', board) says that the board folder holds no licence
        file: no fault of the line, the caller holds it against NOT_CLEARED."""
        import hashlib

        def digest(path: Path) -> str:
            return hashlib.sha256(path.read_bytes()).hexdigest()

        if not isinstance(source, dict):
            return ["scene.json has no `source` line"]
        if sorted(source) != cls.KEYS:
            return [f"`source` has the keys {sorted(source)}, not {cls.KEYS}"]
        found = []
        changed = source["changed"] if isinstance(source["changed"], dict) else {}
        if changed != source["changed"]:
            found.append("`changed` is no {file: what it is}")
        origin = root / source["from"] if source["from"] else None
        if origin is not None and not origin.is_dir():
            found.append(f"`from`: {source['from']} is no folder of the tree")
            origin = None
        held = sorted(path.relative_to(in_folder).as_posix() for path in in_folder.rglob("*") if path.is_file())
        for name in held:
            copy = origin is not None and (origin / name).is_file() and digest(origin / name) == digest(in_folder / name)
            if name in changed and copy:
                found.append(f"{name} is said to be changed and is the file of {source['from']}, byte for byte")
            elif name in changed and not str(changed[name] or "").strip():
                found.append(f"{name}: `changed` does not say what it is")
            elif name not in changed and not copy:
                found.append(f"{name} is not the file of {source['from']} - it is copied as it is, or `changed` names it")
        found += [f"`changed` names {name}, which is no file of the input" for name in changed if name not in held]
        board = source["board"]
        of_board = re.match(r"^(?:bench/)?boards/([A-Za-z0-9_]+)", str(source["from"] or ""))
        if of_board and board != f"boards/{of_board.group(1)}":
            found.append(f"`from`: {source['from']} is of boards/{of_board.group(1)} - `board` names that folder")
        if board is None:
            if (source["whose"], source["licence"]) != ("pcbx's own", None):
                found.append("an input of no board is `whose`: \"pcbx's own\", `licence`: null")
            return found
        if not re.match(r"^boards/[A-Za-z0-9_]+$", str(board)) or not (root / board).is_dir():
            return found + [f"`board`: {board} is no board folder of the tree"]
        if not str(source["whose"] or "").strip() or source["whose"] == "pcbx's own":
            found.append(f"`whose` does not say whose {board} is")
        licences = sorted(path.name for path in (root / board).iterdir() if path.is_file() and cls.LICENCE_FILE.match(path.name))
        if licences and source["licence"] not in [f"{board}/{name}" for name in licences]:
            found.append(f"{board} holds {', '.join(licences)}: `licence` names none of them")
        if not licences and source["licence"] is not None:
            found.append(f"{board} holds no licence file: `licence` is null until it does")
        return found + ([("NOT CLEARED", board)] if not licences else [])

    def test_every_scene_input_says_where_it_comes_from_and_a_copied_board_names_its_licence(self):
        import json
        import tempfile
        from bench.features import run as scene_run
        with_input, not_cleared, borrowed = set(), {}, {}
        for scene in scene_run.scenes():
            key = f"{scene['feature']}/{scene['id']}"
            in_folder = Path(scene["folder"]) / "in"
            held = [path for path in in_folder.rglob("*") if path.is_file()] if in_folder.is_dir() else []
            if not any(path.suffix in (".kicad_pcb", ".kicad_sch") for path in held):
                borrowed[key] = (Path(scene["folder"]) / scene["input"]).resolve()
                self.assertNotIn("source", scene, f"{key} holds no input of its own: the scene that holds it says its source")
                continue
            with_input.add(key)
            found = self.problems(scene.get("source"), in_folder, ROOT)
            if found and isinstance(found[-1], tuple):            # ('NOT CLEARED', the board): no fault of the line
                not_cleared[key] = found.pop()[1]
            self.assertEqual(found, [], key)
        self.assertGreaterEqual(len(with_input), 31)              # (the scenes of 2026-12-09: 31 with an input of their own, 6 without)
        for key, named in borrowed.items():                       # a scene without an input names the input of one that has it
            self.assertTrue(named.is_file(), f"{key}: {named}")
            self.assertEqual(named.parent.name, "in", key)
            self.assertIn(f"{named.parents[2].name}/{named.parents[1].name}", with_input, key)
        # WITHOUT A LICENCE FILE IN THE BOARD FOLDER - exactly these, by name, in their two lists: a board that got its
        # licence file has to leave its list (and its scenes name the file), a new scene on a board without one has to
        # be put on a list knowingly
        self.maxDiff = None
        self.assertEqual(not_cleared, {**self.READ_AT_THE_SOURCE, **self.NOT_CLEARED})
        self.assertEqual(self.READ_AT_THE_SOURCE, {})                 # X-906 laid the files: empty, and it stays so
        self.assertFalse(set(self.LICENSED_AT_THE_SOURCE) & set(self.NOT_CLEARED))
        self.assertEqual(sorted({board for board, _ in self.LICENSED_AT_THE_SOURCE.values()}), sorted(self.KICAD_DEMOS))
        self.assertFalse(set(self.NOT_CLEARED.values()) & set(self.KICAD_DEMOS))
        # ... and a scene on one of KiCad's demos NAMES the licence file that was laid - the very text of the source: its
        # sha256 is the one the board folder's SOURCE.json holds for the tag - and SAYS what was read there: KiCad's
        # folder, the tag, the licence
        import hashlib
        by_key = {f"{scene['feature']}/{scene['id']}": scene for scene in scene_run.scenes()}
        for key, (board, name) in self.LICENSED_AT_THE_SOURCE.items():
            source = by_key[key]["source"]
            self.assertEqual(source["licence"], f"{board}/{name}", key)
            said = json.loads((ROOT / board / "SOURCE.json").read_text(encoding="utf-8"))
            folder, tag, licence = self.KICAD_DEMOS[board]
            self.assertEqual((said["licence"]["file"], said["origin"]["tag"]), (name, tag), key)
            self.assertEqual(hashlib.sha256((ROOT / board / name).read_bytes()).hexdigest(), said["licence"]["sha256"], key)
            for words in (f"`{folder}`", f"at tag {tag}", f"at its source {licence}", "X-906"):
                self.assertIn(words, source["whose"], key)

        # ... and the measure can fail: a made-up input, held against a made-up tree
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, text in (("boards/free/x.kicad_pcb", "(kicad_pcb free)"), ("boards/free/x.kicad_pro", "{}"),
                               ("boards/free/LICENSE.md", "MIT"), ("boards/bare/y.kicad_pcb", "(kicad_pcb bare)"),
                               ("scene/in/x.kicad_pcb", "(kicad_pcb free)"), ("scene/in/x.kicad_pro", "{\"changed\": 1}"),
                               ("scene/in/x.pcbx_areas.json", "{}")):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text, encoding="utf-8")
            good = {"from": "boards/free", "board": "boards/free", "whose": "somebody", "licence": "boards/free/LICENSE.md",
                    "changed": {"x.kicad_pro": "one key more", "x.pcbx_areas.json": "the scene's own"}}
            said = lambda **other: self.problems({**good, **other}, root / "scene" / "in", root)        # noqa: E731
            self.assertEqual(said(), [])
            self.assertEqual(self.problems(None, root / "scene" / "in", root), ["scene.json has no `source` line"])
            self.assertIn("has the keys", said(how="copied as it is")[0])
            self.assertEqual(said(changed={"x.pcbx_areas.json": "the scene's own"}),
                             ["x.kicad_pro is not the file of boards/free - it is copied as it is, or `changed` names it"])
            self.assertEqual(said(changed={**good["changed"], "x.kicad_pcb": "changed, it says"}),
                             ["x.kicad_pcb is said to be changed and is the file of boards/free, byte for byte"])
            self.assertEqual(said(changed={**good["changed"], "z.kicad_sch": "not there"}), ["`changed` names z.kicad_sch, which is no file of the input"])
            self.assertEqual(said(changed={"x.kicad_pro": "", "x.pcbx_areas.json": "the scene's own"}), ["x.kicad_pro: `changed` does not say what it is"])
            self.assertEqual(said(licence=None), ["boards/free holds LICENSE.md: `licence` names none of them"])
            self.assertEqual(said(licence="boards/free/NOTICE"), ["boards/free holds LICENSE.md: `licence` names none of them"])
            self.assertEqual(said(whose="pcbx's own"), ["`whose` does not say whose boards/free is"])
            self.assertEqual(said(board="boards/nowhere")[-1], "`board`: boards/nowhere is no board folder of the tree")
            self.assertEqual(said(board=None, whose="pcbx's own", licence=None),
                             ["`from`: boards/free is of boards/free - `board` names that folder"])
            self.assertIn("`from`: boards/nowhere is no folder of the tree", said(**{"from": "boards/nowhere"}))
            # a board folder without a licence file: the line is true with `licence`: null - and it is NOT CLEARED
            bare = {"from": None, "board": "boards/bare", "whose": "somebody", "licence": None,
                    "changed": {"x.kicad_pcb": "made from it", "x.kicad_pro": "written", "x.pcbx_areas.json": "written"}}
            self.assertEqual(self.problems(bare, root / "scene" / "in", root), [("NOT CLEARED", "boards/bare")])
            self.assertEqual(self.problems({**bare, "licence": "boards/bare/LICENSE"}, root / "scene" / "in", root)[0],
                             "boards/bare holds no licence file: `licence` is null until it does")
            # pcbx's own: no board, nothing to clear
            own = {"from": None, "board": None, "whose": "pcbx's own", "licence": None, "changed": bare["changed"]}
            self.assertEqual(self.problems(own, root / "scene" / "in", root), [])
            self.assertEqual(self.problems({**own, "whose": "somebody"}, root / "scene" / "in", root),
                             ["an input of no board is `whose`: \"pcbx's own\", `licence`: null"])


class TheRulesAFillIsMadeUnder(unittest.TestCase):
    """bench/features/facts.py: KiCad fills under the rules of the project that lies BESIDE THE BOARD IT LOADS
    (BUILDER-B's finding, 2026-12-07). The facts say whether one lay there; `context_from` lays one beside a copy."""

    def test_the_project_is_laid_beside_the_board_kicad_loads_and_the_facts_say_which_rules_filled(self):
        import json
        import tempfile
        from bench.features import facts
        loaded = []

        def kicad_python(script, arguments, timeout=None):
            board_file, target = Path(arguments[0]), Path(arguments[1])
            loaded.append((board_file, sorted(path.name for path in board_file.parent.iterdir()), arguments[2]))
            target.write_text(json.dumps({"board": {"unconnected": 0}, "problems": []}), encoding="utf-8")

        kept = facts.kicad.run_python
        facts.kicad.run_python = kicad_python
        try:
            with tempfile.TemporaryDirectory() as temporary:
                project = Path(temporary) / "project"
                project.mkdir()
                for name in ("amp.kicad_pro", "amp.kicad_dru", "amp.kicad_sch", "other.kicad_pro"):
                    (project / name).write_text(name, encoding="utf-8")
                bare = Path(temporary) / "laid"
                bare.mkdir()
                result = bare / "result.kicad_pcb"
                result.write_text("(kicad_pcb)", encoding="utf-8")
                alone = facts.board_facts(result)
                self.assertEqual(loaded[-1][0], result)                                   # loaded where it lies
                self.assertEqual((alone["board"]["rules_found"], alone["board"]["filled_under"]),
                                 (False, "KiCad's defaults (no project file beside the board)"))
                beside = facts.board_facts(result, context_from=project, context_stem="amp")
                board_file, neighbours, mode = loaded[-1]
                self.assertNotEqual(board_file.parent, bare)                              # a copy, in a scratch folder
                self.assertEqual(board_file.name, "result.kicad_pcb")
                self.assertEqual(neighbours, ["result.kicad_dru", "result.kicad_pcb", "result.kicad_pro", "result.kicad_sch"])
                self.assertEqual(mode, "fill")
                self.assertEqual((beside["board"]["rules_found"], beside["board"]["filled_under"]), (True, "the project's rules"))
                self.assertEqual(beside["board"]["file"], str(result))                    # the facts are of the board asked for
                self.assertFalse(board_file.exists())                                     # the scratch copy is taken away
                unfilled = facts.board_facts(result, fill=False)
                self.assertEqual((loaded[-1][2], unfilled["board"]["filled_under"]), ("as-saved", None))
                own = project / "amp.kicad_pcb"
                own.write_text("(kicad_pcb)", encoding="utf-8")
                self.assertTrue(facts.board_facts(own)["board"]["rules_found"])           # its own project lies beside it
        finally:
            facts.kicad.run_python = kept

    def test_the_check_fills_under_the_project_too_the_board_kicad_fills_has_the_boards_own_name(self):
        """drc_report: until 2026-12-07 the copy that was filled was named <stem>.unfilled.kicad_pcb - no project of that
        name lay beside it, and KiCad filled under its defaults."""
        import tempfile
        from bench.features import facts
        filled, checked = [], []

        def refill(board_file, out, timeout=None):
            board_file, out = Path(board_file), Path(out)
            filled.append((board_file, {path.name: path.read_text(encoding="utf-8") for path in board_file.parent.iterdir()}))
            out.write_text("(kicad_pcb filled)", encoding="utf-8")
            return {"zones": 1}

        def check(board_file, parity=False, timeout=None, **more):
            checked.append((Path(board_file), sorted(path.name for path in Path(board_file).parent.iterdir())))
            return {"violations": [], "unconnected_items": []}

        kept = facts.kicad.refill_zones, facts.kicad.drc, facts.kicad.drc_summary
        facts.kicad.refill_zones, facts.kicad.drc, facts.kicad.drc_summary = refill, check, lambda report: {"errors": 0}
        try:
            with tempfile.TemporaryDirectory() as temporary:
                project = Path(temporary) / "project"
                project.mkdir()
                for name in ("amp.kicad_pro", "amp.kicad_dru", "amp.kicad_sch"):
                    (project / name).write_text(name, encoding="utf-8")
                bare = Path(temporary) / "laid"
                bare.mkdir()
                result = bare / "result.kicad_pcb"
                result.write_text("(kicad_pcb)", encoding="utf-8")
                keep = Path(temporary) / "kept"
                said = facts.drc_report(result, context_from=project, context_stem="amp", extra_rules="(rule mine)", keep=keep)
                board_file, beside = filled[-1]
                self.assertEqual(board_file.name, "result.kicad_pcb")                     # the board's own name: KiCad pairs by it
                self.assertEqual(sorted(beside), ["result.kicad_dru", "result.kicad_pcb", "result.kicad_pro"])
                self.assertEqual(beside["result.kicad_pro"], "amp.kicad_pro")             # the project named `amp`, under the board's name
                self.assertIn("(rule mine)", beside["result.kicad_dru"])                  # the fill sees the CHECKER's rules as the check does
                self.assertNotEqual(board_file, checked[-1][0])                           # filled into another file: the one that is judged
                self.assertEqual(checked[-1][0], keep / "result.kicad_pcb")
                self.assertIn("result.kicad_pro", checked[-1][1])
                self.assertEqual((said["rules_found"], said["filled_under"]), (True, "the project's rules"))
                alone = facts.drc_report(result, context_from=bare, keep=Path(temporary) / "alone")
                self.assertEqual(sorted(filled[-1][1]), ["result.kicad_pcb"])
                self.assertEqual((alone["rules_found"], alone["filled_under"]),
                                 (False, "KiCad's defaults (no project file beside the board)"))
                count = len(filled)
                as_saved = facts.drc_report(result, context_from=project, context_stem="amp", fill=False, keep=Path(temporary) / "saved")
                self.assertEqual((len(filled), as_saved["filled_under"], as_saved["rules_found"]), (count, None, True))
                self.assertEqual((Path(temporary) / "saved" / "result.kicad_pcb").read_text(encoding="utf-8"), "(kicad_pcb)")
        finally:
            facts.kicad.refill_zones, facts.kicad.drc, facts.kicad.drc_summary = kept


class TheContextBesideABoard(unittest.TestCase):
    """bench/features/facts.py copy_context (K-030, CHECKER-2's finding of 2026-12-08): the engine's output folder INSIDE
    a context is left out by the path relative to the context - a context that itself stands under a pcbx_out folder
    (a proof's round, a hook's board) is copied like every other."""

    @staticmethod
    def _project(folder: Path, stem: str = "amp") -> None:
        folder.mkdir(parents=True)
        for name in (f"{stem}.kicad_pro", f"{stem}.kicad_dru", f"{stem}.kicad_sch", "fp-lib-table", "notes.txt"):
            (folder / name).write_text(name, encoding="utf-8")

    def test_a_context_that_stands_under_a_pcbx_out_folder_is_copied(self):
        import tempfile
        from bench.features import facts
        with tempfile.TemporaryDirectory() as temporary:
            round_one = Path(temporary) / "project" / "pcbx_out" / "prove" / "round_1"
            self._project(round_one)
            target = Path(temporary) / "beside"
            copied = facts.copy_context(round_one, target, "amp", new_stem="result")
            names = sorted(path.relative_to(target).as_posix() for path in copied)
            self.assertEqual(names, ["fp-lib-table", "result.kicad_dru", "result.kicad_pro", "result.kicad_sch"])
            self.assertEqual((target / "result.kicad_pro").read_text(encoding="utf-8"), "amp.kicad_pro")

    def test_the_output_folder_inside_a_context_is_left_out(self):
        import tempfile
        from bench.features import facts
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            self._project(project)
            self._project(project / "pcbx_out")                          # the engine's own copy of the project: no context
            self._project(project / "pcbx_out" / "work")
            (project / "library").mkdir()
            (project / "library" / "part.kicad_mod").write_text("part", encoding="utf-8")
            target = Path(temporary) / "beside"
            copied = facts.copy_context(project, target, "amp")
            names = sorted(path.relative_to(target).as_posix() for path in copied)
            self.assertEqual(names, ["amp.kicad_dru", "amp.kicad_pro", "amp.kicad_sch", "fp-lib-table", "library/part.kicad_mod"])
            self.assertFalse((target / "pcbx_out").exists())

    def test_a_board_under_pcbx_out_is_judged_under_its_project_and_says_so(self):
        import tempfile
        from bench.features import facts
        seen = {}

        def refill(plain, judged, timeout=None):
            seen["beside_the_board_kicad_fills"] = sorted(path.name for path in Path(plain).parent.iterdir())
            Path(judged).write_text(Path(plain).read_text(encoding="utf-8"), encoding="utf-8")
            return {"zones": 0}

        def drc(judged, parity=False, timeout=None):
            seen["beside_the_board_kicad_judges"] = sorted(path.name for path in Path(judged).parent.iterdir() if path.is_file())
            return {"violations": [], "unconnected_items": []}

        kept = facts.kicad.refill_zones, facts.kicad.drc, facts.kicad.drc_summary
        facts.kicad.refill_zones, facts.kicad.drc, facts.kicad.drc_summary = refill, drc, lambda report: {}
        try:
            with tempfile.TemporaryDirectory() as temporary:
                round_one = Path(temporary) / "project" / "pcbx_out" / "prove" / "round_1"
                self._project(round_one)
                board = round_one / "amp.kicad_pcb"
                board.write_text("(kicad_pcb)", encoding="utf-8")
                report = facts.drc_report(board, keep=Path(temporary) / "kept")
                self.assertTrue(report["rules_found"])
                self.assertEqual(report["filled_under"], "the project's rules")
                self.assertEqual(seen["beside_the_board_kicad_fills"], ["amp.kicad_dru", "amp.kicad_pcb", "amp.kicad_pro"])
                self.assertIn("amp.kicad_pro", seen["beside_the_board_kicad_judges"])
                self.assertIn("amp.kicad_dru", seen["beside_the_board_kicad_judges"])
        finally:
            facts.kicad.refill_zones, facts.kicad.drc, facts.kicad.drc_summary = kept


class NewErrors(unittest.TestCase):
    def test_an_error_the_input_had_is_not_new_and_one_more_of_a_kind_is(self):
        self.assertEqual(m.new_errors(drc("clearance", "clearance"), drc("clearance", "clearance"))["state"], "pass")
        more = m.new_errors(drc("clearance"), drc("clearance", "clearance", "hole_clearance"))
        self.assertEqual((more["state"], more["value"], more["details"]["new"]), ("fail", 2, {"clearance": 1, "hole_clearance": 1}))
        self.assertEqual(m.new_errors(None, drc("clearance"))["state"], "fail")                 # no input judged: every error is new
        self.assertEqual(m.new_errors(drc(), None)["state"], "could_not_run")
        self.assertEqual(m.summary([]), "could_not_run")

    def test_an_exit_of_the_area_dangles_by_design_and_is_set_apart(self):
        # D-039 / K-017: the area is the square 0..10; U1 is its part. Net A leaves it (X1 stands outside), net B does not.
        def dangling(uuid, at):
            return {"type": "track_dangling", "severity": "error", "description": "", "pos": {"x": at[0], "y": at[1]},
                    "items": [{"uuid": uuid, "description": "", "pos": {"x": at[0], "y": at[1]}}]}
        area = {"polygon": [[0, 0], [10, 0], [10, 10], [0, 10]], "layers": ["F.Cu"], "sides": ["F"]}
        facts = board(pads=[pad("U1.1", "A", (2, 5), tracks=["t_exit", "t_in"]), pad("X1.1", "A", (30, 5), tracks=["t_far"]),
                            pad("U1.2", "B", (2, 2), tracks=["t_b"]), pad("U1.3", "B", (5, 2))],
                      tracks=[track("t_exit", "A", (2, 5), (10, 5), pads=["U1.1"]),       # from the area's pad to its edge: THE EXIT
                              track("t_in", "A", (2, 5), (5, 8), pads=["U1.1"]),          # its free end stands inside the area
                              track("t_b", "B", (2, 2), (2, 0), pads=["U1.2"]),           # on the edge, but B never leaves the area
                              track("t_far", "A", (30, 5), (10, 7), pads=["X1.1"])],      # on the edge, but it hangs on ANOTHER part
                      unconnected=2)
        after = drc(descriptions=[dangling("t_exit", (10, 5)), dangling("t_in", (5, 8)), dangling("t_b", (2, 0)), dangling("t_far", (10, 7))])
        exits = m.exits_dangling(after, facts, area, ["U1"])
        self.assertEqual([(exit_["net"], exit_["at"], exit_["track"]) for exit_ in exits], [("A", [10, 5], "t_exit")])
        apart = m.new_errors(drc(), after, exits=exits)
        self.assertEqual((apart["state"], apart["value"], apart["details"]["new"], apart["details"]["exits_dangling"]),
                         ("fail", 3, {"track_dangling": 3}, 1))
        self.assertIn("set apart", apart["why"])
        self.assertEqual(m.new_errors(drc(), after)["value"], 4)                                # no proof of an area: every one counts
        only = m.new_errors(drc(), drc(descriptions=[dangling("t_exit", (10, 5))]), exits=exits)
        self.assertEqual((only["state"], only["value"], only["details"]["exits_dangling"]), ("pass", 0, 1))
        self.assertIn("open by design", only["why"])
        # ... an end 0.5 mm short of the edge is no exit; and where the pieces are not KiCad's, nothing is set apart
        short = board(pads=facts["pads"], tracks=[track("t_exit", "A", (2, 5), (9.5, 5), pads=["U1.1"])] + facts["tracks"][1:], unconnected=2)
        self.assertEqual(m.exits_dangling(drc(descriptions=[dangling("t_exit", (9.5, 5))]), short, area, ["U1"]), [])
        self.assertEqual(m.exits_dangling(after, dict(facts, board=dict(facts["board"], unconnected=7)), area, ["U1"]), [])

    def test_k_027_a_count_kicad_does_not_repeat_is_not_new_where_the_input_has_it_already(self):
        # buspirate5: six checks of ONE saved board count `invalid_outline` 8, 8, 9, 8, 8, 9 (its outline is malformed)
        eight, nine = drc(*["invalid_outline"] * 8), drc(*["invalid_outline"] * 9, "clearance")
        apart = m.new_errors(eight, nine)
        self.assertEqual((apart["state"], apart["value"], apart["details"]["new"]), ("fail", 1, {"clearance": 1}))
        self.assertEqual(apart["details"]["not_compared"], {"invalid_outline": [8, 9]})
        self.assertIn("invalid_outline 8 -> 9", apart["why"])
        alone = m.new_errors(eight, drc(*["invalid_outline"] * 9))
        self.assertEqual((alone["state"], alone["value"]), ("pass", 0))
        self.assertIn("not compared", alone["why"])
        self.assertEqual(m.new_errors(eight, eight)["details"]["not_compared"], {})          # the same count: nothing to say
        self.assertEqual(m.new_errors(nine, eight)["details"]["not_compared"], {"invalid_outline": [9, 8]})
        # FROM NONE TO SOME IT COUNTS: a sound outline counts 0 in every check
        broken = m.new_errors(drc("clearance"), drc("clearance", "invalid_outline"))
        self.assertEqual((broken["state"], broken["details"]["new"], broken["details"]["not_compared"]),
                         ("fail", {"invalid_outline": 1}, {}))
        # no input judged: every error of the result is new
        self.assertEqual(m.new_errors(None, nine)["value"], 10)
        # a scene that ignores the type by name is told nothing of it
        self.assertEqual(m.new_errors(eight, nine, ignore=["invalid_outline"])["details"]["not_compared"], {})
        # the one list (pcbx.checker.drc.NOT_REPEATED_TYPES; pcbx/checker/tests/test_drc.py holds the two equal)
        self.assertEqual(m.NOT_REPEATED_TYPES, ("invalid_outline",))

    def test_a_kind_at_kicads_limit_is_cut_off_and_no_count(self):
        # K-018: KiCad stops reporting a kind at 199 findings - clearance and unconnected items at 499 (N-018)
        from bench.features import facts as kicad_facts
        report = {"violations": [{"type": "courtyards_overlap", "severity": "error"}] * 199
                  + [{"type": "clearance", "severity": "error"}] * 300 + [{"type": "silk_overlap", "severity": "warning"}] * 198,
                  "unconnected_items": [{}] * 499}
        self.assertEqual(kicad_facts.capped_kinds(report), ["courtyards_overlap", "unconnected_items"])
        self.assertEqual(kicad_facts.capped_kinds({"violations": [{"type": "clearance", "severity": "error"}] * 499, "unconnected_items": [{}] * 498}),
                         ["clearance"])
        # 499 clearance errors before and 499 after: nothing can be said of a new one - never a pass
        full = dict(drc(*["clearance"] * 499), capped=["clearance"])
        blind = m.new_errors(full, full)
        self.assertEqual((blind["state"], blind["value"], blind["details"]["capped"]), ("could_not_run", None, ["clearance"]))
        self.assertIn("cut off", blind["why"])
        # ... a new error of another kind is still seen, and the cut-off kind is named beside it
        more = m.new_errors(full, dict(drc(*["clearance"] * 499, "hole_clearance"), capped=["clearance"]))
        self.assertEqual((more["state"], more["value"]), ("fail", 1))
        self.assertIn("at KiCad's limit", more["why"])
        # ... a kind at its limit that is no error here (warnings; the list of open connections) blinds nothing
        self.assertEqual(m.new_errors(dict(drc("clearance"), capped=["silk_overlap", "unconnected_items"]),
                                      dict(drc("clearance"), capped=["silk_overlap", "unconnected_items"]))["state"], "pass")


if __name__ == "__main__":
    unittest.main()
