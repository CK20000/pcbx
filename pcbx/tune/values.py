"""
pcbx.tune.values - the numbers of the length tuning, declared in the parameter registry (pcbx.params, F6-1;
swarm/INTERFACES.md C.3 and B.5; knowledge/research/length_tuning.md section 3).

    params.resolve("tune.delay", context, layer="F.Cu").value          ps per mm of a track on that layer
    params.resolve("tune.budget_ulpi", context).value                  ps two signals of that interface may differ

A TOLERANCE in mm is never stored: it is a timing budget in ps (the interface's own figure, or a share of its rise
time or unit interval) divided by the delay of the board's own stack-up (pcbx.tune.groups). The budgets and rise
times below are the figures of the interfaces' specifications and of their vendors' layout guides, each with its
source; `tune.skew_share` is the rule of thumb for an interface that names no figure.
"""
from __future__ import annotations

import math

from .. import params

GROUP = "Length tuning"
RESEARCH = "knowledge/research/length_tuning.md section 3 (2)"
PS_PER_MM_VACUUM = 1000.0 / 299.792458          # 3.33564 ps/mm: 1 / c
DEFAULT_ER = 4.5                                # FR-4, where the board file names no permittivity (ASSUMED, as pcbx.board has it)
MIL_PS = 170.0 / 1000.0                         # ps per mil at the 170 ps/inch the guides reckon with


def _constant(key: str, unit: str, value, what: str, reason: str, source: str, origin: str = "standard") -> None:
    params.declare(key, unit=unit, group=GROUP, what=what, value=value, origin=origin, reason=reason, source=source)


_constant("tune.skew_share", "ratio", 0.1,
          "share of a signal's rise time (or of its unit interval) by which two signals of a group may arrive apart, where "
          "the interface names no figure of its own",
          "the rule of thumb found: 10 to 20 percent of the rise time or of the unit interval; the smaller share is taken",
          RESEARCH + "; TI SPRAAR7 High-Speed Interface Layout Guidelines", origin="assumed")
_constant("tune.budget_usb2_hs", "ps", 25.0, "USB 2.0 high speed: the two lines of the data pair may differ by this",
          "a pair mismatch of at most 150 mil; at 170 ps/inch that is 25 ps - 5 percent of the 500 ps least rise time of a "
          "high-speed driver", "Intel High Speed USB Platform Design Guidelines rev 1.0, section 5.1 (knowledge/preferences.yaml routing.usb)")
_constant("tune.rise_usb2_fs", "ps", 4000.0, "USB full speed: the least rise time of the driver",
          "full-speed drivers rise in 4 to 20 ns: two lines that differ by a share of the least rise time still cross where "
          "they should", "USB 2.0 specification, table 7-9 (TFR, TFF: 4 to 20 ns)")
_constant("tune.budget_usb3", "ps", round(5.0 * MIL_PS, 3), "USB 3.x SuperSpeed: the two lines of a TX or RX pair may differ by this",
          "an intra-pair skew of at most 5 mil; at 170 ps/inch that is 0.85 ps (the unit interval at 5 Gbit/s is 200 ps)",
          "TI SPRAAR7 High-Speed Interface Layout Guidelines, appendix A; TI SLLU149 TUSB73x0 Board Design and Layout Guidelines")
_constant("tune.budget_hdmi", "ps", round(5.0 * MIL_PS, 3), "HDMI / TMDS: the two lines of a pair may differ by this",
          "an intra-pair skew of at most 5 mil on the board; the link's own budget at the source is 0.15 of the bit time",
          "TI SPRAAR7 High-Speed Interface Layout Guidelines, appendix A; TI SLLA414 High-Speed Layout Guidelines")
_constant("tune.budget_ulpi", "ps", 100.0, "ULPI (60 MHz): data, DIR, NXT and STP may differ from the clock by this",
          "the skew the interface's layout rule allows between each signal and the clock, either way",
          "AMD UG583 UltraScale Architecture PCB Design User Guide, 'ULPI Interface (60 MHz)'")
_constant("tune.budget_sdio", "ps", 50.0, "SD / SDIO: data and CMD may differ from the clock by this",
          "the skew the interface's layout rule allows between each signal and the clock, either way",
          "AMD UG583 UltraScale Architecture PCB Design User Guide, 'SD/SDIO'")
_constant("tune.budget_qspi", "ps", 50.0, "Quad-SPI flash: the data lines may differ from the clock by this",
          "the skew the interface's layout rule allows between each data line and the clock, either way (the select is no "
          "member of the match - it frames a transfer and needs nanoseconds of setup and hold: pcbx.tune.groups, B-414)",
          "AMD UG583 UltraScale Architecture PCB Design User Guide, 'QSPI'")
_constant("tune.budget_rgmii", "ps", 50.0, "RGMII: the data and control lines of a direction may differ from its clock by this",
          "the skew the interface's layout rule allows between each signal and the clock of its direction, either way (the "
          "1.5 to 2 ns of clock delay the standard asks for is added inside the PHY or the MAC)",
          "AMD UG583 UltraScale Architecture PCB Design User Guide, 'Ethernet MAC RGMII'")
HYPERBUS_GUIDE = "Infineon AN211622 HyperFlash and HyperRAM Layout Guide, section 4.2.2 (the limits for 166 MHz)"
_constant("tune.budget_hyperbus_data", "ps", round(25.0 * MIL_PS, 3), "HyperBus: the strobe RWDS and the data lines DQ0..7 may differ by this",
          "RWDS to DQ0..7 within 25 mil (the data lines among themselves: 50 mil); at 170 ps/inch that is 4.25 ps",
          HYPERBUS_GUIDE)
_constant("tune.budget_hyperbus_clock", "ps", round(500.0 * MIL_PS, 3), "HyperBus: the clock CK and the data lines DQ0..7 may differ by this",
          "CK / CK# to DQ0..7 within 500 mil; at 170 ps/inch that is 85 ps", HYPERBUS_GUIDE)
_constant("tune.budget_hyperbus_pair", "ps", round(10.0 * MIL_PS, 3), "HyperBus: the two lines of the clock, CK and CK#, may differ by this",
          "CK to CK# within 10 mil; at 170 ps/inch that is 1.7 ps", HYPERBUS_GUIDE)
PCI_CARD = "PCI Local Bus Specification rev. 2.3, section 4.4.3.1 (trace length limits of an add-in card)"
_constant("tune.pci_signal_max_mm", "mm", 38.1, "PCI add-in card: the longest trace of a 32-bit interface signal, from the contact of the "
          "card's edge connector to the PCI device",
          "1.5 inches for every signal group of section 2.2 but the system, interrupt, SMBus and JTAG pins: the stub a card hangs "
          "on the bus stays short against the 10 ns the bus has for propagation at 33 MHz (Tprop, section 4.3.5)", PCI_CARD)
_constant("tune.pci_clock_mm", "mm", 63.5, "PCI add-in card: the trace length of CLK, from the contact of the card's edge connector to its one load",
          "2.5 inches on every card: the clock arrives at the device of every card at the same time (the bus allows 2 ns of clock "
          "skew between two devices at 33 MHz: Tskew, section 4.3.1, table 4-8)", PCI_CARD)
_constant("tune.pci_clock_tolerance_mm", "mm", 2.54, "PCI add-in card: by how much the CLK trace may differ from its length, either way",
          "+/- 0.1 inch: what a card's own trace may add to or take from the clock's arrival (about 17 ps on FR-4 of the 2 ns)", PCI_CARD)
_constant("tune.card_edge_mm", "mm", 10.0, "how far from the board's outline the contacts of a card's edge connector stand at most",
          "the contacts of an edge connector are fingers on the board's edge or a row of pins beside it; an IC with sixteen and "
          "more pins of the bus is wider than this band, so a part pcbx's classification does not know is told from the device",
          "pcbx/tune/groups.py _is_card_edge (the PCI card of the benchmark: BUS1, 120 contacts along the lower edge)", origin="assumed")
_constant("tune.die_length_max_mm", "mm", 100.0, "the longest pad-to-die length a pad of a real package can have",
          "a pad-to-die length is the bond wire or the package's own trace from a pad to the die: millimetres, in the largest ball "
          "grid arrays some tens (half the diagonal of a 55 mm body is 39 mm). A figure above this bound, or a negative one, is no "
          "length - hackrf_one's board file carries -1518.485687 mm on 561 pads - and KiCad adds it into the net's length all the "
          "same: a group with such a pad gets no rule and is not tuned",
          "pcbx/tune/groups.py `not_measurable` (B-414; CHECKER-2's finding of 2026-12-08 on hackrf_one). The bound itself is "
          "ASSUMED: no package was measured for it - it stands far above every real one and far below the figures that are none",
          origin="assumed")
_constant("tune.rise_ethernet_100", "ps", 3000.0, "10/100 Ethernet (MDI): the least rise time of the transmitter",
          "100BASE-TX rises in 3 to 5 ns: the pair is slow against the lengths of a board",
          "IEEE 802.3 clause 25 / ANSI X3.263 (TP-PMD) rise and fall time 3 to 5 ns")
_constant("tune.unit_can", "ps", 1.0e6, "CAN: the bit time at the highest classic rate (1 Mbit/s)",
          "a bit lasts a microsecond: no length on a board comes near a share of it", "ISO 11898-2 (1 Mbit/s)")
_constant("tune.unit_rs485", "ps", 1.0e5, "RS-485: the bit time at 10 Mbit/s",
          "a bit lasts 100 ns at the highest rate of the standard's drivers", "TIA/EIA-485-A (up to 10 Mbit/s)")
_constant("tune.unit_spi", "ps", 2.0e4, "SPI: the clock period at 50 MHz",
          "the fastest clock the buses of the benchmark's parts are run at; a slower bus has more room, not less",
          RESEARCH, origin="assumed")

# C-617 (D-068): LVDS, MIPI D-PHY, PCI Express and FPD-Link - the skew inside a pair and from lane to lane, each as a time.
# Every figure stands here as its document says it (work/BUILDER-C/research/c617_sources.md has the sentences and
# tables); 'as quoted': read through a search that quotes the document, not yet from the document's own pages.
D_PHY_GUIDE = ("AMD UG583 UltraScale Architecture PCB Design User Guide v1.29, 'PCB Routing Guidelines for MIPI D-PHY', table 1 "
               "'MIPI D-PHY PCB Trace and Skew Guidelines' (2.5 Gb/s) - as quoted")
_constant("tune.budget_mipi_dphy_pair", "ps", 2.0, "MIPI D-PHY (CSI-2 / DSI): the two lines of a lane may differ by this",
          "intra-pair skew +/-2 ps at 2.5 Gb/s - the smallest of the makers' figures (TI SPRAAR7J: about UI/50, 8 ps at that rate); "
          "the rate of a lane is not known from the board, and the figure of the fastest common rate holds for every slower one",
          D_PHY_GUIDE)
_constant("tune.budget_mipi_dphy_lanes", "ps", 8.0,
          "MIPI D-PHY: a data lane may differ from the clock lane, and from another data lane, by this",
          "inter-pair skew +/-8 ps between clock and data and between data and data at 2.5 Gb/s - the smaller of the makers' figures "
          "(TI SPRAAR7J: 40 ps; the standard's own interconnect share T_SKEW[TLIS] is +/-0.1 UI above 1 Gbps - MIPI D-PHY v2.5, "
          "section 10.2.1, tables 44 and 45)", D_PHY_GUIDE)
PCIE_CEM = ("PCI Express Card Electromechanical Specification rev. 5.1, table 6-5 (rev. 4.0: tables 38 to 40) - intra-pair skew 'must "
            "be achieved by design', the interconnect's lane-to-lane skew 1.6 ns - as quoted")
_constant("tune.budget_pcie_pair", "ps", round(5.0 * MIL_PS, 3), "PCI Express on a system board: the two lines of a lane may differ by this",
          "the system board's intra-pair skew stays under 0.127 mm (5 mil); at 170 ps/inch that is 0.85 ps", PCIE_CEM)
_constant("tune.budget_pcie_card_pair", "ps", round(2.5 * MIL_PS, 3),
          "PCI Express on an add-in card: the two lines of a lane may differ by this",
          "the add-in card's intra-pair skew stays under 0.064 mm (2.5 mil); at 170 ps/inch that is 0.425 ps", PCIE_CEM)
_constant("tune.budget_pcie_lanes", "ps", 1250.0, "PCI Express on a system board: one lane may differ from another by this",
          "of the interconnect's 1.6 ns of lane-to-lane skew the system board has 1.25 ns: the receiver de-skews its lanes (Base "
          "Specification: L_RX-SKEW) - more than any board of ours is long, so no rule is written from it", PCIE_CEM)
_constant("tune.budget_pcie_card_lanes", "ps", 350.0, "PCI Express on an add-in card: one lane may differ from another by this",
          "of the interconnect's 1.6 ns of lane-to-lane skew the add-in card has 0.35 ns: the receiver de-skews its lanes - about "
          "50 mm of trace, more than a card's lanes differ, so no rule is written from it", PCIE_CEM)
LVDS_GUIDE = "TI SNLA302 High-Speed Layout Guidelines for Reducing EMI for LVDS SerDes Designs, section 3 - as quoted"
_constant("tune.budget_lvds_pair", "ps", 30.0, "LVDS: the two lines of a pair may differ by this",
          "'Keep differential skew to +/-30 ps by ensuring trace lengths are matched within 5mm of each other'", LVDS_GUIDE)
_constant("tune.budget_lvds_lanes", "ps", 30.0, "LVDS: a data pair may differ from the clock pairs, and from another data pair, by this",
          "'The physical length of each trace between the LVDS pairs of ADC outputs and the FPGA inputs should be matched within 5 mm "
          "of each other' - the 5 mm are the 30 ps of SNLA302",
          "TI SLAA592A Design Considerations for Avoiding Timing Errors during High-Speed ADC, LVDS Data Interface with FPGA, section 5 "
          "- as quoted; " + LVDS_GUIDE)
FPD_GUIDE = "TI SNLA002 (AN-1085) FPD-Link PCB and Interconnect Design-In Guidelines, 'Interconnect' - as quoted"
_constant("tune.budget_fpd_link_pair", "ps", 100.0, "FPD-Link I / OpenLDI: the two lines of a pair may differ by this",
          "'The amount of tolerable skew between any two conductors is clock speed dependent, but should be kept to less than 100 "
          "ps-350 ps (data rate dependent, 65 MHz-32.5 MHz)': the figure of the fastest clock, between ANY two conductors", FPD_GUIDE)
_constant("tune.budget_fpd_link_lanes", "ps", 100.0,
          "FPD-Link I / OpenLDI: a pair may differ from the clock pair, and from another pair, by this",
          "the same sentence: between any two conductors of the link less than 100 ps at a 65 MHz clock", FPD_GUIDE)


def _delay(context, layer):
    """ps per mm of a track on a layer of the context's board: IPC-2141A's delay of a surface microstrip on an outer
    layer, of a line inside the dielectric on an inner one, with the permittivity of the board's own stack-up."""
    board = context.board
    layers = list(board.copper_layers) if board is not None else []
    stackup = board.stackup if board is not None else None
    known = bool(stackup is not None and stackup.defined_in_file and layer in layers and len(layers) > 1)
    er = DEFAULT_ER
    if known:
        place = layers.index(layer)
        above, below = layers[max(0, place - 1)], layers[min(len(layers) - 1, place + 1)]
        er = float(stackup.epsilon_r(above, below, DEFAULT_ER))
    outer = not layers or layer in (layers[0], layers[-1])
    if outer:
        factor, formula = math.sqrt(0.475 * er + 0.67), "t_pd = sqrt(0.475 er + 0.67) / c"
        shape = "a surface microstrip"
    else:
        factor, formula = math.sqrt(er), "t_pd = sqrt(er) / c"
        shape = "a line inside the dielectric"
    value = round(PS_PER_MM_VACUUM * factor, 4)
    why = (f"{shape} on {layer}, er {er:g} of the board's stack-up" if known else
           f"{shape} on {layer}, er {er:g} ASSUMED for FR-4: the board file names no stack-up")
    return params.Value(value, "stackup" if known else "assumed", f"{value:g} ps/mm: {why}",
                        trail=[{"what": "propagation delay", "value": value, "unit": "ps/mm", "formula": formula,
                                "inputs": {"er": {"value": round(er, 4), "unit": "", "origin": "stackup" if known else "assumed"},
                                           "1/c": {"value": round(PS_PER_MM_VACUUM, 5), "unit": "ps/mm", "origin": "standard"}},
                                "source": "IPC-2141A (IPC-D-317A): propagation delay of surface microstrip and of stripline"}])


params.declare("tune.delay", unit="ps/mm", scope=("layer",), group=GROUP, what="propagation delay of a track on a layer", calc=_delay)

RULES_OF_USE = "knowledge/research/length_tuning.md section 2 row 7 (Altium's and TI's rules of use: SPRAAR7, SLLA414)"
_constant("tune.amplitude_step", "ratio", 0.7, "by how much the amplitude of a bump is cut where it does not fit",
          "the amplitude steps down to 0.7 of itself until the bump fits or the floor is reached - the step of the method "
          "the tuning follows", "knowledge/research/length_tuning.md section 2 row 6", origin="assumed")
_constant("tune.chamfer_widths", "ratio", 1.0, "how many track widths a corner of a bump is cut by (45 degrees)",
          "a corner cut by one track width leaves no acute angle and no piece shorter than the track is wide",
          "knowledge/preferences.yaml routing.angles (45 degree directions, no acute bends); " + RULES_OF_USE, origin="assumed")
_constant("tune.pair_bump_widths", "ratio", 3.0,
          "how many track widths the raised top of a bump on one line of a pair is long - and the straight run between two such bumps",
          "the skew inside a pair is taken out by low bumps on its shorter line: every straight piece of the serpentine at "
          "least three track widths long (3 W)", RULES_OF_USE + "; TI SLLA414 'length matching' figure (3 W, < 2 S)", origin="standard")
_constant("tune.pair_bump_gaps", "ratio", 2.0,
          "the gap of a pair at a bump on one of its lines stays under this many of its gaps",
          "where one line bumps away from the other the pair is less coupled: the gap there stays under twice the pair's gap "
          "(S1 < 2 S), so a bump is under one gap high", RULES_OF_USE + "; TI SLLA414 'length matching' figure (3 W, < 2 S)",
          origin="standard")
_constant("tune.amplitude_min", "mm", 0.2, "the smallest amplitude a bump is laid with where a larger one does not fit",
          "below 0.2 mm a bump adds less than a tenth of a millimetre and is all corner: the place is skipped",
          "knowledge/research/length_tuning.md section 2 row 6", origin="assumed")
_constant("tune.amplitude_refine", "count", 3, "how often the amplitude between one that fits and one that does not is halved",
          "the steps down are coarse (`tune.amplitude_step`): three halvings between the last amplitude that did not fit and "
          "the first that does use the room there is to within an eighth of that step",
          "knowledge/research/length_tuning.md section 2 row 6", origin="assumed")


def _height(context, layer):
    """(the dielectric height between a layer and its nearest neighbouring copper layer, known from the file?)"""
    board = context.board
    layers = list(board.copper_layers) if board is not None else []
    if layer not in layers or len(layers) < 2:
        return 0.2, False
    place = layers.index(layer)
    near = [layers[index] for index in (place - 1, place + 1) if 0 <= index < len(layers)]
    return min(float(board.stackup.distance(layer, other)) for other in near), bool(board.stackup.defined_in_file)


def _has_plane(context, layer) -> bool:
    """Is there a plane next to the layer? By the layer plan where the context has one (its `reference`); else a
    board of four layers and more has its planes inside, a board of two has none."""
    plan = getattr(context, "layer_plan", None) or {}
    for entry in plan.get("layers") or []:
        if entry.get("name") == layer:
            return entry.get("reference") is not None
    board = context.board
    return board is not None and len(board.copper_layers) >= 4


def _leg_gap(context, layer, width, pair):
    """The gap between the two legs of a bump (centre line to centre line): three track widths, and three heights of
    the dielectric to the nearest plane - five for a line of a pair - whichever is more. A layer without a plane
    next to it has no such height: three track widths, and the legs couple (said)."""
    height, known = _height(context, layer)
    if not _has_plane(context, layer):
        value = round(3.0 * float(width), 4)
        return params.Value(value, "calculated", f"{value:g} mm: 3 track widths ({float(width):g} mm) - {layer} has no plane next to it, "
                                                 f"so there is no dielectric height to keep: the legs couple, and the comb adds less "
                                                 f"delay than length",
                            trail=[{"what": "three track widths", "value": value, "unit": "mm", "formula": "3 w", "source": RULES_OF_USE}])
    heights = 5.0 if pair else 3.0
    value = round(max(3.0 * float(width), heights * height), 4)
    return params.Value(value, "calculated" if known else "assumed",
                        f"{value:g} mm: the larger of 3 track widths ({float(width):g} mm) and {heights:g} dielectric heights "
                        f"({height:g} mm{'' if known else ', ASSUMED: the file names no stack-up'}) - legs nearer than that couple, "
                        f"and the comb adds less delay than length",
                        trail=[{"what": "three track widths", "value": round(3.0 * float(width), 4), "unit": "mm", "formula": "3 w",
                                "source": RULES_OF_USE},
                               {"what": f"{heights:g} dielectric heights", "value": round(heights * height, 4), "unit": "mm",
                                "formula": f"{heights:g} h", "source": RULES_OF_USE}], rule="the largest of the candidates")


def _amplitude_max(context, layer):
    """The largest amplitude of a bump: a leg at most fifteen dielectric heights long."""
    height, known = _height(context, layer)
    value = round(15.0 * height, 4)
    return params.Value(value, "calculated" if known else "assumed",
                        f"{value:g} mm: fifteen dielectric heights ({height:g} mm{'' if known else ', ASSUMED: the file names no stack-up'}) "
                        f"- a longer leg is a stub beside its own return",
                        trail=[{"what": "fifteen dielectric heights", "value": value, "unit": "mm", "formula": "15 h", "source": RULES_OF_USE}])


params.declare("tune.leg_gap", unit="mm", scope=("layer", "width", "pair"), group=GROUP,
               what="gap between the two legs of a meander's bump, centre line to centre line", calc=_leg_gap)
params.declare("tune.amplitude_max", unit="mm", scope=("layer",), group=GROUP, what="largest amplitude of a meander's bump",
               calc=_amplitude_max)

DECLARED = ("tune.skew_share", "tune.budget_usb2_hs", "tune.rise_usb2_fs", "tune.budget_usb3", "tune.budget_hdmi", "tune.budget_ulpi",
            "tune.budget_sdio", "tune.budget_qspi", "tune.budget_rgmii", "tune.budget_hyperbus_data", "tune.budget_hyperbus_clock",
            "tune.budget_hyperbus_pair", "tune.pci_signal_max_mm", "tune.pci_clock_mm", "tune.pci_clock_tolerance_mm",
            "tune.card_edge_mm", "tune.die_length_max_mm",
            "tune.budget_mipi_dphy_pair", "tune.budget_mipi_dphy_lanes", "tune.budget_pcie_pair", "tune.budget_pcie_card_pair",
            "tune.budget_pcie_lanes", "tune.budget_pcie_card_lanes", "tune.budget_lvds_pair", "tune.budget_lvds_lanes",
            "tune.budget_fpd_link_pair", "tune.budget_fpd_link_lanes",
            "tune.rise_ethernet_100", "tune.unit_can", "tune.unit_rs485",
            "tune.unit_spi", "tune.delay", "tune.amplitude_step", "tune.chamfer_widths", "tune.pair_bump_widths", "tune.pair_bump_gaps",
            "tune.amplitude_min", "tune.amplitude_refine", "tune.leg_gap", "tune.amplitude_max")
CALCULATED = ("tune.delay", "tune.leg_gap", "tune.amplitude_max")


def scopes(context) -> dict:
    """For `pcbx params` (C-601): the scopes of the values of pcbx.tune whose scope words are not net / layer alone -
    `tune.leg_gap` on every copper layer of the board, at the narrowest width rules.json gives a net there (0.2 mm
    where it gives none), for a single line and for a line of a pair."""
    board = getattr(context, "board", None)
    rules = getattr(context, "rules", None) or {}
    listed = []
    for layer in (list(board.copper_layers) if board is not None else []):
        widths = [float(entry["width_mm"][layer]) for entry in (rules.get("nets") or {}).values()
                  if isinstance((entry or {}).get("width_mm"), dict) and entry["width_mm"].get(layer)]
        width = round(min(widths), 4) if widths else 0.2
        listed += [{"layer": layer, "width": width, "pair": False}, {"layer": layer, "width": width, "pair": True}]
    return {"tune.leg_gap": listed}
