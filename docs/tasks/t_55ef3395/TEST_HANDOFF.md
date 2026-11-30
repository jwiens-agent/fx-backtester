# T11 — Candle cache store: tester handoff

Card: `t_55ef3395` (correction round 1: `t_4c3c11f4`). Branch: `feat/t11-cache`.
Scope: `src/fxbt/cache.py` and `tests/test_cache.py` only — everything else
on the branch is identical to `main`.

## Setup (exactly as typed)

```
cd <worktree checked out at feat/t11-cache>
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: both ruff commands print `All checks passed!` and the module
format-check reports `43 files already formatted` (no reformat needed).
`pytest -q` ends with **`618 passed`** (developer count at the exact head
this handoff was written against — the tester's own added tests will raise
this further; re-run the count after adding commits). No `perf`
deselection is needed; the perf test is unaffected by this change and runs
fine offline.

To run only the cache tests: `.venv/bin/pytest -q tests/test_cache.py` →
**`71 passed`**.

## What T11 builds (docs/PLAN.md §3.7, §8 T11)

`src/fxbt/cache.py` exports:
- `missing_intervals(cache_dir, instrument, granularity, start, end)`
- `store(cache_dir, instrument, granularity, candles, *, covered=(start, end))`
- `load_candles(cache_dir, instrument, granularity, start, end)`
- `CacheMiss` (a `LookupError` subclass; `.missing` holds the gap list)
- `read_instruments(cache_dir)` / `write_instruments(cache_dir, instruments)`
- `PRICE` / `ALIGNMENT` — the fixed §3.8 constants (`"M"` and the daily/
  weekly alignment dict) that `store()` writes into every `coverage.json`.

Layout on disk: `<cache_dir>/oanda/instruments.json` and
`<cache_dir>/oanda/<INSTRUMENT>/<GRANULARITY>/{coverage.json, <YYYY>.npz}`.

`start`/`end`/`covered` accept anything `fxbt.timeutil.parse_utc` accepts
(`"YYYY-MM-DD"`, ISO strings, `date`, `datetime`) **plus** `np.datetime64`
and plain `int` epoch seconds (cache.py's own `_epoch_s` helper extends
`parse_utc`'s types; `timeutil.py` itself is untouched).

## This round's change (architect M1, correction round 1)

The architect returned round 0 for one defect: `coverage.json` always
wrote `"alignment": null` instead of the fixed §3.7/§3.8 alignment dict.
This round fixes it:

- `store()` now writes the fixed constants `PRICE` (`"M"`) and `ALIGNMENT`
  (`{"dailyAlignment": 17, "alignmentTimezone": "America/New_York",
  "weeklyAlignment": "Friday"}`) into `coverage.json` on every call.
- An existing `coverage.json` with `null` price/alignment (an older file)
  is upgraded to the constants on the next `store()`.
- An existing `coverage.json` with a price/alignment that is present but
  **different** from the constants makes `store()` raise `ValueError`
  naming the file, before any shard is written — so mismatched data is
  never merged.
- Also includes non-blocking test-hardening the architect listed as
  optional-but-cheap (m1, m2, m3, m4, m7 from the review report): a
  shard-write-crash ordering test, a backfill-sort test, a stronger
  conflict test (OHLC field + exact count), a lower-bound test, and a
  vectorized year computation. m5/m6 (atomicity for `write_instruments`/
  canary env vars) were left for a later round as the architect marked
  them non-blocking and not cheap enough to include here.

## Test cases and what each proves (acceptance criteria from PLAN §8 T11)

Run each with `.venv/bin/pytest -q tests/test_cache.py -k "<name>"` to
isolate it.

| # | Test(s) | Input | Expected | AC covered |
|---|---|---|---|---|
| 1 | `test_store_then_load_round_trip_gives_identical_arrays` | 5 H1 candles stored, then loaded over the same range | Loaded arrays `np.array_equal` the originals, byte for byte | "Round trip: store, then load, gives identical arrays" |
| 2 | `test_merging_overlapping_stores_gives_sorted_unique_times` | Two overlapping 5-candle stores (hours 0-4 and 3-7) | 8 unique, strictly-increasing hourly candles after merge | "Merging overlapping stores gives sorted, unique times" |
| 2b | `test_merging_a_backfilled_earlier_range_still_gives_sorted_unique_times` **(new this round)** | Store the *later* range first, then an overlapping *earlier* range (backfill) | Same 8 sorted, unique hourly candles — proves the merge sort, not just append order | Kills the no-`argsort` mutant (architect m2) |
| 3 | `test_conflicting_duplicate_keeps_existing_value_and_logs_warning` | Re-store same 3 timestamps with a different volume at index 1 **and** a different close at index 2 | The **original** values at both indices survive; a `WARNING` naming the exact conflict count (`2`) is logged on logger `fxbt.cache` | "A conflicting duplicate keeps the existing value and logs a warning" (strengthened this round, architect m3) |
| 4 | `test_restoring_identical_values_is_not_a_conflict_and_logs_nothing` | Re-store the exact same candles | No warning logged (not a conflict) | negative control, avoids a false-positive warning on simple re-fetch |
| 5 | `test_range_crossing_a_year_boundary_spans_two_shards` | 6 H1 candles spanning 2023-12-31 22:00 → 2024-01-01 04:00 | Both `2023.npz` and `2024.npz` exist; loading the whole range gives back the original candles | "Ranges crossing a year boundary span two shards correctly" |
| 6 | `test_normalize_intervals_*`, `test_subtract_*` (10 tests) | Direct unit tests of the interval-arithmetic helpers: overlap merge, adjacent-touching merge, drop-empty, full gap, full coverage, **internal gap not reported** (`test_subtract_gap_inside_covered_range_is_not_reported`), partial overlap, union-closes-gap, empty query range (two cases) | Exact expected interval lists | "Interval arithmetic: union, subtract, adjacent merge, empty result" + "a gap inside a covered range (a weekend) is not reported missing" |
| 7 | `test_load_outside_coverage_raises_cache_miss_listing_gaps`, `test_load_spanning_covered_and_uncovered_raises_cache_miss_for_the_gap_only` | Load a range (or part of one) that was never stored | `CacheMiss` raised; `.missing` lists exactly the uncovered sub-range(s) | "A load outside the coverage raises CacheMiss listing the gaps" |
| 8 | `test_crash_between_shard_write_and_coverage_write_leaves_old_coverage` | `os.replace` monkeypatched to raise **only** for the `coverage.json` replace (the shard replace still succeeds) during a second `store()` call | `store()` raises; `coverage.json` on disk is byte-identical to before the call; the old range still loads; the new range is still reported as missing (the crash happened before coverage ever claimed it) | "Atomic writes: a simulated crash... leaves the old coverage, and the data still loads" |
| 8b | `test_crash_during_shard_write_leaves_coverage_and_shard_unchanged` **(new this round)** | Mirror image of #8: `os.replace` raises **only** for the `.npz` shard replace | `store()` raises; `coverage.json` unchanged; the new range still reported missing | Kills the mutant that writes `coverage.json` *before* the shards (architect m1) |
| 9 | `test_store_uses_allow_pickle_false` | Spies on `np.load`'s kwargs during `load_candles` | `allow_pickle=False` was passed | "`allow_pickle=False` is used" |
| 10 | `test_store_rejects_malicious_*`, `test_missing_intervals_rejects_malicious_*`, `test_load_candles_rejects_malicious_*`, `test_malicious_instrument_cannot_escape_cache_dir` (parametrized over `../`, absolute paths, `/`, `\`, NUL, trailing `\n`, bare `..`, empty string, lowercase granularity) | A malicious instrument or granularity string | `ValueError` raised, **and nothing at all was written under `tmp_path`** (`list(tmp_path.rglob("*")) == []`) — proves validation happens strictly before any path is built, not just that the final path happens to resolve safely | Architect carry-over: "validate instrument name ... and granularity ... BEFORE building any shard/cache path, and prove no path traversal is possible" |
| 11 | `test_cache_files_never_contain_the_canary_token` | Store candles, write/read instruments.json, load candles, then scan every file under the cache dir for `fxbt-test-CANARY-0123456789abcdef` | No file contains it | "The cache never contains a token... (tested)" |
| 12 | `test_canary_scan_helper_actually_detects_a_planted_token` | Plant the canary string in a throwaway file | The scan helper actually reports it | Positive control proving test #11 is not a vacuous pass |
| 13 | `test_read_instruments_missing_file_gives_empty_registry`, `test_write_then_read_instruments_round_trips`, `test_write_instruments_is_atomic_temp_file_then_replace` | `read_instruments`/`write_instruments` round trip | Empty registry when absent; exact round trip; no leftover `.tmp` file after a successful write | `read_instruments`/`write_instruments` (explicitly listed in T11's Build) |
| 14 | `test_store_writes_the_fixed_price_and_alignment_into_coverage_json` **(new this round, M1)** | `store()` once, then read the raw `coverage.json` off disk | `schema==1`, `instrument`, `granularity`, `price=="M"`, `alignment` equal to the exact §3.8 dict, `intervals` correct | Architect M1: "fixed §3.8 alignment and price must be written, not null" |
| 15 | `test_store_upgrades_a_null_alignment_to_the_fixed_constant` **(new this round, M1)** | A pre-existing `coverage.json` with `price`/`alignment` both `null`, then `store()` | After the store, both fields read back as the fixed constants | Architect M1 point 2: upgrade an old/null file on write |
| 16 | `test_store_rejects_a_mismatched_alignment_before_writing_any_shard` **(new this round, M1)** | A pre-existing `coverage.json` with a *different* alignment dict, then `store()` | `ValueError` naming the file and mentioning "alignment"; **no** `.npz` shard is created; `coverage.json` is byte-identical to before the call | Architect M1 point 2: never merge data recorded under a different alignment, and raise before any shard write |
| 17 | `test_store_rejects_a_mismatched_price_before_writing_any_shard` **(new this round, M1)** | A pre-existing `coverage.json` with a different `price` value, then `store()` | `ValueError` naming the file and mentioning "price"; no shard created; coverage unchanged | Same as #16, for `price` |
| 18 | `test_store_rejects_a_candle_time_before_the_covered_lower_bound` **(new this round, m4)** | `covered` starts *after* the first candle's time | `ValueError` mentioning "covered" | Kills the mutant that drops the lower-bound half of the bounds check (architect m4) |

## Mutant checks already performed by the developer (re-verify if you like)

- Temporarily removing the `validate_instrument_name`/`granularity_seconds`
  calls at the top of `cache._dataset_dir` (the path-traversal guard) makes
  **33 of the 71 tests fail** — confirming the path-traversal tests are not
  vacuous and actually exercise the guard. This was done and reverted during
  development; `git diff` on the branch shows no trace of it.
- Reverting this round's M1 fix entirely (removing the `ALIGNMENT`/`PRICE`
  constants and `_checked_coverage_for_store`) makes the import of
  `ALIGNMENT`/`PRICE` in `tests/test_cache.py` fail collection outright, and
  tests 14-17 above fail under any partial revert that still writes `null`.

## Edge cases and failure paths already covered

- Empty/inverted query range (`end <= start`) in `missing_intervals` → `[]`,
  not an error (`test_subtract_empty_query_range_has_no_gaps`).
- `load_candles` with `end <= start` → `ValueError` naming `end`
  (`test_load_candles_requires_end_after_start`).
- `store()` with a `Candles` whose `instrument`/`granularity` don't match
  the call's `instrument`/`granularity` args → `ValueError`
  (`test_store_rejects_candles_dataset_mismatch`).
- `store()` with a candle time outside the declared `covered` interval, at
  either edge → `ValueError`
  (`test_store_rejects_candle_times_outside_the_covered_interval`,
  `test_store_rejects_a_candle_time_before_the_covered_lower_bound`).
- `store()` against a `coverage.json` with a mismatched price/alignment →
  `ValueError`, with nothing written to disk
  (`test_store_rejects_a_mismatched_alignment_before_writing_any_shard`,
  `test_store_rejects_a_mismatched_price_before_writing_any_shard`).

## What the tester does NOT need to do

- No network access of any kind is exercised; `tests/conftest.py`'s offline
  guard applies as usual and nothing in this task's tests even attempts a
  socket call.
- No real OANDA token or account ID appears anywhere in the new code or
  tests; only the documented canary is used.

## Still-optional, not done this round (architect's m5/m6, non-blocking)

The architect listed these as optional, non-blocking test-hardening; they
were not added this round to keep the diff focused on M1 and the cheap
items. They're candidates for a future round if the architect wants them
promoted to a requirement:

- m5: atomicity for `write_instruments`/shards under an `os.replace`
  failure (checking the *old* file survives byte-identical, not just that
  no `.tmp` is left over).
- m6: `monkeypatch.setenv` the OANDA canary env vars before the cache scan,
  so the canary test's negative control is non-vacuous end-to-end.
