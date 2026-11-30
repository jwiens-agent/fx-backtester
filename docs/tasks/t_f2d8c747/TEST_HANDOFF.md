# TEST_HANDOFF — T5: stats and equity curve (card t_f2d8c747)

Branch: `feat/t5-stats`. Developer head commit: see `git log -1` after checkout (reported in
the review handoff/PR). Base: `origin/main` at `36100ac` (T1–T4, T10 merged).

## Setup (exactly as typed)

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester   # or wherever you checked the PR branch out
git fetch origin
git checkout feat/t5-stats
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` → "All checks passed!"; `ruff format --check` → "46 files already
formatted" (no reformat needed); `pytest -q` → **612 passed**, 0 failed, 0 skipped.

To run only the new module's tests: `.venv/bin/pytest -q tests/test_stats.py` → **23 passed**.

## What T5 adds

- `src/fxbt/stats.py`: `compute_stats(result) -> dict` and `equity_curve(result) -> (time, cum_pips)`,
  exactly per `docs/PLAN.md` §3.6. No other source file was touched (frozen files — `cli.py`,
  `__init__.py`, `__main__.py`, `commands/`, `tests/conftest.py`, `pyproject.toml`, `.github/`,
  `README.md` — are byte-identical to `origin/main`; confirm with
  `git diff origin/main -- src/fxbt/__init__.py cli.py __main__.py src/fxbt/commands tests/conftest.py pyproject.toml` →
  empty output).
- `tests/test_stats.py`: 23 new tests.

## Test cases and the acceptance criterion each covers

All cases use `fxbt.engine.backtest_signals` to build a real `BacktestResult` (never a hand-built
dict), so the test is exercising `compute_stats`/`equity_curve` against the engine's actual output
shape.

1. **`test_hand_computed_sequence_counts_and_totals`** — Input: a `BacktestResult` whose trades'
   `net_pips` are exactly `[+20, -10, +5, -15, 0]` (built via the `_result_with_net_pips` helper,
   which chains 5 long round-trips at `pip_size=1.0`, `spread_pips=0.0`, one per 3-candle block, so
   each trade's `net_pips` is driven directly by the open-price gap). Expected: `trades=5`,
   `wins=2`, `losses=2`, `breakeven=1`, `total_pips≈0.0`. Covers §3.6 "Counts and totals" exactly on
   the plan's own hand-computed sequence.
2. **`test_hand_computed_sequence_rates_and_averages`** — Same result. Expected: `win_rate≈0.4`,
   `avg_win≈12.5`, `avg_loss≈-12.5`, `profit_factor≈1.0`. Covers §3.6 "Averages and ratios" and the
   PLAN §8 T5 Acceptance bullet verbatim.
3. **`test_hand_computed_sequence_drawdown_and_extremes`** — Same result. Expected:
   `max_drawdown_pips≈20.0` (curve `[0,20,10,15,0,0]`, peak 20 → trough 0), `best_trade≈20.0`,
   `worst_trade≈-15.0`. Covers §3.6 "Extremes" and the PLAN's drawdown example.
4. **`test_hand_computed_sequence_long_short_counts`** — Same result (all entries are LONG by
   construction). Expected: `long_trades=5`, `short_trades=0`. Covers the `long_trades`/
   `short_trades` keys.
5. **`test_zero_trades_gives_nulls_and_zero_drawdown`** — Input: 5 candles, no signals at all (0
   trades). Expected: `win_rate`, `avg_win`, `avg_loss`, `profit_factor`, `best_trade`,
   `worst_trade` are all `None`; `total_pips=0.0`; `max_drawdown_pips=0.0`. Covers the "zero trades"
   edge case from PLAN §8 T5 Acceptance.
6. **`test_all_wins_gives_null_profit_factor`** — Input: 3 all-winning trades (`[10, 5, 2.5]`).
   Expected: `losses=0`, `profit_factor is None` (not a `ZeroDivisionError`, not `inf`). Covers the
   "all wins" edge case and the profit-factor-division-by-zero lesson.
7. **`test_one_trade`** — Input: a single `+7.0` trade. Expected: `trades=1`, `win_rate=1.0`,
   `avg_loss is None`, `profit_factor is None`, `max_drawdown_pips=0.0`. Covers the "one trade" edge
   case.
8. **`test_metadata_keys`** — Input: 5 M1 candles starting at epoch 0, one LONG/CLOSE pair.
   Expected: `candles=5`, `first_time="1970-01-01T00:00:00Z"`, `last_time="1970-01-01T00:04:00Z"`,
   `end_of_data_closes=0`, `ignored_last_signal is False`. Covers the §3.6 "Metadata" keys.
9. **`test_ignored_last_signal_last_bar`** — Input: a LONG signal on the last candle (can't fill).
   Expected: `ignored_last_signal is True`, `trades=0`. Covers the ignored-last-signal metadata flag
   flowing through from `BacktestResult`.
10. **`test_end_of_data_close_is_counted`** — Input: a LONG with no CLOSE, open at end of data.
    Expected: `end_of_data_closes=1`.
11. **`test_values_are_plain_python_scalars`** — Checks every numeric key's Python `type(...)` is
    exactly `int`/`float` (not `np.int64`/`np.float64`) and the boolean/string keys are `bool`/`str`.
    Expected: all pass — this guards JSON/CSV serialization later (T9/T15) against numpy-typed
    leakage.
12. **`test_compute_stats_rejects_non_result`** — Input: a plain `dict`, not a `BacktestResult`.
    Expected: `TypeError`. Covers input validation.
13. **`test_compute_stats_rejects_empty_candles`** — Input: a `BacktestResult` with `candles`
    sliced to length 0. Expected: `ValueError`. Covers input validation on malformed/degenerate
    input (there is always ≥ 1 candle in practice, but the function must not divide by zero or
    index `time[-1]` on empty input; it must fail loudly instead).
14. **`test_win_rate_denominator_is_all_trades_not_wins_plus_losses`** — **Mutant check.** Asserts
    `win_rate == 2/5` (all trades) and explicitly `!= 2/4` (wins+losses only, excluding breakeven).
    I verified this test fails (catches the mutant) when `compute_stats` is changed to divide by
    `wins + losses` instead of `trades` — confirmed locally by patching stats.py to that mutant and
    re-running `tests/test_stats.py`, which failed as expected, then reverting.
15. **`test_breakeven_not_counted_as_win_or_loss`** — Input: `[0.0, 0.0, 5.0]`. Expected: `wins=1`,
    `losses=0`, `breakeven=2`. Covers the "breakeven counted as win/loss" lesson directly.
16. **`test_profit_factor_zero_losses_is_null_not_division_error`** — Input: `[3.0, 4.0]` (no
    losses). Expected: `profit_factor is None`, no exception. Covers the
    profit-factor-division-by-zero lesson directly (also covered by #6).
17. **`test_max_drawdown_is_peak_to_trough_not_total_loss`** — **Mutant check.** Asserts
    `max_drawdown_pips` differs from both `abs(total_pips)` and `abs(worst_trade)` on the hand
    sequence (where all three happen to differ: drawdown 20, total 0, worst 15). I verified this
    test (plus #3) fails when `compute_stats` is changed to a wrong-drawdown mutant
    (`abs(min(net_pips))` instead of the peak-to-trough curve walk) — confirmed locally the same
    way as #14.
18. **`test_equity_curve_shape_with_trades`** — Input: 5 candles, one LONG/CLOSE pair. Checks
    `time_arr[0] == candles.time[0]` with `cum_pips[0] == 0`, a point at the trade's exit time
    matching `net_pips[0]`, and a final point at `candles.time[-1]` carrying the value forward.
    Covers the §3.6 equity-curve shape bullet exactly.
19. **`test_equity_curve_zero_trades`** — Input: 5 candles, no signals. Expected: a flat curve, all
    zeros, first point at `time[0]`, last at `time[-1]`. Covers the "flat line, zero trades" shape
    case (also the input T9 will need for an empty-trades HTML chart).
20. **`test_equity_curve_multiple_trades_matches_cum_pips`** — Input: the 5-trade hand sequence.
    Checks the curve's interior points equal `trades.cum_pips` exactly, in order.
21. **`test_equity_curve_no_final_duplicate_when_last_trade_closes_at_end`** — Input: a LONG with no
    CLOSE (closes at end of data, so the last trade's `exit_index == n - 1`). Expected: exactly 2
    points (`time[0]` and the one exit point), i.e. the function does **not** append a duplicate
    final point when the last trade already exited on the final candle.
22. **`test_equity_curve_is_realized_only_no_mark_to_market`** — Checks the point right after a
    trade's exit is exactly that trade's `net_pips`, not a different value. Documents/locks D8
    (realized-only equity, no mark-to-market).
23. **`test_equity_curve_rejects_non_result`** — Input: a plain `object()`. Expected: `TypeError`.

## Edge cases and failure paths checked

- Zero trades (nulls + zero drawdown): #5, #19.
- All wins / all losses path (only "all wins" built; "all losses" is symmetric and not separately
  asserted — note this as a minor gap if you want extra coverage).
- One trade: #7.
- Breakeven trades not miscounted: #14, #15.
- Division-by-zero avoided for `profit_factor`: #6, #16.
- Non-`BacktestResult` input: #12, #23 (`TypeError`).
- Degenerate empty-candles input: #13 (`ValueError`).
- Equity curve's "no duplicate final point" branch: #21.
- Return types are plain Python scalars, not numpy scalars: #11 (this matters for T9's JSON/CSV
  writer, which is not part of this task but will consume these dicts).

## Acceptance criteria from PLAN.md §8 T5, verified against

- Hand-computed stats for `[+20, -10, +5, -15, 0]`: total 0; wins 2, losses 2, breakeven 1; win_rate
  0.4; avg_win 12.5; avg_loss −12.5; profit_factor 1.0; max_drawdown 20; best 20; worst −15 — **all
  verified**, tests #1–#3.
- Edge cases: zero trades (nulls, drawdown 0); all wins (profit_factor null); one trade — **all
  verified**, tests #5–#7.
- Equity curve shape (first point at `time[0]` = 0, one point per exit, final point at `time[n-1]`)
  — **verified**, tests #18–#21.

## Full-suite command and expected count

```
.venv/bin/pytest -q
```

Expected: **612 passed**, 0 failed, 0 skipped (589 that existed before this task + 23 new in
`tests/test_stats.py`).

## CI

Push the branch, let CI run on the PR, then confirm on the **exact head SHA**:

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
```

Expected: `lint`, `test (3.11)`, `test (3.13)`, and `ci` all `conclusion: success` for that SHA.
