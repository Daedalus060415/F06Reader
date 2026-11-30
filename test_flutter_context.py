# -*- coding: utf-8 -*-
"""Regression tests for flutter mode table context (Mach / velocity / POINT).

The expanded flutter run printed every branch at every velocity, so the table
count did not match "branches x velocities" and the old code dropped the whole
mapping; the browser then had empty Mach and velocity lists.
"""
import unittest

import f06_parser as P


def row(point, mach, velocity, real, imag, damping=-0.01):
    return P.FlutterRow(point=point, mach=mach, rho=0.569, k=0.3, inv_k=3.0,
                        velocity=velocity, damping=damping, frequency=2.4,
                        real=real, imag=imag, line=0)


def entry(index, real, imag, velocity=None):
    return P.FlutterModeIndex(index=index, number=index, start=0, end=0,
                              real=real, imag=imag,
                              frequency=abs(imag) / 6.283185307179586,
                              velocity=velocity)


class StubData:
    def __init__(self, entries, points):
        self.flutter_modes = entries
        self.flutter_points = points
        self.lines = []


def point(number, mach, rows):
    return P.FlutterPoint(point=number, mach=mach, rho=0.569,
                          method="PKNL", rows=rows)


class ContextTests(unittest.TestCase):
    def test_matches_by_eigenvalue(self):
        points = [
            point(1, 0.1, [row(1, 0.1, 31.85, -0.9691285, 15.19267),
                           row(1, 0.1, 38.22, -1.20479, 15.2180)]),
            point(2, 0.1, [row(2, 0.1, 31.85, 0.5, 20.0),
                           row(2, 0.1, 38.22, 0.6, 20.1)]),
        ]
        entries = [
            entry(1, -0.9691285, 15.19267),
            entry(2, 0.5, 20.0),
        ]
        data = StubData(entries, points)
        self.assertEqual(P.annotate_flutter_mode_context(data), 2)
        self.assertEqual((entries[0].mach, entries[0].velocity, entries[0].point),
                         (0.1, 31.85, 1))
        self.assertEqual((entries[1].mach, entries[1].velocity, entries[1].point),
                         (0.1, 31.85, 2))

    def test_unmatched_table_takes_velocity_of_block(self):
        points = [point(1, 0.1, [row(1, 0.1, 100.0, 1.0, 50.0),
                                 row(1, 0.1, 110.0, 1.1, 55.0)])]
        entries = [
            entry(1, 1.0, 50.0),
            entry(2, 9.9, 99.0),      # a branch with no summary row
            entry(3, 1.1, 55.0),
        ]
        data = StubData(entries, points)
        self.assertEqual(P.annotate_flutter_mode_context(data), 2)
        self.assertEqual(entries[1].velocity, 100.0)
        self.assertEqual(entries[1].mach, 0.1)

    def test_no_match_leaves_everything_blank(self):
        points = [point(1, 0.1, [row(1, 0.1, 31.85, 1.0, 10.0)])]
        entries = [entry(1, -500.0, 700.0)]
        data = StubData(entries, points)
        self.assertEqual(P.annotate_flutter_mode_context(data), 0)
        self.assertIsNone(entries[0].velocity)
        self.assertIsNone(entries[0].mach)

    def test_one_listing_per_branch_and_velocity(self):
        points = [point(1, 0.1, [row(1, 0.1, 31.85, 1.0, 10.0),
                                 row(1, 0.1, 38.22, 1.0, 10.0)])]
        entries = [entry(1, 1.0, 10.0), entry(2, 1.0, 10.0)]
        data = StubData(entries, points)
        P.annotate_flutter_mode_context(data)
        # The second listing must not steal the same (velocity, POINT) row.
        self.assertEqual(entries[0].point, 1)
        self.assertIsNone(entries[1].point)
        self.assertEqual(entries[1].velocity, 31.85)


if __name__ == "__main__":
    unittest.main(verbosity=2)
