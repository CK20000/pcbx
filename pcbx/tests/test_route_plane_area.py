"""
B-333 (switch V2-GATE-PLANE-AREA) - THE RUN'S OWN GATE IS TOLD THE AREA OF ITS WIDTH PLANES
(pcbx.route.run._width_plane_areas).

IPC-2152's plane factor has two parts: the distance to the plane and the plane's area (the frozen calculator: 0.94 from
20 in2, 0.89 from 40 in2). rules.json sizes its widths with both; the promise the run hands its own gate named the
layers alone (K-221: `width_planes`), so the gate's reading took the area factor as 1.0 and asked more width than the
rules had laid. Night 3 of 2026-12-10, system76_launch.route, all four sides: `0.920 mm for 3 A (mesh), needs 1.013 mm
(HR-PWR-01)` - 259 items of +3V6 and GND taken off by the run's own reading, where the benchmark's judge (N-001b: the
largest ground piece of In1.Cu, 50.2 in2) asks 0.918 mm.

  * with the area named, the judge's own function (checks_current.required_width) asks of system76_launch's stack what
    the engine's calculator gave the rules - 0.9177 mm on F.Cu, 1.0219 mm on B.Cu - and without it 10.4 % more;
  * the mm2 are never read back as less than the rules' in2: an area of exactly 20 or 40 in2 stays on its side of
    the step, and no area is lifted over one;
  * below 20 in2 nothing is named, the switch is not even asked and the promise stays what it was, key for key; only
    width planes are named, only those rules.json has an area of; what cannot be read names nothing and is said;
  * with the switch off nothing is named and nothing is said (off: PCBX_TRY without it AND a scratch improvements
    file, the kept list less the switch - the tree keeps the switch since 2026-12-11, B-510).

No KiCad is needed.
    python -m unittest pcbx.tests.test_route_plane_area
"""
import contextlib
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import yaml

from pcbx import improve
from pcbx.checker import checks_current
from pcbx.rules import ipc2152
from pcbx.route import run as run_module

SWITCH = "V2-GATE-PLANE-AREA"
PER_IN2 = checks_current.MM2_PER_IN2
SYSTEM76 = {"planes": ["In1.Cu"], "plane_area_in2": {"In1.Cu": 46.463}}     # rules.json of system76_launch.route


@contextlib.contextmanager
def tried(switches: str):
    """PCBX_TRY as given. A case that does not name SWITCH there needs it OFF: it reads a scratch improvements file too
    (PCBX_IMPROVEMENTS_FILE) - the kept list in force LESS the switch, its overrides as they are. So the case stays
    true whatever the tree keeps (B-510: the switch is kept since 2026-12-11)."""
    if SWITCH in [name.strip() for name in switches.split(",")]:
        with mock.patch.dict(os.environ, {improve.ENV_TRY: switches}):
            yield
        return
    state = improve.reload()
    less = {"kept": [name for name in state["kept"] if name != SWITCH], "reverted": list(state["reverted"]),
            "overrides": state["overrides"]}
    with tempfile.TemporaryDirectory() as folder:
        scratch = Path(folder) / "improvements_less_the_switch.yaml"
        scratch.write_text(yaml.safe_dump(less), encoding="utf-8")
        with mock.patch.dict(os.environ, {improve.ENV_TRY: switches, improve.ENV_FILE: str(scratch)}):
            yield


class Stackup:
    """system76_launch: four layers of 35 um copper, 0.48 mm between each two, 1.6 mm in all."""
    ORDER = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
    board_thickness = 1.6

    def copper_thickness(self, layer):
        return 0.035

    def distance(self, layer, other):
        first, second = sorted((self.ORDER.index(layer), self.ORDER.index(other)))
        return 0.48 * (second - first) + 0.035 * (second - first - 1)


def promise(rules, switches=SWITCH):
    """The promise as pcbx.route.run hands it to its own gate (an engine's own call: `frees` False)."""
    handed = {"plane_layers": list(rules["planes"]), "frees": False, "width_planes": list(rules["planes"])}
    with tried(switches):
        areas = run_module._width_plane_areas(rules, handed["width_planes"])
    if areas:
        handed["layers"] = areas
    return handed


def context(planes):
    """What checks_current.required_width reads of the judge's Context."""
    return types.SimpleNamespace(board=types.SimpleNamespace(stackup=Stackup()), layers=list(Stackup.ORDER), planes=planes,
                                 plane_layers=list(planes["plane_layers"]), width_planes=list(planes["width_planes"]))


def area_factor(area):
    return checks_current.reference_calc().ipc2152_modifiers(3.0, 35.0, 1.6, area, 0.48)["m_plane_area"]


class TheGateAsksWhatTheRulesLaid(unittest.TestCase):
    def test_the_switch_has_its_name(self):
        self.assertEqual(run_module.GATE_PLANE_AREA, SWITCH)

    def test_system76_launch_three_amperes_on_the_outer_layers(self):
        told = context(promise(SYSTEM76))
        untold = context(promise(SYSTEM76, ""))
        front, inputs = checks_current.required_width(told, "GND", "F.Cu", 3.0)
        back, _inputs = checks_current.required_width(told, "GND", "B.Cu", 3.0)
        self.assertEqual((inputs["plane"], inputs["plane_dist_mm"], inputs["plane_area_in2"]), ("In1.Cu", 0.48, 46.463))
        # the engine's own calculator, with the inputs rules.json sized with: the same width, to the last digit that counts
        self.assertAlmostEqual(front, ipc2152.width_mm(3.0, 10.0, 35.0, 1.6, 46.463, 0.48)["width_mm"], places=6)
        self.assertAlmostEqual(back, ipc2152.width_mm(3.0, 10.0, 35.0, 1.6, 46.463, 0.995)["width_mm"], places=6)
        self.assertAlmostEqual(front, 0.9177, places=3)
        self.assertAlmostEqual(back, 1.0219, places=3)
        self.assertLessEqual(front, 0.92)                                   # what rules.json gives F.Cu for 3 A, and what was laid
        self.assertLessEqual(back, 1.03)                                    # ... and B.Cu
        # without the area: the night's `needs 1.013 mm` - more than the rules laid, on both layers
        was_front, was_inputs = checks_current.required_width(untold, "GND", "F.Cu", 3.0)
        was_back, _inputs = checks_current.required_width(untold, "GND", "B.Cu", 3.0)
        self.assertEqual((was_inputs["plane"], was_inputs["plane_area_in2"]), ("In1.Cu", None))
        self.assertAlmostEqual(was_front, 1.0128, places=3)
        self.assertAlmostEqual(was_back, 1.1296, places=3)
        self.assertGreater(was_front, 0.92)
        self.assertGreater(was_back, 1.03)
        self.assertAlmostEqual(was_front / front, 1.104, places=2)

    def test_the_plane_layer_itself_does_not_move(self):
        told, untold = context(promise(SYSTEM76)), context(promise(SYSTEM76, ""))
        self.assertEqual(checks_current.required_width(told, "GND", "In1.Cu", 3.0)[0],
                         checks_current.required_width(untold, "GND", "In1.Cu", 3.0)[0])     # no plane beside the plane
        self.assertAlmostEqual(checks_current.required_width(told, "GND", "In1.Cu", 3.0)[0], 2.004, places=3)

    def test_a_plane_between_twenty_and_forty_square_inches(self):
        rules = {"planes": ["In1.Cu"], "plane_area_in2": {"In1.Cu": 34.755}}               # video_4layer.place
        told, untold = context(promise(rules)), context(promise(rules, ""))
        front = checks_current.required_width(told, "+5V", "F.Cu", 3.0)[0]
        self.assertAlmostEqual(front, ipc2152.width_mm(3.0, 10.0, 35.0, 1.6, 34.755, 0.48)["width_mm"], places=6)
        self.assertAlmostEqual(front, 0.961, places=3)
        self.assertAlmostEqual(checks_current.required_width(untold, "+5V", "F.Cu", 3.0)[0] / front, 1.054, places=2)


class TheAreaIsTheRulesOwn(unittest.TestCase):
    def named(self, area):
        with tried(SWITCH):
            return run_module._width_plane_areas({"plane_area_in2": {"In1.Cu": area}}, ["In1.Cu"])

    def test_never_read_back_below_the_rules_and_never_over_a_step(self):
        thousandths = list(range(19990, 20011)) + list(range(39990, 40011)) + [25000, 46463, 100000, 1234567]
        for count in thousandths:
            area = count / 1000.0
            named = self.named(area)
            if area < 20.0:
                self.assertEqual(named, {}, area)
                continue
            read_back = named["In1.Cu"]["ground_mm2"] / PER_IN2                       # as checks_current.plane_of reads it
            self.assertGreaterEqual(read_back, area, area)
            self.assertLess(read_back - area, 1e-9, area)
            self.assertEqual(area_factor(read_back), area_factor(area), area)
        self.assertEqual((area_factor(self.named(20.0)["In1.Cu"]["ground_mm2"] / PER_IN2),
                          area_factor(self.named(40.0)["In1.Cu"]["ground_mm2"] / PER_IN2),
                          area_factor(self.named(39.999)["In1.Cu"]["ground_mm2"] / PER_IN2)), (0.94, 0.89, 0.94))

    def test_below_the_first_step_the_promise_stays_what_it_was_and_the_switch_is_not_asked(self):
        for area in (0.0, 2.674, 10.41, 19.999):                                      # esc_rev1, tinytapeout_rp2040, ...
            rules = {"planes": ["In1.Cu"], "plane_area_in2": {"In1.Cu": area}}
            with mock.patch.object(improve, "on", side_effect=AssertionError("the switch was asked")):
                self.assertEqual(promise(rules), {"plane_layers": ["In1.Cu"], "frees": False, "width_planes": ["In1.Cu"]}, area)

    def test_only_width_planes_with_an_area_of_the_rules_are_named_and_it_is_said(self):
        rules = {"plane_area_in2": {"In1.Cu": 46.463, "In4.Cu": 25.0, "B.Cu": 30.0, "In2.Cu": 3.0}}
        said = []
        with tried(SWITCH):
            named = run_module._width_plane_areas(rules, ["In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu"], said.append)
        self.assertEqual(sorted(named), ["In1.Cu", "In4.Cu"])                         # B.Cu is no width plane; In2 small; In3 unknown
        self.assertEqual(sorted(named["In1.Cu"]), ["ground_mm2"])
        self.assertEqual(len(said), 1)
        self.assertIn("In1.Cu (46.463 in2)", said[0])
        self.assertIn("In4.Cu (25 in2)", said[0])
        self.assertIn(SWITCH, said[0])
        self.assertNotIn("B.Cu", said[0])

    def test_nothing_to_name_says_nothing(self):
        said = []
        with tried(SWITCH):
            self.assertEqual(run_module._width_plane_areas({}, ["In1.Cu"], said.append), {})
            self.assertEqual(run_module._width_plane_areas({"plane_area_in2": {}}, ["In1.Cu"], said.append), {})
            self.assertEqual(run_module._width_plane_areas({"plane_area_in2": {"In1.Cu": 46.463}}, [], said.append), {})
            self.assertEqual(run_module._width_plane_areas({"plane_area_in2": {"In1.Cu": 2.7}}, ["In1.Cu"], said.append), {})
        self.assertEqual(said, [])

    def test_an_area_that_cannot_be_read_names_nothing_and_it_is_said(self):
        said = []
        rules = {"plane_area_in2": {"In1.Cu": "wide", "In4.Cu": 46.463}}
        with tried(SWITCH):
            self.assertEqual(run_module._width_plane_areas(rules, ["In1.Cu", "In4.Cu"], said.append), {})
            self.assertEqual(run_module._width_plane_areas(rules, ["In1.Cu", "In4.Cu"]), {})       # (and without a log)
        self.assertEqual(len(said), 1)
        self.assertIn("was not named", said[0])


class WithTheSwitchOff(unittest.TestCase):
    def test_nothing_is_named_and_nothing_is_said(self):
        said = []
        with tried(""):
            self.assertFalse(improve.on(SWITCH))
            self.assertEqual(run_module._width_plane_areas(SYSTEM76, ["In1.Cu"], said.append), {})
            self.assertEqual(run_module._width_plane_areas({"plane_area_in2": {"In1.Cu": "wide"}}, ["In1.Cu"], said.append), {})
        self.assertEqual(said, [])
        self.assertEqual(promise(SYSTEM76, ""), {"plane_layers": ["In1.Cu"], "frees": False, "width_planes": ["In1.Cu"]})

    def test_another_switch_does_not_name_it(self):
        self.assertEqual(promise(SYSTEM76, "V2-WIDTH-PLANES"), {"plane_layers": ["In1.Cu"], "frees": False, "width_planes": ["In1.Cu"]})
        self.assertEqual(sorted(promise(SYSTEM76, "V2-WIDTH-PLANES," + SWITCH)), ["frees", "layers", "plane_layers", "width_planes"])


if __name__ == "__main__":
    unittest.main()
