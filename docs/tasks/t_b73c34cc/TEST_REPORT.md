# TEST_REPORT — T8 performance benchmark (t_b73c34cc)

Reviewed PR [#14](https://github.com/jwiens-agent/fx-backtester/pull/14) (draft,
`feat/t8-benchmark` → `main`) at developer commit `c768498c36f1fb54bf95d1a6574195feef72817a`.
Round 1 review (no prior `changes_requested` on this card) — artifact-first lens:
read `scripts/benchmark.py`, `tests/perf/test_benchmark.py`, `docs/BENCHMARK.md` and
`docs/PLAN.md` §8 T8 cold before re-running the handoff's commands.

## Environment

- Docker sandbox, `hostname` = `a886f53128e6`.
- Python 3.13.18, numpy 2.5.5 (from the existing worktree `.venv`; `pip install -e ".[dev]"` run
  to confirm it is current).

## Diff / scope check

`git diff main...feat/t8-benchmark --stat -- src/ tests/conftest.py pyproject.toml .github
README.md docs/PLAN.md` → empty. No frozen file was touched. Only
`scripts/benchmark.py`, `tests/perf/test_benchmark.py`, `docs/BENCHMARK.md` and
`docs/tasks/t_b73c34cc/{TEST_HANDOFF,OWNER_GUIDE}.md` changed, matching the card's file list.

`pyproject.toml` already registers the `perf` marker (`markers = ["perf: ..."]`) and
`.github/workflows/ci.yml` runs the test step as plain `pytest -q` with no `-m` filter, so the
perf test runs in CI automatically. No `pyproject.toml` or CI config change was needed or made —
matches the developer's claim.

## Test cases from TEST_HANDOFF.md

All commands run from the worktree root with `.venv/bin/...`.

| # | Case | Command | Result |
|---|------|---------|--------|
| 1 | Full suite passes | `pytest -q` | **PASS** — 893 passed (before adding tester tests) |
| 2 | Perf test passes, really measures | `pytest -q -m perf -v` | **PASS** — `test_benchmark_budget PASSED`, 7 selected/886 deselected |
| 3 | Budget override — pass | `FXBT_PERF_BUDGET_S=30 pytest -q -m perf` | **PASS** — 7 passed |
| 4 | Budget override — forced failure | `FXBT_PERF_BUDGET_S=0.0000001 pytest -q -m perf` | **PASS** (test correctly fails) — `AssertionError: benchmark total 0.023s exceeded the 0.0s budget` |
| 5 | Invalid budget env var: `not-a-number`, `0`, `-1` | `FXBT_PERF_BUDGET_S=<val> pytest -q -m perf` | **PASS** (test correctly errors) — raises `ValueError: FXBT_PERF_BUDGET_S must be a number, got 'not-a-number'` / `must be > 0, got 0.0` / `must be > 0, got -1.0` |
| 6 | Env var parsing unit test | `pytest -q tests/perf/test_benchmark.py::test_budget_env_var_parsing -v` | **PASS** |
| 7 | `run_benchmark` rejects bad repetitions | `pytest -q tests/perf/test_benchmark.py::test_run_benchmark_rejects_bad_repetitions` | **PASS** |
| 8 | Script runs standalone, valid JSON, no `--record` write | `python scripts/benchmark.py --candles 50000` | **PASS** — exit 0, JSON has all documented keys; `git status --porcelain docs/BENCHMARK.md` empty before/after |
| 9 | `--record` appends a real row | `python scripts/benchmark.py --record --machine "$(hostname)-tester-review"` | **PASS** — new row appended, prior row untouched, `total (s)` = 0.0506 < 5.0, `pass` = `yes`; see updated `docs/BENCHMARK.md` |
| 10 | Lint | `ruff check . && ruff format --check .` | **PASS** — both clean on the developer's diff |

Note on case 5: the handoff text says "1 error"; the actual pytest outcome is reported as
"1 failed" (the `ValueError` is raised from inside the test body, not a fixture/collection
error, so pytest classifies it as a failure, not an error). The underlying behavior — a clear,
non-silent exception with the documented message — is exactly as specified; this is a
documentation wording nit in TEST_HANDOFF.md, not a functional defect.

### Real benchmark recording (required manual step)

Ran the exact command from the handoff on this dev machine (Docker sandbox) and committed the
resulting row:

```
.venv/bin/python scripts/benchmark.py --record --machine "$(hostname)-tester-review"
```

Result: a new row appended to `docs/BENCHMARK.md` (machine `a886f53128e6-tester-review`,
Python 3.13.18, numpy 2.5.5, 1,000,000 candles, `total (s)` = 0.0506, `budget (s)` = 5.0,
`pass` = `yes`). This is a genuine measured run — not fabricated — and the existing
Docker-sandbox row from the developer's run is preserved unchanged above it. The task's dev
machine is this Docker sandbox; no separate physical "Mac" machine was available to this tester
run, consistent with PLAN.md's wording "Docker sandbox and/or Mac".

## Tester-authored tests (new)

Added `tests/perf/test_t8_tester_verification.py` — 11 tests, independent of
`tests/perf/test_benchmark.py`, exercising the production `scripts/benchmark.py` module
directly with controlled inputs instead of re-running the developer's own assertions:

1. `test_run_benchmark_takes_minimum_not_average_or_max` — mocks `time.perf_counter` with a
   known 3-repetition sequence (deltas 5s/1s/9s per stage) and asserts the selected time is the
   true minimum (1s/stage, 3s total). Catches a mutant using mean, max, or "last repetition".
2. `test_synthetic_candles_generated_exactly_once_regardless_of_repetitions` — wraps
   `synthetic_candles` with a call counter; asserts it is called exactly once for
   `repetitions=5`. Catches a mutant that regenerates data inside the timed loop.
3. `test_cli_rejects_non_positive_candles` (`0`, `-5`) — asserts `SystemExit(2)` and the exact
   `--candles must be > 0` message.
4. `test_cli_rejects_non_positive_repetitions` (`0`, `-1`) — asserts `SystemExit(2)` and the
   exact `--repetitions must be >= 1` message.
5. `test_main_return_code_reflects_budget_pass_and_fail` — asserts `main()` returns `1` for an
   impossible budget (`0.0`) and `0` for a generous one, and that the passing run's stdout JSON
   is well-formed.
6. `test_main_without_record_does_not_touch_benchmark_md` — redirects `BENCHMARK_MD` to a temp
   path, asserts `main()` without `--record` leaves it untouched and the stdout JSON has every
   documented key.
7. `test_record_result_appends_without_clobbering_prior_rows` — two sequential `record_result`
   calls against a temp file; asserts the second call's output starts with the first call's
   exact bytes (no header/row rewriting) and both machine names are present.
8. `test_record_result_pass_column_reflects_real_comparison` — records one report with a budget
   it passes and a crafted report with a budget it fails; asserts the `pass` column is literally
   `yes` then `no`, not a hard-coded value.
9. `test_recorded_row_column_count_matches_header_schema` — splits a formatted row by `|` and
   asserts the column count matches `_BENCHMARK_MD_COLUMNS`, catching header/row drift.

All 11 pass:

```
.venv/bin/pytest -q tests/perf/test_t8_tester_verification.py -v
# 11 passed in 0.14s
```

## Full suite (after adding tester tests)

```
.venv/bin/pytest -q
# 904 passed in 12.70s   (893 developer + 11 tester)
```

```
.venv/bin/ruff check . && .venv/bin/ruff format --check .
# All checks passed! / 64 files already formatted
```

(The one new-file lint/format nit ruff found in the tester file — import grouping — was fixed
with `ruff check --fix` / `ruff format` on the test file itself before this report; no
application code was touched.)

## Acceptance criteria (AC8, PLAN.md §8 T8) coverage

| Criterion | Covered by |
|---|---|
| `scripts/benchmark.py` generates 1M synthetic M1 candles, not timed | `test_synthetic_candles_generated_exactly_once_regardless_of_repetitions` (candles generated once, outside timing) + manual read of `run_benchmark` source |
| Times `compute_signals(SmaCross())`, `backtest_signals`, `compute_stats`, best of 3, `time.perf_counter` | developer's `test_benchmark_budget` (stage times > 0, total = sum) + tester's `test_run_benchmark_takes_minimum_not_average_or_max` (proves "best of 3" is a true minimum, not mean/max) |
| Prints JSON with times, candle count, Python/numpy versions, platform | handoff case 8 (manual) + tester's `test_main_without_record_does_not_touch_benchmark_md` (asserts every key present) |
| `--record` appends a row to `docs/BENCHMARK.md` | handoff case 9 (manual, real run) + tester's `test_record_result_appends_without_clobbering_prior_rows` and `test_record_result_pass_column_reflects_real_comparison` |
| `tests/perf/test_benchmark.py` marker `perf`, same measurement, total < 5s | developer's `test_benchmark_budget`; marker confirmed registered in `pyproject.toml` |
| Budget overridable with `FXBT_PERF_BUDGET_S` | developer's `test_budget_env_var_parsing` + handoff cases 3/4/5 (manual re-run) |
| The test passes in CI | pending — see CI section below |
| Tester runs `scripts/benchmark.py --record` on the dev machine; `docs/BENCHMARK.md` shows total < 5s and names the machine | done in this review — new row committed, 0.0506s < 5.0s, machine named |

No acceptance criterion from PLAN.md §8 T8 is uncovered.

## Handoff accuracy

TEST_HANDOFF.md and OWNER_GUIDE.md commands all reproduced exactly as documented, with one
wording nit noted above (case 5: "1 error" in the handoff vs. the actual "1 failed" pytest
classification — not a functional issue). `gh pr view 14` confirms the PR body (OWNER_GUIDE
content), draft state, and `feat/t8-benchmark` → `main` base, matching the handoff.

## CI

See the completion/handoff action for the CI check names and results on the exact head pushed
by this review (tester-added test file + the real recorded benchmark row).
