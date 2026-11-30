# T19 owner smoke-test script — tester handoff

Card: t_e0d0276f · Branch: `feat/t19-smoke` · Files: `scripts/smoke_test.py`, `tests/test_smoke_script.py`

## Setup (exactly as typed)

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester/.worktrees/t_e0d0276f
python3 -m venv .venv_t19
. .venv_t19/bin/activate
pip install -e '.[dev]'
```

(if you check out a fresh clone instead, just `cd` there first — same three commands after that).

## Full suite

```
python -m pytest -q
```

Expected: **1341 passed** (1330 pre-existing + 11 new in `tests/test_smoke_script.py`), 0 failed, 0 skipped.

Lint/format (both run in CI's `lint` job):

```
ruff check .
ruff format --check .
```

Expected: `All checks passed!` and no reformat needed.

## What this script is

`scripts/smoke_test.py` is a **manual, owner-run** script (never executed by CI — see the module
docstring). It exercises the real OANDA demo path end to end with the owner's own
`OANDA_API_TOKEN`:

1. checks the token is present, printing only its length;
2. fetches `--days` of candles through the real `OandaClient` (demo host only);
3. runs the built-in `sma_cross` algorithm;
4. runs it again with a transport that fails on any request, to prove the cache was reused;
5. prints the report paths and stats.

`main(argv, transport=None)` lets tests inject an `httpx.MockTransport` instead of touching the
network, so the whole test file runs offline and deterministically.

## Test cases in `tests/test_smoke_script.py` (11 total)

| # | Test | Input | Expected result | Acceptance criterion covered |
|---|------|-------|------------------|-------------------------------|
| 1 | `test_smoke_test_completes_and_reuses_cache` | canary token set, `--days 3`, fresh `--cache-dir`/`--out`, success `MockTransport` | `rc == 0`; stdout has `token: set (33 chars)`, `cache check: 0 request(s) made on the second run`, `run1:`/`run2:` lines, `status=ok`; canary never in stdout/stderr or any file under cache/out dirs | "it completes"; "the second run makes 0 requests"; "the canary appears nowhere" |
| 2 | `test_missing_token_exits_nonzero_with_a_clear_message` | no `OANDA_API_TOKEN` | `rc == 2`; `OANDA_API_TOKEN` in stderr; stdout empty | "the missing-token message" |
| 3 | `test_live_host_setting_is_refused_before_any_request` | `OANDA_API_URL=https://api-fxtrade.oanda.com` + canary token, transport that raises on any call | `rc == 2`; `"live host"` in stderr; canary never printed | "the live-host refusal" |
| 4 | `test_a_401_gives_a_clear_nonzero_exit` | canary token, transport returns HTTP 401 for every request | `rc != 0` (2); `"401"` in stderr; canary never printed | "a 401 gives a clear non-zero exit" |
| 5 | `test_bad_instrument_is_a_usage_error_before_any_token_check` | `--instrument not-valid` | `rc == 2`; `"token:"` never printed (validated before the token step) | strict input validation order |
| 6 | `test_bad_granularity_is_a_usage_error` | `--granularity BOGUS` | `rc == 2`; `"token:"` never printed | strict input validation order |
| 7 | `test_non_positive_days_is_a_usage_error[0]` / `[-5]` | `--days 0` / `--days -5` | `rc == 2`; `"--days"` in stderr | `--days` must be a positive int |
| 8 | `test_days_above_the_sane_bound_is_a_usage_error` | `--days 999999` | `rc == 2`; `"--days"` in stderr | `--days` must be within a sane bound |
| 9 | `test_nonempty_out_dir_is_refused_without_clobbering` | `--out` points at a dir with a pre-existing file | `rc == 2`; `"already exists"` in stderr; the pre-existing file's content is unchanged; `"token:"` never printed (refused before the token step) | "safe paths ... no clobbering a non-empty out dir" |
| 10 | `test_second_run_detects_a_broken_cache_reuse_mutant` | monkeypatches `fxbt.batch.cache.missing_intervals` so every call *from inside `run_batch`* (not the script's own two internal calls) lies and reports the whole range as still missing — simulating a broken cache-coverage check | `rc != 0`; `"cache-reuse check failed"` in stderr; canary never printed | proves the cache-reuse check is not vacuous: it **fails** under the obvious "second run hits the network" mutant |

## Mutants this suite is designed to catch (verified by hand during development)

These were manually reproduced and confirmed to turn test #1 or #10 red before being reverted;
you can reproduce the same check if you want independent confirmation:

- **Token printed**: changing the `token: set (N chars)` print to also include
  `token.reveal()` makes test #1 fail (`CANARY_TOKEN not in captured.out` trips).
- **Cache not reused / second run hits the network**: test #10 directly simulates this by making
  `run_batch`'s internal coverage check always report data as missing; without the
  `_CountingFailTransport` + broad `except Exception` in `main()`, this mutant would otherwise
  either crash with a raw traceback or (if the exception were swallowed) silently report success —
  test #10 pins the controlled, non-zero, clearly-worded failure instead.
- **Live host accepted**: if `resolve_base_url`'s refusal were ever bypassed, test #3 would see
  `rc == 0` instead of `2`, and would fail.

## Edge cases / failure paths explicitly covered

- Missing token (#2), malformed/garbage `--days` (#7, #8), bad instrument/granularity name
  (#5, #6), a 401 from OANDA (#4), a live-host `OANDA_API_URL` (#3), a non-empty `--out` that
  must not be clobbered (#9), and a broken cache-reuse path (#10).
- Validation order: instrument/granularity/`--days`/`--out` are all checked **before** the token
  is ever loaded or printed (tests #5, #6, #9 assert `"token:"` never appears in stdout when the
  script exits early on one of these).

## What the tester should additionally do (per the card's PROCESS note)

Do a **dry run without a token** on the command line (no mocking) and confirm the message:

```
unset OANDA_API_TOKEN
python scripts/smoke_test.py
```

Expected: exits non-zero (2) and prints a line containing `OANDA_API_TOKEN` to stderr, and prints
nothing else (no traceback, no attempt to fetch anything).

## Not covered / known limits

- The script's happy path against the **real** OANDA demo API is not (and cannot be) exercised in
  the automated suite — that requires a real demo token and a live network call, which is exactly
  why this script exists and is explicitly excluded from CI. The owner is expected to run it by
  hand; see `docs/tasks/t_e0d0276f/OWNER_GUIDE.md` for exact commands and expected output.
- `sma_cross`'s actual trade count/stats from a real demo fetch are not asserted anywhere (neither
  in the offline tests nor in this handoff) — they depend on live market data and are not
  deterministic the way the rest of the test suite is.
