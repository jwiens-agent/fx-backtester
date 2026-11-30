# T4 — Engine: fills and trade accounting — Tester handoff

Card: t_5d6e4c6f. Branch: `feat/t4-engine`. Files added: `src/fxbt/engine.py`,
`tests/test_engine.py`. No other files touched; `docs/PLAN.md` was not edited.

## Setup (exactly as typed)

```
cd <repo worktree>
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: both ruff commands print `All checks passed!` / `... files already
formatted` with exit code 0, and pytest prints **438 passed** (30 of those in
`tests/test_engine.py`) with no failures, no skips, no warnings-as-errors.

To run only the new tests: `.venv/bin/pytest -q tests/test_engine.py` →
**30 passed**.

## What `fxbt.engine` provides

- `backtest_signals(signals, candles, *, spread_pips=0.0, pip_size=None) -> BacktestResult`
- `backtest(algo, candles, *, spread_pips=0.0, pip_size=None) -> BacktestResult`
  (= `compute_signals(algo, candles)` then `backtest_signals(...)`)
- `Trades` — a frozen dataclass of numpy arrays, one row per trade, in exit
  order (fields listed in `docs/PLAN.md` §3.5).
- `BacktestResult` — `candles`, `trades`, `pip_size`, `spread_pips`,
  `ignored_last_signal`.

## Test cases and what they cover (AC6)

Each test below maps to a row of the §3.5 hand-computed table or to an
explicit Build/Acceptance bullet for T4. "Expected" is the exact value
asserted in the test; you don't need to recompute anything, but the numbers
are reproduced here so you can sanity-check them independently.

| Test | Input | Expected | Covers |
|---|---|---|---|
| `test_long_fills_at_next_open` | EUR_USD opens `1.1000..1.1040` step `0.0010`, closes = opens+`0.0005`; LONG@0, CLOSE@2 | entry `1.1010` @ idx1, exit `1.1030` @ idx3, net **+20.0** pips | Next-open fill, long accounting |
| `test_short` | same candles; SHORT@0, CLOSE@2 | net **−20.0** | Short accounting (sign flip) |
| `test_multiplier_and_spread` | LONG@0 size 2, CLOSE@2, `spread_pips=1.5` | gross 40.0, spread_cost 3.0, net **37.0** | Multiplier scales gross *and* spread cost (D7) |
| `test_jpy_pip_size` | USD_JPY opens `150.00,150.10,149.80,149.60`; SHORT@0, CLOSE@2 | entry 150.10, exit 149.60, net **+50.0**, `pip_size==0.01` | Fallback JPY pip size used, not the default 0.0001 |
| `test_reversal_then_end_of_data` | EUR_USD table candles; LONG@0, SHORT@2 | T1: long 1.1010→1.1030, **+20**, `reverse`; T2: short entry 1.1030@idx3, `end_of_data=True`, exit 1.1045@idx4, **−15**, `exit_signal_index==-1`; `cum_pips` = [20, 5] | Reversal opens+closes in one event, end-of-data close uses last `close`, exit_signal_index sentinel, cumulative pips |
| `test_last_bar_signal_is_ignored` | LONG@4 (last index of 5) | 0 trades, `ignored_last_signal=True` | Signal on the last candle cannot fill |
| `test_redundant_signals_keep_original_size` | LONG@0 size1, LONG@1 size3, CLOSE@2 | 1 trade, `size==1.0` (not 3) | Absolute state machine: redundant LONG is a no-op, size is from the original entry |
| `test_no_lookahead_only_open_i_plus_1_matters` | mutate `open[0]`/`close[0]` (the signal bar) to `999.0`, keep signal at 0 | identical `net_pips`/`entry_price` to the unmutated run | Fill depends only on `open[i+1]`, never on bar `i`'s own OHLC |
| `test_close_while_flat_is_a_no_op` | CLOSE@0 while flat | 0 trades | Extra case: CLOSE while flat |
| `test_many_reversals_in_a_row` | LONG,SHORT,LONG,SHORT,LONG at consecutive indices | 5 trades, directions `[1,-1,1,-1,1]`, first 4 `exit_reason=="reverse"`, last `"end_of_data"` | Extra case: many reversals in a row |
| `test_entry_second_to_last_candle_closes_at_end_of_data` | LONG at index `n-2` (3 of 5) | entry@idx4, exit@idx4 (same candle), `exit_reason=="end_of_data"` | Extra case: entry on second-to-last candle, closed at end of data on the last candle |
| `test_zero_events_gives_zero_trades` | all-NONE signals | every `Trades` array has length 0 | Extra case: zero events |
| `test_fill_is_not_at_the_signal_candle` | LONG@0 | `entry_price == open[1]`, `entry_price != open[0]` | Mutant: fill-at-same-candle |
| `test_wrong_pip_size_detected_by_jpy_case` | USD_JPY case | `net_pips == 50.0`, `!= 0.5` | Mutant: wrong (EUR-style) pip size on a JPY pair |
| `test_multiplier_is_applied_to_gross_and_net` | LONG size 2 | `gross_pips == 40.0` (not 20.0) | Mutant: multiplier ignored |
| `test_spread_is_subtracted_not_added` | `spread_pips=2.0` | `net_pips == 18.0`, `!= 22.0` | Mutant: spread sign flipped. Verified live: flipping `-` to `+` in `engine.py` fails exactly this test and `test_multiplier_and_spread` |
| `test_reversal_exit_reason_is_reverse_not_signal` | LONG@0, SHORT@2 | `exit_reason[0] == "reverse"` | Mutant: reversal mislabeled |
| `test_non_reversal_exit_reason_is_signal_not_reverse` | LONG@0, CLOSE@2 | `exit_reason[0] == "signal"` | Mutant: non-reversal mislabeled |
| `test_end_of_data_close_uses_last_close_not_last_open` | LONG@0, no close signal | `exit_price == close[-1]`, `!= open[-1]`, `end_of_data=True`, `exit_signal_index==-1` | Mutant: end-of-data close uses the wrong price/index |
| `test_backtest_signals_has_no_python_loop_over_candles` | 200,000 synthetic candles, `Candles.__getitem__` monkeypatched to raise | runs in **< 0.5 s** without raising | AC: vectorized, no per-candle Python loop or slicing |
| `test_backtest_runs_algorithm_then_backtests` | a tiny vectorized algorithm | `backtest()` gives the same trade as calling `compute_signals` + `backtest_signals` by hand | `backtest()` composes the two steps |
| `test_backtest_signals_requires_candles_instance` | a plain list instead of `Candles` | `TypeError` mentioning "Candles" | Input validation |
| `test_backtest_signals_requires_signals_instance` | a plain list instead of `Signals` | `TypeError` mentioning "Signals" | Input validation |
| `test_backtest_signals_length_mismatch_raises` | `Signals` of length 4 vs. 5 candles | `ValueError` mentioning "length" | Input validation |
| `test_backtest_signals_rejects_non_finite_spread` | `spread_pips=nan` | `ValueError` mentioning "spread_pips" | Input validation |
| `test_backtest_signals_rejects_bad_spread_type` | `spread_pips="1.0"` (a string) | `TypeError` mentioning "spread_pips" | Input validation |
| `test_backtest_signals_rejects_non_positive_pip_size` | `pip_size=0.0` | `ValueError` mentioning "pip_size" | Input validation |
| `test_backtest_signals_rejects_negative_pip_size` | `pip_size=-0.0001` | `ValueError` mentioning "pip_size" | Input validation |
| `test_backtest_signals_rejects_bad_pip_size_type` | `pip_size="x"` (a string) | `TypeError` mentioning "pip_size" | Input validation |
| `test_backtest_signals_rejects_empty_candles` | an empty (0-length) `Candles`/`Signals` pair | `ValueError` mentioning "at least one candle" | Edge case: zero candles |

## Manual mutant check the tester can reproduce

To independently confirm the suite is not vacuous, flip the subtraction in
`net_pips = gross_pips - spread_cost_pips` (in `src/fxbt/engine.py`) to a `+`
and re-run `tests/test_engine.py`. Expect exactly
`test_multiplier_and_spread` and `test_spread_is_subtracted_not_added` to
fail (confirmed during development — see commit history / this handoff).
Revert the change afterward; it must not be committed.

## Edge cases and failure paths already covered

- NaN `size` at a non-entry bar is legal (the engine never reads `size` at a
  non-entry index; the §3.4 contract only requires finite positive sizes
  where an entry is set, and `fxbt.signals`/`fxbt.algorithm` already enforce
  that upstream — `engine.py` adds no extra restriction here).
- Zero candles: `backtest_signals` raises `ValueError` ("at least one
  candle") — directly tested in `test_backtest_signals_rejects_empty_candles`
  (an empty `Candles` can be constructed; T2's validation has no minimum
  length).
- `pip_size=None` (the default) resolves via `fallback_pip_size`, exercised
  implicitly by every table test that doesn't pass `pip_size=`.

## Not covered / known limits

- No test calls the real `fxbt.stats`/`fxbt.report` modules — those are
  separate tasks (T5+) and not part of T4's scope.
- Performance is asserted at `< 0.5 s` for 200k candles on whatever machine
  CI/the tester runs on; this is well inside the 1M-candle/5s budget in AC8
  but is not itself the AC8 benchmark (that's T8).
