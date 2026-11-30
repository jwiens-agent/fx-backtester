# T11 correction round 1 — tester report

Card: `t_4c3c11f4`. Branch: `feat/t11-cache`. PR: https://github.com/jwiens-agent/fx-backtester/pull/8.

Developer head reviewed: `af182f9b3469a628481be4094a0eafaa32c48ad4`.
Tester adds one commit on top of that head with one new test (see below);
no application code was touched.

Followed the developer's handoff at
`docs/tasks/t_55ef3395/TEST_HANDOFF.md` (updated this round to cover the
M1 fix; this card did not get its own `TEST_HANDOFF.md` because the
developer updated the existing one in place — the content is this
round's correction, so that was used as-is) plus the architect's required
change list (PR #8, comment 7277741793) and the reviewer report
(comment 7277686290).

## Setup

```
cd .worktrees/t_4c3c11f4
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Commands run and results

| Command | Result |
|---|---|
| `.venv/bin/ruff check .` | `All checks passed!` |
| `.venv/bin/ruff format --check .` | `43 files already formatted` |
| `.venv/bin/pytest -q` (before my new test, at dev head `af182f9`) | **618 passed** (matches handoff) |
| `.venv/bin/pytest -q` (after adding my test) | **619 passed** |
| `.venv/bin/pytest -q tests/test_cache.py` | **72 passed** (71 developer + 1 tester) |

Full suite: **PASS** — 619 passed, 0 failed, ruff clean.

## New test added by the tester

`tests/test_cache.py::test_store_upgrade_preserves_existing_coverage_and_merges_new_range`

The architect's M1 required-change tests (14-17 in the handoff) each
exercise the null→constant upgrade and the mismatch rejection in
isolation, against a hand-built `coverage.json` with empty `intervals`
and no real shard file. That leaves a gap: whether the upgrade path
interacts correctly with the *existing* merge/shard logic when there is
real prior coverage and data on disk (the realistic case — an old cache
directory that already has months of candles in it, not a file written
by hand for a test).

This test:
1. Does a normal `store()` to create a real coverage file (non-empty
   `intervals`) and a real `.npz` shard.
2. Hand-edits the resulting `coverage.json` to null out `price`/
   `alignment`, simulating what an actual pre-M1 cache directory would
   look like, while leaving the real shard and intervals untouched.
3. Calls `store()` again with an adjacent new range.
4. Asserts: `price`/`alignment` are upgraded to the constants, the two
   adjacent intervals merge into one (not dropped, not duplicated), and
   `load_candles` across the whole span returns both the original and
   the newly stored candles, in order.

### Mutant check (this test)

Reverted the M1 fix locally (`coverage["price"] = None` /
`coverage["alignment"] = None` instead of the constants in
`_checked_coverage_for_store`, `src/fxbt/cache.py`), reran
`tests/test_cache.py`:

- **3 failed, 69 passed**: `test_store_writes_the_fixed_price_and_alignment_into_coverage_json`,
  `test_store_upgrades_a_null_alignment_to_the_fixed_constant`, and my new
  `test_store_upgrade_preserves_existing_coverage_and_merges_new_range` all
  fail, as expected.
- Reverted the mutant with `patch`/re-applied the original text; confirmed
  `git status --short` shows only `tests/test_cache.py` modified (i.e. no
  mutation leaked into `src/fxbt/cache.py`), then reran the full suite:
  **619 passed**, ruff clean.

### Mutant re-verification (developer's path-traversal claim, carried over)

Removed the `validate_instrument_name(instrument)` /
`granularity_seconds(granularity)` calls at the top of `cache._dataset_dir`
(the path-building choke point), reran `tests/test_cache.py`:

- **33 of 72 tests failed, 39 passed** — same 33 failing tests as the prior
  round's tester report (all malicious-instrument/-granularity parametrized
  tests plus `test_malicious_instrument_cannot_escape_cache_dir`), confirming
  the guard is still load-bearing after this round's changes. Reverted with
  `patch`; confirmed clean `git status --short` and the full suite passes
  again (619 passed).

## Acceptance criteria → evidence

### PLAN.md §8 T11 (base acceptance list, carried from the original task)

| # | Acceptance criterion | Test(s) | Verdict |
|---|---|---|---|
| 1 | Round trip: store, then load, gives identical arrays | `test_store_then_load_round_trip_gives_identical_arrays` | PASS |
| 2 | Merging overlapping stores gives sorted, unique times | `test_merging_overlapping_stores_gives_sorted_unique_times`, `test_merging_a_backfilled_earlier_range_still_gives_sorted_unique_times` | PASS |
| 3 | A conflicting duplicate keeps the existing value and logs a warning | `test_conflicting_duplicate_keeps_existing_value_and_logs_warning` (+ negative control) | PASS |
| 4 | Ranges crossing a year boundary span two shards correctly | `test_range_crossing_a_year_boundary_spans_two_shards` | PASS |
| 5 | Interval arithmetic: union, subtract, adjacent merge, empty result | `test_normalize_intervals_*` (4), `test_subtract_*` (6) | PASS |
| 6 | A gap inside a covered range (a weekend) is not reported missing | `test_subtract_gap_inside_covered_range_is_not_reported` | PASS |
| 7 | A load outside the coverage raises `CacheMiss` listing the gaps | `test_load_outside_coverage_raises_cache_miss_listing_gaps`, `test_load_spanning_covered_and_uncovered_raises_cache_miss_for_the_gap_only` | PASS |
| 8 | Atomic writes: simulated crash leaves old coverage, data still loads | `test_crash_between_shard_write_and_coverage_write_leaves_old_coverage`, `test_crash_during_shard_write_leaves_coverage_and_shard_unchanged` | PASS |
| 9 | `allow_pickle=False` is used | `test_store_uses_allow_pickle_false` | PASS |
| 10 | No file under the cache contains the canary token | `test_cache_files_never_contain_the_canary_token` (+ positive control) | PASS |
| Carry-over | Validate instrument/granularity before building any path; no path traversal | `test_store_rejects_malicious_*`, `test_missing_intervals_rejects_malicious_*`, `test_load_candles_rejects_malicious_*`, `test_malicious_instrument_cannot_escape_cache_dir` | PASS, independently re-confirmed with mutant above |
| Build item | `read_instruments`/`write_instruments` | `test_read_instruments_missing_file_gives_empty_registry`, `test_write_then_read_instruments_round_trips`, `test_write_instruments_is_atomic_temp_file_then_replace` | PASS |

### Architect's M1 required change (this round, blocking)

| Requirement | Test(s) | Verdict |
|---|---|---|
| New `coverage.json` writes the fixed `price`/`alignment`, not `null` | `test_store_writes_the_fixed_price_and_alignment_into_coverage_json` | PASS |
| An existing file with `null` price/alignment is upgraded on next `store()` | `test_store_upgrades_a_null_alignment_to_the_fixed_constant`, and (with a real prior shard/interval, not a hand-built empty file) `test_store_upgrade_preserves_existing_coverage_and_merges_new_range` (tester, new) | PASS |
| An existing file with a *different* price/alignment makes `store()` raise, before any shard is written | `test_store_rejects_a_mismatched_alignment_before_writing_any_shard`, `test_store_rejects_a_mismatched_price_before_writing_any_shard` | PASS |
| `docs/tasks/t_55ef3395/OWNER_GUIDE.md` lines 139-144 corrected | Manually diffed; now describes the fixed constants, no longer claims T12 passes real values through `store()` | PASS |

### Architect's optional, cheap items picked up this round (non-blocking, verified anyway)

| Item | Test(s) | Verdict |
|---|---|---|
| m1: shard-write-crash ordering | `test_crash_during_shard_write_leaves_coverage_and_shard_unchanged` | PASS |
| m2: backfill sort | `test_merging_a_backfilled_earlier_range_still_gives_sorted_unique_times` | PASS |
| m3: stronger conflict test (OHLC field + count) | `test_conflicting_duplicate_keeps_existing_value_and_logs_warning` | PASS |
| m4: lower-bound test | `test_store_rejects_a_candle_time_before_the_covered_lower_bound` | PASS |
| m7: vectorized year computation | Read `src/fxbt/cache.py:359`; confirmed vectorized (`.astype("datetime64[Y]")`), no Python-level per-candle loop | PASS (no dedicated test needed — behavior-preserving perf change, covered by the existing year-boundary test) |
| m8: doc count fix | `docs/tasks/t_55ef3395/TEST_HANDOFF.md:62` now says 10, confirmed by `-k normalize_intervals` (4) + `-k subtract` (6) | PASS |

m5 (atomicity for `write_instruments`/shards under a replace failure
beyond "no `.tmp` left over") and m6 (non-vacuous canary env-var test)
were explicitly left for a later round by the architect (non-blocking,
not cheap); not added this round, consistent with the handoff.

**No acceptance criterion is uncovered.** Every PLAN.md §8 T11 criterion,
the carry-over path-traversal requirement, and the architect's M1
required change all map to at least one passing, non-vacuous test, and
M1 was independently verified under a mutant by the tester (not just the
developer's own mutant claim).

## Docs accuracy at the final head

- `docs/tasks/t_55ef3395/OWNER_GUIDE.md`/`TEST_HANDOFF.md`: counts and the
  M1 description match what's actually in `src/fxbt/cache.py` and
  `tests/test_cache.py` at this round's head.
- `docs/tasks/t_4c3c11f4/OWNER_GUIDE.md`: the manual checks (raw
  `coverage.json` inspection, mismatch rejection) were run exactly as
  written and produced exactly what the guide describes.
- PR #8 body (`gh pr view 8 --json body`) already states the developer
  count (618) and explicitly flags that the tester may add further tests
  — accurate going into this round. Updated after this round's commit to
  report the tester's added test and the new count (619); re-verified
  with `gh pr view 8 --json body` after the edit.

## Unclear or wrong in the handoff

Nothing incorrect. One minor gap (not an error): this correction round's
card (`t_4c3c11f4`) does not have its own `TEST_HANDOFF.md` — the
developer updated the original task's handoff
(`docs/tasks/t_55ef3395/TEST_HANDOFF.md`) in place to describe this
round's change, which is reasonable since T11 as a whole (not a new
scope) is what changed, but a reader following the card's own docs
folder would need to know to look there.

## Full-suite result

`.venv/bin/pytest -q` → **619 passed**, 0 failed.
`.venv/bin/ruff check .` and `.venv/bin/ruff format --check .` → clean.

## CI on exact head

Developer head `af182f9` — `gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=af182f9b3469a628481be4094a0eafaa32c48ad4"`
→ run `46415568983`, `CI`, conclusion `success`. Per-job (`.../actions/runs/46415568983/jobs`):

| Check | Status |
|---|---|
| lint | success |
| test (3.11) | success |
| test (3.13) | success |
| ci | success |

`gh pr checks 8` fails with a GraphQL `statusCheckRollup` permissions
error on this token, as in prior rounds; the `gh api actions/runs` route
above is authoritative.

CI on the **tester's own final head** (this commit, pushed to
`feat/t11-cache`) must be (re-)confirmed after push — see the completion
handoff for that run's id and per-job result.

## Verdict

All test cases pass, every acceptance criterion (base PLAN.md §8 T11,
the path-traversal carry-over, and this round's architect M1 requirement)
is covered by at least one non-vacuous test, and M1 was independently
re-verified by the tester under a mutant distinct from the developer's
own tests. Recommend proceeding to review/assess once CI is confirmed
green on the exact pushed head.
