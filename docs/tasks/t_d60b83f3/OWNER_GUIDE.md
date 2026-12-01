# Owner guide — T20 correction round 1 (card t_d60b83f3, PR #22)

## What changed and why

The architect requested three fixes to T20's README (PLAN.md §8 T20,
SPEC AC1), on top of the reviewer's report:

- **R1 — the marked quickstart collided with README §1.** Following the
  README in order (§1's three per-algorithm runs, each writing into
  `reports/sma_cross`, `reports/rsi_reversion`, `reports/donchian_atr`,
  then the marked 12-run demo) made the marked quickstart's
  `fxbt run examples/configs/synthetic_demo.yaml --out reports` fail with
  `output directory reports already exists and is not empty` (exit 2),
  because `reports/` already existed and was non-empty from §1. Fixed by
  giving the marked quickstart its own `--out reports/synthetic_demo`,
  which is not `reports` and does not contain or sit inside any of the
  four other `--out` paths the README uses.
- **R2 — bare `fxbt` would exit 127.** Setup created `.venv` and installed
  into it, but never activated it, while every later command in the
  README calls a bare `fxbt`. Fixed by adding
  `source .venv/bin/activate` (and the Windows form) to Setup, with a
  line saying every later `fxbt` command assumes an activated venv.
- **R3 — the tester's round-2 report must include the filled-in §6
  table.** Not something the developer implements directly; this round's
  docs (this file and the test handoff) give the tester everything
  needed to write that table themselves.

Plus three fold-ins while already in these files:

- **m2:** reworded "`.env` ... in the repo root" to say it is read from
  the **current working directory** you run `fxbt` from (normally the
  repo root).
- **m3:** reworded `OANDA_ACCOUNT_ID` from "only needed if pipLocation
  lookup matters to you" to "optional; picks which account's instrument
  list is used for the pipLocation lookup — the lookup works without it,
  using the first account on the token."
- **m8:** fixed `docs/tasks/t_acd86691/OWNER_GUIDE.md`'s traceability
  table: the AC9 row cited `tests/examples/test_sma_cross.py`, which has
  no `run_batch`/report test — the real sma_cross E2E is
  `tests/e2e/test_run_batch.py::test_synthetic_batch_gives_at_least_one_trade_per_run`.
  The AC3 row was missing the end-to-end canary scans
  (`tests/e2e/test_run_batch.py::test_canary_token_never_appears_in_any_batch_file_workers_2`,
  `tests/oanda/test_fetcher.py::test_canary_token_never_appears_in_cache_files`).

And one non-blocking item explicitly asked for in this round:

- **m1:** added a one-line note to the CLI reference saying `--help`
  output varies by Python version (3.13 vs 3.11/3.12) and `COLUMNS`.

This is a **docs + tests only** change, same scope as T20 itself: only
`README.md`, `tests/test_readme_quickstart.py` and
`docs/tasks/t_acd86691/{OWNER_GUIDE,TEST_HANDOFF}.md` were touched.
`src/fxbt/`, `docs/PLAN.md`, `SPEC.md`, `pyproject.toml`, `.github/` and
`scripts/` are untouched — confirmed with
`git diff --stat origin/main...HEAD -- src docs/PLAN.md SPEC.md pyproject.toml .github scripts`
(empty output).

## How to run it on the Mac

```bash
cd fx-backtester   # this repo, on the feat/t20-readme branch, this task's head
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
source .venv/bin/activate   # Windows: .venv\Scripts\activate
ruff check . && ruff format --check .
pytest -q
```

Expected: `ruff check .` → `All checks passed!`; `ruff format --check .`
→ `93 files already formatted`, no diffs; `pytest -q` → **`1403 passed`**
(0 failed, 0 skipped). `pytest -q -m "not perf"` → `1396 passed,
7 deselected`.

## Step-by-step manual checks

All commands below assume the activated venv from "How to run it" above
(R2) and are run from the repo root, **in this exact order, in one
directory** — this is deliberately the same order and directory R1's fix
needs to survive:

1. **README §1, the three per-algorithm commands, verbatim:**

   ```bash
   fxbt run --algo sma_cross --param fast=10 --param slow=30 -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/sma_cross
   fxbt run --algo rsi_reversion -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/rsi_reversion
   fxbt run --algo donchian_atr -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/donchian_atr
   ```

   Expected: each prints its own `--out` path, a 1-row table, `STATUS=ok`,
   exit code 0 (`echo $?` after each). Pips: `394.1`, `-318.4`, `92.5`
   respectively (seeded synthetic data, deterministic).

2. **Then, in the same directory, the marked quickstart:**

   ```bash
   fxbt run examples/configs/synthetic_demo.yaml --out reports/synthetic_demo
   echo "exit code: $?"
   ```

   Expected (this is the regression R1 fixes): `reports/synthetic_demo`
   printed first, then the 12-row table below, `STATUS=ok` on every row,
   `exit code: 0`. **Before the fix, this exact step exited 2** with
   `fxbt run: output directory reports already exists and is not empty
   (use --overwrite)`, because step 1 had already populated `reports/`.

   ```
   000-sma_cross-EUR_USD-H1-20240101-20240301       ok      52      394.1
   001-sma_cross-EUR_USD-M15-20240101-20240301      ok      208     41.4
   002-sma_cross-USD_JPY-H1-20240101-20240301       ok      51      -142.3
   003-sma_cross-USD_JPY-M15-20240101-20240301      ok      216     402.4
   004-rsi_reversion-EUR_USD-H1-20240101-20240301   ok      18      -318.4
   005-rsi_reversion-EUR_USD-M15-20240101-20240301  ok      75      -41.4
   006-rsi_reversion-USD_JPY-H1-20240101-20240301   ok      15      -48.4
   007-rsi_reversion-USD_JPY-M15-20240101-20240301  ok      84      214.5
   008-donchian_atr-EUR_USD-H1-20240101-20240301    ok      24      92.5
   009-donchian_atr-EUR_USD-M15-20240101-20240301   ok      66      107.7
   010-donchian_atr-USD_JPY-H1-20240101-20240301    ok      25      -332.5
   011-donchian_atr-USD_JPY-M15-20240101-20240301   ok      67      -95.0
   ```

   `ls reports/synthetic_demo` should show `batch.json`, `summary.csv`,
   `summary.json`, `summary.html` and `runs/` with exactly 12
   subdirectories.

3. **R2 check: a bare `fxbt` without the venv activated.** Open a new
   shell (no `source .venv/bin/activate`, no `.venv/bin/` prefix) and run
   `fxbt --help`. Expected: `bash: fxbt: command not found` (or
   equivalent) — confirming the README's new instruction to activate the
   venv (or use `.venv/bin/fxbt`) is in fact necessary, not cosmetic.

4. **The fresh-venv, no-dev-extras check (same as T20's, repeated here
   with the corrected `--out`):**

   ```bash
   python3 -m venv /tmp/t20r1-fresh   # or a non-noexec path if /tmp is noexec
   /tmp/t20r1-fresh/bin/pip install -e .
   mkdir /tmp/t20r1-fresh-run && cd /tmp/t20r1-fresh-run
   cp -r /path/to/fx-backtester/examples .
   /tmp/t20r1-fresh-run/../t20r1-fresh/bin/fxbt run examples/configs/synthetic_demo.yaml --out reports/synthetic_demo
   ```

   Expected: identical 12-row table and exit 0 to step 2 above — I ran
   exactly this in `/tmp/t20r1_check_ws/run1` in this sandbox and it
   matched byte-for-byte (see "Files worth reading" below for where that
   real run's output is pasted into README.md).

5. **The updated test file:**

   ```bash
   pytest tests/test_readme_quickstart.py -v
   ```

   Expected: **12 passed** (10 original + 2 new this round:
   `test_section1_then_quickstart_run_in_document_order` and
   `test_quickstart_mutant_c_reverting_out_to_reports_collides_with_section1`).

## Files worth reading, in order

1. **`README.md`** — the diff is small and localized: Setup gained the
   `source .venv/bin/activate` lines (R2); the "Getting a demo token"
   section's `.env` and `OANDA_ACCOUNT_ID` bullets were reworded (m2, m3);
   the marked `<!-- readme:quickstart -->` block's `--out` changed from
   `reports` to `reports/synthetic_demo` and its captured output's first
   line changed to match (R1, from a real re-run, not invented); the CLI
   reference gained one sentence about `--help` varying by Python version
   (m1).
2. **`tests/test_readme_quickstart.py`** — `test_quickstart_block_runs_the_demo_config`
   now asserts the new `--out reports/synthetic_demo` and that it is
   *not* bare `reports`; `test_readme_quickstart_command_produces_12_runs_and_summary_exit_0`
   now reads the batch directory out of the extracted command instead of
   hard-coding `"reports"`; two new tests,
   `test_section1_then_quickstart_run_in_document_order` (the R1
   regression test: runs README §1's three commands then the quickstart,
   both extracted from README.md, in one `tmp_path`, asserting exit 0 at
   every step) and `test_quickstart_mutant_c_reverting_out_to_reports_collides_with_section1`
   (the matching mutant guard, named `REVERT_QUICKSTART_OUT_TO_REPORTS` in
   its docstring, which reverts the extracted `--out` back to bare
   `reports` and asserts the run now fails with exit 2 and
   `"already exists"`).
3. **`docs/tasks/t_acd86691/OWNER_GUIDE.md`** — the traceability table's
   AC1 row now cites the round-1 doc-order test and the activation fix;
   AC3 and AC9 picked up the missing citations from m8; a short "Round 1
   correction" note was added near the top pointing at this file.
4. **`docs/tasks/t_acd86691/TEST_HANDOFF.md`** — test case 1's command/dir
   updated to `reports/synthetic_demo`; a new "5b" test case documents the
   doc-order regression test and its mutant guard; the fresh-venv check
   (case 6) and the full-suite pass counts were refreshed to `1403`/`1396`.

## Known limits, and anything not tested

- Everything T20's own OWNER_GUIDE already listed as a limit still
  applies unchanged (AC11/real OANDA is categorically untested here;
  `oanda_demo.yaml` has never actually been run; `report.html`/
  `summary.html` visual checks are a by-eye spot check, not a new
  assertion).
- This round did **not** touch the non-blocking items m4-m11 from the
  reviewer's report (demo-signup URL redirect, README-only `--out`
  comparison test hardening for §1's blocks, the mutant_b rename, the
  `test_readme_quickstart.py` docstring wording, the default-output-path
  note, the report-layout comment alignment, or the `ruff format --check`
  wording in the OWNER_GUIDE) — only R1, R2, R3 (docs only), and the
  explicitly named fold-ins m1/m2/m3/m8, per this card's scope.
- I did not re-verify AC2, AC4, AC6, AC7, AC8, AC10, AC11 or the owner
  volume row from scratch this round; I re-ran the full suite (1403
  passed), which exercises them, but the §6 table fill-in (R3) is the
  tester's job for round 2, not mine.
