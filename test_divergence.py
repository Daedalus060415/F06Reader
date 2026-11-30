# -*- coding: utf-8 -*-
"""SOL 144 divergence: parser, velocity conversion and critical point."""
import math
import os
import unittest
from pathlib import Path

import f06_parser as P
import f06_divergence_view as V

SAMPLE = Path(__file__).with_name("samples") / "sol144_divergence.f06"
REAL = Path(r"D:\codex_projects\nastran_divergence_20261126\main144\wing_divergence.f06")


class SyntheticTests(unittest.TestCase):
    def setUp(self):
        self.data = P.parse_f06(str(SAMPLE))

    def test_detected_and_requested(self):
        self.assertEqual(self.data.sol, 144)
        self.assertTrue(self.data.divergence_requested)
        self.assertEqual(len(self.data.divergence), 3)

    def test_cases_and_roots(self):
        cases = self.data.divergence
        self.assertEqual([case.mach for case in cases], [0.1, 0.5, 0.9])
        self.assertAlmostEqual(cases[0].q_div, 24026.84, places=2)
        self.assertAlmostEqual(cases[2].q_div, 12486.52, places=2)
        self.assertEqual([len(case.roots) for case in cases], [2, 2, 1])
        self.assertEqual(cases[0].method, "UPPER HESSENBERG")

    def test_rows_and_ratio(self):
        rows = V.build_rows(self.data.divergence, 0.6975, 318.505)
        self.assertEqual(len(rows), 5)
        mach, root, q, v_div, v_flight, ratio, verdict_text, method, real, imag = rows[0]
        self.assertAlmostEqual(mach, 0.1)
        self.assertEqual(root, 1)
        self.assertAlmostEqual(v_div, math.sqrt(2 * q / 0.6975), places=6)
        self.assertAlmostEqual(v_flight, 0.1 * 318.505, places=9)
        q_f = 0.5 * 0.6975 * v_flight ** 2
        self.assertAlmostEqual(ratio, q / q_f, places=6)
        self.assertEqual(verdict_text, V.verdict(ratio)[0])

    def test_critical_between_cases(self):
        crossing = V.critical_mach(self.data.divergence, 0.6975, 318.505)
        self.assertIsNotNone(crossing)
        self.assertGreater(crossing, 0.5)
        self.assertLess(crossing, 0.9)
        self.assertAlmostEqual(V.critical_speed(self.data.divergence, 0.6975, 318.505),
                               crossing * 318.505, places=6)

    def test_summary_mentions_critical_and_margin(self):
        text = V.summary_text(self.data.divergence, 0.6975, 318.505)
        self.assertIn("临界", text)
        self.assertIn("q_div/q_f", text)


class UtilityTests(unittest.TestCase):
    def test_velocity_conversions(self):
        self.assertAlmostEqual(V.divergence_velocity(20000.0, 1.0), 200.0, places=9)
        self.assertAlmostEqual(V.flight_velocity(0.5, 300.0), 150.0, places=9)
        self.assertIsNone(V.divergence_velocity(None, 1.0))
        self.assertIsNone(V.divergence_velocity(0.0, 1.0))

    def test_verdict_bands(self):
        self.assertEqual(V.verdict(0.5)[1], "unsafe")
        self.assertEqual(V.verdict(1.0)[1], "near")
        self.assertEqual(V.verdict(1.5)[1], "safe")
        self.assertEqual(V.verdict(None), ("", None))

    def test_aero_rhoref_and_default_density(self):
        lines = [" 1-        AERO            25.     1.      .0889   0       0",
                 " 2-        AEROS   0       0       1.      32.     32.     0"]
        ref = P.parse_aero_ref(lines)
        self.assertEqual(ref["acsid"], 25)
        self.assertAlmostEqual(ref["refc"], 1.0)
        self.assertAlmostEqual(ref["rhoref"], 0.0889)

        class WithAero:
            aero_ref = {"rhoref": 0.0889}

        class NoAero:
            aero_ref = {}

        self.assertAlmostEqual(V.default_rho(WithAero()), 0.0889)
        self.assertAlmostEqual(V.default_rho(NoAero()), 1.0)
        # Patil half-wing: q=71.18673 Pa at rho=0.0889 -> about 40 m/s.
        self.assertAlmostEqual(V.divergence_velocity(71.18673, 0.0889), 40.02, places=1)


class ExistingFilesTests(unittest.TestCase):
    def test_other_samples_have_no_divergence(self):
        for name in ("sol103.f06", "sol145_flutter.f06"):
            path = Path(__file__).with_name("samples") / name
            data = P.parse_f06(str(path))
            self.assertFalse(data.divergence_requested, name)
            self.assertEqual(data.divergence, [], name)

    @unittest.skipUnless(REAL.exists(), "reference divergence F06 not installed")
    def test_reference_run(self):
        data = P.parse_f06(str(REAL))
        self.assertTrue(data.divergence_requested)
        self.assertEqual(len(data.divergence), 6)
        self.assertEqual([case.mach for case in data.divergence],
                         [0.1, 0.5, 0.6, 0.7, 0.8, 0.9])
        self.assertAlmostEqual(data.divergence[0].q_div, 24026.84, places=2)
        crossing = V.critical_mach(data.divergence, 0.6975, 318.505)
        self.assertIsNotNone(crossing)
        self.assertGreater(crossing, 0.6)
        self.assertLess(crossing, 0.85)


if __name__ == "__main__":
    unittest.main(verbosity=2)
