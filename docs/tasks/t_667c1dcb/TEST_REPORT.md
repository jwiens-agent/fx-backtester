# TEST_REPORT — T17 Donchian ATR volume example

Card: t_667c1dcb. Branch: `feat/t17-donchian`. PR:
https://github.com/jwiens-agent/fx-backtester/pull/19 (draft).
Reviewed at head `6f483af7f93f6e529b705fa1e86df0035fc0cc7b`.

## Setup

```
git fetch origin && git checkout feat/t17-donchian
# .venv already present in the worktree with `pip install -e ".[dev]"` done
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Result: `ruff check .` -> All checks passed. `ruff format --check .` -> 84
files already formatted. `pytest -q` -> **1257 passed**, 0 failed — matches
TEST_HANDOFF.md's expected count exactly at this head.

## New file added by this review: `tests/examples/test_donchian_atr_tester_verification.py`

Per the "write the test cases the handoff describes, independently" step,
18 new tests were authored from scratch (different OHLC fixtures, seeds,
and a wider-padding candle builder than the developer's `_candles` helper)
to re-derive every acceptance criterion rather than re-running the
developer's own assertions. All pass against the real implementation:

```
.venv/bin/pytest -q tests/examples/test_donchian_atr_tester_verification.py
-> 18 passed
```

| Tester test | AC covered | Result |
|---|---|---|
| `test_identical_ohlc_high_vs_low_volume_signal_differs` | Owner AC: identical OHLC, high vs low volume -> different signal | PASS |
| `test_volume_factor_above_spike_ratio_removes_signal_independent` | Owner AC: raising `volume_factor` above the spike ratio removes the signal | PASS |
| `test_volume_factor_knob_changes_trade_count_via_run_batch` | Owner AC (via real `fxbt.batch.run_batch`, not direct `signals()`): stricter `volume_factor` -> fewer trades | PASS (22 trades at `volume_factor=1.0` -> 1 trade at `volume_factor=8.0` on the independent seed/instrument used here; manually reproduced OWNER_GUIDE's vf1/vf5 example on `EUR_USD`/H1/seed=1 directly via `fxbt run`: vf1.0=22 trades, vf5.0=1 trade) |
| `test_sizes_stay_within_clip_bounds_on_independent_synthetic_data` | Size stays within `[min_size, max_size]` | PASS |
| `test_higher_atr_gives_smaller_size_independent_fixture` | Higher-ATR region gives smaller size | PASS |
| `test_target_atr_none_uses_expanding_mean_independent_check` | `target_atr=None` uses the expanding mean, not a full-series mean (no lookahead) — cross-checked against a from-scratch manual cumulative average | PASS |
| `test_gross_pips_equals_pips_times_size_independent_seed` | `gross_pips == pips * size`; sizes other than 1.0 appear | PASS |
| `test_no_lookahead_on_independent_synthetic_series` | `assert_no_lookahead` passes (including volume and size) | PASS |
| `test_no_nan_sizes_at_any_entry_independent_series` | No NaN sizes at any entry (warm-up propagation) | PASS |
| `test_param_validation_rejects_bad_inputs` (8 parametrized cases) | Strict param validation: bool period, non-positive window, `min_size > max_size`, `volume_factor <= 0`, NaN `volume_factor`, negative `target_atr`, infinite `max_size` | PASS |
| `test_e2e_run_batch_independent_params_gives_non_empty_report` | E2E via the real `fxbt.batch.run_batch` API, non-empty report, all 4 report files present | PASS |

## Mutant verification

Reproduced the developer's five named mutant-killing tests by actually
mutating a **scratch copy** of `src/fxbt/examples/donchian_atr.py`
(`/tmp/t17mutants/*.py`, never touching the tracked file — `git status`
confirmed clean before and after each swap) and re-running
`tests/examples/test_donchian_atr.py` against each mutant:

| Mutant | Test(s) that fail against it |
|---|---|
| Volume filter dropped (`breakout_long/short & volume_confirmed & size_ready` -> drop `volume_confirmed`) | `test_raising_volume_factor_above_spike_ratio_removes_the_signal`, `test_short_mirror_volume_confirmation`, `test_volume_sma_includes_the_breakout_candle_itself` (3 failed, 72 passed) |
| Volume compared to the wrong window (shift `sma(volume, N)` back one step, i.e. exclude the current candle) | `test_volume_sma_includes_the_breakout_candle_itself` (1 failed, 74 passed) |
| Full-series ATR mean (lookahead) (`target = full-series nanmean` instead of expanding cumsum/count) | `test_target_atr_none_uses_expanding_mean_not_full_series_mean`, `test_assert_no_lookahead_passes_on_synthetic_data`, `test_assert_no_lookahead_passes_on_hand_built_series` (3 failed, 72 passed) |
| Clip bounds swapped (`clip(raw, max_size, min_size)`) | `test_size_clip_bounds_are_respected_and_not_swapped`, `test_higher_atr_region_gives_smaller_size_than_lower_atr_region`, `test_target_atr_none_uses_expanding_mean_not_full_series_mean` (3 failed, 72 passed) |

All four mutants are killed, confirming the test suite's claims in the
developer's handoff. "Same-candle fill" is an engine-level invariant
(`tests/examples/test_donchian_atr.py::test_fill_happens_at_next_open_not_same_candle`
asserts `entry_index[0] == signal_index + 1`); it is not a code path inside
`donchian_atr.py` itself, so it was not separately re-mutated here — it is
covered by the engine's own fill-timing tests plus this algorithm-specific
assertion.

## Manual OWNER_GUIDE walkthrough

Ran the exact commands in `docs/tasks/t_667c1dcb/OWNER_GUIDE.md`:

- `fxbt list-algos` -> shows both `sma_cross` and `donchian_atr`, with
  `donchian_atr`'s params exactly
  `period=20, atr_period=14, target_atr=None, min_size=0.25, max_size=3.0, volume_period=20, volume_factor=1.0`.
- `fxbt run --algo donchian_atr --param volume_factor=1.0 ...` (EUR_USD,
  H1, 2024-01-01..2024-04-01, synthetic, seed=1) -> **22 trades**.
- Same config with `--param volume_factor=5.0` -> **1 trade**. Confirms
  the owner's volume requirement end-to-end through the CLI, not just
  unit tests.
- `trades.csv` from the `volume_factor=1.0` run has `size` values such as
  `0.976`, `1.005`, `0.958`, `1.034`, ... — not all 1.0, as claimed.

## Acceptance-criteria coverage (docs/PLAN.md §8 T17)

| Acceptance criterion | Covered by |
|---|---|
| High-volume breakout gives entry; low-volume identical breakout gives none | `test_high_volume_breakout_gives_long_entry`, `test_low_volume_breakout_gives_no_signal` (dev) + `test_identical_ohlc_high_vs_low_volume_signal_differs` (tester) |
| `volume_factor` raised above spike ratio removes the signal | `test_raising_volume_factor_above_spike_ratio_removes_the_signal` (dev) + `test_volume_factor_above_spike_ratio_removes_signal_independent`, `test_volume_factor_knob_changes_trade_count_via_run_batch` (tester) + manual OWNER_GUIDE walkthrough |
| Short mirror uses the same volume rule | `test_short_mirror_volume_confirmation` (dev) |
| Higher-ATR region gives smaller size; size stays within `[min, max]`; sizes != 1.0 appear | `test_higher_atr_region_gives_smaller_size_than_lower_atr_region`, `test_size_within_min_max_bounds_on_synthetic_data`, `test_sizes_other_than_1_0_appear_on_synthetic_data` (dev) + `test_higher_atr_gives_smaller_size_independent_fixture`, `test_sizes_stay_within_clip_bounds_on_independent_synthetic_data` (tester) |
| `gross_pips == pips * size` | `test_gross_pips_equals_pips_times_size` (dev) + `test_gross_pips_equals_pips_times_size_independent_seed` (tester) |
| `assert_no_lookahead` passes, including volume and size | `test_assert_no_lookahead_passes_on_synthetic_data`, `test_assert_no_lookahead_passes_on_hand_built_series` (dev) + `test_no_lookahead_on_independent_synthetic_series` (tester) |
| E2E on synthetic data gives a non-empty report (real `fxbt.batch` API) | `test_e2e_run_batch_on_synthetic_data_gives_non_empty_report` (dev) + `test_e2e_run_batch_independent_params_gives_non_empty_report` (tester) + manual `fxbt run` walkthrough |
| No NaN sizes / no signals before warm-up completes | `test_no_signals_before_warmup_completes`, `test_no_entries_with_nan_size` (dev) + `test_no_nan_sizes_at_any_entry_independent_series` (tester) |
| `fxbt list-algos` shows `donchian_atr` | `test_discovered_as_builtin_with_expected_defaults` (dev) + manual CLI run |
| Strict param validation (bool/float/non-int periods, `min_size > max_size`, non-positive sizes, `volume_factor <= 0`, NaN/inf) | ~20 parametrized dev tests + `test_param_validation_rejects_bad_inputs` (8 tester cases) |
| Expanding mean (not full-series mean/median) for `target_atr=None` | `test_target_atr_none_uses_expanding_mean_not_full_series_mean` (dev) + `test_target_atr_none_uses_expanding_mean_independent_check` (tester, cross-checked against a from-scratch manual cumulative average) + mutant kill above |

No criterion from PLAN.md §8 T17's Build/Acceptance list was left
uncovered.

## Scope / frozen-file check

```
git diff --stat origin/main...6f483af
```

-> `docs/tasks/t_667c1dcb/OWNER_GUIDE.md`, `docs/tasks/t_667c1dcb/TEST_HANDOFF.md`,
`src/fxbt/examples/donchian_atr.py`, `tests/examples/test_donchian_atr.py`,
`tests/test_discovery.py` (6 one-line diffs), `tests/test_t13_tester_handoff.py`
(4 one-line diffs). Confirmed `docs/PLAN.md`, `rsi_reversion.py`,
`src/fxbt/examples/__init__.py`, and every other source file are
untouched. The two test-file diffs are exactly the claimed mechanical
widenings of a hardcoded builtin-name set (`{"sma_cross"}` ->
`{"sma_cross", "donchian_atr"}`), no logic changes.

## Full suite after adding tester tests

```
.venv/bin/pytest -q
-> 1275 passed  (1257 original + 18 new tester tests)
.venv/bin/ruff check .
-> All checks passed!
.venv/bin/ruff format --check .
-> 85 files already formatted
```

## CI

Confirmed green twice:

1. At the developer's head `6f483af7f93f6e529b705fa1e86df0035fc0cc7b`
   (run 46513689595): `lint`, `test (3.11)`, `test (3.13)`, `ci` all
   `success`.
2. At this review's **final head** `94433cef6b8f544e9eccb79c136d34452d511125`
   (run 46515209841, after pushing this TEST_REPORT.md and the new tester
   test file): `lint`, `test (3.11)`, `test (3.13)`, `ci` all `success`
   again.

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=94433cef6b8f544e9eccb79c136d34452d511125"
gh api "repos/jwiens-agent/fx-backtester/actions/runs/46515209841/jobs"
```

CI is green on the exact final head that the architect should review.

## Issues found

None. No logic defects, no vacuous asserts (`or True`-style) found in
`tests/examples/test_donchian_atr.py`. The handoff's instructions were
accurate and reproducible exactly as written; the one caveat already
flagged by the developer (the "1257 passed" count must be reverified at
the final head) was reverified and matched before this report's own
commit.

## Unclear / minor notes for the next reviewer

- TEST_HANDOFF.md's aside about "1247 + 75 = 1322? No" is a bit of
  rambling arithmetic that is not wrong, just confusingly phrased; the
  actual reconciliation (2 pre-existing files only had their expected
  sets widened, not new tests added) is correct and verified above.
- This report's new test file and this TEST_REPORT.md are a new commit
  (`94433ce`) on top of `6f483af`. CI was re-confirmed green on `94433ce`
  (see "CI" above) before this card was completed, so the architect's
  accept step should cite `94433ce`, not `6f483af`, as the final head.
