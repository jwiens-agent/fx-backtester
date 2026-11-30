# OWNER_GUIDE — T6: Indicators (card t_3dd41750)

## What changed and why

This adds `fxbt.indicators`, a small library of 8 shared technical
indicator functions (`sma`, `rolling_mean_prev`, `rsi`, `atr`,
`rolling_max_prev`, `rolling_min_prev`, `cross_above`, `cross_below`).

Why it exists as its own module rather than being written inline in
each example algorithm: three different built-in example algorithms
(SMA crossover, RSI mean reversion, Donchian breakout) all need moving
averages, RSI, ATR, rolling highs/lows and crossover detection. Writing
them once here means none of those later example tasks has to touch a
file another one is also touching, and the one implementation gets
tested once, thoroughly, instead of three times, lightly.

Nothing else changed. This task does not touch the engine, stats,
candles, CLI, or any example — it only adds the indicator functions and
their tests, plus a one-test fix to an existing test that could not
survive the indicators module actually existing (explained in
`TEST_HANDOFF.md`, "Why one existing test changed").

## How to run it on the Mac

```
cd fx-backtester
git fetch origin
git checkout feat/t6-indicators
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expect **767 passed**. There is no CLI-visible behavior yet (indicators
are a library piece used by example algorithms, which come in T7/T16/T17) —
the thing to look at is the test output and, if you want to see the
numbers for yourself, the quick script below.

## Step-by-step manual checks

1. **Install and test.**
   `.venv/bin/pytest -q tests/test_indicators.py` → expect `60 passed`.

2. **See the numbers with your own eyes.** From the repo root, with the
   venv active:

   ```
   .venv/bin/python -c "
   import numpy as np
   from fxbt import indicators as ind
   close = np.array([1.0, 2.0, 1.0, 4.0])
   print('rsi(n=2):', ind.rsi(close, 2))
   "
   ```

   Expected: `rsi(n=2): [nan nan 50. 87.5]` — a flat 50 right after the
   two-candle warm-up, then a strong up move drives it to 87.5. This is
   the exact hand-computed case from the test suite; if you want to
   double check it by hand: close deltas are `+1, -1, +3`. The first
   two deltas (`+1, -1`) average to gain 0.5 / loss 0.5 → RSI 50. The
   third delta (`+3`, pure gain) nudges the Wilder-smoothed average
   gain up and average loss down, landing at RSI 87.5.

3. **Confirm the speed claim.**
   `.venv/bin/pytest -q tests/test_indicators.py -k one_million` →
   expect `1 passed` (checks all 8 functions on 1,000,000 values, each
   under 0.5 s; on the dev machine `rsi`/`atr` run in ~0.03s/~0.01s —
   see TEST_HANDOFF.md for why this needed a rewrite after the first
   CI run, and for the full measured numbers).
   (Without the `tests/test_indicators.py` path, `-k one_million` also
   picks up unrelated pre-existing synthetic-data tests that happen to
   share the keyword.)

4. **Confirm nothing else moved.**
   `git diff --stat origin/main...feat/t6-indicators` → expect exactly
   3 files: `src/fxbt/indicators.py` (new), `tests/test_indicators.py`
   (new), `tests/test_public_api_lazy.py` (one test body changed, rest
   untouched) — plus the two new docs files under `docs/tasks/`.

5. **Lint.** `.venv/bin/ruff check . && .venv/bin/ruff format --check .`
   → both clean.

## Files worth reading, in order

1. `src/fxbt/indicators.py` — the 8 functions themselves. Read the
   module docstring first (explains the vectorized-vs-one-loop split),
   then each function's own docstring (explains the exact warm-up/NaN
   convention, which differs slightly between `sma` (`n-1` leading
   NaNs, includes the current candle) and `rolling_mean_prev` /
   `rolling_max_prev` / `rolling_min_prev` (`n` leading NaNs, excludes
   the current candle) — this distinction matters a lot for the later
   example algorithms (T17's Donchian channel specifically needs the
   "excludes current candle" version to avoid lookahead on the
   breakout check, while T17's volume filter needs the "includes
   current candle" version).
2. `tests/test_indicators.py` — read the `_naive_*` reference functions
   first (they're the independent ground truth), then the
   hand-computed cases (small enough to verify on paper), then the
   warm-up/no-lookahead/validation/speed sections.
3. `tests/test_public_api_lazy.py` — only the one changed test
   (`test_indicators_resolves_to_the_module_object`); its new docstring
   explains why the old version could not keep working once this
   module exists.
4. `docs/tasks/t_3dd41750/TEST_HANDOFF.md` — the full test rationale,
   if you want more detail than this guide.

## Known limits / not tested

- **RSI's 0/0 convention (flat series → RSI 50) is a choice, not a
  standard.** Different charting packages do this differently (some
  show 100, some show NaN). It is documented in the `rsi` docstring and
  covered by a dedicated test (`test_rsi_no_movement_gives_fifty`), so
  if a later example's behavior on a perfectly flat synthetic segment
  looks surprising, this is why.
- **NaN propagation through a chained indicator call is not tested.**
  Nothing in this task's scope feeds one indicator's NaN warm-up output
  into another indicator function. T17 (Donchian + ATR + volume) will
  do exactly that (feed `atr`'s output into a size calculation), and
  that task is responsible for its own warm-up handling around the
  seam — it is explicitly called out in PLAN.md §8 T17 ("Entries are
  only taken once both channel and ATR warm-ups are complete").
- **No CI run yet** at the time of writing this guide — the PR triggers
  it. Check `gh pr checks <PR#>` once it opens; all four checks (`lint`,
  `test (3.11)`, `test (3.13)`, `ci`) should go green, matching the
  local run of 767 passed and clean lint.
- **This card's code only strictly needed T1** (per PLAN.md §8: "T6 is
  scheduled after T5 to keep Lane A sequential" but "the code needs
  only T1"). It branches from `origin/main` at `a1f9d72` (T1-T4,
  T10-T12 merged) and does not touch anything T5 (`stats.py`) owns.
