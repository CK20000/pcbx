"""
B-353 (switch L-751) - the sense pads of a shunt are held back on a shunt's net WITHOUT an estimated current as they
are on one with a current: pcbx.route.critical.taps_without_a_current and route_critical.

K-504, pw_foc_drive (shunt R19 between /p+ and Motor out; R26 and R25 take its voltage to /Uin+ and /Uin-, the inputs of
the amplifier U1): currents.yaml says of /p+ and Motor out 'not_estimated', rules.json gives them no amps, and
`kelvin_pads` names the sense pads of a shunt only on a net with a current. Nobody held R26.1 and R25.1 back, the plain
router joined them like any pad, the judge found 'R19 taps in the pads: 0 (R26.1 on /p+: no track into the pad, R25.1 on
Motor out: no track into the pad)' and named every new track of the shunt's four nets (HR-PWR-02): 13 of the 14 open
connections of pw_foc_drive.place, 8 of 8 of pw_foc_drive.route. A tap that is left open is no break
(pcbx.checker.gate.rule_pwr_02: 'passes, or not completely routed: an open net, not a break').

Tested here, on a real board with a real router - no KiCad:
  * `taps_without_a_current` names what the judge's own check takes for the tap (pcbx.checker.checks_power.sense_side):
    on a shunt net without a current the pad of the series resistor whose other pad lies on a sense net, and a pad of
    the shunt's amplifier - not a capacitor between the two nets, not a part with one pad, not a net WITH a current
    (that one is `kelvin_pads`' and pcbx.route.power's), not the amplifier's pad on a ground net that is no sense net;
    a board without a shunt, and a shunt that is not on the board, name nothing;
  * `route_critical` with the switch: the taps stand in `router.held` with pcbx.route.power's own sentence before
    anything is laid; the plain router then lays the shunt's nets WITHOUT them - no copper on the tap pads, the other
    pads of the two nets joined, the sense nets whole - and the judge's check E9 has NO VALUE for the shunt's three
    items ('not completely routed'): nothing rule_pwr_02 can make a finding of;
  * without the switch nothing is held, the taps are joined like any pad and E9 MEASURES them - the reading that
    refused the copper of K-504;
  * the switch is asked only where there is such a tap, once for the board: not on a board without a shunt, not where
    every net of the shunt has a current;
  * a shunt net with a current is `kelvin_pads`' as before, with the switch on and off, and the two functions never
    name the same net.
"""
import shutil
import unittest
import uuid
from pathlib import Path
from unittest import mock

from shapely.geometry import Point

from pcbx.board import Board
from pcbx.checker import checks_power
from pcbx.checker.context import Context
from pcbx.designrules import Rules
from pcbx.route import critical, power
from pcbx.route.connectivity import Connectivity
from pcbx.route.core import Router

ROOT = Path(critical.__file__).resolve().parents[2]         # the engine whose pcbx is under test, wherever this file lies
TMP = ROOT / "tmp" / "builder" / f"test_taps_held_{uuid.uuid4().hex[:8]}"

HEAD = """(kicad_pcb
	(version 20241229)
	(generator "pcbnew")
	(generator_version "9.0")
	(general (thickness 1.6) (legacy_teardrops no))
	(paper "A4")
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(35 "F.Fab" user)
	)
	(setup (pad_to_mask_clearance 0))
	(net 0 "")
	(net 1 "P")
	(net 2 "M")
	(net 3 "SP")
	(net 4 "SM")
	(net 5 "GND")
"""
NETS = {"P": 1, "M": 2, "SP": 3, "SM": 4, "GND": 5}
# the shunt R19 between P and M; R26 and R25 take its voltage to the sense nets SP and SM, the inputs of the amplifier U1;
# J1 and C1 are the power side of P, Q1 that of M; C1 is a capacitor from P to SP (the judge: no tap)
PARTS = (("R19", 20.0, 20.0, (("1", -1.0, "P"), ("2", 1.0, "M"))),
         ("R26", 18.5, 16.0, (("1", -0.5, "P"), ("2", 0.5, "SP"))),
         ("R25", 21.5, 16.0, (("1", 0.5, "M"), ("2", -0.5, "SM"))),
         ("U1", 20.0, 13.0, (("1", -0.5, "SP"), ("2", 0.5, "SM"))),
         ("J1", 14.0, 20.0, (("1", 0.0, "P"),)),
         ("Q1", 26.0, 20.0, (("1", 0.0, "M"),)),
         ("C1", 16.0, 24.0, (("1", -0.5, "P"), ("2", 0.5, "SP"))))
SHUNT = {"ref": "R19", "pads": ["1", "2"], "sense_nets": ["SM", "SP"], "amplifier": "U1", "nets": ["P", "M"], "ohms": 0.002}


def classes_of(shunts=(SHUNT,), **nets) -> dict:
    kinds = {"P": "switch_node", "M": "switch_node", "SP": "current_sense", "SM": "current_sense", "GND": "gnd", **nets}
    return {"schema": 1, "nets": {net: {"class": kind} for net, kind in kinds.items()},
            "parts": {"R19": {"class": "resistor", "role": "shunt"}, "R26": {"class": "resistor", "role": ""},
                      "R25": {"class": "resistor", "role": ""}, "U1": {"class": "current_sense_amp", "role": "sense_amplifier"},
                      "J1": {"class": "connector", "role": ""}, "Q1": {"class": "fet", "role": ""},
                      "C1": {"class": "capacitor", "role": ""}},
            "shunts": [dict(shunt) for shunt in shunts], "ground_nets": ["GND"], "supply_nets": [], "half_bridges": []}


def with_a_current(net: str, pad_amps: dict, amps: float = 2.0, wide: float = 0.3) -> dict:
    """rules.json as far as the router reads it for a net with a current (as in test_route_critical)."""
    layers = ("F.Cu", "B.Cu")
    inputs = {"project_min_mm": 0.2, "project_width_mm": 0.2, "dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6, "plane_area_in2": None,
              "plane_dist_mm": None, "mode": "revised"}
    return {net: {"class": "switch_node", "amps": amps, "pad_amps": dict(pad_amps), "clearance_mm": 0.2,
                  "width_mm": {name: wide for name in layers}, "width_min_mm": {name: wide for name in layers},
                  "stub_width_mm": {name: 0.2 for name in layers}, "width_inputs": {name: dict(inputs) for name in layers},
                  "neck": {}, "via": {"diameter": 0.6, "drill": 0.3, "count": 1, "amps_per_via": 10.0},
                  "layers_allowed": list(layers)}}


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def board_of(parts=PARTS, renets=()) -> Board:
    """A 20 x 20 mm two-layer board (corner 10, 10) with 0.6 mm SMD pads on F.Cu. `renets`: (pad name, net)."""
    other = dict(renets)
    text = HEAD
    for number, (ref, x, y, pads) in enumerate(parts):
        tail = f"{number:02d}"
        text += f"""	(footprint "T:P" (layer "F.Cu") (uuid "00000000-0000-4000-8000-0000000000{tail}") (at {x} {y})
		(property "Reference" "{ref}" (at 0 -1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000001{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(property "Value" "P" (at 0 1 0) (layer "F.Fab") (uuid "00000000-0000-4000-8000-0000000002{tail}") (effects (font (size 1 1) (thickness 0.15))))
		(attr smd)
"""
        for index, (pad, dx, net) in enumerate(pads):
            net = other.get(f"{ref}.{pad}", net)
            text += (f'		(pad "{pad}" smd rect (at {dx} 0) (size 0.6 0.6) (layers "F.Cu") (net {NETS[net]} "{net}") '
                     f'(uuid "00000000-0000-4000-8000-00000000{index + 3:02d}{tail}"))\n')
        text += "	)\n"
    text += """	(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-4000-8000-000000000999"))
)
"""
    folder = TMP / f"shunt_{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    path = folder / "shunt.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    board = Board.load(path)
    board.seed_uuids(0)
    return board


def copper_on(board: Board, name: str) -> list:
    """The tracks of the pad's net that end on the pad."""
    pad = board.pad(name)
    shape = pad.polygon()
    return [track for track in board.tracks if track.net == pad.net and any(shape.covers(Point(end)) for end in (track.start, track.end))]


class WhatATapIs(unittest.TestCase):
    def test_the_series_resistor_to_a_sense_net_and_the_amplifiers_pad_on_a_shunt_net_without_a_current(self):
        board = board_of()
        found = critical.taps_without_a_current(board, classes_of(), {"nets": {}})
        self.assertEqual(found, {"P": {"shunt": ["R19"], "sense": ["R26.1"]}, "M": {"shunt": ["R19"], "sense": ["R25.1"]}})
        # not C1.1 (a capacitor from P to SP), not J1.1 or Q1.1 (one pad), not R26.2 / R25.2 (they lie on the sense nets)
        # the amplifier's own pin on the shunt's net is a tap as well (the judge: the amplifier pin sits on the net)
        direct = board_of(renets=(("U1.1", "P"), ("R26.2", "GND")))        # U1.1 straight on P; R26 leads to no sense net now
        self.assertEqual(critical.taps_without_a_current(direct, classes_of(), {"nets": {}})["P"], {"shunt": ["R19"], "sense": ["U1.1"]})

    def test_a_net_with_a_current_is_not_named_here_and_kelvin_pads_names_it_as_before(self):
        board = board_of()
        rules = {"nets": with_a_current("P", {"R19.1": 2.0, "J1.1": 2.0, "C1.1": 0.0, "R26.1": 0.0})}
        self.assertEqual(critical.taps_without_a_current(board, classes_of(), rules), {"M": {"shunt": ["R19"], "sense": ["R25.1"]}})
        self.assertEqual(critical.kelvin_pads(board, classes_of(), rules), {"P": {"shunt": ["R19.1"], "sense": ["R26.1"]}})
        both = {"nets": {**with_a_current("P", {"R19.1": 2.0, "R26.1": 0.0}), **with_a_current("M", {"R19.2": 2.0, "R25.1": 0.0})}}
        self.assertEqual(critical.taps_without_a_current(board, classes_of(), both), {})         # every net of the shunt has one
        self.assertEqual(sorted(critical.kelvin_pads(board, classes_of(), both)), ["M", "P"])

    def test_no_shunt_no_tap_and_a_ground_net_is_the_amplifiers_only_as_a_sense_net(self):
        board = board_of()
        self.assertEqual(critical.taps_without_a_current(board, classes_of(shunts=()), {"nets": {}}), {})
        self.assertEqual(critical.taps_without_a_current(board, classes_of(shunts=(dict(SHUNT, ref="R99"),)), {"nets": {}}), {})
        # a low-side shunt: its second net is ground, and the amplifier's ground pin is no tap ...
        low = board_of(renets=(("R19.2", "GND"), ("Q1.1", "GND"), ("R25.1", "GND"), ("U1.2", "GND"), ("R25.2", "GND")))
        shunt = dict(SHUNT, nets=["P", "GND"], sense_nets=["SP"])
        self.assertEqual(critical.taps_without_a_current(low, classes_of(shunts=(shunt,)), {"nets": {}}),
                         {"P": {"shunt": ["R19"], "sense": ["R26.1"]}})
        # ... unless that ground net is itself a sense net of the shunt
        self.assertEqual(critical.taps_without_a_current(low, classes_of(shunts=(dict(shunt, sense_nets=["SP", "GND"]),)), {"nets": {}}),
                         {"P": {"shunt": ["R19"], "sense": ["R26.1"]}, "GND": {"shunt": ["R19"], "sense": ["U1.2"]}})


class TheTapsAreHeldBack(unittest.TestCase):
    def lay(self, on: bool, rules=None, classes=None) -> tuple:
        """What the stage does: the critical nets (pcbx.route.critical.route_critical), then the plain router lays the
        others - here the shunt's two nets and the two sense nets."""
        board = board_of()
        classes = classes or classes_of()
        said = []
        router = Router(board, Rules(board, None, None), rules or {"nets": {}}, log=said.append)
        asked = []

        def switch(change):
            asked.append(change)
            return on and change == "L-751"

        with mock.patch("pcbx.improve.on", side_effect=switch):
            result = critical.route_critical(router, classes)
            laid_first = set(result["nets"])
            held_before_the_rest = {net: dict(pads) for net, pads in router.held.items() if pads}
            router.route_all([net for net in ("P", "M", "SP", "SM") if net not in laid_first])
        opens = dict(Connectivity(board).by_net())
        check = checks_power.check_e9(Context(board.path, board=board, classes=classes, drc={"unconnected_by_net": opens}))
        items = {entry["item"]: entry for entry in check["items"]}
        return board, router, asked, held_before_the_rest, opens, items, said

    def test_with_the_switch_the_plain_router_lays_the_shunts_nets_without_the_taps_and_the_judge_finds_nothing(self):
        board, router, asked, held, opens, items, said = self.lay(True)
        sentence = power.SENSE_HELD.format(shunt="R19")
        self.assertEqual(held, {"P": {"R26.1": sentence}, "M": {"R25.1": sentence}})   # held before the plain router lays a net
        self.assertEqual(asked, ["L-751"])                                 # asked once for the board
        self.assertEqual((copper_on(board, "R26.1"), copper_on(board, "R25.1")), ([], []))        # no copper on the taps
        self.assertEqual(opens, {"P": 1, "M": 1})                          # the two taps, and nothing else of the four nets
        for name in ("R19.1", "J1.1", "C1.1", "R19.2", "Q1.1", "R26.2", "U1.1", "C1.2", "R25.2", "U1.2"):
            self.assertTrue(copper_on(board, name), name)                  # every other pad of the four nets is joined
        self.assertEqual((router.results["P"]["open"], router.results["M"]["open"]), (0, 0))      # a held pad is no end
        # THE JUDGE'S OWN CHECK: the shunt's three items have no value - 'not completely routed'. pcbx.checker.gate
        # rule_pwr_02 walks exactly these items and skips one that 'passes, or [is] not completely routed: an open net,
        # not a break'
        self.assertEqual(sorted(items), ["R19 sense pair", "R19 sense to power copper", "R19 taps in the pads"])
        for entry in items.values():
            self.assertIsNone(entry["value"], entry)
            self.assertFalse(entry["pass"], entry)
        self.assertIn("R26.1 on P: no track into the pad, R25.1 on M: no track into the pad; not completely routed",
                      items["R19 taps in the pads"]["note"])
        self.assertTrue(any("sense pads of shunt R19 on P, a net without an estimated current: R26.1 held back" in line for line in said))

    def test_without_the_switch_nothing_is_held_and_the_judge_measures_the_taps_as_laid(self):
        board, router, asked, held, opens, items, said = self.lay(False)
        self.assertEqual(held, {})
        self.assertEqual(asked, ["L-751"])                                 # asked - there is such a tap - and off
        self.assertTrue(copper_on(board, "R26.1") and copper_on(board, "R25.1"))                 # joined like any pad
        self.assertEqual(opens, {})
        self.assertIsNotNone(items["R19 taps in the pads"]["value"])       # 0 or 1: measured - and judged as written
        self.assertFalse(any("held back" in line for line in said))

    def test_the_switch_is_asked_only_where_there_is_such_a_tap(self):
        _board, _router, asked, held, _opens, _items, _said = self.lay(True, classes=classes_of(shunts=()))
        self.assertEqual((asked, held), ([], {}))                          # a board without a shunt
        both = {"nets": {**with_a_current("P", {"R19.1": 2.0, "J1.1": 2.0, "C1.1": 0.0, "R26.1": 0.0}),
                         **with_a_current("M", {"R19.2": 2.0, "Q1.1": 2.0, "R25.1": 0.0})}}
        for on in (True, False):
            _board, _router, asked, held, _opens, _items, _said = self.lay(on, rules=both)
            self.assertEqual(asked, [], on)                                # every net of the shunt has a current
            sentence = power.SENSE_HELD.format(shunt="R19")
            self.assertEqual(held, {"P": {"R26.1": sentence}, "M": {"R25.1": sentence}}, on)      # pcbx.route.power's, as before

    def test_a_shunt_net_with_a_current_is_held_as_before_and_the_other_one_by_the_switch(self):
        rules = {"nets": with_a_current("P", {"R19.1": 2.0, "J1.1": 2.0, "C1.1": 0.0, "R26.1": 0.0})}
        sentence = power.SENSE_HELD.format(shunt="R19")
        _board, _router, asked, held, opens, _items, _said = self.lay(True, rules=rules)
        self.assertEqual((asked, held), (["L-751"], {"P": {"R26.1": sentence}, "M": {"R25.1": sentence}}))
        self.assertEqual((opens.get("P"), opens.get("M")), (1, 1))
        _board, _router, asked, held, opens, _items, _said = self.lay(False, rules=rules)
        self.assertEqual((asked, held), (["L-751"], {"P": {"R26.1": sentence}}))                 # P as before, M not
        self.assertEqual((opens.get("P"), opens.get("M")), (1, None))


if __name__ == "__main__":
    unittest.main()
