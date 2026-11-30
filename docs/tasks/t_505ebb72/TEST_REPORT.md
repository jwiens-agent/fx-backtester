# TEST_REPORT — T6 correction round 1 (card t_505ebb72)

Verified at commit `312d8abf50bc0af5620eb000b28fcdb20877df5b` on
`feat/t6-indicators` (PR #11), which is also this worktree's HEAD.

## Commands run

```
cd fx-backtester (worktree at .worktrees/t_505ebb72)
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
.venv/bin/pytest -q tests/test_indicators.py
.venv/bin/pytest -q tests/test_t6_correction_round1_tester_verification.py
git diff a1f9d72..312d8ab --name-only | grep -E "^docs/PLAN.md$|^SPEC.md$|^src/fxbt/stats.py$|^src/fxbt/cli.py$|__main__.py|^src/fxbt/commands/|^tests/conftest.py$|^pyproject.toml$|^\.github/|^README.md$"
git diff --stat origin/main...feat/t6-indicators
gh api repos/jwiens-agent/fx-backtester/actions/runs/46440649180/jobs
gh pr view 11 --json headRefOid,body
```

## Test cases (new, in `tests/test_t6_correction_round1_tester_verification.py`)

Written independently from the architect's decision comment
(PR #11#issuecomment-7281361070), not copied from the developer's own
`tests/test_indicators.py` additions, using different inputs/assertions
to avoid correlated blind spots.

| Case | Result |
|---|---|
| `test_rsi_single_nan_at_start_poisons_everything` | PASS |
| `test_rsi_nan_delta_gives_nan_gain_and_nan_loss_not_just_one_side` | PASS |
| `test_rsi_nan_propagation_does_not_restart_warmup` | PASS |
| `test_rsi_finite_input_bit_identical_to_naive_wilder_reference` | PASS |
| `test_rsi_nan_crossing_a_different_chunk_boundary_than_developer_test` (k=256, k=513) | PASS |
| `test_rsi_mutant_revert_of_r1_is_caught_by_direct_recompute_check` | PASS |
| `test_module_docstring_documents_nan_input_policy` | PASS |
| `test_module_docstring_no_longer_claims_every_function_is_float64` | PASS |
| `test_cross_functions_actually_return_bool_dtype` | PASS |
| `test_rsi_hand_computed_case_unchanged_by_the_nan_fix` | PASS |

One iteration note: the first draft of
`test_rsi_nan_delta_gives_nan_gain_and_nan_loss_not_just_one_side` used
`n=1`, which is a degenerate Wilder case (the recursive weight on the
prior average is `(n-1)/n = 0`, so the carry never actually depends on
the seed). That made the test fail for a reason unrelated to R1 (not a
product defect — `n=1`'s `avg = x` formula is correct and matches the
architect's `rsi(x, 1)` reference nowhere in the PLAN as a required
case). Rewrote it with `n=2` so the recursive carry is actually
exercised; it then passes and still independently pins R1.

`10 passed in 0.08s` for this file alone.

## Mutant check (R2 requirement: must fail on pre-fix code)

Reverted the R1 fix in-place with the `patch` tool (removed the
`nan_delta = np.isnan(delta)` mask and the two `np.where(nan_delta, ...)`
overwrites in `rsi`, restoring the pre-round
`gain = np.where(delta > 0, delta, 0.0)` / `loss = np.where(delta < 0,
-delta, 0.0)` zero-fill), then ran:

```
.venv/bin/pytest -q tests/test_indicators.py -k nan
```

Result: **4 failed, 26 passed** — the same four developer-added R2
tests (`test_rsi_propagates_nan_through_chained_sma`,
`test_rsi_all_nan_input_is_all_nan`,
`test_rsi_nan_in_middle_is_nan_from_there_onward_and_unchanged_before`,
`test_rsi_nan_beyond_chunk_boundary_propagates`) failed exactly as the
handoff claimed, including the one that crosses the 256-value
`_WILDER_CHUNK` boundary. Reverted the mutant (`git checkout --
src/fxbt/indicators.py`) and re-ran the full suite: back to 817/817
(then 827/827 once my own test file is included) passing, lint/format
clean. No `or True` or other vacuous assertions found in the new or
existing test files touched this round.

## Acceptance-criteria coverage

| Criterion | Covered by | Status |
|---|---|---|
| R1: rsi propagates NaN (gain AND loss NaN on NaN delta, no leading-NaN skip, no warm-up restart, finite bit-identical) | `tests/test_indicators.py` (developer, 4 tests) + `tests/test_t6_correction_round1_tester_verification.py` (tester, 6 tests incl. independent naive-Wilder bit-identical check and a no-restart probe) | PASS |
| R2: tests pinning R1, including a NaN beyond the 256-chunk boundary, failing on pre-fix code | `test_rsi_nan_beyond_chunk_boundary_propagates` (developer, k=300) + `test_rsi_nan_crossing_a_different_chunk_boundary_than_developer_test` (tester, k=256 and k=513); mutant-revert re-run above confirms failure on pre-fix code | PASS |
| R3: module docstring documents NaN-input policy; fixes float64 sentence (cross_* return bool) | Read the docstring diff directly (module docstring now states the policy for window functions / rsi+atr / cross_*, and documents cross_* as bool, not float64) + `test_module_docstring_documents_nan_input_policy`, `test_module_docstring_no_longer_claims_every_function_is_float64`, `test_cross_functions_actually_return_bool_dtype` | PASS |
| R4: refresh `docs/tasks/t_3dd41750/OWNER_GUIDE.md` and PR #11 body (counts, 7-file list, CI) at final head | Read both files directly; `817`/`97` counts and the 7-file list in the OWNER_GUIDE and PR body match `git diff --stat origin/main...feat/t6-indicators` exactly (confirmed independently); CI section correctly points at `gh pr checks 11` | PASS |
| F1: cross_* tie boundaries | Developer tests (4 cases) — read directly, logic confirmed correct by hand | PASS (test hardening, non-blocking per architect, included) |
| F2: `n == len(x)` boundary cases | Developer tests (5 cases) — read directly | PASS |
| F3: `match=` on window validation, parametrized over all 6 functions | Developer tests (24 parametrized cases) — read directly | PASS |
| F4: `fxbt.__getattr__` "indicators" branch coverage | Developer test in `tests/test_public_api_lazy.py` — read directly | PASS |
| Frozen files unchanged (`docs/PLAN.md`, `SPEC.md`, `stats.py`/T5 files, `cli.py`, `__main__.py`, `commands/`, `tests/conftest.py`, `pyproject.toml`, `.github`, `README.md`) | `git diff a1f9d72..312d8ab --name-only` grep for frozen paths — empty result | PASS |
| CI green on exact head (lint, test (3.11), test (3.13), ci) | `gh api repos/jwiens-agent/fx-backtester/actions/runs/46440649180/jobs` — all 4 jobs `success` on `head_sha = 312d8abf50bc0af5620eb000b28fcdb20877df5b`, which matches this worktree's current HEAD | PASS |

No acceptance criterion from the card body or the architect's decision
is uncovered.

## Full suite result

```
.venv/bin/pytest -q
```

`827 passed, 0 failed, 0 skipped` (817 pre-existing + this report's 10
new independent tester-verification tests). `ruff check .` → "All
checks passed!"; `ruff format --check .` → "55 files already
formatted".

## CI (exact head)

`gh api repos/jwiens-agent/fx-backtester/actions/runs/46440649180/jobs`
on `head_sha = 312d8abf50bc0af5620eb000b28fcdb20877df5b`:

| Job | Conclusion |
|---|---|
| lint | success |
| test (3.11) | success |
| test (3.13) | success |
| ci | success |

This SHA is this worktree's exact current `HEAD` — no commits landed
on `feat/t6-indicators` after the one I tested.

## Anything unclear or wrong in the handoff

Nothing. `TEST_HANDOFF.md`'s setup commands, expected counts (817 full
suite / 97 for `tests/test_indicators.py`), and the described mutant
check all reproduced exactly. The only wrinkle was in my own
first-draft test (the `n=1` degenerate case noted above), not in
anything the developer wrote or claimed.
