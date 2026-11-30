# OWNER_GUIDE: T10 — OANDA client

Card: t_4c99d2a4. Branch: `feat/t10-oanda-client`. Corrected in round 1
(card t_3a9eb401) — see the note below.

## What changed and why

This adds the one piece of fx-backtester that is allowed to touch the
network: `fxbt.oanda.client.OandaClient`, plus `fxbt.oanda.secrets` for
handling the API token safely. Nothing fetches candles yet (that's T12);
this task only builds the guarded HTTP layer everything else will sit on
top of.

Three safety properties were the whole point, per `SPEC.md` AC3 and
`docs/PLAN.md` §3.8:

1. **The live OANDA host can never be used, by accident or on purpose.**
   Only `https://api-fxpractice.oanda.com` (the demo/practice API) is
   accepted. There is no flag, env var, or config value that can make the
   real-money host work — setting one just gets you a clear error instead.
2. **Every outgoing request is checked before it leaves**, not just
   trusted: only `GET`, and only three known paths. The check runs twice —
   once on the caller's string (fast, clear messages for the common
   mistakes), and again on the actual `httpx.Request` object right before
   it is sent, because the library itself can turn a string that looks
   safe into a request that is not (URL normalization, percent-encoding).
   The account ID in the third path has to look like OANDA's own
   `NNN-NNN-N+-NNN` form, and the instrument name in the candles path has
   to look like `EUR_USD` — neither is something a caller can craft to
   break the URL.
3. **The API token never appears anywhere a human might see it by
   accident** — not in a log line (from the `fxbt` logger *or any of its
   `fxbt.*` children*, since a plain per-logger filter does not cover
   those), not in an exception message (including OANDA's own error body
   text, scrubbed for every status code), not in `repr()` of the client
   object. The token itself must be clean, printable ASCII with no
   whitespace — a value loaded from a CRLF-saved `.env` file or a
   careless copy/paste is cleaned up automatically; anything else is
   refused loudly before any request is ever built.

On top of that, the client retries the usual transient failures (rate
limiting, 5xx, connection timeouts) with backoff, and refuses to retry the
ones that will never succeed (401, 403, 404, bad requests, and a locally
malformed request).

> **Correction round 1 note:** the first version of this task had two real
> bugs here, found in architect review: a token with a trailing
> CR/LF/space could leak into an exception message through a genuine
> network-stack error, and the account-ID slot in the request guard
> didn't actually constrain anything. Both are fixed now (see "Files
> worth reading" below); this guide and its manual checks describe the
> fixed behavior.

## How to run it on the Mac

```
cd ~/path/to/fx-backtester
git fetch origin
git checkout feat/t10-oanda-client
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expect `410 passed`. There is no CLI command to try yet (`fxbt fetch` is
still the T1 stub that prints "not implemented yet" — that's wired up in
T12). What you're checking here is the one layer underneath it.

## Step-by-step manual checks

These are quick ways to see the behavior directly in a Python shell
(`.venv/bin/python`), without a real token or any network access — the
test suite's network guard would block a real call anyway.

1. **Live host is refused.**
   ```python
   from fxbt.oanda.client import OandaClient, LiveHostRefused
   try:
       OandaClient("fake-token", base_url="https://api-fxtrade.oanda.com")
   except LiveHostRefused as e:
       print(e)
   ```
   Expected: a message saying fx-backtester only supports the demo API and
   the live host is refused. No exception other than `LiveHostRefused`.

2. **The token never shows up in `repr()`.**
   ```python
   from fxbt.oanda.client import OandaClient
   import httpx
   client = OandaClient("my-secret-token-xyz", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
   print(repr(client))
   ```
   Expected: `OandaClient(base_url='https://api-fxpractice.oanda.com')` —
   `my-secret-token-xyz` does not appear anywhere.

3. **Only GET on three paths is allowed, and a sneaky path is refused too.**
   ```python
   client._guard_request("GET", "/v3/accounts")       # fine, no exception
   client._guard_request("POST", "/v3/accounts")      # raises RequestRefused
   client._guard_request("GET", "/v3/orders")          # raises RequestRefused
   client._guard_request("GET", "/v3/accounts/../instruments")  # raises RequestRefused (round 1 fix)
   ```

4. **Missing token fails loudly, offline — independent of any local `.env`.**
   This uses an explicit nonexistent `dotenv_path` so the result does not
   depend on whether you happen to have a `.env` file in your current
   directory (the old version of this guide did not do this, and would
   silently pick up a real `.env` if one existed):
   ```python
   from fxbt.oanda.secrets import load_token, MissingToken
   try:
       load_token(env={}, dotenv_path="/nonexistent/.env")
   except MissingToken as e:
       print(e)
   ```
   Expected: `OANDA_API_TOKEN is not set (environment or .env)`.

5. **A malformed token is refused with a value-free message (round 1).**
   ```python
   from fxbt.oanda.secrets import load_token, MalformedToken
   try:
       load_token(env={"OANDA_API_TOKEN": "abc\x01def"})
   except MalformedToken as e:
       print(e)
   ```
   Expected: `OANDA_API_TOKEN is malformed (must be printable ASCII
   without whitespace)` — note this is a `MissingToken` subclass, so any
   code (T12's CLI) that catches `MissingToken` to map it to exit code 2
   handles this case the same way, without needing to know about it
   specifically. A token with only a trailing CR/LF/space, by contrast,
   is cleaned up automatically and does **not** raise:
   ```python
   load_token(env={"OANDA_API_TOKEN": "my-secret-token-xyz\r\n"}).reveal()
   # -> 'my-secret-token-xyz'
   ```

## Files worth reading, in order

1. `src/fxbt/oanda/secrets.py` — the `Secret` wrapper (now validating its
   input is clean printable ASCII), `.env` parsing, `load_token`'s
   strip-then-validate step, and the round-1 redaction mechanism: a
   process-wide `logging.LogRecordFactory` wrapper that scrubs every
   `fxbt`/`fxbt.*` record, installed once, that never raises. Read this
   first; `client.py` builds on it.
2. `src/fxbt/oanda/client.py` — the actual client: host validation
   (`validate_base_url`/`resolve_base_url`), the two-layer request-time
   guard (`_guard_request` on the caller's string, `_guard_built_request`
   on the actual `httpx.Request` right before it is sent - the
   authoritative one), the throttle, and the retry loop in `get_json`
   (now never retrying `httpx.LocalProtocolError`, and never putting raw
   httpx/httpcore exception text into a log line or an `OandaHTTPError`).
3. `tests/oanda/conftest.py` — the fake clock/sleep helpers every retry
   test uses to run instantly and deterministically instead of actually
   sleeping, plus (round 1) a real loopback `HTTPServer` fixture used by
   the tests that have to drive the actual network stack.
4. `tests/oanda/test_client.py` — read the acceptance-criteria tests in
   order; they mirror the `docs/PLAN.md` §3.8/T10 bullet list almost
   one-to-one. The token-safety and request-guard sections grew
   substantially in round 1 - look there first if you're checking the
   correction.
5. `tests/oanda/test_secrets.py` — the narrower unit tests for the pieces
   `client.py` depends on.

## Known limits / not tested here

- There is no live network test and never will be for this task — T19 (the
  owner's smoke-test script) is where a real demo token gets exercised
  manually, not in CI. The round-1 loopback tests use a real local HTTP
  server, not the real OANDA API.
- Candle fetching, pagination and the cache are **not** part of this task
  (T11/T12). `OandaClient.get_json` is a generic "GET this allowlisted
  path, get JSON back" primitive; nothing here knows what a candle looks
  like.
- The retry backoff's jitter uses `numpy.random.default_rng`, which is
  injectable for tests but not seeded by default in production use — two
  real runs will sleep slightly different amounts under retry, which is
  intentional (the point of jitter is to avoid synchronized retries), not
  a determinism bug.
- The 20 requests/second throttle is enforced per `OandaClient` instance
  only (in-process), not across multiple processes. That matches the
  architecture (§2.1: only the parent process ever creates an
  `OandaClient`), so it's not a gap for this project, but it's worth
  knowing if `OandaClient` is ever reused somewhere that assumption no
  longer holds.
- `Retry-After` is only parsed as a plain number of seconds (what OANDA
  actually sends); an HTTP-date value would be ignored and fall back to
  the computed exponential backoff instead of erroring. A non-finite
  value (`nan`/`inf`) is now treated as absent rather than crashing
  `time.sleep` (round 1, m2) - this one non-blocking item was cheap
  enough to include.
- The other non-blocking review items (m3-m5, m7, the extra mutant-
  hardening tests, DN3) were left as deliberate follow-ups: they are
  real but lower-value findings that would have delayed this correction
  round without changing any of the R1-R5 safety guarantees.
