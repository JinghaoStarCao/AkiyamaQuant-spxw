# AkiyamaQuant 0.24 · Metrics and execution

[Overview](../README.md) · [Report · EN](research.en.pdf) · [报告 · 中文](research.zh-CN.pdf) · [Annual aggregates](../results/annual.json)

## Reading the results

The historical simulation covers January 2, 2025 through December 11, 2026. Both years informed parameter selection. Each position holds two contracts, with one position open at a time and no account balance limit.

| Period | Sessions | Trades | Net P&L | Annualized P&L Sharpe | Max end-of-day drawdown |
|---|---:|---:|---:|---:|---:|
| 2025 | 250 | 70 | +$102,670 | 2.01 | $6,328 |
| 2026 through Dec 11 | 238 | 48 | +$11,964 | 0.51 | $19,496 |
| Combined | 488 | 118 | +$114,634 | 1.46 | $20,464 |

- **Net P&L** equals the premium change times 100 per contract, less $4 per position. Unclosed options settle at PM intrinsic value.
- **Payoff ratio** divides the average gain ($14,293) by the magnitude of the average loss ($537), giving 26.6×. **Profit factor** divides total gains ($171,518) by the magnitude of total losses ($56,884), giving 3.02. The best five days accounted for 91.6% of total net profit.
- **Sharpe** uses daily dollar P&L, including idle sessions, with zero interest. Divide the mean by the sample standard deviation and multiply by the square root of 252.
- **End-of-day drawdown** measures the largest decline in cumulative net P&L from an earlier daily high, starting at zero. The combined series runs continuously across year-end.

Run `python -m orp.summary` to recompute combined net P&L, Sharpe and drawdown. The two annual records contain daily P&L sums and sums of squares, the highest and lowest cumulative P&L relative to the start of each year, and the within-year maximum drawdown. The combined drawdown also checks for a decline from an earlier year’s peak to the next year’s low. The payoff ratio and profit factor use trade-level statistics from the research report. They cannot be derived from the annual file alone.

## Execution friction

The [quote replay](replay.md) buys at the first eligible ask within 60 seconds of confirmation. A minute-end stop triggers a sale at the next eligible bid. Both fills require displayed size for two contracts. The spread, delay and price gaps can increase losses beyond the stop. Same-timestamp entries may overstate achievable fills.

For the 456 sessions with second-level quotes from February 20, 2025 through December 11, 2026, adding five seconds of latency to both orders and 0.05 points of adverse slippage to each market fill retained 94.8% of the baseline net P&L. The simulation earned $109,926 with a P&L Sharpe of 1.44 under these assumptions. Cash settlement is unchanged.
