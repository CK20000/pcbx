"""
B-401 (F4-1) - the high-speed groups of a board, each tolerance by calculation, and the project's length rules
(pcbx.tune.groups; knowledge/research/length_tuning.md section 3).

  * the groups: the pairs of v1's classification, the pairs the net names show (two names that differ by their
    polarity alone, on the same parts), the clocked buses the net names show (ULPI with its clock);
  * the tolerance of a group is its timing budget divided by the delay of the board's own stack-up on the slowest
    layer the group uses - the layers its tracks lie on, else the layers the rules allow it; the budget is the
    interface's own figure, else a share of its rise time or of its unit interval; the owner's limit in mm caps
    it; every number is in the reason;
  * a group of an interface pcbx does not know gets no tolerance and no rule - said, not guessed; the owner's word
    in the board's knowledge file names the interface;
  * a tolerance longer than the board's outline is no rule;
  * what real boards call their fast nets (read off the benchmark's boards): the USB data pair is D+ / D- with any
    stem and without the word USB, SuperSpeed pairs are the TX / RX pairs of something named USB, a net KiCad named
    itself keeps its bracket; one common part is enough where the names say what a pair is; a ULPI bus and a
    HyperBus are found by their SIGNAL SET where no name says the word;
  * the rules are a marked block at the end of the copy's .kicad_dru, over the net names, written again on every
    call; the designer's own rules stand; with the switch off, and into a folder that is no copy, nothing is written.

  * a pair nothing names is no group (`unnamed_pairs`); a Quad-SPI flash is found by the pins of the part; PCI on
    an add-in card is two length windows; a pair v1 calls `usb` is SuperSpeed where its names say so;
  * class `Mended` (B-404; what the CHECKER's list of all 39 boards showed, as thunderscope, ulx4m, buspirate5,
    public_devobordo and hackrf_one wire and name these nets): a lane cut by series parts is two legs that name each
    other, and no group; a numbered data lane (D0+ / D0-) is USB only where the names say USB; a line that switches
    a pull resistor is no pair; RGMII has four data lines and a clock that runs with them; a Quad-SPI flash through
    KiCad's markup, by the family its value names, and by the RP2040's net names;
  * class `Lanes` (C-617; B-415): a leg takes its lane's interface, and each leg gets the lane's budget divided by
    the legs in a row - of PCI Express, MIPI D-PHY, LVDS and FPD-Link, and since B-415 of EVERY pair interface (a USB
    pair behind its series resistors, a SuperSpeed pair behind its capacitors, HDMI), with what the owner's knowledge
    limits in mm: the skew of a USB pair and the length of a full-speed line; and since B-416 a lane cut by ONE
    part both its lines stand on (a four-pad common-mode choke, a protection array wired flow-through, an array
    of two) is a lane like any other - a termination across the pair, a shunt array, the chip and the socket
    are no way on (CHECKER-2's ten joints and three shunt arrays of the benchmark's boards are cases here);
  * class `AgainstTheBase` (B-414; CHECKER-2's finding beside B-404's PASS): the select of a clocked bus is no
    member of its match; a clocked bus is held against its clock and written as a length window round the clock's
    routed length (and the clock's own rule), as a skew of twice the tolerance while the clock has none - the lanes
    of a port and a pair keep KiCad's skew; a pad-to-die length no package has is no rule;
  * class `OnTheBoards` (needs KiCad, two minutes; PCBX_QUICK=1 leaves it out): the five boards of F4-1's acceptance.

The other classes need no KiCad. A four-layer board of 10 x 10 mm with a stack-up (er 4.5): 5.5891 ps/mm outside,
7.076 inside.
"""
import json
import math
import os
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

from pcbx import params
from pcbx.board import Board
from pcbx.tune import values
from pcbx.tune.groups import (BEGIN, END, SELECT_SAID, SwitchOff, TuneError, _tolerance, _unmarked, clocks_of, compared_to_base,
                              groups, lane_rows, lane_state, pair_interface, rules_text, unnamed_pairs, write_rules)

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "tmp" / "builder" / f"test_groups_{uuid.uuid4().hex[:8]}"
SWITCH = "V2-LENGTH-TUNE"
QUICK = os.environ.get("PCBX_QUICK") == "1"
NETS = ["/USB_DP", "/USB_DM", "/SSTX_P", "/SSTX_N", "/ULPI_CLK", "/ULPI_D0", "/ULPI_D1", "/ULPI_DIR", "/CAN_H", "/CAN_L",
        "/X_P", "/X_N", "/GND"]
PER_MM = 1000.0 / 299.792458                                              # ps per mm in vacuum
OUTSIDE = round(PER_MM * math.sqrt(0.475 * 4.5 + 0.67), 4)                 # a surface microstrip over er 4.5
INSIDE = round(PER_MM * math.sqrt(4.5), 4)                                 # a line inside the dielectric
_env_before = None

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(4 "In1.Cu" signal)
		(6 "In2.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(35 "F.Fab" user)
	)
	(setup
		(stackup
			(layer "F.Cu" (type "copper") (thickness 0.035))
			(layer "dielectric 1" (type "prepreg") (thickness 0.2) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "In1.Cu" (type "copper") (thickness 0.0175))
			(layer "dielectric 2" (type "core") (thickness 1.065) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "In2.Cu" (type "copper") (thickness 0.0175))
			(layer "dielectric 3" (type "prepreg") (thickness 0.2) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
			(layer "B.Cu" (type "copper") (thickness 0.035))
		)
		(pad_to_mask_clearance 0)
	)
	(net 0 "")
"""
CLASSES = {"pairs": [{"p": "/USB_DP", "n": "/USB_DM", "kind": "usb", "z_diff_ohm": 90.0},
                     {"p": "/CAN_H", "n": "/CAN_L", "kind": "can", "z_diff_ohm": 120.0}],
           "buses": {}, "nets": {"/GND": {"class": "gnd"}}, "user_file": None}


def setUpModule():
    global _env_before
    _env_before = os.environ.get("PCBX_TRY")
    os.environ["PCBX_TRY"] = SWITCH


def tearDownModule():
    if _env_before is None:
        os.environ.pop("PCBX_TRY", None)
    else:
        os.environ["PCBX_TRY"] = _env_before
    shutil.rmtree(TMP, ignore_errors=True)


def bus_board(name: str = "bus") -> Board:
    """Two parts, U1 at (12, 11) and J1 at (18, 11); every net of NETS has one pad on each."""
    text = HEAD + "".join(f'\t(net {number + 1} "{net}")\n' for number, net in enumerate(NETS))
    for part, (ref, x) in enumerate((("U1", 12), ("J1", 18))):
        text += f"""	(footprint "T:R" (layer "F.Cu") (uuid "00000000-0000-4000-8000-00000000000{part}") (at {x} 11)
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-00000000010{part}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "R" (at 0 9 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-00000000020{part}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
"""
        for number, net in enumerate(NETS):
            text += (f'\t\t(pad "{number + 1}" smd rect (at 0 {0.6 * number:g}) (size 0.4 0.4) (layers "F.Cu") (net {number + 1} "{net}") '
                     f'(uuid "00000000-0000-4000-8000-000000{part}3{number:04d}"))\n')
        text += "\t)\n"
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "bus.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def found_on(board, classes=CLASSES, rules=None):
    return {group["id"]: group for group in groups(None, classes, rules or {"nets": {}}, board=board)}


def parts_board(parts: dict, name: str = "parts", functions: dict = None, values: dict = None, both_sides: tuple = ()) -> Board:
    """`parts`: {reference: [net of pad 1, net of pad 2, ...]} - one part after the other at y = 11, pads 0.3 mm square.
    `functions`: {reference: [what the pin of pad 1 is called, ...]} - the pin names the schematic gave the pads;
    `values`: {reference: the part's value} (a part without one is an "R"); `both_sides`: the references whose pads
    stand on F.Cu and B.Cu in turn (the fingers of a card's edge)."""
    nets = sorted({net for listed in parts.values() for net in listed})
    code = {net: number + 1 for number, net in enumerate(nets)}
    text = HEAD + "".join(f'\t(net {number} "{net}")\n' for net, number in code.items())
    for part, (ref, listed) in enumerate(parts.items()):
        text += f"""	(footprint "T:R" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000{part:03d}00") (at {10.5 + 0.5 * part:g} 11)
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000{part:03d}01") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "{(values or {}).get(ref, 'R')}" (at 0 9 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000{part:03d}02") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
"""
        called = (functions or {}).get(ref) or []
        for number, net in enumerate(listed):
            function = f'(pinfunction "{called[number]}") ' if number < len(called) else ""
            side = "B.Cu" if ref in both_sides and number % 2 else "F.Cu"
            text += (f'\t\t(pad "{number + 1}" smd rect (at 0 {0.4 * number:g}) (size 0.3 0.3) (layers "{side}") (net {code[net]} "{net}") '
                     f'{function}(uuid "00000000-0000-4000-8000-00001{part:03d}{number:04d}"))\n')
        text += "\t)\n"
    text += """	(gr_rect (start 10 10) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "bus.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


class Groups(unittest.TestCase):
    def test_the_pairs_of_the_classification_the_pairs_of_the_names_and_the_clocked_buses(self):
        found = groups(None, CLASSES, {"nets": {}}, board=bus_board())
        self.assertEqual([group["id"] for group in found],                   # /X_P, /X_N: nothing names what they are - no group
                         ["pair /CAN_H /CAN_L", "pair /SSTX_P /SSTX_N", "pair /USB_DP /USB_DM", "group ulpi /ULPI"])
        by_id = {group["id"]: group for group in found}
        self.assertEqual([(group["kind"], group["interface"]) for group in found],
                         [("pair_skew", "can"), ("pair_skew", "usb3"), ("pair_skew", "usb2"), ("group_skew", "ulpi")])
        bus = by_id["group ulpi /ULPI"]
        self.assertEqual((bus["nets"], bus["base"]), (["/ULPI_CLK", "/ULPI_D0", "/ULPI_D1", "/ULPI_DIR"], "/ULPI_CLK"))
        self.assertIn("classification", by_id["pair /USB_DP /USB_DM"]["found_by"])
        self.assertIn("polarity", by_id["pair /SSTX_P /SSTX_N"]["found_by"])
        self.assertIn("4 signals of ULPI bus", bus["found_by"])
        for group in found:
            keys = ["base", "found_by", "id", "interface", "kind", "nets", "reason", "rule", "rule_name", "tolerance_mm", "what", "window_mm"]
            self.assertEqual(sorted(group), sorted(keys + (["compared"] if group["kind"] == "group_skew" else [])))    # (B-414)
            self.assertTrue(group["reason"]["said"], group["id"])
        self.assertEqual(bus["compared"], "base")                # a clocked bus: each signal against its clock (B-414)
        self.assertEqual(groups(None, CLASSES, {"nets": {}}, board=bus_board()), found)       # the same twice

    def test_the_tolerance_is_the_budget_over_the_delay_of_the_slowest_layer(self):
        found = found_on(bus_board())
        fast = found["pair /SSTX_P /SSTX_N"]                      # 5 mil at 170 ps/inch = 0.85 ps; no track yet: every layer, the inner ones slowest
        self.assertEqual((fast["tolerance_mm"], fast["rule"]), (math.floor(0.85 / INSIDE * 100.0) / 100.0, True))
        self.assertEqual(fast["tolerance_mm"], 0.12)
        reason = fast["reason"]
        self.assertEqual((reason["budget_ps"], reason["basis"], reason["delay_ps_per_mm"], reason["layer"], reason["cap_mm"]),
                         (0.85, "interface", INSIDE, "In1.Cu", None))
        self.assertIn("0.85 ps / 7.076 ps/mm = 0.12 mm", reason["formula"])
        self.assertIn("SPRAAR7", reason["source"])
        bus = found["group ulpi /ULPI"]                           # 100 ps to the clock, either way
        self.assertEqual((bus["tolerance_mm"], bus["reason"]["budget_ps"], bus["rule"]), (14.13, 100.0, True))
        self.assertIn("UG583", bus["reason"]["source"])
        # once the pair has its tracks, the layers they lie on decide
        board = bus_board("routed")
        board.add_track("/SSTX_P", "F.Cu", (12.0, 12.2), (18.0, 12.2), 0.15)
        board.add_track("/SSTX_N", "F.Cu", (12.0, 12.8), (18.0, 12.8), 0.15)
        fast = found_on(board)["pair /SSTX_P /SSTX_N"]
        self.assertEqual((fast["tolerance_mm"], fast["reason"]["layer"], fast["reason"]["delay_ps_per_mm"]), (0.15, "F.Cu", OUTSIDE))
        # ... and before that the layers the rules allow it
        rules = {"nets": {net: {"layers_allowed": ["F.Cu", "B.Cu"]} for net in NETS}}
        self.assertEqual(found_on(bus_board("allowed"), rules=rules)["group ulpi /ULPI"]["tolerance_mm"],
                         math.floor(100.0 / OUTSIDE * 100.0) / 100.0)

    def test_the_owners_limit_caps_the_calculation(self):
        pair = found_on(bus_board())["pair /USB_DP /USB_DM"]      # 150 mil = 25 ps: 3.53 mm inside; the owner: 4 mm (high speed), 3 mm (full)
        self.assertEqual((pair["tolerance_mm"], pair["rule"]), (3.0, True))
        reason = pair["reason"]
        self.assertEqual((reason["budget_ps"], reason["calculated_mm"], reason["cap_mm"], reason["basis"]), (25.0, 3.53, 3.0, "interface"))
        for words in ("the owner's knowledge limits the skew to 3 mm", "the speed of the pair is not known"):
            self.assertIn(words, reason["said"])
        self.assertIn("preferences.yaml", reason["source"])

    def test_a_tolerance_longer_than_the_boards_outline_is_no_rule(self):
        pair = found_on(bus_board())["pair /CAN_H /CAN_L"]        # a tenth of a microsecond: metres
        self.assertEqual((pair["rule"], pair["reason"]["basis"], pair["reason"]["budget_ps"]), (False, "unit_interval", 100000.0))
        self.assertGreater(pair["tolerance_mm"], 10000.0)
        self.assertIn("longer than the board's outline (40 mm): no rule is written", pair["reason"]["said"])

    def test_a_pair_nothing_names_is_no_group_until_the_owner_names_it(self):
        self.assertNotIn("pair /X_P /X_N", found_on(bus_board()))             # nothing is invented: no interface, no group
        left = unnamed_pairs(None, CLASSES, {"nets": {}}, board=bus_board())
        self.assertEqual([entry["nets"] for entry in left], [["/X_P", "/X_N"]])
        self.assertEqual(sorted(left[0]), ["found_by", "nets", "said"])
        self.assertIn("polarity", left[0]["found_by"])
        self.assertIn("not known to pcbx", left[0]["said"])
        self.assertIn("NO GROUP", left[0]["said"])
        collected = []
        found = groups(None, CLASSES, {"nets": {}}, board=bus_board(), unnamed=collected)     # ... the same list, in one call
        self.assertEqual((collected, len(found)), (left, 4))
        TMP.mkdir(parents=True, exist_ok=True)
        word = TMP / "bus.pcbx.yaml"
        word.write_text("tune:\n  interfaces:\n    /X_P: hdmi\n    /USB_DM: usb2_fs\n", encoding="utf-8")
        found = found_on(bus_board("owner"), classes={**CLASSES, "user_file": str(word)})
        pair = found["pair /X_P /X_N"]
        self.assertEqual((pair["interface"], pair["tolerance_mm"], pair["rule"]), ("hdmi", 0.12, True))
        self.assertIn("the owner's word", pair["reason"]["said"])
        self.assertEqual(unnamed_pairs(None, {**CLASSES, "user_file": str(word)}, {"nets": {}}, board=bus_board("owner2")), [])
        usb = found["pair /USB_DP /USB_DM"]                       # full speed: a tenth of the 4 ns rise time, capped at the owner's 3 mm
        self.assertEqual((usb["interface"], usb["tolerance_mm"], usb["reason"]["basis"], usb["reason"]["budget_ps"]),
                         ("usb2_fs", 3.0, "rise_time", 400.0))
        for net in ("/USB_DP", "/USB_DM"):                        # ... and each line no longer than the owner's 50 mm
            window = found[f"length {net}"]
            self.assertEqual((window["kind"], window["nets"], window["window_mm"], window["rule"]),
                             ("length", [net], {"min": None, "max": 50.0}, True))

    def test_the_delay_comes_from_the_boards_own_stack_up(self):
        context = params.Context(board=bus_board("delay"))
        outside = params.resolve("tune.delay", context, layer="F.Cu")
        inside = params.resolve("tune.delay", context, layer="In2.Cu")
        self.assertEqual((outside.value, inside.value, outside.unit, outside.origin), (OUTSIDE, INSIDE, "ps/mm", "stackup"))
        self.assertEqual((OUTSIDE, INSIDE), (5.5891, 7.076))
        self.assertIn("sqrt(0.475 er + 0.67)", outside.trail[0]["formula"])
        self.assertEqual(inside.trail[0]["inputs"]["er"]["value"], 4.5)
        records = [params.resolve(key, context) for key in values.DECLARED if key not in values.CALCULATED]
        gap = params.resolve("tune.leg_gap", context, layer="F.Cu", width=0.15, pair=False)
        self.assertEqual((gap.value, gap.origin, params.resolve("tune.leg_gap", context, layer="F.Cu", width=0.15, pair=True).value),
                         (0.6, "calculated", 1.0))                 # 3 x 0.2 mm of dielectric against 3 x 0.15 mm of track; 5 heights for a pair
        self.assertEqual(params.resolve("tune.amplitude_max", context, layer="F.Cu").value, 3.0)     # 15 x 0.2 mm
        self.assertEqual(params.problems(records + [outside, inside]), [])
        for record in records:
            self.assertGreater(len(record.reason), 30, record.key)
            self.assertTrue(record.trail[0]["source"], record.key)


class Names(unittest.TestCase):
    """What the benchmark's boards call their fast nets (cynthion, system76_launch, stickhub, h743_fc)."""

    def test_the_interface_the_names_of_a_pair_show(self):
        for p_net, n_net, interface in (
                ("/AUX Port/AUX PHY/PHY_D+", "/AUX Port/AUX PHY/PHY_D-", "usb2"),       # the data pair of USB, never called USB
                ("/U1D+", "/U1D-", "usb2"), ("/D+", "/D-", "usb2"), ("/USB/CL_D0+", "/USB/CL_D0-", "usb2"),
                ("Net-(U16-1D+)", "Net-(U16-1D-)", "usb2"), ("/USB_DP", "/USB_DM", "usb2"), ("/USBDP", "/USBDM", "usb2"),
                ("/USB/CL_TX1+", "/USB/CL_TX1-", "usb3"), ("/USB/CL_TX1D+", "/USB/CL_TX1D-", "usb3"),     # behind the capacitors
                ("/USB/USB_UP_RX+", "/USB/USB_UP_RX-", "usb3"), ("Net-(J2-SSTX+)", "Net-(J2-SSTX-)", "usb3"),
                ("/HDMI_D2+", "/HDMI_D2-", "hdmi"),
                ("/LED+", "/LED-", None), ("AUX_SENSE+", "AUX_SENSE-", None), ("/CLK_P", "/CLK_N", None), ("/ADP", "/ADM", None),
                ("/ETH_TX+", "/ETH_TX-", None),                                            # a TX pair of something that is no USB
                # B-404: a D with a NUMBER is a numbered lane of whatever the bus is - USB only where the names say USB
                ("CAM0_D0_P", "CAM0_D0_N", None), ("/LINK1_D3_P", "/LINK1_D3_N", None), ("PIX_D2+", "PIX_D2-", None),
                ("/D0+", "/D0-", None), ("/LVDS/D11P", "/LVDS/D11N", None),              # (the sheet's name is not asked)
                # C-617: the lanes the registry names, by the nets' own names - and what is none of them
                ("/DSI1_D3_P", "/DSI1_D3_N", "mipi_dphy"), ("DSI0_C_P", "DSI0_C_N", "mipi_dphy"), ("/cam/CSI_D1_P", "/cam/CSI_D1_N", "mipi_dphy"),
                ("MIPI_CPHY_A_P", "MIPI_CPHY_A_N", None), ("RSSI_P", "RSSI_N", None),
                ("FPDI_D2+", "FPDI_D2-", "fpd_link"), ("FPDI_CLK+", "FPDI_CLK-", "fpd_link"), ("LVDS_TX0+", "LVDS_TX0-", "lvds"),
                ("PCIe_PER3_P", "PCIe_PER3_N", "pcie"), ("/M2/M2_PET0_P", "/M2/M2_PET0_N", "pcie"), ("PCIe_RX_P", "PCIe_RX_N", "pcie"),
                ("PCIe_REFCLK_P", "PCIe_REFCLK_N", None), ("PCIe_CLK_P", "PCIe_CLK_N", None), ("/M2/M2_REFCLK_P", "/M2/M2_REFCLK_N", None),
                ("/PCIe/SENSE_P", "/PCIe/SENSE_N", None),                               # a sheet called PCIe holds more than lanes
                ("/USB/UP_D1+", "/USB/UP_D1-", "usb2"), ("/USB1_D2_P", "/USB1_D2_N", "usb2"), ("/HUB/USB_D0+", "/HUB/USB_D0-", "usb2"),
                # ... and a line that switches a pull resistor is no data pair, whatever stands behind the word
                ("USB_FPGA_PULL_D+", "USB_FPGA_PULL_D-", None), ("/USB_PULLUP_D+", "/USB_PULLUP_D-", None),
                ("USB_FPGA_D+", "USB_FPGA_D-", "usb2")):
            self.assertEqual(pair_interface(p_net, n_net), interface, (p_net, n_net))

    def test_one_common_part_is_enough_where_the_names_say_what_the_pair_is(self):
        # each line behind a part of its own (a blocking capacitor): the two share the connector alone
        board = parts_board({"J1": ["/USB/TX1D+", "/USB/TX1D-", "/LED+", "/LED-", "Net-(J1-SSTX+)", "Net-(J1-SSTX-)"],
                             "C1": ["/USB/TX1D+", "Net-(J1-SSTX+)"], "C2": ["/USB/TX1D-", "Net-(J1-SSTX-)"],
                             "D1": ["/LED+"], "D2": ["/LED-"]})
        found = groups(None, {}, {"nets": {}}, board=board)
        self.assertEqual([(group["id"], group["interface"]) for group in found],
                         [("pair /USB/TX1D+ /USB/TX1D-", "usb3"), ("pair Net-(J1-SSTX+) Net-(J1-SSTX-)", "usb3")])
        self.assertIn("1 common part", found[0]["found_by"])
        text, names, skipped = rules_text(found)                 # a name with a bracket stands in a condition as it is
        self.assertIn("A.NetName == 'Net-(J1-SSTX+)' || A.NetName == 'Net-(J1-SSTX-)'", text)
        self.assertEqual(skipped, [])

    def test_a_pair_the_classification_calls_usb_is_superspeed_where_its_names_say_so(self):
        # v1 calls every pair of a USB port `usb` (system76_launch: /USB/CR_TX1D+ behind its capacitors)
        nets = ["/USB/CR_TX1D+", "/USB/CR_TX1D-", "/USB/CR_D+", "/USB/CR_D-"]
        classes = {"pairs": [{"p": "/USB/CR_TX1D+", "n": "/USB/CR_TX1D-", "kind": "usb"}, {"p": "/USB/CR_D+", "n": "/USB/CR_D-", "kind": "usb"}]}
        found = found_on(parts_board({"U1": nets, "J1": nets}, "kind"), classes=classes)
        fast, data = found["pair /USB/CR_TX1D+ /USB/CR_TX1D-"], found["pair /USB/CR_D+ /USB/CR_D-"]
        self.assertEqual((fast["interface"], fast["tolerance_mm"], fast["reason"]["budget_ps"]), ("usb3", 0.12, 0.85))
        self.assertIn("SuperSpeed", fast["found_by"])
        self.assertEqual((data["interface"], data["tolerance_mm"]), ("usb2", 3.0))

    def test_a_ulpi_bus_is_found_by_its_signal_set(self):
        phy = ["CLK", "DATA0", "DATA1", "DATA2", "DATA3", "DIR", "NXT", "STP"]
        loose = ["CLK", "DATA0", "DATA1", "DATA2", "DATA3", "DIR", "NXT"]                # no STP: these are just names
        nets = [f"/Port/PHY/{name}" for name in phy] + [f"/Port/A_PHY.{name}" for name in phy] + [f"/Other/{name}" for name in loose]
        found = found_on(parts_board({"U1": nets, "U2": nets}), classes={})
        self.assertEqual(sorted(found), ["group ulpi /Port/A_PHY", "group ulpi /Port/PHY/"])
        bus = found["group ulpi /Port/PHY/"]
        self.assertEqual((bus["base"], len(bus["nets"]), bus["interface"], bus["tolerance_mm"]), ("/Port/PHY/CLK", 8, "ulpi", 14.13))
        self.assertIn("its signal set", bus["found_by"])
        self.assertEqual(found["group ulpi /Port/A_PHY"]["base"], "/Port/A_PHY.CLK")

    def test_a_hyperbus_is_its_strobe_its_data_lines_and_its_clock(self):
        ram = ["RAM.CK", "RAM.~{CK}", "RAM.RWDS", "RAM.DQ0", "RAM.DQ1", "RAM.DQ2", "RAM.DQ3", "RAM.~{CS}"]
        found = found_on(parts_board({"U1": ram + ["/BUS.DQ0", "/BUS.DQ1", "/BUS.DQ2", "/BUS.DQ3", "/BUS.CK"],
                                      "U2": ram + ["/BUS.DQ0", "/BUS.DQ1", "/BUS.DQ2", "/BUS.DQ3", "/BUS.CK"]}), classes={})
        self.assertEqual(sorted(found), ["group hyperbus_clock /RAM", "group hyperbus_data /RAM", "pair RAM.CK RAM.~{CK}"])     # no RWDS: no HyperBus
        data, clock, pair = found["group hyperbus_data /RAM"], found["group hyperbus_clock /RAM"], found["pair RAM.CK RAM.~{CK}"]
        self.assertEqual((data["nets"], data["base"]), (["RAM.DQ0", "RAM.DQ1", "RAM.DQ2", "RAM.DQ3", "RAM.RWDS"], "RAM.RWDS"))
        self.assertEqual((clock["nets"], clock["base"]), (["RAM.CK", "RAM.DQ0", "RAM.DQ1", "RAM.DQ2", "RAM.DQ3"], "RAM.CK"))
        # 25 mil, 500 mil and 10 mil at 170 ps/inch over the slowest layer (7.076 ps/mm)
        self.assertEqual((data["tolerance_mm"], clock["tolerance_mm"], pair["tolerance_mm"], pair["kind"]), (0.6, 12.01, 0.24, "pair_skew"))
        self.assertEqual((data["reason"]["budget_ps"], clock["reason"]["budget_ps"], pair["reason"]["budget_ps"]), (4.25, 85.0, 1.7))
        self.assertIn("AN211622", data["reason"]["source"])

    def test_a_quad_spi_flash_is_found_by_the_pins_of_the_part(self):
        # the configuration flash of an FPGA as the benchmark's cynthion names its nets: nothing says SPI
        wired = [f"/Flash/{name}" for name in ("IO0", "IO1", "IO2", "IO3", "FPGA_FLASH_CLK", "~{CS}")]
        pins = ["DI(IO0)", "DO(IO1)", "IO2", "IO3", "CLK", "~{CS}", "VCC", "GND"]
        supplies = {"nets": {"/GND": {"class": "gnd"}, "/VCC": {"class": "power_rail"}}}
        board = parts_board({"U7": wired + ["/VCC", "/GND"], "IC1": wired + ["/VCC", "/GND"]}, "flash", functions={"U7": pins})
        found = found_on(board, classes=supplies)
        self.assertEqual(sorted(found), ["group qspi U7"])
        flash = found["group qspi U7"]
        self.assertEqual((flash["interface"], flash["kind"], flash["base"], sorted(flash["nets"])),
                         ("qspi", "group_skew", "/Flash/FPGA_FLASH_CLK", sorted(wired[:5])))       # B-414: the select is no member
        self.assertEqual(flash["left_out"], [{"net": "/Flash/~{CS}", "why": SELECT_SAID}])
        self.assertEqual((flash["tolerance_mm"], flash["reason"]["budget_ps"], flash["rule"]), (7.06, 50.0, True))   # 50 ps / 7.076 ps/mm
        self.assertIn("the pins of U7", flash["found_by"])
        self.assertIn("IC1", flash["found_by"])
        # IO2 and IO3 on a pull-up alone: a plain SPI flash - no bus of four lines, no group
        plain = parts_board({"U7": wired + ["/VCC", "/GND"], "IC1": wired[:2] + wired[4:] + ["/VCC", "/GND"],
                             "R1": [wired[2], "/VCC"], "R2": [wired[3], "/VCC"]}, "flash_plain", functions={"U7": pins})
        self.assertEqual(found_on(plain, classes=supplies), {})
        # and the same nets on a part whose pins say nothing: nothing is found
        self.assertEqual(found_on(parts_board({"U7": wired + ["/VCC", "/GND"], "IC1": wired + ["/VCC", "/GND"]}, "flash_mute"),
                                  classes=supplies), {})

    def test_pci_on_an_add_in_card_is_a_window_per_signal_and_no_match_between_them(self):
        bus = ([f"/bus/P_AD{number}" for number in range(32)] + [f"/bus/P_C{{slash}}BE{number}#" for number in range(4)]
               + [f"/bus/P_{name}" for name in ("FRAME#", "IRDY#", "TRDY#", "DEVSEL#", "STOP#", "PAR", "IDSEL", "REQ#", "GNT#", "PERR#",
                                               "SERR#", "LOCK#")])
        own = ["/bus/P_CLK", "/bus/P_RST#", "/bus/P_INTA#"]                         # system and interrupt pins: not under the 1.5 inches
        parts = {"J1": bus + own, "U1": bus + own}
        card = {"parts": {"J1": {"class": "connector"}, "U1": {"class": "mcu"}}}
        found = found_on(parts_board(parts, "pci"), classes=card)
        self.assertEqual(sorted(found), ["length pci /bus/P", "length pci_clock /bus/P_CLK"])
        limit, clock = found["length pci /bus/P"], found["length pci_clock /bus/P_CLK"]
        self.assertEqual((limit["kind"], limit["interface"], len(limit["nets"]), limit["window_mm"], limit["tolerance_mm"], limit["rule"]),
                         ("length", "pci", 48, {"min": None, "max": 38.1}, None, True))
        self.assertEqual(sorted(limit["nets"]), sorted(bus))
        self.assertEqual((clock["nets"], clock["window_mm"], clock["rule"]), (["/bus/P_CLK"], {"min": 60.96, "max": 66.04}, True))
        # 1.5 inches and +/- 0.1 inch in time, on the slowest layer of this board (7.076 ps/mm inside)
        self.assertEqual((limit["reason"]["budget_ps"], limit["reason"]["delay_ps_per_mm"], limit["reason"]["basis"]),
                         (round(38.1 * INSIDE, 1), INSIDE, "interface"))
        self.assertEqual(clock["reason"]["budget_ps"], round(2.54 * INSIDE, 1))
        for group in (limit, clock):
            self.assertIn("4.4.3.1", group["reason"]["source"])
            self.assertIn("J1", group["reason"]["said"])
            self.assertIn("its signal set: 32 address / data lines", group["found_by"])
        text, names, skipped = rules_text(list(found.values()))
        self.assertEqual((sorted(names), skipped), (["pcbx length pci /bus/P", "pcbx length pci_clock /bus/P_CLK"], []))
        self.assertIn("\t(constraint length (max 38.1mm)))", text)
        self.assertIn("\t(constraint length (min 60.96mm) (max 66.04mm)))", text)
        self.assertIn("A.NetName == '/bus/P_C{slash}BE0#'", text)                    # the name as the board's file has it
        # the limits are those of a CARD: no connector, no PCI groups; and eight AD lines are no PCI bus
        self.assertEqual(found_on(parts_board(parts, "pci_no_card"), classes={"parts": {"J1": {"class": "mcu"}, "U1": {"class": "mcu"}}}), {})
        few = [net for net in bus if "_AD" not in net or int(net.rsplit("AD", 1)[1]) < 8] + own
        self.assertEqual(found_on(parts_board({"J1": few, "U1": few}, "pci_few"), classes=card), {})


class Mended(unittest.TestCase):
    """B-404 - what the CHECKER's list of all 39 boards showed (thunderscope, ulx4m, buspirate5, public_devobordo,
    hackrf_one): each case wires and names its nets as that board does. No KiCad."""

    LANE = (["/FPGA/GT_TX0_P", "/FPGA/GT_TX0_N"], ["/SLOT/LINK3_P", "/SLOT/LINK3_N"])      # (names no registry names: C-617)

    def lane_parts(self) -> dict:
        """thunderscope: a transceiver lane of the FPGA behind its blocking capacitors goes on to the card's edge."""
        fpga, edge = self.LANE
        return {"U1": fpga + ["/A", "/B", "/C"], "P1": edge + ["/D", "/E", "/F"], "C31": [fpga[0], edge[0]], "C32": [fpga[1], edge[1]]}

    def test_a_lane_cut_by_series_parts_is_two_legs_that_name_each_other(self):
        fpga, edge = self.LANE
        board = parts_board(self.lane_parts(), "lane")
        left = []
        found = groups(None, {}, {"nets": {}}, board=board, unnamed=left)
        self.assertEqual(found, [])                               # nothing names what the lane is: no group, no rule
        self.assertEqual([entry["nets"] for entry in left], [fpga, edge])     # ... and each leg is seen (before B-404: neither)
        self.assertEqual(sorted(left[0]), ["found_by", "lane", "nets", "said"])
        self.assertEqual(left[0]["lane"], {"cut_by": ["C31", "C32"], "other_legs": [edge]})
        self.assertEqual(left[1]["lane"], {"cut_by": ["C31", "C32"], "other_legs": [fpga]})
        self.assertIn("on 1 common part(s) (U1); each line goes on through a part of its own (C31, C32) as "
                      "/SLOT/LINK3_P / /SLOT/LINK3_N: a lane cut by series parts", left[0]["found_by"])
        for entry in left:
            self.assertIn("NO GROUP", entry["said"])
            self.assertIn("the skew of a lane is the sum over its legs", entry["said"])
        self.assertIn("goes on behind C31, C32 as /SLOT/LINK3_P / /SLOT/LINK3_N", left[0]["said"])
        self.assertEqual(unnamed_pairs(None, {}, {"nets": {}}, board=board), left)

    def test_the_command_says_that_a_pair_is_one_leg_of_a_lane(self):
        from pcbx.tune import cli
        left = unnamed_pairs(None, {}, {"nets": {}}, board=parts_board(self.lane_parts(), "lane_said"))
        said = cli._unnamed_said(left + [{"nets": ["/X_P", "/X_N"], "found_by": "", "said": ""}])
        self.assertEqual(said[0], "/FPGA/GT_TX0_P / /FPGA/GT_TX0_N: two nets that differ by their polarity alone (one leg of a lane: "
                                  "it goes on behind C31, C32 as /SLOT/LINK3_P / /SLOT/LINK3_N), but nothing names their interface - "
                                  "no group, no rule (name it in the board's knowledge file to make it one)")
        self.assertEqual(said[2], "/X_P / /X_N: two nets that differ by their polarity alone, but nothing names their interface - "
                                  "no group, no rule (name it in the board's knowledge file to make it one)")      # as it always was

    def test_a_lane_that_forks_names_both_legs_and_one_that_is_crossed_keeps_p_first(self):
        lane, edge, socket = ["/GT_TX0_P", "/GT_TX0_N"], ["/EDGE3_P", "/EDGE3_N"], ["/SOCKET3_P", "/SOCKET3_N"]
        board = parts_board({"U1": lane + ["/A", "/B", "/C"], "P1": edge + ["/D", "/E", "/F"], "J8": socket + ["/G", "/H", "/I"],
                             "C28": [lane[0], edge[0]], "C29": [lane[1], edge[1]],
                             # ... and to the socket the lane is crossed: its P line goes on as the socket's N
                             "C30": [lane[0], socket[1]], "C31": [lane[1], socket[0]]}, "fork")
        left = {entry["nets"][0]: entry for entry in unnamed_pairs(None, {}, {"nets": {}}, board=board)}
        self.assertEqual(sorted(left), ["/EDGE3_P", "/GT_TX0_P", "/SOCKET3_P"])
        self.assertEqual(left["/GT_TX0_P"]["lane"], {"cut_by": ["C28", "C29", "C30", "C31"], "other_legs": [edge, socket]})
        self.assertEqual(left["/SOCKET3_P"]["lane"], {"cut_by": ["C30", "C31"], "other_legs": [lane]})
        self.assertEqual(left["/EDGE3_P"]["lane"], {"cut_by": ["C28", "C29"], "other_legs": [lane]})

    def test_what_is_no_lane_is_not_listed(self):
        supplies = {"nets": {"/GND": {"class": "gnd"}}}
        board = parts_board({
            # an op-amp's two inputs: one common part, a resistor each - and nothing behind those is a pair
            "U2": ["Net-(U2A-+)", "Net-(U2A--)", "/OUT", "/GND", "/V+"],
            "R1": ["Net-(U2A-+)", "/IN_P"], "R2": ["Net-(U2A--)", "/REF_N"], "R3": ["Net-(U2A--)", "/OUT"],
            # two lines that go on through a buffer each: a part of five pads is no series part
            "U3": ["/X_P", "/X_N", "/K", "/L", "/M"], "U4": ["/X_P", "/Y_P", "/GND", "/N", "/O"], "U5": ["/X_N", "/Y_N", "/GND", "/Q", "/R"],
            "J1": ["/Y_P", "/Y_N", "/IN_P", "/REF_N", "/S"],
            # two nets of one pad each are no lines at all (ulx4m: /serdes/S_4_P, _N on the FPGA alone)
            "U6": ["/serdes/S_4_P", "/serdes/S_4_N", "/T", "/U", "/V"],
            # a line that ends on a coaxial connector (a signal pad, three ground pads): what stands behind it is ground
            "U7": ["/RF_P", "/RF_N", "/W", "/Y", "/Z"], "J2": ["/RF_P", "/GND", "/GND", "/GND"], "J3": ["/RF_N", "/GND", "/GND", "/GND"],
        }, "no_lane")
        self.assertEqual(unnamed_pairs(None, supplies, {"nets": {}}, board=board), [])
        self.assertEqual(unnamed_pairs(None, {}, {"nets": {}}, board=board), [])       # ... also where nothing says what ground is
        self.assertEqual(groups(None, supplies, {"nets": {}}, board=board), [])

    def test_a_leg_that_ends_on_two_connectors_is_named_by_the_leg_before_it(self):
        # each line through a 0 ohm link to a connector of its own: the far leg shares no part - it is no pair of its own
        near, far = ["/SYNC_P", "/SYNC_N"], ["/COAX_P", "/COAX_N"]
        board = parts_board({"U1": near + ["/A", "/B", "/C"], "R1": [near[0], far[0]], "R2": [near[1], far[1]],
                             "J1": [far[0], "/GND", "/GND", "/GND"], "J2": [far[1], "/GND", "/GND", "/GND"]}, "coax")
        left = unnamed_pairs(None, {"nets": {"/GND": {"class": "gnd"}}}, {"nets": {}}, board=board)
        self.assertEqual([entry["nets"] for entry in left], [near])
        self.assertEqual(left[0]["lane"], {"cut_by": ["R1", "R2"], "other_legs": [far]})

    def test_the_owners_word_on_one_leg_names_the_lane_and_the_other_leg_takes_it(self):
        # B-415: the owner's word on ONE leg names the lane, whatever pair interface it is - the other leg takes it and
        # the two share its budget (until B-415: the named leg alone, with the whole 0.12 mm, and the other unnamed)
        fpga, edge = self.LANE
        TMP.mkdir(parents=True, exist_ok=True)
        word = TMP / "lane.pcbx.yaml"
        word.write_text("tune:\n  interfaces:\n    /FPGA/GT_TX0_P: usb3\n", encoding="utf-8")
        left = []
        found = groups(None, {"user_file": str(word)}, {"nets": {}}, board=parts_board(self.lane_parts(), "lane_owner"), unnamed=left)
        self.assertEqual([(group["id"], group["interface"], group["tolerance_mm"]) for group in found],
                         [("pair /FPGA/GT_TX0_P /FPGA/GT_TX0_N", "usb3", 0.06), ("pair /SLOT/LINK3_P /SLOT/LINK3_N", "usb3", 0.06)])
        named, taken = found
        self.assertEqual(named["lane"], {"cut_by": ["C31", "C32"], "other_legs": [edge]})      # it still says what goes on behind it
        self.assertEqual(taken["lane"], {"cut_by": ["C31", "C32"], "other_legs": [fpga]})
        self.assertIn("the owner's word", named["reason"]["said"])
        self.assertIn("a leg of the lane /FPGA/GT_TX0_P / /FPGA/GT_TX0_N (USB 3.x SuperSpeed pair)", taken["found_by"])
        self.assertNotIn("the owner's word", taken["reason"]["said"])         # (the leg he named says it; this one took the name)
        for group in found:                                       # 0.85 ps for the lane, half of it for each of its two legs
            reason = group["reason"]
            self.assertEqual((reason["budget_ps"], reason["lane_budget_ps"], reason["legs"]), (0.425, 0.85, 2))
        self.assertEqual(left, [])                                # no leg of a named lane is left unnamed

    def test_a_numbered_data_lane_is_a_pair_by_its_name_and_of_no_bus_its_name_says(self):
        # as ulx4m's DSI1_D3 stands (each line through a resistor of its own to the FPGA - the nets behind are no pair
        # by name) and as its CAM0_D0 does (from the socket to the FPGA): before B-404 both had USB's 3 mm. The names
        # here say no bus (C-617 names DSI and a camera port: class Lanes)
        lanes = ["LINK1_D3_P", "LINK1_D3_N", "LINK0_C_P", "LINK0_C_N", "PIX0_D0_P", "PIX0_D0_N", "/USB/UP_D1+", "/USB/UP_D1-"]
        board = parts_board({"J2": lanes + ["/A"],
                             "R23": ["LINK1_D3_P", "Net-(U1B-PT119A)"], "R35": ["LINK1_D3_N", "Net-(U1B-PT119B)"],
                             "R26": ["LINK0_C_P", "Net-(U1B-GR_PCLK1_0)"], "R38": ["LINK0_C_N", "Net-(U1B-GR_PCLK1_1)"],
                             "R1": ["/USB/UP_D1+", "/HUB_A"], "R2": ["/USB/UP_D1-", "/HUB_B"],
                             "U1": ["PIX0_D0_P", "PIX0_D0_N", "Net-(U1B-PT119A)", "Net-(U1B-PT119B)", "Net-(U1B-GR_PCLK1_0)",
                                    "Net-(U1B-GR_PCLK1_1)", "/HUB_A", "/HUB_B"]}, "numbered")
        left = []
        found = groups(None, {}, {"nets": {}}, board=board, unnamed=left)
        self.assertEqual([(group["id"], group["interface"]) for group in found], [("pair /USB/UP_D1+ /USB/UP_D1-", "usb2")])
        self.assertEqual([entry["nets"] for entry in left], [["LINK1_D3_P", "LINK1_D3_N"], ["PIX0_D0_P", "PIX0_D0_N"]])
        for entry in left:
            self.assertIn("a numbered data lane", entry["found_by"])
            self.assertNotIn("lane", entry)                       # (the clock lane LINK0_C says nothing by its name: not seen)
        self.assertIn("on 1 common part(s)", left[0]["found_by"])
        self.assertIn("on 2 common part(s)", left[1]["found_by"])

    def test_a_line_that_switches_a_pull_resistor_is_no_pair(self):
        # ulx4m: USB_FPGA_PULL_D+ / _D-, an FPGA pin to two diodes each; v1's classification calls them a usb pair
        data, pull = ["USB_FPGA_D+", "USB_FPGA_D-"], ["USB_FPGA_PULL_D+", "USB_FPGA_PULL_D-"]
        parts = {"U1": data + pull + ["/A"], "J1": data + ["/B", "/C", "/D"],
                 "D10": [pull[0], data[0]], "D11": [pull[0], "/E"], "D12": [pull[1], data[1]], "D13": [pull[1], "/F"]}
        classified = {"pairs": [{"p": pull[0], "n": pull[1], "kind": "usb"}, {"p": data[0], "n": data[1], "kind": "usb"}]}
        for name, classes in (("pull_classified", classified), ("pull_names", {})):
            left = []
            found = groups(None, classes, {"nets": {}}, board=parts_board(parts, name), unnamed=left)
            self.assertEqual([(group["id"], group["interface"]) for group in found], [("pair USB_FPGA_D+ USB_FPGA_D-", "usb2")], name)
            self.assertEqual(left, [], name)                      # ... and it is not listed as a pair nobody names either

    def test_rgmii_has_four_data_lines_and_a_clock_that_runs_with_them(self):
        def bus(data_lines: int) -> list:
            return ["/ETH/RGMII_TXC", "/ETH/RGMII_TX_CTL"] + [f"/ETH/RGMII_TXD{number}" for number in range(data_lines)]

        four = bus(4)
        found = found_on(parts_board({"U1": four, "U4": four}, "rgmii"), classes={})
        self.assertEqual(sorted(found), ["group rgmii /ETH/RGMII_TX"])
        self.assertEqual((found["group rgmii /ETH/RGMII_TX"]["base"], len(found["group rgmii /ETH/RGMII_TX"]["nets"])),
                         ("/ETH/RGMII_TXC", 6))
        # two data lines are RMII, whatever the socket calls its nets (ulx4m: RGMII_TXD0, RGMII_TXD1 on a LAN8720A)
        two = bus(2)
        self.assertEqual(found_on(parts_board({"U1": two, "U4": two}, "rmii"), classes={}), {})
        # a clock that ends elsewhere belongs to another circuit
        elsewhere = parts_board({"U1": four, "U4": four[1:] + ["/A"], "U9": [four[0], "/B", "/C", "/D", "/E"]}, "rgmii_clock")
        self.assertEqual(found_on(elsewhere, classes={}), {})
        # a source resistor in every line: the line goes on as another net, and ends on the PHY all the same
        behind = [f"Net-(R{number + 1}-Pad2)" for number in range(6)]
        series = {"U1": four, "U4": behind}
        series.update({f"R{number + 1}": [four[number], behind[number]] for number in range(6)})
        self.assertEqual(sorted(found_on(parts_board(series, "rgmii_series"), classes={})), ["group rgmii /ETH/RGMII_TX"])
        # ... and through a resistor network of four (eight pads) where the classification names it one: its pads alone do not say
        network = {"U1": four, "U4": behind, "R1": [four[0], behind[0]], "R2": [four[1], behind[1]], "RN1": four[2:] + behind[2:]}
        named = {"parts": {"RN1": {"class": "resistor_network"}, "U1": {"class": "mcu"}, "U4": {"class": "transceiver"}}}
        self.assertEqual(sorted(found_on(parts_board(network, "rgmii_network"), classes=named)), ["group rgmii /ETH/RGMII_TX"])
        self.assertEqual(found_on(parts_board(network, "rgmii_network_unknown"), classes={}), {})

    def test_a_quad_spi_flash_by_kicads_markup_by_its_family_and_by_the_rp2040s_names(self):
        supplies = {"nets": {"GND": {"class": "gnd"}, "+3V3": {"class": "power_rail"}}}
        rp2040 = ["QSPI_SS", "QSPI_SD1", "QSPI_SD2", "GND", "QSPI_SD0", "QSPI_SCLK", "QSPI_SD3", "+3V3"]     # the flash's pads 1 to 8
        six = sorted(net for net in rp2040 if net.startswith("QSPI"))
        five = [net for net in six if net != "QSPI_SS"]         # B-414: the select is no member of the match - `left_out`
        mcu = {"U1": six + ["GND", "+3V3"]}
        # public_devobordo's U3: the pin names in KiCad's markup
        marked = ["~{CS}", "DO/IO_{1}", "~{WP}/IO_{2}", "GND", "DI/IO_{0}", "CLK", "~{HOLD}/~{RESET}/IO_{3}", "VCC"]
        found = found_on(parts_board({**mcu, "U3": rp2040}, "flash_markup", functions={"U3": marked}, values={"U3": "W25Q16JVZPIQ TR"}),
                         classes=supplies)
        self.assertEqual(sorted(found), ["group qspi U3"])        # found by its pins: it keeps the part's name, not /QSPI
        self.assertEqual((found["group qspi U3"]["base"], sorted(found["group qspi U3"]["nets"])), ("QSPI_SCLK", five))
        self.assertEqual([entry["net"] for entry in found["group qspi U3"]["left_out"]], ["QSPI_SS"])
        self.assertIn("the four lines IO0 to IO3", found["group qspi U3"]["found_by"])
        # buspirate5's U102: CS, DO, WP, DI, CLK, HOLD - and a value that says the family has four lines
        plain = ["CS", "DO", "WP", "VSS", "DI", "CLK", "HOLD", "VCC"]
        found = found_on(parts_board({**mcu, "U102": rp2040}, "flash_family", functions={"U102": plain}, values={"U102": "W25Q128JVSIQ"}),
                         classes=supplies)
        self.assertEqual(sorted(found), ["group qspi U102"])
        self.assertEqual((sorted(found["group qspi U102"]["nets"]), [entry["net"] for entry in found["group qspi U102"]["left_out"]]),
                         (five, ["QSPI_SS"]))
        self.assertIn("DI, DO, WP and HOLD of a flash whose value says it has four", found["group qspi U102"]["found_by"])
        # the same pins on a part whose value says nothing: the RP2040's own net names say Quad-SPI - asked after the pins
        found = found_on(parts_board({**mcu, "U102": rp2040}, "flash_names", functions={"U102": plain}), classes=supplies)
        self.assertEqual(sorted(found), ["group qspi /QSPI"])
        self.assertEqual((found["group qspi /QSPI"]["base"], found["group qspi /QSPI"]["nets"]),
                         ("QSPI_SCLK", ["QSPI_SCLK", "QSPI_SD0", "QSPI_SD1", "QSPI_SD2", "QSPI_SD3"]))
        self.assertEqual(found["group qspi /QSPI"]["left_out"], [{"net": "QSPI_SS", "why": SELECT_SAID}])      # by its name: SS
        self.assertIn("net names: 6 signals of Quad-SPI bus under /QSPI", found["group qspi /QSPI"]["found_by"])
        # royalblue54l_feather: the same flash on the board's GENERAL SPI bus (v1 calls the bus SPI, a header shares it), its
        # IO2 and IO3 wired to the MCU beside - a part of that bus, no Quad-SPI group; the bus stays what v1 calls it
        feather = ["/nRF/~{CS}_FLASH", "/Connectors/SPI.MISO", "/nRF/D2_FLASH", "GND", "/Connectors/SPI.MOSI", "/Connectors/SPI.SCK",
                   "/nRF/D3_FLASH", "+3V3"]
        bus = ["/Connectors/SPI.SCK", "/Connectors/SPI.MOSI", "/Connectors/SPI.MISO"]
        parts = {"U1": sorted(net for net in feather if net.startswith("/")) + ["GND", "+3V3"], "J1": bus + ["GND", "+3V3", "/A"], "U4": feather}
        found = found_on(parts_board(parts, "flash_on_a_bus", functions={"U4": marked}, values={"U4": "W25Q16JVUXIQ"}),
                         classes={**supplies, "buses": {"SPI": bus}})
        self.assertEqual(sorted(found), ["group spi SPI"])
        self.assertIn("the flash U4 (W25Q16JVUXIQ) is wired with all its four lines and stands on the bus SPI - a general SPI bus",
                      found["group spi SPI"]["found_by"])      # the reader need not guess why this is no Quad-SPI group
        # ... and a bus v1 calls by a name of its own (hackrf_one's SPIFI) is the flash's own interface
        found = found_on(parts_board(parts, "flash_own_bus", functions={"U4": marked}, values={"U4": "W25Q16JVUXIQ"}),
                         classes={**supplies, "buses": {"SPIFI": bus}})
        self.assertEqual(sorted(found), ["group qspi U4"])

    def test_the_family_of_a_flash_decides_where_neither_pins_nor_nets_say_four_lines(self):
        supplies = {"nets": {"GND": {"class": "gnd"}, "+3V3": {"class": "power_rail"}}}
        # ulx4m's configuration flash: nets and pins of a plain SPI flash, every line with a pull-up, all six at the FPGA
        mute = ["/flash/FLASH_nCS", "/flash/FLASH_MISO", "/flash/FLASH_nWP", "GND", "/flash/FLASH_MOSI", "/flash/FLASH_SCK",
                "/flash/FLASH_nHOLD", "+3V3"]
        spi = ["~{CS}", "MISO", "~{WP}", "GND", "MOSI", "SCK", "~{HOLD}", "VCC"]
        six = sorted(net for net in mute if net.startswith("/flash"))
        parts = {"U1": six + ["GND", "+3V3"], "U3": mute}
        parts.update({f"R{number}": [net, "+3V3"] for number, net in enumerate(six)})
        found = found_on(parts_board(parts, "flash_fpga", functions={"U3": spi}, values={"U3": "IS25LP128F-JBLE"}), classes=supplies)
        self.assertEqual(sorted(found), ["group qspi U3"])
        self.assertEqual((found["group qspi U3"]["base"], sorted(found["group qspi U3"]["nets"])),
                         ("/flash/FLASH_SCK", [net for net in six if net != "/flash/FLASH_nCS"]))       # B-414: without its select
        self.assertEqual([entry["net"] for entry in found["group qspi U3"]["left_out"]], ["/flash/FLASH_nCS"])
        # the same part and pins with a value of no such family: nothing says it has four lines
        self.assertEqual(found_on(parts_board(parts, "flash_other", functions={"U3": spi}, values={"U3": "AT25DF041B"}), classes=supplies), {})
        # WP and HOLD on their pull-ups alone and not at the FPGA: a plain SPI flash, whatever its family can do
        plain = {"U1": [mute[0], mute[1], mute[4], mute[5], "GND", "+3V3"], "R2": [mute[2], "+3V3"], "R6": [mute[6], "+3V3"], "U3": mute}
        self.assertEqual(found_on(parts_board(plain, "flash_two_lines", functions={"U3": spi}, values={"U3": "IS25LP128F-JBLE"}),
                                  classes=supplies), {})
        # hackrf_one's SPIFI: v1's classification calls three of its nets an SPI bus - the flash by its pins is the whole of it
        wired = ["/mcu/SPIFI_CS", "/mcu/SPIFI_CIPO", "/mcu/SPIFI_SIO2", "GND", "/mcu/SPIFI_COPI", "/mcu/SPIFI_SCK", "/mcu/SPIFI_SIO3", "+3V3"]
        pins = ["CS", "DO", "WP", "GND", "DI", "CLK", "HOLD", "VCC"]
        classified = {**supplies, "buses": {"SPIFI": [wired[5], wired[4], wired[1]]}}
        parts = {"U23": sorted(net for net in wired if net.startswith("/mcu")) + ["GND", "+3V3"], "U20": wired}
        found = found_on(parts_board(parts, "spifi", functions={"U20": pins}, values={"U20": "W25Q80"}), classes=classified)
        self.assertEqual(sorted(found), ["group qspi U20"])       # ... and no second group over three of its nets
        self.assertEqual((len(found["group qspi U20"]["nets"]), [entry["net"] for entry in found["group qspi U20"]["left_out"]]),
                         (5, ["/mcu/SPIFI_CS"]))                # B-414: the clock and the four lines; the select is named beside them
        found = found_on(parts_board(parts, "spifi_plain", functions={"U20": pins}, values={"U20": "AT25SF081"}), classes=classified)
        self.assertEqual(sorted(found), ["group spi SPIFI"])      # a flash of no such family stays the SPI bus v1 calls it

    def test_kicads_markup_is_taken_out_of_a_pins_name(self):
        for name, plain in (("DI/IO_{0}", "DI/IO0"), ("~{WP}/IO_{2}", "WP/IO2"), ("~{HOLD}/~{RESET}/IO_{3}", "HOLD/RESET/IO3"),
                            ("~{IO_{2}}", "IO2"), ("CLK", "CLK"), ("V^{+}", "V+"), ("A_B", "A_B")):
            self.assertEqual(_unmarked(name), plain, name)


class Lanes(unittest.TestCase):
    """C-617 (D-068) - the registry's lanes: PCI Express, MIPI D-PHY, LVDS and FPD-Link, each named by its nets' own
    names or by the set it stands in, with its budget from the registry; a leg takes its lane's interface and each
    of the lane's legs its share of the budget. The boards are wired and named as thunderscope and ulx4m are; the
    slowest layer of this board has 7.076 ps/mm. No KiCad."""

    FPGA, EDGE = ["/FPGA/MGT_TX0_P", "/FPGA/MGT_TX0_N"], ["/PCIe_PER3_P", "/PCIe_PER3_N"]
    CLOCK, REFCLK = ["/MGT_CLK1_P", "/MGT_CLK1_N"], ["/PCIe_REFCLK_P", "/PCIe_REFCLK_N"]

    def card(self, name: str, fingers: bool):
        """A transceiver lane and its reference clock at the FPGA U1, behind blocking capacitors at P1 - the fingers of
        a card's edge (contacts on both sides) or a connector on one side."""
        parts = {"U1": self.FPGA + self.CLOCK + ["/A"], "P1": self.EDGE + self.REFCLK + ["/B", "/C", "/D", "/E"],
                 "C28": [self.FPGA[0], self.EDGE[0]], "C29": [self.FPGA[1], self.EDGE[1]],
                 "C44": [self.CLOCK[0], self.REFCLK[0]], "C45": [self.CLOCK[1], self.REFCLK[1]]}
        left = []
        found = groups(None, {}, {"nets": {}}, board=parts_board(parts, name, both_sides=("P1",) if fingers else ()), unnamed=left)
        return found, left

    def test_a_pcie_lane_in_two_legs_on_a_system_board(self):
        found, left = self.card("pcie_system", fingers=False)
        self.assertEqual([(group["id"], group["interface"], group["tolerance_mm"], group["rule"]) for group in found],
                         [("pair /FPGA/MGT_TX0_P /FPGA/MGT_TX0_N", "pcie", 0.06, True), ("pair /PCIe_PER3_P /PCIe_PER3_N", "pcie", 0.06, True)])
        leg, named = found
        self.assertIn("a leg of the lane /PCIe_PER3_P / /PCIe_PER3_N (PCI Express lane)", leg["found_by"])     # the leg takes the lane's name
        self.assertEqual((leg["lane"]["other_legs"], named["lane"]["other_legs"]), ([self.EDGE], [self.FPGA]))
        for group in found:                                       # 5 mil = 0.85 ps for the lane, half of it for each of its two legs
            reason = group["reason"]
            self.assertEqual((reason["budget_ps"], reason["lane_budget_ps"], reason["legs"], reason["calculated_mm"]), (0.425, 0.85, 2, 0.06))
            for words in ("each leg gets 0.85 ps / 2 = 0.425 ps", "sufficient, not necessary", "this board is no add-in card",
                          "the system board's figure", "no rule is written between lanes", "stagger add skew that no rule of nets sees"):
                self.assertIn(words, reason["said"], group["id"])
            self.assertIn("Card Electromechanical", reason["source"])
        # the 100 MHz reference clock is no lane: its two legs stay what B-404 made them - seen, named by nothing
        self.assertEqual([entry["nets"] for entry in left], [self.CLOCK, self.REFCLK])
        self.assertEqual(left[0]["lane"]["other_legs"], [self.REFCLK])

    def test_an_add_in_card_is_a_property_of_the_board(self):
        found, _left = self.card("pcie_card", fingers=True)       # the same nets; P1's contacts stand on both sides along the outline
        self.assertEqual([(group["interface"], group["tolerance_mm"], group["rule"]) for group in found], [("pcie", 0.03, True)] * 2)
        for group in found:                                       # 2.5 mil = 0.425 ps for the card's part of the lane, half a leg
            reason = group["reason"]
            self.assertEqual((reason["budget_ps"], reason["lane_budget_ps"], reason["legs"]), (0.2125, 0.425, 2))
            self.assertIn("this board is an ADD-IN CARD - a lane of it ends on the edge fingers P1", reason["said"])
            self.assertIn("the card's figure, not the system board's", reason["said"])

    def test_a_lane_of_one_leg_has_the_whole_budget_and_a_share_under_a_hundredth_is_no_rule(self):
        lane = ["PCIe_RX_P", "PCIe_RX_N"]
        board = parts_board({"U1": lane + ["/A", "/B", "/C"], "J2": lane + ["/D", "/E", "/F"]}, "pcie_one_leg")
        found = found_on(board, classes={})
        self.assertEqual([(group["id"], group["interface"], group["tolerance_mm"]) for group in found.values()],
                         [("pair PCIe_RX_P PCIe_RX_N", "pcie", 0.12)])
        reason = found["pair PCIe_RX_P PCIe_RX_N"]["reason"]
        self.assertEqual((reason["budget_ps"], "legs" in reason, "lane" in found["pair PCIe_RX_P PCIe_RX_N"]), (0.85, False, False))
        context = params.Context(board=board)
        tolerance, reason = _tolerance(board, {"nets": {}}, lane, "pcie", context, share=64)      # (no board has such a lane: the rule itself)
        self.assertEqual((tolerance, reason["too_small"], reason["legs"]), (0.0, True, 64))
        self.assertIn("under 0.01 mm - no rule can hold it", reason["said"])
        kept, old = _tolerance(board, {"nets": {}}, ["/A", "/B"], "usb3", context)                  # the older interfaces keep their floor
        self.assertEqual((kept, "too_small" in old), (0.12, False))

    def test_a_camera_port_is_found_by_its_lane_set_and_its_lanes_are_a_group(self):
        port = ["CAM0_C_P", "CAM0_C_N", "CAM0_D0_P", "CAM0_D0_N", "CAM0_D1_P", "CAM0_D1_N"]
        alone = ["CAM1_D0_P", "CAM1_D0_N"]                         # a data lane with no clock lane under its stem: no port
        left = []
        found = groups(None, {}, {"nets": {}}, board=parts_board({"J2": port + alone, "U1": port + alone}, "camera"), unnamed=left)
        self.assertEqual([(group["id"], group["interface"], group["tolerance_mm"]) for group in found],
                         [("pair CAM0_C_P CAM0_C_N", "mipi_dphy", 0.28), ("pair CAM0_D0_P CAM0_D0_N", "mipi_dphy", 0.28),
                          ("pair CAM0_D1_P CAM0_D1_N", "mipi_dphy", 0.28), ("group mipi_dphy_lanes /CAM0", "mipi_dphy_lanes", 1.13)])
        lanes = found[-1]
        self.assertEqual((lanes["kind"], lanes["base"], sorted(lanes["nets"]), lanes["reason"]["budget_ps"], lanes["rule"]),
                         ("group_skew", "CAM0_C_P", sorted(port), 8.0, True))
        # B-414: the budget of a port's lanes holds between ANY two of them - KiCad's skew is their rule, as it was
        self.assertEqual((lanes["compared"], compared_to_base(lanes)), ("longest", False))
        self.assertIn("the budget holds between ANY two of these nets", lanes["reason"]["said"])
        text, names, _skipped = rules_text([lanes], clocks={"CAM0_C_P": 20.0})
        self.assertEqual((names, text.count("(constraint skew (max 1.13mm))")), ([lanes["rule_name"]], 1))
        data = found[1]
        self.assertIn("the lane set of a camera port: a clock lane and 2 numbered data lane(s) under CAM0 - MIPI CSI-2 (ASSUMED", data["found_by"])
        self.assertNotIn("not of which bus", data["found_by"])
        self.assertEqual((data["reason"]["budget_ps"], "UG583" in data["reason"]["source"]), (2.0, True))
        self.assertEqual([entry["nets"] for entry in left], [alone])
        self.assertIn("a numbered data lane", left[0]["found_by"])

    def test_a_lane_that_goes_on_as_nets_no_name_pairs_says_so_and_its_port_has_no_lane_rule(self):
        # ulx4m's DSI0: each line through a resistor of its own to the FPGA, where the nets are called after its pins
        nets = ["DSI0_C_P", "DSI0_C_N", "DSI0_D0_P", "DSI0_D0_N"]
        behind = ["Net-(U1B-GR_PCLK1_0)", "Net-(U1B-GR_PCLK1_1)", "Net-(U1B-PT80A)", "Net-(U1B-PT80B)"]
        parts = {"J2": nets + ["/A"], "U1": behind + ["/B"], "R26": [nets[0], behind[0]], "R38": [nets[1], behind[1]],
                 "R25": [nets[2], behind[2]], "R37": [nets[3], behind[3]]}
        found = found_on(parts_board(parts, "dsi"), classes={})
        self.assertEqual([(name, group["interface"], group["tolerance_mm"], group["rule"]) for name, group in found.items()],
                         [("pair DSI0_C_P DSI0_C_N", "mipi_dphy", 0.28, True), ("pair DSI0_D0_P DSI0_D0_N", "mipi_dphy", 0.28, True)])
        data = found["pair DSI0_D0_P DSI0_D0_N"]
        self.assertIn("behind R25, R37 its lines go on as Net-(U1B-PT80A) / Net-(U1B-PT80B), which no name makes a pair", data["found_by"])
        for words in ("which KiCad takes for no pair: that part has no rule, and this leg keeps the whole budget",
                      "lane to lane no rule is written for /DSI0: its lanes are in legs"):
            self.assertIn(words, data["reason"]["said"])
        self.assertEqual((data["reason"]["budget_ps"], "legs" in data["reason"]), (2.0, False))

    def test_an_adcs_lvds_output_is_found_by_its_signal_set(self):
        # thunderscope's /ADC sheet: the bit clock, the frame clock and the data pairs of the HMCAD1520 - and its input clock
        names = ["LCLK", "FCLK", "D1A", "D1B", "ADC_CLK"]
        nets = [f"/ADC/{name}_{sign}" for name in names for sign in ("P", "N")]
        left = []
        found = groups(None, {}, {"nets": {}}, board=parts_board({"U7": nets, "U18": nets}, "adc"), unnamed=left)
        self.assertEqual([(group["id"], group["interface"], group["tolerance_mm"]) for group in found],
                         [("pair /ADC/D1A_P /ADC/D1A_N", "lvds", 4.23), ("pair /ADC/D1B_P /ADC/D1B_N", "lvds", 4.23),
                          ("pair /ADC/FCLK_P /ADC/FCLK_N", "lvds", 4.23), ("pair /ADC/LCLK_P /ADC/LCLK_N", "lvds", 4.23),
                          ("group lvds_lanes /ADC", "lvds_lanes", 4.23)])
        lanes = found[-1]
        self.assertEqual((lanes["base"], len(lanes["nets"]), lanes["reason"]["budget_ps"]), ("/ADC/LCLK_P", 8, 30.0))
        self.assertIn("its signal set: a bit clock LCLK, a frame clock FCLK and 2 data pairs under /ADC - the serial LVDS output of an ADC",
                      found[0]["found_by"])
        self.assertIn("SNLA302", found[0]["reason"]["source"])
        self.assertEqual([entry["nets"] for entry in left], [["/ADC/ADC_CLK_P", "/ADC/ADC_CLK_N"]])      # the ADC's own clock is none of them

    def test_two_names_on_one_lane_are_one_signal_and_the_tighter_name_bounds_both_legs(self):
        # ulx4m: FPDI_D0+ / - at the FPGA, behind C32 / C33 the HDMI socket's HDMI0_TX0_P / _N - one channel, one signal
        near, far = ["FPDI_D0+", "FPDI_D0-"], ["HDMI0_TX0_P", "HDMI0_TX0_N"]
        parts = {"U1": near + ["/A", "/B", "/C"], "J2": far + ["/D", "/E", "/F"], "C32": [near[0], far[0]], "C33": [near[1], far[1]]}
        found = found_on(parts_board(parts, "fpd"), classes={})
        self.assertEqual([(name, group["interface"], group["tolerance_mm"]) for name, group in found.items()],
                         [("pair FPDI_D0+ FPDI_D0-", "hdmi", 0.06), ("pair HDMI0_TX0_P HDMI0_TX0_N", "hdmi", 0.06)])
        first, second = found.values()
        for words in ("ONE CHANNEL, ONE SIGNAL: its lane's leg HDMI0_TX0_P / HDMI0_TX0_N is named HDMI / TMDS pair (0.85 ps), "
                      "this leg FPD-Link I / OpenLDI pair (100 ps)", "the tighter name bounds this leg too", "the owner's word"):
            self.assertIn(words, first["found_by"])
        self.assertNotIn("ONE CHANNEL", second["found_by"])           # the socket's leg is what it was
        for group, other in ((first, far), (second, near)):          # B-415: hdmi's budget is the LANE'S - half of it for each leg
            reason = group["reason"]
            self.assertEqual((reason["budget_ps"], reason["lane_budget_ps"], reason["legs"], group["lane"]["other_legs"]),
                             (0.425, 0.85, 2, [other]))
            self.assertIn("the lane has 2 legs in a row on this board and a rule of KiCad sees one: each leg gets 0.85 ps / 2 = 0.425 ps",
                          reason["said"])
            self.assertNotIn("whole budget", reason["said"])          # (until B-415: 0.12 mm on each leg, and said so)
        # the owner's word decides otherwise: the leg he names FPD-Link is FPD-Link, a lane interface with its share
        TMP.mkdir(parents=True, exist_ok=True)
        word = TMP / "fpd.pcbx.yaml"
        word.write_text("tune:\n  interfaces:\n    FPDI_D0+: fpd_link\n", encoding="utf-8")
        named = found_on(parts_board(parts, "fpd_owner"), classes={"user_file": str(word)})
        owned = named["pair FPDI_D0+ FPDI_D0-"]
        self.assertEqual((owned["interface"], owned["tolerance_mm"], owned["reason"]["legs"]), ("fpd_link", 7.06, 2))
        self.assertNotIn("ONE CHANNEL", owned["found_by"])
        self.assertEqual(named["pair HDMI0_TX0_P HDMI0_TX0_N"]["tolerance_mm"], 0.06)       # the socket's leg: hdmi, one leg of two

    def test_a_leg_of_an_older_interface_takes_its_lanes_name_and_each_leg_gets_its_share(self):
        # buspirate5: USB_P / USB_N at the controller, behind R202 / R203 the socket's USB_D+ / USB_D- (B-415; until then
        # the socket's leg alone was a group, with the whole 3 mm, and USB_P / USB_N stayed unnamed)
        near, far = ["USB_P", "USB_N"], ["USB_D+", "USB_D-"]
        parts = {"U1": near + ["/A", "/B", "/C"], "J1": far + ["/D", "/E", "/F"], "R202": [near[0], far[0]], "R203": [near[1], far[1]]}
        left = []
        found = groups(None, {}, {"nets": {}}, board=parts_board(parts, "usb_legs"), unnamed=left)
        self.assertEqual([(group["id"], group["interface"], group["tolerance_mm"]) for group in found],
                         [("pair USB_D+ USB_D-", "usb2", 1.5), ("pair USB_P USB_N", "usb2", 1.5)])
        socket, controller = found
        self.assertEqual((socket["lane"], controller["lane"]), ({"cut_by": ["R202", "R203"], "other_legs": [near]},
                                                                {"cut_by": ["R202", "R203"], "other_legs": [far]}))
        self.assertIn("a leg of the lane USB_D+ / USB_D- (USB 2.0 data pair)", controller["found_by"])       # rule 1: it takes the name
        self.assertNotIn("a leg of the lane", socket["found_by"])                                            # (the named leg is what it was)
        for group in found:                                       # rule 2: 25 ps for the lane, half of it for each leg ...
            reason = group["reason"]
            self.assertEqual((reason["budget_ps"], reason["lane_budget_ps"], reason["legs"], reason["calculated_mm"]), (12.5, 25.0, 2, 1.76))
            # ... and the owner's 3 mm are the lane's as well: 1.5 mm a leg, the smaller of the two
            self.assertEqual((reason["cap_mm"], reason["lane_cap_mm"]), (1.5, 3.0))
            for words in ("each leg gets 25 ps / 2 = 12.5 ps",
                          "the owner's knowledge limits the skew to 3 mm - of the lane: 3 mm / 2 legs = 1.5 mm a leg: the smaller of the two, 1.5 mm",
                          "the series parts' own pads and their stagger add skew that no rule of nets sees"):
                self.assertIn(words, reason["said"])
            self.assertNotIn("whole budget", reason["said"])
        self.assertEqual(left, [])                                # no leg of a named lane is left unnamed
        text, names, _skipped = rules_text(found)
        self.assertEqual((names, text.count("(constraint skew (max 1.5mm))")), (["pcbx skew USB_D+ USB_D-", "pcbx skew USB_P USB_N"], 2))
        # the classification's pairs are asked as well, and a leg on TWO common parts (a diode array beside the socket)
        parts["D9"] = far + ["/G"]
        classes = {"pairs": [{"p": far[0], "n": far[1], "kind": "usb"}]}
        again = found_on(parts_board(parts, "usb_legs_two"), classes=classes)
        self.assertEqual([(name, group["interface"], group["tolerance_mm"]) for name, group in again.items()],
                         [("pair USB_D+ USB_D-", "usb2", 1.5), ("pair USB_P USB_N", "usb2", 1.5)])
        self.assertEqual(again["pair USB_D+ USB_D-"]["lane"]["other_legs"], [near])
        self.assertIn("a lane cut by series parts", again["pair USB_D+ USB_D-"]["found_by"])

    def test_superspeed_pairs_before_and_behind_their_capacitors_share_the_five_mil(self):
        # system76_launch: the hub's /USB/CR_TX1+ / -, behind C1 / C2 the socket's /USB/CR_TX1D+ / - - both named by their
        # names. Until B-415 each leg had the whole 5 mil (0.85 ps): the lane's two legs together up to twice that
        hub, socket = ["/USB/CR_TX1+", "/USB/CR_TX1-"], ["/USB/CR_TX1D+", "/USB/CR_TX1D-"]
        parts = {"U1": hub + ["/A", "/B", "/C"], "J1": socket + ["/D", "/E", "/F"], "C1": [hub[0], socket[0]], "C2": [hub[1], socket[1]]}
        found = found_on(parts_board(parts, "superspeed"), classes={})
        self.assertEqual([(name, group["interface"], group["tolerance_mm"], group["rule"]) for name, group in found.items()],
                         [("pair /USB/CR_TX1+ /USB/CR_TX1-", "usb3", 0.06, True), ("pair /USB/CR_TX1D+ /USB/CR_TX1D-", "usb3", 0.06, True)])
        for group in found.values():
            reason = group["reason"]
            self.assertEqual((reason["budget_ps"], reason["lane_budget_ps"], reason["legs"], reason["cap_mm"], "lane_cap_mm" in reason),
                             (0.425, 0.85, 2, None, False))
            self.assertIn("the lane has 2 legs in a row on this board and a rule of KiCad sees one: each leg gets 0.85 ps / 2 = 0.425 ps - "
                          "every leg inside its share keeps the sum inside the budget (sufficient, not necessary)", reason["said"])
            self.assertNotIn("a leg of the lane", group["found_by"])          # each is named by its own name
        self.assertLessEqual(sum(group["tolerance_mm"] for group in found.values()), 0.12)       # the legs' sum: inside the lane's 0.12 mm
        # a pair of it that is ONE leg - no series part in its lines - has the whole budget, as it always had
        whole = found_on(parts_board({"U1": hub + ["/A"], "J1": hub + ["/B"]}, "superspeed_one_leg"), classes={})
        direct = whole["pair /USB/CR_TX1+ /USB/CR_TX1-"]
        self.assertEqual((direct["tolerance_mm"], direct["reason"]["budget_ps"], "legs" in direct["reason"], "lane" in direct),
                         (0.12, 0.85, False, False))
        # a leg BETWEEN two series parts (capacitor - this leg - 0 ohm link): three legs in a row, a third each
        between, far = ["/USB/SS_C_P", "/USB/SS_C_N"], ["/USB/CR_TX2D+", "/USB/CR_TX2D-"]
        near = ["/USB/CR_TX2+", "/USB/CR_TX2-"]
        three = found_on(parts_board({"U1": near + ["/A", "/B", "/C"], "J1": far + ["/D", "/E", "/F"],
                                      "C1": [near[0], between[0]], "C2": [near[1], between[1]],
                                      "R1": [between[0], far[0]], "R2": [between[1], far[1]]}, "superspeed_three"), classes={})
        self.assertEqual([(name, group["interface"], group["tolerance_mm"], group["reason"]["legs"]) for name, group in three.items()],
                         [("pair /USB/CR_TX2+ /USB/CR_TX2-", "usb3", 0.04, 3), ("pair /USB/CR_TX2D+ /USB/CR_TX2D-", "usb3", 0.04, 3),
                          ("pair /USB/SS_C_P /USB/SS_C_N", "usb3", 0.04, 3)])
        self.assertIn("a leg of the lane /USB/CR_TX2+ / /USB/CR_TX2- (USB 3.x SuperSpeed pair)", three["pair /USB/SS_C_P /USB/SS_C_N"]["found_by"])

    def test_the_owners_limits_of_a_full_speed_lane_are_shared_by_its_legs(self):
        # the owner's knowledge: a full-speed line at most 50 mm, its pair at most 3 mm apart - of the LINE from the pin to
        # the socket; a rule of KiCad sees the net of one leg, so each of n legs gets a part (sufficient, not necessary)
        near, far = ["USB_P", "USB_N"], ["USB_D+", "USB_D-"]
        parts = {"U1": near + ["/A", "/B", "/C"], "J1": far + ["/D", "/E", "/F"], "R202": [near[0], far[0]], "R203": [near[1], far[1]]}
        TMP.mkdir(parents=True, exist_ok=True)
        word = TMP / "full_speed.pcbx.yaml"
        word.write_text("tune:\n  interfaces:\n    USB_D+: usb2_fs\n", encoding="utf-8")
        found = found_on(parts_board(parts, "full_speed"), classes={"user_file": str(word)})
        self.assertEqual([(name, group["interface"], group["tolerance_mm"]) for name, group in found.items()],
                         [("pair USB_D+ USB_D-", "usb2_fs", 1.5), ("pair USB_P USB_N", "usb2_fs", 1.5), ("length USB_D+", "usb2_fs", None),
                          ("length USB_D-", "usb2_fs", None), ("length USB_N", "usb2_fs", None), ("length USB_P", "usb2_fs", None)])
        pair = found["pair USB_P USB_N"]                          # the leg the owner did not name took the lane's name
        self.assertIn("a leg of the lane USB_D+ / USB_D- (USB full-speed data pair)", pair["found_by"])
        self.assertEqual((pair["reason"]["budget_ps"], pair["reason"]["lane_budget_ps"], pair["reason"]["cap_mm"], pair["reason"]["lane_cap_mm"]),
                         (200.0, 400.0, 1.5, 3.0))
        for net in near + far:
            window = found[f"length {net}"]
            self.assertEqual((window["window_mm"], window["rule"]), ({"min": None, "max": 25.0}, True))
            reason = window["reason"]
            self.assertEqual((reason["cap_mm"], reason["lane_cap_mm"], reason["legs"]), (25.0, 50.0, 2))
            self.assertIn("the owner's knowledge limits each line to 50 mm - the line is a lane of 2 legs in a row on this board and a rule "
                          "of KiCad sees one: each leg gets 50 mm / 2 = 25 mm (rounded down to 0.01 mm) - every leg inside its share keeps "
                          "the line inside the limit (sufficient, not necessary)", reason["said"])
        text, _names, _skipped = rules_text(list(found.values()))
        self.assertEqual((text.count("(constraint length (max 25mm))"), text.count("(constraint skew (max 1.5mm))")), (4, 2))
        # three legs in a row: a third of each limit, rounded DOWN to 0.01 mm (50 / 3 = 16.66, 3 / 3 = 1)
        between = ["USB_C_P", "USB_C_N"]
        three = {"U1": near + ["/A", "/B", "/C"], "J1": far + ["/D", "/E", "/F"], "R1": [near[0], between[0]], "R2": [near[1], between[1]],
                 "L1": [between[0], far[0]], "L2": [between[1], far[1]]}
        found = found_on(parts_board(three, "full_speed_three"), classes={"user_file": str(word)})
        self.assertEqual({name: (group["tolerance_mm"], group["window_mm"]) for name, group in found.items() if "USB_C" in name},
                         {"pair USB_C_P USB_C_N": (1.0, None), "length USB_C_P": (None, {"min": None, "max": 16.66}),
                          "length USB_C_N": (None, {"min": None, "max": 16.66})})
        # one leg - no series part: the whole limits, as they always were (class Groups has the pair of the classification)
        whole = found_on(parts_board({"U1": far + ["/A"], "J1": far + ["/B"]}, "full_speed_one_leg"), classes={"user_file": str(word)})
        self.assertEqual((whole["pair USB_D+ USB_D-"]["tolerance_mm"], whole["length USB_D+"]["window_mm"], "legs" in whole["length USB_D+"]["reason"]),
                         (3.0, {"min": None, "max": 50.0}, False))

    def test_a_usb_pair_whose_lines_go_on_as_nets_no_name_pairs_is_one_leg_as_it_was(self):
        # what B-415 does NOT change: behind its resistors the pair goes on as Net-(U1-PA12) / Net-(U1-PA11), which no name
        # makes a pair - no lane is found, the pair keeps its whole budget, and (other than a lane interface) says nothing
        far, behind = ["USB_D+", "USB_D-"], ["Net-(U1-PA12)", "Net-(U1-PA11)"]
        parts = {"J1": far + ["/D", "/E", "/F"], "U1": behind + ["/A", "/B", "/C"], "R1": [far[0], behind[0]], "R2": [far[1], behind[1]]}
        left = []
        found = groups(None, {}, {"nets": {}}, board=parts_board(parts, "usb_goes_on"), unnamed=left)
        self.assertEqual([(group["id"], group["interface"], group["tolerance_mm"]) for group in found], [("pair USB_D+ USB_D-", "usb2", 3.0)])
        pair = found[0]
        self.assertEqual(("lane" in pair, "goes_on" in pair, "legs" in pair["reason"], pair["reason"]["cap_mm"]), (False, False, False, 3.0))
        self.assertEqual(left, [])

    def test_a_lane_cut_by_one_shared_part_is_two_legs_that_share_its_budget(self):
        # B-416: pin - ONE four-pad common-mode choke - socket. Both lines of the pair stand on the choke, and a part both
        # lines stand on was never passed: no lane was seen, each leg kept the whole budget (4.23 + 4.23 mm)
        near, far = ["LVDS_TX0_P", "LVDS_TX0_N"], ["LVDS_OUT0_P", "LVDS_OUT0_N"]
        ends = {"U1": near + ["/A", "/B", "/C"], "J1": far + ["/D", "/E", "/F"]}
        shared = found_on(parts_board({**ends, "L1": [near[0], far[0], near[1], far[1]]}, "shared_choke"), classes={})
        apart = found_on(parts_board({**ends, "L1": [near[0], far[0]], "L2": [near[1], far[1]]}, "two_ferrites"), classes={})

        def figures(found):
            return [(name, group["interface"], group["tolerance_mm"], group["reason"]["legs"], group["reason"]["budget_ps"])
                    for name, group in found.items()]

        self.assertEqual(figures(shared), [("pair LVDS_OUT0_P LVDS_OUT0_N", "lvds", 2.11, 2, 15.0),
                                           ("pair LVDS_TX0_P LVDS_TX0_N", "lvds", 2.11, 2, 15.0)])
        self.assertEqual(figures(shared), figures(apart))                # ... exactly as two series parts of their own give
        socket, chip = shared.values()
        self.assertEqual(socket["lane"], {"cut_by": ["L1"], "other_legs": [near], "shared": ["L1"]})
        self.assertEqual(chip["lane"], {"cut_by": ["L1"], "other_legs": [far], "shared": ["L1"]})       # (each leg named ONCE)
        self.assertIn("on 2 common part(s) (L1, U1); both lines go on through ONE part they share (L1) as LVDS_OUT0_P / LVDS_OUT0_N: "
                      "a lane cut by a series part of both its lines", chip["found_by"])
        own = apart["pair LVDS_TX0_P LVDS_TX0_N"]                         # a lane cut by parts of its lines' own is what it was
        self.assertEqual(own["lane"], {"cut_by": ["L1", "L2"], "other_legs": [far]})
        self.assertIn("each line goes on through a part of its own (L1, L2) as LVDS_OUT0_P / LVDS_OUT0_N: a lane cut by series parts",
                      own["found_by"])
        # a USB pair: the owner's 3 mm are the LINE's - 1.5 mm a leg, where each leg had 3
        near, far = ["USB_DP", "USB_DM"], ["USB_CONN_D+", "USB_CONN_D-"]
        usb = found_on(parts_board({"U1": near + ["/A", "/B", "/C"], "J1": far + ["/D", "/E", "/F"],
                                    "L1": [near[0], far[0], near[1], far[1]]}, "usb_choke"), classes={})
        self.assertEqual([(name, group["interface"], group["tolerance_mm"], group["reason"]["lane_cap_mm"]) for name, group in usb.items()],
                         [("pair USB_CONN_D+ USB_CONN_D-", "usb2", 1.5, 3.0), ("pair USB_DP USB_DM", "usb2", 1.5, 3.0)])

    def test_the_leg_behind_a_shared_part_takes_its_lanes_name_and_two_legs_nothing_names_say_their_lane(self):
        near, far = ["/MCU_P", "/MCU_N"], ["USB_D+", "USB_D-"]
        parts = {"U1": near + ["/A", "/B", "/C"], "J1": far + ["/D", "/E", "/F"], "L1": [near[0], far[0], near[1], far[1]]}
        left = []
        found = groups(None, {}, {"nets": {}}, board=parts_board(parts, "choke_unnamed"), unnamed=left)
        self.assertEqual([(group["id"], group["interface"], group["tolerance_mm"]) for group in found],
                         [("pair /MCU_P /MCU_N", "usb2", 1.5), ("pair USB_D+ USB_D-", "usb2", 1.5)])
        self.assertEqual(found[0]["lane"], {"cut_by": ["L1"], "other_legs": [far], "shared": ["L1"]})
        self.assertIn("a leg of the lane USB_D+ / USB_D- (USB 2.0 data pair)", found[0]["found_by"])
        self.assertEqual(left, [])                                   # (until B-416: /MCU_P / /MCU_N unnamed, without a lane)
        # nothing names either leg: no group - and each leg says its lane, as legs behind parts of their own do (B-404)
        near, far = ["/X_P", "/X_N"], ["/Y_P", "/Y_N"]
        parts = {"U1": near + ["/A", "/B", "/C"], "J1": far + ["/D", "/E", "/F"], "RN1": [near[0], far[0], near[1], far[1]]}
        left = unnamed_pairs(None, {}, {"nets": {}}, board=parts_board(parts, "array_unnamed"))
        self.assertEqual([(entry["nets"], entry["lane"]) for entry in left],
                         [(near, {"cut_by": ["RN1"], "other_legs": [far], "shared": ["RN1"]}),
                          (far, {"cut_by": ["RN1"], "other_legs": [near], "shared": ["RN1"]})])
        # a lane interface that goes on behind ONE shared array as nets no name makes a pair says so (C-617's sentence)
        nets, behind = ["DSI0_D0_P", "DSI0_D0_N"], ["Net-(U1B-PT80A)", "Net-(U1B-PT80B)"]
        parts = {"J2": nets + ["DSI0_C_P", "DSI0_C_N", "/A"], "U1": behind + ["/B", "/C", "/D"],
                 "RN1": [nets[0], behind[0], nets[1], behind[1]]}
        data = found_on(parts_board(parts, "array_goes_on"), classes={})["pair DSI0_D0_P DSI0_D0_N"]
        self.assertIn("behind RN1 its lines go on as Net-(U1B-PT80A) / Net-(U1B-PT80B), which no name makes a pair", data["found_by"])
        self.assertEqual((data["tolerance_mm"], "legs" in data["reason"], "lane" in data), (0.28, False, False))

    def test_what_both_lines_of_a_pair_stand_on_and_is_no_way_on(self):
        pair = ["USB_D+", "USB_D-"]
        supplies = {"nets": {"GND": {"class": "gnd"}, "VBUS": {"class": "power_rail"}}}
        # a termination ACROSS the pair and a four-pad protection part on it: nothing but the pair's own nets and supplies
        # lies behind them - no lane, the whole budget
        parts = {"U1": pair + ["/A", "/B", "/C"], "J1": pair + ["/D", "/E", "/F"], "R1": pair, "D1": pair + ["GND", "VBUS"]}
        for classes in (supplies, {}):                             # ... also where nothing says what ground is
            found = found_on(parts_board(parts, "across"), classes=classes)
            self.assertEqual([(name, group["tolerance_mm"], "lane" in group) for name, group in found.items()], [("pair USB_D+ USB_D-", 3.0, False)])
        # THE CHIP AND THE SOCKET STAY ENDS, however few pads they have: two pairs on a chip of four pads and a socket of
        # four pads meet on BOTH - neither part is in series between them (the fixture of class Names)
        nets = ["/USB/CR_TX1D+", "/USB/CR_TX1D-", "/USB/CR_D+", "/USB/CR_D-"]
        found = found_on(parts_board({"U1": nets, "J1": nets}, "two_ends"), classes={})
        self.assertEqual([(name, group["tolerance_mm"], "lane" in group) for name, group in found.items()],
                         [("pair /USB/CR_D+ /USB/CR_D-", 3.0, False), ("pair /USB/CR_TX1D+ /USB/CR_TX1D-", 0.12, False)])
        # a four-pin connector with the pairs of two chips: an END where the classification calls it a connector - and
        # where it names no part the pad count alone decides, as for a part of a line's own
        one, two = ["/A_TX+", "/A_TX-"], ["/B_RX+", "/B_RX-"]
        parts = {"U1": one + ["/A", "/B", "/C"], "U2": two + ["/D", "/E", "/F"], "J1": [one[0], one[1], two[0], two[1]]}
        said = {"parts": {"J1": {"class": "connector"}, "U1": {"class": "mcu"}, "U2": {"class": "mcu"}}}
        left = unnamed_pairs(None, said, {"nets": {}}, board=parts_board(parts, "four_pin"))
        self.assertEqual([(entry["nets"], "lane" in entry) for entry in left], [(one, False), (two, False)])
        left = unnamed_pairs(None, {}, {"nets": {}}, board=parts_board(parts, "four_pin_unsaid"))
        self.assertEqual([(entry["nets"], entry.get("lane", {}).get("shared")) for entry in left], [(one, ["J1"]), (two, ["J1"])])
        # ... an IC the classification names is an end as well - but no protection array: wired flow-through it is a joint
        near, far = ["USB_DP", "USB_DM"], ["USB_CONN_D+", "USB_CONN_D-"]
        parts = {"U1": near + ["/A", "/B", "/C"], "J1": far + ["/D", "/E", "/F"], "U9": [near[0], far[0], near[1], far[1]]}
        for kind, lane in (("logic", False), ("protection", True)):
            found = found_on(parts_board(parts, "four_pads_" + kind), classes={"parts": {"U9": {"class": kind}}})
            self.assertEqual([(name, "lane" in group) for name, group in found.items()],
                             [("pair USB_CONN_D+ USB_CONN_D-", lane), ("pair USB_DP USB_DM", lane)], kind)

    def test_the_shared_parts_of_the_benchmarks_boards_are_joints_and_its_shunt_arrays_are_none(self):
        """CHECKER-2's reading of the 39 route inputs (2026-12-09 01:49; work/CHECKER-2/verify/f4_shared_parts.json): ten
        lane cuts by a shared part on three boards - and three shunt arrays that look like one by their pads."""
        supplies = {"nets": {name: {"class": kind} for name, kind in (("GND", "gnd"), ("VBUS", "power_rail"), ("+5V", "power_rail"),
                                                                       ("/USB/AL_VBUS", "power_rail"))}}

        def chip(nets):
            return nets + ["/A", "/B", "/C", "/D", "/E"]

        def said(found):
            return [(name, group["interface"], group["tolerance_mm"], group["reason"].get("legs"), (group.get("lane") or {}).get("shared"))
                    for name, group in found.items()]

        # cynthion FL1 (Murata DLM0NS, four pads): the AUX PHY's pair - choke - the AUX socket's pair
        phy, port = ["/AUX Port/AUX PHY/PHY_D+", "/AUX Port/AUX PHY/PHY_D-"], ["/AUX Port/AUX_D+", "/AUX Port/AUX_D-"]
        found = found_on(parts_board({"U11": chip(phy), "J1": chip(port), "FL1": [phy[0], port[0], phy[1], port[1]]}, "cynthion_fl1"), classes={})
        self.assertEqual(said(found), [("pair /AUX Port/AUX PHY/PHY_D+ /AUX Port/AUX PHY/PHY_D-", "usb2", 1.5, 2, ["FL1"]),
                                       ("pair /AUX Port/AUX_D+ /AUX Port/AUX_D-", "usb2", 1.5, 2, ["FL1"])])
        # FL2 and FL4: the TARGET PHY's pair stands on TWO chokes - a fork, its trunk and one branch in a row
        phy = ["/TARGET Port/TARGET PHY/PHY_D+", "/TARGET Port/TARGET PHY/PHY_D-"]
        a, c = ["/TARGET Port/TARGET_A_D+", "/TARGET Port/TARGET_A_D-"], ["/TARGET Port/TARGET_C_D+", "/TARGET Port/TARGET_C_D-"]
        found = found_on(parts_board({"U9": chip(phy), "J2": chip(a), "J3": chip(c), "FL2": [phy[0], a[0], phy[1], a[1]],
                                      "FL4": [phy[0], c[0], phy[1], c[1]]}, "cynthion_fork"), classes={})
        trunk = found["pair /TARGET Port/TARGET PHY/PHY_D+ /TARGET Port/TARGET PHY/PHY_D-"]
        self.assertEqual(trunk["lane"], {"cut_by": ["FL2", "FL4"], "other_legs": [a, c], "shared": ["FL2", "FL4"]})
        self.assertEqual([(entry[2], entry[3]) for entry in said(found)], [(1.5, 2)] * 3)
        self.assertIn("both lines go on through parts they share (FL2, FL4) as", trunk["found_by"])
        # FL3: behind the choke the nets are named after U16's pins - and crossed: the leg is the pair its names make
        phy, mux = ["/CONTROL Port/CONTROL PHY/PHY_D+", "/CONTROL Port/CONTROL PHY/PHY_D-"], ["Net-(U16-1D-)", "Net-(U16-1D+)"]
        found = found_on(parts_board({"U8": chip(phy), "U16": chip(mux), "FL3": [phy[0], mux[0], phy[1], mux[1]]}, "cynthion_fl3"), classes={})
        self.assertEqual(found["pair /CONTROL Port/CONTROL PHY/PHY_D+ /CONTROL Port/CONTROL PHY/PHY_D-"]["lane"],
                         {"cut_by": ["FL3"], "other_legs": [["Net-(U16-1D+)", "Net-(U16-1D-)"]], "shared": ["FL3"]})
        self.assertEqual(said(found)[1], ("pair Net-(U16-1D+) Net-(U16-1D-)", "usb2", 1.5, 2, ["FL3"]))
        # system76_launch U8: a USBLC6-2SC6 wired FLOW-THROUGH - six pads, two of them supply: the SIGNAL pads are counted
        hub, esd = ["/USB/AL_D+", "/USB/AL_D-"], ["/USB/AL_ESD_D+", "/USB/AL_ESD_D-"]
        parts = {"U2": chip(hub), "J3": chip(esd), "U8": [hub[0], "GND", hub[1], esd[1], "/USB/AL_VBUS", esd[0]]}
        found = found_on(parts_board(parts, "launch_u8"), classes=supplies)
        self.assertEqual(said(found), [("pair /USB/AL_D+ /USB/AL_D-", "usb2", 1.5, 2, ["U8"]), ("pair /USB/AL_ESD_D+ /USB/AL_ESD_D-", "usb2", 1.5, 2, ["U8"])])
        unsaid = found_on(parts_board(parts, "launch_u8_unsaid"), classes={})      # nothing says what a supply is: six pads, no joint
        self.assertEqual([(entry[2], entry[4]) for entry in said(unsaid)], [(3.0, None), (3.0, None)])
        # public_motormonster U2: socket - USBLC6 - series resistors - controller: THREE legs in a row, the owner's 3 mm
        # for the line - the part that cuts the lane is no end of it, six pads or not
        bus, data, mcu = ["DBUS+", "DBUS-"], ["D+", "D-"], ["/USB_DP", "/USB_DM"]
        parts = {"P1": chip(bus), "U2": [bus[0], "GND", bus[1], data[1], "+5V", data[0]], "R8": [data[0], mcu[0]], "R9": [data[1], mcu[1]],
                 "U3": chip(mcu)}
        found = found_on(parts_board(parts, "motormonster_u2"), classes=supplies)
        self.assertEqual(said(found), [("pair /USB_DP /USB_DM", "usb2", 1.0, 3, None), ("pair D+ D-", "usb2", 1.0, 3, ["U2"]),
                                       ("pair DBUS+ DBUS-", "usb2", 1.0, 3, ["U2"])])
        self.assertEqual(found["pair D+ D-"]["lane"], {"cut_by": ["R8", "R9", "U2"], "other_legs": [mcu, bus], "shared": ["U2"]})
        self.assertIn("each line goes on through a part of its own (R8, R9), and both through U2 which they share, as", found["pair D+ D-"]["found_by"])
        self.assertIn("a leg of the lane D+ / D- (USB 2.0 data pair)", found["pair DBUS+ DBUS-"]["found_by"])
        # THE SHUNT ARRAYS: olimex_esp32_poe TVS1 (ESDS314) stands on the Ethernet TX pair AND the RX pair - each line runs on
        # past it to the PHY and the socket by itself: no joint, with or without the supplies said
        td, rd = ["/TD+", "/TD-"], ["/RD+", "/RD-"]
        parts = {"U4": chip(td + rd), "LAN_CON1": chip(td + rd), "TVS1": [rd[0], "GND", td[0], td[1], rd[1]]}
        for classes in (supplies, {}):
            left = unnamed_pairs(None, classes, {"nets": {}}, board=parts_board(parts, "olimex_tvs1"))
            self.assertEqual([(entry["nets"], "lane" in entry) for entry in left], [(rd, False), (td, False)])
        # ... and lumenpnp_mobo U12 (SRV05-4): two of its four channels are not connected
        usb = ["/Microcontroller/USB_D+", "/Microcontroller/USB_D-"]
        parts = {"U5": chip(usb), "J10": chip(usb), "TP71": [usb[0]],
                 "U12": [usb[0], "GND", usb[1], "unconnected-(U12-Pad4)", "VBUS", "unconnected-(U12-Pad6)"]}
        found = found_on(parts_board(parts, "lumenpnp_u12"), classes=supplies)
        self.assertEqual(said(found), [("pair /Microcontroller/USB_D+ /Microcontroller/USB_D-", "usb2", 3.0, None, None)])

    def test_a_lane_of_three_legs_in_a_row_gives_each_a_third_and_finds_the_leg_between(self):
        # pin - blocking capacitor - A LEG BETWEEN - 0 ohm link - slot: the leg between hangs on no part its two lines share
        near, between = ["/FPGA/GT_TX0_P", "/FPGA/GT_TX0_N"], ["/FPGA/GT_TX0_C_P", "/FPGA/GT_TX0_C_N"]
        far = ["/SLOT/PCIE_TX0_P", "/SLOT/PCIE_TX0_N"]
        parts = {"U1": near + ["/A", "/B", "/C"], "J2": far + ["/D", "/E", "/F"],
                 "C1": [near[0], between[0]], "C2": [near[1], between[1]], "R1": [between[0], far[0]], "R2": [between[1], far[1]]}
        found = found_on(parts_board(parts, "three_legs"), classes={})
        self.assertEqual([(name, group["interface"], group["tolerance_mm"], group["reason"]["legs"]) for name, group in found.items()],
                         [("pair /FPGA/GT_TX0_C_P /FPGA/GT_TX0_C_N", "pcie", 0.04, 3), ("pair /FPGA/GT_TX0_P /FPGA/GT_TX0_N", "pcie", 0.04, 3),
                          ("pair /SLOT/PCIE_TX0_P /SLOT/PCIE_TX0_N", "pcie", 0.04, 3)])
        middle, first, last = found.values()
        self.assertIn("on 0 common part(s): a leg of the lane /FPGA/GT_TX0_P / /FPGA/GT_TX0_N BETWEEN its series parts (C1, C2, R1, R2)",
                      middle["found_by"])
        self.assertEqual(middle["lane"]["other_legs"], [near, far])
        for group in (middle, first):                             # both take the name of the NEAREST named leg, the one at the slot
            self.assertIn("a leg of the lane /SLOT/PCIE_TX0_P / /SLOT/PCIE_TX0_N (PCI Express lane)", group["found_by"])
        for group in (middle, first, last):                       # 0.85 ps for the lane, a third for each of its three legs
            reason = group["reason"]
            self.assertEqual((reason["budget_ps"], reason["lane_budget_ps"], group["rule"]),
                             (0.2833, 0.85, True))
            self.assertIn("the lane has 3 legs in a row on this board and a rule of KiCad sees one: each leg gets 0.85 ps / 3 = 0.283333 ps",
                          reason["said"])

    def test_a_fork_counts_its_trunk_and_one_branch_and_a_protection_part_ends_no_lane(self):
        # thunderscope: a transceiver lane forks at the FPGA to the card's edge and to the M.2 socket - two legs in a row each way
        trunk, one, two = ["/FPGA/GT_RX0_P", "/FPGA/GT_RX0_N"], ["/EDGE/PCIE_RX0_P", "/EDGE/PCIE_RX0_N"], ["/M2/PCIE_RX0_P", "/M2/PCIE_RX0_N"]
        parts = {"U1": trunk + ["/A", "/B", "/C"], "J1": one + ["/D", "/E", "/F"], "J2": two + ["/G", "/H", "/I"],
                 "R1": [trunk[0], one[0]], "R2": [trunk[1], one[1]], "R3": [trunk[0], two[0]], "R4": [trunk[1], two[1]]}
        found = found_on(parts_board(parts, "fork"), classes={})
        self.assertEqual([(group["interface"], group["reason"]["legs"], group["reason"]["budget_ps"]) for group in found.values()],
                         [("pcie", 2, 0.425)] * 3)
        # a TVS array on the leg between: by its five pads it would end the lane there - v1's classification says what it is
        near, between = ["/FPGA/GT_TX1_P", "/FPGA/GT_TX1_N"], ["/FPGA/GT_TX1_C_P", "/FPGA/GT_TX1_C_N"]
        far = ["/SLOT/PCIE_TX1_P", "/SLOT/PCIE_TX1_N"]
        parts = {"U1": near + ["/A", "/B", "/C"], "J2": far + ["/D", "/E", "/F"], "D1": between + ["/GND", "/GND", "/GND"],
                 "C1": [near[0], between[0]], "C2": [near[1], between[1]], "R1": [between[0], far[0]], "R2": [between[1], far[1]]}
        board = parts_board(parts, "tvs")
        self.assertEqual([group["reason"]["legs"] for group in found_on(board, classes={}).values()], [2, 2, 2])
        named = {"parts": {"D1": {"class": "protection"}}, "nets": {"/GND": {"class": "gnd"}}}
        self.assertEqual([(group["interface"], group["reason"]["legs"]) for group in found_on(board, classes=named).values()],
                         [("pcie", 3)] * 3)


class TheLanesSum(unittest.TestCase):
    """B-418 - a leg of a lane is held to THE SUM OVER ITS ROW, not to its share alone (`lane_rows`, `lane_state`, the
    rule of a leg). The share by legs is sufficient, not necessary: on system76_launch (`pcbx tune run`, measured
    2026-12-09) a SuperSpeed leg 0.0811 mm apart with a share of 0.07 mm was named `open` in a lane that took 0.0811 of
    its 0.15 mm, and USB 2.0 legs of 1.51, 1.53 and 1.86 mm with a share of 1.5 mm were bent or named `open` in lanes
    that took 1.98, 1.96 and 1.87 of the owner's 3 mm. The cases of the sum are those numbers. No KiCad."""

    AR, J2 = ["/USB/AR_TX+", "/USB/AR_TX-"], ["Net-(J2-SSTX+)", "Net-(J2-SSTX-)"]
    UP0, UP1 = ["/USB/UP_D0+", "/USB/UP_D0-"], ["/USB/UP_D1+", "/USB/UP_D1-"]
    # the lengths as KiCad counts them on that board (UP_D1's two lines: 0.008 mm apart as measured, at a stand-in length)
    LAUNCH = {"/USB/AR_TX+": 122.9535, "/USB/AR_TX-": 122.8724, "Net-(J2-SSTX+)": 2.267708, "Net-(J2-SSTX-)": 2.267708,
              "/USB/UP_D0+": 13.7322, "/USB/UP_D0-": 15.5929, "/USB/UP_D1+": 10.0, "/USB/UP_D1-": 10.008}

    @staticmethod
    def leg(nets, share, whole, others, ends=True, legs=2) -> dict:
        """A leg of a lane as `groups` gives it - the keys the lane's arithmetic and the rule writer read."""
        return {"id": f"pair {nets[0]} {nets[1]}", "kind": "pair_skew", "interface": "usb3", "nets": list(nets), "base": None,
                "tolerance_mm": share, "window_mm": None, "rule": True, "rule_name": f"pcbx skew {nets[0]} {nets[1]}",
                "lane": {"cut_by": ["C1", "C2"], "other_legs": [list(other) for other in others]},
                "reason": {"legs": legs, "lane_tolerance_mm": whole, "lane_ends": ends}}

    def launch(self) -> list:
        return [self.leg(self.AR, 0.07, 0.15, [self.J2]), self.leg(self.J2, 0.07, 0.15, [self.AR]),
                self.leg(self.UP0, 1.5, 3.0, [self.UP1]), self.leg(self.UP1, 1.5, 3.0, [self.UP0])]

    def test_every_leg_says_what_it_may_differ_by_alone_and_whether_it_ends_its_lane(self):
        hub, socket = ["/USB/CR_TX1+", "/USB/CR_TX1-"], ["/USB/CR_TX1D+", "/USB/CR_TX1D-"]
        parts = {"U1": hub + ["/A", "/B", "/C"], "J1": socket + ["/D", "/E", "/F"], "C1": [hub[0], socket[0]], "C2": [hub[1], socket[1]]}
        found = found_on(parts_board(parts, "sum_superspeed"), classes={})
        # the share 0.06 mm as B-415 gives it - and what the leg may differ by where the other leg takes nothing: the
        # lane's whole 0.12 mm; each leg hangs on a part that drives or receives: it ends its lane
        self.assertEqual([(group["tolerance_mm"], group["reason"]["lane_tolerance_mm"], group["reason"]["lane_ends"])
                          for group in found.values()], [(0.06, 0.12, True), (0.06, 0.12, True)])
        self.assertEqual(lane_rows(list(found.values())),
                         {"pair /USB/CR_TX1+ /USB/CR_TX1-": [["pair /USB/CR_TX1+ /USB/CR_TX1-", "pair /USB/CR_TX1D+ /USB/CR_TX1D-"]],
                          "pair /USB/CR_TX1D+ /USB/CR_TX1D-": [["pair /USB/CR_TX1D+ /USB/CR_TX1D-", "pair /USB/CR_TX1+ /USB/CR_TX1-"]]})
        # a pair that is ONE leg has neither key, and no row
        whole = found_on(parts_board({"U1": hub + ["/A"], "J1": hub + ["/B"]}, "sum_one_leg"), classes={})
        direct = whole["pair /USB/CR_TX1+ /USB/CR_TX1-"]
        self.assertEqual(("lane_tolerance_mm" in direct["reason"], "lane_ends" in direct["reason"], lane_rows([direct])), (False, False, {}))
        # the owner's limit in mm is the lane's: a USB 2.0 leg behind its series resistors may take the whole 3 mm alone
        near, far = ["USB_P", "USB_N"], ["USB_D+", "USB_D-"]
        usb = found_on(parts_board({"U1": near + ["/A", "/B", "/C"], "J1": far + ["/D", "/E", "/F"],
                                    "R202": [near[0], far[0]], "R203": [near[1], far[1]]}, "sum_usb_legs"), classes={})
        self.assertEqual([(group["tolerance_mm"], group["reason"]["lane_tolerance_mm"], group["reason"]["lane_ends"])
                          for group in usb.values()], [(1.5, 3.0, True), (1.5, 3.0, True)])
        # three legs in a row: the leg between two series parts ends nothing - it stands in the middle of the one row
        between, last = ["/USB/SS_C_P", "/USB/SS_C_N"], ["/USB/CR_TX2D+", "/USB/CR_TX2D-"]
        first = ["/USB/CR_TX2+", "/USB/CR_TX2-"]
        three = found_on(parts_board({"U1": first + ["/A", "/B", "/C"], "J1": last + ["/D", "/E", "/F"],
                                      "C1": [first[0], between[0]], "C2": [first[1], between[1]],
                                      "R1": [between[0], last[0]], "R2": [between[1], last[1]]}, "sum_three"), classes={})
        self.assertEqual({name: (group["tolerance_mm"], group["reason"]["lane_tolerance_mm"], group["reason"]["lane_ends"])
                          for name, group in three.items()},
                         {"pair /USB/CR_TX2+ /USB/CR_TX2-": (0.04, 0.12, True), "pair /USB/CR_TX2D+ /USB/CR_TX2D-": (0.04, 0.12, True),
                          "pair /USB/SS_C_P /USB/SS_C_N": (0.04, 0.12, False)})
        rows = lane_rows(list(three.values()))
        self.assertEqual(sorted(rows), sorted(three))
        for name, of_leg in rows.items():
            self.assertEqual((len(of_leg), sorted(of_leg[0])), (1, sorted(three)), name)
        self.assertEqual(rows["pair /USB/SS_C_P /USB/SS_C_N"][0][1], "pair /USB/SS_C_P /USB/SS_C_N")       # in the middle of its row

    def test_the_rows_of_a_lane_are_found_from_its_legs(self):
        phy, a, c, monitor = ["/PHY_D+", "/PHY_D-"], ["/A_D+", "/A_D-"], ["/C_D+", "/C_D-"], ["/MON_D+", "/MON_D-"]
        # cynthion's TARGET port: the PHY's pair forks through two chokes to the sockets A and C; the A leg goes on
        # behind its resistors to the monitor pair and does NOT name the PHY's leg back (B-416, said there) - the rows
        # take a neighbour both ways. A fork gives its trunk a row a branch; a leg that ends the lane ends its rows
        fork = [self.leg(phy, 1.5, 3.0, [a, c]), self.leg(a, 1.5, 3.0, [monitor]), self.leg(c, 1.5, 3.0, [phy]),
                self.leg(monitor, 1.5, 3.0, [a])]
        name = {tuple(nets): f"pair {nets[0]} {nets[1]}" for nets in (phy, a, c, monitor)}
        self.assertEqual(lane_rows(fork), {
            name[tuple(phy)]: [[name[tuple(phy)], name[tuple(a)]], [name[tuple(phy)], name[tuple(c)]]],
            name[tuple(a)]: [[name[tuple(a)], name[tuple(phy)]], [name[tuple(a)], name[tuple(monitor)]]],
            name[tuple(c)]: [[name[tuple(c)], name[tuple(phy)]]],
            name[tuple(monitor)]: [[name[tuple(monitor)], name[tuple(a)]]]})
        # a neighbour that is no leg with a share - an unnamed pair, a leg without a rule: the row is not whole, and
        # nothing is summed over it (the share holds, as it did)
        self.assertEqual(lane_rows([self.leg(a, 1.5, 3.0, [monitor])]), {})
        no_rule = self.leg(monitor, 1.5, 3.0, [a])
        no_rule["rule"] = False
        self.assertEqual(lane_rows([self.leg(a, 1.5, 3.0, [monitor]), no_rule]), {})
        # ... and a group that is no leg has no row at all
        self.assertEqual(lane_rows([{"id": "pair X Y", "kind": "pair_skew", "nets": ["X", "Y"], "rule": True, "tolerance_mm": 3.0,
                                     "reason": {}}]), {})

    def test_a_leg_above_its_share_is_in_order_where_its_lanes_sum_is_inside(self):
        state = lane_state(self.launch(), self.LAUNCH)
        ar, j2 = state["pair /USB/AR_TX+ /USB/AR_TX-"], state["pair Net-(J2-SSTX+) Net-(J2-SSTX-)"]
        self.assertEqual((round(ar["skew_mm"], 6), ar["share_mm"], ar["whole_mm"], ar["in_order"]), (0.0811, 0.07, 0.15, True))
        self.assertEqual([(round(row["taken"], 6), row["inside"]) for row in ar["rows"]], [(0.540667, True)])    # 0.0811 of 0.15 mm
        # what each is held to: what it takes as routed and ITS PART of what the lane has left - 0.0811 + 0.0689 / 2, and
        # 0 + 0.0689 / 2 (rounded down to 0.0001 mm). The caps of a row never add up to more than the lane has
        self.assertEqual((ar["cap_mm"], j2["cap_mm"], j2["in_order"]), (0.1155, 0.0344, True))
        self.assertLessEqual(ar["cap_mm"] + j2["cap_mm"], 0.15)
        up0, up1 = state["pair /USB/UP_D0+ /USB/UP_D0-"], state["pair /USB/UP_D1+ /USB/UP_D1-"]
        self.assertEqual((round(up0["skew_mm"], 6), up0["in_order"], up0["cap_mm"], up1["cap_mm"]), (1.8607, True, 2.4263, 0.5736))
        self.assertLessEqual(up0["cap_mm"] + up1["cap_mm"], 3.0)
        # the other two legs that were bent: 1.5123 + 0.4689 and 1.5324 + 0.4280 of 3 mm
        for skew, other in ((1.5123, 0.4689), (1.5324, 0.4280)):
            pair = lane_state(self.launch()[2:], {"/USB/UP_D0+": 10.0, "/USB/UP_D0-": 10.0 + skew,
                                                  "/USB/UP_D1+": 20.0 + other, "/USB/UP_D1-": 20.0})
            self.assertTrue(all(entry["in_order"] and entry["rows"][0]["inside"] for entry in pair.values()), pair)
        # a leg whose row has a net without a length here - not routed through, not measurable - is not in the answer:
        # it is held to its share
        some = dict(self.LAUNCH)
        del some["Net-(J2-SSTX-)"]
        self.assertEqual(sorted(lane_state(self.launch(), some)), ["pair /USB/UP_D0+ /USB/UP_D0-", "pair /USB/UP_D1+ /USB/UP_D1-"])
        self.assertEqual(sorted(lane_state(self.launch(), dict(self.LAUNCH, **{"/USB/AR_TX-": -1518.485687}))),
                         ["pair /USB/UP_D0+ /USB/UP_D0-", "pair /USB/UP_D1+ /USB/UP_D1-"])

    def test_in_a_lane_that_is_outside_the_legs_above_their_share_lack_and_a_leg_within_it_holds_its_part(self):
        # 0.12 + 0.06 of 0.15 mm: the lane is outside. The first leg is above its share - it lacks what brings the lane
        # inside by itself (0.12 - 0.09: the other leg leaves it 0.09) and is held to its share; the second is within its
        # share and in order: it holds its part
        outside = dict(self.LAUNCH, **{"/USB/AR_TX-": 122.8335, "Net-(J2-SSTX-)": 2.207708})
        state = lane_state(self.launch()[:2], outside)
        ar, j2 = state["pair /USB/AR_TX+ /USB/AR_TX-"], state["pair Net-(J2-SSTX+) Net-(J2-SSTX-)"]
        self.assertEqual([(round(row["taken"], 6), row["inside"]) for row in ar["rows"]], [(1.2, False)])
        self.assertEqual((ar["in_order"], ar["cap_mm"], round(ar["leftover_mm"], 6)), (False, 0.07, 0.09))
        self.assertEqual((j2["in_order"], j2["cap_mm"], round(j2["leftover_mm"], 6)), (True, 0.07, 0.03))
        # three legs in a row, a third of 3 mm each: 1.4 + 1.2 + 0.9 mm are 3.5 of 3 - the two above their share lack
        first, middle, last = ["/D_+", "/D_-"], ["D+", "D-"], ["DBUS+", "DBUS-"]
        row = [self.leg(first, 1.0, 3.0, [middle], legs=3), self.leg(middle, 1.0, 3.0, [first, last], ends=False, legs=3),
               self.leg(last, 1.0, 3.0, [middle], legs=3)]
        state = lane_state(row, {"/D_+": 11.4, "/D_-": 10.0, "D+": 21.2, "D-": 20.0, "DBUS+": 30.9, "DBUS-": 30.0})
        self.assertEqual({name: (entry["in_order"], round(entry["leftover_mm"], 6)) for name, entry in state.items()},
                         {"pair /D_+ /D_-": (False, 0.9), "pair D+ D-": (False, 0.7), "pair DBUS+ DBUS-": (True, 0.4)})

    def test_the_rule_of_a_leg_is_written_round_its_lane_as_routed(self):
        found = self.launch()[:2]
        # no lengths (the caller has none): each leg's share, as B-415 wrote it - sufficient, not necessary
        text, names, _skipped = rules_text(found)
        self.assertEqual((names, text.count("(constraint skew (max 0.07mm))")),
                         (["pcbx skew /USB/AR_TX+ /USB/AR_TX-", "pcbx skew Net-(J2-SSTX+) Net-(J2-SSTX-)"], 2))
        # the lengths of the board the rules are written for: each leg is held to what it takes and its part of what the
        # lane has left - KiCad's DRC then says what pcbx's account says, and the two rules together never pass a lane
        # that is outside, whatever is routed anew
        text, names, _skipped = rules_text(found, clocks=self.LAUNCH)
        self.assertEqual(names, [
            "pcbx skew /USB/AR_TX+ /USB/AR_TX-: within 0.1155 mm - the leg as routed (0.0811 mm) and its part of what its lane "
            "has left: its 2 legs take 0.0811 of 0.15 mm as these rules were written - write them again",
            "pcbx skew Net-(J2-SSTX+) Net-(J2-SSTX-): within 0.0344 mm - the leg as routed (0 mm) and its part of what its lane "
            "has left: its 2 legs take 0.0811 of 0.15 mm as these rules were written - write them again"])
        self.assertIn("\t(condition \"A.NetName == '/USB/AR_TX+' || A.NetName == '/USB/AR_TX-'\")\n\t(constraint skew (max 0.1155mm)))\n", text)
        self.assertIn("\t(condition \"A.NetName == 'Net-(J2-SSTX+)' || A.NetName == 'Net-(J2-SSTX-)'\")\n\t(constraint skew (max 0.0344mm)))\n", text)
        for name, group in zip(names, found):
            self.assertTrue(name.startswith(group["rule_name"]))
        # a lane that is outside on that board: the share - the rule of every leg above its share fires, as pcbx's
        # account names it
        outside = dict(self.LAUNCH, **{"/USB/AR_TX-": 122.8335, "Net-(J2-SSTX-)": 2.207708})
        text, names, _skipped = rules_text(found, clocks=outside)
        self.assertEqual((names, text.count("(constraint skew (max 0.07mm))")),
                         (["pcbx skew /USB/AR_TX+ /USB/AR_TX-", "pcbx skew Net-(J2-SSTX+) Net-(J2-SSTX-)"], 2))
        # written as a warning, a leg's rule is named as it is written
        folder = TMP / f"lane_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        project = SimpleNamespace(dir=folder, dru_path=folder / "lane.kicad_dru")
        done = write_rules(project, found, allow_any_folder=True, warn=["pair /USB/AR_TX+ /USB/AR_TX-"], clocks=self.LAUNCH)
        self.assertEqual((len(done["rules"]), done["as_warnings"]), (2, [done["rules"][0]]))
        self.assertIn("within 0.1155 mm", done["as_warnings"][0])


class AgainstTheBase(unittest.TestCase):
    """B-414 - CHECKER-2's finding beside B-404's PASS (2026-12-08): KiCad's skew constraint holds every net against the
    LONGEST net of its rule; the budget of a clocked bus is between each signal and its CLOCK. buspirate5's Quad-SPI
    bus stood inside its budget and fired three times (SD0 and SD1 differ by 7.33 mm, the select was the longest net);
    hackrf_one's rules fired on pad-to-die lengths of -1518 mm."""

    CLOCK_Y = 11.0 + 0.6 * NETS.index("/ULPI_CLK")           # the pads of /ULPI_CLK on bus_board(): (12, 13.4) and (18, 13.4)

    def routed(self, lines: dict, name: str = "routed", die: dict = None) -> Board:
        """bus_board() with tracks - `lines`: {net: [(x0, y0, x1, y1), ...]} on F.Cu, 0.2 mm wide - and with pad-to-die
        lengths: `die` {(ref, net): mm}, written into that pad as KiCad writes it."""
        text = Path(bus_board(name).path).read_text(encoding="utf-8")
        for (ref, net), value in (die or {}).items():
            part, number = ("U1", "J1").index(ref), NETS.index(net)
            pad = f'(net {number + 1} "{net}") (uuid "00000000-0000-4000-8000-000000{part}3{number:04d}")'
            self.assertEqual(text.count(pad), 1, pad)
            text = text.replace(pad, pad.replace(" (uuid ", f" (die_length {value}) (uuid "))
        tracks = ""
        for net, pieces in lines.items():
            for count, (x0, y0, x1, y1) in enumerate(pieces):
                tracks += (f'\t(segment (start {x0:g} {y0:g}) (end {x1:g} {y1:g}) (width 0.2) (layer "F.Cu") (net {NETS.index(net) + 1}) '
                           f'(uuid "00000000-0000-4000-8000-0000007{NETS.index(net):02d}{count:03d}"))\n')
        folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        path = folder / "bus.kicad_pcb"
        path.write_text(text[:text.rstrip().rfind(")")] + tracks + ")\n", encoding="utf-8")
        board = Board.load(path)
        board.seed_uuids(0)
        return board

    def test_a_clocked_bus_is_held_against_its_base_the_lanes_of_a_port_and_a_pair_against_the_longest(self):
        found = found_on(bus_board())
        bus, pair = found["group ulpi /ULPI"], found["pair /USB_DP /USB_DM"]
        self.assertEqual((bus["compared"], compared_to_base(bus), compared_to_base(pair), "compared" in pair), ("base", True, False, False))
        for words in ("the tolerance is held between EACH net and /ULPI_CLK, the group's base, either way",
                      "KiCad's skew constraint holds every net against the LONGEST net of its rule instead",
                      "a length window round the routed length of /ULPI_CLK"):
            self.assertIn(words, bus["reason"]["said"])
        lanes = {"id": "group mipi_dphy_lanes /CAM0", "kind": "group_skew", "interface": "mipi_dphy_lanes", "base": "/C_P",
                 "nets": ["/C_P", "/C_N", "/D0_P", "/D0_N"]}
        self.assertFalse(compared_to_base(lanes))                 # any two lanes: KiCad's skew is their budget
        self.assertFalse(compared_to_base(dict(lanes, interface="lvds_lanes")))
        self.assertFalse(compared_to_base(dict(lanes, interface="fpd_link_lanes")))
        for interface in ("ulpi", "sdio", "qspi", "rgmii", "hyperbus_data", "hyperbus_clock", "spi"):
            self.assertTrue(compared_to_base(dict(lanes, interface=interface)), interface)      # each signal against its clock
        self.assertFalse(compared_to_base(dict(lanes, interface="qspi", base="/NOT_OF_THE_GROUP")))
        self.assertFalse(compared_to_base(dict(lanes, interface="qspi", base=None)))
        self.assertFalse(compared_to_base(dict(lanes, interface="qspi", kind="pair_skew")))

    def test_the_select_of_a_bus_is_named_and_stands_in_no_rule(self):
        supplies = {"nets": {"GND": {"class": "gnd"}, "+3V3": {"class": "power_rail"}}}
        rp2040 = ["QSPI_SS", "QSPI_SD1", "QSPI_SD2", "GND", "QSPI_SD0", "QSPI_SCLK", "QSPI_SD3", "+3V3"]      # buspirate5's U102
        plain = ["CS", "DO", "WP", "VSS", "DI", "CLK", "HOLD", "VCC"]
        six = sorted(net for net in rp2040 if net.startswith("QSPI"))
        board = parts_board({"U1": six + ["GND", "+3V3"], "U102": rp2040}, "select", functions={"U102": plain},
                            values={"U102": "W25Q128JVSIQ"})
        flash = found_on(board, classes=supplies)["group qspi U102"]
        self.assertEqual((flash["nets"], flash["base"], flash["compared"], flash["tolerance_mm"]),
                         (["QSPI_SCLK", "QSPI_SD0", "QSPI_SD1", "QSPI_SD2", "QSPI_SD3"], "QSPI_SCLK", "base", 7.06))
        self.assertEqual(flash["left_out"], [{"net": "QSPI_SS", "why": SELECT_SAID}])
        for words in ("frames a transfer", "tSLCH and tCHSL at least 3 ns", "stands in no rule"):
            self.assertIn(words, SELECT_SAID)
        # the designer's own lengths of that bus (CHECKER-2's count, 2026-12-08): the clock 6.11 mm, the lines 4.20, 11.53,
        # 11.47 and 7.46 mm - each within 7.06 mm of the clock; the select, 16.29 mm, is no member
        text, names, _skipped = rules_text([flash], clocks={"QSPI_SCLK": 6.11})
        self.assertNotIn("QSPI_SS", text)                         # in no rule of the group
        self.assertEqual(text.splitlines()[1:-1], [
            '(rule "pcbx skew qspi U102: each net within 7.06 mm of QSPI_SCLK (6.11 mm when these rules were written)"',
            "\t(condition \"A.NetName == 'QSPI_SD0' || A.NetName == 'QSPI_SD1' || A.NetName == 'QSPI_SD2' || A.NetName == 'QSPI_SD3'\")",
            "\t(constraint length (max 13.17mm)))",              # 6.11 + 7.06; 6.11 - 7.06 is below zero: no lower end
            '(rule "pcbx base qspi U102: QSPI_SCLK was 6.11 mm when these rules were written - write them again"',
            "\t(condition \"A.NetName == 'QSPI_SCLK'\")",
            "\t(constraint length (min 6.1mm) (max 6.12mm)))"])
        self.assertTrue(all(length <= 13.17 for length in (4.20, 11.53, 11.47, 7.46)))      # his board keeps the window
        self.assertGreater(11.53 - 4.20, 7.06)                    # ... and broke KiCad's skew of 7.06 mm between SD1 and SD0
        # the owner's word on the select still names the bus's interface
        TMP.mkdir(parents=True, exist_ok=True)
        word = TMP / "select.pcbx.yaml"
        word.write_text("tune:\n  interfaces:\n    QSPI_SS: spi\n", encoding="utf-8")
        named = found_on(board, classes={**supplies, "user_file": str(word)})
        self.assertEqual([(group["interface"], group["nets"]) for group in named.values()], [("spi", flash["nets"])])
        # a clock and its selects alone: nothing to match - no bus
        only = ["QSPI_SCK", "QSPI_CS", "QSPI_NCS"]
        self.assertEqual(found_on(parts_board({"U1": only, "U2": only}, "selects_alone"), classes=supplies), {})

    def test_the_routed_length_of_a_base_is_what_its_rules_stand_round(self):
        y = self.CLOCK_Y
        board = self.routed({"/ULPI_CLK": [(12.0, y, 18.0, y)]})
        found = groups(None, CLASSES, {"nets": {}}, board=board)
        self.assertEqual(clocks_of(board, found), {"/ULPI_CLK": 6.0})                 # routed through: its length as KiCad counts it
        self.assertEqual(clocks_of(board, found, opens={"/ULPI_CLK": 1}), {})         # a connection of it open: no length to stand round
        self.assertEqual(clocks_of(board, found, opens={}), {"/ULPI_CLK": 6.0})       # (the caller's own count of the open connections)
        self.assertEqual(clocks_of(bus_board(), found), {})                           # no track at all
        self.assertEqual(clocks_of(board, [group for group in found if group["kind"] == "pair_skew"]), {})      # a pair has no base
        self.assertEqual(clocks_of(board, [dict(group, rule=False) for group in found]), {})                    # no rule: no length asked
        short = self.routed({"/ULPI_CLK": [(12.0, y, 15.0, y)]}, "short")             # a track that does not reach J1
        self.assertEqual(clocks_of(short, found), {})

    def test_a_bus_is_a_window_round_its_routed_base_and_twice_the_tolerance_without_one(self):
        y = self.CLOCK_Y
        board = self.routed({"/ULPI_CLK": [(12.0, y, 18.0, y)]})
        found = [group for group in groups(None, CLASSES, {"nets": {}}, board=board) if group["id"] == "group ulpi /ULPI"]
        self.assertEqual(found[0]["tolerance_mm"], 17.89)         # 100 ps on F.Cu, where its track lies (5.5891 ps/mm)
        window = "pcbx skew ulpi /ULPI: each net within 17.89 mm of /ULPI_CLK (6 mm when these rules were written)"
        base = "pcbx base ulpi /ULPI: /ULPI_CLK was 6 mm when these rules were written - write them again"
        text, names, skipped = rules_text(found, clocks=clocks_of(board, found))
        self.assertEqual((names, skipped), ([window, base], []))
        self.assertEqual(text.splitlines()[1:-1], [
            f'(rule "{window}"',
            "\t(condition \"A.NetName == '/ULPI_D0' || A.NetName == '/ULPI_D1' || A.NetName == '/ULPI_DIR'\")",
            "\t(constraint length (max 23.89mm)))",              # 6 - 17.89 is below zero: no lower end
            f'(rule "{base}"',
            "\t(condition \"A.NetName == '/ULPI_CLK'\")",
            "\t(constraint length (min 5.99mm) (max 6.01mm)))"])
        # a longer base: both ends of the window - EXACT by KiCad's own count, whichever net of the group is the longest
        text, names, _skipped = rules_text(found, clocks={"/ULPI_CLK": 30.5})
        self.assertEqual(names[0], "pcbx skew ulpi /ULPI: each net within 17.89 mm of /ULPI_CLK (30.5 mm when these rules were written)")
        self.assertIn("\t(constraint length (min 12.61mm) (max 48.39mm)))\n", text)
        self.assertIn("\t(constraint length (min 30.49mm) (max 30.51mm)))\n", text)
        # as a warning: BOTH rules of the group
        warned, _names, _skipped = rules_text(found, warn=["group ulpi /ULPI"], clocks={"/ULPI_CLK": 30.5})
        self.assertEqual((warned.count("\t(severity warning)\n"), warned.replace("\t(severity warning)\n", "")), (2, text))
        folder = TMP / f"window_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        project = SimpleNamespace(dir=folder, dru_path=folder / "bus.kicad_dru")
        done = write_rules(project, found, allow_any_folder=True, warn=["group ulpi /ULPI"], clocks={"/ULPI_CLK": 30.5})
        self.assertEqual((done["rules"], done["as_warnings"]), (names, names))
        self.assertEqual(project.dru_path.read_text(encoding="utf-8"), "(version 1)\n" + warned)
        # without the base's length - the caller has none, or the base is not routed through: a skew of TWICE the
        # tolerance over all the group's nets, and its name says what that is worth
        text, names, _skipped = rules_text(found)
        self.assertEqual(names, ["pcbx skew ulpi /ULPI (any two nets within 2 x 17.89 mm: necessary, not sufficient - /ULPI_CLK has no "
                                 "routed length yet)"])
        self.assertIn("\t(condition \"A.NetName == '/ULPI_CLK' || A.NetName == '/ULPI_D0' || A.NetName == '/ULPI_D1' || "
                      "A.NetName == '/ULPI_DIR'\")\n\t(constraint skew (max 35.78mm)))\n", text)
        self.assertEqual((rules_text(found, clocks={})[0], rules_text(found, clocks={"/ANOTHER": 5.0})[0]), (text, text))

    def test_a_pad_to_die_length_no_package_has_is_no_rule(self):
        """hackrf_one's board file carries -1518.485687 mm on 561 pads (CHECKER-2, 2026-12-08): KiCad adds a pad's figure
        into its net's length - its own count of those nets came out negative, or at the 32-bit limit -, and every
        rule over such a net fired whatever the tracks were."""
        board = self.routed({}, "die", die={("U1", "/ULPI_D0"): -1518.485687, ("J1", "/USB_DP"): 2.5})
        found = found_on(board)
        bus, pair, other = found["group ulpi /ULPI"], found["pair /USB_DP /USB_DM"], found["pair /SSTX_P /SSTX_N"]
        self.assertEqual((bus["rule"], bus["not_measurable"]), (False, "die_length -1518.485687 mm on U1.6"))
        self.assertIn("NOT MEASURABLE: die_length -1518.485687 mm on U1.6 - a pad-to-die length no package has", bus["reason"]["said"])
        self.assertIn("no rule is written and nothing is tuned", bus["reason"]["said"])
        self.assertEqual((pair["rule"], "not_measurable" in pair), (True, False))      # 2.5 mm: a bond wire - a length
        self.assertEqual((other["rule"], "not_measurable" in other), (True, False))
        self.assertEqual(rules_text(list(found.values()))[1], ["pcbx skew /SSTX_P /SSTX_N", "pcbx skew /USB_DP /USB_DM"])     # none for the bus
        self.assertEqual(clocks_of(board, list(found.values())), {})                    # ... and no length is asked for it
        # ... and every command SAYS it: a group that is found and neither written nor tuned nor judged is no silent pass
        from unittest import mock
        from pcbx.tune import cli
        said = ["group ulpi /ULPI: no rule and not tuned - die_length -1518.485687 mm on U1.6 is a pad-to-die length no package "
                "has; KiCad adds it into the net's length, so no length of this group is a length (mend the figure in the board "
                "file and the group is matched again)"]
        self.assertEqual(cli._not_measurable_said(list(found.values())), said)
        with mock.patch("pcbx.project.Project.open", return_value=SimpleNamespace(name="die", board=lambda: board)), \
                mock.patch.object(cli, "_groups", return_value=(list(found.values()), [], [])), \
                mock.patch("pcbx.tune.length.height_counts", return_value=True):
            result, warnings, errors = cli._work("groups", SimpleNamespace(project="die"))
        self.assertEqual((warnings, errors, result["with_rule"]), (said, [], 2))
        # C-742: the account of the board as routed names that group as held to nothing - it is never counted as inside
        held_to_nothing = {entry["id"]: entry["why"] for entry in result["account"]["not_held"]}
        self.assertEqual(held_to_nothing["group ulpi /ULPI"], "die_length -1518.485687 mm on U1.6")
        self.assertEqual(sorted(held_to_nothing), sorted(name for name, group in found.items() if not group["rule"]),
                         "every group without a rule is named as held to nothing - and no other")
        self.assertEqual(sorted(row["id"] for row in result["account"]["rows"]), ["pair /SSTX_P /SSTX_N", "pair /USB_DP /USB_DM"])
        # above the registry's bound: none either (the other figure of hackrf_one's file)
        long = found_on(self.routed({}, "die_long", die={("J1", "/USB_DM"): 871.97184}))
        self.assertEqual((long["pair /USB_DP /USB_DM"]["rule"], long["pair /USB_DP /USB_DM"]["not_measurable"]),
                         (False, "die_length 871.97184 mm on J1.2"))
        record = params.resolve("tune.die_length_max_mm", params.Context(board=board))
        self.assertEqual((record.value, record.unit, record.origin), (100.0, "mm", "assumed"))
        # a board without a pad-to-die length asks the registry nothing: its `parameters` are what they were
        context = params.Context(board=bus_board())
        groups(None, CLASSES, {"nets": {}}, board=context.board, context=context)
        self.assertNotIn("tune.die_length_max_mm", [entry.key for entry in context.records()])
        context = params.Context(board=board)
        groups(None, CLASSES, {"nets": {}}, board=board, context=context)
        self.assertIn("tune.die_length_max_mm", [entry.key for entry in context.records()])


class Rules(unittest.TestCase):
    def copy(self, name: str, text=None):
        folder = TMP / f"{name}_{uuid.uuid4().hex[:6]}"
        folder.mkdir(parents=True)
        path = folder / "bus.kicad_dru"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        return SimpleNamespace(dir=folder, dru_path=path)

    def test_the_rules_are_written_over_the_net_names(self):
        text, names, skipped = rules_text(groups(None, CLASSES, {"nets": {}}, board=bus_board()))
        # B-414: the ULPI bus is held against its clock, and the clock has no track here - a skew of TWICE the tolerance
        # (14.13 mm), named as what it is (class AgainstTheBase has the window round a routed clock)
        ulpi = "pcbx skew ulpi /ULPI (any two nets within 2 x 14.13 mm: necessary, not sufficient - /ULPI_CLK has no routed length yet)"
        self.assertEqual(names, ["pcbx skew /SSTX_P /SSTX_N", "pcbx skew /USB_DP /USB_DM", ulpi])
        self.assertEqual(skipped, [])
        self.assertEqual(text.splitlines()[1:-1], [
            '(rule "pcbx skew /SSTX_P /SSTX_N"',
            "\t(condition \"A.NetName == '/SSTX_P' || A.NetName == '/SSTX_N'\")",
            "\t(constraint skew (max 0.12mm)))",
            '(rule "pcbx skew /USB_DP /USB_DM"',
            "\t(condition \"A.NetName == '/USB_DP' || A.NetName == '/USB_DM'\")",
            "\t(constraint skew (max 3mm)))",
            f'(rule "{ulpi}"',
            "\t(condition \"A.NetName == '/ULPI_CLK' || A.NetName == '/ULPI_D0' || A.NetName == '/ULPI_D1' || A.NetName == '/ULPI_DIR'\")",
            "\t(constraint skew (max 28.26mm)))"])
        self.assertEqual((text.splitlines()[0], text.splitlines()[-1]), (BEGIN, END))
        window = {"id": "length /A", "kind": "length", "nets": ["/A"], "rule": True, "rule_name": "pcbx length /A",
                  "window_mm": {"min": 10.0, "max": 50.0}, "tolerance_mm": None}
        quoted = {"id": "pair /it's /its", "kind": "pair_skew", "nets": ["/it's", "/its"], "rule": True, "rule_name": "pcbx skew x",
                  "window_mm": None, "tolerance_mm": 1.0}
        text, names, skipped = rules_text([window, quoted])
        self.assertIn("\t(constraint length (min 10mm) (max 50mm)))", text)
        self.assertEqual((names, [entry["id"] for entry in skipped]), (["pcbx length /A"], ["pair /it's /its"]))

    def test_the_block_stands_at_the_end_of_the_copys_rules_and_is_written_again(self):
        own = '(version 1)\n(rule "the designer\'s own"\n\t(condition "A.NetClass == \'Power\'")\n\t(constraint clearance (min 0.3mm)))\n'
        project = self.copy("written", own)
        found = groups(None, CLASSES, {"nets": {}}, board=bus_board())
        done = write_rules(project, found)
        text = project.dru_path.read_text(encoding="utf-8")
        self.assertEqual((done["file"], len(done["rules"]), done["skipped"]), (str(project.dru_path), 3, []))
        self.assertTrue(text.startswith(own))                    # the designer's rules stand, first
        self.assertEqual((text.count(BEGIN), text.count("(rule "), text.rstrip().endswith(END)), (1, 4, True))
        write_rules(project, found[:3])                          # written again: ONE block, with what the call says
        text = project.dru_path.read_text(encoding="utf-8")
        self.assertEqual((text.count(BEGIN), text.count("(rule "), text.startswith(own)), (1, 3, True))
        write_rules(project, [])                                 # nothing to write: the block goes
        self.assertEqual(project.dru_path.read_text(encoding="utf-8"), own)
        fresh = self.copy("fresh")                               # a project without a rules file gets one
        write_rules(fresh, found)
        self.assertTrue(fresh.dru_path.read_text(encoding="utf-8").startswith("(version 1)\n" + BEGIN))

    def test_nothing_is_written_into_a_project_or_with_the_switch_off(self):
        found = groups(None, CLASSES, {"nets": {}}, board=bus_board())
        elsewhere = SimpleNamespace(dir=Path("C:/no/such/project"), dru_path=Path("C:/no/such/project/bus.kicad_dru"))
        with self.assertRaises(TuneError) as raised:
            write_rules(elsewhere, found)
        self.assertIn("HR-OUT-01", str(raised.exception))
        from pcbx import improve
        project = self.copy("off", "(version 1)\n")
        nothing_kept = TMP / "improvements_nothing_kept.yaml"
        nothing_kept.write_text("kept: []\nreverted: []\noverrides: {}\n", encoding="utf-8")
        file_before = os.environ.get(improve.ENV_FILE)
        os.environ["PCBX_TRY"] = ""
        os.environ[improve.ENV_FILE] = str(nothing_kept)
        try:
            with self.assertRaises(SwitchOff):
                write_rules(project, found)
            self.assertEqual(len(groups(None, CLASSES, {"nets": {}}, board=bus_board())), 4)      # finding the groups writes nothing: no switch
        finally:
            os.environ["PCBX_TRY"] = SWITCH
            if file_before is None:
                os.environ.pop(improve.ENV_FILE, None)
            else:
                os.environ[improve.ENV_FILE] = file_before
        self.assertEqual(project.dru_path.read_text(encoding="utf-8"), "(version 1)\n")


@unittest.skipIf(QUICK, "PCBX_QUICK=1: five boards with KiCad's netlist export take two minutes")
class OnTheBoards(unittest.TestCase):
    """F4-1 on the five boards its acceptance names, each as its designer made it: cynthion, system76_launch, h743_fc,
    video_4layer, stickhub. What pcbx finds there was read against the boards' net names and parts on 2026-12-07 (the
    CHECKER's own list is made from the schematics and is NOT read by this test): the groups by kind and interface,
    the pairs nothing names, PCI's two windows, a rule for every group that has one. Needs KiCad (the classification)."""
    BOARDS = ("cynthion", "system76_launch", "h743_fc", "video_4layer", "stickhub")
    FOUND = {
        "cynthion": {("pair_skew", "usb2"): 10, ("pair_skew", "hyperbus_pair"): 1, ("group_skew", "ulpi"): 6,
                     ("group_skew", "hyperbus_data"): 1, ("group_skew", "hyperbus_clock"): 1, ("group_skew", "qspi"): 1},
        "system76_launch": {("pair_skew", "usb2"): 12, ("pair_skew", "usb3"): 30, ("group_skew", "qspi"): 1},
        "h743_fc": {("pair_skew", "usb2"): 1, ("pair_skew", "can"): 1, ("group_skew", "spi"): 4},
        "video_4layer": {("length", "pci"): 1, ("length", "pci_clock"): 1},
        "stickhub": {("pair_skew", "usb2"): 8},
    }

    @classmethod
    def setUpClass(cls):
        from pcbx import classify, layerplan
        from pcbx import rules as rules_module
        from pcbx.project import Project
        from pcbx.rules import currents
        listed = {entry["name"]: entry["pcb"] for entry in json.loads((ROOT / "boards" / "registry.json").read_text(encoding="utf-8"))}
        for row in json.loads((ROOT / "bench" / "manifest_v2.json").read_text(encoding="utf-8"))["rows"]:
            if row.get("reference"):
                listed.setdefault(row["board"], row["reference"])
        cls.made = {}
        for name in cls.BOARDS:
            project = Project.open(ROOT / listed[name])
            classes = classify.classify_nets(project)
            rules = rules_module.derive(project, classes, currents.estimate(project, classes), plan=layerplan.plan(project, classes))
            left = []
            found = groups(project, classes, rules, unnamed=left)
            cls.made[name] = (found, left)

    def test_the_groups_of_each_board_by_kind_and_interface(self):
        for name in self.BOARDS:
            found, _left = self.made[name]
            counted = {}
            for group in found:
                key = (group["kind"], group["interface"])
                counted[key] = counted.get(key, 0) + 1
            self.assertEqual(counted, self.FOUND[name], name)
            self.assertEqual(len({group["id"] for group in found}), len(found), name)
            self.assertEqual(len({frozenset(group["nets"]) for group in found}), len(found), name)     # no set of nets twice

    def test_what_nothing_names_is_no_group(self):
        left = self.made["cynthion"][1]                           # four current-sense pairs: SENSE+ / SENSE-
        self.assertEqual(sorted(entry["nets"][0] for entry in left), ["AUX_SENSE+", "CONTROL_SENSE+", "TARGET_A_SENSE+", "TARGET_C_SENSE+"])
        in_groups = {net for found, _left in self.made.values() for group in found for net in group["nets"]}
        self.assertFalse(in_groups & {net for entry in left for net in entry["nets"]})
        for name in ("system76_launch", "h743_fc", "video_4layer", "stickhub"):
            self.assertEqual(self.made[name][1], [], name)

    def test_every_tolerance_has_its_calculation_and_its_source(self):
        for name in self.BOARDS:
            for group in self.made[name][0]:
                reason = group["reason"]
                where = (name, group["id"])
                self.assertTrue(reason["said"] and reason["source"], where)
                if group["kind"] == "length":
                    self.assertTrue(group["window_mm"] and group["tolerance_mm"] is None, where)
                    continue
                self.assertGreater(group["tolerance_mm"], 0.0, where)
                self.assertGreater(reason["budget_ps"], 0.0, where)
                self.assertGreater(reason["delay_ps_per_mm"], 3.3, where)         # no board is faster than light
                self.assertIn(reason["basis"], ("interface", "rise_time", "unit_interval"), where)
                calculated = math.floor(reason["budget_ps"] / reason["delay_ps_per_mm"] * 100.0 + 1e-9) / 100.0
                self.assertAlmostEqual(reason["calculated_mm"], calculated, places=6, msg=str(where))
                self.assertLessEqual(group["tolerance_mm"], max(calculated, 0.01) + 1e-9, where)       # the owner's cap only lowers it

    def test_pci_on_the_video_card_is_two_windows(self):
        found = {group["interface"]: group for group in self.made["video_4layer"][0]}
        bus, clock = found["pci"], found["pci_clock"]
        self.assertEqual((len(bus["nets"]), bus["window_mm"]), (48, {"min": None, "max": 38.1}))
        self.assertEqual((clock["nets"], clock["window_mm"]), (["/buspci.sch/P_CLK"], {"min": 60.96, "max": 66.04}))
        names = {net.rsplit("/", 1)[-1] for net in bus["nets"]}
        self.assertTrue({"P_AD0", "P_AD31", "P_C{slash}BE0#", "P_FRAME#", "P_IRDY#", "P_TRDY#", "P_DEVSEL#", "P_STOP#", "P_PAR", "P_IDSEL",
                         "P_REQ#", "P_GNT#", "P_PERR#", "P_SERR#", "P_LOCK#"} <= names)
        self.assertFalse(names & {"P_CLK", "P_RST#", "P_INTA#"})                 # system and interrupt pins: under no limit
        self.assertIn("BUS1", bus["found_by"])                                    # the card's edge connector

    def test_the_rules_name_every_group_that_has_one(self):
        for name in self.BOARDS:
            found = self.made[name][0]
            text, names, skipped = rules_text(found)
            self.assertEqual(skipped, [], name)
            ruled = [group for group in found if group["rule"]]
            self.assertEqual(len(names), len(ruled), name)        # without the clocks' lengths: one rule a group
            for group, written in zip(ruled, names):              # ... under its own name - a bus held against its base
                self.assertTrue(written.startswith(group["rule_name"]), (name, written))           # says so behind it (B-414)
                self.assertEqual(written == group["rule_name"], not compared_to_base(group), (name, written))
            self.assertEqual(text.count("(rule "), len(names), name)
        ruled = {name: sum(1 for group in self.made[name][0] if group["rule"]) for name in self.BOARDS}
        self.assertEqual(ruled, {"cynthion": 20, "system76_launch": 43, "h743_fc": 1, "video_4layer": 2, "stickhub": 8})


if __name__ == "__main__":
    unittest.main()
