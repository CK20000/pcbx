"""
THE TWO PLAIN PLACES OF pcbx/route/run.py THAT MOVE WITH THE NEXT STEP's BATCH (BUILDER-A, 2026-12-06):

  * `_noise_keeper()` - BUILDER-C's `keep_noise_off` of pcbx.place.placer (B-351, switch L-750) or None where the placer
    of the tree has no such name yet: the stage's file may stand in a tree before B-351's placer.py does (the
    coordinator's word of 03:59), and a place flow there is what it was before that line came;
  * `_lattice_vias_said(run, router)` - B-356 (L-754): where pcbx.route.core laid the vias of the run smaller than their
    net class's (a doubled cell), deviations.csv gets one row for each size; a router that fitted nothing, and a core.py
    that knows no such thing, say nothing.

No KiCad is needed.
"""
import sys
import types
import unittest
from types import SimpleNamespace
from unittest import mock

from pcbx import run as run_module
from pcbx.route import run as route_run


class TheNoiseKeeper(unittest.TestCase):
    def placer(self, **names) -> types.ModuleType:
        module = types.ModuleType("pcbx.place.placer")
        for name, value in names.items():
            setattr(module, name, value)
        return module

    def test_it_is_the_placers_own_function_where_the_placer_has_one(self):
        def keep_noise_off(router, classes, moved_parts):
            return 3
        with mock.patch.dict(sys.modules, {"pcbx.place.placer": self.placer(keep_noise_off=keep_noise_off)}):
            self.assertIs(route_run._noise_keeper(), keep_noise_off)

    def test_a_placer_that_has_no_such_name_gives_none(self):
        with mock.patch.dict(sys.modules, {"pcbx.place.placer": self.placer(Placer=object)}):
            self.assertIsNone(route_run._noise_keeper())

    def test_no_placer_at_all_gives_none(self):
        with mock.patch.dict(sys.modules, {"pcbx.place.placer": None}):       # the import fails: ImportError
            self.assertIsNone(route_run._noise_keeper())


class TheRowOfTheViaOnTheLattice(unittest.TestCase):
    def test_one_row_of_deviations_csv_for_each_size(self):
        run = mock.Mock()
        router = SimpleNamespace(grid=SimpleNamespace(step=0.1),
                                 vias_on_the_lattice=lambda: [{"class_mm": [0.889, 0.4], "laid_mm": [0.8, 0.4]},
                                                              {"class_mm": [1.2, 0.6], "laid_mm": [1.0, 0.6]}])
        self.assertEqual(route_run._lattice_vias_said(run, router), 2)
        self.assertEqual(run.deviation.call_count, 2)
        first = run.deviation.call_args_list[0]
        self.assertEqual(first.args, ("route", "the vias of this run", "other"))
        self.assertEqual((first.kwargs["item"], first.kwargs["value"], first.kwargs["limit"]),
                         ("via below its net class's size", "0.8 / 0.4 mm", "0.889 / 0.4 mm"))
        self.assertIn("0.889 -> 0.8 mm, the drill as it is", first.kwargs["reason"])
        self.assertIn("doubled to 0.1 mm", first.kwargs["reason"])
        self.assertTrue(first.kwargs["recovery_step"])
        self.assertEqual(run.deviation.call_args_list[1].kwargs["value"], "1 / 0.6 mm")
        self.assertIn(first.args[2], run_module.DEVIATION_KINDS)               # a kind deviations.csv knows

    def test_a_router_that_fitted_nothing_and_a_core_that_knows_no_such_thing_say_nothing(self):
        run = mock.Mock()
        self.assertEqual(route_run._lattice_vias_said(run, SimpleNamespace(grid=SimpleNamespace(step=0.05), vias_on_the_lattice=lambda: [])), 0)
        self.assertEqual(route_run._lattice_vias_said(run, SimpleNamespace(grid=SimpleNamespace(step=0.1))), 0)      # the tree's core.py of before
        run.deviation.assert_not_called()


if __name__ == "__main__":
    unittest.main()
