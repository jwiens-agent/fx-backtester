# TEST_REPORT: T10 correction round 1 (card t_3a9eb401)

Branch `feat/t10-oanda-client`, PR #6. Tester re-verification of R1-R5 at
developer head `2948c58519894a0bb2e257b46399191775b93684` (fast-forward
from `89c2b18`). Architect decision:
https://github.com/jwiens-agent/fx-backtester/pull/6#issuecomment-7276296237
Review report: https://github.com/jwiens-agent/fx-backtester/pull/6#issuecomment-7276230055

I followed `docs/tasks/t_3a9eb401/TEST_HANDOFF.md` step by step, then
wrote and ran a new, independent test file
(`tests/oanda/test_tester_t10_round1.py`, 29 tests) that reproduces the
architect's exact B1/B2 probes and the R1-R5 requirements from scratch
instead of re-reading the developer's own tests as proof. No application
code was changed.

## Setup

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester/.worktrees/t_3a9eb401
git fetch origin && git switch -C wt/t_3a9eb401 origin/feat/t10-oanda-client
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Case-by-case results (handoff's own list, re-run verbatim)

| Case (handoff section) | Command | Result |
|---|---|---|
| R1 selector | `pytest -q tests/oanda/ -k "token or canary or redact or secret or protocol_error or loopback"` | **PASS** - 57 passed, 53 deselected |
| R2 selector | `pytest -q tests/oanda/test_client.py -k "b2_probe or built_request or malformed_account or guarded"` | **PASS** - 14 passed, 47 deselected |
| R3 selector | `pytest -q tests/oanda/test_secrets.py -k "redaction or malformed_percent or idempotent"` | **PASS** - 3 passed, 39 deselected |
| R4 selector | `pytest -q tests/oanda/test_client.py -k "scrubs_the_token"` | **PASS** - 2 passed, 59 deselected |
| Lint | `.venv/bin/ruff check .` | **PASS** - All checks passed! |
| Format | `.venv/bin/ruff format --check .` | **PASS** - 32 files already formatted |
| Full suite (pre-tester-additions) | `.venv/bin/pytest -q` | **PASS** - 410 passed, matches the handoff's claimed count exactly |

## Independent verification (new tests, `tests/oanda/test_tester_t10_round1.py`)

I did not rely on the developer's own test file as proof; I rebuilt the
architect's probes from the two linked PR comments myself, with my own
recording transport and fresh canary values where that mattered, and ran
them:

```
.venv/bin/pytest -q tests/oanda/test_tester_t10_round1.py -v
```

Result: **29 passed**.

| New test | What it independently re-proves |
|---|---|
| `test_b1_canary_with_bad_suffix_is_rejected_before_any_transport_call[\r,\n,' ','\t']` (4 cases) | B1 fix: a trailing CR/LF/space/tab canary raises `ValueError` with **0** transport calls (my own `_recording_transport`, not the dev fixture) |
| `test_b1_real_transport_sends_exact_bearer_header_to_loopback` | Drives the **real** `httpx.HTTPTransport`/httpcore/h11 stack via `conftest.py`'s `loopback_server` fixture; the header received on the wire is exactly `Bearer <canary>` |
| `test_b1_transport_error_text_with_canary_never_leaks` | A `ConnectError` whose own text embeds the canary: absent from the exception and from `caplog.text` at DEBUG |
| `test_b1_local_protocol_error_is_not_retried_and_does_not_leak` | `httpx.LocalProtocolError` embedding the canary: exactly 1 attempt, canary absent from exception and logs |
| `test_b1_malformed_token_message_is_fixed_and_is_missing_token_subclass` | Exact fixed message text; `MalformedToken` is a `MissingToken` subclass |
| `test_b2_each_architect_probe_is_refused_with_zero_transport_calls` (7 cases) | Re-runs the **literal 7 probe strings** quoted in the architect's review report (`../`, `./`, `#`, `?`, `%2e%2e`, `;`, `%2F`) - every one now raises `RequestRefused` with 0 transport calls |
| `test_b2_malformed_account_id_is_refused` (5 cases) | Non-OANDA-shaped account IDs refused with 0 transport calls |
| `test_b2_valid_account_id_is_accepted` | Control case: the one legitimate account-ID path still works (guards aren't over-tight) |
| `test_b2_non_default_port_in_built_request_is_refused` | `_guard_built_request` rejects a built request on port 8443 |
| `test_r3_redaction_covers_a_fresh_child_logger_not_used_elsewhere` | A brand-new canary logged through a child logger name no other test in the suite touches is redacted - rules out any pass-by-coincidence from shared state/ordering |
| `test_r3_malformed_percent_format_never_raises_into_caller` | `logger.debug("%d", "not-a-number")` with a secret registered does not raise |
| `test_r4_error_message_scrubs_the_token_for_each_non_401_status` (400/403/404) | OANDA's `errorMessage` is scrubbed for every one of the three statuses |
| `test_r4_scrub_secrets_helper_directly` | `scrub_secrets` removes the canary directly |
| `test_r5_missing_token_check_is_independent_of_a_real_dotenv_in_cwd` | Simulates the owner's exact situation (a real `.env` with a token sitting in cwd) and confirms `load_token(env={}, dotenv_path=<nonexistent>)` still raises `MissingToken` |

## Full suite after adding the tester's tests

```
.venv/bin/ruff check .            # All checks passed!
.venv/bin/ruff format --check .   # 33 files already formatted
.venv/bin/pytest -q               # 439 passed (410 developer + 29 tester)
```

## Acceptance-criteria coverage (architect decision R1-R5)

| Item | Covered by | Status |
|---|---|---|
| R1: token validation (printable ASCII after strip, fixed message, never leak httpx exception text, don't retry `LocalProtocolError`, real-transport loopback canary) | Developer's `test_secrets.py`/`test_client.py` selector (57 tests) + tester's 5 independent tests above | **Covered** |
| R2: guard the *built* request (https/demo-host/default-port/GET/no-fragment/allowlisted raw_path; strict account ID; refuse `?#%;\..`) | Developer's selector (14 tests) + tester's 7-probe parametrized reproduction, account-ID test, port test, and a positive control case | **Covered** |
| R3: redaction for `fxbt` and all `fxbt.*` child loggers via an idempotent record factory, never raising | Developer's selector (3 tests, including `test_record_factory_installation_is_idempotent`) + tester's fresh-logger-name test and malformed-`%`-format test | **Covered** |
| R4: scrub registered secrets from OANDA `errorMessage` for every status | Developer's selector (2 tests, 400/403/404/503) + tester's 400/403/404 reproduction and direct `scrub_secrets` test | **Covered** |
| R5: accurate docs/counts; OWNER_GUIDE step 4 independent of `./.env` | Read `docs/tasks/t_4c99d2a4/{TEST_HANDOFF,OWNER_GUIDE,TEST_REPORT}.md` - counts now say 410 and match the observed `pytest -q` count; `TEST_REPORT.md` carries the pre-correction flag; "even when the body contains it" claim removed/made true. Behavior independently re-tested in `test_r5_missing_token_check_is_independent_of_a_real_dotenv_in_cwd` | **Covered** |

No R1-R5 item is uncovered.

## CI on exact head

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=2948c58519894a0bb2e257b46399191775b93684"
```

Confirmed: `lint`, `test (3.11)`, `test (3.13)`, `ci` all `success` on run
46407460943, matching the developer's handoff.

## Frozen files

`git diff --stat origin/main...HEAD` touches only `src/fxbt/oanda/{client,secrets}.py`,
`src/fxbt/oanda/__init__.py`, `tests/oanda/{conftest,test_client,test_secrets}.py`,
`tests/fixtures/oanda/*.json`, `docs/tasks/t_4c99d2a4/*` and
`docs/tasks/t_3a9eb401/*`. `docs/PLAN.md`, `SPEC.md`, `src/fxbt/__init__.py`,
`cli.py`, `__main__.py`, `commands/`, `tests/conftest.py`, `pyproject.toml`,
`.github`, and `README.md` are unchanged. Confirmed directly.

## Issues found in the handoff

None. The handoff's described changes, test names, and expected counts
all matched what is actually in the diff and what the suite reports.
The non-blocking m2 note (no dedicated regression test for the
`math.isfinite` Retry-After fix) is accurately flagged as a known gap in
the handoff itself; this is non-blocking per the architect's decision and
I did not add a test for it since this round is about R1-R5 only.

## Verdict

All R1-R5 items from the architect's decision are implemented and
independently verified by execution (not just by re-reading the diff or
trusting the developer's own tests). Full suite: 439 passed, 0 failed,
0 skipped (410 developer + 29 new tester tests). Lint and format clean.
CI green on the exact head. No frozen files touched. **Recommend
proceeding to reviewer.**
