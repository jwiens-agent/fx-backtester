# TEST_HANDOFF: T10 correction round 1 (card t_3a9eb401)

Branch: `feat/t10-oanda-client`. PR #6. Architect decision comment:
https://github.com/jwiens-agent/fx-backtester/pull/6#issuecomment-7276296237
Review report: https://github.com/jwiens-agent/fx-backtester/pull/6#issuecomment-7276230055

This round fixes R1-R5 from the architect's decision (two blocking
defects, B1/B2, plus three required follow-ups). This handoff tells you
exactly what changed and how to re-verify each item at the new head.
`docs/tasks/t_4c99d2a4/TEST_HANDOFF.md` and `OWNER_GUIDE.md` have also
been updated in place for R5 (accurate claims/counts); this file is the
round-specific supplement, not a replacement.

## Setup (exact commands)

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester   # or your clone of the PR branch
git fetch origin
git checkout feat/t10-oanda-client
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: both ruff commands exit 0 (`All checks passed!` /
`... files already formatted`), and pytest prints **410 passed** (0
failed, 0 skipped, 0 warnings). This is up from 368 at the pre-correction
head. All of it runs offline; `tests/conftest.py`'s network guard blocks
every real socket connection except to `127.0.0.1`/`::1`/`localhost`,
which the new R1 canary tests use with a real `httpx.HTTPTransport`
against a local `http.server.HTTPServer` test fixture (not the real
OANDA API).

## R1: token validation and no exception text in messages

**What changed:** `Secret` now rejects anything that is not non-empty
printable ASCII with no whitespace/control characters
(`^[\x21-\x7e]+$`), with a fixed message that never echoes the value.
`load_token` strips surrounding whitespace from the raw env/`.env` value
first (so the common CRLF-`.env`/copy-paste trailing-whitespace case is
cleaned up transparently), then validates what remains the same way,
raising `MalformedToken` (a `MissingToken` subclass) if it's still
invalid. `OandaClient.get_json`'s retry loop no longer puts
`str(exc)`/`repr(exc)` of any httpx/httpcore exception into a log line or
an `OandaHTTPError` - only `type(exc).__name__`. `httpx.LocalProtocolError`
(a deterministic, local failure) is never retried.

**Tests to run:**
```
.venv/bin/pytest -q tests/oanda/ -k "token or canary or redact or secret or protocol_error or loopback"
```
Expected: all pass (no fixed count given here since this selector
overlaps with R3/R4 tests too - run the full suite for the authoritative
count).

**Individually:**
- `tests/oanda/test_secrets.py::test_secret_rejects_trailing_whitespace`
  (parametrized `\r`, `\n`, ` `, `\t`) - `Secret(<text>+<suffix>)` raises
  `ValueError` with a message containing "malformed", never the value.
  **Input:** `Secret("fxbt-test-CANARY-0123456789abcdef\r")`. **Expected:**
  `ValueError`, message is the fixed text, canary not in the message.
  Covers: R1's "Secret .../load_token ... validate" requirement.
- `test_secret_rejects_a_control_character_in_the_middle` - `Secret("abc\x01def")`
  raises `ValueError`.
- `tests/oanda/test_secrets.py::test_load_token_strips_surrounding_whitespace_from_env`
  (parametrized `\r`, `\n`, ` `, `\t`, `"  \r\n"`) - **Input:**
  `load_token(env={"OANDA_API_TOKEN": "fxbt-test-CANARY-0123456789abcdef" + suffix})`.
  **Expected:** `.reveal()` returns the clean canary (no exception) - this
  is the actual fix for the real-world CRLF-`.env` bug, not merely a
  detection of it.
- `test_load_token_strips_surrounding_whitespace_from_dotenv` - a
  `.env` file written with a trailing `\r\n` on the token line still
  loads the clean token.
- `test_load_token_rejects_an_internal_control_character` - a token with
  a control char that stripping cannot fix raises `MalformedToken`.
  **Expected message, exactly:** `OANDA_API_TOKEN is malformed (must be
  printable ASCII without whitespace)`.
- `test_malformed_token_is_a_missing_token_subclass` - `issubclass(MalformedToken, MissingToken)`
  is `True` (so T12's `except MissingToken: exit(2)` still catches it).
- `tests/oanda/test_client.py::test_token_with_trailing_whitespace_is_rejected_before_any_request`
  (parametrized `\r`, `\n`, ` `, `\t`) - **Input:**
  `OandaClient(CANARY_TOKEN + suffix, transport=httpx.MockTransport(recorder))`.
  **Expected:** `ValueError` raised, `recorder.requests == []` (zero
  transport calls - rejected before any request is built, not merely
  before it is sent).
- `test_real_transport_sends_the_exact_bearer_header_to_loopback` - uses
  the `loopback_server` fixture (a real `http.server.HTTPServer` on
  `127.0.0.1`) and a real `httpx.HTTPTransport` wrapped to rewrite the
  request's host/port to that server at send time. **Expected:**
  `get_json` succeeds, and the header the server actually received is
  exactly `Bearer fxbt-test-CANARY-0123456789abcdef` (0 leaked/altered
  characters). This is the canary acceptance criterion driven through the
  real httpx/httpcore/h11 stack, which a `MockTransport`-only test cannot
  reach (MockTransport skips h11's header validation entirely).
- `test_transport_error_text_containing_the_canary_never_leaks` - a
  `MockTransport` handler raises `httpx.ConnectError(f"... {CANARY}...")`.
  **Expected:** the canary is absent from `str(excinfo.value)` and from
  `caplog.text` captured at root DEBUG (not scoped to the `fxbt` logger).
- `test_local_protocol_error_is_not_retried_and_does_not_leak_its_text` -
  a handler raises `httpx.LocalProtocolError` whose own message embeds
  the canary. **Expected:** exactly 1 attempt (not retried), canary
  absent from the exception and from `caplog.text`.

## R2: validate the built request

**What changed:** `_guard_request` now also refuses a caller path string
that contains `?`, `#`, `%`, `;`, `\` or a `..` dot-segment, and the
account-ID slot requires OANDA's strict `[0-9]{3}-[0-9]{3}-[0-9]+-[0-9]{3}`
form (not `[^/]+`). A new `_guard_built_request` re-checks the actual
`httpx.Request` object `self._client.build_request(...)` produced -
scheme `https`, host the demo host, default port, method `GET`, no
fragment, and `url.raw_path` (split before `?`) against the same path
allowlist - right before `get_json` calls `self._client.send(request)`
with that exact object.

**Tests to run:**
```
.venv/bin/pytest -q tests/oanda/test_client.py -k "b2_probe or built_request or malformed_account or guarded"
```

**Individually:**
- `test_each_b2_probe_is_refused_with_zero_transport_calls` - one
  parametrized case per probe from the review report (`dotdot`, `hash`,
  `question`, `percent_dotdot`, `percent_slash`, `semicolon`, visible as
  pytest's `-v` test IDs). Each: `pytest.raises(RequestRefused)`,
  `recorder.requests == []`.
- `test_non_default_port_in_the_built_request_is_refused` - builds a
  request against `https://api-fxpractice.oanda.com:8443/v3/accounts`
  directly and calls `client._guard_built_request(bad_request)`.
  **Expected:** `RequestRefused`.
- `test_malformed_account_id_is_refused` (parametrized `1`, `abc`,
  `001-002-0030`, `001-002-0030-0011`, `001_002_0030_001`,
  `../001-002-0030-001`) - each refused with 0 transport calls.
- `test_get_json_sends_the_exact_request_it_guarded` - monkeypatches
  `client._guard_built_request` to record the request object it saw;
  **Expected:** that object `is` the one the transport received
  (identity comparison) - proves nothing is rebuilt after guarding.

## R3: redaction covers fxbt and all fxbt.* child loggers, never raises

**What changed:** the old per-logger `logging.Filter` attached only to
the `fxbt` logger object is replaced by a `logging.setLogRecordFactory`
wrapper, installed once (idempotently) at import time, that scrubs every
registered secret from any record whose `name` is `fxbt` or starts with
`fxbt.` - this covers child loggers regardless of whether they propagate
through the `fxbt` logger object, and does so before any handler ever
sees the record. If rendering the message fails (bad `%`-args, a raising
`__str__`), the record is replaced with a fixed safe message instead of
letting the error escape.

**Tests to run:**
```
.venv/bin/pytest -q tests/oanda/test_secrets.py -k "redaction or malformed_percent or idempotent"
```

**Individually:**
- `test_redaction_covers_fxbt_child_loggers_in_msg_and_args` - logs the
  same fresh secret through `logging.getLogger("fxbt.oanda.fetcher")`
  (secret in `%s` args) and `logging.getLogger("fxbt.x.y")` (secret
  inline in the message) at DEBUG, captured at root level.
  **Expected:** the secret is absent from `caplog.text`, `"***"` appears
  at least twice.
- `test_malformed_percent_format_never_raises_into_the_caller` - with a
  secret registered, `logger.debug("%d", "x")` (a `%d` call against a
  non-numeric arg). **Expected:** no exception escapes the `with` block.
- `test_record_factory_installation_is_idempotent` - calling the internal
  `_install_record_factory()` a second time leaves
  `logging.getLogRecordFactory()` unchanged (`is` comparison).

## R4: scrub registered secrets from the OANDA errorMessage, every status

**What changed:** `OandaClient._error_message` now runs every
`errorMessage` string through `fxbt.oanda.secrets.scrub_secrets` before
it is used to build an `OandaHTTPError`, for every status code that uses
it (400, 403, 404, 429, 5xx after retries are exhausted - not just 401,
which has its own fixed message and never reads the body at all).

**Tests to run:**
```
.venv/bin/pytest -q tests/oanda/test_client.py -k "scrubs_the_token"
```

**Individually:**
- `test_exception_message_scrubs_the_token_for_each_non_401_status` -
  parametrized internally over 400/403/404, each with
  `{"errorMessage": f"token was {CANARY}"}`. **Expected:** the canary is
  absent from `str(excinfo.value)` for every one of the three statuses.
  (The old test this replaces used only a 401, which never reaches
  `_error_message` at all and was therefore vacuous - it is not kept
  alongside the new one.)
- `test_exception_message_scrubs_the_token_after_exhausted_503_retries` -
  5 consecutive 503s with the canary in the body; **Expected:** canary
  absent from the final `OandaHTTPError`'s message.

## R5: docs accuracy

Already applied in this commit:
- `docs/tasks/t_4c99d2a4/TEST_HANDOFF.md` and `OWNER_GUIDE.md`: corrected
  test counts (**410**, not 361/368), removed the false "even when the
  body contains it" claim (now true, via R4), documented the two-layer
  request guard and the record-factory redaction mechanism.
- `docs/tasks/t_4c99d2a4/TEST_REPORT.md`: a note at the top flags that it
  documents the **pre-correction** head and should not be read as current
  fact; the tester supersedes it with a fresh verification of this round.
- `OWNER_GUIDE.md` step 4 (missing-token check) now passes an explicit
  nonexistent `dotenv_path`, so the result no longer depends on whether
  the owner happens to have a real `.env` file in their current
  directory.

**To verify:** read both updated docs; the `pytest -q` count they quote
(410) must match what you observe running the full suite yourself.

## Non-blocking items included this round

- **m2** (`Retry-After: nan`/`inf`): `_retry_after_seconds` now checks
  `math.isfinite(seconds)` before capping. Not separately tested beyond
  the existing retry tests (cheap, no dedicated regression test added -
  flag this if you want one).
- All of m3-m5, m7, the extra mutant-hardening tests, and DN3 were
  **not** included this round (optional, and inclusion would not have
  changed the R1-R5 safety guarantees); they remain open for a future
  round if the architect wants them.

## Edge cases and failure paths checked

- A token that is empty (`""`) still raises `ValueError` with the
  original "must not be empty" message (not the new "malformed" message)
  - these are two distinct failure modes with distinct messages, both
  still just `ValueError`.
- A token that is merely whitespace after stripping
  (`load_token(env={"OANDA_API_TOKEN": "   "})`) raises `MalformedToken`,
  not `MissingToken` (the raw value was non-empty, so it isn't "not set";
  it's set to something that validates to nothing).
- The real-transport loopback test (`test_real_transport_sends_the_exact_bearer_header_to_loopback`)
  depends on `tests/conftest.py`'s network guard allowing loopback - if
  that guard is ever tightened to disallow loopback entirely, this test
  (and the offline guarantee it relies on) would need to move to an
  explicitly-marked "allowed real network" test instead.

## Full suite / CI

```
.venv/bin/pytest -q
```
Expected: **410 passed**.

After pushing, confirm CI is green on the exact head commit:
```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
```
Expect `lint`, `test (3.11)`, `test (3.13)` and `ci` all `success` on the
exact head SHA.

## Frozen files

`git diff --stat origin/main...HEAD` touches only `src/fxbt/oanda/{client,secrets}.py`,
`tests/oanda/{conftest,test_client,test_secrets}.py`, the existing
`docs/tasks/t_4c99d2a4/` doc set (edited in place for R5), and this new
`docs/tasks/t_3a9eb401/` doc set. None of `docs/PLAN.md`, `SPEC.md`,
`src/fxbt/__init__.py`, `cli.py`, `__main__.py`, `commands/`,
`tests/conftest.py`, `pyproject.toml`, `.github`, or `README.md` are
touched.
