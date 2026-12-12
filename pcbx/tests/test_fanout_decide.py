"""
B-301 (F3-1) - where an inward fan-out fits: the decision per package, calculated from the footprint's own pads
(pcbx.fanout.decide; knowledge/research/fanout.md section 3).

  * the package is read from the pads alone: two rows, four sides, an array; the exposed pad is no pin; paste-only
    pads are no pads; pads of unequal length still make a side; a footprint drawn turned by 90 degrees gives the
    same numbers;
  * the numbers are the formulas of the module text: rows, row depth, setback, band, what the free room under the
    body has to be, the tracks that still pass between two vias;
  * QFP: an LQFP-100 takes two staggered rows on each side, all hundred vias fit, one track passes between two vias
    of a row; SOIC and TSSOP: one row; a TSSOP with a thermal pad that leaves too little room: `exposed_pad`, with
    via-in-pad allowed `inward_via_in_pad`; a QFN with a thermal pad: `exposed_pad`; BGA: a dog-bone via at 0.8 mm
    pitch, at 0.5 mm only the board's smallest via or a via in the land;
  * the pattern is LAID, not only counted: every site keeps its distance from every other pad and site; where two
    sides meet in a corner and a pin finds no site, the pin is named with its reason;
  * the table of a board has a row for every IC with its verdict and its reason; with v1's classification no
    connector gets a row; `pcbx fanout table` prints one document; every number is declared with its reason.

`Packages`, `Pattern`, `Inputs` need no board; `OnABoard` reads the owner's H743 (no KiCad); `Command` needs KiCad
(the netlist export of the classification). `StoredTable` holds knowledge/research/fanout_table.json - the table as
data for every IC footprint of the benchmark, made by `pcbx fanout table` on each board - to the code: three boards
with PCBX_QUICK=1, six without. To make the file anew: python -m pcbx.fanout.benchmark --out <the file>.
"""
import argparse
import io
import json
import math
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

from pcbx import fanout, params
from pcbx.fanout import benchmark, cli, values
from pcbx.project import Project

ROOT = Path(__file__).resolve().parents[2]
QUICK = os.environ.get("PCBX_QUICK") == "1"
VIA = {"diameter_mm": 0.45, "drill_mm": 0.2, "clearance_mm": 0.1, "smallest": False}


def registry():
    return json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))


def pad(n, x, y, w, h, angle=0.0, kind="smd", layers=("F.Cu",), net=""):
    return {"n": str(n), "kind": kind, "x": x, "y": y, "angle": angle, "w": w, "h": h, "layers": list(layers), "net": net}


def two_rows(per_side, pitch, centre, length, width):
    """A SOIC-like footprint in KiCad's order: `per_side` pads down the left, then up the right."""
    first = -(per_side - 1) * pitch / 2.0
    left = [pad(i + 1, -centre, first + i * pitch, length, width) for i in range(per_side)]
    right = [pad(per_side + i + 1, centre, -first - i * pitch, length, width) for i in range(per_side)]
    return left + right


def four_sides(per_side, pitch, centre, length, width):
    """A QFP-like footprint in KiCad's order: down the left, along the bottom, up the right, back along the top."""
    first = -(per_side - 1) * pitch / 2.0
    pads = [pad(i + 1, -centre, first + i * pitch, length, width) for i in range(per_side)]
    pads += [pad(per_side + i + 1, first + i * pitch, centre, width, length) for i in range(per_side)]
    pads += [pad(2 * per_side + i + 1, centre, -first - i * pitch, length, width) for i in range(per_side)]
    pads += [pad(3 * per_side + i + 1, -first - i * pitch, -centre, width, length) for i in range(per_side)]
    return pads


def balls(columns, rows, pitch, land):
    return [pad(f"{chr(65 + row)}{column + 1}", (column - (columns - 1) / 2.0) * pitch, (row - (rows - 1) / 2.0) * pitch, land, land)
            for row in range(rows) for column in range(columns)]


def turned(pads):
    """The same footprint drawn turned by 90 degrees."""
    return [{**item, "x": -item["y"], "y": item["x"], "angle": (item["angle"] + 90.0) % 360.0} for item in pads]


def box_gap(x, y, item):
    """Distance from a point to the copper box of a pad - written again here, not taken from the module under test."""
    wide, high = (item["h"], item["w"]) if round(item["angle"]) % 180 == 90 else (item["w"], item["h"])
    return math.hypot(max(abs(x - item["x"]) - wide / 2.0, 0.0), max(abs(y - item["y"]) - high / 2.0, 0.0))


SOIC_8 = two_rows(4, 1.27, 2.475, 1.95, 0.6)                      # Package_SO:SOIC-8_3.9x4.9mm_P1.27mm
TSSOP_20 = two_rows(10, 0.65, 2.8625, 1.475, 0.4)                 # Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm
HTSSOP_20 = TSSOP_20 + [pad(21, 0.0, 0.0, 3.0, 4.2, net="GND")]   # the same with a thermal pad of 3.0 x 4.2 mm
LQFP_100 = four_sides(25, 0.5, 7.675, 1.475, 0.3)                 # Package_QFP:LQFP-100_14x14mm_P0.5mm
QFN_32 = four_sides(8, 0.5, 2.4375, 0.825, 0.25) + [pad(33, 0.0, 0.0, 3.45, 3.45, net="GND")]     # QFN-32-1EP_5x5mm_P0.5mm_EP3.45x3.45mm
SOT_23_6 = two_rows(3, 0.95, 1.1375, 1.325, 0.6)
FINE = four_sides(10, 0.35, 2.45, 0.7, 0.2)                       # a ring of 0.35 mm pitch, 10 pins on a side


class Packages(unittest.TestCase):
    def numbers(self, row, **expected):
        for key, value in expected.items():
            if isinstance(value, float):
                self.assertAlmostEqual(row[key], value, places=4, msg=key)
            elif isinstance(value, list):
                self.assertEqual(len(row[key]), len(value), key)
                for got, wanted in zip(row[key], value):
                    self.assertAlmostEqual(got, wanted, places=4, msg=key)
            else:
                self.assertEqual(row[key], value, key)

    def test_a_soic_takes_one_row_of_vias_under_its_body(self):
        row = fanout.decide(SOIC_8, name="SOIC-8")
        self.numbers(row, footprint="SOIC-8", package="two_row", pins=8, pitch_mm=1.27, pad_mm=[0.6, 1.95], free_mm=[3.0, 4.41],
                     exposed_pad=None, via=VIA, stub_mm=0.15, web_mm=0.1, rows=1, stub_passes=True, row_depth_mm=0.0,
                     setback_mm=0.325, band_mm=0.55, needs_mm=1.2, sites_per_side=4, vias_fit=8, channels_left=2,
                     verdict="inward", pins_per_side={"left": 4, "right": 4})
        for words in ("fits inward", "1 via row of 0.45 mm vias", "3.00 mm", "1.20 mm needed", "2 tracks pass"):
            self.assertIn(words, row["reason"])
        json.dumps(row)                                              # plain data, nothing private in it
        self.assertFalse([key for key in row if key.startswith("_")])

    def test_a_tssop_takes_one_row_and_no_track_passes_between_its_vias(self):
        row = fanout.decide(TSSOP_20)
        self.numbers(row, package="two_row", pins=20, pitch_mm=0.65, pad_mm=[0.4, 1.475], free_mm=[4.25, 6.25], rows=1,
                     setback_mm=0.325, band_mm=0.55, needs_mm=1.2, sites_per_side=10, vias_fit=20, channels_left=0,
                     verdict="inward")

    def test_an_lqfp_100_takes_two_staggered_rows_and_all_hundred_vias_fit(self):
        row = fanout.decide(LQFP_100)
        self.numbers(row, package="quad", pins=100, pitch_mm=0.5, pad_mm=[0.3, 1.475], free_mm=[13.875, 13.875], rows=2,
                     stub_passes=True, row_depth_mm=0.23, setback_mm=0.325, band_mm=0.78, needs_mm=1.66, sites_per_side=25,
                     vias_fit=100, channels_left=1, verdict="inward",
                     pins_per_side={"left": 25, "right": 25, "top": 25, "bottom": 25})
        # the formulas of the module text, calculated here again: d 0.45, c 0.1, p 0.5, b 0.3, web 0.1
        depth = math.sqrt((0.45 + 0.1) ** 2 - 0.5 ** 2)
        self.assertEqual(row["rows"], math.ceil((0.45 + 0.1) / 0.5))
        self.assertTrue(depth <= row["row_depth_mm"] < depth + 0.001)             # rounded UP to 0.001 mm
        self.assertAlmostEqual(row["band_mm"], row["setback_mm"] + row["row_depth_mm"] + 0.45 / 2.0, places=4)
        self.assertAlmostEqual(row["needs_mm"], 2.0 * row["band_mm"] + 0.1, places=4)
        self.assertIn("2 via rows of 0.45 mm vias 0.23 mm apart", row["reason"])

    def test_a_thermal_pad_that_leaves_too_little_room_takes_the_fan_out(self):
        row = fanout.decide(HTSSOP_20)
        self.numbers(row, package="two_row", pins=20, free_mm=[4.25, 6.25], band_mm=0.55, needs_mm=0.65, sites_per_side=None,
                     vias_fit=0, verdict="exposed_pad")
        self.assertEqual({key: row["exposed_pad"][key] for key in ("pads", "vias", "nets")}, {"pads": 1, "vias": 0, "nets": ["GND"]})
        self.numbers(row["exposed_pad"], w=3.0, h=4.2, beside_mm=0.625)
        for words in ("no via fits beside the exposed pad", "0.65 mm needed", "ground pins run into the pad"):
            self.assertIn(words, row["reason"])
        # ... unless a via may stand in a pad: then the first row stands in the pads' ends
        row = fanout.decide(HTSSOP_20, in_pad=True)
        self.numbers(row, setback_mm=0.0, band_mm=0.225, needs_mm=0.325, sites_per_side=10, vias_fit=20, verdict="inward_via_in_pad")
        self.assertIn("via-in-pad", row["reason"])
        # a thermal pad that leaves the room: plain inward (the pad of an HTSSOP-28 of 2.75 mm in a free room of 4.2 mm)
        wide = two_rows(14, 0.65, 2.875, 1.55, 0.4) + [pad(29, 0.0, 0.0, 2.75, 6.2, net="GND")]
        row = fanout.decide(wide)
        self.numbers(row, free_mm=[4.2, 8.85], band_mm=0.55, needs_mm=0.65, sites_per_side=14, vias_fit=28, verdict="inward")
        self.numbers(row["exposed_pad"], beside_mm=0.725)

    def test_a_qfn_with_a_thermal_pad_has_no_room_beside_it(self):
        for in_pad in (False, True):
            row = fanout.decide(QFN_32, in_pad=in_pad)
            self.numbers(row, package="quad", pins=32, pitch_mm=0.5, pad_mm=[0.25, 0.825], free_mm=[4.05, 4.05], rows=2,
                         band_mm=0.78, needs_mm=0.88, vias_fit=0, verdict="exposed_pad")
            self.numbers(row["exposed_pad"], w=3.45, h=3.45, beside_mm=0.3)
        self.assertIn("or in their own pads", row["reason"])

    def test_the_only_pad_inside_the_ring_of_a_small_package_is_its_exposed_pad(self):
        # a UDFN-4 of 1 x 1 mm (the owner's H743, U201): lands of 0.40 x 0.25 at pitch 0.65, a thermal pad of 0.48 x 0.48
        # in the middle - 2.3 times a land, not four times: where it is the ONLY pad inside the ring, half the factor
        lands = [pad(1, -0.415, -0.325, 0.4, 0.25), pad(2, -0.415, 0.325, 0.4, 0.25), pad(3, 0.415, 0.325, 0.4, 0.25),
                 pad(4, 0.415, -0.325, 0.4, 0.25)]
        row = fanout.decide(lands + [pad(5, 0.0, 0.0, 0.48, 0.48, net="GND")])
        self.numbers(row, package="two_row", pins=4, pitch_mm=0.65, pad_mm=[0.25, 0.4], free_mm=[0.43, 0.9], verdict="exposed_pad")
        self.assertEqual(row["pins_per_side"], {"left": 2, "right": 2})
        self.numbers(row["exposed_pad"], w=0.48, h=0.48, pads=1)
        # ... a pad there that is no larger than twice a land is a land: these five pads are no ring with an exposed pad
        same = fanout.decide(lands + [pad(5, 0.0, 0.0, 0.4, 0.25)])
        self.assertEqual((same["package"], same["exposed_pad"], same["verdict"]), ("other", None, "outward"))
        # ... and the middle ball of an array is a ball
        self.assertEqual(fanout.decide(balls(3, 3, 0.8, 0.4))["exposed_pad"], None)

    def test_paste_openings_and_thermal_vias_are_no_pins(self):
        plain = fanout.decide(QFN_32)
        paste = [pad("", x, y, 1.4, 1.4, layers=()) for x in (-0.86, 0.86) for y in (-0.86, 0.86)]
        vias = [pad(33, x, y, 0.6, 0.6, kind="thru_hole", layers=("*.Cu",), net="GND") for x in (-1.0, 1.0) for y in (-1.0, 1.0)]
        back = [pad(33, 0.0, 0.0, 3.45, 3.45, layers=("B.Cu",), net="GND")]
        row = fanout.decide(QFN_32 + paste + vias + back)
        self.assertEqual({**row["exposed_pad"], "vias": 0, "pads": 1}, plain["exposed_pad"])
        self.assertEqual((row["exposed_pad"]["vias"], row["exposed_pad"]["pads"]), (4, 2))
        self.assertEqual({key: value for key, value in row.items() if key != "exposed_pad"},
                         {key: value for key, value in plain.items() if key != "exposed_pad"})

    def test_a_bga_takes_dog_bones_where_a_via_fits_between_four_lands(self):
        row = fanout.decide(balls(10, 10, 0.8, 0.4))
        self.numbers(row, package="array", pins=100, pitch_mm=0.8, pad_mm=[0.4, 0.4], needs_mm=0.525, vias_fit=100,
                     channels_left=1, verdict="dog_bone", pins_per_side={"columns": 10, "rows": 10})
        self.assertIn("0.566 mm", row["reason"])                      # 0.8 / sqrt(2): from a land's centre to the middle of four
        fine = balls(8, 8, 0.5, 0.25)
        row = fanout.decide(fine)
        self.numbers(row, package="array", pins=64, needs_mm=0.45, vias_fit=0, verdict="outward")
        self.assertIn("no via fits between four lands at 0.5 mm pitch", row["reason"])
        row = fanout.decide(fine, in_pad=True)
        self.numbers(row, vias_fit=64, verdict="inward_via_in_pad")
        row = fanout.decide(fine, smallest=(0.25, 0.1))               # the smallest via of the board's rules is tried
        self.numbers(row, needs_mm=0.35, vias_fit=64, channels_left=0, verdict="dog_bone",
                     via={"diameter_mm": 0.25, "drill_mm": 0.1, "clearance_mm": 0.1, "smallest": True})
        self.assertIn("smallest via", row["reason"])

    def test_a_body_too_small_sends_the_pins_outward(self):
        row = fanout.decide(SOT_23_6)
        self.numbers(row, package="two_row", pins=6, pitch_mm=0.95, free_mm=[0.95, 2.5], band_mm=0.55, needs_mm=1.2,
                     sites_per_side=None, vias_fit=0, verdict="outward")
        for words in ("does not fit inward", "0.95 mm", "1.20 mm needed", "v1's escape outward"):
            self.assertIn(words, row["reason"])
        row = fanout.decide(SOT_23_6, in_pad=True)
        self.numbers(row, band_mm=0.225, needs_mm=0.55, sites_per_side=3, vias_fit=6, verdict="inward_via_in_pad")

    def test_a_pitch_too_fine_for_the_via_takes_the_smallest_one_or_none(self):
        row = fanout.decide(FINE)
        self.numbers(row, package="quad", pitch_mm=0.35, rows=2, stub_passes=False, vias_fit=0, verdict="outward", via=VIA)
        for words in ("does not pass between its neighbours' vias at 0.35 mm pitch", "0.400 mm needed"):
            self.assertIn(words, row["reason"])
        row = fanout.decide(FINE, smallest=(0.3, 0.15))
        self.numbers(row, rows=2, stub_passes=True, row_depth_mm=0.194, setback_mm=0.25, band_mm=0.594, needs_mm=1.288,
                     sites_per_side=9, vias_fit=36, channels_left=1, verdict="inward",
                     via={"diameter_mm": 0.3, "drill_mm": 0.15, "clearance_mm": 0.1, "smallest": True})
        for words in ("with the smallest via of the board's rules", "36 of 40 pins", "need a place of their own"):
            self.assertIn(words, row["reason"])
        row = fanout.decide(FINE, smallest=(0.45, 0.2))               # a 'smallest' via that is no smaller changes nothing
        self.numbers(row, stub_passes=False, verdict="outward", via=VIA)

    def test_a_footprint_drawn_turned_gives_the_same_numbers(self):
        def without_direction(row):
            """The row without what names a direction: the sides, and which way the exposed pad is long."""
            plain = {key: value for key, value in row.items() if key not in ("pins_per_side", "exposed_pad")}
            exposed = row["exposed_pad"]
            plain["exposed"] = exposed and {**exposed, "w": min(exposed["w"], exposed["h"]), "h": max(exposed["w"], exposed["h"])}
            plain["sides"] = sorted(row["pins_per_side"].values())
            return plain

        for pads in (SOIC_8, TSSOP_20, HTSSOP_20, LQFP_100, QFN_32, FINE):
            for in_pad in (False, True):
                straight = without_direction(fanout.decide(pads, in_pad=in_pad, smallest=(0.3, 0.15)))
                for quarter in range(1, 4):
                    pads = turned(pads)
                    self.assertEqual(without_direction(fanout.decide(pads, in_pad=in_pad, smallest=(0.3, 0.15))), straight, quarter)
                pads = turned(pads)                                   # the fourth quarter: as it was drawn
        lying = fanout.decide(turned(SOIC_8))
        self.assertEqual(lying["pins_per_side"], {"top": 4, "bottom": 4})
        self.assertEqual(lying["free_mm"], fanout.decide(SOIC_8)["free_mm"])     # [across the rows, along them] either way

    def test_pads_of_unequal_length_still_make_two_rows(self):
        sot_666 = [pad(1, -0.85, 0.5375, 0.5, 0.375), pad(2, -0.925, 0.0, 0.65, 0.3), pad(3, -0.85, -0.5375, 0.5, 0.375),
                   pad(4, 0.85, -0.5375, 0.5, 0.375), pad(5, 0.925, 0.0, 0.65, 0.3), pad(6, 0.85, 0.5375, 0.5, 0.375)]
        shape = fanout.describe(sot_666)
        self.assertEqual((shape["package"], shape["pins"], shape["pins_per_side"]), ("two_row", 6, {"left": 3, "right": 3}))
        self.assertAlmostEqual(shape["free_mm"][0], 1.2, places=4)    # between the pads' inner ends, which are in line
        self.assertAlmostEqual(shape["pitch_mm"], 0.5375, places=4)
        self.assertEqual(fanout.decide(sot_666)["verdict"], "outward")

    def test_what_is_no_ring_goes_outward_with_its_reason(self):
        dip = [pad(i + 1, -3.81 if i < 4 else 3.81, (i % 4) * 2.54, 1.6, 1.6, kind="thru_hole", layers=("*.Cu",)) for i in range(8)]
        row = fanout.decide(dip)
        self.assertEqual((row["package"], row["pins"], row["verdict"], row["vias_fit"]), ("other", 8, "outward", 0))
        self.assertIn("through-hole pins", row["reason"])
        line = [pad(i + 1, i * 1.0, 0.0, 0.6, 1.5) for i in range(6)]
        self.assertIn("one row of pads", fanout.decide(line)["reason"])
        self.assertIn("fewer than four", fanout.decide(line[:3])["reason"])
        three = [item for item in four_sides(6, 0.5, 2.5, 0.8, 0.25) if item["y"] > -2.4]       # no pads on the top side
        row = fanout.decide(three)
        self.assertEqual((row["package"], row["verdict"]), ("other", "outward"))
        self.assertIn("three sides", row["reason"])
        for row in (fanout.decide(dip), fanout.decide(line), fanout.decide(three)):
            self.assertIn(row["verdict"], fanout.VERDICTS)
            self.assertIn(row["package"], fanout.PACKAGES)
            self.assertTrue(row["reason"].endswith("v1's escape outward"))


class Pattern(unittest.TestCase):
    """The via sites of a row: laid in the footprint's frame, each one checked here against every pad and site."""

    def check(self, pads, row, places):
        via, clear = row["via"]["diameter_mm"], row["via"]["clearance_mm"]
        good = [site for site in places if site["ok"]]
        by_number = {item["n"]: item for item in pads}
        for index, site in enumerate(good):
            x, y = site["at"]
            for item in pads:
                if item["layers"] and item is not by_number[site["pad"]]:
                    self.assertGreaterEqual(box_gap(x, y, item), via / 2.0 + clear - 1e-4, (site, item["n"]))
            for other in good[index + 1:]:
                self.assertGreaterEqual(math.hypot(x - other["at"][0], y - other["at"][1]), via + clear - 1e-4, (site, other))
            if row["verdict"] == "inward":                           # not in its own pad: the web of the solder mask holds
                self.assertGreaterEqual(box_gap(x, y, by_number[site["pad"]]), via / 2.0 + row["web_mm"] - 1e-4, site)
        return good

    def test_the_sites_of_an_lqfp_100_are_two_staggered_rows_round_the_ring(self):
        row = fanout.decide(LQFP_100)
        places = fanout.sites(LQFP_100, row)
        self.assertEqual([site["pad"] for site in places], [str(number) for number in range(1, 101)])     # in ring order
        self.assertEqual(len(self.check(LQFP_100, row, places)), 100)
        self.assertEqual([places[index]["side"] for index in (0, 24, 25, 49, 50, 74, 75, 99)],
                         ["left", "left", "bottom", "bottom", "right", "right", "top", "top"])
        self.assertEqual([site["row"] for site in places[:5]], [0, 1, 0, 1, 0])
        self.assertEqual((places[24]["row"], places[25]["row"]), (0, 0))        # a side begins and ends in the first row
        for index, wanted in ((0, [-6.6125, -6.0]), (1, [-6.3825, -5.5]), (25, [-6.0, 6.6125]), (50, [6.6125, 6.0]), (99, [-6.0, -6.6125])):
            for got, value in zip(places[index]["at"], wanted):
                self.assertAlmostEqual(got, value, places=4, msg=index)
        for site in places:                                          # under the body: inside the free room
            self.assertTrue(abs(site["at"][0]) < 13.875 / 2.0 and abs(site["at"][1]) < 13.875 / 2.0, site)
        self.assertEqual(sorted(places[0]), ["at", "index", "net", "ok", "pad", "row", "side", "why"])
        self.assertEqual([site["index"] for site in places], list(range(100)))       # which pad of `pads` a site belongs to
        json.dumps(places)

    def test_the_sites_of_two_rows_face_each_other(self):
        for pads, count in ((SOIC_8, 8), (TSSOP_20, 20)):
            row = fanout.decide(pads)
            places = fanout.sites(pads, row)
            self.assertEqual(len(self.check(pads, row, places)), count)
            self.assertEqual({site["row"] for site in places}, {0})
            self.assertEqual({site["side"] for site in places}, {"left", "right"})
            for site in places:
                self.assertAlmostEqual(abs(site["at"][0]), row["free_mm"][0] / 2.0 - row["setback_mm"], places=4)
        row = fanout.decide(HTSSOP_20, in_pad=True)                   # in the pads' ends: the line where the pads end
        places = fanout.sites(HTSSOP_20, row)
        self.assertEqual(len(self.check(HTSSOP_20, row, places)), 20)
        self.assertEqual({round(abs(site["at"][0]), 4) for site in places}, {2.125})

    def test_a_pin_without_a_site_in_a_corner_is_named(self):
        row = fanout.decide(FINE, smallest=(0.3, 0.15))
        places = fanout.sites(FINE, row)
        good = self.check(FINE, row, places)
        self.assertEqual((len(places), len(good)), (40, 36))
        missing = {site["pad"]: site["why"] for site in places if not site["ok"]}
        self.assertEqual(sorted(missing, key=int), ["10", "20", "30", "40"])          # the last pin of each side: its second row
        self.assertIn("from the via of pad 11", missing["10"])                       # meets the first pin of the next side
        self.assertIn("0.400 mm needed", missing["10"])
        self.assertIn("from the via of pad 1:", missing["40"])

    def test_a_row_that_is_not_inward_has_no_sites(self):
        for pads, options in ((SOT_23_6, {}), (QFN_32, {}), (balls(10, 10, 0.8, 0.4), {}), (FINE, {})):
            row = fanout.decide(pads, **options)
            self.assertNotIn(row["verdict"], ("inward", "inward_via_in_pad"))
            self.assertEqual(fanout.sites(pads, row), [])


class Inputs(unittest.TestCase):
    def test_a_footprint_is_calculated_with_what_most_of_its_nets_have(self):
        def entry(diameter, drill, clearance, stub):
            return {"via": {"diameter": diameter, "drill": drill, "smallest": {"diameter": 0.4, "drill": 0.2}},
                    "clearance_mm": clearance, "stub_width_mm": {"F.Cu": stub, "B.Cu": stub + 0.05}, "width_mm": {"F.Cu": 0.5}}
        rules = {"nets": {"A": entry(0.6, 0.3, 0.15, 0.2), "B": entry(0.6, 0.3, 0.15, 0.2), "C": entry(0.6, 0.3, 0.15, 0.2),
                          "P": entry(0.8, 0.4, 0.2, 0.6)}}
        part = SimpleNamespace(pads=[SimpleNamespace(net=name) for name in ("A", "B", "C", "P", "", "not in the rules")])
        found = fanout.inputs_for(part, rules, "F.Cu")
        self.assertEqual((found["via"], found["smallest"], found["clearance"], found["stub"], found["web"]),
                         ((0.6, 0.3), (0.4, 0.2), 0.15, 0.2, 0.1))
        self.assertIn("4 connected pins", found["from"])
        self.assertEqual(fanout.inputs_for(part, rules, "B.Cu")["stub"], 0.25)
        bare = fanout.inputs_for(part, None, "F.Cu")                   # no rules: the registry's defaults, and it says so
        self.assertEqual((bare["via"], bare["smallest"], bare["clearance"], bare["stub"], bare["web"]), ((0.45, 0.2), None, 0.1, 0.15, 0.1))
        self.assertIn("defaults", bare["from"])

    def test_every_number_is_declared_with_its_reason(self):
        context = params.Context()
        records = [params.resolve(key, context) for key in values.DECLARED]
        self.assertEqual(len(records), 14)
        self.assertEqual(params.problems(records), [])
        for record in records:
            self.assertIn(record.origin, params.ORIGINS)
            self.assertIn(record.unit, ("mm", "count", "ratio", "s"))
            self.assertGreater(len(record.reason), 40, record.key)
        self.assertEqual({record.key: record.value for record in records},
                         {"fanout.min_pads": 6, "fanout.exposed_factor": 4.0, "fanout.pad_web": 0.1, "fanout.via_diameter": 0.45,
                          "fanout.via_drill": 0.2, "fanout.clearance": 0.1, "fanout.stub_width": 0.15, "fanout.rungs": 3,
                          "fanout.reach_mm": 2.0, "fanout.sidesteps": 2, "fanout.ep_pitch_mm": 1.0, "fanout.ep_vias_max": 9,
                          "fanout.first_share": 0.1, "fanout.first_least_s": 30.0})
        owner = params.Context(owner={"fanout.pad_web": 0.15})          # the owner's value lies a layer above
        self.assertEqual((params.resolve("fanout.pad_web", owner).value, params.resolve("fanout.pad_web", owner).origin), (0.15, "owner"))

    def test_a_via_in_a_pad_is_what_the_manufacturing_profile_says(self):
        self.assertFalse(fanout.allows_in_pad())                       # knowledge/preferences.yaml: jlcpcb design_min.via_in_pad
        self.assertFalse(fanout.allows_in_pad({"profile": "jlcpcb"}))
        self.assertFalse(fanout.allows_in_pad(profile="no such profile"))


class OnABoard(unittest.TestCase):
    """The table of the owner's H743 from its board file alone: no rules (the registry's via), no classification."""

    @classmethod
    def setUpClass(cls):
        entry = next(e for e in registry() if e["name"] == "h743_fc")
        cls.board = Project.open(ROOT / entry["pcb"]).board()
        cls.rows = fanout.table(cls.board)

    def test_every_footprint_with_a_pad_ring_has_a_row_with_verdict_and_reason(self):
        refs = [row["ref"] for row in self.rows]
        self.assertEqual(refs, sorted(refs))
        self.assertGreaterEqual(len(refs), 20)
        for row in self.rows:
            self.assertIn(row["verdict"], fanout.VERDICTS, row["ref"])
            self.assertIn(row["package"], fanout.PACKAGES, row["ref"])
            self.assertGreater(len(row["reason"]), 20, row["ref"])
            self.assertTrue(row["footprint"], row["ref"])
            self.assertIsNone(row["part_class"])                      # nobody classified: every ring of six pads and more
            self.assertEqual(row["via"]["diameter_mm"], 0.45)
            self.assertEqual(row["vias_fit"] > 0, row["verdict"] in ("inward", "inward_via_in_pad", "dog_bone"), row["ref"])
        json.dumps(self.rows)
        self.assertEqual(fanout.table(self.board), self.rows)         # the same twice

    def test_the_mcu_takes_its_hundred_vias_under_the_body(self):
        row = next(row for row in self.rows if row["ref"] == "U101")
        self.assertEqual((row["footprint"], row["package"], row["pins"], row["rows"], row["sites_per_side"], row["vias_fit"], row["verdict"]),
                         ("Package_QFP:LQFP-100_14x14mm_P0.5mm", "quad", 100, 2, 25, 100, "inward"))
        self.assertAlmostEqual(row["free_mm"][0], 13.75, places=3)     # this board's pads are 1.6 mm long: 2 x (7.675 - 0.8)
        self.assertAlmostEqual(row["free_mm"][1], 13.75, places=3)
        self.assertAlmostEqual(row["band_mm"], 0.78, places=4)
        pads = fanout.pads_of(next(part for part in self.board.footprints if part.ref == "U101"))
        places = fanout.sites(pads, row)
        self.assertEqual((len(places), sum(1 for site in places if site["ok"])), (100, 100))

    def test_a_pad_is_read_by_its_copper_not_by_its_anchor(self):
        """U201 is a UDFN-4 with CUSTOM pads: the anchor is 0.22 x 0.25 mm, the copper 0.40 x 0.25 mm. By the anchors
        it looked like two rows top and bottom at pitch 1.08; the copper is two columns left and right at pitch 0.65
        with 0.43 x 0.9 mm of room between them (the CHECKER's finding from KiCad's own pad polygons)."""
        part = next(part for part in self.board.footprints if part.ref == "U201")
        self.assertTrue(any(getattr(item, "shape", "") == "custom" for item in part.pads))
        self.assertFalse([row for row in self.rows if row["ref"] == "U201"])     # five pads: no row without the classification ...
        row = fanout.decide(fanout.pads_of(part))                                # ... so the part is asked itself
        self.assertEqual((row["package"], row["pins"], row["pins_per_side"], row["verdict"]),
                         ("two_row", 4, {"left": 2, "right": 2}, "exposed_pad"))
        self.assertAlmostEqual(row["pitch_mm"], 0.65, places=3)
        self.assertAlmostEqual(row["free_mm"][0], 0.43, delta=0.005)
        self.assertAlmostEqual(row["free_mm"][1], 0.9, delta=0.005)
        self.assertAlmostEqual(row["pad_mm"][1], 0.4, delta=0.005)                # the copper's length, not the anchor's 0.22
        self.assertEqual((row["exposed_pad"]["w"], row["exposed_pad"]["h"]), (0.48, 0.48))

    def test_an_analog_switch_is_an_ic_and_a_push_button_is_not(self):
        from pcbx.fanout.decide import _is_ic
        classes = {"parts": {"U16": {"class": "switch"}, "SW1": {"class": "switch"}, "Q1": {"class": "mosfet"}, "U1": {"class": "mcu"}}}
        self.assertEqual(_is_ic(classes, "U16", 10, 6), (True, "switch"))       # a USB switch in a 10-TQFN (cynthion U16)
        self.assertEqual(_is_ic(classes, "SW1", 4, 6), (False, "switch"))       # a push button: four pads
        self.assertEqual(_is_ic({"parts": {"SW4": {"class": "switch"}}}, "SW4", 16, 6), (False, "switch"))   # a DIP switch: SW, no IC
        self.assertEqual(_is_ic(classes, "Q1", 8, 6), (False, "mosfet"))        # an SO-8 MOSFET (lumenpnp_mobo U2)
        self.assertEqual(_is_ic(classes, "U1", 48, 6), (True, "mcu"))
        self.assertEqual(_is_ic(classes, "X9", 8, 6), (True, None))             # a footprint the schematic does not know

    def test_the_thermal_pads_of_this_board(self):
        by_ref = {row["ref"]: row for row in self.rows}
        flash, osd = by_ref["U501"], by_ref["U502"]                   # WSON-8 6x5 with a pad of 3.4 x 4.0; HTSSOP-28 with 2.75 x 6.2
        self.assertEqual((flash["package"], flash["pins"], flash["verdict"]), ("two_row", 8, "exposed_pad"))
        self.assertAlmostEqual(flash["exposed_pad"]["beside_mm"], 0.575, places=3)
        self.assertEqual(flash["exposed_pad"]["nets"], ["/GND"])
        self.assertEqual((osd["package"], osd["pins"], osd["verdict"], osd["vias_fit"]), ("two_row", 28, "inward", 28))
        self.assertAlmostEqual(osd["exposed_pad"]["beside_mm"], 0.725, places=3)
        baro = by_ref["U207"]                                         # an LGA of 2 x 2 mm: pads on four sides, no room under it
        self.assertEqual((baro["package"], baro["pins"], baro["verdict"]), ("quad", 10, "outward"))


class Command(unittest.TestCase):
    """`pcbx fanout table` on the owner's H743: the rules of the board, v1's classification. Needs KiCad."""

    def run_table(self, *arguments):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["table", *arguments])
        return code, json.loads(out.getvalue())                       # exactly one document, nothing beside it

    def test_the_command_prints_one_json_document(self):
        entry = next(e for e in registry() if e["name"] == "h743_fc")
        code, document = self.run_table(str(ROOT / entry["pcb"]))
        self.assertEqual((code, document["ok"], document["command"], document["errors"]), (0, True, "fanout table", []))
        result = document["result"]
        self.assertEqual((result["profile"], result["in_pad"]), ("jlcpcb", True))     # the OWNER'S word for this board: via_in_pad true
        self.assertFalse(fanout.allows_in_pad({"profile": "jlcpcb"}))                 # ... where the profile alone says no
        rows = result["rows"]
        self.assertEqual(result["footprints"], len(rows))
        self.assertEqual(sum(result["verdicts"].values()), len(rows))
        self.assertEqual(sorted(result["verdicts"]), sorted(fanout.VERDICTS))
        refs = [row["ref"] for row in rows]
        self.assertIn("U101", refs)
        self.assertFalse([row["ref"] for row in rows if row["part_class"] in (None, "connector")])      # ICs only
        self.assertFalse([ref for ref in refs if ref.startswith("J")])
        mcu = next(row for row in rows if row["ref"] == "U101")
        self.assertEqual((mcu["part_class"], mcu["verdict"], mcu["vias_fit"]), ("mcu", "inward", 100))
        self.assertIn("rules.json", mcu["inputs_from"])
        self.assertTrue({"fanout.min_pads", "fanout.exposed_factor", "fanout.pad_web"} <= {record["key"] for record in result["parameters"]})
        for record in result["parameters"]:
            self.assertTrue(record["reason"] and record["origin"], record["key"])
        code, document = self.run_table(str(ROOT / entry["pcb"]), "--ref", "U101,U999", "--in-pad")
        self.assertEqual((code, [row["ref"] for row in document["result"]["rows"]], document["result"]["in_pad"]), (0, ["U101"], True))
        self.assertTrue(any("U999" in text for text in document["warnings"]))

    def test_what_cannot_be_used_is_said_in_one_document(self):
        code, document = self.run_table(str(ROOT / "boards" / "no_such_board.kicad_pcb"))
        self.assertEqual((code, document["ok"], document["result"]), (2, False, None))
        self.assertEqual([error["code"] for error in document["errors"]], ["input"])
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.run(argparse.Namespace(fanout_command=None))
        document = json.loads(out.getvalue())
        self.assertEqual((code, [error["code"] for error in document["errors"]]), (2, ["usage"]))


class StoredTable(unittest.TestCase):
    """knowledge/research/fanout_table.json: the decision table AS DATA, a row with its numbers for every IC footprint
    of the benchmark (B-301's acceptance) - and it is what the code gives. Needs KiCad (as `Command`)."""
    CHECKED = ("stickhub", "synth_g4_6layer", "public_rp2040_minimal") if QUICK else (
        "stickhub", "synth_g4_6layer", "public_rp2040_minimal", "h743_fc", "royalblue54l_feather", "pw_foc_drive")

    @classmethod
    def setUpClass(cls):
        cls.stored = json.loads((ROOT / benchmark.STORED).read_text(encoding="utf-8"))

    def test_every_board_of_the_benchmark_is_in_the_table(self):
        names = {entry["name"] for entry in benchmark.boards(ROOT)}
        self.assertTrue({entry["name"] for entry in registry()} <= names)
        self.assertEqual(set(self.stored["boards"]), names)
        self.assertEqual(self.stored["failed"], {})
        rows = [row for entry in self.stored["boards"].values() for row in entry["rows"]]
        self.assertEqual(self.stored["totals"]["footprints"], len(rows))
        self.assertEqual(self.stored["totals"]["boards"], len(names))
        self.assertEqual(sum(self.stored["totals"]["verdicts"].values()), len(rows))
        self.assertGreaterEqual(len(rows), 200)

    def test_every_row_has_its_verdict_with_the_numbers_that_decide_it(self):
        for name, entry in self.stored["boards"].items():
            self.assertEqual(entry["footprints"], len(entry["rows"]), name)
            self.assertEqual(sum(entry["verdicts"].values()), len(entry["rows"]), name)
            for row in entry["rows"]:
                where = (name, row.get("ref"))
                self.assertIn(row["verdict"], fanout.VERDICTS, where)
                self.assertTrue(row["reason"] and row["footprint"] and row["package"], where)
                self.assertIsInstance(row["vias_fit"], int, where)           # how many vias fit
                self.assertTrue({"diameter_mm", "drill_mm", "clearance_mm"} <= set(row["via"]), where)
                if row["verdict"] in ("inward", "inward_via_in_pad", "dog_bone"):
                    self.assertGreater(row["vias_fit"], 0, where)
                else:
                    self.assertEqual(row["vias_fit"], 0, where)
                if row["package"] == "other":                                # pads that make no rows: v1's escape, and said
                    self.assertEqual(row["verdict"], "outward", where)
                    continue
                self.assertEqual(len(row["free_mm"]), 2, where)              # the room under the body, both ways
                self.assertIsInstance(row["pitch_mm"], (int, float), where)
                if row["verdict"] != "outward":                              # ... and what the via rows ask of it
                    self.assertIsInstance(row["needs_mm"], (int, float), where)

    def test_the_stored_rows_are_what_the_command_gives(self):
        listed = {entry["name"]: entry for entry in benchmark.boards(ROOT)}
        for name in self.CHECKED:
            stored, now = self.stored["boards"][name], benchmark.rows_of(ROOT, listed[name])
            self.assertEqual([row["ref"] for row in now["rows"]], [row["ref"] for row in stored["rows"]], name)
            for mine, theirs in zip(now["rows"], stored["rows"]):
                self.assertEqual(mine, theirs, (name, mine["ref"]))
            self.assertEqual(now, stored, name)

    def test_the_file_is_written_the_same_way_twice(self):
        self.assertEqual(benchmark.text_of(self.stored), (ROOT / benchmark.STORED).read_text(encoding="utf-8"))
        self.assertEqual(self.stored["what"], benchmark.WHAT)


if __name__ == "__main__":
    unittest.main()
