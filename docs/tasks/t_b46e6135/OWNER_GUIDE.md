# T12 correction round 2 — owner guide

## What changed and why

`fxbt fetch` could crash with a raw Python traceback instead of just downloading data, in a
fairly common situation: asking for candles starting partway through a bar that's still
forming (e.g. "fetch today" on daily candles, or `--from` falling inside the current H4 or
weekly bar, or — the regression test in this round — `--from` a few minutes into the
current hourly candle).

The cause: OANDA's API, when you ask for candles starting at a given time, hands back the
candle that *covers* that start time, even if that candle actually started a bit earlier.
If that covering candle also happens to be the one still forming right now (incomplete),
the code recorded "we've covered up through the start of that incomplete candle" — which is
*before* the time you asked to start from. The cache's bookkeeping treats "covered end
before covered start" as invalid and raises an error, and that error wasn't being caught
anywhere, so the whole command died with a stack trace, downloaded nothing, and (if you'd
asked for several instruments/granularities) skipped every remaining one too.

The fix is one line: when recording how far the fetch actually got, never let that go
*before* the start time you asked for. If it would, record a zero-length "covered" range
right at the start instead. The practical effect: the command now prints `0 new candle(s)`
instead of crashing, and the very next time you run it, it just tries again from the same
start time (nothing was skipped or silently dropped — it just couldn't get anything useful
yet because the data is still forming).

## How to run it on the Mac

```
cd /path/to/fx-backtester   # the feat/t12-fetch checkout, at this round's head
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

You should see `702 passed`. Everything here runs entirely offline — no real OANDA account
or network call is involved in the automated test suite.

## Step-by-step manual checks

1. **The crash is actually gone.** Run `fxbt fetch` asking for data starting a few seconds
   ago (inside the current hour's still-forming candle):
   ```
   .venv/bin/fxbt fetch -i EUR_USD -g H1 --from "$(date -u -v-5S +%Y-%m-%dT%H:%M:%SZ)" \
       --cache-dir /tmp/fxbt-check
   ```
   (On Linux, use `date -u -d '5 seconds ago' +%Y-%m-%dT%H:%M:%SZ` instead of `-v-5S`.)
   You need a real `OANDA_API_TOKEN` env var for this (it's a real network call to OANDA).
   Expected: a line like `EUR_USD H1: 1 page(s), 0 new candle(s), covered ...` — no
   traceback, exit code 0 (`echo $?`). Before this round's fix, this would end in a raw
   Python stack trace mentioning `ValueError: store: covered end must not be before
   covered start`.
2. **Run it again immediately.** Same command again. Expected: it tries again (because the
   coverage it recorded was zero-width), and once that hour's candle actually completes on
   OANDA's side, a later run of the same command will pick it up.
3. **Confirm the regression test actually catches the bug.** This doesn't need a network
   call — it's the offline unit test:
   ```
   .venv/bin/pytest tests/oanda/test_fetcher.py::test_fetch_from_inside_the_forming_candle_does_not_raise_and_covers_nothing -v
   ```
   Expected: 1 passed. Then, to see it actually mattered, temporarily break the fix and
   watch the same test fail:
   ```
   sed -i '' 's/coverage_end_s = max(start_s, min(coverage_end_s, incomplete_seen_at))/coverage_end_s = min(coverage_end_s, incomplete_seen_at)/' src/fxbt/oanda/fetcher.py
   .venv/bin/pytest tests/oanda/test_fetcher.py::test_fetch_from_inside_the_forming_candle_does_not_raise_and_covers_nothing -v
   # Expect: 1 failed, with a ValueError in the traceback.
   git checkout -- src/fxbt/oanda/fetcher.py
   ```

## Files worth reading, in order

1. `src/fxbt/oanda/fetcher.py` — the actual fix: one line, clamping the recorded coverage
   end up to at least the requested start.
2. `tests/oanda/test_fetcher.py` — the new `fetch()`-level regression test
   (`test_fetch_from_inside_the_forming_candle_does_not_raise_and_covers_nothing`), plus a
   rename of an existing test whose name overstated what it checks (N-4).
3. `tests/cli/test_fetch_cli.py` — the same scenario through the real CLI entry point with
   the real clock, plus a new test for `--from`/`--to` both in the future (N-3).
4. `tests/test_t12_correction_round1_tester_verification.py` — two small nits from the
   reviewer: a docstring that had the client's behavior backwards, and a test whose
   "makes no requests" claim was only provable with a recording client, not a raising one.
5. `docs/tasks/t_e7e93321/` and `docs/tasks/t_570578fa/` (`OWNER_GUIDE.md`/`TEST_HANDOFF.md`)
   — stale test-count corrections carried over from round 1's review (N-1/N-2), plus the
   literal CLI output text fix (N-6).

## Known limits / not tested

- The CLI regression test (`test_fetch_from_inside_the_forming_candle_exits_0_with_no_traceback`)
  uses the real system clock rather than a frozen one, by design (it exercises the exact
  "real wall-clock time is inside the current bar" scenario). There's a theoretical,
  extremely narrow race if the test happens to run in the exact instant the hour rolls
  over, but the window is a few seconds wide and the risk is negligible.
- The "zero-width `[start, start)` covered interval" summary line case (what the CLI prints
  when `covered` comes back zero-width) is a cosmetic follow-up the architect already
  deferred as a separate item (C3); it's not part of this round's required fix.
- This round does not touch any frozen file (`docs/PLAN.md`, `SPEC.md`,
  `src/fxbt/cli.py`, `__init__.py`, `__main__.py`, `oanda/client.py`, `oanda/secrets.py`,
  `cache.py`, `tests/conftest.py`, `tests/oanda/conftest.py`, `pyproject.toml`, `.github`,
  `README.md`) — confirmed with `git diff origin/main...HEAD -- <those paths>` being empty.
