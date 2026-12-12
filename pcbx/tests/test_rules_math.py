"""
B-104 - the calculations of the rules engine against the hand calculations of ACCEPTANCE.md section 8.

  * every case of bench/reference_calc.py reference_table(): widths within 5 %, via counts and spacing exactly,
    impedance within 2 % (the stage limit "Rules" 2 and 3);
  * the numbers printed in ACCEPTANCE.md themselves (so that this is not only code against code);
  * W3 by hand as ACCEPTANCE.md does it; CASE-038 (USB pair 90.0 ohm); CASE-039 (solder is a second sheet);
  * every result carries its inputs and the formula; the inverse functions agree with the forward ones.
"""
import math
import unittest

from bench import reference_calc as ref
from pcbx.rules import currents, impedance, ipc2152, spacing

# ACCEPTANCE.md section 8, as printed there
WIDTHS = {"W1": 0.2860, "W2": 2.0981, "W3": 9.4579, "W4": 0.0822, "W5": 0.9492, "W6": 1.2838, "W7": 0.2657,
          "W8": 10.8830, "W9": 13.4255}
VIAS = {"V1": (1.122, 3), "V2": (1.195, 2), "V3": (1.381, 3), "V4": (2.245, 9)}
IMPEDANCES = {"Z1": 90.0, "Z2": 46.91, "Z3": 53.88, "Z4": 80.74}
SPACINGS = {"S1": 0.05, "S2": 0.05, "S3": 0.13, "S4": 0.1, "S5": 1.25, "S6": 0.8}


class Ipc2152(unittest.TestCase):
    def test_widths_of_every_reference_case_within_5_percent(self):
        table = ref.reference_table()["widths"]
        self.assertEqual(len(table), 9)
        for row in table:
            got = ipc2152.width_mm(row["current_a"], row["dt_k"], row["copper_um"], row["board_mm"],
                                   row["plane_area_in2"], row["plane_dist_mm"], row["mode"])
            self.assertLess(abs(got["width_mm"] - row["width_mm"]) / row["width_mm"], 0.05, row["id"])
            self.assertAlmostEqual(got["width_mm"], WIDTHS[row["id"]], places=3, msg=row["id"])     # as printed
            self.assertAlmostEqual(got["area_mil2"], row["area_mil2"], delta=0.01 * row["area_mil2"])
            self.assertAlmostEqual(got["dt_eff_k"], row["dt_eff_k"], places=2)
            self.assertAlmostEqual(got["product"], row["product"], places=3)
            self.assertEqual(got["extrapolated"], row["extrapolated"], row["id"])

    def test_w3_by_hand(self):
        k1 = 117.555 * 20 ** -0.913 + 1.15
        k2 = 0.84 * 20 ** -0.108 + 1.159
        self.assertAlmostEqual(k1, 8.778, places=3)
        self.assertAlmostEqual(k2, 1.7668, places=4)
        area = k1 * 10 ** k2
        self.assertAlmostEqual(area, 513.1, delta=0.1)                       # the source's own example
        got = ipc2152.width_mm(10.0, 20.0, 35.0, mode="universal")
        self.assertAlmostEqual(got["area_mil2"], area, places=6)
        self.assertAlmostEqual(got["width_mm"], area * 0.0254 ** 2 / 0.035, places=6)
        self.assertAlmostEqual(got["width_mm"], 9.458, places=3)

    def test_result_carries_inputs_formula_and_source(self):
        got = ipc2152.width_mm(3.0, 10.0, 35.0, 1.6, 2.0, 0.2, "revised")
        self.assertEqual(got["inputs"], {"current_a": 3.0, "dt_k": 10.0, "t_cu_um": 35.0, "board_mm": 1.6,
                                         "plane_area_in2": 2.0, "plane_dist_mm": 0.2, "mode": "revised"})
        self.assertIn("117.555", got["formula"])
        self.assertIn("dT_eff", got["formula"])
        self.assertIn("IPC-2152", got["source"])
        for key in ("m_cu", "m_board", "m_plane_area", "m_plane_dist", "product", "dt_eff_k", "area_mm2"):
            self.assertIn(key, got)
        self.assertNotIn("dT_eff", ipc2152.width_mm(3.0, 10.0, 35.0, mode="universal")["formula"])

    def test_correction_factors(self):
        self.assertEqual(ipc2152.copper_weight(35.0), "1oz")
        self.assertEqual(ipc2152.copper_weight(15.2), "1oz")
        self.assertEqual(ipc2152.copper_weight(70.0), "2oz")
        self.assertEqual(ipc2152.copper_weight(105.0), "3oz")
        self.assertAlmostEqual(ipc2152.modifiers(1.0, 35.0, 70 * 0.0254)["m_board"], 1.0, places=2)       # 1.0 at 70 mil
        factors = ipc2152.modifiers(1.0, 105.0, 1.6, 45.0, 0.2)
        self.assertEqual((factors["m_cu"], factors["m_plane_area"]), (1.0, 0.89))
        self.assertEqual(ipc2152.modifiers(1.0, 35.0, 1.6, 25.0, 0.2)["m_plane_area"], 0.94)
        self.assertEqual(ipc2152.modifiers(1.0, 35.0, 1.6, 25.0, 4.0)["m_plane_dist"], 1.0)               # > 125 mil
        self.assertEqual(ipc2152.modifiers(1.0, 35.0, 1.6)["m_plane_dist"], 1.0)                          # no plane
        # a plane close by lets the same current through a narrower track; more current always needs more width
        near = ipc2152.width_mm(3.0, 10.0, 35.0, 1.6, 2.0, 0.1)["width_mm"]
        far = ipc2152.width_mm(3.0, 10.0, 35.0, 1.6, 2.0, 1.0)["width_mm"]
        self.assertLess(near, far)                         # m_plane_dist is smaller near a plane: dT_eff larger
        self.assertLess(ipc2152.width_mm(1.0, 10.0, 35.0)["width_mm"], ipc2152.width_mm(2.0, 10.0, 35.0)["width_mm"])
        self.assertLess(ipc2152.width_mm(2.0, 20.0, 35.0)["width_mm"], ipc2152.width_mm(2.0, 10.0, 35.0)["width_mm"])
        self.assertLess(ipc2152.width_mm(2.0, 10.0, 70.0)["width_mm"], ipc2152.width_mm(2.0, 10.0, 35.0)["width_mm"])

    def test_bad_input_is_refused(self):
        for args in ((0.0, 10.0, 35.0), (-1.0, 10.0, 35.0), (1.0, 0.0, 35.0), (1.0, 10.0, 0.0)):
            with self.assertRaises(ValueError):
                ipc2152.width_mm(*args)
        with self.assertRaises(ValueError):
            ipc2152.width_mm(1.0, 10.0, 35.0, mode="guess")

    def test_extrapolation_is_flagged(self):
        self.assertTrue(ipc2152.width_mm(35.0, 30.0, 70.0, 1.6, 6.0, 0.2)["extrapolated"])                 # above 30 A
        self.assertTrue(ipc2152.width_mm(1.0, 1.0, 35.0, mode="universal")["extrapolated"])                # dT below 2 K
        self.assertFalse(ipc2152.width_mm(3.0, 10.0, 35.0, 1.6, 2.0, 0.2)["extrapolated"])

    def test_inverse_gives_the_current_back(self):
        for current, dt, copper, area, dist, mode in ((0.5, 10.0, 35.0, None, None, "revised"),
                                                      (3.0, 10.0, 35.0, 2.0, 0.2, "revised"),
                                                      (1.2, 20.0, 15.2, 2.0, 0.1528, "revised"),
                                                      (20.0, 30.0, 70.0, None, None, "universal")):
            width = ipc2152.width_mm(current, dt, copper, 1.6, area, dist, mode)["width_mm"]
            back = ipc2152.current_for_width_a(width, dt, copper, 1.6, area, dist, mode)
            self.assertAlmostEqual(back, current, places=4)
        self.assertEqual(ipc2152.current_for_width_a(0.0, 10.0, 35.0), 0.0)

    def test_vias_of_every_reference_case_exactly(self):
        table = ref.reference_table()["vias"]
        self.assertEqual(len(table), 4)
        for row in table:
            per_via = ipc2152.via_current_a(row["drill_mm"], row["plating_um"], row["dt_k"])
            count = ipc2152.via_count(row["current_a"], row["drill_mm"], row["plating_um"], row["dt_k"])
            self.assertEqual(count, row["count"], row["id"])
            self.assertAlmostEqual(per_via, row["via_current_a"], places=3)
            self.assertEqual(count, VIAS[row["id"]][1], row["id"])                                # as printed
            self.assertAlmostEqual(per_via, VIAS[row["id"]][0], places=3)
        whole = ipc2152.via(3.0, 0.2)
        self.assertEqual(whole["count"], 3)
        self.assertEqual(whole["inputs"], {"current_a": 3.0, "drill_mm": 0.2, "plating_um": 18.0, "dt_k": 10.0})
        self.assertIn("ceil", whole["formula"])
        self.assertAlmostEqual(whole["barrel_area_mm2"], math.pi * 0.218 * 0.018, places=9)

    def test_via_count_edges(self):
        per_via = ipc2152.via_current_a(0.2)
        self.assertEqual(ipc2152.via_count(0.001, 0.2), 1)                   # never fewer than one
        self.assertEqual(ipc2152.via_count(per_via, 0.2), 1)                 # exactly the rating: one is enough
        self.assertEqual(ipc2152.via_count(per_via * 1.001, 0.2), 2)
        self.assertEqual(ipc2152.via_count(per_via * 2, 0.2), 2)
        # the notes rate a 0.2 mm via at 1.12 to 1.46 A for 10 K (sources/FC/H743_FC/analysis/FINDINGS.md:95)
        self.assertTrue(1.12 <= round(per_via, 2) <= 1.46)


class Impedance(unittest.TestCase):
    def value(self, row):
        if row["kind"] == "microstrip_zdiff":
            return impedance.microstrip_zdiff(row["w_mm"], row["s_mm"], row["h_mm"], row["t_mm"], row["er"])
        if row["kind"] == "microstrip_z0":
            return impedance.microstrip_z0(row["w_mm"], row["h_mm"], row["t_mm"], row["er"])
        if row["kind"] == "stripline_z0":
            return impedance.stripline_z0(row["w_mm"], row["h_mm"], row["t_mm"], row["er"])
        return impedance.stripline_zdiff(row["w_mm"], row["s_mm"], row["h_mm"], row["t_mm"], row["er"])

    def test_every_reference_case_within_2_percent(self):
        table = ref.reference_table()["impedances"]
        self.assertEqual(len(table), 4)
        for row in table:
            got = self.value(row)
            self.assertLess(abs(got - row["ohm"]) / row["ohm"], 0.02, row["id"])
            self.assertAlmostEqual(got, IMPEDANCES[row["id"]], delta=0.01, msg=row["id"])           # as printed

    def test_case_038_usb_pair_of_the_notes(self):
        got = impedance.microstrip_zdiff(w=0.30, s=0.18, h=0.2234, t=0.035, er=4.25)
        self.assertLess(abs(got - 90.0) / 90.0, 0.01)
        told = impedance.explain("microstrip_zdiff", 0.30, 0.2234, 0.035, 4.25, s=0.18)
        self.assertAlmostEqual(told["ohm"], got)
        self.assertEqual(told["inputs"], {"w_mm": 0.30, "h_mm": 0.2234, "t_mm": 0.035, "er": 4.25, "s_mm": 0.18})
        self.assertIn("0.48", told["formula"])
        self.assertTrue(told["valid"])
        self.assertIn("IPC-2141A", told["source"])

    def test_stripline_pair_and_validity_notes(self):
        single = impedance.stripline_z0(0.15, 0.468, 0.0152, 4.4)
        pair = impedance.stripline_zdiff(0.15, 0.15, 0.468, 0.0152, 4.4)
        self.assertAlmostEqual(pair, 2 * single * (1 - 0.347 * math.exp(-2.9 * 0.15 / 0.468)), places=9)
        self.assertLess(pair, 2 * single)
        wide = impedance.explain("microstrip_z0", 1.0, 0.1, 0.035, 4.3)
        self.assertFalse(wide["valid"])
        self.assertIn("w/h", wide["notes"][0])
        with self.assertRaises(ValueError):
            impedance.explain("coax", 0.2, 0.1, 0.035, 4.3)

    def test_solve_width_is_the_inverse(self):
        for kind, h, t, er, target in (("microstrip", 0.1164, 0.035, 4.16, 50.0), ("microstrip", 0.2234, 0.035, 4.25, 75.0),
                                       ("stripline", 0.468, 0.0152, 4.4, 50.0)):
            solved = impedance.solve_width(target, h, t, er, kind=kind, step=0.001)
            self.assertTrue(solved["reachable"], kind)
            forward = (impedance.microstrip_z0 if kind == "microstrip" else impedance.stripline_z0)(
                solved["exact_width_mm"], h, t, er)
            self.assertAlmostEqual(forward, target, places=6)
            self.assertLess(abs(solved["ohm"] - target) / target, 0.01)
            self.assertEqual(solved["target_ohm"], target)
            self.assertIn("formula", solved)
        thin = impedance.solve_width(150.0, 0.1, 0.035, 4.3, w_min=0.1)       # cannot be reached at 0.1 mm
        self.assertFalse(thin["reachable"])
        self.assertEqual(thin["width_mm"], 0.1)
        self.assertLess(thin["ohm"], 150.0)
        self.assertTrue(thin["notes"])

    def test_solve_pair_reproduces_the_usb_pair_of_the_notes(self):
        solved = impedance.solve_pair(90.0, h=0.2234, t=0.035, er=4.25)       # gap 0.8 h -> 0.18, width solved
        self.assertEqual(solved["gap_mm"], 0.18)
        self.assertAlmostEqual(solved["width_mm"], 0.30, delta=0.005)
        self.assertLess(abs(solved["ohm"] - 90.0) / 90.0, 0.01)
        self.assertIn("ASSUMED", solved["gap_basis"])
        given_gap = impedance.solve_pair(90.0, 0.2234, 0.035, 4.25, s=0.18, step=0.001)
        self.assertAlmostEqual(given_gap["width_mm"], 0.30, delta=0.002)
        given_width = impedance.solve_pair(90.0, 0.2234, 0.035, 4.25, w=0.30, step=0.001)
        self.assertAlmostEqual(given_width["gap_mm"], 0.18, delta=0.002)
        self.assertTrue(given_width["reachable"])
        stripline = impedance.solve_pair(100.0, 0.468, 0.0152, 4.4, kind="stripline", s=0.2, step=0.001)
        self.assertLess(abs(impedance.stripline_zdiff(stripline["width_mm"], 0.2, 0.468, 0.0152, 4.4) - 100.0), 1.0)
        impossible = impedance.solve_pair(200.0, 0.1, 0.035, 4.3, w=0.3)      # 2 Z0 is below the target
        self.assertFalse(impossible["reachable"])
        self.assertFalse(impossible["valid"])


class Spacing(unittest.TestCase):
    def test_every_reference_case_exactly(self):
        table = ref.reference_table()["spacings"]
        self.assertEqual(len(table), 6)
        for row in table:
            self.assertEqual(spacing.spacing_mm(row["volts"], row["kind"]), row["mm"], row["id"])
            self.assertEqual(spacing.spacing_mm(row["volts"], row["kind"]), SPACINGS[row["id"]], row["id"])

    def test_whole_table_equals_the_reference_and_row_edges(self):
        for volts in (0, 1, 15, 15.01, 30, 30.01, 50, 51, 100, 101, 150, 151, 170, 171, 250, 300, 301, 500, 501, 800, 1000):
            for kind in ("inner", "outer_bare", "outer_masked"):
                self.assertAlmostEqual(spacing.spacing_mm(volts, kind), ref.spacing_mm(volts, kind), places=12,
                                       msg=f"{volts} V {kind}")
        self.assertEqual(spacing.spacing_mm(-48.0), spacing.spacing_mm(48.0))          # the difference counts
        self.assertAlmostEqual(spacing.spacing_mm(600.0, "outer_masked"), 0.8 + 100 * 0.00305, places=9)
        with self.assertRaises(ValueError):
            spacing.spacing_mm(12.0, "underwater")

    def test_explain_names_row_column_and_source(self):
        told = spacing.explain(48.0)
        self.assertEqual((told["mm"], told["row_volts_max"]), (0.13, 50.0))
        self.assertIn("B4", told["column"])
        self.assertIn("IPC-2221B", told["source"])
        self.assertEqual(told["inputs"], {"volts": 48.0, "kind": "outer_masked"})
        self.assertEqual(told["note"], "")
        high = spacing.explain(230.0, "outer_bare")
        self.assertEqual(high["mm"], 1.25)
        self.assertIn("safety standard", high["note"])
        self.assertIn("above", spacing.explain(800.0)["formula"])


class SolderSheet(unittest.TestCase):
    def test_case_039_solder_is_a_second_sheet_in_parallel(self):
        table = ref.reference_table()["solder_gain"]
        self.assertAlmostEqual(currents.solder_gain(35.0, 0.1), table["0.1mm"], places=4)
        self.assertAlmostEqual(currents.solder_gain(35.0, 0.3), table["0.3mm"], places=4)
        self.assertAlmostEqual(100 * currents.solder_gain(35.0, 0.1), 37.2, delta=1.0)     # ACCEPTANCE: 37.2 % and 111.7 %
        self.assertAlmostEqual(100 * currents.solder_gain(35.0, 0.3), 111.7, delta=1.0)
        # never copper thickness + solder thickness: that would be 286 % and 857 %
        self.assertLess(currents.solder_gain(35.0, 0.1), 0.5)
        bare = currents.sheet_conductance(35.0)
        self.assertAlmostEqual(bare, 35e-6 / 1.72e-8, places=6)
        self.assertAlmostEqual(currents.sheet_conductance(35.0, 0.1), 35e-6 / 1.72e-8 + 1e-4 / 1.32e-7, places=6)
        self.assertAlmostEqual(currents.sheet_resistance(35.0), 1.72e-8 / 35e-6, places=12)   # 0.49 mohm per square
        self.assertEqual(currents.resistivities(), (1.72e-8, 1.32e-7))                        # HR-PWR-05 params
        with self.assertRaises(ValueError):
            currents.sheet_conductance(35.0, -0.1)


if __name__ == "__main__":
    unittest.main()
