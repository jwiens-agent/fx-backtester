# Test handoff: T15 — batch runner, `fxbt run`, batch summary

Branch: `feat/t15-batch-run`. Commits: `53d3f96` (config.py F1/F2),
`859f939` (implementation), `3369311` (tests).

## Setup (exact commands)

```bash
cd fx-backtester   # repo root — NOT the worktree path
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check`/`ruff format --check` both report no issues;
`pytest -q` reports **1160 passed** (no `perf` tests were deselected
automatically here because none of the new tests carry that marker; running
`.venv/bin/pytest -q -m "not perf"` gives **1153 passed**, i.e. 1160 minus
the one T8 benchmark test).

New/changed test files, with counts at this head:

- `tests/e2e/test_run_batch.py` — 15 tests (new)
- `tests/cli/test_run_cli.py` — 16 tests (new)
- `tests/test_config.py` — +2 tests (F1 follow-up)
- `tests/test_smoke.py`, `tests/test_t1_tester_handoff.py` — 1 test each
  renamed/rewritten (no net count change) to match `run` no longer being
  stubbed — same pattern already used when T12/T13 implemented
  `fetch`/`list-algos`.

Run just the new/changed suites in isolation:

```bash
.venv/bin/pytest -q tests/e2e/test_run_batch.py tests/cli/test_run_cli.py \
  tests/test_config.py tests/test_smoke.py tests/test_t1_tester_handoff.py
```

Expected: **all pass** (`29 passed` for the two new files alone, plus the
existing counts for the other three — do not hardcode a total here; confirm
by reading pytest's own summary line).

## Mutants to try (name the mutant, expected failing test)

These are quick ways to sanity-check the suite actually exercises the
logic, not just the happy path — pick 2–3, don't need to try all of them:

1. **Mutant: drop the `except Exception` in `_execute_run`** (let a run's
   exception propagate instead of being caught) →
   `test_a_run_that_raises_at_runtime_is_status_error_others_complete`
   (tests/e2e) and `test_a_run_whose_algorithm_raises_exits_1` (tests/cli)
   both fail (the whole `run_batch` call now raises instead of returning a
   `BatchResult` with one error row).
2. **Mutant: remove `_check_algorithms_instantiate`'s call in `run_batch`**
   (skip the parent-side `cls(**params)` sanity check) →
   `test_bad_algorithm_params_raise_config_error_naming_the_index`
   (tests/e2e) fails: instead of a `ConfigError` before any run starts, the
   bad params would surface later as a per-run `status="error"` (or,
   depending on the algorithm, succeed with wrong behavior). Also
   `test_bad_algorithm_params_exit_2_not_1` (tests/cli) fails (wrong exit
   code).
3. **Mutant: use `stats` instead of `round_stats(stats)` for the summary
   row in `_execute_run`** (skip the round6 rounding) →
   `test_oanda_batch_writes_4_run_dirs_and_summary_files_csv_equals_json`
   now directly compares each summary row's pip-valued keys and
   `win_rate`/`profit_factor` against the matching `run.json`'s `stats`
   dict (bit-for-bit, not just "looks right"), so this mutant fails there.
4. **Mutant: swap `missing.setdefault(...)` check in `_ensure_oanda_coverage`
   so `offline=True` always raises `CoverageError`, even with full
   coverage** →
   `test_offline_true_with_full_coverage_already_cached_succeeds_with_no_requests`
   fails directly (it pre-fills the cache, then calls `run_batch(...,
   offline=True, transport=_FailingTransport())` and expects success).
5. **Mutant: have `RunSpec` carry the token** (e.g. add a `token: str`
   field) → `test_run_spec_has_no_token_or_secret_shaped_field` fails
   immediately (structural check on `dataclasses.fields`).
6. **Mutant: print the token somewhere in `run_batch` or `_execute_run`**
   (e.g. a stray debug `print(token.reveal())`) →
   `test_canary_token_never_appears_in_any_batch_file_workers_2` fails (it
   captures stdout/stderr via `capsys` and scans every file under the
   batch and cache directories).
7. **Mutant: drop the `--out` existing-non-empty-directory refusal in
   `commands/run.py`** → `test_existing_nonempty_out_without_overwrite_exits_2`
   fails (it runs the exact same args twice and expects the second call to
   exit 2).

## Test cases (what / input / exact expected result / AC covered)

| # | What | Input | Expected | AC |
|---|---|---|---|---|
| 1 | 2×2×1 oanda batch | sma_cross × {EUR_USD,USD_JPY} × {H1,M15} × 1 range, `--workers 2`, mocked fetch | 4 `runs/<id>/` dirs each with `run.json`/`trades.csv`/`equity.csv`/`report.html`; `summary.csv`/`summary.json`/`summary.html`/`batch.json` all exist; CSV and JSON agree field-by-field; every summary row's pip stats and win_rate/profit_factor equal the matching run.json's stats bit-for-bit | AC5, AC7 |
| 2 | USD_JPY pip size | same config, synthetic | `run.json["meta"]["pip_size"] == 0.01` | AC5 |
| 3 | Cache reuse | run the same oanda config a 2nd time with a transport that raises on any call | succeeds, 0 requests | AC5/AC2 family |
| 4 | Partial fetch | fresh cache, oanda config, counting transport | `request_count > 0` on first call; 2nd call with a failing transport still succeeds | AC5 |
| 5 | Offline refusal | `offline=True`, empty cache, oanda source | raises `CoverageError`; message contains `EUR_USD`, `H1`, `2024-01-01`, `2024-01-08` | AC5 |
| 5b | Offline, already cached | `offline=True`, cache pre-filled | succeeds, 0 requests, `status="ok"` | §8 T15 acceptance |
| 6 | Synthetic non-empty | 2 instruments, 1 granularity, synthetic | every row `status="ok"` and `trades >= 1` | AC9/AC5 |
| 7 | Worker-count determinism | same config, `workers=1` vs `workers=2` | `summary.json` and `summary.csv` text byte-identical | AC5 |
| 8 | Bad params | `sma_cross(fast=50, slow=10)` (fast must be < slow) | `run_batch` raises `ConfigError` matching `algorithms\[0\]\.params`; `batch_dir` never created | carry-over (1) |
| 9 | Unknown algorithm | `no_such_algo` | `ConfigError` matching `"unknown algorithm"` | carry-over (1) |
| 10 | Runtime-raising algorithm | one good + one algorithm whose `signals()` raises `RuntimeError` | `had_error=True`; good row `status="ok"` with `run.json`; bad row `status="error"`, `error.txt` exists and contains `RuntimeError`, no `run.json` for that run | AC5 |
| 11 | summary.html self-contained | any batch | no `http://`/`https://`/`<link`; has `<script>` and `id="summary-table"`; every row's `report` path has a matching `href=` and the file exists | AC7 |
| 12 | RunSpec has no secret field | n/a | `dataclasses.fields(RunSpec)` names exclude `token`/`secret`/`account_id`/`api_key`/`password` | carry-over (4) |
| 13 | Canary scan | `workers=2`, oanda, canary token in env | token absent from captured stdout/stderr and every file under the batch dir and cache dir | AC3, carry-over (4) |
| 14 (CLI) | Bare `fxbt run` | no args | exit 2, empty stdout, no "not implemented" | §3.11 |
| 15 (CLI) | Synthetic run via CLI | full flag set, `--synthetic` | exit 0; prints the batch dir path; `summary.json` exists | §3.11, AC5 |
| 16 (CLI) | `--help` | `--help` | exit 0; mentions `--offline` and `--overwrite` | §3.11 |
| 17 (CLI) | `--config` + flags | `--config x.yaml --algo sma_cross` | exit 2; stderr mentions `--config` | §3.11 |
| 18 (CLI) | Missing required flags | `--algo sma_cross` only | exit 2; stderr mentions "required" | §3.11 |
| 19 (CLI) | Bad params via CLI | `fast=50 slow=10` | exit 2 (not 1); stderr has `algorithms[0].params`; `--out` dir not created | carry-over (1) |
| 20 (CLI) | Unknown algorithm via CLI | `--algo no_such_algo` | exit 2; "unknown algorithm" on stderr | carry-over (1) |
| 21 (CLI) | Runtime-raising algorithm via CLI | custom `boom_algo` | exit 1; `summary.json`'s one row has `status="error"` | §3.11 |
| 22 (CLI) | `--out` exists, non-empty, no `--overwrite` | run once, then run the identical args again | 2nd call exits 2; stderr has "already exists" and "--overwrite" | §8 T15 acceptance |
| 23 (CLI) | `--out` exists, non-empty, with `--overwrite` | same, with `--overwrite` on the 2nd call (monkeypatched to the same timestamped dir) | exit 0 | §8 T15 acceptance |
| 24 (CLI) | `--offline` missing coverage | no `--synthetic`, no pre-filled cache, `--offline` | exit 2; stderr has `EUR_USD`, `H1`, `2024-01-01` | §8 T15 acceptance |
| 25 (CLI) | Missing token | oanda source, no `OANDA_API_TOKEN` | exit 2; stderr has `OANDA_API_TOKEN` | §3.11 |
| 26 (CLI) | Broken unused algo file | a syntax-broken file in `--algos-dir`, but `--algo sma_cross` is used | exit 0; stderr has the broken file's path (a warning, not an error) | §3.11 discovery rules |
| 27 (CLI) | Real entry point | `python -m fxbt run ...` (subprocess) | exit 0; stdout has the batch dir path | §3.11 |
| 28 (CLI) | Real entry point `--help` | `python -m fxbt run --help` (subprocess) | exit 0; stdout has `--offline` | §3.11 (cli.py `add_help=False` routing) |
| 29 (CLI) | Canary via live-host refusal | `OANDA_API_URL=https://api-fxtrade.oanda.com`, canary token, subprocess | exit 2; canary absent from stdout/stderr; `--out` dir never created | AC3 |
| 30 | config.py F1 (file) | `name: !!bool foo` in a YAML config file | `ConfigError` naming the file path (was an uncaught `KeyError` before the fix) | T15 carry-over F1 |
| 31 | config.py F1 (`--param`) | `--param "fast=!!int ''"` | `ConfigError` naming the flag (was an uncaught `IndexError` before the fix) | T15 carry-over F1 |

## Edge cases and failure paths already covered

- Empty summary (0 rows) — not directly tested, but `_render_summary_table`
  has an explicit `"(no runs)"` branch; if you want to add a test, an empty
  `algorithms`/`instruments`/`granularities` list is rejected earlier by
  `fxbt.config`'s own validation, so this path is effectively unreachable
  through the public API today — worth a note if you want the architect to
  confirm that's intentional.
- NaN/Infinity: not specifically re-tested for the summary path (the
  existing `fxbt.report.fmt.require_finite`/`round6` machinery, reused via
  `round_stats`, already guards this at the `run_report`/`fmt` layer and is
  covered by T9's own tests); `write_batch_files` additionally calls
  `_check_row_json_safe` on every row before writing anything.
- Path safety: run directories are always `<out_dir>/runs/<run_id>/`, where
  `run_id` is built entirely from already-validated components (see
  `batch.py`'s `_run_id` docstring, unchanged from T14); no new path
  construction was introduced in T15 that takes a less-trusted input.

## Known gaps / suggestions for the reviewer

- Empty-batch (0 configured runs) is not directly tested, and is probably
  unreachable through the public API anyway (`fxbt.config` rejects an empty
  `algorithms`/`instruments`/`granularities` list before `run_batch` ever
  sees it) — worth a note if you want the architect to confirm that's
  intentional, but not a gap in this PR's own coverage.
