import unittest

import pandas as pd

from orp.entry import ATR14, confirmed, parameters, strike, problem


class PullTests(unittest.TestCase):
    def test_strike_and_acceleration(self):
        self.assertEqual(strike(6002.5), 6000)
        self.assertEqual(strike(6002.51), 6005)
        self.assertEqual(confirmed([5999,6001,6001.5,6002.7,6002],2,1,4),2+2)
        self.assertEqual(confirmed([6000,5999,5999.4,5998.3,5996],2,-1,4),2+2)
        self.assertEqual(confirmed([1,2,3,4,5,10],2,1,4),0)
        self.assertEqual(confirmed([3,2,3,5,8],2,1,4),3)

    def test_wilder(self):
        atr=ATR14()
        for _ in range(13):
            self.assertIsNone(atr.push(2,1,1))
        self.assertEqual(atr.push(2,1,1),1)
        self.assertAlmostEqual(atr.push(4,3,4),1+2/14)

    def test_frozen_score(self):
        weights,cutoff=parameters(0)
        self.assertEqual(len(weights),15)
        self.assertAlmostEqual(cutoff,.4474586995,places=8)
        self.assertNotEqual(parameters(20250),parameters(0))

    def test_bad_minute_grid(self):
        times=pd.date_range('2025-01-02 09:30',periods=20,freq='min')
        bars=pd.DataFrame(dict(open=1.,high=2.,low=1.,close=2.),index=times)
        self.assertEqual(problem(bars,times),'stale')
        self.assertEqual(problem(bars.iloc[1:],times),'missing')
        bars.loc[times[1],'high']=.8
        self.assertEqual(problem(bars,times),'invalid')
