# SPEC: fx-backtester MVP (v1)

## Problem
Testing a forex trading idea against history is slow and ad hoc. The owner wants a small, fast tool to run a user-written algorithm over many historical data sets (currency pairs, intervals, date ranges) and get a report of pips gained or lost over time.

## Users
The owner, a single developer-trader running it locally from a CLI or Python. No multi-user or hosted use.

## Goals
1. Download historical candles from the OANDA v20 REST API (demo account only) and cache them locally.
2. Let the user write an algorithm as a plain Python class and run it with no framework boilerplate.
3. Run the same algorithm across many data sets (instrument x granularity x date range) in one command.
4. Produce a report of pips gained or lost over time, per run and as a batch summary.
5. Be fast: vectorized numpy-based, no per-candle pandas row access in the hot path.
6. Ship at least 3 working example algorithms.

## Core concepts and decisions
- **Candles**: columns `time` (UTC), `open`, `high`, `low`, `close`, `volume`, held as numpy arrays (a `Candles` object). Mid prices from OANDA (`price=M`). Only complete candles are used.
- **Algorithm**: a Python class. The user implements one or more methods that take candle data and return open/close signals. The exact method contract (vectorized whole-series method returning signal arrays, optional stateful per-candle variant) is for the architect to define in docs/PLAN.md, subject to these rules:
  - Signals: open long, open short, close, each at a candle index. A signal may carry a **size multiplier** (default 1.0).
  - No lookahead: a signal computed from candle i is filled at the open of candle i+1. This is documented and tested.
  - Algorithms may take parameters (constructor args) so one class can be run with different settings.
  - One position open at a time per run (flat, long or short). An opposite open signal closes the current position and opens the new one. Open positions at the end of data are closed at the last close and flagged.
- **Pips**: 0.0001 for most pairs, 0.01 for JPY-quoted pairs; pip size is derived from instrument (use OANDA's `pipLocation` when fetching instrument info, with a built-in fallback).
- **Position size**: only a multiplier. Trade result = pip gain/loss x multiplier. Reported on close.
- **Costs**: optional constant spread in pips per trade (default 0), subtracted at close, configurable per run.
- **Report**: for each run, a trade list (CSV), cumulative pips over time (equity curve), and summary stats: total pips, trade count, win rate, average win/loss, profit factor, max drawdown (pips), best/worst trade. Output as a self-contained HTML file with the chart plus CSV and JSON. A batch run also writes a summary table comparing all runs (sortable CSV and HTML).
- **Batch**: a run config (YAML or JSON file, or CLI flags) lists algorithm(s) with params, instruments, granularities, and date ranges. Runs execute in parallel across CPU cores (multiprocessing), limited by a worker count option (default: min(4, cores)).
- **Data and OANDA safety**:
  - Token read from env var `OANDA_API_TOKEN` (optionally from a git-ignored `.env`). Never logged, never written to reports or cache.
  - Uses the demo host `https://api-fxpractice.oanda.com` only. The live host is refused in code; there is no setting to enable it.
  - Handles the 5000-candle-per-request limit via pagination, rate limits and transient errors with retry and backoff.
  - Local cache (parquet or npy/CSV, architect's choice) keyed by instrument/granularity; only missing ranges are fetched. Repeat runs make no network calls.
  - Read-only: the tool only requests candles and instrument info, never places orders.
- **Interface**: a CLI (`fxbt fetch`, `fxbt run`, `fxbt list-algos`) and a Python API. Algorithms are discovered from a user `algos/` folder and the built-in examples.

## Example algorithms (all three required, each with tests)
1. SMA crossover (fast/slow), long and short, multiplier 1.
2. RSI mean reversion (buy oversold, sell overbought, exit at midline).
3. Donchian channel breakout with a volatility-scaled multiplier (ATR-based), demonstrating position-size modulation, and a volume filter: only take a breakout when candle volume exceeds its N-period moving average. (Owner requirement: at least one example must use volume; its tests must show volume changing the signals.)

## Acceptance criteria
1. `pip install -e .` works on Python 3.11+; a README explains setup, token, and a 5-minute quickstart.
2. `fxbt fetch` downloads candles from the OANDA demo API into the cache, with pagination, retry and cache reuse. Verified against a mocked HTTP layer in CI; no real token needed in tests.
3. Setting a live-host URL is rejected with a clear error; the token never appears in logs, output or files (tested).
4. A user can write a new algorithm class in under ~20 lines, drop it in `algos/`, and run it; a tutorial doc shows how.
5. `fxbt run` over a config with at least 2 instruments x 2 granularities x 1 algorithm produces one report per run plus a batch summary.
6. Trade accounting is correct and tested on hand-computed cases: long/short, multiplier, JPY pip size, spread, reversal, end-of-data close, fill at next open (no lookahead).
7. Report HTML opens offline and shows cumulative pips over time and the summary stats; CSV and JSON match.
8. Performance: a vectorized example algorithm over 1,000,000 synthetic candles completes in under 5 seconds on the dev machine (excluding report rendering); a benchmark test or script records this.
9. The 3 example algorithms run end to end on synthetic data in CI and produce non-empty reports.
10. GitHub Actions CI runs the test suite and linting on every PR.
11. A smoke-test script lets the owner run a real fetch + backtest with their own demo token (not run in CI).

## Constraints
- Python 3.11+, numpy as the core numeric library; keep dependencies few (numpy, pandas only if needed for I/O, an HTTP client, a config parser, a charting approach that works offline). Architect picks and justifies.
- Runs in the Docker sandbox and on the Mac; no system installs.
- Tests must run offline and deterministically.
- Real tokens are never committed.

## Out of scope for v1
Live or paper trading, order placement, bid/ask tick-accurate fills, stop-loss/take-profit engine, multiple concurrent positions, portfolio-level analysis, parameter optimization/grid search, walk-forward analysis, a web UI, non-OANDA data sources, account-currency money P&L.

## Assumptions (owner did not specify; change later if wrong)
- Mid-price candles; fill at next candle open; one position at a time; spread default 0.
- CLI plus Python API; HTML/CSV/JSON reports.
- Pip PnL only, no money conversion.

## Open questions (for v2 discussion)
- Stop-loss/take-profit support and intra-candle fill ordering.
- Bid/ask candles vs mid with a spread model.
- Parameter sweeps and optimization.
- Multiple simultaneous positions.
