# OWNER_GUIDE — T3 correction round 1 (card t_5594edf4)

## What changed and why

This is a fix-up round on top of T3 (`fxbt.Signals` / `fxbt.Algorithm` /
`fxbt.compute_signals` / `fxbt.assert_no_lookahead`), after the first
review (PR #5) found two real bugs and recommended three smaller
hardening fixes. In plain terms:

- **The lookahead checker had a false positive.** `assert_no_lookahead`
  is a safety net that catches an algorithm secretly peeking at future
  prices. It was comparing the `size` (bet size) number at *every*
  candle, but `size` is only meaningful where the algorithm actually
  places a trade (LONG/SHORT); elsewhere it can legitimately be
  undefined (`NaN`), e.g. during a warm-up period before an indicator
  has enough data. Since `NaN` never equals `NaN`, any honest algorithm
  with a NaN warm-up size was wrongly flagged as cheating. Now the size
  comparison only happens where there's an actual trade.
- **The per-candle (`on_candle`) path didn't check its inputs.** If your
  `on_candle` method accidentally returned something malformed — a
  fractional number, `True` instead of a number, a typo'd string, an
  out-of-range code — the old code would either silently turn it into a
  real (wrong!) trade, or crash with a raw, confusing Python/numpy error
  that didn't say which algorithm or candle was at fault. Now every
  return value is checked before it's used, and every error says which
  algorithm and which candle index caused it.
- **Three smaller fixes, recommended but not required:** an algorithm
  class that forgets to implement either required method now gets a
  clear error instead of a confusing default; a result that gets
  tampered with after being returned (e.g. someone pokes a bad value
  into the arrays afterward) is now caught; and the automatic name a
  class gets when you don't set one explicitly now handles acronyms like
  "SMA" or "RSI" sensibly (`sma_cross`, not `s_m_a_cross`).
- **A more realistic test.** The test proving the two ways of writing an
  algorithm (one fast/vectorized, one slow/per-candle) give identical
  results now actually depends on the price data, instead of using
  canned "always trade on day 1" logic that would pass even with a bug.

Nothing here changes the public behavior for a correctly-written
algorithm — it only tightens the error handling for malformed ones, and
fixes a checker that was wrongly rejecting some correct ones.

## How to run it on the Mac

```
cd fx-backtester              # the feat/t3-signals-algorithm branch
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Expected: `pytest -q` → `393 passed`; `ruff check` → "All checks
passed!"; `ruff format --check` → "32 files already formatted". There's
still no visible CLI behavior change (T3 is plumbing for the engine T4
builds next).

## Step-by-step manual checks

Using `.venv/bin/python` interactively (not part of the automated
suite):

1. **An honest algorithm with a NaN warm-up size now passes the
   checker.** Write a `signals()` that sets `size[i] = nan` for the
   first 10 candles (no entries yet) and a real number afterward, with
   entries only after candle 10. Run `fxbt.assert_no_lookahead(algo,
   candles)`. Expected: no error (this used to raise `AssertionError`
   before this round).
2. **A malformed `on_candle` return is now rejected with a clear
   message.** Write an `on_candle(self, i, candles)` that returns `1.5`
   at some index. Run it through `fxbt.compute_signals(algo, candles)`.
   Expected: `TypeError` whose message names your algorithm and the
   index — not a silent "becomes LONG with size 1.0", and not a raw
   numpy error.
3. **A bare subclass gets a clear error.** Write `class Foo(fxbt.Algorithm): pass`
   (no `signals`, no `on_candle`) and call `fxbt.compute_signals(Foo(),
   candles)`. Expected: `TypeError` naming `foo` — not the base class's
   generic `NotImplementedError`.
4. **Acronym names work.** Write `class SMACross: ...` with a bad
   `signals()` return (to trigger the name in an error message) and
   check the error mentions `sma_cross`, not `s_m_a_cross`.

## Files worth reading, in order

1. `src/fxbt/testing.py` — the one-line fix (B1): size comparison now
   gated to entry indices only. Read the comment above it for why.
2. `src/fxbt/algorithm.py` — the bulk of the change: new
   `_validate_on_candle_action`/`_validate_on_candle_size` (M1),
   `_revalidate_signals` (D3/m3), `_has_own_on_candle` (m2), and
   `_to_snake_case` (D2). Each function is small and single-purpose.
3. `tests/test_testing.py` — the three new B1 regression tests at the
   bottom of the file.
4. `tests/test_algorithm.py` — the new D2/m2/M1/D3/parity tests, in that
   order, at the bottom of the file.
5. `docs/tasks/t_5594edf4/TEST_HANDOFF.md` — the full test-by-test
   breakdown and mutant-kill recipes, if you want to verify a fix isn't
   just a vacuous assertion.

## Known limits / not tested here

- `assert_no_lookahead` still only checks a handful of cut points (the
  defaults, or whatever you pass); it's a strong practical check, not a
  mathematical proof an algorithm never peeks ahead.
- The revalidation in `compute_signals` is a second full pass over the
  action/size arrays on every call; for a very large backtest run in a
  tight loop this is a small, constant extra cost (not a correctness
  issue, just worth knowing it's there).
- There is still no trading engine (T4); none of this executes a real
  backtest yet.
- This round does not touch `src/fxbt/signals.py` at all — the
  architect's decision was to keep `Signals`'s arrays mutable and
  revalidate in `compute_signals` instead of making them read-only.
