# T12 — Fetcher and `fxbt fetch`: tester handoff

Card: t_570578fa. Branch: `feat/t12-fetch`. Scope: `src/fxbt/oanda/fetcher.py`,
`src/fxbt/commands/fetch.py`, `tests/oanda/test_fetcher.py`, `tests/cli/test_fetch_cli.py`,
plus two small compatibility edits to pre-existing T1 stub-behavior tests
(`tests/test_smoke.py`, `tests/test_t1_tester_handoff.py` — see "Known limitation" below).

## Setup (exact commands)

```
cd <repo>   # the feat/t12-fetch worktree
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` reports "All checks passed!", `ruff format --check` reports every
file already formatted, and `pytest -q` reports **702 passed** (no failures, no skips).

## What T12 adds

- `fxbt.oanda.fetcher`: `fetch_candles()` (one paginated OANDA candle request loop) and
  `fetch()` (checks the cache for missing ranges, fetches only those, stores them, and
  resolves/caches `pipLocation` the first time an instrument is seen).
- `fxbt.commands.fetch`: the real `fxbt fetch` CLI (flags form only — see limitation below).

## Test cases and what each proves (acceptance criterion)

Run just this task's new tests with:

```
.venv/bin/pytest tests/oanda/test_fetcher.py tests/cli/test_fetch_cli.py -v
```

Expected: **36 passed** (21 in `test_fetcher.py`, 15 in `test_fetch_cli.py`).

> **Updated in correction round 1 (card t_e7e93321):** three real defects (B1, B2, B3) and
> three vacuous/untested acceptance items (T1, T2, T3) from the architect's decision on PR #10
> were fixed and now have real, mutant-killing tests. See
> `docs/tasks/t_e7e93321/TEST_HANDOFF.md` for the full round-1 test list; the table below is
> the original T12 list and is kept for history, with the superseded rows marked.

| # | Test | Input | Expected result | AC covered |
|---|---|---|---|---|
| 1 | `test_pagination_over_12345_candles_gives_3_pages` | a fake server backed by 12,345 hourly candles | 3 pages; page 1 `includeFirst=true`, pages 2-3 `false`; each page's `from` equals the previous page's last candle time; every request has `count=5000`, `price=M`, the fixed alignment, and never a `to` param | T12 §3.8 pagination, request-parameter exactness |
| 2 | `test_incomplete_last_candle_is_dropped_and_coverage_ends_there` | one incomplete trailing candle | that candle is excluded from the result; `coverage_end` equals its time | incomplete candles never cached |
| 3 | `test_duplicates_on_page_boundary_are_removed` **[superseded, round 1]** | a server that re-serves the cursor candle | the duplicate time appears only once in the result | dedup by time |
| 4 | `test_candles_at_or_after_to_are_dropped` | candles past the requested `to` | only candles with `time < to` are kept | `to` clamp |
| 5 | `test_pagination_error_against_a_server_that_never_advances` | a server that always returns the same 5000 candles | `PaginationError` is raised (does not loop forever) | page-bound guard |
| 6 | `test_retries_happen_inside_pagination_on_a_503` | real `OandaClient` + a MockTransport failing once with 503 on page 2 | the fetch still succeeds, with exactly one retry sleep | retry occurs mid-pagination |
| 7 | `test_fetch_stores_candles_and_a_second_identical_fetch_makes_zero_requests` **[superseded, round 1 — see B3]** | `fetch()` called twice with the same range | second call makes **zero** requests (its `client` raises `AssertionError` on any call) | cache reuse, "0 HTTP requests" |
| 8 | `test_fetch_of_an_extended_range_fetches_only_the_new_part` | a second `fetch()` call with a wider `[start, end)` | only the new gap is requested; its first `from` equals the old coverage end | incremental fetch |
| 9 | `test_pip_location_is_looked_up_and_cached` | first fetch resolves `pipLocation`; second fetch's client raises on `/v3/accounts` and `/instruments` | `instruments.json` has `pipLocation=-4`; the second fetch still succeeds (no re-lookup) | pipLocation caching |
| 10 | `test_account_id_unset_calls_accounts_first` | no `account_id` passed | `/v3/accounts` is called before `/v3/accounts/<id>/instruments` | account discovery order |
| 11 | `test_instrument_info_failure_still_completes_the_fetch` | instrument-info client raises `RuntimeError` | `fetch()` still returns the candles; a `WARNING`-level log line is emitted; `instruments.json` has no entry for the instrument | graceful pip-lookup fallback |
| 12 | `test_fetch_validates_instrument_and_granularity_before_any_cache_or_network` | a bad instrument name, then a bad granularity | both raise `ValueError`; **no** `<cache_dir>/oanda` directory is ever created | validate-before-build-path (architect note a) |
| 13 | `test_canary_token_never_appears_in_cache_files` | a normal fetch with the canary as the (unused by this test) token shape | no file under the cache dir contains the canary bytes | token-never-in-cache |
| 14 | `test_fetch_prints_a_summary_line_with_an_injected_transport` (CLI) | `fxbt fetch -i EUR_USD -g H1 --from ... --to ...` with an injected MockTransport | exit 0; stdout has `EUR_USD H1: N page(s), N new candle(s), covered [...]` | CLI summary line |
| 15 | `test_missing_token_exits_2_with_no_request` (CLI) | no `OANDA_API_TOKEN` set, client that raises on any call | exit 2; stderr mentions `OANDA_API_TOKEN`; zero requests | missing token = usage error, no network |
| 16 | `test_live_host_via_env_var_exits_2_via_subprocess` (CLI) | real subprocess, `OANDA_API_URL=https://api-fxtrade.oanda.com` | exit 2; stderr mentions "live host"; no cache dir created; canary not in stdout/stderr | live host refused end-to-end |
| 17 | `test_canary_token_never_leaks_at_verbose_logging_via_subprocess` (CLI) | real subprocess, `-v`, canary token, live-host env | exit 2; canary absent from stdout, stderr, and every file under the (empty) cache dir | canary-at-`-v` scan |
| 18 | `test_missing_token_via_subprocess_exits_2` (CLI) | real subprocess, no token, no `.env` | exit 2; stderr mentions `OANDA_API_TOKEN` | missing token via the real console entry point |

Also run, to confirm nothing else regressed:

```
.venv/bin/pytest -q          # 702 passed
```

## Edge cases and failure paths explicitly checked

- Empty/inverted range (`fetch(..., start=100, end=100, ...)`) raises `ValueError`
  (`test_fetch_raises_value_error_for_an_empty_or_inverted_range`).
- `fetch_candles` with an empty range makes zero requests and returns an empty `Candles`
  (`test_fetch_candles_handles_empty_range_without_a_request`).
- `--config` combined with `-i`/`-g`/`--from`/`--to` is a usage error, exit 2
  (`test_config_combined_with_flags_is_a_usage_error`).
- `--config` alone exits 2 with a clear "not implemented yet" message rather than
  silently doing nothing (`test_config_flag_is_not_yet_implemented`) — see the limitation
  below.
- A bad `-i`/`-g` value exits 2 before any request is attempted
  (`test_bad_instrument_exits_2_before_any_request`,
  `test_bad_granularity_exits_2_before_any_request`).
- Bare `fxbt fetch` with no arguments is a usage error, exit 2, via both the in-process
  API and (pre-existing tests) the real subprocess/console-script path.

## Known limitation (please confirm this is acceptable)

`fxbt fetch --config FILE` is **not implemented** in this card. `fxbt.config` (the YAML/JSON
run-config loader) does not exist yet — it is built in **T14**, three tasks later in the Lane B
order (T12 → T13 → T14). T12's own acceptance-criteria list (docs/PLAN.md §8, T12) only tests
the flags form (`-i`/`-g`/`--from`/`--to`); `--config` is not among T12's listed CLI checks.
Given `fxbt fetch --config FILE`, the command exits 2 with a clear message instead of either
silently failing or inventing a parallel, throwaway config loader that T14 would have to replace
anyway. Please flag this to the architect if `--config` support was expected sooner than T14.

## Compatibility edits to pre-existing tests (not new test files)

Implementing the real `fetch` command necessarily retires the old "`fetch` prints
'not implemented yet' and exits 2" stub behavior that three T1-era tests asserted
byte-for-byte. Two files were touched minimally to keep the suite describing the *current*
behavior rather than the stub:

- `tests/test_smoke.py`: `test_cli_fetch_not_implemented` renamed to
  `test_cli_fetch_without_args_is_a_usage_error`; it now checks exit 2 and empty stdout only
  (bare `fetch` with no flags is a usage error either way, stub or real).
- `tests/test_t1_tester_handoff.py`: the loop in `test_stub_commands_write_only_to_stderr_with_empty_stdout`
  now treats `fetch` as implemented (checks exit 2 + empty stdout only) while `run` and
  `list-algos` still assert the full stub message; `test_console_script_entry_point_matches_module_invocation`
  drops the stub-message assertion for `fetch`, keeping the exit-2/empty-stdout checks.

Neither edit removes test coverage; they bring two pre-existing assertions in line with the
behavior T12 was asked to build. `run` and `list-algos` are untouched and still assert the
original stub message, since those commands are still stubs (T13/T15).
