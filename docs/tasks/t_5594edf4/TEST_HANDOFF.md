# TEST_HANDOFF — T3 correction round 1 (card t_5594edf4)

Branch: `feat/t3-signals-algorithm` (pushed from `wt/t_5594edf4`), on top
of `96ca860..1a532d8` (T1, T2, T3 original implementation, T3 tester
verification). PR #5: https://github.com/jwiens-agent/fx-backtester/pull/5

This round fixes the two blocking findings from the round-1 review
(B1, M1) and the recommended non-blocking fixes (m2, D2, D3/m3), plus a
data-dependent parity test, per the architect decision
https://github.com/jwiens-agent/fx-backtester/pull/5#issuecomment-7276219109.

## Setup (exact commands)

```
cd <worktree for feat/t3-signals-algorithm>
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` → "All checks passed!"; `ruff format --check` →
"32 files already formatted" (no reformat diff); `pytest -q` → **393
passed**, 0 failed, 0 errors, 0 skipped (363 before this round + 30
added in this round: 3 in `tests/test_testing.py`, 27 in
`tests/test_algorithm.py`).

This round touches only `src/fxbt/algorithm.py`, `src/fxbt/testing.py`,
`tests/test_algorithm.py`, `tests/test_testing.py` and
`docs/tasks/t_ca97aa12/*` (refreshed stale counts) plus this new
`docs/tasks/t_5594edf4/*`. No frozen file changed — confirm with
`git diff main --stat` and that none of `docs/PLAN.md`, `SPEC.md`,
`src/fxbt/__init__.py`, `src/fxbt/cli.py`, `src/fxbt/__main__.py`,
`src/fxbt/commands/`, `tests/conftest.py`, `pyproject.toml`, `.github/`
or `README.md` appear. `src/fxbt/signals.py` is also unchanged this
round (the architect's D3 decision keeps `Signals` mutable and puts the
revalidation in `compute_signals` instead).

## What changed and why (map to the required-change list)

1. **B1 — `src/fxbt/testing.py`, `assert_no_lookahead`.** `size` is now
   compared between the prefix and full runs **only at indices where the
   full series' `action` is LONG or SHORT** (computed from the array
   already confirmed equal to the prefix's `action`). Previously every
   index was compared with `np.array_equal`, so a NaN size during
   warm-up (no entry yet) always failed, even for honest algorithms,
   because `NaN != NaN`.
2. **M1 — `src/fxbt/algorithm.py`, the `on_candle` adapter.** Every
   return value is now validated by `_validate_on_candle_action` /
   `_validate_on_candle_size` *before* it is written into the result
   arrays, instead of being written straight into a pre-typed numpy
   array (which silently coerced `1.5`/`True`/`"1"` into `LONG`, and let
   `257`/`"buy"`/`[1, 1.0]` raise raw, unnamed numpy exceptions).
   - Wrong type (not `int`/`np.integer` for action, not a real number for
     size, or `bool`) → `TypeError`.
   - Wrong value (action not in `{0, 1, -1, 2}`; LONG/SHORT size not
     finite and `> 0`) → `ValueError`.
   - Every message contains the algorithm name and the index `i`.
3. **D3/m3 — `src/fxbt/algorithm.py`, `_revalidate_signals`.**
   `compute_signals` now revalidates the `Signals` result (from either
   `signals()` or the `on_candle` adapter) before returning it:
   `action` must still be a 1-D `int8` array with values in the valid
   set; `size` must still be a 1-D `float64` array of the same length;
   entry sizes must still be finite and `> 0`. This catches a result
   that was mutated after construction (e.g. `sig.action[0] = 7` or
   `sig.size = sig.size.astype(int)`), which previously reached the
   caller unchecked.
4. **D2 — `src/fxbt/algorithm.py`, `_to_snake_case`.** The default name
   derivation now uses two regex passes
   (`([A-Z]+)([A-Z][a-z])` then `([a-z0-9])([A-Z])`) instead of a single
   per-letter boundary, so acronym runs collapse correctly: `SMACross`
   and `SmaCross` both give `sma_cross`, not `s_m_a_cross`.
5. **m2 — `src/fxbt/algorithm.py`, `_has_own_on_candle`.**
   `compute_signals` now treats the inherited `Algorithm.on_candle` stub
   (which always raises `NotImplementedError`) as absent, the same as a
   duck-typed class with no `on_candle` at all. A subclass that overrides
   neither `signals` nor `on_candle` now raises `TypeError` naming the
   algorithm, instead of calling the inherited stub and getting a bare,
   unnamed `NotImplementedError`.
6. **Parity (data-dependent).** Added
   `test_on_candle_matches_vectorized_on_data_dependent_synthetic_series`:
   a 250-candle synthetic series, a trailing-z-score rule (LONG/SHORT/CLOSE
   depend on the data, sized by the trailing standard deviation, so size
   also varies with the data), computed both as a vectorized `signals()`
   and as an equivalent `on_candle()`. Asserts the two are exactly equal,
   and that the result contains at least one LONG, one SHORT, one CLOSE
   and one size != 1.0 — replacing the old parity test whose signals did
   not depend on the data at all.

## Test cases and what they cover

### `tests/test_testing.py` (B1)

1. `test_assert_no_lookahead_passes_with_nan_size_during_warmup` — a
   causal algorithm whose `size` is NaN before index 10 (no entries
   there) and a real trailing mean afterward → `assert_no_lookahead`
   passes. Input: a `signals()`-form algorithm; 40 synthetic candles.
   Expected: no exception. Covers B1(a).
2. `test_assert_no_lookahead_passes_with_on_candle_close_and_nan_size` —
   an `on_candle` algorithm returning `(Signals.CLOSE, nan)` at index 5
   and `(Signals.LONG, 2.0)` at index 2, `None` elsewhere, on 20
   candles. Expected: no exception (CLOSE is not an entry, so its NaN
   size is never compared). Covers B1(b).
3. `test_assert_no_lookahead_still_detects_size_lookahead_at_entries` —
   `action` is LONG from index 10 on (NaN size before that); size at
   entries is `abs(roll(close, -1)) + 1` (peeks one candle ahead), on 40
   candles. Expected: `AssertionError` matching
   `"entry_size_cheater.*size"` (regex, case-sensitive). Covers B1(c):
   confirms the fix did not become vacuous — a genuine entry-size
   lookahead is still caught.

### `tests/test_algorithm.py`

**D2 — snake_case table** (`test_default_name_snake_cases_acronyms_correctly`,
parametrized over 5 cases): `SmaCross`→`sma_cross`, `SMACross`→`sma_cross`,
`RSIReversion`→`rsi_reversion`, `DonchianAtr`→`donchian_atr`,
`MyAlgo`→`my_algo`. Each class has a `signals()` that returns an invalid
type, so `compute_signals` raises `TypeError` and the error message is
asserted (via `match=`) to contain the expected snake_case name.

**m2** (`test_subclass_overriding_neither_method_raises_type_error`): an
`Algorithm` subclass that overrides neither `signals` nor `on_candle` →
`compute_signals` raises `TypeError` matching `"bare_subclass"`.

**M1 — parametrized return-value table**
(`test_on_candle_invalid_return_values_raise_naming_algo_and_index`, 12
cases): `1.5`, `True`, `"1"`, `257`, `3`, `"buy"`, `[1, 1.0]`,
`(LONG, True)`, `(LONG, nan)`, `(LONG, 0)`, `(LONG, -1)`, `(LONG, "2")`.
Each is returned by `on_candle` at index 1 of a 4-candle run. Expected:
the listed `TypeError`/`ValueError` is raised, the message matches
`"bad_return_algo"`, and `"index 1"` appears in the message.
`test_on_candle_accepts_numpy_int_action_and_valid_sized_tuple`
(parametrized over `np.int8(1)` and `(Signals.SHORT, 2)`): both are
accepted without error.

**D3/m3 — revalidation** (6 tests, each mutates a `Signals` object
*after* construction and returns it from `signals()`, then asserts
`compute_signals` raises `ValueError` naming the algorithm):
`test_revalidation_rejects_mutated_action_dtype` (action cast to
float64), `..._mutated_action_bool_dtype` (action cast to bool),
`..._out_of_range_action_value` (`action[0] = 7`),
`..._wrong_length_size_array` (`size` sliced one shorter than `action`),
`..._mutated_size_int_dtype` (`size` cast to `int64`),
`..._nan_entry_size_set_after_construction` (a LONG entry's `size` set
to NaN after `Signals.__init__` already validated it as finite).

**Parity** (`test_on_candle_matches_vectorized_on_data_dependent_synthetic_series`,
described above): 250 candles, vectorized vs. `on_candle`, action and
size arrays equal, and at least one LONG, SHORT, CLOSE and size != 1.0
all present.

## Full suite

```
.venv/bin/pytest -q
```
Expected: **393 passed**, 0 failed, 0 errors, 0 skipped.

## Edge cases / failure paths already covered (this round, on top of round 0)

- NaN/inf size where there is no entry (passes); NaN/inf size at an
  entry (still rejected, both by `Signals.__init__`/`_revalidate_signals`
  and by `assert_no_lookahead` when it is lookahead-dependent).
- Every type/value class of bad `on_candle` return listed in the
  architect's table, plus the two "must accept" cases
  (`np.int8(1)`, `(SHORT, 2)`).
- A `Signals` result mutated after construction in six different ways
  (dtype of either array, out-of-range action value, wrong `size`
  length, non-finite entry size).
- A subclass that defines neither contract method (not just one that
  defines a non-callable attribute, already covered in round 0).

## What to re-verify independently (don't just trust the numbers above)

- Re-run `pytest -q` yourself and confirm **393 passed**, 0 failed, 0
  errors, 0 skipped.
- Mutant-kill B1: in `src/fxbt/testing.py`, change
  `mismatch = entry_mask & (prefix_size != expected_size)` to
  `mismatch = prefix_size != expected_size` (drop the `entry_mask`
  gate). Confirm `test_assert_no_lookahead_passes_with_nan_size_during_warmup`
  and `test_assert_no_lookahead_passes_with_on_candle_close_and_nan_size`
  then fail, and `test_assert_no_lookahead_still_detects_size_lookahead_at_entries`
  still passes either way (proves the regression tests are not vacuous).
- Mutant-kill M1: in `src/fxbt/algorithm.py`'s
  `_normalize_on_candle_result`, remove the two validation calls
  (`action = _validate_on_candle_action(...)` /
  `size = _validate_on_candle_size(...)`) and return the raw values
  unchanged. Confirm all 12 cases in
  `test_on_candle_invalid_return_values_raise_naming_algo_and_index`
  then fail with "DID NOT RAISE".
- Confirm `git diff main --stat` touches only the files listed under
  "What changed and why" above — nothing under any frozen path.
- Confirm CI is green on the exact PR head commit:
  `gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"`
  should show `lint`, `test (3.11)`, `test (3.13)` and `ci` all
  `success`, where `<SHA>` is the commit this round pushed to
  `feat/t3-signals-algorithm` (not the pre-round-1 `1a532d8`).
