# TEST_HANDOFF: T10 — OANDA client

Card: t_4c99d2a4. Branch: `feat/t10-oanda-client`. Base: `main` at `96ca860`.

## Setup (exact commands)

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester   # or your clone of the PR branch
git fetch origin
git checkout feat/t10-oanda-client
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

All commands below assume this directory and this venv.

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: both ruff commands print `All checks passed!` / `... files already
formatted` (exit 0), and pytest prints **410 passed** (no skips, no
failures, no warnings). All of it runs offline — `tests/conftest.py`'s
network guard blocks any real socket connection outside loopback (it
explicitly allows `127.0.0.1`/`::1`/`localhost`, which the R1 canary tests
use with a real `httpx.HTTPTransport` against a local test server).

New tests for this task live in `tests/oanda/test_secrets.py` (42 tests) and
`tests/oanda/test_client.py` (61 tests); `tests/oanda/test_tester_t10.py`
(7 tests) was added by the tester during the first review round. Everything
else is unchanged from T1/T2 (300 tests before this task, 410 after this
correction round).

## What to verify, by acceptance criterion

All of these are automated; the commands below just point you at the
specific test(s) if you want to see one in isolation.

### 1. Host safety (no override exists)

- `tests/oanda/test_client.py::test_live_hosts_are_refused_with_the_clear_message`
  — `api-fxtrade.oanda.com` and `stream-fxtrade.oanda.com` both raise
  `LiveHostRefused` with the exact §3.8 message.
- `test_constructing_a_client_with_a_live_host_refuses_before_any_request`
  — the mocked transport records **zero** calls: the refusal happens in
  `OandaClient.__init__`, before any `httpx.Client` touches the network.
- `test_other_hosts_raise_unsupported_host` — `http://...`, a non-OANDA
  host, and a URL with a path all raise `UnsupportedHost`.
- `test_oanda_api_url_env_var_is_validated_like_an_explicit_base_url` /
  `test_explicit_base_url_overrides_the_env_var` — the `OANDA_API_URL`
  env var goes through the same check as an explicit `base_url`; an
  explicit demo URL wins even if the env var is a live host (i.e. there is
  no way to make a live host win).

Run just these:
```
.venv/bin/pytest -q tests/oanda/test_client.py -k "host or env_var"
```

### 2. Request-time guard (part of AC2/AC3; corrected in round 1, R2)

- `test_non_get_request_is_refused_before_sending` — POST is refused with
  `RequestRefused`, zero transport calls.
- `test_non_allowlisted_path_is_refused` (parametrized incl. a path-
  traversal attempt `/../etc/passwd`) — refused, zero transport calls.
- `test_accounts_paths_are_allowed` — `/v3/accounts` and
  `/v3/accounts/{id}/instruments` both succeed.
- `test_candles_path_with_an_invalid_instrument_name_is_refused` /
  `..._with_a_valid_instrument_name_is_allowed` — the instrument segment
  of `/v3/instruments/{I}/candles` is validated with
  `fxbt.instruments.validate_instrument_name` (fullmatch) *before* the
  request is sent, not just shape-matched by a generic path regex.
- `test_a_3xx_response_is_treated_as_an_error_and_not_followed` — a 302 is
  raised as `OandaHTTPError`, and the mocked transport sees exactly one
  call (the client never auto-follows it).
- **Corrected in round 1:** `_guard_request` now refuses the caller's
  string outright if it contains `?`, `#`, `%`, `;`, `\` or a `..`
  dot-segment, and the account-id slot now requires OANDA's strict
  `NNN-NNN-N+-NNN` form instead of accepting any non-slash text. More
  importantly, `_guard_built_request` re-checks the *built* `httpx.Request`
  (scheme, host, port, method, no fragment, `url.raw_path` against the
  same allowlist) right before it is sent, because httpx's URL
  normalization can turn a caller string that looks safe into a request
  that is not (e.g. `/v3/accounts/../instruments` normalizes to
  `/v3/instruments`). See:
  - `test_each_b2_probe_is_refused_with_zero_transport_calls` — one
    parametrized case per probe from the review report (`..`, `#`, `?`,
    `%2e%2e`, `%2F`, `;`).
  - `test_non_default_port_in_the_built_request_is_refused` —
    `_guard_built_request` directly, against a request built with a
    non-default port.
  - `test_malformed_account_id_is_refused` — several non-conforming
    account-id shapes.
  - `test_get_json_sends_the_exact_request_it_guarded` — proves
    `get_json` sends the very request object that was guarded, not a
    freshly rebuilt one.

### 3. Token safety (AC3; B1 fixed in round 1, R1)

- `test_authorization_header_is_sent_exactly_as_bearer_token` — the header
  sent is exactly `Bearer <canary>`.
- `test_repr_never_shows_the_token`, `test_exception_message_scrubs_the_token_for_each_non_401_status`,
  `test_debug_logging_never_shows_the_token` — the canary
  `fxbt-test-CANARY-0123456789abcdef` never appears in `repr(client)`,
  `str(client)`, any raised exception's message (for 400/403/404, plus a
  separate 503-exhausted-retries test), or DEBUG-level log output.
- **Corrected in round 1 (B1):** the real bug was a trailing CR/LF/space on
  the token surviving into the `Authorization` header and then appearing
  verbatim in a real `httpx.LocalProtocolError`'s own message, which the
  old redaction missed (it looked for a literal CR, not the message's
  `\r` text escape) and which a `MockTransport`-based test can never
  reproduce (MockTransport never runs h11's header validation). Fixed by
  validating the token (non-empty printable ASCII, no whitespace/control
  chars) at both `Secret`/`load_token` and `OandaClient.__init__`, by
  never putting `str(exc)`/`repr(exc)` of an httpx/httpcore exception into
  a log line or exception message (only `type(exc).__name__`), and by
  never retrying `httpx.LocalProtocolError` (it is deterministic). See:
  - `test_token_with_trailing_whitespace_is_rejected_before_any_request` —
    a canary with a `\r`/`\n`/` `/`\t` suffix is refused at construction,
    zero transport calls.
  - `test_real_transport_sends_the_exact_bearer_header_to_loopback` — a
    **real** `httpx.HTTPTransport` (not `MockTransport`) rewritten to a
    local loopback server; confirms the header that actually reaches the
    wire for a clean token is exactly `Bearer <canary>`.
  - `test_transport_error_text_containing_the_canary_never_leaks` /
    `test_local_protocol_error_is_not_retried_and_does_not_leak_its_text` —
    even if a transport exception's own text contains the canary, it
    never reaches the final exception or any DEBUG log line (root-level
    `caplog`, not just the `fxbt` logger).
  - `tests/oanda/test_secrets.py::test_secret_rejects_trailing_whitespace`,
    `test_load_token_strips_surrounding_whitespace_from_env` /
    `..._from_dotenv` — `Secret` itself requires already-clean input,
    while `load_token` strips surrounding whitespace first (the common
    CRLF-`.env`/copy-paste case) so a token that is otherwise valid still
    works; a token that is malformed for another reason (an internal
    control character) raises `MalformedToken` (a `MissingToken`
    subclass, so T12's exit-code mapping still applies) with a fixed
    message that never echoes the value.
- **Corrected in round 1 (R3), redaction scope:** `fxbt.*` child loggers
  are now redacted too, not just the `fxbt` logger object, via a
  process-wide `logging.LogRecordFactory` wrapper instead of a
  per-logger `Filter` (a filter never runs for records that only reach a
  handler via propagation, or for third-party loggers). See
  `tests/oanda/test_secrets.py::test_redaction_covers_fxbt_child_loggers_in_msg_and_args`,
  `test_malformed_percent_format_never_raises_into_the_caller` (redaction
  must never raise into the caller, even for a malformed `%`-format
  call), and `test_record_factory_installation_is_idempotent`.
- **Corrected in round 1 (R4):** OANDA's own `errorMessage` text is now
  scrubbed of every registered secret for *every* status, not just left
  verbatim; see `test_exception_message_scrubs_the_token_for_each_non_401_status`
  and `test_exception_message_scrubs_the_token_after_exhausted_503_retries`
  (the old single 401-based test was vacuous, since 401 never uses the
  body's `errorMessage` at all - replaced, not kept as the only check).
- `tests/oanda/test_secrets.py::test_secret_repr_and_str_never_show_the_value`
  and `test_register_secret_redacts_it_from_fxbt_logger` — `Secret`'s own
  `repr`/`str`, and the redaction mechanism, independent of the client.
  The redaction test uses a **freshly generated, never-before-used** value
  each run (not the shared canary) so the assertion actually depends on
  `register_secret` working, not on some earlier test having already
  registered the canary.
- `test_unregistered_value_is_not_redacted` — sanity check that redaction
  doesn't blanket-redact everything (a value that was never registered
  passes through unredacted).

Run just these:
```
.venv/bin/pytest -q tests/oanda/ -k "token or canary or redact or secret"
```
(55 passed at this head.)

### 4. Retry and backoff (AC2/AC3)

- `test_429_honors_retry_after_then_succeeds` — a 429 with
  `Retry-After: 2` makes the client sleep exactly `2.0` (via the injected
  sleep spy), then succeed on the second request.
- `test_503_twice_then_200_succeeds_after_three_attempts` — two 503s then
  a 200 succeeds after exactly 3 requests and 2 sleeps.
- `test_five_failures_raise_oanda_http_error` — five consecutive 503s
  raise `OandaHTTPError` after exactly 5 requests (4 sleeps — one fewer
  than attempts, since there's no sleep after the final failure).
- `test_connect_timeout_is_retried` — an `httpx.ConnectTimeout` on the
  first attempt is retried and succeeds on the second.
- `test_401_is_not_retried_and_gives_the_token_hint` — exactly 1 request;
  the message matches "demo/practice token".
- `test_non_retried_statuses_fail_immediately` (400/403/404) — exactly 1
  request each.

### 5. Throttle

- `test_throttle_sleeps_when_requests_are_faster_than_the_rate_limit` /
  `test_throttle_does_not_sleep_when_enough_time_has_passed` — two
  back-to-back requests at the same fake-clock instant trigger a sleep;
  two requests 1 full second apart (well under the 20 req/s limit) do not.

### 6. `.env` and token loading (`fxbt.oanda.secrets`)

`tests/oanda/test_secrets.py` covers: missing `.env` → `{}`; plain
`KEY=VALUE` lines; `export ` prefix; single/double-quoted values; comments
and blank lines skipped; unrelated keys ignored; lines without `=` ignored;
environment wins over `.env`; `MissingToken` raised with the exact message
`"OANDA_API_TOKEN is not set (environment or .env)"` when neither source
has a value; `load_account_id` returns `None` (not an exception) when
unset; **(round 1)** surrounding whitespace stripped from the env/`.env`
value before validating it; an internal control character (not fixable by
stripping) raises `MalformedToken` with a fixed, value-free message;
`MalformedToken` is a `MissingToken` subclass.

## Edge cases and failure paths checked

- Empty-string token at construction raises `ValueError` before any
  transport is touched (`test_missing_token_constructor_rejects_empty_string`).
- A non-str/non-`Secret` token raises `TypeError`.
- `Secret("")` raises `ValueError`; `Secret(123)` raises `TypeError`.
- **(round 1)** `Secret(<canary> + "\r"/"\n"/" "/"\t")` and
  `Secret("abc\x01def")` both raise `ValueError` with a fixed message that
  never echoes the value (`test_secret_rejects_trailing_whitespace`,
  `test_secret_rejects_a_control_character_in_the_middle`,
  `test_secret_error_message_never_echoes_the_value`).
- An OANDA error body with no `errorMessage` key, or a non-JSON body, must
  not crash the client — only exercised indirectly today (every fixture
  body has a well-formed `errorMessage`); if you want to stress this
  further, feed `httpx.Response(400, text="not json")` through
  `client.get_json(...)` and confirm it still raises `OandaHTTPError`
  (not a raw `json.JSONDecodeError`).
- **(round 1)** A malformed `%`-style logging call (`logger.debug("%d", "x")`)
  with a secret registered must not raise into the caller
  (`test_malformed_percent_format_never_raises_into_the_caller`).

## Mutant-kill spot checks already performed by the developer

Two mutations were applied to `src/fxbt/oanda/client.py` and reverted
after confirming the suite catches them (not part of the committed diff,
recorded here for the tester's awareness):

1. Removing the `instruments.validate_instrument_name` call from the
   candles-path branch of `_guard_request` → fails
   `test_candles_path_with_an_invalid_instrument_name_is_refused`.
2. Removing the `status_code == 401` special case (letting 401 fall
   through to the generic non-retryable branch) → fails
   `test_401_is_not_retried_and_gives_the_token_hint` (wrong message).

The review report's mutant M15 (loosening the account-id slot from the
strict `NNN-NNN-N+-NNN` pattern back to `[^/]+`) is now killed by
`test_malformed_account_id_is_refused` and `test_each_b2_probe_is_refused_with_zero_transport_calls`.

## CI

After pushing, confirm the PR's checks are green on the exact head commit:

```
gh pr checks feat/t10-oanda-client --repo jwiens-agent/fx-backtester
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
```

Expect `lint`, `test (3.11)`, `test (3.13)` and `ci` all green on the head
SHA of the developer's final commit (and the tester's own commit, if any).

## Frozen files

`git diff --stat origin/main` for this branch touches only existing files
under `src/fxbt/oanda/`, `tests/oanda/` (plus the pre-existing
`tests/fixtures/oanda/` and this `docs/tasks/t_4c99d2a4/` doc set). No
frozen file (`src/fxbt/__init__.py`, `cli.py`, `__main__.py`, `commands/`,
`tests/conftest.py`, `pyproject.toml`, `.github`, `README.md`) is touched,
and `docs/PLAN.md` is untouched.
