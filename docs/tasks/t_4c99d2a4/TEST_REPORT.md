# TEST_REPORT: T10 — OANDA client

> **Correction round 1 note (card t_3a9eb401):** this report documents
> verification of the **pre-correction** head `89c2b18...`, which the
> architect found two blocking defects in (B1: a CRLF/space-suffixed
> token could leak through a real transport error; B2: the request-time
> guard did not constrain the account-ID slot and never checked the
> *built* request). Both are fixed on top of this head; see
> `docs/tasks/t_3a9eb401/TEST_HANDOFF.md` for the round-1 developer
> handoff and expected test counts (**410 passed**, up from 368). The
> claim below that the token never leaks "even when the OANDA error body
> itself contains it" (line 116, caption on `test_exception_messages_
> never_show_the_token`) was **true only for 401**, not for the other
> statuses that forward the body - this has been corrected by R4. The
> tester re-verifies every item in this report against the new head as
> part of the round-1 review; treat everything below this note as a
> historical record of the first round, not as current fact.

Card: t_4c99d2a4. PR: https://github.com/jwiens-agent/fx-backtester/pull/6
(draft). Verified branch `feat/t10-oanda-client`, developer head
`e7a373c2867ecf6deded8eeb135368f7892882c9`, plus this tester's added test
file on top (no application code touched).

## Environment

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester/.worktrees/t_4c99d2a4
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Commands run and results

```
.venv/bin/ruff check .            -> All checks passed!
.venv/bin/ruff format --check .   -> 32 files already formatted
.venv/bin/pytest -q               -> 368 passed in 1.20s
```

(361 pre-existing + developer's T10 tests, plus 7 new tester cases in
`tests/oanda/test_tester_t10.py`.)

## Case-by-case verification (TEST_HANDOFF.md §"What to verify")

| # | Case | Command | Result |
|---|---|---|---|
| 1 | Host safety (live host refused, no override, 0 transport calls) | `pytest -q tests/oanda/test_client.py -k "host or env_var"` | PASS (12 passed) |
| 2 | Request-time guard (GET-only, path allowlist, instrument fullmatch, 3xx not followed) | part of full suite + manual reproduction below | PASS |
| 3 | Token safety (canary never in repr/exception/DEBUG log) | `pytest -q tests/oanda/ -k "token or canary or redact or secret"` | PASS (29 passed) |
| 4 | Retry/backoff (429 Retry-After, 503×2→200, 5-failure raise, ConnectTimeout retried, 401 not retried) | full suite | PASS |
| 5 | Throttle (sleeps when too fast, not when enough time passed) | full suite | PASS |
| 6 | `.env` / token loading | `pytest -q tests/oanda/test_secrets.py` | PASS |

Manual reproduction of the OWNER_GUIDE.md "Step-by-step manual checks" §1
(live host refusal) was run directly in the venv and gives exactly the
documented message:

```
OK LiveHostRefused: fx-backtester only supports the OANDA demo
(fxpractice) API; the live host 'https://api-fxtrade.oanda.com' is refused
```

## Mutant-kill checks performed independently (not just re-trusting the
developer's claim)

All three mutations were applied to `src/fxbt/oanda/client.py`, the
targeted test(s) were run, the failure was observed, and the file was
reverted with `git checkout --` before continuing (confirmed clean via
`git status --short` after each revert — no application code is part of
this tester's commit):

1. Removed the `instruments.validate_instrument_name` call from the
   candles-path branch of `_guard_request` → `test_candles_path_with_an_
   invalid_instrument_name_is_refused` failed as expected (request reached
   the transport instead of being refused).
2. Removed the `status_code == 401` special case → `test_401_is_not_
   retried_and_gives_the_token_hint` failed as expected (generic message,
   no "demo/practice token" hint).
3. (Tester's own case) Removed the `min(seconds, RETRY_AFTER_CAP_S)` cap
   on `Retry-After` → the new `test_retry_after_header_caps_at_sixty_
   seconds` failed as expected (slept 600s instead of the capped 60s).

## New tests added by the tester (`tests/oanda/test_tester_t10.py`, 7 cases)

Added to close edges TEST_HANDOFF.md flagged as only indirectly exercised,
plus one acceptance detail (the 60s `Retry-After` cap) that had no direct
test in the developer's suite:

1. `test_non_json_error_body_does_not_crash_the_client` — a non-JSON 400
   body still raises a clean `OandaHTTPError`, not `json.JSONDecodeError`
   (this was the specific gap TEST_HANDOFF.md called out as "only
   exercised indirectly today").
2. `test_error_body_with_no_error_message_key_does_not_crash` — a
   well-formed JSON body without `errorMessage` doesn't crash and the
   message still names the status.
3. `test_malformed_candles_or_accounts_paths_are_refused` (parametrized ×3)
   — near-miss paths (traversal inside the instrument segment, empty
   instrument segment, trailing slash on `/v3/accounts/`) are refused,
   not laxly accepted.
4. `test_get_json_never_sends_query_params_for_the_disallowed_path_guard`
   — the guard runs before any request object is built even when params
   are supplied.
5. `test_retry_after_header_caps_at_sixty_seconds` — PLAN.md §3.8's
   "capped at 60 s" `Retry-After` rule, which was implemented but had no
   direct test; verified non-vacuous above (mutant removing the cap fails
   it).

All 7 pass; each was confirmed non-vacuous for at least the targeted
behavior (either by the mutant check above or because deleting the
corresponding guard/branch during ad hoc local testing changed the
outcome).

## Acceptance criteria coverage (card body + PLAN.md §8 T10 + §3.8)

| Criterion | Covered by |
|---|---|
| Live host (`api-fxtrade`, `stream-fxtrade`) refused, clear message, 0 transport calls | `test_live_hosts_are_refused_with_the_clear_message`, `test_constructing_a_client_with_a_live_host_refuses_before_any_request` |
| Non-OANDA / malformed host → `UnsupportedHost` | `test_other_hosts_raise_unsupported_host`, `test_constructing_a_client_with_an_unsupported_host_refuses_before_any_request` |
| `OANDA_API_URL` validated the same way; explicit arg wins | `test_oanda_api_url_env_var_is_validated_like_an_explicit_base_url`, `test_explicit_base_url_overrides_the_env_var` |
| No flag/env/config can enable another host (no override exists) | covered by the above three — every input path (explicit arg, env var, default) is traced through `validate_base_url`; confirmed by code read of `resolve_base_url` |
| POST/PUT/DELETE refused before sending | `test_non_get_request_is_refused_before_sending` |
| Non-allowlisted path refused, incl. path traversal | `test_non_allowlisted_path_is_refused` (incl. `/../etc/passwd`), tester's `test_malformed_candles_or_accounts_paths_are_refused` |
| Instrument name validated via `instruments.validate_instrument_name` (fullmatch) before any URL is built | `test_candles_path_with_an_invalid_instrument_name_is_refused`/`..._valid_...`; mutant-killed independently (case 1 above) |
| 3xx not followed, raised as error | `test_a_3xx_response_is_treated_as_an_error_and_not_followed` |
| 429 honors `Retry-After` (capped 60s) then succeeds | `test_429_honors_retry_after_then_succeeds`; cap verified by tester's `test_retry_after_header_caps_at_sixty_seconds` |
| 503×2 then 200 succeeds after 3 attempts | `test_503_twice_then_200_succeeds_after_three_attempts` |
| 5 failures raise `OandaHTTPError` | `test_five_failures_raise_oanda_http_error` |
| `ConnectTimeout` retried | `test_connect_timeout_is_retried` |
| 401 not retried, token hint message | `test_401_is_not_retried_and_gives_the_token_hint`; mutant-killed independently (case 2 above) |
| 400/403/404 not retried | `test_non_retried_statuses_fail_immediately` |
| Token never in `repr()`/`str()` | `test_repr_never_shows_the_token` |
| Token never in exception messages (even if OANDA's own body contains it) | `test_exception_messages_never_show_the_token` |
| Token never in DEBUG logs | `test_debug_logging_never_shows_the_token` |
| `Authorization: Bearer <token>` sent exactly | `test_authorization_header_is_sent_exactly_as_bearer_token` |
| `Secret` repr/str redact; `.reveal()` is the only way out | `test_secret_repr_and_str_never_show_the_value`, `test_secret_reveal_returns_the_raw_value` |
| Logger redaction filter (registered value scrubbed; unregistered value untouched) | `test_register_secret_redacts_it_from_fxbt_logger`, `test_unregistered_value_is_not_redacted` |
| `.env` parsing: plain, `export`, quotes, comments, blanks, unrelated keys, no-`=` lines | `tests/oanda/test_secrets.py` (10 cases) |
| Env wins over `.env`; missing token → `MissingToken` with exact message, no network call | `test_load_token_env_beats_dotenv`, `test_load_token_missing_everywhere_raises_missing_token` |
| Throttle: ≥20 req/s triggers sleep; spaced-out requests don't | `test_throttle_sleeps_when_requests_are_faster_than_the_rate_limit`, `test_throttle_does_not_sleep_when_enough_time_has_passed` |
| Granularity-table validation "before building any URL or path" (architect carry-over) | **Not applicable to this task's scope** — see note below |
| No frozen file or `docs/PLAN.md` touched | `git diff --stat origin/main...HEAD` (verified below) |

**Note on the granularity carry-over.** The card body repeats the
architect's instruction to "validate instrument names with the
instruments regex (fullmatch) and granularity via the granularity table
before building any URL or path." PLAN.md §8 T10's own Build/Acceptance
list (lines 995–1022) does not mention granularity at all — `OandaClient`
only exposes `get_json(path, params)`, a generic GET primitive with no
knowledge of candles, granularity, or query-parameter shape. Granularity
only enters the system in the candle-pagination contract (§3.8 "Candle
pagination" / T12's `fetcher.fetch_candles`, which builds the
`granularity=G` query parameter and is explicitly listed as this task's
dependent, not part of it). I verified by reading `client.py` end to end
that no code path in this task builds a URL or path using a granularity
value, so there is nothing in T10 for a granularity check to guard. This
is flagged here rather than silently skipped; T12's reviewer should
confirm granularity-table validation lands there.

## Full-suite result

```
368 passed in 1.20s
```

No skips, no warnings, no failures.

## Frozen files / scope check

```
$ git diff --stat origin/main...HEAD -- src/fxbt/__init__.py cli.py __main__.py \
    commands/ tests/conftest.py pyproject.toml .github README.md docs/PLAN.md
(empty — none of these files are touched)
```

Only `src/fxbt/oanda/{__init__,client,secrets}.py`,
`tests/oanda/{conftest,test_client,test_secrets}.py`,
`tests/fixtures/oanda/*.json`, this task's own `docs/tasks/t_4c99d2a4/`
docs, and this report's new `tests/oanda/test_tester_t10.py` are touched.

## Handoff clarity

TEST_HANDOFF.md and OWNER_GUIDE.md were clear and accurate; every command
and expected output matched exactly. The one soft spot — the non-JSON
error-body path being only "exercised indirectly" — was exactly as
described, and is now covered directly by a tester test (see above). No
other inaccuracies found.

## Verdict

All acceptance criteria that are in scope for T10 are covered by passing,
non-vacuous tests. CI status is checked separately (see PR); as of this
report the developer's handoff states CI was green on
`e7a373c2867ecf6deded8eeb135368f7892882c9`, and this report re-confirms
that via `gh pr checks` after pushing the tester's commit.
