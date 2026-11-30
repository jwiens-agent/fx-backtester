# TEST_HANDOFF — T5 correction round 1 (card t_ac278231, PR #9)

Branch: `feat/t5-stats`. Repo: `/Users/jwiens/hermes-workspace/repos/fx-backtester`.

## Setup (exactly as typed)

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester   # or wherever you check out the branch
git fetch origin
git switch -C review/t_ac278231 origin/feat/t5-stats
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Full suite

```
.venv/bin/pytest -q
```

Expected: **630 passed**, 0 failed, 0 skipped (622 before this round + 8 new tests in
`tests/test_stats.py`).

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Expected: both clean (`All checks passed!`, `47 files already formatted`).

## What changed this round

Only `src/fxbt/stats.py` and `tests/test_stats.py` changed in source/tests (plus two docs files
under `docs/tasks/t_f2d8c747/` — a correction, not new scope — and this round's own
`docs/tasks/t_ac278231/{OWNER_GUIDE,TEST_HANDOFF}.md`). No frozen file (`docs/PLAN.md`, `SPEC.md`,
`engine.py`, `signals.py`, `algorithm.py`, `candles.py`, `src/fxbt/cli.py`, `__init__.py`,
`__main__.py`, `commands/`, `tests/conftest.py`, `pyproject.toml`, `.github/`, `README.md`) was
touched:

```
git diff origin/main...HEAD --stat -- docs/PLAN.md SPEC.md src/fxbt/engine.py src/fxbt/signals.py \
  src/fxbt/algorithm.py src/fxbt/candles.py src/fxbt/cli.py src/fxbt/__init__.py \
  src/fxbt/__main__.py src/fxbt/commands tests/conftest.py pyproject.toml README.md .github
```
→ expect empty output.

## D1 (owner decision, option A): what to verify and why

The owner decided D1 as "option A": `compute_stats` classifies wins/losses/breakeven on
`round(net_pips, 6)` (the same rounding `docs/PLAN.md` §3.13 uses for report output), and every
derived stat (`win_rate`, `avg_win`, `avg_loss`, `profit_factor`, `best_trade`, `worst_trade`,
`max_drawdown_pips`) is computed from that same rounded array. `fxbt.engine` (T4) is untouched —
`trades.net_pips`/`trades.cum_pips` stay raw; only `stats.py`'s own internal view is rounded.

### Test case 1: a 1-pip EUR_USD move with spread 1.0 is breakeven, not a loss

- **What to test:** `tests/test_stats.py::test_one_pip_move_equal_to_spread_is_breakeven_not_a_loss`.
- **Input:** a single LONG EUR_USD round trip, entry 1.1, exit 1.1001 (exactly 1 pip at pip_size
  1e-4), `spread_pips=1.0`.
- **Exact expected result:** `result.trades.net_pips[0]` is *not* exactly `0.0` (it's real float
  noise, about `-1.1e-13`), yet `compute_stats(result)` reports `losses == 0`, `wins == 0`,
  `breakeven == 1`.
- **Acceptance criterion:** PLAN §3.6 `breakeven (net == 0)`, D1 (owner decision, PR #9 comment
  7283218970).
- **Must fail on old code:** yes — classifying on the raw `net_pips` makes this trade a loss
  (`losses == 1`). Verified by hand: stashing the pre-correction `stats.py` and rerunning this
  exact test gives `assert 1 == 0` (the pre-correction code counts it as a loss).

### Test case 2: a +19 win followed by a spread-matched breakeven gives `profit_factor = None`

- **What to test:**
  `tests/test_stats.py::test_win_then_spread_matched_breakeven_gives_null_profit_factor`.
- **Input:** two sequential LONG EUR_USD trades, both resetting entry to 1.1: trade 1 nets +19
  pips (a 20-pip move minus the 1.0 spread), trade 2 is the same 1-pip/spread-1.0 setup as test
  case 1 (noisy near-zero net).
- **Exact expected result:** `stats["wins"] == 1`, `stats["losses"] == 0`,
  `stats["breakeven"] == 1`, `stats["profit_factor"] is None`.
- **Acceptance criterion:** PLAN §3.6 `profit_factor ... null if there are no losses`; the card's
  explicit mutant case ("profit_factor null, not 1.7e14").
- **Must fail on old code:** yes — the pre-correction code counts trade 2 as a loss of about
  `-1.1e-13` pips, so `profit_factor = 19 / 1.1e-13 ≈ 1.7e14` instead of `None`. Verified by hand
  the same way as case 1 (`assert 1 == 0` on the `losses` assertion with the old code).

### Test case 3: a 5-digit-grid random walk has zero misclassified trades vs. an exact oracle

- **What to test:**
  `tests/test_stats.py::test_grid_random_walk_classification_matches_exact_decimal_oracle`.
- **Input:** for each of spreads `0.5`, `1.0`, `2.0`: 300 sequential EUR_USD trades on the 5-digit
  (0.00001) price grid, generated from a fixed-seed (`12345`) random walk of integer ticks, with
  every 7th trade's delta forced to land exactly on the win/loss boundary
  (`delta_ticks == direction * spread * 10`, i.e. the trade's exact decimal net pips is 0). An
  independent oracle recomputes each trade's net pips directly from the integer ticks using
  Python's `Decimal` (so it has no float rounding error at all) and classifies with
  `Decimal.quantize(..., ROUND_HALF_EVEN)` to 6 dp — the Decimal equivalent of `round(x, 6)`.
- **Exact expected result:** for every spread, `compute_stats(result)["wins"]`,
  `["losses"]` and `["breakeven"]` exactly equal the oracle's independently-computed counts (the
  test asserts the summed absolute difference across all three buckets is `0`).
- **Acceptance criterion:** the card's explicit requirement, "a 5-digit grid random-walk run at
  spreads 0.5/1.0/2.0 has zero misclassified trades vs an exact-decimal oracle".
- **Must fail on old code:** yes — verified by hand: stashing the pre-correction `stats.py` and
  rerunning this test gives `assert 90 == 0` (90 of the 300 boundary-adjacent trades per spread are
  misclassified by the raw-float comparison across the three spreads tested in that run).

## D2 (owner decision, yes): what to verify

`equity_curve` keeps omitting the duplicate final equity point when the last trade's exit is
already at `time[n-1]` (every end-of-data close is exactly this case).

- **What to test:**
  `tests/test_stats.py::test_equity_curve_no_final_duplicate_when_last_trade_closes_at_end`
  (pre-existing test, now also pinned by the updated `equity_curve` docstring).
- **Input:** a single LONG signal on the first candle of a 5-candle series with no CLOSE signal
  (so it closes at end of data, i.e. `exit_index[-1] == len(c) - 1`).
- **Exact expected result:** `len(time_arr) == 2` (the start point at `time[0]` and the one exit
  point at `time[n-1]`; no third carry-forward point).
- **Acceptance criterion:** D2 (owner decision, PR #9 comment 7283218970); PLAN §3.6 equity curve
  shape.

## Reviewer non-blocking findings 1-5 (test hardening) — all added, all pass

| # | Test | Input | Exact expected result |
|---|---|---|---|
| 1 | `test_profit_factor_asymmetric_case` | net pips `[+30, -10, -5]` | `profit_factor == 2.0` |
| 2 | `test_short_trade_is_counted_and_closes_at_end_of_data` | LONG at 0, SHORT at 2 on a 5-candle series, no CLOSE | `trades == 2`, `long_trades == 1`, `short_trades == 1`, `end_of_data_closes == 1` |
| 3 | `test_max_drawdown_with_leading_losing_trade` | net pips `[-10, -5]` | `max_drawdown_pips == 15.0` |
| 4 | `test_exact_key_set_and_int_types` | the hand sequence | `set(stats)` equals the exact 19-key §3.6 set; `type(stats["long_trades"]) is int` and `type(stats["short_trades"]) is int` |
| 5 | `test_equity_curve_dtypes` | the hand sequence | `time_arr.dtype == np.dtype("datetime64[s]")`, `cum_pips.dtype == np.dtype("float64")` |

`test_values_are_plain_python_scalars` was also extended to check `long_trades`/`short_trades` are
plain `int` (not just `np.int64`), closing the other half of finding #4.

## Edge cases and failure paths already covered (unchanged by this round)

- Zero trades, all wins, all losses, one trade (`test_zero_trades_gives_nulls_and_zero_drawdown`,
  `test_all_wins_gives_null_profit_factor`, `test_one_trade`, and the tester's
  `test_all_losses_gives_null_avg_win_and_zero_profit_factor` from card `t_f2d8c747`).
- `compute_stats`/`equity_curve` rejecting a non-`BacktestResult` (`TypeError`) and empty candles
  (`ValueError`).

## Verifying the mutant-killing property yourself (optional but recommended)

The developer verified the three D1 tests fail on the pre-correction code by temporarily
restoring the old `stats.py` (`git stash` on just that file, keeping the new tests) and rerunning:

```
git stash push -- src/fxbt/stats.py
.venv/bin/pytest -q tests/test_stats.py
git stash pop
```

Expected while stashed (pre-correction code in place): 2 failures reported directly
(`test_one_pip_move_equal_to_spread_is_breakeven_not_a_loss`,
`test_win_then_spread_matched_breakeven_gives_null_profit_factor`, both `assert 1 == 0` on the
`losses` check) and `test_grid_random_walk_classification_matches_exact_decimal_oracle` failing
with a nonzero misclassified count (`assert 90 == 0` in the reference run). After `git stash pop`
restores the corrected `stats.py`, all tests pass again.

## Full suite command and expected count (repeat)

```
.venv/bin/pytest -q
```
**630 passed**, 0 failed, 0 skipped.
