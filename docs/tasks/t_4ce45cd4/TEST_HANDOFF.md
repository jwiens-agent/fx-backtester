# T18 — Tester handoff: algorithm-authoring tutorial (correction round 1)

Branch: `feat/t18-tutorial`. Files touched this round: `docs/TUTORIAL.md`,
`tests/test_tutorial.py`, `tests/test_t18_tutorial_tester_verification.py`,
`docs/tasks/t_4ce45cd4/*`. No source files changed. This round addresses
the architect's R1–R4 and same-pass F3/F5/F6 from PR #21.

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
Expected: **1368 passed**. No skips, no xfails introduced by this change.

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```
Expected: `All checks passed!` / every file already formatted.

## What's new this round (test cases / input / expected / AC covered)

9. **R1/R4 regression: §5's run then §8's unknown-param command, in
   document order, in one directory.**
   `.venv/bin/pytest tests/test_tutorial.py::test_section5_then_section8_commands_run_in_document_order -v`
   Input: both commands extracted straight out of `docs/TUTORIAL.md`
   (never hand-copied) via `_find_documented_command`, run back-to-back
   in one `tmp_path`. Expected: §5's run exits 0 and creates `reports/`;
   §8's command exits **2** with stderr exactly equal to the documented
   `fxbt run: algorithms[0].params.not_a_param: ...` line, and its
   `--out` directory is a *different* name from `reports/` and is never
   created. Covers R1 and R4. **Mutant verified by hand:** reverting
   §8's `--out reports-bad-param` back to `--out reports` in
   `docs/TUTORIAL.md` makes this test fail (stderr becomes the `--out`
   "already exists" message instead).

10. **The re-run-into-existing-`--out` sentence is true.**
    `.venv/bin/pytest tests/test_tutorial.py::test_rerun_into_existing_nonempty_out_without_overwrite_exits_2 -v`
    Input: run the tutorial config into `reports/` twice, no
    `--overwrite` the second time. Expected: second run exits 2, stderr
    contains `reports`, `already exists`, and `--overwrite`.

11. **R2: `Signals.from_masks` "wrong length" message.**
    `.venv/bin/pytest tests/test_tutorial.py::test_doc_wrong_length_from_masks_message_matches_real_error -v`
    Input: `Signals.from_masks(10, long_entry=np.zeros(9, dtype=bool))`.
    Expected: raises `ValueError` matching
    `long_entry: length \d+ does not match n=\d+`, and the doc literally
    contains `long_entry: length N does not match n=M`. **Mutant
    verified:** changing the doc's quoted message (e.g. adding "is") makes
    the `in _tutorial_text()` assert fail.

12. **R2: `compute_signals` "wrong length" message (second case).**
    `.venv/bin/pytest tests/test_tutorial.py::test_doc_wrong_length_compute_signals_message_matches_real_error -v`
    Input: an algorithm returning a self-consistent but one-shorter
    `Signals`. Expected: raises `ValueError` matching
    `signals length \d+ does not match candles length \d+`, and the doc
    contains the matching text (wrapped across two lines in the doc).

13. **R2: `size <= 0` at an entry message.**
    `.venv/bin/pytest tests/test_tutorial.py::test_doc_size_le_zero_message_matches_real_error -v`
    Input: `Signals(action, size=size)` with `size[0] == 0.0` where
    `action[0] == LONG`. Expected: raises `ValueError` matching
    `size: value <= 0 at index \d+ where an entry is set`, matching the
    doc text. **Mutant verified:** changing the doc text to "value is
    <= 0" (not what the code actually says) makes this test fail.

14. **R2: under `fxbt run`, these are exit 1 (per-run error), not exit 2.**
    `.venv/bin/pytest tests/test_tutorial.py::test_wrong_length_and_size_errors_are_a_per_run_error_exit_1_under_fxbt_run -v`
    Input: a `bad_size` algorithm (as above) run through `fxbt run`.
    Expected: exit code **exactly 1**, summary table stdout contains
    `error` and `value <= 0 at index 5`.

15/16. **R4 (F7): §4/§5 documented output rows match the real CLI,
   byte-for-byte (modulo whitespace).**
   `.venv/bin/pytest tests/test_tutorial.py::test_section4_params_row_matches_doc tests/test_tutorial.py::test_section5_stats_row_matches_doc -v`
   Expected: both pass; the doc's `volume_breakout ...` row and
   `000-volume_breakout-...` row match the real CLI's rows once
   whitespace is normalized. **Mutant verified:** changing the doc's
   `15      -13.0` to `16      -14.0`, or its `window=20,
   volume_factor=1.5` to a different value, makes the corresponding test
   fail (this was the architect's F7 gap — these two specific lines were
   previously unchecked).

## Original test cases (1–8), unchanged this round

All of these still run in `tests/test_tutorial.py`; see
`docs/tasks/t_4ce45cd4/OWNER_GUIDE.md` steps 2–8 for the manual
re-derivation.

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
   Input: `--param "not_a_param=1"` added to the flags-form run, with its
   own fresh `--out` (this test already uses a fresh `tmp_path` per
   test, so it was never affected by the R1 bug — only the *documented*
   command and the new test #9 above were).
   Expected: exit code **exactly 2**, `"unknown parameter"` in stderr,
   and the output directory is never created. Covers architect note (f).

7. **`assert_no_lookahead` accepts the tutorial algorithm as written.**
   `.venv/bin/pytest tests/test_tutorial.py::test_assert_no_lookahead_passes_on_the_tutorial_algorithm -v`
   Expected: pass (no exception) on 500 synthetic H1 candles, seed 0.

8. **`assert_no_lookahead` rejects a real lookahead mutant.**
   `.venv/bin/pytest tests/test_tutorial.py::test_assert_no_lookahead_catches_a_real_lookahead_mutant -v`
   Input: a small inline algorithm that calls `np.roll(sma(...), -1)`
   (deliberately peeks one candle into the future).
   Expected: `pytest.raises(AssertionError, match="lookahead")` — this is
   the test that proves §7 of the tutorial is not a vacuous claim.

## Tester verification file (F10 fix)

`tests/test_t18_tutorial_tester_verification.py` had two trivial issues
fixed this round, nothing else touched:
- The no-op `assert result.returncode is not True` (an `int` is never
  `True`) was dropped from
  `test_list_algos_exit_code_is_exactly_zero_not_just_truthy`.
- The loose `match=r"49.*50|does not match"` in
  `test_wrong_length_signals_raises_value_error_naming_both_lengths` was
  tightened to the exact
  `wrong_length_tester: signals length 49 does not match candles length 50`.
  Run: `.venv/bin/pytest tests/test_t18_tutorial_tester_verification.py -v`
  — expect all **18 passed**.

## Mutants this suite is designed to catch (verified by hand during development)

- **R1 regression** (§8's `--out` collides with §5's `reports/`):
  reverting `docs/TUTORIAL.md`'s `--out reports-bad-param` to
  `--out reports` makes `test_section5_then_section8_commands_run_in_document_order`
  fail (verified: stderr becomes the `--out already exists` message).
- **R2 message drift**: changing the doc's quoted `size: value <= 0 at
  index N where an entry is set` text makes
  `test_doc_size_le_zero_message_matches_real_error` fail (verified).
- **F7 output drift**: changing the doc's `15      -13.0` stats or
  `window=20, volume_factor=1.5` params text makes
  `test_section5_stats_row_matches_doc` / `test_section4_params_row_matches_doc`
  fail (verified both ways).
- **Marker block removed** (e.g. deleting `<!-- tutorial:algo -->` from
  `docs/TUTORIAL.md`): `_extract_block` raises its own `AssertionError`
  naming the missing marker; every test depending on the `algo_code`/
  `config_code` fixtures errors out instead of silently extracting an
  empty string.
- **Algorithm grown past 20 non-blank lines**: verified by padding the
  example's `__init__` with extra assignment lines —
  `test_algo_block_is_at_most_20_non_blank_lines` fails with the exact
  count in the message.
- **Ignoring the subprocess exit code**: every CLI-driving test asserts
  `result.returncode == <exact code>` (0, 1, or 2), never a truthiness
  check like `if result.returncode`, so a regression that returns a
  different nonzero code still fails the assertion rather than passing
  by luck.

## Edge cases / failure paths covered

- Config is YAML-parsed independently of the CLI
  (`test_config_block_is_valid_yaml_and_offline`) and confirmed
  `data.source == "synthetic"` — so this suite can never accidentally
  make a real network call regardless of what the CLI does with it.
- The unknown-parameter run (#6) asserts the output directory was
  **never created** — not just that the exit code was 2 — to rule out a
  regression where the CLI starts writing partial output before failing.
- `test_run_executes_the_tutorial_config` checks the *contents* of
  `run.json` (schema string, `stats.trades >= 1`), not just that the
  file exists, so a regression that writes an empty/malformed report
  still fails this test.
- `test_wrong_length_and_size_errors_are_a_per_run_error_exit_1_under_fxbt_run`
  checks that a `Signals`-validation failure degrades gracefully to a
  per-run error (exit 1) rather than aborting the whole batch (exit 2),
  so a regression that turns this into a config-time check would be
  caught.

## What the tester does NOT need to re-derive

The real CLI output pasted into `docs/TUTORIAL.md` (the `list-algos`
table, the `run` summary line, and both the §5 and §8 error messages)
was captured by actually running the commands during this round's
development, offline, against this exact `volume_breakout.py` and
`cfg.yaml`. You do not need to trust that claim — step 3, 5, 6, and 7 of
`docs/tasks/t_4ce45cd4/OWNER_GUIDE.md` walk you through reproducing it by
hand, and tests #11–16 above compare the doc text to the real CLI output
automatically on every run.
