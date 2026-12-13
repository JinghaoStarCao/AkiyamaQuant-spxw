"""SPDX-License-Identifier: MPL-2.0"""
import math
import statistics
import unittest

from orp.summary import summarize


class AggregateTest(unittest.TestCase):
    def test_low_can_precede_high(self):
        # Two daily changes of -5 and +15 yield a drawdown of 5.
        row = dict(year=2000, sessions=2, active_days=2, trades=2,
                   net_usd=10, sum_squared_daily_usd=250, peak_usd=10,
                   trough_usd=-5, within_year_dd_usd=5)
        x = summarize([row])
        self.assertEqual(x["max_eod_drawdown_usd"], 5)
        self.assertEqual((x["trades"], x["net_usd"]), (2, 10))

    def test_prior_peak_and_pooled_sharpe(self):
        daily = [10, -3, -4, 0, 12]
        first = dict(year=2000, sessions=2, active_days=2, trades=2,
                     net_usd=7, sum_squared_daily_usd=109, peak_usd=10,
                     trough_usd=0, within_year_dd_usd=3)
        second = dict(year=2001, sessions=3, active_days=2, trades=2,
                      net_usd=8, sum_squared_daily_usd=160, peak_usd=8,
                      trough_usd=-4, within_year_dd_usd=4)
        x = summarize([first, second])
        self.assertEqual((x["sessions"], x["active_days"], x["net_usd"]), (5, 4, 15))
        self.assertEqual(x["max_eod_drawdown_usd"], 7)
        expected = math.sqrt(252) * statistics.mean(daily) / statistics.stdev(daily)
        self.assertAlmostEqual(x["annualized_pnl_sharpe"], expected)
        with self.assertRaises(ValueError):
            summarize([second, first])
