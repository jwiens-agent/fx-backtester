# TEST_REPORT — T5: stats and equity curve (card t_f2d8c747)

Branch: `feat/t5-stats`. Developer head at review time: `fada3b5` (PR #9, draft).
Reviewed by: tester (round 1, artifact + execution lens).

## Setup

```
cd .worktrees/t_f2d8c747
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Baseline (developer's state, before adding tester tests)

```
.venv/bin/ruff check .            # All checks passed!
.venv/bin/ruff format --check .   # 46 files already formatted
.venv/bin/pytest -q               # 612 passed, 0 failed, 0 skipped
```

Matches `docs/tasks/t_f2d8c747/TEST_HANDOFF.md` exactly.

Frozen-files check (corrected pathspecs and merge-base diff — see finding #10, PR #9 review
comment 7277851847; the original command used bare `cli.py`/`__main__.py`, which do not exist at
the repo root, and a direct `origin/main` diff rather than the merge-base `...HEAD` form):
```
git diff origin/main...HEAD -- src/fxbt/__init__.py src/fxbt/cli.py src/fxbt/__main__.py \
  src/fxbt/commands tests/conftest.py pyproject.toml README.md docs/PLAN.md
```
→ empty output. No frozen file touched.

## Independent test file added

`tests/test_t5_tester_verification.py` — 10 new tests, written independently (own helpers, not
reusing the developer's `_result_with_net_pips`), covering:

| Case | Status | Covers |
|---|---|---|
| `test_all_losses_gives_null_avg_win_and_zero_profit_factor` | PASS | Symmetric "all losses" edge case the handoff explicitly flagged as an unasserted gap. `avg_win is None`, `avg_loss` is the mean (not sum), `profit_factor == 0.0` (there ARE losses, so the null-on-no-losses rule does not apply). |
| `test_avg_loss_is_mean_not_sum` | PASS | `avg_loss` is a mean, not a sum, on a non-trivial 3-value set. |
| `test_equity_curve_with_idle_candles_between_trades` | PASS | Equity curve shape when exits are non-adjacent (idle candles between trades), confirming exit ordering, cum_pips values, final carry-forward point, and time monotonicity independent of the developer's adjacent-candle construction. |
| `test_type_error_message_is_informative` | PASS | `compute_stats` `TypeError` message is non-empty and names `BacktestResult`. |
| `test_value_error_message_is_informative` | PASS | `compute_stats` `ValueError` (empty candles) message is non-empty and mentions "candle". |
| `test_equity_curve_value_error_message_is_informative` | PASS | `equity_curve`'s empty-candles `ValueError` message is non-empty. |
| `test_mutant_win_rate_uses_all_trades_denominator` | PASS | Mutant check: win_rate denominator is `trades`, not `wins+losses`. |
| `test_mutant_drawdown_is_peak_to_trough` | PASS | Mutant check: `max_drawdown_pips` is the peak-to-trough walk, distinct from `abs(worst_trade)`. |
| `test_mutant_breakeven_excluded_from_wins_and_losses` | PASS | Mutant check: breakeven trades (net==0) are excluded from both `wins` and `losses`. |
| `test_mutant_profit_factor_no_losses_is_null` | PASS | Mutant check: `profit_factor` is `None`, not `0`/`inf`/an exception, when there are no losses. |

Run:
```
.venv/bin/pytest -q tests/test_t5_tester_verification.py
```
→ **10 passed**.

## Mutant verification (independently reproduced, not just trusting the developer's claim)

I hand-patched `src/fxbt/stats.py` with four mutants (each reverted after the check) and reran
both the developer's `tests/test_stats.py` and my own `tests/test_t5_tester_verification.py`
against each:

1. **win_rate denominator → `wins + losses`** instead of `trades`.
   - Developer suite: 2 failed (`test_hand_computed_sequence_rates_and_averages`,
     `test_win_rate_denominator_is_all_trades_not_wins_plus_losses`).
   - Tester suite: 1 failed (`test_mutant_win_rate_uses_all_trades_denominator`).
2. **wrong drawdown → `abs(min(net))`** instead of the peak-to-trough running-peak walk.
   - Developer suite: 3 failed (`test_hand_computed_sequence_drawdown_and_extremes`, `test_one_trade`,
     `test_max_drawdown_is_peak_to_trough_not_total_loss`).
   - Tester suite: 1 failed (`test_mutant_drawdown_is_peak_to_trough`).
3. **breakeven counted as a win → `wins_mask = net >= 0`** instead of `net > 0`.
   - Developer suite: 4 failed.
   - Tester suite: 2 failed (`test_mutant_win_rate_uses_all_trades_denominator`,
     `test_mutant_breakeven_excluded_from_wins_and_losses`).
4. **profit_factor division-by-zero mutant** → returns `sum_wins`/a non-null value when there are
   no losses, instead of `None`.
   - Developer suite: 3 failed.
   - Tester suite: 1 failed (`test_mutant_profit_factor_no_losses_is_null`).

All four mutants were caught by both suites independently; `src/fxbt/stats.py` was restored to
the original (`fada3b5`) content after each check (confirmed via `git diff` showing no changes to
`src/fxbt/stats.py` at the end).

## Full suite after adding the tester file

```
.venv/bin/ruff check .            # All checks passed!
.venv/bin/ruff format --check .   # 47 files already formatted
.venv/bin/pytest -q               # 622 passed, 0 failed, 0 skipped (612 + 10 new)
```

## Acceptance criteria (PLAN.md §8 T5) mapped to evidence

- Hand-computed stats for `[+20, -10, +5, -15, 0]` (total 0; wins 2, losses 2, breakeven 1;
  win_rate 0.4; avg_win 12.5; avg_loss -12.5; profit_factor 1.0; max_drawdown 20; best 20;
  worst -15) — covered by developer's tests #1-3 and re-confirmed by
  `test_mutant_win_rate_uses_all_trades_denominator` / `test_mutant_drawdown_is_peak_to_trough`. **Covered.**
- Edge cases: zero trades (nulls, drawdown 0) — developer's `test_zero_trades_gives_nulls_and_zero_drawdown`.
  All wins (profit_factor null) — developer's `test_all_wins_gives_null_profit_factor`, and the
  symmetric all-losses case now also covered by my
  `test_all_losses_gives_null_avg_win_and_zero_profit_factor`. One trade — developer's `test_one_trade`.
  **Covered** (the all-losses gap the handoff flagged is now closed).
- Equity curve shape (first point at `time[0]` = 0, one point per exit, final point at `time[n-1]`)
  — developer's tests #18-21, plus my `test_equity_curve_with_idle_candles_between_trades` for the
  non-adjacent-exits case. **Covered.**

No acceptance criterion from PLAN.md §8 T5 is uncovered.

## CI

Exact head SHA at this review (round 1, tester): `fada3b5d32022bb2c1654497d75c8df4f9488839`
(the developer's commit only — this review's own commit landed after, see below). This SHA is
**not** PR #9's final head: the architect's round-1 correction (D1/D2, card `t_ac278231`) and
further rounds added commits after this review. For CI on the final head, see
`docs/tasks/t_ac278231/OWNER_GUIDE.md`, which records the head SHA and CI run checked at the end
of that round.

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=fada3b5d32022bb2c1654497d75c8df4f9488839"
gh api "repos/jwiens-agent/fx-backtester/actions/runs/46413160273/jobs"
```

Result (at that SHA, not the final head): `lint`, `test (3.11)`, `test (3.13)`, `ci` — all
`conclusion: success`.

`gh pr checks 9` itself returned a GraphQL permission error ("Resource not accessible by personal
access token") on this token rather than a real check result; the `gh api` runs/jobs query above
is the authoritative source and shows all 4 checks green on the exact head commit. After pushing
the tester's commit (test-only, see below), the PR's head will advance; CI on that new head is
tracked separately per the review protocol (`gh pr checks <pr-url> --watch`).

## Notes on the handoff

The `TEST_HANDOFF.md` and `OWNER_GUIDE.md` are accurate and reproducible: every command, expected
count (612 passed, 23 new in test_stats.py), and manual-check walkthrough matched real execution.
One minor, non-blocking gap it already self-disclosed: the "all losses" edge case had no dedicated
test (mirrors "all wins"). That gap is closed by this review's
`test_all_losses_gives_null_avg_win_and_zero_profit_factor`. No other inaccuracies found.

## Verdict

All acceptance criteria covered by passing tests (developer's + tester's), full suite green
(622 passed), lint/format clean, no frozen files touched, all 4 obvious mutants killed by both
suites independently, CI green on the exact head at review start. Approving.
