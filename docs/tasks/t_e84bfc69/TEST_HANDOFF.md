# Tester handoff: fix/fetch-short-page (card t_e84bfc69)

## Setup (exactly as typed)

```bash
cd fx-backtester/.worktrees/t_e84bfc69      # or wherever you checked out fix/fetch-short-page
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Full suite

```bash
python -m pytest -q
```
Expected: `1415 passed` (0 failed, 0 errors). (Correction round 1, card
t_b0e1682d, added R1/R2/m1-m5 fixes and tests on top of this round's work;
see `docs/tasks/t_b0e1682d/TEST_HANDOFF.md` for that round's own test list.)

```bash
ruff check src tests
```
Expected: `All checks passed!`

## The specific regression tests to verify (acceptance criteria)

All four live in `tests/oanda/test_fetcher.py`, in the block headed
`# fix/fetch-short-page regression tests (card t_e84bfc69).` near the end of
the file.

```bash
python -m pytest tests/oanda/test_fetcher.py -k short_page_truncation -v
```
Expected: 4 passed.

| Test | What it tests | Input | Expected result | Acceptance criterion |
|---|---|---|---|---|
| `test_short_page_truncation_a_cursor_counted_page_still_returns_all_candles` | A fake server (`CursorCountsTowardPageServer`) that returns `PAGE_SIZE - 1` (4999) candles on every continuation page, mimicking the owner's real-OANDA observation that the cursor candle "counts toward" `count`. | 25,000-candle range, M1 granularity, single `fetch_candles()` call. | All 25,000 candles present, in order, no duplicates; `result.coverage_end` equals the full requested `to`. | Req. 3(a): "a 25,000-candle range must come back with all 25,000 candles, no gaps, and coverage covering the full range." |
| `test_short_page_truncation_b_irregular_random_short_pages_cover_everything` | A fake server (`IrregularShortPageServer`, seed `68`, min page size 1000) that serves a random page size between 1000 and `PAGE_SIZE` every call. | 30,000-candle range, M1 granularity. | All 30,000 candles present, sorted, unique; the sanity check confirms the fake actually produced short pages (`min(page_sizes) < PAGE_SIZE // 2`) and more than 2 requests were made. | Req. 3(b): "all candles present, sorted, unique" over an irregular-short-page, >=30,000-candle range. (Correction round 1 / m2: seed and min page size changed from the original `20240521`/`1` to `68`/`1000`, which needs 8 pages against a bound of 14 — a 6-page margin, not the original's exact-bound coin flip; see `docs/tasks/t_b0e1682d/`.) |
| `test_short_page_truncation_c_short_page_then_real_empty_page_is_the_only_way_to_finish` | A plain `FakeCandleServer` with only 50 real candles, fetched through the higher-level `fetch()` (cache-backed) over a far longer requested range (10,000 hours). | `fetch()` call, then a second identical `fetch()` with a client that raises on any call. | First fetch: `new_candles == 50`, `covered == [(start, to)]` (coverage recorded up to the full requested `to`, because the server genuinely ran out of data via an empty page). Second fetch: 0 pages, 0 new candles, 0 client calls (cache fully satisfied). | Req. 3(c): short page + genuine empty page before `to` → fetch completes, coverage ends at `to`, and the second identical fetch makes 0 requests. |
| `test_short_page_truncation_d_non_terminating_server_raises_and_caches_nothing` | A `StuckServer` that always returns the exact same full page (time=0 repeated), so the cursor never advances. | `fetch()` call over a 100,000-second H1 range. | `fetch()` raises `PaginationError`; `<cache_dir>/oanda` does not exist on disk at all afterward; `missing_intervals` for the full requested range still reports the whole range as missing. | Req. 3(d): a non-terminating server raises `PaginationError` and the cache holds no new coverage. |

### Mutant check (do this — it's the core of the fix)

Confirm (a) and (b) genuinely fail on the pre-fix stop condition. In
`src/fxbt/oanda/fetcher.py`, inside `fetch_candles`'s loop, find:

```python
        stop = False
        if last_time_s is not None and last_time_s >= to_s:
```

Temporarily change the first line to:

```python
        stop = len(page_candles) < PAGE_SIZE
```

Then run:
```bash
python -m pytest tests/oanda/test_fetcher.py -k "short_page_truncation_a or short_page_truncation_b" -v
```
Expected: **2 failed** (both assert fewer candles than requested — e.g.
`assert 9999 == 25000` for (a), a similar shortfall for (b)). This confirms
these two tests actually catch the original bug, not just the API surface.
**Revert the change** (`stop = False`) before moving on; (c) and (d) are
intentionally unaffected by this particular mutant (they test the
end-of-data and non-terminating-server paths respectively, which never
depended on the removed condition).

## Existing-test changes (why the numbers moved)

Three previously-passing tests now expect one additional page/request,
because a short page is no longer sufficient on its own to end pagination —
a final, genuinely empty page is now required to confirm real end of data:

- `tests/oanda/test_fetcher.py::test_pagination_over_12345_candles_gives_3_data_pages_plus_empty`
  (renamed in correction round 1 from `..._gives_3_pages`, since it asserts
  4 pages, not 3 — see m3 in `docs/tasks/t_b0e1682d/`)
  — `result.pages` changed from 3 to 4 (page 3, with 2345 candles, is short
  but real data continues logically to need one more empty-page check).
- `tests/oanda/test_fetcher.py::test_retries_happen_inside_pagination_on_a_503`
  — `result.pages` changed from 2 to 3, and the fake handler now returns a
  genuine empty page on the 3rd+ call instead of repeating page 2 forever
  (which would have become an infinite loop / `PaginationError` under the
  fix, since the old handler ignored `from` entirely past the first retry).
- `tests/oanda/test_fetcher.py::test_fetch_stores_candles_and_a_second_identical_fetch_makes_zero_requests`
  — `result.pages` changed from 1 to 2 (the 20-candle page is short of
  `PAGE_SIZE`; one more empty-page request now confirms end of data).

Two more test files needed their **fakes** fixed, independent of any
assertion changes, because their fakes happened to always re-serve the same
data once a cursor passed the end of their master list (previously masked
because the old short-page stop condition ended pagination before the flaw
could matter):

- `tests/cli/test_fetch_cli.py` — `_success_handler` was a static handler
  that ignored the `from`/`includeFirst` params entirely; it's now a
  bisect-based, cursor-aware fake (`_SUCCESS_ROWS`/`_SUCCESS_TIMES`) that
  correctly returns an empty page once its 5-candle master list is
  exhausted.
- `tests/test_t12_correction_round1_tester_verification.py` —
  `_LookupFailsServer.get_json`'s `idx` lookup defaulted to `0` (not
  `len(self._rows)`) when the cursor wasn't found by exact string match,
  which re-served the *entire* dataset forever once the cursor passed the
  last row. Fixed to search by epoch-second comparison (`r[0] > from_s`,
  defaulting to `len(self._rows)`), matching real OANDA continuation
  semantics.

None of these three changes alter what real behavior is being verified;
they only make the fakes behave like a real OANDA server would (eventually
returning nothing more), which the old, buggy fetcher never required of
them.

## Edge cases / failure paths explicitly covered

- Real end of data mid-range, well before the requested `to` (test c).
- A server that never advances at all (test d) — confirms `PaginationError`
  propagates through `fetch()` and leaves **zero** new coverage, not a
  partial one.
- A page bound sized for pages as short as `PAGE_SIZE // 2`-candles-per-page
  (see `_MIN_NEW_CANDLES_PER_PAGE` in `fetcher.py`) — verified empirically:
  test (a) needs 7 pages against a bound of 13, and test (b) stays under its
  bound of 15 for the fixed seed used.
- The candle-time integrity check (item 4 of the card) was verified manually
  (not via an automated test, since it is log-only and has no return-value
  or exception effect to assert on): a 2-day weekend-style gap logs nothing,
  a 12-day gap between consecutive candles logs one `WARNING`, and a first
  candle 15 days after the requested start logs one `WARNING`. If you want
  an automated `caplog`-based test for this, it would be a reasonable
  follow-up but was not required by the card's acceptance criteria.

## What I could NOT verify

I cannot call the real OANDA API from this environment. Every claim about
real OANDA server behavior (serving a short page while more data remains,
or OANDA's exact off-by-one pattern) is the owner's own inference from their
demo-API testing, carried into these tests as a documented assumption, not
something verified against a live server. The real-world fix should be
validated by the owner re-running a long-range fetch against their own demo
token, as described in `docs/tasks/t_e84bfc69/OWNER_GUIDE.md`.
