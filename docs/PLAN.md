# fx-backtester: implementation plan (MVP v1)

Status: written by the architect for `SPEC.md` as on `main` at `afd509c` (PR #1 plus the volume
amendment, PR #2; see §0). The owner has pre-approved all merges for this MVP (`PROJECT.md`), so
**no task here needs "owner approval before merge"**. Merges still need green CI and an accepted
architect assessment. If this plan and `SPEC.md` disagree, `SPEC.md` wins and the conflict goes
back to the owner.

Repository state when this plan was written (`main` at `afd509c`): `README.md`, `PROJECT.md` and
`SPEC.md` only. There is no code and **no CI yet**. CI is created by T1 (§7.1 explains how T1 and
this plan PR get green CI before merge).

---

## 0. Owner additions recorded in this plan

- **Volume in an example (owner note on the plan card, 2026-11-30; `SPEC.md` amended on `main`
  via PR #2, `afd509c`).** At least one of the three example algorithms must use candle volume in
  its logic, and that example's tests must show volume changing the signals. Per the amended spec,
  this is the Donchian breakout example (T17): a breakout only counts when the breakout candle's
  volume is above its N-period moving average, `volume[i] > volume_factor × sma(volume, N)[i]`.
  The average includes candle i, which is not lookahead.

---

## 1. Summary

fx-backtester is a local, single-user Python package and CLI (`fxbt`). It has four layers:

1. **Data.** A read-only OANDA v20 client that can only talk to the demo host. It fetches
   mid-price, complete candles with pagination, retry and backoff, and stores them in a local
   numpy cache that records which time ranges it covers. Later runs read the cache and make no
   network calls.
2. **Algorithms.** A plain Python class with a vectorized `signals(candles)` method, or a
   per-candle `on_candle(i, candles)` method. Either one produces open long, open short and close
   actions, each with a size multiplier.
3. **Engine.** Vectorized numpy accounting. A signal on candle `i` fills at `open[i+1]`. Only one
   position is open at a time. An opposite open reverses the position. Spread is a constant pip
   cost per trade. A position still open at the end of the data closes at the last close and is
   flagged.
4. **Batch and reports.** A YAML or JSON run config (or CLI flags) expands into algorithm ×
   instrument × granularity × date range runs, which execute in a process pool. Each run writes
   CSV, JSON and a self-contained HTML report with an inline SVG equity chart. The batch writes a
   summary as CSV, JSON and a sortable HTML table.

---

## 2. Architecture

### 2.1 Components and data flow

```
                 fxbt CLI (argparse)  /  Python API (fxbt.*)
                         │
     ┌───────────────────┼──────────────────────────────┐
  fetch                list-algos                      run
     │                   │                              │
     ▼                   ▼                              ▼
 oanda.fetcher ──► cache (npz shards +      config.load ─► batch.plan (RunSpec list)
     │             coverage.json)                │
     ▼                  ▲                        ├─ missing coverage? ─► oanda.fetcher (parent only, sequential)
 oanda.client           │                        ▼
 (demo host guard,      └──────── load_candles ◄─ batch.run: ProcessPool(spawn, workers)
  GET allowlist,                                 │   per RunSpec, in the worker:
  Secret token,                                  │     candles (cache or synthetic)
  retry/backoff)                                 │     algo = discovery.load(name)(**params)
                                                 │     signals = algorithm.compute_signals(algo, candles)
                                                 │     result  = engine.backtest_signals(...)
                                                 │     stats   = stats.compute_stats(result)
                                                 │     report.run_report.write(run_dir, ...)
                                                 ▼
                                    report.summary.write(batch_dir, rows)
```

The network is touched only by `oanda.client`, and only in the parent process. Workers read the
cache and never write it, so there are no concurrent cache writes.

### 2.2 Package layout (created step by step by the tasks)

```
pyproject.toml                     # T1: all runtime and dev deps, console script, ruff and pytest config
.github/workflows/ci.yml           # T1
.gitignore                         # T1: .env, .venv/, .fxbt/, reports/, __pycache__/, *.egg-info
README.md                          # T1 skeleton, T20 final
docs/PLAN.md                       # architect only
docs/TUTORIAL.md                   # T18
docs/tasks/<card-id>/TEST_REPORT.md  # tester, one per implementation card
examples/configs/*.yaml            # T20
scripts/benchmark.py               # T8
scripts/smoke_test.py              # T19
src/fxbt/
  __init__.py      # T1: __version__ + lazy public API (§3.9). No later edits.
  __main__.py      # T1: python -m fxbt
  cli.py           # T1: root parser; registers commands/fetch, run, list_algos
  commands/        # T1 stubs ("not implemented yet", exit 2); fetch.py T12, list_algos.py T13, run.py T15
  timeutil.py      # T2: granularity table, parse_utc, to_iso, epoch helpers
  instruments.py   # T2: pip size (pipLocation + fallback)
  candles.py       # T2: Candles
  synthetic.py     # T2: deterministic synthetic candle generator (prices AND volume)
  signals.py       # T3: Signals, action constants
  algorithm.py     # T3: Algorithm base class, compute_signals(), on_candle adapter
  testing.py       # T3: assert_no_lookahead()
  engine.py        # T4: backtest(), backtest_signals(), Trades, BacktestResult
  stats.py         # T5: compute_stats(), equity_curve()
  indicators.py    # T6: sma, rolling_mean_prev, rsi, atr, rolling_max_prev, rolling_min_prev, cross_above, cross_below
  examples/        # T7 sma_cross.py, T16 rsi_reversion.py, T17 donchian_atr.py (+ __init__.py in T7)
  report/          # T9 __init__.py, fmt.py, svg.py, run_report.py; T15 summary.py
  oanda/           # T10 __init__.py, secrets.py, client.py; T12 fetcher.py
  cache.py         # T11
  discovery.py     # T13
  config.py        # T14
  batch.py         # T14 planning; T15 execution
tests/
  conftest.py      # T1 only: offline guard. Later tasks add conftest.py files in subfolders.
  ...              # one test module per source module, plus tests/e2e/
```

**Hotspot rules** (to avoid parallel edits of the same file):

- `pyproject.toml`, `tests/conftest.py` and `src/fxbt/__init__.py` are written in T1 with
  everything the plan needs. Later tasks change them only if something is truly missing, and two
  tasks running at the same time must never both change them.
- `cli.py` is not edited after T1. Each command lives in its own `commands/<name>.py`.
- `README.md` is edited only by T1 and T20.

### 2.3 Dependencies (runtime)

| Dependency | Why |
|---|---|
| `numpy>=1.26` | The core numeric library the spec requires. Cache shards use `.npz`. |
| `httpx>=0.27,<1` | Timeouts, no automatic redirects, and `httpx.MockTransport`, so offline tests of the real client code need no extra mocking library. |
| `PyYAML>=6` | YAML run configs (`yaml.safe_load` only). JSON configs use the stdlib. |

Deliberately **not** used, with the reason:

- **pandas**: not needed. The cache is `.npz` and CSV goes through the stdlib `csv` module.
- **pyarrow/parquet**: a dependency of about 100 MB for no real gain at this scale.
- **Charting libraries** such as matplotlib or plotly: the chart is an inline SVG generated in
  Python. It works offline, is deterministic, adds nothing to install and keeps the files small.
- **click/typer**: stdlib `argparse` is enough for three commands.
- **pydantic**: config validation uses dataclasses plus explicit checks, with error messages that
  include the field path.
- **python-dotenv**: the `.env` support needed is a 20-line parser that reads only the
  `OANDA_*` keys.

Dev extra `[dev]`: `pytest` and `ruff`, both pinned to exact versions so lint results do not drift
between runs. Install with `pip install -e ".[dev]"`. There is no hash lockfile in v1 (see Risk R8).

### 2.4 Decisions (one-line reason each)

- **D1 Package `fxbt`, src layout, console script `fxbt`.** This matches the spec's CLI name, and
  the src layout catches packaging mistakes.
- **D2 Times are `datetime64[s]` in UTC, stored as int64 epoch seconds.** The smallest
  granularity is S5, so seconds are enough, and integers make comparison and search exact.
- **D3 Cache is `.npz` year shards plus `coverage.json` per instrument and granularity.** It loads
  fast, adds no dependency, rewrites only the affected year on merge, and records explicit
  coverage so weekend gaps are never fetched again.
- **D4 The algorithm contract is duck-typed** (subclassing `fxbt.Algorithm` is optional). The spec
  asks for "a plain Python class, no boilerplate".
- **D5 Signals are one int8 action array plus one float64 size array.** One action per candle
  makes conflicting signals impossible inside the engine, and arrays keep the hot path vectorized.
- **D6 Engine state machine on the event sequence, not per bar.** All operations are O(n) numpy
  over the actions and then O(m) over the m events, with no Python loop over candles.
- **D7 Spread cost is `spread_pips × size`, subtracted from each trade at close.** The multiplier
  scales the whole trade, cost included (see Risk R1).
- **D8 Equity is realized (closed-trade) cumulative pips; drawdown is computed on that curve.**
  The spec says results are "reported on close".
- **D9 Fetch only in the parent; the worker pool uses `spawn`.** This gives one writer for the
  cache and the same behavior on Linux and macOS.
- **D10 Exactly one allowed host, and a GET-only endpoint allowlist enforced at request time.**
  This satisfies "live host refused, no setting to enable it" and "read-only" in one place that
  can be tested.
- **D11 Synthetic data source in run configs.** AC9 and the benchmark need deterministic data,
  with no network, in CI.

---

## 3. Contracts (tasks must keep these exactly)

### 3.1 Time and granularity (`fxbt.timeutil`)

- `GRANULARITY_SECONDS: dict[str, int]` covers the OANDA enum: S5 S10 S15 S30 M1 M2 M4 M5 M10 M15
  M30 H1 H2 H3 H4 H6 H8 H12 D W M. `W` is 7 days and `M` is nominally 31 days, used only for page
  estimates. Any other granularity raises `ValueError` listing the valid ones.
- `parse_utc(s: str | date | datetime) -> np.datetime64[s]` accepts `YYYY-MM-DD`, ISO datetimes
  and ISO datetimes with an offset. Naive values are treated as UTC (documented). Values with an
  offset are converted to UTC.
- `to_iso(t) -> "YYYY-MM-DDTHH:MM:SSZ"`.
- Every range is half-open: `[from, to)`.

### 3.2 Candles (`fxbt.candles.Candles`)

```python
@dataclass(frozen=True)
class Candles:
    time: np.ndarray      # datetime64[s], UTC, strictly increasing
    open: np.ndarray      # float64
    high: np.ndarray      # float64
    low: np.ndarray       # float64
    close: np.ndarray     # float64
    volume: np.ndarray    # int64 (OANDA tick volume)
    instrument: str       # e.g. "EUR_USD"
    granularity: str      # e.g. "H1"
    def __len__(self) -> int
    def __getitem__(self, s: slice) -> "Candles"      # views, not copies; only slices are supported
```

- Construction validates:
  - all arrays have the same length
  - dtypes are right (converted when safe)
  - `time` is strictly increasing
  - prices have no NaN or inf
  - `low <= min(open, close)` and `high >= max(open, close)`
  - `volume >= 0`
- On failure it raises `ValueError` naming the column and the first bad index.
- All arrays are set read-only (`flags.writeable = False`), so an algorithm cannot change the
  shared data.
- Only complete candles ever become a `Candles` object. Incomplete OANDA candles are dropped at
  fetch time and never cached.

### 3.3 Pip size (`fxbt.instruments`)

- `pip_size_from_location(pip_location: int) -> float` returns `10.0 ** pip_location`, so -4 gives
  0.0001 and -2 gives 0.01.
- `fallback_pip_size(instrument) -> float` returns 0.01 if the quote currency (after `_`) is
  `JPY`, and 0.0001 otherwise. Instrument names must match `^[A-Z0-9]{2,10}_[A-Z0-9]{2,10}$`.
- `resolve_pip_size(instrument, cache_dir=None) -> tuple[float, str]` returns
  `(size, "oanda" | "fallback")`. It uses `pipLocation` from `<cache>/oanda/instruments.json` when
  present, and the fallback otherwise. Run metadata records both values.

### 3.4 Signals and the Algorithm contract (`fxbt.signals`, `fxbt.algorithm`)

```python
class Signals:
    NONE, LONG, SHORT, CLOSE = 0, 1, -1, 2
    action: np.ndarray   # int8, len n, values in {0, 1, -1, 2}
    size: np.ndarray     # float64, len n; used only where action is LONG or SHORT; default 1.0

    def __init__(self, action, size=None)  # validates; size None -> ones
    @classmethod
    def from_masks(cls, n, long_entry=None, short_entry=None, exit=None, size=None) -> "Signals"
```

`from_masks` precedence:

- `long_entry & short_entry` on the same index raises `ValueError`.
- An entry beats `exit` on the same index. A reversal already closes the old position.
- `size` may be a scalar or an array. Where an entry is set it must be finite and > 0, otherwise
  `ValueError`.

Algorithm, **vectorized form (preferred, used by all three examples):**

```python
class SmaCross:                      # subclassing fxbt.Algorithm is optional
    name = "sma_cross"               # optional; default is the snake_case class name
    def __init__(self, fast: int = 10, slow: int = 30): ...
    def signals(self, candles: Candles) -> Signals: ...
```

Algorithm, **per-candle form (convenience, slower):**

```python
class MyAlgo(fxbt.Algorithm):
    def reset(self) -> None: ...                         # optional; called once before each run
    def on_candle(self, i: int, candles: Candles):       # candles is the prefix view candles[: i + 1]
        return None | Signals.LONG | Signals.SHORT | Signals.CLOSE | (action, size)
```

Rules:

- `fxbt.algorithm.compute_signals(algo, candles) -> Signals` calls `signals` if the class has it,
  and otherwise loops `on_candle` over prefix views. If the class has neither, it raises
  `TypeError`.
- The result must have length `len(candles)`, otherwise `ValueError` naming the algorithm.
- Constructor arguments are the parameters. Run configs pass them as keyword arguments. An unknown
  parameter is a config error that lists the valid names, which come from `inspect.signature`.
- **No lookahead:** `signals(candles)[: i+1]` may depend only on `candles[: i+1]`. The engine makes
  sure a signal at `i` fills at `open[i+1]`. A vectorized algorithm *can* still cheat (for example
  with `np.roll(x, -1)`), so `fxbt.testing.assert_no_lookahead(algo, candles, cuts=...)` checks it:
  it recomputes the signals on several prefixes and asserts they equal the full-series signals up
  to each cut. Every example's tests call it, and the tutorial recommends it.

### 3.5 Fill and accounting rules (`fxbt.engine`)

`backtest(algo, candles, *, spread_pips=0.0, pip_size=None) -> BacktestResult` is
`compute_signals` followed by `backtest_signals(signals, candles, spread_pips=..., pip_size=...)`.
When `pip_size` is `None`, `fallback_pip_size(candles.instrument)` is used.

1. A signal at index `i` fills at `open[i+1]`. A signal on the last candle (`n-1`) cannot fill. It
   is ignored and recorded as `result.ignored_last_signal = True`.
2. Let `E` be the indices `i < n-1` where the action is not NONE, in order. State after each event:
   LONG → +1, SHORT → -1, CLOSE → 0. The state starts at 0. The state is *absolute*, so LONG while
   already long changes nothing (no pyramiding, and the size stays the one from the original
   entry), and CLOSE while flat changes nothing.
3. A trade **opens** at event k when `s_k != 0` and `s_k != s_{k-1}`:
   - `entry_index = E[k]+1`
   - `entry_price = open[E[k]+1]`
   - `size = signals.size[E[k]]`
   - `direction = s_k`
4. A trade **closes** at event k when `s_{k-1} != 0` and `s_k != s_{k-1}`:
   - `exit_index = E[k]+1` and `exit_price = open[E[k]+1]`
   - `exit_reason = "reverse"` if `s_k == -s_{k-1}`, otherwise `"signal"`
   - On a reversal the new trade opens at the same index and price.
5. If the final state is not 0, the open trade closes at `close[n-1]`:
   - `exit_index = n-1`
   - `exit_reason = "end_of_data"`
   - `end_of_data = True`
6. Per trade:
   - `pips = direction × (exit_price − entry_price) / pip_size`
   - `gross_pips = pips × size`
   - `spread_cost_pips = spread_pips × size`
   - `net_pips = gross_pips − spread_cost_pips`
   - `cum_pips` = the running sum of `net_pips` in exit order.
7. There is no Python loop over candles or events: everything uses `np.flatnonzero`, fancy
   indexing and `cumsum`.

`Trades` is a struct of numpy arrays with:

- `direction` (int8)
- `size`
- `signal_index`, `entry_index`, `entry_price`
- `exit_signal_index` (-1 for end of data), `exit_index`, `exit_price`
- `exit_reason` (str array)
- `pips`, `gross_pips`, `spread_cost_pips`, `net_pips`, `cum_pips`
- `end_of_data` (bool)

`BacktestResult` holds `candles`, `trades`, `pip_size`, `spread_pips` and `ignored_last_signal`.

Hand-computed reference cases (T4 tests at least these; the prices are chosen so that using the
wrong price gives a different number):

| Case | Setup | Expected |
|---|---|---|
| Long, next-open fill | EUR_USD, opens `1.1000, 1.1010, 1.1020, 1.1030, 1.1040`, closes = opens + 0.0005; LONG@0, CLOSE@2 | entry 1.1010 (idx 1), exit 1.1030 (idx 3), **+20.0** pips |
| Short | same candles; SHORT@0, CLOSE@2 | **−20.0** |
| Multiplier and spread | LONG@0 size 2, CLOSE@2, spread 1.5 | gross 40.0, cost 3.0, net **37.0** |
| JPY pip | USD_JPY, opens `150.00, 150.10, 149.80, 149.60`; SHORT@0, CLOSE@2 | entry 150.10, exit 149.60, **+50.0** |
| Reversal | EUR_USD as above; LONG@0, SHORT@2 | T1 long 1.1010→1.1030 +20 `reverse`; T2 short entry 1.1030 at idx 3, closed at end of data at close[4] = 1.1045, **−15.0**, `end_of_data=True` |
| Last-bar signal | LONG@4 (last index) | no trades, `ignored_last_signal=True` |
| Redundant signals | LONG@0 size 1, LONG@1 size 3, CLOSE@2 | one trade, size 1 |
| No lookahead | change `open[i]`, `close[i]` and `high/low[i]` of the signal bar | the result depends only on `open[i+1]` |

### 3.6 Stats and equity curve (`fxbt.stats`)

`compute_stats(result) -> dict` uses exactly these keys, with null where noted:

- Counts and totals:
  - `candles` (int)
  - `trades` (int)
  - `long_trades`, `short_trades`
  - `wins` (net > 0), `losses` (net < 0), `breakeven` (net == 0)
  - `total_pips` (sum of net)
- Averages and ratios:
  - `win_rate` = wins / trades, from 0 to 1; null if there are no trades
  - `avg_win` = mean net of the wins; null if there are none
  - `avg_loss` = mean net of the losses, a negative number; null if there are none
  - `profit_factor` = sum of wins / |sum of losses|; null if there are no losses
- Extremes:
  - `max_drawdown_pips` = the largest drop from a running peak, ≥ 0, on the curve `[0, cum_pips...]`
  - `best_trade`, `worst_trade` (net; null if there are no trades)
- Metadata:
  - `end_of_data_closes`
  - `first_time`, `last_time` (ISO)
  - `ignored_last_signal`

`equity_curve(result) -> (time: datetime64[s] array, cum_pips: float64 array)`:

- It has one point at `time[0]` with value 0, one point at each trade's exit time, and a final
  point at `time[n-1]` (the last value carried forward).
- It is realized-only (D8).

### 3.7 Data layout and cache (`fxbt.cache`)

```
<cache_dir>/                         # default ./.fxbt/cache; override with --cache-dir, config cache_dir or FXBT_CACHE_DIR
  oanda/
    instruments.json                 # {"schema": 1, "instruments": {"EUR_USD": {"pipLocation": -4, "displayPrecision": 5, "type": "CURRENCY"}, ...}}
    <INSTRUMENT>/<GRANULARITY>/
      coverage.json                  # {"schema": 1, "instrument", "granularity", "price": "M",
                                     #  "alignment": {"dailyAlignment": 17, "alignmentTimezone": "America/New_York", "weeklyAlignment": "Friday"},
                                     #  "intervals": [[from_epoch_s, to_epoch_s], ...]}   (sorted, merged, half-open)
      <YYYY>.npz                     # time int64 epoch s, open/high/low/close float64, volume int64; UTC year of the candle time
```

- `missing_intervals(cache_dir, instrument, granularity, start, end) -> list[(start, end)]`
  returns `[start, end)` minus the covered intervals.
- `store(cache_dir, instrument, granularity, candles, covered=(start, end))` works like this:
  - It merges into the affected year shards: union by time, then sort.
  - If an existing candle and a new one have the same time but different values, the **existing
    one is kept** and a warning with the count is logged.
  - It writes each shard with temp file + `os.replace`, then writes `coverage.json` the same way.
    The coverage is written last, so a crash never claims coverage that is not on disk.
- `load_candles(cache_dir, instrument, granularity, start, end) -> Candles` loads the overlapping
  shards and slices with `searchsorted`. If any part of `[start, end)` is not covered, it raises
  `CacheMiss`, which lists the missing intervals.
- `np.load(..., allow_pickle=False)` is always used.
- The cache never contains a token or an account ID (tested).

### 3.8 OANDA access (`fxbt.oanda`)

Host, endpoints and requests:

- **Host:** `DEMO_BASE_URL = "https://api-fxpractice.oanda.com"` is a constant.
- **Host setting:** the config key `oanda_url` and the env var `OANDA_API_URL` exist only so that a
  wrong value fails loudly. Before any request:
  - the demo URL is accepted (scheme `https`, host `api-fxpractice.oanda.com`, no path)
  - `api-fxtrade.oanda.com` or `stream-fxtrade.oanda.com` raise `LiveHostRefused`, with the message
    "fx-backtester only supports the OANDA demo (fxpractice) API; the live host … is refused"
  - any other value raises `UnsupportedHost`
  - The CLI exits with 2. No option, flag or env var enables any other host.
- **Request-time guard:** the client checks every outgoing request before it is sent:
  - The scheme must be `https` and the host must be `api-fxpractice.oanda.com`.
  - The method must be `GET`.
  - The path must match one of:
    - `/v3/instruments/{INSTRUMENT}/candles`
    - `/v3/accounts`
    - `/v3/accounts/{id}/instruments`
  - Anything else raises before it is sent.
  - `follow_redirects=False`. A 3xx response is an error.
- **Token:** read from `OANDA_API_TOKEN`. If that is unset, it is read from `./.env`:
  - `.env` lines are `KEY=VALUE`, with an optional `export ` prefix and optional quotes. Only
    `OANDA_API_TOKEN` and `OANDA_ACCOUNT_ID` are read.
  - The token is held in `Secret`: `repr` and `str` give `Secret('***')`, and `.reveal()` is used
    only to build the `Authorization: Bearer` header.
  - The `fxbt` logger has a redaction filter that replaces any registered secret with `***`.
  - Error messages are built from the method, path and status only, never headers.
  - A missing token gives the error "OANDA_API_TOKEN is not set (environment or .env)" with exit 2.
    No network call is made.
- **Headers:** `Authorization`, `Accept-Datetime-Format: RFC3339`, and `User-Agent: fxbt/<version>`.
- **Timeouts and rate:** connect 10 s and read 30 s. A client-side throttle allows at most 20
  requests per second (OANDA's limit is 120 per second).

Retries:

- Retried: 429 (honoring `Retry-After`, capped at 60 s), 500, 502, 503, 504, and
  `httpx.TransportError` (timeouts, connection errors).
- Backoff: up to 5 attempts, starting at 0.5 s and doubling, with a maximum of 8 s. Jitter comes
  from an injectable RNG, and sleep and clock are injectable, so tests are deterministic and
  instant.
- Not retried: 400, 401, 403 and 404 fail with a clear message. For 401: "OANDA rejected the token
  (is it a demo/practice token?)".

Candle pagination (`fetcher.fetch_candles`):

- Request: `GET /v3/instruments/{I}/candles` with:
  - `price=M`, `granularity=G`
  - `from=<cursor RFC3339>`, `count=5000`
  - `includeFirst=true` on the first page and `false` after that
  - `dailyAlignment=17`, `alignmentTimezone=America/New_York`, `weeklyAlignment=Friday`, always
    sent explicitly
- It does **not** send `from` + `to` + `count` together (OANDA rejects that).
- The cursor is the last returned candle's time.
- Pagination stops when:
  - the page is empty
  - the page has fewer than 5000 candles
  - the last candle time is ≥ `to`
  - the page bound `ceil(estimated_candles / 5000) + 2` is reached; this raises `PaginationError`
    and never loops forever
- Candles at times ≥ `to` are dropped.
- Incomplete candles (`complete=false`) are dropped and never cached.
- Duplicates (by time) are removed.
- `to` is clamped to the fetch time (injectable clock).
- Recorded coverage end is the earliest of:
  - the requested `to`
  - the fetch time
  - the time of the first incomplete candle seen
- **Only missing ranges are fetched.** `fxbt fetch` and `fxbt run` call `missing_intervals` and
  fetch just those. A fully covered request makes **zero** HTTP calls.

Pip location:

- For instruments without an entry in `instruments.json`, the fetcher calls
  `GET /v3/accounts/{id}/instruments?instruments=A,B`.
- The account ID comes from `OANDA_ACCOUNT_ID`. If that is unset, the first ID from
  `GET /v3/accounts` is used.
- If this lookup fails, the fetch still succeeds. A warning is logged, and runs use the fallback
  pip size with `pip_source="fallback"`.

### 3.9 Python API (`fxbt/__init__.py`, written once in T1)

The names are resolved lazily through a module `__getattr__` that maps each name to its module, so
the names that later tasks add never require editing `__init__.py`:

| Name | Module |
|---|---|
| `Candles` | candles |
| `Signals` | signals |
| `Algorithm`, `compute_signals` | algorithm |
| `backtest`, `backtest_signals`, `BacktestResult` | engine |
| `compute_stats`, `equity_curve` | stats |
| `synthetic_candles` | synthetic |
| `pip_size`, as `resolve_pip_size` | instruments |
| `load_candles` | cache |
| `fetch` | oanda.fetcher |
| `load_config`, `RunConfig` | config |
| `run_batch` | batch |
| `assert_no_lookahead` | testing |

`fxbt.indicators` is a public module as well. T20 tests that every name resolves.

### 3.10 Run config format (`fxbt.config`)

The file is YAML (`.yaml`/`.yml`) or JSON (`.json`). Unknown keys are errors. Errors name the field
path, for example `algorithms[1].params.fsat: unknown parameter for sma_cross (valid: fast, slow)`.

```yaml
name: majors-h1-m15          # optional; used in the output directory name
data:
  source: oanda              # oanda | synthetic
  # synthetic only:
  # seed: 42
cache_dir: .fxbt/cache       # optional
algos_dir: algos             # optional; user algorithms folder (default ./algos)
out_dir: reports             # optional
workers: 4                   # optional; default min(4, os.cpu_count())
spread_pips: 0.0             # optional; a number, or a mapping {EUR_USD: 1.2, default: 0.8}
algorithms:
  - name: sma_cross
    params: {fast: 10, slow: 30}
  - name: donchian_atr
    params: {period: 20}
    spread_pips: 1.0          # optional per-algorithm override (same forms as above)
instruments: [EUR_USD, USD_JPY]
granularities: [H1, M15]
ranges:
  - {from: 2024-01-01, to: 2024-07-01}
```

- Runs are the cartesian product algorithms × instruments × granularities × ranges, in that
  nested order. Each run's spread is the algorithm override if set, otherwise the top-level value.
  A mapping is looked up by instrument, then `default`, then 0.
- `from < to` is required.
- **CLI flags form**, which maps to the same `RunConfig`:

  ```
  fxbt run --algo sma_cross --param fast=10 --param slow=30 -i EUR_USD -i USD_JPY -g H1 -g M15 \
           --from 2024-01-01 --to 2024-07-01 [--spread 0.8] [--synthetic --seed 42]
  ```

  `--param` values are parsed as YAML scalars. A config file and flags cannot both be given;
  that is a usage error with exit 2.
- **Synthetic source:** a run with `source: synthetic` generates candles over
  `[from, to)` at the granularity.
  - The seed is `seed` plus a stable hash (crc32) of `instrument|granularity|from`.
  - The start price is 150 for JPY-quoted pairs and 1.1 otherwise.
  - Pip size is the fallback.

### 3.11 CLI (`fxbt`)

Commands:

- `fxbt --version`
- `fxbt fetch (--config FILE | -i INSTR... -g GRAN... --from D [--to D]) [--cache-dir DIR] [-v]`
  - `--to` defaults to now.
  - It prints one line per dataset: pages, new candles, and covered ranges.
  - `--config` fetches every OANDA dataset in that run config.
- `fxbt run (CONFIG | flags…) [--workers N] [--out DIR] [--overwrite] [--offline] [--cache-dir DIR] [-v]`
  - For the `oanda` source it first fetches any missing coverage in the parent. With `--offline`,
    missing coverage is an error that lists the ranges instead.
  - It prints the batch directory and a short summary table.
  - The output directory defaults to `<out_dir>/<UTC YYYYmmddTHHMMSSZ>-<name>`. An existing
    non-empty `--out` is refused unless `--overwrite` is given.
- `fxbt list-algos [--algos-dir DIR]`
  - It prints a table of name, source (`builtin` or file path), parameters with defaults, and the
    first docstring line.

Behavior shared by all commands:

- Exit codes:
  - 0: success
  - 1: runtime failure (network or HTTP error after retries, or one or more runs failed)
  - 2: usage, config or safety error (bad config, missing token, live or other host)
- Logs go to stderr. Reports and paths go to stdout.

Algorithm discovery (`fxbt.discovery`):

- Built-ins come from the modules in `fxbt.examples`. User algorithms come from `<algos_dir>/*.py`.
  Files starting with `_` are skipped. Each file is imported by path under a private module name.
- A class counts as an algorithm when it is defined in that module (`cls.__module__` matches), its
  name does not start with `_`, and it has a callable `signals` or `on_candle`.
- The registry name is `cls.name` if set, otherwise the snake_case class name.
- A duplicate name, including a user algorithm reusing a built-in's name, is an error that names
  both sources. An import error in a user file is reported with its path, and the other
  algorithms still list.
- Each `RunSpec` carries the source file path, so `spawn` workers re-import the algorithm by path.

### 3.12 Batch execution (`fxbt.batch`)

- `plan(config) -> list[RunSpec]`. A `RunSpec` is a frozen, picklable dataclass with:
  - `run_id`, `algo_name`, `algo_source`, `params`
  - `instrument`, `granularity`, `start`, `end`, `spread_pips`
  - `data_source`, `seed`, `cache_dir`
- `run_id` is `"{index:03d}-{algo}-{instrument}-{granularity}-{YYYYMMDD}-{YYYYMMDD}"`, where the
  index is the run's position in plan order. That keeps it unique and deterministic.
- `run_batch(config, out_dir, workers=None, offline=False, transport=None) -> BatchResult`:
  - Coverage is checked and fetched in the parent.
  - With workers > 1, runs go to `ProcessPoolExecutor(max_workers=w, mp_context=get_context("spawn"))`.
    `workers=1` runs in-process, which makes debugging and coverage easier.
  - The worker loads candles, runs the algorithm, computes stats and writes its run report. It
    returns a summary row.
  - A failing run is recorded with `status="error"` and its message. The traceback goes to
    `runs/<run_id>/error.txt`. The other runs continue, and the batch exits with code 1.
  - Summary rows are always in plan order, whatever order the runs complete in.

### 3.13 Report formats (`fxbt.report`)

```
<batch_dir>/
  batch.json        # {"schema": "fxbt.batch/1", "created", "fxbt_version", "config": <normalized config>, "runs": <same rows as summary.json>}
  summary.csv       # one row per run (columns below)
  summary.json      # {"schema": "fxbt.summary/1", "rows": [...]}  (same values as the CSV)
  summary.html      # self-contained sortable table (inline JS); each row links to runs/<run_id>/report.html
  runs/<run_id>/
    run.json        # {"schema": "fxbt.run/1", "meta": {...}, "params": {...}, "stats": {...}, "trades": [...]}
    trades.csv
    equity.csv      # time,cum_pips
    report.html     # self-contained: meta, params, stats table, inline SVG equity chart, trade table (first 500 rows + "N more in trades.csv")
```

- **`meta`:**
  - `run_id`, `algo`, `instrument`, `granularity`
  - `from`, `to`, `data_source`
  - `pip_size`, `pip_source`, `spread_pips`
  - `candles`, `first_time`, `last_time`, `fxbt_version`
- **`trades.csv` columns, in order:**
  - `trade_id`, `direction` (long/short), `size`
  - `signal_time`, `entry_index`, `entry_time`, `entry_price`
  - `exit_signal_time` (empty for end of data), `exit_index`, `exit_time`, `exit_price`
  - `exit_reason`, `end_of_data`
  - `pips`, `gross_pips`, `spread_cost_pips`, `net_pips`, `cum_pips`
- **`summary.csv` columns, in order:**
  - `run_id`, `status`, `error`
  - `algo`, `params` (compact JSON)
  - `instrument`, `granularity`, `from`, `to`, `spread_pips`
  - `candles`, `trades`, `total_pips`, `win_rate`, `profit_factor`, `max_drawdown_pips`
  - `avg_win`, `avg_loss`, `best_trade`, `worst_trade`, `end_of_data_closes`
  - `report` (relative path)
- **Number formatting:**
  - Pip values and prices are rounded once with `round(x, 6)` before serialization, so float noise
    such as 19.999999998 does not appear.
  - CSV and JSON are written from the *same* rounded values, and null is written as an empty CSV
    cell. "CSV and JSON match" is tested by parsing both and comparing them field by field.
  - HTML shows pips to 1 decimal, prices to the instrument's display precision (5 by default,
    3 for JPY), and `win_rate` as a percentage. `profit_factor` null is shown as "∞" when there
    are wins and "n/a" when there are not.
- **HTML rules:**
  - No external resources: no `src=`/`href=` to http(s), no `<link>` stylesheets, no CDN.
  - CSS and JS are inline, so the file works offline from `file://`.
  - The SVG is a step line of `cum_pips` over time, with a zero line, min and max y labels, and 5
    time ticks.
  - If the curve has more than 4000 points, it is decimated with per-bucket min and max for the
    chart only (the CSV keeps every point).
  - All interpolated strings are HTML-escaped.

---

## 4. Testing rules (all tasks)

- **Offline and deterministic.**
  - `tests/conftest.py` (T1) has an autouse fixture that makes `socket.socket.connect`,
    `socket.create_connection` and `socket.getaddrinfo` raise for anything except loopback, and a
    meta-test proves it.
  - HTTP tests use `httpx.MockTransport` through an injectable `transport=` parameter. There is no
    production override for the base URL.
  - Time comes from an injectable clock. Sleep is an injectable spy.
  - RNG uses seeded `numpy.random.default_rng`.
- **No real token anywhere.** Tests use the canary `fxbt-test-CANARY-0123456789abcdef`. No real
  token or account ID is ever committed. `tests/test_repo_hygiene.py` (T1) checks:
  - `.env` is git-ignored
  - no tracked file is named `.env`
  - no tracked file contains a 65-character OANDA-token-shaped string (`[0-9a-f]{32}-[0-9a-f]{32}`)
- **OANDA fixtures** in `tests/fixtures/oanda/*.json` are hand-built from the documented v20
  response shapes: candles with `mid {o,h,l,c}` strings, `complete`, `volume`, and RFC3339 `time`
  with nanoseconds.
- **Process tests** use `subprocess` and `tmp_path`, never the repo's own `.fxbt/` or `reports/`.
- The performance test (T8) runs in the normal suite. It has the marker `perf`, so it can be
  deselected locally with `-m "not perf"`.

Standard verification commands (after T1):

```
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -q
```

---

## 5. Risks and open questions for the owner

None of these block the plan. Each one states the choice taken, which the owner can overturn
later.

- **R1 Spread × multiplier.** The plan charges `spread_pips × size` per trade (D7). The spec only
  says the spread is "subtracted at close". If the spread should be a flat cost regardless of
  size, that is a one-line change in T4 plus its hand-computed tests.
- **R2 Realized-only equity and drawdown** (D8). There is no mark-to-market of open positions, so
  the drawdown inside a long-running trade is not visible. A per-candle mark-to-market curve could
  be a v2 option.
- **R3 Extra read-only endpoint.** Reading `pipLocation` needs an account ID, so when
  `OANDA_ACCOUNT_ID` is unset the client also calls `GET /v3/accounts`. The spec lists "candles and
  instrument info" only. This is read-only and allowlisted. If the owner prefers, it can be
  removed so that `OANDA_ACCOUNT_ID` is required for `pipLocation`, falling back otherwise.
- **R4 Lookahead in vectorized algorithms** cannot be prevented by the engine, only detected. The
  next-open fill rule plus `assert_no_lookahead` in the tests and the tutorial is the mitigation.
- **R5 Same-candle conflicts.** An entry beats an exit on the same candle. Long and short entries
  on the same candle are an error. A signal on the last candle is ignored and flagged.
- **R6 Performance on CI runners.** The 5 s budget is for the dev machine. The expected time for a
  vectorized SMA plus the engine on 1M candles is well under 1 s, so the same assert runs in CI. If
  CI ever becomes flaky, the CI threshold can be relaxed with an env var, while the dev-machine
  number stays recorded in `docs/BENCHMARK.md`.
- **R7 Daily and weekly candle alignment** is fixed at OANDA's defaults (17:00 New York, weeks
  starting Friday) and recorded in `coverage.json`. Making it configurable is v2.
- **R8 Dependency pinning.** Runtime deps use ranges, and dev tools are pinned exactly. There is
  no hash lockfile, for simplicity. A pip-tools hash lock can be added later if supply-chain
  hardening is wanted.
- **R9 CI bootstrap.** This plan PR has no CI, because CI does not exist yet. See §7.1.
- **R10 Branch protection** requiring the `ci` check is a repository setting. Only the owner can
  change it, and the team does not touch it.
- **R11 Cache conflicts.** If OANDA ever returns different values for a candle that is already
  cached, the cached value is kept and a warning is logged, so runs stay reproducible. Deleting the
  cache directory forces a refetch.
- **R12 Volume is OANDA tick volume** (the number of price updates), not traded volume. The volume
  confirmation in T17 compares tick volume to its own recent average. That is the standard usage
  for OTC FX.

---

## 6. Acceptance-criteria traceability

| SPEC AC | Covered by | How it is verified |
|---|---|---|
| 1 `pip install -e .` on 3.11+, README setup/token/5-min quickstart | T1 (install, CI on 3.11 and 3.13), T20 (README) | CI install step; T20 test runs the README quickstart commands on synthetic data |
| 2 `fxbt fetch` with pagination, retry, cache reuse, mocked HTTP | T10, T11, T12 | MockTransport tests: multi-page, 429/5xx retry, second fetch makes 0 requests |
| 3 Live host rejected; token never in logs, output or files | T10 (host, token, redaction), T12 and T15 (end-to-end canary scan) | Tests with a live URL, a canary token in logs, stdout, stderr, cache and reports |
| 4 New algorithm in ≤ ~20 lines in `algos/` plus tutorial | T13 (discovery), T18 (tutorial) | The test extracts the tutorial code block (≤ 20 lines), drops it in a temp `algos/`, and runs list-algos and run |
| 5 `fxbt run` on ≥ 2 instruments × 2 granularities × 1 algorithm → per-run reports + summary | T14, T15 | E2E test with an OANDA source (cache pre-filled through the mocked fetch) and with a synthetic source |
| 6 Accounting correct on hand-computed cases | T4 (+T5 stats) | The table in §3.5, plus the stats cases in T5 |
| 7 Offline HTML with cumulative pips + stats; CSV and JSON match | T9, T15 (summary) | Tests: no external refs, SVG present, stats values present, CSV equals JSON |
| 8 1M synthetic candles < 5 s (excluding reports), recorded | T8 | `tests/perf/test_benchmark.py` plus `scripts/benchmark.py`, with the result in `docs/BENCHMARK.md` |
| 9 3 examples end to end on synthetic data in CI, non-empty reports | T15 (sma_cross E2E), T16, T17 | E2E test in each example task |
| 10 CI runs tests and lint on every PR | T1 | `gh pr checks` shows `lint`, `test (3.11)`, `test (3.13)`, `ci` |
| 11 Owner smoke-test script with a demo token (not in CI) | T19 | Offline tests of the script with MockTransport; the owner runs it manually |
| Owner addition: an example uses volume | T17 | Tests where the same prices with different volume give different signals |

---

## 7. Delivery process

- Each task goes through: **developer** on a task branch from current `main` → **tester**, who
  writes `docs/tasks/<implementation-card-id>/TEST_REPORT.md` with the commands run, the results,
  an AC checklist and an offline-only confirmation → **reviewer** → **architect assessment**.
  Accepted tasks with green CI merge automatically.
- At most **two** implementation lanes run at once (16 GB RAM). The only pairs the plan allows to
  run in parallel are listed in §8.1. Their files do not overlap.
- Each PR's description says what changed and how to verify it. Developers do not edit
  `docs/PLAN.md`. Plan changes go through the architect.
- Every task's tests must pass offline. No task may add a real token, account ID or network call
  to CI.

### 7.1 CI bootstrap (T1)

The rule "merges require green CI" cannot apply to this docs-only plan PR, because CI does not
exist until T1 adds it. The plan uses the same sequencing as the team's previous project:

1. T1 is implemented **on this plan branch, `plan/mvp`**. The plan PR's head then contains
   `docs/PLAN.md` plus T1, and T1's workflow runs on that PR.
2. T1 must not change `docs/PLAN.md`.
3. T1 goes through the full lane: developer → tester → reviewer → architect.
4. The plan PR merges only when T1 is accepted and the checks are green on the exact head commit.
5. Every later task starts from merged `main`.

If the orchestrator prefers to merge this docs-only PR first, T1 can instead branch from `main`.
Everything else stays the same, but that PR would merge without any CI check.

---

## 8. Ordered task list

Notation: **Deps** lists tasks that must be *merged* first.

### 8.1 Lanes and allowed parallelism

```
T1 → T2 ─┬─ Lane A: T3 → T4 → T5 → T6 → T7 → T8 → T9
         └─ Lane B: T10 → T11 → T12 → T13 (needs T7) → T14
                    then T15 (needs T9, T12, T14) → T16 ‖ T17 → T18 ‖ T19 → T20
```

Allowed parallel pairs (their files do not overlap):

- any Lane A task with any Lane B task
- T16 with T17
- T18 with T19

Everything else is sequential.

---

### T1 — Project scaffolding and CI
- **Goal:** an installable empty package with tests, lint and CI, which every later task builds on.
- **Build:**
  - **Packaging:**
    - `pyproject.toml`:
      - setuptools, src layout, package `fxbt`, `requires-python = ">=3.11"`
      - runtime deps `numpy>=1.26`, `httpx>=0.27,<1`, `PyYAML>=6`
      - extra `dev` = exact pins of `pytest` and `ruff`
      - console script `fxbt = "fxbt.cli:main"`
      - ruff config (line length 100, rules E,F,I,B,UP)
      - pytest config: `testpaths=["tests"]`, marker `perf`, `addopts = "-ra --import-mode=importlib"`
        (test folders have no `__init__.py`; test file basenames must still be unique)
    - `.gitignore`: `.env`, `.venv/`, `.fxbt/`, `reports/`, `__pycache__/`, `*.egg-info/`,
      `.pytest_cache/`, `.ruff_cache/`
  - **Package code:**
    - `src/fxbt/__init__.py`: `__version__ = "0.1.0"` plus the lazy public API exactly as in §3.9
    - `__main__.py`
    - `cli.py`: argparse root with `--version`, subcommands `fetch`, `run` and `list-algos`
      dispatched to `fxbt.commands.<name>.main(args)`, and `main(argv=None) -> int`
    - `commands/{__init__,fetch,run,list_algos}.py`: stubs that print "not implemented yet" to
      stderr and return 2
  - **Tests:**
    - `tests/conftest.py`: the offline network guard (§4)
    - `tests/test_offline_guard.py`: a meta-test showing a real socket connect fails
    - `tests/test_smoke.py`: import, version, and `fxbt --version` through subprocess
    - `tests/test_repo_hygiene.py` (§4)
  - **CI:** `.github/workflows/ci.yml`:
    - Runs `on: pull_request` and `push` to `main`. `permissions: contents: read`.
      `actions/checkout` uses `persist-credentials: false`.
    - Jobs:
      - `lint`: ubuntu-latest, Python 3.11, `ruff check .` and `ruff format --check .`
      - `test`: ubuntu-latest, matrix `python-version: ["3.11", "3.13"]`, job name
        `test (${{ matrix.python-version }})`, runs `pip install -e ".[dev]"` then `pytest -q`
      - `ci`: aggregator, `needs: [lint, test]`, `if: always()`, fails unless both succeeded.
        This is the stable check name for branch protection.
  - **Docs:** `README.md` skeleton: what the tool is, the dev setup commands from §4, and
    placeholders for the quickstart (filled in by T20).
- **Acceptance:**
  - `pip install -e ".[dev]"` works on 3.11 and 3.13.
  - `fxbt --version` prints `0.1.0`.
  - `fxbt fetch` exits 2 with "not implemented yet".
  - `ruff check`, `ruff format --check` and `pytest` pass.
  - The guard meta-test passes.
  - CI runs on the PR and the checks `lint`, `test (3.11)`, `test (3.13)` and `ci` are green on
    the head commit.
- **Files:** as listed above.
- **Deps:** none. It is implemented on `plan/mvp` (§7.1).

### T2 — Core data types: time, Candles, pip size, synthetic data
- **Goal:** the shared data foundation used by both lanes.
- **Build:**
  - `timeutil.py` (§3.1), `candles.py` (§3.2), `instruments.py` (§3.3)
  - `synthetic.py`: `synthetic_candles(n=None, *, start, end=None, granularity="M1",
    instrument="EUR_USD", seed=0, start_price=None) -> Candles`.
    - Exactly one of `n` or `end` must be given.
    - Prices are a seeded random walk in log space, with slowly changing drift regimes so trend
      and mean-reversion algorithms both trade.
    - `open[i] == close[i-1]`, and high and low enclose open and close.
    - Volume is a positive int64 series: a seeded baseline with random spikes several times
      larger, and spikes are more likely on large-range candles.
    - Times are evenly spaced (no weekend gaps).
    - Generating 1M candles takes under 1 s.
- **Acceptance:**
  - Unit tests cover parsing (date, naive, offset), the granularity table and the invalid-value
    error, `Candles` validation for each failure with the column and index in the message, the
    read-only arrays, slicing that returns views, and pip sizes (EUR_USD 0.0001, USD_JPY 0.01,
    EUR_JPY 0.01, `pipLocation` -4 and -2).
  - The synthetic generator is deterministic: the same seed gives byte-identical arrays, and a
    different seed gives different ones.
  - The OHLC invariants hold on 1M candles.
  - Volume is not constant.
- **Files:** `src/fxbt/{timeutil,candles,instruments,synthetic}.py`,
  `tests/test_{timeutil,candles,instruments,synthetic}.py`
- **Deps:** T1.

### T3 — Signals and the Algorithm contract
- **Goal:** the user-facing algorithm contract, with no-lookahead tooling.
- **Build:**
  - `signals.py` (§3.4)
  - `algorithm.py`: an optional `Algorithm` base class and `compute_signals()` with the
    `on_candle` adapter (prefix views, `reset()` hook, return-value normalization)
  - `testing.py`: `assert_no_lookahead(algo, candles, cuts=None)`, with default cuts at 25%, 50%
    and 75% of the length plus `n-2`
- **Acceptance:**
  - `from_masks` follows the precedence rules: an entry beats an exit; long + short raises.
  - Bad sizes raise.
  - Wrong length or dtype raise errors that name the algorithm.
  - A duck-typed class without a base class works.
  - The `on_candle` form gives the same signals as an equivalent vectorized class on synthetic
    data.
  - `on_candle` only ever sees `len(candles) == i+1`.
  - `assert_no_lookahead` passes for an honest algorithm and fails for one using
    `np.roll(close, -1)`.
- **Files:** `src/fxbt/{signals,algorithm,testing}.py`, `tests/test_{signals,algorithm,testing}.py`
- **Deps:** T2.

### T4 — Engine: fills and trade accounting (AC6)
- **Goal:** correct, vectorized trade accounting.
- **Build:** `engine.py` per §3.5: `backtest`, `backtest_signals`, `Trades`, `BacktestResult`.
- **Acceptance:**
  - Every hand-computed case in the §3.5 table passes with `pytest.approx(abs=1e-9)`.
  - Extra cases pass: CLOSE while flat; many reversals in a row; an entry on the second-to-last
    candle closed at end of data on the last candle; zero events.
  - A test asserts that no Python-level loop over candles happens. For example, monkeypatch
    `Candles.__getitem__` to fail, and check that a 200k-candle run takes < 0.5 s.
- **Files:** `src/fxbt/engine.py`, `tests/test_engine.py`
- **Deps:** T3.

### T5 — Stats and equity curve
- **Goal:** the summary statistics and the realized equity curve.
- **Build:** `stats.py` per §3.6.
- **Acceptance:**
  - Hand-computed stats for the net trade sequence `[+20, −10, +5, −15, 0]`:
    - total 0; wins 2, losses 2, breakeven 1
    - win_rate 0.4; avg_win 12.5; avg_loss −12.5; profit_factor 1.0
    - max_drawdown 20 (peak 20 → low 0 after −10, +5, −15); best 20; worst −15
  - Edge cases: zero trades (nulls, drawdown 0); all wins (profit_factor null); one trade.
  - The equity curve has its first point at `time[0]` with value 0, one point per exit, and a
    final point at `time[n-1]`.
- **Files:** `src/fxbt/stats.py`, `tests/test_stats.py`
- **Deps:** T4.

### T6 — Indicators
- **Goal:** shared vectorized indicators, so the example tasks never edit a shared file.
- **Build:** `indicators.py`:
  - `sma(x, n)`
  - `rolling_mean_prev(x, n)`: mean of the n values *before* index i
  - `rsi(close, n=14)` (Wilder)
  - `atr(high, low, close, n=14)` (Wilder)
  - `rolling_max_prev(x, n)`, `rolling_min_prev(x, n)`: over the n values before i
  - `cross_above(a, b)`, `cross_below(a, b)`
  - Every function returns float64 arrays of length n, with NaN during warm-up. Pure numpy
    (cumsum or stride tricks), no Python loops except where the Wilder recursion needs one.
    `rsi` and `atr` may use one loop over the series, but must handle 1M values in < 0.5 s;
    otherwise use an exponential-filter formulation.
- **Acceptance:**
  - Each indicator matches a naive reference implementation on random data (to 1e-9) and on a
    small hand-computed case.
  - Warm-up NaN counts are right.
  - No lookahead: the value at i is unchanged when data after i changes.
  - Speed: 1M values in < 0.5 s for each indicator.
- **Files:** `src/fxbt/indicators.py`, `tests/test_indicators.py`
- **Deps:** T5. The code needs only T1, but T6 is scheduled after T5 to keep Lane A sequential.

### T7 — Example 1: SMA crossover
- **Goal:** the first built-in algorithm.
- **Build:** `src/fxbt/examples/__init__.py` and `sma_cross.py`:
  - class `SmaCross`, `name = "sma_cross"`, params `fast=10`, `slow=30` (`fast < slow`, else
    `ValueError`)
  - opens long when fast crosses above slow, opens short when it crosses below, always size 1
- **Acceptance:**
  - On a hand-built series with a known crossover, the signal is at the crossover index, and the
    fill is at the next open.
  - It produces both long and short trades on synthetic data.
  - `assert_no_lookahead` passes.
  - A bad parameter raises.
- **Files:** `src/fxbt/examples/{__init__,sma_cross}.py`, `tests/examples/test_sma_cross.py`
- **Deps:** T6.

### T8 — Performance benchmark (AC8)
- **Goal:** prove and record the 1M-candle performance budget.
- **Build:**
  - `scripts/benchmark.py`:
    - generates 1M synthetic M1 candles (not timed)
    - times `compute_signals(SmaCross())`, `backtest_signals` and `compute_stats` (best of 3
      with `time.perf_counter`)
    - prints JSON with the times, candle count, Python and numpy versions and platform
    - `--record` appends a row to `docs/BENCHMARK.md`
  - `tests/perf/test_benchmark.py` (marker `perf`): the same measurement asserting the total is
    < 5 s (budget overridable with `FXBT_PERF_BUDGET_S`)
- **Acceptance:**
  - The test passes in CI.
  - The tester runs `scripts/benchmark.py --record` on the dev machine (Docker sandbox and/or
    Mac). `docs/BENCHMARK.md` shows the total < 5 s and names the machine.
- **Files:** `scripts/benchmark.py`, `tests/perf/test_benchmark.py`, `docs/BENCHMARK.md`
- **Deps:** T7.

### T9 — Per-run report writer (AC7)
- **Goal:** CSV, JSON and self-contained HTML output for one run.
- **Build:**
  - `report/fmt.py`: rounding, null and display formatting (§3.13)
  - `report/svg.py`: equity step chart with decimation
  - `report/run_report.py`: `write_run_report(run_dir, result, stats, meta, params) -> Path`,
    which writes `run.json`, `trades.csv`, `equity.csv` and `report.html` per §3.13
- **Acceptance:**
  - Parsing `trades.csv` gives exactly `run.json["trades"]`; parsing `equity.csv` matches
    `equity_curve`.
  - The HTML has no `http://` or `https://` in any `src`/`href`, and no `<script src`/`<link`.
  - The HTML contains an `<svg>` with a path and the formatted value of every stats key.
  - It is valid for zero trades: the chart is a flat line and the table is empty.
  - HTML escaping works: an algorithm parameter value `<script>` is shown escaped.
  - A 1M-candle, about 50k-trade run writes a chart of ≤ 4000 points.
- **Files:** `src/fxbt/report/{__init__,fmt,svg,run_report}.py`, `tests/report/test_run_report.py`
- **Deps:** T8.

### T10 — OANDA client: demo host only, token safety, retry (AC3, part of AC2)
- **Goal:** a guarded, read-only HTTP client.
- **Build:**
  - `oanda/secrets.py`: `Secret`, the `.env` loader, `load_token()`, `load_account_id()`, and the
    redaction logging filter
  - `oanda/client.py`:
    - `OandaClient(token, *, base_url=None, transport=None, clock=..., sleep=..., rng=...)`
    - host validation, the request-time guard, throttle, and retry/backoff, all per §3.8
    - `get_json(path, params) -> dict`
    - exceptions `LiveHostRefused`, `UnsupportedHost`, `RequestRefused`, `OandaHTTPError`
      (status, path, OANDA `errorMessage`), `MissingToken`
- **Acceptance:**
  - `base_url`, `OANDA_API_URL` or the config value set to `https://api-fxtrade.oanda.com` raises
    `LiveHostRefused` with the clear message, and the transport records 0 calls. The same holds
    for `stream-fxtrade`, `http://api-fxpractice…` and other hosts (`UnsupportedHost`).
  - POST, PUT or DELETE, or a non-allowlisted path, is refused before sending.
  - A 3xx response is not followed.
  - Retry behavior:
    - 429 with `Retry-After: 2` sleeps 2 s (spy), then succeeds.
    - 503 ×2 then 200 succeeds after 3 attempts.
    - 5 failures raise `OandaHTTPError`.
    - A `ConnectTimeout` is retried.
    - 401 is not retried and gives the token hint.
  - Canary token: across logging at DEBUG, every exception message and `repr(client)`, the token
    never appears. The `Authorization` header is sent exactly as `Bearer <canary>`.
  - `.env` parsing works (export prefix, quotes, comments). The env var beats `.env`.
- **Files:** `src/fxbt/oanda/{__init__,secrets,client}.py`, `tests/oanda/{conftest,test_secrets,test_client}.py`, `tests/fixtures/oanda/*.json`
- **Deps:** T2.

### T11 — Candle cache store
- **Goal:** local storage that records coverage.
- **Build:** `cache.py` per §3.7: `missing_intervals`, `store`, `load_candles`, `CacheMiss`,
  `read_instruments` and `write_instruments`.
- **Acceptance:**
  - Round trip: store, then load, gives identical arrays.
  - Merging overlapping stores gives sorted, unique times.
  - A conflicting duplicate keeps the existing value and logs a warning.
  - Ranges crossing a year boundary span two shards correctly.
  - Interval arithmetic: union, subtract, adjacent merge, empty result.
  - A gap inside a covered range (a weekend) is not reported missing.
  - A load outside the coverage raises `CacheMiss` listing the gaps.
  - Atomic writes: a simulated crash between the shard write and the coverage write (monkeypatched
    `os.replace` raising on coverage) leaves the old coverage, and the data still loads.
  - `allow_pickle=False` is used.
  - No file under the cache contains the canary token.
- **Files:** `src/fxbt/cache.py`, `tests/test_cache.py`
- **Deps:** T10. This is ordering only within Lane B; T11 does not import the client.

### T12 — Fetcher and `fxbt fetch` (AC2)
- **Goal:** paginated, incremental download into the cache.
- **Build:**
  - `oanda/fetcher.py`: `fetch(instrument, granularity, start, end=None, *, cache_dir, client)`,
    which uses `missing_intervals` and paginates per §3.8, plus the instrument info / `pipLocation`
    lookup
  - `commands/fetch.py`: the CLI per §3.11, with the token from the environment or `.env`.
    `main(args, transport=None)` lets tests inject the transport.
- **Acceptance:**
  - Pagination over 12,345 candles gives 3 pages:
    - the parameters sent are asserted per page: `from` equals the last candle time of the
      previous page, `includeFirst` is true then false, `count=5000`, `price=M`, and the explicit
      alignment
    - `from`+`to`+`count` are never sent together
  - Page contents are handled correctly:
    - incomplete last candles are dropped and not cached, and coverage ends at the incomplete
      candle's time
    - duplicates on page boundaries are removed
    - candles ≥ `to` are dropped
  - The page bound raises `PaginationError` against a fake that always returns full pages with
    the same times.
  - Cache reuse:
    - a second identical fetch makes **0 requests** (the transport fails on any call)
    - an extended range fetches only the new part (the `from` sent equals the old coverage end)
  - Retries happen inside pagination (a 503 on page 2 recovers).
  - Instrument info:
    - `pipLocation` is cached
    - `OANDA_ACCOUNT_ID` unset calls `/v3/accounts` first
    - an instrument info failure still completes the fetch, with a warning and fallback
  - CLI checks:
    - `fxbt fetch -i EUR_USD -g H1 --from …` with an injected transport prints the summary line
    - a missing token exits 2 with no request
    - `OANDA_API_URL=https://api-fxtrade.oanda.com fxbt fetch …` (subprocess) exits 2 with the
      live-host message
    - a subprocess run with the canary token at `-v` shows no canary in stdout, stderr or the
      cache files
- **Files:** `src/fxbt/oanda/fetcher.py`, `src/fxbt/commands/fetch.py`, `tests/oanda/test_fetcher.py`, `tests/cli/test_fetch_cli.py`
- **Deps:** T11.

### T13 — Algorithm discovery and `fxbt list-algos`
- **Goal:** find built-in and user algorithms.
- **Build:**
  - `discovery.py` per §3.11: `discover(algos_dir) -> dict[name, AlgoInfo(name, cls, source, params, doc)]`
    and `load_by_source(name, source)` for workers
  - `commands/list_algos.py`
- **Acceptance:**
  - `sma_cross` is listed as builtin with `fast=10, slow=30`.
  - A temp `algos/my_algo.py` with a duck-typed class appears with its file path.
  - Classes that are imported (not defined) in a user file are not listed.
  - `_private.py` is skipped.
  - A user class named `sma_cross` gives an error naming both sources.
  - A file with a syntax error is reported with its path, and the other algorithms still list.
  - A missing `algos/` directory is fine (built-ins only).
  - `load_by_source` works in a fresh `spawn` process.
- **Files:** `src/fxbt/discovery.py`, `src/fxbt/commands/list_algos.py`, `tests/test_discovery.py`, `tests/cli/test_list_algos_cli.py`
- **Deps:** T12 (Lane B order) and T7 (a built-in must exist). T7 is in Lane A and merges earlier.

### T14 — Run config and run planning
- **Goal:** one `RunConfig` model from YAML, JSON or CLI flags, expanded into `RunSpec`s.
- **Build:**
  - `config.py` per §3.10: `load_config(path)`, `config_from_args(ns)` and `RunConfig`, with
    validation and field-path errors
  - `batch.py`: `RunSpec` and `plan(config, registry)` per §3.12, with no execution yet
- **Acceptance:**
  - YAML and JSON forms of the same config give equal `RunConfig`s.
  - The flags form gives the same result as the file form.
  - The cartesian count and order are right (2 algorithms × 2 instruments × 2 granularities ×
    1 range = 8 runs, in nested order).
  - `run_id` values are unique and stable.
  - Spread resolution works: top-level number, mapping with `default`, per-algorithm override.
  - Unknown keys, unknown algorithms, unknown params (with the valid list), bad granularity,
    `from >= to` and bad instrument format all give errors with the field path.
  - The workers default is `min(4, cpu_count)`.
  - A `RunSpec` survives a pickle round trip.
- **Files:** `src/fxbt/config.py`, `src/fxbt/batch.py`, `tests/test_config.py`, `tests/test_plan.py`
- **Deps:** T13.

### T15 — Batch runner, `fxbt run`, batch summary (AC5, part of AC9, AC3 end to end)
- **Goal:** run many backtests in parallel and summarize them.
- **Build:**
  - `batch.py`: `run_batch(...)` per §3.12 (parent-side coverage check and fetch, spawn pool,
    error capture, plan-order rows)
  - `report/summary.py`: `summary.csv`, `summary.json`, `summary.html` (sortable with inline JS)
    and `batch.json` per §3.13
  - `commands/run.py` per §3.11
- **Acceptance:**
  - **AC5:** with the OANDA source and a cache pre-filled through the mocked fetch, `fxbt run`
    on `sma_cross` × {EUR_USD, USD_JPY} × {H1, M15} × 1 range with `--workers 2` writes 4 run
    directories, each with its 4 files, plus all summary files. `summary.csv` equals
    `summary.json`.
  - The same config run a second time makes **0 HTTP requests** (the transport fails on any call).
  - `--offline` with missing coverage exits 2 and lists the ranges.
  - Missing coverage without `--offline` fetches only the gaps.
  - The synthetic-source E2E for `sma_cross` gives non-empty reports (≥ 1 trade per run).
  - `--workers 1` and `--workers 2` give identical `summary.json` apart from timestamps.
  - A run whose algorithm raises is recorded as `status=error` with `error.txt`. The other runs
    complete, and the exit code is 1.
  - `summary.html` is self-contained (same checks as T9) and links to every run report.
  - An existing non-empty `--out` is refused without `--overwrite`.
  - A canary token scan of every file in the batch directory, stdout and stderr finds nothing.
  - The USD_JPY run's `meta.pip_size` is 0.01.
- **Files:** `src/fxbt/batch.py`, `src/fxbt/report/summary.py`, `src/fxbt/commands/run.py`, `tests/e2e/test_run_batch.py`, `tests/cli/test_run_cli.py`
- **Deps:** T9, T12, T14.

### T16 — Example 2: RSI mean reversion (part of AC9)
- **Goal:** the second built-in.
- **Build:** `src/fxbt/examples/rsi_reversion.py`:
  - class `RsiReversion`, `name = "rsi_reversion"`
  - params `period=14`, `oversold=30`, `overbought=70`, `midline=50`
  - opens long when RSI crosses below `oversold`, opens short when it crosses above `overbought`
  - closes a long when RSI crosses above `midline` and a short when it crosses below
  - size 1
  - The signal state is derived without a per-candle loop. An entry beats an exit (§3.4). Exit
    masks may fire while flat, which the engine treats as a no-op.
- **Acceptance:**
  - A hand-built close series checks entries and the midline exit at the expected indices.
  - Both directions occur on synthetic data.
  - `assert_no_lookahead` passes.
  - Bad params (`oversold >= overbought`) raise.
  - E2E: `run_batch` with a synthetic source, 1 instrument × 1 granularity, gives a non-empty
    report.
- **Files:** `src/fxbt/examples/rsi_reversion.py`, `tests/examples/test_rsi_reversion.py`
- **Deps:** T15.

### T17 — Example 3: Donchian breakout with ATR-scaled size and volume confirmation (part of AC9, owner volume addition)
- **Goal:** the third built-in. It demonstrates size changes and the use of volume.
- **Build:** `src/fxbt/examples/donchian_atr.py`:
  - **Class and params:**
    - class `DonchianAtr`, `name = "donchian_atr"`
    - params: `period=20`, `atr_period=14`, `target_atr=None`, `min_size=0.25`, `max_size=3.0`,
      `volume_period=20`, `volume_factor=1.0`
  - **Entries:**
    - Long when `close[i] > rolling_max_prev(high, period)[i]` **and**
      `volume[i] > volume_factor × sma(volume, volume_period)[i]` (its N-period moving average,
      including candle i, per the amended spec).
    - Short is the mirror (`close[i] < rolling_min_prev(low, period)[i]`), with the same volume
      condition.
    - A breakout without volume confirmation produces no signal.
  - **Exit:** the opposite (volume-confirmed) breakout reverses. Otherwise a long closes when
    `close[i]` falls below the channel midline `(rolling_max_prev(high) + rolling_min_prev(low)) / 2`,
    and a short closes when it rises above it.
  - **Size:**
    - `size = clip(target_atr / atr[i], min_size, max_size)`
    - If `target_atr` is `None` (the default), the *expanding mean* of ATR up to and including i is
      used (`cumsum / count`, ignoring warm-up NaN). A full-series mean or median is not allowed,
      because it would look ahead.
    - Entries are only taken once both channel and ATR warm-ups are complete (no NaN sizes).
  - The docstring explains that volume is OANDA tick volume (R12).
- **Acceptance:**
  - **Volume (owner):** with identical OHLC and two volume arrays, one breakout candle above the
    average and one below:
    - the high-volume case gives the entry signal at that index
    - the low-volume case gives none
    - `volume_factor` raised above the spike ratio removes the signal
  - **Size:** a higher-ATR region gives a smaller size than a low-ATR region, the size stays
    within `[min_size, max_size]`, and trades with sizes other than 1.0 appear on synthetic data.
    `gross_pips == pips × size` holds in the report.
  - `assert_no_lookahead` passes, including with volume and size.
  - E2E on synthetic data gives a non-empty report.
- **Files:** `src/fxbt/examples/donchian_atr.py`, `tests/examples/test_donchian_atr.py`
- **Deps:** T15. It may run in parallel with T16.

### T18 — Algorithm-authoring tutorial (AC4)
- **Goal:** the owner can write and run a new algorithm in under ~20 lines.
- **Build:** `docs/TUTORIAL.md`:
  - the contract (vectorized and per-candle forms)
  - the no-lookahead rule and fill-at-next-open
  - a complete example algorithm of ≤ 20 lines (marked `<!-- tutorial:algo -->`) using
    `fxbt.indicators`, including one line that uses `candles.volume`
  - parameters, saving to `algos/`, `fxbt list-algos`, and `fxbt run` with a synthetic config
    (inline YAML marked `<!-- tutorial:config -->`)
  - reading the reports
  - testing your algorithm with `assert_no_lookahead`
  - common mistakes (lookahead, wrong length, sizes ≤ 0)
  - `tests/test_tutorial.py`, which extracts the two marked blocks, asserts the algorithm is
    ≤ 20 non-blank lines, writes both blocks to `tmp_path/algos/` and `tmp_path/cfg.yaml`, then
    runs `fxbt list-algos` and `fxbt run` through subprocess
- **Acceptance:** the test passes, and the tutorial's commands work exactly as written.
- **Files:** `docs/TUTORIAL.md`, `tests/test_tutorial.py`
- **Deps:** T17.

### T19 — Owner smoke-test script (AC11)
- **Goal:** the owner can check the real OANDA demo path from start to finish with their own
  token.
- **Build:** `scripts/smoke_test.py`:
  - **Options:** `--instrument EUR_USD`, `--granularity H1`, `--days 30`,
    `--cache-dir .fxbt/smoke-cache`, `--out reports/smoke-<ts>`
  - **Steps:**
    1. Check that a token is present, without printing it. Show only `token: set (N chars)`.
    2. Fetch through the real client (demo host only).
    3. Run `sma_cross`.
    4. Run again with a transport that fails on any request, to prove the cache is reused.
    5. Print the report paths and the stats.
  - It exits non-zero with a clear message on a missing token, a 401, or a live-host setting.
  - `main(argv, transport=None)` lets tests inject the transport.
  - The script header says it is never run in CI.
  - `tests/test_smoke_script.py` runs the script offline with MockTransport and the canary token,
    and checks:
    - it completes
    - the second run makes 0 requests
    - the canary appears nowhere in the output or files
    - the missing-token message
    - the live-host refusal
- **Acceptance:** the offline tests pass, and no CI step makes a real network call. The tester
  does a dry run without a token and confirms the message.
- **Files:** `scripts/smoke_test.py`, `tests/test_smoke_script.py`
- **Deps:** T15. It may run in parallel with T18.

### T20 — README quickstart, demo configs and final traceability (AC1)
- **Goal:** a five-minute quickstart, and every AC confirmed.
- **Build:**
  - `README.md`:
    - setup (Python 3.11+, venv, `pip install -e .`)
    - getting a *demo* token, `OANDA_API_TOKEN` or `.env`, and the safety notes (demo only,
      read-only, token never written)
    - the 5-minute quickstart: a synthetic run of all three examples, then a real fetch + run
    - CLI reference, report layout, and links to `docs/TUTORIAL.md` and `scripts/smoke_test.py`
  - `examples/configs/synthetic_demo.yaml`: 3 algorithms × 2 instruments × 2 granularities,
    synthetic source
  - `examples/configs/oanda_demo.yaml`: the same with the OANDA source
  - `tests/test_readme_quickstart.py`: runs the synthetic quickstart commands from the README
    (marked block) through subprocess, and checks that the 12 run reports and the summary exist
  - `tests/test_public_api.py`: every name in §3.9 resolves
- **Acceptance:**
  - The tests pass.
  - A fresh venv `pip install -e .` (without dev extras) followed by the quickstart works on
    Python 3.11 (CI) and in the sandbox.
  - The tester's report includes a filled-in table from §6 showing each AC with its evidence.
- **Files:** `README.md`, `examples/configs/{synthetic_demo,oanda_demo}.yaml`, `tests/test_readme_quickstart.py`, `tests/test_public_api.py`
- **Deps:** T18, T19.
