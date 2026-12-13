"""Retrospective bounds for confirmed Pull setups with incomplete VIX.

SPDX-License-Identifier: MPL-2.0
"""
from copy import deepcopy
from dataclasses import dataclass
from itertools import product
from typing import NamedTuple

import numpy as np
import pandas as pd

from . import entry
from .core import Bar, Oscillator, score, signals


class Step(NamedTuple):
    minute: int
    side: int
    accel: int
    expansion: int
    fade: int
    trend_one: int
    trend_five: int


@dataclass(frozen=True)
class Session:
    day: str
    close: np.ndarray
    first_hour_used: float
    width: float
    first_one: int
    first_five: int
    steps: tuple[Step, ...]


def _check_grid(spx):
    if not isinstance(spx.index, pd.DatetimeIndex) or spx.empty or spx.index.tz is not None:
        raise ValueError("Use a nonempty, timezone-naive New York minute-start index")
    day = str(spx.index[0].date())
    count = 210 if day in entry.EARLY else 390
    expected = pd.date_range(day + " 09:30", periods=count, freq="min")
    if not spx.index.equals(expected):
        raise ValueError("Expected a full regular session of SPX minutes")
    return day


def v5_intervals(spx, vix5m, slack=0.0):
    """Bound minute closes using a complete five-minute OHLC grid in ET."""
    _check_grid(spx)
    if not np.isfinite(slack) or slack < 0:
        raise ValueError("slack must be finite and nonnegative")
    grid = spx.index[::5]
    if (not isinstance(vix5m.index, pd.DatetimeIndex) or vix5m.index.tz is not None
            or not vix5m.index.is_unique or not vix5m.index.is_monotonic_increasing):
        raise ValueError("Expected ordered, unique, timezone-naive VIX bar starts")
    m = vix5m.loc[grid[0]:spx.index[-1]]
    issue = entry.problem(m, grid)
    if issue:
        raise ValueError(f"Bad five-minute VIX input: {issue}")
    lo = np.repeat(m.low.to_numpy(dtype=float), 5) - slack
    hi = np.repeat(m.high.to_numpy(dtype=float), 5) + slack
    lo[4::5] = m.close.to_numpy() - slack
    hi[4::5] = m.close.to_numpy() + slack
    if np.min(lo) <= 0:
        raise ValueError("slack reaches a nonpositive VIX level")
    # A pre-open reference may be outside the first bar. Allow all votes.
    lo[0], hi[0] = 0., np.inf
    return lo, hi


def known_inputs(values):
    """Map observed minute closes to points. NaN permits any positive value."""
    v = np.asarray(values, dtype=float)
    if v.ndim != 1 or np.any(v <= 0) or np.any(np.isinf(v)):
        raise ValueError("Supply positive minute closes or NaN")
    return np.where(np.isnan(v), 0., v), np.where(np.isnan(v), np.inf, v)


def data_for_day(day: str, spx, previous_day_atr, atr_values, oscillator: Oscillator):
    """Extract price features using the oscillator state immediately before the open."""
    if _check_grid(spx) != day or entry.problem(spx, spx.index):
        raise ValueError("Invalid SPX date or OHLC")
    atr = np.asarray(atr_values, dtype=float)
    if (atr.shape != (len(spx),) or not np.all(np.isfinite(atr)) or np.any(atr <= 0)
            or not previous_day_atr or not np.isfinite(previous_day_atr) or previous_day_atr <= 0):
        raise ValueError("Expected warmed-up positive daily and minute ATRs")
    bars = [Bar(*r, None) for r in spx[entry.FIELDS].itertuples(index=False, name=None)]
    five_bars = entry.five_minutes(bars)
    # Leave out VIX here. Its signed vote is restored in walk().
    one = list(signals(bars, previous_day_atr, deepcopy(oscillator)))
    five = list(signals(five_bars, previous_day_atr, minutes=5))
    prices = spx.close.to_numpy(dtype=float, copy=True)
    top, bottom = spx.high.iloc[:30].max(), spx.low.iloc[:30].min()
    if top <= bottom:
        raise ValueError("The opening range must have positive width")
    used = one[59]["J_FH_ATR_Used"]
    steps = []
    for t in range(61, len(prices) - 29):
        j = t // 5 - 1
        bar = one[t-1]
        expansion = fade = 0
        for sign, edge in ((1, top), (-1, bottom)):
            if (sign * (prices[t-1] - bar["Mean"]) >= 0
                    and np.all(sign * (prices[t-3:t] - edge) > 0)):
                expansion = sign
            if (t % 5 == 0 and bottom < five_bars[j].close < top
                    and sign * (five_bars[j-1].close - edge) > 0
                    and sign * (five_bars[j].close - five[j]["Mean"]) > 0):
                fade = sign
        side = bar["Probe"]
        accel = entry.confirmed(prices, t, side, atr[t-1]) if side else 0
        steps.append(Step(t, side, accel, expansion, fade,
                          bar["J_LiveDirection"], five[j]["J_LiveDirection"]))
    return Session(day, prices, used, top-bottom, one[59]["J_LiveDirection"],
                   five[11]["J_LiveDirection"], tuple(steps))


def _votes(lo, hi, i, anchor):
    # As VIX rises, the contribution to directional strength decreases.
    if lo[anchor] == 0 or np.isinf(hi[anchor]) or np.isinf(hi[i]):
        return range(-1, 2)
    low = -score(hi[i] / lo[anchor] - 1, .005, -.005)
    high = -score(lo[i] / hi[anchor] - 1, .005, -.005)
    return range(low, high + 1)


class _State(NamedTuple):
    expanded: int  # bit 1 for the upper edge, bit 2 for the lower
    faded: int
    vote: int
    free_at: int
    history: tuple[int, ...]


def walk(day: Session, intervals) -> set[tuple[int, ...]]:
    """Return a superset of confirmed setup-minute lists. See docs/bounds.md."""
    lo, hi = (np.asarray(v, dtype=float) for v in intervals)
    if (lo.shape != day.close.shape or hi.shape != day.close.shape
            or not np.all((lo >= 0) & (hi >= lo) & (hi > 0) & np.isfinite(lo))):
        raise ValueError("Provide ordered VIX bounds for each minute")
    key = 0 if day.day > "2025-12-09" else int(day.day[:4]) * 10
    weights, cutoff = entry.parameters(key)
    if weights[6] <= 0:
        raise ValueError("This proof requires a positive log-VIX coefficient")

    # Disabled arms start with both sides marked as consumed.
    states = {
        _State(0 if day.first_hour_used < .6 and abs(day.first_one + a) < 3 else 3,
               0 if abs(day.first_five + b) < 3 else 3, b, 0, ())
        for a, b in product(_votes(lo, hi, 59, 0), _votes(lo, hi, 59, 4))
    }
    for t, side, accel, expansion, fade, base_one, base_five in day.steps:
        if t % 5 == 0:
            states = {state._replace(vote=v) for state in states
                      for v in _votes(lo, hi, t-1, 4)}
        if not (side or expansion or fade):
            continue

        def probability(vix, aligned):
            return entry.probability(day.close[:t], side, aligned, vix,
                                     day.first_hour_used, day.width,
                                     len(day.close) < 390, weights)

        scores = {}
        following = set()
        for used, faded, vote, free, history in states:
            trend = base_five + vote
            fade_bit = 1 if fade > 0 else 2
            fades = bool(fade and abs(trend) < 3 and not (faded & fade_bit))
            if fades:
                faded |= fade_bit
            bit = 1 if expansion > 0 else 2
            triggers = (False,)
            if expansion and not (used & bit):
                triggers = {expansion * (base_one + v) >= 3 for v in _votes(lo, hi, t-1, 0)}
            for trigger in triggers:
                # The underlying indicator consumes a side even during a lock.
                expanded = used | bit if trigger else used
                other = fades or (trigger and expansion * trend >= 3)
                if free > t or (not other and side * trend < 3):
                    following.add(_State(expanded, faded, vote, free if free > t else 0, history))
                    continue
                state = _State(expanded, faded, vote, t + 30, history)
                if other or not accel:
                    following.add(state)
                    continue
                if trend not in scores:
                    lower = probability(lo[t-1], side * trend) if lo[t-1] else 0.
                    upper = probability(hi[t-1], side * trend) if np.isfinite(hi[t-1]) else 1.
                    scores[trend] = lower, upper
                lower, upper = scores[trend]
                # Retain both outcomes within rounding error of the cutoff.
                if lower < cutoff + 1e-12:
                    following.add(state)
                if upper >= cutoff - 1e-12:
                    following.add(state._replace(history=history + (t,)))
        states = following
    return {state.history for state in states}
