# T11 correction round 1 — owner guide

## What changed and why

The architect reviewed PR #8 (T11, the candle cache store) and sent it
back for one real defect: `src/fxbt/cache.py`'s `coverage.json` always
wrote `"alignment": null` instead of the fixed OANDA alignment that
PLAN.md §3.7/§3.8 specifies. That matters because T12 (the OANDA fetcher,
not yet built) has no parameter to pass the alignment through `store()`,
so every cache created in v1 would have recorded `null` forever — a
format that can't be fixed later without a migration.

This round:

1. Adds two module constants to `cache.py`: `PRICE = "M"` and `ALIGNMENT`
   (the exact dict from §3.8: `dailyAlignment=17`,
   `alignmentTimezone=America/New_York`, `weeklyAlignment=Friday`).
2. `store()` now writes those constants into every `coverage.json` it
   creates or updates.
3. If an *existing* `coverage.json` has `null` price/alignment (an older
   cache), `store()` upgrades it to the fixed constants on the next call.
4. If an existing `coverage.json` has a price/alignment that is present
   but *different* from the constants, `store()` raises `ValueError`
   naming the file, before touching a single shard — so the cache can
   never silently merge data recorded under conflicting assumptions.
5. Also picked up several cheap, non-blocking test-hardening items the
   architect listed as optional (a shard-write-crash ordering test, a
   backfill-sort test, a stronger conflict test, a lower-bound test, and
   vectorizing the year computation) and fixed a stale test count in the
   docs (the architect's m8).

Nothing about the public `store`/`load_candles`/`missing_intervals` API
changed — same signatures, same behavior for correctly-formed caches.

## How to run it on the Mac

```
cd fx-backtester              # your checkout
git fetch origin
git checkout feat/t11-cache   # this round's commits are on top
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expect: both ruff commands clean, `618 passed`.

## Step-by-step manual checks

All local, no OANDA token needed. From the repo root, `.venv/bin/python3`:

1. **Store candles, then look at the raw file.**
   ```python
   import json
   import numpy as np
   from fxbt.candles import Candles
   from fxbt.cache import store

   times = np.array([1_700_000_000 + i*3600 for i in range(3)], dtype="datetime64[s]")
   c = Candles(time=times, open=[1.1]*3, high=[1.1002]*3, low=[1.0998]*3,
               close=[1.1001]*3, volume=[100]*3, instrument="EUR_USD", granularity="H1")
   covered = (times[0], times[0] + np.timedelta64(3*3600, "s"))
   store("/tmp/fxbt-demo-cache", "EUR_USD", "H1", c, covered=covered)

   print(json.load(open("/tmp/fxbt-demo-cache/oanda/EUR_USD/H1/coverage.json")))
   ```
   **Expected:** the printed dict has `"price": "M"` and
   `"alignment": {"dailyAlignment": 17, "alignmentTimezone": "America/New_York", "weeklyAlignment": "Friday"}`
   — not `null`.

2. **Try to merge in a different alignment.**
   ```python
   import json
   path = "/tmp/fxbt-demo-cache/oanda/EUR_USD/H1/coverage.json"
   cov = json.load(open(path))
   cov["alignment"]["dailyAlignment"] = 0
   json.dump(cov, open(path, "w"))

   from fxbt.cache import store
   store("/tmp/fxbt-demo-cache", "EUR_USD", "H1", c, covered=covered)
   ```
   **Expected:** raises `ValueError` naming `coverage.json` and mentioning
   "alignment" — the store is refused, nothing new is written.

3. **Clean up:** `rm -rf /tmp/fxbt-demo-cache`.

## Files worth reading in the diff, in order

1. `src/fxbt/cache.py` — look at the new `PRICE`/`ALIGNMENT` constants
   near the top, the new `_checked_coverage_for_store` helper (the
   validate-then-upgrade logic), and where `store()` now calls it before
   the shard-write loop instead of re-reading coverage at the end.
2. `tests/test_cache.py` — the new "coverage.json price/alignment" section
   (tests 14-17 in the handoff below) is the core of this round; the
   smaller additions (backfill sort, shard-crash mirror, conflict count,
   lower bound) are scattered near their existing counterparts.
3. `docs/tasks/t_55ef3395/OWNER_GUIDE.md` and `TEST_HANDOFF.md` — updated
   counts and the corrected "known limits" paragraph about
   `price`/`alignment`.

## Known limits, not tested here

- T12 (the OANDA fetcher) does not exist yet, so this is still exercised
  only with hand-built `Candles` objects — no real OANDA alignment value
  has flowed through this code end-to-end.
- Two optional items the architect flagged (m5: atomicity test for
  `write_instruments`/shards under a replace failure; m6: a non-vacuous
  canary env-var test) were left out of this round since they were
  explicitly marked non-blocking and not cheap; see `TEST_HANDOFF.md`'s
  final section.
- The `ValueError` message for a mismatched alignment/price is intentionally
  terse (names the file and the mismatched field) rather than listing a
  full diff of old vs. new — fine for a developer-facing error, but if the
  CLI ever surfaces this to end users it will need a friendlier wrapper
  (out of scope for T11).
