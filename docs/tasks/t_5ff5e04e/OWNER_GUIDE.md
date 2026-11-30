# T2 — Owner guide (card t_5ff5e04e)

> **Correction round 1 (card t_83a8c946, 2026-11-30).** This file now
> reflects the branch after fixing review findings M1-M4 and several
> minors: strict volume validation (no unchecked int64 cast), NaT/lossy
> time rejection, a fixed instrument-name regex (`fullmatch`, validated
> on every `resolve_pip_size` path, malformed `instruments.json` always
> falls back instead of raising), pinned OHLC-invariant tests, true
> array ownership (construction copies its inputs; the caller's array is
> never frozen or aliased), revalidation-free slice views, an
> identity-equality `Candles` (`@dataclass(frozen=True, eq=False)`), a
> realistic synthetic volatility model, and `timeutil` floor/NaT/bool
> edge cases. See `docs/tasks/t_83a8c946/OWNER_GUIDE.md` for the
> correction-round-specific walkthrough; this file is the full T2
> picture after that round.

## What changed and why

This task builds the shared data foundation that every later task in the
plan (algorithms, engine, reports, OANDA fetcher) sits on top of. It adds
four small library modules, no CLI changes:

- `fxbt.timeutil` — the OANDA granularity table (S5 through M, i.e.
  "monthly") and date/time parsing/formatting helpers, all UTC.
- `fxbt.candles.Candles` — the frozen (`eq=False`, identity-equality),
  read-only OHLCV container every later module passes around. It
  strictly validates on construction (bad time order, NaT, lossy time
  casts, non-numeric/negative/fractional volume, non-finite prices,
  OHLC invariant violations, non-1-D columns), *copies* its inputs so
  it owns its data (the caller's arrays are never frozen or aliased),
  and slices as read-only *views* without re-running validation, so
  later code can window a series cheaply.
- `fxbt.instruments` — pip size lookup: 0.0001 for most pairs, 0.01 for
  JPY-quoted pairs, with an override path once real OANDA instrument
  metadata exists in the cache (that cache doesn't exist yet — T11). A
  malformed or corrupt `instruments.json` always falls back silently;
  it never raises a raw parsing/type error.
- `fxbt.synthetic.synthetic_candles` — a deterministic, seeded random
  walk generator used everywhere tests and demos need data without a
  network call: synthetic OHLCV at any instrument/granularity, fast
  enough to produce 1,000,000 candles in well under a second, with
  volatility scaled from a realistic annualized target so very long
  series stay in a sane price band.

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

Expect **238 passed** at this round's own head (174 from the original
PR plus 64 added in correction round 1), and no warnings. **Note
(round 2, card t_a2405916): the current branch head gives 291 passed**
after further fixes; see `docs/tasks/t_a2405916/OWNER_GUIDE.md`. Then:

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
   open matches the first close, etc. This is produced directly by the
   generator's construction (`open_[1:] = close[:-1]`); `Candles` itself
   does **not** enforce or check this continuity — it only checks the
   OHLC invariant (`low <= min(open, close)`, `high >= max(open, close)`)
   and the other validation rules in §3.2. A hand-built `Candles` with
   `open[i] != close[i-1]` constructs successfully as long as its own
   OHLC invariant holds.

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
   np.True_
   ```
   (NumPy 2 prints `np.True_`, not `True`, for a numpy bool scalar; wrap
   it in `bool(...)` if you want a plain Python `True`.) Re-run with a
   different `seed=6` and confirm the arrays differ — this is what later
   tasks rely on for reproducible benchmarks and tests.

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
   range-correlated spikes). Correction round 1 rescaled the per-candle
   volatility and wicks from an annualized volatility target
   (`_ANNUAL_VOL ≈ 0.08`, scaled by `sqrt(step_seconds / seconds_per_year)`)
   instead of fixed constants, so the price stays within a realistic
   band even over 1,000,000 M1 candles (previously it could range by
   orders of magnitude on some seeds). `_REGIME_LEN` is still a knob
   that can move if a future task wants different synthetic data
   "character"; it is not part of the plan's contract.
5. `tests/test_candles.py` and `tests/test_synthetic.py` — the most
   informative tests to skim for how the contracts are exercised,
   especially the "first bad index" tests in `test_candles.py`.

## Known limits / not tested here

- `fxbt.instruments.resolve_pip_size`'s "oanda" source path is tested
  against a hand-written `instruments.json`; the real file (written by
  T10/T12's fetcher) doesn't exist yet, so this is a format contract
  test, not an integration test with the real fetcher.
- The synthetic price model (log-space random walk with piecewise-
  constant drift regimes, volatility scaled from an annualized target)
  is a reasonable "looks like FX" generator, calibrated to stay within
  roughly 0.5x-2x of the start price over 1,000,000 M1 candles and
  under 3,000 pips over a six-month H1 EUR_USD run (both checked by
  tests added in correction round 1). It is not a calibrated model of
  any real market's actual price dynamics. Later example-algorithm
  tasks (T7, T16, T17) are the real proof that it produces tradeable
  signals in both directions.
- Performance is measured once per test run on whatever machine runs
  the suite; it is not a benchmark with statistical averaging (that is
  T8's job, for the engine + indicators + algorithm path specifically).
