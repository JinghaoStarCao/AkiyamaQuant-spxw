"""Frozen SPXW Pull selection. Inputs are regular-session, ET minute-open bars."""
import argparse
from collections import Counter
from datetime import date
from math import exp, log
from pathlib import Path
from functools import lru_cache
import re

import numpy as np
import pandas as pd

from .core import Bar, Oscillator, Wilder20, signals

PINE = Path(__file__).resolve().parents[1] / 'tradingview' / 'AkiyamaQuant-SPXW.pine'
EARLY = {'2023-07-03','2023-11-24','2024-07-03','2024-11-29','2024-12-24',
         '2025-07-03','2025-11-28','2025-12-24','2026-11-27','2026-12-24'}
FIELDS = ['open', 'high', 'low', 'close']
COLUMNS = ['date','minute','accel','side','strike','score']


@lru_cache
def parameters(key):
    """Read the same fixed parameters as the visual indicator. Key 0 is the forward fit."""
    m = re.search(r'^\s*'+str(key)+r' => \[([^\]]+)\]', PINE.read_text(encoding='utf8'), re.M)
    if not m:
        raise ValueError('Missing score parameters')
    row = tuple(map(float, m[1].split(',')))
    return row[:15], row[15]


class ATR14:
    def __init__(self):
        self.previous = self.value = None
        self.ranges = []

    def push(self, h, l, c):
        prior = c if self.previous is None else self.previous
        tr = max(h, prior) - min(l, prior)
        self.previous = c
        if self.value is None:
            self.ranges.append(tr)
            if len(self.ranges) == 14:
                self.value = sum(self.ranges)/14
        else:
            self.value += (tr-self.value)/14
        return self.value


def confirmed(prices, t, side, atr):
    """Return the first qualifying minute number, or zero on expiration."""
    if side not in (-1, 1) or atr <= 0 or t < 2 or len(prices) < t+3:
        raise ValueError('Bad confirmation window')
    last = side * (prices[t-1] - prices[t-2])
    for i in range(t, t+3):
        move = side * (prices[i] - prices[i-1])
        if move > 0 and move > last+1e-10 and move >= atr*.25-1e-10:
            return i+1
        last = move
    return 0


def strike(price):
    return 5 * (int(price//5) + int(price%5 > 2.5))


def probability(history, side, aligned, vix, used, width, short_day, weights):
    """Full model for the Pull arm. Both Break and Fade indicators are zero."""
    t = len(history)
    returns = np.diff(np.log(history[-61:]))
    fast, prior, hour = (float(np.linalg.norm(returns[-m:]))*10000 for m in (5,30,60))
    if prior <= 0 or width <= 0:
        return 0.
    clock = (t-210)/150
    fields = (1., clock, clock*clock, log(prior), log(max(.01,fast)), log(hour),
              log(vix), used, log(width/history[-1]), side*sum(returns[-30:])*10000/prior,
              aligned, int(side == 1), 0, 0, int(short_day))
    z = sum(a*b for a,b in zip(weights, fields, strict=True))
    return 1/(1+exp(-z))


def five_minutes(bars):
    result = []
    for stop in range(5, len(bars)+1, 5):
        g = bars[stop-5:stop]
        result.append(Bar(g[0].open, max(b.high for b in g), min(b.low for b in g),
                          g[-1].close, g[-1].vix))
    return result


def setups(day, bars, atr_values, previous_day_atr, oscillator):
    weights, cutoff = parameters(0 if day > '2025-12-09' else int(day[:4])*10)
    one = list(signals(bars, previous_day_atr, oscillator))
    five = list(signals(five_minutes(bars), previous_day_atr, minutes=5))
    prices = np.array([bar.close for bar in bars])
    free = 0
    for t in range(61, len(bars)-29):
        if t < free:
            continue
        r, f = one[t-1], five[t//5-1]
        trend = f['J_LiveDirection']
        expansion = r['J_ExpansionSignal']
        other = (abs(expansion) == 2 and expansion*trend >= 6) or (t%5 == 0 and f['RangeFade'])
        side = r['Probe']
        if not other and side*trend < 3:
            continue
        # Break and Fade share the candidate lock, even when rejected by the score.
        free = t+30
        if other:
            continue
        score = probability(prices[:t], side, side*trend, bars[t-1].vix,
                            r['J_FH_ATR_Used'], r['R'], len(bars)<390, weights)
        if score >= cutoff:
            yield dict(date=day, minute=t, side=side, strike=strike(prices[t-1]), score=score,
                       accel=confirmed(prices, t, side, atr_values[t-1]))


def read_bars(path):
    frame = pd.read_csv(path, usecols=['time']+FIELDS, dtype={k:float for k in FIELDS})
    frame.index = pd.to_datetime(frame.pop('time'), format='%Y-%m-%d %H:%M:%S')
    if frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
        raise ValueError(f'Unordered or duplicate timestamps in {path}')
    return {str(d): group[FIELDS] for d, group in frame.groupby(frame.index.date)}


def problem(frame, expected):
    if frame is None or not expected.equals(frame.index):
        return 'missing'
    values = frame[FIELDS].to_numpy()
    o,h,l,c = values.T
    if (not np.isfinite(values).all() or (l <= 0).any() or (h < np.maximum(o,c)).any()
            or (l > np.minimum(o,c)).any()):
        return 'invalid'
    changes = np.flatnonzero((np.diff(values, axis=0)!=0).any(axis=1))+1
    return 'stale' if np.diff(np.r_[0,changes,len(frame)]).max() >= 15 else ''


def scan(spx, vix, dates, start):
    """Apply the data-quality filter, carrying price indicators across VIX gaps."""
    if not dates or dates != sorted(set(dates)) or any(date.fromisoformat(d).weekday() >= 5 for d in dates):
        raise ValueError('Supply unique sorted exchange session dates, including warm-up')
    atr, daily, osc = ATR14(), Wilder20(), Oscillator()
    results, logbook = [], []
    for day in dates:
        n = 210 if day in EARLY else 390
        grid = pd.date_range(day+' 09:30',periods=n,freq='min')
        price, vol = spx.get(day), vix.get(day)
        issue = problem(price, grid)
        status = ''
        if issue:
            status = 'spx_'+issue
            atr, daily, osc = ATR14(), Wilder20(), Oscillator()
        else:
            prev = daily.value
            daily.finish(price.high.max(), price.low.min(), price.close.iat[-1])
            atr_values = [atr.push(*r) for r in price[['high','low','close']].itertuples(index=False,name=None)]
            v_issue = problem(vol, grid)
            if day < start or not prev or v_issue:
                status = 'warmup' if day < start or not prev else 'vix_'+v_issue
                for close in price.close:
                    osc.push(close)
            else:
                bars = [Bar(*p,v) for p,v in zip(price[FIELDS].itertuples(index=False,name=None),vol.close,strict=True)]
                results.extend(setups(day,bars,atr_values,prev,osc))
                status = 'included'
        if day >= start:
            logbook.append(dict(date=day,status=status))
    return pd.DataFrame(results, columns=COLUMNS), pd.DataFrame(logbook, columns=['date','status'])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('spx','vix','sessions','out'):
        p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--start',required=True)
    a = p.parse_args()
    date.fromisoformat(a.start)
    dates = pd.read_csv(a.sessions).date.tolist()
    table, days = scan(read_bars(a.spx),read_bars(a.vix),dates,a.start)
    a.out.mkdir(exist_ok=True,parents=True)
    days.to_csv(a.out/'coverage.csv',index=False)
    if not days.status.eq('included').any():
        raise ValueError('No eligible sessions. See coverage.csv')
    table.to_csv(a.out/'signals.csv',index=False)
    print(dict(Counter(days.status)), 'Pulls',len(table),'confirmed',int(table.accel.gt(0).sum()))


if __name__ == '__main__':
    main()
