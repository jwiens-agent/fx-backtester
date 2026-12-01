# Test handoff — T20: README quickstart and final traceability

Branch: `feat/t20-readme`. Follow this literally; it's written for exact
reproduction, including the fresh-venv check the PLAN requires.

## Setup (exactly as typed)

```bash
cd fx-backtester   # repo root, on feat/t20-readme
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
source .venv/bin/activate   # Windows: .venv\Scripts\activate
```

Expected: install succeeds, pulling `numpy`, `httpx`, `PyYAML`, `pytest==8.3.3`,
`ruff==0.6.9` and their transitive deps; ends with
`Successfully installed ... fxbt-0.1.0 ...`.

## Full suite

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected:
- `ruff check .` → `All checks passed!`
- `ruff format --check .` → no output (0 files need reformatting)
- `pytest -q` → **`1403 passed`**, 0 failed, 0 skipped. (This includes
  the `perf`-marked benchmark test; `pytest -q -m "not perf"` gives
  `1396 passed, 7 deselected` if you want to exclude it.)

This repo had 1372 passing tests before this task (deselecting `perf`)
and 1379 including it; T20 added 22 new tests across the two new files
below. Round 1 of this correction (card t_d60b83f3) added 2 more to
`tests/test_readme_quickstart.py` (a doc-order regression test and its
matching mutant guard), for 1403 total.

## New/changed files to test

- `README.md` (rewritten)
- `examples/configs/synthetic_demo.yaml` (new)
- `examples/configs/oanda_demo.yaml` (new)
- `tests/test_readme_quickstart.py` (12 tests as of round 1 of this
  correction, card t_d60b83f3; 10 at T20's original hand-off)
- `tests/test_public_api.py` (new, 12 tests)

No file under `src/fxbt/`, `docs/PLAN.md`, `SPEC.md`, `pyproject.toml` or
`.github/` was touched — confirm with
`git diff --stat origin/main...feat/t20-readme` and check that list
matches exactly the 5 files above (plus `docs/tasks/t_acd86691/*`).

## Test cases, one by one

### 1. The README's own marked quickstart command

**What to test:** `fxbt run examples/configs/synthetic_demo.yaml --out
<dir>` (the exact command inside `<!-- readme:quickstart -->` /
`<!-- /readme:quickstart -->` in README.md — as of round 1 of this
correction, `<dir>` is `reports/synthetic_demo`, not bare `reports`,
so it does not collide with README §1's `reports/sma_cross`,
`reports/rsi_reversion`, `reports/donchian_atr`).

**Input:** that command, run from a directory containing a copy of
`examples/configs/` (any fresh tmp dir; `tests/test_readme_quickstart.py`
does this automatically).

**Exact expected result:**
- exit code **0**
- stdout: the batch dir path, then a 12-row table with header
  `RUN_ID STATUS TRADES TOTAL_PIPS ERROR`, every row `STATUS=ok`, in this
  exact order and these exact values (seeded synthetic data — fully
  deterministic):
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
- the output directory has `batch.json`, `summary.csv`, `summary.json`,
  `summary.html`, and `runs/` with exactly **12** subdirectories, each
  containing `run.json`, `trades.csv`, `equity.csv`, `report.html`.

**Acceptance criterion covered:** SPEC AC1 (5-minute quickstart works as
documented) and AC5 (≥2×2×1 run produces per-run reports + summary — here
3×2×2×1=12).

**Automated as:**
`tests/test_readme_quickstart.py::test_readme_quickstart_command_produces_12_runs_and_summary_exit_0`
and `::test_readme_quickstart_output_matches_doc_summary_table` (the
latter diffs the doc's table against the real stdout, line by line).

### 2. The demo configs plan to 12 runs each

**What to test:** `fxbt.load_config` + `fxbt.batch.plan` on both
`examples/configs/synthetic_demo.yaml` and `examples/configs/oanda_demo.yaml`.

**Input:**
```python
from fxbt.batch import plan
from fxbt.config import load_config
from fxbt.discovery import discover
config = load_config("examples/configs/synthetic_demo.yaml")
specs = plan(config, discover(None))
len(specs)
```

**Exact expected result:** `12` for both configs (3 algorithms × 2
instruments × 2 granularities × 1 range). `oanda_demo.yaml` plans fine
too — planning never touches the network (only `run_batch`'s coverage
check/fetch does, and that's not exercised here).

**Acceptance criterion covered:** SPEC AC1 (T20 Build item: demo configs
exist and are the documented shape).

**Automated as:**
`tests/test_readme_quickstart.py::test_demo_config_loads_and_plans_to_12_runs[synthetic_demo.yaml]`
and `[oanda_demo.yaml]`.

### 3. Every `fxbt.*` name from PLAN §3.9 resolves to a real, usable object

**What to test:** `fxbt.Candles`, `fxbt.Signals`, `fxbt.Algorithm`,
`fxbt.compute_signals`, `fxbt.backtest`, `fxbt.backtest_signals`,
`fxbt.BacktestResult`, `fxbt.compute_stats`, `fxbt.equity_curve`,
`fxbt.synthetic_candles`, `fxbt.pip_size`, `fxbt.load_candles`,
`fxbt.fetch`, `fxbt.load_config`, `fxbt.RunConfig`, `fxbt.run_batch`,
`fxbt.assert_no_lookahead` (17 names), plus `fxbt.indicators`.

**Input:** `import fxbt; getattr(fxbt, name)` for each of the 17 names,
and `import fxbt; fxbt.indicators`.

**Exact expected result:** every one resolves without raising, to a
class or callable (never `None`, never a bare module/constant) for the
17 names; `fxbt.indicators` is a real module with `sma`, `rsi`, `atr`,
`cross_above`, `cross_below` on it. A small real round trip also works:
`synthetic_candles` → `compute_signals` → `backtest_signals` →
`compute_stats`/`equity_curve` → `assert_no_lookahead`, with no
exception anywhere in the chain.

**Acceptance criterion covered:** T20 Build item ("every name in §3.9
resolves").

**Automated as:** every test in `tests/test_public_api.py` (12 tests).

### 4. Mutant: README marker missing → test fails loudly, not silently

**What to test:** `tests/test_readme_quickstart.py`'s own extraction
logic, if the `<!-- readme:quickstart -->` marker were ever deleted from
README.md.

**Input:** (already exercised by the suite itself —
`test_quickstart_mutant_a_missing_marker_fails_loudly` constructs the
mutant text in-memory and calls the extractor directly.)

**Exact expected result:** `AssertionError` containing "could not find a
fenced code block" — not a silently-empty match that would make every
downstream assertion vacuous.

**Acceptance criterion covered:** the "lessons from earlier reviews"
requirement that these tests fail under the obvious mutant.

**Automated as:**
`tests/test_readme_quickstart.py::test_quickstart_mutant_a_missing_marker_fails_loudly`.
**To verify by hand:** temporarily delete the
`<!-- readme:quickstart -->` line from README.md and re-run
`pytest tests/test_readme_quickstart.py -k mutant_a` — it should still
pass (because the mutant text is constructed in-memory, not by editing
the real file) but you can also manually delete the marker in a
scratch copy of README.md and run the *other* quickstart tests against
that copy's content to see them fail for real, if you want extra
confidence.

### 5. Mutant: exit-code-ignoring assertion would hide a real failure

**What to test:** that a failing `fxbt run` invocation (bad config path)
really does produce a non-zero exit code, proving the test suite's style
of checking `returncode == 0` is a real check, not one that would pass
regardless.

**Input:** `fxbt run examples/configs/does_not_exist.yaml --out reports`
in an empty tmp dir.

**Exact expected result:** non-zero exit code (the config file does not
exist, so `load_config` raises `ConfigError` → CLI usage/config error).

**Acceptance criterion covered:** same "fails under mutant" lesson.

**Automated as:**
`tests/test_readme_quickstart.py::test_quickstart_mutant_b_a_failing_run_is_caught`.

### 5b. Round-1 doc-order regression test + its mutant guard (R1)

**What to test:** README §1's three per-algorithm commands
(`--out reports/sma_cross`, `reports/rsi_reversion`, `reports/donchian_atr`)
followed immediately by the marked quickstart command, in document order,
in **one** directory.

**Input:** run all four commands, extracted straight from README.md, in
one tmp dir, in the order they appear in the doc.

**Exact expected result:** exit code **0** for every one of the four
commands. This is the regression guard for R1: before the fix, the
quickstart's `--out reports` collided with `reports/` already being
populated by §1, and exited 2 ("output directory reports already exists
and is not empty").

**Mutant guard (named `REVERT_QUICKSTART_OUT_TO_REPORTS` in the test
docstring):** `test_quickstart_mutant_c_reverting_out_to_reports_collides_with_section1`
reruns the same §1-then-quickstart sequence but overwrites the extracted
quickstart `--out` value back to bare `reports` before running it, and
asserts the run now exits **2** with `"already exists"` in stderr — i.e.
it proves the regression test above would have caught the pre-R1 bug.
I manually confirmed this by editing a scratch copy of README.md back to
`--out reports` and re-running
`pytest tests/test_readme_quickstart.py -k document_order` against it:
it failed with exactly that exit-2/"already exists" error, then I
restored the real README.md and the suite was green again.

**Acceptance criterion covered:** SPEC AC1 (the architect's R1 required
change) and the repo's "must fail under the obvious mutant" lesson.

**Automated as:**
`tests/test_readme_quickstart.py::test_section1_then_quickstart_run_in_document_order`
and `::test_quickstart_mutant_c_reverting_out_to_reports_collides_with_section1`.

### 6. Fresh venv, no dev extras, the quickstart still works

**What to test:** the T20 acceptance line "A fresh venv `pip install -e
.` (without dev extras) followed by the quickstart works."

**Input (exact commands):**
```bash
python3 -m venv /tmp/t20-fresh        # use a path that is NOT noexec-mounted
/tmp/t20-fresh/bin/pip install -e /path/to/fx-backtester
mkdir -p /tmp/t20-fresh-run && cd /tmp/t20-fresh-run
cp -r /path/to/fx-backtester/examples .
/tmp/t20-fresh/bin/fxbt run examples/configs/synthetic_demo.yaml --out reports/synthetic_demo
```

(If your sandbox mounts `/tmp` `noexec` — check with `mount | grep /tmp`
— put the venv somewhere else, e.g. under `$HOME` or `/root`. I hit
exactly this in the Docker sandbox and used `/root/fresh_check` instead.)

**Exact expected result:** `pip install -e .` succeeds and installs only
`numpy`, `httpx`, `PyYAML` plus `fxbt` itself (no `pytest`, no `ruff`).
The `fxbt run` command then produces the identical 12-row table from
test case 1 above, exit code 0.

**Acceptance criterion covered:** SPEC AC1 / T20 acceptance (fresh-venv
quickstart check), the one PLAN explicitly calls out as needing manual
reproduction beyond the automated test (the automated test runs inside
the `[dev]` venv that already exists for the rest of the suite).

### 7. CLI reference matches real `--help` output

**What to test:** every `<details>` block under README.md's "CLI
reference" section against the real installed CLI.

**Input:** `fxbt --help`, `fxbt fetch --help`, `fxbt run --help`,
`fxbt list-algos --help` (dev venv or fresh venv, either works — `--help`
behavior does not depend on dev extras).

**Exact expected result:** character-for-character identical to the
fenced code blocks in the corresponding `<details>` sections of
README.md.

**Acceptance criterion covered:** T20 Build item ("CLI reference ...
taken from the real `--help` output").

**Not separately automated as a test** (unlike the tutorial's
`test_section4_params_row_matches_doc`-style checks) — this is a by-hand
check item for the tester, since `--help` text is argparse-generated and
already covered indirectly by every other CLI test in the suite
exercising those same parsers. If you want to mechanize it anyway: run
each `--help` command and diff stdout against the text between the
matching `<details>...<summary>`/closing fence in README.md.

## Edge cases and failure paths already covered by existing (unchanged) tests

These are not new to this task, but the tester should know they're still
exercised by the full suite and this task did not alter their behavior:

- Non-ISO-8601 date → exit 2 (`tests/test_tutorial.py`,
  `tests/test_config.py`).
- Existing non-empty `--out` without `--overwrite` → exit 2
  (`tests/cli/test_run_cli.py`, `tests/test_tutorial.py`).
- Unknown algorithm parameter → exit 2, checked before any run starts
  (`tests/test_tutorial.py`).
- A per-run failure (bad signals length/size) → per-run `status="error"`,
  batch exits 1, other runs still complete (`tests/test_tutorial.py`,
  `tests/e2e/test_run_batch.py`).
- Token redaction, live-host refusal (`tests/oanda/test_client.py`).
- `tests/test_repo_hygiene.py` scans the **whole tracked tree** —
  including this task's new files — for `.env`-named tracked files and
  token-shaped strings. It passed against this task's final diff.

## Full suite command and expected pass count

```bash
.venv/bin/pytest -q
```

Expected: **`1403 passed`** (0 failed, 0 skipped, 0 errors).

```bash
.venv/bin/pytest -q -m "not perf"
```

Expected: **`1396 passed, 7 deselected`**.

## What I did NOT verify (and the tester should, per the card)

- **AC11 / real OANDA behavior.** I never ran anything in this repo
  against the real OANDA API — no real token exists in this environment.
  The tester is explicitly not expected to either (per the card); only
  the owner, by hand, with their own token, closes that loop
  (`scripts/smoke_test.py`, unchanged by this task).
- `examples/configs/oanda_demo.yaml`'s actual behavior against real OANDA
  data — only its config-parsing/planning (12 runs) was checked, which
  needs no network.
