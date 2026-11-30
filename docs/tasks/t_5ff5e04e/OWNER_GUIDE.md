# T2 — Owner guide (card t_5ff5e04e)

## What changed and why

This task builds the shared data foundation that every later task in the
plan (algorithms, engine, reports, OANDA fetcher) sits on top of. It adds
four small library modules, no CLI changes:

- `fxbt.timeutil` — the OANDA granularity table (S5 through M, i.e.
  "monthly") and date/time parsing/formatting helpers, all UTC.
- `fxbt.candles.Candles` — the frozen, read-only OHLCV container every
  later module passes around. It validates on construction (bad time
  order, NaN prices, OHLC invariant violations, negative volume) and
  slices as *views*, not copies, so later code can window a series
  cheaply.
- `fxbt.instruments` — pip size lookup: 0.0001 for most pairs, 0.01 for
  JPY-quoted pairs, with an override path once real OANDA instrument
  metadata exists in the cache (that cache doesn't exist yet — T11).
- `fxbt.synthetic.synthetic_candles` — a deterministic, seeded random
  walk generator used everywhere tests and demos need data without a
  network call: synthetic OHLCV at any instrument/granularity, fast
  enough to produce 1,000,000 candles in well under a second.

Nothing here talks to the network, writes files, or changes the CLI.
`cli.py`, `src/fxbt/__init__.py`, `tests/conftest.py` and
`docs/PLAN.md` are untouched (verified with `git diff` against
`origin/main`).

## How to run it on the Mac

```
cd fx-backtester   # or wherever this branch is checked out
git checkout feat/t2-core-data
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expect **116 passed** (this task's 63 new tests plus T1's frozen suite),
and no warnings. Then:

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Both should report clean (no issues, no reformatting needed).

## Step-by-step manual checks

1. **Open a Python shell and build some synthetic data.**
   ```
   .venv/bin/python
   >>> from fxbt.synthetic import synthetic_candles
   >>> c = synthetic_candles(n=20, start="2024-01-01", granularity="H1", seed=1)
   >>> c.open[:5], c.close[:5]
   ```
   Expected: `c.open[1:]` equals `c.close[:-1]` — you can see the second
   open matches the first close, etc. (`fxbt.candles` enforces this
   indirectly via OHLC checks, but you're eyeballing the random-walk
   continuity here.)

2. **Confirm the data is read-only.**
   ```
   >>> c.open[0] = 99.0
   ```
   Expected: `ValueError: assignment destination is read-only`. This is
   the guarantee that an algorithm (added in T3+) cannot corrupt shared
   candle data.

3. **Confirm slicing is a view, not a copy.**
   ```
   >>> import numpy as np
   >>> sub = c[0:5]
   >>> np.shares_memory(sub.open, c.open)
   True
   ```

4. **Confirm pip sizes.**
   ```
   >>> from fxbt.instruments import fallback_pip_size
   >>> fallback_pip_size("EUR_USD"), fallback_pip_size("USD_JPY")
   (0.0001, 0.01)
   ```

5. **Confirm determinism.**
   ```
   >>> a = synthetic_candles(n=100, start="2024-01-01", seed=5)
   >>> b = synthetic_candles(n=100, start="2024-01-01", seed=5)
   >>> (a.close == b.close).all()
   True
   ```
   Re-run with a different `seed=6` and confirm the arrays differ — this
   is what later tasks rely on for reproducible benchmarks and tests.

6. **Confirm the 1M-candle speed budget.**
   ```
   >>> import time
   >>> t0 = time.perf_counter(); synthetic_candles(n=1_000_000, start="2024-01-01", seed=0); print(time.perf_counter() - t0)
   ```
   Expected: well under 1 second (observed ~0.1–0.2 s in the sandbox used
   to build this).

## Files worth reading, in order

1. `src/fxbt/timeutil.py` — read this first; everything else uses
   `parse_utc`/`to_iso`/the granularity table.
2. `src/fxbt/candles.py` — the `Candles` dataclass: validation rules in
   `__post_init__`, read-only enforcement, and the `__getitem__` slice
   view.
3. `src/fxbt/instruments.py` — pip size logic; simple, no state.
4. `src/fxbt/synthetic.py` — the generator: drift regimes for prices,
   wick generation for high/low, and the volume model (baseline plus
   range-correlated spikes). The constants at the top
   (`_DEFAULT_SIGMA`, `_REGIME_LEN`, etc.) are the knobs if a future task
   wants different synthetic data "character"; they are not part of the
   plan's contract, so they can move.
5. `tests/test_candles.py` and `tests/test_synthetic.py` — the most
   informative tests to skim for how the contracts are exercised,
   especially the "first bad index" tests in `test_candles.py`.

## Known limits / not tested here

- `fxbt.instruments.resolve_pip_size`'s "oanda" source path is tested
  against a hand-written `instruments.json`; the real file (written by
  T10/T12's fetcher) doesn't exist yet, so this is a format contract
  test, not an integration test with the real fetcher.
- The synthetic price model (log-space random walk with piecewise-
  constant drift regimes) is a reasonable "looks like FX" generator, not
  a calibrated model of any real market. Later example-algorithm tasks
  (T7, T16, T17) are the real proof that it produces tradeable signals
  in both directions.
- Performance is measured once per test run on whatever machine runs
  the suite; it is not a benchmark with statistical averaging (that is
  T8's job, for the engine + indicators + algorithm path specifically).
