# Auditing a missing minute of VIX

Can a missing VIX close change the list of confirmed Pull setups for the day? The offline audit in `orp.bounds` answers that question for the frozen scanner in `orp.entry`.

**Use this only after the session.** The range of a five-minute bar can include prices observed after a one-minute decision. Feeding the range to a live signal or using it to select an entry price would introduce look-ahead bias.

## Reading the result

`walk` returns a set of tuples. Each tuple lists the one-based **setup minutes** whose scores pass the cutoff and whose subsequent SPX acceleration test succeeds. A setup at minute 61 uses the SPX bar starting at 10:30 New York time. Its confirmation comes later.

| Example return value | Interpretation |
| --- | --- |
| `{()}` | No admissible path yields a confirmed setup. |
| `{(81, 140)}` | Every admissible path gives the same two confirmed setups. |
| `{(), (81,)}` | The audit cannot decide whether the setup survives. |

One tuple certifies the list conditional on the input bounds, correct clocks and warmed indicator state. There may be several possible scores for a confirmed setup. A unique list does not establish a historical fill, an execution price or the missing minute path.

## Inputs

- Supply one complete SPX session on a timezone-naive New York minute-start index. The session starts at 09:30. The scanner expects 390 minutes or 210 on a listed early close in `entry.EARLY`. Check the exchange calendar before using other dates. Both OHLC frames use columns `open`, `high`, `low`, `close`.
- Supply the previous session's daily Wilder ATR, each current minute's ATR14 and the MACD oscillator immediately before the opening bar. Follow the warm-up procedure in `entry.scan`. The audit copies the oscillator, so the caller must update the original separately when moving to another day. Missing SPX bars and uncertain indicator state are outside this audit.
- Provide aligned VIX five-minute OHLC with bar-start timestamps on the same clock. Each five-minute close must represent the final minute close, and the high and low must enclose all constituent minute closes. Check vendor timestamp conventions, stale prices, rounding and overlapping one-minute data where available. The method assumes a positive VIX reference exists at the open even if its value is unknown.
- The alternative `known_inputs` accepts an ordered vector of positive minute closes with `NaN` for unknown positive values. A missing value permits the full range of votes and scores that depend on that input. It does not disable a signal arm. The caller must decide whether the scanner would have had a valid observation at all.

## Example

The caller supplies local DataFrames and the indicator state described above. No service connection is needed.

```python
from orp.bounds import data_for_day, v5_intervals, walk

day = str(spx.index[0].date())
session = data_for_day(day, spx, previous_day_atr, minute_atrs, opening_oscillator)
paths = walk(session, v5_intervals(spx, vix5m))
if len(paths) == 1:
    confirmed = next(iter(paths))
    print([(s.minute, s.side, s.accel) for s in session.steps if s.minute in confirmed])
else:
    print("Unresolved", sorted(paths))

# Widen all five-minute highs, lows and closes by 0.01 VIX points.
wider = walk(session, v5_intervals(spx, vix5m, slack=0.01))
assert paths <= wider
```

## Why the bound is conservative

1. The SPX path fixes the Probe side, first-hour range, price component of each direction vote, and acceleration outcome. The audit computes these once using the same indicator code as the scanner.
2. Each five-minute close pins the last minute of its bar. Other minute closes can range from the enclosing low to high. The first one-minute reference is unconstrained because the last published value around the open may precede the first regular-session bar. The five-minute reference uses the first completed five-minute close.
3. Changes in VIX contribute a signed vote. The minimum and maximum possible ratios bound that vote. The audit carries a five-minute vote until the next completed five-minute bar. For a fixed directional strength the frozen score increases with log VIX, so endpoint scores bound the decision.
4. Each state tracks the consumed expansion and fade sides, the five-minute vote, the next eligible setup minute and the history of confirmed setups. A competing trigger can consume a side during a lock. A qualifying setup starts a 30-minute lock even if it later fails the score or acceleration test.
5. Every admissible minute path starts in a retained state and takes a retained branch at each step. Identical states merge. Votes from different times can vary independently, so some remaining branches may be impossible for a single shared price path. Multiple tuples therefore show uncertainty only. Counting tuples cannot give probabilities.

Very wide intervals can grow the state set substantially. The proof covers the current direction, lock, priority and score rules. Changes to those rules require matching changes here and renewed comparisons to the minute scanner.

Run the generated-data tests with `python -m unittest discover -s tests -p test_bounds.py`.
