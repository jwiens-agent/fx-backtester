"""Tests for fxbt.candles.Candles (docs/PLAN.md §3.2)."""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.candles import Candles


def _make_arrays(n: int = 5) -> dict[str, np.ndarray]:
    time = np.array(
        [np.datetime64("2024-01-01T00:00:00", "s") + np.timedelta64(i, "m") for i in range(n)]
    )
    open_ = np.array([1.1000 + 0.0001 * i for i in range(n)])
    close = open_ + 0.00005
    high = np.maximum(open_, close) + 0.0001
    low = np.minimum(open_, close) - 0.0001
    volume = np.array([100 + i for i in range(n)], dtype=np.int64)
    return {
        "time": time,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    }


def _make_candles(**overrides: object) -> Candles:
    arrays = _make_arrays()
    arrays.update(overrides)
    return Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_valid_candles_construct_successfully() -> None:
    c = _make_candles()
    assert len(c) == 5
    assert c.instrument == "EUR_USD"
    assert c.granularity == "M1"


def test_len_matches_array_length() -> None:
    c = _make_candles()
    assert len(c) == len(c.time) == 5


def test_arrays_are_read_only() -> None:
    c = _make_candles()
    for name in ("time", "open", "high", "low", "close", "volume"):
        arr = getattr(c, name)
        assert arr.flags.writeable is False
        with pytest.raises(ValueError):
            arr[0] = arr[0]


def test_getitem_slice_returns_a_view_not_a_copy() -> None:
    c = _make_candles()
    sliced = c[1:3]
    assert isinstance(sliced, Candles)
    assert len(sliced) == 2
    assert np.array_equal(sliced.open, c.open[1:3])
    # Confirm it is a view: it shares memory with the original array.
    assert np.shares_memory(sliced.open, c.open)
    assert sliced.instrument == c.instrument
    assert sliced.granularity == c.granularity


def test_getitem_rejects_non_slice_indexing() -> None:
    c = _make_candles()
    with pytest.raises(TypeError):
        c[0]


def test_mismatched_length_raises_naming_the_column() -> None:
    arrays = _make_arrays()
    arrays["close"] = arrays["close"][:-1]
    with pytest.raises(ValueError, match="close"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_time_not_strictly_increasing_raises_naming_index() -> None:
    arrays = _make_arrays()
    time = arrays["time"].copy()
    time[2] = time[1]  # duplicate -> not strictly increasing at index 2
    arrays["time"] = time
    with pytest.raises(ValueError, match=r"time.*\b2\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_time_decreasing_raises() -> None:
    arrays = _make_arrays()
    time = arrays["time"].copy()
    time[3] = time[1]
    arrays["time"] = time
    with pytest.raises(ValueError, match="time"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_nan_price_raises_naming_column_and_index() -> None:
    arrays = _make_arrays()
    close = arrays["close"].copy()
    close[3] = float("nan")
    arrays["close"] = close
    with pytest.raises(ValueError, match=r"close.*\b3\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_inf_price_raises() -> None:
    arrays = _make_arrays()
    open_ = arrays["open"].copy()
    open_[1] = float("inf")
    arrays["open"] = open_
    with pytest.raises(ValueError, match="open"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_low_above_min_open_close_raises() -> None:
    arrays = _make_arrays()
    low = arrays["low"].copy()
    low[2] = max(arrays["open"][2], arrays["close"][2]) + 1.0
    arrays["low"] = low
    with pytest.raises(ValueError, match=r"low.*\b2\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_high_below_max_open_close_raises() -> None:
    arrays = _make_arrays()
    high = arrays["high"].copy()
    high[4] = min(arrays["open"][4], arrays["close"][4]) - 1.0
    arrays["high"] = high
    with pytest.raises(ValueError, match=r"high.*\b4\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_negative_volume_raises() -> None:
    arrays = _make_arrays()
    volume = arrays["volume"].copy()
    volume[1] = -1
    arrays["volume"] = volume
    with pytest.raises(ValueError, match=r"volume.*\b1\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_reports_first_bad_index_when_several_are_bad() -> None:
    arrays = _make_arrays()
    volume = arrays["volume"].copy()
    volume[1] = -1
    volume[3] = -5
    arrays["volume"] = volume
    with pytest.raises(ValueError, match=r"volume.*\b1\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_dtype_is_converted_when_safe() -> None:
    arrays = _make_arrays()
    arrays["open"] = arrays["open"].astype(np.float32)
    arrays["volume"] = arrays["volume"].astype(np.int32)
    c = Candles(instrument="EUR_USD", granularity="M1", **arrays)
    assert c.open.dtype == np.float64
    assert c.volume.dtype == np.int64


def test_single_candle_skips_strictly_increasing_check() -> None:
    arrays = _make_arrays(n=1)
    c = Candles(instrument="EUR_USD", granularity="M1", **arrays)
    assert len(c) == 1
