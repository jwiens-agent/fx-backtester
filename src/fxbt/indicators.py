"""Indicators: shared vectorized technical indicators (docs/PLAN.md §8 T6).

Every function here returns a `float64` array of the same length as its
input, with `NaN` while the indicator has not warmed up yet. Nothing in
this module looks ahead: the value at index `i` depends only on inputs at
indices `<= i`, so an algorithm built on these functions keeps the
no-lookahead guarantee the engine relies on (docs/PLAN.md §3.4).

`sma`, `rolling_mean_prev`, `rolling_max_prev` and `rolling_min_prev` are
pure numpy (sliding windows, no Python loop). `rsi` and `atr` use Wilder's
smoothing, which is a first-order recursive filter; that one update per
candle is done in a single Python loop (unrolling it with cumulative
products is numerically unstable for long series), and it stays well
inside the 1M-values-under-0.5s budget (docs/PLAN.md §8 T6).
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


def _rsi_from_wilder_avgs(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0.0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def rsi(close: object, n: int = 14) -> np.ndarray:
    """Wilder's relative strength index over `n` periods.

    The first `n` deltas (indices 0..n-1 of `diff(close)`, i.e.
    `close[1..n]`) seed the average gain/loss with a plain mean; every
    later delta updates it with Wilder's `(avg*(n-1) + x)/n` recursion.
    `out[i]` is `NaN` for `i < n` (`n` leading NaNs, since the first
    valid value needs `n` deltas, i.e. `n + 1` closes).

    When the average loss is 0, RSI is 100 (no losses) unless the
    average gain is also 0 (no movement at all), which is 50 (neutral).
    """
    close = _as_float64_1d("close", close)
    n = _validate_window(n)
    length = len(close)
    out = np.full(length, np.nan, dtype=np.float64)
    if length <= n:
        return out

    delta = np.diff(close)
    gain = np.where(delta > 0, delta, 0.0)
    loss = np.where(delta < 0, -delta, 0.0)

    avg_gain = float(gain[:n].mean())
    avg_loss = float(loss[:n].mean())
    out[n] = _rsi_from_wilder_avgs(avg_gain, avg_loss)

    for k in range(n, len(delta)):
        avg_gain = (avg_gain * (n - 1) + gain[k]) / n
        avg_loss = (avg_loss * (n - 1) + loss[k]) / n
        out[k + 1] = _rsi_from_wilder_avgs(avg_gain, avg_loss)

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

    avg = float(tr[:n].mean())
    out[n - 1] = avg

    for i in range(n, length):
        avg = (avg * (n - 1) + tr[i]) / n
        out[i] = avg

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
