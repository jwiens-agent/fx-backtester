# OWNER_GUIDE: T10 — OANDA client

Card: t_4c99d2a4. Branch: `feat/t10-oanda-client`.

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
   trusted: only `GET`, only three known paths, and the instrument name in
   the candles path has to look like `EUR_USD` (not something crafted to
   break the URL).
3. **The API token never appears anywhere a human might see it by
   accident** — not in a log line, not in an exception message, not in
   `repr()` of the client object.

On top of that, the client retries the usual transient failures (rate
limiting, 5xx, connection timeouts) with backoff, and refuses to retry the
ones that will never succeed (401, 403, 404, bad requests).

## How to run it on the Mac

```
cd ~/path/to/fx-backtester
git fetch origin
git checkout feat/t10-oanda-client
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expect `361 passed`. There is no CLI command to try yet (`fxbt fetch` is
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

3. **Only GET on three paths is allowed.**
   ```python
   client._guard_request("GET", "/v3/accounts")       # fine, no exception
   client._guard_request("POST", "/v3/accounts")      # raises RequestRefused
   client._guard_request("GET", "/v3/orders")         # raises RequestRefused
   ```

4. **Missing token fails loudly, offline.**
   ```python
   from fxbt.oanda.secrets import load_token, MissingToken
   try:
       load_token(env={})
   except MissingToken as e:
       print(e)
   ```
   Expected: `OANDA_API_TOKEN is not set (environment or .env)`.

## Files worth reading, in order

1. `src/fxbt/oanda/secrets.py` — the `Secret` wrapper, `.env` parsing, and
   the logging redaction filter. Read this first; `client.py` builds on it.
2. `src/fxbt/oanda/client.py` — the actual client: host validation
   (`validate_base_url`/`resolve_base_url`), the request-time guard
   (`_guard_request`), the throttle, and the retry loop in `get_json`.
3. `tests/oanda/conftest.py` — the fake clock/sleep helpers every retry
   test uses to run instantly and deterministically instead of actually
   sleeping.
4. `tests/oanda/test_client.py` — read the acceptance-criteria tests in
   order; they mirror the `docs/PLAN.md` §3.8/T10 bullet list almost
   one-to-one.
5. `tests/oanda/test_secrets.py` — the narrower unit tests for the pieces
   `client.py` depends on.

## Known limits / not tested here

- There is no live network test and never will be for this task — T19 (the
  owner's smoke-test script) is where a real demo token gets exercised
  manually, not in CI.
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
  the computed exponential backoff instead of erroring.
