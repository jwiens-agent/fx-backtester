# TEST_HANDOFF — T7: SMA crossover example (t_d8c9a720)

Branch: `feat/t7-sma-cross`, commit `630f2d9` (head; verify with `git log -1`).
PR: see the card/PR link in the kanban handoff.

## Setup (exactly as typed)

From the repo root (or any worktree checked out to `feat/t7-sma-cross`):

```
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` → "All checks passed!"; `ruff format --check` → all
files already formatted; `pytest -q` → **849 passed**, 0 failed, 0 skipped
(827 tests existed on `main` at `c014fe5` before this change; T7 adds 22
new tests in `tests/examples/test_sma_cross.py`).

Just the new module:

```
.venv/bin/pytest -q tests/examples/test_sma_cross.py
```

Expected: `22 passed`.

## What T7 adds

- `src/fxbt/examples/__init__.py` — new package, empty of logic (docstring only).
- `src/fxbt/examples/sma_cross.py` — `SmaCross` class, `name = "sma_cross"`,
  params `fast=10, slow=30`.
- `tests/examples/test_sma_cross.py` — the test suite below.

No other file was touched. `docs/PLAN.md` and every frozen file
(`src/fxbt/__init__.py`, `cli.py`, `__main__.py`, `commands/`,
`tests/conftest.py`, `pyproject.toml`, `.github`, `README.md`) are
byte-identical to `main` — confirm with:

```
git diff origin/main...HEAD -- docs/PLAN.md src/fxbt/__init__.py src/fxbt/cli.py \
  src/fxbt/__main__.py src/fxbt/commands tests/conftest.py pyproject.toml .github README.md
```

Expected: empty output.

## Test cases (what / input / exact expected / AC covered)

All cases are in `tests/examples/test_sma_cross.py`. The hand-built
fixture `_CLOSE` is:

```
index:  0   1   2   3   4   5   6   7  8  9  10  11  12  13  14
close: 10  10  10  13  16  16  16  10  7  7   7  13  19  19  19
```

With `fast=2, slow=3`, the SMA values (by hand, independently verified
with a plain-Python loop, not the production `sma()`) are:

```
index:  0    1    2    3    4    5    6    7    8   9   10   11   12   13   14
fast:  nan  10.0 10.0 11.5 14.5 16.0 16.0 13.0 8.5 7.0  7.0 10.0 16.0 19.0 19.0
slow:  nan  nan  10.0 11.0 13.0 15.0 16.0 14.0 11.0 8.0  7.0  9.0 13.0 17.0 19.0
```

Crossovers: fast crosses **above** slow at index 3 (LONG), **below** at
index 7 (SHORT), **above** again at index 11 (LONG). No other index
crosses.

1. **`test_defaults_are_fast_10_slow_30`** — Input: `SmaCross()`. Expected:
   `algo.fast == 10`, `algo.slow == 30`, `algo.name == "sma_cross"`. Covers:
   "registered as the built-in `sma_cross` with params fast=10, slow=30".

2. **`test_custom_params_are_stored`** — Input: `SmaCross(fast=2, slow=3)`.
   Expected: `algo.fast == 2`, `algo.slow == 3`.

3. **`test_fast_not_less_than_slow_raises`** — Input: `(fast=30,slow=10)` and
   `(fast=10,slow=10)`. Expected: `ValueError` matching `"fast must be < slow"`.
   Covers PLAN §8 T7 "fast < slow, else ValueError".

4. **`test_non_positive_window_raises`** — Input: `fast=0`/`fast=-1` (and the
   same for `slow`), other param fixed at a valid value. Expected:
   `ValueError`.

5. **`test_bool_param_raises_type_error`** — Input: `fast=True`/`fast=False`
   (and the same for `slow`). Expected: `TypeError` (a `bool` is never a
   sane window length even though it satisfies `operator.index`).

6. **`test_float_param_raises_type_error`** — Input: `fast=10.5` and
   `slow=30.0` (a whole-number float). Expected: `TypeError` in both cases
   — floats are never accepted, even "integer-valued" ones.

7. **`test_non_int_param_raises_type_error`** — Input: `fast="10"`.
   Expected: `TypeError`.

8. **`test_signals_at_known_crossover_indices`** — Input: the hand-built
   series, `fast=2, slow=3`. Expected: `signals.action` exactly equals
   `[NONE]*15` with `LONG` at 3, `SHORT` at 7, `LONG` at 11, and
   `signals.size == 1.0` at each of those three indices. This is the core
   correctness case (AC: "signal is at the crossover index"); it fails
   under the mutant that swaps `cross_above`/`cross_below` (verified by
   hand during implementation — swapping them flips the direction at
   every index and fails this test) and under the mutant that swaps which
   parameter feeds which SMA window (also verified to fail this test).

9. **`test_compute_signals_matches_direct_call`** — calling
   `fxbt.algorithm.compute_signals(algo, candles)` gives the identical
   result as calling `algo.signals(candles)` directly (sanity check on the
   dispatch path T3 provides).

10. **`test_wrong_windows_give_different_crossovers`** — Input: the same
    hand-built series with `fast=3, slow=4` instead of `(2, 3)`. Expected:
    the resulting action array is NOT equal to the `(2, 3)` expected
    pattern — proves the windows are actually used (catches a mutant that
    ignores the constructor params and hardcodes a window).

11. **`test_fill_happens_at_next_open_not_same_candle`** — runs
    `fxbt.backtest(algo, candles)` on the hand-built series. Expected: the
    first trade's `entry_index == 4` (signal at 3, fill at `open[4]`) and
    `entry_price == candles.open[4]`, and explicitly
    `entry_price != candles.open[3]` — directly guards the "fill at same
    candle" mutant class named in the review lessons. Covers SPEC AC6 /
    PLAN §3.5 "fill at next open" as applied to this example.

12. **`test_produces_both_long_and_short_trades_on_hand_built_series`** —
    Expected: `trades.direction == [LONG, SHORT, LONG]` in that exact
    order — guards the "short/long swapped" mutant class (a mutant that
    flips the sign of one direction changes this list and fails).

13. **`test_no_signals_during_warmup`** — Input: 20 synthetic candles,
    default params (`slow=30`, which needs 30 closes to produce even one
    non-NaN value). Expected: `signals.action` is all `NONE` — the NaN
    warm-up of `sma()` must propagate into "no signal", never a fabricated
    entry.

14. **`test_no_signal_before_slow_window_warms_up_small_case`** — Input: the
    first 3 candles of the hand-built series, `fast=2, slow=3`. Expected:
    all `NONE` (the slow SMA has its first value at index 2, but there is
    no `i-1` with both SMAs defined yet, so no crossing is possible).

15. **`test_both_directions_on_synthetic_data`** — Input: 2000 synthetic M1
    candles (seed=7), default params. Expected: at least one trade, and
    both `LONG` and `SHORT` appear in `trades.direction`. Covers PLAN §8
    T7 "produces both long and short trades on synthetic data".

16. **`test_assert_no_lookahead_passes_on_synthetic_data`** — Input: 500
    synthetic M1 candles (seed=3), default params. Expected:
    `fxbt.testing.assert_no_lookahead` raises nothing. Covers PLAN §8 T7
    "`assert_no_lookahead` passes".

17. **`test_assert_no_lookahead_passes_on_hand_built_series`** — same check
    on the small hand-built series with `fast=2, slow=3`.

18. **`test_signals_length_matches_candles`** — `len(signals) ==
    len(candles)` for a 123-candle synthetic series.

19. **`test_backtest_signals_runs_without_python_loop_dependency`** — the
    `signals()` → `fxbt.backtest_signals` pipeline runs end to end on the
    hand-built series and produces at least one trade (smoke test of the
    full integration, independent of the `backtest()` convenience
    wrapper).

## Edge cases and failure paths explicitly checked

- Parameter validation: `fast >= slow`, non-positive windows, `bool`,
  `float`, and non-numeric-string params — all above.
- NaN warm-up (both a full-length and a too-short series) — cases 13–14.
- Fill-at-next-open vs. fill-at-same-candle — case 11.
- Direction correctness (not just "a signal exists somewhere") — cases 8,
  12.
- No lookahead, on both a tiny hand-built series and synthetic data —
  cases 16–17.

## Independent verification the tester should do

1. Run the full suite as above and confirm **849 passed**.
2. Reproduce the mutation check the developer did by hand: temporarily
   swap the two lines
   ```python
   long_entry = cross_above(fast_sma, slow_sma)
   short_entry = cross_below(fast_sma, slow_sma)
   ```
   to `cross_below`/`cross_above` in `src/fxbt/examples/sma_cross.py`, rerun
   `tests/examples/test_sma_cross.py`, and confirm it fails (2 tests fail).
   Revert the change afterward (`git checkout -- src/fxbt/examples/sma_cross.py`).
3. Confirm CI is green on the exact head SHA for jobs `lint`, `test (3.11)`,
   `test (3.13)`, `ci`:
   ```
   gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
   ```
4. Confirm no file outside `src/fxbt/examples/` and `tests/examples/` was
   touched (`git diff origin/main...HEAD --stat`).
