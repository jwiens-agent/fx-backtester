# T11 — Candle cache store: owner guide

## What changed and why

This adds `src/fxbt/cache.py`, the local on-disk cache that remembers which
candle time ranges have already been downloaded from OANDA, so later tasks
(the fetcher in T12, and `fxbt run` in T15) never re-download data they
already have, and never silently use data they don't.

Concretely it adds four things:

1. **Coverage tracking** (`missing_intervals`) — given an instrument,
   granularity and a `[from, to)` window, it tells you exactly which
   sub-ranges are *not* yet cached.
2. **Storing candles** (`store`) — merges a batch of candles into per-year
   `.npz` files on disk and records the new coverage, keeping the existing
   value whenever the same timestamp is stored twice with conflicting data
   (and logging a warning when that happens).
3. **Loading candles** (`load_candles`) — reads back a `[from, to)` window
   as a normal `fxbt.Candles` object, or raises `CacheMiss` (listing the
   gaps) if any part of the window was never stored.
4. **Instrument info** (`read_instruments`/`write_instruments`) — the small
   `instruments.json` file that records OANDA's `pipLocation` per
   instrument, used elsewhere to get the exact pip size instead of a
   fallback guess.

Nothing here talks to the network or to OANDA directly — this task only
builds the storage layer. The actual HTTP fetching comes in T12.

### Why this needed extra care

The architect specifically flagged this task because the cache directory
layout uses the instrument name and granularity string directly as folder
names (e.g. `.fxbt/cache/oanda/EUR_USD/H1/...`). If those strings aren't
validated *before* being used to build a path, a malicious or buggy caller
could write outside the cache directory (e.g. instrument `"../../etc"`).
This implementation validates both values with the existing, strict
regex/table checks (`fxbt.instruments.validate_instrument_name` and
`fxbt.timeutil.granularity_seconds`) as the very first thing any cache
function does — before a single `pathlib.Path` is even constructed.

## How to run it on the Mac

```
cd fx-backtester              # wherever you have the repo checked out
git fetch origin
git checkout feat/t11-cache   # or just look at the PR
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expect: lint clean, `618 passed` (developer count on this round's head;
the tester adds further tests on top of this, so the exact count on the
PR's final head may be higher — see `TEST_REPORT.md` for that number).

## Step-by-step manual checks (what to look at, and what you should see)

You don't need a real OANDA token for any of this — it's all local file
storage. Try this in a Python shell (`.venv/bin/python3`) from the repo
root:

1. **Store some candles, then load them back.**
   ```python
   import numpy as np
   from fxbt.candles import Candles
   from fxbt.cache import store, load_candles, missing_intervals

   times = np.array([1_700_000_000 + i*3600 for i in range(5)], dtype="datetime64[s]")
   c = Candles(time=times, open=[1.1]*5, high=[1.1002]*5, low=[1.0998]*5,
               close=[1.1001]*5, volume=[100]*5, instrument="EUR_USD", granularity="H1")

   covered = (times[0], times[0] + np.timedelta64(5*3600, "s"))
   store("/tmp/fxbt-demo-cache", "EUR_USD", "H1", c, covered=covered)

   loaded = load_candles("/tmp/fxbt-demo-cache", "EUR_USD", "H1", *covered)
   print(len(loaded))   # expect: 5
   ```
   **Expected:** prints `5`, no error. Look under `/tmp/fxbt-demo-cache/oanda/EUR_USD/H1/` —
   you should see `coverage.json` and a `.npz` file named after the year.

2. **Ask what's missing.**
   ```python
   from fxbt.cache import missing_intervals
   gaps = missing_intervals("/tmp/fxbt-demo-cache", "EUR_USD", "H1",
                             times[0], times[0] + np.timedelta64(10*3600, "s"))
   print(gaps)
   ```
   **Expected:** one gap, starting right where the stored data ends (hour 5
   through hour 10) — not the whole range, since the first 5 hours are
   already covered.

3. **Try to load something not cached.**
   ```python
   from fxbt.cache import load_candles, CacheMiss
   try:
       load_candles("/tmp/fxbt-demo-cache", "EUR_USD", "H1",
                     times[0], times[0] + np.timedelta64(10*3600, "s"))
   except CacheMiss as e:
       print(e)
   ```
   **Expected:** prints a message naming the exact missing range (hours 5–10),
   not a generic error.

4. **Try a malicious instrument name.**
   ```python
   from fxbt.cache import missing_intervals
   try:
       missing_intervals("/tmp/fxbt-demo-cache", "../../../../tmp/evil", "H1",
                          times[0], times[0] + np.timedelta64(3600, "s"))
   except ValueError as e:
       print(e)
   ```
   **Expected:** a clear `ValueError` naming the bad instrument, and nothing
   new appears on disk — no `/tmp/evil` directory, nothing outside
   `/tmp/fxbt-demo-cache`.

5. **Clean up:** `rm -rf /tmp/fxbt-demo-cache`.

## Files worth reading in the diff, in order

1. `src/fxbt/cache.py` — the whole implementation. Read top to bottom: the
   module docstring explains the path-traversal-safety argument; then time
   helpers, interval arithmetic (`_normalize_intervals`/`_subtract`), the
   path builder `_dataset_dir` (the validation choke point), coverage.json
   read/write, the `.npz` shard merge logic, and finally the four public
   functions.
2. `tests/test_cache.py` — the test suite. Worth skimming the section
   headers (interval arithmetic, round trip, merging, year boundary,
   atomic writes, malicious-input/path-traversal, canary token, instrument
   registry) to see what's actually exercised.
3. `docs/tasks/t_55ef3395/TEST_HANDOFF.md` — the full test-by-test mapping
   back to the acceptance criteria in `docs/PLAN.md` §8 (T11).

## Known limits / not tested here

- This task does not touch the network or OANDA at all — the fetcher that
  actually downloads candles and calls `store()` for real is T12, not yet
  built. Everything here is exercised with hand-built `Candles` objects.
- `coverage.json`'s `price`/`alignment` fields are written as the fixed
  §3.8 constants (`price="M"`, the daily/weekly alignment dict) on every
  `store()` call, not left `null`. An existing file with a *different*
  alignment makes `store()` raise `ValueError` naming the file, before any
  shard is written, so a cache can never silently merge data recorded
  under a different alignment. An existing file with `null` alignment
  (from an older cache) is upgraded to the fixed constants on the next
  store.
- The conflict-logging test checks for the words "conflict" or "kept" in
  the log message rather than an exact string match, so a future wording
  change to the warning won't silently break that test's intent — but it
  also means a rewrite that loses the *meaning* entirely wouldn't be
  caught by wording alone (the test also checks the kept value is correct,
  which is the real assertion).
