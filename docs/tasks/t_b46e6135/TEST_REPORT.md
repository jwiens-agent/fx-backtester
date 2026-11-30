# T12 correction round 2 — TEST_REPORT

Card: t_b46e6135. PR: https://github.com/jwiens-agent/fx-backtester/pull/10
(branch `feat/t12-fetch`). Developer handoff reviewed:
`docs/tasks/t_b46e6135/TEST_HANDOFF.md`. Architect decision (required changes)
and review report, both read in full:
- https://github.com/jwiens-agent/fx-backtester/pull/10#issuecomment-7279873116
- https://github.com/jwiens-agent/fx-backtester/pull/10#issuecomment-7279830884

Developer's head at handoff time: `e00a7368fe8b178b10a97216990b1cc41d1d965e`
(`e00a736`). This report adds one new test file,
`tests/test_t12_correction_round2_tester_verification.py`, written
independently of the developer's own additions to
`tests/oanda/test_fetcher.py` and `tests/cli/test_fetch_cli.py` (different
granularities — D and W instead of H1 —, a hand-rolled fake client instead of
reusing `CoveringFirstServer`/`CoveringIncompleteServer`, a direct
`cache.store` check for D3b, and a static AST check of the CLI's
exception handling), to avoid rubber-stamping the developer's exact inputs.

## Setup

```
cd <repo>/.worktrees/t_b46e6135
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Test cases (new tester file)

Run with:

```
.venv/bin/pytest tests/test_t12_correction_round2_tester_verification.py -v
```

| # | Test | What it proves | Result |
|---|---|---|---|
| 1 | `test_fetch_daily_from_inside_forming_candle_does_not_raise` | R-1 at `fetch()` level, **D granularity** (the architect's own "today on D" reproduction, not the developer's H1 case): `start`=2026-11-30T00:00Z, clock=2026-11-30T15:00Z, server returns only the incomplete daily candle starting 2026-11-29T22:00Z (covers `start`, starts before it). Asserts no raise, `new_candles==0`, `missing_intervals(start, clock) == [(start, clock)]` (coverage end not left earlier than `start`), and a follow-up fetch's first request has `from == start`. | **PASS** |
| 2 | `test_mutant_reverting_the_clamp_is_caught_by_this_test` | Algebraic/direct-`cache.store` check: for test 1's inputs, the pre-fix formula `min(clock, forming_start)` is `< start`, and feeding that straight into `cache.store(covered=...)` raises `ValueError: store: covered end must not be before covered start` — reproducing R-1's crash from first principles, independent of `fetch_candles`'s internals. The post-fix formula `max(start, ...)` does not raise. | **PASS** |
| 3 | `test_zero_width_covered_interval_is_accepted_and_reported_as_a_gap_before_it` | D3b: `cache.store` accepts a zero-width `covered=(start, start)` interval directly (no `fetch()` involved), and `missing_intervals` still reports `[start, end)` as missing afterward (and `[start-1h, start)` as missing before it) — the zero-width record doesn't silently look "covered". | **PASS** |
| 4 | `test_cli_fetch_weekly_from_inside_forming_candle_exits_0` | R-1 through the real `fetch_cmd.main()` entry point, **W granularity** (the architect's "fetch this week" reproduction), with the real clock and a `MockTransport`. `--from` = most recent Monday midnight; the only candle OANDA returns is the incomplete weekly candle starting the preceding Sunday 22:00Z (before `from`). Asserts exit 0, no `Traceback` in stderr, `"0 new candle(s)"` in stdout. | **PASS** |
| 5 | `test_commands_fetch_has_no_bare_or_broad_valueerror_catch_around_fetch_call` | Statically verifies (via `ast`) that the `try` block wrapping the `fetch()` call inside `fxbt.commands.fetch.main` has no handler for `ValueError`, `Exception`, `BaseException`, or a bare `except:` — the architect's "no broad ValueError catch in the CLI" requirement, checked against the actual source rather than trusted from the handoff. | **PASS** |

### Mutant check (test 1 and test 4 must fail when the clamp is reverted)

```
sed -i 's/coverage_end_s = max(start_s, min(coverage_end_s, incomplete_seen_at))/coverage_end_s = min(coverage_end_s, incomplete_seen_at)/' src/fxbt/oanda/fetcher.py
.venv/bin/pytest tests/test_t12_correction_round2_tester_verification.py -v
# -> test_fetch_daily_from_inside_forming_candle_does_not_raise: FAILED
#    (ValueError: store: covered end must not be before covered start)
# -> test_cli_fetch_weekly_from_inside_forming_candle_exits_0: FAILED (same)
# -> the other 3 tests still pass (they don't exercise fetch_candles's clamp)
git checkout -- src/fxbt/oanda/fetcher.py   # restore
```

Verified: **2 failed / 3 passed** with the clamp reverted, both failures the
exact `ValueError` R-1 describes. Restored and reconfirmed `fetcher.py` is
byte-for-byte unchanged (`git diff --stat` empty) afterward.

I also independently re-ran the developer's own required mutant check
(reverting the same line) against the developer's two tests
(`tests/oanda/test_fetcher.py::test_fetch_from_inside_the_forming_candle_does_not_raise_and_covers_nothing`
and
`tests/cli/test_fetch_cli.py::test_fetch_from_inside_the_forming_candle_exits_0_with_no_traceback`):
both fail with the same `ValueError` when the clamp is reverted, and the full
suite is clean again once restored.

## Acceptance criteria -> coverage

From the card body and the architect's required changes:

| Criterion | Covered by |
|---|---|
| Core fix: `fetcher.py:226-227` is exactly `coverage_end_s = max(start_s, min(coverage_end_s, incomplete_seen_at))` | Read directly (`git diff 8a61931..e00a736 -- src/fxbt/oanda/fetcher.py`); confirmed verbatim. Exercised by tests 1, 2, 4. |
| Required `fetch()`-level regression test (H1, start 10:30Z, clock 10:45Z, incomplete candle 10:00Z: no raise, `new_candles==0`, coverage end==start, follow-up `from==start`; must fail when clamp reverted) | Developer's `tests/oanda/test_fetcher.py::test_fetch_from_inside_the_forming_candle_does_not_raise_and_covers_nothing` — read, run, and independently mutant-checked (fails on revert). My test 1 reproduces the same property on a different granularity/fixture. |
| No broad `ValueError` catch in the CLI | My test 5 (static AST check) + developer's claim that `src/fxbt/commands/fetch.py` is byte-for-byte unchanged this round, confirmed via `git diff 8a61931..e00a736 --stat -- src/fxbt/commands/fetch.py` (empty). |
| Branch/push: fast-forward onto `feat/t12-fetch`, no new PR | Confirmed: `origin/feat/t12-fetch` head is `e00a736...`, linear history `fa869bb -> 8a61931 -> e00a736`; no second PR exists for this branch. |
| Frozen files unchanged | `git diff origin/main...origin/feat/t12-fetch -- <frozen file list>` is empty (0 lines) for all of `docs/PLAN.md`, `SPEC.md`, `src/fxbt/cli.py`, `__init__.py`, `__main__.py`, `oanda/client.py`, `oanda/secrets.py`, `cache.py`, `tests/conftest.py`, `tests/oanda/conftest.py`, `pyproject.toml`, `.github`, `README.md`. |
| Non-blocking nits N-1 through N-6 applied | Read the round's diff for each: N-1 (33-vs-34 count correction — actual split verified as 21/15=36 by running the two files directly), N-2 (694→702 refreshed in both docs and the PR body), N-3 (new `test_from_and_to_both_in_the_future_exits_2_with_no_requests`, in the 702-passed suite), N-4 (test renamed to `test_clock_clamp_drops_candles_at_or_after_now`), N-5 (test 4/5 docstring + recording-client fix in the tester verification file), N-6 ("about 120" removed from OWNER_GUIDE). All confirmed present in the diff. |
| Docs/handoff/PR body counts refreshed at the **final** head | At the time of this review (before my own commit), `702 passed` appears in `docs/tasks/t_e7e93321/`, `docs/tasks/t_570578fa/` and this card's own `OWNER_GUIDE.md`/`TEST_HANDOFF.md`, and in the PR body (verified with `gh pr view 10 --json body`). My own commit below adds 5 more tests (707 total); see "Final head" note. |
| CI green on exact head (lint, test (3.11), test (3.13), ci) | `gh api repos/jwiens-agent/fx-backtester/actions/runs/46429777882/jobs` on head `e00a7368fe8b178b10a97216990b1cc41d1d965e`: all four jobs `completed`/`success`. Re-verified for my own pushed head below. |
| D3b clarification (coverage end clamped to ≥ `start`) | My test 3, directly against `cache.store`. |

No acceptance criterion from the card is uncovered.

## Full suite

```
.venv/bin/ruff check .                 # All checks passed!
.venv/bin/ruff format --check .        # N files already formatted
.venv/bin/pytest -q                    # 707 passed (702 developer's + 5 tester's new)
```

Result: **707 passed, 0 failed, 0 skipped.**

## Handoff accuracy

The developer's `TEST_HANDOFF.md` is accurate: the quoted fix line, the two
required tests' behavior, the mutant-kill claim, and the N-1–N-6 nit list all
match what's actually in the diff and pass under execution. Nothing in the
handoff was unclear or wrong. One minor observation (not a defect): the
handoff's own full-suite count (`702 passed`) will go stale again the moment
any reviewer/tester adds tests on top, same as it did for the architect's
N-2 — this is an inherent property of the "refresh counts in docs" workflow,
not something to fix here.

## What I did NOT test

- Did not re-litigate B1/B2/B3/T1/T2/T3 (round-1 items) — already accepted
  by the architect at `8a61931` and unchanged by this round's diff.
- Did not test against a real OANDA account (offline only, as instructed).
