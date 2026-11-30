# OWNER_GUIDE — T5: stats and equity curve (card t_f2d8c747)

## What changed and why

The engine (T4) already turns a signal series into a list of trades with their pip results. T5
adds the layer on top of that: `fxbt.stats.compute_stats(result)` turns those trades into one
summary dict (win rate, average win/loss, profit factor, max drawdown, best/worst trade, and a
handful of counts and timestamps), and `fxbt.stats.equity_curve(result)` turns them into a
`(time, cumulative_pips)` curve suitable for a chart. Nothing downstream (reports, CLI) is wired
up yet — that is T9 and later. This task only adds the one new file, `src/fxbt/stats.py`, plus its
tests. It touches no other source file.

## How to run it on the Mac

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester   # wherever you pull the PR branch
git fetch origin
git checkout feat/t5-stats
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expected: **630 passed**, 0 failed (ran at HEAD after the D1/D2 correction round, card
`t_ac278231`; see `docs/tasks/t_ac278231/OWNER_GUIDE.md` for that round's detail).
`.venv/bin/ruff check .` and `.venv/bin/ruff format --check .` should both report clean.

## Step-by-step manual checks

These use the Python REPL so you can see the actual numbers, not just a test's pass/fail.

1. **Run the hand-computed example from the plan.**

   ```
   .venv/bin/python3 - <<'PYEOF'
   import numpy as np
   from fxbt.candles import Candles
   from fxbt.engine import backtest_signals
   from fxbt.signals import Signals
   from fxbt.stats import compute_stats, equity_curve

   # 5 long round trips, net pips +20, -10, +5, -15, 0 (pip_size=1, no spread)
   n = 16
   opens = np.zeros(n)
   pips = [20.0, -10.0, 5.0, -15.0, 0.0]
   action = np.zeros(n, dtype=np.int8)
   for i, p in enumerate(pips):
       b = i * 3
       opens[b] = opens[b + 1] = 100.0 + i * 1000.0
       opens[b + 2] = opens[b + 1] + p
       action[b] = Signals.LONG
       action[b + 1] = Signals.CLOSE
   opens[-1] = opens[-2]
   c = Candles(time=np.arange(n) * 60, open=opens, high=opens + 1, low=opens - 1,
               close=opens, volume=np.ones(n, dtype=np.int64),
               instrument="EUR_USD", granularity="M1")
   result = backtest_signals(Signals(action), c, pip_size=1.0)
   print(compute_stats(result))
   PYEOF
   ```

   Expected output includes `'trades': 5, 'wins': 2, 'losses': 2, 'breakeven': 1,
   'total_pips': 0.0, 'win_rate': 0.4, 'avg_win': 12.5, 'avg_loss': -12.5, 'profit_factor': 1.0,
   'max_drawdown_pips': 20.0, 'best_trade': 20.0, 'worst_trade': -15.0`. This is the exact example
   from `docs/PLAN.md` §8 T5.

2. **Check the zero-trades edge case doesn't crash or divide by zero.** In the same REPL session,
   build a `Candles`/`Signals` pair with no signals at all, call `compute_stats`, and confirm
   `win_rate`, `avg_win`, `avg_loss`, `profit_factor`, `best_trade`, `worst_trade` all print `None`
   rather than raising or printing `nan`/`inf`.

3. **Check the equity curve shape.** Call `equity_curve(result)` on the result from step 1 and
   confirm: the first `time` entry is `numpy.datetime64('1970-01-01T00:00:00')` (epoch 0) with
   `cum_pips == 0.0`, there are 5 more points (one per trade exit) whose `cum_pips` values are
   `20.0, 10.0, 15.0, 0.0, 0.0` in order (the running cumulative sum), and the array has a final
   point. Run `len(equity_curve(result)[0])` and expect `6` or `7` depending on whether the last
   trade's exit candle is also the last candle (here it is not, since the series has trailing
   candles, so expect 7: 1 start + 5 exits + 1 final carry-forward point). When the last exit *is*
   at `time[n-1]`, the carry-forward point is correctly omitted (D2, owner decision on PR #9); see
   `docs/tasks/t_ac278231/OWNER_GUIDE.md`.

4. **Run the full suite once more and read the count.** `.venv/bin/pytest -q` should print
   `630 passed` with nothing failed or skipped.

## Files worth reading, in order

1. `docs/PLAN.md` §3.6 and §8 T5 — the contract and acceptance criteria this task implements; read
   this first so the rest makes sense.
2. `src/fxbt/engine.py` — not changed, but `compute_stats`/`equity_curve` take a `BacktestResult`
   from this module, so it's worth knowing the shape of `Trades` (array of `net_pips`,
   `exit_index`, `cum_pips`, etc.) before reading `stats.py`.
3. `src/fxbt/stats.py` — the new implementation. `compute_stats` is a sequence of numpy
   reductions (`count_nonzero`, `mean`, `sum`, `max`/`min` on the running peak minus the curve for
   drawdown) with `None` guards for the no-trades/no-wins/no-losses cases. `equity_curve` builds the
   `(time, cum_pips)` arrays by concatenating the start point, the exit points, and (conditionally)
   a final carry-forward point.
4. `tests/test_stats.py` — the 23 tests. Worth skimming the `_result_with_net_pips` helper at the
   top: it's the one piece of non-obvious machinery, since it builds a real `Candles`/`Signals`
   pair whose trades produce an arbitrary, chosen sequence of `net_pips` values, so the hand-
   computed table in the plan can be tested against the real engine rather than a mocked
   `BacktestResult`.

## Known limits and anything not tested

- `compute_stats` and `equity_curve` are not yet wired into any CLI command or report writer — that
  is T9 (`report/run_report.py`) and later. This task only adds the library functions and their
  unit tests.
- The "all losses" edge case (mirror of "all wins") was not separately asserted as its own test at
  the time this guide was first written; the tester's round-1 verification pass (card
  `t_f2d8c747`, `tests/test_t5_tester_verification.py::test_all_losses_gives_null_avg_win_and_zero_profit_factor`)
  added that coverage, and the D1 correction round (card `t_ac278231`) added further hardening
  tests for the breakeven/profit_factor/drawdown/key-set/dtype gaps the reviewer found. This gap is
  closed.
- Performance was not specially profiled for this task; `compute_stats`/`equity_curve` are O(trades)
  vectorized numpy, consistent with the engine's own vectorization, but no large-N timing test was
  added here (that is T8's job, and T8 covers `compute_signals` + `backtest_signals` + `compute_stats`
  together).
- I manually mutated `stats.py` twice during development (wrong win_rate denominator, wrong
  drawdown formula) and reran the test file to confirm the new tests fail under those mutants, then
  reverted. I did not similarly mutant-test every single line (e.g. the `best_trade`/`worst_trade`
  `np.max`/`np.min` swap, or the breakeven `==` vs `>=`/`<=` boundary), though
  `test_breakeven_not_counted_as_win_or_loss` and the hand-computed test together do constrain those.
