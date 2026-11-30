"""Indicators: shared vectorized technical indicators (docs/PLAN.md §8 T6).

Every numeric function here (`sma`, `rolling_mean_prev`, `rsi`, `atr`,
`rolling_max_prev`, `rolling_min_prev`) returns a `float64` array of the
same length as its input, with `NaN` while the indicator has not warmed
up yet. `cross_above` and `cross_below` return a `bool` array instead
(see their own docstrings). Nothing in this module looks ahead: the
value at index `i` depends only on inputs at indices `<= i`, so an
algorithm built on these functions keeps the no-lookahead guarantee the
engine relies on (docs/PLAN.md §3.4).

NaN-input policy: this module never fabricates a number from undefined
data. Feeding NaN into a function (not just the warm-up NaNs these
functions themselves produce) is handled as follows:

- `sma`, `rolling_mean_prev`, `rolling_max_prev`, `rolling_min_prev`:
  `out[i]` is `NaN` while a `NaN` is anywhere inside `i`'s window, and
  only there; the window sliding past the NaN clears it again.
- `rsi`, `atr`: `NaN` is "sticky" through the Wilder recursion. From the
  first input `NaN` onward (every index whose delta/true-range is NaN,
  or whose seed window or recursive carry was poisoned by one), every
  output is `NaN`. These two never revert to finite once they have seen
  a `NaN`, because the recursive average has no way to "forget" it.
- `cross_above`, `cross_below`: `False` wherever either series is `NaN`
  (or non-finite) at `i` or `i-1` — an undefined comparison is never a
  crossing.

This conservative "propagate, never fabricate" policy is deliberate: a
backtester must never turn missing data into a plausible-looking
signal-grade number. It applies to every caller, not just the built-in
examples: `fxbt.indicators` is a public module per docs/PLAN.md §3.9,
and chaining one indicator's warm-up NaNs into another (e.g.
`rsi(sma(x, 3), 2)`) is a foreseeable use. The built-in examples in
T7/T16/T17 all feed finite `Candles` columns and never trigger this
path in practice.

`sma`, `rolling_mean_prev`, `rolling_max_prev` and `rolling_min_prev` are
pure numpy (sliding windows, no Python loop). `rsi` and `atr` use
Wilder's smoothing, a first-order recursive filter
(`avg[i] = (1 - alpha) * avg[i-1] + alpha * x[i]`). Unrolling that
naively over the whole series blows up numerically (the standard
"geometric weights" trick needs `(1-alpha)**-i`, which overflows for
large `i`), so `_wilder_smooth` below applies the trick inside small,
fixed-size chunks instead of one `n`-sized loop per *value*: each chunk
is one vectorized numpy expression, and only the *carry* between chunks
is a Python-level scalar. That keeps both the Python loop short (number
of chunks, not number of candles) and every number inside a chunk
within a safe exponent range, which is what docs/PLAN.md §8 T6 calls
"an exponential-filter formulation" as the alternative to one loop per
candle when the latter is too slow (it is, on a CI runner: a one
loop-per-candle version measured at 0.94s for 1M RSI values on GitHub
Actions, well over the 0.5s budget, even though it was under budget on
the faster dev sandbox that built it).
"""

from __future__ import annotations

import operator

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

__all__ = [
    "sma",
    "rolling_mean_prev",
    "rsi",
    "atr",
    "rolling_max_prev",
    "rolling_min_prev",
    "cross_above",
    "cross_below",
]


def _as_float64_1d(name: str, value: object) -> np.ndarray:
    arr = np.asarray(value)
    if arr.dtype.kind == "b":
        raise ValueError(f"{name}: boolean array is not a valid numeric series")
    if arr.ndim != 1:
        raise ValueError(f"{name}: expected a 1-D array, got shape {arr.shape!r}")
    if arr.dtype.kind not in "fiu":
        raise ValueError(f"{name}: non-numeric dtype {arr.dtype!r}")
    return arr.astype(np.float64, copy=False)


def _validate_window(n: object, name: str = "n") -> int:
    if isinstance(n, bool):
        raise TypeError(f"{name} must be an int, got {type(n).__name__}")
    try:
        n = operator.index(n)
    except TypeError:
        raise TypeError(f"{name} must be an int, got {type(n).__name__}") from None
    if n < 1:
        raise ValueError(f"{name} must be >= 1, got {n}")
    return n


def _require_same_length(arrays: dict[str, np.ndarray]) -> int:
    lengths = {name: len(arr) for name, arr in arrays.items()}
    n = next(iter(lengths.values()))
    mismatched = {name: length for name, length in lengths.items() if length != n}
    if mismatched:
        raise ValueError(f"length mismatch: expected all equal, got {lengths!r}")
    return n


def sma(x: object, n: int) -> np.ndarray:
    """Simple moving average: the mean of the `n` values ending at `i` (inclusive).

    `out[i]` is `NaN` for `i < n - 1` (warm-up). `n - 1` leading NaNs.
    """
    x = _as_float64_1d("x", x)
    n = _validate_window(n)
    length = len(x)
    out = np.full(length, np.nan, dtype=np.float64)
    if n > length:
        return out
    windows = sliding_window_view(x, n)
    out[n - 1 :] = windows.mean(axis=-1)
    return out


def rolling_mean_prev(x: object, n: int) -> np.ndarray:
    """Mean of the `n` values strictly *before* `i` (excludes `i` itself).

    `out[i]` is `NaN` for `i < n` (`n` leading NaNs).
    """
    x = _as_float64_1d("x", x)
    n = _validate_window(n)
    length = len(x)
    out = np.full(length, np.nan, dtype=np.float64)
    if n >= length:
        return out
    windows = sliding_window_view(x[:-1], n)
    out[n:] = windows.mean(axis=-1)
    return out


def rolling_max_prev(x: object, n: int) -> np.ndarray:
    """Max of the `n` values strictly *before* `i` (excludes `i` itself).

    `out[i]` is `NaN` for `i < n` (`n` leading NaNs).
    """
    x = _as_float64_1d("x", x)
    n = _validate_window(n)
    length = len(x)
    out = np.full(length, np.nan, dtype=np.float64)
    if n >= length:
        return out
    windows = sliding_window_view(x[:-1], n)
    out[n:] = windows.max(axis=-1)
    return out


def rolling_min_prev(x: object, n: int) -> np.ndarray:
    """Min of the `n` values strictly *before* `i` (excludes `i` itself).

    `out[i]` is `NaN` for `i < n` (`n` leading NaNs).
    """
    x = _as_float64_1d("x", x)
    n = _validate_window(n)
    length = len(x)
    out = np.full(length, np.nan, dtype=np.float64)
    if n >= length:
        return out
    windows = sliding_window_view(x[:-1], n)
    out[n:] = windows.min(axis=-1)
    return out


_WILDER_CHUNK = 256
"""Chunk size for `_wilder_smooth`.

Safe for every `n >= 2`: the worst case is `n=2` (`alpha=0.5`,
`r=0.5`), where `r**-_WILDER_CHUNK == 2**256 ~= 1.2e77`, nowhere near
float64's overflow point (~1.8e308). Larger `n` has `r` closer to 1,
so the exponent range only gets safer.
"""


def _wilder_smooth(x: np.ndarray, n: int, seed: float) -> np.ndarray:
    """Apply Wilder's `avg[i] = (1 - alpha) * avg[i-1] + alpha * x[i]` to `x`.

    `seed` is `avg[-1]`, the smoothed value immediately before `x[0]`.
    Returns one output per element of `x`. Vectorized within
    `_WILDER_CHUNK`-sized chunks (the "exponential-filter formulation"
    docs/PLAN.md §8 T6 allows in place of one Python loop per value);
    only the carry between chunks is a Python-level scalar, so the
    Python loop runs `len(x) / _WILDER_CHUNK` times, not `len(x)` times.
    """
    length = len(x)
    out = np.empty(length, dtype=np.float64)
    if length == 0:
        return out
    if n == 1:
        # alpha = 1, r = 0: avg[i] = x[i] exactly, no smoothing at all,
        # and r ** -j is undefined (division by zero) below.
        out[:] = x
        return out

    alpha = 1.0 / n
    r = 1.0 - alpha
    idx = np.arange(_WILDER_CHUNK, dtype=np.float64)
    r_pow = r**idx  # r^0 .. r^(chunk-1): decay applied to the chunk's own cumsum
    r_pow_inv = r ** (-idx)  # r^0 .. r^-(chunk-1): un-decay applied before cumsum
    r_pow_next = r_pow * r  # r^1 .. r^chunk: decay applied to the carry

    carry = seed
    pos = 0
    while pos < length:
        step = min(_WILDER_CHUNK, length - pos)
        chunk = x[pos : pos + step]
        rp = r_pow[:step]
        rpi = r_pow_inv[:step]
        rpn = r_pow_next[:step]
        weighted_cumsum = np.cumsum(chunk * rpi)
        y = carry * rpn + alpha * rp * weighted_cumsum
        out[pos : pos + step] = y
        carry = float(y[-1])
        pos += step
    return out


def _rsi_from_wilder_avgs(avg_gain: np.ndarray | float, avg_loss: np.ndarray | float):
    """Vectorized (and scalar-safe) RSI from Wilder average gain/loss."""
    avg_gain = np.asarray(avg_gain, dtype=np.float64)
    avg_loss = np.asarray(avg_loss, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = avg_gain / avg_loss
        rsi_vals = 100.0 - 100.0 / (1.0 + rs)
    rsi_vals = np.where(avg_loss == 0.0, np.where(avg_gain > 0.0, 100.0, 50.0), rsi_vals)
    return rsi_vals


def rsi(close: object, n: int = 14) -> np.ndarray:
    """Wilder's relative strength index over `n` periods.

    The first `n` deltas (indices 0..n-1 of `diff(close)`, i.e.
    `close[1..n]`) seed the average gain/loss with a plain mean; every
    later delta updates it with Wilder's `(avg*(n-1) + x)/n` recursion.
    `out[i]` is `NaN` for `i < n` (`n` leading NaNs, since the first
    valid value needs `n` deltas, i.e. `n + 1` closes).

    When the average loss is 0, RSI is 100 (no losses) unless the
    average gain is also 0 (no movement at all), which is 50 (neutral).

    NaN input is never fabricated into a number: a `NaN` delta (either
    side of it is `NaN`) makes both `gain` and `loss` `NaN` at that
    position, not 0, so it poisons the seed mean or the Wilder carry it
    falls into, and every `rsi` output from that point onward is `NaN`
    (module docstring, "NaN-input policy").
    """
    close = _as_float64_1d("close", close)
    n = _validate_window(n)
    length = len(close)
    out = np.full(length, np.nan, dtype=np.float64)
    if length <= n:
        return out

    delta = np.diff(close)
    nan_delta = np.isnan(delta)
    gain = np.where(delta > 0, delta, 0.0)
    loss = np.where(delta < 0, -delta, 0.0)
    gain = np.where(nan_delta, np.nan, gain)
    loss = np.where(nan_delta, np.nan, loss)

    avg_gain_seed = float(gain[:n].mean())
    avg_loss_seed = float(loss[:n].mean())
    out[n] = float(_rsi_from_wilder_avgs(avg_gain_seed, avg_loss_seed))

    gain_smooth = _wilder_smooth(gain[n:], n, avg_gain_seed)
    loss_smooth = _wilder_smooth(loss[n:], n, avg_loss_seed)
    out[n + 1 :] = _rsi_from_wilder_avgs(gain_smooth, loss_smooth)

    return out


def atr(high: object, low: object, close: object, n: int = 14) -> np.ndarray:
    """Wilder's average true range over `n` periods.

    True range at `i` is `max(high[i]-low[i], |high[i]-close[i-1]|,
    |low[i]-close[i-1]|)`; at `i=0` there is no previous close, so it is
    just `high[0]-low[0]`. The first `n` true ranges (indices 0..n-1)
    seed the average with a plain mean, assigned to `out[n-1]`; every
    later true range updates it with Wilder's `(avg*(n-1) + x)/n`
    recursion. `out[i]` is `NaN` for `i < n - 1` (`n - 1` leading NaNs).
    """
    high = _as_float64_1d("high", high)
    low = _as_float64_1d("low", low)
    close = _as_float64_1d("close", close)
    n = _validate_window(n)
    length = _require_same_length({"high": high, "low": low, "close": close})
    out = np.full(length, np.nan, dtype=np.float64)
    if length < n:
        return out

    tr = np.empty(length, dtype=np.float64)
    tr[0] = high[0] - low[0]
    if length > 1:
        prev_close = close[:-1]
        hi = high[1:]
        lo = low[1:]
        tr[1:] = np.maximum(hi - lo, np.maximum(np.abs(hi - prev_close), np.abs(lo - prev_close)))

    avg_seed = float(tr[:n].mean())
    out[n - 1] = avg_seed
    out[n:] = _wilder_smooth(tr[n:], n, avg_seed)

    return out


def cross_above(a: object, b: object) -> np.ndarray:
    """True at `i` where `a` crosses from `<= b` to `> b` between `i-1` and `i`.

    `NaN` in either series at `i-1` or `i` makes that index `False` (an
    undefined comparison is not a crossing). Index 0 is always `False`
    (there is no `i-1`).
    """
    a = _as_float64_1d("a", a)
    b = _as_float64_1d("b", b)
    n = _require_same_length({"a": a, "b": b})
    out = np.zeros(n, dtype=bool)
    if n < 2:
        return out
    valid = np.isfinite(a[1:]) & np.isfinite(b[1:]) & np.isfinite(a[:-1]) & np.isfinite(b[:-1])
    out[1:] = valid & (a[1:] > b[1:]) & (a[:-1] <= b[:-1])
    return out


def cross_below(a: object, b: object) -> np.ndarray:
    """True at `i` where `a` crosses from `>= b` to `< b` between `i-1` and `i`.

    `NaN` in either series at `i-1` or `i` makes that index `False` (an
    undefined comparison is not a crossing). Index 0 is always `False`
    (there is no `i-1`).
    """
    a = _as_float64_1d("a", a)
    b = _as_float64_1d("b", b)
    n = _require_same_length({"a": a, "b": b})
    out = np.zeros(n, dtype=bool)
    if n < 2:
        return out
    valid = np.isfinite(a[1:]) & np.isfinite(b[1:]) & np.isfinite(a[:-1]) & np.isfinite(b[:-1])
    out[1:] = valid & (a[1:] < b[1:]) & (a[:-1] >= b[:-1])
    return out
