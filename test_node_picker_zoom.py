# -*- coding: utf-8 -*-
"""Unit tests for the 3D picker's wheel zoom limits and pan basis."""
import unittest

import f06_node_picker as NP
from f06_node_picker import (MIN_SPAN_RATIO, ZOOM_STEP, zoom_limits)


class _Ax:
    def __init__(self, azim, elev):
        self.azim = azim
        self.elev = elev


class BasisTests(unittest.TestCase):
    def test_straight_view(self):
        right, up = NP.NodePicker._basis(_Ax(0.0, 0.0))
        self.assertAlmostEqual(right[1], 1.0)
        self.assertAlmostEqual(right[0], 0.0)
        self.assertAlmostEqual(up[2], 1.0)

    def test_diagonal_view_is_unit_length(self):
        right, up = NP.NodePicker._basis(_Ax(-58.0, 22.0))
        self.assertAlmostEqual(sum(v * v for v in right), 1.0)
        self.assertAlmostEqual(sum(v * v for v in up), 1.0)
        # right and up stay perpendicular on screen
        self.assertAlmostEqual(sum(a * b for a, b in zip(right, up)), 0.0)


class ZoomLimitsTests(unittest.TestCase):
    def test_zoom_in_keeps_centre(self):
        limits = [(-1.0, 1.0), (0.0, 4.0), (2.0, 8.0)]
        out = zoom_limits(limits, 0.5)
        self.assertAlmostEqual(out[0][0], -0.5)
        self.assertAlmostEqual(out[0][1], 0.5)
        self.assertAlmostEqual(out[1][0], 1.0)
        self.assertAlmostEqual(out[1][1], 3.0)
        self.assertAlmostEqual(out[2][0], 3.5)
        self.assertAlmostEqual(out[2][1], 6.5)

    def test_wheel_step_ratio(self):
        limits = [(0.0, 10.0)]
        one = zoom_limits(limits, ZOOM_STEP ** -1)
        self.assertAlmostEqual(one[0][1] - one[0][0], 10.0 / ZOOM_STEP)
        back = zoom_limits(one, ZOOM_STEP)
        self.assertAlmostEqual(back[0][0], 0.0)
        self.assertAlmostEqual(back[0][1], 10.0)

    def test_min_and_max_span_clamp(self):
        limits = [(0.0, 10.0)]
        tiny = zoom_limits(limits, 1e-9, min_span=10.0 * MIN_SPAN_RATIO)
        self.assertAlmostEqual(tiny[0][1] - tiny[0][0], 10.0 * MIN_SPAN_RATIO)
        huge = zoom_limits(limits, 1e6, max_span=10.0 * 200.0)
        self.assertAlmostEqual(huge[0][1] - huge[0][0], 2000.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
