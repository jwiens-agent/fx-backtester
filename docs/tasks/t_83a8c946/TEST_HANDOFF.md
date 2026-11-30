# T2 correction round 1 — Tester handoff (card t_83a8c946)

Branch: `feat/t2-core-data` (pushed as a fast-forward from
`wt/t_83a8c946`). PR: https://github.com/jwiens-agent/fx-backtester/pull/4.

This round implements all 9 required changes from the architect decision
(`https://github.com/jwiens-agent/fx-backtester/pull/4#issuecomment-7274485665`),
fixing M1-M4 and the minors from the review
(`https://github.com/jwiens-agent/fx-backtester/pull/4#issuecomment-7274398243`).
Frozen files (`docs/PLAN.md`, `src/fxbt/__init__.py`, `cli.py`,
`__main__.py`, `commands/`, `tests/conftest.py`, `pyproject.toml`,
`.github`, `README.md`) are unchanged — confirmed with
`git diff --name-only origin/main...HEAD -- <frozen paths>` (empty).

## Setup (exactly as typed)

```
cd .worktrees/t_83a8c946        # or wherever this branch is checked out
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## What changed, file by file

- `src/fxbt/candles.py`
  - Volume: explicit, kind-aware validation (`_as_volume`). Integer
    dtypes cast directly (after an overflow check for unsigned types);
    float dtypes are accepted only if every value is finite *and*
    integral; everything else (bool, string, object) is rejected. No
    unchecked `astype(int64)` anywhere.
  - Time: `_as_time` rejects `NaT` at any index (names the index),
    accepts `datetime64` of any unit or integer epoch seconds, and
    requires the cast to second resolution to be lossless (round-trips
    back to the original unit exactly) or raises naming the index.
  - Every column must be 1-D (`_require_1d`), or the column is named in
    the error.
  - `_as_readonly` now always makes a fresh copy (`np.array(arr,
    copy=True)`) before freezing, so construction never flips the
    `writeable` flag on an array the caller still holds, and mutating
    the caller's original array after construction cannot change the
    `Candles` object.
  - `@dataclass(frozen=True, eq=False)`: `==` and `hash()` now use
    identity instead of raising on the ndarray fields.
  - `__getitem__` builds the sliced `Candles` directly via
    `object.__new__` + `object.__setattr__`, bypassing
    `__init__`/`__post_init__` entirely, so slicing is a cheap,
    revalidation-free view (still read-only, still shares memory).
- `src/fxbt/instruments.py`
  - `_INSTRUMENT_RE.fullmatch(...)` (was `.match(...)` with a `$`
    anchor, which let a trailing newline through).
  - New `validate_instrument_name` is called at the top of both
    `fallback_pip_size` and `resolve_pip_size`, so the name is checked
    on every path, including the "oanda" source path.
  - New `_oanda_pip_size` helper reads the JSON with
    `encoding="utf-8"`, catches `ValueError` (covers `JSONDecodeError`
    and `UnicodeDecodeError`, both subclasses) and `OSError`, and
    requires: top level is a dict, `instruments` is a dict, the entry
    is a dict, and `type(pipLocation) is int` (rejects `bool` and
    `float` explicitly). An `OverflowError` from `10.0 ** pipLocation`
    is caught too. Any of these falls back instead of raising.
- `src/fxbt/synthetic.py`
  - Per-candle sigma is now `_ANNUAL_VOL * sqrt(step_s /
    seconds_per_year)` with `_ANNUAL_VOL = 0.08`, instead of a fixed
    `_DEFAULT_SIGMA`. Regime drift sd is `sigma / sqrt(_REGIME_LEN)`.
    Wicks are scaled to `sigma`, not a fixed `_WICK_SCALE`.
  - `start_price` is validated: must be a finite number `> 0`
    (`ValueError` otherwise); `n` must be a real `int`, not `bool`
    (`TypeError` otherwise).
- `src/fxbt/timeutil.py`
  - `parse_utc` floors with `math.floor(dt.timestamp())` instead of
    `int(...)` (which truncates toward zero and rounds pre-epoch
    fractional seconds the wrong way).
  - `to_iso` raises `TypeError` for `bool` and `ValueError` for `NaT`,
    on top of the existing int/datetime64 handling.
- Tests: `tests/test_candles.py`, `tests/test_instruments.py`,
  `tests/test_synthetic.py`, `tests/test_timeutil.py` gained new cases
  (64 total added this round; see "Test cases and acceptance criteria"
  below). `tests/test_t2_tester_handoff.py`'s
  `test_half_open_range_documented_in_granularity_module` (vacuous: it
  only checked a date-arithmetic identity) was replaced with
  `test_half_open_range_excludes_end_and_last_candle_precedes_it`, which
  actually calls `synthetic_candles(start, end)` and checks every
  emitted time is `< end`.
- Docs: `docs/tasks/t_5ff5e04e/OWNER_GUIDE.md` and
  `docs/tasks/t_5ff5e04e/TEST_REPORT.md` were corrected in place (real
  test count, no continuity-enforcement claim, `np.True_` output, an
  accurate synthetic-model description, and an addendum marking the
  superseded coverage/handoff-quality claims). This file and
  `docs/tasks/t_83a8c946/OWNER_GUIDE.md` are new, for this round.

## Test cases and the acceptance criterion each covers

All commands below run from the repo root with `.venv/bin/...`.

### 1. Volume dtype (M1) — `tests/test_candles.py`

| Test | Input | Expected |
|---|---|---|
| `test_fractional_float_volume_raises` | `[1.7, 2.5, 3.9, 1.0, 1.0]` | `ValueError` naming `volume` |
| `test_negative_float_volume_raises_even_when_truncation_would_hide_it` | `[1.0, -0.5, 3.0, 1.0, 1.0]` | `ValueError` naming `volume` (must not become `[1, 0, 3, 1, 1]`) |
| `test_nan_volume_raises_without_relying_on_the_platform_cast` | `[1.0, nan, 3.0, 1.0, 1.0]` | `ValueError` naming `volume` |
| `test_inf_volume_raises_without_relying_on_the_platform_cast` | `[1.0, inf, 3.0, 1.0, 1.0]` | `ValueError` naming `volume` |
| `test_string_volume_raises` | `["1","2","3","4","5"]` | `ValueError` naming `volume` |
| `test_bool_volume_raises` | `[True, False, True, True, True]` | `ValueError` naming `volume` |
| `test_integral_float_volume_is_accepted` | `[1.0, 2.0, 3.0, 4.0, 5.0]` | constructs; `c.volume.dtype == int64`, values `[1,2,3,4,5]` |

Run: `.venv/bin/pytest -q tests/test_candles.py -k volume`  (**11 passed**
at the current head, after correction round 2 added the int64-boundary
and index-asserting cases)

### 2. Time validation (M2, m3) — `tests/test_candles.py`

| Test | Input | Expected |
|---|---|---|
| `test_nat_time_raises_naming_index[0/2/4]` | `NaT` at index 0, 2, or 4 | `ValueError` naming `time` and that index |
| `test_float_time_raises` | `[0.0, 60.0, ...]` | `ValueError` naming `time` |
| `test_string_time_raises` | ISO date strings | `ValueError` naming `time` |
| `test_integer_epoch_seconds_time_is_accepted_as_datetime64_s` | int64 epoch seconds | constructs; `c.time.dtype == datetime64[s]` |
| `test_lossless_nanosecond_time_is_accepted_and_cast_to_seconds` | `datetime64[ns]`, no sub-second remainder | constructs; cast to `[s]` |
| `test_lossy_nanosecond_time_raises` | `datetime64[ns]` with a `+500ms` offset at index 1 | `ValueError` naming `time` and index `1` |
| `test_2d_time_column_raises_naming_the_column` | `time` reshaped to `(5,1)` | `ValueError` naming `time` |
| `test_2d_price_column_raises_naming_the_column` | `close` reshaped to `(5,1)` | `ValueError` naming `close` |

Run: `.venv/bin/pytest -q tests/test_candles.py -k "time or 2d"`  (**13
passed** at the current head, after correction round 2 added the
`INT64_MIN`-epoch and overflow-wrap cases)

### 3. Instrument names (M3, m1) — `tests/test_instruments.py`

| Test | Input | Expected |
|---|---|---|
| `test_fallback_pip_size_rejects_trailing_newline` | `"USD_JPY\n"`, `"EUR_USD\n"` | `ValueError` |
| `test_resolve_pip_size_rejects_trailing_newline_with_no_cache_dir` | `"USD_JPY\n"` | `ValueError` |
| `test_resolve_pip_size_validates_name_on_the_oanda_path` | `"eur/usd"` and `"EUR_USD\n"` with a cache dir that *has* a matching entry for `EUR_USD` | `ValueError` (name checked before the oanda lookup) |
| `test_resolve_pip_size_falls_back_on_corrupt_json` | `"{not valid json"` | `(0.0001, "fallback")` |
| `test_resolve_pip_size_falls_back_on_non_utf8_bytes` | `b"\xff\xfe\x00bad"` | `(0.0001, "fallback")` |
| `test_resolve_pip_size_falls_back_on_malformed_shapes` (parametrized) | top-level list; `instruments` as a list; entry as a string; `pipLocation` as a string/null/bool/float; `pipLocation=4000` (overflows `10.0**x`) | each: `(0.0001, "fallback")` |

Run: `.venv/bin/pytest -q tests/test_instruments.py`

### 4. OHLC invariant mutants (M4) — `tests/test_candles.py`

| Test | Setup | Expected |
|---|---|---|
| `test_low_between_open_and_close_on_up_candle_raises` | up candle (`open < close`), `low` strictly between them | `ValueError` naming `low` and the index (would pass a `lower_bound = close` mutant) |
| `test_low_between_close_and_open_on_down_candle_raises` | down candle (`close < open`), `low` strictly between `close` and `open` | `ValueError` naming `low` (would pass a `lower_bound = open` mutant) |
| `test_high_between_open_and_close_on_up_candle_raises` | up candle, `high` strictly between `open` and `close` | `ValueError` naming `high` (would pass an `upper_bound = open` mutant) |
| `test_high_between_close_and_open_on_down_candle_raises` | down candle, `high` strictly between `close` and `open` | `ValueError` naming `high` (would pass an `upper_bound = close` mutant) |

Run: `.venv/bin/pytest -q tests/test_candles.py -k between`

### 5. Ownership, slicing, equality (DN2, DN4/m2, DN5) — `tests/test_candles.py`

| Test | Expected |
|---|---|
| `test_callers_array_is_still_writeable_after_construction` | after `Candles(**arrays)`, every original input array still has `flags.writeable is True` |
| `test_mutating_callers_array_after_construction_does_not_change_candles` | mutating the caller's original `open` array after construction leaves `c.open` unchanged |
| `test_slice_shares_memory_with_parent_for_every_column` | `np.shares_memory(sliced.<col>, c.<col>)` is `True` for every column |
| `test_equality_and_hash_do_not_raise_and_use_identity` | `c1 == c1` is `True`, `c1 == c2` (distinct instances) is `False`, `hash(c1)` does not raise |

Run: `.venv/bin/pytest -q tests/test_candles.py -k "writeable or mutat or shares_memory or equality"`

### 6/7. Synthetic volatility and remaining Build items (DN1, m4, m5) — `tests/test_synthetic.py`

| Test | Expected |
|---|---|
| `test_one_million_m1_candles_stay_within_realistic_band_of_start_price[seed 0-4]` (`perf`-marked) | `0.5*start_price <= close.min()` and `close.max() <= 2.0*start_price` for 1,000,000 M1 EUR_USD candles |
| `test_h1_six_month_close_range_is_under_3000_pips[seed 0-4]` | H1 EUR_USD 2024-01-01..2024-07-01 close range `< 3000` pips |
| `test_start_price_zero_raises` / `test_start_price_negative_raises` / `test_start_price_nan_raises` | `ValueError` |
| `test_n_as_bool_raises` / `test_n_as_float_raises` | `TypeError` |
| `test_existing_determinism_ohlc_and_speed_guarantees_still_hold` | same-seed determinism, OHLC-on-5000-candles, and the <1s/1M budget all still pass after the rescale |
| `test_some_volume_is_at_least_3x_the_median_volume` | `volume.max() >= 3 * median(volume)` over 20,000 candles |
| `test_spike_rate_is_higher_on_top_decile_range_candles_than_bottom_decile` | over 50,000 candles, the rate of `volume > 2*median` is higher in the top range decile than the bottom |
| `test_more_than_one_drift_regime_is_present` | per-regime mean log-return is not all one sign/value. **Superseded in correction round 2**: this assertion is vacuous (always true); replaced by `test_drift_regime_variance_ratio_exceeds_one_point_five` (variance-ratio > 1.5 for seeds 0-4), see `docs/tasks/t_a2405916/`. |
| `test_every_wick_is_non_negative` | `high - max(open,close) >= 0` and `min(open,close) - low >= 0` everywhere |
| `test_unaligned_end_rounds_up_to_cover_the_full_range` | `00:00:00` → `00:10:30` at M1 gives **11** candles, last at `00:10:00` |

Run: `.venv/bin/pytest -q tests/test_synthetic.py` (full module runs in well
under a second except the two `perf`-marked parametrized cases, which
generate 5 x 1,000,000 candles and still finish in a couple of seconds).

### 8. timeutil edges (m6) — `tests/test_timeutil.py`

| Test | Input | Expected |
|---|---|---|
| `test_parse_utc_floors_fractional_seconds_after_the_epoch` | `"2024-01-01T00:00:00.9"` | `2024-01-01T00:00:00` |
| `test_parse_utc_floors_fractional_seconds_before_the_epoch` | `"1969-12-31T23:59:59.5"` | `1969-12-31T23:59:59` (not `1970-01-01T00:00:00`, which `int()`-truncation would give) |
| `test_parse_utc_lowercase_z_suffix_accepted` | `"2024-01-01T12:00:00z"` | `2024-01-01T12:00:00` |
| `test_to_iso_rejects_nat` | `np.datetime64("NaT", "s")` | `ValueError` |
| `test_to_iso_rejects_bool` | `True`, `False` | `TypeError` |

Run: `.venv/bin/pytest -q tests/test_timeutil.py`

### 9. Vacuous test replacement (m8) — `tests/test_t2_tester_handoff.py`

`test_half_open_range_excludes_end_and_last_candle_precedes_it`: generates
`synthetic_candles(start="2024-01-01T00:00:00", end="2024-01-01T00:10:30",
granularity="M1")` and asserts every emitted time is `< end` and the last
candle's time is strictly before `end`.

## Edge cases and failure paths already checked

- Overflow guard in volume for `uint64` values above `int64` max (covered
  by the "value exceeds int64 range" branch in `_as_volume`; not separately
  parametrized since `uint64` inputs are rare, but exercised by the type
  logic — verify manually if you want extra coverage: `np.array([2**63],
  dtype=np.uint64)` as `volume` must raise).
- `resolve_pip_size` with `cache_dir=None` still validates the name
  (`test_resolve_pip_size_rejects_trailing_newline_with_no_cache_dir`).
- `n=0` and negative `n` (pre-existing `test_zero_n_raises` /
  `test_synthetic_zero_n_raises` still pass unchanged).

## Full suite

```
.venv/bin/pytest -q
```

Expected: **291 passed** at the current head (feat/t2-core-data after
correction round 2), 0 failed, 0 skipped. No warnings.

```
.venv/bin/pytest -q -m "not perf"
```

Expected: **285 passed, 6 deselected**.

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Expected: both clean ("All checks passed!" / "24 files already formatted").

## CI

Exact-head CI must show `lint`, `test (3.11)`, `test (3.13)` and `ci` all
green:

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
```

Use the commit SHA recorded in the completion handoff for this card (the
developer commit on `feat/t2-core-data` after this round's push).
