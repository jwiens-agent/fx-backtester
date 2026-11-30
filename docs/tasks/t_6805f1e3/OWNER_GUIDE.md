# OWNER_GUIDE — T17 correction round 1 (card t_6805f1e3)

## What changed and why

The architect reviewed PR #19 (the Donchian ATR + volume example,
T17) and found one real bug: the rule that closes a trade when price
crosses back through the middle of the channel didn't check *which
direction* the open trade actually was. On an exact tie — price
sitting precisely on the midline for a candle before moving again —
this could close a long on a move that was actually in its favour
(and the mirror case for shorts). That's rare on the fake/synthetic
test data (which never lands on exact ties) but routine on real
broker prices, which sit on a fixed decimal grid. This round fixes
that (R1), adds the two tests the architect specified to catch it
(R2), corrects the parts of the documentation that claimed this
couldn't happen (R3), and merges in T16 (the RSI example that landed
on `main` while this was in review) so the two PRs' shared test files
agree on the full list of built-in algorithms (R4).

## How to run it on the Mac

```
cd fx-backtester
git fetch origin
git checkout feat/t17-donchian
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Run the Donchian example the same way as before — nothing about
running it from the command line changed:

```
.venv/bin/fxbt run --algo donchian_atr -i EUR_USD -g H1 \
  --from 2024-01-01 --to 2024-04-01 --synthetic --seed 1 --out /tmp/donchian-demo
```

## Step-by-step manual checks

1. **The fix compiles and the algorithm still runs.**
   ```
   .venv/bin/fxbt list-algos
   ```
   Expect three rows: `sma_cross`, `rsi_reversion`, `donchian_atr`.

2. **The new tests pass.**
   ```
   .venv/bin/pytest -q tests/examples/test_donchian_atr.py
   ```
   Expect `83 passed` (75 before this round + 8 new: 2 regression
   tests for the exact-touch fix, 5 parametrized cases of the
   grid-rounded property test, 1 hardening test).

3. **The full suite and linters are clean.**
   ```
   .venv/bin/ruff check .
   .venv/bin/ruff format --check .
   .venv/bin/pytest -q
   ```
   Expect `1330 passed`, "All checks passed!", and all files already
   formatted.

4. **See the bug it fixes, concretely.** This is the clearest way to
   see what changed. In a Python shell inside the venv:
   ```python
   import numpy as np
   from fxbt.candles import Candles
   from fxbt.examples.donchian_atr import DonchianAtr

   close = np.array([1.0, 1.1, 1.0, 1.2, 1.1, 1.1, 1.2, 1.25, 1.3])
   n = len(close)
   time = np.datetime64("2024-01-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(1, "h")
   candles = Candles(time=time, open=close, high=close, low=close, close=close,
                      volume=np.ones(n), instrument="EUR_USD", granularity="H1")
   algo = DonchianAtr(period=3, atr_period=1, volume_period=1, volume_factor=0.5)
   print(algo.signals(candles).action)
   ```
   Expect `[0 0 0 1 0 0 0 1 1]` — a long opens at index 3 and is
   **never closed** (no `2`, which is `CLOSE`, anywhere). Before this
   fix, index 6 would show a spurious `CLOSE` even though price was
   rising in the trade's favour at that point.

5. **CI is green on the exact head.**
   ```
   gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=373506b66dcd8ed4f501fa80c7f3d14de6887056" \
     --jq '.workflow_runs[] | {name, status, conclusion}'
   ```
   Expect `{"name":"CI","status":"completed","conclusion":"success"}`.

## Files worth reading, in order

1. `src/fxbt/examples/donchian_atr.py` — the fix. Read the rewritten
   module docstring's exit paragraph first (explains `last_dir` and
   why it matters), then the `signals()` method's new `last_dir`
   computation and the changed `exit_mask` line right below it.
2. `tests/examples/test_donchian_atr.py` — the new tests, near the
   existing exit tests: `test_exact_midline_touch_does_not_close_*`
   (the exact repro) and
   `test_position_series_matches_plan_rule_on_grid_rounded_data` (the
   broader property check). The N3 hardening test is in the warm-up
   section.
3. `tests/test_discovery.py`, `tests/test_t13_tester_handoff.py` — the
   merge-conflict resolution: both files now expect all three
   built-ins (`sma_cross`, `rsi_reversion`, `donchian_atr`).
4. `docs/tasks/t_667c1dcb/OWNER_GUIDE.md`,
   `docs/tasks/t_667c1dcb/TEST_HANDOFF.md` — the original task's docs,
   corrected in place for the new exit behavior and the refreshed test
   counts.

## Known limits, and what wasn't tested

- The fix only changes behavior at an *exact* tie between `close` and
  the midline. It was verified against the architect's hand-built
  repro and a 5-decimal-place-rounded synthetic property test (5
  seeds), but not against a live feed of real OANDA prices — that is
  out of scope for this offline-only correction round, same as every
  other example in this repo.
- The non-blocking items N1, N2, N4, N5, N6 from the architect's
  review (additional mutation-hardening tests, and a constructor
  `OverflowError` edge case shared with T15) were **not** folded into
  this round; only N3 (the `size_ready` hardening test, explicitly
  recommended) and N7-N10 (doc/comment fixes) were done, per the
  card's "cheap, fold in only if cheap" guidance. These remain open
  follow-ups if the architect wants them in a later round.
- `docs/TUTORIAL.md` and the README quickstart still don't mention
  `donchian_atr` (that's T18/T20's job, unchanged from the prior
  round).
