"""Recompute trading statistics from annual aggregates using the standard library.

SPDX-License-Identifier: MPL-2.0
"""
import json
import math
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "results" / "annual.json"


def summarize(rows):
    """Combine ordered years, including a partial final year if supplied."""
    last = 0
    cash = peak = drawdown = n = active = count = squares = 0
    for row in rows:
        if row["year"] <= last:
            raise ValueError("Expected distinct, increasing years")
        last = row["year"]
        lo, hi, loss = (row[name] for name in
                        ("trough_usd", "peak_usd", "within_year_dd_usd"))
        net = row["net_usd"]
        if not lo <= min(0, net) <= max(0, net) <= hi:
            raise ValueError("Extrema must include start and end points")
        if not max(-lo, hi - net) <= loss <= hi - lo:
            raise ValueError("Inconsistent annual drawdown")
        if not 0 <= row["active_days"] <= min(row["sessions"], row["trades"]):
            raise ValueError("Inconsistent active-day count")
        # The annual low may precede its high. Only the peak entering
        # this year can be combined with its low in chronological order.
        drawdown = max(drawdown, loss, peak - (cash + lo))
        peak = max(peak, cash + hi)
        cash += net
        squares += row["sum_squared_daily_usd"]
        n += row["sessions"]
        active += row["active_days"]
        count += row["trades"]
    if n < 2:
        raise ValueError("At least two sessions required")
    variance = (squares - cash * cash / n) / (n - 1)
    if variance < 0:
        raise ValueError("Inconsistent sum of squares")
    sharpe = math.sqrt(252) * (cash / n) / math.sqrt(variance) if variance else None
    return dict(sessions=n, active_days=active, trades=count, net_usd=cash,
                max_eod_drawdown_usd=drawdown, annualized_pnl_sharpe=sharpe)


def main():
    records = json.loads(DATA.read_text(encoding="utf-8"))
    out = {str(row["year"]): summarize([row]) for row in records}
    out["combined"] = summarize(records)
    print(json.dumps(out, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
