"""
Builds the small boards the tests of BUILDER-C work on (placer, escape checker, plugin).

    .venv\\Scripts\\python.exe pcbx/tests/fixtures/c/make_fixtures.py          writes place_small.kicad_pcb / .kicad_pro

The files are generated text in KiCad 9 format (version 20241229); the same call always writes the same bytes
(uuids come from uuid5 of the item names). The tests only read them - a test that needs to change a board copies
it to ES/tmp first.

place_small: 40 x 30 mm, 2 layers, outline (100, 100) - (140, 130). What is on it, and why:

    U1   SOIC-8, front, (120, 115)                    an IC with a drawn courtyard (four fp_lines)
    C1   0402, front, (126, 115)                      a placed capacitor
    C2   0402, front, (150, 105) = OFF the board      a movable part that still has to be placed
    C3   0402, front, (112, 108), locked              fixed: locked
    R1   0402, BACK, (120, 115)                       under U1: other side, no courtyard conflict
    J1   pin header 1x02, through hole, (104, 110)    fixed: connector; holes on every layer
    H1   mounting hole 3.2 mm NPTH, (136, 104)        fixed: hole; no copper
    NT1  net tie /C - GND, (130, 122)                 no courtyard + allow_missing_courtyard: no body
    E1   edge pad, (139.5, 120)                       fixed: edge (copper reaches the outline)
    JP1  solder jumper, (112, 122), clearance 0.2     local clearance of a footprint (net /A is in class Wide: 0.4)
    X1   two pads, no courtyard, (130, 108)           an assumed courtyard (KiCad's DRC cannot see it)
    track /SIG  F.Cu  (108, 126) - (125, 126)         CASE-022: a courtyard-free place whose pads lie on a track
    track /B    B.Cu  (106, 104) - (116, 104)
    track /C    F.Cu  (110.5, 120.85) - (113.5, 120.85)   0.3 mm from pad JP1.1: legal only by JP1's local clearance
    via   /A    (118, 122) 0.6 / 0.3
    rule area "no parts"  F.Cu  (132, 124) - (138, 128)      footprints not allowed
    rule area "no pads"   F.Cu + B.Cu  (102, 124) - (106, 128)   pads not allowed

place_blocks: 60 x 40 mm, 2 layers, outline (100, 100) - (160, 140): one of every rule distance of the placer
(pcbx.place.candidates / score). Parts at x >= 170 are OFF the board: they are the ones to place.

    U1   SOIC-8, (125, 118)      the controller: +3V3 on pins 1 and 8 (power_in), crystal on 2 / 3, USB on 5 / 6,
                                 an analog input /SENSE on 7, GND on 4; the pads carry KiCad's pin types
    C1   100n, (129.7, 116.095)  placed 0.465 mm from pin 8: that pin has its capacitor
    C2   100n, off               has to go to pin 1 (the pin without a capacitor), within 1.0 mm
    C3   10u, off                bulk: within 3.0 mm of pin 1 or pin 8
    Y1   crystal, off            legs /XI, /XO to U1 pins 2, 3 (5.0 mm); a sensitive part
    C4, C5  22p, off             load capacitors: 1.0 mm from the crystal pads
    U2   SOT-23-5, (140, 125)    buck converter: 1 VIN, 2 GND, 3 /EN, 4 /5V (feedback), 5 /SW
    L1   inductor, off           /SW - /5V: switch pin to inductor pad 3.0 mm (|dx| + |dy|); a noisy part
    C6   10u, off                input capacitor VIN - GND: the hot loop with U2 pins 1 and 2
    C7   22u, off                output capacitor /5V - GND: bulk, at the inductor's /5V pad
    J1   USB connector, (104, 120)   fixed: connector; VIN, /DM, /DP, GND
    R1   10k, off                /SENSE - GND, sensitive: 3.0 mm from /SW, /PH, the inductor and USB copper
    Q1, Q2  SOT-23, (148, 108) / (148, 114)   half bridge VIN - /PH - GND, gates /GH, /GL
    R3   100k, off               gate-source resistor /GL - GND: 3.0 mm from the gate pad of Q2
    C8   1u, off                 the capacitor across the bridge: the commutation loop
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMESPACE = uuid.UUID("7c0f2b0e-1f5a-4a54-9a43-6f2d5f0c0c5c")
NETS = ["", "GND", "+3V3", "/SIG", "/A", "/B", "/C"]                                   # place_small
NETS_BLOCKS = ["", "GND", "+3V3", "VIN", "/5V", "/SW", "/PH", "/XI", "/XO", "/DP", "/DM", "/SENSE", "/GH", "/GL", "/EN"]
_nets = NETS                    # the net table of the board that is being written


def uid(name: str) -> str:
    return str(uuid.uuid5(NAMESPACE, name))


def net(name: str) -> str:
    """The net of a pad: code and name."""
    return f'(net {_nets.index(name)} "{name}")'


def net_code(name: str) -> str:
    """The net of a track or via: KiCad 9 writes the code alone there."""
    return f"(net {_nets.index(name)})"


def text_property(ref: str, key: str, value: str, layer: str, y: float, hide: bool = False) -> str:
    mirror = "\n\t\t\t\t(justify mirror)" if layer.startswith("B.") else ""
    hidden = "\n\t\t\t(hide yes)" if hide else ""
    return f'''		(property "{key}" "{value}"
			(at 0 {y} 0)
			(layer "{layer}"){hidden}
			(uuid "{uid(ref + key)}")
			(effects
				(font
					(size 1 1)
					(thickness 0.15)
				){mirror}
			)
		)
'''


def line(ref: str, index: int, x1: float, y1: float, x2: float, y2: float, layer: str, width: float = 0.05) -> str:
    return f'''		(fp_line
			(start {x1} {y1})
			(end {x2} {y2})
			(stroke
				(width {width})
				(type solid)
			)
			(layer "{layer}")
			(uuid "{uid(f'{ref}line{layer}{index}')}")
		)
'''


def box_lines(ref: str, x1: float, y1: float, x2: float, y2: float, layer: str, width: float = 0.05) -> str:
    corners = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
    return "".join(line(ref, i, *corners[i], *corners[(i + 1) % 4], layer, width) for i in range(4))


def smd_pad(ref: str, number: str, x: float, y: float, w: float, h: float, net_name: str, side: str = "F",
            shape: str = "roundrect", pin: tuple = ()) -> str:
    """`pin`: (pin name, KiCad pin type) as KiCad writes them into a pad that came from a schematic."""
    extra = "\n\t\t\t(roundrect_rratio 0.25)" if shape == "roundrect" else ""
    net_text = f"\n\t\t\t{net(net_name)}" if net_name else ""
    if pin:
        net_text += f'\n\t\t\t(pinfunction "{pin[0]}")\n\t\t\t(pintype "{pin[1]}")'
    return f'''		(pad "{number}" smd {shape}
			(at {x} {y})
			(size {w} {h})
			(layers "{side}.Cu" "{side}.Paste" "{side}.Mask"){extra}{net_text}
			(uuid "{uid(f'{ref}pad{number}')}")
		)
'''


def hole_pad(ref: str, number: str, x: float, y: float, size: float, drill: float, net_name: str, kind: str = "thru_hole",
             shape: str = "circle") -> str:
    net_text = f"\n\t\t\t{net(net_name)}" if net_name else ""
    return f'''		(pad "{number}" {kind} {shape}
			(at {x} {y})
			(size {size} {size})
			(drill {drill})
			(layers "*.Cu" "*.Mask"){net_text}
			(uuid "{uid(f'{ref}pad{number}')}")
		)
'''


def footprint(ref: str, lib: str, value: str, x: float, y: float, body: str, side: str = "F", rot: float = 0.0,
              locked: bool = False, attr: str = "smd", extra: str = "") -> str:
    at = f"(at {x} {y} {rot})" if rot else f"(at {x} {y})"
    lock = "\n\t\t(locked yes)" if locked else ""
    return f'''	(footprint "{lib}"{lock}
		(layer "{side}.Cu")
		(uuid "{uid(ref)}")
		{at}
{text_property(ref, "Reference", ref, f"{side}.SilkS", -3.0)}{text_property(ref, "Value", value, f"{side}.Fab", 3.0)}{extra}		(attr {attr})
{body}		(embedded_fonts no)
	)
'''


def cap_0402(ref: str, value: str, x: float, y: float, net_1: str, net_2: str, side: str = "F",
             locked: bool = False, lib: str = "Capacitor_SMD:C_0402_1005Metric") -> str:
    body = box_lines(ref, -0.91, -0.46, 0.91, 0.46, f"{side}.CrtYd") + \
        box_lines(ref, -0.5, -0.25, 0.5, 0.25, f"{side}.Fab", 0.1) + \
        smd_pad(ref, "1", -0.48, 0, 0.56, 0.62, net_1, side) + smd_pad(ref, "2", 0.48, 0, 0.56, 0.62, net_2, side)
    return footprint(ref, lib, value, x, y, body, side=side, locked=locked)


def rule_area(name: str, layers: list, corners: list, flags: dict) -> str:
    layer_text = f'(layers {" ".join(chr(34) + layer + chr(34) for layer in layers)})' if len(layers) > 1 else \
        f'(layer "{layers[0]}")'
    points = " ".join(f"(xy {x} {y})" for x, y in corners)
    keep = "".join(f"\n\t\t\t({key} {flags.get(key, 'allowed')})"
                   for key in ("tracks", "vias", "pads", "copperpour", "footprints"))
    return f'''	(zone
		(net 0)
		(net_name "")
		{layer_text}
		(uuid "{uid('zone' + name)}")
		(name "{name}")
		(hatch edge 0.5)
		(connect_pads
			(clearance 0)
		)
		(min_thickness 0.25)
		(filled_areas_thickness no)
		(keepout{keep}
		)
		(placement
			(enabled no)
			(sheetname "")
		)
		(fill
			(thermal_gap 0.5)
			(thermal_bridge_width 0.5)
		)
		(polygon
			(pts
				{points}
			)
		)
	)
'''


def place_small() -> str:
    parts = []
    # U1: SOIC-8
    body = box_lines("U1", -3.7, -2.75, 3.7, 2.75, "F.CrtYd") + box_lines("U1", -1.95, -2.45, 1.95, 2.45, "F.Fab", 0.1)
    u1_nets = {"1": "/A", "2": "/B", "3": "/SIG", "4": "GND", "5": "/C", "6": "/A", "7": "/B", "8": "+3V3"}
    for index in range(4):
        y = -1.905 + 1.27 * index
        body += smd_pad("U1", str(index + 1), -2.7, round(y, 3), 1.55, 0.6, u1_nets[str(index + 1)])
        body += smd_pad("U1", str(8 - index), 2.7, round(y, 3), 1.55, 0.6, u1_nets[str(8 - index)])
    parts.append(footprint("U1", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "IC", 120, 115, body))
    parts.append(cap_0402("C1", "100n", 126, 115, "+3V3", "GND"))
    parts.append(cap_0402("C2", "100n", 150, 105, "+3V3", "GND"))
    parts.append(cap_0402("C3", "1u", 112, 108, "+3V3", "GND", locked=True))
    parts.append(cap_0402("R1", "10k", 120, 115, "/A", "/SIG", side="B", lib="Resistor_SMD:R_0402_1005Metric"))
    # J1: pin header 1x02
    body = box_lines("J1", -1.8, -1.8, 1.8, 4.35, "F.CrtYd") + box_lines("J1", -1.27, -1.27, 1.27, 3.81, "F.Fab", 0.1) + \
        hole_pad("J1", "1", 0, 0, 1.7, 1.0, "GND", shape="rect") + hole_pad("J1", "2", 0, 2.54, 1.7, 1.0, "/SIG")
    parts.append(footprint("J1", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical", "Conn_01x02",
                           104, 110, body, attr="through_hole"))
    # H1: mounting hole
    body = f'''		(fp_circle
			(center 0 0)
			(end 3.45 0)
			(stroke
				(width 0.05)
				(type solid)
			)
			(fill no)
			(layer "F.CrtYd")
			(uuid "{uid('H1circle')}")
		)
''' + hole_pad("H1", "", 0, 0, 3.2, 3.2, "", kind="np_thru_hole")
    parts.append(footprint("H1", "MountingHole:MountingHole_3.2mm_M3", "MountingHole", 136, 104, body,
                           attr="exclude_from_pos_files exclude_from_bom"))
    # NT1: net tie, no courtyard, allow_missing_courtyard
    body = f'''		(fp_poly
			(pts
				(xy -0.5 -0.25) (xy 0.5 -0.25) (xy 0.5 0.25) (xy -0.5 0.25)
			)
			(stroke
				(width 0)
				(type solid)
			)
			(fill yes)
			(layer "F.Cu")
			(uuid "{uid('NT1poly')}")
		)
''' + smd_pad("NT1", "1", -0.5, 0, 0.5, 0.5, "/C", shape="circle") + smd_pad("NT1", "2", 0.5, 0, 0.5, 0.5, "GND", shape="circle")
    parts.append(footprint("NT1", "NetTie:NetTie-2_SMD_Pad0.5mm", "NetTie_2", 130, 122, body,
                           attr="exclude_from_pos_files exclude_from_bom allow_missing_courtyard",
                           extra='\t\t(net_tie_pad_groups "1, 2")\n'))
    # E1: edge pad - its copper ends exactly on the outline (x = 140)
    body = box_lines("E1", -0.75, -1.25, 0.75, 1.25, "F.CrtYd") + smd_pad("E1", "1", 0, 0, 1.0, 2.0, "/B", shape="rect")
    parts.append(footprint("E1", "Custom:EdgePad", "EdgePad", 139.5, 120, body))
    # JP1: solder jumper with a local clearance of 0.2 mm
    body = box_lines("JP1", -1.65, -1.0, 1.65, 1.0, "F.CrtYd") + \
        smd_pad("JP1", "1", -0.65, 0, 1.0, 1.5, "/A", shape="rect") + smd_pad("JP1", "2", 0.65, 0, 1.0, 1.5, "/B", shape="rect")
    parts.append(footprint("JP1", "Jumper:SolderJumper-2_P1.3mm_Open_Pad1.0x1.5mm", "Jumper", 112, 122, body,
                           extra="\t\t(clearance 0.2)\n"))
    # X1: no courtyard at all (pcbx assumes one from the drawings and pads)
    body = box_lines("X1", -1.5, -1.0, 1.5, 1.0, "F.Fab", 0.1) + \
        smd_pad("X1", "1", -1.0, 0, 0.8, 1.2, "/C", shape="rect") + smd_pad("X1", "2", 1.0, 0, 0.8, 1.2, "GND", shape="rect")
    parts.append(footprint("X1", "Custom:NoCourtyard", "X", 130, 108, body))

    nets = "".join(f'\t(net {index} "{name}")\n' for index, name in enumerate(NETS))
    copper = f'''	(segment
		(start 108 126)
		(end 125 126)
		(width 0.25)
		(layer "F.Cu")
		{net_code("/SIG")}
		(uuid "{uid('track sig')}")
	)
	(segment
		(start 106 104)
		(end 116 104)
		(width 0.25)
		(layer "B.Cu")
		{net_code("/B")}
		(uuid "{uid('track b')}")
	)
	(segment
		(start 110.5 120.85)
		(end 113.5 120.85)
		(width 0.2)
		(layer "F.Cu")
		{net_code("/C")}
		(uuid "{uid('track c')}")
	)
	(via
		(at 118 122)
		(size 0.6)
		(drill 0.3)
		(layers "F.Cu" "B.Cu")
		{net_code("/A")}
		(uuid "{uid('via a')}")
	)
'''
    areas = rule_area("no parts", ["F.Cu"], [(132, 124), (138, 124), (138, 128), (132, 128)],
                      {"footprints": "not_allowed"}) + \
        rule_area("no pads", ["F.Cu", "B.Cu"], [(102, 124), (106, 124), (106, 128), (102, 128)], {"pads": "not_allowed"})
    return f'''(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general
		(thickness 1.6)
		(legacy_teardrops no)
	)
	(paper "A4")
	(title_block
		(title "place_small - placement fixture of pcbx")
		(comment 1 "generated by pcbx/tests/fixtures/c/make_fixtures.py")
	)
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(9 "F.Adhes" user "F.Adhesive")
		(11 "B.Adhes" user "B.Adhesive")
		(13 "F.Paste" user)
		(15 "B.Paste" user)
		(5 "F.SilkS" user "F.Silkscreen")
		(7 "B.SilkS" user "B.Silkscreen")
		(1 "F.Mask" user)
		(3 "B.Mask" user)
		(17 "Dwgs.User" user "User.Drawings")
		(19 "Cmts.User" user "User.Comments")
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(29 "B.CrtYd" user "B.Courtyard")
		(35 "F.Fab" user)
		(33 "B.Fab" user)
	)
	(setup
		(pad_to_mask_clearance 0)
		(allow_soldermask_bridges_in_footprints no)
	)
{nets}{"".join(parts)}	(gr_rect
		(start 100 100)
		(end 140 130)
		(stroke
			(width 0.1)
			(type solid)
		)
		(fill no)
		(layer "Edge.Cuts")
		(uuid "{uid('outline')}")
	)
{copper}{areas}	(embedded_fonts no)
)
'''


# ============================================================================================= place_blocks
def board_file(title: str, nets: list, parts: str, end_x: float, end_y: float, tail: str = "") -> str:
    """A two-layer board (100, 100) - (end_x, end_y) with the given footprints."""
    net_text = "".join(f'\t(net {index} "{name}")\n' for index, name in enumerate(nets))
    return f'''(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general
		(thickness 1.6)
		(legacy_teardrops no)
	)
	(paper "A4")
	(title_block
		(title "{title}")
		(comment 1 "generated by pcbx/tests/fixtures/c/make_fixtures.py")
	)
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(9 "F.Adhes" user "F.Adhesive")
		(11 "B.Adhes" user "B.Adhesive")
		(13 "F.Paste" user)
		(15 "B.Paste" user)
		(5 "F.SilkS" user "F.Silkscreen")
		(7 "B.SilkS" user "B.Silkscreen")
		(1 "F.Mask" user)
		(3 "B.Mask" user)
		(17 "Dwgs.User" user "User.Drawings")
		(19 "Cmts.User" user "User.Comments")
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(29 "B.CrtYd" user "B.Courtyard")
		(35 "F.Fab" user)
		(33 "B.Fab" user)
	)
	(setup
		(pad_to_mask_clearance 0)
		(allow_soldermask_bridges_in_footprints no)
	)
{net_text}{parts}	(gr_rect
		(start 100 100)
		(end {end_x} {end_y})
		(stroke
			(width 0.1)
			(type solid)
		)
		(fill no)
		(layer "Edge.Cuts")
		(uuid "{uid(title + ' outline')}")
	)
{tail}	(embedded_fonts no)
)
'''


def two_pad(ref: str, lib: str, value: str, x: float, y: float, net_1: str, net_2: str, pitch: float, pad_w: float,
            pad_h: float, court_w: float, court_h: float) -> str:
    """A part with two pads in a row (crystal, inductor): pad 1 left, pad 2 right, courtyard court_w x court_h."""
    body = box_lines(ref, -court_w / 2, -court_h / 2, court_w / 2, court_h / 2, "F.CrtYd") + \
        smd_pad(ref, "1", -pitch / 2, 0, pad_w, pad_h, net_1, shape="rect") + \
        smd_pad(ref, "2", pitch / 2, 0, pad_w, pad_h, net_2, shape="rect")
    return footprint(ref, lib, value, x, y, body)


def sot23(ref: str, value: str, x: float, y: float, gate: str, source: str, drain: str) -> str:
    """SOT-23: 1 gate (left, top), 2 source (left, bottom), 3 drain (right)."""
    body = box_lines(ref, -1.92, -1.7, 1.92, 1.7, "F.CrtYd") + \
        smd_pad(ref, "1", -1.0, -0.95, 0.9, 0.8, gate, shape="rect", pin=("G", "input")) + \
        smd_pad(ref, "2", -1.0, 0.95, 0.9, 0.8, source, shape="rect", pin=("S", "passive")) + \
        smd_pad(ref, "3", 1.0, 0, 0.9, 0.8, drain, shape="rect", pin=("D", "passive"))
    return footprint(ref, "Package_TO_SOT_SMD:SOT-23", value, x, y, body)


def place_blocks(parked: bool = False) -> str:
    """`parked`: the five parts that have a place on place_blocks lie off the board as well (the fixture
    place_loop: every movable part still has to be placed, the anchors too)."""
    global _nets
    _nets = NETS_BLOCKS

    def at(x: float, y: float, park_x: float, park_y: float) -> tuple:
        return (park_x, park_y) if parked else (x, y)
    try:
        parts = []
        # U1: the controller, SOIC-8 with pin types
        body = box_lines("U1", -3.7, -2.75, 3.7, 2.75, "F.CrtYd") + box_lines("U1", -1.95, -2.45, 1.95, 2.45, "F.Fab", 0.1)
        pins = {"1": ("+3V3", "VDD", "power_in"), "2": ("/XI", "XI", "input"), "3": ("/XO", "XO", "output"),
                "4": ("GND", "VSS", "power_in"), "5": ("/DP", "DP", "bidirectional"), "6": ("/DM", "DM", "bidirectional"),
                "7": ("/SENSE", "AIN", "input"), "8": ("+3V3", "VDDA", "power_in")}
        for index in range(4):
            y = round(-1.905 + 1.27 * index, 3)
            for number, x in ((str(index + 1), -2.7), (str(8 - index), 2.7)):
                net_name, name, kind = pins[number]
                body += smd_pad("U1", number, x, y, 1.55, 0.6, net_name, pin=(name, kind))
        parts.append(footprint("U1", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "MCU", *at(125, 118, 186, 106), body))
        parts.append(cap_0402("C1", "100n", *at(129.7, 116.095, 176, 110), "+3V3", "GND"))
        parts.append(cap_0402("C2", "100n", 170, 104, "+3V3", "GND"))
        parts.append(cap_0402("C3", "10u", 170, 107, "+3V3", "GND"))
        parts.append(two_pad("Y1", "Crystal:Crystal_SMD_3225-2Pin", "8MHz", 170, 111, "/XI", "/XO", 2.5, 1.2, 1.6, 4.6, 2.6))
        parts.append(cap_0402("C4", "22p", 170, 115, "/XI", "GND"))
        parts.append(cap_0402("C5", "22p", 170, 118, "/XO", "GND"))
        # U2: buck converter, SOT-23-5
        body = box_lines("U2", -2.05, -1.7, 2.05, 1.7, "F.CrtYd")
        for number, x, y, net_name, name, kind in (("1", -1.1375, -0.95, "VIN", "VIN", "power_in"),
                                                   ("2", -1.1375, 0, "GND", "GND", "power_in"),
                                                   ("3", -1.1375, 0.95, "/EN", "EN", "input"),
                                                   ("4", 1.1375, 0.95, "/5V", "FB", "input"),
                                                   ("5", 1.1375, -0.95, "/SW", "SW", "power_out")):
            body += smd_pad("U2", number, x, y, 1.325, 0.6, net_name, pin=(name, kind))
        parts.append(footprint("U2", "Package_TO_SOT_SMD:SOT-23-5", "BUCK", *at(140, 125, 186, 114), body))
        parts.append(two_pad("L1", "Inductor_SMD:L_1210_3225Metric", "4u7", 170, 122, "/SW", "/5V", 2.8, 1.0, 2.2, 4.6, 3.0))
        parts.append(cap_0402("C6", "10u", 170, 126, "VIN", "GND"))
        parts.append(cap_0402("C7", "22u", 170, 129, "/5V", "GND"))
        # J1: a USB connector at the left edge (fixed: connector)
        body = box_lines("J1", -1.2, -2.2, 1.2, 2.2, "F.CrtYd")
        for number, y, net_name in (("1", -1.5, "VIN"), ("2", -0.5, "/DM"), ("3", 0.5, "/DP"), ("4", 1.5, "GND")):
            body += smd_pad("J1", number, 0, y, 1.2, 0.6, net_name, shape="rect")
        parts.append(footprint("J1", "Connector_USB:USB_Micro-B_Generic", "USB", 104, 120, body))
        parts.append(cap_0402("R1", "10k", 170, 132, "/SENSE", "GND", lib="Resistor_SMD:R_0402_1005Metric"))
        parts.append(sot23("Q1", "FET", *at(148, 108, 186, 120), "/GH", "/PH", "VIN"))
        parts.append(sot23("Q2", "FET", *at(148, 114, 186, 126), "/GL", "GND", "/PH"))
        parts.append(cap_0402("R3", "100k", 176, 104, "/GL", "GND", lib="Resistor_SMD:R_0402_1005Metric"))
        parts.append(cap_0402("C8", "1u", 176, 107, "VIN", "GND"))
        title = "place_loop - block loop fixture of pcbx" if parked else "place_blocks - candidates fixture of pcbx"
        return board_file(title, NETS_BLOCKS, "".join(parts), 160, 140)
    finally:
        _nets = NETS


def place_blocks_classes() -> dict:
    """What the classifier would say about place_blocks (classes.json, swarm/INTERFACES.md 5.1), written by hand."""
    nets = {"GND": "gnd", "+3V3": "power_rail", "VIN": "power_rail", "/5V": "power_rail", "/SW": "switch_node",
            "/PH": "switch_node", "/XI": "clock_crystal", "/XO": "clock_crystal", "/DP": "diff_pair", "/DM": "diff_pair",
            "/SENSE": "analog", "/GH": "gate_drive", "/GL": "gate_drive", "/EN": "slow_digital"}
    parts = {"U1": {"class": "mcu", "role": "main_controller"}, "U2": {"class": "buck"},
             "L1": {"class": "inductor", "noisy": True}, "Y1": {"class": "crystal", "sensitive": True},
             "J1": {"class": "connector", "role": "connector"}, "R1": {"class": "resistor", "sensitive": True},
             "R3": {"class": "resistor"}, "Q1": {"class": "mosfet"}, "Q2": {"class": "mosfet"}}
    roles = {"C1": "decoupling", "C2": "decoupling", "C3": "bulk", "C4": "load_cap", "C5": "load_cap", "C6": "input_cap",
             "C7": "output_cap", "C8": "bulk"}
    parts.update({ref: {"class": "capacitor", "role": role} for ref, role in roles.items()})
    return {
        "schema": 1, "board": "place_blocks",
        "nets": {name: {"class": kind} for name, kind in nets.items()},
        "parts": parts, "ground_nets": ["GND"], "supply_nets": ["+3V3", "VIN", "/5V"], "main_controller": "U1",
        "buses": {"USB": ["/DP", "/DM"]}, "pairs": [{"kind": "usb", "p": "/DP", "n": "/DM"}],
        "converters": [{"ic": "U2", "inductor": "L1", "switch_net": "/SW", "vin_net": "VIN", "vout_net": "/5V",
                        "gnd_net": "GND", "vin_pin": "1", "gnd_pin": "2", "sw_pin": "5", "input_caps": ["C6"],
                        "output_caps": ["C7"], "input_cap_candidates": ["C6", "C8"], "output_cap_candidates": ["C7"],
                        "topology": "buck"}],
        "half_bridges": [{"high": "Q1", "low": "Q2", "switch_net": "/PH", "supply_net": "VIN", "return_net": "GND",
                          "shunt": None, "caps": ["C8"], "gate_nets": {"high": "/GH", "low": "/GL"},
                          "gate_resistors": [], "pulldowns": ["R3"], "snubbers": [],
                          "pins": {"high": {"g": "1", "d": "3", "s": "2"}, "low": {"g": "1", "d": "3", "s": "2"}}}],
        "crystals": [{"ref": "Y1", "nets": ["/XI", "/XO"], "load_caps": ["C4", "C5"], "ic": "U1"}],
        "shunts": [],
        "decoupling": [{"cap": "C1", "ic": "U1", "pin": "8", "net": "+3V3", "gnd_net": "GND", "kind": "small", "value_f": 1e-7},
                       {"cap": "C2", "ic": "U1", "pin": "1", "net": "+3V3", "gnd_net": "GND", "kind": "small", "value_f": 1e-7},
                       {"cap": "C3", "ic": "U1", "pin": "8", "net": "+3V3", "gnd_net": "GND", "kind": "bulk", "value_f": 1e-5},
                       {"cap": "C6", "ic": "U2", "pin": "1", "net": "VIN", "gnd_net": "GND", "kind": "bulk", "value_f": 1e-5},
                       {"cap": "C7", "ic": "L1", "pin": "2", "net": "/5V", "gnd_net": "GND", "kind": "bulk", "value_f": 2.2e-5}],
    }


def place_small_project(name: str = "place_small", patterns: tuple = (("Wide", "/A"),)) -> str:
    """A project file with what the tests need: board minima, two net classes (/A is in class Wide with a
    clearance of 0.4 mm), every placement finding an error."""
    severities = {name: "error" for name in (
        "clearance", "shorting_items", "courtyards_overlap", "copper_edge_clearance", "hole_clearance",
        "hole_to_hole", "items_not_allowed", "malformed_courtyard", "pth_inside_courtyard", "npth_inside_courtyard")}
    severities.update({"missing_courtyard": "ignore", "lib_footprint_issues": "ignore", "lib_footprint_mismatch": "ignore",
                       "silk_overlap": "ignore", "silk_over_copper": "ignore", "silk_edge_clearance": "ignore",
                       "solder_mask_bridge": "ignore", "unconnected_items": "error", "text_height": "ignore",
                       "text_thickness": "ignore", "footprint_type_mismatch": "ignore"})
    data = {
        "board": {"design_settings": {
            "rule_severities": severities,
            "rules": {"min_clearance": 0.0, "min_copper_edge_clearance": 0.5, "min_hole_clearance": 0.25,
                      "min_hole_to_hole": 0.25, "min_track_width": 0.0, "min_via_annular_width": 0.1,
                      "min_via_diameter": 0.5, "min_through_hole_diameter": 0.3}}},
        "meta": {"filename": f"{name}.kicad_pro", "version": 3},
        "net_settings": {
            "classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3,
                         "diff_pair_width": 0.2, "diff_pair_gap": 0.25, "priority": 2147483647},
                        {"name": "Wide", "clearance": 0.4, "track_width": 0.3, "via_diameter": 0.6, "via_drill": 0.3,
                         "diff_pair_width": 0.2, "diff_pair_gap": 0.25, "priority": 0}],
            "meta": {"version": 4},
            "net_colors": None, "netclass_assignments": None,
            "netclass_patterns": [{"netclass": netclass, "pattern": pattern} for netclass, pattern in patterns]},
    }
    return json.dumps(data, indent=2) + "\n"


def main() -> None:
    (HERE / "place_small.kicad_pcb").write_bytes(place_small().encode("utf-8"))
    (HERE / "place_small.kicad_pro").write_bytes(place_small_project().encode("utf-8"))
    print("wrote", HERE / "place_small.kicad_pcb", "and", HERE / "place_small.kicad_pro")
    (HERE / "place_blocks.kicad_pcb").write_bytes(place_blocks().encode("utf-8"))
    (HERE / "place_blocks.kicad_pro").write_bytes(place_small_project("place_blocks", ()).encode("utf-8"))
    (HERE / "place_blocks.classes.json").write_bytes((json.dumps(place_blocks_classes(), indent=1) + "\n").encode("utf-8"))
    print("wrote", HERE / "place_blocks.kicad_pcb", ".kicad_pro and .classes.json")
    (HERE / "place_loop.kicad_pcb").write_bytes(place_blocks(parked=True).encode("utf-8"))
    (HERE / "place_loop.kicad_pro").write_bytes(place_small_project("place_loop", ()).encode("utf-8"))
    (HERE / "place_loop.classes.json").write_bytes((json.dumps(place_blocks_classes(), indent=1) + "\n").encode("utf-8"))
    print("wrote", HERE / "place_loop.kicad_pcb", ".kicad_pro and .classes.json")


if __name__ == "__main__":
    main()
