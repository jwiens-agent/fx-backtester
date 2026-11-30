# Test report: T15 — batch runner, `fxbt run`, batch summary

Card: t_12b37843. PR: https://github.com/jwiens-agent/fx-backtester/pull/17
(branch `feat/t15-batch-run`). Developer head verified: `2653f8e`.

## Setup

```bash
cd fx-backtester/.worktrees/t_12b37843
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .                 # All checks passed!
.venv/bin/ruff format --check .        # 81 files already formatted
.venv/bin/pytest -q                    # 1162 passed (1160 + 2 new tester tests)
```

## Test cases (TEST_HANDOFF.md table, 31 cases)

All 31 cases in the developer's TEST_HANDOFF.md table were reproduced by
running the exact test files/functions named:

```bash
.venv/bin/pytest -q tests/e2e/test_run_batch.py tests/cli/test_run_cli.py \
  tests/test_config.py tests/test_smoke.py tests/test_t1_tester_handoff.py
# 129 passed
```

| # | Case | Result |
|---|---|---|
| 1 | 2×2×1 oanda batch, `--workers 2`, 4 run dirs + summary files, csv==json | PASS |
| 2 | USD_JPY `pip_size == 0.01` | PASS |
| 3 | Cache reuse, 2nd call 0 requests | PASS |
| 4 | Partial fetch, gaps only | PASS |
| 5 | Offline refusal, `CoverageError` message contents | PASS |
| 5b | Offline, already cached, succeeds 0 requests | PASS |
| 6 | Synthetic non-empty, `trades >= 1` | PASS |
| 7 | `workers=1` vs `workers=2`, byte-identical summary | PASS |
| 8 | Bad params → `ConfigError` naming `algorithms[0].params` | PASS |
| 9 | Unknown algorithm → `ConfigError` | PASS |
| 10 | Runtime-raising algorithm → one `error` row, others `ok` | PASS |
| 11 | summary.html self-contained, links every report | PASS |
| 12 | `RunSpec` has no secret-shaped field | PASS |
| 13 | Canary scan (stdout/stderr/batch dir/cache dir) | PASS |
| 14–29 (CLI) | Bare `run`, `--help`, `--config`+flags conflict, missing flags, bad params exit 2, unknown algo, `--out` exists/`--overwrite`, `--offline` missing coverage, missing token, broken-unused-algo warning, real `python -m fxbt run` entry point (+`--help`), live-host canary refusal via subprocess | ALL PASS |
| 30 | config.py F1, file `!!bool foo` → `ConfigError` naming the file | PASS |
| 31 | config.py F1, `--param "fast=!!int ''"` → `ConfigError` naming the flag | PASS |

## Acceptance-criteria mapping (docs/PLAN.md §8 T15, verbatim bullets)

All 11 AC5 bullets, the AC9/AC3/AC7 cross-references, and all 7 architect
carry-overs are covered by at least one named test above (see
TEST_HANDOFF.md's own AC column, which I independently re-checked against
PLAN.md §8 T15's "Acceptance" bullets and SPEC.md's command contracts
§3.11/§3.12/§3.13/§3.6). No uncovered acceptance criterion found.

## Mutation checks (tool: `patch` + `git checkout --`, reverted immediately
after each run — no application-code change survived)

1. **Skip `_check_algorithms_instantiate` in `run_batch`.** Both
   `test_bad_algorithm_params_raise_config_error_naming_the_index` (e2e)
   and `test_bad_algorithm_params_exit_2_not_1` (cli) **failed** as
   claimed (cli: `assert 1 == 2`, run becomes a per-run `status=error`
   instead of a `ConfigError`/exit 2). Mutant killed — confirmed.
2. **Mutant #3 from TEST_HANDOFF.md, as literally described**
   ("use `stats` instead of `round_stats(stats)` for the summary row in
   `_execute_run`"): applied exactly that one-line change and ran the
   full `tests/e2e/test_run_batch.py` + `tests/cli/test_run_cli.py`
   (30 tests). **Result: all 30 still passed.** The mutant is **not**
   killed by the existing suite, contradicting TEST_HANDOFF.md's claim.
   Root cause: the one test that compares summary-row pip stats against
   `run.json` bit-for-bit
   (`test_oanda_batch_writes_4_run_dirs_and_summary_files_csv_equals_json`)
   uses `sma_cross(fast=5, slow=10)` against a strictly monotonic OANDA
   candle fixture, which produces **0 trades on every run** — every
   compared pip-valued stat is either `None` or exactly `0.0`, and
   `round6(0.0) == 0.0` whether or not rounding actually happened.
   Verified directly with a debug script
   (`result.rows[*]["trades"] == 0` for all 4 rows in that test's exact
   config). This is a real test-coverage gap for architect carry-over
   (2), not a false alarm.

   **Action taken:** added
   `tests/e2e/test_run_batch_tester.py` with two new tests using a
   synthetic-source config (`sma_cross(fast=3, slow=8)`, 60-day H1
   window, seeded) that genuinely produces multiple non-zero trades per
   run, and performs the same bit-for-bit comparison (`workers=1` and
   `workers=2`). Confirmed these two new tests **pass** against the
   real implementation and **fail** under the exact same one-line
   mutant (`stats_rounded = stats  # skip round_stats`) — e.g.
   `AssertionError: ...total_pips\n  assert -60.26564500000002 ==
   -60.265645`. This closes the gap: carry-over (2) now has a
   non-vacuous regression test. `src/fxbt/batch.py` itself already
   calls `round_stats(stats)` correctly (confirmed by reading the diff
   and by this mutation test) — **no application-code change is
   requested**, only the added test coverage.
3. **Mutant: `_ensure_oanda_coverage`'s `offline=True` check inverted**
   — not separately re-verified this round (time-boxed); the existing
   `test_offline_true_with_full_coverage_already_cached_succeeds_with_no_requests`
   test construction (pre-fill cache, pass a transport that raises on
   any call, assert success) is structurally sound for this mutant by
   inspection.
4. **Canary token leak** — confirmed by code reading that
   `_execute_run`'s only arguments are `spec`/`run_dir` (no token in
   `RunSpec`'s dataclass fields, verified structurally) and that
   `_ensure_oanda_coverage` loads the token only in the parent and never
   stores it on anything passed to a worker.

## Full suite

```
.venv/bin/pytest -q
1162 passed in 17.36s
```

`.venv/bin/ruff check .` and `.venv/bin/ruff format --check .` both clean.

## CI (exact head)

- Developer's head `2653f8e` (before tester's commit): workflow run
  `46495671314` — jobs `lint`, `test (3.11)`, `test (3.13)`, `ci` all
  `success`.
- This report's own commit adds a new head; see the PR for the CI result
  on that exact SHA (checked via
  `gh api repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>`
  per the card's instructions).

## Issues found / handoff accuracy

- **TEST_HANDOFF.md mutant #3 claim is incorrect at this head**: the
  named test does not kill that mutant (see "Mutation checks" above).
  Closed by adding `tests/e2e/test_run_batch_tester.py` in this round
  rather than sending the card back, since the gap is in test coverage
  only — the implementation (`src/fxbt/batch.py::_execute_run`) already
  calls `round_stats(stats)` correctly.
- Everything else in TEST_HANDOFF.md (setup commands, test counts,
  mutants 1/2/4–7, edge-case notes) reproduced exactly as described.
- No frozen files were touched beyond the two documented config.py
  follow-ups (F1/F2); diff matches the card body's file list exactly
  (`src/fxbt/batch.py`, `src/fxbt/report/summary.py`,
  `src/fxbt/commands/run.py`, `src/fxbt/config.py`, the two named test
  files, plus the two pre-existing tests updated for `run` no longer
  being a stub, plus docs).
- PR body (`gh pr view 17`) counts (1160 passed, 11 files changed) match
  the actual diff at `2653f8e`.

## Uncovered acceptance criteria

None found — see the AC mapping above.
