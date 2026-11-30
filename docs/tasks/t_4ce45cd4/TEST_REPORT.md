# TEST_REPORT — T18 algorithm-authoring tutorial

Card: t_4ce45cd4. Branch: `feat/t18-tutorial`. PR:
https://github.com/jwiens-agent/fx-backtester/pull/21 (draft).
Reviewed at developer head `67e90cd6044280bc4cf9bad2bffbaa728fd650fc`.

## Setup

Fresh venv in the worktree (not the developer's `.venv`):

```bash
cd fx-backtester/.worktrees/t_4ce45cd4
python3 -m venv --clear .venv_tester
.venv_tester/bin/pip install -e ".[dev]"
```

## Full suite at the developer's head

```bash
.venv_tester/bin/pytest -q
-> 1342 passed in 18.94s
.venv_tester/bin/ruff check .
-> All checks passed!
.venv_tester/bin/ruff format --check .
-> 88 files already formatted
```

Matches TEST_HANDOFF.md's claimed count exactly.

## New file added by this review: `tests/test_t18_tutorial_tester_verification.py`

Per the "write the test cases the handoff describes, independently" step,
18 new tests were authored from scratch (own fixtures, own mutants, own
helpers — not imported from the developer's `tests/test_tutorial.py`) to
re-derive the tutorial's claims and architect notes (a)-(k) rather than
re-running the developer's own assertions.

```bash
.venv_tester/bin/pytest -q tests/test_t18_tutorial_tester_verification.py -v
-> 18 passed
```

| Tester test | What it covers | Result |
|---|---|---|
| `test_removing_the_algo_marker_breaks_extraction` | Mutant: delete `<!-- tutorial:algo -->` -> extraction raises `AssertionError`, not a silent empty string | PASS |
| `test_removing_the_config_marker_breaks_extraction` | Same, for the config marker | PASS |
| `test_padding_the_algo_past_20_lines_fails_the_line_count_check` | Independently re-implements the line-count rule and confirms both the mutant (padded to 26 lines) fails it and the real block (16 lines) passes it | PASS |
| `test_algo_uses_fxbt_indicators_and_candles_volume_independently` | Build requirement: uses `fxbt.indicators`, reads `candles.volume`, compiles | PASS |
| `test_list_algos_finds_the_tutorial_algorithm` (via `test_list_algos_exit_code_is_exactly_zero_not_just_truthy`) | `fxbt list-algos` exit code exactly `0`, all 4 algos listed | PASS |
| `test_run_produces_the_documented_trade_count_and_pips` | `fxbt run` on the exact documented config gives exactly 15 trades; CLI table shows `-13.0` (the `:.1f`-formatted display); `run.json["stats"]["total_pips"]` is the unrounded-to-1dp but round(x,6) value `-12.990959` | PASS (see "Unclear/minor notes" below) |
| `test_bad_date_exit_code_is_exactly_2` | Non-ISO date -> exit code exactly `2` (not merely nonzero) | PASS |
| `test_unknown_param_exit_code_is_exactly_2_and_nothing_runs` | Unknown param -> exit code exactly `2`, no `reports/` dir created | PASS |
| `test_sibling_file_import_fails_algos_dir_not_on_syspath` | Architect note (a): a file importing a sibling module fails with `ModuleNotFoundError`/`list-algos` warning, exit 1, builtin table still printed | PASS |
| `test_spread_mapping_without_instrument_or_default_falls_back_to_zero` | Architect note (c): per-algo `spread_pips` mapping missing the instrument/`default` key falls back to `0`, not the top-level `5.0` | PASS |
| `test_duplicate_algorithm_name_exits_2_naming_both_sources` | Architect note (d)/Appendix: duplicate algorithm name -> exit `2`, both source files named in stderr | PASS |
| `test_referencing_a_broken_algorithm_by_name_is_a_config_error_exit_2` | Architect note (d): a *referenced* broken file is a config error (exit 2), vs. an *unreferenced* broken file being only a warning (exit 1, see above) | PASS |
| `test_pip_values_in_run_json_are_rounded_to_6_decimals` | Architect note (g): `entry_price`/`exit_price`/`pips`/`gross_pips`/`net_pips` in `run.json["trades"]` are all `round(x, 6)` | PASS |
| `test_wrong_length_signals_raises_value_error_naming_both_lengths` | §8 "wrong length" mistake, re-derived with an independent algorithm class (not importing the developer's) | PASS |
| `test_non_positive_size_at_entry_raises_value_error` | §8 "sizes <= 0" mistake, zero case | PASS |
| `test_non_finite_size_at_entry_raises_value_error` | §8 "sizes <= 0 or non-finite" mistake, NaN case | PASS |
| `test_assert_no_lookahead_catches_an_independent_lookahead_mutant` | §7/§8: mutates the *real* extracted `volume_breakout` source (not an unrelated toy class) by rolling `avg_close` forward, confirms `assert_no_lookahead` raises `AssertionError` matching `"lookahead"` | PASS |
| `test_assert_no_lookahead_passes_on_the_real_tutorial_algorithm` | §7: the real, unmutated algorithm passes `assert_no_lookahead` | PASS |

## Manual, from-scratch walkthrough of docs/TUTORIAL.md (real CLI, no venv shortcuts)

Followed the tutorial exactly as a new owner would, in throwaway directories
(`/tmp/t18owner*`), against the fresh `.venv_tester` CLI (`fxbt` entry point):

1. **Pasted the §3 code block** into `algos/volume_breakout.py`.
   `grep -cv '^\s*$' algos/volume_breakout.py` -> **16** (matches the
   tutorial's claim exactly).
2. **`fxbt list-algos --algos-dir algos`** -> real output:
   ```
   NAME             SOURCE                    PARAMS                                                                                                       DOC
   donchian_atr     builtin                   period=20, atr_period=14, target_atr=None, min_size=0.25, max_size=3.0, volume_period=20, volume_factor=1.0  Donchian channel breakout, ATR-scaled size, volume-confirmed entries.
   rsi_reversion    builtin                   period=14, oversold=30, overbought=70, midline=50                                                            Long when RSI is oversold, short when overbought, exit at the midline.
   sma_cross        builtin                   fast=10, slow=30                                                                                             Long on a fast/slow SMA golden cross, short on a death cross.
   volume_breakout  algos/volume_breakout.py  window=20, volume_factor=1.5                                                                                 Long when price and volume both break out above their recent average.
   ```
   exit code: 0. Identical to docs/TUTORIAL.md §4, byte for byte.
3. **Pasted the §5 YAML config** into `cfg.yaml`, ran
   `fxbt run cfg.yaml --algos-dir algos --out reports` -> real output:
   ```
   reports
   RUN_ID                                            STATUS  TRADES  TOTAL_PIPS  ERROR
   000-volume_breakout-EUR_USD-H1-20240101-20240201  ok      15      -13.0
   ```
   exit code: 0. Identical to docs/TUTORIAL.md §5.
4. **Date mistake**: `fxbt run --algo volume_breakout --algos-dir algos -i EUR_USD -g H1 --from "2024-1-5" --to "2024-02-01" --synthetic --out reports`
   -> `fxbt run: ranges[0].from: cannot parse '2024-1-5' as a UTC date/datetime`,
   exit code 2. Identical to docs/TUTORIAL.md §5.
5. **Param mistake**: `fxbt run --algo volume_breakout --algos-dir algos --param "not_a_param=1" -i EUR_USD -g H1 --from 2024-01-01 --to 2024-02-01 --synthetic --out reports`
   -> `fxbt run: algorithms[0].params.not_a_param: unknown parameter for volume_breakout (valid: volume_factor, window)`,
   exit code 2. Identical to docs/TUTORIAL.md §8.
6. **§7 `assert_no_lookahead`**: ran the exact algorithm against
   `synthetic_candles(500, seed=0)` directly — passes (no exception).
   A hand-mutated copy (`avg_close = np.roll(sma(...), -1)`) raises:
   `AssertionError: volume_breakout: lookahead detected in action at index 124 for cut=125 (prefix gave 0, full series gave 2)`
   — matches the error-message shape documented in §8 ("names the
   algorithm, the cut, and the first differing index").
7. **Architect note (a)**, independently: a file importing a sibling
   module (`from helper import VALUE`) in `algos/` -> `fxbt list-algos`
   prints `fxbt list-algos: algos/needs_sibling.py: No module named
   'helper'`, still prints the builtin table, exits 1.
8. **Architect note (c)**, independently: a per-algo `spread_pips`
   mapping with only `GBP_USD` (not `EUR_USD` or `default`) under a
   top-level `spread_pips: 5.0` -> every trade's `spread_cost_pips` in
   `run.json` is `0.0`, not derived from `5.0`.
9. **Architect note (d)**, independently: two files both defining
   `name = "volume_breakout"` -> `fxbt list-algos` exits 2 with
   `fxbt list-algos: duplicate algorithm name 'volume_breakout': already
   registered from 'algos/dup.py' and also found in 'algos/dup2.py'`.
   An *unreferenced* broken file (`algos/broken.py`, invalid syntax)
   alongside a working one -> `list-algos` still prints the builtin +
   `volume_breakout` rows, prints
   `fxbt list-algos: algos/broken.py: invalid syntax (broken.py, line 1)`
   to stderr, exits **1**. *Referencing* that same broken file by name in
   a config -> `fxbt run: algorithms[0].name: algorithm 'broken' failed
   to import from algos/broken.py: invalid syntax (broken.py, line 1)`,
   exit **2**, no `reports/` created.
10. **Wrong length / non-finite or non-positive size (§8)**, independently,
    against `fxbt.algorithm.compute_signals` directly (not the developer's
    helpers): a 49-long signals array against 50 candles ->
    `ValueError: wrong_length_tester: signals length 49 does not match
    candles length 50`; size `0.0` or `nan` at an entry index -> `ValueError`
    in both cases.
11. Confirmed `round(x, 6)` in the source (`src/fxbt/report/fmt.py`,
    `src/fxbt/stats.py`) backs architect note (g), and that `batch.py`'s
    `_resolve_spread`/instantiate-before-any-run-starts logic backs notes
    (c) and (f).

All of the above reproduce the manual steps in
`docs/tasks/t_4ce45cd4/OWNER_GUIDE.md` and every claim in
`docs/TUTORIAL.md`; no command produced output other than what the
tutorial documents.

## Acceptance-criteria coverage (docs/PLAN.md §8 T18, SPEC AC4)

| Acceptance criterion | Covered by |
|---|---|
| Contract: vectorized `signals()` and per-candle `on_candle()` forms documented | TUTORIAL.md §1 (prose; no runnable test needed for a prose contract description, but `test_algo_block_defines_a_signals_or_on_candle_algorithm` (dev) checks the example itself uses one) |
| No-lookahead rule + fill-at-next-open documented and enforced | TUTORIAL.md §2 + `test_assert_no_lookahead_*` (dev, 2 tests) + `test_assert_no_lookahead_catches_an_independent_lookahead_mutant`, `test_assert_no_lookahead_passes_on_the_real_tutorial_algorithm` (tester) |
| Complete example <= 20 non-blank lines, marked `tutorial:algo`, uses `fxbt.indicators` + `candles.volume` | `test_algo_block_is_at_most_20_non_blank_lines`, `test_algo_block_uses_an_fxbt_indicator`, `test_algo_block_uses_candles_volume` (dev) + `test_padding_the_algo_past_20_lines_fails_the_line_count_check`, `test_algo_uses_fxbt_indicators_and_candles_volume_independently` (tester) |
| Parameters documented | TUTORIAL.md §3 "Parameters"; `window=20, volume_factor=1.5` verified live via `list-algos` (manual + `test_list_algos_exit_code_is_exactly_zero_not_just_truthy`) |
| Saving to `algos/` documented | TUTORIAL.md §3 "Saving it" |
| `fxbt list-algos` documented and works | `test_list_algos_finds_the_tutorial_algorithm` (dev) + tester's manual run + `test_list_algos_exit_code_is_exactly_zero_not_just_truthy` |
| `fxbt run` with synthetic config marked `tutorial:config`, works | `test_config_block_is_valid_yaml_and_offline`, `test_run_executes_the_tutorial_config` (dev) + tester's manual run + `test_run_produces_the_documented_trade_count_and_pips` |
| Reading the reports documented | TUTORIAL.md §6; `run.json`/`trades.csv`/`equity.csv`/`report.html` existence checked by dev test; pip-rounding claim checked independently by `test_pip_values_in_run_json_are_rounded_to_6_decimals` |
| `assert_no_lookahead` documented and demonstrated | See no-lookahead row above |
| Common mistakes: lookahead, wrong length, sizes <= 0 | Lookahead: see above. Wrong length / sizes <= 0: TUTORIAL.md §8 + `test_wrong_length_signals_raises_value_error_naming_both_lengths`, `test_non_positive_size_at_entry_raises_value_error`, `test_non_finite_size_at_entry_raises_value_error` (tester, independent of dev's own test file) |
| Marker blocks exist, extraction fails loudly if removed | `test_algo_block_is_valid_python`, `test_config_block_is_valid_yaml_and_offline` (dev) + `test_removing_the_algo_marker_breaks_extraction`, `test_removing_the_config_marker_breaks_extraction` (tester) |
| Architect notes (a)-(k) stated correctly and match real behavior | (a) sibling imports, (c) spread fallback, (d) duplicate/broken-file exit codes, (g) pip rounding all independently reproduced above and/or in the new test file; (b), (e), (f), (h), (i), (j), (k) verified by reading TUTORIAL.md prose against the dev tests and this review's manual CLI runs (date rejection = (b); exit codes 0/1/2 only = (e); param-before-run = (f); the tutorial's explicit "OANDA tick volume, not traded units" line = (h); the explicit safety-note blockquote at the top of the file = (i); "position size is only a multiplier on pips... fill at next open... one position at a time" in §2/§6 = (j); length/size rules = (k)) |

No criterion from docs/PLAN.md §8 T18's Build/Acceptance list was left
uncovered.

## Scope / frozen-file check

```bash
git diff origin/main...HEAD --stat
```

-> `docs/TUTORIAL.md` (new), `docs/tasks/t_4ce45cd4/OWNER_GUIDE.md` (new),
`docs/tasks/t_4ce45cd4/TEST_HANDOFF.md` (new), `tests/test_tutorial.py`
(new). This review adds only `tests/test_t18_tutorial_tester_verification.py`
and this file (`docs/tasks/t_4ce45cd4/TEST_REPORT.md`). Confirmed
`docs/PLAN.md`, `README.md`, `scripts/smoke_test.py`, and every file under
`src/` are untouched by this branch (`git diff origin/main...HEAD --stat --
docs/PLAN.md README.md scripts/smoke_test.py src/` is empty).

## Full suite after adding the tester's test file

```bash
.venv_tester/bin/pytest -q
-> 1360 passed in 23.58s   (1342 original + 18 new tester tests)
.venv_tester/bin/ruff check .
-> All checks passed!
.venv_tester/bin/ruff format --check .
-> 89 files already formatted
```

(One formatting pass was needed on the new test file for two over-length
lines — `ruff format` applied it; both `ruff check` and `ruff format
--check` are clean at the final head below.)

## CI

Exact-head CI at the developer's handoff head
(`67e90cd6044280bc4cf9bad2bffbaa728fd650fc`, run `46531857704`): **all four
jobs (`lint`, `test (3.13)`, `test (3.11)`, `ci`) report `failure`/
`cancelled`, completing in 2-3 seconds with zero steps logged** —
confirmed via:

```bash
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=67e90cd6044280bc4cf9bad2bffbaa728fd650fc"
gh api "repos/jwiens-agent/fx-backtester/actions/runs/46531857704/jobs"
```

Independently verified the developer's "org-wide outage, not a real test
failure" claim by listing the repo's 15 most recent workflow runs across
*every* branch:

```bash
gh api "repos/jwiens-agent/fx-backtester/actions/runs?per_page=15"
```

Result: the last real green run was `#95` (`feat/t19-smoke`, 22:38:57Z,
`success`). Every run since (`#96`-`#102`, spanning both `feat/t18-tutorial`
*and* `feat/t19-smoke` — two unrelated branches worked on by different
cards) is `failure`, each completing in 2-3 seconds with 0 steps per job —
the same zero-steps/instant-failure signature on every branch, not just
this one. This confirms the pattern is external to this change (a runner/
dispatch outage), not a real test regression introduced by T18.

**Update after retrigger:** the maintainer confirmed the real cause was
the private-repo Actions usage quota, not an outage, and made the repo
public (`gh repo view jwiens-agent/fx-backtester --json visibility` ->
`PUBLIC`). An empty commit was pushed on top of `ae66d545`
(`ci: retrigger after repo went public`), landing at new exact head
`6a7e148d7ca67aa946606b0526a00818297f4896`. CI was watched live via
`gh pr checks 21 --watch` and confirmed via:

```bash
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=6a7e148d7ca67aa946606b0526a00818297f4896" \
  -q '.workflow_runs[] | {name, status, conclusion, head_sha}'
# -> {"conclusion":"success","head_sha":"6a7e148d7ca67aa946606b0526a00818297f4896","name":"CI","status":"completed"}

gh api "repos/jwiens-agent/fx-backtester/actions/runs/46537466048/jobs" -q '.jobs[] | {name, conclusion}'
# -> lint: success, test (3.13): success, test (3.11): success, ci: success
```

All four required jobs (`lint`, `test (3.11)`, `test (3.13)`, `ci`) are
**green on the exact PR head** (`headRefOid` == `6a7e148d7ca67aa946606b0526a00818297f4896`,
confirmed via `gh pr view 21 --json headRefOid`). CI is no longer a
blocker.

## Issues found

None. No logic defects in `docs/TUTORIAL.md` or `tests/test_tutorial.py`.
Every documented command was run for real (not pasted from the developer's
claim) and matched exactly. No vacuous asserts (`or True`-style, bare
truthiness on exit codes) found in either the developer's test file or
this review's new one.

## Unclear / minor notes for the next reviewer

- The tutorial's §5 "`TOTAL_PIPS -13.0`" is the CLI summary table's
  `:.1f`-formatted display of a stat whose full precision (round-to-6)
  value is `-12.990959` (`src/fxbt/commands/run.py::_format_summary_table`
  uses `f"{row['total_pips']:.1f}"`). This is correct behavior, not a
  tutorial error — the tutorial never claims `run.json`'s raw value is
  exactly `-13.0` — but it is easy to misread at a glance; worth a one-line
  clarification in a future pass if the architect wants one. This is a
  non-blocking documentation nit, not a defect.
- CI was initially blocked by what both the developer and this review
  independently confirmed was a zero-step dispatch failure (every recent
  branch since 22:38:57Z run #95). The maintainer identified the true
  cause as the private-repo Actions usage quota and made the repo public.
  After pushing an empty retrigger commit on top of this review's
  verification commit (new exact head
  `6a7e148d7ca67aa946606b0526a00818297f4896`), all four required jobs
  (`lint`, `test (3.11)`, `test (3.13)`, `ci`) ran for real and passed —
  confirmed via `gh pr checks 21 --watch` and `gh api
  "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=6a7e148d7ca67aa946606b0526a00818297f4896"`.
  CI is green on the exact PR head; no further CI follow-up is needed.
