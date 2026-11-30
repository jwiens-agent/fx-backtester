# OWNER_GUIDE — T6: Indicators (card t_3dd41750, correction round 1 t_505ebb72)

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

Nothing else changed in the original round. This task does not touch
the engine, stats, candles, CLI, or any example — it only adds the
indicator functions and their tests, plus a one-test fix to an
existing test that could not survive the indicators module actually
existing (explained in `TEST_HANDOFF.md`, "Why one existing test
changed").

### Correction round 1 (this round)

The architect's review (PR #11) accepted the module as correct on
finite input, but found one real defect and asked for one doc fix and
a documentation refresh. This round:

- **R1 (fix):** `rsi` used to turn a `NaN` price delta into `gain = 0`
  and `loss = 0` (`np.where(delta > 0, delta, 0.0)` is `False` for
  `NaN`, same for the loss side), so it fabricated a plausible, finite
  RSI value from data that was actually missing — e.g.
  `rsi(sma(x, 3), 2)` used to come back with a finite `50` at the
  first index where both of its inputs were `NaN`. `rsi` now sets both
  `gain` and `loss` to `NaN` wherever the delta is `NaN`, so a `NaN`
  anywhere in the seed window or the Wilder recursive carry makes
  every later output `NaN` too — exactly how `atr` already behaved.
  Finite-input results are bit-identical to before (same seed/
  recursion math; only the `NaN`-delta branch changed).
- **R2 (tests):** four new tests pin this in `tests/test_indicators.py`:
  chained-indicator NaN (`rsi(sma(x, 3), 2)`), an all-`NaN` input, a
  `NaN` partway through a series (checks the exact index boundary), and
  one with the `NaN` placed *past* the 256-value Wilder-smoothing chunk
  boundary (`_WILDER_CHUNK`) so the fix is proven across a chunk
  carry-over, not just inside one chunk. All four fail on the
  pre-fix code (verified by hand before committing the fix).
- **R3 (docs):** the module docstring in `src/fxbt/indicators.py` now
  states the NaN-input policy explicitly (window functions: NaN while
  NaN is in the window; `rsi`/`atr`: NaN from the first NaN onward,
  never reverting; `cross_*`: False on either side NaN) and no longer
  claims every function returns `float64` — `cross_above`/`cross_below`
  return `bool`.
- **F1-F4 (recommended test hardening, included):** pinned the
  `cross_above`/`cross_below` tie boundaries at `i-1` and `i`; added
  `n == len(x)` boundary cases for `sma`, `rolling_max_prev`,
  `rolling_min_prev`, `rsi` and `atr`; added `match=` to every
  window-validation `pytest.raises` call and parametrized it over all
  six window-taking functions (not just `sma`); and added a test that
  exercises the `fxbt.__getattr__` "indicators" branch directly (via
  `monkeypatch.delattr` + a fake module in `sys.modules`), since the
  existing test imports the real module first and never reaches that
  branch.

## How to run it on the Mac

```
cd fx-backtester
git fetch origin
git checkout feat/t6-indicators
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expect **817 passed**. There is no CLI-visible behavior yet (indicators
are a library piece used by example algorithms, which come in T7/T16/T17) —
the thing to look at is the test output and, if you want to see the
numbers for yourself, the quick script below.

## Step-by-step manual checks

1. **Install and test.**
   `.venv/bin/pytest -q tests/test_indicators.py` → expect `97 passed`.

2. **See the numbers with your own eyes.** From the repo root, with the
   venv active:

   ```
   .venv/bin/python -c "
   import numpy as np
   from fxbt import indicators as ind
   close = np.array([1.0, 2.0, 1.0, 4.0])
   print('rsi(n=2):', ind.rsi(close, 2))
   print('rsi(chained NaN warm-up):', ind.rsi(ind.sma(close, 3), 2))
   "
   ```

   Expected: `rsi(n=2): [nan nan 50. 87.5]` — a flat 50 right after the
   two-candle warm-up, then a strong up move drives it to 87.5. This is
   the exact hand-computed case from the test suite; if you want to
   double check it by hand: close deltas are `+1, -1, +3`. The first
   two deltas (`+1, -1`) average to gain 0.5 / loss 0.5 → RSI 50. The
   third delta (`+3`, pure gain) nudges the Wilder-smoothed average
   gain up and average loss down, landing at RSI 87.5. The second line
   is the R1 fix: `sma(close, 3)` is `NaN` at its first two entries, so
   `rsi` of that is now `[nan, nan, nan, nan]` — all `NaN`, instead of
   the old code's fabricated `[nan, nan, 50, 100]`.

3. **Confirm the speed claim.**
   `.venv/bin/pytest -q tests/test_indicators.py -k one_million` →
   expect `1 passed` (checks all 8 functions on 1,000,000 values, each
   under 0.5 s; on the dev machine `rsi`/`atr` run in ~0.03s/~0.01s —
   see TEST_HANDOFF.md for why this needed a rewrite after the first
   CI run, and for the full measured numbers).
   (Without the `tests/test_indicators.py` path, `-k one_million` also
   picks up unrelated pre-existing synthetic-data tests that happen to
   share the keyword.)

4. **Confirm nothing outside this task's files moved.**
   `git diff --stat origin/main...feat/t6-indicators` → expect exactly
   **7 files**: `src/fxbt/indicators.py` (new), `tests/test_indicators.py`
   (new), `tests/test_public_api_lazy.py` (two test bodies touched —
   one updated by the original round, one new one added this round —
   rest untouched), `tests/test_t6_tester_verification.py` (the
   tester's independent verification suite, added by the tester in the
   original round), plus three docs files under `docs/tasks/t_3dd41750/`
   (`OWNER_GUIDE.md`, `TEST_HANDOFF.md`, `TEST_REPORT.md`).

5. **Lint.** `.venv/bin/ruff check . && .venv/bin/ruff format --check .`
   → both clean.

## Files worth reading, in order

1. `src/fxbt/indicators.py` — the 8 functions themselves. Read the
   module docstring first (explains the vectorized-vs-one-loop split
   *and*, as of this round, the NaN-input policy), then each function's
   own docstring (explains the exact warm-up/NaN convention, which
   differs slightly between `sma` (`n-1` leading NaNs, includes the
   current candle) and `rolling_mean_prev` / `rolling_max_prev` /
   `rolling_min_prev` (`n` leading NaNs, excludes the current candle)
   — this distinction matters a lot for the later example algorithms
   (T17's Donchian channel specifically needs the "excludes current
   candle" version to avoid lookahead on the breakout check, while
   T17's volume filter needs the "includes current candle" version).
   The `rsi` docstring now also states the NaN-propagation behavior
   fixed this round.
2. `tests/test_indicators.py` — read the `_naive_*` reference functions
   first (they're the independent ground truth), then the
   hand-computed cases (small enough to verify on paper), then the
   warm-up/no-lookahead/validation/speed sections. This round's new
   sections are clearly marked with `# R1/R2`, `# F1`, `# F2`, `# F3`
   comments.
3. `tests/test_public_api_lazy.py` — the original round's one changed
   test (`test_indicators_resolves_to_the_module_object`) plus this
   round's new `test_indicators_getattr_branch_resolves_through_lazy_import`
   (F4), which exercises the `fxbt.__getattr__` "indicators" branch
   directly via a monkeypatched `sys.modules` entry.
4. `tests/test_t6_tester_verification.py` — the tester's independent
   verification suite from the original round (own naive references,
   mutant checks, tie-boundary and n=1/n=3 hand cases).
5. `docs/tasks/t_3dd41750/TEST_HANDOFF.md` — the full test rationale,
   if you want more detail than this guide.

## Known limits / not tested

- **RSI's 0/0 convention (flat series → RSI 50) is a choice, not a
  standard.** Different charting packages do this differently (some
  show 100, some show NaN). It is documented in the `rsi` docstring and
  covered by a dedicated test (`test_rsi_no_movement_gives_fifty`), so
  if a later example's behavior on a perfectly flat synthetic segment
  looks surprising, this is why.
- **NaN-tolerant chaining (e.g. an `rsi` that skips leading NaN instead
  of propagating it) is explicitly out of scope for v1.** This round's
  fix makes `rsi` propagate NaN rather than fabricate a value, matching
  `atr`'s existing behavior — it does not add any special-casing to
  "recover" once the chained input's own warm-up NaNs are behind it.
  Whether a NaN-tolerant variant should exist is an open design
  question for the owner (architect's D3 in the PR); nothing in this
  task's scope needs one. T17 (Donchian + ATR + volume) feeds `atr`'s
  output into a size calculation and is responsible for its own
  warm-up handling around that seam — called out in PLAN.md §8 T17
  ("Entries are only taken once both channel and ATR warm-ups are
  complete").
- **CI is green on this round's head.** Check `gh pr checks 11` to
  confirm it is still green on the exact commit you are reviewing;
  `lint`, `test (3.11)`, `test (3.13)` and `ci` all passed locally
  (817 passed, clean `ruff check`/`ruff format --check`) before this
  guide was written.
- **This card's code only strictly needed T1** (per PLAN.md §8: "T6 is
  scheduled after T5 to keep Lane A sequential" but "the code needs
  only T1"). It branches from `origin/main` at `a1f9d72` (T1-T4,
  T10-T12 merged) and does not touch anything T5 (`stats.py`) owns.
