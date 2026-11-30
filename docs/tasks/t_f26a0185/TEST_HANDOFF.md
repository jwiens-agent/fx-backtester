# Test handoff: T15 correction round 1 (card t_f26a0185)

Branch: `feat/t15-batch-run`. Builds on top of the reviewed/architect-assessed
head `573da58` (PR #17). This round's commit implements R1–R7 from the
architect decision comment
(https://github.com/jwiens-agent/fx-backtester/pull/17#issuecomment-7290059543)
plus the cheap non-blocking items (m3, m4, m5, m6, m7, m8, and the two
test-hardening items). m1, m2, m9 are explicitly out of scope for this round
(follow-ups).

## Setup (exact commands)

```bash
cd fx-backtester   # repo root — NOT a worktree path
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` and `ruff format --check` both report no issues.
`pytest -q` reports **1182 passed**. `pytest -q -m "not perf"` reports
**1175 passed, 7 deselected**.

New/changed test files, with counts at this head:

- `tests/e2e/test_run_batch.py` — 16 tests (was 15; added R1(a)/R1(b),
  the spread-non-zero assertion on the existing AC5 test, and the
  capfd canary fix — net +1 new test function, 2 assertions strengthened
  in place)
- `tests/cli/test_run_cli.py` — 29 tests (was 16; +13: R2 positional
  CONFIG (3), m7 `--name`+config (1), m3 `--workers` < 1 (1), R4
  `sys.exit` in a run (parametrized ×2) and in a constructor (1), R6
  token-never-in-worker (1), R7 AC5-via-CLI (1), m4 import-error-surfaced
  (1), plus 2 pre-existing tests updated in place for the new `--out`
  semantics without changing their count)
- `tests/report/test_summary.py` — 4 tests (new file: R5's `∞`/`n/a`
  cases, one through the real `write_batch_files` HTML, plus the m5
  shared-key-tuple assertion)
- `tests/test_plan.py` — unchanged test count (1 existing test's
  assertion updated for m4's new message; 1 new test added so the old
  "unknown algorithm" wording is still covered when no file matches)

Run just the new/changed suites in isolation:

```bash
.venv/bin/pytest -q tests/e2e/test_run_batch.py tests/cli/test_run_cli.py \
  tests/report/test_summary.py tests/test_plan.py
```

Expected: **all pass** — 84 tests collected across these four files
(16 + 29 + 4 + 35; confirm with pytest's own "N tests collected"/
"N passed" lines rather than trusting this number blindly).

## Mutants to try (name the mutant, expected failing test)

Each of these was actually applied and reverted during development
(not just reasoned about) — pick 2–3, don't need to try all of them:

1. **R1 — Mutant: `run_seed = base_seed` (drop the crc32 mix) in
   `_load_run_candles`** →
   `test_r1a_different_instruments_give_different_equity_curves_and_non_proportional_closes`
   and `test_r1b_one_runs_candles_equal_synthetic_candles_with_the_crc32_mixed_seed`
   (tests/e2e/test_run_batch.py) both fail.
2. **R4 — Mutant: `except Exception` instead of
   `except (Exception, SystemExit)` in `_execute_run`** →
   `test_a_run_whose_algorithm_calls_sys_exit_is_status_error_not_a_raw_exit[1]`
   and `[2]` (tests/cli/test_run_cli.py) both fail: the batch call now
   raises a raw `SystemExit: 3` out of `run_cmd.main` instead of
   returning exit code 1 with an error row.
3. **R6 — Mutant: drop `initializer=_worker_initializer` from the
   `ProcessPoolExecutor(...)` call in `_run_all`** →
   `test_worker_pool_never_sees_the_oanda_token` (tests/cli) fails:
   the probe algorithm reports `token=True` instead of `token=False`.
4. **R3 — Mutant: `if False and overwrite:` (skip
   `_clean_existing_run_files`) in `run_batch`** →
   `test_overwrite_removes_stale_error_txt_for_a_run_that_now_succeeds`
   (tests/cli) fails: the stale `error.txt` is still there after the
   run succeeds.
5. **R5 — Mutant: `wins = 0` (always "n/a") in `_summary_display`'s
   `profit_factor` branch, in `fxbt/report/summary.py`** →
   `test_profit_factor_display_is_infinite_when_null_with_wins` and
   `test_summary_html_shows_infinite_for_an_all_wins_run_and_n_a_for_a_zero_trade_run`
   (tests/report/test_summary.py) both fail.
6. **R2 — Mutant: `_resolve_config_path` returns `args.config` only
   (ignores `args.config_positional`)** →
   `test_positional_config_works` and
   `test_positional_config_and_flag_config_together_is_a_usage_error`
   (tests/cli) both fail.
7. **R3 — Mutant: `_resolve_batch_dir` appends a subdirectory to
   `args.out` instead of using it as-is** →
   `test_synthetic_run_succeeds_and_writes_batch_dir`,
   `test_existing_nonempty_out_without_overwrite_exits_2` and
   `test_out_dir_is_the_batch_dir_itself_no_timestamp_subdir`
   (tests/cli) all fail.
8. **m4 — Mutant: remove the `registry.errors` lookup in
   `_check_algorithm`, falling back to the bare "unknown algorithm"
   message** → `test_requested_algorithm_that_fails_to_import_shows_the_import_error`
   (tests/cli) and `test_requesting_the_broken_algorithm_itself_is_a_config_error`
   (tests/test_plan.py) both fail (the import-error text is gone).
9. **Carried over from round 0 (still covered): drop the `except
   Exception`/`except (Exception, SystemExit)` entirely** →
   `test_a_run_that_raises_at_runtime_is_status_error_others_complete`
   (tests/e2e) and `test_a_run_whose_algorithm_raises_exits_1`
   (tests/cli) both fail.

## Test cases added/changed this round (what / input / exact expected
result / requirement covered)

| # | What | Input | Expected | Requirement |
|---|---|---|---|---|
| R1a | Different instruments, same granularity/range, synthetic | EUR_USD + GBP_USD, same H1/range, seed=0 | `equity.csv` files differ; close series are not a constant-ratio scaling of each other | R1 |
| R1b | Exact per-run seed formula | one spec, `zlib.crc32` computed independently in the test | `_load_run_candles(spec).close`/`.time` equal `synthetic_candles(..., seed=spec.seed + crc32(...))` exactly | R1 |
| R1c | `--workers 1` vs `--workers 2` still identical | existing `test_workers_1_and_workers_2_give_identical_summary_json` | unchanged (crc32 is deterministic, so this still holds) | R1 |
| R2a | Positional CONFIG | `fxbt run cfg.yaml --out ... --workers 1` | exit 0, `summary.json` written | R2 |
| R2b | Positional + `--config` together | `fxbt run cfg.yaml --config cfg.yaml` | exit 2, stderr mentions `CONFIG` | R2 |
| R2c | Positional + a flag | `fxbt run cfg.yaml --algo sma_cross` | exit 2, stderr mentions `CONFIG` | R2 |
| m7 | `--name` with a config file | `fxbt run cfg.yaml --name my-batch` | exit 2, stderr mentions `--name` | m7 |
| m3 | `--workers 0` via flags | flags-form run with `--workers 0` | exit 2, stderr mentions `workers`, no `--out` dir created | m3 |
| R3a | Same literal `--out` run twice, no `--overwrite` | run once (ok), run again with the exact same args | 2nd call exits 2; `summary.json` and every `runs/*/run.json` byte-identical to before the 2nd call | R3 |
| R3b | Same literal `--out`, with `--overwrite` | 2nd call adds `--overwrite` | exit 0, no monkeypatching or timing games needed | R3 |
| R3c | `--overwrite` clears a stale `error.txt` | pre-seed `runs/<run_id>/error.txt`, run with `--overwrite` | run succeeds; `error.txt` gone; `run.json` present | R3 |
| R3d | `--out` is literal, no timestamp subdir | any synthetic run with `--out DIR` | `DIR/summary.json` exists directly; no extra directory level besides `DIR/runs/` | R3 |
| R4a | `sys.exit(3)` inside `signals()`, workers=1 and 2 | custom algo | exit 1 (not 3); `summary.json`'s row has `status="error"` | R4 |
| R4b | `sys.exit(3)` inside `__init__` | custom algo | exit 2; stderr has `algorithms[0].params`; `--out` dir never created | R4 |
| R5a | `profit_factor` display, wins present | `avg_win` not None, `profit_factor` None | `_summary_display` returns `"∞"` | R5 |
| R5b | `profit_factor` display, no wins | `avg_win` None, `profit_factor` None | `_summary_display` returns `"n/a"` | R5 |
| R5c | Same, through `write_batch_files` → `summary.html` | all-wins row + zero-trade row | rendered HTML contains both rows with the correct symbol each | R5 |
| R6 | Token never visible in a worker | `--workers 2`, a user algo that reports `pid`/token-presence, canary token in env | error row shows `token=False` and a `pid` different from the test process's own `os.getpid()` | R6 |
| R7 | AC5 through the real CLI | oanda source, mocked transport, 2 instruments × 2 granularities, `--workers 2`, via `run_cmd.main([...], transport=...)` | exit 0; `summary.json` has 4 rows, all `status="ok"` | R7 |
| m4 | Requested algorithm's own file fails to import | `--algo broken_algo`, `algos/broken_algo.py` raises `ValueError` at import | exit 2; stderr has the import error text and the file name, not just "unknown algorithm" | m4 |
| m5 | Shared round6 key tuple | n/a | `fxbt.report.summary._STATS_ROUND6_KEYS is fxbt.report.run_report._STATS_ROUND6_KEYS` (same object) | m5 |
| test-hardening | Non-zero spread in a summary row | AC5 oanda test, `spread_pips=1.5` | every row's `spread_pips == 1.5` | test-hardening |
| test-hardening | Canary scan at the fd level | existing `workers=2` canary test, switched from `capsys` to `capfd` | token absent from fd-level stdout/stderr (catches output a spawn worker itself writes) | test-hardening |

## Edge cases and failure paths already covered

- `--out` refusal is checked **before** `run_batch` is even called (in
  `commands/run.py::main`, before discovery/fetch/write), confirmed by
  the R3a test asserting the first run's on-disk files are untouched
  after the refused second call.
- `--overwrite`'s cleanup is scoped to exactly the five known per-run
  filenames (`run.json`, `trades.csv`, `equity.csv`, `report.html`,
  `error.txt`) inside `runs/<run_id>/` for runs in *this* plan — it
  never walks `runs/` recursively and never touches a run directory
  outside the current plan (see `_clean_existing_run_files`'s
  docstring in `batch.py`).
- `SystemExit` from user code is caught in two different places with
  two different outcomes by design: inside a *run* (`_execute_run`) it
  is a per-run `status="error"`; inside the parent-side pre-check
  (`_check_algorithms_instantiate`) it is a `ConfigError` (exit 2),
  because that check runs before any run directory exists.
- m4's import-error surfacing only fires when the *requested* name's
  stem matches a broken file; an unrelated unknown name with a broken
  file present still gets the plain "unknown algorithm" message (see
  `tests/test_plan.py::test_requesting_an_unknown_algorithm_with_no_matching_broken_file_says_unknown`).

## Known gaps / suggestions for the reviewer

- m1 (`BrokenProcessPool` / a hard worker crash) and m2 (a non-TypeError/
  ValueError/SystemExit constructor exception) are explicitly deferred
  follow-ups per the architect's decision — not addressed, not tested,
  this round.
- m9 (README's stale "not implemented yet" line) is explicitly owned by
  T20/T18 per the architect's decision — README.md is unchanged (and is
  one of this round's frozen files besides).
- The R7 AC5-via-CLI test sets `OANDA_API_TOKEN` to a canary value via
  `monkeypatch.setenv` so the parent-side fetch can authenticate against
  the mocked transport; it does not additionally assert the token is
  absent from worker output (that's R6's own dedicated test).
