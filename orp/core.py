"""SPDX-License-Identifier: MPL-2.0

Based on Opening Range Probe v7.38.1, Copyright (c) 2026 VincentWangCD.
https://github.com/VincentWangCD1/spx-opening-range-probe
Research subset for completed one- and five-minute cash bars. No execution model.
"""
from collections import deque
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Bar:
    open: float
    high: float
    low: float
    close: float
    vix: float | None
    volume: float = 0


class Wilder20:
    """Supply value to today's engine BEFORE updating with today's range."""
    def __init__(self):
        self.value = self.previous = None
        self.seed = []

    def finish(self, high, low, close):
        previous = self.previous if self.previous is not None else close
        tr = max(high, previous) - min(low, previous)
        if self.value is None:
            self.seed.append(tr)
            if len(self.seed) == 20:
                self.value = sum(self.seed) / 20
        else:
            self.value += (tr - self.value) / 20
        self.previous = close


@dataclass
class Retest:
    stage: str = 'waiting'

    def advance(self, count, distance, wick, aligned):
        """Distances are signed multiples of OR width, positive outside."""
        if self.stage == 'used':
            return False
        if distance < -0.1 - 1e-10:
            self.stage = 'waiting'
        elif self.stage == 'waiting' and count >= 2:
            self.stage = 'accepted'
        elif self.stage == 'accepted' and distance >= 0.1 - 1e-10:
            self.stage = 'departed'
        elif (self.stage == 'departed' and aligned and wick <= 0.1 + 1e-10
              and 0 < distance <= 0.2 + 1e-10):
            self.stage = 'used'
            return True
        return False


class Oscillator:
    """Cash-only MACD carries across sessions. Candidates reset daily."""
    def __init__(self):
        self.fast = self.slow = None
        self.signal = self.hist = 0.0

    def push(self, price):
        if self.fast is None:
            self.fast = self.slow = price
        self.fast += (price-self.fast)*2/13
        self.slow += (price-self.slow)*2/27
        line = self.fast-self.slow
        self.signal += 0.2*(line-self.signal)
        self.hist = 2*(line-self.signal)
        return self.hist


class Reversals:
    def __init__(self, oscillator, minutes=1):
        self.oscillator = oscillator
        self.history = deque(maxlen=30 // minutes)
        self.probe_delay = 10 // minutes
        self.div_delay = 5 // minutes
        self.candidate = {}
        self.last_probe = {}
        self.last_div = {}

    def push(self, i, b):
        hist = self.oscillator.push(b.close)
        probe = div = 0
        if len(self.history) == self.history.maxlen:
            prior, prev_hist = self.history[-1]
            for s in (1, -1):  # +1 bottom, -1 top
                # Reverse iteration selects the most recent equal extreme.
                extreme, past_hist = max(reversed(self.history),
                                         key=lambda p: -p[0].low if s == 1 else p[0].high)
                new = b.low < extreme.low if s == 1 else b.high > extreme.high
                if new:
                    self.candidate[s] = i
                    if s*(hist-past_hist) > 0 and i-self.last_div.get(s, -5) >= self.div_delay:
                        self.last_div[s] = i
                        div = s
                age = i-self.candidate.get(s, -10)
                move = b.close-b.low if s == 1 else b.high-b.close
                reject = (new and b.high > b.low and move/(b.high-b.low) >= 0.6
                          and s*(hist-prev_hist) > 0)
                micro = 0 < age <= 2 and (b.close > prior.high if s == 1 else b.close < prior.low)
                if (reject or micro) and i-self.last_probe.get(s, -10) >= self.probe_delay:
                    probe = s
                    self.last_probe[s] = i
                    self.candidate.pop(s, None)
        self.history.append((b, hist))
        return probe, div


def score(value, high, low):
    return 1 if value >= high else -1 if value <= low else 0


def signals(bars, atr, oscillator=None, *, minutes=1):
    """Sequential 09:30 ET bars, continuous by contract. No access to future bars."""
    if minutes not in (1, 5):
        raise ValueError('Only 1m and 5m bars are supported')
    rev = Reversals(oscillator or Oscillator(), minutes)
    opening_bars = 30 // minutes
    high = or_high = float('-inf')
    low = or_low = float('inf')
    weight = weighted = above = 0
    counts = {1: 0, -1: 0}
    retest = {1: Retest(), -1: Retest()}
    watches, expansions, baseline, fades = set(), set(), set(), set()
    frozen = used = regime = continuation = None
    fh_vix = False
    for i, b in enumerate(bars):
        if i == 0:
            start, vix0 = b.open, b.vix
        if i < opening_bars:
            or_high = max(or_high, b.high)
            or_low = min(or_low, b.low)
        width = or_high-or_low
        high, low = max(high, b.high), min(low, b.low)
        w = b.volume if b.volume > 0 and isfinite(b.volume) else 1
        weight += w
        weighted += w * ((b.high+b.low+b.close)/3)
        mean = weighted/weight
        above += b.close > mean
        prev = counts
        counts = {1: prev[1]+1 if i >= opening_bars and b.close > or_high else 0,
                  -1: prev[-1]+1 if i >= opening_bars and b.close < or_low else 0}
        clv = (b.close-low)/(high-low) if high > low else .5
        vix = b.vix/vix0 - 1 if vix0 and b.vix and vix0 > 0 and b.vix > 0 else None
        live = (score(b.close/start-1, .0015, -.0015) + score(clv, .75, .25)
                + score(above/(i+1), .65, .35) + int(counts[1] >= 3) - int(counts[-1] >= 3)
                - (score(vix, .005, -.005) if vix is not None else 0))
        if i == 60 // minutes - 1:
            frozen, fh_vix = live, vix is not None
            if atr and atr > 0:
                used = (high-low)/atr
                continuation = 3 if used >= .8 else 2 if used >= .6 else 1
            if b.vix is not None and b.vix > 0:
                pct = (high-low)/start
                regime = 1 if b.vix <= 15 and pct <= .005 else 3 if b.vix >= 20 and pct >= .006 else 2
        ready = fh_vix and used is not None and vix is not None
        window = 60 <= i*minutes < 360
        follow = expansion = raw = naive = fade = 0
        probe, div = rev.push(i, b)
        if i >= opening_bars and width > 0:
            for s, edge, wick in ((1, or_high, b.low), (-1, or_low, b.high)):
                aligned = s*(b.close-mean) >= 0
                dist = s*(b.close-edge)/width
                if retest[s].advance(counts[s], dist, s*(wick-edge)/width, aligned):
                    raw = s  # consumed even before 10:30
                    if window and ready and used < .8 and s*frozen >= 3 and s*live >= 3:
                        follow = s
                if not window:
                    continue
                if counts[s] >= 3 and s not in baseline:
                    baseline.add(s)
                    naive = s
                if (ready and abs(frozen) < 3 and used < .6 and counts[s] >= 1
                        and aligned and s*live >= 3):
                    if counts[s] >= 3 and s not in expansions:
                        expansions.add(s)
                        expansion = 2*s
                    elif s not in watches:
                        expansion = s
                    watches.add(s)
                # AkiyamaQuant hypothesis, separate from the upstream signals.
                if (ready and abs(frozen) < 3 and abs(live) < 3 and prev[s] >= 1
                        and or_low < b.close < or_high and s*(b.close-mean) > 0 and s not in fades):
                    fade = -s
                    fades.add(s)
        yield dict(J_LiveDirection=live, J_Direction1030=frozen, J_FH_ATR_Used=used,
                   J_RangeCode=regime, J_ContinuationCode=continuation,
                   J_VIX_ChangePct=100*vix if vix is not None else None,
                   J_ExpansionSignal=expansion, J_FollowSignal=follow,
                   RawRetest=raw, Probe=probe, Divergence=div, RangeFade=fade,
                   Baseline=naive, Mean=mean, R=width if i >= opening_bars-1 else None)
