"""Replay fixed two-contract SPXW positions from local quotes and Pull confirmations.

SPDX-License-Identifier: MPL-2.0
"""
import argparse
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .entry import EARLY

LOT = 2
FEE_USD = 2  # round trip per contract
NS = 1_000_000_000
SCHEMAS = {"cbbo-1m": (193, 60), "cbbo-1s": (192, 1)}


@dataclass(frozen=True)
class Book:
    """Valid snapshots only. Time is seconds from 09:30 ET, prices are cents."""
    t: np.ndarray
    bid: np.ndarray
    ask: np.ndarray
    bid_size: np.ndarray
    ask_size: np.ndarray

    def first(self, start: int, last: int, *, buy: bool) -> int | None:
        size = self.ask_size if buy else self.bid_size
        for i in range(self.t.searchsorted(start), self.t.searchsorted(last, side="right")):
            if size[i] >= LOT:
                return i
        return None

    def ask_at(self, t: int) -> int | None:
        i = self.t.searchsorted(t)
        return int(self.ask[i]) if i < len(self.t) and self.t[i] == t else None


@dataclass(frozen=True)
class Signal:
    date: str
    minute: int
    accel: int
    side: int
    strike: int

    @property
    def symbol(self) -> str:
        expiry = self.date[2:].replace("-", "")
        right = "C" if self.side == 1 else "P"
        return f"SPXW  {expiry}{right}{self.strike * 1000:08d}"


@dataclass(frozen=True)
class Execution:
    stop: str = "adaptive"
    latency: int = 0
    slippage: int = 0

    def __post_init__(self):
        if self.stop not in {"adaptive", "fixed10", "fixed15"}:
            raise ValueError("Unknown stop policy")
        if self.latency < 0 or self.slippage < 0:
            raise ValueError("Latency and slippage must be nonnegative")


def floor_units(paid: int, ask: int | None, stop: str) -> int:
    """Return hundredths of a cent to avoid rounding the trigger to a tick."""
    if stop == "fixed10":
        return 90 * paid
    if stop == "fixed15":
        return 85 * paid
    if stop != "adaptive":
        raise ValueError("Unknown stop policy")
    return max(85 * paid, 90 * min(paid, paid if ask is None else ask))


def trigger(book: Book, confirmed: int, opened: int, paid: int, floor: int, end: int):
    """Only completed minute snapshots strictly after the fill may trigger."""
    checked = protected = False
    for i in range(book.t.searchsorted(opened, side="right"), len(book.t)):
        t, bid = int(book.t[i]), int(book.bid[i])
        if t >= end:
            break
        if 100 * bid <= floor:
            return t, "stop"
        if protected and bid <= paid:
            return t, "protect"
        if not checked and t >= confirmed + 300:
            checked = True
            if bid < paid:
                return t, "time"
        protected = protected or bid >= 2 * paid
    return end, "settle"


def execute(signal: Signal, minute: Book, fills: Book, pm_cents: int, end: int, cfg: Execution):
    confirmed = signal.accel * 60
    ref = minute.ask_at(confirmed)
    i = fills.first(confirmed + cfg.latency, min(confirmed + 60, end - 1), buy=True)
    if i is None:
        return {"status": "no_ask"}
    opened = int(fills.t[i])
    paid = int(fills.ask[i]) + cfg.slippage
    floor = floor_units(paid, ref, cfg.stop)
    t, reason = trigger(minute, confirmed, opened, paid, floor, end)
    if reason == "settle":
        closed = end
        credit = max(0, signal.side * (pm_cents - 100 * signal.strike))
    else:
        j = fills.first(t + 1 + cfg.latency, end - 1, buy=False)
        if j is None:
            raise ValueError(f"{signal.symbol} has no executable bid after the exit signal")
        closed = int(fills.t[j])
        credit = max(0, int(fills.bid[j]) - cfg.slippage)
    # A 0.01 price change times the $100 multiplier is $1 per contract.
    return dict(status="filled", opened=opened, closed=closed, trigger=t, reason=reason,
                ask_ref=None if ref is None else ref / 100, entry=paid / 100,
                floor=floor / 10_000, exit=credit / 100,
                net=LOT * (credit - paid - FEE_USD))


def cents(values: pd.Series) -> np.ndarray:
    x = values.fillna(0).to_numpy(dtype=float) * 100
    if not np.isfinite(x).all() or not np.allclose(x, np.rint(x), atol=1e-7, rtol=0):
        raise ValueError("Expected prices with at most two decimal places")
    return np.rint(x).astype(np.int64)


def load_book(root: Path, row, signal: Signal, end: int) -> Book:
    path = (root / row.file).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Quote file outside input directory")
    if hashlib.sha256(path.read_bytes()).hexdigest() != row.sha256:
        raise ValueError(f"SHA-256 mismatch in {row.file}")
    rtype, step = SCHEMAS[row.schema]
    df = pd.read_csv(path, dtype={"ts_recv": "int64"})
    if df.empty or not df.symbol.eq(signal.symbol).all() or not df.rtype.eq(rtype).all():
        raise ValueError(f"Empty file, wrong contract or wrong record type in {row.file}")
    epoch = pd.Timestamp(signal.date + " 09:30", tz="America/New_York").value
    ns = df.ts_recv.to_numpy() - epoch
    t = ns // NS
    if (np.any(ns % (NS * step)) or t[0] <= 0 or t[-1] > end or np.any(np.diff(t) <= 0)):
        raise ValueError(f"Incorrect endpoint or duplicate timestamp in {row.file}")
    if step == 60 and not np.array_equal(t, np.arange(60, end + 1, 60)):
        raise ValueError(f"Incomplete minute grid in {row.file}")
    bid, ask = cents(df.bid_px_00), cents(df.ask_px_00)
    bs, size = (df[c].fillna(0).to_numpy() for c in ("bid_sz_00", "ask_sz_00"))
    ok = (bid > 0) & (ask >= bid) & (bs > 0) & (size > 0)
    return Book(t[ok], bid[ok], ask[ok], bs[ok], size[ok])


def sessions(root: Path) -> dict[str, int]:
    df = pd.read_csv(root / "sessions.csv")
    if df.empty or df.date.duplicated().any() or not df.date.is_monotonic_increasing:
        raise ValueError("Supply a unique, increasing session calendar")
    if "status" in df and not df.status.eq("included").all():
        raise ValueError("Remove sessions without signal coverage from the calendar")
    result = {}
    for row in df.itertuples():
        day = date.fromisoformat(row.date)
        minutes = getattr(row, "minutes", 210 if row.date in EARLY else 390)
        if day.isoformat() != row.date or day.weekday() >= 5 or minutes not in (210, 390):
            raise ValueError(f"Invalid session {row.date}")
        result[row.date] = int(minutes) * 60
    return result


def confirmations(root: Path, calendar: dict[str, int]) -> list[Signal]:
    names = ["date", "minute", "accel", "side", "strike"]
    df = pd.read_csv(root / "signals.csv", usecols=names, dtype={k: int for k in names[1:]})
    result = []
    for r in df.sort_values(["date", "minute"]).itertuples():
        if r.accel == 0:
            continue
        s = Signal(r.date, r.minute, r.accel, r.side, r.strike)
        if (s.date not in calendar or not 61 <= s.minute <= calendar[s.date] // 60 - 30
                or not 1 <= s.accel - s.minute <= 3 or s.side not in (-1, 1)
                or not 0 < s.strike < 100_000 or s.strike % 5):
            raise ValueError(f"Invalid confirmation {s}")
        if result and result[-1].date == s.date and s.minute - result[-1].minute < 30:
            raise ValueError(f"Violation of the 30-minute candidate lock at {s}")
        result.append(s)
    return result


def replay(root: Path, cfg: Execution = Execution()):
    """Return a ledger and a daily series. Every supplied session contributes once."""
    calendar = sessions(root)
    signals = confirmations(root, calendar)
    pm = pd.read_csv(root / "pm.csv").set_index("date", verify_integrity=True)
    settlements = dict(zip(pm.index, cents(pm.spx), strict=True))
    inventory = pd.read_csv(root / "inventory.csv")
    if inventory.duplicated(["symbol", "schema"]).any() or not inventory.schema.isin(SCHEMAS).all():
        raise ValueError("Duplicate books or invalid schema")
    books = {(r.symbol, r.schema): r for r in inventory.itertuples()}
    ledger = []
    daily = pd.DataFrame({"date": list(calendar), "net": 0, "trades": 0}).set_index("date")
    free = {}
    for s in signals:
        end = calendar[s.date]
        key = (s.symbol, "cbbo-1m")
        if key not in books or settlements.get(s.date, 0) <= 0:
            raise ValueError(f"Missing minute file or settlement for {s.symbol}")
        sec = books.get((s.symbol, "cbbo-1s"))
        if cfg.latency and not sec:
            raise ValueError("Latency tests require second snapshots for every confirmation")
        record = dict(date=s.date, minute=s.minute, accel=s.accel, symbol=s.symbol,
                      resolution="1s" if sec else "1m")
        if free.get(s.date, 0) > 60 * s.minute:
            ledger.append({**record, "status": "busy"})
            continue
        minute = load_book(root, books[key], s, end)
        quotes = load_book(root, sec, s, end) if sec else minute
        fill = execute(s, minute, quotes, int(settlements[s.date]), end, cfg)
        ledger.append({**record, **fill})
        if fill["status"] == "filled":
            free[s.date] = fill["closed"]
            daily.at[s.date, "net"] += fill["net"]
            daily.at[s.date, "trades"] += 1
    daily["cumulative"] = daily.net.cumsum()
    daily["drawdown"] = daily.cumulative - daily.cumulative.cummax().clip(lower=0)
    columns = ["date", "minute", "accel", "symbol", "resolution", "status", "opened",
               "closed", "trigger", "reason", "ask_ref", "entry", "floor", "exit", "net"]
    return pd.DataFrame(ledger, columns=columns), daily.reset_index()


def summarize(ledger, daily):
    sigma = daily.net.std(ddof=1)
    sharpe = daily.net.mean() / sigma * math.sqrt(252) if sigma > 0 else None
    return dict(sessions=len(daily), confirmations=len(ledger), trades=int(daily.trades.sum()),
                net_usd=int(daily.net.sum()),
                max_drawdown_usd=int(-daily.drawdown.min()), annualized_sharpe=sharpe)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, help="Directory containing the input CSV files")
    p.add_argument("--out", type=Path, help="New local directory for ledger and daily CSVs")
    p.add_argument("--stop", choices=["adaptive", "fixed10", "fixed15"], default="adaptive")
    p.add_argument("--latency", type=int, default=0, help="Additional seconds on both fills")
    p.add_argument("--slippage", type=int, default=0, help="Adverse cents per executed side")
    a = p.parse_args()
    try:
        ledger, daily = replay(a.root, Execution(a.stop, a.latency, a.slippage))
        if a.out:
            a.out.mkdir(parents=True, exist_ok=False)
            ledger.to_csv(a.out / "ledger.csv", index=False)
            daily.to_csv(a.out / "daily.csv", index=False)
        print(json.dumps(summarize(ledger, daily), indent=2, allow_nan=False))
    except (OSError, KeyError, ValueError, AttributeError) as err:
        p.error(str(err))


if __name__ == "__main__":
    main()
