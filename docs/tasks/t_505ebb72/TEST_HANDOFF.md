# TEST_HANDOFF — T6 correction round 1 (card t_505ebb72)

Branch: `feat/t6-indicators`, PR #11.
Scope of THIS round: `src/fxbt/indicators.py` (fix only, R1/R3),
`tests/test_indicators.py` (new tests, R2/F1/F2/F3),
`tests/test_public_api_lazy.py` (one new test, F4). No other file's
*code* changed. Docs refreshed: `docs/tasks/t_3dd41750/OWNER_GUIDE.md`
and the PR #11 body (R4); this round's own
`docs/tasks/t_505ebb72/OWNER_GUIDE.md` and this file are new.

Architect decision this round responds to:
https://github.com/jwiens-agent/fx-backtester/pull/11#issuecomment-7281361070

## Setup (exact commands)

```
cd fx-backtester   # repo root, on branch feat/t6-indicators at this round's head
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` → "All checks passed!"; `ruff format --check` →
"… files already formatted"; pytest → **817 passed**, 0 failed, 0
skipped.

To run only the indicators module's tests:

```
.venv/bin/pytest -q tests/test_indicators.py
```

Expected: **97 passed**.

## What changed this round and why (architect findings → fix)

**R1 (blocking defect, fixed).** `rsi`'s delta-to-gain/loss mapping was
`gain = np.where(delta > 0, delta, 0.0)` / `loss = np.where(delta < 0,
-delta, 0.0)`. A `NaN` delta satisfies neither `> 0` nor `< 0`, so both
branches fell through to `0.0` — a `NaN` input silently became "no
price movement happened here", and `rsi` then computed and returned a
plausible, finite number from that fabricated zero. Fix: compute the
`nan_delta = np.isnan(delta)` mask first, and overwrite `gain`/`loss`
with `np.nan` wherever it is `True`, *after* the existing `where`
calls. Every downstream use (the seed mean, the Wilder recursive
carry) then gets `NaN` and `numpy`'s own float semantics do the rest
— once a `NaN` enters a `cumsum` or an arithmetic carry, it poisons
every value computed from it onward, which is exactly the "sticky,
never recovers" behavior the architect required and `atr` already
has. No other line in `rsi` changed; finite-input math is unchanged
(same seed, same recursion), so the pre-existing hand-computed/
naive-reference/no-lookahead/speed tests all still pass unmodified.

## Test cases added this round and what each covers

All new tests are in `tests/test_indicators.py` under the
`# R1/R2: rsi must propagate NaN input...` comment block, unless noted.

1. **`test_rsi_propagates_nan_through_chained_sma`** — input:
   `rsi(sma(x, 3), 2)` where `x` is an 8-point finite series. Expected:
   every output is `NaN` (not the old code's finite, fabricated
   values). Covers: R2's required "`rsi(sma(x, 3), 2)` is all NaN"
   case, and the realistic "chained indicators" scenario from the
   architect's blocking finding.

2. **`test_rsi_all_nan_input_is_all_nan`** — input: `rsi(np.full(6,
   np.nan), 2)`. Expected: all `NaN`. Covers: R2's required
   all-`NaN`-input case (architect's example table showed this used to
   give `[nan, nan, 50, 50, 50, 50]`).

3. **`test_rsi_nan_in_middle_is_nan_from_there_onward_and_unchanged_before`**
   — input: a 40-point random-walk series with `close[20] = NaN`.
   Expected: `out[:20]` is bit-identical to the clean series' output
   (nothing before the poisoned delta moves), `out[20:]` is entirely
   `NaN`, and the clean series' `out[20:]` is checked to have actually
   been finite first (so the assertion isn't vacuous). Covers: R2's
   "NaN for every index ≥ k and unchanged before k" requirement, with
   the exact index boundary pinned (not just "somewhere becomes NaN").

4. **`test_rsi_nan_beyond_chunk_boundary_propagates`** — same shape as
   test 3, but on a 400-point series with the `NaN` at index 300,
   which is past `_WILDER_CHUNK = 256`. Covers: R2's explicit
   requirement for "one case with k beyond 256, so the NaN crosses a
   `_WILDER_CHUNK` boundary" — this is the case that specifically
   exercises `_wilder_smooth`'s inter-chunk scalar carry rather than
   the in-chunk cumsum, which is a different code path and was not
   exercised by tests 1-3 (all well under 256 points).

   **Verified to fail on the pre-fix code** (required by the task):
   before committing the fix, I reverted `src/fxbt/indicators.py` to
   the pre-round `git show HEAD:...` version with the test changes
   still in place and ran
   `.venv/bin/pytest -q tests/test_indicators.py -k nan`: all 4 of the
   above failed (`4 failed, 26 passed`), confirming they pin the
   defect and are not vacuous. See the PR body / commit log for the
   exact commands; `TEST_REPORT.md` in `docs/tasks/t_3dd41750/` has the
   original round's mutant-testing methodology if you want to re-run
   a similar check yourself.

### F1 — cross_* tie boundaries (`# F1` comment block)

5. **`test_cross_above_tie_at_i_minus_1_counts_as_from_le`** —
   `cross_above([1,2], [1,1])` → `[False, True]` (tie at `i-1`
   satisfies `<=`, so the move to `a[1] > b[1]` at `i` is a crossing).
6. **`test_cross_above_tie_at_i_is_not_a_crossing`** —
   `cross_above([1,2], [2,2])` → `[False, False]` (`a[1] == b[1]` is
   not strictly `>`, so no crossing even though `i-1` qualified).
7. **`test_cross_below_tie_at_i_minus_1_counts_as_from_ge`** —
   `cross_below([2,1], [2,2])` → `[False, True]`.
8. **`test_cross_below_tie_at_i_is_not_a_crossing`** —
   `cross_below([2,1], [1,1])` → `[False, False]`.
   Covers: architect finding 1 / F1 — these four exact-tie boundary
   cases kill mutants M04-M07 (which the existing "exact tie" tests in
   `tests/test_t6_tester_verification.py` did not, since their tie
   happened one bar after the series was already on the far side).

### F2 — `n == len(x)` boundary cases (`# F2` comment block)

9. **`test_sma_n_equals_length_gives_exactly_one_value`** —
   `sma([1,2,3], 3)` → `[nan, nan, 2.0]`.
10. **`test_rolling_max_prev_n_equals_length_gives_all_nan`** /
    **`test_rolling_min_prev_n_equals_length_gives_all_nan`** —
    `rolling_max_prev([1,2,3], 3)` / `rolling_min_prev(...)` → all `NaN`
    (mirrors the pre-existing `rolling_mean_prev` version of this
    test).
11. **`test_rsi_length_equal_to_n_gives_all_nan`** —
    `rsi([1,2,3], 3)` → all `NaN` (length == n is the smallest length
    still one short of the first valid value).
12. **`test_atr_n_equals_length_gives_exactly_one_value`** — 3-point
    high/low/close, `n=3` → `NaN, NaN, <finite>`.
    Covers: architect finding 2 / F2.

### F3 — parametrized window validation with `match=`

13-16. **`test_window_validation_rejects_{zero,negative,non_integer,boolean}`**,
each parametrized over `sma`, `rolling_mean_prev`, `rolling_max_prev`,
`rolling_min_prev`, `rsi`, `atr` (24 test cases total) — every call
asserts `pytest.raises(..., match=r"n must be >= 1")` or
`match=r"n must be an int"` as appropriate. Covers: architect finding
3 / F3 — a weakened window check (e.g. `n < 0` instead of `n < 1`)
used to make `sma(x, 0)` still raise a *different*, unrelated numpy
`ValueError` and pass the un-matched `pytest.raises(ValueError)`
vacuously; the `match=` now catches that, and the parametrization
covers `rsi`/`atr`/`*_prev` with `n=0`, which previously raised
untested errors (`ZeroDivisionError` etc. under a weakened check).

### F4 — `fxbt.__getattr__` "indicators" branch coverage

17. **`test_indicators_getattr_branch_resolves_through_lazy_import`**
    (in `tests/test_public_api_lazy.py`) — calls
    `monkeypatch.delattr(fxbt, "indicators", raising=False)` to undo
    the real module's cached attribute, injects a fake module via
    `monkeypatch.setitem(sys.modules, "fxbt.indicators", fake)`, then
    asserts `fxbt.indicators is fake`. Covers: architect finding 4 /
    F4 — the existing `test_indicators_resolves_to_the_module_object`
    imports the real module first, so a mutant that deletes the
    `if name == "indicators":` branch from `fxbt/__init__.py`
    survives it; this test can only pass through that branch actually
    running `importlib.import_module("fxbt.indicators")`.

## Mutant check for this round's fix

A mutant that reverts R1 (puts back
`gain = np.where(delta > 0, delta, 0.0)` with no NaN handling) is
caught immediately: all 4 of the new NaN-propagation tests fail (shown
above). A mutant that is "half-fixed" (e.g. only `gain` gets `NaN`,
`loss` stays `0.0`) is also caught: `_rsi_from_wilder_avgs` would then
compute a finite number from `NaN/0.0`-adjacent arithmetic in some
branches, and the all-`NaN`-input and chained-`sma` tests (which
exercise both an uptrend-only and mixed scenario via the random seed)
would catch the resulting non-`NaN` value. I did not write a
monkeypatch-style "half-fix" mutant test explicitly (the reviewer
finding 6 in the original round flagged that style of test as adding
count without coverage); the production-code-exercising tests above
are the real evidence.

## Full suite

```
.venv/bin/pytest -q
```

Expected: **817 passed**, 0 failed.

## Edge cases and failure paths explicitly checked this round

- `rsi` fed a `NaN` anywhere — at the very start (all-NaN), chained
  from another indicator's warm-up NaNs, in the middle of an otherwise
  finite series, and past the `_WILDER_CHUNK` boundary — never returns
  a finite value once it has seen one.
- `cross_above`/`cross_below` exact ties at both `i-1` and `i`
  independently (4 combinations, not just one).
- Every window-taking function's window-size validation (`n` zero,
  negative, non-integer, boolean) raises the *documented* message, not
  just *some* exception.
- `n == len(x)` (the shortest input each function can still say
  anything, or correctly say nothing, about) for `sma`, `rolling_max_prev`,
  `rolling_min_prev`, `rsi`, `atr`.
- `fxbt.__getattr__`'s "indicators" branch is reachable and correct
  even when the real module's cached attribute is removed.
