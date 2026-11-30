# T2 correction round 2 — tester handoff (card t_a2405916)

Branch: `feat/t2-core-data` (worktree commits land here, no new PR).
PR: #4 https://github.com/jwiens-agent/fx-backtester/pull/4. This round
implements the architect's required changes from
https://github.com/jwiens-agent/fx-backtester/pull/4#issuecomment-7275148444
(review report at comment 7275107494): MJ1, MJ2, m1-m7.

## Setup, exactly as typed

```
cd fx-backtester   # or wherever this branch is checked out
git fetch origin
git checkout feat/t2-core-data
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expected: **291 passed**, 0 failed, 0 skipped, no warnings.

```
.venv/bin/pytest -q -m "not perf"
```

Expected: **285 passed, 6 deselected**.

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Expected: both clean ("All checks passed!" / "24 files already formatted").

## Test cases and the acceptance criterion each covers

All commands below run from the repo root with `.venv/bin/...`.

### MJ1. `Candles.__getitem__` rejects a non-positive step — `tests/test_candles.py`

| Test | Input | Expected |
|---|---|---|
| `test_getitem_negative_step_raises` | `c[::-1]` | `ValueError` |
| `test_getitem_negative_step_with_bounds_raises` | `c[3:0:-1]` | `ValueError` |
| `test_getitem_zero_step_raises` | `c[::0]` | `ValueError` |
| `test_getitem_step_two_still_returns_a_valid_readonly_increasing_view` | `c[::2]` | returns a `Candles`; `np.shares_memory` with parent is `True`; `open.flags.writeable` is `False`; `time` strictly increasing |
| `test_getitem_explicit_bounds_with_step_two_still_a_view` | `c[2:8]` | same as above, with `len == 6` |

Run: `.venv/bin/pytest -q tests/test_candles.py -k getitem`
Acceptance criterion: MJ1 ("`c[::-1]`, `c[3:0:-1]` raise; `c[::2]`,
`c[2:8]` stay read-only views with increasing time").

### MJ2. Drift-regime variance-ratio test — `tests/test_synthetic.py`

| Test | Expected |
|---|---|
| `test_drift_regime_variance_ratio_exceeds_one_point_five[seed 0-4]` | variance-ratio statistic (variance of 300-candle block-mean log-returns, divided by mean-within-block-variance/300) is `> 1.5` for each seed 0-4 |

Run: `.venv/bin/pytest -q tests/test_synthetic.py -k variance_ratio`

Acceptance criterion: MJ2. Observed ratios at this head: **1.86-2.10**
for seeds 0-4 (matches the architect's own measurement). I separately
verified the `drift_sd = 0.0` mutant (which removes drift regimes
entirely) makes this test fail: with a copy of `src/fxbt/synthetic.py`
patched so `drift_sd = 0.0`, the same statistic over seeds 0-4 gives
**0.96-1.06** — below the 1.5 threshold, so the mutant is killed.
**Record this in your own test report**, per the architect's
instruction: re-run the probe below yourself to confirm.

```
cp -r src /tmp/t2r2_mutant_src
# edit /tmp/t2r2_mutant_src/fxbt/synthetic.py: change
#   drift_sd = sigma / np.sqrt(_REGIME_LEN)
# to
#   drift_sd = 0.0
PYTHONPATH=/tmp/t2r2_mutant_src .venv/bin/python -c "
import numpy as np
from fxbt.synthetic import synthetic_candles
for seed in range(5):
    c = synthetic_candles(n=300_000, start='2024-01-01', granularity='M1', seed=seed)
    lr = np.log(c.close) - np.log(c.open)
    nb = len(lr) // 300
    blocks = lr[: nb * 300].reshape(nb, 300)
    ratio = blocks.mean(axis=1).var() / (blocks.var(axis=1).mean() / 300)
    print(seed, ratio)
"
```
Expected: all 5 ratios well under 1.5 (observed ~0.96-1.06), confirming
the real `test_drift_regime_variance_ratio_exceeds_one_point_five`
would fail against this mutant.

### m1. Volume range-checked before the int64 cast — `tests/test_candles.py`

| Test | Input | Expected |
|---|---|---|
| `test_float_volume_at_int64_boundary_raises_on_every_platform` | volume `2.0**63` at index 2 | `ValueError` naming `volume` and index `2`, on both aarch64 and x86 |
| `test_fractional_float_volume_raises_naming_index` | `[1.0, 1.7, 3.0, 1.0, 1.0]` | `ValueError` naming `volume` and index `1` |
| `test_nonfinite_volume_raises_naming_index` | `inf` at index 2 | `ValueError` naming `volume` and index `2` |

Run: `.venv/bin/pytest -q tests/test_candles.py -k volume` (11 passed)
Acceptance criterion: m1 ("range check before cast ... `2.0**63` test").

### m2. NaT-after-conversion on every time path — `tests/test_candles.py`

| Test | Input | Expected |
|---|---|---|
| `test_integer_epoch_int64_min_in_last_slot_raises_nat` | integer epoch array with `np.iinfo(np.int64).min` in the last slot | `ValueError` naming `time`, `NaT`, and the last index |
| `test_extreme_datetime64_values_that_decrease_are_rejected` | 3 extreme-magnitude `datetime64[s]` values that increase under an int64 diff but actually decrease | `ValueError` naming `time` |

Run: `.venv/bin/pytest -q tests/test_candles.py -k "time or 2d"` (13 passed)
Acceptance criterion: m2 ("isnat after conversion on all paths,
datetime64 monotonic check, INT64_MIN test").

### m3. Instrument pip-size plausibility and RecursionError — `tests/test_instruments.py`

| Test | Input | Expected |
|---|---|---|
| `test_resolve_pip_size_falls_back_on_implausible_pip_location[-400/-11/1/5]` | `pipLocation` outside `[-10, 0]` | `(0.0001, "fallback")` |
| `test_resolve_pip_size_accepts_boundary_pip_locations[-10/0]` | `pipLocation` at the inclusive boundary | `(10.0**pipLocation, "oanda")` |
| `test_resolve_pip_size_falls_back_on_deeply_nested_json_without_raising` | `instruments.json` containing `"[" * 100000` | `(0.0001, "fallback")`, no `RecursionError` escapes |

Run: `.venv/bin/pytest -q tests/test_instruments.py -k "pip_location or nested"`
Acceptance criterion: m3 ("pipLocation range [-10,0] ... RecursionError
fallback").

### m4. Tests that previously could not fail — `tests/test_instruments.py`, `tests/test_synthetic.py`

| Test | What it now pins | Expected |
|---|---|---|
| `test_resolve_pip_size_rejects_invalid_name_present_as_a_json_key` | the invalid name is itself the JSON key; deleting the top-level `validate_instrument_name` call would make the lookup *succeed* silently instead of raising | `ValueError` |
| `test_start_price_nan_raises` | `match="start_price"` | `ValueError`, message mentions `start_price` |
| `test_n_as_bool_raises` | `match="n must be an int"` | `TypeError` with that exact message |
| `test_median_wick_scales_with_granularity_like_sqrt_of_step_ratio` | H1/M1 median-wick ratio in `(6.0, 9.0)` (observed ~7.5, `sqrt(60) ~= 7.75`) | passes at the real head; fails if the wick scale is a constant (observed ratio ~0.97) |

Run: `.venv/bin/pytest -q tests/test_instruments.py tests/test_synthetic.py -k "json_key or start_price_nan or n_as_bool or median_wick"`
Acceptance criterion: m4 (specific items listed in the architect
decision).

### m7. numpy scalar acceptance — `tests/test_synthetic.py`

| Test | Input | Expected |
|---|---|---|
| `test_start_price_accepts_numpy_float64` | `start_price=np.float64(1.1)` | constructs; `c.open[0] == 1.1` |
| `test_n_accepts_numpy_int64` | `n=np.int64(100)` | constructs; `len(c) == 100` |

Run: `.venv/bin/pytest -q tests/test_synthetic.py -k numpy`
Acceptance criterion: m7 ("numpy scalars accepted for start_price/n").

## Edge cases and failure paths to check

- `c[::1]` (explicit step of 1) must still work like `c[:]` (step `None`
  is the common case already covered by existing tests; step `1`
  exercises the new `s.step is not None and s.step <= 0` guard's
  boundary without tripping it).
- `c[::0]` must raise `ValueError` from our guard, not numpy's own
  "slice step cannot be zero" `ValueError` — either way it's a
  `ValueError`, so `pytest.raises(ValueError)` covers both; the test
  above does not distinguish, which is fine for the acceptance
  criterion ("reject non-positive slice step").
- Negative volume for a *float* input close to (but not past) the
  int64 boundary (e.g. `-1.0`) must still be caught by the existing
  "negative value" check, not accidentally pass through the new
  range check (the new check is `a >= 2.0**63`, which a negative value
  never satisfies) — exercised indirectly by the pre-existing
  `test_negative_float_volume_raises_even_when_truncation_would_hide_it`.
- `pipLocation` typed as `bool` or `float` must still fall back before
  ever reaching the new range check (pre-existing coverage in
  `test_resolve_pip_size_falls_back_on_malformed_shapes`, unaffected by
  this round's changes).
- `n=True` must raise `TypeError`, not silently succeed as `n=1`
  (`isinstance(n, bool)` is checked before `operator.index`, since
  `bool` satisfies `operator.index`).

## Full suite

```
.venv/bin/pytest -q
```

Expected: **291 passed**, 0 failed, 0 skipped, no warnings.

```
.venv/bin/pytest -q -m "not perf"
```

Expected: **285 passed, 6 deselected**.

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Expected: both clean ("All checks passed!" / "24 files already formatted").

## Frozen files

```
git diff --stat origin/main -- docs/PLAN.md SPEC.md src/fxbt/__init__.py \
  src/fxbt/cli.py src/fxbt/__main__.py src/fxbt/commands tests/conftest.py \
  pyproject.toml .github README.md
```

Expected: empty (no output).

## CI

Exact-head CI must show `lint`, `test (3.11)`, `test (3.13)` and `ci`
all green:

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
```

Use the commit SHA recorded in this card's completion handoff (the
developer commit pushed to `feat/t2-core-data` this round).
