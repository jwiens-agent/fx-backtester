# Owner guide: T15 — batch runner, `fxbt run`, batch summary

## What changed and why

Before this change, `fxbt run` printed "not implemented yet" and exited 2.
T14 had already built the pieces for *planning* a batch (`fxbt.batch.plan`,
`fxbt.config`), and T9/T12/T13 had built per-run reports, OANDA fetching and
algorithm discovery — but nothing actually *ran* a batch end to end.

T15 wires all of that together:

- **`fxbt.batch.run_batch`** is the new orchestrator: it discovers
  algorithms, expands the config into runs, sanity-checks every configured
  algorithm's parameters *before* anything runs, fetches any missing OANDA
  data in the parent process, and then runs every backtest either in-process
  (`--workers 1`) or in a pool of worker processes (`--workers N`).
- **`fxbt.report.summary`** writes the four files that sit at the top of a
  batch directory: `summary.csv`, `summary.json`, a self-contained
  `summary.html` (sortable by clicking a column header), and `batch.json`.
- **`fxbt run`** (`fxbt.commands.run`) is the actual CLI: it accepts either
  a `--config FILE` or the `--algo`/`-i`/`-g`/`--from`/`--to`/... flag form,
  resolves the output directory, and turns whatever happens into one of the
  three documented exit codes (0 success, 1 a run failed, 2 a usage/config
  problem).
- Two small, unrelated fixes to `fxbt.config` left over from T14's review
  (a missing `except Exception` around two PyYAML calls, and a stale
  docstring) are included — see "Files worth reading" below.

**Safety property worth knowing about:** the OANDA token is loaded once, in
the parent process, only when there is missing data to fetch. A worker
process (used when `--workers N` > 1) never receives the token, the account
id, or any OANDA client — it only gets a plain, picklable `RunSpec` (run id,
algorithm name/source, parameters, instrument, dates...) and a directory
path. There's a dedicated test (`test_run_spec_has_no_token_or_secret_shaped_field`)
and a canary-token file/stdout/stderr scan (`test_canary_token_never_appears_in_any_batch_file_workers_2`)
that both guard this.

## How to run it on the Mac

```bash
cd fx-backtester   # the repo root, not the worktree
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expect **1160 passed** (there is no `perf`-marked test to deselect here;
`-m "not perf"` gives 1153, the same minus the one benchmark test from T8).

### Try it yourself (no OANDA token needed — synthetic data)

```bash
.venv/bin/fxbt run \
  --algo sma_cross --param fast=10 --param slow=30 \
  -i EUR_USD -i USD_JPY -g H1 -g M15 \
  --from 2024-01-01 --to 2024-03-01 \
  --synthetic --out /tmp/fxbt-demo --workers 2
```

This prints the batch directory path and a short table, then exits 0. Open
`/tmp/fxbt-demo/<timestamp>/summary.html` in a browser (no server needed —
it's a plain file) and click a column header to sort. Click a run id to open
its own `report.html` (stats table + inline equity-curve SVG chart).

### Manual checks, with expected results

1. **Basic batch (above).** Expect: the command prints a path like
   `/tmp/fxbt-demo/20250101T000000Z` then a small table with 4 rows (2
   instruments × 2 granularities), all `status ok`, each with a nonzero
   trade count. Exit code 0 (`echo $?`).
2. **Re-run the exact same command a second time without `--out`
   changing.** It will pick a new timestamped directory automatically (no
   collision), so no `--overwrite` is needed for this check. Compare
   `summary.json` between the two runs (diff them) — they should be
   byte-identical (synthetic data is fully deterministic; there are no
   timestamps inside `summary.json` itself, only in `batch.json`).
3. **`--workers 1` vs `--workers 2`.** Run the same command once with
   `--workers 1` and once with `--workers 2` into two different `--out`
   directories, then `diff` their `summary.json` files — expect **no
   difference** at all.
4. **A bad parameter is a clean error, not a crash.** Run with
   `--param fast=999` (fast must be `< slow`): expect exit code 2, a one-line
   message on stderr starting with `fxbt run: algorithms[0].params:`, and
   **no output directory created at all**.
5. **`--offline` with no cached OANDA data.** Run without `--synthetic` and
   without `--cache-dir` pointed at pre-filled data: expect exit code 2 and
   a stderr message listing the missing instrument/granularity/date range.
6. **A broken *unused* algorithm file is just a warning.** Put a file with a
   Python syntax error in a folder, pass `--algos-dir` pointing at it, but
   use `--algo sma_cross` (not the broken file). Expect exit code 0, and a
   `fxbt run: <path>: ...` line on stderr — the run still succeeds.
7. **Report contents.** Open any `runs/<run_id>/report.html` file: it has a
   stats table, an inline SVG equity curve, and a trade table. Open
   `trades.csv` for the same run in a spreadsheet — the numbers should match
   the HTML table.

## Files worth reading, in order

1. `docs/PLAN.md` §3.11–§3.13, §3.6 (if you want the contract first) —
   unchanged, just the spec this PR implements.
2. `src/fxbt/batch.py` — the new `run_batch` and its helpers
   (`_check_algorithms_instantiate`, `_ensure_oanda_coverage`,
   `_execute_run`, `_run_all`), appended after the existing T14
   `RunSpec`/`plan()` code (which is untouched except a docstring update).
3. `src/fxbt/report/summary.py` — new file: `round_stats` (the "same
   rounding as run.json" helper) and `write_batch_files` (summary CSV/
   JSON/HTML + batch.json).
4. `src/fxbt/commands/run.py` — replaces the T1 stub: argument parsing,
   output-directory resolution, and exception-to-exit-code mapping.
5. `src/fxbt/config.py` — two small, unrelated fixes: an `except Exception`
   safety net around two PyYAML calls (so a tag like `!!bool foo` becomes a
   clean config error instead of an uncaught `KeyError`), and a docstring
   correction.
6. `tests/e2e/test_run_batch.py` and `tests/cli/test_run_cli.py` — the new
   test suites (see the tester handoff for the full list).
7. `tests/test_smoke.py`, `tests/test_t1_tester_handoff.py` — two tiny
   updates: these files used to assert that `fxbt run` prints "not
   implemented yet"; they now assert the opposite (same pattern already
   used when T12/T13 implemented `fetch`/`list-algos`).

## Known limits / not tested

- **README.md was intentionally left unchanged.** It still says all three
  commands print "not implemented yet" (that line has been stale since T12
  implemented `fetch`). This repo's own precedent (T12, T13) never updated
  README when implementing a command — the README explicitly defers its
  full rewrite to T20 ("Coming in T20, once fetch, run and the example
  algorithms exist"). I followed that precedent rather than doing a
  surprise rewrite here.
- **`run_batch`'s `--workers N > 1` path uses a real `ProcessPoolExecutor`**,
  so the e2e tests that exercise it take slightly longer than a typical unit
  test (still well under a second each). There's no test that forces an
  actual OS-level process crash (e.g. a segfault) mid-run — only a normal
  Python exception raised inside the worker, which is the realistic failure
  mode `_execute_run`'s own `except Exception` is built to catch.
- **The synthetic seed note:** every run in a synthetic batch uses the same
  `RunSpec.seed` (default 0) directly — there's no extra per-run mixing
  (e.g. hashing the run id into the seed). This is what the architect's
  carry-over note asked for and is what makes `--workers 1`/`--workers 2`
  trivially identical, but it does mean two *different instruments* at the
  *same* granularity/range get the same relative price path (scaled by a
  different start price). This doesn't affect any acceptance criterion
  (each run still gets its own trades), but it's worth knowing if a report
  looks suspiciously similar across instruments.
- **`profit_factor`'s "∞" vs "n/a" distinction** (used in the per-run
  `report.html`, from T9) is simplified to a plain "n/a" in `summary.html`'s
  display column, because the summary row doesn't carry a separate `wins`
  count. The underlying `summary.csv`/`summary.json` numeric value is
  unaffected — this is purely a `summary.html` display simplification.
