# OWNER_GUIDE — T6 correction round 1 (card t_505ebb72)

## What changed and why

This is correction round 1 of 5 on T6 (`fxbt.indicators`, PR #11),
responding to the architect's review comment on the PR. One real
defect, one doc requirement, one doc refresh, and four recommended
test-hardening additions — no API or behavior change on finite input.

- **The fix:** `rsi` used to turn a `NaN` input into a fabricated,
  finite-looking RSI value instead of `NaN`. Example:
  `rsi(sma(x, 3), 2)` used to say `50` at the point where both its
  inputs were actually undefined. It now says `NaN` there, matching
  how `atr` already worked. Nothing about `rsi` on ordinary, fully
  finite price data changed.
- **The docs:** `src/fxbt/indicators.py`'s module docstring now
  explicitly states this NaN policy, and no longer claims every
  function returns `float64` (`cross_above`/`cross_below` return
  `bool`, which was already true and already tested — just not
  documented correctly).
- **The refresh:** `docs/tasks/t_3dd41750/OWNER_GUIDE.md` (the main
  task's owner guide) and the PR #11 body now say the current test
  count (817, not the stale 767) and file list (7 files, not 3) and
  current CI status.
- **The hardening:** four small groups of extra tests the architect
  recommended but did not require — cross_* tie boundaries, `n ==
  len(x)` edge cases, `match=` on validation error assertions, and
  one test that reaches the `fxbt.__getattr__` "indicators" branch
  directly instead of always short-circuiting through a real import.

See `docs/tasks/t_3dd41750/OWNER_GUIDE.md` for the full picture of what
T6 adds (it covers both the original round and this one); this file
only covers what is new in this round.

## How to run it on the Mac

```
cd fx-backtester
git fetch origin
git checkout feat/t6-indicators
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expect **817 passed**.

## Step-by-step manual checks

1. **See the fix with your own eyes.**

   ```
   .venv/bin/python -c "
   from fxbt import indicators as ind
   import numpy as np
   print(ind.rsi(ind.sma(np.array([1.,2.,1.,4.,3.,6.,5.,8.]), 3), 2))
   "
   ```

   Expected: `[nan nan nan nan nan nan nan nan]` — all `NaN`. If you
   check out the commit just before this round
   (`8d029c52fbf6eba69a7cee167b975a6ecddecefb`, the PR's prior head)
   and run the same snippet, you will see `[nan nan nan nan 100.
   100. ...]` instead — finite numbers computed from undefined data.

2. **Run just the new tests.**
   `.venv/bin/pytest -q tests/test_indicators.py -k "nan or tie or n_equals or window_validation"`
   → expect them all to pass (count varies with pytest's `-k`
   matching, but none should fail or error).

3. **Confirm the fix is actually needed (fails before it).** This is
   optional and destructive to your working tree, so only do it in a
   throwaway checkout: `git stash`, edit `src/fxbt/indicators.py`'s
   `rsi` function to remove the two `np.where(nan_delta, np.nan, ...)`
   lines, then `.venv/bin/pytest -q tests/test_indicators.py -k nan`
   → expect 4 failures. `git stash pop` (or just discard the throwaway
   checkout) to get the fix back.

4. **Lint.** `.venv/bin/ruff check . && .venv/bin/ruff format --check .`
   → both clean.

5. **CI.** `gh pr checks 11` on this round's head commit → `lint`,
   `test (3.11)`, `test (3.13)`, `ci` all green.

## Files worth reading, in order

1. `src/fxbt/indicators.py` — just the `rsi` function and the module
   docstring's new "NaN-input policy" paragraph; everything else is
   unchanged from the original round.
2. `tests/test_indicators.py` — the four new tests under the `# R1/R2`
   comment (that's the actual bug fix evidence), then skim the `# F1`,
   `# F2`, `# F3` sections if you want the hardening detail.
3. `tests/test_public_api_lazy.py` — the one new test at the bottom
   (F4).
4. `docs/tasks/t_3dd41750/OWNER_GUIDE.md` — refreshed counts/file
   list/CI status for the overall task.
5. `docs/tasks/t_505ebb72/TEST_HANDOFF.md` — full test-by-test detail
   for this round, if you want more than this guide.

## Known limits / not tested

- This round does not change `rsi`'s or `atr`'s behavior on finite
  input at all — only on `NaN` input. If you were relying on the old
  (buggy) behavior of `rsi` fabricating a value from `NaN` input
  anywhere, that is now gone by design (that is the point of the fix).
  Nothing in the current codebase did rely on it (T7/T16/T17, which
  use these functions, do not exist yet).
- Whether a future, separate "NaN-tolerant" RSI/ATR variant should
  exist (one that skips leading NaN rather than propagating it
  forever) is an open design question for the owner, raised by the
  architect as D3 on the PR. This round deliberately does not attempt
  that — it only makes the existing function stop fabricating values,
  per the architect's explicit instruction not to add "leading-NaN
  skipping" or "a warm-up restart".
