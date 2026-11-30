# TEST_REPORT — T6: Indicators (card t_3dd41750)

Branch: `feat/t6-indicators`. Developer head at review time: `657bb78da401090cfab1ac2b2219aaf8418990b2`
(PR #11, draft). Reviewed by: tester (round 1, artifact + execution lens).

## Setup

```
cd .worktrees/t_3dd41750
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Baseline (developer's state, before adding tester tests)

```
.venv/bin/ruff check .            # All checks passed!
.venv/bin/ruff format --check .   # 53 files already formatted
.venv/bin/pytest -q               # 767 passed, 0 failed, 0 skipped
```

Matches `docs/tasks/t_3dd41750/TEST_HANDOFF.md` exactly.

Frozen-files / scope check:
```
git fetch origin
git diff origin/main -- src/fxbt/__init__.py cli.py __main__.py src/fxbt/commands \
  tests/conftest.py pyproject.toml README.md docs/PLAN.md .github
git diff origin/main -- src/fxbt/stats.py tests/test_stats.py
```
→ both empty output. No frozen file and no T5/`stats.py` file touched.

## Independent test file added

`tests/test_t6_tester_verification.py` — 12 new tests, written independently (own naive Wilder
reference helpers, not reusing the developer's `_naive_*` functions, on a different RNG seed and
series length):

| Case | Status | Covers |
|---|---|---|
| `test_rsi_matches_independent_wilder_reference` | PASS | RSI vs. a from-scratch dict-based Wilder reference, seed 999, n ∈ {3,14,21}, series length 300 — independent of the developer's `_naive_rsi`. |
| `test_atr_matches_independent_wilder_reference` | PASS | Same, for ATR. |
| `test_rsi_n_equals_one_hand_computed` | PASS | Edge case the developer's file does not have: `n=1` (alpha=1, no smoothing memory at all — a case that could silently break the `_wilder_smooth` divide-by-zero guard for `r**-j`). |
| `test_rsi_hand_computed_n_three` | PASS | A hand-computed RSI case at `n=3` (developer's hand-computed cases only use `n=2`), so an off-by-one that happens to cancel out at `n=2` would still be caught. |
| `test_atr_hand_computed_n_three` | PASS | Same idea for ATR at `n=3`. |
| `test_mutant_sma_off_by_one_window_caught` | PASS | Directly monkeypatches `ind.sma` with an off-by-one-window mutant and asserts the hand-computed expectation then fails — proves the test oracle itself (not just the real implementation) would catch this mutant class. |
| `test_mutant_rsi_wrong_seed_first_value_only_caught` | PASS | Same for a "seed with first delta only" RSI mutant. |
| `test_mutant_wilder_recursion_wrong_weight_caught` | PASS | Same for a wrong Wilder recursion weight `(avg*n+x)/(n+1)` instead of `(avg*(n-1)+x)/n`. |
| `test_cross_above_exact_tie_is_not_a_crossing` | PASS | Exact-tie boundary (`a[i]==b[i]`) is not a crossing — the developer's tests only exercise strict `>`/`<` and NaN-neighbor cases, not an exact tie. |
| `test_cross_below_exact_tie_is_not_a_crossing` | PASS | Same for `cross_below`. |
| `test_rsi_and_atr_agree_across_two_window_sizes_on_same_series` | PASS | Sanity check that a larger smoothing window gives lower-variance RSI than a smaller one on the same series — catches a mutant that silently ignores `n` in the smoothing weight (would pass the hand-computed cases by luck but fail this). |
| `test_indicators_are_pure_no_input_mutation` | PASS | None of `sma`/`rolling_mean_prev`/`rolling_max_prev`/`rolling_min_prev`/`rsi` mutates its input array in place — not explicitly asserted anywhere in the developer's suite. |

Run:
```
.venv/bin/pytest -q tests/test_t6_tester_verification.py
```
→ **12 passed**.

## Mutant verification (independently reproduced against the real source, not just trusting the
developer's narrative)

I hand-patched `src/fxbt/indicators.py` with three mutants (each reverted via `git checkout --`
immediately after, confirmed clean via `git diff --stat` afterward) and reran both the
developer's `tests/test_indicators.py` and my own `tests/test_t6_tester_verification.py` against
each:

1. **`sma` off-by-one window**: internally uses `n+1`-sized windows instead of `n`.
   - Developer suite: 6 failed (`test_sma_matches_naive_on_random_data`,
     `test_sma_hand_computed`, `test_sma_warmup_nan_count[1/5/14/30]`).
   - Tester suite: 0 failed (my suite does not independently test `sma`'s own numeric values,
     only cross-function sanity and the monkeypatched-mutant unit test which targets the oracle
     itself, not the real `sma`) — **gap noted below**, but the developer's own suite already
     kills this mutant loudly (6 tests), so it is not a coverage hole in aggregate.
2. **`rsi` seed = first delta only, not the mean of the first `n` deltas**.
   - Developer suite: 2 failed (`test_rsi_matches_naive_on_random_data`, `test_rsi_hand_computed`).
   - Tester suite: 1 failed (`test_rsi_matches_independent_wilder_reference`).
3. **Wilder recursion weight `(avg*n + x)/(n+1)` instead of `(avg*(n-1) + x)/n`**.
   - Developer suite: 4 failed (`test_rsi_matches_naive_on_random_data`,
     `test_atr_matches_naive_on_random_data`, `test_rsi_hand_computed`, `test_atr_hand_computed`).
   - Tester suite: 4 failed (`test_rsi_matches_independent_wilder_reference`,
     `test_atr_matches_independent_wilder_reference`, `test_rsi_hand_computed_n_three`,
     `test_atr_hand_computed_n_three`).

All three mutants were caught by the developer's suite; mutants 2 and 3 were also caught
independently by my tester suite. `src/fxbt/indicators.py` was restored to the original
(`657bb78`) content after each check via `git checkout -- src/fxbt/indicators.py`
(confirmed via `git diff --stat` showing no changes at the end).

I additionally confirmed the module has no per-candle Python loop: the only `while`/`for` loop in
`src/fxbt/indicators.py` is the bounded `while pos < length` chunk loop inside `_wilder_smooth`,
which runs `len(x)/256` times (≈4,000 iterations for 1M values), not once per candle.

## Full suite after adding the tester file

```
.venv/bin/ruff check .            # All checks passed!
.venv/bin/ruff format --check .   # 54 files already formatted
.venv/bin/pytest -q               # 779 passed, 0 failed, 0 skipped (767 + 12 new)
```

Speed check re-run in isolation:
```
.venv/bin/pytest -q tests/test_indicators.py::test_indicators_handle_one_million_values_fast -v
```
→ 1 passed in 0.25s (all 8 functions on 1M values, each under the 0.5s budget).

## Acceptance criteria (PLAN.md §8 T6) mapped to evidence

- "Each indicator matches a naive reference implementation on random data (to 1e-9) and on a
  small hand-computed case" — developer's `test_*_matches_naive_on_random_data` /
  `test_*_hand_computed`, re-confirmed independently by my
  `test_{rsi,atr}_matches_independent_wilder_reference` (different reference code, different
  seed) and `test_{rsi,atr}_hand_computed_n_three` (a hand case at a window size the developer's
  file doesn't use). **Covered.**
- "Warm-up NaN counts are right" — developer's `test_*_warmup_nan_count` parametrized over
  `n ∈ {1,5,14,30}` / `{2,14}`. **Covered.**
- "No lookahead: the value at i is unchanged when data after i changes" — developer's
  `test_single_series_indicators_have_no_lookahead`, `test_rsi_has_no_lookahead`,
  `test_atr_has_no_lookahead`, `test_cross_functions_have_no_lookahead`. **Covered.**
- "Speed: 1M values in < 0.5s for each indicator" — developer's
  `test_indicators_handle_one_million_values_fast`, re-run above and confirmed (0.25s total for
  all 8 functions combined on this dev machine, well inside budget) and already independently
  verified in CI on the slower GitHub Actions runner (see below). **Covered.**

No acceptance criterion from PLAN.md §8 T6 is uncovered.

## CI

Exact head SHA (unchanged by this review — only test files and docs are added on top; see commit
below): `657bb78da401090cfab1ac2b2219aaf8418990b2`.

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=657bb78da401090cfab1ac2b2219aaf8418990b2"
gh api "repos/jwiens-agent/fx-backtester/actions/runs/46435639029/jobs"
```

Result: `lint`, `test (3.11)`, `test (3.13)`, `ci` — all `conclusion: success`.

After pushing the tester's commit (test-only, below), the PR's head advances; CI on that new head
is tracked and reported separately via `gh pr checks <pr-url> --watch` (see completion handoff).

## Notes on the handoff

`TEST_HANDOFF.md` and `OWNER_GUIDE.md` are accurate and reproducible: every command, expected
count (767 passed baseline, 60 new in `test_indicators.py`), and the manual-check walkthrough
(`ind.rsi([1,2,1,4], 2) == [nan, nan, 50.0, 87.5]`) matched real execution. `gh pr view 11` was
used to confirm the PR body mirrors `OWNER_GUIDE.md` at the exact head `657bb78`, as claimed. No
inaccuracies found in either document. One very minor observation, non-blocking: the developer's
suite does not have an explicit "no input mutation" test; added as
`test_indicators_are_pure_no_input_mutation` in my file, and it passes against the real
implementation, so this was already true, just not directly asserted.

## Verdict

All acceptance criteria covered by passing tests (developer's + tester's), full suite green
(779 passed), lint/format clean, no frozen files or `stats.py`/T5 files touched, all three
hand-applied mutants (off-by-one window, wrong RSI seed, wrong Wilder recursion weight) caught by
the developer's suite (and two of three also independently caught by the tester's suite — the
third, `sma`'s off-by-one window, is caught by 6 of the developer's own tests even though my file
does not re-target `sma`'s raw numeric output directly), CI green on the exact review-start head.
Recommending acceptance pending green CI on the tester's commit's head.
