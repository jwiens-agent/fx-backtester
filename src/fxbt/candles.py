"""Candles: the core OHLCV container (docs/PLAN.md §3.2)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


class CandlesValidationError(ValueError):
    """Raised when Candles construction fails validation.

    Also a plain ValueError, since §3.2 says construction "raises
    ValueError naming the column and the first bad index".
    """


def _as_readonly(arr: np.ndarray) -> np.ndarray:
    # Always copy: the Candles object must own its arrays. Never flip the
    # writeable flag on (or otherwise alias) an array the caller still
    # holds a reference to.
    arr = np.array(arr, copy=True)
    arr.flags.writeable = False
    return arr


def _require_1d(name: str, arr: np.ndarray) -> None:
    if arr.ndim != 1:
        raise CandlesValidationError(f"{name}: expected a 1-D array, got shape {arr.shape!r}")


def _as_time(name: str, value: object) -> np.ndarray:
    a = np.asarray(value)
    _require_1d(name, a)
    kind = a.dtype.kind
    if kind in "iu":
        # Integer epoch seconds: a lossless, exact cast by construction.
        return a.astype("datetime64[s]")
    if kind != "M":
        raise CandlesValidationError(f"{name}: non-datetime dtype {a.dtype!r}")

    bad = np.flatnonzero(np.isnat(a))
    if bad.size:
        raise CandlesValidationError(f"{name}: NaT at index {int(bad[0])}")

    if a.dtype == np.dtype("datetime64[s]"):
        return a

    converted = a.astype("datetime64[s]")
    # Converting to second resolution must be lossless (no fractional
    # seconds silently truncated away).
    round_tripped = converted.astype(a.dtype)
    mismatch = np.flatnonzero(round_tripped != a)
    if mismatch.size:
        raise CandlesValidationError(
            f"{name}: lossy conversion to second resolution at index {int(mismatch[0])}"
        )
    return converted


def _as_price(name: str, value: object) -> np.ndarray:
    a = np.asarray(value)
    _require_1d(name, a)
    if a.dtype.kind not in "fiu":
        raise CandlesValidationError(f"{name}: non-numeric dtype {a.dtype!r}")
    return a.astype(np.float64, copy=False)


def _as_volume(name: str, value: object) -> np.ndarray:
    a = np.asarray(value)
    _require_1d(name, a)
    kind = a.dtype.kind
    if kind in "iu":
        if kind == "u":
            bad = np.flatnonzero(a > np.iinfo(np.int64).max)
            if bad.size:
                raise CandlesValidationError(
                    f"{name}: value exceeds int64 range at index {int(bad[0])}"
                )
        out = a.astype(np.int64)
    elif kind == "f":
        bad = np.flatnonzero(~np.isfinite(a))
        if bad.size:
            raise CandlesValidationError(f"{name}: non-finite value at index {int(bad[0])}")
        bad = np.flatnonzero(a != np.round(a))
        if bad.size:
            raise CandlesValidationError(f"{name}: non-integer value at index {int(bad[0])}")
        out = a.astype(np.int64)
    else:
        raise CandlesValidationError(f"{name}: non-numeric dtype {a.dtype!r}")

    bad = np.flatnonzero(out < 0)
    if bad.size:
        raise CandlesValidationError(f"{name}: negative value at index {int(bad[0])}")
    return out


@dataclass(frozen=True, eq=False)
class Candles:
    """A validated, read-only OHLCV series for one instrument/granularity.

    `==` and `hash()` use identity (this class has no value-based
    equality defined by §3.2); compare individual arrays explicitly
    (e.g. with `np.array_equal`) if value comparison is needed.
    """

    time: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    instrument: str
    granularity: str

    def __post_init__(self) -> None:
        time = _as_time("time", self.time)
        open_ = _as_price("open", self.open)
        high = _as_price("high", self.high)
        low = _as_price("low", self.low)
        close = _as_price("close", self.close)
        volume = _as_volume("volume", self.volume)

        columns = {
            "time": time,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        }

        n = len(time)
        for name, arr in columns.items():
            if len(arr) != n:
                raise CandlesValidationError(
                    f"{name}: length {len(arr)} does not match time length {n}"
                )

        if n > 1:
            diffs = np.diff(time.astype("int64"))
            bad = np.flatnonzero(diffs <= 0)
            if bad.size:
                raise CandlesValidationError(
                    f"time: not strictly increasing at index {int(bad[0]) + 1}"
                )

        for name in ("open", "high", "low", "close"):
            arr = columns[name]
            bad = np.flatnonzero(~np.isfinite(arr))
            if bad.size:
                raise CandlesValidationError(f"{name}: non-finite value at index {int(bad[0])}")

        lower_bound = np.minimum(open_, close)
        bad = np.flatnonzero(low > lower_bound)
        if bad.size:
            raise CandlesValidationError(
                f"low: value above min(open, close) at index {int(bad[0])}"
            )

        upper_bound = np.maximum(open_, close)
        bad = np.flatnonzero(high < upper_bound)
        if bad.size:
            raise CandlesValidationError(
                f"high: value below max(open, close) at index {int(bad[0])}"
            )

        for name, arr in columns.items():
            object.__setattr__(self, name, _as_readonly(arr))

    def __len__(self) -> int:
        return len(self.time)

    def __getitem__(self, s: slice) -> Candles:
        if not isinstance(s, slice):
            raise TypeError("Candles only supports slicing, not integer or fancy indexing")
        # A slice of already-validated, owned, read-only arrays is itself
        # valid: build the result directly (bypassing __init__ /
        # __post_init__) so slicing is a cheap, re-validation-free view.
        new = object.__new__(Candles)
        for name in ("time", "open", "high", "low", "close", "volume"):
            object.__setattr__(new, name, getattr(self, name)[s])
        object.__setattr__(new, "instrument", self.instrument)
        object.__setattr__(new, "granularity", self.granularity)
        return new
