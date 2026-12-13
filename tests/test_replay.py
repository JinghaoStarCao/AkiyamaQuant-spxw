"""Execution invariants on synthetic quotes only."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from orp.replay import Book, Execution, Signal, execute, floor_units, replay, summarize, trigger


DEMO = Path(__file__).resolve().parents[1] / "examples" / "demo"
DAY = "2030-01-03"
CALL = Signal(DAY, 63, 65, 1, 4000)
END = 390 * 60


def tape(times, bids, asks=None, ask_sizes=None):
    n = len(times)
    if asks is None:
        asks = np.add(bids, 10)
    if ask_sizes is None:
        ask_sizes = [2] * n
    return Book(np.array(times), np.array(bids), np.array(asks), np.full(n, 2), np.array(ask_sizes))


class Rules(unittest.TestCase):
    def test_floor_uses_the_smaller_price_and_caps_loss_threshold(self):
        self.assertEqual(floor_units(1000, None, "adaptive"), 90000)
        self.assertEqual(floor_units(1000, 1030, "adaptive"), 90000)
        self.assertEqual(floor_units(1000, 970, "adaptive"), 87300)
        self.assertEqual(floor_units(1000, 810, "adaptive"), 85000)
        self.assertEqual(floor_units(995, 990, "fixed10"), 89550)

    def test_minute_at_entry_is_not_used_to_exit(self):
        b = tape([3900, 3960], [800, 901])
        self.assertEqual(trigger(b, 3900, 3900, 1000, 90000, END), (END, "settle"))

    def test_delayed_fill_preserves_confirmation_clock(self):
        b = tape([3960, 4200, 4260], [980, 995, 1040])
        self.assertEqual(trigger(b, 3900, 3901, 1000, 90000, END), (4200, "time"))

    def test_time_check_runs_once_and_only_on_loss(self):
        b = tape([4200, 4260], [1000, 990])
        self.assertEqual(trigger(b, 3900, 3901, 1000, 90000, END), (END, "settle"))
        sparse = tape([4260, 4320], [990, 1010])
        self.assertEqual(trigger(sparse, 3900, 3901, 1000, 90000, END), (4260, "time"))

    def test_doubling_locks_the_stop_at_cost(self):
        b = tape([3960, 4020], [2000, 1000])
        self.assertEqual(trigger(b, 3900, 3901, 1000, 90000, END), (4020, "protect"))

    def test_adverse_exit_fills_below_floor_not_at_trigger(self):
        m = tape([3900, 3960], [990, 900])
        b = tape([3900, 3960, 3961], [990, 900, 820])
        fill = execute(CALL, m, b, 404000, END, Execution())
        self.assertEqual((fill["floor"], fill["exit"], fill["net"]), (9, 8.2, -364))

    def test_missing_liquidity(self):
        b = tape([3900, 3961], [990, 1000], ask_sizes=[1, 5])
        self.assertEqual(execute(CALL, b, b, 401000, END, Execution()), {"status": "no_ask"})
        m = tape([3900, 3960], [990, 900])
        with self.assertRaisesRegex(ValueError, "no executable bid"):
            execute(CALL, m, m, 405000, END, Execution())

    def test_put_settlement_and_end_of_day(self):
        put = Signal(DAY, 63, 65, -1, 4000)
        m = tape([3900, END], [990, 10])
        for pm, expected in [(398500, 996), (401000, -2004)]:
            fill = execute(put, m, m, pm, END, Execution())
            self.assertEqual((fill["closed"], fill["net"]), (END, expected))

    def test_execution_stress_does_not_bump_the_signal_time(self):
        m = tape([3900, 3960], [990, 880])
        b = tape([3900, 3901, 3961, 3962], [990, 1000, 880, 840])
        fill = execute(CALL, m, b, 404000, END, Execution(latency=1, slippage=5))
        self.assertEqual((fill["entry"], fill["exit"], fill["trigger"]), (10.15, 8.35, 3960))


class OfflineReplay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "fixture"
        shutil.copytree(DEMO, self.root)

    def test_idle_sessions_and_fee(self):
        t, d = replay(self.root)
        self.assertEqual(d.net.tolist(), [1996, 0])
        self.assertEqual(t.opened.tolist(), [3901])
        self.assertEqual(t.floor.tolist(), [8.5])
        fixed, days = replay(self.root, Execution("fixed10"))
        self.assertEqual(fixed.net.tolist(), [-264])
        self.assertEqual(summarize(fixed, days)["max_drawdown_usd"], 264)

    def test_overlapping_position(self):
        with (self.root / "signals.csv").open("a") as f:
            f.write(f"{DAY},96,97,1,4000\n")
        t, _ = replay(self.root)
        self.assertEqual(t.status.tolist(), ["filled", "busy"])

    def test_unconfirmed_setups_are_ignored(self):
        (self.root / "signals.csv").write_text("date,minute,accel,side,strike\n" + DAY + ",75,0,1,4000\n")
        t, d = replay(self.root)
        self.assertTrue(t.empty)
        self.assertEqual(d.net.tolist(), [0, 0])
        self.assertIsNone(summarize(t, d)["annualized_sharpe"])

    def test_checksum_and_minute_grid(self):
        file = self.root / "minutes.csv"
        header, _, records = file.read_bytes().split(b"\n", 2)
        file.write_bytes(header + b"\n" + records)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            replay(self.root)
        inv = pd.read_csv(self.root / "inventory.csv")
        inv.loc[0, "sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
        inv.to_csv(self.root / "inventory.csv", index=False)
        with self.assertRaisesRegex(ValueError, "minute grid"):
            replay(self.root)

    def test_reject_lag_without_seconds(self):
        path = self.root / "inventory.csv"
        pd.read_csv(path).iloc[:1].to_csv(path, index=False)
        with self.assertRaisesRegex(ValueError, "second snapshots"):
            replay(self.root, Execution(latency=1))

    def test_cli(self):
        output = self.root / "local"
        run = subprocess.run([sys.executable, "-m", "orp.replay", str(self.root), "--out", str(output)],
                             capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout)["net_usd"], 1996)
        self.assertEqual(pd.read_csv(output / "daily.csv").shape[0], 2)
        self.assertEqual(pd.read_csv(output / "ledger.csv").shape[0], 1)
