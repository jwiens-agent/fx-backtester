# T2 — Test report (card t_5ff5e04e)

> **Correction round 1 addendum (card t_83a8c946).** This report
> describes the original PR state. It is **superseded** on the coverage
> and "nothing unclear" claims below by the architect decision
> (`https://github.com/jwiens-agent/fx-backtester/pull/4#issuecomment-7274485665`,
> with the reviewer's report at comment 7274398243)
> and the fixes in correction round 1: M1-M4 and m1-m8 were real gaps
> (volume/NaT/newline validation holes, unpinned OHLC-invariant tests,
> unpinned synthetic Build items, the ownership/equality design notes,
> and the vacuous half-open test called out below). The original text is
> left as-is for history; see `docs/tasks/t_83a8c946/TEST_HANDOFF.md` for
> the correction round's own test report.

Branch: `feat/t2-core-data`. PR: https://github.com/jwiens-agent/fx-backtester/pull/4
(draft). Verified at developer head `f1e4a23e552ad18c5fda2410cccf9ea066988e40`.

## Setup (exactly as in TEST_HANDOFF.md)

```
cd .worktrees/t_5ff5e04e
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Python 3.13.18 in the venv (CI matrix covers 3.11 and 3.13).

## Independent verification approach

The developer's `TEST_HANDOFF.md` describes 63 tests across
`test_timeutil.py`, `test_instruments.py`, `test_candles.py` and
`test_synthetic.py`. Rather than only re-reading those files, I wrote a new,
independent test module, `tests/test_t2_tester_handoff.py` (58 test cases),
that re-derives and re-checks every acceptance criterion directly against
the real `fxbt.timeutil`, `fxbt.candles`, `fxbt.instruments` and
`fxbt.synthetic` modules — a hardcoded expected granularity table, hand-built
`Candles` fixtures with injected faults, a from-scratch `instruments.json`
fixture, and `np.array_equal`/`np.shares_memory` checks on synthetic output
— without reusing the developer's fixtures or assertions. No `fxbt`
submodule is faked in this file (T2's real modules exist for real import),
so the lazy-API-cache restoration rule in the card note does not apply here;
it applies to `tests/test_public_api_lazy.py`, which is frozen T1 code I did
not touch.

## Test cases and results

All commands run from `.worktrees/t_5ff5e04e` with `.venv/bin/...`.

### New tester test file

```
.venv/bin/pytest -q tests/test_t2_tester_handoff.py
```

Result: **58 passed**, 0 failed, 0 skipped, 0.27s.

| Area | Cases | Result |
|---|---|---|
| `timeutil` §3.1: granularity table, invalid-granularity error, `parse_utc` (date/naive/offset/aware/Zulu/bad-string/bad-type), `to_iso` (format, roundtrip, int epoch) | 13 | PASS |
| `instruments` §3.3: `pip_size_from_location`, `fallback_pip_size` (EUR_USD/USD_JPY/EUR_JPY/GBP_USD + malformed names), `resolve_pip_size` (no cache dir, no instruments.json, reads instruments.json, instrument missing from json) | 15 | PASS |
| `candles` §3.2: valid construction/len, read-only arrays, slice-is-view, non-slice `__getitem__` rejection, length mismatch, duplicate/decreasing time, NaN/inf price, low/high invariant violations, negative volume, first-bad-index reporting, dtype coercion, single-candle series | 16 | PASS |
| `synthetic` T2 Build/Acceptance: exactly-one-of-n/end, n/end length control, zero-n rejection, no weekend gap, `open[i]==close[i-1]`, OHLC invariants (5k and 1M candles), 1M-candle generation under 1s (`perf` marker), volume positive/int64/non-constant, same-seed byte-identical, different-seed differs, JPY/non-JPY default start price, explicit start price, result is a valid `Candles` with metadata | 14 | PASS |

Timing observed for the 1M-candle perf case in this sandbox: generation
completed well under the 1s budget (full-suite run below reports 0.44s for
all 174 tests combined, including this one).

### Developer's own new tests (as named in TEST_HANDOFF.md)

```
.venv/bin/pytest -q tests/test_timeutil.py tests/test_instruments.py \
  tests/test_candles.py tests/test_synthetic.py
```

Result: **63 passed**, matching the handoff's stated count exactly.

### Lint and format

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Result: `ruff check` → "All checks passed!". `ruff format --check` initially
flagged the new tester file as unformatted; it was reformatted with
`ruff format tests/test_t2_tester_handoff.py` before committing, and the
check is now clean (23 files already formatted).

### Full suite

```
.venv/bin/pytest -q
```

Result: **174 passed**, 0 failed, 0 skipped, 0.44s (116 pre-existing + 58 new
tester tests). No test was skipped or marked `xfail`.

## Acceptance-criteria coverage (PLAN.md §8 T2)

| Acceptance criterion | Covered by |
|---|---|
| Parsing: date, naive, offset | `test_parse_utc_date_forms_are_midnight_utc`, `test_parse_utc_naive_datetime_is_treated_as_utc`, `test_parse_utc_naive_iso_string_is_treated_as_utc`, `test_parse_utc_offset_is_converted_to_utc`, `test_parse_utc_aware_datetime_is_converted_to_utc`, `test_parse_utc_zulu_suffix_accepted` (+ developer's `test_parse_utc_*`) |
| Granularity table + invalid-value error | `test_granularity_table_covers_the_full_oanda_enum`, `test_invalid_granularity_lists_valid_values` |
| `Candles` validation for each failure, naming column + index | `test_candles_length_mismatch_names_the_column`, `test_candles_duplicate_time_names_index`, `test_candles_decreasing_time_raises`, `test_candles_nan_price_names_column_and_index`, `test_candles_inf_price_raises`, `test_candles_low_above_min_open_close_raises`, `test_candles_high_below_max_open_close_raises`, `test_candles_negative_volume_names_index`, `test_candles_reports_first_bad_index_when_several_bad` |
| Read-only arrays | `test_candles_arrays_are_read_only` |
| Slicing returns views | `test_candles_slice_is_a_view_not_a_copy` |
| Pip sizes: EUR_USD 0.0001, USD_JPY 0.01, EUR_JPY 0.01, pipLocation -4/-2 | `test_fallback_pip_size_named_pairs`, `test_pip_size_from_location` |
| Synthetic generator deterministic (same seed byte-identical, different seed differs) | `test_synthetic_same_seed_is_byte_identical`, `test_synthetic_different_seed_gives_different_data` |
| OHLC invariants hold on 1M candles | `test_synthetic_one_million_candles_ohlc_invariants_and_speed` |
| Volume is not constant | `test_synthetic_volume_is_positive_int64_and_not_constant` |
| Generating 1M candles takes under 1s | `test_synthetic_one_million_candles_ohlc_invariants_and_speed` (asserts `elapsed < 1.0`) |

No acceptance criterion from PLAN.md §8 T2 is uncovered by *some* test, but
**correction round 1 found that coverage was not pinned tightly enough**:
the OHLC-invariant tests only exercised one-sided violations (M4), and the
"volume not constant" / "OHLC invariants hold" acceptance items left the
volume dtype/NaN/inf handling (M1), several synthetic Build-list behaviors
(spikes, range correlation, regimes, wick non-negativity, unaligned `end`
rounding — m5), and the half-open-range test below (m8) effectively
unpinned. See `docs/tasks/t_83a8c946/TEST_HANDOFF.md` for the added tests
that close these gaps.

## Frozen-file and hygiene checks

```
git fetch origin -q
git diff origin/main...HEAD -- src/fxbt/cli.py src/fxbt/__init__.py tests/conftest.py docs/PLAN.md
```

Result: empty diff — `cli.py`, `src/fxbt/__init__.py`, `tests/conftest.py`
and `docs/PLAN.md` are byte-for-byte unchanged from `origin/main`, confirmed
independently (not just by re-reading the developer's claim).

`git diff origin/main...HEAD --stat` shows only additive changes: four new
`src/fxbt/*.py` modules, four new `tests/test_*.py` files, and the two docs
files under `docs/tasks/t_5ff5e04e/`. No existing file was modified.

No real OANDA token, `.env` file or network call was added; T2 is pure
library code with no I/O beyond reading an optional `instruments.json` from
a caller-supplied `cache_dir` in tests, which is exercised only with
`tmp_path` fixtures.

## CI

Exact-head CI (developer's commit `f1e4a23e552ad18c5fda2410cccf9ea066988e40`,
PR #4, draft, unchanged by this tester commit — same source tree plus the
new test file and this report):

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
```

See the completion handoff for the CI result recorded against the final
head (after the tester's commit is pushed), since GitHub Actions CI reruns
on every pushed commit, including this one.

## Things unclear or questionable in the handoff

**Superseded by correction round 1 (see addendum at the top of this file).**
The architect review found this conclusion overstated: M1-M4 (unsafe
volume `astype`, a NaT that slipped past the strictly-increasing check,
`fallback_pip_size` accepting a trailing newline via `match` instead of
`fullmatch`, and the OHLC invariant tests only exercising one-sided
cases) were real, reproducible defects, and m1-m8 covered more gaps
(malformed `instruments.json` raising raw errors, missing 1-D/NaT/lossy
time checks, unpinned synthetic spike/regime/wick/unaligned-end
behaviour, aliasing the caller's arrays, `Candles == Candles` raising,
and this file's own coverage table overstating what was tested — see
below). One small observation from the original pass, not a defect: the
handoff's "edge cases" list does not mention that `fallback_pip_size`
also rejects names with the right separator but wrong segment lengths
(e.g. `"E_USD"`, `"EUR_U"`); coverage was added for that case as well
(`test_fallback_pip_size_rejects_malformed_names`), confirming the regex
contract in §3.3 holds for those boundary cases too.
