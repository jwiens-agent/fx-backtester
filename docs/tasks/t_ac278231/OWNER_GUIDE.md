# OWNER_GUIDE — T5 correction round 1 (card t_ac278231, PR #9)

## What changed and why

The architect flagged one real bug in T5's stats: `fxbt.stats.compute_stats` classified a trade
as a win/loss/breakeven using the *raw* floating-point `net_pips`, but the report files
(`trades.csv`/`run.json`, §3.13) round that same value to 6 decimal places before writing it. For
a trade whose price move exactly equals the spread cost (net pips should be exactly 0), ordinary
float arithmetic can land on something like `-0.00000000000011` pips instead of an exact `0.0`.
The summary then counted that trade as a loss, while the report file showed it as `0.0` pips — the
two disagreed with each other, and a `profit_factor` computed from one noisy near-zero loss could
blow up to an absurd number (about 170 trillion) instead of being null.

You (the owner) decided this via Option A: `compute_stats` now rounds `net_pips` to 6 decimal
places (the same rounding the reports use) *before* classifying wins/losses/breakeven, and every
other number in the summary (averages, profit factor, best/worst trade, drawdown) is computed
from that same rounded view. The backtest engine itself (T4) is untouched — it still produces the
exact, unrounded `net_pips`; only the stats summary's internal math changed. You also confirmed D2
(the equity curve already correctly skips a duplicate point when the last trade's exit lands on
the very last candle) — that behavior is unchanged, just now documented and pinned by a test.

Everything else in this round is test hardening and documentation the reviewer asked for: five
more tests that catch bugs the existing suite missed (an asymmetric profit factor, a short trade,
a losing first trade's drawdown, the exact set of stats keys, and the equity curve's data types),
plus doc corrections in the two earlier task's guide/report files.

## How to run it on the Mac

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester
git fetch origin
git checkout feat/t5-stats
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expected: **630 passed**, 0 failed, 0 skipped. `.venv/bin/ruff check .` and
`.venv/bin/ruff format --check .` should both report clean.

## Step-by-step manual checks

1. **See the bug the old code had, fixed.** In a Python shell in the venv:

   ```
   .venv/bin/python3
   >>> import numpy as np
   >>> from fxbt.candles import Candles
   >>> from fxbt.engine import backtest_signals
   >>> from fxbt.signals import Signals
   >>> from fxbt.stats import compute_stats
   >>> # one EUR_USD trade: a 1-pip move with a 1.0-pip spread, so it should net to zero
   >>> opens = np.array([0.0, 1.1, 1.1001])
   >>> c = Candles(time=np.arange(3)*60, open=opens, high=opens+1, low=opens-1, close=opens,
   ...             volume=np.ones(3, dtype=np.int64), instrument="EUR_USD", granularity="M1")
   >>> action = np.array([Signals.LONG, Signals.CLOSE, 0], dtype=np.int8)
   >>> result = backtest_signals(Signals(action), c, spread_pips=1.0)
   >>> result.trades.net_pips[0]      # real float noise, not exactly 0.0
   >>> compute_stats(result)["breakeven"]   # expect 1
   >>> compute_stats(result)["losses"]      # expect 0
   ```

   Expected: `net_pips[0]` prints something tiny like `-1.1e-13`, not `0.0`, but
   `compute_stats(result)` still says `breakeven: 1, losses: 0` — the summary now agrees with
   what the report files would show after rounding.

2. **Run the hand-computed example from the plan (unchanged, still passes).** See step 1 of
   `docs/tasks/t_f2d8c747/OWNER_GUIDE.md` for the full REPL snippet; the numbers are unchanged by
   this round since that example has no float-noise trades.

3. **Check the two new "must fail on old code" tests and the random-walk test.**

   ```
   .venv/bin/pytest -q tests/test_stats.py -k "breakeven_not_a_loss or null_profit_factor or grid_random_walk"
   ```

   Expected: `4 passed` (the keyword filter also matches the pre-existing
   `test_all_wins_gives_null_profit_factor`, which is fine — it should still pass unchanged).

4. **Run the full suite once more and read the count.** `.venv/bin/pytest -q` should print
   `630 passed` with nothing failed or skipped.

## Files worth reading, in order

1. `docs/PLAN.md` §3.6 and §3.13, plus PR #9's three comments linked in this card (the owner's
   decision, the architect's analysis, and the reviewer's report) — read these first; they explain
   *why* this round exists and exactly what was decided.
2. `src/fxbt/stats.py` — the fix. Read the new comment block right above `net =
   np.round(trades.net_pips, 6)` in `compute_stats`; that's the entire behavioral change. The
   docstrings for `compute_stats` and `equity_curve` were also expanded to spell out D1 and D2.
3. `tests/test_stats.py` — the 8 new tests, in three groups: the D1 tests (breakeven, null
   profit_factor, and the grid random-walk oracle test), then the five reviewer-hardening tests
   (profit_factor 2.0, a SHORT trade, leading-loss drawdown, exact key set, equity curve dtypes).
   The `_eurusd_trade_candles` helper and the grid-walk test's inline oracle math are the only
   non-obvious pieces — both are explained with comments right above them.
4. `docs/tasks/t_f2d8c747/OWNER_GUIDE.md` and `TEST_REPORT.md` — small corrections only (refreshed
   test counts, a reworded equity-curve description, the corrected frozen-file check command, and
   a note that the CI SHA recorded there is not PR #9's final head).

## Known limits and anything not tested

- The random-walk oracle test (`test_grid_random_walk_classification_matches_exact_decimal_oracle`)
  uses a fixed random seed (`12345`) so it is deterministic, not a property-based/fuzzing test; it
  is not guaranteed to generalize to every possible price grid or walk shape, though the boundary
  cases (every 7th trade) are deliberately engineered to hit the exact float-noise scenario the
  architect found, so it directly tests the bug this round fixes.
- This round does not touch performance; `compute_stats` gained one extra `np.round` call and one
  extra `np.cumsum` call, both O(trades) and negligible next to the existing vectorized work (T8
  covers performance budgets separately).
- `compute_stats`/`equity_curve` are still not wired into any CLI command or report writer (T9's
  job).
- I did not re-run the architect's or reviewer's original 25-mutant sweep against the new code;
  I instead directly verified (via `git stash` on just `src/fxbt/stats.py`) that the three D1
  tests fail against the pre-correction code and pass against the fix — see
  `docs/tasks/t_ac278231/TEST_HANDOFF.md`'s "Verifying the mutant-killing property" section for
  the exact commands and expected failures.
