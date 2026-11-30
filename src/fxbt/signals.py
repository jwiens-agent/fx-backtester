"""Signals: the action/size contract between an algorithm and the engine.

See docs/PLAN.md §3.4.
"""

from __future__ import annotations

import operator

import numpy as np


def _validate_n(n: object) -> int:
    if isinstance(n, bool):
        raise TypeError(f"n must be an int, got {type(n).__name__}")
    try:
        n = operator.index(n)
    except TypeError:
        raise TypeError(f"n must be an int, got {type(n).__name__}") from None
    if n <= 0:
        raise ValueError(f"n must be positive, got {n}")
    return n


def _validate_action(action: object) -> np.ndarray:
    arr = np.asarray(action)
    if arr.dtype.kind == "b":
        raise ValueError("action: boolean array is not a valid action array")
    if arr.ndim != 1:
        raise ValueError(f"action: expected a 1-D array, got shape {arr.shape!r}")
    if arr.dtype.kind not in "iuf":
        raise ValueError(f"action: non-numeric dtype {arr.dtype!r}")

    if arr.dtype.kind == "f":
        bad = np.flatnonzero(~np.isfinite(arr))
        if bad.size:
            raise ValueError(f"action: non-finite value at index {int(bad[0])}")
        bad = np.flatnonzero(arr != np.round(arr))
        if bad.size:
            raise ValueError(f"action: non-integer value at index {int(bad[0])}")

    valid_mask = np.isin(arr, list(Signals._VALID_ACTIONS))
    bad = np.flatnonzero(~valid_mask)
    if bad.size:
        raise ValueError(
            f"action: invalid value {arr[bad[0]]!r} at index {int(bad[0])} "
            f"(must be one of {Signals._VALID_ACTIONS})"
        )
    return arr.astype(np.int8, copy=True)


def _validate_size(size: object, n: int) -> np.ndarray:
    arr = np.asarray(size)
    if arr.dtype.kind == "b":
        raise ValueError("size: boolean array/value is not a valid size")
    if arr.ndim == 0:
        if arr.dtype.kind not in "fiu":
            raise ValueError(f"size: non-numeric dtype {arr.dtype!r}")
        arr = np.full(n, float(arr), dtype=np.float64)
        return arr
    if arr.ndim != 1:
        raise ValueError(f"size: expected a scalar or 1-D array, got shape {arr.shape!r}")
    if len(arr) != n:
        raise ValueError(f"size: length {len(arr)} does not match n={n}")
    if arr.dtype.kind not in "fiu":
        raise ValueError(f"size: non-numeric dtype {arr.dtype!r}")
    return arr.astype(np.float64, copy=True)


def _validate_entry_sizes(action_arr: np.ndarray, size_arr: np.ndarray) -> None:
    entry = (action_arr == Signals.LONG) | (action_arr == Signals.SHORT)
    bad = np.flatnonzero(entry & ~np.isfinite(size_arr))
    if bad.size:
        raise ValueError(f"size: non-finite value at index {int(bad[0])} where an entry is set")
    bad = np.flatnonzero(entry & (size_arr <= 0))
    if bad.size:
        raise ValueError(f"size: value <= 0 at index {int(bad[0])} where an entry is set")


def _validate_mask(name: str, mask: object, n: int) -> np.ndarray:
    if mask is None:
        return np.zeros(n, dtype=bool)
    arr = np.asarray(mask)
    if arr.ndim != 1:
        raise ValueError(f"{name}: expected a 1-D array, got shape {arr.shape!r}")
    if len(arr) != n:
        raise ValueError(f"{name}: length {len(arr)} does not match n={n}")
    if arr.dtype.kind != "b":
        raise ValueError(f"{name}: expected a boolean array, got dtype {arr.dtype!r}")
    return arr


class Signals:
    """One action per candle, plus a size multiplier for LONG/SHORT entries."""

    NONE = 0
    LONG = 1
    SHORT = -1
    CLOSE = 2

    _VALID_ACTIONS = (NONE, LONG, SHORT, CLOSE)

    action: np.ndarray
    size: np.ndarray

    def __init__(self, action: object, size: object = None) -> None:
        action_arr = _validate_action(action)
        n = len(action_arr)
        if size is None:
            size_arr = np.ones(n, dtype=np.float64)
        else:
            size_arr = _validate_size(size, n)
        _validate_entry_sizes(action_arr, size_arr)
        self.action = action_arr
        self.size = size_arr

    def __len__(self) -> int:
        return len(self.action)

    @classmethod
    def from_masks(
        cls,
        n: int,
        long_entry: object = None,
        short_entry: object = None,
        exit: object = None,
        size: object = None,
    ) -> Signals:
        """Build Signals from boolean entry/exit masks (docs/PLAN.md §3.4).

        Precedence: `long_entry & short_entry` on the same index raises. An
        entry (long or short) beats `exit` on the same index.
        """
        n = _validate_n(n)
        long_mask = _validate_mask("long_entry", long_entry, n)
        short_mask = _validate_mask("short_entry", short_entry, n)
        exit_mask = _validate_mask("exit", exit, n)

        both = long_mask & short_mask
        bad = np.flatnonzero(both)
        if bad.size:
            raise ValueError(f"long_entry and short_entry both set at index {int(bad[0])}")

        action = np.full(n, cls.NONE, dtype=np.int8)
        action[exit_mask] = cls.CLOSE
        # An entry beats an exit on the same index: apply entries last.
        action[long_mask] = cls.LONG
        action[short_mask] = cls.SHORT

        return cls(action, size=size)
