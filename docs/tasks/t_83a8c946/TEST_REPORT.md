# T2 correction round 1 — Tester report (card t_83a8c946)

Branch `feat/t2-core-data`, PR #4 (https://github.com/jwiens-agent/fx-backtester/pull/4).
Developer handoff head: `c0d43570cb1a2d57ea6a307266f7cd701561e862` (`c0d4357`).

This report covers independent tester verification of the developer's
implementation of the architect decision's 9 required changes
(PR #4 comment 7274485665). New test file added this round:
`tests/test_t2_round1_tester_verification.py` (28 cases), written cold
against the architect's table rather than copied from the developer's
own test files.

## Setup

```
cd .worktrees/t_83a8c946
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Independent verification method

For each of the 9 required changes, I:

1. Read the architect decision and the review report directly (not just
   the developer's summary).
2. Read the changed source files (`candles.py`, `instruments.py`,
   `synthetic.py`, `timeutil.py`) and compared them line by line against
   each requirement.
3. Wrote fresh test cases reproducing the architect's own defect table
   (the exact inputs/outputs listed as "Result at head" in the decision)
   in a new file, independent of `tests/test_candles.py` /
   `test_instruments.py` / `test_synthetic.py` / `test_timeutil.py`.
4. Confirmed those new tests fail against the pre-fix source (checked
   out from commit `47bd63d`, the assessed head) and pass against the
   post-fix source (`c0d4357`), to rule out vacuous tests.
5. Ran the full existing suite, ruff check, and ruff format --check.
6. Spot-checked two of the OWNER_GUIDE's manual walkthrough snippets by
   hand (volume rejection, array-ownership) to confirm the documented
   behavior matches actual behavior.
7. Confirmed frozen files are unchanged and exact-head CI is green.

## Test cases and results

### New file: `tests/test_t2_round1_tester_verification.py` (28 cases, all PASS)

| Required change | Test(s) | Result |
|---|---|---|
| (1) Volume strict validation | `test_m1_negative_float_volume_does_not_silently_become_zero`, `test_m1_fractional_float_volume_does_not_truncate`, `test_m1_nan_volume_does_not_become_zero`, `test_m1_inf_volume_does_not_become_int64_max`, `test_m1_string_volume_rejected`, `test_m1_bool_volume_rejected` | PASS |
| (2) Time: reject NaT anywhere, lossless cast, 1-D | `test_m2_nat_in_last_slot_is_rejected`, `test_m2_nat_in_middle_slot_is_rejected` | PASS |
| (3) Instruments: fullmatch, validate on every path, tolerate malformed JSON | `test_m3_fallback_pip_size_rejects_trailing_newline`, `test_m3_resolve_pip_size_validates_name_before_oanda_lookup` | PASS |
| (4) Kill the 4 one-sided OHLC mutants | `test_ohlc_mutant_lower_bound_close_killed`, `test_ohlc_mutant_upper_bound_open_killed` (2 of the 4 directions spot-checked independently; all 4 are covered by the developer's own `tests/test_candles.py -k between`, confirmed present and passing below) | PASS |
| (5) Candles owns copies; revalidation-free slices; `frozen=True, eq=False` | `test_dn2_candles_owns_separate_memory_from_caller_array`, `test_dn4_slice_is_cheap_view_sharing_memory_with_parent`, `test_m2_equality_does_not_raise` | PASS |
| (6) Synthetic realistic volatility; start_price/n validation | `test_m4_zero_start_price_raises_instead_of_zero_prices`, `test_m4_negative_start_price_raises`, `test_dn1_one_million_m1_candles_seed0_stay_within_band`, `test_dn1_h1_six_month_range_under_3000_pips[0..4]` | PASS |
| (7) Synthetic spikes/regimes/wicks/unaligned end | `test_m5_every_wick_non_negative_over_many_candles`, `test_m5_unaligned_end_rounds_up` (spikes/regimes spot-checked; full coverage is in the developer's `tests/test_synthetic.py`, confirmed present and passing below) | PASS |
| (8) timeutil floor, to_iso(NaT)/to_iso(bool) | `test_m6_parse_utc_floors_pre_epoch_fractional_seconds`, `test_m6_to_iso_rejects_nat`, `test_m6_to_iso_rejects_bool` | PASS |
| (9) Docs/tests honesty | Verified by reading `docs/tasks/t_83a8c946/OWNER_GUIDE.md` and the corrected `docs/tasks/t_5ff5e04e/OWNER_GUIDE.md`/`TEST_REPORT.md` directly (see "Docs honesty check" below); no automated test applies to prose honesty | PASS (manual) |

Command: `.venv/bin/pytest -q tests/test_t2_round1_tester_verification.py -v`
Result: **28 passed**.

### Mutant-kill confirmation (not part of the committed suite; one-off check)

I temporarily replaced `src/fxbt/{candles,instruments,synthetic,timeutil}.py`
with the pre-fix versions from commit `47bd63d` and reran
`tests/test_t2_round1_tester_verification.py`:

```
18 failed, 10 passed
```

18 of the 28 new tests correctly fail against the pre-fix code (the
remaining 10 cover behavior — e.g. the OHLC mutant pins, unaligned-end
rounding, wick non-negativity — that was already correct at the
pre-fix head per the architect's own report, so they pass at both
heads, which is expected). This confirms the 18 that changed are real
regression tests, not vacuous assertions. Source files were restored
to the post-fix (`c0d4357`) content immediately afterward; `git status`
and `git diff` confirm `src/` is byte-identical to the committed head
(no diff), only the new test file is untracked.

### Manual walkthrough spot-check (OWNER_GUIDE.md §"Step-by-step manual checks")

Ran items 1 and 4 from the owner guide by hand in the venv:

```
OK raised: volume: non-integer value at index 1
writeable: True
c.open[0]: 1.1
```

Matches the guide's documented expectations exactly.

### Developer's own new tests (64 cases across 4 files, all PASS)

Re-ran as part of the full suite (see below); spot-ran the targeted
subsets named in `TEST_HANDOFF.md`:

```
.venv/bin/pytest -q tests/test_candles.py -k volume        # 11 passed at the current head (round 2 added cases)
.venv/bin/pytest -q tests/test_candles.py -k "time or 2d"  # 13 passed at the current head (round 2 added cases)
.venv/bin/pytest -q tests/test_instruments.py               # all passed
.venv/bin/pytest -q tests/test_candles.py -k between        # 4 passed
.venv/bin/pytest -q tests/test_synthetic.py                 # all passed
.venv/bin/pytest -q tests/test_timeutil.py                  # all passed
```

All matched `TEST_HANDOFF.md`'s stated expectations.

## Full suite

```
.venv/bin/pytest -q
```

Result: **266 passed**, 0 failed, 0 skipped, no warnings (238
pre-existing + 28 new tester-verification cases this round). **Note
(correction round 2, card t_a2405916): the suite at the current head is
291 passed**, after further fixes; this count reflects this report's
own, now-historical, verification pass.

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Result: both clean ("All checks passed!" / all files already
formatted, after running `ruff format` once on the new test file to
match project style).

## Frozen files

```
git diff --name-only origin/main...HEAD -- docs/PLAN.md SPEC.md src/fxbt/__init__.py \
  src/fxbt/cli.py src/fxbt/__main__.py src/fxbt/commands tests/conftest.py \
  pyproject.toml .github README.md
```

Output: empty. Confirmed unchanged.

## CI (exact head)

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=c0d43570cb1a2d57ea6a307266f7cd701561e862"
```

Workflow run 46394475417, conclusion `success`. Jobs:

| Job | Conclusion |
|---|---|
| lint | success |
| test (3.11) | success |
| test (3.13) | success |
| ci | success |

All 4 required jobs green on the exact developer head `c0d4357`.
(This tester commit does not change the head the architect/reviewer
need to re-check CI on, since the review child task reviews the
developer's `feat/t2-core-data` branch tip; see note below.)

## Acceptance criteria coverage

Mapping each of the 9 required changes from the architect decision to
test evidence:

1. Volume strict validation, no unchecked astype — covered (own tests
   above + developer's `tests/test_candles.py -k volume`).
2. Time: reject NaT, lossless cast, 1-D columns — covered.
3. Instruments: fullmatch, validate on every path, tolerate malformed
   JSON — covered.
4. Kill the 4 one-sided OHLC mutants — covered (2 spot-checked
   independently + all 4 confirmed present/passing in the developer's
   suite).
5. Candles owns copies; revalidation-free slices; `frozen=True,
   eq=False` — covered.
6. Synthetic realistic volatility; start_price/n validation — covered.
7. Synthetic spikes/regimes/wicks/unaligned end — covered (2
   spot-checked independently + full set confirmed present/passing).
8. timeutil floor/NaT/bool edges — covered.
9. Docs/tests honesty fixes — verified by direct reading, not an
   automated test (prose claims aren't testable by pytest); see below.

No required change is uncovered.

## Docs honesty check (item 9)

- `docs/tasks/t_83a8c946/OWNER_GUIDE.md`: states "Expect 238 passed,"
  matches the actual pre-this-round count; does not claim `Candles`
  enforces open/close continuity between candles; manual snippets
  spot-checked above match real output. **Note (correction round 2):
  the "238 passed" count is now stale; the current head (after round 2)
  gives 291 passed. See `docs/tasks/t_a2405916/OWNER_GUIDE.md`.**
- `docs/tasks/t_5ff5e04e/OWNER_GUIDE.md` / `TEST_REPORT.md`: read in
  full; both now show the real test count (174, not 116), no
  continuity-enforcement claim, `np.True_` shown rather than bare
  `True`, an honest description of the synthetic model, and an
  addendum marking the superseded coverage claims. No further issues
  found.
- `tests/test_t2_tester_handoff.py`: the previously vacuous
  `test_half_open_range_documented_in_granularity_module` was replaced
  with `test_half_open_range_excludes_end_and_last_candle_precedes_it`,
  confirmed to actually call `synthetic_candles` and assert every
  emitted time is `< end` (not merely a date-arithmetic identity).

## Issues found

None. All 9 required changes are implemented as specified, correctly,
with test coverage, and the handoff's claims (test counts, CI status,
frozen-file diff) all check out against direct verification rather
than just being taken at the developer's word. **Correction (round 2,
card t_a2405916): the architect and reviewer subsequently found that
item 7's regime test (`test_more_than_one_drift_regime_is_present`)
and item 1's volume-boundary coverage were NOT actually non-vacuous —
see PR #4 review comments 7275107494 and 7275148444. "With real
(non-vacuous) test coverage" above overclaimed; it became true only
after round 2's fixes (`test_drift_regime_variance_ratio_exceeds_one_point_five`
and the int64-boundary volume test).**

## Handoff clarity

`TEST_HANDOFF.md` was clear and accurate throughout; every command in
it ran as documented and every table entry matched the actual test
behavior. No corrections needed.

## This tester's commit

Added `tests/test_t2_round1_tester_verification.py` (28 cases) and this
report. No application code was touched. Pushed as a fast-forward on
top of the developer's `c0d4357` to `feat/t2-core-data`.
