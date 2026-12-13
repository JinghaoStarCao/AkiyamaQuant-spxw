# Replay SPXW quotes locally

The offline engine starts from dated Pull confirmations. It reads local CSV files, checks the contract and quote timing, then simulates a single two-contract position at a time. It does not connect to a broker or a market data provider.

## Run the synthetic example

Use Python 3.11 or 3.12 at the repository root.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m orp.replay examples/demo
python -m orp.replay examples/demo --stop fixed10
```

All prices in the demo are invented. The demonstration has one signal and an idle day. Its annualized Sharpe has no statistical meaning. To rebuild the fixture, run `python examples/synthetic.py`.

| Event | Synthetic result |
|---|---|
| Confirmation | The displayed ask of 9.40 has one contract |
| One second later | The ask of 10.00 has sufficient size for two |
| First minute check | The bid is 8.70. The adaptive barrier is 8.50. A fixed 10% stop triggers at 9.00 |
| Next available bid | Fixed stop fills at 8.70, net −$264 |
| PM settlement | The adaptive position settles at intrinsic value 20.00, net +$1,996 |

## Supply your own data

Use separate local directories for the inputs and outputs. Keep quotes, fills and source credentials outside version control. Historical quotes and the original confirmation ledger are excluded from this project. You need appropriate data rights and comparable inputs to reproduce the research. The included tests validate execution mechanics independently of the historical study.

```sh
python -m orp.replay /path/to/inputs --out /path/to/new-run
```

The input directory must contain four tables. The files in [examples/demo](../examples/demo/) show the expected headers.

| File | Required columns | Meaning |
|---|---|---|
| `sessions.csv` | `date` | One row per covered trading day, sorted, including idle days. Optional `minutes` is 390 for normal sessions or 210 for early closes |
| `signals.csv` | `date,minute,accel,side,strike` | Output of the [signal scanner](signals.md) or equivalent confirmations. A zero `accel` means unconfirmed and is ignored |
| `pm.csv` | `date,spx` | One official Cboe PM exercise settlement value per signal date, in index points. The scanner never sees this field |
| `inventory.csv` | `symbol,schema,file,sha256` | One row per contract and schema. Provide a file under the input directory and the lowercase digest of its exact bytes, including compression if used |

Dates use `YYYY-MM-DD` in New York. The optional `minutes` field overrides a default of 390 and the known early closes listed in `orp/entry.py`. Supply the exchange calendar for any additional dates. When using the scanner's `coverage.csv`, keep only `included` rows in `sessions.csv`. Never count a data outage as a verified idle day. The public scanner consumes complete bars. The historical study also included explicitly reviewed days with incomplete index data. Those days require independent reconstruction or an equivalent input ledger.

In `signals.csv`, `minute` and `accel` are elapsed minutes after 09:30 ET at setup and confirmation. For example, 65 denotes 10:35. A confirmation must arrive in one of the next three minutes. Use +1 for calls and −1 for puts. Strikes are multiples of five in index points. The setup time determines the strike. The engine constructs the same-day option symbol from the date, side and strike. Preserve the two spaces between `SPXW` and the expiry in the 21-character OCC symbol.

### Quote files

Each contract requires a `cbbo-1m` file with every minute endpoint. Add a `cbbo-1s` file for second-resolution execution. The replay uses the latter whenever listed. Each CSV or CSV.ZST file must contain only one symbol for one trading day. Extra columns are ignored. The expected fields correspond to Databento OPRA consolidated snapshots.

| Column | Convention |
|---|---|
| `ts_recv` | Integer Unix nanoseconds at the end of the quote interval, strictly increasing |
| `symbol` | Exact raw option symbol from the inventory |
| `rtype` | 193 for minutes or 192 for seconds |
| `bid_px_00,ask_px_00` | Decimal option prices, e.g. 9.40. Convert raw fixed-point values first |
| `bid_sz_00,ask_sz_00` | Displayed contract counts |

The minute file covers 09:31 through 16:00 ET inclusive on a normal day. For an early close, end at 13:00. The second file may be sparse and must lie after 09:30 through the close. Missing, crossed, nonpositive or size-less quotes are skipped. An omitted second snapshot cannot establish queue position or prove an executable fill. Supply the full available series for each entry and exit window.

## Execution and accounting

1. Skip a setup if already holding at its original setup time. There is no balance cap or compounding.
2. At confirmation, record the minute ask A even if it shows only one contract. Buy two at the first valid ask with sufficient displayed size in the next 60 seconds, including confirmation. If no quote qualifies, record `no_ask`.
3. Let P be the simulated premium paid. The adaptive stop is `max(0.85 P, 0.90 min(P, A))`. If A is unavailable, use `0.90 P`. Never round a barrier to an executable tick.
4. Check valid minute-end bids strictly after the fill and before session end. Trigger at or below the stop. At the first valid check at least five minutes after confirmation, exit if below P. Once the bid reaches twice P, raise the stop on both contracts to P. No profit target applies.
5. Execute triggered exits on the first valid bid with size for two at least one second after the trigger, before the close. A missing exit quote fails the replay. A trigger does not bound the actual loss. Otherwise settle both contracts at PM intrinsic value.
6. Apply the $100 multiplier and deduct $2 round trip per contract. No interest, market impact or queue model is included. The same-timestamp entry assumption can be optimistic.

`--stop fixed10` and `--stop fixed15` change only the initial barrier. `--latency 5` delays both orders by five additional seconds and requires second quotes for every confirmation. The entry deadline and five-minute check stay fixed. `--slippage 5` worsens each market fill by five cents per option unit. It does not change settlement.

## Read the output

The JSON summary covers the supplied calendar. For individual years, replay each calendar and matching signal subset separately. The annualized Sharpe equals the daily dollar P&L mean divided by its sample standard deviation times the square root of 252. It is undefined for a constant series. Maximum drawdown measures the largest decline from a prior end-of-day peak, starting from zero.

`--out` requires a new directory. The `ledger.csv` times `opened`, `trigger` and `closed` count seconds from 09:30 ET. `daily.csv` includes idle sessions, cumulative dollar P&L and signed daily drawdown. These output files may contain sensitive or licensed information.
