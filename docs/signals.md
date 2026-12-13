# From a Pull setup to a confirmed signal

[TradingView indicator](../tradingview/AkiyamaQuant-SPXW.pine) · [Python scanner](../orp/entry.py) · [Option replay](replay.md)

AkiyamaQuant uses a reversal in the one-minute SPX cash index to locate a pullback within a five-minute trend. The score screens for the size of a subsequent SPX move. A separate acceleration test checks its direction. The option simulator then evaluates whether a position could have opened.

## Reading the chart

1. Load standard one-minute SPX cash candles in TradingView. Make sure the chart can access one-minute `CBOE:VIX` on the same clock. Check the delay indicator for both symbols.
2. Paste the Pine v6 file into Pine Editor, select **Add to chart**, and choose **Any alert() function call** when creating an alert. By default only confirmations trigger alerts. Enable **Also alert on the initial Pull** to receive both stages.
3. **P75 setup** freezes the call or put, the strike and the ATR. **Confirmed +1m**, **+2m** or **+3m** identifies the first qualifying close. A cross marks expiration without confirmation. The alert includes the original Pull time in New York.
4. Check occupancy at the original setup. The chart can show an alert while a position is open. Pine has no option quotes, position book, exit orders or portfolio simulation. The Python replay handles those checks.

**Coverage matters.** A missing 09:30 VIX bar or a missing minute later in the session prevents new setups for the rest of that day. The indicator checks completed cash bars, uses the prior daily ATR supplied by TradingView, and does no gap repair. It can display far fewer signals than the research replay. Chart history, alignment, delayed feeds and daily bar definitions can also change scores. Pine compilation and live alert parity have not been verified on TradingView.

## Selection rules

All times are New York bar closes. The normal setup window is 10:31 through 15:30, ending at 12:30 on a 13:00 close. The first 30 minutes set the opening range. The first hour fixes the range used relative to prior daily ATR(20).

- **Probe.** A low below the preceding 30 lows qualifies if the close recovers at least 60% of the bar range and the MACD histogram rises. Alternatively, either of the next two bars can close above the previous high after a fresh low. Reverse the tests at a fresh high. Same-direction probes have a ten-minute cooldown.
- **Trend.** Use only the most recently completed five-minute bar. Add signed votes for the move from the session open (±0.15%), close location in the day's range (75% or 25%), proportion of closes above the cumulative HLC3 mean (65% or 35%), three consecutive closes outside the opening range, and the inverse VIX change from the first five-minute close (±0.5%). A bottom probe needs at least +3, a top probe at most −3.
- **Schedule.** Break takes priority over Fade, then Pull. Any scheduled candidate starts a shared 30-minute lock, even if the score fails or the setup expires. Only Pull signals reach the option replay. The full model uses its training P75 cutoff without a second momentum gate.
- **Freeze.** Choose the nearest five-point strike to the original setup close (ATM), rounding ties down. A bottom probe selects a same-day SPXW call (0DTE), a top probe a put. The strike stays fixed, so the option can be in or out of the money at confirmation. Freeze the regular-session minute ATR(14), including the overnight move from the prior cash close.
- **Confirm.** For a call use the difference between successive SPX closes. For a put negate it. Within the next three minutes the signed difference must be positive, exceed the preceding signed difference, and reach at least one quarter of the frozen ATR. Use the first match.

For example, suppose a hypothetical call setup occurs at 6,001 with an ATR of 4. A close of 6,001.5 falls short of the one-point hurdle. A second close of 6,002.7 moves 1.2 points, exceeding both the hurdle and the prior 0.5-point change. The strike remains 6,000.

## What P75 measures

The Full logistic regression targets an **absolute SPX move of at least 0.15%** from the next minute's open to the close of the 30th minute after the setup. The label ignores direction, option premiums and execution costs. P75 selects scores at or above the 75th percentile of fitted training scores. The label horizon has no effect on option holding time.

The calibration pool combines scheduled Pull, Fade and Break events beginning January 2, 2018. For each fit, standardize the features using training means and population standard deviations. Set scales less than 1e-10 to one. Minimize summed binary log loss plus half the squared slope norm, leaving the intercept unpenalized. Convert coefficients back to the original feature units. Take the linear-interpolated 75th percentile over training predictions.

| Scored period | Key | Last training date | Pull | Fade | Break | Total | P75 |
|---|---:|---|---:|---:|---:|---:|---:|
| Jan 2–Dec 9, 2025 | 20250 | 2024-12-31 | 3,227 | 341 | 293 | 3,861 | 0.45583874563508 |
| From Dec 10, 2025 | 0 | 2025-12-09 | 3,809 | 380 | 344 | 4,533 | 0.44745869949681 |

The intercept is followed by these 14 inputs, in order.

1. Normalized minute `(t − 210) / 150`, then its square.
2. Log realized volatility over 30, 5 and 60 minutes, in that order. Each measure is 10,000 times the Euclidean norm of minute log returns. Floor the five-minute value at 0.01 before the log.
3. Log VIX, first-hour range divided by prior ATR(20), and log opening range width relative to the current close.
4. Direction-adjusted 30-minute log return divided by its realized volatility in matching units, then signed trend strength.
5. Indicators for call direction, Fade, Break and an early closing session.

The preparation audit rebuilt all 4,533 labels from the archived underlying opens and closes with zero differences. Refitting the seven active Full rows (2020–2025 and key 0) reproduced every weight and cutoff at 14 decimal places. Python reads those numbers from the Pine table. The archive used for fitting is excluded from this source release, which supports inference with frozen parameters. Prior-only fitting does not remove the bias from choosing rules after reviewing the evaluation period.

## Run the scanner

Use cash-session CSVs with columns `time,open,high,low,close`, timestamps such as `2025-01-02 09:30:00` in New York local time, and one row per minute **start**. Provide a third CSV with a `date` column of unique, sorted exchange sessions. Include at least 20 earlier valid SPX sessions for the daily ATR. Use a longer lead-in when comparing recursive indicators.

```sh
python -m orp.entry --spx private/spx.csv --vix private/vix.csv \
  --sessions private/sessions.csv --start 2025-01-02 --out private/scan
```

Review `coverage.csv` first. The scanner expects 390 rows per full day or 210 on a scheduled early close. Its built-in short-day list covers the study period. Verify the calendar before extending it. Price gaps reset recursive state. A failed VIX day skips setups and preserves SPX indicator state. Validation checks complete sessions retrospectively, so live chart alerts can diverge even before a later gap.

For replay, use the dates with `status=included` as the session calendar, including days with no trades. The file `signals.csv` gives the setup minute and the confirmation minute as elapsed minutes since 09:30. A zero `accel` indicates no confirmation. The Python scanner requires complete input grids. The historical study also used separate opening anchors and five-minute bounds to resolve missing VIX inputs. Those offline repairs are not part of the live indicator or the basic scanner.
