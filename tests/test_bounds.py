"""Offline tests using generated paths and a small state-machine fixture."""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from orp import bounds, entry
from orp.core import Bar, Oscillator


DAY = "2030-01-02"


class BoundsTest(unittest.TestCase):
    def setUp(self):
        index = pd.date_range(DAY + " 09:30", periods=390, freq="min")
        self.prices = 3000 + np.cumsum(np.random.default_rng(0).normal(.14, 2, len(index)))
        p = self.prices
        self.spx = pd.DataFrame(dict(open=p, high=p+1, low=p-1, close=p), index=index)
        v = 20 + .01 * np.sin(np.arange(78))
        self.v5 = pd.DataFrame(dict(open=v, high=v+.2, low=v-.2, close=v), index=index[::5])
        self.atr = np.full(390, 2.)
        self.session = bounds.data_for_day(DAY, self.spx, 75., self.atr, Oscillator())

    def test_alignment_and_close(self):
        low, high = bounds.v5_intervals(self.spx, self.v5)
        np.testing.assert_allclose(low[4::5], self.v5.close)
        np.testing.assert_allclose(high[4::5], self.v5.close)
        self.assertEqual((low[0], high[0]), (0., np.inf))
        self.assertEqual(low[5], self.v5.low.iloc[1])
        self.assertEqual(high[3], self.v5.high.iloc[0])
        for frame in (self.v5.iloc[1:], self.v5.iloc[::-1], self.spx):
            with self.assertRaises(ValueError):
                bounds.v5_intervals(self.spx, frame)
        with self.assertRaises(ValueError):
            bounds.v5_intervals(self.spx, self.v5, slack=-1.)

    def test_contains_exact_replay(self):
        lo, hi = bounds.v5_intervals(self.spx, self.v5)
        allowed = bounds.walk(self.session, (lo, hi))
        self.assertTrue(allowed <= bounds.walk(self.session,
                                                bounds.v5_intervals(self.spx, self.v5, .3)))
        for fraction in (0., .5, 1.):
            v = np.r_[20., lo[1:] + fraction * (hi[1:] - lo[1:])]
            bars = [Bar(p, p+1, p-1, p, q) for p, q in zip(self.prices, v)]
            truth = tuple(r["minute"] for r in
                          entry.setups(DAY, bars, self.atr, 75., Oscillator()) if r["accel"])
            self.assertTrue(truth)
            self.assertEqual(bounds.walk(self.session, bounds.known_inputs(v)), {truth})
            self.assertIn(truth, allowed)

    def test_busy_expansion_consumes_side(self):
        # A failed Pull starts a lock. An upper expansion inside that lock
        # consumes the side. At the unlock minute the next Pull survives.
        steps = (bounds.Step(61, 1, 62, 0, 0, 3, 3),
                 bounds.Step(62, 0, 0, 1, 0, 3, 3),
                 bounds.Step(90, 1, 91, 0, 0, 3, 3),
                 bounds.Step(91, 1, 92, 1, 0, 3, 3))
        session = bounds.Session(DAY, self.prices, .3, 15., 0, 0, steps)
        v = np.full(390, 20.)
        v[60] = 10.
        with patch.object(entry, "probability", lambda p, s, a, value, *rest: float(value > 15)):
            self.assertEqual(bounds.walk(session, bounds.known_inputs(v)), {(91,)})
            v[60] = np.nan
            self.assertEqual(bounds.walk(session, bounds.known_inputs(v)), {(91,), (61, 91)})

    def test_invalid_intervals(self):
        for v in ([0.], [np.inf], [-1.]):
            with self.assertRaises(ValueError):
                bounds.known_inputs(v)
        for pair in (([1.], [2.]), (self.prices + 1, self.prices)):
            with self.assertRaises(ValueError):
                bounds.walk(self.session, pair)
