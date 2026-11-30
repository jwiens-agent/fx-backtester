# T12 — Fetcher and `fxbt fetch`: owner guide

## What changed and why

Before this card, `fxbt fetch` just printed "not implemented yet" and exited. This card makes
it real: `fxbt fetch` now downloads OANDA candles into the local on-disk cache, a page at a
time, and only fetches the parts of the date range it does not already have cached. It also
looks up and remembers each instrument's pip size the first time it is used, so later backtests
know, for example, that USD_JPY moves in 0.01 steps while EUR_USD moves in 0.0001 steps.

Two pieces were built:

1. `fxbt.oanda.fetcher` — the actual download/pagination logic (no CLI, pure Python).
2. `fxbt.commands.fetch` — the `fxbt fetch` command line, which wires a real OANDA token and
   the fetcher together.

## How to run it on the Mac

```
cd <path to the repo, on the feat/t12-fetch branch>
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

You should see `702 passed`. Everything in this card runs entirely offline in automated
tests — no real OANDA account or token is used anywhere in the test suite.

To actually exercise it with your own real OANDA **demo** token (optional, not required for
review), from a normal terminal (not inside pytest):

```
export OANDA_API_TOKEN=<your demo token>
.venv/bin/fxbt fetch -i EUR_USD -g H1 --from 2024-01-01 --to 2024-01-08 --cache-dir /tmp/fxbt-demo-cache
```

You should see one line like:

```
EUR_USD H1: 1 page(s), 120 new candle(s), covered [2024-01-01T00:00:00Z, 2024-01-08T00:00:00Z)
```

(The exact candle count depends on market hours; FX is closed over the weekend, so a
full week of H1 candles is around 120, not the 168 you'd get from 24x7.)

Run the exact same command again — it should print:

```
EUR_USD H1: 0 page(s), 0 new candle(s), covered (already covered; 0 requests made)
```

That second run proves the cache is actually being used (no new network calls for data you
already have).

> **Note (correction round 1, card t_e7e93321):** the 168 figure above originally counted a
> full 24x7 week; FX is closed at the weekend, so a real EUR_USD H1 week is about 120 candles,
> not 168. This has been corrected above. See `docs/tasks/t_e7e93321/OWNER_GUIDE.md` for the
> fixes made in that round (B1, B2, B3 and test-hardening T1-T3 from the architect's decision
> on PR #10).

## Step-by-step manual checks

1. **Missing token.** Run `fxbt fetch -i EUR_USD -g H1 --from 2024-01-01` with
   `OANDA_API_TOKEN` unset. Expected: exits with code 2, and stderr says
   `OANDA_API_TOKEN is not set (environment or .env)`. No network attempt is made.
2. **Bad instrument/granularity.** Run `fxbt fetch -i NOTREAL -g H1 --from 2024-01-01`
   (token set to anything). Expected: exits 2 immediately with a message naming the bad
   instrument, before anything else happens.
3. **Live host refused.** Run
   `OANDA_API_URL=https://api-fxtrade.oanda.com fxbt fetch -i EUR_USD -g H1 --from 2024-01-01`.
   Expected: exits 2 with a message about the live host being refused. This is a hard safety
   rail — there is no flag that enables the live host.
4. **Cache reuse (with a real demo token).** As shown above: fetch a range, then fetch it
   again. The second run should show `0 page(s), 0 new candle(s)`.
5. **`--config` is not implemented yet.** Run `fxbt fetch --config anything.yaml`. Expected:
   exits 2 with a message saying config-file fetches are not implemented yet. This is expected
   and documented — see "Known limits" below.

## Files worth reading, in order

1. `src/fxbt/oanda/fetcher.py` — the core logic. Start with `fetch()` (the high-level entry
   point: what's missing? fetch it, store it, resolve pip size) then `fetch_candles()` (the
   actual page-by-page download loop).
2. `src/fxbt/commands/fetch.py` — the command line: argument parsing, token/host checks, then
   calling `fetch()` once per instrument × granularity and printing a one-line summary.
3. `tests/oanda/test_fetcher.py` — exercises the fetcher directly with fake in-memory OANDA
   servers (no real network, ever).
4. `tests/cli/test_fetch_cli.py` — exercises the command line, both in-process (with a fake
   transport) and via a handful of real subprocess calls that never reach the network (they
   only exercise paths — like the missing-token and live-host checks — that fail before any
   request would be sent).

## Known limits, and what was not tested

- **`fxbt fetch --config FILE` is not implemented.** The run-config file format
  (`fxbt.config`) is built three tasks later (T14). This card's job per the plan was only the
  flags form (`-i`/`-g`/`--from`/`--to`); giving `--config` now is a clear usage error (exit 2)
  rather than a silent no-op or a throwaway parser that T14 would replace anyway.
- **No test here drives a real network call to OANDA.** Every test uses either an in-memory
  fake OANDA server, `httpx.MockTransport`, or (for a couple of subprocess tests) a path that
  fails validation before any request would be sent. This matches the project's offline-tests
  rule; the retry/backoff and token-safety mechanics themselves were already proven against a
  real HTTP stack (via a loopback server) in T10's test suite, which this card reuses by
  calling the same `OandaClient`.
- Two pre-existing T1-era tests (`tests/test_smoke.py`,
  `tests/test_t1_tester_handoff.py`) were updated because they asserted the literal
  "not implemented yet" stub text for `fetch`, which this card intentionally replaces. The
  `TEST_HANDOFF.md` in this folder explains exactly what changed in each and why no coverage
  was lost.
