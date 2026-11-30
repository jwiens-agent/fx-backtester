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
formatted` (exit 0), and pytest prints **361 passed** (no skips, no
failures, no warnings). All of it runs offline — `tests/conftest.py`'s
network guard blocks any real socket connection outside loopback, and this
task adds no real network calls.

New tests for this task live in `tests/oanda/test_secrets.py` (24 tests) and
`tests/oanda/test_client.py` (27 tests); everything else is unchanged from
T1/T2 (310 tests before this task, 361 after).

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

### 2. Request-time guard (part of AC2/AC3)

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

### 3. Token safety (AC3)

- `test_authorization_header_is_sent_exactly_as_bearer_token` — the header
  sent is exactly `Bearer <canary>`.
- `test_repr_never_shows_the_token`, `test_exception_messages_never_show_the_token`,
  `test_debug_logging_never_shows_the_token` — the canary
  `fxbt-test-CANARY-0123456789abcdef` never appears in `repr(client)`,
  `str(client)`, any raised exception's message, or DEBUG-level log output
  — even when the OANDA error body itself happens to contain it (that
  test crafts a fake 401 body with the canary inside `errorMessage`).
- `tests/oanda/test_secrets.py::test_secret_repr_and_str_never_show_the_value`
  and `test_register_secret_redacts_it_from_fxbt_logger` — `Secret`'s own
  `repr`/`str`, and the `fxbt` logger's redaction filter, independent of
  the client. The redaction test uses a **freshly generated, never-before-
  used** value each run (not the shared canary) so the assertion actually
  depends on `register_secret` working, not on some earlier test having
  already registered the canary.
- `test_unregistered_value_is_not_redacted` — sanity check that the filter
  doesn't blanket-redact everything (a value that was never registered
  passes through unredacted).

Run just these:
```
.venv/bin/pytest -q tests/oanda/ -k "token or canary or redact or secret"
```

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
unset.

## Edge cases and failure paths checked

- Empty-string token at construction raises `ValueError` before any
  transport is touched (`test_missing_token_constructor_rejects_empty_string`).
- A non-str/non-`Secret` token raises `TypeError`.
- `Secret("")` raises `ValueError`; `Secret(123)` raises `TypeError`.
- An OANDA error body with no `errorMessage` key, or a non-JSON body, must
  not crash the client — only exercised indirectly today (every fixture
  body has a well-formed `errorMessage`); if you want to stress this
  further, feed `httpx.Response(400, text="not json")` through
  `client.get_json(...)` and confirm it still raises `OandaHTTPError`
  (not a raw `json.JSONDecodeError`).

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

## CI

After pushing, confirm the PR's checks are green on the exact head commit:

```
gh pr checks feat/t10-oanda-client --repo jwiens-agent/fx-backtester
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
```

Expect `lint`, `test (3.11)`, `test (3.13)` and `ci` all green on the head
SHA of the developer's final commit (and the tester's own commit, if any).

## Frozen files

`git diff --stat origin/main` for this branch touches only new files under
`src/fxbt/oanda/`, `tests/oanda/` and `tests/fixtures/oanda/`. No frozen
file (`src/fxbt/__init__.py`, `cli.py`, `__main__.py`, `commands/`,
`tests/conftest.py`, `pyproject.toml`, `.github`, `README.md`) is touched,
and `docs/PLAN.md` is untouched.
