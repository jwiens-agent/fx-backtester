# T19 — owner smoke-test script: owner guide

## What changed and why

fx-backtester now has `scripts/smoke_test.py`: a script **you** run by hand (never CI) that
checks the real OANDA demo path works end to end with your own demo token — fetch candles, run
the `sma_cross` example, and prove the local cache is actually being reused instead of re-fetching
every time. This is the T19 task from `docs/PLAN.md` (AC11): "the owner can check the real OANDA
demo path from start to finish with their own token."

It is deliberately a thin wrapper: it does not duplicate any fetch/cache/run logic, it just calls
the same `fxbt.oanda.fetcher.fetch` and `fxbt.batch.run_batch` functions the `fxbt fetch`/`fxbt
run` CLI commands use.

## How to run it on the Mac

You need a **demo** (fxpractice) OANDA account and its API token — never your live-trading token.

```bash
cd ~/path/to/fx-backtester
python3 -m venv .venv   # if you don't already have one
source .venv/bin/activate
pip install -e .

export OANDA_API_TOKEN=***            # your real demo token goes here, never typed into chat
python scripts/smoke_test.py
```

### What to expect

A successful run prints something like this (your exact candle/trade counts will differ — they
depend on real market data):

```
token: set (65 chars)
fetch: 3 page(s), 720 new candle(s) for EUR_USD H1
cache check: 0 request(s) made on the second run
out: reports/smoke-20261130T120000Z
run1: reports/smoke-20261130T120000Z/run1
  000-sma_cross-EUR_USD-H1-20261031-20261130: status=ok candles=720 trades=4 total_pips=12.3 win_rate=0.5
run2: reports/smoke-20261130T120000Z/run2
  000-sma_cross-EUR_USD-H1-20261031-20261130: status=ok candles=720 trades=4 total_pips=12.3 win_rate=0.5
```

Exit code is `0`. The two runs (`run1`/`run2`) should report identical stats — that's expected
(it's the same cached data run through the same algorithm twice), and the `cache check: 0
request(s)` line is the proof the second run never touched the network.

### Checking it without a token (the "fails cleanly" case)

```bash
unset OANDA_API_TOKEN
python scripts/smoke_test.py
```

Expected: it exits with a non-zero code and prints one line to stderr mentioning
`OANDA_API_TOKEN` (something like `smoke_test: OANDA_API_TOKEN is not set (environment or
.env)`). Nothing else is printed — no stack trace, no attempt to reach the network.

## Step-by-step manual checks

1. **Run it with a real demo token** (above). Expect exit code `0` and the output shape shown
   above, with a `cache check: 0 request(s) made on the second run` line.
2. **Run it again with a real demo token, same defaults.** This time `fetch:` should report far
   fewer (often `0`) new candles, because yesterday's fetch already covered most of the range —
   proof the cache persists across separate runs of the script, not just within one run.
3. **Run it without a token** (above). Expect a clear one-line error and a non-zero exit, no
   traceback.
4. **Try a bad instrument**: `python scripts/smoke_test.py --instrument EURUSD` (note: no
   underscore — the instrument format check only rejects strings that don't match
   `BASE_QUOTE`; a syntactically valid but nonexistent pair like `NOT_REAL` passes this check
   and only fails later, at OANDA, with a 401/error). Expect a clear error naming the
   instrument (`invalid instrument name 'EURUSD'; expected the form 'BASE_QUOTE', e.g.
   'EUR_USD'`), exit code `2`, and no `token:` line at all (the script checks the instrument
   name before it ever looks at your token).
5. **Try pointing at the live host** (do **not** use your live token — this is just testing the
   refusal):
   `OANDA_API_URL=https://api-fxtrade.oanda.com python scripts/smoke_test.py`. Expect it to
   refuse with a message mentioning "live host", exit code `2`, before any request is made.
6. **Run it twice into the same `--out` directory** without deleting anything in between:
   `python scripts/smoke_test.py --out reports/same-dir` twice in a row. The second invocation
   should refuse with "already exists and is not empty" rather than overwriting your first run's
   reports.

## Files worth reading in the diff, in order

1. `scripts/smoke_test.py` — the script itself. Read top to bottom: argument parsing and input
   validation first, then the five numbered steps (token check, fetch, run, run-again-with-a-
   failing-transport, print results).
2. `tests/test_smoke_script.py` — the offline test suite. Worth reading `_success_handler` (the
   fake OANDA server) and `test_second_run_detects_a_broken_cache_reuse_mutant` (the test that
   proves the cache-reuse check actually does something, by simulating a broken cache check and
   confirming the script fails loudly instead of silently passing).
3. `docs/tasks/t_e0d0276f/TEST_HANDOFF.md` — the full test-by-test breakdown for the tester.

## Known limits / not tested

- The automated tests never make a real network call (by design — see the offline guard in
  `tests/conftest.py`), so the actual real-OANDA-demo happy path is only exercised when *you* run
  the script by hand with a real token. The manual checks above are how you verify that path.
- `sma_cross`'s trade count/stats from real demo data are not deterministic (they depend on
  current market prices), so nothing in the automated suite asserts specific numbers for a real
  run — only that the offline, mocked run completes and reports `status=ok`.
- The script always runs the `sma_cross` example with its defaults; it is not meant to be a
  general-purpose "run any algorithm against real data" tool (that's what `fxbt run` is for).
