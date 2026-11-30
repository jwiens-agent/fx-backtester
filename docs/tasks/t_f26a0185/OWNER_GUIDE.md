# Owner guide: T15 correction round 1 (card t_f26a0185)

## What changed and why

PR #17 (T15: batch runner and `fxbt run`) came back from review with 5
blocking defects and a handful of cheap follow-ups. This round fixes all 5
blockers (R1–R5, below) plus two more architect carry-overs (R6, R7) and
the cheap non-blocking items (m3, m4, m5, m6, m7, m8, two test-hardening
items). Two items (m1, m2) and the README's stale "not implemented" line
(m9) are explicitly deferred to later rounds/tasks per the architect's
decision and are **not** addressed here.

- **R1 — synthetic seed mixing.** Before this round, every synthetic run in
  a batch used the exact same seed, so e.g. EUR_USD and GBP_USD at the same
  granularity/range produced the *same relative price path* (just scaled).
  Now each run's actual seed is `base_seed + crc32(instrument|granularity|
  from)` (the spec's §3.10 formula), computed in `_load_run_candles`. The
  base seed (`RunSpec.seed`) is unchanged by this — it's still one fixed
  value (0 by default) shared by every run in the batch; only the *final*
  per-run seed differs. Because crc32 is a pure function of those three
  strings, `--workers 1` and `--workers 2` still produce identical results.
- **R2 — positional `CONFIG`.** `fxbt run cfg.yaml` now works (the spec's
  synopsis), in addition to the existing `--config cfg.yaml`. Giving both,
  or giving either one together with any flags-form option (`--algo`,
  `-i`, etc.) or `--name`, is a usage error (exit 2).
- **R3 — `--out` semantics fixed.** `--out DIR` is now the batch directory
  itself, used exactly as given — no timestamp subdirectory is appended
  underneath it, and it is no longer routed into `config.out_dir`. Without
  `--out`, the old `<config.out_dir>/<timestamp>-<name>` default still
  applies. The "existing non-empty directory refused unless `--overwrite`"
  check now runs against the real, literal directory, so it is no longer
  timing-dependent. With `--overwrite`, only the five known per-run files
  (`run.json`, `trades.csv`, `equity.csv`, `report.html`, `error.txt`)
  inside `runs/<run_id>/` are deleted before a run (re)writes them — never
  recursively, never touching anything else.
- **R4 — a user algorithm's `sys.exit(n)` no longer crashes the batch.**
  Before, `sys.exit(3)` inside an algorithm's `signals()` made the whole
  `fxbt run` process exit with code 3 (breaking the "only 0/1/2" contract).
  Now it is caught in `_execute_run` exactly like any other exception: the
  run gets `status="error"` with an `error.txt`, and the batch exits 1. A
  constructor that calls `sys.exit(n)` during the parent-side pre-check is
  instead a config error (exit 2), consistent with any other bad
  constructor argument.
- **R5 — `summary.html`'s `profit_factor` shows "∞" for an all-wins run.**
  Before, a null `profit_factor` always displayed "n/a", even for a run
  that only had winning trades (where "∞" is the correct reading, matching
  the per-run `report.html`). It now reuses the same `fmt.fmt_profit_factor`
  helper, deriving "has wins" from `avg_win is not None`.
- **R6 — a spawn worker process can no longer see the OANDA token.** The
  worker pool now runs an `initializer` that pops `OANDA_API_TOKEN` out of
  the worker's own environment before any run code imports — closing a gap
  where spawn workers inherited the parent's full environment by default.
- **R7 — one AC5 end-to-end test now goes through the real CLI.** A new
  test drives `fxbt.commands.run.main([...], transport=...)` directly
  (OANDA source, pre-filled-via-mock cache, 2 instruments × 2 granularities,
  `--workers 2`), not just `run_batch` directly.
- **m3–m8:** `--workers 0`/negative is now a usage error from the CLI too
  (matching the config-file form); `--name` with a config file is a usage
  error; a requested algorithm whose own file failed to import now shows
  the real import error instead of a bare "unknown algorithm"; a stale
  comment about which stats dict feeds `write_run_report` is fixed and the
  two modules' round6 key tuples are now literally the same object instead
  of two hand-maintained copies; the `CoverageError` message no longer
  shows a doubled `"fxbt run: run_batch: "` prefix; a non-zero spread is
  now asserted in a summary row test; the canary-token scan now uses
  `capfd` (OS-level) instead of `capsys`, so it would actually catch
  output written by a spawned worker process.

## How to run it on the Mac

```bash
cd fx-backtester   # repo root, not a worktree path
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expect **1182 passed** (`pytest -q -m "not perf"` gives **1175 passed,
7 deselected**).

### Try it yourself (no OANDA token needed — synthetic data)

```bash
# R2: positional config now works
.venv/bin/fxbt run cfg.yaml --out /tmp/fxbt-demo --workers 2
```

or, with a YAML file `cfg.yaml`:

```yaml
data: {source: synthetic}
algorithms:
  - {name: sma_cross, params: {fast: 10, slow: 30}}
instruments: [EUR_USD, USD_JPY]
granularities: [H1, M15]
ranges: [{from: "2024-01-01", to: "2024-03-01"}]
```

or the old flags form, unchanged:

```bash
.venv/bin/fxbt run \
  --algo sma_cross --param fast=10 --param slow=30 \
  -i EUR_USD -i USD_JPY -g H1 -g M15 \
  --from 2024-01-01 --to 2024-03-01 \
  --synthetic --out /tmp/fxbt-demo2 --workers 2
```

### Manual checks, with expected results

1. **`--out` is literal now (R3).** Run the flags-form command above with
   `--out /tmp/fxbt-demo2`. Expect: `/tmp/fxbt-demo2/summary.json` exists
   directly — **no** timestamped subdirectory in between.
2. **Re-run the exact same command with the same `--out`.** Expect: exit
   code 2, stderr mentions "already exists" and `--overwrite`, and
   `/tmp/fxbt-demo2/summary.json` is byte-for-byte unchanged from step 1
   (`diff` it against a saved copy, or just re-open it — the trade counts
   should be identical).
3. **Re-run again with `--overwrite` appended.** Expect: exit 0.
4. **Positional CONFIG (R2).** `fxbt run cfg.yaml` (no `--config`) should
   behave identically to `fxbt run --config cfg.yaml`. `fxbt run cfg.yaml
   --config cfg.yaml` (both forms at once) should exit 2.
5. **`sys.exit` inside an algorithm (R4).** Write a tiny algorithm file
   whose `signals()` calls `sys.exit(3)`, point `--algos-dir` at it, and
   run with `--workers 1` then `--workers 2`. Expect: exit code **1** (not
   3) both times, and the run's row in `summary.json` has
   `"status": "error"`.
6. **`profit_factor` "∞" (R5).** Run an algorithm/instrument combination
   that produces only winning trades (or inspect an existing all-wins run)
   and open `summary.html` — the `profit_factor` column should show "∞"
   for that row, not "n/a". A zero-trade run (if you have one) should
   still show "n/a".
7. **Token never in a worker (R6).** This one is easiest to trust via the
   test (`test_worker_pool_never_sees_the_oanda_token`) rather than by
   hand — it's not something you can observe without instrumented code.

## Files worth reading, in order

1. `docs/PLAN.md` §3.10–§3.13 — unchanged, the spec this round brings the
   implementation back into line with.
2. `src/fxbt/batch.py` — R1 (`_load_run_candles`'s crc32 mixing, and the
   restored `plan()` comment), R4 (`_execute_run`'s
   `except (Exception, SystemExit)`, `_check_algorithms_instantiate`'s new
   `SystemExit` branch), R3 (`_clean_existing_run_files`, `run_batch`'s new
   `overwrite` parameter), R6 (`_worker_initializer`), m4 (`_check_algorithm`'s
   import-error lookup), m8 (the `CoverageError` message).
3. `src/fxbt/commands/run.py` — R2 (`config_positional` on the parser,
   `_resolve_config_path`), R3 (`_resolve_batch_dir`, the `overwrite=`
   wiring into `run_batch`), m3 (`--workers` validation), m7 (`--name`
   check).
4. `src/fxbt/report/summary.py` — R5 (`_summary_display`'s `profit_factor`
   branch), m5 (`_STATS_ROUND6_KEYS` now imported from `run_report`
   instead of duplicated).
5. `tests/e2e/test_run_batch.py`, `tests/cli/test_run_cli.py`,
   `tests/report/test_summary.py` (new file), `tests/test_plan.py` — the
   new/changed tests; see the tester handoff for the full list and the
   mutants each one kills.

## Known limits / not tested

- m1 (a hard worker crash / `BrokenProcessPool`) and m2 (a non-
  TypeError/ValueError/SystemExit constructor exception) are explicitly
  deferred to a later round, per the architect's decision — not fixed, not
  tested here.
- m9 (README's stale "`fxbt run` not implemented yet" line) is explicitly
  owned by T20/T18 — README.md is unchanged and is one of this round's
  frozen files regardless.
- `config.py`, `docs/PLAN.md`, `SPEC.md`, and every source file outside
  `batch.py`/`commands/run.py`/`report/summary.py` were intentionally left
  untouched this round (frozen by the card).
