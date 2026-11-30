# T2 correction round 1 — Owner guide (card t_83a8c946)

## What changed and why

The architect reviewed PR #4 (T2: core data types) and required 9 fixes
before it can merge. In short: the original code's structure was right,
but several validation checks had real holes, and some tests only
checked part of what they claimed to check. This round closes those
holes without changing the plan or any public behavior the plan
promises:

1. **Volume is now strictly checked.** Before, `volume` was cast with an
   unchecked `astype(int64)`, so a fractional value like `1.7` silently
   became `1`, and `-0.5` became `0` — a negative volume could sneak
   past the "volume must be `>= 0`" check. Now volume must be an integer
   dtype, or a float dtype where every value is whole and finite;
   anything else (fractional, NaN, infinite, string, boolean) is
   rejected with a clear error.
2. **Time no longer accepts a missing timestamp (`NaT`).** A `NaT` in
   the last slot used to sneak through the "strictly increasing" check
   because of how it interacts with integer overflow internally. Now any
   `NaT`, anywhere, is rejected and the index is named. Time values are
   also required to convert to second resolution without losing any
   information (e.g. half-seconds), and every column must be a plain
   1-D array.
3. **Instrument names are validated everywhere, and a trailing newline
   is rejected.** The regex used `match` with a `$` anchor, which treats
   a value like `"USD_JPY\n"` as a match, so a quietly-corrupted name
   from a file or template could silently get the wrong pip size. It now
   uses `fullmatch`. The name is also checked before consulting a cached
   `instruments.json` file, not just in the plain fallback path. And a
   corrupted or oddly-shaped `instruments.json` (wrong JSON shape, wrong
   field types, bad encoding) now always falls back cleanly instead of
   crashing with an internal Python error.
4. **The candle-shape tests are tightened.** The checks that a candle's
   low/high must bracket its open and close were already correct code,
   but the *tests* only checked one failure direction. New tests make
   sure a check that was accidentally weakened to only look at one side
   (`open` or `close`, but not both) would be caught.
5. **`Candles` now truly owns its data.** Before, constructing a
   `Candles` from an existing array could silently make that *original*
   array read-only too (a surprising side effect for the caller), and if
   the caller's array happened to be mutable after that, changing it
   could quietly corrupt the already-validated `Candles` object. Now
   construction always makes its own copy. Slicing (`candles[10:20]`)
   still shares memory with the parent (cheap, no copy) but no longer
   re-runs full validation on every slice, since a slice of already-
   valid data is itself valid. Comparing two `Candles` with `==` or
   calling `hash()` used to crash; now it behaves like normal object
   identity comparison.
6. **The synthetic price generator is more realistic.** The old model
   could wander by 1000x or more over a very long series (1,000,000
   one-minute candles) on some random seeds — not "FX-like" at all, and
   a bad first impression for the owner's quickstart. The volatility is
   now derived from a target ~8%-per-year figure, scaled to whatever
   granularity is requested, so even very long series stay within a
   believable band. `start_price` and `n` are also validated (zero,
   negative, or non-numeric `start_price`; a bool or float `n` instead
   of a real int) instead of producing confusing downstream errors.
7. **More of the synthetic generator's promised behavior is tested**:
   that some volume values really do spike, that spikes are more likely
   on big-range candles, that more than one drift "regime" shows up over
   a long series, that every wick is non-negative, and that an
   unaligned end time rounds up to cover the whole requested range.
8. **Small `timeutil` edge cases are fixed**: parsing a date-time string
   with a fraction of a second now rounds down (floors) consistently,
   including for dates before 1970, matching how times are *formatted*
   back out; and formatting now clearly rejects a missing time (`NaT`)
   and a `True`/`False` value instead of silently treating `True` as the
   number 1.
9. **Documentation and an existing test are made more accurate.** The
   owner guide for T2 said "116 tests passed" when the real count after
   the independent tester's pass was 174; it also claimed `Candles`
   checks that one candle's open matches the previous close, which it
   does not. A test that was supposed to check the "half-open range"
   rule (times never reach the end of a requested range) only checked an
   unrelated date-arithmetic fact and has been replaced with a test that
   actually checks that.

Nothing added here touches the network, the CLI, or any plan-frozen
file. `src/fxbt/{candles,instruments,synthetic,timeutil}.py` and their
test files are the only code touched.

## How to run it on the Mac

```
cd fx-backtester   # or wherever this branch is checked out
git fetch origin
git checkout feat/t2-core-data
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expect **238 passed** at this round's own head, 0 failed, 0 skipped, no
warnings (**note (round 2, card t_a2405916): the current branch head
now gives 291 passed** — this guide describes correction round 1's own
verification). Then:

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Both should report clean.

## Step-by-step manual checks

1. **Volume rejects a bad value instead of silently truncating it.**
   ```
   .venv/bin/python
   >>> import numpy as np
   >>> from fxbt.candles import Candles
   >>> t = np.array([np.datetime64("2024-01-01T00:00:00","s") + np.timedelta64(i,"m") for i in range(3)])
   >>> Candles(time=t, open=[1.1,1.1,1.1], high=[1.2,1.2,1.2], low=[1.0,1.0,1.0],
   ...         close=[1.1,1.1,1.1], volume=[1.0, -0.5, 2.0], instrument="EUR_USD", granularity="M1")
   ```
   Expected: `CandlesValidationError` (a `ValueError`) naming `volume`.
   Before this round, this silently constructed with `volume = [1, 0, 2]`
   — a negative volume slipped through.

2. **A missing timestamp (`NaT`) is rejected.**
   ```
   >>> t2 = t.copy(); t2[-1] = np.datetime64("NaT", "s")
   >>> Candles(time=t2, open=[1.1,1.1,1.1], high=[1.2,1.2,1.2], low=[1.0,1.0,1.0],
   ...         close=[1.1,1.1,1.1], volume=[1,1,1], instrument="EUR_USD", granularity="M1")
   ```
   Expected: `CandlesValidationError` naming `time` and the `NaT` index
   (`2`). Before this round, a `NaT` in the last slot silently
   constructed.

3. **A trailing newline in an instrument name is rejected.**
   ```
   >>> from fxbt.instruments import fallback_pip_size
   >>> fallback_pip_size("USD_JPY\n")
   ```
   Expected: `ValueError`. Before this round, this returned `0.0001`
   (100x off from the correct `0.01` for JPY).

4. **Mutating your own array after construction doesn't change the
   `Candles` object, and your array stays writeable.**
   ```
   >>> open_arr = np.array([1.1, 1.1, 1.1])
   >>> c = Candles(time=t, open=open_arr, high=[1.2]*3, low=[1.0]*3,
   ...              close=[1.1]*3, volume=[1,1,1], instrument="EUR_USD", granularity="M1")
   >>> open_arr.flags.writeable
   True
   >>> open_arr[0] = 99.0
   >>> c.open[0]
   np.float64(1.1)
   ```
   Expected: `open_arr.flags.writeable` is `True` (your array was never
   frozen), and `c.open[0]` is unaffected by the later mutation.

5. **A long synthetic run stays in a believable price band.**
   ```
   >>> from fxbt.synthetic import synthetic_candles
   >>> c = synthetic_candles(1_000_000, start="2024-01-01", granularity="M1", seed=1)
   >>> c.close.min() / 1.1, c.close.max() / 1.1
   ```
   Expected: both ratios roughly within `0.5`-`2.0`. Before this round,
   some seeds produced ratios well outside `0.001`-`190` over the same
   span.

6. **Full suite and lint, as above.** Expect **238 passed** at this
   round's head (**291 at the current head after round 2** — see
   `docs/tasks/t_a2405916/OWNER_GUIDE.md`), clean ruff.

## Files worth reading, in order

1. `src/fxbt/candles.py` — the validation rewrite: `_as_time`,
   `_as_price`, `_as_volume`, `_require_1d`, the always-copying
   `_as_readonly`, and the revalidation-free `__getitem__`.
2. `src/fxbt/instruments.py` — `validate_instrument_name` (now called
   everywhere), and `_oanda_pip_size`'s malformed-shape handling.
3. `src/fxbt/synthetic.py` — the annualized-volatility rescale
   (`_ANNUAL_VOL`, `sigma`, `drift_sd`) and the `start_price`/`n`
   validation at the top of `synthetic_candles`.
4. `src/fxbt/timeutil.py` — `math.floor` in `parse_utc`, and the
   bool/NaT checks in `to_iso`.
5. `tests/test_candles.py` — the new sections at the bottom (search for
   "correction round 1") are the most informative: they show exactly
   what used to slip through.
6. `docs/tasks/t_83a8c946/TEST_HANDOFF.md` — the full test-by-test
   mapping to each required change.

## Known limits / not tested here

- The synthetic volatility constants (`_ANNUAL_VOL = 0.08`, the regime
  length, the wick scale) are a reasonable choice verified against the
  architect's own simulation, not a calibration against real market
  data. A future task could revisit them if the "character" of the
  synthetic data needs to change.
- `uint64` volume overflow (a value above `int64`'s max) is handled in
  the code but not separately parametrized in the tests — see the "Edge
  cases" note in `TEST_HANDOFF.md`.
- This round does not address DN3 (where instrument/granularity
  validation should live for T10-T12's cache paths) or DN6 (the
  synthetic time grid not being aligned to granularity boundaries); the
  architect explicitly deferred both as non-blocking for T2.
