# OWNER_GUIDE — T3: signals and the algorithm contract (card t_ca97aa12)

## What changed and why

T2 gave us price data (`Candles`). T3 is the next layer up: the contract
*between a trading algorithm you write and the backtester*. Concretely,
it adds three small files:

- `fxbt.Signals` — a tiny container that says, for every candle, "do
  nothing / go long / go short / close" plus how big a bet to place. This
  is the only thing an algorithm hands back to fx-backtester.
- `fxbt.Algorithm` / `fxbt.compute_signals(algo, candles)` — lets you
  write an algorithm either as one vectorized function over the whole
  price series (fast, preferred) or as a simple "look at this one candle"
  function (`on_candle`), whichever is easier for the algorithm you're
  writing. Both end up producing the same `Signals` object.
- `fxbt.assert_no_lookahead(algo, candles)` — a safety check you can run
  on any algorithm you write, which fails loudly if the algorithm is
  secretly peeking at future prices (an easy mistake to make by accident
  in vectorized numpy code, and one that would make a backtest lie to
  you about how profitable a strategy really is).

There is no CLI change yet and no visible output difference — T3 is
plumbing that T4 (the actual trade-accounting engine) and the example
algorithms (T7, T16, T17) build on next.

## How to run it on the Mac

```
cd fx-backtester              # the feat/t3-signals-algorithm branch
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

You should see `393 passed` and no errors (300 from T1/T2, 52 from T3's
original implementation, 11 from the tester's verification round, and 30
from correction round 1 — see `docs/tasks/t_5594edf4/OWNER_GUIDE.md` for
what changed in round 1). There's no visible CLI
behavior to click through yet (that's still `fxbt fetch`/`run` printing
"not implemented yet", unchanged from T1/T2).

## Step-by-step manual checks

Since there's no CLI surface yet, "manual checking" here means running a
few lines of Python and looking at the result. Using
`.venv/bin/python` as a quick interactive sanity check (not part of the
automated suite):

1. **A hand-written algorithm, no special base class needed.**
   Write a class with just a `signals(candles)` method that returns a
   `fxbt.Signals`, and pass it to `fxbt.compute_signals(algo, candles)`.
   Expected: it runs and returns a `Signals` object the same length as
   the candles — no need to inherit from anything.
2. **`assert_no_lookahead` catches a cheating algorithm.** Write an
   algorithm whose `signals()` uses `np.roll(candles.close, -1)` (i.e. it
   peeks one candle into the future) and run
   `fxbt.assert_no_lookahead(algo, candles)` on it.
   Expected: it raises an `AssertionError` that names the algorithm and
   the index where it first disagrees with itself.
3. **The same check passes for an honest algorithm.** Run
   `assert_no_lookahead` on a real SMA-crossover-style algorithm that
   only ever looks at `candles[: i+1]`.
   Expected: no error.
4. **`from_masks` precedence.** Build
   `Signals.from_masks(5, long_entry=[True, False, ...], exit=[True, False, ...])`
   with both set at index 0.
   Expected: index 0's action is LONG, not CLOSE (an entry always wins
   over an exit on the same candle).

## Files worth reading, in order

1. `src/fxbt/signals.py` — the `Signals` class and `from_masks`. This is
   the core data contract; read this first.
2. `src/fxbt/algorithm.py` — `Algorithm` base class + `compute_signals`,
   which dispatches to either the vectorized or per-candle form.
3. `src/fxbt/testing.py` — `assert_no_lookahead`, the no-lookahead safety
   check.
4. `tests/test_signals.py`, `tests/test_algorithm.py`,
   `tests/test_testing.py` — in that order, these show exactly what's
   guaranteed (and what fails) for each piece above.

## Known limits / not tested here

- There is still no actual trading engine (T4) — `Signals` describes
  intent, but nothing executes a trade yet. You cannot run a real
  backtest end to end until T4–T5 land.
- `assert_no_lookahead` only checks what it's told to check (a handful of
  default cut points, or whatever `cuts=` you pass); it is a strong
  practical check, not a mathematical proof that an algorithm never
  peeks ahead in every possible case.
- No example algorithms exist yet (T7/T16/T17 add those); T3 only adds
  the contract they will implement against.
