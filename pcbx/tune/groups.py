"""
pcbx.tune.groups - the high-speed groups of a board, each tolerance by calculation, and the length rules of the
project (F4-1, task B-401; knowledge/research/length_tuning.md section 3 (1) to (3); swarm/INTERFACES.md B.3).

    found = groups(project, classes, rules, board=None, context=None)
    left = unnamed_pairs(project, classes, rules, board=None)       what looks like a pair and is NO group (below)
    clocks = clocks_of(board, found, use_height=True, opens=None)   the routed length of every base a rule stands round
    text = rules_text(found, warn=(), clocks=None)
    done = write_rules(project_copy, found, clocks=None)    behind the switch V2-LENGTH-TUNE
    compared_to_base(group)                             is every net of the group held against its base? (B-414)

WHICH GROUPS. A group is a set of nets that have to arrive together:
  pair_skew    the two lines of a differential pair: every pair v1's classification found (USB, CAN, Ethernet, RS-485)
               and every further pair of nets whose names differ by their polarity alone (P / N, + / -, DP / DM;
               a net KiCad named itself keeps its bracket: Net-(J2-SSTX+)) and that hang on the same parts - on ONE
               same part where the names say what the pair is (each line often ends in a capacitor or resistor of
               its own), AND ON ONE WHERE THE PAIR IS A LANE CUT BY A SERIES PART (B-404; `_lane`): each line ends
               on a part of its own of at most four pads - a blocking capacitor, a 0 ohm link, a series resistor
               (or one v1's classification calls a series part, whatever its pads: a resistor network) - and the
               nets behind those parts are again a pair by name (thunderscope: /FPGA/MGT_TX0_P behind C31 goes on
               as PCIe_PER3_P; an op-amp's two inputs share one part too, but nothing behind their resistors is a
               pair). Such a pair names the lane's other legs (`lane`).
               What the names say (`pair_interface`): D+ / D- with any stem is the USB data pair, also where
               nothing says USB (PHY_D+, U1D+ - not LED+); A LANE WITH A NUMBER, D0+ / D0- or D1_P / D1_N, is the
               data lane of many interfaces (MIPI CSI-2 and DSI, FPD-Link, LVDS) and is USB only where the names
               say USB (/USB/CL_D0+) - elsewhere it is still a pair by its name, on one common part too, and
               where nothing says of which bus: no group (`unnamed_pairs`); the TX / RX pairs of something named
               USB are SuperSpeed pairs; TMDS / HDMI / DVI; and THE LANES of PCI Express, MIPI D-PHY, LVDS and
               FPD-Link (C-617, below). A line that switches a pull resistor (..._PULL_D+ / ..._PULL_D-) is no
               data pair at all;
  group_skew   the signals of a clocked bus with their clock: by their names ULPI, SD / SDIO, Quad-SPI, RGMII (each
               direction with its own clock - and only with ALL FOUR data lines of the direction and a clock that
               reaches both ends of them, `_is_rgmii`: two data lines are RMII, whatever the nets are called) and
               the SPI buses of the classification (THE SELECT of a bus is no member - B-414, below: it is named
               in `left_out` and stands in no rule); and BY THEIR SIGNAL SET where
               no name says the word (as the benchmark's boards do): CLK, DIR, NXT, STP and four data lines under
               one stem are a ULPI bus, CLK, CMD and a data line an SD bus, RWDS with four DQ lines a HyperBus - its
               strobe with the data lines, its clock with the data lines, and the two lines of its clock as a pair;
               and BY THE PINS OF A PART: a part of 6 to 24 pads whose pins are a clock, a select and IO0 to IO3,
               wired with the clock and all four lines to one other part, is a Quad-SPI flash (a configuration
               flash's nets often say nothing: IO0..IO3, FPGA_FLASH_CLK, ~{CS}). The pin names are read through
               KiCad's markup (DI/IO_{0}, ~{WP}/IO_{2}), and on a part whose VALUE says W25Q / IS25 / MX25 the
               pins DI, DO, WP and HOLD (SI / SO, MOSI / MISO) are the lines 0 to 3 - but a flash found by these
               two readings whose clock is on a bus the classification calls SPI / SPI<n> is a part of that
               general bus and no Quad-SPI group. Last, the RP2040's own net
               names (QSPI_SCLK, QSPI_SS, QSPI_SD0..3) - after the pins, so that a flash found by its pins keeps
               its name. And THE LANES OF ONE PORT with its clock lane (C-617, below: lane to lane);
  length       a net with a window of its own: the lines of a full-speed USB pair (the owner's limit of 50 mm), and
               PCI on an add-in card - found by its signal set (sixteen and more AD lines with FRAME#, IRDY#, TRDY#,
               DEVSEL# under one stem, meeting at the card's edge connector: a part v1 calls a connector, or one it
               does not know whose contacts all stand along the board's edge): its bus signals at most 1.5 inches
               from the card's contact to the device, its clock 2.5 inches +/- 0.1 (PCI 2.3 section 4.4.3.1; the
               system and interrupt pins RST#, INTx# are under no limit). Its signals are not matched to each
               other: two groups, `pci` (one limit for all its nets) and `pci_clock` (one net) - one group per
               window, as the CHECKER's comparison counts them.
Every group says what it was found by, and every group is a NAMED interface with a budget that has a source. Two
nets whose names differ by their polarity alone and whose interface nothing names (SENSE+ / SENSE-, LED+ / LED-, a
clock pair of an unknown bus, the legs of a lane none of whose legs is named) are NO group: nothing is guessed and
nothing is invented - `unnamed_pairs` lists them with that sentence (the command shows them beside the groups). A
leg of a lane says which parts cut the lane and names its other legs (`lane: {"cut_by": [refs], "other_legs":
[[p, n], ...]}`): the skew of a lane is the SUM over its legs, and a rule of KiCad matches the nets of one leg. The
owner names an interface in the board's knowledge file (`tune: {interfaces: {<a net of the pair>: usb2_fs}}` in
<stem>.pcbx.yaml or knowledge/boards/<stem>.yaml): then it is a group (a pair's interface so named is handed on to
its lane's other legs as a name's is - every pair interface since B-415, not the four lane interfaces alone).

THE LANES (C-617, D-068) - PCI Express, MIPI D-PHY (CSI-2 / DSI), LVDS, FPD-Link I / OpenLDI (LANE_INTERFACES). A lane
is ONE channel from the pin to the connector, through the series parts that cut it - a blocking capacitor re-times
nothing:
  by name      the nets' OWN names say the interface (`pair_interface`; the sheet's name is not asked - a sheet
               'PCIe' holds more than lanes): PCIE / PCI_EXPRESS, or a stem that ends PET<n> / PER<n> - not the
               reference clock (REFCLK, CLK, CLKREQ: no lane, and so no group); MIPI / DPHY / CSI / DSI (no C-PHY,
               no M-PHY); FPD / OPENLDI; LVDS;
  by its set   a pair no name explains takes the interface of the SET it stands in (`_name_the_ports`): a clock
               lane and numbered data lanes under one stem that says CAM are a camera port - MIPI CSI-2 on D-PHY
               lanes, ASSUMED from the port's name and said so; a bit clock (LCLK, DCO, DCLK), a frame clock (FCLK,
               FCO, FRAME) and two and more data pairs (D1A, OUT3, DATA2) in one sheet are the serial LVDS output
               of an ADC;
  a leg        the leg no name explains takes the interface of the NEAREST leg of its lane that is named (`_legs`;
               EVERY pair interface since B-415 (`_of_pairs`) - usb2, usb3, hdmi, ethernet, can, rs485 as the four
               above -, and only one a name, a set or the owner gave, never one a leg took): `found_by` says 'a leg
               of the lane <named leg>'. A leg BETWEEN two series parts (pin - capacitor -
               this leg - 0 ohm link - connector) shares no part; it is found from the leg beside it (`_between`);
  the share    a rule of KiCad sees the nets of ONE leg, so each of the n legs IN A ROW gets budget / n - of EVERY
               pair interface since B-415, and what the owner's knowledge limits in mm is shared out the same way
               (the skew of a USB pair: `cap_mm`, with `lane_cap_mm`; the length of a full-speed line)
               (`_in_a_row`: the usual lane has 2, a leg between makes it 3; a fork counts its trunk and one
               branch; the way ends on a leg whose lines share a part that drives or receives - no series part,
               no protection part): every leg inside its share keeps the sum inside the budget (sufficient, not
               necessary). The reason has `lane_budget_ps` and `legs`, and says that the series parts' own pads
               and their stagger add skew no rule of nets sees. Where a lane goes on behind its series parts as
               nets KiCad takes for no pair (`_goes_on`: Net-(U1B-PT80A) / Net-(U1B-PT80B)) that part has no rule
               and the leg that is a pair keeps the whole budget - said;
  the figure   which of a standard's figures the board gets is a property of the BOARD, not of a net: PCI Express
               on an ADD-IN CARD (`_is_add_in_card`: a lane ends on edge fingers - a part of eight and more
               contacts, all within `tune.card_edge_mm` of the outline, on BOTH outer layers; an M.2 key is one)
               gets `tune.budget_pcie_card_pair`, a system board `tune.budget_pcie_pair` - `said` says which, and
               why;
  too small    a lane's tolerance under 0.01 mm is listed with `rule: false` and `too_small` in its reason - no
               rule can hold it (the older interfaces keep their floor of 0.01 mm);
  two names    ONE CHANNEL, ONE SIGNAL (`_tighter`): where the legs of a lane carry different names (ulx4m: FPDI_D0+ / -
               at the FPGA, behind C32 / C33 the socket's HDMI0_TX0_P / _N) the leg with the LOOSER name takes the
               TIGHTER name's interface - sufficient whichever of the two is the true one; `found_by` says both
               names and that the owner's word decides otherwise (a leg the owner named is left as it is);
  the older    usb2, usb3, hdmi, ethernet, can, rs485 (B-415): THE SAME TWO RULES - a leg takes its lane's interface,
  interfaces   and each leg gets the lane's budget divided by the legs in a row. Until B-415 such a leg kept the
               interface's WHOLE budget on every leg (system76_launch's SuperSpeed pairs: 0.15 mm before AND behind
               their capacitors - the lane's sum could be twice the 5 mil) and an unnamed leg beside a USB pair
               stayed unnamed (buspirate5's USB_P / USB_N). What is NOT theirs: `_goes_on` - the sentence of a
               lane that goes on as nets no name pairs - is asked of the four lane interfaces alone (a USB pair
               whose lines go on behind their resistors as Net-(U1-PA11) / Net-(U1-PA12) is one leg with the whole
               budget, as it was, and no sentence says so), and their floor of 0.01 mm stays;
  a shared     a lane is cut by ONE part both its lines stand on as well (B-416; CHECKER-2's ten on cynthion,
  part         system76_launch and public_motormonster): a four-pad common-mode choke, a protection array wired
               flow-through, an array of two. `_behind` passes a part the pair shares where it is a JOINT of the lane:
               at most SERIES_PADS pads on SIGNAL nets (a USBLC6 has six pads, two of them supply), or a series part
               by the classification; no connector and no IC by the classification (`_end_parts`; a protection
               array is none of them); the line ENDS at it - beside the parts the pair shares it stands on ONE
               part at most (its chip, its socket, a series resistor; a pull resistor or a diode to a supply and a
               test point are not counted): a SHUNT array stands on nets that run on past it to the chip and the
               socket (olimex_esp32_poe TVS1 over the Ethernet TX and RX pairs) and is no joint; and the net behind
               meets the line on NO OTHER part (a chip and a socket of four pads with two pairs on both are ends).
               The pair's own two nets are never what lies behind: a resistor ACROSS the pair is no way on. `lane`
               then has `shared`: [the cutting parts both lines stand on]. Until B-416 such a lane was not seen:
               both legs kept the whole budget, and an unnamed leg behind the part stayed unnamed;
  the lane's   THE LANE'S SUM (B-418). The share is what a leg may take where nothing is known of the lane's other
  sum          legs - SUFFICIENT, NOT NECESSARY: on system76_launch a SuperSpeed leg 0.0811 mm apart (share 0.07) lay
               in a lane that took 0.0811 of its 0.15 mm, and USB 2.0 legs of 1.51, 1.53 and 1.86 mm (share 1.5) in
               lanes that took 1.98, 1.96 and 1.87 of the owner's 3 mm - held to their shares, `pcbx tune run` named
               two of them open and bent the other two. So a leg says, beside its share (`tolerance_mm`), what it may
               differ by where the lane's other legs take nothing (`reason.lane_tolerance_mm`: the tolerance it
               would have as the lane's only leg) and whether it ENDS its lane (`reason.lane_ends`), and where the
               lengths are known a leg is held to THE SUM OVER ITS ROW (`lane_state(found, lengths)`):
                 a row     the legs of a lane in a row as `_in_a_row` counts them (`lane_rows`: found from the
                           groups alone; a neighbour is taken both ways; a fork is a row a branch through its trunk);
                 taken     skew / lane_tolerance_mm of each leg - a pure number, so legs on other layers and under
                           other limits add up; a row is INSIDE where its legs take 1 at most;
                 in order  a leg is in order where every row of it is inside, or the leg is within its share (in a
                           row that is outside, the legs ABOVE their share are the ones that lack);
                 cap_mm    what the leg is held to: in a row that is inside what it takes as routed and ITS PART of
                           what the row has left ((1 - sum) / n), in a row that is outside its share; of several
                           rows the least; rounded DOWN to 0.0001 mm. The caps of a row add up to the lane's budget
                           at most - rules written to them never pass a lane that is outside, whatever is routed
                           anew afterwards (`the lane's budget less the other legs` for each leg would let two legs
                           use the same slack) -, and on the board they were written for they say what pcbx's own
                           account says.
               A leg whose row is not whole (a neighbour without a share: an unnamed pair, a leg without a rule) or
               has a net without a length (not routed through, not measurable) is held to its share, as before.
               THE RULE of such a leg (`_rules_of(group, clocks, lanes)`; `clocks_of` hands the lengths of the legs'
               nets with the bases'): every row of it inside - `"<rule_name>: within <cap> mm - the leg as routed
               (<skew> mm) and its part of what its lane has left: its <n> legs take <sum> of <whole> mm as these
               rules were written - write them again"`, `(constraint skew (max <cap>mm))`; else its share, as it was;
  lane to lane the lanes of ONE port with its clock lane are a group_skew of their own (`_lane_groups`:
               mipi_dphy_lanes, lvds_lanes, fpd_link_lanes; `group <interface> <port>`, its base the clock lane) -
               only where the port has a clock lane and a second lane and EVERY lane of it is one leg. A port
               whose lanes are in legs gets none, and its pairs say why: how the legs of two lanes add up, no rule
               over one leg's nets can say. PCI Express gets none at all - its receiver de-skews lane to lane
               (`tune.budget_pcie_lanes`, `tune.budget_pcie_card_lanes`: said with the figure).

THE TOLERANCE, by calculation:    tolerance_mm = budget_ps / delay_ps_per_mm, rounded DOWN to 0.01 mm
  budget   in this order of trust: the interface's own figure (the registry's `tune.budget_*`, each with its
           source); else a share (`tune.skew_share`) of the interface's least rise time; else of its unit interval;
           of a lane in n legs each leg gets the n-th part (THE LANES);
  delay    of the board's own stack-up (`tune.delay(layer)`: IPC-2141A) on the SLOWEST layer the group uses - the
           layers its tracks lie on, or, while it has none, the layers rules.json allows it;
  cap      where the owner's knowledge names a limit in mm (knowledge/preferences.yaml routing.usb) the smaller of
           the two is taken, and the reason says both.
A tolerance longer than the board's outline is no rule: the group is listed with it, and `rule` is false.

THE RULES (KiCad 9; measured on 9.0.6 - knowledge/research/length_tuning.md): a marked block at the end of the
COPY's <stem>.kicad_dru; the designer's own rules are not touched. Every group is written over its NET NAMES -
`(condition "A.NetName == '/USB_DP' || A.NetName == '/USB_DM'") (constraint skew (max 3mm))` - because KiCad pairs
nets only by the endings P / N and + / - (`within_diff_pairs` finds no pair in /USB_DP, /USB_DM), and its skew is
each net against the LONGEST net of the rule. A rule may be written with `(severity warning)` (`warn`): the route
does so in the copy it publishes for a group that does not stand inside on that board (B-402, D-066) - the owner
sees in KiCad's own DRC which groups are outside, and it is no error the run has added.

WHAT A TOLERANCE IS HELD AGAINST, AND THE FORM OF ITS RULE (B-414; CHECKER-2's finding of 2026-12-08: buspirate5's
Quad-SPI bus stands inside its budget against its clock - SD0 1.90 mm under it, SD1 5.43 mm over it, the tolerance
7.06 mm - and KiCad's skew rule fired three times, because SD0 and SD1 differ by 7.33 mm and the select was the
longest net of the rule). `compared` of a group_skew says which:
  "longest"  a pair, and the lanes of one port (their budget holds between ANY two lanes - `any_two` in INTERFACES):
             KiCad's skew IS the budget. `(constraint skew (max T))`, as before.
  "base"     a clocked bus - ULPI, SD, Quad-SPI, RGMII, HyperBus, SPI: the budget is between EACH SIGNAL AND ITS
             CLOCK (the group's `base`), either way (`compared_to_base`). KiCad has no constraint that names a
             reference net, so the rule is written round the base's ROUTED length L (`clocks`: {base: mm}, from
             `clocks_of(board, found)` - the caller hands the lengths of the board the rules are written for):
               window    "<rule name>: each net within T mm of <base> (L mm when these rules were written)" over
                         the nets but the base: `(constraint length (min L - T) (max L + T))` - EXACT by KiCad's
                         own count; and
               the base  "pcbx base <group>: <base> was L mm when these rules were written - write them again" over
                         the base alone: `(constraint length (min L - 0.01) (max L + 0.01))` - a window that has
                         gone STALE (the base was moved after the rules were written) shows as this violation.
             Where the base has no length yet (not routed through, no track): `(constraint skew (max 2 T))` over
             all the group's nets, its name says so - NECESSARY, NOT SUFFICIENT (each within T of the base keeps
             any two within 2 T; a board can keep 2 T and break T against its clock): pcbx's own account against
             the base (pcbx.tune.meander, pcbx.tune.stage) is the verdict that counts.
THE SELECT of a clocked bus (Quad-SPI's CS / SS - by the names, or by the pins of the flash) is NO MEMBER of the
match: `nets` are what is matched, the select is named in `left_out` [{"net", "why"}] with the reason (SELECT_SAID).
A PAD-TO-DIE LENGTH NO PACKAGE HAS (`die_length` of a pad in the board file: negative, or above
`tune.die_length_max_mm`): KiCad adds it into the net's length, so no length of that net is a length - the group is
listed with `rule: false` and `not_measurable: "die_length <value> mm on <ref>.<pad>"`, no rule is written and
nothing is tuned (hackrf_one's file carries -1518.485687 mm on 561 pads: every rule over such a net fired).

    group = {"id", "kind": pair_skew | group_skew | length, "interface", "what", "nets", "base": the clock | None,
             "tolerance_mm" | None, "window_mm": {"min", "max"} | None, "rule": bool, "rule_name", "found_by",
             "reason": {"budget_ps", "basis": interface | rise_time | unit_interval | user | None, "delay_ps_per_mm",
                        "layer", "calculated_mm", "cap_mm", "formula", "source", "said";
                        of a lane in legs also "lane_budget_ps", "legs", "lane_tolerance_mm", "lane_ends" (B-418);
                        "too_small": true where it is},
             a leg of a lane also "lane": {"cut_by": [refs], "other_legs": [[p, n], ...]};
             a group_skew also "compared": base | longest; a bus with a select also "left_out": [{"net", "why"}];
             a group with a pad-to-die length that is none also "not_measurable": "die_length <value> mm on <pad>"}
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .. import improve, params
from . import values  # noqa: F401 - the numbers of this package are declared there

SWITCH = "V2-LENGTH-TUNE"
BEGIN = "# pcbx length rules - begin (written by pcbx.tune: this block is written again on every run)"
END = "# pcbx length rules - end"
UNWRITABLE = "*?'\""          # a net name with one of these cannot be quoted in a rule condition
SUPPLY = ("gnd", "power_rail", "high_current", "switch_node")

# an interface: what it is called, the kind of group, and where its budget comes from (ONE of budget / rise / unit)
INTERFACES: Dict[str, dict] = {
    "usb2": {"what": "USB 2.0 data pair", "kind": "pair_skew", "budget": "tune.budget_usb2_hs",
             "caps": (("high_speed", "skew_max_mm"), ("full_speed", "skew_max_mm")),
             "note": "the speed of the pair is not known: the high-speed budget, and the smaller of the owner's two limits"},
    "usb2_hs": {"what": "USB 2.0 high-speed data pair", "kind": "pair_skew", "budget": "tune.budget_usb2_hs",
                "caps": (("high_speed", "skew_max_mm"),)},
    "usb2_fs": {"what": "USB full-speed data pair", "kind": "pair_skew", "rise": "tune.rise_usb2_fs",
                "caps": (("full_speed", "skew_max_mm"),), "length_max": ("full_speed", "length_max_mm")},
    "usb3": {"what": "USB 3.x SuperSpeed pair", "kind": "pair_skew", "budget": "tune.budget_usb3"},
    "hdmi": {"what": "HDMI / TMDS pair", "kind": "pair_skew", "budget": "tune.budget_hdmi"},
    "ethernet": {"what": "10/100 Ethernet pair", "kind": "pair_skew", "rise": "tune.rise_ethernet_100"},
    "can": {"what": "CAN bus pair", "kind": "pair_skew", "unit": "tune.unit_can"},
    "rs485": {"what": "RS-485 pair", "kind": "pair_skew", "unit": "tune.unit_rs485"},
    "ulpi": {"what": "ULPI bus", "kind": "group_skew", "budget": "tune.budget_ulpi"},
    "sdio": {"what": "SD / SDIO bus", "kind": "group_skew", "budget": "tune.budget_sdio"},
    "qspi": {"what": "Quad-SPI bus", "kind": "group_skew", "budget": "tune.budget_qspi"},
    "rgmii": {"what": "RGMII bus", "kind": "group_skew", "budget": "tune.budget_rgmii"},
    "hyperbus_data": {"what": "HyperBus data lines with their strobe", "kind": "group_skew", "budget": "tune.budget_hyperbus_data"},
    "hyperbus_clock": {"what": "HyperBus clock with its data lines", "kind": "group_skew", "budget": "tune.budget_hyperbus_clock"},
    "hyperbus_pair": {"what": "HyperBus differential clock", "kind": "pair_skew", "budget": "tune.budget_hyperbus_pair"},
    "spi": {"what": "SPI bus", "kind": "group_skew", "unit": "tune.unit_spi"},
    # C-617 (D-068) - LANES: a pair of one of these is one channel from the pin to the connector, through the series
    # parts that cut it (LANE_INTERFACES); and the lanes of one port with its clock lane (LANES_OF)
    "pcie": {"what": "PCI Express lane", "kind": "pair_skew", "budget": "tune.budget_pcie_pair",
             "budget_card": "tune.budget_pcie_card_pair", "lanes": ("tune.budget_pcie_lanes", "tune.budget_pcie_card_lanes")},
    "mipi_dphy": {"what": "MIPI D-PHY lane (CSI-2 / DSI)", "kind": "pair_skew", "budget": "tune.budget_mipi_dphy_pair"},
    "lvds": {"what": "LVDS pair", "kind": "pair_skew", "budget": "tune.budget_lvds_pair"},
    "fpd_link": {"what": "FPD-Link I / OpenLDI pair", "kind": "pair_skew", "budget": "tune.budget_fpd_link_pair"},
    # (`any_two`, B-414: the budget of these holds between ANY two of the group's nets - lane to clock lane AND lane to
    # lane -, so KiCad's skew is their rule; every other group_skew is held against its base: `compared_to_base`)
    "mipi_dphy_lanes": {"what": "MIPI D-PHY lanes of one port with its clock lane", "kind": "group_skew",
                        "budget": "tune.budget_mipi_dphy_lanes", "any_two": True},
    "lvds_lanes": {"what": "LVDS pairs of one link with its clocks", "kind": "group_skew", "budget": "tune.budget_lvds_lanes",
                   "any_two": True},
    "fpd_link_lanes": {"what": "FPD-Link I / OpenLDI pairs of one link with its clock pair", "kind": "group_skew",
                       "budget": "tune.budget_fpd_link_lanes", "any_two": True},
}
LANE_INTERFACES = ("pcie", "mipi_dphy", "lvds", "fpd_link")
LANES_OF = {"mipi_dphy": "mipi_dphy_lanes", "lvds": "lvds_lanes", "fpd_link": "fpd_link_lanes"}
PCIE_LANE = re.compile(r"(?:^|[^A-Z0-9])PE[RT]_?\d+$")       # the stem of M2_PET0_P, PCIE_PER3_N: a lane by its number
NO_LANE = re.compile(r"(?:REF_?CLK|CLK_?REQ|(?:^|[^A-Z])CLK)\d*$")     # PCIE_REFCLK, PCIE_CLK: the reference clock is no lane
PORT = re.compile(r"^(?P<port>.*?)[_.]?(?P<lane>D_?\d+|C|CK|CLK|CLOCK)$")      # CAM0_D1 -> CAM0, D1; DSI0_C -> DSI0, C
ADC_BIT_CLOCK = re.compile(r"^(?:LCLK|DCO|DCLK)$")           # an ADC's serial LVDS output: its bit clock,
ADC_FRAME_CLOCK = re.compile(r"^(?:FCLK|FCO|FRAME)$")        # its frame clock
ADC_DATA = re.compile(r"^(?:D|OUT|DATA)_?\d+[A-D]?$")       # and its data pairs: D1A, D1B, OUT3
# the signals of a clocked bus by the net's last name (upper case): stem, signal; `clock` says which signal is the clock
BUSES: Tuple[Tuple[str, "re.Pattern", "re.Pattern"], ...] = (
    ("ulpi", re.compile(r"^(?P<stem>.*ULPI[A-Z0-9]*?)[_.]?(?P<signal>D(?:ATA)?_?[0-7]|CLK(?:OUT)?|DIR|NXT|STP)$"),
     re.compile(r"^CLK(?:OUT)?$")),
    ("sdio", re.compile(r"^(?P<stem>.*?(?:SDIO|SDMMC|MMC|SD)\d*)[_.]?(?P<signal>CLK|CK|SCK|CMD|D(?:AT)?_?[0-7])$"),
     re.compile(r"^(?:CLK|CK|SCK)$")),
    ("qspi", re.compile(r"^(?P<stem>.*?(?:QSPI|QUADSPI|OCTOSPI|OSPI|XSPI)[A-Z0-9]*?)[_.]?"
                        r"(?P<signal>CLK|SCK|SCLK|S?IO_?[0-7]|D_?[0-7]|N?CS|SS)$"),
     re.compile(r"^(?:CLK|SCK|SCLK)$")),
    ("rgmii", re.compile(r"^(?P<stem>.*?RGMII[A-Z0-9]*?[_.]?(?:TX|RX))[_.]?(?P<signal>C|CLK|D_?[0-3]|CTL|EN|DV)$"),
     re.compile(r"^(?:C|CLK)$")),
)
RGMII_DATA = re.compile(r"^D_?([0-3])$")                    # RGMII has four data lines a direction (RMII: two)
# ... and names that are asked AFTER the flash found by its pins (B-404): the RP2040's own - QSPI_SCLK, QSPI_SS,
# QSPI_SD0..3. Asked first they would take the nets of a flash that five clean boards find by its pins, and rename it
BUSES_LATE: Tuple[Tuple[str, "re.Pattern", "re.Pattern"], ...] = (
    ("qspi", re.compile(r"^(?P<stem>.*?(?:QSPI|QUADSPI|OCTOSPI|OSPI|XSPI)[A-Z0-9]*?)[_.]?"
                        r"(?P<signal>CLK|SCK|SCLK|S?IO_?[0-7]|S?D_?[0-7]|N?CS|SS)$"),
     re.compile(r"^(?:CLK|SCK|SCLK)$")),
)
# ... and a bus that never says its name, by its SIGNAL SET under one stem (a stem may be empty: then the sheet is
# the stem): interface, how a name splits, which signal is the clock, when the set is that interface's
BY_SIGNALS: Tuple[Tuple[str, "re.Pattern", "re.Pattern", object], ...] = (
    ("ulpi", re.compile(r"^(?P<stem>.*?)[_.]?(?P<signal>D(?:ATA)?_?[0-7]|CLK(?:OUT)?|DIR|NXT|STP)$"), re.compile(r"^CLK(?:OUT)?$"),
     lambda signals: {"DIR", "NXT", "STP"} <= set(signals) and sum(1 for name in signals if name[0] == "D" and name[-1].isdigit()) >= 4),
    ("sdio", re.compile(r"^(?P<stem>.*?)[_.]?(?P<signal>CLK|CK|CMD|D(?:AT)?_?[0-3])$"), re.compile(r"^(?:CLK|CK)$"),
     lambda signals: "CMD" in signals and any(name[0] == "D" and name[-1].isdigit() for name in signals)),
)
# HyperBus (HyperRAM, HyperFlash): the strobe RWDS and the data lines DQ0..7 under one stem, clocked by CK (and CK#)
HYPERBUS = re.compile(r"^(?P<stem>.*?)[_.]?(?P<signal>DQ_?[0-7]|RWDS|CK#?|~\{CK\}|N?CK)$")
# a Quad-SPI flash by what the PART's pins are called (the nets of a configuration flash often say nothing: IO0..IO3,
# FPGA_FLASH_CLK, ~{CS} on the benchmark's cynthion): the four lines IO0..IO3, its clock, its select
FLASH_LINE = re.compile(r"(?:^|[^A-Z0-9])(?:S?IO|DQ)_?([0-3])(?:[^A-Z0-9]|$)")     # IO0, SIO1, DQ2, DI(IO0), ~{HOLD}/IO3
FLASH_CLOCK = re.compile(r"^(?:S?CLK|SCK|C)$")
FLASH_SELECT = re.compile(r"^(?:~\{)?(?:N?CS|SS|S|CE)#?\}?$")
FLASH_PADS = (6, 24)                                       # SOIC-8 / WSON-8 with a pad, SOIC-16, BGA-24
# ... a serial NOR flash of a family that has four lines says so by its VALUE (W25Q128JVSIQ, IS25LP128, MX25L3233F);
# there, and only there, the pins of the plain SPI names are the lines 0 to 3 (buspirate5's U102: CLK, CS, DI, DO, WP,
# HOLD) - each word of a pin's name is asked: DI(IO0), ~{HOLD}/~{RESET}, WP#
FLASH_FAMILY = re.compile(r"W25Q|IS25|MX25")
FLASH_NAMED = ((0, re.compile(r"^(?:DI|SI|SDI|MOSI)$")), (1, re.compile(r"^(?:DO|SO|SDO|MISO)$")),
               (2, re.compile(r"^N?WP#?$")), (3, re.compile(r"^N?(?:HOLD|RESET)#?$")))
MARKUP = re.compile(r"[~_^]\{([^{}]*)\}")                   # KiCad's markup in a name: IO_{0} -> IO0, ~{WP} -> WP
PLAIN_SPI = re.compile(r"^SPI\d*$")                         # a bus v1's classification calls SPI, SPI1 ...: a general SPI bus
SERIES_PADS = 4                                             # a part a line passes THROUGH has at most this many pads: a
#                                                             capacitor, a resistor, a 0 ohm link, an array of two
# ... or it is what v1's classification calls one of these, however many pads it has (an array of four has eight)
SERIES_KINDS = ("resistor", "resistor_network", "capacitor", "inductor", "ferrite_bead", "jumper", "net_tie")
NUMBERED_LANE = re.compile(r"(?:^|[^A-Z])D\d+$")              # the stem of D0+ / D0-, CAM0_D1_P / CAM0_D1_N (not SD1+)
NUMBERED_SAID = "; its names say a numbered data lane (MIPI CSI-2 / DSI, FPD-Link, LVDS ...) and not of which bus"
PULL = re.compile(r"(?:^|[^A-Z0-9])PULL(?:UP|DOWN|DN)?(?:[^A-Z0-9]|$)")     # a line that switches a pull resistor
# PCI on an add-in card: no signal is matched to another - every trace has a length WINDOW of its own, from the contact
# of the card's edge connector to the PCI device (PCI Local Bus Specification 2.3, section 4.4.3.1)
PCI = re.compile(r"^(?P<stem>.*?)[_.]?(?P<signal>AD_?\d{1,2}|C(?:/|\{SLASH\})?_?BE#?_?[0-3]#?|PAR|FRAME#?|IRDY#?|TRDY#?|STOP#?|"
                 r"DEVSEL#?|IDSEL|LOCK#?|PERR#?|SERR#?|REQ#?|GNT#?|CLK|RST#?|INT[A-D]#?)$")
PCI_OWN = re.compile(r"^(?:CLK|RST#?|INT[A-D]#?)$")       # system and interrupt pins: not under the limit of the bus signals
PCI_MUST = ("FRAME", "IRDY", "TRDY", "DEVSEL")            # with sixteen address / data lines and more: this is a PCI bus
WINDOWS = {"pci": "PCI bus signals of an add-in card", "pci_clock": "PCI clock of an add-in card"}
# the two lines of a pair: a stem and a sign; `tail` is the bracket of a net KiCad named itself - Net-(J2-SSTX+)
POLARITY = re.compile(r"^(?P<stem>.+?)(?P<sign>_P|_N|\+|-|DP|DM|DN|P|N)(?P<tail>\)?)$")
OTHER_SIGN = {"_P": ("_N",), "_N": ("_P",), "+": ("-",), "-": ("+",), "DP": ("DM", "DN"), "DM": ("DP",), "DN": ("DP",), "P": ("N",), "N": ("P",)}
POSITIVE = ("_P", "+", "DP", "P")
SPI_SIGNAL = re.compile(r"(?:^|[_.])(?P<signal>SCK|SCLK|CLK|MOSI|MISO|SDO|SDI|COPI|CIPO)$")
SPI_CLOCK = ("SCK", "SCLK", "CLK")
# B-414 - THE SELECT of a clocked bus is no member of its match (module text). Among a bus's signals by name (BUSES,
# BUSES_LATE) it is CS / NCS / SS; of a flash found by its pins it is the pin FLASH_SELECT names. Why, in the words
# every group says (the figure as a search quotes the sheet - W25Q128JV rev. F of 2018-03-27, AC table 9.6 -, 'as
# quoted' like C-617's sources: the sheet's own page was not opened):
SELECT_SIGNAL = re.compile(r"^(?:N?CS|SS)$")
SELECT_SAID = ("the select frames a transfer - it is low from before the first clock edge until after the last - and is no line of "
               "the data's timing: what it needs is its setup and hold to the clock, nanoseconds (Winbond W25Q128JV rev. F, section "
               "9.6: tSLCH and tCHSL at least 3 ns - some hundred millimetres of track). No length of a board breaks that, so it is "
               "not matched to the clock and stands in no rule")
# ... and what a group_skew says about the comparison its tolerance is held by (`compared`; module text)
COMPARED_BASE = ("the tolerance is held between EACH net and {base}, the group's base, either way - KiCad's skew constraint holds "
                 "every net against the LONGEST net of its rule instead, so the group's rule is a length window round the routed "
                 "length of {base} (and, while that has no length, a skew of twice the tolerance: necessary, not sufficient)")
COMPARED_LONGEST = ("the budget holds between ANY two of these nets, so KiCad's skew constraint - every net against the longest of "
                    "the rule - is the group's rule ({base} is the net the tuning lengthens first)")
BASE_HAIR_MM = 0.01                                        # the base's own rule: its length as written, within this either way


class TuneError(ValueError):
    """An input of pcbx.tune that is not well formed."""


class SwitchOff(RuntimeError):
    """The length rules were asked for while V2-LENGTH-TUNE is off: with every v2 switch off pcbx is v1.0.0."""


def _leaf(net: str) -> str:
    return net.rsplit("/", 1)[-1].upper()


def _natural(text: str):
    return [int(piece) if piece.isdigit() else piece.lower() for piece in re.split(r"(\d+)", text)]


def _owners_word(classes: Optional[dict]) -> Dict[str, str]:
    """{net: interface} of the board's knowledge file (`tune: {interfaces: {...}}`), where it has one."""
    path = (classes or {}).get("user_file")
    if not path:
        return {}
    try:
        import yaml
        from .. import ROOT
        file = Path(path) if Path(path).is_file() else Path(ROOT) / str(path)
        data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    named = ((data.get("tune") or {}).get("interfaces") or {}) if isinstance(data, dict) else {}
    return {str(net): str(interface) for net, interface in named.items()} if isinstance(named, dict) else {}


def _unmarked(name: str) -> str:
    """A pin's or a net's name without KiCad's markup: DI/IO_{0} -> DI/IO0, ~{WP} -> WP, ~{HOLD}/~{RESET} -> HOLD/RESET."""
    before = None
    while before != name:
        before, name = name, MARKUP.sub(r"\1", name)
    return name


def _is_pull(*nets: str) -> bool:
    """A line that switches a pull resistor (ulx4m: USB_FPGA_PULL_D+ / _D-, an FPGA pin to two diodes each) carries a
    static level: no data pair, whatever its ending and whoever calls it one."""
    return any(PULL.search(_leaf(net)) for net in nets)


def _series_parts(classes: Optional[dict]) -> set:
    """The parts v1's classification calls a series part (SERIES_KINDS): a line passes through them however many pads
    they have - a resistor network of four has eight. Where the classification says nothing the pad count decides."""
    return {ref for ref, part in ((classes or {}).get("parts") or {}).items() if (part or {}).get("class") in SERIES_KINDS}


def _end_parts(classes: Optional[dict]) -> set:
    """B-416 - the parts v1's classification calls an END of a line: a connector, an IC (pcbx.classify.IC_PARTS) - but
    no protection array: a USBLC6 wired flow-through is a joint of its lane (system76_launch, public_motormonster).
    Such a part is no way THROUGH for a pair that shares it, however few pads it has. Where the classification names
    no part nothing is asked of it."""
    parts = (classes or {}).get("parts") or {}
    if not parts:
        return set()
    from ..classify import IC_PARTS
    kinds = [kind for kind in IC_PARTS if kind != "protection"] + ["connector"]
    return {ref for ref, part in parts.items() if (part or {}).get("class") in kinds}


def _numbered_lane(net: str) -> bool:
    """D0+ / D0-, CAM0_D1_P / CAM0_D1_N: the name says a NUMBERED DATA LANE - a pair by its name, of a bus the name
    does not say (where the names say USB, `pair_interface` answers usb2)."""
    match = POLARITY.match(_leaf(net))
    return bool(match and NUMBERED_LANE.search(match.group("stem")))


def _behind(pads: dict, kinds: dict, net: str, not_through: Sequence[str] = (), series: Sequence[str] = (),
            own: Sequence[str] = (), ends: Sequence[str] = ()) -> Dict[str, set]:
    """{a net behind a series part of `net`: {the parts it is reached through}} - the parts of at most SERIES_PADS pads
    that the line ends on, and those of `series` (not those of `not_through`), and what stands on their other pads:
    no supply, not the line itself.
    B-416 - `own`: the two nets of the PAIR the line belongs to. Where they are handed in, a part of `not_through`
    (the parts BOTH lines of the pair stand on) is passed too where it is a JOINT of the lane (module text: a shared
    part): at most SERIES_PADS pads on signal nets or one of `series`; none of `ends` (a connector, an IC by the
    classification); the line ENDS at it - beside the pair's joints it stands on one part at most, a part to a
    supply and a test point not counted (a shunt array stands on nets that run on past it); and only to a net that
    meets the line on NO OTHER part. The pair's own nets are never what lies behind a part: a resistor across the
    pair is no way on. Without `own` nothing of this is asked."""
    found: Dict[str, set] = {}

    def supply(name: str) -> bool:
        return (kinds.get(name) or {}).get("class") in SUPPLY

    stands = {pad.fp.ref: pad.fp for pad in pads.get(net) or ()} if own else {}
    joints = {ref for ref, part in stands.items() if ref in not_through and ref not in ends
              and (ref in series or sum(1 for one in part.pads if one.net and not supply(one.net)) <= SERIES_PADS)}
    reached = [ref for ref, part in stands.items() if ref not in joints and len(part.pads) >= 2
               and not (len(part.pads) == 2 and any(one.net and one.net != net and supply(one.net) for one in part.pads))]
    if len(reached) > 1:                                    # the line runs on past what the pair shares: no joint (a shunt)
        joints = set()
    for pad in pads.get(net) or ():
        part = pad.fp
        shared = part.ref in not_through
        if (shared and part.ref not in joints) or (not shared and len(part.pads) > SERIES_PADS and part.ref not in series):
            continue
        for other in part.pads:
            far = other.net
            if not far or far == net or far in own or far not in pads or supply(far):
                continue
            if shared and ({one.fp.ref for one in pads[far]} & set(stands)) - {part.ref}:
                continue                                    # they meet on another part too: not in series through this one
            found.setdefault(far, set()).add(part.ref)
    return found


def _lane(pads: dict, kinds: dict, p_net: str, n_net: str, common: Sequence[str], series: Sequence[str] = (),
          ends: Sequence[str] = ()) -> Optional[dict]:
    """B-404 - a pair on ONE common part that no name explains is still a pair where it is A LANE CUT BY A SERIES
    PART: each line ends on a part of its own of at most SERIES_PADS pads (a blocking capacitor, a 0 ohm link, a
    series resistor), and the nets behind the two lines' parts are AGAIN a pair by name - the same stem, the two
    signs (POLARITY; the lane may swap its polarity on the way). -> {"cut_by": [the parts], "other_legs": [[p, n],
    ...]} (a lane that forks has two), or None: the two inputs of an op-amp share one part and have a resistor each,
    but nothing behind those is a pair.
    B-416: the cut may be ONE part both lines stand on - a four-pad common-mode choke, an array of two (`_behind`
    with the pair's own nets; `ends`: the parts the classification calls a connector or an IC): the lane then also
    has "shared": [the cutting parts that are common to its lines]."""
    own = (p_net, n_net)
    far_p = _behind(pads, kinds, p_net, common, series, own, ends)
    far_n = _behind(pads, kinds, n_net, common, series, own, ends)
    legs, cut = [], set()
    for far in sorted(far_p, key=_natural):
        match = POLARITY.match(far)
        if not match:
            continue
        stem, sign, tail = match.group("stem"), match.group("sign"), match.group("tail")
        twin = next((stem + ending + tail for ending in OTHER_SIGN[sign] if stem + ending + tail in far_n), None)
        if twin is None:
            continue
        leg = [far, twin] if sign in POSITIVE else [twin, far]
        if leg not in legs:                                 # (B-416: through a part both lines stand on each line finds both)
            legs.append(leg)
        cut |= far_p[far] | far_n[twin]
    if not legs:
        return None
    lane = {"cut_by": sorted(cut, key=_natural), "other_legs": legs}
    shared = sorted(cut & set(common), key=_natural)
    if shared:                                              # B-416 (a lane cut by parts of its lines' own has no such key)
        lane["shared"] = shared
    return lane


def _lane_said(lane: dict) -> str:
    """What `found_by` says of a pair's lane: through which parts its lines go on, and as which nets. B-416: a part
    BOTH lines stand on (`shared`) is said as that - the words of a lane cut by parts of its lines' own are as they
    were."""
    legs = "; ".join(f"{first} / {second}" for first, second in lane["other_legs"])
    shared = list(lane.get("shared") or ())
    apart = [ref for ref in lane["cut_by"] if ref not in shared]
    if not shared:
        return f"each line goes on through a part of its own ({', '.join(apart)}) as {legs}: a lane cut by series parts"
    if not apart:
        one = len(shared) == 1
        return (f"both lines go on through {'ONE part' if one else 'parts'} they share ({', '.join(shared)}) as {legs}: a lane cut "
                f"by {'a series part' if one else 'series parts'} of both its lines")
    return (f"each line goes on through a part of its own ({', '.join(apart)}), and both through {', '.join(shared)} which "
            f"they share, as {legs}: a lane cut by series parts")


def _goes_on(pads: dict, kinds: dict, p_net: str, n_net: str, common: Sequence[str], series: Sequence[str] = (),
             ends: Sequence[str] = ()) -> Optional[dict]:
    """C-617 - a lane that goes on behind series parts as nets NO name makes a pair (ulx4m: DSI0_D0_P behind R25 as
    Net-(U1B-PT80A), DSI0_D0_N behind R37 as Net-(U1B-PT80B)): {"through": [the parts], "as": [the two nets]} where
    each line has such a part of its own and the nets behind the two meet on one part; else None. That part of the
    lane has no rule - KiCad takes the two nets for no pair - and the leg that IS a pair says so. B-416: the part may
    be ONE that both lines stand on (an array of two), as in `_lane`."""
    own = (p_net, n_net)
    far_p = _behind(pads, kinds, p_net, common, series, own, ends)
    far_n = _behind(pads, kinds, n_net, common, series, own, ends)
    for first in sorted(far_p, key=_natural):
        for second in sorted(far_n, key=_natural):
            if first == second:
                continue
            meet = ({pad.fp.ref for pad in pads[first]} & {pad.fp.ref for pad in pads[second]}) - set(common)
            if meet:
                return {"through": sorted(far_p[first] | far_n[second], key=_natural), "as": [first, second]}
    return None


def _ends(pads: dict, kinds: dict, net: str, series: Sequence[str] = ()) -> set:
    """The parts a signal ends on: those of more than SERIES_PADS pads on the net itself (no part of `series`), and
    those behind its series parts (a source resistor, a resistor network: the line goes on as another net) - one
    step."""
    found = {pad.fp.ref for pad in pads.get(net) or () if len(pad.fp.pads) > SERIES_PADS and pad.fp.ref not in series}
    for far in _behind(pads, kinds, net, (), series):
        found |= {pad.fp.ref for pad in pads[far] if len(pad.fp.pads) > SERIES_PADS and pad.fp.ref not in series}
    return found


def _is_rgmii(pads: dict, kinds: dict, members: Dict[str, str], clock: str, series: Sequence[str] = ()) -> Tuple[bool, str]:
    """B-404 - is a bus that the net names call RGMII one? (yes | no, why not). RGMII has FOUR data lines a direction
    - two are RMII, whatever the socket's nets are called (ulx4m: RGMII_TXD0, RGMII_TXD1 on a LAN8720A) - and its
    clock runs with them from the MAC to the PHY: the clock and every data line end on the same TWO parts (through
    a series resistor where one stands in the line, through a resistor network where the classification names it
    one). A clock that reaches one of them alone belongs to another circuit, and a rule would match the bus to it."""
    data = {int(match.group(1)): net for net, signal in members.items() for match in [RGMII_DATA.match(signal)] if match}
    if sorted(data) != [0, 1, 2, 3]:
        return False, f"{len(data)} data line(s) of the direction, where RGMII has four"
    ends = [_ends(pads, kinds, net, series) for net in [clock] + [data[number] for number in range(4)]]
    if len(set.intersection(*ends)) < 2:
        return False, "its clock does not end on the two parts its data lines run between"
    return True, ""


def _between(pads: dict, kinds: dict, found: List[dict], taken: set, series: Sequence[str] = (), ends: Sequence[str] = ()) -> None:
    """C-617 - A LEG BETWEEN TWO SERIES PARTS (pin - capacitor - THIS LEG - 0 ohm link - connector): its two lines share
    no part, so no pair of names finds it. It is found from the leg beside it, whose lane names it (`other_legs`), and
    is a pair with a lane of its own - where it GOES ON TO BOTH SIDES (two other legs and more); `found` and `taken`
    get it, and what it names in turn is asked the same. A far leg that ends on two connectors of its own goes on
    nowhere: it stays what B-404 made it - named by the leg before it, no pair of its own."""
    row = [entry for entry in found if entry.get("lane")]
    while row:
        entry = row.pop(0)
        for p_net, n_net in entry["lane"]["other_legs"]:
            if p_net in taken or n_net in taken or _is_pull(p_net, n_net):
                continue
            if len(pads.get(p_net) or ()) < 2 or len(pads.get(n_net) or ()) < 2:
                continue
            common = {pad.fp.ref for pad in pads[p_net]} & {pad.fp.ref for pad in pads[n_net]}
            lane = _lane(pads, kinds, p_net, n_net, common, series, ends)
            if lane is None or len(lane["other_legs"]) < 2:
                continue
            legs = "; ".join(f"{first} / {second}" for first, second in lane["other_legs"])
            leg = {"p": p_net, "n": n_net, "interface": pair_interface(p_net, n_net), "lane": lane,
                   "found_by": (f"net names that differ by their polarity alone, on {len(common)} common part(s): a leg of the "
                                f"lane {entry['p']} / {entry['n']} BETWEEN its series parts ({', '.join(lane['cut_by'])}), which "
                                f"goes on as {legs}")}
            found.append(leg)
            taken |= {p_net, n_net}
            row.append(leg)


def _ends_lane(pads: dict, entry: dict, passed: Sequence[str] = ()) -> bool:
    """Does this leg END its lane (C-617, `_in_a_row`)? So where its two lines share a part that drives or receives - of
    more than SERIES_PADS pads, no series part and no protection part (`passed`), no part that cuts the lane (B-416).
    B-418: every leg says it (`reason.lane_ends`) - the rows of a lane are found from its legs alone (`lane_rows`)."""
    first = {pad.fp.ref: pad.fp for pad in pads.get(entry["p"]) or ()}
    shared = set(first) & {pad.fp.ref for pad in pads.get(entry["n"]) or ()}
    joints = set((entry.get("lane") or {}).get("shared") or ())       # B-416: a part that CUTS the lane is no end of it
    return any(len(first[ref].pads) > SERIES_PADS and ref not in passed and ref not in joints for ref in shared)


def _in_a_row(pads: dict, legs: Dict[Tuple[str, str], dict], leg: dict, passed: Sequence[str] = ()) -> int:
    """C-617 - THE LEGS OF A LANE IN A ROW, seen from `leg`: itself and the longest way on through its other legs, up to
    a leg that ENDS the lane - one whose two lines share a part that drives or receives (of more than SERIES_PADS
    pads; no series part and no protection part: `passed`) - or one nothing goes on from. The usual lane (pin -
    capacitor - connector) has 2; a leg between two series parts makes it 3 and stands in the middle of its way (the
    two longest ways on from it are added); a FORK counts its trunk and its longest branch - the trunk hangs on the
    pin that drives both branches, and the way of a branch ends there."""
    def ends(entry: dict) -> bool:
        return _ends_lane(pads, entry, passed)

    def beyond(entry: Optional[dict], seen: frozenset) -> int:
        if entry is None or not entry.get("lane") or ends(entry):
            return 1
        ways = [beyond(legs.get((first, second)), seen | {(first, second)})
                for first, second in entry["lane"]["other_legs"] if (first, second) not in seen]
        return 1 + max(ways, default=0)

    start = (leg["p"], leg["n"])
    ways = sorted((beyond(legs.get((first, second)), frozenset({start, (first, second)}))
                   for first, second in leg["lane"]["other_legs"]), reverse=True)
    return 1 + (ways[0] if ends(leg) or len(ways) < 2 else ways[0] + ways[1])


def _pairs(board, classes: dict) -> List[dict]:
    """Every differential pair: those of the classification, then those the net names show."""
    pads = board.net_pads()
    kinds = (classes or {}).get("nets") or {}
    series = _series_parts(classes)
    ends = _end_parts(classes)                            # B-416: no way through for a pair that shares them
    found, taken = [], set()
    for pair in (classes or {}).get("pairs") or []:
        p_net, n_net = pair["p"], pair["n"]
        if _is_pull(p_net, n_net):                        # (v1's classification calls USB_FPGA_PULL_D+ / _D- a usb pair)
            continue
        if p_net in pads and n_net in pads and p_net not in taken and n_net not in taken:
            interface = {"usb": "usb2", "can": "can", "ethernet": "ethernet", "rs485": "rs485"}.get(pair.get("kind"))
            said = f"v1's classification: {pair.get('kind')} pair"
            named = pair_interface(p_net, n_net)
            if named == "usb3" and pair.get("kind") == "usb":
                # v1 calls every pair of a USB port `usb`; a TX / RX pair of it is SuperSpeed and has that budget
                # (system76_launch: /USB/CR_TX1D+ behind its capacitors - 3 mm would be twenty times too loose)
                interface, said = "usb3", said + "; its names say a SuperSpeed pair"
            elif interface is None and named:
                interface, said = named, said + f"; its names say {INTERFACES[named]['what']}"
            entry = {"p": p_net, "n": n_net, "interface": interface}
            common = {pad.fp.ref for pad in pads[p_net]} & {pad.fp.ref for pad in pads[n_net]}
            lane = _lane(pads, kinds, p_net, n_net, common, series, ends) if common else None  # C-617: a leg knows its lane
            if lane is not None:
                entry["lane"] = lane
                said += f"; {_lane_said(lane)}"
            entry["found_by"] = said
            found.append(entry)
            taken |= {p_net, n_net}
    for net in sorted(pads, key=_natural):
        if net in taken or len(pads[net]) < 2 or (kinds.get(net) or {}).get("class") in SUPPLY:
            continue
        match = POLARITY.match(net)
        if not match or match.group("sign") not in POSITIVE:
            continue
        stem, sign, tail = match.group("stem"), match.group("sign"), match.group("tail")
        other = next((stem + ending + tail for ending in OTHER_SIGN[sign]
                      if stem + ending + tail in pads and stem + ending + tail not in taken), None)
        if other is None or len(pads[other]) < 2 or (kinds.get(other) or {}).get("class") in SUPPLY:
            continue
        if _is_pull(net, other):
            continue
        parts_p, parts_n = {pad.fp.ref for pad in pads[net]}, {pad.fp.ref for pad in pads[other]}
        common = parts_p & parts_n
        interface = pair_interface(net, other)
        numbered = interface is None and _numbered_lane(net)
        # two nets of one pair hang on the same parts - on ONE same part where the names say what the pair is (also
        # where they say a numbered data lane and not of which bus: ulx4m's DSI0_D0_P / _N, each line through a
        # resistor of its own to the FPGA): each line of such a pair often ends in a part of its own (a blocking
        # capacitor, a series resistor) - and on ONE where the pair is a lane that such parts cut and that goes on
        # behind them as a pair again (B-404)
        # C-617: EVERY pair with a common part is asked for its lane - B-404 asked a pair on ONE common part that no name
        # explains; a leg of a named lane on two (an array of diodes beside the connector) has to share the lane's budget
        # as well - of every pair interface (B-415)
        asks = len(common) >= 1
        lane = _lane(pads, kinds, net, other, common, series, ends) if asks else None
        goes_on = (_goes_on(pads, kinds, net, other, common, series, ends)
                   if asks and lane is None and interface in LANE_INTERFACES else None)
        if len(common) < (1 if interface or numbered else 2) and lane is None:
            continue
        other_sign = other[len(stem):len(other) - len(tail)] if tail else other[len(stem):]
        said = (f"net names that differ by their polarity alone ({sign.strip('_')} / {other_sign.strip('_')}), on "
                f"{len(common)} common part(s)")
        entry = {"p": net, "n": other, "interface": interface}
        if lane is not None:
            entry["lane"] = lane
            said += f" ({', '.join(sorted(common, key=_natural))}); {_lane_said(lane)}"
        if goes_on is not None:                           # (C-617: a lane whose far part no name makes a pair)
            entry["goes_on"] = goes_on
            said += (f"; behind {', '.join(goes_on['through'])} its lines go on as {goes_on['as'][0]} / {goes_on['as'][1]}, which "
                     f"no name makes a pair")
        if numbered:
            said += NUMBERED_SAID
        entry["found_by"] = said
        found.append(entry)
        taken |= {net, other}
    _between(pads, kinds, found, taken, series, ends)     # C-617: a leg between two series parts, from the leg beside it
    passed = set(series) | {ref for ref, part in ((classes or {}).get("parts") or {}).items()
                            if (part or {}).get("class") == "protection"}
    legs = {(entry["p"], entry["n"]): entry for entry in found}
    for entry in found:                                   # ... and how many legs each lane has in a row
        if entry.get("lane"):
            entry["in_a_row"] = _in_a_row(pads, legs, entry, passed)
            entry["ends_lane"] = _ends_lane(pads, entry, passed)       # B-418: where the rows of its lane end
    return found


def pair_interface(p_net: str, n_net: str) -> Optional[str]:
    """The interface the NAMES of a pair show, None where they show none (then the pair gets no tolerance - said):
    hdmi   TMDS / HDMI / DVI in the names;
    usb3   SSTX / SSRX / USB3 in the names, or a TX / RX pair (TX, RX1, TX1D ...) of something named USB;
    usb2   the data pair of USB as it is named everywhere: D+ / D- (also U1D+, PHY_D+, D_P) where no letter stands
           before the D - LED+ / LED- is no USB - and DP / DM where the stem ends there or says USB. A D WITH A
           NUMBER (D0+, D1_P) is a numbered lane of whatever the bus is - MIPI CSI-2 / DSI, FPD-Link, LVDS: it is USB
           only where the names say USB (system76_launch's /USB/CL_D0+; ulx4m's CAM0_D0_P and FPDI_D2+ were given
           USB's 3 mm before B-404).
    A line that switches a pull resistor (..._PULL_D+) is none of them."""
    words = (p_net + " " + n_net).upper()
    if _is_pull(p_net, n_net):
        return None
    match = POLARITY.match(_leaf(p_net))
    stem, sign = (match.group("stem"), match.group("sign")) if match else (_leaf(p_net), "")
    if re.search(r"TMDS|HDMI|DVI", words):
        return "hdmi"
    # C-617: the lanes the registry names - by the nets' OWN names (the sheet's name is not asked: a sheet 'PCIe' holds
    # more than lanes)
    leafs = _leaf(p_net) + " " + _leaf(n_net)
    if re.search(r"PCIE|PCI_?EXPRESS", leafs) or PCIE_LANE.search(stem):
        return None if NO_LANE.search(stem) else "pcie"       # (its 100 MHz reference clock is no lane)
    if re.search(r"MIPI|D_?PHY|(?:^|[^A-Z])[CD]SI\d*(?:[^A-Z]|$)", leafs) and not re.search(r"[CM]_?PHY", leafs):
        return "mipi_dphy"
    if re.search(r"FPD|OPEN_?LDI", leafs):
        return "fpd_link"
    if "LVDS" in leafs:
        return "lvds"
    if re.search(r"SS[_.]?(?:TX|RX)|(?:TX|RX)[_.]?SS|USB3|SSTX|SSRX", words):
        return "usb3"
    if "USB" in words and re.search(r"(?:^|[_.\-(])(?:TX|RX)\d*[A-Z]?$", stem):
        return "usb3"
    if sign in ("DP", "DM", "DN"):
        return "usb2" if not stem or not stem[-1].isalpha() or "USB" in words else None
    lane = re.search(r"(?:^|[^A-Z])D(\d*)$", stem)
    if lane:
        return "usb2" if not lane.group(1) or "USB" in words else None
    return None


def _port(net: str) -> Tuple[str, str, str]:
    """C-617 - (the port's key, the port's own name, the lane) of a net that names a lane of a port: CAM0_D1_P ->
    ('/CAM0', 'CAM0', 'D1'), /Display/DSI0_C_N -> ('/Display/DSI0', 'DSI0', 'C'); ('', '', '') where the name is no
    such name."""
    match = POLARITY.match(_leaf(net))
    found = PORT.match(match.group("stem")) if match else None
    if not found or not found.group("port"):
        return "", "", ""
    folder = net.rsplit("/", 1)[0] if "/" in net else ""
    return folder + "/" + found.group("port"), found.group("port"), found.group("lane").replace("_", "")


def _name_the_ports(pairs: List[dict]) -> None:
    """C-617 - a pair no name explains gets its interface from the SET it stands in (the names are read off the
    benchmark's boards, as BY_SIGNALS is):
      a camera port   a clock lane (C, CLK) and numbered data lanes under one stem that says CAM (ulx4m: CAM0_C_P,
                      CAM0_D0_P, CAM0_D1_P - the Compute Module's names): MIPI CSI-2 on D-PHY lanes, ASSUMED from the
                      port's name and said so;
      an ADC's serial LVDS output   a bit clock (LCLK, DCO), a frame clock (FCLK, FCO) and two and more data pairs
                      (D1A, D1B, OUT3) in one sheet (thunderscope: /ADC/LCLK_P, /ADC/FCLK_P, /ADC/D1A_P ...).
    Each pair named so remembers its port (`port`, `port_clock`) for the lanes' own group (`_lane_groups`)."""
    ports: Dict[str, List[Tuple[dict, str, str]]] = {}
    for pair in pairs:
        if pair["interface"] is None:
            key, name, lane = _port(pair["p"])
            if key:
                ports.setdefault(key, []).append((pair, name, lane))
    for key, lanes in sorted(ports.items()):
        clocks = [pair for pair, _name, lane in lanes if not lane.startswith("D")]
        data = [pair for pair, _name, lane in lanes if lane.startswith("D")]
        if "CAM" not in lanes[0][1] or len(clocks) != 1 or not data:
            continue
        for pair, name, lane in lanes:
            pair.update(interface="mipi_dphy", port=key, port_clock=not lane.startswith("D"))
            pair["found_by"] = pair["found_by"].replace(NUMBERED_SAID, "") + (
                f"; the lane set of a camera port: a clock lane and {len(data)} numbered data lane(s) under {name} - MIPI CSI-2 "
                f"(ASSUMED from the port's name)")
    sheets: Dict[str, List[Tuple[dict, str]]] = {}
    for pair in pairs:
        match = POLARITY.match(_leaf(pair["p"])) if pair["interface"] is None else None
        if match:
            sheets.setdefault(pair["p"].rsplit("/", 1)[0] if "/" in pair["p"] else "", []).append((pair, match.group("stem")))
    for sheet, members in sorted(sheets.items()):
        bit = [(pair, stem) for pair, stem in members if ADC_BIT_CLOCK.match(stem)]
        frame = [(pair, stem) for pair, stem in members if ADC_FRAME_CLOCK.match(stem)]
        data = [(pair, stem) for pair, stem in members if ADC_DATA.match(stem)]
        if len(bit) != 1 or len(frame) != 1 or len(data) < 2:
            continue
        for pair, stem in bit + frame + data:
            pair.update(interface="lvds", port=sheet + "/", port_clock=bool(ADC_BIT_CLOCK.match(stem)))
            pair["found_by"] = pair["found_by"].replace(NUMBERED_SAID, "") + (
                f"; its signal set: a bit clock {bit[0][1]}, a frame clock {frame[0][1]} and {len(data)} data pairs under "
                f"{sheet or 'the board'} - the serial LVDS output of an ADC")


def _of_pairs(interface: Optional[str]) -> bool:
    """B-415 - is this the interface of a PAIR (`kind` pair_skew: usb2 ... fpd_link)? The legs of such a pair's lane
    take its name (`_legs`) and share its budget (`groups`)."""
    return (INTERFACES.get(interface) or {}).get("kind") == "pair_skew"


def _legs(pairs: List[dict]) -> None:
    """C-617 - A LEG TAKES ITS LANE'S INTERFACE. A lane cut by a series capacitor is ONE channel from the pin to the
    connector: the capacitor re-times nothing, the skew of one leg arrives with the other's on top. So a pair no
    name explains whose lane (B-404: `lane`) has a leg that IS named - the interface of a pair: `_of_pairs` - is that
    interface too (ulx4m: /serdes/S_0_P / _N goes on behind C61 / C67 as PCIe_RX_P / _N) - `leg_of`, and `found_by`
    says 'a leg of the lane <named leg>'. The NEAREST named leg is taken: the one beside it, or the one behind the
    legs between that nothing names. Only an interface a name, a set or the owner gave is handed on, never one a leg
    took. B-415: the interface of EVERY pair is handed on so - a USB pair's to the leg behind its series resistors
    (buspirate5's USB_P / USB_N), a SuperSpeed pair's to the leg behind its capacitors -, where C-617 handed on the
    four LANE_INTERFACES alone."""
    by_nets = {(pair["p"], pair["n"]): pair for pair in pairs}
    took = []
    for pair in pairs:
        if pair["interface"] is not None or not pair.get("lane"):
            continue
        seen, row, named = {(pair["p"], pair["n"])}, [pair], None
        while row and named is None:
            beyond = []
            for leg in row:
                for first, second in leg["lane"]["other_legs"]:
                    other = by_nets.get((first, second))
                    if named is not None or other is None or (first, second) in seen:
                        continue
                    seen.add((first, second))
                    if _of_pairs(other["interface"]):          # B-415: every pair interface (C-617: LANE_INTERFACES)
                        named = other
                    elif other["interface"] is None and other.get("lane"):
                        beyond.append(other)
            row = beyond
        if named is not None:
            took.append((pair, named))
    for pair, named in took:
        leg = [named["p"], named["n"]]
        pair.update(interface=named["interface"], leg_of=leg)
        pair["found_by"] += f"; a leg of the lane {leg[0]} / {leg[1]} ({INTERFACES[named['interface']]['what']})"


def _tighter(pairs: List[dict], context) -> None:
    """C-617 (CHECKER-2's word of 2026-12-08 22:15) - TWO NAMES ON ONE LANE ARE ONE CHANNEL AND ONE SIGNAL. A blocking
    capacitor changes no bit rate: whatever runs on one leg runs on the other. Where the legs of a lane carry different
    names (ulx4m: FPDI_D0+ / - at the FPGA, behind C32 / C33 the socket's HDMI0_TX0_P / _N) the leg with the LOOSER
    name takes the TIGHTER name's interface - sufficient whichever of the two is the true one: if the tighter is, the
    lane is held to it; if the looser is, a leg is merely tighter than it had to be (the other way round pcbx would
    pass a lane that is far over its budget). `named_by` keeps the leg's own name, `found_by` says both and that the
    owner's word decides otherwise; a leg the owner named is left as it is. What is compared is each interface's own
    budget in ps, read before anything is changed; the legs of the whole lane are asked, however far."""
    by_nets = {(pair["p"], pair["n"]): pair for pair in pairs}
    budgets: Dict[str, float] = {}

    def budget(interface: str) -> float:
        if interface not in budgets:
            budgets[interface] = float(_budget(interface, context)[0])
        return budgets[interface]

    took = []
    for pair in pairs:
        own = pair["interface"]
        if own not in INTERFACES or pair.get("by_owner") or not pair.get("lane"):
            continue
        seen, row, tightest = {(pair["p"], pair["n"])}, [pair], None
        while row:
            beyond = []
            for leg in row:
                for first, second in (leg.get("lane") or {}).get("other_legs") or ():
                    other = by_nets.get((first, second))
                    if other is None or (first, second) in seen:
                        continue
                    seen.add((first, second))
                    beyond.append(other)
                    name = other["interface"]
                    if (name in INTERFACES and name != own and budget(name) < budget(own) - 1e-9
                            and (tightest is None or budget(name) < budget(tightest["interface"]) - 1e-9)):
                        tightest = other
            row = beyond
        if tightest is not None:
            took.append((pair, tightest))
    for pair, tightest in took:
        own, name = pair["interface"], tightest["interface"]
        said = (f"; ONE CHANNEL, ONE SIGNAL: its lane's leg {tightest['p']} / {tightest['n']} is named {INTERFACES[name]['what']} "
                f"({budget(name):g} ps), this leg {INTERFACES[own]['what']} ({budget(own):g} ps) - the tighter name bounds this "
                f"leg too (sufficient whichever is the true one; the owner's word in the board's knowledge file decides "
                f"otherwise)")
        pair.update(interface=name, named_by=own, bounded_by=[tightest["p"], tightest["n"]])
        pair["found_by"] += said


def _is_add_in_card(board, pairs: Sequence[dict], context) -> Tuple[bool, str]:
    """C-617 - is this board a PCI Express ADD-IN CARD? -> (yes | no, the part that says so). A property of the BOARD,
    not of a net: one of its lanes ends on EDGE FINGERS - a part with eight and more surface contacts, all of them
    within `tune.card_edge_mm` of the board's outline, on BOTH outer copper layers (a card's edge and an M.2 key have
    contacts on both sides of the board; a board-to-board connector beside the edge has them on one)."""
    outline = board.outline
    if outline is None or outline.is_empty:
        return False, ""
    from shapely.geometry import Point
    band = float(params.resolve("tune.card_edge_mm", context).value)
    copper = list(board.copper_layers)
    pads = board.net_pads()
    parts = {}
    for pair in pairs:
        if pair.get("interface") == "pcie":
            for net in (pair["p"], pair["n"]):
                for pad in pads.get(net) or ():
                    parts[pad.fp.ref] = pad.fp
    for ref in sorted(parts, key=_natural):
        contacts = [pad for pad in parts[ref].pads if pad.net and pad.kind in ("smd", "connect")]
        if len(contacts) < 8:
            continue
        sides = {layer for pad in contacts for layer in pad.copper_layers if layer in (copper[0], copper[-1])}
        if len(sides) == 2 and all(outline.boundary.distance(Point(float(pad.pos[0]), float(pad.pos[1]))) <= band + 1e-9
                                   for pad in contacts):
            return True, ref
    return False, ""


def _lane_groups(pairs: List[dict]) -> List[dict]:
    """C-617 - LANE TO LANE: the lanes of ONE port with its clock lane, as a bus of `_buses` is ([{"interface", "stem",
    "nets", "clock", "found_by"}]) - where the port has a clock lane and a second lane and EVERY lane of it is one
    leg. A port whose lanes are in legs gets no such group: a rule of KiCad sees the nets of one leg, and how the
    legs of two lanes add up no rule can say - its pairs say so (`no_lanes_rule`)."""
    ports: Dict[Tuple[str, str], List[Tuple[dict, bool]]] = {}
    for pair in pairs:
        interface = pair.get("interface")
        if interface not in LANES_OF:
            continue
        if pair.get("port") is not None:
            key, clock = pair["port"], bool(pair.get("port_clock"))
        else:
            key, _name, lane = _port(pair["p"])
            clock = bool(key) and not lane.startswith("D")
        if key:
            ports.setdefault((interface, key), []).append((pair, clock))
    found = []
    for (interface, key), lanes in sorted(ports.items()):
        clocks = [pair for pair, clock in lanes if clock]
        if len(lanes) < 2 or not clocks:
            continue
        if any(pair.get("lane") or pair.get("goes_on") for pair, _clock in lanes):
            for pair, _clock in lanes:
                pair["no_lanes_rule"] = (f"lane to lane no rule is written for {key.rstrip('/') or 'this port'}: its lanes are "
                                         f"in legs, and a rule of KiCad sees the nets of one leg")
            continue
        nets = [net for pair, _clock in lanes for net in (pair["p"], pair["n"])]
        found.append({"interface": LANES_OF[interface], "stem": key.rstrip("/") or "/", "nets": sorted(nets, key=_natural),
                      "clock": clocks[0]["p"],
                      "found_by": (f"the {len(lanes)} lanes of {INTERFACES[interface]['what']} under {key.rstrip('/') or 'the board'}, "
                                   f"each of one leg: lane to lane, against the clock lane {clocks[0]['p']} / {clocks[0]['n']}")})
    return found


def _buses(board, classes: dict) -> List[dict]:
    """The clocked buses the net names show: [{"interface", "stem", "nets", "clock", "found_by"; a bus with a select
    also "left_out": [the select - no member of the match (B-414, module text)]}]."""
    pads = board.net_pads()
    kinds = (classes or {}).get("nets") or {}
    series = _series_parts(classes)
    grouped: Dict[Tuple[str, str], Dict[str, str]] = {}
    for net in sorted(pads, key=_natural):
        if len(pads[net]) < 2 or (kinds.get(net) or {}).get("class") in SUPPLY:
            continue
        leaf = _leaf(net)
        for interface, pattern, _clock in BUSES:
            match = pattern.match(leaf)
            if match:
                folder = net.rsplit("/", 1)[0] if "/" in net else ""
                grouped.setdefault((interface, folder + "/" + match.group("stem")), {})[net] = match.group("signal")
                break
    found = []
    for (interface, stem), members in sorted(grouped.items()):
        clock_form = next(clock for name, _pattern, clock in BUSES if name == interface)
        clocks = [net for net, signal in members.items() if clock_form.match(signal)]
        if len(clocks) != 1 or len(members) < 3:
            continue                                      # a bus has ONE clock and at least two signals beside it
        if interface == "rgmii" and not _is_rgmii(pads, kinds, members, clocks[0], series)[0]:
            continue                                      # RMII under RGMII's name, or a clock of another circuit (B-404)
        left = sorted((net for net, signal in members.items() if SELECT_SIGNAL.match(signal)), key=_natural)
        matched = sorted((net for net in members if net not in left), key=_natural)      # B-414: the select is no member
        if len(matched) < 2:
            continue                                      # a clock and its selects alone: nothing to match
        found.append({"interface": interface, "stem": stem, "nets": matched, "clock": clocks[0], "left_out": left,
                      "found_by": f"net names: {len(members)} signals of {INTERFACES[interface]['what']} under {stem}"})
    in_a_bus = {net for bus in found for net in list(bus["nets"]) + list(bus.get("left_out") or ())}
    for interface, pattern, clock_form, is_this in BY_SIGNALS:    # a bus that never says its name: by its signal set
        sets: Dict[str, Dict[str, str]] = {}
        for net in sorted(pads, key=_natural):
            if net in in_a_bus or len(pads[net]) < 2 or (kinds.get(net) or {}).get("class") in SUPPLY:
                continue
            match = pattern.match(_leaf(net))
            if match:
                folder = net.rsplit("/", 1)[0] if "/" in net else ""
                sets.setdefault(folder + "/" + match.group("stem"), {})[net] = match.group("signal")
        for stem, members in sorted(sets.items()):
            clocks = [net for net, signal in members.items() if clock_form.match(signal)]
            if len(clocks) != 1 or not is_this(list(members.values())):
                continue
            found.append({"interface": interface, "stem": stem, "nets": sorted(members, key=_natural), "clock": clocks[0],
                          "found_by": (f"its signal set: the {len(members)} signals of {INTERFACES[interface]['what']} under {stem} "
                                       f"({', '.join(sorted(set(members.values()), key=_natural))})")})
            in_a_bus |= set(members)
    hyper: Dict[str, Dict[str, str]] = {}
    for net in sorted(pads, key=_natural):
        if net in in_a_bus or len(pads[net]) < 2 or (kinds.get(net) or {}).get("class") in SUPPLY:
            continue
        match = HYPERBUS.match(_leaf(net))
        if match:
            folder = net.rsplit("/", 1)[0] if "/" in net else ""
            hyper.setdefault(folder + "/" + match.group("stem"), {})[net] = match.group("signal")
    for stem, members in sorted(hyper.items()):
        data = [net for net, signal in members.items() if signal.startswith("DQ")]
        strobe = [net for net, signal in members.items() if signal == "RWDS"]
        clock = [net for net, signal in members.items() if signal == "CK"]
        other = [net for net, signal in members.items() if signal in ("CK#", "~{CK}", "NCK")]
        if len(strobe) != 1 or len(data) < 4:
            continue                                      # RWDS is what makes a DQ bus a HyperBus
        said = f"its signal set: RWDS and {len(data)} data lines of a HyperBus under {stem}"
        found.append({"interface": "hyperbus_data", "stem": stem, "nets": sorted(data + strobe, key=_natural), "clock": strobe[0],
                      "found_by": said})
        if len(clock) == 1:
            found.append({"interface": "hyperbus_clock", "stem": stem, "nets": sorted(data + clock, key=_natural), "clock": clock[0],
                          "found_by": said + ", and its clock"})
            if len(other) == 1:
                found.append({"interface": "hyperbus_pair", "stem": stem, "nets": [clock[0], other[0]], "clock": None, "pair": True,
                              "found_by": said + ": the two lines of its clock"})
        in_a_bus |= set(members)
    # a flash that is found by B-404's two new readings (the markup, the family) and whose clock is a net of a bus v1's
    # classification calls by the plain name SPI / SPI<n> hangs ON a general SPI bus - the feather's, shared with a
    # header (royalblue54l_feather: W25Q16 on /Connectors/SPI.SCK, its IO2 / IO3 wired to the nRF54L15 beside) - and
    # stays a part of that bus; a bus with a name of its own (hackrf_one's SPIFI) is the flash's own interface
    plain_spi = {net: str(name) for name, members in sorted(((classes or {}).get("buses") or {}).items())
                 if PLAIN_SPI.match(str(name).upper()) for net in members}
    on_a_bus: Dict[str, List[str]] = {}                   # {such a bus: the flashes that are parts of it} - said with the bus
    for footprint in sorted(board.footprints, key=lambda part: _natural(part.ref)):       # a Quad-SPI flash by its pins
        if not FLASH_PADS[0] <= len(footprint.pads) <= FLASH_PADS[1]:
            continue
        lines: Dict[int, str] = {}
        clocks, selects = set(), set()
        family = bool(FLASH_FAMILY.search(str(getattr(footprint, "value", "") or "").upper()))
        named: Dict[int, str] = {}                        # the lines by a plain SPI flash's pin names (the family alone)
        by_markup = False
        for pad in footprint.pads:
            function = (getattr(pad, "pinfunction", "") or "").upper()
            if not pad.net or not function:
                continue
            plain = _unmarked(function)                   # DI/IO_{0} -> DI/IO0, ~{WP} -> WP (B-404)
            match = FLASH_LINE.search(function)
            if not match and FLASH_LINE.search(plain):
                match, by_markup = FLASH_LINE.search(plain), True
            if match:
                lines.setdefault(int(match.group(1)), pad.net)
            elif FLASH_CLOCK.match(function) or FLASH_CLOCK.match(plain):
                clocks.add(pad.net)
            elif FLASH_SELECT.match(function) or FLASH_SELECT.match(plain):
                selects.add(pad.net)
            elif family:
                words = [word for word in re.split(r"[^A-Z0-9#]+", plain) if word]
                for number, form in FLASH_NAMED:
                    if any(form.match(word) for word in words):
                        named.setdefault(number, pad.net)
                        break
        by_family = False
        if family and sorted(lines) != [0, 1, 2, 3] and sorted({**named, **lines}) == [0, 1, 2, 3]:
            lines, by_family = {**named, **lines}, True   # DI, DO, WP, HOLD where the pins do not say IO0..IO3
        if sorted(lines) != [0, 1, 2, 3] or len(clocks) != 1:
            continue
        clock = next(iter(clocks))
        nets = [lines[number] for number in range(4)] + [clock] + (sorted(selects) if len(selects) == 1 else [])
        if len(set(nets)) != len(nets) or any(net in in_a_bus or net not in pads or (kinds.get(net) or {}).get("class") in SUPPLY
                                              for net in nets):
            continue
        # wired for four lines: ONE other part holds the clock and all four of them (IO2 / IO3 on a pull-up are no bus)
        there = [{pad.fp.ref for pad in pads[net]} - {footprint.ref} for net in nets[:5]]
        other = sorted(set.intersection(*there), key=_natural)
        if not other:
            continue
        if (by_markup or by_family) and clock in plain_spi:
            on_a_bus.setdefault(plain_spi[clock], []).append(f"{footprint.ref} ({footprint.value})")
            continue                                      # a flash ON a general SPI bus is a part of that bus (above)
        four = ("the four lines DI, DO, WP and HOLD of a flash whose value says it has four (IO0 to IO3)" if by_family
                else "the four lines IO0 to IO3")
        found.append({"interface": "qspi", "stem": footprint.ref, "nets": sorted(nets[:5], key=_natural), "clock": clock,
                      "left_out": list(nets[5:]),         # B-414: the select is no member of the match
                      "found_by": (f"the pins of {footprint.ref} ({footprint.value}): a clock, "
                                   f"{'a select and ' if len(selects) == 1 else ''}{four} - a Quad-SPI flash, wired "
                                   f"with all of them to {other[0]}")})
        in_a_bus |= set(nets)
    late: Dict[Tuple[str, str], Dict[str, str]] = {}      # names asked after the pins (BUSES_LATE): the RP2040's own
    for net in sorted(pads, key=_natural):
        if net in in_a_bus or len(pads[net]) < 2 or (kinds.get(net) or {}).get("class") in SUPPLY:
            continue
        leaf = _leaf(net)
        for interface, pattern, _clock in BUSES_LATE:
            match = pattern.match(leaf)
            if match:
                folder = net.rsplit("/", 1)[0] if "/" in net else ""
                late.setdefault((interface, folder + "/" + match.group("stem")), {})[net] = match.group("signal")
                break
    for (interface, stem), members in sorted(late.items()):
        clock_form = next(clock for name, _pattern, clock in BUSES_LATE if name == interface)
        clocks = [net for net, signal in members.items() if clock_form.match(signal)]
        if len(clocks) != 1 or len(members) < 3:
            continue
        left = sorted((net for net, signal in members.items() if SELECT_SIGNAL.match(signal)), key=_natural)
        matched = sorted((net for net in members if net not in left), key=_natural)      # B-414: the select is no member
        if len(matched) < 2:
            continue
        found.append({"interface": interface, "stem": stem, "nets": matched, "clock": clocks[0], "left_out": left,
                      "found_by": f"net names: {len(members)} signals of {INTERFACES[interface]['what']} under {stem}"})
        in_a_bus |= set(members)
    for name, members in sorted(((classes or {}).get("buses") or {}).items()):
        if "SPI" not in name.upper() or any(name.upper().startswith(word) for word in ("QSPI", "QUADSPI", "OSPI", "XSPI")):
            continue
        signals = {net: match.group("signal") for net in members for match in [SPI_SIGNAL.search(_leaf(net))] if match and net in pads}
        clocks = [net for net, signal in signals.items() if signal in SPI_CLOCK]
        if len(clocks) == 1 and len(signals) >= 2 and not any(set(signals) & set(bus["nets"]) for bus in found):
            said = f"v1's classification: the bus {name}"
            if name in on_a_bus:                          # (CHECKER-2: the reader need not guess why this is no Quad-SPI group)
                said += (f"; the flash {', '.join(on_a_bus[name])} is wired with all its four lines and stands on the bus {name} - "
                         f"a general SPI bus by its name, shared by what else hangs on it: a part of this bus, no Quad-SPI group")
            found.append({"interface": "spi", "stem": name, "nets": sorted(signals, key=_natural), "clock": clocks[0],
                          "found_by": said})
    return found


def _is_card_edge(board, part: Optional[dict], held: Sequence[object], context) -> bool:
    """Is the part these pads belong to the edge connector of a card? Yes where v1's classification calls it a
    connector; never where it calls it an IC; and where it says nothing (a card's edge connector often has a reference
    of its own - BUS1 on the benchmark's video card): where every one of the pads stands in the band along the board's
    outline that an edge connector's contacts stand in (`tune.card_edge_mm`)."""
    from ..classify import IC_PARTS
    kind = (part or {}).get("class")
    if kind == "connector":
        return True
    if kind in IC_PARTS:
        return False
    outline = board.outline
    if outline is None or outline.is_empty:
        return False
    from shapely.geometry import Point
    band = float(params.resolve("tune.card_edge_mm", context).value)
    return all(outline.boundary.distance(Point(float(pad.pos[0]), float(pad.pos[1]))) <= band + 1e-9 for pad in held)


def _pci(board, classes: dict, context=None) -> List[dict]:
    """The PCI buses of an add-in card: [{"stem", "bus": the nets under the limit of the bus signals, "clock": the CLK
    net | None, "connector", "found_by"}] - by the signal set under one stem, where the nets meet at the card's edge
    connector (`_is_card_edge`)."""
    pads = board.net_pads()
    kinds = (classes or {}).get("nets") or {}
    parts = (classes or {}).get("parts") or {}
    sets: Dict[str, Dict[str, str]] = {}
    for net in sorted(pads, key=_natural):
        if len(pads[net]) < 2 or (kinds.get(net) or {}).get("class") in SUPPLY:
            continue
        match = PCI.match(_leaf(net))
        if match:
            folder = net.rsplit("/", 1)[0] if "/" in net else ""
            sets.setdefault(folder + "/" + match.group("stem"), {})[net] = match.group("signal")
    found = []
    for stem, members in sorted(sets.items()):
        plain = {net: signal.rstrip("#") for net, signal in members.items()}
        lines = [net for net, signal in plain.items() if signal.startswith("AD")]
        if len(lines) < 16 or not set(PCI_MUST) <= set(plain.values()):
            continue
        on_part: Dict[str, List[object]] = {}
        for net in lines:
            for pad in pads[net]:
                on_part.setdefault(pad.fp.ref, []).append(pad)
        connector = next((ref for ref, held in sorted(on_part.items(), key=lambda item: (-len(item[1]), _natural(item[0])))
                          if len({pad.net for pad in held}) >= 16 and _is_card_edge(board, parts.get(ref), held, context)), None)
        if connector is None:
            continue                                      # the limits are those of a CARD: measured from its edge connector
        clocks = [net for net, signal in plain.items() if signal == "CLK"]
        found.append({"stem": stem, "bus": sorted((net for net, signal in members.items() if not PCI_OWN.match(signal)), key=_natural),
                      "clock": clocks[0] if len(clocks) == 1 else None, "connector": connector,
                      "found_by": (f"its signal set: {len(lines)} address / data lines with FRAME#, IRDY#, TRDY# and DEVSEL# under "
                                   f"{stem}, meeting at the connector {connector} - the PCI bus of an add-in card")})
    return found


def _slowest(board, rules: dict, nets: Sequence[str], context) -> Tuple[float, str, str]:
    """(delay in ps/mm, the layer, how the layers are known) of the slowest layer a group uses."""
    layers, layers_by = _layers_of(board, rules, nets)
    delays = [(float(params.resolve("tune.delay", context, layer=layer).value), layer) for layer in layers]
    delay, layer = max(delays, key=lambda item: (item[0], -list(board.copper_layers).index(item[1])))
    return delay, layer, layers_by


def _pci_groups(board, rules: dict, bus: dict, context) -> List[dict]:
    """The two groups of a PCI bus on an add-in card (module text): the limit of its bus signals, the window of its clock."""
    record = params.resolve("tune.pci_signal_max_mm", context)
    most = float(record.value)
    centre = float(params.resolve("tune.pci_clock_mm", context).value)
    either = float(params.resolve("tune.pci_clock_tolerance_mm", context).value)
    source = str(record.trail[0].get("source") or "")
    delay, layer, layers_by = _slowest(board, rules, bus["bus"], context)
    out = [{"id": f"length pci {bus['stem']}", "kind": "length", "interface": "pci", "what": WINDOWS["pci"], "nets": list(bus["bus"]),
            "base": None, "tolerance_mm": None, "window_mm": {"min": None, "max": most}, "rule": True,
            "rule_name": f"pcbx length pci {bus['stem']}", "found_by": bus["found_by"],
            "reason": {"budget_ps": round(most * delay, 1), "basis": "interface", "delay_ps_per_mm": delay, "layer": layer,
                       "calculated_mm": most, "cap_mm": None,
                       "formula": f"1.5 in = {most:g} mm; {most:g} mm x {delay:g} ps/mm = {most * delay:.0f} ps",
                       "source": source,
                       "said": (f"{WINDOWS['pci']}: no signal is matched to another - each trace is at most {most:g} mm (1.5 inches) "
                                f"long from the contact of {bus['connector']} to the device; on the slowest layer it uses, {layer} at "
                                f"{delay:g} ps/mm ({layers_by}), that is a stub of at most {most * delay:.0f} ps against the 10 ns the "
                                f"bus has for propagation at 33 MHz")}}]
    if bus.get("clock"):
        delay, layer, layers_by = _slowest(board, rules, [bus["clock"]], context)
        low, high = round(centre - either, 4), round(centre + either, 4)
        out.append({"id": f"length pci_clock {bus['clock']}", "kind": "length", "interface": "pci_clock", "what": WINDOWS["pci_clock"],
                    "nets": [bus["clock"]], "base": None, "tolerance_mm": None, "window_mm": {"min": low, "max": high}, "rule": True,
                    "rule_name": f"pcbx length pci_clock {bus['clock']}", "found_by": bus["found_by"],
                    "reason": {"budget_ps": round(either * delay, 1), "basis": "interface", "delay_ps_per_mm": delay, "layer": layer,
                               "calculated_mm": centre, "cap_mm": None,
                               "formula": (f"2.5 in +/- 0.1 in = {centre:g} mm +/- {either:g} mm = {low:g} to {high:g} mm; "
                                           f"{either:g} mm x {delay:g} ps/mm = {either * delay:.0f} ps either way"),
                               "source": source,
                               "said": (f"{WINDOWS['pci_clock']}: {centre:g} mm +/- {either:g} mm (2.5 inches +/- 0.1) from the contact of "
                                        f"{bus['connector']} to its one load, as on every card, so that the clock arrives at every "
                                        f"card's device at the same time; on {layer} at {delay:g} ps/mm ({layers_by}) the tolerance is "
                                        f"{either * delay:.0f} ps either way of the 2 ns of clock skew the bus allows at 33 MHz")}})
    return out


def _layers_of(board, rules: dict, nets: Sequence[str]) -> Tuple[List[str], str]:
    """(the layers a group uses, how that is known): where its tracks lie; else what rules.json allows its nets."""
    copper = list(board.copper_layers)
    wanted = set(nets)
    routed = sorted({track.layer for track in board.tracks if track.net in wanted}, key=copper.index)
    if routed:
        return routed, "the layers its tracks lie on"
    allowed = set()
    for net in nets:
        entry = (rules.get("nets") or {}).get(net) or {}
        allowed |= set(entry.get("layers_allowed") or [])
    listed = [layer for layer in copper if layer in allowed] or copper
    return listed, "no track yet: the layers the rules allow it" if allowed else "no track yet: every copper layer"


def _budget(interface: str, context, key: Optional[str] = None) -> Tuple[Optional[float], Optional[str], str, str]:
    """(budget in ps, basis, formula, source) of an interface; `key`: another figure of the registry than the
    interface's first one (PCI Express on an add-in card)."""
    entry = INTERFACES[interface]
    if key or entry.get("budget"):
        record = params.resolve(key or entry["budget"], context)
        return float(record.value), "interface", f"{record.value:g} ps ({record.reason})", str(record.trail[0].get("source") or "")
    share = params.resolve("tune.skew_share", context)
    key, basis = (entry["rise"], "rise_time") if entry.get("rise") else (entry["unit"], "unit_interval")
    record = params.resolve(key, context)
    budget = float(share.value) * float(record.value)
    words = "the least rise time" if basis == "rise_time" else "the unit interval"
    return budget, basis, (f"{share.value:g} x {record.value:g} ps = {budget:g} ps: the share `tune.skew_share` of {words} "
                           f"({record.reason})"), str(record.trail[0].get("source") or "")


def _tolerance(board, rules: dict, nets: Sequence[str], interface: Optional[str], context, share: int = 1,
               budget_key: Optional[str] = None) -> Tuple[Optional[float], dict]:
    """(tolerance in mm | None, the reason) of a group (module text). `share` (C-617): the legs of the lane in a row -
    a rule of KiCad sees the nets of ONE leg, so each leg gets budget / share: every leg inside its share keeps the
    sum inside the budget (sufficient, not necessary); the reason then has `lane_budget_ps` and `legs`. `budget_key`:
    see `_budget`. A lane's tolerance under 0.01 mm is no rule (`too_small` in the reason). B-415: what the owner's
    knowledge limits the skew to in mm (`caps`) is the LANE'S as the budget is - each leg gets limit / share, rounded
    down to 0.01 mm (`cap_mm`; the whole limit is `lane_cap_mm`)."""
    if interface is None or interface not in INTERFACES:
        return None, {"budget_ps": None, "basis": None, "delay_ps_per_mm": None, "layer": None, "calculated_mm": None, "cap_mm": None,
                      "formula": None, "source": None,
                      "said": ("the interface of these nets is not known to pcbx: no budget, no tolerance, no rule, NO GROUP - name "
                               "it in the board's knowledge file (tune: {interfaces: {<one of the nets>: <interface>}}); known: "
                               + ", ".join(sorted(INTERFACES)))}
    entry = INTERFACES[interface]
    budget, basis, how, source = _budget(interface, context, budget_key)
    whole = budget
    if share > 1:
        budget = whole / share
        how += (f"; the lane has {share} legs in a row on this board and a rule of KiCad sees one: each leg gets {whole:g} ps / "
                f"{share} = {budget:g} ps - every leg inside its share keeps the sum inside the budget (sufficient, not necessary)")
    layers, layers_by = _layers_of(board, rules, nets)
    delays = [(float(params.resolve("tune.delay", context, layer=layer).value), layer) for layer in layers]
    delay, layer = max(delays, key=lambda item: (item[0], -list(board.copper_layers).index(item[1])))
    calculated = math.floor(budget / delay * 100.0 + 1e-9) / 100.0
    cap = whole_cap = None
    if entry.get("caps"):
        from .. import knowledge
        usb = ((knowledge.load().pref.get("routing") or {}).get("usb") or {})
        limits = [float((usb.get(speed) or {}).get(key)) for speed, key in entry["caps"] if (usb.get(speed) or {}).get(key) is not None]
        cap = whole_cap = min(limits) if limits else None
        if cap is not None and share > 1:                 # B-415: the owner's limit is the lane's - each leg gets its part of it
            cap = math.floor(whole_cap / share * 100.0 + 1e-9) / 100.0
    tolerance = calculated if cap is None else min(calculated, cap)
    formula = f"tolerance = budget / delay = {budget:g} ps / {delay:g} ps/mm = {calculated:g} mm (rounded down to 0.01 mm)"
    said = (f"{entry['what']}: {how}; the slowest layer it uses is {layer} at {delay:g} ps/mm ({layers_by}): {calculated:g} mm")
    if cap is not None:
        said += (f"; the owner's knowledge limits the skew to {whole_cap:g} mm"
                 + (f" - of the lane: {whole_cap:g} mm / {share} legs = {cap:g} mm a leg" if share > 1 else "")
                 + f": the smaller of the two, {tolerance:g} mm" + (f" ({entry['note']})" if entry.get("note") else ""))
        source += "; knowledge/preferences.yaml routing.usb"
    reason = {"budget_ps": round(budget, 4), "basis": basis, "delay_ps_per_mm": delay, "layer": layer,
              "calculated_mm": calculated, "cap_mm": cap, "formula": formula, "source": source, "said": said}
    if share > 1:
        reason.update(lane_budget_ps=round(whole, 4), legs=share)
        if whole_cap is not None:
            reason["lane_cap_mm"] = whole_cap
        # B-418: what the leg may differ by where the lane's other legs take nothing - the tolerance it would have as
        # the lane's only leg (THE LANE'S SUM, module text)
        alone = math.floor(whole / delay * 100.0 + 1e-9) / 100.0
        reason["lane_tolerance_mm"] = max(0.01, alone if whole_cap is None else min(alone, whole_cap))
    if interface in LANE_INTERFACES and calculated < 0.01:    # (the older interfaces keep their floor of 0.01 mm)
        reason["too_small"] = True
        reason["said"] += "; that is under 0.01 mm - no rule can hold it: the pair is listed, and no rule is written"
        return calculated, reason
    return max(0.01, tolerance), reason


def _lane_terms(pair: dict, interface: str, card: bool, fingers: str, context) -> dict:
    """C-617 - what the pair of a lane hands to `groups.finish`: `share` - the legs of the lane in a row (`_in_a_row`:
    2 where the lane goes on in one other leg, 3 with a leg between; a fork counts its trunk and ONE branch) -,
    `budget_key` - the registry's figure for THIS board (PCI Express on an add-in card) - and `notes`, the sentences
    its reason ends with: which of the standard's figures the board gets and why, the other legs, the part of the
    lane that has no rule, the port."""
    terms: dict = {"share": int(pair.get("in_a_row") or (2 if pair.get("lane") else 1))}
    notes: List[str] = []
    if interface == "pcie":
        entry = INTERFACES["pcie"]
        between = float(params.resolve(entry["lanes"][1 if card else 0], context).value)
        if card:
            terms["budget_key"] = entry["budget_card"]
            notes.append(f"this board is an ADD-IN CARD - a lane of it ends on the edge fingers {fingers}, contacts on both sides "
                         f"along the outline -, so it gets the card's figure, not the system board's")
        else:
            notes.append("this board is no add-in card - no lane of it ends on edge fingers -, so it gets the system board's figure")
        notes.append(f"lane to lane the receiver de-skews ({between:g} ps for a board of this kind - more than its lanes differ): "
                     f"no rule is written between lanes")
    if pair.get("lane"):
        legs = "; ".join(f"{first} / {second}" for first, second in pair["lane"]["other_legs"])
        notes.append(f"it is one leg of a lane that goes on behind {', '.join(pair['lane']['cut_by'])} as {legs}; the series parts' "
                     f"own pads and their stagger add skew that no rule of nets sees")
    if pair.get("goes_on"):
        notes.append(f"behind {', '.join(pair['goes_on']['through'])} the lane goes on as {pair['goes_on']['as'][0]} / "
                     f"{pair['goes_on']['as'][1]}, which KiCad takes for no pair: that part has no rule, and this leg keeps the "
                     f"whole budget")
    if pair.get("no_lanes_rule"):
        notes.append(pair["no_lanes_rule"])
    terms["notes"] = notes
    return terms


def groups(project, classes: Optional[dict], rules: Optional[dict], board=None, context=None,
           unnamed: Optional[List[dict]] = None) -> List[dict]:
    """The length groups of a board (module text), sorted by kind and name. `project`: a pcbx.project.Project (its
    board is taken where `board` is not given); `classes`: pcbx.classify.classify_nets; `rules`: rules.json.
    `unnamed`: a list that receives what looks like a pair and is no group - [{"nets", "found_by", "said"}; a leg of a
    lane also "lane": {"cut_by", "other_legs"}], the answer of `unnamed_pairs`."""
    board = board if board is not None else project.board()
    rules = rules or {"nets": {}}
    classes = classes or {}
    if context is None:
        context = params.Context(project=project, board=board, rules=rules, classes=classes)
    outline = board.outline
    around = float(outline.length) if outline is not None and not outline.is_empty else None
    named = _owners_word(classes)
    found: List[dict] = []
    pads = board.net_pads()
    die_limit: List[float] = []                           # `tune.die_length_max_mm`, asked when the first pad has such a length

    def not_a_length(nets: Sequence[str]) -> Optional[str]:
        """B-414 - the first pad of these nets whose pad-to-die length no package has (module text): negative, or above
        `tune.die_length_max_mm` -> 'die_length <value> mm on <ref>.<pad>'; None where every pad's is a length."""
        from .length import _die_length
        for net in nets:
            for pad in sorted(pads.get(net, []), key=lambda one: (_natural(str(one.fp.ref)), _natural(str(one.number)))):
                value = _die_length(pad)
                if value == 0.0:
                    continue
                if not die_limit:
                    die_limit.append(float(params.resolve("tune.die_length_max_mm", context).value))
                if value < 0.0 or value > die_limit[0]:
                    return f"die_length {_mm(value)} mm on {pad.fp.ref}.{pad.number}"
        return None

    def finish(group: dict, interface: Optional[str], by_owner: bool) -> None:
        if interface not in INTERFACES:                   # nothing names what it is: no budget has a source - no group
            if unnamed is not None:
                _none, reason = _tolerance(board, rules, group["nets"], None, context)
                entry = {"nets": list(group["nets"]), "found_by": group["found_by"], "said": reason["said"]}
                if group.get("lane"):                     # a leg of a lane: its other legs, and what that means for a rule
                    legs = "; ".join(f"{first} / {second}" for first, second in group["lane"]["other_legs"])
                    entry["lane"] = group["lane"]
                    entry["said"] += (f"; it is one leg of a lane that goes on behind {', '.join(group['lane']['cut_by'])} as "
                                      f"{legs} - the skew of a lane is the sum over its legs, and a rule of KiCad matches the "
                                      f"nets of one leg")
                unnamed.append(entry)
            return
        share, budget_key, notes = group.pop("share", 1), group.pop("budget_key", None), group.pop("notes", ())
        tolerance, reason = _tolerance(board, rules, group["nets"], interface, context, share, budget_key)
        for note in notes:                                # (C-617: what a lane says of its board, its legs, its port)
            reason["said"] += "; " + note
        if by_owner and reason.get("said"):
            reason["said"] += " (the interface is the owner's word)"
        small = bool(reason.get("too_small"))
        rule = tolerance is not None and not small and not (around is not None and tolerance >= around)
        if tolerance is not None and not rule and not small:
            reason["said"] += f"; that is longer than the board's outline ({around:.0f} mm): no rule is written"
        group.update(interface=interface, what=INTERFACES[interface]["what"], tolerance_mm=tolerance, window_mm=None,
                     rule=bool(rule), reason=reason)
        if group["kind"] == "group_skew":                 # B-414: what the tolerance is held against (module text)
            group["compared"] = "base" if compared_to_base(group) else "longest"
            reason["said"] += "; " + (COMPARED_BASE if group["compared"] == "base" else COMPARED_LONGEST).format(base=group["base"])
        found.append(group)

    pairs = _pairs(board, classes)
    for pair in pairs:                                    # the owner's word names a pair as a name does - a lane's leg too
        word = next((named[net] for net in (pair["p"], pair["n"]) if net in named), None)
        pair["by_owner"] = word in INTERFACES
        if pair["by_owner"]:
            pair["interface"] = word
    _name_the_ports(pairs)                                # C-617: a camera port, an ADC's LVDS output - by their sets
    _legs(pairs)                                          # ... a leg takes its lane's interface
    _tighter(pairs, context)                              # ... and of two names on one lane the tighter bounds both legs
    card, fingers = _is_add_in_card(board, pairs, context)
    lane_buses = _lane_groups(pairs)                      # ... and the lanes of a port with its clock lane
    for pair in pairs:
        nets = [pair["p"], pair["n"]]
        interface = pair["interface"]
        group = {"id": f"pair {pair['p']} {pair['n']}", "kind": "pair_skew", "nets": nets, "base": None,
                 "rule_name": f"pcbx skew {pair['p']} {pair['n']}", "found_by": pair["found_by"]}
        if pair.get("lane"):
            group["lane"] = pair["lane"]
        legs_in_a_row = 1
        if interface in LANE_INTERFACES or (_of_pairs(interface) and pair.get("lane")):
            # B-415: the legs of a lane share its budget for EVERY pair interface (C-617: the four lane interfaces)
            group.update(_lane_terms(pair, interface, card, fingers, context))
            legs_in_a_row = int(group.get("share") or 1)
        finish(group, interface, pair["by_owner"])
        if pair.get("lane") and isinstance(group.get("reason"), dict) and group["reason"].get("legs"):
            group["reason"]["lane_ends"] = bool(pair.get("ends_lane"))     # B-418: where the rows of its lane end
        if interface in INTERFACES and INTERFACES[interface].get("length_max"):
            from .. import knowledge
            speed, key = INTERFACES[interface]["length_max"]
            limit = (((knowledge.load().pref.get("routing") or {}).get("usb") or {}).get(speed) or {}).get(key)
            # B-415: the limit is the LINE'S from the pin to the connector - of a lane in legs each leg gets limit / legs
            # (sufficient, not necessary: a rule of KiCad sees the net of one leg, and what is bounded is the legs' sum)
            a_leg = None if limit is None else float(limit)
            if a_leg is not None and legs_in_a_row > 1:
                a_leg = math.floor(float(limit) / legs_in_a_row * 100.0 + 1e-9) / 100.0
            for net in nets if limit is not None else ():
                said = f"{INTERFACES[interface]['what']}: the owner's knowledge limits each line to {float(limit):g} mm"
                reason = {"budget_ps": None, "basis": "user", "delay_ps_per_mm": None, "layer": None, "calculated_mm": None,
                          "cap_mm": a_leg, "formula": None, "source": "knowledge/preferences.yaml routing.usb", "said": said}
                if legs_in_a_row > 1:
                    reason.update(lane_cap_mm=float(limit), legs=legs_in_a_row)
                    reason["said"] += (f" - the line is a lane of {legs_in_a_row} legs in a row on this board and a rule of KiCad "
                                       f"sees one: each leg gets {float(limit):g} mm / {legs_in_a_row} = {_mm(a_leg)} mm (rounded down to "
                                       f"0.01 mm) - every leg inside its share keeps the line inside the limit (sufficient, not "
                                       f"necessary)")
                found.append({"id": f"length {net}", "kind": "length", "interface": interface, "what": INTERFACES[interface]["what"],
                              "nets": [net], "base": None, "tolerance_mm": None, "window_mm": {"min": None, "max": a_leg},
                              "rule": True, "rule_name": f"pcbx length {net}", "found_by": pair["found_by"], "reason": reason})
    for bus in _buses(board, classes) + lane_buses:
        word = next((named[net] for net in list(bus["nets"]) + list(bus.get("left_out") or ()) if net in named), None)
        interface = word if word in INTERFACES else bus["interface"]
        if bus.get("pair"):                               # the two lines of a bus's differential clock
            finish({"id": f"pair {bus['nets'][0]} {bus['nets'][1]}", "kind": "pair_skew", "nets": list(bus["nets"]), "base": None,
                    "rule_name": f"pcbx skew {bus['nets'][0]} {bus['nets'][1]}", "found_by": bus["found_by"]}, interface, word in INTERFACES)
            continue
        group = {"id": f"group {bus['interface']} {bus['stem']}", "kind": "group_skew", "nets": list(bus["nets"]), "base": bus["clock"],
                 "rule_name": f"pcbx skew {bus['interface']} {bus['stem']}", "found_by": bus["found_by"]}
        if bus.get("left_out"):                           # B-414: the select - named with its reason, a member of no match
            group["left_out"] = [{"net": net, "why": SELECT_SAID} for net in bus["left_out"]]
        finish(group, interface, word in INTERFACES)
    for bus in _pci(board, classes, context):             # a window per signal, no match between them
        found += _pci_groups(board, rules, bus, context)
    for group in found:                                   # B-414: a pad-to-die length that is none - no rule, nothing tuned
        said = not_a_length(group["nets"])
        if said is not None:
            group["not_measurable"] = said
            group["rule"] = False
            group["reason"]["said"] += (f"; NOT MEASURABLE: {said} - a pad-to-die length no package has, and KiCad adds it into "
                                        f"the net's length: no length of that net is a length, so no rule is written and nothing "
                                        f"is tuned")
    order = {"pair_skew": 0, "group_skew": 1, "length": 2}
    found.sort(key=lambda group: (order[group["kind"]], _natural(group["id"])))
    if unnamed is not None:
        unnamed.sort(key=lambda entry: [_natural(net) for net in entry["nets"]])
    return found


def unnamed_pairs(project, classes: Optional[dict], rules: Optional[dict] = None, board=None, context=None) -> List[dict]:
    """What looks like a differential pair and is NO group (module text): [{"nets": [p, n], "found_by", "said"}] - two
    nets whose names differ by their polarity alone, on the same parts (or on one, where they are a leg of a lane cut
    by series parts: then with `lane`), whose interface neither their names nor the classification nor the owner's
    knowledge file names."""
    left: List[dict] = []
    groups(project, classes, rules, board=board, context=context, unnamed=left)
    return left


def _mm(value: float) -> str:
    """A length in a rule or a sentence: as many decimals as it has, six at most (KiCad's own nanometre)."""
    text = f"{float(value):.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def compared_to_base(group: dict) -> bool:
    """B-414 - is every net of this group held against the group's BASE (a bus's clock, its strobe), either way? So
    where it is a `group_skew` whose base is one of its nets and whose interface's budget is the skew between EACH
    SIGNAL AND ITS CLOCK - ULPI, SD, Quad-SPI, RGMII, HyperBus, SPI. The lanes of one port (`any_two` in INTERFACES:
    their budget holds between any two lanes) and a pair are held as KiCad's skew holds them - every net against the
    longest. (A group that names no interface pcbx knows - one a test or a caller made - is held against its base.)"""
    base, nets = group.get("base"), group.get("nets") or []
    if group.get("kind") != "group_skew" or not base or base not in nets or len(nets) < 2:
        return False
    return not (INTERFACES.get(group.get("interface")) or {}).get("any_two")


def _legs_of_lanes(found: Sequence[dict]) -> Dict[str, dict]:
    """B-418 - the legs of lanes that SHARE a budget: {id: group} - a pair with a rule, a `lane`, a share
    (`reason.legs` above 1) and the tolerance it would have alone (`reason.lane_tolerance_mm`)."""
    return {group["id"]: group for group in found
            if group.get("kind") == "pair_skew" and group.get("rule") and group.get("lane") and len(group.get("nets") or ()) == 2
            and int((group.get("reason") or {}).get("legs") or 1) > 1
            and (group.get("reason") or {}).get("lane_tolerance_mm") is not None}


def lane_rows(found: Sequence[dict]) -> Dict[str, List[List[str]]]:
    """B-418 - THE ROWS OF A LANE (module text: THE LANE'S SUM): {leg id: [every row it stands in - the ids of its legs
    in their order]}, found from the groups alone as `_in_a_row` counts them from the pads: from a leg on through its
    `lane.other_legs` (taken BOTH ways - a leg need not name its neighbour back) up to a leg that ends the lane
    (`reason.lane_ends`) or one nothing goes on from; a leg that ends the lane stands at the end of its rows, a leg
    between two parts in the middle of them (every two ways on are one row); a fork gives its trunk a row a branch.
    A leg has NO entry where a row of it is not whole - a neighbour is a pair without a share (an unnamed leg, a leg
    without a rule): nothing is summed over a row that is not all there, and the share holds."""
    legs = _legs_of_lanes(found)
    by_nets = {frozenset(group["nets"]): name for name, group in legs.items()}
    beside: Dict[str, List[str]] = {name: [] for name in legs}
    whole = set(legs)
    for name, group in legs.items():
        for first, second in group["lane"].get("other_legs") or ():
            other = by_nets.get(frozenset((first, second)))
            if other is None:
                whole.discard(name)                           # it goes on as a pair that is no leg with a share
            elif other != name:
                if other not in beside[name]:
                    beside[name].append(other)
                if name not in beside[other]:
                    beside[other].append(name)

    def ends(name: str) -> bool:
        return bool(legs[name]["reason"].get("lane_ends"))

    def ways(name: str, seen: frozenset) -> List[List[str]]:
        """The ways on from a leg that is reached: itself, and on through its other neighbours unless it ends the lane."""
        if ends(name):
            return [[name]]
        on = [[name] + way for other in beside[name] if other not in seen for way in ways(other, seen | {other})]
        return on or [[name]]

    rows: Dict[str, List[List[str]]] = {}
    for name in legs:
        branches = [ways(other, frozenset({name, other})) for other in beside[name]]
        if not branches:
            continue
        if ends(name) or len(branches) < 2:
            of_leg = [[name] + way for branch in branches for way in branch]
        else:                                                 # it stands in the middle: every two ways on are one row
            of_leg = [list(reversed(left)) + [name] + right
                      for index, first in enumerate(branches) for second in branches[index + 1:]
                      for left in first for right in second]
        if all(leg in whole for row in of_leg for leg in row):
            rows[name] = of_leg
    return rows


def lane_state(found: Sequence[dict], lengths: Dict[str, float]) -> Dict[str, dict]:
    """B-418 - THE LANE'S SUM on these lengths ({net: mm}; module text): for every leg whose rows are known
    (`lane_rows`) and whose rows' legs all have a length here that is one (not negative)
        {leg id: {"skew_mm": its two lines apart, "share_mm": its `tolerance_mm`, "whole_mm": what it may differ by
                  where the other legs take nothing, "taken": skew / whole, "rows": [{"legs", "taken": the sum of
                  the row, "inside": the sum is at most 1}], "in_order": every row of it is inside or the leg is within
                  its share, "cap_mm": what the leg is held to - in a row that is inside what it takes and its part of
                  what the row has left, in a row that is outside its share; of several rows the least -,
                  "leftover_mm": what the other legs of its fullest row leave it}}.
    A leg that is not in the answer is held to its share, as it was."""
    legs = _legs_of_lanes(found)
    skew: Dict[str, float] = {}
    for name, group in legs.items():
        first, second = group["nets"]
        if first in lengths and second in lengths and float(lengths[first]) >= 0.0 and float(lengths[second]) >= 0.0:
            skew[name] = abs(float(lengths[first]) - float(lengths[second]))
    whole = {name: float(legs[name]["reason"]["lane_tolerance_mm"]) for name in skew}
    out: Dict[str, dict] = {}
    for name, of_leg in lane_rows(found).items():
        if any(leg not in skew for row in of_leg for leg in row):
            continue                                          # a leg of its rows has no length here: the share holds
        share, own = float(legs[name]["tolerance_mm"]), skew[name] / whole[name]
        said, caps, left, in_order = [], [], [], True
        for row in of_leg:
            taken = sum(skew[leg] / whole[leg] for leg in row)
            inside = taken <= 1.0 + 1e-9
            said.append({"legs": list(row), "taken": taken, "inside": inside})
            caps.append((own + (1.0 - taken) / len(row)) * whole[name] if inside else share)
            left.append(whole[name] * (1.0 - (taken - own)))
            if not inside and skew[name] > share + 1e-9:
                in_order = False
        # (the numbers as they are reckoned - who shows them rounds them; `cap_mm` alone is a figure of a rule: rounded
        # DOWN to 0.0001 mm)
        out[name] = {"skew_mm": skew[name], "share_mm": share, "whole_mm": whole[name], "taken": own,
                     "rows": said, "in_order": in_order, "cap_mm": math.floor(min(caps) * 10000.0 + 1e-6) / 10000.0,
                     "leftover_mm": min(left)}
    return out


def clocks_of(board, found: Sequence[dict], use_height: bool = True, opens: Optional[Dict[str, int]] = None) -> Dict[str, float]:
    """B-414 - the ROUTED length of every base a rule is written round: {base net: mm} for the groups that are held
    against their base (`compared_to_base`) and have a rule - where the base is routed through (`opens`: {net: open
    connections}; None: pcbx.route.connectivity.Connectivity(board) is asked), has a track and a length that is one
    (not negative). The length is pcbx.tune.length's: KiCad's own count (`use_height`: the project's
    `use_height_for_length_calcs`, pcbx.tune.length.height_counts(project)). A base that is not in the answer has no
    length yet: its group is written as a skew of twice its tolerance (module text)."""
    bases = sorted({group["base"] for group in found if group.get("rule") and compared_to_base(group)}
                   # B-418: ... and the two lines of every leg of a lane - a leg's rule is written round the legs of
                   # its lane as routed (THE LANE'S SUM, module text)
                   | {net for group in _legs_of_lanes(found).values() for net in group["nets"]})
    if not bases:
        return {}
    from .length import lengths as lengths_of
    if opens is None:
        from ..route.connectivity import Connectivity
        opens = Connectivity(board).by_net()
    measured = lengths_of(board, bases, use_height)
    return {net: float(measured[net]["total_mm"]) for net in bases
            if not opens.get(net) and measured[net]["tracks_mm"] and float(measured[net]["total_mm"]) >= 0.0}


def _rules_of(group: dict, clocks: Optional[Dict[str, float]] = None,
              lanes: Optional[Dict[str, dict]] = None) -> List[Tuple[str, str, str]]:
    """The rules ONE group is written as (module text: THE FORM OF ITS RULE): [(name, condition, constraint)] - a
    window, a pair and the lanes of a port one rule; a group held against its base two where the base has a length
    in `clocks` (the window of the others round it, and the base's own), else one skew of twice the tolerance."""
    def among(nets: Sequence[str]) -> str:
        return " || ".join(f"A.NetName == '{net}'" for net in nets)

    name = group["rule_name"].replace('"', "'")
    if group["kind"] == "length":
        window = group["window_mm"] or {}
        limits = "".join(f" ({key} {float(window[key]):g}mm)" for key in ("min", "max") if window.get(key) is not None)
        return [(name, among(group["nets"]), f"(constraint length{limits})")]
    tolerance = float(group["tolerance_mm"])
    if not compared_to_base(group):
        leg = (lanes or {}).get(group["id"])
        if leg is not None and leg["cap_mm"] >= 0.0001 and all(row["inside"] for row in leg["rows"]):
            # B-418: a leg of a lane whose rows are inside AS ROUTED is held to what it takes and its part of what
            # its lane has left - KiCad's DRC then says what pcbx's account says (THE LANE'S SUM, module text)
            row, whole = max(leg["rows"], key=lambda one: (one["taken"], len(one["legs"]))), float(leg["whole_mm"])
            return [(f"{name}: within {_mm(leg['cap_mm'])} mm - the leg as routed ({_mm(round(leg['skew_mm'], 4))} mm) and "
                     f"its part of what its lane has left: its {len(row['legs'])} legs take "
                     f"{_mm(round(row['taken'] * whole, 4))} of {_mm(whole)} mm as these rules were written - write them again",
                     among(group["nets"]), f"(constraint skew (max {_mm(leg['cap_mm'])}mm))")]
        return [(name, among(group["nets"]), f"(constraint skew (max {tolerance:g}mm))")]
    base = group["base"]
    shown = base.replace('"', "'")
    length = (clocks or {}).get(base)
    if length is None or float(length) < 0.0:
        return [(f"{name} (any two nets within 2 x {tolerance:g} mm: necessary, not sufficient - {shown} has no routed length yet)",
                 among(group["nets"]), f"(constraint skew (max {_mm(round(2.0 * tolerance, 6))}mm))")]
    length = float(length)
    least = round(length - tolerance, 4)
    limits = (f" (min {_mm(least)}mm)" if least > 0.0 else "") + f" (max {_mm(round(length + tolerance, 4))}mm)"
    tail = group["id"][len("group "):] if group["id"].startswith("group ") else group["id"]
    return [(f"{name}: each net within {tolerance:g} mm of {shown} ({_mm(round(length, 4))} mm when these rules were written)",
             among([net for net in group["nets"] if net != base]), f"(constraint length{limits})"),
            (f"pcbx base {tail}: {shown} was {_mm(round(length, 4))} mm when these rules were written - write them again".replace('"', "'"),
             among([base]),
             f"(constraint length (min {_mm(round(max(0.0, length - BASE_HAIR_MM), 4))}mm) (max {_mm(round(length + BASE_HAIR_MM, 4))}mm))")]


def rules_text(found: Sequence[dict], warn: Sequence[str] = (),
               clocks: Optional[Dict[str, float]] = None) -> Tuple[str, List[str], List[dict]]:
    """(the block of rules for the end of a .kicad_dru, the names of its rules, the groups that could not be written
    with why). A group is written over its net names (module text). `warn`: the ids of the groups whose rule is
    written with `(severity warning)` (B-402, D-066: in the copy a route publishes, the rule of a group that does
    not stand inside on that board is KiCad's warning, not its error - module text) - both rules of a group that has
    two. `clocks` (B-414): {base net: its routed length in mm} of the board the rules are written for
    (`clocks_of`) - a group held against its base is written as a length window round it; without it, as a skew of
    twice its tolerance (module text: THE FORM OF ITS RULE)."""
    lines, names, skipped = [BEGIN], [], []
    as_warning = set(warn or ())
    lanes = lane_state(found, clocks) if clocks else {}      # B-418: the legs of lanes, on the lengths the rules stand round
    for group in found:
        if not group.get("rule"):
            continue
        bad = [net for net in group["nets"] if any(character in net for character in UNWRITABLE)]
        if bad:
            skipped.append({"id": group["id"], "why": f"the net name {bad[0]} cannot stand in a rule condition"})
            continue
        for name, condition, constraint in _rules_of(group, clocks, lanes):
            lines.append(f'(rule "{name}"')
            if group["id"] in as_warning:
                lines.append("\t(severity warning)")
            lines.append(f'\t(condition "{condition}")')
            lines.append(f"\t{constraint})")
            names.append(name)
    lines.append(END)
    return "\n".join(lines) + "\n", names, skipped


def write_rules(project_copy, found: Sequence[dict], allow_any_folder: bool = False,
                warn: Optional[Sequence[str]] = None, clocks: Optional[Dict[str, float]] = None) -> dict:
    """Write the length rules of the groups into the COPY's <stem>.kicad_dru: a marked block at its end, written
    again on every call; the designer's own rules stand as they are. `warn`: the ids of the groups whose rule is
    written with `(severity warning)`; `clocks`: the routed lengths of the groups' bases on the board the rules are
    written for (see rules_text; `clocks_of`).
    -> {"file", "rules": [names], "skipped": [...]} - and, where `warn` was handed in, "as_warnings": [the names of
    the rules that were written as warnings].
    Raises SwitchOff while V2-LENGTH-TUNE is off, TuneError where the folder is no working copy (HR-OUT-01)."""
    if not improve.on(SWITCH):
        raise SwitchOff(f"pcbx.tune writes rules behind the switch {SWITCH}: it is off (PCBX_TRY={SWITCH} turns it on for a run)")
    from ..rules import emit
    if not allow_any_folder and not emit._is_copy(project_copy.dir):
        raise TuneError(f"{project_copy.dir} is not a working copy (no {emit.RUN_MARKER} above it): pcbx writes rules only into a "
                        "COPY of the project - Project.copy_to(<run folder>/work) first (HR-OUT-01)")
    path = Path(project_copy.dru_path)
    before = path.read_text(encoding="utf-8") if path.is_file() else "(version 1)\n"
    if BEGIN in before and END in before:                   # the block of an earlier run is taken out
        start = before.index(BEGIN)
        before = before[:start] + before[before.index(END, start) + len(END):].lstrip("\n")
    block, names, skipped = rules_text(found, warn or (), clocks)
    text = before.rstrip("\n") + "\n" + (block if names else "")
    path.write_text(text, encoding="utf-8")
    done = {"file": str(path), "rules": names, "skipped": skipped}
    if warn is not None:                                    # (a call without `warn` answers what it always did)
        not_written = {entry["id"] for entry in skipped}
        done["as_warnings"] = [name for group in found
                               if group.get("rule") and group["id"] in set(warn) and group["id"] not in not_written
                               for name, _condition, _constraint in _rules_of(
                                   group, clocks, lane_state(found, clocks) if clocks else {})]
    return done
