# TEST_HANDOFF — T17 Donchian ATR volume example

Card: t_667c1dcb. Branch: `feat/t17-donchian`. Repo:
`/Users/jwiens/hermes-workspace/repos/fx-backtester`.

## Setup (exactly as typed)

```
git fetch origin
git checkout feat/t17-donchian
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: **1330 passed**, 0 failed on this branch's current head
(after merging `origin/main`, which carries T16's `rsi_reversion`).
`origin/main` alone (before this branch) collects 1247 tests; this
branch's new file (`tests/examples/test_donchian_atr.py`) adds 83
tests on top of that, net of the hardcoded built-in-name sets in
`tests/test_discovery.py`/`tests/test_t13_tester_handoff.py` only
being widened in place (not counted as new tests): 1247 + 83 = 1330,
which matches what this branch measures locally.

Just the new file:

```
.venv/bin/pytest -q tests/examples/test_donchian_atr.py
```

Expected: **83 passed**.

## What changed

- **New:** `src/fxbt/examples/donchian_atr.py` — `class DonchianAtr`,
  `name = "donchian_atr"`, params `period=20, atr_period=14,
  target_atr=None, min_size=0.25, max_size=3.0, volume_period=20,
  volume_factor=1.0`.
- **New:** `tests/examples/test_donchian_atr.py` (83 tests, including 8
  added in correction round 1: the exit direction fix's exact-touch
  regression test (long + short mirror), a grid-rounded property test
  comparing the position series against a position-aware loop
  reference of the PLAN rule, and an `atr_period > period` hardening
  test for the `size_ready` gate).
- **Changed (not new behavior, just widened expectations):**
  `tests/test_discovery.py` and `tests/test_t13_tester_handoff.py` —
  every `assert set(registry) == {"sma_cross", ...}` now also expects
  `"donchian_atr"` (and, after merging `origin/main`, T16's
  `"rsi_reversion"`), since `fxbt.discovery.discover()` auto-scans
  every module in `fxbt.examples` (no code change was needed anywhere
  else for this; see "registration" below).
- **Not touched:** `src/fxbt/examples/__init__.py` (no edit needed —
  see below), `docs/PLAN.md`, any other source file.

## Registration / discovery (acceptance: `fxbt list-algos` shows it)

No edit to `src/fxbt/examples/__init__.py` was needed.
`fxbt.discovery._register_builtins` (T13) uses
`pkgutil.iter_modules(fxbt.examples.__path__, ...)` to scan every
module file under `fxbt/examples/`, so dropping a new file
(`donchian_atr.py`) in that package is sufficient — the same mechanism
that already picks up `sma_cross.py`. Verify directly:

```
.venv/bin/fxbt list-algos
```

Expected: a table with three rows, `sma_cross`, `rsi_reversion` and
`donchian_atr`, all `builtin`, `donchian_atr`'s params column reading
`period=20, atr_period=14, target_atr=None, min_size=0.25, max_size=3.0, volume_period=20, volume_factor=1.0`.

## Test cases and what each covers (acceptance criteria from
docs/PLAN.md §8 T17)

All of the following are in `tests/examples/test_donchian_atr.py`.

### Parameter validation
- `test_defaults` / `test_custom_params_are_stored` — defaults match
  the spec exactly; custom values are stored unchanged.
- `test_non_positive_int_window_raises` (period/atr_period/
  volume_period, values 0 and -1) — `ValueError`.
- `test_bool_int_param_raises_type_error`,
  `test_float_int_param_raises_type_error`,
  `test_non_int_param_raises_type_error` — `bool`/`float`/`str`
  periods raise `TypeError` (bool is rejected even though
  `operator.index(True)` succeeds).
- `test_min_size_greater_than_max_size_raises` — `min_size=3.0,
  max_size=0.25` raises `ValueError` naming both values.
- `test_non_positive_float_param_raises_value_error` (min_size,
  max_size, volume_factor at 0.0 and -1.0) — `ValueError`.
- `test_non_finite_float_param_raises_value_error` (min_size, max_size,
  volume_factor, target_atr at NaN/+inf/-inf) — `ValueError`.
- `test_bool_float_param_raises_type_error`,
  `test_non_numeric_float_param_raises_type_error` — `TypeError`.
- `test_target_atr_zero_or_negative_raises` /
  `test_target_atr_positive_is_accepted`.

### Volume (owner's required AC)
- `test_high_volume_breakout_gives_long_entry` — input: a hand-built
  12-candle series, flat close=10 except a breakout to 15 at index 4;
  volume baseline 100, volume[4]=500. Expected: `signals.action[4] ==
  Signals.LONG`.
- `test_low_volume_breakout_gives_no_signal` — same shape breakout
  repeated at index 8 with `volume[8]=50` (below the 100-average).
  Expected: `signals.action[8]` is neither LONG nor SHORT (no entry at
  all), while index 4 (volume 500) still enters. This is the direct
  "identical OHLC, different volume -> different signal" proof, and it
  **kills the "volume filter dropped" mutant**: without the `and
  volume[i] > ...` term, index 8 would also fire LONG.
- `test_raising_volume_factor_above_spike_ratio_removes_the_signal` —
  same index-4 setup (5x spike) but `volume_factor=10.0`. Expected: no
  entry at index 4 (the entry that fires at `volume_factor=1.0` is
  gone).
- `test_short_mirror_volume_confirmation` — the short side (close drops
  to 5) with the identical high/low-volume logic.
- `test_volume_sma_includes_the_breakout_candle_itself` — a scenario
  (worked out in the test's docstring) where the *inclusive* `sma`
  window (correct) gives no entry but an *exclusive-of-current*
  (`rolling_mean_prev`-style) window would wrongly give one. **Kills
  the "volume compared to the wrong window" mutant.**

### Exits / reversal
- `test_long_closes_when_close_falls_below_midline`,
  `test_short_closes_when_close_rises_above_midline` — the breakout
  fixture's follow-up candle (back to close=10) closes the position via
  the midline cross.
- `test_opposite_confirmed_breakout_reverses` — a long entry
  immediately followed (next candle) by a confirmed opposite breakout;
  expects `action[3]==LONG`, `action[4]==SHORT`, and via `backtest()`
  that trade 0's `exit_reason == "reverse"` and the reversal opens at
  the same index/price as the first trade's exit.
- `test_exact_midline_touch_does_not_close_long_against_plan` /
  `..._short_against_plan` — **correction round 1, R1/R2(a):** the
  architect's hand-built exact-touch repro (`period=3, atr_period=1,
  volume_period=1, volume_factor=0.5`, `close = [1.0, 1.1, 1.0, 1.2,
  1.1, 1.1, 1.2, 1.25, 1.3]`, `high=low=close`). Close touches the
  midline exactly before rising through it at index 6; the plan rule
  says a long is not closed there. Expects `action[6] != CLOSE`, no
  `CLOSE` anywhere after the entry, and `exit_reason == "end_of_data"`.
  **Fails at `bae7450`** (the pre-correction head), where the
  direction-naive `cross_below | cross_above` merged exit closes the
  long at index 6.
- `test_position_series_matches_plan_rule_on_grid_rounded_data`
  (`seed` in `[2, 3, 5, 6, 8]`) — **correction round 1, R2(b):** 5000
  M5 synthetic candles rounded to 5 dp (the OANDA price grid), so
  `close == mid` ties occur with real frequency. Asserts the position
  series derived from `signals().action` equals an independent
  position-aware loop reference of the PLAN T17 exit rule, and asserts
  (so the test cannot pass vacuously) that at least one exact touch
  happened while a position was open. **Fails at `bae7450`** for
  seeds 3, 6 and 8 (seeds 2 and 5 happen not to trigger a differing
  trade at that head, but still assert the touch happened).

### Fill timing
- `test_fill_happens_at_next_open_not_same_candle` — `entry_index ==
  signal_index + 1` and `entry_price == open[signal_index+1]`, not
  `open[signal_index]`. **Kills the "same-candle fill" mutant.**

### Size
- `test_size_clip_bounds_are_respected_and_not_swapped` — a tiny-ATR
  region (indices 1-3) and a huge-ATR region (indices 4-7) with
  `target_atr=1.0` fixed; expects the tiny-ATR region clipped to
  `max_size=3.0` and the huge-ATR region clipped to `min_size=0.25`.
  **Kills the "clip bounds swapped" mutant** (`clip(raw, max, min)`
  would invert which region saturates where).
- `test_size_within_min_max_bounds_on_synthetic_data` — every finite
  size on 3000 synthetic M5 candles is within `[0.25, 3.0]`.
- `test_higher_atr_region_gives_smaller_size_than_lower_atr_region` —
  direct index comparison, low-ATR size > high-ATR size.
- `test_target_atr_none_uses_expanding_mean_not_full_series_mean` — an
  early low-ATR region followed by a later ATR spike; computes what a
  *full-series*-mean mutant would give at an early index (clips to
  `max_size`) and asserts the real algorithm's size there is `~1.0`,
  not the mutant's value. **Kills the "full-series ATR mean
  (lookahead)" mutant.**
- `test_sizes_other_than_1_0_appear_on_synthetic_data`,
  `test_gross_pips_equals_pips_times_size` — on 3000 synthetic M5
  candles via `backtest()`, trades exist with size != 1.0, and
  `np.allclose(trades.gross_pips, trades.pips * trades.size)`.

### NaN warm-up
- `test_no_signals_before_warmup_completes` — 15 candles, default
  `period=20`: no LONG/SHORT anywhere (channel never defined).
- `test_no_entries_with_nan_size` — on 2000 synthetic M1 candles, every
  entry index has a finite size (no NaN size ever reaches an entry).
- `test_no_entries_with_nan_size_when_atr_warms_up_slower_than_channel`
  — non-blocking hardening (N3) added this round: `period=3,
  atr_period=10` on 500 M5 synthetic candles (seed=0), the only shape
  where the Donchian channel is ready before ATR is. Kills the
  `size_ready` mutant (dropping `& size_ready` from `long_entry`/
  `short_entry`), which otherwise survives every other test in the
  file (they all use `atr_period <= period`): under the mutant,
  `Signals.from_masks` raises `ValueError: size: non-finite value at
  index 5 where an entry is set`.
- `test_volume_is_validated_present_and_finite` — a duck-typed
  (non-`Candles`) object with a NaN volume value raises `ValueError`
  mentioning "volume". Defensive; real `fxbt.Candles` volume is always
  finite by construction.

### No lookahead
- `test_assert_no_lookahead_passes_on_synthetic_data` /
  `..._on_hand_built_series` — `fxbt.testing.assert_no_lookahead`
  passes, which also transitively exercises the volume and size paths
  (it checks `signals.size` at entry indices across prefixes too).
- `test_compute_signals_matches_direct_call`,
  `test_signals_length_matches_candles`.

### Both directions / discovery / E2E
- `test_both_directions_on_synthetic_data` — on 5000 synthetic M1
  candles, both LONG and SHORT trades occur.
- `test_discovered_as_builtin_with_expected_defaults` —
  `fxbt.discovery.discover(None)` lists `"donchian_atr"` as `builtin`
  with the exact default params dict.
- `test_e2e_run_batch_on_synthetic_data_gives_non_empty_report` — the
  real `fxbt.batch.run_batch` API, synthetic source, 1 instrument x 1
  granularity x 1 range; expects `result.had_error is False`,
  `row["trades"] >= 1`, and all four per-run report files
  (`run.json`, `trades.csv`, `equity.csv`, `report.html`) exist with a
  non-empty `trades.csv` (more than just the header row).

## Edge cases / failure paths explicitly checked

- Bad types/values for every constructor parameter (see "Parameter
  validation" above).
- `min_size > max_size`.
- Breakout with insufficient volume -> no signal (not even a mis-sized
  one).
- Flat-position exit masks firing (no-op) between an exit and the next
  entry — exercised implicitly by every multi-signal fixture above
  (e.g. `test_opposite_confirmed_breakout_reverses`,
  `test_low_volume_breakout_gives_no_signal`'s index-8 probe candle),
  since nothing asserts the engine mis-fires a trade there.
- Non-`Candles` volume with a NaN (defensive validation).

## Known gaps for the tester to double-check

- The exact "1330 passed" count (and "83 passed" for the new test
  file) was measured once, locally, right after this correction
  round's last commit (merge with `origin/main` included); re-verify
  it is still exactly right at the PR's final head before signing off
  (rerun `pytest -q`, read the printed count — don't trust this
  document's number if the head commit changed).
- CI: after pushing, confirm `lint`, `test (3.11)`, `test (3.13)`, `ci`
  are green on the exact head SHA via
  `gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"`.
- This correction round's new tests
  (`test_exact_midline_touch_does_not_close_long_against_plan`,
  `..._short_against_plan`, and the parametrized
  `test_position_series_matches_plan_rule_on_grid_rounded_data`) were
  confirmed to fail at the previous head `bae7450c076100ee25cb82f55928
  7a4c127c65d3` by checking out that commit's
  `src/fxbt/examples/donchian_atr.py` against this round's test file;
  re-verify independently if in doubt (checkout `bae7450`'s source
  file into a scratch copy, run the new tests against it, restore).
