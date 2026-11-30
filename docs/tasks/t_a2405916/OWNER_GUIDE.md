# T2 correction round 2 — owner guide (card t_a2405916)

## What changed and why

This is the second correction round on T2 (the core OHLCV data types:
`Candles`, `instruments`, `synthetic`, `timeutil`). The architect's
round-1 review found two blocking defects and five minor hardening
gaps in the round-1 fixes themselves:

- **MJ1 — a real regression.** Slicing `Candles` with a negative step
  (`c[::-1]`) silently produced an invalid object: its `time` column
  ran backwards, which breaks an invariant every later task (the
  algorithm engine, reports, etc.) relies on. Fixed by rejecting any
  slice with a step `<= 0` up front.
- **MJ2 — a test that could never fail.** The "more than one drift
  regime is present" test asserted something that per-candle noise
  alone always makes true, so it could not catch a mutant that removed
  drift regimes entirely. Replaced with a variance-ratio statistic
  that is provably sensitive to whether regimes exist.
- **m1-m7 — smaller hardening and test-pinning fixes**: a volume value
  right at the int64 boundary (`2**63`) now gets a consistent,
  platform-independent rejection instead of depending on how C casts
  an out-of-range float; an extreme integer epoch that becomes `NaT`
  only after conversion to seconds is now caught on every code path,
  not just the datetime64-input path; `instruments.json`'s
  `pipLocation` is now bounded to a plausible range `[-10, 0]` and a
  pathologically nested file no longer raises a raw `RecursionError`;
  several tests that could pass against a broken implementation now
  pin something specific (an index, a message, a JSON key, a wick-scale
  ratio); and `synthetic_candles`'s `start_price`/`n` arguments now
  accept numpy scalar types (`np.float64`, `np.int64`, ...), not just
  plain Python `int`/`float`.

No CLI, plan, or spec changes. The public behaviour for well-formed
inputs is unchanged; only edge-case handling got stricter or more
tested.

## How to run it on the Mac

```
cd fx-backtester   # or wherever this branch is checked out
git fetch origin
git checkout feat/t2-core-data
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expect **291 passed**, no warnings. Then:

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Both should report clean.

## Step-by-step manual checks

1. **Negative-step slicing now raises.**
   ```
   .venv/bin/python
   >>> from fxbt.synthetic import synthetic_candles
   >>> c = synthetic_candles(n=10, start="2024-01-01", seed=0)
   >>> c[::-1]
   ```
   Expected: `ValueError`. Before this round this silently returned a
   `Candles` with time running backwards.

2. **Positive-step slicing still works as a cheap view.**
   ```
   >>> import numpy as np
   >>> sub = c[::2]
   >>> np.shares_memory(sub.open, c.open)
   True
   >>> sub.open.flags.writeable
   False
   ```

3. **The drift-regime test now actually measures something.**
   ```
   >>> c = synthetic_candles(n=300_000, start="2024-01-01", granularity="M1", seed=0)
   >>> lr = np.log(c.close) - np.log(c.open)
   >>> blocks = lr[: (len(lr)//300)*300].reshape(-1, 300)
   >>> ratio = blocks.mean(axis=1).var() / (blocks.var(axis=1).mean() / 300)
   >>> ratio
   ```
   Expected: a number around 1.86-2.10 (regimes are present). The old
   test could never have told you this.

4. **A volume value right at the int64 boundary is rejected
   consistently.**
   ```
   >>> from fxbt.candles import Candles
   >>> import numpy as np
   >>> t = np.datetime64("2024-01-01", "s") + np.arange(3) * np.timedelta64(60, "s")
   >>> Candles(time=t, open=[1,1,1], high=[1,1,1], low=[1,1,1], close=[1,1,1],
   ...         volume=[1.0, 2.0**63, 3.0], instrument="EUR_USD", granularity="M1")
   ```
   Expected: `ValueError: volume: value exceeds int64 range at index 1`
   on both Apple Silicon and x86 — not a platform-dependent surprise.

5. **A deeply nested `instruments.json` no longer crashes pip-size
   lookup.**
   ```
   >>> from pathlib import Path
   >>> from fxbt.instruments import resolve_pip_size
   >>> p = Path("/tmp/t2_bad_instr"); (p / "oanda").mkdir(parents=True, exist_ok=True)
   >>> (p / "oanda" / "instruments.json").write_text("[" * 100000)
   >>> resolve_pip_size("EUR_USD", cache_dir=p)
   (0.0001, 'fallback')
   ```
   Before this round, this raised a raw `RecursionError`.

6. **Full suite and lint, as above.** Expect **291 passed**, clean ruff.

## Files worth reading, in order

1. `src/fxbt/candles.py` — `_as_volume` (the new int64-boundary range
   check), `_as_time` (NaT checked after conversion on the integer
   path too, and the strictly-increasing check now compares
   `datetime64` values directly instead of via an int64 diff), and
   `__getitem__` (the new non-positive-step guard).
2. `src/fxbt/instruments.py` — `_oanda_pip_size`: the new
   `_PIP_LOCATION_MIN`/`MAX` bound, the `0 < size < inf` check, and
   `RecursionError` added to the malformed-JSON except clause.
3. `src/fxbt/synthetic.py` — the `n`/`start_price` validation now uses
   `operator.index`/`numbers.Real` instead of a plain `isinstance(int)`
   / `isinstance(int | float)` check, so numpy scalars are accepted.
4. `tests/test_candles.py` — the new `getitem`, volume-boundary, and
   NaT/monotonic sections at the end of the file.
5. `tests/test_synthetic.py` — `_block_variance_ratio` and
   `test_drift_regime_variance_ratio_exceeds_one_point_five` (replaces
   the vacuous regime test), plus the wick-scale and numpy-scalar
   tests.
6. `tests/test_instruments.py` — the pip-location plausibility and
   deeply-nested-JSON tests, and the JSON-key version of the
   name-validation test.
7. `docs/tasks/t_83a8c946/*` and `docs/tasks/t_5ff5e04e/*` — stale test
   counts, a stale `-k` count, a wrong frozen-file command, and a wrong
   comment-id reference are annotated with "Note (correction round 2
   / round 1)" pointers to the real current numbers, rather than
   rewritten wholesale (they're historical records of what those
   earlier rounds actually verified at the time).

## Known limits / not tested here

- The variance-ratio statistic (MJ2) is itself a Monte Carlo
  measurement with sampling noise; the 1.5 threshold has headroom
  against the observed 1.86-2.10 (regimes present) vs 0.96-1.06 (no
  regimes) range, but a sufficiently adversarial or unlucky seed could
  in principle land closer to the threshold. Seeds 0-4 are what the
  architect specified and what this round verifies.
- `_PIP_LOCATION_MIN`/`MAX = (-10, 0)` is a plausibility bound chosen
  per the architect's instruction, not derived from an exhaustive list
  of real OANDA instruments; if a real OANDA pair ever uses a
  `pipLocation` outside that range, `resolve_pip_size` will silently
  fall back to the hardcoded 0.0001/0.01 table instead of using the
  cached value. That trade-off (silent fallback over a crash) is the
  explicit design intent (DN-c in the architect's review).
- Mutation testing for this round's fixes was done ad hoc (see the
  TEST_HANDOFF's MJ2 probe), not with an automated mutation-testing
  tool; the tester is expected to repeat the key probes (MJ2's
  `drift_sd = 0.0` mutant, and spot-checking that the wick-scale test
  fails against a constant-scale mutant) independently.

Kanban card: t_a2405916
