# T4 — Engine: fills and trade accounting — Owner guide

## What changed and why

This adds the piece that turns "buy here, close there" signals into actual
trades with real P&L: `src/fxbt/engine.py`. Earlier tasks (T2, T3) gave us
candle data and a way for an algorithm to say "go long" or "go short" or
"close" at each candle. This task is the accountant: it decides exactly when
a trade opens, when it closes, what price it used, and how many pips it made
or lost — including the tricky bits (JPY pip size, position multipliers,
spread cost, reversals, and what happens to a position still open when the
data runs out).

The rules are fixed by the spec (`docs/PLAN.md` §3.5) and come with a
hand-computed table of expected numbers, which this implementation and its
tests both follow exactly.

## How to run it on the Mac

```
cd <repo>
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -q
```

You should see `All checks passed!` from ruff and `438 passed` from pytest,
in well under 2 seconds — nothing in this task touches the network.

There's no new CLI command yet (that comes later, in T15); for now the only
way to see this working is Python or the test suite.

## Step-by-step manual checks

1. **Run the new tests in isolation and read the names.**
   `.venv/bin/pytest -q tests/test_engine.py -v`
   Expected: 30 tests, all passing, with names like
   `test_long_fills_at_next_open`, `test_reversal_then_end_of_data`,
   `test_jpy_pip_size`. Each name describes one rule from the spec table.

2. **Try the engine from a Python prompt** (`.venv/bin/python3`):
   ```python
   import numpy as np
   from fxbt.candles import Candles
   from fxbt.signals import Signals
   from fxbt.engine import backtest_signals

   opens = np.array([1.1000, 1.1010, 1.1020, 1.1030, 1.1040])
   closes = opens + 0.0005
   c = Candles(
       time=np.arange(5, dtype=np.int64) * 60,
       open=opens, high=np.maximum(opens, closes) + 0.0001,
       low=np.minimum(opens, closes) - 0.0001, close=closes,
       volume=np.ones(5, dtype=np.int64),
       instrument="EUR_USD", granularity="M1",
   )
   action = np.zeros(5, dtype=np.int8)
   action[0] = Signals.LONG
   action[2] = Signals.CLOSE
   result = backtest_signals(Signals(action), c)
   print(result.trades.net_pips)   # expect [20.]
   print(result.trades.entry_price, result.trades.exit_price)  # 1.101, 1.103
   ```
   Expected output: `net_pips` is `[20.]`, matching the spec table's "Long,
   next-open fill" row exactly.

3. **Confirm the mutant resistance claim yourself (optional, 2 minutes).**
   Open `src/fxbt/engine.py`, find the line
   `net_pips = gross_pips - spread_cost_pips`, and change the `-` to a `+`.
   Run `.venv/bin/pytest -q tests/test_engine.py`. Expect exactly two
   failures: `test_multiplier_and_spread` and
   `test_spread_is_subtracted_not_added`. Change it back to `-` and confirm
   the suite is green again. This demonstrates the tests aren't just
   checking "it runs" — they catch a real accounting bug.

## Files worth reading, in order

1. `src/fxbt/engine.py` — the implementation. Read `backtest_signals` first
   (the public entry point and its validation), then `_compute_trades` (the
   actual state machine: find the events, walk the open/close/reversal
   logic, compute pips). The comments explain *why* each numpy trick is
   there, especially the state-machine mapping and the open/close pairing.
2. `tests/test_engine.py` — the test suite. The top half reproduces every
   row of the spec's hand-computed table one test at a time; the middle
   section adds the extra required cases (CLOSE while flat, many reversals,
   end-of-data, zero events); the "mutant-resistance" section intentionally
   pins individual rules (fill timing, pip size, multiplier, spread sign,
   reversal labeling) so a single wrong line of code fails a specific test,
   not just "something."
3. `docs/tasks/t_5d6e4c6f/TEST_HANDOFF.md` — the full test-by-test
   breakdown for the tester, with the exact expected numbers.

## Known limits / not tested here

- This task only covers the accounting engine. Nothing about stats
  (win rate, drawdown — that's T5), reports, or the CLI is touched.
- Performance is checked at 200,000 candles (< 0.5 s) here, which is well
  inside the spec's 1,000,000-candle / 5-second budget, but the official
  AC8 benchmark with the 1M-candle number recorded in `docs/BENCHMARK.md` is
  T8's job, not this one.
- The "zero-length candles" edge case raises a clear `ValueError`; it isn't
  a case that can occur through the normal CLI/fetch path, but the engine
  guards against it directly in case a future caller passes an empty slice.
