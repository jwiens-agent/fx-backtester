# Owner guide: fix/fetch-short-page

## What changed, and why

You found this yourself testing against the real OANDA demo API: a multi-year
`fxbt fetch` stopped after about two pages (~10,000 candles) but the cache
recorded the *entire* requested range as covered. A later backtest ran
straight through the resulting hole with no error.

The cause was in `src/fxbt/oanda/fetcher.py`: `fetch_candles`'s pagination
loop treated *any* page shorter than `PAGE_SIZE` (5000) as proof that OANDA
had no more data. That is wrong — OANDA can (and, per your report, does)
return a short page while there is much more data still to come. Once that
happened, the fetcher stopped asking for more and `fetch()` still recorded
the whole originally-requested range as "covered," because nothing told it
otherwise.

The fix: a short page no longer ends pagination by itself. Pagination now
only stops when:
- the server returns a genuinely **empty** page, or
- the last candle on the page reaches or passes the requested `to`, or
- an incomplete (`complete: false`) candle is seen (there is nothing to
  fetch past "now").

If pagination instead runs past a generous page-count safety bound (sized to
tolerate pages as small as half of `PAGE_SIZE`, so this fix itself doesn't
cause false alarms), `fetch_candles` now raises `PaginationError` and
**nothing is stored** for that gap — no partial, falsely-covered range is
ever written to the cache. Before this fix, that bound existed too, but a
short page would always "succeed" before the bound was ever reached, so the
bound's guarantee ("never silently truncate") didn't actually hold for this
case.

A second, independent safety net was added: after every fetch, if candles
came back, the fetcher checks that the first candle isn't surprisingly late,
and that no gap between any two consecutive stored candles is surprisingly
wide (more than 2x the granularity, or more than 10 days, whichever is
larger) relative to what you asked for. This is a `WARNING` in the log
only — it never fails the fetch — and a plain weekend/holiday gap (up to
about a week) will never trigger it, and neither will an ordinary monthly
(`M`) candle-to-candle gap (28-31 days, comfortably under the `M`-specific
threshold of 2x granularity = 62 days); only a genuinely unusual gap will.

**Correction round 1 (this update):** two defects found in review are now
fixed, and both have tests: (1) the gap-WARNING above originally used a
fixed 10-day threshold for *every* granularity, so it logged a false
WARNING on every single consecutive pair of monthly candles — now fixed to
use the same `max(2 * granularity, 10 days)` threshold as the first-candle
check; (2) a 200 response body without a `candles` list at all (e.g. `{}`,
`{"candles": null}`, or an error body) was silently treated as "no more
data" and the range was marked covered anyway — it now raises
`PaginationError` instead, and stores nothing for that gap, the same as any
other abnormal pagination termination. A genuine `{"candles": []}` is
unaffected and still means "end of data" as before.

## Important: your existing cache may be wrong

**Any cache directory that was filled by fetching a long range with the old
code may be falsely marked as fully covered when it is not.** This is
exactly the bug you found: the coverage file says "done," but the data
underneath stops early.

Cache layout (from `src/fxbt/cache.py`):

```
<cache_dir>/
  oanda/
    instruments.json
    <INSTRUMENT>/<GRANULARITY>/
      coverage.json
      <YYYY>.npz
```

For every instrument/granularity pair you fetched a long range for before
this fix (your M15 report mentioned it ending around May 2019 when you
expected data through 2026), delete that pair's folder and re-fetch. With the
default cache directory:

```bash
# Example: EUR_USD M15, with the default cache directory (./.fxbt/cache)
rm -rf ./.fxbt/cache/oanda/EUR_USD/M15

# Then re-fetch the full range you originally wanted:
fxbt fetch -i EUR_USD -g M15 --from 2019-01-01 --to 2026-01-01
```

If you used a custom `--cache-dir` or `$FXBT_CACHE_DIR`, substitute that path
instead of `./.fxbt/cache`. `instruments.json` (the pip-size lookup cache)
does not need to be touched — only `coverage.json`/`*.npz` pairs under the
instrument/granularity folders you suspect.

If you aren't sure which pairs are affected, the safest thing is to delete
the whole `<cache_dir>/oanda/` tree and re-fetch everything; `fetch` only
requests what's actually missing, so a clean re-fetch costs you one full
download per instrument/granularity, not repeated work later.

## How to run it on the Mac

```bash
cd fx-backtester   # repo root
git fetch origin
git checkout fix/fetch-short-page
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q          # should print "1415 passed"
ruff check src tests          # should print "All checks passed!"
```

This whole PR is tested only against fakes — **no code here was run against
the real OANDA API** (same as everywhere else in this repo). The real-API
behavior described above (OANDA serving a short page while more data
remains) is inferred from what you observed, not something I could reproduce
or verify live.

## Manual checks you can do yourself

1. **Run the new regression tests directly** and read their names — they're
   written to describe the bug:
   ```bash
   python -m pytest tests/oanda/test_fetcher.py -k short_page_truncation -v
   ```
   Expect 4 passes: `..._a_cursor_counted_page_still_returns_all_candles`,
   `..._b_irregular_random_short_pages_cover_everything`,
   `..._c_short_page_then_real_empty_page_is_the_only_way_to_finish`,
   `..._d_non_terminating_server_raises_and_caches_nothing`.

   Correction round 1 adds two more groups of regression tests, covering the
   two defects described above:
   ```bash
   python -m pytest tests/oanda/test_fetcher.py -k "integrity_check" -v
   python -m pytest tests/oanda/test_fetcher.py -k "malformed_second_page or empty_candles_list_still" -v
   ```
   Expect 3 passes for the first (monthly candles: 0 warnings; a 12-day H1
   hole: exactly 1 warning; a plain weekend gap: 0 warnings) and 4 passes for
   the second (3 malformed-body cases that must raise, plus the genuine
   empty-list case that must not).

2. **See the bug reproduce on the old code, for your own confidence.** Stay
   on `fix/fetch-short-page` (do NOT switch to `main` -- the new tests only
   exist on this branch). Apply this one-line change to
   `src/fxbt/oanda/fetcher.py` (restores the old stop condition):
   ```python
   # find this line, right after `include_first = False`:
   stop = False
   # change it back to:
   stop = len(page_candles) < PAGE_SIZE
   ```
   Then run:
   ```bash
   python -m pytest tests/oanda/test_fetcher.py -k "short_page_truncation_a or short_page_truncation_b" -v
   ```
   Expect **2 failures**: `..._a_cursor_counted_page_still_returns_all_candles`
   and `..._b_irregular_random_short_pages_cover_everything`. Then restore the
   real fix:
   ```bash
   git checkout -- src/fxbt/oanda/fetcher.py
   ```
   (Checking out `main` first and running the same `-k` filter there selects
   **0 tests**, because those test files don't exist on `main` -- that is not
   a way to see the bug reproduce. If you'd rather look at `main`, bring the
   new tests over first: `git checkout fix/fetch-short-page --
   tests/oanda/test_fetcher.py`, then run the same `-k` filter against
   `main`'s `fetcher.py`.)

3. **Delete and re-fetch a real cache folder**, with a real token, for a
   long range on an instrument you care about, and confirm `fetch`'s printed
   summary and `missing_intervals`/`load_candles` now agree with the amount
   of real history you expect (this is the one check I genuinely cannot do
   for you, since it needs your OANDA demo token and network access).

## Files worth reading, in order

1. `src/fxbt/oanda/fetcher.py` — the actual fix: the pagination stop
   condition, the (doubled) page-count safety bound, and the new log-only
   candle-time integrity check.
2. `tests/oanda/test_fetcher.py` — new tests (a)-(d) at the bottom of the
   file, under the "fix/fetch-short-page regression tests" header; also two
   small existing-test updates (page counts changed by one because a final
   empty page is now required to confirm real end of data).
3. `tests/cli/test_fetch_cli.py` and
   `tests/test_t12_correction_round1_tester_verification.py` — two existing
   test fakes that (coincidentally) looked like a "stuck" server once short
   pages stopped ending pagination by themselves; both are now realistic,
   cursor-aware fakes that correctly terminate.
4. This file and `docs/tasks/t_e84bfc69/TEST_HANDOFF.md`.

`docs/PLAN.md` was intentionally left untouched (§3.8's stop-condition list
is stale after this fix; the architect is amending it separately).

## Known limits / not tested

- Nothing here was run against the real OANDA API; everything is checked
  against fakes, per the test fixtures described above.
- The page-count safety bound assumes a real page never contributes fewer
  than half of `PAGE_SIZE` *new* candles on average over a whole fetch. If a
  future OANDA response pattern is even more degenerate than that (e.g.
  genuinely 1 new candle per page over a very long range), a legitimate
  fetch could still hit the bound and raise `PaginationError` rather than
  truncate silently — which is the safe failure mode this fix is built
  around, but it does mean such a fetch would need to be split into smaller
  windows (as you were already doing as a workaround) until the bound is
  revisited.
- The candle-time integrity check only logs a `WARNING`; it does not fail a
  fetch, store partial data differently, or alert through any channel other
  than the log. It is a bug/anomaly detector for you to notice while reading
  logs, not an enforcement mechanism.
