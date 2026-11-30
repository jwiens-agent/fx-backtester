# OWNER_GUIDE — T7: SMA crossover example (t_d8c9a720)

## What changed and why

This adds the **first of the three built-in example trading algorithms**
the SPEC requires: a simple moving-average (SMA) crossover. It's the
classic "golden cross / death cross" strategy: go long when a fast SMA of
the closing price crosses above a slower SMA, go short when it crosses
below. It's intentionally the simplest of the three examples (RSI
mean-reversion and the Donchian/ATR/volume example come later), so it
also doubles as the reference "new algorithm in under 20 lines" template
for later tasks (the tutorial in a later task points at it).

Concretely it adds one new class, `fxbt.examples.sma_cross.SmaCross`,
registered with the name `sma_cross` and default parameters `fast=10`
(10-candle fast average), `slow=30` (30-candle slow average). Nothing
else in the codebase changed — no shared files were touched.

## How to run it on the Mac

```
cd fx-backtester   # the feat/t7-sma-cross branch
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q tests/examples/test_sma_cross.py
```

You should see `22 passed`. For the whole project's test suite:

```
.venv/bin/pytest -q
```

Expected: `849 passed` (this is a pure addition — nothing that existed
before changed, so the 827 pre-existing tests still pass unchanged).

There's no CLI to run yet for this task specifically — `fxbt list-algos`
and `fxbt run sma_cross ...` won't show/accept it until a later task
(T13, algorithm discovery) is implemented and merged; this task only adds
the algorithm class itself in the shape T13 expects to find.

## Step-by-step manual checks

1. **Run the test file.**
   ```
   .venv/bin/pytest -q tests/examples/test_sma_cross.py -v
   ```
   Expected: 22 lines, all `PASSED`, no `FAILED`/`ERROR`.

2. **Look at the algorithm in a Python shell** (optional, but a good way
   to see it work with your own eyes):
   ```
   .venv/bin/python3
   >>> from fxbt.synthetic import synthetic_candles
   >>> from fxbt.examples.sma_cross import SmaCross
   >>> from fxbt import backtest
   >>> candles = synthetic_candles(2000, start="2024-01-01", granularity="M1", seed=7)
   >>> result = backtest(SmaCross(), candles)
   >>> len(result.trades)
   ```
   Expected: a positive number of trades (dozens, on 2000 candles). Try
   `result.trades.direction` — you should see a mix of `1` (long) and
   `-1` (short).

3. **Check the "bad parameters" behavior.** Still in the shell:
   ```
   >>> SmaCross(fast=30, slow=10)
   ```
   Expected: `ValueError: fast must be < slow, got fast=30, slow=10`. This
   is the kind of thing that should fail loudly rather than silently
   produce a nonsense backtest.

4. **Confirm lint and formatting are clean:**
   ```
   .venv/bin/ruff check .
   .venv/bin/ruff format --check .
   ```
   Expected: `All checks passed!` / all files already formatted.

5. **Confirm nothing else changed.**
   ```
   git diff origin/main...HEAD --stat
   ```
   Expected: only `src/fxbt/examples/__init__.py`,
   `src/fxbt/examples/sma_cross.py`, and
   `tests/examples/test_sma_cross.py` listed as new files. No file under
   `docs/PLAN.md`, `src/fxbt/__init__.py`, `cli.py`, `commands/`, etc. is
   touched.

## Files worth reading, in order

1. `src/fxbt/examples/sma_cross.py` — the algorithm itself. Short: a
   constructor that validates `fast`/`slow`, and one `signals()` method
   that computes two SMAs and turns their crossings into long/short
   entries.
2. `tests/examples/test_sma_cross.py` — the test suite; the comment block
   near the top explains the hand-built series and the exact crossover
   indices it was designed to produce, which the rest of the file checks
   against.
3. `src/fxbt/examples/__init__.py` — just a docstring explaining the
   package is where T13 (later) will look for built-in algorithms; no
   logic.
4. `docs/tasks/t_d8c9a720/TEST_HANDOFF.md` — full by-hand trace of the
   SMA math for the fixture series, and the exact test-by-test
   walkthrough, if you want the arithmetic spelled out.

## Known limits / not tested here

- There's no CLI integration yet. `fxbt list-algos` / `fxbt run` won't
  know about `sma_cross` until the algorithm-discovery task (T13) is
  implemented; this task only shapes the class the way T13 expects
  (a `name` attribute, a callable `signals(candles)` method, constructor
  params with defaults).
- The "under ~20 lines" new-algorithm claim from the SPEC is about a
  user-supplied algorithm in a later tutorial task, not a claim made
  about this file (which is longer because of the parameter-validation
  helper and its docstring — correctness and clear errors were
  prioritized over brevity, per the project's review history).
- Performance (the 1M-candle-under-5s budget) is exercised by a later
  task's benchmark (T8), not by this one's tests, though a 2000-candle
  synthetic backtest in the test suite already runs in well under a
  second.
