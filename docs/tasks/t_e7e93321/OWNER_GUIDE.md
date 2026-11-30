# T12 correction round 1 — owner guide

## What changed and why

The architect reviewed PR #10 (T12: the real `fxbt fetch`) and requested changes based on
three real defects the reviewer reproduced, plus three T12 acceptance checks that were only
testing themselves, not the behavior they claimed to cover. This round fixes all six, with no
change to what `fxbt fetch` is supposed to do — only to make it actually do it, and to make
the tests actually check it.

1. **`--to` before `--from` used to crash with a traceback and exit code 1.** Now it's a
   clean "usage error", exit code 2, with a one-line message — the same treatment every other
   bad-argument case already got. Same for a `--from` date in the future.
2. **A perfectly normal command like `fxbt fetch -i EUR_USD -g D --from 2024-01-01` could
   crash and store nothing**, because OANDA can hand back a candle that starts slightly
   *before* the date you asked for (its own documented behavior for a daily/weekly candle:
   it gives you the candle that "covers" your start time). The fetcher now quietly drops that
   one pre-start candle instead of choking on it.
3. **A fetch that found nothing new to download could still quietly make a network call**,
   if an earlier attempt to look up the instrument's pip size had failed. Now a fully covered
   fetch never makes a request, full stop; the pip-size lookup only happens again the next
   time there's actually new data to fetch.

Nothing about the command's flags, output format, or behavior changed from your point of
view as the owner — these are all bug fixes to edge cases that a "no second run should ever
reach OANDA for data it already has" and "bad dates are a clean error" promise depends on.

## How to run it on the Mac

```
cd <path to the repo, on the feat/t12-fetch branch, at this round's head>
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

You should see `694 passed`. Everything here still runs entirely offline — no real OANDA
account or token is touched by the automated tests.

## Step-by-step manual checks

1. **Inverted range is a clean error, not a crash.**
   ```
   OANDA_API_TOKEN=x .venv/bin/fxbt fetch -i EUR_USD -g H1 --from 2024-02-01 --to 2024-01-01
   ```
   Expected: exits with code 2 (check with `echo $?` right after), and stderr prints a short
   message about `--from`/`--to` — no `Traceback (most recent call last)` anywhere.

2. **A future `--from` is also a clean error.**
   ```
   OANDA_API_TOKEN=x .venv/bin/fxbt fetch -i EUR_USD -g H1 --from 2099-01-01
   ```
   Expected: same as above — exit 2, a one-line message, no traceback.

3. **(Optional, needs a real OANDA demo token) The daily-granularity case that used to
   crash.**
   ```
   export OANDA_API_TOKEN=<your demo token>
   .venv/bin/fxbt fetch -i EUR_USD -g D --from 2024-01-01 --to 2024-02-01 --cache-dir /tmp/fxbt-demo-cache
   ```
   Expected: succeeds with a normal summary line (no crash). This is the exact command the
   review report named as the one the owner could use to settle the real OANDA behavior.

4. **(Optional, needs a real OANDA demo token) Cache reuse still makes zero calls, even after
   a bad run.** Run the same `fetch` command twice in a row (any instrument/granularity);
   the second run should print `0 page(s), 0 new candle(s), covered (already covered; ...)`
   and complete instantly (no network delay).

## Files worth reading, in order

1. `src/fxbt/commands/fetch.py` — the new usage-error check near the top of `main()` (B1):
   look for the comment starting `# B1 (§3.11)`.
2. `src/fxbt/oanda/fetcher.py` — two small, targeted changes: the `t_s < start_s or t_s >=
   to_s` drop inside `fetch_candles` (B2), and the `if gaps and instrument not in
   existing_instruments` guard inside `fetch` (B3).
3. `tests/oanda/test_fetcher.py` — the new/rewritten tests, in this order: the dedupe test
   with real multi-page pagination (T1), the clock-clamp test (T2), the pre-start-candle test
   (B2), the two zero-request tests (B3), and the fetch()-level incomplete-candle test (T3).
4. `tests/cli/test_fetch_cli.py` — the two new B1 tests, using a transport that counts every
   request it would have sent and asserts the count stays zero.
5. `docs/tasks/t_570578fa/OWNER_GUIDE.md` and `TEST_HANDOFF.md` — updated counts (`694
   passed` instead of `688`) and the corrected "about 120 candles" instead of "168" for a
   sample EUR_USD H1 week (168 counted a full weekend; FX markets are closed then).

## Known limits, and anything not tested

- `fxbt fetch --config FILE` is still not implemented (unchanged from the original round;
  that's T14's job, flagged by the architect as a plan note, not a defect in this card).
- B2's fix is confirmed with a fake server, not a real OANDA demo account, because this
  environment is offline-only. The review report and this guide both name the exact real
  command (`fxbt fetch -i EUR_USD -g D --from 2024-01-01 --to 2024-02-01`) for the owner to
  run once with a demo token, if real-world confirmation is wanted.
- The "optional hardening" items the architect listed as non-blocking (T4-T8, C3, C4) were
  not touched in this round — only the required B1, B2, B3, T1, T2, T3 items.
