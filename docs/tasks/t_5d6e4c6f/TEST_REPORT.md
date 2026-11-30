# T4 — Engine: fills and trade accounting — Tester report

Card: t_5d6e4c6f. Branch: `feat/t4-engine`. PR: https://github.com/jwiens-agent/fx-backtester/pull/7
(draft). Reviewed at developer head `3965fcbdd4818fe55e180bcd3bfc26e414e0e710`.

## Setup

```
cd .worktrees/t_5d6e4c6f
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Python 3.13.18, pytest 8.3.3, ruff 0.6.9 (matching `pyproject.toml` dev deps).

## Commands run

```
.venv/bin/ruff check .                     # All checks passed!
.venv/bin/ruff format --check .            # files already formatted
.venv/bin/pytest -q                        # baseline: 438 passed
.venv/bin/pytest -q tests/test_t4_tester_verification.py -v   # 12 passed (new)
.venv/bin/pytest -q                        # after adding tests: 450 passed
```

## New tests added (`tests/test_t4_tester_verification.py`, 12 cases)

Written independently of the developer's `tests/test_engine.py`, targeting
contract clauses and defect classes that file does not pin down directly:

| Test | Covers | Result |
|---|---|---|
| `test_reversal_new_trade_size_is_from_its_own_signal_not_the_old_one` | Reversal: new trade's `size` comes from its own entry event, not the trade it replaced | PASS |
| `test_signal_index_is_the_event_index_not_the_fill_index` | §3.5 rule 3: `signal_index` is the event index `E[k]`, distinct from `entry_index = E[k]+1` | PASS |
| `test_exit_signal_index_is_the_closing_event_not_the_fill_index` | §3.5 rule 4: `exit_signal_index` is the closing event index, distinct from `exit_index` | PASS |
| `test_reversal_new_trade_opens_at_exact_same_index_and_price_as_old_exit` | §3.5 rule 4 clause: "On a reversal the new trade opens at the same index and price" | PASS |
| `test_cum_pips_accumulates_across_independent_sequential_trades` | `cum_pips` running sum across two *non-reversal* sequential trades | PASS |
| `test_nan_size_at_non_entry_bar_does_not_raise_and_does_not_affect_result` | Explicit "NaN size at non-entry bars is legal" note in the handoff/PLAN | PASS |
| `test_redundant_short_keeps_original_size_too` | Mirrors developer's redundant-LONG test for SHORT (symmetry of the absolute state machine) | PASS |
| `test_default_pip_size_for_eur_usd_matches_fallback` | `result.pip_size` matches `fallback_pip_size` for a non-JPY pair, not just JPY | PASS |
| `test_backtest_signals_length_mismatch_raises_when_signals_longer` | Length-mismatch validation, the direction not exercised by the developer's test (signals longer than candles) | PASS |
| `test_zero_spread_pips_is_accepted_and_has_no_cost` | `spread_pips=0.0` boundary (finite, zero cost) | PASS |
| `test_negative_spread_pips_is_finite_and_accepted` | Negative but finite `spread_pips` is accepted per the validation contract (only finiteness is required) | PASS |
| `test_reversal_chain_each_trade_keeps_its_own_distinct_size` | Size provenance across **two** consecutive reversals (stronger than the two-trade case) | PASS |

All 12 pass against the unmodified implementation; full suite after adding
them: **450 passed** (438 developer + 12 tester), ruff check/format clean.

## Live mutant verification (not committed; reverted after each check)

1. **Handoff's claimed mutant** — flipped `net_pips = gross_pips - spread_cost_pips`
   to `+` in `src/fxbt/engine.py`, ran `tests/test_engine.py`: exactly
   `test_multiplier_and_spread` and `test_spread_is_subtracted_not_added`
   failed (2 failed, 28 passed), matching the handoff's claim exactly.
   Reverted; `git diff --stat src/fxbt/engine.py` showed no residual diff.

2. **New mutant, targeting a gap the developer's own mutant tests don't
   cover** — replaced `entry_size = size_all[entry_signal_index]` with a
   version that always reuses the *first* trade's size for every
   subsequent entry (breaking size provenance across a reversal). Result:
   exactly the two tester tests that pin size provenance across reversals
   failed —
   `test_reversal_new_trade_size_is_from_its_own_signal_not_the_old_one`
   and `test_reversal_chain_each_trade_keeps_its_own_distinct_size` (2
   failed, 10 passed) — while every developer test still passed, showing
   this was a real gap the tester tests close. Reverted; confirmed
   `git status --short` shows no change to `src/fxbt/engine.py` (only the
   new, untracked test file).

## Acceptance criteria mapping (PLAN.md §8 T4 / AC6)

| Criterion | Evidence |
|---|---|
| Every hand-computed case in the §3.5 table passes with `pytest.approx(abs=1e-9)` | `tests/test_engine.py::test_long_fills_at_next_open`, `test_short`, `test_multiplier_and_spread`, `test_jpy_pip_size`, `test_reversal_then_end_of_data`, `test_last_bar_signal_is_ignored`, `test_redundant_signals_keep_original_size`, `test_no_lookahead_only_open_i_plus_1_matters` (all use `abs=1e-9`) |
| Extra cases: CLOSE while flat; many reversals in a row; entry on second-to-last candle closed at end of data; zero events | `test_close_while_flat_is_a_no_op`, `test_many_reversals_in_a_row`, `test_entry_second_to_last_candle_closes_at_end_of_data`, `test_zero_events_gives_zero_trades` |
| A test asserts no Python-level loop over candles (200k candles, `Candles.__getitem__` monkeypatched to fail, < 0.5 s) | `test_backtest_signals_has_no_python_loop_over_candles` — verified it actually runs and passes (< 0.5 s) in this environment |

All three AC6 criteria are covered by the developer's own test suite; no
uncovered criteria. The tester's additional 12 tests are defense-in-depth
on contract details (signal_index/entry_index semantics, size provenance
across reversals, NaN-size legality, boundary/validation cases) that are
implied by §3.5 but not independently pinned by the developer's suite.

## Frozen files / scope check

```
git diff --stat 05a5855..3965fcb -- src/fxbt/__init__.py cli.py __main__.py \
  src/fxbt/commands tests/conftest.py pyproject.toml .github README.md docs/PLAN.md
```
produced no output — none of the frozen files or `docs/PLAN.md` were
touched. Only `src/fxbt/engine.py`, `tests/test_engine.py`, and the two
`docs/tasks/t_5d6e4c6f/*.md` docs were added/changed by the developer.

## CI

Exact-head CI (`gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"`)
is checked for the final pushed head (developer commit `3965fcb` + this
tester's test-only commit) after pushing — see the Kanban completion
metadata for the confirmed run IDs/conclusions. PR #7 is a draft against
`main`; base `baseRefName` confirmed as `main`.

## Handoff review

`docs/tasks/t_5d6e4c6f/TEST_HANDOFF.md` and `OWNER_GUIDE.md` were read in
full. Both accurately describe the implementation and test suite: test
counts (30 in `test_engine.py`, 438 full suite baseline), the mutant
check instructions (verified to reproduce exactly as described), and the
"NaN size at non-entry bars is legal" note (verified directly). No
inaccuracies found; nothing in the handoff was unclear or wrong.

## Verdict

No defects found. All AC6 criteria are covered. The implementation is
vectorized (no Python loop over candles, confirmed by the monkeypatch
test), follows §3.5 exactly for fills, reversals, end-of-data closes, JPY
pip size, and spread/multiplier accounting, with strict input validation
and clear error messages. Recommending approval pending green CI on the
final pushed head.
