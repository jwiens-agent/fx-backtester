# T11 — Candle cache store: tester review report

Card: `t_55ef3395`. Branch: `feat/t11-cache`. PR: https://github.com/jwiens-agent/fx-backtester/pull/8.
Reviewed head: `c463e29d272666b437481726a010cf229ec262d5` (unchanged from the
developer's handoff — no new commits were needed).

Review round 1 (no prior `changes_requested` on this card). Lens: cold read of
`src/fxbt/cache.py` and `tests/test_cache.py` against `docs/PLAN.md` §3.7/§8
T11, followed by direct execution to confirm every claim in the handoff
reproduces, including re-running the developer's reported mutant.

## Setup

```
cd .worktrees/t_55ef3395
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Commands run and results

| Command | Result |
|---|---|
| `.venv/bin/ruff check .` | `All checks passed!` |
| `.venv/bin/ruff format --check .` | `43 files already formatted` |
| `.venv/bin/pytest -q` | **611 passed** in 9.1–9.7s (matches handoff exactly) |
| `.venv/bin/pytest -q tests/test_cache.py` | **64 passed** (matches handoff exactly) |

Full suite: **PASS** — 611 passed, 0 failed, ruff clean.

## Mutant re-verification (architect carry-over: path-traversal guard)

Removed the `validate_instrument_name(instrument)` /
`granularity_seconds(granularity)` calls at the top of `cache._dataset_dir`
(the single path-building choke point), re-ran `tests/test_cache.py`, then
reverted via `patch` back to the exact committed text (confirmed with
`git diff --stat` / `git status --short` showing a clean tree afterward, so
no mutation leaked into the branch).

- **Result: 33 of 64 tests failed, 31 passed** — matches the developer's
  reported "33 of 64 tests fail" exactly. The failures are all in the
  malicious-instrument/-granularity parametrized tests and
  `test_malicious_instrument_cannot_escape_cache_dir`, confirming the guard
  is load-bearing, not vestigial, and that the tests actually exercise it.

## Acceptance criteria → evidence (PLAN.md §8 T11)

| # | Acceptance criterion | Test(s) | Verdict |
|---|---|---|---|
| 1 | Round trip: store, then load, gives identical arrays | `test_store_then_load_round_trip_gives_identical_arrays` | PASS |
| 2 | Merging overlapping stores gives sorted, unique times | `test_merging_overlapping_stores_gives_sorted_unique_times` | PASS |
| 3 | A conflicting duplicate keeps the existing value and logs a warning | `test_conflicting_duplicate_keeps_existing_value_and_logs_warning` (+ negative control `test_restoring_identical_values_is_not_a_conflict_and_logs_nothing`) | PASS |
| 4 | Ranges crossing a year boundary span two shards correctly | `test_range_crossing_a_year_boundary_spans_two_shards` | PASS |
| 5 | Interval arithmetic: union, subtract, adjacent merge, empty result | `test_normalize_intervals_*` (4), `test_subtract_*` (6) | PASS |
| 6 | A gap inside a covered range (a weekend) is not reported missing | `test_subtract_gap_inside_covered_range_is_not_reported` | PASS |
| 7 | A load outside the coverage raises `CacheMiss` listing the gaps | `test_load_outside_coverage_raises_cache_miss_listing_gaps`, `test_load_spanning_covered_and_uncovered_raises_cache_miss_for_the_gap_only` | PASS |
| 8 | Atomic writes: a simulated crash between shard write and coverage write leaves old coverage, data still loads | `test_crash_between_shard_write_and_coverage_write_leaves_old_coverage` | PASS |
| 9 | `allow_pickle=False` is used | `test_store_uses_allow_pickle_false` | PASS |
| 10 | No file under the cache contains the canary token | `test_cache_files_never_contain_the_canary_token` (+ positive control `test_canary_scan_helper_actually_detects_a_planted_token`) | PASS |
| Architect carry-over | Validate instrument (fullmatch regex) and granularity (table) **before** building any path; prove no path traversal (`../`, absolute, separators, NUL, trailing `\n`) | `test_store_rejects_malicious_instrument_before_touching_disk`, `test_store_rejects_malicious_granularity_before_touching_disk`, `test_missing_intervals_rejects_malicious_instrument_before_touching_disk`, `test_load_candles_rejects_malicious_granularity_before_touching_disk`, `test_malicious_instrument_cannot_escape_cache_dir` — each asserts `list(tmp_path.rglob("*")) == []` after the `ValueError`, proving nothing was written, not just that the final path happens to resolve safely | PASS, and independently re-confirmed with the mutant above |
| Build item | `read_instruments`/`write_instruments` | `test_read_instruments_missing_file_gives_empty_registry`, `test_write_then_read_instruments_round_trips`, `test_write_instruments_is_atomic_temp_file_then_replace` | PASS |

**No acceptance criterion is uncovered.** Every item in PLAN.md §8 T11's
Acceptance list, plus both carry-over requirements from the architect, maps
to at least one passing, non-vacuous test.

## Code-level checks

- Confirmed `_dataset_dir` (`src/fxbt/cache.py:145`) is the single choke
  point every public function (`missing_intervals`, `store`, `load_candles`)
  routes through, and that validation runs before any `Path` referencing
  `instrument`/`granularity` is constructed — matches the module docstring's
  claim and the mutant test above.
- Confirmed the diff touches only `src/fxbt/cache.py`, `tests/test_cache.py`,
  and the two `docs/tasks/t_55ef3395/*.md` files (`git diff 55a8ee7..c463e29
  --stat`); none of the frozen files listed in the card body were touched.
- Confirmed `store()` writes the shard first and `coverage.json` last via
  `_atomic_write_text`/`_write_shard_raw` (temp file + `os.replace`), matching
  §3.7's "coverage is written last" requirement.
- No vacuous asserts found: every security/canary test has a positive or
  negative control (`test_canary_scan_helper_actually_detects_a_planted_token`,
  `test_restoring_identical_values_is_not_a_conflict_and_logs_nothing`), and
  the conflict test asserts the *kept* value is the original, not just that
  a warning fired.
- No fxbt submodule faking is used in this test file, so the
  "restore `fxbt.__dict__`" lesson does not apply here.

## Docs accuracy at the final head

- `TEST_HANDOFF.md`'s claimed counts (`611 passed`, `64 passed` for
  `test_cache.py`, "33 of 64 tests fail" under the mutant) all reproduced
  exactly at head `c463e29`.
- PR #8 body and `OWNER_GUIDE.md` describe only what this task actually
  built (no OANDA network access, no overclaim about T12's fetcher); no
  stale counts or claims found.

## CI on exact head

`gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=c463e29d272666b437481726a010cf229ec262d5"`
→ one completed `CI` workflow run, `conclusion: success`. Per-job breakdown
via `.../actions/runs/<id>/jobs`:

| Check | Status |
|---|---|
| lint | success |
| test (3.11) | success |
| test (3.13) | success |
| ci | success |

All four required checks are green on the exact PR head. (`gh pr checks`
itself failed with a GraphQL permissions error on this token for the
statusCheckRollup field; the `gh api actions/runs` route above was used
instead and is authoritative.)

## Unclear or wrong in the handoff

None. The handoff's setup commands, test list, AC mapping, and mutant claim
all reproduced exactly as written.

## Verdict

Approve. All acceptance criteria are covered by non-vacuous, passing tests;
the full suite and both ruff checks pass; the path-traversal guard was
independently re-verified via mutant; and CI is green on the exact PR head.
