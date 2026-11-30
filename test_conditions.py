# -*- coding: utf-8 -*-
"""Regression test: subcase conditions must come from that subcase's own page.

SOL144 repeats the PREVIOUS case's ``MACH = ... Q = ...`` line just above the
next ``SUBCASE`` heading, so a symmetric look-around window attaches the old
condition to the new case at every Mach change.
"""
import unittest

import f06_parser as P


class StubData:
    pass


def build(lines, markers):
    data = StubData()
    data.lines = lines
    data.subcase_markers = markers
    data.trim = None
    data.wind_by_subcase = {}
    return data


class ConditionTests(unittest.TestCase):
    def test_mach_change_reads_forward(self):
        lines = [
            " 0     SUBCASE 1",
            "                 MACH = 1.0000E-02   Q = 5.0000E+00",
            " 0     SUBCASE 2",
            "                 MACH = 2.6000E-01   Q = 2.3916E+03",
            " 0     SUBCASE 3",
            "                 MACH = 2.6000E-01   Q = 2.3916E+03",
        ]
        markers = [(0, 1), (2, 2), (4, 3)]
        conditions = P.parse_conditions(build(lines, markers))
        self.assertAlmostEqual(conditions[1]["mach"], 0.01)
        self.assertAlmostEqual(conditions[2]["mach"], 0.26)
        self.assertAlmostEqual(conditions[3]["q"], 2391.6)

    def test_page_without_aero_table_falls_back(self):
        lines = [
            " 0     SUBCASE 1",
            "                 MACH = 1.0000E-02   Q = 5.0000E+00",
            " 0     SUBCASE 1",
            "        INTERMEDIATE MATRIX ... UX",
        ]
        conditions = P.parse_conditions(build(lines, [(0, 1), (2, 1)]))
        self.assertAlmostEqual(conditions[1]["mach"], 0.01)
        self.assertAlmostEqual(conditions[1]["q"], 5.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
