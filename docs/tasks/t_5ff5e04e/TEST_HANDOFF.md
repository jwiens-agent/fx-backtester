# T2 — Tester handoff (card t_5ff5e04e)

Branch: `feat/t2-core-data`. This task adds the shared data foundation:
`fxbt.timeutil`, `fxbt.candles.Candles`, `fxbt.instruments` (pip size) and
`fxbt.synthetic.synthetic_candles`. It does not touch `cli.py`,
`src/fxbt/__init__.py`, `tests/conftest.py` or `docs/PLAN.md`.

## Setup (exactly as typed)

```
cd <worktree-or-checkout-of-feat/t2-core-data>
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Python 3.11+ required (CI runs 3.11 and 3.13).

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` reports "All checks passed!", `ruff format --check`
reports files already formatted (no diff), and pytest reports
**116 passed** (0 failed, 0 skipped) in well under a second.

If T1's own test count changes later, the number may differ; but a fresh
clone of this exact branch gives 116 collected tests across
`test_timeutil.py`, `test_instruments.py`, `test_candles.py`,
`test_synthetic.py` plus the frozen T1 test files.

## Test cases and what they cover

### `tests/test_timeutil.py` (contract §3.1)
- `test_granularity_table_matches_oanda_enum`: `GRANULARITY_SECONDS` has
  exactly the 21 OANDA granularities S5..M, with `W=7*86400`,
  `M=31*86400`. **AC:** granularity table is complete and correct.
- `test_granularity_seconds_invalid_lists_valid_values`: calling
  `granularity_seconds("X1")` raises `ValueError` whose message contains
  `"X1"` and at least `"H1"`, `"M1"` (the valid list). **AC:** invalid
  granularity error lists valid values.
- `test_parse_utc_date_string` / `_date_object`: `parse_utc("2024-01-01")`
  and `parse_utc(date(2024,1,1))` both equal
  `np.datetime64("2024-01-01T00:00:00","s")`. **AC:** date parsing.
- `test_parse_utc_naive_iso_datetime_treated_as_utc`: a naive ISO string
  with no offset is treated as UTC (not converted). **AC:** naive-as-UTC.
- `test_parse_utc_offset_datetime_converted_to_utc`: `"...+02:00"` is
  converted (2 hours earlier in UTC). **AC:** offset parsing.
- `test_parse_utc_zulu_suffix`: a trailing `Z` is accepted.
- `test_parse_utc_invalid_string_raises_value_error`,
  `test_parse_utc_wrong_type_raises_type_error`: failure paths.
- `test_to_iso_formats_as_zulu`, `test_to_iso_roundtrips_with_parse_utc`,
  `test_to_iso_accepts_int_epoch_seconds`: `to_iso` produces
  `"YYYY-MM-DDTHH:MM:SSZ"` and round-trips with `parse_utc`.

### `tests/test_instruments.py` (contract §3.3)
- `test_pip_size_from_location_minus_4` / `_minus_2`: -4 → 0.0001,
  -2 → 0.01. **AC:** pipLocation-based pip sizes.
- `test_fallback_pip_size_eur_usd` (0.0001), `_usd_jpy` (0.01),
  `_eur_jpy` (0.01). **AC:** the three fixture pairs named in the plan.
- `test_fallback_pip_size_rejects_bad_instrument_names`: names failing
  `^[A-Z0-9]{2,10}_[A-Z0-9]{2,10}$` (lowercase, wrong separators, extra
  segments, too-short base) all raise `ValueError`. **Edge case.**
- `test_resolve_pip_size_no_cache_dir_uses_fallback`,
  `_missing_instruments_json_uses_fallback`: no cache dir, or a cache dir
  with no `instruments.json`, both fall back and report
  `source == "fallback"`.
- `test_resolve_pip_size_reads_oanda_instruments_json`: a real
  `instruments.json` with `EUR_USD` (-4) and `USD_JPY` (-2) resolves via
  `"oanda"` with the right sizes.
- `test_resolve_pip_size_falls_back_for_instrument_not_in_json`: an
  instrument missing from an otherwise-present `instruments.json` still
  falls back for just that instrument.

### `tests/test_candles.py` (contract §3.2)
- `test_valid_candles_construct_successfully`,
  `test_len_matches_array_length`: basic construction and `len()`.
- `test_arrays_are_read_only`: every column's `flags.writeable` is
  `False`, and writing to any element raises `ValueError`. **AC:**
  read-only arrays.
- `test_getitem_slice_returns_a_view_not_a_copy`: `c[1:3]` returns a
  `Candles`, and `np.shares_memory(sliced.open, c.open)` is `True` — it
  is a view, not a copy. **AC:** slicing gives views.
- `test_getitem_rejects_non_slice_indexing`: `c[0]` (an int) raises
  `TypeError`. **Edge case:** only slices are supported, per contract.
- `test_mismatched_length_raises_naming_the_column`: a shortened `close`
  array raises `ValueError` whose message contains `"close"`.
- `test_time_not_strictly_increasing_raises_naming_index` /
  `test_time_decreasing_raises`: a duplicate or decreasing time raises
  `ValueError` naming `"time"` and the first bad index (`2` for the
  duplicate case).
- `test_nan_price_raises_naming_column_and_index`,
  `test_inf_price_raises`: NaN/inf prices raise, naming the column
  (and, for NaN, the index).
- `test_low_above_min_open_close_raises`,
  `test_high_below_max_open_close_raises`: OHLC invariant violations
  raise, naming the column and index.
- `test_negative_volume_raises`: negative volume raises, naming
  `"volume"` and the index.
- `test_reports_first_bad_index_when_several_are_bad`: with two bad
  volume entries, the message names the *first* bad index, not the
  second.
- `test_dtype_is_converted_when_safe`: `float32`/`int32` input is
  converted to `float64`/`int64` without raising.
- `test_single_candle_skips_strictly_increasing_check`: a length-1
  series (no pair to compare) constructs fine.

### `tests/test_synthetic.py` (T2 Build + Acceptance)
- `test_requires_exactly_one_of_n_or_end`: neither given, and both given,
  both raise `ValueError`. **AC:** "exactly one of n or end".
- `test_n_controls_length`, `test_end_controls_length`: `n=50` gives 50
  candles; `end` one hour after `start` at M1 gives 60 candles.
- `test_times_are_evenly_spaced_no_weekend_gaps`: generating through a
  weekend (`start="2024-01-05"`, a Friday, at H1) still gives constant
  3600 s spacing — no gap is introduced. **AC:** no weekend gaps.
- `test_open_equals_previous_close`: `open[1:] == close[:-1]` exactly.
  **AC:** `open[i] == close[i-1]`.
- `test_ohlc_invariants_hold`,
  `test_ohlc_invariants_hold_on_one_million_candles`: `low <=
  min(open,close)` and `high >= max(open,close)` hold at 5,000 and at
  1,000,000 candles. **AC:** OHLC invariants at scale.
- `test_generating_one_million_candles_is_fast`: generating 1,000,000
  candles takes under 1 second (observed ~0.1–0.2 s in this sandbox).
  **AC:** "Generating 1M candles takes under 1 s."
- `test_volume_is_positive_int64_and_not_constant`: volume dtype is
  `int64`, every value is `> 0`, and not every value is identical.
  **AC:** "Volume is not constant."
- `test_same_seed_gives_byte_identical_arrays`,
  `test_different_seed_gives_different_arrays`: same seed ⇒ identical
  arrays (every column, including volume and time); different seed ⇒
  different close and volume arrays. **AC:** deterministic generator.
- `test_default_start_price_is_150_for_jpy_quoted_pairs` /
  `_1_1_for_non_jpy_pairs`, `test_explicit_start_price_is_honored`:
  default start price selection and the explicit override.
- `test_result_passes_candles_validation`,
  `test_instrument_and_granularity_are_recorded`: the return value really
  is a valid `Candles` with the given metadata.
- `test_zero_n_raises`: `n=0` is rejected.

## How to run just the new tests

```
.venv/bin/pytest -q tests/test_timeutil.py tests/test_instruments.py \
  tests/test_candles.py tests/test_synthetic.py
```

Expected: **63 passed**.

## Edge cases and failure paths already covered above
- Invalid granularity, invalid instrument name formats, bad/unparseable
  date strings, wrong-typed `parse_utc` input.
- Candles: length mismatch, non-increasing/duplicate time, NaN/inf price,
  OHLC invariant violation, negative volume, non-slice indexing, dtype
  coercion, single-candle series.
- Synthetic: neither/both of `n`/`end`, zero `n`, weekend-crossing
  ranges, JPY vs non-JPY default start price.

## Things this task deliberately does NOT do
- No CLI wiring (no new commands) — T2 is pure library code.
- No `fxbt.signals`/`fxbt.algorithm` (T3) — the lazy API names for those
  are unaffected; `fxbt.Candles`, `fxbt.synthetic_candles` and
  `fxbt.pip_size` already resolve through the frozen `__init__.py` from
  T1 once their modules exist, and `tests/test_public_api_lazy.py`
  (frozen, from T1) already exercises that lazily with fake modules, so
  it needed no changes here.

## CI check
After pushing, confirm the exact-head checks are green:

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
```

Expect `lint`, `test (3.11)`, `test (3.13)` and `ci` all `success` on the
PR's head commit (note: `gh pr checks` 403s on this token, use the `gh
api` form above instead).

## Repo hygiene
This task added no `.env`, no real token, and no OANDA-token-shaped
string. `tests/test_repo_hygiene.py` (frozen, from T1) already covers
this and is unaffected.
