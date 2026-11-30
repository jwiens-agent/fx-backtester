# TEST_REPORT — T3: signals and the Algorithm contract (card t_ca97aa12)

Reviewer: tester. PR: https://github.com/jwiens-agent/fx-backtester/pull/5
(draft, OPEN). Developer head commit: `6d74564f31c4ce0df4613d7cfbe0025e1c0ee99f`
on branch `feat/t3-signals-algorithm`, based on `main` at `96ca860` (T1+T2).
Review lens: round 1 → **Artifact** (cold read of the diff against
PLAN.md §3.4/§8 T3, before trusting the handoff narrative), backed by
actual execution (venv install, lint, full suite, two mutation probes)
rather than a read-only review.

## Setup

```
cd .worktrees/t_ca97aa12
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Result: `ruff check` → "All checks passed!"; `ruff format --check` →
"31 files already formatted"; `pytest -q` → **352 passed** (0 failed, 0
errors, 0 skipped), matching the handoff's claim exactly.

`git diff main --stat` confirms the diff touches only: `src/fxbt/signals.py`,
`src/fxbt/algorithm.py`, `src/fxbt/testing.py`, `tests/test_signals.py`,
`tests/test_algorithm.py`, `tests/test_testing.py`, and
`docs/tasks/t_ca97aa12/{TEST_HANDOFF,OWNER_GUIDE}.md`. No frozen file
(`src/fxbt/__init__.py`, `cli.py`, `__main__.py`, `commands/`,
`tests/conftest.py`, `pyproject.toml`, `.github`, `README.md`,
`docs/PLAN.md`) was touched. 8 files changed, 1078 insertions, 0 deletions.

## Developer's test cases — verified by reading and executing them

Read `src/fxbt/signals.py`, `algorithm.py`, `testing.py` cold, then the
three new test files (`tests/test_signals.py` — 31 tests,
`tests/test_algorithm.py` — 13 tests, `tests/test_testing.py` — 8 tests).
Each asserts a real behavioral property (exact action/size arrays, the
raised exception type, the message content naming the field/index/algo),
not a vacuous truth or a snapshot of a constant. All 52 pass.

### Mutation probes (non-vacuousness check), run and reverted

1. **Removed the `size` comparison from `assert_no_lookahead`** (patched
   `src/fxbt/testing.py`, ran `pytest -q tests/test_testing.py`, then
   `git checkout -- src/fxbt/testing.py`):
   `test_assert_no_lookahead_detects_size_lookahead` **failed** as
   expected ("DID NOT RAISE AssertionError") — proves that test is not
   vacuous. 7 other tests in the file still passed. File confirmed
   reverted (`git status --short` clean) before continuing.
2. **Disabled the `n - 2` cut** in `_default_cuts` (same patch/run/revert
   pattern): `test_default_cuts_are_at_25_50_75_percent_and_n_minus_2`
   **failed** as expected (`[25, 50, 75] != [25, 50, 75, 98]`) — proves
   that test is not vacuous either. File confirmed reverted again.

No application code was left modified; both mutations were reverted with
`git checkout --` immediately after the probe and `git status --short`
was empty before moving on.

## Independent tester test cases (new, added by this review)

Added `tests/test_t3_tester_verification.py` (11 tests), written
independently of the developer's files to cover combinations and edge
cases their suite didn't already exercise:

1. `test_from_masks_integer_mask_rejected_even_though_01_valued` — a
   0/1-valued `int64` mask (not `bool`) is still rejected, so a caller
   passing a numeric array by mistake gets a clear error instead of
   silent truthy-coercion.
2. `test_from_masks_short_entry_and_exit_only_no_long` — short entry and
   exit at different indices, no long mask at all.
3. `test_from_masks_all_three_masks_combined_precedence` — long_entry,
   short_entry and exit all supplied together, with long-vs-exit and
   short-vs-exit precedence checked at two different indices in the same
   call (the developer's tests only ever set two masks per call).
4. `test_size_validation_is_per_index_not_global` — the same bad size
   value is fine at a NONE/CLOSE index and becomes a `ValueError` the
   moment that same index is flipped to an entry; confirms the gate is
   evaluated elementwise and not a blanket all-or-nothing check.
5. `test_init_rejects_2d_size_array` — a 2-D `size` array is rejected
   (the developer's shape test only covers 2-D `action`).
6. `test_duck_typed_on_candle_without_algorithm_base_class` — the
   per-candle form on a plain class with **no** `fxbt.Algorithm` ancestor
   and no `reset()` at all (the developer's duck-typing test only covers
   the vectorized form).
7. `test_compute_signals_result_length_mismatch_from_on_candle_path_is_impossible_but_vectorized_checked`
   — a vectorized algorithm returning a **longer** result than
   `len(candles)` still raises `ValueError` naming it (the developer's
   case is shorter-than-expected only).
8. `test_on_candle_adapter_never_mutates_shared_candles_arrays` — asserts
   `candles.close.flags.writeable is False` inside `on_candle` at every
   step of a full run, not just checking the prefix length.
9. `test_algorithm_default_name_is_snake_case_for_a_three_word_class` —
   snake-casing for a three-word class name.
10. `test_assert_no_lookahead_catches_cheating_via_high_low_not_close` —
    a cheating algorithm that peeks via `high`, not `close`, confirming
    the check isn't accidentally close-specific.
11. `test_assert_no_lookahead_cuts_accepts_a_set_not_just_a_list` — an
    explicit `cuts=` passed as a `set` (unordered), not a `list`.

All 11 pass. One was caught and fixed during this review: an initial
draft asserted that `HTTPStyleAlgoName` would snake_case to
`http_style_algo_name`; the real regex
(`(?<!^)(?=[A-Z])` in `algorithm.py`) splits before *every* uppercase
letter, so a run of capitals like `HTTP` becomes `h_t_t_p`. This is not a
spec violation — PLAN.md §3.4/§8 T3 only says "default is the snake_case
class name" and never addresses acronym runs — so it is not a defect,
just an edge case the plan leaves undefined. The test was rewritten to
use a plain three-word class name (`MyThirdAlgoName`) instead of
asserting on undefined acronym behavior.

```
.venv/bin/ruff check tests/test_t3_tester_verification.py
.venv/bin/ruff format tests/test_t3_tester_verification.py
.venv/bin/pytest -q tests/test_t3_tester_verification.py
```
→ "All checks passed!", reformatted once (trailing long line wraps),
then **11 passed**.

## Full suite (developer's 352 + tester's 11)

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```
→ "All checks passed!", "32 files already formatted",
**363 passed, 0 failed, 0 errors, 0 skipped**.

## Acceptance-criteria coverage (PLAN.md §8 T3)

| # | Acceptance item | Covered by | Evidence |
|---|---|---|---|
| 1 | `from_masks` precedence: entry beats exit; long+short raises | `test_from_masks_entry_beats_exit_on_same_index`, `..._short_entry_beats_exit_on_same_index`, `test_from_masks_long_and_short_same_index_raises` + tester's `test_from_masks_all_three_masks_combined_precedence` | pass |
| 2 | Bad sizes raise | `test_init_rejects_{zero,negative,nan,inf}_size_at_entry`, `test_from_masks_size_array_validated_at_entries` + tester's `test_size_validation_is_per_index_not_global`, `test_init_rejects_2d_size_array` | pass |
| 3 | Wrong length or dtype raise errors naming the algorithm | `test_wrong_length_signals_raises_naming_the_algorithm`, `test_signals_result_must_be_a_signals_instance` + tester's longer-than-expected case | pass |
| 4 | A duck-typed class without a base class works | `test_duck_typed_vectorized_class_works_without_base_class` + tester's `test_duck_typed_on_candle_without_algorithm_base_class` (per-candle form) | pass |
| 5 | `on_candle` form gives the same signals as an equivalent vectorized class | `test_on_candle_gives_same_signals_as_equivalent_vectorized_class` | pass |
| 6 | `on_candle` only ever sees `len(candles) == i+1` | `test_on_candle_only_ever_sees_prefix_of_length_i_plus_1` + tester's read-only-array probe | pass |
| 7 | `assert_no_lookahead` passes for an honest algorithm and fails for `np.roll(close, -1)` | `test_assert_no_lookahead_passes_for_an_honest_algorithm`, `..._fails_for_a_cheating_algorithm` + tester's high/low-cheater variant | pass |

All 7 Build/Acceptance items in PLAN.md §8 T3 are covered by at least one
test, confirmed executed and passing. No uncovered criteria.

## CI (exact head, `jwiens-agent/fx-backtester`)

```
SHA=$(gh pr view 5 --json headRefOid -q .headRefOid)   # 6d74564f31c4ce0df4613d7cfbe0025e1c0ee99f
RUN_ID=$(gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=$SHA" --jq '.workflow_runs[0].id')
gh api "repos/jwiens-agent/fx-backtester/actions/runs/$RUN_ID/jobs" --jq '.jobs[] | {name, status, conclusion}'
```

Result, all `completed`/`success` on exact head `6d74564`:

- `lint` — success
- `test (3.11)` — success
- `test (3.13)` — success
- `ci` — success

(`gh pr checks 5` itself returned a GraphQL permission error on this
token for `statusCheckRollup`; the `gh api .../actions/runs` path from
the task body works and is the one used above.)

## Handoff clarity

`docs/tasks/t_ca97aa12/TEST_HANDOFF.md` was accurate: every test count,
file list, and re-verification instruction (frozen-file diff, mutation
probe suggestions) matched what was actually in the repo and on CI.
`OWNER_GUIDE.md` does not overclaim — it correctly states there is no
CLI-visible change yet and that T4/T7/T16/T17 are still needed before an
end-to-end backtest exists. Nothing in the handoff was unclear or wrong.

## Verdict

All acceptance criteria covered and passing, full suite green (363/363
including 11 new independent tests), lint/format clean, no frozen files
touched, CI green on the exact PR head. No corrections requested.
