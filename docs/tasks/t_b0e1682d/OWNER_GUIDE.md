# Owner guide: fetch fix correction round 1 (card t_b0e1682d)

## What changed, and why

This is round 1 of corrections on `fix/fetch-short-page` (PR #23), after
the architect reviewed it and required 3 fixes plus asked that several
cheap test-hardening items be folded in. Nothing here changes the shape of
the original fix (a short page still doesn't end pagination by itself);
it closes two real gaps the review found in it, and fixes a broken
instruction in the owner-facing docs.

1. **A false alarm on monthly data (R1).** The original fix added a
   log-only `WARNING` for suspiciously large gaps between candles, using a
   fixed 10-day threshold. That is correct for most granularities, but
   monthly (`"M"`) candles are routinely 28-31 days apart, so the WARNING
   fired on *every single one* of them — 83 WARNINGs for 84 monthly
   candles, confirmed by the architect's own probe through the real
   `fxbt fetch` CLI entry point. It's now fixed to use the same
   granularity-aware threshold, `max(2 * granularity, 10 days)`, that the
   first-candle check already used (62 days for `"M"`, which a real
   28-31-day gap never approaches).

2. **A second, independent silent-truncation route (R2).** The whole point
   of this PR was "never silently truncate a fetch." The review found one
   more way it could still happen: if OANDA (or anything in between) ever
   returns a 200 response with no `candles` list at all — an empty `{}`,
   `{"candles": null}`, or an error body like `{"errorMessage": "..."}` —
   the old code treated that exactly like a genuine empty page, i.e. "no
   more data," and recorded the whole requested range as covered anyway.
   That's now fixed: any 200 body without a real `candles` list raises an
   error and stores nothing for that gap, the same safe failure mode the
   rest of this PR already uses for other abnormal terminations. A
   genuine `{"candles": []}` (actual end of data) is unaffected.

3. **A broken "see the bug for yourself" recipe (R3).** The owner guide's
   manual check 2 told you to check out `main` and apply a one-line
   change to see the regression tests fail. That doesn't work — the new
   tests don't exist on `main`, so the recipe silently selects 0 tests and
   exits as if everything passed. It's now rewritten to stay on the fix
   branch (where the tests actually live) and apply the mutant there.

A handful of small, non-blocking test-quality fixes from the review were
folded in too (renamed a misleadingly-named test, removed one dead code
path, gave one test real margin against a boundary condition instead of
sitting on it by luck, and made two "stuck server" fakes fail fast instead
of hanging if a future change removes their safety bound). None of these
change any user-visible behavior.

## How to run it on the Mac

```bash
cd fx-backtester   # repo root
git fetch origin
git checkout fix/fetch-short-page
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q          # should print "1415 passed"
ruff check src tests          # should print "All checks passed!"
```

What to look at: the test count going from 1407 (last round) to 1415 (this
round) — 8 new tests, nothing removed, confirming nothing regressed while
these fixes went in.

## Step-by-step manual checks

1. **See the monthly false-alarm is gone.**
   ```bash
   python -m pytest tests/oanda/test_fetcher.py -k integrity_check -v
   ```
   Expected: 3 passed. Read the names — they say exactly what each one
   checks (0 warnings for 2+ years of monthly candles, exactly 1 warning
   for a real 12-day hole, 0 warnings for a normal weekend).

2. **See the silent-truncation gap is closed.**
   ```bash
   python -m pytest tests/oanda/test_fetcher.py -k malformed_second_page -v
   ```
   Expected: 3 passed (one per malformed response shape: empty dict, null
   `candles`, an error body). Each one checks that `fetch()` raises an
   error *and* that a fresh `missing_intervals` call afterward still says
   the whole range is missing — nothing was silently kept as "done."

3. **Follow the fixed owner-guide recipe yourself.** Open
   `docs/tasks/t_e84bfc69/OWNER_GUIDE.md`, "Manual checks you can do
   yourself", item 2, and follow it exactly as written (stay on
   `fix/fetch-short-page`, don't switch to `main`). Expect 2 failures, not
   "0 selected" — this is the broken recipe from before, now fixed.

4. **Delete and re-fetch a real cache folder**, with a real token, for a
   long range on an instrument you care about — unchanged from before,
   this is still the one check that needs your OANDA demo token and
   network access, and still hasn't been done by any agent in this
   process.

## Files worth reading, in order

1. `src/fxbt/oanda/fetcher.py` — the two real fixes (R1's gap threshold,
   R2's malformed-body check), plus the small dead-code removal (m4).
2. `tests/oanda/test_fetcher.py` — the 8 new tests (3 for R1, 2 for R2's
   core requirement plus a guard-rail, 1 for the `_page_bound` formula,
   grouped near the end of the file), plus the small in-place fixes to
   existing tests (rename, seed/margin change, comment fix, call-count
   caps).
3. `docs/tasks/t_e84bfc69/OWNER_GUIDE.md` — the corrected manual check 2
   recipe, and a short new paragraph describing R1/R2 for anyone reading
   the PR body (this file is also the PR body).
4. `docs/tasks/t_e84bfc69/TEST_REPORT.md` and `TEST_HANDOFF.md` — minor
   corrections (stale pass-count, test rename, seed change), with the
   original tester's claims left intact and a correction note added
   rather than silently rewritten, so the audit trail stays honest about
   what the original tester actually did.
5. `docs/tasks/t_b0e1682d/TEST_HANDOFF.md` (this round's own handoff) —
   the full list of new/changed tests with the exact mutant each one
   kills.

`docs/PLAN.md` and `SPEC.md` were left untouched, as the card required;
the architect is amending PLAN §3.8 in a separate docs-only PR.

## Known limits / not tested

- Still nothing here was run against the real OANDA API; everything is
  checked against fakes. The architect's own probe (described in the
  architect decision comment on PR #23) is the closest anyone has gotten
  to a real-API-shaped check, and even that used a fake transport, not a
  live server.
- The gap-WARNING is still log-only; it can tell you something looks
  wrong, but it cannot stop or correct a fetch by itself.
- D1 (a trailing-gap warning for a premature empty page) and D2 (a
  cursor-advance guard) were both explicitly left out of this round, per
  the architect's decision — D1 would need care for "M" granularity with
  `to = now`, and D2 is optional hardening beyond what the spec requires.

## CI and exact head

At the time this round was implemented, the head was still being pushed;
the exact final commit SHA and the CI result for it
(`lint`, `test (3.11)`, `test (3.13)`, `ci`) are recorded in the kanban
handoff for this card and in the PR #23 body, both updated to the exact
final head before this card was handed to the tester.
