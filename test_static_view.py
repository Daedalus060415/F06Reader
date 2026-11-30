# -*- coding: utf-8 -*-
"""Unit tests for the static view's condition text and sweep rows."""
import unittest

import f06_static_view as V


class StubData:
    def __init__(self):
        self.path = "x.f06"
        self.lines = ["MACH = 2.6000E-01  Q = 2.3916E+03"] * 10
        self.subcase_markers = [(0, 1), (5, 2)]
        self.subcases = [1, 2]
        self.trim = None
        self.displacement = None
        self.conditions = {
            1: {"mach": 0.01, "q": 5.0, "alpha": 2.0},
            2: {"mach": 0.26, "q": 2391.6, "alpha": 1.6},
        }


class ConditionsTests(unittest.TestCase):
    def test_full_line(self):
        line = V.condition_line({2: {"mach": 0.26, "v": 42.5, "q": 2391.6,
                                     "alpha": 1.6}}, 2)
        self.assertIn("M=0.26", line)
        self.assertIn("V=42.5 m/s", line)
        self.assertIn("q=2391.6 Pa", line)
        self.assertIn("α=1.6°", line)

    def test_partial_and_missing(self):
        self.assertEqual(V.condition_line({1: {"mach": 0.26}}, 1), "M=0.26")
        self.assertEqual(V.condition_line({}, 3), "")
        self.assertEqual(V.condition_line(None, 3), "")

    def test_sweep_rows_carry_conditions_and_cache(self):
        data = StubData()
        rows = V.sweep_rows(data)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][:3], (2, None, 1.6))
        self.assertEqual(rows[1][4], 0.26)
        self.assertEqual(rows[1][5], 2391.6)
        self.assertIs(V.sweep_rows(data), rows)

    def test_condition_axis_choice(self):
        # Only conditions are present: no V anywhere.
        data = StubData()
        rows = V.sweep_rows(data)
        self.assertEqual([r[1] for r in rows], [None, None])


if __name__ == "__main__":
    unittest.main(verbosity=2)
