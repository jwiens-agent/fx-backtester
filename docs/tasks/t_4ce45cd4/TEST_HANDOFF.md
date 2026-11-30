# T18 — Tester handoff: algorithm-authoring tutorial

Branch: `feat/t18-tutorial`. Files touched: `docs/TUTORIAL.md` (new),
`tests/test_tutorial.py` (new). No source files changed.

## Setup (exactly as typed)

```bash
cd fx-backtester   # repo root, the feat/t18-tutorial branch checked out
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Full suite

```bash
.venv/bin/pytest -q
```
Expected: **1342 passed** (the pre-existing 1330 plus this task's 12 new
tests in `tests/test_tutorial.py`). No skips, no xfails introduced by
this change.

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```
Expected: `All checks passed!` / every file already formatted.

## Test cases (what to test / input / expected result / AC covered)

All of these run automatically in `tests/test_tutorial.py`; the manual
steps re-derive the same checks by hand so you can see the real CLI
output yourself.

1. **Marked blocks exist and parse.**
   `.venv/bin/pytest tests/test_tutorial.py::test_algo_block_is_valid_python tests/test_tutorial.py::test_config_block_is_valid_yaml_and_offline -v`
   Expected: both pass. Covers: the tutorial actually contains the two
   required marked code blocks (docs/PLAN.md §8 T18 Build).

2. **Algorithm is ≤ 20 non-blank lines, uses an indicator and `candles.volume`.**
   `.venv/bin/pytest tests/test_tutorial.py::test_algo_block_is_at_most_20_non_blank_lines tests/test_tutorial.py::test_algo_block_uses_an_fxbt_indicator tests/test_tutorial.py::test_algo_block_uses_candles_volume -v`
   Expected: all pass (the extracted block is 16 non-blank lines).
   Covers: SPEC AC4 ("a user can write a new algorithm in under ~20
   lines"), and the Build requirement that it use `fxbt.indicators`
   and one line that reads `candles.volume`.

3. **`fxbt list-algos` finds the tutorial algorithm.**
   `.venv/bin/pytest tests/test_tutorial.py::test_list_algos_finds_the_tutorial_algorithm -v`
   Input: the extracted algorithm written to `<tmp>/algos/volume_breakout.py`,
   run as `python -m fxbt list-algos --algos-dir algos` (cwd=`<tmp>`).
   Expected: exit code 0, stdout contains `volume_breakout` and
   `window=20, volume_factor=1.5`.

4. **`fxbt run` executes the tutorial config end-to-end.**
   `.venv/bin/pytest tests/test_tutorial.py::test_run_executes_the_tutorial_config -v`
   Input: the extracted config written to `<tmp>/cfg.yaml`, run as
   `python -m fxbt run cfg.yaml --algos-dir algos --out reports`
   (cwd=`<tmp>`). Expected: exit code 0, exactly one run directory under
   `reports/runs/`, and `run.json`/`trades.csv`/`equity.csv`/`report.html`
   all exist in it, with `run.json["stats"]["trades"] >= 1`.

5. **Non-ISO date is rejected, exit code 2.**
   `.venv/bin/pytest tests/test_tutorial.py::test_run_rejects_a_non_iso_date_with_exit_2 -v`
   Input: the same flags-form run as #4 but with `--from "2024-1-5"`.
   Expected: exit code **exactly 2** (not just non-zero), and
   `"ranges[0].from"` appears in stderr. Covers architect note (b).

6. **Unknown parameter is a config error before any run starts.**
   `.venv/bin/pytest tests/test_tutorial.py::test_run_rejects_an_unknown_parameter_before_any_run_starts -v`
   Input: `--param "not_a_param=1"` added to the flags-form run.
   Expected: exit code **exactly 2**, `"unknown parameter"` in stderr,
   and `reports/` is never created (i.e. nothing ran). Covers architect
   note (f) (bad/unknown constructor parameter exits 2 before any run).

7. **`assert_no_lookahead` accepts the tutorial algorithm as written.**
   `.venv/bin/pytest tests/test_tutorial.py::test_assert_no_lookahead_passes_on_the_tutorial_algorithm -v`
   Expected: pass (no exception) on 500 synthetic H1 candles, seed 0.

8. **`assert_no_lookahead` rejects a real lookahead mutant.**
   `.venv/bin/pytest tests/test_tutorial.py::test_assert_no_lookahead_catches_a_real_lookahead_mutant -v`
   Input: a small inline algorithm that calls `np.roll(sma(...), -1)`
   (deliberately peeks one candle into the future).
   Expected: `pytest.raises(AssertionError, match="lookahead")` — this is
   the test that proves §7 of the tutorial is not a vacuous claim.

## Mutants this suite is designed to catch (verified by hand during development)

- **Marker block removed** (e.g. deleting `<!-- tutorial:algo -->` from
  `docs/TUTORIAL.md`): `_extract_block` raises its own `AssertionError`
  naming the missing marker; every test depending on the `algo_code`/
  `config_code` fixtures errors out instead of silently extracting an
  empty string. Verified: removing the opening `<!-- tutorial:algo -->`
  comment made 10 of the 12 tests fail/error.
- **Algorithm grown past 20 non-blank lines**: verified by padding the
  example's `__init__` with 6 extra assignment lines (22 non-blank total)
  — `test_algo_block_is_at_most_20_non_blank_lines` fails with the exact
  count in the message.
- **Ignoring the subprocess exit code**: every CLI-driving test asserts
  `result.returncode == <exact code>` (0 or 2), never a truthiness check
  like `if result.returncode` or `assert not result.returncode`, so a
  regression that makes the CLI return a different nonzero code (e.g. 1
  instead of 2) still fails the assertion rather than passing by luck.

## Edge cases / failure paths covered

- Config is YAML-parsed independently of the CLI
  (`test_config_block_is_valid_yaml_and_offline`) and confirmed
  `data.source == "synthetic"` — so this suite can never accidentally
  make a real network call regardless of what the CLI does with it.
- The unknown-parameter run (#6) asserts the `reports/` directory was
  **never created** — not just that the exit code was 2 — to rule out a
  regression where the CLI starts writing partial output before failing.
- `test_run_executes_the_tutorial_config` checks the *contents* of
  `run.json` (schema string, `stats.trades >= 1`), not just that the
  file exists, so a regression that writes an empty/malformed report
  still fails this test.

## What the tester does NOT need to re-derive

The real CLI output pasted into `docs/TUTORIAL.md` (the `list-algos`
table, the `run` summary line, the two error messages) was captured by
actually running the commands during development, in a throwaway venv,
against this exact `volume_breakout.py` and `cfg.yaml`. You do not need
to trust that claim — step 3, 5, 6 and 7 of `docs/tasks/t_4ce45cd4/OWNER_GUIDE.md`
walk you through reproducing it by hand.
