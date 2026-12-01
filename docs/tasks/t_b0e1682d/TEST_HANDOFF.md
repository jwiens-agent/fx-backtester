# Test handoff: fetch fix correction round 1 (card t_b0e1682d)

Branch: `fix/fetch-short-page`, PR #23. This round implements the
architect's required changes R1, R2, R3, and folds in the non-blocking
items m1-m5 from the review report
(https://github.com/jwiens-agent/fx-backtester/pull/23#issuecomment-7298698077)
and the architect decision
(https://github.com/jwiens-agent/fx-backtester/pull/23#issuecomment-7298761887).

## Setup (exactly as typed)

```bash
cd fx-backtester   # repo root, or wherever you checked out fix/fetch-short-page
git fetch origin
git checkout fix/fetch-short-page
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Full suite

```bash
python -m pytest -q
```
Expected: `1415 passed` (0 failed, 0 errors). This is 8 more than the
previous round's 1407: 3 new R1 tests, 4 new R2 tests (1 parametrized ×3
cases + 1 guard-rail test), and 1 new `_page_bound` test (m2); no test was
removed, and 2 existing tests were renamed/widened in place (see below).

```bash
ruff check .
ruff format --check .
```
Expected: `All checks passed!` and `93 files already formatted`.

## R1: consecutive-gap WARNING must use the granularity-aware threshold

Code: `src/fxbt/oanda/fetcher.py`, `_check_candle_integrity` (~line 167).
The consecutive-gap check now compares against
`max(2 * granularity_s, _MAX_NORMAL_GAP_S)`, the same threshold the
first-candle check already used, instead of a fixed 10-day value.

```bash
python -m pytest tests/oanda/test_fetcher.py -k "integrity_check" -v
```
Expected: 3 passed —
- `test_integrity_check_monthly_candles_over_2_years_give_0_warnings`:
  input is 84 consecutive real-calendar first-of-month timestamps (2019-01
  through 2025-12, via `_month_start_times`), granularity `"M"`. Expected
  result: 0 `caplog` WARNING records containing `"gap"`. Acceptance: R1(a).
- `test_integrity_check_h1_series_with_a_12_day_hole_gives_exactly_1_warning`:
  input is 24 hourly H1 candles, a 12-day hole, then 24 more hourly
  candles. Expected result: exactly 1 `caplog` WARNING record containing
  `"gap between stored candles"`. Acceptance: R1(b).
- `test_integrity_check_a_plain_weekend_gap_gives_0_warnings`: input is 24
  hourly H1 candles, a 60-hour gap (a plain weekend), then 24 more. Expected
  result: 0 `caplog` WARNING records containing `"gap"`. Acceptance: R1(c).

**Mutant that must be killed** (verified manually this round, see below):
reverting the comparison back to the fixed `_MAX_NORMAL_GAP_S` (10 days,
instead of the computed `start_threshold_s`) makes
`test_integrity_check_monthly_candles_over_2_years_give_0_warnings` fail
with 83 unexpected WARNING records (every one of the 84 monthly candles'
28-31-day gaps exceeds the fixed 10-day threshold). To reproduce by hand:
in `_check_candle_integrity`, change
`for idx in np.where(diffs > start_threshold_s)[0]:` back to
`for idx in np.where(diffs > _MAX_NORMAL_GAP_S)[0]:`, then run the command
above — the monthly test fails; `git checkout -- src/fxbt/oanda/fetcher.py`
to revert.

## R2: a 200 body without a `candles` list must raise, never silently stop

Code: `src/fxbt/oanda/fetcher.py`, inside `fetch_candles`'s loop (~line
284). `body.get("candles") or []` is replaced by an explicit check: the
body must be a `dict` and `body["candles"]` must be a `list`, or
`PaginationError` is raised (naming the instrument and granularity, never
the body contents). A genuine `{"candles": []}` is unaffected.

```bash
python -m pytest tests/oanda/test_fetcher.py -k "malformed_second_page or empty_candles_list_still" -v
```
Expected: 4 passed —
- `test_fetch_raises_and_stores_nothing_on_a_malformed_second_page` (3
  parametrized cases: `empty-dict` = `{}`, `candles-null` =
  `{"candles": null}`, `error-message` = `{"errorMessage": "x"}`). Input:
  `fetch()` over a range far larger than a normal 10-candle first page,
  with a fake client that returns a normal first page, then the malformed
  body. Expected result: `fetch()` raises `PaginationError` whose message
  contains `"EUR_USD"` and `"H1"` and never contains `"errorMessage"`;
  afterward no `oanda/` cache directory exists at all, and
  `fxbt.cache.missing_intervals` over the *whole* originally-requested
  range (not just the second page's range) still reports it all as
  missing. Acceptance: R2's required test, exactly as specified in the
  card ("the call must raise and `missing_intervals` over the whole range
  must still report the whole range missing").
- `test_fetch_candles_an_empty_candles_list_still_ends_pagination_normally`:
  input is a normal 5-candle server; expected result: `fetch_candles`
  returns normally (not an exception) with all 5 candles and
  `coverage_end == to`. Acceptance: confirms the R2 fix does not break the
  genuine-empty-page stop condition.

**Mutant that must be killed** (verified manually this round, see below):
reverting `page_candles = body.get("candles") or []` makes all 3
parametrized cases of
`test_fetch_raises_and_stores_nothing_on_a_malformed_second_page` fail with
`Failed: DID NOT RAISE <class 'fxbt.oanda.fetcher.PaginationError'>`,
while `test_fetch_candles_an_empty_candles_list_still_ends_pagination_normally`
still passes (confirming the mutant check is specific to the malformed-body
path, not a false positive on the real empty-page case).

## R3: OWNER_GUIDE manual check 2 now actually selects tests

`docs/tasks/t_e84bfc69/OWNER_GUIDE.md` manual check 2 previously told the
owner to check out `main` and apply a one-line mutant; that selects 0 tests
on `main` (the new test file doesn't exist there) and exits 0. It is
rewritten to stay on `fix/fetch-short-page`, apply the mutant there,
expect 2 failures, then `git checkout -- src/fxbt/oanda/fetcher.py` — with
an explicit alternative path for anyone who genuinely wants to look at
`main` first (bring the test file over with
`git checkout fix/fetch-short-page -- tests/oanda/test_fetcher.py`).
`docs/tasks/t_e84bfc69/TEST_REPORT.md`'s stale "1407 passed" and its
"followed literally" claim are annotated with a correction note (not
silently rewritten, to preserve the audit trail) pointing at the new count
and this round's docs.

To verify R3 yourself: follow `docs/tasks/t_e84bfc69/OWNER_GUIDE.md`'s
manual check 2 literally, step by step. You should see exactly 2 failures
(`..._a_cursor_counted_page_still_returns_all_candles` and
`..._b_irregular_random_short_pages_cover_everything`), not 0 tests
selected.

## Non-blocking fold-ins (m1-m5)

- **m1**: the comment above the short-page regression tests
  (`tests/oanda/test_fetcher.py`, near `# fix/fetch-short-page regression
  tests`) no longer claims (c) and (d) fail on pre-fix code; it now says
  only (a) and (b) do.
- **m2**: `test_short_page_truncation_b_irregular_random_short_pages_cover_everything`
  now uses seed `68` and a 1000..`PAGE_SIZE` page-size range (instead of
  seed `20240521` and 1..`PAGE_SIZE`), which needs 8 pages against a bound
  of 14 (a 6-page margin) instead of sitting exactly on the bound by
  chance. A new direct test,
  `test_page_bound_formula_matches_ceil_estimate_over_min_new_candles_plus_2`,
  pins the `_page_bound` formula itself:
  ```bash
  python -m pytest tests/oanda/test_fetcher.py -k test_page_bound_formula -v
  ```
  Expected: 1 passed. **Mutant killed**: restoring the pre-fix minimum
  (`_MIN_NEW_CANDLES_PER_PAGE = PAGE_SIZE` instead of `PAGE_SIZE // 2`)
  makes `bound == expected` fail (the computed bound would match the "old"
  formula instead), since the test asserts the new and old formulas give
  different answers.
- **m3**: `test_pagination_over_12345_candles_gives_3_pages` is renamed to
  `test_pagination_over_12345_candles_gives_3_data_pages_plus_empty`,
  matching what it actually asserts (`result.pages == 4`).
- **m4**: the dead "not sorted" check in `_check_candle_integrity` (it ran
  on `np.argsort`'d, always-sorted output, so it could never fire) is
  removed; the docstring is updated to say `times` is always pre-sorted by
  the caller.
- **m5**: both `StuckServer` fakes (in
  `test_pagination_error_against_a_server_that_never_advances` and
  `test_short_page_truncation_d_non_terminating_server_raises_and_caches_nothing`)
  now raise `AssertionError` after 10,000 calls, so a mutant that removes
  the page-bound check fails fast with a clear assertion instead of
  hanging the test run (verified in CI's normal timeout budget; not
  independently re-timed here, since it only matters under a mutant that
  CI does not otherwise run).

D1 (the coverage-gap warning) was explicitly NOT added, per the card. D2
(cursor-advance guard) was left out, also per the card ("optional
hardening").

## Mutant verification performed this round (how, not just claimed)

All three mutants above were verified by copying the repo to a scratch
directory (`rsync`, excluding `.venv*`/`.git`), applying the mutant with a
single-line edit, and running `pytest` with `PYTHONPATH` pointed at the
scratch `src/`, then discarding the scratch copy — no application code in
the worktree was ever left modified. The scratch copy no longer exists;
reproduce with:

```bash
mkdir -p /tmp/mutant_check && rsync -a --exclude='.venv*' --exclude='.git' ./ /tmp/mutant_check/
# apply one mutant (see R1/R2 sections above for the exact one-line edits)
cd /tmp/mutant_check && PYTHONPATH=/tmp/mutant_check/src python -m pytest tests/oanda/test_fetcher.py -k <relevant filter> -v
```

## Edge cases / failure paths covered

- A genuine empty `{"candles": []}` page must still be the ordinary
  end-of-data stop (R2 guard-rail test).
- The malformed-body error message must name the instrument and
  granularity but never the raw body (checked directly in the R2 test).
- All three malformed-body shapes the architect's probe found
  (`{}`, `{"candles": null}`, `{"errorMessage": "x"}`) are parametrized,
  not just one.
- The monthly-gap test uses real calendar month boundaries (28-31 days,
  via Python's `datetime`/`date`), not a synthetic fixed step, so it
  exercises the actual variability a real "M" granularity would produce.

## What I could NOT verify

Same as every prior round: no real OANDA API call was made from this
environment. The CI check (lint, test (3.11), test (3.13), ci) on the
exact final head must still be confirmed green via `gh api
"repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"` — see
`docs/tasks/t_b0e1682d/OWNER_GUIDE.md` for the exact head and that
command's result.
