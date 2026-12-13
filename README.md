# ![RangeLab · Intraday SPX options research](docs/assets/cover.png)

[简体中文](README.zh-CN.md) · [Notebook](notebooks/quote_replay.ipynb) · [Research report](docs/research.en.pdf) · [TradingView](tradingview/RangeLab.pine) · [Architecture](#architecture)

**Can a one-minute pullback capture a large intraday move?** RangeLab follows the five-minute SPX trend, waits for price to accelerate and buys two same-day SPXW options. Its replay checks whether the displayed ask can actually fill both contracts.

## Historical simulation

![Cumulative net P&L of $114,634, annualized P&L Sharpe of 1.46, maximum end-of-day drawdown of $20,464 and profit factor of 3.02](docs/equity.png)

Across **118 trades**, the average gain was **26.6×** the average loss. The best five sessions contributed 91.6% of net profit. Both years informed rule selection. The replay assumes no balance limit and deducts $4 per round trip. [How the metrics work →](docs/methods.md)

## Try one trade

A call is offered at 9.40, but only one contract is available. One second later, five are available at 10.00. How does that change the fill and the stop?

[Open the executed notebook →](notebooks/quote_replay.ipynb) &nbsp; · &nbsp; [Inspect the synthetic quotes](examples/demo/seconds.csv)

Run these commands from the repository root with Python 3.11 or 3.12. The first command needs only the standard library.

```sh
python -m orp.summary
python -m pip install -r requirements.txt
python -m orp.replay examples/demo
python -m unittest discover -s tests
```

The **synthetic** replay returns `"trades": 1` and `"net_usd": 1996`. To change the displayed quantity, install `python -m pip install -r notebooks/requirements.txt` in your Jupyter kernel environment. Open the notebook, select **Run All** and edit `available` in section 03. No data subscription is needed for this example.

## Architecture

![SPX and VIX flow into the signal scanner. Option quotes and settlement values feed the replay. Annual statistics are checked separately.](docs/assets/architecture.png)

| Research question | Implementation | Guide |
|---|---|---|
| When does a pullback qualify? | [Signals](orp/entry.py) · [Indicators](orp/core.py) | [Model and thresholds](docs/signals.md) |
| How do fills affect the stop? | [Replay engine](orp/replay.py) | [Execution rules](docs/replay.md) |
| Can a missing VIX bar change the decision? | [Bounds](orp/bounds.py) | [Verification](docs/bounds.md) |
| How are the two periods combined? | [Summary](orp/summary.py) | [Annual data](results/annual.json) |

The [Pine v6 indicator](tradingview/RangeLab.pine) marks entries only. Live alert parity and TradingView compilation remain unverified. A full historical replay requires licensed inputs. The repository includes annual aggregates and synthetic examples. It does not place orders.

[MPL-2.0](LICENSE) · Based on [SPX Opening Range Probe](https://github.com/VincentWangCD1/spx-opening-range-probe) by VincentWangCD.
