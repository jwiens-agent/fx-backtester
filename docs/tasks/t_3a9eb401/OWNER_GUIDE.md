# OWNER_GUIDE: T10 correction round 1 (card t_3a9eb401)

Branch: `feat/t10-oanda-client`. PR #6. This is round 1 of up to 5
correction rounds the architect allowed for T10; it fixes two blocking
defects (B1, B2) plus three required follow-ups (R3-R5) the architect
found in review.

## What changed and why

T10 added the OANDA HTTP client (`fxbt.oanda.client.OandaClient`) and its
token-handling module (`fxbt.oanda.secrets`). The whole point of that
client is to be safe in three ways: never talk to the real-money host,
never send anything but the three allowlisted read-only requests, and
never let the API token leak into a log line or an error message. The
architect's review (reproduced independently with real network-stack
tools, not just guessed at) found two places where that safety broke in
practice:

1. **A token with a stray trailing character leaked.** If
   `OANDA_API_TOKEN` ever ends in a carriage return, newline, space or
   tab - which is exactly what happens if you save a `.env` file with
   Windows line endings, or copy-paste a token with a trailing space -
   the client would still try to use it. The underlying HTTP library
   (`httpx`/`httpcore`) then refuses to send a header with an illegal
   character in it, and its own error message **includes the full
   token**. The client's retry/logging code put that error message
   straight into a log line and into the exception it raised, so the
   token leaked both ways.
2. **The request guard didn't actually check the request.** The code
   that is supposed to refuse anything other than the three allowlisted
   OANDA endpoints checked the *string* the caller passed in, but not
   what the underlying `httpx` library actually built from it. Because
   `httpx` normalizes URLs (collapsing `..`, decoding percent-encoding,
   etc.) before sending, a crafted string like
   `/v3/accounts/1#/instruments` could end up as a different, real
   request on the wire than what the guard had approved.

Both are fixed now, plus two smaller required items: the token-leak
redaction now covers *every* logger fx-backtester's code uses (not just
one specific logger object), and OANDA's own error text is now scrubbed
of secrets for every HTTP status code, not only one.

## How to run it on the Mac

```
cd ~/path/to/fx-backtester
git fetch origin
git checkout feat/t10-oanda-client
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expect `410 passed` (up from 368 before this round's new tests). There is
still no CLI command wired up to this client (that's T12); this is the
network layer underneath it.

## Step-by-step manual checks

Run these in `.venv/bin/python`, no real token or network access needed.

1. **A token with a trailing newline/space is now refused outright,
   instead of silently being used and then leaking.**
   ```python
   from fxbt.oanda.client import OandaClient
   try:
       OandaClient("my-token\r")
   except ValueError as e:
       print(e)
   ```
   Expected: `Secret value is malformed (must be printable ASCII without
   whitespace)` - and critically, `my-token` itself is never printed back
   to you by this error.

2. **The same trailing-whitespace token, loaded the normal way (from an
   environment dict), is cleaned up automatically instead of being
   refused** - this is the actual fix for the real-world bug (a
   CRLF-saved `.env` file), as opposed to merely detecting it:
   ```python
   from fxbt.oanda.secrets import load_token
   token = load_token(env={"OANDA_API_TOKEN": "my-token\r\n"})
   print(token.reveal())
   ```
   Expected: `my-token` - no exception, trailing whitespace silently
   removed.

3. **A sneaky path (`..` dot-segment) is refused, not normalized through
   to a different real endpoint.**
   ```python
   from fxbt.oanda.client import OandaClient
   import httpx
   client = OandaClient("fake-token", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
   try:
       client.get_json("/v3/accounts/1/../instruments")
   except Exception as e:
       print(type(e).__name__, e)
   ```
   Expected: `RequestRefused ...` - refused before any request is even
   built, let alone sent.

4. **A non-OANDA-shaped account ID is refused.**
   ```python
   try:
       client.get_json("/v3/accounts/not-an-id/instruments")
   except Exception as e:
       print(type(e).__name__)
   ```
   Expected: `RequestRefused` (OANDA account IDs look like
   `001-002-0030-001`; anything else is refused).

## Files worth reading, in order (this round's diff)

1. `src/fxbt/oanda/secrets.py` - the token-format check in `Secret`, the
   strip-then-validate logic in `load_token`, and the new redaction
   mechanism (a process-wide logging record factory that scrubs every
   `fxbt`/`fxbt.*` log record, replacing the old single-logger filter).
2. `src/fxbt/oanda/client.py` - the new `_guard_built_request` method
   (the authoritative check on the actual `httpx.Request`), the tightened
   `_guard_request` (early string-level check), and the retry loop's
   change to never embed raw exception text and to never retry
   `httpx.LocalProtocolError`.
3. `tests/oanda/conftest.py` - the new `loopback_server` fixture: a real
   local HTTP server used only to drive the real network stack for the
   canary regression tests (B1 could not be reproduced any other way).
4. `tests/oanda/test_client.py` and `tests/oanda/test_secrets.py` - the
   ~42 new/changed tests, one per item in the architect's required-change
   list; each test's docstring says which item it covers.
5. `docs/tasks/t_4c99d2a4/{TEST_HANDOFF,OWNER_GUIDE,TEST_REPORT}.md` -
   corrected in place (accurate claims, counts, and a note on
   `TEST_REPORT.md` that it describes the pre-correction head).

## Known limits / not tested here

- The real-transport loopback test uses a local Python `http.server`,
  not the actual OANDA demo API - there is still no live-network test
  anywhere in this project's CI, by design (see `docs/tasks/t_4c99d2a4/OWNER_GUIDE.md`).
- The non-blocking review items the architect explicitly allowed to skip
  this round (m3-m5, m7, extra mutant-hardening tests, DN3) were left
  out deliberately, to avoid delaying the two blocking fixes. They don't
  affect any safety guarantee this round claims to fix.
- `_guard_built_request`'s port check accepts `None` (the default) or
  `443` as "the default port" - OANDA's demo API has no documented
  alternate port, so there was nothing to make this configurable for.
