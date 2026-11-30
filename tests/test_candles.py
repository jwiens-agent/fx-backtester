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


# ---------------------------------------------------------------------------
# M1 (correction round 1): volume must be strictly, explicitly validated,
# never silently coerced by an unchecked astype(int64).
# ---------------------------------------------------------------------------


def test_fractional_float_volume_raises() -> None:
    arrays = _make_arrays()
    volume = np.array([1.7, 2.5, 3.9, 1.0, 1.0])
    arrays["volume"] = volume
    with pytest.raises(ValueError, match="volume"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_negative_float_volume_raises_even_when_truncation_would_hide_it() -> None:
    # [1.0, -0.5, 3.0, 1.0, 1.0] must never silently become [1, 0, 3, 1, 1].
    arrays = _make_arrays()
    volume = np.array([1.0, -0.5, 3.0, 1.0, 1.0])
    arrays["volume"] = volume
    with pytest.raises(ValueError, match="volume"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_nan_volume_raises_without_relying_on_the_platform_cast() -> None:
    arrays = _make_arrays()
    volume = np.array([1.0, float("nan"), 3.0, 1.0, 1.0])
    arrays["volume"] = volume
    with pytest.raises(ValueError, match="volume"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_inf_volume_raises_without_relying_on_the_platform_cast() -> None:
    arrays = _make_arrays()
    volume = np.array([1.0, float("inf"), 3.0, 1.0, 1.0])
    arrays["volume"] = volume
    with pytest.raises(ValueError, match="volume"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_string_volume_raises() -> None:
    arrays = _make_arrays()
    arrays["volume"] = np.array(["1", "2", "3", "4", "5"])
    with pytest.raises(ValueError, match="volume"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_bool_volume_raises() -> None:
    arrays = _make_arrays()
    arrays["volume"] = np.array([True, False, True, True, True])
    with pytest.raises(ValueError, match="volume"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_integral_float_volume_is_accepted() -> None:
    arrays = _make_arrays()
    arrays["volume"] = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    c = Candles(instrument="EUR_USD", granularity="M1", **arrays)
    assert c.volume.dtype == np.int64
    assert np.array_equal(c.volume, [1, 2, 3, 4, 5])


# ---------------------------------------------------------------------------
# M2 (correction round 1): time must reject NaT, cast losslessly, and be 1-D.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("pos", [0, 2, 4])
def test_nat_time_raises_naming_index(pos: int) -> None:
    arrays = _make_arrays()
    time = arrays["time"].copy()
    time[pos] = np.datetime64("NaT", "s")
    arrays["time"] = time
    with pytest.raises(ValueError, match=rf"time.*\b{pos}\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_float_time_raises() -> None:
    arrays = _make_arrays()
    arrays["time"] = np.array([0.0, 60.0, 120.0, 180.0, 240.0])
    with pytest.raises(ValueError, match="time"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_string_time_raises() -> None:
    arrays = _make_arrays()
    arrays["time"] = np.array(
        ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    )
    with pytest.raises(ValueError, match="time"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_integer_epoch_seconds_time_is_accepted_as_datetime64_s() -> None:
    arrays = _make_arrays()
    epoch = arrays["time"].astype("int64")
    arrays["time"] = epoch
    c = Candles(instrument="EUR_USD", granularity="M1", **arrays)
    assert c.time.dtype == np.dtype("datetime64[s]")
    assert np.array_equal(c.time.astype("int64"), epoch)


def test_lossless_nanosecond_time_is_accepted_and_cast_to_seconds() -> None:
    arrays = _make_arrays()
    arrays["time"] = arrays["time"].astype("datetime64[ns]")
    c = Candles(instrument="EUR_USD", granularity="M1", **arrays)
    assert c.time.dtype == np.dtype("datetime64[s]")


def test_lossy_nanosecond_time_raises() -> None:
    arrays = _make_arrays()
    t_ns = arrays["time"].astype("datetime64[ns]")
    t_ns[1] = t_ns[1] + np.timedelta64(500, "ms")
    arrays["time"] = t_ns
    with pytest.raises(ValueError, match=r"time.*\b1\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_2d_time_column_raises_naming_the_column() -> None:
    arrays = _make_arrays()
    arrays["time"] = arrays["time"].reshape(-1, 1)
    with pytest.raises(ValueError, match="time"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_2d_price_column_raises_naming_the_column() -> None:
    arrays = _make_arrays()
    arrays["close"] = arrays["close"].reshape(-1, 1)
    with pytest.raises(ValueError, match="close"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


# ---------------------------------------------------------------------------
# M4 (correction round 1): pin the OHLC invariant against each one-sided
# mutant (lower_bound = close / open, upper_bound = close / open).
# ---------------------------------------------------------------------------


def _make_mutant_ohlc_arrays(*, up: bool) -> dict[str, np.ndarray]:
    # Fully self-consistent OHLC arrays (every index, not just the one
    # under test) for a clear up (open < close) or down (close < open)
    # candle at every position, so overriding index 2 below is the only
    # invariant violation in the whole series.
    n = 5
    time = np.datetime64("2024-01-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(
        60, "s"
    )
    open_ = np.linspace(1.1000, 1.1004, n)
    close = open_ + 0.001 if up else open_ - 0.001
    high = np.maximum(open_, close) + 0.0005
    low = np.minimum(open_, close) - 0.0005
    volume = np.full(n, 100, dtype=np.int64)
    return {
        "time": time,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    }


def test_low_between_open_and_close_on_up_candle_raises() -> None:
    # Up candle: open < close. A low strictly between them violates
    # low <= min(open, close) = open, but would pass a `lower_bound =
    # close` mutant (low <= close) since it's below close.
    arrays = _make_mutant_ohlc_arrays(up=True)
    arrays["low"][2] = arrays["open"][2] + 0.0003  # strictly between open and close
    with pytest.raises(ValueError, match=r"low.*\b2\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_low_between_close_and_open_on_down_candle_raises() -> None:
    # Down candle: close < open. A low strictly between close and open
    # violates low <= min(open, close) = close, but would pass a
    # `lower_bound = open` mutant (low <= open).
    arrays = _make_mutant_ohlc_arrays(up=False)
    arrays["low"][2] = arrays["close"][2] + 0.0003  # strictly between close and open
    with pytest.raises(ValueError, match=r"low.*\b2\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_high_between_open_and_close_on_up_candle_raises() -> None:
    # Up candle: open < close. A high strictly between them violates
    # high >= max(open, close) = close, but would pass an `upper_bound =
    # open` mutant (high >= open).
    arrays = _make_mutant_ohlc_arrays(up=True)
    arrays["high"][2] = arrays["close"][2] - 0.0003  # strictly between open and close
    with pytest.raises(ValueError, match=r"high.*\b2\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_high_between_close_and_open_on_down_candle_raises() -> None:
    # Down candle: close < open. A high strictly between them violates
    # high >= max(open, close) = open, but would pass an `upper_bound =
    # close` mutant (high >= close).
    arrays = _make_mutant_ohlc_arrays(up=False)
    arrays["high"][2] = arrays["open"][2] - 0.0003  # strictly between close and open
    with pytest.raises(ValueError, match=r"high.*\b2\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


# ---------------------------------------------------------------------------
# DN2/m2 (correction round 1): ownership, slicing-without-revalidation, and
# identity equality/hash on the frozen(eq=False) dataclass.
# ---------------------------------------------------------------------------


def test_callers_array_is_still_writeable_after_construction() -> None:
    arrays = _make_arrays()
    _make_candles(**arrays)
    for name, arr in arrays.items():
        assert arr.flags.writeable is True, name


def test_mutating_callers_array_after_construction_does_not_change_candles() -> None:
    arrays = _make_arrays()
    original_open = arrays["open"].copy()
    c = Candles(instrument="EUR_USD", granularity="M1", **arrays)
    arrays["open"][0] = 999.0
    assert c.open[0] == pytest.approx(original_open[0])
    assert c.open[0] != pytest.approx(999.0)


def test_slice_shares_memory_with_parent_for_every_column() -> None:
    c = _make_candles()
    sliced = c[1:4]
    for name in ("time", "open", "high", "low", "close", "volume"):
        assert np.shares_memory(getattr(sliced, name), getattr(c, name)), name


def test_equality_and_hash_do_not_raise_and_use_identity() -> None:
    c1 = _make_candles()
    c2 = _make_candles()
    assert (c1 == c1) is True
    assert (c1 == c2) is False  # identity, not value equality
    assert hash(c1) == hash(c1)
    assert isinstance(hash(c1), int)


# ---------------------------------------------------------------------------
# MJ1 (correction round 2): __getitem__ must reject a non-positive step,
# since reversing or collapsing time breaks the strictly-increasing
# invariant. A positive step (including None) must still work and stay a
# read-only view.
# ---------------------------------------------------------------------------


def test_getitem_negative_step_raises() -> None:
    c = _make_candles()
    with pytest.raises(ValueError):
        c[::-1]


def test_getitem_negative_step_with_bounds_raises() -> None:
    c = _make_candles(**_make_arrays(n=5))
    with pytest.raises(ValueError):
        c[3:0:-1]


def test_getitem_zero_step_raises() -> None:
    c = _make_candles()
    with pytest.raises(ValueError):
        c[::0]


def test_getitem_step_two_still_returns_a_valid_readonly_increasing_view() -> None:
    c = _make_candles(**_make_arrays(n=10))
    sliced = c[::2]
    assert isinstance(sliced, Candles)
    assert np.shares_memory(sliced.open, c.open)
    assert sliced.open.flags.writeable is False
    assert np.all(np.diff(sliced.time.astype("int64")) > 0)


def test_getitem_explicit_bounds_with_step_two_still_a_view() -> None:
    c = _make_candles(**_make_arrays(n=10))
    sliced = c[2:8]
    assert isinstance(sliced, Candles)
    assert len(sliced) == 6
    assert np.shares_memory(sliced.open, c.open)
    assert sliced.open.flags.writeable is False
    assert np.all(np.diff(sliced.time.astype("int64")) > 0)


# ---------------------------------------------------------------------------
# m1 (correction round 2): float volume must be range-checked against
# int64 *before* the cast, so the result never depends on the
# platform-specific overflow behaviour of astype(int64).
# ---------------------------------------------------------------------------


def test_float_volume_at_int64_boundary_raises_on_every_platform() -> None:
    arrays = _make_arrays()
    volume = arrays["volume"].astype(np.float64)
    volume[2] = 2.0**63
    arrays["volume"] = volume
    with pytest.raises(ValueError, match=r"volume.*\b2\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_fractional_float_volume_raises_naming_index() -> None:
    arrays = _make_arrays()
    volume = np.array([1.0, 1.7, 3.0, 1.0, 1.0])
    arrays["volume"] = volume
    with pytest.raises(ValueError, match=r"volume.*\b1\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_nonfinite_volume_raises_naming_index() -> None:
    arrays = _make_arrays()
    volume = np.array([1.0, 2.0, float("inf"), 1.0, 1.0])
    arrays["volume"] = volume
    with pytest.raises(ValueError, match=r"volume.*\b2\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


# ---------------------------------------------------------------------------
# m2 (correction round 2): isnat must be checked after conversion on
# every path (including an integer epoch), and the strictly-increasing
# check must compare datetime64 values directly rather than via an int64
# diff that can overflow.
# ---------------------------------------------------------------------------


def test_integer_epoch_int64_min_in_last_slot_raises_nat() -> None:
    arrays = _make_arrays()
    epoch = arrays["time"].astype("int64")
    epoch[-1] = np.iinfo(np.int64).min
    arrays["time"] = epoch
    with pytest.raises(ValueError, match=rf"time.*NaT.*\b{len(epoch) - 1}\b"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)


def test_extreme_datetime64_values_that_decrease_are_rejected() -> None:
    # Absurdly large-magnitude datetime64[s] values that would wrap
    # around and look increasing under an int64 diff.
    arrays = _make_arrays(n=3)
    time = np.array(
        [
            np.datetime64(6_900_000_000_000_000_000, "s"),
            np.datetime64(-6_900_000_000_000_000_000, "s"),
            np.datetime64(-6_800_000_000_000_000_000, "s"),
        ]
    )
    arrays["time"] = time
    with pytest.raises(ValueError, match="time"):
        Candles(instrument="EUR_USD", granularity="M1", **arrays)
