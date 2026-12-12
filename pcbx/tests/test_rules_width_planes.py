"""
B-211 (v1's B-359 / L-731; switch V2-WIDTH-PLANES) - A PLANE OF THE PLAN THAT CARRIES NO GROUND ON THE INPUT IS NO WIDTH PLANE.

  * pcbx.rules.planes.thermal: with the switch on, a `gnd_plane` layer that KiCad fills with 0.0 % ground AS ITS ZONES
    ASK (a ground zone no pad, via or track of its net reaches is an island and goes) gets no plane factor - in a
    derived plan although it fills with its islands kept, and in the owner's own plan too; the reason is said;
  * a layer that carries ground stays what it was; where KiCad's fill cannot be made nothing is found, and it is said;
  * pcbx.route.run._width_planes: the run hands its own gate no layer that carries no ground on the judge's fill of
    its input, whatever rules.json still names;
  * with the switch off neither is asked and every answer is the old one (off: PCBX_TRY without it AND a scratch
    improvements file, the kept list less the switch - the tree keeps the switch since 2026-12-11, B-510).

No KiCad is needed: the fills are given.
    python -m unittest pcbx.tests.test_rules_width_planes
"""
import contextlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from pcbx import improve
from pcbx.rules import planes
from pcbx.route import run as run_module

SWITCH = "V2-WIDTH-PLANES"
LAYERS = [{"name": "F.Cu", "role": "signal", "reference": "In1.Cu"}, {"name": "In1.Cu", "role": "gnd_plane"},
          {"name": "In4.Cu", "role": "gnd_plane"}, {"name": "B.Cu", "role": "signal", "reference": "In4.Cu"}]
DERIVED = {"source": "derived from the board", "layers": LAYERS}
OWNER = {"source": "knowledge/boards/esc_rev1.yaml", "layers": LAYERS}
CLASSES = {"ground_nets": ["GND"]}
KEPT = {"In1.Cu": 0.981, "In4.Cu": 0.981}                  # esc_rev1.place: with the islands kept both planes fill
ASKED = {"In1.Cu": 0.0, "In4.Cu": 0.912}                   # as the zones ask: no pad or via reaches In1.Cu's ground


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


def fills(islands_seen: list):
    def ground_fill(project, ground_nets, islands=True):
        islands_seen.append(islands)
        return dict(KEPT if islands else ASKED)
    return ground_fill


class TheWidthPlanes(unittest.TestCase):
    def test_a_derived_plane_without_ground_on_the_input_gives_no_factor(self):
        seen = []
        with tried(SWITCH), mock.patch.object(planes, "ground_fill", side_effect=fills(seen)):
            found = planes.thermal(None, CLASSES, DERIVED)
        self.assertEqual(found["layers"], ["In4.Cu"])
        self.assertEqual(sorted(seen), [False, True])                       # both fills were asked, once each
        self.assertEqual((found["evidence"]["In1.Cu"]["accepted"], found["evidence"]["In1.Cu"]["ground_fill"]), (False, 0.981))
        self.assertIn("V2-WIDTH-PLANES", found["evidence"]["In1.Cu"]["basis"])
        self.assertEqual(found["evidence"]["In4.Cu"]["accepted"], True)
        self.assertEqual(len([note for note in found["notes"] if note.startswith("In1.Cu") and "V2-WIDTH-PLANES" in note]), 1)

    def test_the_owners_plane_without_ground_on_the_input_gives_none_either(self):
        seen = []
        with tried(SWITCH), mock.patch.object(planes, "ground_fill", side_effect=fills(seen)):
            found = planes.thermal(None, CLASSES, OWNER)
        self.assertEqual(found["layers"], ["In4.Cu"])
        self.assertEqual(seen, [False])                                     # the owner's word needs no other measure
        self.assertEqual(found["evidence"]["In1.Cu"], {"accepted": False, "basis": planes.NO_GROUND, "ground_fill": 0.0})
        self.assertEqual(found["evidence"]["In4.Cu"]["accepted"], True)
        self.assertIn("owner's layer plan", found["evidence"]["In4.Cu"]["basis"])

    def test_a_plane_the_input_has_no_zone_for_carries_no_ground(self):
        with tried(SWITCH), mock.patch.object(planes, "ground_fill", return_value={"In4.Cu": 0.9}):
            found = planes.thermal(None, CLASSES, OWNER)
        self.assertEqual(found["layers"], ["In4.Cu"])                       # (a layer no fill names has no ground)

    def test_where_kicad_cannot_fill_nothing_is_found_and_it_is_said(self):
        with tried(SWITCH), mock.patch.object(planes, "ground_fill", side_effect=RuntimeError("no KiCad")):
            found = planes.thermal(None, CLASSES, OWNER)
        self.assertEqual(found["layers"], ["In1.Cu", "In4.Cu"])             # the owner's word stands
        self.assertEqual(len([note for note in found["notes"] if "V2-WIDTH-PLANES" in note and "could not be measured" in note]), 1)

    def test_with_the_switch_off_every_answer_is_the_old_one(self):
        seen = []
        with tried(""), mock.patch.object(planes, "ground_fill", side_effect=fills(seen)):
            self.assertFalse(improve.on(SWITCH))
            derived = planes.thermal(None, CLASSES, DERIVED)
            owner = planes.thermal(None, CLASSES, OWNER)
        self.assertEqual((derived["layers"], owner["layers"]), (["In1.Cu", "In4.Cu"], ["In1.Cu", "In4.Cu"]))
        self.assertEqual(seen, [True])                                      # the fill with the islands kept, for the derived plan alone
        self.assertEqual(derived["notes"] + owner["notes"], [])
        self.assertEqual(owner["evidence"]["In1.Cu"]["ground_fill"], None)

    def test_a_plan_without_a_plane_asks_no_fill(self):
        bare = {"source": "derived from the board", "layers": [{"name": "F.Cu", "role": "signal"}, {"name": "B.Cu", "role": "signal"}]}
        with tried(SWITCH), mock.patch.object(planes, "ground_fill", side_effect=AssertionError("not asked")):
            self.assertEqual(planes.thermal(None, CLASSES, bare)["layers"], [])


class WhatTheRunTellsItsGate(unittest.TestCase):
    RULES = {"planes": ["In1.Cu", "In4.Cu"]}                    # a rules.json derived before, or handed in
    PLAN = {"commitment": {"evidence": {"In1.Cu": {"promised": False, "ground_fill": 0.0},
                                        "In4.Cu": {"promised": True, "ground_fill": 0.912}}}}

    def test_no_layer_without_ground_on_the_input_is_handed_in(self):
        said = []
        with tried(SWITCH):
            self.assertEqual(run_module._width_planes(self.RULES, self.PLAN, said.append), ["In4.Cu"])
        self.assertEqual(len(said), 1)
        self.assertIn("In1.Cu", said[0])
        self.assertIn("V2-WIDTH-PLANES", said[0])

    def test_a_layer_the_promise_does_not_name_stays(self):
        with tried(SWITCH):                                               # (not relied on by the plan: nothing measured, nothing taken)
            self.assertEqual(run_module._width_planes({"planes": ["In2.Cu"]}, self.PLAN, [].append), ["In2.Cu"])
            self.assertEqual(run_module._width_planes({"planes": []}, self.PLAN, [].append), [])
            self.assertEqual(run_module._width_planes({}, {}, [].append), [])

    def test_with_the_switch_off_the_planes_of_the_rules_are_handed_in(self):
        said = []
        with tried(""):
            self.assertEqual(run_module._width_planes(self.RULES, self.PLAN, said.append), ["In1.Cu", "In4.Cu"])
        self.assertEqual(said, [])


if __name__ == "__main__":
    unittest.main()
