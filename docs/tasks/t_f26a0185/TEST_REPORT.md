# Test report: T15 correction round 1 (card t_f26a0185)

Branch `feat/t15-batch-run`, PR #17, head under test: `743f40937ec161d1b69fea23041df566b3aba7a2`.

## Setup

```bash
cd fx-backtester/.worktrees/t_f26a0185   # (worktree checked out to this head)
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Results:
- `ruff check .` → `All checks passed!`
- `ruff format --check .` → `82 files already formatted`
- `pytest -q` → **1182 passed** (matches TEST_HANDOFF.md's expectation)
- `pytest -q -m "not perf"` → **1175 passed, 7 deselected** (matches)
- `pytest -q tests/e2e/test_run_batch.py tests/cli/test_run_cli.py tests/report/test_summary.py tests/test_plan.py` → **84 passed** (16 + 29 + 4 + 35, matches the handoff's stated collected count)

## Test cases from TEST_HANDOFF.md — pass/fail

All test cases below are the ones the developer added/changed this round (TEST_HANDOFF.md's table). They already exist in the committed suite (commit 743f409); I reproduced the full run plus targeted collection to confirm each one is present and passing, and I independently re-verified 3 of the named mutants by actually applying and reverting them (not just reading the handoff's claim).

| # | Requirement | Test(s) | Result |
|---|---|---|---|
| R1a | R1 | `test_r1a_different_instruments_give_different_equity_curves_and_non_proportional_closes` | PASS |
| R1b | R1 | `test_r1b_one_runs_candles_equal_synthetic_candles_with_the_crc32_mixed_seed` | PASS |
| R1c | R1 | `test_workers_1_and_workers_2_give_identical_summary_json` | PASS |
| R2a/b/c | R2 | `test_positional_config_works`, `test_positional_config_and_flag_config_together_is_a_usage_error`, `test_positional_config_combined_with_flags_is_a_usage_error` | PASS |
| m7 | m7 | `test_name_with_config_file_is_a_usage_error` | PASS |
| m3 | m3 | `test_workers_below_1_is_a_usage_error` | PASS |
| R3a/b/c/d | R3 | `test_existing_nonempty_out_without_overwrite_exits_2`, `test_existing_nonempty_out_with_overwrite_succeeds`, `test_overwrite_removes_stale_error_txt_for_a_run_that_now_succeeds`, `test_out_dir_is_the_batch_dir_itself_no_timestamp_subdir` | PASS |
| R4a | R4 | `test_a_run_whose_algorithm_calls_sys_exit_is_status_error_not_a_raw_exit[1]` and `[2]` | PASS |
| R4b | R4 | `test_a_constructor_that_calls_sys_exit_is_a_config_error_exit_2` | PASS |
| R5a/b/c | R5 | `test_profit_factor_display_is_infinite_when_null_with_wins`, `test_profit_factor_display_is_n_a_when_null_without_wins`, `test_summary_html_shows_infinite_for_an_all_wins_run_and_n_a_for_a_zero_trade_run` | PASS |
| R6 | R6 | `test_worker_pool_never_sees_the_oanda_token` | PASS |
| R7 | R7 | `test_ac5_oanda_two_instruments_two_granularities_workers_2_via_cli` | PASS |
| m4 | m4 | `test_requested_algorithm_that_fails_to_import_shows_the_import_error` (CLI), `test_requesting_the_broken_algorithm_itself_is_a_config_error` (plan) | PASS |
| m5 | m5 | `test_round6_key_tuple_is_shared_with_run_report_not_duplicated` | PASS |
| test-hardening (spread) | n/a | `test_oanda_batch_writes_4_run_dirs_and_summary_files_csv_equals_json` asserts `row["spread_pips"] == 1.5` for every row | PASS |
| test-hardening (canary/capfd) | n/a | `test_canary_token_never_appears_in_any_batch_file_workers_2`, `test_canary_token_never_leaks_on_live_host_refusal_via_subprocess` | PASS |

## Mutants independently re-verified this round

Per the task's "tests must fail under the obvious mutant" requirement, I applied three of the nine mutants TEST_HANDOFF.md names, ran the targeted tests, confirmed failure, then reverted with `git checkout -- src/fxbt/batch.py` (confirmed `git status` clean afterward and the full 1182-test suite green again):

1. **R1** — `run_seed = base_seed` (dropped the crc32 mix) in `_load_run_candles`.
   → `test_r1a_different_instruments_give_different_equity_curves_and_non_proportional_closes` and `test_r1b_one_runs_candles_equal_synthetic_candles_with_the_crc32_mixed_seed` both FAILED as predicted (close-series equality assertion false).
2. **R6** — dropped `initializer=_worker_initializer` from the `ProcessPoolExecutor(...)` call in `_run_all`.
   → `test_worker_pool_never_sees_the_oanda_token` FAILED as predicted (`token=True` instead of `token=False` in the error row).
3. **R4** — `except (Exception,)` instead of `except (Exception, SystemExit)` in `_execute_run`.
   → `test_a_run_whose_algorithm_calls_sys_exit_is_status_error_not_a_raw_exit[1]` and `[2]` both FAILED as predicted (raw `SystemExit: 3` propagated out of `run_cmd.main` instead of becoming an error row).

All three mutants were reverted; the worktree is clean and the full suite passes again (1182 passed).

## Frozen-file / scope check

`git diff --stat 573da58 743f409` shows this round's commit touches only: `docs/tasks/t_f26a0185/OWNER_GUIDE.md`, `docs/tasks/t_f26a0185/TEST_HANDOFF.md`, `src/fxbt/batch.py`, `src/fxbt/commands/run.py`, `src/fxbt/report/summary.py`, and their four test files. No frozen files (`docs/PLAN.md`, `SPEC.md`, `tests/conftest.py`, `pyproject.toml`, `.github`, `README.md`, or any source file outside `batch.py`/`report/summary.py`/`commands/run.py`) were touched.

## Acceptance-criteria coverage (architect decision comment, PR #17 #issuecomment-7290059543)

Every blocking item R1–R7 and every cheap non-blocking item (m3, m4, m5, m6, m7, m8, the spread assertion, the capfd canary) listed in the architect's decision comment is covered by at least one of the tests above. m1, m2, m9 are explicitly out of scope for this round (deferred follow-ups) and are correctly not addressed or tested.

m6 (refresh OWNER_GUIDE/PR-body counts) is a documentation item, not a test item; I verified it directly: `docs/tasks/t_f26a0185/OWNER_GUIDE.md` and the live PR #17 body (`gh pr view 17 --json body`) both state the same counts (1182 passed; 1175/7 deselected; 84 tests across the four changed suites) and the same R1–R7/m3–m8 narrative.

**No acceptance criterion from this round's required-changes list is uncovered.**

## CI

Exact head `743f40937ec161d1b69fea23041df566b3aba7a2`, workflow run [46503485069](https://github.com/jwiens-agent/fx-backtester/actions/runs/46503485069):

- `lint` → success
- `test (3.13)` → success
- `test (3.11)` → success
- `ci` → success

Confirmed via `gh api repos/jwiens-agent/fx-backtester/actions/runs/46503485069/jobs` and re-confirmed via `gh pr checks 17 --watch` (see below).

## Handoff accuracy

TEST_HANDOFF.md's instructions, counts, mutant list, and test-case table were all accurate and reproduced exactly as written — no corrections needed. One minor clarification for a future reader: the handoff's setup commands assume `cd fx-backtester` (the repo root checkout), while this review ran from the task's worktree at `.worktrees/t_f26a0185`, which is equivalent (same commit) but worth noting since the two paths differ.

## Verdict

All test cases pass, all named mutants were independently reproduced to kill the intended tests, the full suite and the "not perf" subset match the handoff's expected counts, ruff is clean, no frozen files were touched, every architect-required item (R1–R7, m3–m8 non-blocking, test-hardening items) is covered, and CI is green on the exact head. Recommending this round proceed to reviewer/architect assessment.
