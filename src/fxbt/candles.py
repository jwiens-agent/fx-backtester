"""Candles: the core OHLCV container (docs/PLAN.md §3.2)."""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np


class CandlesValidationError(ValueError):
    """Raised when Candles construction fails validation.

    Also a plain ValueError, since §3.2 says construction "raises
    ValueError naming the column and the first bad index".
    """


def _as_readonly(arr: np.ndarray) -> np.ndarray:
    arr = np.asarray(arr)
    arr.flags.writeable = False
    return arr


@dataclass(frozen=True)
class Candles:
    """A validated, read-only OHLCV series for one instrument/granularity."""

    time: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    instrument: str
    granularity: str

    def __post_init__(self) -> None:
        time = np.asarray(self.time)
        if time.dtype != np.dtype("datetime64[s]"):
            time = time.astype("datetime64[s]")

        def _as_float(name: str, arr: object) -> np.ndarray:
            a = np.asarray(arr)
            if a.dtype.kind not in "fiu":
                raise CandlesValidationError(f"{name}: non-numeric dtype {a.dtype!r}")
            return a.astype(np.float64, copy=False)

        open_ = _as_float("open", self.open)
        high = _as_float("high", self.high)
        low = _as_float("low", self.low)
        close = _as_float("close", self.close)
        volume = np.asarray(self.volume).astype(np.int64, copy=False)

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

        bad = np.flatnonzero(volume < 0)
        if bad.size:
            raise CandlesValidationError(f"volume: negative value at index {int(bad[0])}")

        for name, arr in columns.items():
            object.__setattr__(self, name, _as_readonly(arr))

    def __len__(self) -> int:
        return len(self.time)

    def __getitem__(self, s: slice) -> Candles:
        if not isinstance(s, slice):
            raise TypeError("Candles only supports slicing, not integer or fancy indexing")
        return replace(
            self,
            time=self.time[s],
            open=self.open[s],
            high=self.high[s],
            low=self.low[s],
            close=self.close[s],
            volume=self.volume[s],
        )
