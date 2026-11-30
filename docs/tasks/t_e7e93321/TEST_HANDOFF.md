# T12 correction round 1 — tester handoff

Card: t_e7e93321. Branch: `feat/t12-fetch` (PR #10). Fixes B1, B2, B3 and test-hardening
T1-T3 from the architect's decision comment on PR #10
(https://github.com/jwiens-agent/fx-backtester/pull/10#issuecomment-7279163975), based on the
review report (https://github.com/jwiens-agent/fx-backtester/pull/10#issuecomment-7279100299).

Scope of this round: `src/fxbt/oanda/fetcher.py`, `src/fxbt/commands/fetch.py`,
`tests/oanda/test_fetcher.py`, `tests/cli/test_fetch_cli.py`. No frozen file touched.

## Setup (exact commands)

```
cd <repo>   # the feat/t12-fetch worktree, at this round's head
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` reports "All checks passed!", `ruff format --check` reports every
file already formatted, and `pytest -q` reports **702 passed** (no failures, no skips).

## What changed in this round

1. **B1 — `commands/fetch.py`.** Before building the OANDA client or token, compute
   `now = datetime64(int(time.time()))` and `effective_end = min(end, now)` (or `now` if
   `--to` was not given). If `start >= effective_end`, print
   `fxbt fetch: --from must be before --to and not in the future` to stderr and return 2.
   Previously this fell through into `fetch()`, which raised an uncaught `ValueError`
   (exit 1, with a traceback).
2. **B2 — `oanda/fetcher.py`, `fetch_candles`.** Added `t_s < start_s` to the existing
   `t_s >= to_s` drop, so a candle OANDA returns because it *covers* `from` (its own time is
   before `from`) is dropped instead of being handed to `cache.store`, which previously
   raised `ValueError` because that candle sits outside the covered interval and nothing was
   stored at all.
3. **B3 — `oanda/fetcher.py`, `fetch`.** The instrument-info (`pipLocation`) lookup now only
   runs when `gaps` is non-empty, i.e. this `fetch()` call actually downloaded at least one
   gap. A fully covered fetch makes zero HTTP calls even if an earlier lookup failed; the next
   fetch that downloads new data retries the lookup.

## New/rewritten tests and what each proves (acceptance criterion)

Run just this round's tests with:

```
.venv/bin/pytest tests/oanda/test_fetcher.py tests/cli/test_fetch_cli.py -v
```

Expected: **36 passed** (21 in `test_fetcher.py`, 15 in `test_fetch_cli.py`).

| # | Test | Input | Expected result | Fix/AC covered |
|---|---|---|---|---|
| 1 | `test_to_before_from_exits_2_with_no_traceback_and_no_requests` (CLI) | `--from 2024-02-01 --to 2024-01-01`, a counting transport | exit 2; no `Traceback` in stderr; stderr mentions `--from`/`--to`; the transport's request count is 0 | B1 |
| 2 | `test_future_from_exits_2_with_no_traceback_and_no_requests` (CLI) | `--from 2099-01-01`, `--to` unset, a counting transport | exit 2; no `Traceback`; 0 requests | B1 |
| 3 | `test_fetch_drops_the_pre_start_candle_from_includefirst` | D granularity, `start`=2024-01-01T00:00Z, a fake (`CoveringFirstServer`) whose `includeFirst=true` response returns the candle 2h *before* `start`, plus two later daily candles | `fetch()` succeeds (does not raise); the pre-start candle is absent from the cache; the two later candles are present; `coverage` starts exactly at `start` | B2 |
| 4 | `test_candles_before_start_are_dropped_and_coverage_clamps_to_now` | `clock()` set to 10:30 (mid-candle 10 of 20 hourly candles), a fake that serves candles past the clock anyway | only candles strictly before the clock survive (11 of them); `coverage_end` equals the clock, not the requested `end` | T2 |
| 5 | `test_duplicates_on_page_boundary_are_removed` | `PAGE_SIZE + 100` (5100) one-minute candles — genuinely 2 pages — with page 2 re-serving page 1's last candle | at least 2 real page requests were made; the result has exactly 5100 candles, each time unique | T1 |
| 6 | `test_fetch_stores_candles_and_a_second_identical_fetch_makes_zero_requests` (rewritten) | first fetch's fake also serves `/v3/accounts` + `/instruments`; second fetch uses a `RecordingClient` that records every path it's called with | `instruments.json` holds `EUR_USD` after the first fetch; the second fetch's `recorder.calls == []` (counted, not inferred from a swallowed exception) | B3 |
| 7 | `test_a_fully_covered_fetch_makes_zero_requests_even_after_a_failed_lookup` | first fetch's fake raises on `/v3/accounts`/`/instruments` (lookup fails, nothing cached); second, fully covered fetch uses a `RecordingClient` | `instruments.json` has no `EUR_USD` entry after the first fetch; the second fetch's `recorder.calls == []` | B3 |
| 8 | `test_fetch_records_coverage_ending_at_an_incomplete_last_candle_then_retries` | `fetch()` (not just `fetch_candles()`) with one incomplete trailing candle, then a second `fetch()` call with a later clock | the incomplete candle is never cached; `missing_intervals()` reports the gap starting exactly at the incomplete candle's time; the follow-up fetch's first request has `from` = that time and `includeFirst=true` | T3 |

Also run, to confirm nothing else regressed:

```
.venv/bin/pytest -q          # 702 passed
```

## Mutation checks performed by the developer (not part of the automated suite)

Each fix was manually reverted, one at a time, and the test(s) above re-run to confirm they
fail. All seven mutants below were killed (either by a direct assertion failure or by an
uncaught `ValueError`/`CandlesValidationError` propagating, which still fails the test):

- Reverting B1's range check (commands/fetch.py) → tests 1 and 2 fail.
- Reverting B2's `t_s < start_s` drop (fetcher.py) → test 3 fails (`cache.store` raises).
- Reverting B3's `gaps` guard (fetcher.py) → test 7 fails (`recorder.calls == ['/v3/accounts']`).
  (Test 6 does not catch this particular mutant on its own, because its first fetch already
  cached the instrument — this matches the architect's decision text, which asks for a
  *second* test precisely because the first one doesn't exercise the `gaps` guard.)
- Deleting `seen_times.add(t_s)` (fetcher.py) → test 5 fails.
- Reverting the clock clamp `to_s = min(requested_end_s, now_s)` back to
  `to_s = requested_end_s` → test 4 fails.
- Reverting `covered=(gap_start_s, result.coverage_end)` back to
  `covered=(gap_start_s, gap_end_s)` → test 8 fails.

## Edge cases and failure paths explicitly checked

- `--to` before `--from` and a future `--from` (with `--to` defaulting to now) both exit 2
  with a usage message, not a traceback, and make zero transport calls (tests 1, 2).
- A non-boundary-aligned `from` (the common date-only `--from` on `D`) no longer crashes
  `cache.store` (test 3).
- A fully covered `fetch()` makes zero HTTP calls, both on the happy path and after an earlier
  failed pip-location lookup (tests 6, 7).
- An incomplete trailing candle's coverage boundary survives through the full `fetch()` path,
  not just `fetch_candles()` (test 8).
- The existing T12 acceptance suite (pagination, incomplete-candle-at-`fetch_candles`-level,
  `to`-drop, page-bound guard, retries, extended-range fetch, pip lookup / account discovery /
  lookup-failure fallback, validate-before-build-path, canary-never-in-cache) and the existing
  T1 compatibility edits are unchanged and still pass.

## Known limitation (unchanged from the original round)

`fxbt fetch --config FILE` is still not implemented (T14); this is intentional and documented
in `docs/tasks/t_570578fa/TEST_HANDOFF.md`. The architect's design note D1 on PR #10 flags this
to be wired in T14/T15, not this card.
