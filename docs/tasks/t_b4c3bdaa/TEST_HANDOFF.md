# TEST_HANDOFF — T16 RSI mean reversion example (card t_b4c3bdaa)

## Setup (exactly as typed)

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester/.worktrees/t_b4c3bdaa
git fetch origin feat/t16-rsi
git checkout feat/t16-rsi
python3 -m venv .venv
. .venv/bin/activate
pip install -q -U pip
pip install -q --editable ".[dev]"
```

## Full suite

```
python -m pytest -q
```

Expected: **1229 passed**, 0 failed, 0 skipped (this is the whole repo's
suite, not just the new file — T16 touched two pre-existing T13 test files,
see "Why two unrelated-looking test files changed" below).

Lint:

```
ruff check .
```

Expected: `All checks passed!`

New-file-only run (47 tests, all of them part of this card):

```
python -m pytest tests/examples/test_rsi_reversion.py -q
```

Expected: **47 passed**.

## What T16 is

`src/fxbt/examples/rsi_reversion.py`: `RsiReversion`, the second built-in
algorithm (`name = "rsi_reversion"`). Params `period=14, oversold=30,
overbought=70, midline=50`. Opens a long when Wilder RSI crosses below
`oversold`, opens a short when it crosses above `overbought`; closes a long
when RSI crosses above `midline`, closes a short when it crosses below.
Size 1. Built from `fxbt.indicators.rsi` + `cross_above`/`cross_below` +
`Signals.from_masks` — no Python loop over candles.

## Why two unrelated-looking test files changed

`tests/test_discovery.py` and `tests/test_t13_tester_handoff.py` (written
for T13, before T16 existed) hardcoded `set(registry) == {"sma_cross"}` —
i.e. "there is exactly one built-in". `fxbt.discovery` auto-scans every
non-underscore module in `fxbt.examples` (see its module docstring and
`_register_builtins`), so adding `rsi_reversion.py` correctly makes
`rsi_reversion` show up in every one of those registries too. The fix was
mechanical: add `"rsi_reversion"` (and, in two cases, other user-defined
names from the same test) to each hardcoded set. No behavior changed; these
are the *only* non-new-file edits in the PR, and they are test-only.

## Test cases and what each covers

All in `tests/examples/test_rsi_reversion.py` unless noted.

### Parameter validation (AC: "Bad params (`oversold >= overbought`) raise")

| Test | Input | Expected | Covers |
|---|---|---|---|
| `test_defaults_are_period_14_oversold_30_overbought_70_midline_50` | `RsiReversion()` | `period=14, oversold=30, overbought=70, midline=50, name="rsi_reversion"` | defaults match the spec |
| `test_custom_params_are_stored` | `RsiReversion(period=2, oversold=25, overbought=75, midline=50)` | fields equal the args | constructor stores params |
| `test_oversold_not_less_than_overbought_raises[70-30]` | `oversold=70, overbought=30` (swapped) | `ValueError` matching `"oversold must be < overbought"` | catches the "swap oversold/overbought" mutant at construction time |
| `test_oversold_not_less_than_overbought_raises[50-50]` | `oversold=50, overbought=50` | same `ValueError` | boundary (equal) also rejected |
| `test_midline_outside_open_interval_raises[10/30/70/90]` | `midline` outside `(30, 70)`, including the two boundaries | `ValueError` matching `"midline must be strictly between"` | midline must genuinely sit between the two entry levels |
| `test_non_positive_period_raises[0,-1]` | `period=0` / `period=-1` | `ValueError` | period must be positive |
| `test_bool_period_raises_type_error[True,False]` | `period=True` / `period=False` | `TypeError` | bool must not silently pass as a valid int |
| `test_float_period_raises_type_error` | `period=14.5` | `TypeError` | float rejected, not rounded |
| `test_non_int_period_raises_type_error` | `period="14"` | `TypeError` | strings rejected |
| `test_bool_level_raises_type_error[name in {oversold,overbought,midline}, bad in {True,False}]` | e.g. `oversold=True` | `TypeError` | bool rejected for the RSI-level params too |
| `test_non_numeric_level_raises_type_error[name]` | e.g. `overbought="70"` | `TypeError` | strings rejected |
| `test_nan_inf_level_raises_value_error[name, bad in {nan, inf, -inf}]` | e.g. `midline=float("nan")` | `ValueError` | non-finite levels rejected |
| `test_level_may_be_a_plain_int` | `oversold=20, overbought=80, midline=50` (ints) | all stored as `float` equal to the ints | ints are a valid level type, not just floats |

### Signal correctness (AC: "A hand-built close series checks entries and
the midline exit at the expected indices", "Both directions occur on
synthetic data")

The hand-built series uses `period=2` and 17 closes
(`100,100,100,96,92,88,92,98,104,112,120,112,104,96,140,20,20`), whose RSI
values were computed with an **independent plain-Python Wilder-RSI loop**
(not `fxbt.indicators.rsi`) during test design — see the module docstring
for the full by-hand table and the crossing analysis.

| Test | Expected action array index | Covers |
|---|---|---|
| `test_signals_at_known_crossover_indices` | idx3=LONG, idx6=CLOSE, idx7=SHORT, idx11=CLOSE, idx12=LONG, idx14=SHORT, idx15=LONG, all else NONE; size==1.0 at every entry | full hand-traced action array; also explicitly re-asserts idx3/7/12 direction and idx6/11 CLOSE with a `NONE`-run check in between, so a mutant that gets *one* index right by accident still fails elsewhere |
| `test_entry_beats_exit_on_same_index` | idx3, idx14, idx15 are LONG/SHORT/LONG, never CLOSE | idx3, 14, 15 each have RSI crossing *both* a midline-exit level and an entry level in the same step; this directly tests the §3.4 "an entry beats an exit on the same index" rule for this algorithm, not just generically in `Signals.from_masks` |
| `test_wrong_period_gives_different_crossovers` | `period=3` gives a different action array than the `period=2` expectation | catches a mutant that ignores `self.period` |
| `test_compute_signals_matches_direct_call` | `algo.signals(candles)` == `compute_signals(algo, candles)` | the vectorized dispatch path works |

### Fill rule (AC implied by engine §3.5; explicit regression here)

| Test | Expected | Covers |
|---|---|---|
| `test_fill_happens_at_next_open_not_same_candle` | first trade's `entry_index == 4` (signal at idx3), `entry_price == open[4]`, and explicitly `!= open[3]` | catches the "fill at the same candle" mutant |
| `test_produces_both_long_and_short_trades_on_hand_built_series` | `trades.direction == [LONG, SHORT, LONG, SHORT, LONG]` | direction sequence matches the entry order exactly (catches a swapped-direction mutant at the trade level, not just the signal level) |

### NaN warm-up (AC: no signals before RSI is defined)

| Test | Input | Expected | Covers |
|---|---|---|---|
| `test_no_signals_during_warmup` | 10 synthetic H1 candles, `period=14` (needs 15) | `action` is all `NONE` | RSI never finite -> no crossings possible |
| `test_no_signal_before_rsi_warms_up_small_case` | first 3 closes of the hand-built series, `period=2` | all `NONE` | RSI defined once (idx2) but no `i-1` with RSI defined too |

### Synthetic data / no-lookahead (AC: "Both directions occur on synthetic
data", "`assert_no_lookahead` passes")

| Test | Expected | Covers |
|---|---|---|
| `test_both_directions_on_synthetic_data` | 3000 M1 synthetic candles (seed=11), defaults: both `LONG` and `SHORT` appear in `trades.direction` | both directions reachable with default params on non-hand-built data |
| `test_assert_no_lookahead_passes_on_synthetic_data` | `assert_no_lookahead(RsiReversion(), 500-candle synthetic series)` raises nothing | no lookahead on real-shaped data |
| `test_assert_no_lookahead_passes_on_hand_built_series` | same, on the 17-candle hand-built series | no lookahead on the exact fixture used for the signal-correctness tests |
| `test_signals_length_matches_candles` | `len(signals) == len(candles)` | basic contract |
| `test_backtest_signals_runs_without_python_loop_dependency` | `backtest_signals(algo.signals(candles), candles)` produces >= 1 trade | `signals()` -> `backtest_signals()` pipeline works standalone |

### E2E (AC: "`run_batch` with a synthetic source, 1 instrument x 1
granularity, gives a non-empty report")

| Test | Input | Expected | Covers |
|---|---|---|---|
| `test_e2e_synthetic_batch_gives_non_empty_report` | real `fxbt.batch.run_batch` with `DataConfig(source="synthetic")`, 1 instrument (`EUR_USD`), 1 granularity (`H1`), algorithm `rsi_reversion` with `period=5` | `result.had_error is False`, exactly 1 row, `status == "ok"`, `trades >= 1`; `run.json`/`trades.csv`/`equity.csv`/`report.html` all exist in the run dir | the real public `fxbt.batch` API, not a mock, exercises the full pipeline end to end |

## Mutants I manually ran and confirmed fail (then reverted)

These are not committed — I ran each against the test suite by hand and
confirmed a failure, then restored the original file. A reviewer or CI
mutation-testing tool can repeat this with the same 2 edits:

1. **Swap oversold/overbought entries** — in `signals()`, swap which level
   feeds `long_entry`/`short_entry` (`cross_below(rsi, overbought_line)` /
   `cross_above(rsi, oversold_line)`). Result: 4 tests fail, including
   `test_signals_at_known_crossover_indices`.
2. **Drop the short-exit half of the exit mask** — `exit_mask = close_long`
   (forgetting `| close_short`). Result: `test_signals_at_known_crossover_indices`
   fails (idx11's expected `CLOSE` becomes `NONE`).
3. (Not independently testable, confirmed symmetric) swapping which of
   `cross_above`/`cross_below` is *labeled* `close_long` vs `close_short`
   while keeping `exit_mask = close_long | close_short` produces an
   **identical** `exit_mask` — the labels don't affect behavior since both
   feed the same OR. This is expected and not a gap: the engine's CLOSE
   action doesn't carry direction, so there is nothing to distinguish.

## Edge cases / failure paths checked

- RSI deep in warm-up (`NaN`) never produces a signal (`test_no_signals_during_warmup`,
  `test_no_signal_before_rsi_warms_up_small_case`).
- A signal that would fire on the very last candle cannot fill (engine rule,
  not retested here) — the hand-built fixture has a 17th flat candle appended
  specifically so idx15's signal (the last *real* crossing) still fills; see
  the comment at the top of the fixture.
- Entry-and-exit coincide on the same index three times in the fixture
  (idx3, 14, 15) and in every case the entry wins, never a `CLOSE`.
- `period`/`oversold`/`overbought`/`midline` each independently reject
  `bool`, non-numeric types, and (for the three levels) non-finite values;
  `period` additionally rejects non-int and non-positive values.
- `oversold >= overbought` and `midline` outside the open interval
  `(oversold, overbought)` (including exactly at either boundary) both raise
  `ValueError` with a message naming the offending values.

## Full-suite expectation

`python -m pytest -q` → **1229 passed**. (1229 is the whole repo at this
PR's head, including everything from T1–T15 plus this card's 47 new tests
and the 10 lines changed in the two pre-existing T13 test files.)
