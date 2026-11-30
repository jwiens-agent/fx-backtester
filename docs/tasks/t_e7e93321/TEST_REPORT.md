# T12 correction round 1 — TEST_REPORT (card t_e7e93321)

Reviewed branch `feat/t12-fetch` (PR #10) at head `fa869bbcce1263cb082b31e01be62c777842b875`
("T12 correction round 1: fix B1/B2/B3 and vacuous T1-T3 tests"). Read in full: the architect
decision (PR #10 comment 7279163975) and the reviewer report (PR #10 comment 7279100299), then
`docs/tasks/t_e7e93321/TEST_HANDOFF.md` and `OWNER_GUIDE.md`.

## Setup

```
cd .worktrees/t_e7e93321
python3 -m venv .venv            # already present; reinstalled to be sure
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Result: `ruff check` → "All checks passed!"; `ruff format --check` → "50 files already formatted"
(49 pre-existing + the 1 new test file added below, after running `ruff format` on it once);
`pytest -q` → **699 passed** (694 developer baseline + 5 new tester tests), 0 failed, 0 skipped.

## Required items and verification

For every required item (B1, B2, B3, T1, T2, T3) I (a) read the diff `git diff c50adec..fa869bb`
to confirm the fix matches the architect's exact wording, (b) ran the specified/claimed test(s),
and (c) independently re-applied the developer's own documented mutant (reverting the fix) and
confirmed the test(s) fail — not trusting the handoff's mutation claims.

| # | Required change | Code evidence | Test(s) (developer) | Mutant re-applied by me | Result |
|---|---|---|---|---|---|
| B1 | `--to` before `--from`, or a future `--from`, exits 2, no traceback, 0 requests | `commands/fetch.py`: range check before client/token build | `test_to_before_from_exits_2_with_no_traceback_and_no_requests`, `test_future_from_exits_2_with_no_traceback_and_no_requests` | `if False and start >= effective_end:` | Both developer tests **and** my 2 independent tests (equal `--from`==`--to`; multi-instrument) fail with the uncaught `ValueError`/exit 1 traceback. Mutant killed. |
| B2 | Candle covering `from` (OANDA `includeFirst`) dropped, not handed to `cache.store` | `oanda/fetcher.py` `fetch_candles`: added `t_s < start_s` to the drop | `test_fetch_drops_the_pre_start_candle_from_includefirst` | `if t_s >= to_s:` (dropped the `start_s` half) | Developer test **and** my 2 independent tests (different fixture: 90 min offset, Monday daily boundary, plus a cache-reuse follow-up check) fail with `cache.py`'s "every candle time must lie within the covered half-open interval" `ValueError`. Mutant killed. |
| B3 | A fully covered fetch makes 0 HTTP calls, even after an earlier failed pip lookup | `oanda/fetcher.py` `fetch`: lookup gated on `gaps` being non-empty | `test_fetch_stores_candles_and_a_second_identical_fetch_makes_zero_requests`, `test_a_fully_covered_fetch_makes_zero_requests_even_after_a_failed_lookup` | `if instrument not in existing_instruments:` (dropped the `gaps and` guard) | As the architect's own decision predicts, the *first* developer test does **not** catch this mutant (its first fetch already cached the instrument); the *second* developer test does (`recorder.calls == ['/v3/accounts']`). My independent test initially made the same mistake the architect warned about — I used a *raising* client, whose exception is swallowed by `fetch`'s catch-all, so it passed against the mutant too (false negative). I rewrote it to use a *recording* client (`calls == []`) as the architect's decision text requires; it now correctly fails against the mutant. Mutant killed by developer test 2 and by my corrected test. |
| T1 | Page-boundary dedupe test must span ≥2 real pages | `test_duplicates_on_page_boundary_are_removed` rewritten to use `PAGE_SIZE + 100` rows | same test | commented out `seen_times.add(t_s)` | Fails with `CandlesValidationError: time: not strictly increasing` (the duplicate survives into the dataset). Mutant killed. |
| T2 | Clock-clamp test (`to_s = clock()`, not requested end) | new `test_candles_before_start_are_dropped_and_coverage_clamps_to_now` | same test | `to_s = requested_end_s` (dropped the `min(..., now_s)` clamp) | Fails: candles at/after the clock are no longer dropped. Mutant killed. |
| T3 | Incomplete-candle coverage tested at `fetch()` level | new `test_fetch_records_coverage_ending_at_an_incomplete_last_candle_then_retries` | same test | `covered=(gap_start_s, gap_end_s)` (dropped `result.coverage_end`) | Fails: `missing_intervals()` no longer reports the gap starting at the incomplete candle. Mutant killed. |

All 7 fixes behave exactly as both the architect's decision and the developer's handoff claim.
I did not find any item from the required-change list that was skipped or implemented
differently from the decision text.

## New tests added by the tester

File: `tests/test_t12_correction_round1_tester_verification.py` (5 new tests, independent
fixtures from the developer's own test files, per sdlc-review's "decorrelated lens" guidance):

1. `test_equal_from_and_to_exits_2_with_no_traceback_and_no_requests` — B1 edge case not
   covered by the developer (`--from == --to`, not just inverted).
2. `test_to_before_from_with_multiple_instruments_exits_2_before_first_instrument` — B1 with
   two `-i` instruments, confirming the range check runs once, globally, before the
   per-instrument loop.
3. `test_fetch_of_daily_candles_handles_pre_start_covering_candle` — B2 with a different
   covering-candle fixture (90-minute offset, cursor-based pagination) than the developer's.
4. `test_fetch_of_daily_candles_cache_not_corrupted_after_covering_candle` — B2 follow-up:
   confirms the cache is not left inconsistent (a second fetch over the same range makes 0
   calls on a client that raises on any call).
5. `test_second_fully_covered_fetch_makes_literally_no_calls_after_lookup_failure` — B3,
   independent of the developer's `RecordingClient`.

All 5 pass against the real code and all 5 fail against the corresponding mutant (verified
above). Note: my first draft of test 5 used a raising client and was vacuous against the B3
mutant for the same reason the architect flagged in the original review (the lookup's catch-all
swallows the exception) — I caught this myself by re-running the mutant check and rewrote it to
record calls instead, as documented in the table above.

```
.venv/bin/pytest tests/test_t12_correction_round1_tester_verification.py -v   # 5 passed
.venv/bin/pytest -q                                                           # 699 passed
```

## Other checks

- **Frozen files unchanged.** `git diff origin/main...HEAD --stat` touches only
  `src/fxbt/commands/fetch.py`, `src/fxbt/oanda/fetcher.py`, `tests/cli/test_fetch_cli.py`,
  `tests/oanda/test_fetcher.py`, `tests/test_smoke.py`, `tests/test_t1_tester_handoff.py` (T1
  compatibility, pre-existing from an earlier round), docs under `docs/tasks/`, and (this round)
  the new `tests/test_t12_correction_round1_tester_verification.py`. None of
  `docs/PLAN.md, SPEC.md, src/fxbt/cli.py, __init__.py, __main__.py, oanda/client.py,
  oanda/secrets.py, cache.py, tests/conftest.py, tests/oanda/conftest.py, pyproject.toml,
  .github, README.md` changed.
- **CI on exact head.** `gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=fa869bb…"`
  → run 46425329456, `CI` workflow `success`. Jobs: `lint: success`, `test (3.11): success`,
  `test (3.13): success`, `ci: success`. All four report `head_sha` = `fa869bbcce1263...`
  (the exact PR head, matching the commit this report was written against).
- **PR #10 body.** `gh pr view 10 --json body` confirms the body includes a "Correction round
  1 (card t_e7e93321)" section with the B1/B2/B3/T1-T3 summary and both kanban card ids.
- **OWNER_GUIDE C1 fix.** `docs/tasks/t_570578fa/OWNER_GUIDE.md` now says "about 120 new
  candle(s)" (was 168) with an explicit correction-round note; confirmed by reading the file.

## Handoff accuracy issue found (documentation only, not a code or test defect)

`docs/tasks/t_e7e93321/TEST_HANDOFF.md` line 51 claims:

> Expected: **34 passed** (20 in `test_fetcher.py`, 14 in `test_fetch_cli.py`).

Actual, verified twice (plain run and `-v`):

```
.venv/bin/pytest tests/oanda/test_fetcher.py tests/cli/test_fetch_cli.py -v
# 33 passed in 1.12s  (20 in test_fetcher.py, 13 in test_fetch_cli.py)
```

`grep -c "^def test_" tests/oanda/test_fetcher.py tests/cli/test_fetch_cli.py` confirms 20 and
13 respectively (33 total, not 34/14). This is the exact kind of count the architect's decision
item 7 asked to be corrected for the final head ("Update the PR body, TEST_HANDOFF and
OWNER_GUIDE counts for the new head"); the overall `694 passed` full-suite count and the
`168 → 120` candle-estimate fix are both correct, but this one sub-count in the handoff's "run
just this round's tests" section is off by one test. It does not affect correctness, coverage,
or CI, and I have not edited it (test files and this report only, per my role). The next round
(or a trivial follow-up edit) should change "34 passed (20 … 14 …)" to "33 passed (20 … 13 …)".

## Acceptance-criteria coverage

Every required item from the architect's decision (B1, B2, B3, T1, T2, T3) is covered by at
least one developer test and at least one independent tester test, all confirmed mutant-killing
above. The doc-count fix (item 7, partial) and the OWNER_GUIDE/PR body sync are otherwise done;
only the one sub-count noted above is wrong. No acceptance criterion is uncovered.

## Full-suite result

```
.venv/bin/pytest -q
699 passed in 10.9s
```

## Verdict

All required behavioral fixes (B1, B2, B3) and all required test-hardening items (T1, T2, T3)
are implemented exactly as decided and are independently verified, including against a fresh
set of tester-written mutant-killing tests. Frozen files are untouched. CI is green on the exact
PR head. The only issue found is a cosmetic one-line test-count typo in `TEST_HANDOFF.md`
("34"/"14" vs. the actual "33"/"13"), which does not affect any acceptance criterion, test
result, or CI outcome — flagged above for a trivial doc fix, not blocking this round.
