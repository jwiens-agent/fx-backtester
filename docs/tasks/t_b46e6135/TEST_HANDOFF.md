# T12 correction round 2 — tester handoff

Card: t_b46e6135. Branch: `feat/t12-fetch` (PR #10). Fixes blocker R-1 from the
architect's decision comment on PR #10
(https://github.com/jwiens-agent/fx-backtester/pull/10#issuecomment-7279873116), based on
the review report (https://github.com/jwiens-agent/fx-backtester/pull/10#issuecomment-7279830884).
Also applies the non-blocking nits N-3 through N-6.

Scope of this round: `src/fxbt/oanda/fetcher.py` (one line), `tests/oanda/test_fetcher.py`,
`tests/cli/test_fetch_cli.py`, `tests/test_t12_correction_round1_tester_verification.py`,
and doc count corrections under `docs/tasks/t_e7e93321/` and `docs/tasks/t_570578fa/`. No
frozen file touched (checked with `git diff origin/main...HEAD -- <frozen files>` — empty).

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

## The blocker fix (R-1)

**`src/fxbt/oanda/fetcher.py` line 227**, inside `fetch_candles`:

```python
# before
coverage_end_s = min(coverage_end_s, incomplete_seen_at)
# after
coverage_end_s = max(start_s, min(coverage_end_s, incomplete_seen_at))
```

**Root cause:** OANDA's `includeFirst=true` returns the candle that *covers* `from`. When
that covering candle is still forming (incomplete), `incomplete_seen_at` can be earlier than
`start_s` — e.g. `from` = 10:30Z lands inside the H1 candle that started at 10:00Z. Before
the fix, the recorded coverage end was clamped to that earlier time, which is before
`start`, and `fetch()`'s call to `cache.store(covered=(gap_start, coverage_end))` raised
`ValueError: store: covered end must not be before covered start`. `commands/fetch.py`
only catches `OandaError`/`PaginationError` (intentionally — no broad `ValueError` catch
exists or was added), so this propagated as an uncaught traceback and exit 1, with nothing
stored and every remaining instrument/granularity pair skipped.

**Fix:** clamp the coverage end up to at least `start_s`. This records a zero-width
`[start, start)` covered interval (which `cache.store` already accepts), so the next fetch
re-requests the whole gap again starting exactly at `start`.

## New/rewritten tests and what each proves (acceptance criterion)

Run just this round's new tests with:

```
.venv/bin/pytest tests/oanda/test_fetcher.py tests/cli/test_fetch_cli.py -v
```

Expected: **36 passed** (21 in `test_fetcher.py`, 15 in `test_fetch_cli.py`).

| # | Test | Input | Expected result | Fix/AC covered |
|---|---|---|---|---|
| 1 | `test_fetch_from_inside_the_forming_candle_does_not_raise_and_covers_nothing` (`tests/oanda/test_fetcher.py`) | `fetch()`-level. H1, `start`=10:30Z, clock=10:45Z, a fake server (`CoveringIncompleteServer`, a `CoveringFirstServer` subclass) whose only candle is the incomplete one at 10:00Z, which covers `start` | no exception; `result.new_candles == 0`; `missing_intervals(..., start, clock) == [(start, clock)]` (coverage end did **not** get recorded earlier than `start`); a follow-up `fetch()` with a cleared request log sends its first request with `includeFirst="true"` and `from == start` | R-1 |
| 2 | `test_fetch_from_inside_the_forming_candle_exits_0_with_no_traceback` (`tests/cli/test_fetch_cli.py`) | The same scenario through the real `fetch_cmd.main()` entry point, with a `MockTransport` and the **real** clock (`--from` is computed as "a few seconds before now", inside the current, still-forming H1 candle) | exit 0; no `Traceback` in stderr; stdout contains `0 new candle(s)` | R-1 |
| 3 | `test_from_and_to_both_in_the_future_exits_2_with_no_requests` (`tests/cli/test_fetch_cli.py`) | `--from 2099-01-01 --to 2099-02-01`, a counting transport | exit 2; no `Traceback`; stderr mentions `--from`/`--to`; 0 requests | N-3 (kills the R3 mutant — see below) |

**The mutant that must be killed:** reverting `fetcher.py:227` back to
`coverage_end_s = min(coverage_end_s, incomplete_seen_at)` (dropping the `max(start_s, ...)`
clamp) makes tests 1 and 2 fail — both raise `ValueError: store: covered end must not be
before covered start` instead of completing. Verified manually:

```
sed -i 's/coverage_end_s = max(start_s, min(coverage_end_s, incomplete_seen_at))/coverage_end_s = min(coverage_end_s, incomplete_seen_at)/' src/fxbt/oanda/fetcher.py
.venv/bin/pytest tests/oanda/test_fetcher.py::test_fetch_from_inside_the_forming_candle_does_not_raise_and_covers_nothing \
                  tests/cli/test_fetch_cli.py::test_fetch_from_inside_the_forming_candle_exits_0_with_no_traceback -q
# both FAIL with ValueError: store: covered end must not be before covered start
git checkout -- src/fxbt/oanda/fetcher.py   # restore the fix
```

Also run, to confirm nothing else regressed:

```
.venv/bin/pytest -q          # 702 passed
```

## Non-blocking nits also applied this round

- **N-3**: added `test_from_and_to_both_in_the_future_exits_2_with_no_requests` (above). It
  kills the R3 mutant (dropping `min(end, now)` from `effective_end` in `commands/fetch.py`):
  with that mutant, this exact input would pass the CLI's `start >= effective_end` check and
  reach `fetch()`, which raises an uncaught `ValueError` for a fully-future range.
- **N-4**: renamed `test_candles_before_start_are_dropped_and_coverage_clamps_to_now` to
  `test_clock_clamp_drops_candles_at_or_after_now` in `tests/oanda/test_fetcher.py` — the
  test exercises only the clock clamp (T2), nothing "before start".
- **N-5**: in `tests/test_t12_correction_round1_tester_verification.py`:
  - Fixed test 5's (`test_second_fully_covered_fetch_makes_literally_no_calls_after_lookup_failure`)
    docstring, which said it used a client that "raises on any call instead of merely
    recording calls" when the code actually records calls (that part was already correct;
    only the docstring was backwards).
  - Test 4 (`test_fetch_of_daily_candles_cache_not_corrupted_after_covering_candle`)'s
    follow-up now uses a recording client (`_RecordsCallsForThisCheck`) instead of a raising
    `_FailIfCalled`, and asserts `recorder.calls == []`. The previous raising client made the
    pip-lookup half of the "makes no new requests" claim vacuous, because the lookup's
    catch-all swallows any exception a raising client throws.
- **N-6**: `docs/tasks/t_570578fa/OWNER_GUIDE.md`'s literal CLI output block no longer says
  "about 120" (the CLI never prints "about"); it now shows the concrete `120 new candle(s)`
  with an explanatory note below the block that the exact count depends on market hours.
- **N-1/N-2**: corrected the stale "34 passed (20/14)" round-1 count to the real count, and
  refreshed every full-suite count (`docs/tasks/t_e7e93321/` and `docs/tasks/t_570578fa/`
  `TEST_HANDOFF.md`/`OWNER_GUIDE.md`, plus this round's own docs and the PR body) to this
  round's exact head's `702 passed`.

## Edge cases and failure paths checked

- `fetch()` with the only server candle being incomplete and covering `start`: no exception,
  zero-width coverage recorded, next fetch retries from `start` (test 1 above).
- The same scenario through the CLI's real entry point with the real clock (test 2): the
  "no broad `ValueError` catch in the CLI" requirement is a hard constraint from the
  architect's decision — `commands/fetch.py` still only catches `OandaError`/`PaginationError`
  (`git diff` confirms `commands/fetch.py` is byte-for-byte unchanged this round).
- Both `--from` and `--to` in the future together (test 3): confirms the `min(end, now)`
  clamp still runs before `start >= effective_end` is checked.

## Full suite

```
.venv/bin/pytest -q
```

Expected: **702 passed**, 0 failed, 0 skipped.

## CI

CI must be green on the exact push head for jobs `lint`, `test (3.11)`, `test (3.13)`, `ci`.
Verify with:

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
```
