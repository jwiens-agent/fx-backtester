# Test handoff — T20 correction round 1 (card t_d60b83f3, PR #22)

Branch: `feat/t20-readme`. This round fixes the architect's R1/R2
required changes and R3 (the §6 table is this report's own job for round
2 — see "What the round-2 report must contain" at the bottom). Follow
this literally.

## Setup (exactly as typed)

```bash
cd fx-backtester   # repo root, on feat/t20-readme, this task's final head
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
source .venv/bin/activate   # Windows: .venv\Scripts\activate
```

Expected: install succeeds; ends with
`Successfully installed ... fxbt-0.1.0 ...`.

## Full suite

```bash
ruff check .
ruff format --check .
pytest -q
```

Expected:
- `ruff check .` → `All checks passed!`
- `ruff format --check .` → `93 files already formatted`
- `pytest -q` → **`1403 passed`**, 0 failed, 0 skipped
  (`pytest -q -m "not perf"` → `1396 passed, 7 deselected`)

This is T20's original 1401 plus 2 new tests this round in
`tests/test_readme_quickstart.py` (now 12 tests total in that file).

## New/changed files this round

- `README.md` — R1 (`--out` fix + captured-output refresh), R2 (venv
  activation in Setup), m1 (help-version note), m2/m3 (`.env`/
  `OANDA_ACCOUNT_ID` wording)
- `tests/test_readme_quickstart.py` — updated 2 existing tests, added 2
  new ones (12 total, was 10)
- `docs/tasks/t_acd86691/OWNER_GUIDE.md` — m8 citation fixes (AC3, AC9),
  R1/R2 refresh in the AC1 row and the step-1 manual check, pass-count
  refresh
- `docs/tasks/t_acd86691/TEST_HANDOFF.md` — R1/R2 refresh, new test case
  5b, pass-count refresh
- `docs/tasks/t_d60b83f3/OWNER_GUIDE.md` (new, this round's owner guide)
- `docs/tasks/t_d60b83f3/TEST_HANDOFF.md` (this file)

Confirm scope with
`git diff --stat origin/main...feat/t20-readme -- src docs/PLAN.md SPEC.md pyproject.toml .github scripts`
— must be empty.

## Test cases, one by one

### 1. The marked quickstart's new `--out`, run right after README §1, in one directory (R1)

**What to test:** `README.md`'s `<!-- readme:quickstart -->` block's
`--out` value, and whether the whole README still works when followed
top to bottom in one place.

**Input:** from a fresh tmp dir with `examples/configs/` copied in, run
in order:

```bash
fxbt run --algo sma_cross --param fast=10 --param slow=30 -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/sma_cross
fxbt run --algo rsi_reversion -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/rsi_reversion
fxbt run --algo donchian_atr -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/donchian_atr
fxbt run examples/configs/synthetic_demo.yaml --out reports/synthetic_demo
echo "exit code: $?"
```

**Exact expected result:** all four commands exit **0**. The fourth
prints `reports/synthetic_demo` then the 12-row table (same values as
T20's original table: `394.1`, `41.4`, `-142.3`, `402.4`, `-318.4`,
`-41.4`, `-48.4`, `214.5`, `92.5`, `107.7`, `-332.5`, `-95.0`), then
`exit code: 0`. `reports/synthetic_demo/` has `batch.json`,
`summary.csv`, `summary.json`, `summary.html`, `runs/` with exactly 12
subdirectories.

**Acceptance criterion covered:** SPEC AC1 (R1, the architect's required
change), AC5.

**Automated as:**
`tests/test_readme_quickstart.py::test_section1_then_quickstart_run_in_document_order`
(runs exactly this sequence, both blocks extracted from README.md, not
hard-coded) and
`::test_readme_quickstart_command_produces_12_runs_and_summary_exit_0`.

### 2. Mutant guard: reverting the quickstart's `--out` back to `reports` must fail (R1)

**What to test:**
`tests/test_readme_quickstart.py::test_quickstart_mutant_c_reverting_out_to_reports_collides_with_section1`,
named `REVERT_QUICKSTART_OUT_TO_REPORTS` in its docstring.

**Input:** (already in the suite) — it runs README §1's three commands,
then takes the extracted quickstart command and overwrites its `--out`
value from `reports/synthetic_demo` back to bare `reports`, then runs
that mutated command.

**Exact expected result:** the mutated run exits **2**, with
`"already exists"` in stderr (not 0). This proves
`test_section1_then_quickstart_run_in_document_order` (test 1 above)
would fail if R1's fix were ever reverted.

**To verify by hand (optional, extra confidence):** make a scratch copy
of this repo, in `README.md` change
`fxbt run examples/configs/synthetic_demo.yaml --out reports/synthetic_demo`
back to `--out reports`, then run
`pytest tests/test_readme_quickstart.py -k document_order` against that
copy. Expected: `test_section1_then_quickstart_run_in_document_order`
**fails** with `assert 2 == 0` and the "already exists" message in the
captured stderr. I did exactly this (see below) and confirmed it, then
restored the real README.md.

```
$ sed -i 's/--out reports\/synthetic_demo/--out reports/' README.md
$ pytest tests/test_readme_quickstart.py -k document_order
...
E       AssertionError: (['run', 'examples/configs/synthetic_demo.yaml', '--out', 'reports'], '', 'fxbt run: output directory reports already exists and is not empty (use --overwrite)\n')
E       assert 2 == 0
1 failed, 11 deselected in 1.37s
$ git checkout -- README.md   # restored
```

**Acceptance criterion covered:** the repo's "tests must fail under the
obvious mutant" lesson, applied to R1.

**Automated as:**
`tests/test_readme_quickstart.py::test_quickstart_mutant_c_reverting_out_to_reports_collides_with_section1`.

### 3. R2: a bare `fxbt` without the venv activated fails; the README now says so

**What to test:** README.md's Setup section.

**Input:** `grep -n "source .venv/bin/activate" README.md`; also, in a
fresh shell with `.venv` created but not activated and not on `PATH`,
run `fxbt --help`.

**Exact expected result:** README.md's Setup section (both the no-dev
and `[dev]` install blocks) contains `source .venv/bin/activate` (and
the Windows form, `.venv\Scripts\activate`), plus a sentence that every
later `fxbt` command assumes an activated venv. The bare `fxbt --help`
in an unactivated shell with `.venv` not on `PATH` fails with
`command not found` (rc 127), confirming the instruction is necessary.

**Acceptance criterion covered:** SPEC AC1 (R2, the architect's required
change).

**Not separately automated** (this is a prose/Setup-instructions fix,
not something `tests/test_readme_quickstart.py` runs — that file already
invokes `python -m fxbt`, bypassing the console-script/activation
question entirely, same as before this round; see m7 in the review
report for that pre-existing gap, not touched this round).

### 4. m8: OWNER_GUIDE traceability citations are correct

**What to test:**
`docs/tasks/t_acd86691/OWNER_GUIDE.md`'s §6 traceability table, AC3 and
AC9 rows.

**Input:** read the AC9 row; confirm
`tests/e2e/test_run_batch.py::test_synthetic_batch_gives_at_least_one_trade_per_run`
exists and actually covers sma_cross via `run_batch`. Read the AC3 row;
confirm `tests/e2e/test_run_batch.py::test_canary_token_never_appears_in_any_batch_file_workers_2`
and `tests/oanda/test_fetcher.py::test_canary_token_never_appears_in_cache_files`
exist.

**Exact expected result:**
```bash
pytest tests/e2e/test_run_batch.py::test_synthetic_batch_gives_at_least_one_trade_per_run \
       tests/e2e/test_run_batch.py::test_canary_token_never_appears_in_any_batch_file_workers_2 \
       tests/oanda/test_fetcher.py::test_canary_token_never_appears_in_cache_files -v
```
all **3 pass**, and the AC9 row no longer cites
`tests/examples/test_sma_cross.py` (which has no such test).

**Acceptance criterion covered:** documentation accuracy fold-in (m8),
tied to SPEC AC3 and AC9.

### 5. m2/m3: `.env`/`OANDA_ACCOUNT_ID` wording matches the code

**What to test:** README.md's "Getting a demo token" section against
`src/fxbt/oanda/secrets.py`.

**Input:** read the `.env` and `OANDA_ACCOUNT_ID` bullets; read
`load_token`/`load_account_id` in `src/fxbt/oanda/secrets.py` (unchanged
by this round — this is a docs-only fix).

**Exact expected result:** the README says `.env` is read from the
**current working directory** you run `fxbt` from (not simply "the repo
root"), and that `OANDA_ACCOUNT_ID` is optional and picks which account's
instrument list is used for the pipLocation lookup (the lookup works
without it, using the first account on the token) — matching the code's
actual behavior.

**Acceptance criterion covered:** documentation accuracy fold-ins (m2,
m3).

### 6. m1: `--help` Python-version note

**What to test:** the CLI reference section's intro sentence.

**Input:** `grep -n "layout varies by Python version" README.md` (or
read the "CLI reference" heading's paragraph directly).

**Exact expected result:** one sentence present saying the captured
`--help` text is from Python 3.13 and the layout differs on 3.11/3.12
(and with `COLUMNS`).

**Acceptance criterion covered:** non-blocking fold-in m1.

## Full suite command and expected pass count

```bash
pytest -q
```

Expected: **`1403 passed`**, 0 failed, 0 skipped, 0 errors.

```bash
pytest -q -m "not perf"
```

Expected: **`1396 passed, 7 deselected`**.

## What the round-2 tester report (R3) must contain

Per the architect's R3, the round-2 `TEST_REPORT.md` (in
`docs/tasks/t_acd86691/`, same place as round 1's) must now include:

1. **The full §6 table** — SPEC AC1-11 plus the owner volume addition,
   each row with a status (verified / verified offline only / owner-run)
   and concrete evidence (a `path::name` or a command you actually ran).
   AC11 stays owner-run and unverified.
2. **A walk-through of every README command in order, in one directory**
   — exactly test case 1 above, from a fresh `pip install -e .` venv with
   no extras, activated per R2. Use Python 3.11 if available in the
   sandbox; otherwise say which version you used.
3. **An offline-only line** stating no real OANDA request was made.

`docs/tasks/t_d60b83f3/OWNER_GUIDE.md`'s "Step-by-step manual checks"
gives the exact commands for all of this.

## What I did NOT verify (and the tester should)

- AC11 / real OANDA — not run, not run in CI, by design; unchanged this
  round.
- `examples/configs/oanda_demo.yaml`'s actual behavior against real
  OANDA — only config-parsing/planning, unchanged this round.
- The non-blocking m4-m11 items this round did not touch (see this
  round's OWNER_GUIDE "Known limits" section) — not re-checked, since
  they are out of this card's required scope.
