# TEST_REPORT — T3 correction round 1, tester verification (card t_5594edf4)

**Branch:** `feat/t3-signals-algorithm` (via worktree `wt/t_5594edf4`)
**Head verified:** `3fad9e5950c13e55d7c3c031991f08658522b74c`
**PR:** https://github.com/jwiens-agent/fx-backtester/pull/5

## Setup

```
cd .worktrees/t_5594edf4
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Result: `ruff check` → "All checks passed!"; `ruff format --check` → "33
files already formatted" (32 + this report's sibling test file); base
suite `pytest -q` → **393 passed**, matching the handoff's claimed
count, before adding my own test file.

## Scope / frozen-file check

`git diff main --stat` touches only: `docs/tasks/t_5594edf4/*`,
`docs/tasks/t_ca97aa12/{OWNER_GUIDE,TEST_HANDOFF}.md`,
`src/fxbt/{algorithm,signals,testing}.py`,
`tests/test_{algorithm,signals,testing,t3_tester_verification}.py`.
None of the frozen paths (`docs/PLAN.md`, `SPEC.md`,
`src/fxbt/__init__.py`, `cli.py`, `__main__.py`, `commands/`,
`tests/conftest.py`, `pyproject.toml`, `.github`, `README.md`) appear.
**Pass.**

`git diff 1a532d8 3fad9e5 -- src/fxbt/testing.py` and `-- src/fxbt/algorithm.py`
were read in full; the committed fix matches the architect's required
B1/M1/D2/D3/m2 changes, line for line (see "Independent code read"
below).

## New tests written for this round (independent verification)

File: `tests/test_t3_correction_round1_tester_verification.py` (15
tests, new this round; added by the tester, not copied from the
developer's own `tests/test_algorithm.py` / `tests/test_testing.py`
additions — different algorithm shapes/names throughout, so a fix
that happens to satisfy only the developer's exact test fixtures
would still be caught here).

| # | Test | Covers | Result |
|---|---|---|---|
| 1 | `test_assert_no_lookahead_passes_for_independent_warmup_algo` | B1(a): NaN size during a non-entry warm-up must pass, on an independent mean-reversion algo | PASS |
| 2 | `test_assert_no_lookahead_still_catches_entry_size_cheating` | B1(c): size lookahead *at* an entry is still caught (non-vacuousness) | PASS |
| 3-7 | `test_on_candle_adapter_rejects_bad_values_independently[*]` (5 cases: float action, numpy-float action, bool size, negative entry size, out-of-range action) | M1: type/value validation, independent value set from the developer's 12-case table | PASS (5/5) |
| 8 | `test_on_candle_adapter_does_not_silently_coerce_float_to_long` | M1 core symptom: `1.5` must not silently become LONG | PASS |
| 9 | `test_on_candle_adapter_accepts_well_formed_values` | M1 "must accept" path | PASS |
| 10-11 | `test_default_name_snake_cases_acronyms_not_in_dev_table[*]` (`NYSEOpenGap`→`nyse_open_gap`, `ATRBreakout`→`atr_breakout`) | D2: acronym regex, cases outside the developer's 5-case table | PASS (2/2) |
| 12 | `test_bare_subclass_independent_instance_raises_named_type_error` | m2: bare subclass raises `TypeError` naming the algo | PASS |
| 13 | `test_revalidation_catches_negative_entry_size_set_after_from_masks` | D3/m3: mutation via `Signals.from_masks` + post-construction size mutation, not covered by the developer's direct-constructor mutation tests | PASS |
| 14 | `test_revalidation_catches_out_of_range_action_independent_case` | D3/m3: `action[0] = 5` mutation, independent construction path | PASS |
| 15 | `test_on_candle_matches_vectorized_breakout_on_200_candles_independent` | Parity AC, independent causal rule (rolling breakout, not the developer's trailing z-score) on 200 candles, with LONG/SHORT/size!=1 present | PASS |

Command: `.venv/bin/pytest -q tests/test_t3_correction_round1_tester_verification.py -v`
→ **15 passed**.

## Non-vacuousness (mutant kills), run directly against the committed code

1. **B1 mutant** — in `src/fxbt/testing.py`, changed
   `mismatch = entry_mask & (prefix_size != expected_size)` to
   `mismatch = prefix_size != expected_size` (drop the entry gate).
   - Developer's `tests/test_testing.py`: `test_assert_no_lookahead_passes_with_nan_size_during_warmup`
     and `test_assert_no_lookahead_passes_with_on_candle_close_and_nan_size`
     → **FAIL** (as expected); `test_assert_no_lookahead_still_detects_size_lookahead_at_entries`
     → still passes (every candle there is an entry, so it never needed the gate).
   - My `test_assert_no_lookahead_passes_for_independent_warmup_algo`
     → **FAIL** (as expected, confirming it is not vacuous);
     `test_assert_no_lookahead_still_catches_entry_size_cheating` →
     still passes.
   - Reverted (`git checkout -- src/fxbt/testing.py`); full suite
     re-confirmed at 408 passed, `git status --short` clean of app-code
     changes afterward.
2. **M1 mutant** — in `src/fxbt/algorithm.py`, removed the two
   validation-call lines in `_normalize_on_candle_result`
   (`action = _validate_on_candle_action(...)` /
   `size = _validate_on_candle_size(...)`), returning the raw values.
   - Developer's `test_on_candle_invalid_return_values_raise_naming_algo_and_index`
     → all **12/12 cases FAIL** with "DID NOT RAISE" (as expected).
   - Reverted (`git checkout -- src/fxbt/algorithm.py`); full suite
     re-confirmed clean.

Both mutant kills match the handoff's own claims exactly.

## Independent code read (Artifact lens — this is review round 1 on this
card, per the architect's required-change list)

Read `git diff 1a532d8 3fad9e5 -- src/fxbt/testing.py` and
`-- src/fxbt/algorithm.py` cold, before re-reading the handoff:

- **B1** (`testing.py`): size comparison now gated by
  `entry_mask = np.isin(expected_action, (Signals.LONG, Signals.SHORT))`,
  applied only at indices where the already-matched `expected_action`
  is LONG/SHORT. Matches the architect's D1 instruction exactly.
- **M1** (`algorithm.py`): `_validate_on_candle_action` /
  `_validate_on_candle_size` added, called from
  `_normalize_on_candle_result` before the normalized `(action, size)`
  pair is returned; messages include `{name}` and `index {i}` in every
  raise. Rejects `bool`/`np.bool_` explicitly (not just via dtype
  checks), matches the architect's type/value split (`TypeError` for
  type, `ValueError` for value) and the accept list (`np.int8(1)`,
  `(SHORT, 2)`).
- **D3/m3** (`algorithm.py`): `_revalidate_signals` added, called in
  `compute_signals` on every result (`signals()` or adapter-built)
  before the length check; checks dtype, 1-D shape, valid action
  values, size length, and entry-size finiteness/positivity — matches
  all four required checks.
- **D2** (`algorithm.py`): two-pass regex
  (`_ACRONYM_BOUNDARY_RE` then `_CAMEL_BOUNDARY_RE`) replacing the
  single-pass `_CAMEL_BOUNDARY_RE`; matches the architect's exact
  regex pair.
- **m2** (`algorithm.py`): `_has_own_on_candle` added, used in
  `compute_signals` in place of a bare `callable(on_candle_fn)` check;
  treats `type(algo).on_candle is Algorithm.on_candle` as absent.
  Matches the architect's instruction.

No discrepancy found between the diff and the handoff's narrative.

## Acceptance-criteria / required-change coverage

| Item | Covered by | Status |
|---|---|---|
| B1 (NaN size at non-entries passes; entry lookahead still fails) | dev tests (3) + tester tests #1-2 | **Covered, PASS** |
| M1 (on_candle validates type/value, names algo+index; accepts valid cases) | dev tests (12+2) + tester tests #3-9 | **Covered, PASS** |
| D3/m3 (compute_signals revalidates a mutated Signals) | dev tests (6) + tester tests #13-14 | **Covered, PASS** |
| D2 (two-pass snake_case acronym table) | dev test (5 cases) + tester tests #10-11 | **Covered, PASS** |
| m2 (bare subclass raises TypeError naming algo) | dev test + tester test #12 | **Covered, PASS** |
| Parity (on_candle vs vectorized, data-dependent, ≥200 candles) | dev test (250 candles) + tester test #15 (200 candles, independent rule) | **Covered, PASS** |
| Docs: counts in PR body/OWNER_GUIDE/handoff match the new head | **NOT fully done — see Finding below** | **Partially covered — FAIL** |

## Finding: PR body still shows the stale test count

The architect's required-change item 7 says: *"Docs: make the test
count in the PR body, OWNER_GUIDE and handoff match the new head."*

`docs/tasks/t_ca97aa12/OWNER_GUIDE.md` and
`docs/tasks/t_ca97aa12/TEST_HANDOFF.md` **were** updated in this round
(both now say 393, confirmed by `grep -n "393\|352\|363"` on both
files — see commands below).

The **PR body itself** (the GitHub pull request description, fetched
live with `gh pr view 5 --json body -q '.body'`, not the on-disk
file) still reads, on its line 36:

```
You should see `352 passed` and no errors. There's no visible CLI
```

352 is the test count from *before* even the T3-tester-verification
commit (`1a532d8`), let alone this correction round (393). This is one
of the seven items the architect explicitly listed as required, not
non-blocking, so I am treating it as an uncovered/failed criterion
rather than a doc nit.

Commands run:
```
gh pr view 5 --json body -q '.body' > /tmp/pr_body.txt
grep -n "352\|363\|393" /tmp/pr_body.txt
# -> 36:You should see `352 passed` and no errors. There's no visible CLI
grep -n "393\|352\|363" docs/tasks/t_ca97aa12/OWNER_GUIDE.md docs/tasks/t_ca97aa12/TEST_HANDOFF.md \
  docs/tasks/t_5594edf4/OWNER_GUIDE.md docs/tasks/t_5594edf4/TEST_HANDOFF.md
# -> all four files already say 393
```

## CI

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=3fad9e5950c13e55d7c3c031991f08658522b74c" \
  -q '.workflow_runs[] | {id, name, status, conclusion}'
# -> run 46405935231, CI, completed, success
gh api repos/jwiens-agent/fx-backtester/actions/runs/46405935231/jobs -q '.jobs[] | {name, status, conclusion}'
# -> lint: success, test (3.11): success, test (3.13): success, ci: success
```
All 4 jobs green on the exact PR head.

## Full suite (after adding the tester test file)

```
.venv/bin/pytest -q
```
Result: **408 passed**, 0 failed, 0 errors, 0 skipped (393 existing +
15 new tester tests). `ruff check .` → "All checks passed!".
`ruff format --check .` → "33 files already formatted".

## Handoff accuracy

The `TEST_HANDOFF.md` for this round was accurate and reproduced
exactly as written: the setup commands, the 393-passed count, the file
scope, both mutant-kill recipes, and the per-item change descriptions
all matched what I found reading the diff and running the suite
independently. The one gap is the PR-body doc item noted above, which
the handoff itself does not claim to have done (it only lists the two
`docs/tasks/t_ca97aa12/*` files as refreshed, not the PR body).

## Verdict

**Request changes.** Code (B1, M1, D2, D3/m3, m2, parity) is correct,
fully tested (by both the developer and independently by the tester),
non-vacuous under the documented mutants, and CI is green on the exact
head. The one outstanding item is required-change #7 from the
architect's decision: the PR body's test count (line 36, "352
passed") was not updated to 393 (or whatever the final count becomes
after this round's tests land). This is a one-line `gh pr edit`
fix and does not require touching any code or existing tests.
