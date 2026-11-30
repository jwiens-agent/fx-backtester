"""Independent tester verification for T2 (card t_5ff5e04e).

Written by the tester, separately from the developer's test_timeutil.py /
test_candles.py / test_instruments.py / test_synthetic.py, to independently
exercise docs/PLAN.md T2's Build and Acceptance lists (contracts §3.1, §3.2,
§3.3) against the real modules rather than re-reading the developer's own
tests. No fxbt submodule is faked in this file, so there is nothing to
restore in fxbt.__dict__ here (see the card's note about lazy-API caching);
this is intentional, as T2's real modules now exist for real resolution.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest

from fxbt.candles import Candles, CandlesValidationError
from fxbt.instruments import fallback_pip_size, pip_size_from_location, resolve_pip_size
from fxbt.synthetic import synthetic_candles
from fxbt.timeutil import GRANULARITY_SECONDS, granularity_seconds, parse_utc, to_iso

# ---------------------------------------------------------------------------
# §3.1 timeutil
# ---------------------------------------------------------------------------

_EXPECTED_GRANULARITIES = {
    "S5": 5,
    "S10": 10,
    "S15": 15,
    "S30": 30,
    "M1": 60,
    "M2": 120,
    "M4": 240,
    "M5": 300,
    "M10": 600,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H2": 7200,
    "H3": 10800,
    "H4": 14400,
    "H6": 21600,
    "H8": 28800,
    "H12": 43200,
    "D": 86400,
    "W": 7 * 86400,
    "M": 31 * 86400,
}


def test_granularity_table_covers_the_full_oanda_enum() -> None:
    assert GRANULARITY_SECONDS == _EXPECTED_GRANULARITIES
    for key, seconds in _EXPECTED_GRANULARITIES.items():
        assert granularity_seconds(key) == seconds


def test_invalid_granularity_lists_valid_values() -> None:
    with pytest.raises(ValueError, match="H1") as exc_info:
        granularity_seconds("H5")
    message = str(exc_info.value)
    assert "H5" in message
    assert "M1" in message


@pytest.mark.parametrize(
    "value",
    ["2024-03-15", date(2024, 3, 15)],
)
def test_parse_utc_date_forms_are_midnight_utc(value: object) -> None:
    assert parse_utc(value) == np.datetime64("2024-03-15T00:00:00", "s")


def test_parse_utc_naive_datetime_is_treated_as_utc() -> None:
    assert parse_utc(datetime(2024, 3, 15, 12, 30, 0)) == np.datetime64("2024-03-15T12:30:00", "s")


def test_parse_utc_naive_iso_string_is_treated_as_utc() -> None:
    assert parse_utc("2024-03-15T12:30:00") == np.datetime64("2024-03-15T12:30:00", "s")


def test_parse_utc_offset_is_converted_to_utc() -> None:
    # +02:00 means UTC is 2 hours earlier.
    assert parse_utc("2024-03-15T12:30:00+02:00") == np.datetime64("2024-03-15T10:30:00", "s")


def test_parse_utc_aware_datetime_is_converted_to_utc() -> None:
    aware = datetime(2024, 3, 15, 12, 30, 0, tzinfo=timezone(timedelta(hours=-5)))
    assert parse_utc(aware) == np.datetime64("2024-03-15T17:30:00", "s")


def test_parse_utc_zulu_suffix_accepted() -> None:
    assert parse_utc("2024-03-15T12:30:00Z") == np.datetime64("2024-03-15T12:30:00", "s")


def test_parse_utc_garbage_string_raises_value_error() -> None:
    with pytest.raises(ValueError):
        parse_utc("not-a-date")


def test_parse_utc_wrong_type_raises_type_error() -> None:
    with pytest.raises(TypeError):
        parse_utc(12345)  # type: ignore[arg-type]


def test_to_iso_zulu_format_and_roundtrip() -> None:
    t = parse_utc("2024-03-15T12:30:45")
    iso = to_iso(t)
    assert iso == "2024-03-15T12:30:45Z"
    assert parse_utc(iso) == t


def test_to_iso_accepts_int_epoch_seconds() -> None:
    assert to_iso(0) == "1970-01-01T00:00:00Z"


def test_half_open_range_excludes_end_and_last_candle_precedes_it() -> None:
    # Real half-open check (replaces an earlier vacuous version that only
    # checked a date arithmetic identity): synthetic_candles(start, end)
    # must never emit a time >= end, and its last candle must be strictly
    # before end, not equal to it.
    start = "2024-01-01T00:00:00"
    end = "2024-01-01T00:10:30"
    c = synthetic_candles(start=start, end=end, granularity="M1")
    end64 = parse_utc(end)
    assert np.all(c.time < end64)
    assert c.time[-1] < end64


# ---------------------------------------------------------------------------
# §3.3 instruments / pip size
# ---------------------------------------------------------------------------


def test_pip_size_from_location() -> None:
    assert pip_size_from_location(-4) == pytest.approx(0.0001)
    assert pip_size_from_location(-2) == pytest.approx(0.01)


@pytest.mark.parametrize(
    "instrument,expected",
    [("EUR_USD", 0.0001), ("USD_JPY", 0.01), ("EUR_JPY", 0.01), ("GBP_USD", 0.0001)],
)
def test_fallback_pip_size_named_pairs(instrument: str, expected: float) -> None:
    assert fallback_pip_size(instrument) == pytest.approx(expected)


@pytest.mark.parametrize(
    "bad_name",
    ["eur_usd", "EURUSD", "EUR-USD", "EUR_USD_X", "E_USD", "EUR_U"],
)
def test_fallback_pip_size_rejects_malformed_names(bad_name: str) -> None:
    with pytest.raises(ValueError):
        fallback_pip_size(bad_name)


def test_resolve_pip_size_without_cache_dir_falls_back() -> None:
    size, source = resolve_pip_size("EUR_USD", cache_dir=None)
    assert size == pytest.approx(0.0001)
    assert source == "fallback"


def test_resolve_pip_size_without_instruments_json_falls_back(tmp_path) -> None:
    size, source = resolve_pip_size("USD_JPY", cache_dir=tmp_path)
    assert size == pytest.approx(0.01)
    assert source == "fallback"


def test_resolve_pip_size_reads_instruments_json(tmp_path) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text(
        '{"schema": 1, "instruments": {'
        '"EUR_USD": {"pipLocation": -4, "displayPrecision": 5, "type": "CURRENCY"}, '
        '"USD_JPY": {"pipLocation": -2, "displayPrecision": 3, "type": "CURRENCY"}'
        "}}"
    )

    size, source = resolve_pip_size("EUR_USD", cache_dir=tmp_path)
    assert (size, source) == (pytest.approx(0.0001), "oanda")

    size, source = resolve_pip_size("USD_JPY", cache_dir=tmp_path)
    assert (size, source) == (pytest.approx(0.01), "oanda")


def test_resolve_pip_size_falls_back_for_instrument_missing_from_json(tmp_path) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text(
        '{"schema": 1, "instruments": {"EUR_USD": {"pipLocation": -4}}}'
    )

    size, source = resolve_pip_size("GBP_USD", cache_dir=tmp_path)
    assert (size, source) == (pytest.approx(0.0001), "fallback")


# ---------------------------------------------------------------------------
# §3.2 Candles
# ---------------------------------------------------------------------------


def _make_time(n: int, step_s: int = 60) -> np.ndarray:
    base = np.datetime64("2024-01-01T00:00:00", "s")
    return base + np.arange(n, dtype="int64") * np.timedelta64(step_s, "s")


def _valid_kwargs(n: int = 5) -> dict:
    time = _make_time(n)
    open_ = np.linspace(1.1000, 1.1040, n)
    close = open_ + 0.0005
    high = np.maximum(open_, close) + 0.0002
    low = np.minimum(open_, close) - 0.0002
    volume = np.full(n, 100, dtype=np.int64)
    return dict(
        time=time,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
        instrument="EUR_USD",
        granularity="M1",
    )


def test_valid_candles_construct_and_len() -> None:
    kwargs = _valid_kwargs(5)
    c = Candles(**kwargs)
    assert len(c) == 5
    assert c.instrument == "EUR_USD"
    assert c.granularity == "M1"


def test_candles_arrays_are_read_only() -> None:
    c = Candles(**_valid_kwargs(5))
    for name in ("time", "open", "high", "low", "close", "volume"):
        arr = getattr(c, name)
        assert arr.flags.writeable is False
        with pytest.raises(ValueError):
            arr[0] = arr[0]


def test_candles_slice_is_a_view_not_a_copy() -> None:
    c = Candles(**_valid_kwargs(5))
    sliced = c[1:3]
    assert isinstance(sliced, Candles)
    assert len(sliced) == 2
    assert np.shares_memory(sliced.open, c.open)
    assert np.shares_memory(sliced.time, c.time)


def test_candles_getitem_rejects_non_slice() -> None:
    c = Candles(**_valid_kwargs(5))
    with pytest.raises(TypeError):
        c[0]
    with pytest.raises(TypeError):
        c[[0, 1]]


def test_candles_length_mismatch_names_the_column() -> None:
    kwargs = _valid_kwargs(5)
    kwargs["close"] = kwargs["close"][:-1]
    with pytest.raises(CandlesValidationError, match="close"):
        Candles(**kwargs)


def test_candles_duplicate_time_names_index() -> None:
    kwargs = _valid_kwargs(5)
    t = kwargs["time"].copy()
    t[2] = t[1]  # duplicate -> not strictly increasing at index 2
    kwargs["time"] = t
    with pytest.raises(CandlesValidationError, match="index 2") as exc_info:
        Candles(**kwargs)
    assert "time" in str(exc_info.value)


def test_candles_decreasing_time_raises() -> None:
    kwargs = _valid_kwargs(5)
    t = kwargs["time"].copy()
    t[3] = t[1]  # goes backwards
    kwargs["time"] = t
    with pytest.raises(CandlesValidationError, match="time"):
        Candles(**kwargs)


def test_candles_nan_price_names_column_and_index() -> None:
    kwargs = _valid_kwargs(5)
    close = kwargs["close"].copy()
    close[2] = np.nan
    kwargs["close"] = close
    with pytest.raises(CandlesValidationError, match="close") as exc_info:
        Candles(**kwargs)
    assert "2" in str(exc_info.value)


def test_candles_inf_price_raises() -> None:
    kwargs = _valid_kwargs(5)
    high = kwargs["high"].copy()
    high[1] = np.inf
    kwargs["high"] = high
    with pytest.raises(CandlesValidationError, match="high"):
        Candles(**kwargs)


def test_candles_low_above_min_open_close_raises() -> None:
    kwargs = _valid_kwargs(5)
    low = kwargs["low"].copy()
    low[2] = max(kwargs["open"][2], kwargs["close"][2]) + 1.0
    kwargs["low"] = low
    with pytest.raises(CandlesValidationError, match="low"):
        Candles(**kwargs)


def test_candles_high_below_max_open_close_raises() -> None:
    kwargs = _valid_kwargs(5)
    high = kwargs["high"].copy()
    high[2] = min(kwargs["open"][2], kwargs["close"][2]) - 1.0
    kwargs["high"] = high
    with pytest.raises(CandlesValidationError, match="high"):
        Candles(**kwargs)


def test_candles_negative_volume_names_index() -> None:
    kwargs = _valid_kwargs(5)
    volume = kwargs["volume"].copy()
    volume[3] = -1
    kwargs["volume"] = volume
    with pytest.raises(CandlesValidationError, match="volume") as exc_info:
        Candles(**kwargs)
    assert "3" in str(exc_info.value)


def test_candles_reports_first_bad_index_when_several_bad() -> None:
    kwargs = _valid_kwargs(5)
    volume = kwargs["volume"].copy()
    volume[1] = -1
    volume[4] = -1
    kwargs["volume"] = volume
    with pytest.raises(CandlesValidationError) as exc_info:
        Candles(**kwargs)
    assert "1" in str(exc_info.value)


def test_candles_dtype_is_converted_when_safe() -> None:
    kwargs = _valid_kwargs(5)
    kwargs["open"] = kwargs["open"].astype(np.float32)
    kwargs["volume"] = kwargs["volume"].astype(np.int32)
    c = Candles(**kwargs)
    assert c.open.dtype == np.float64
    assert c.volume.dtype == np.int64


def test_candles_single_candle_skips_increasing_check() -> None:
    c = Candles(**_valid_kwargs(1))
    assert len(c) == 1


# ---------------------------------------------------------------------------
# T2 Build/Acceptance: synthetic_candles
# ---------------------------------------------------------------------------


def test_synthetic_requires_exactly_one_of_n_or_end() -> None:
    with pytest.raises(ValueError):
        synthetic_candles(start="2024-01-01")
    with pytest.raises(ValueError):
        synthetic_candles(10, start="2024-01-01", end="2024-01-02")


def test_synthetic_n_controls_length() -> None:
    c = synthetic_candles(50, start="2024-01-01", granularity="M1")
    assert len(c) == 50


def test_synthetic_end_controls_length() -> None:
    c = synthetic_candles(start="2024-01-01T00:00:00", end="2024-01-01T01:00:00", granularity="M1")
    assert len(c) == 60


def test_synthetic_zero_n_raises() -> None:
    with pytest.raises(ValueError):
        synthetic_candles(0, start="2024-01-01")


def test_synthetic_no_weekend_gap_introduced() -> None:
    # 2024-01-05 is a Friday; generating through the weekend at H1 must
    # keep constant 3600s spacing (no special-cased gap).
    c = synthetic_candles(start="2024-01-05", n=72, granularity="H1")
    diffs = np.diff(c.time.astype("int64"))
    assert np.all(diffs == 3600)


def test_synthetic_open_equals_previous_close_exactly() -> None:
    c = synthetic_candles(500, start="2024-01-01", granularity="M1", seed=7)
    assert np.array_equal(c.open[1:], c.close[:-1])


def test_synthetic_ohlc_invariants_hold_at_moderate_scale() -> None:
    c = synthetic_candles(5000, start="2024-01-01", granularity="M1", seed=3)
    assert np.all(c.low <= np.minimum(c.open, c.close))
    assert np.all(c.high >= np.maximum(c.open, c.close))


@pytest.mark.perf
def test_synthetic_one_million_candles_ohlc_invariants_and_speed() -> None:
    t0 = time.perf_counter()
    c = synthetic_candles(1_000_000, start="2024-01-01", granularity="M1", seed=1)
    elapsed = time.perf_counter() - t0

    assert len(c) == 1_000_000
    assert np.all(c.low <= np.minimum(c.open, c.close))
    assert np.all(c.high >= np.maximum(c.open, c.close))
    assert elapsed < 1.0, f"1M candle generation took {elapsed:.3f}s, expected < 1s"


def test_synthetic_volume_is_positive_int64_and_not_constant() -> None:
    c = synthetic_candles(2000, start="2024-01-01", granularity="M1", seed=2)
    assert c.volume.dtype == np.int64
    assert np.all(c.volume > 0)
    assert len(np.unique(c.volume)) > 1


def test_synthetic_same_seed_is_byte_identical() -> None:
    a = synthetic_candles(1000, start="2024-01-01", granularity="M1", seed=42)
    b = synthetic_candles(1000, start="2024-01-01", granularity="M1", seed=42)
    for name in ("time", "open", "high", "low", "close", "volume"):
        assert np.array_equal(getattr(a, name), getattr(b, name))


def test_synthetic_different_seed_gives_different_data() -> None:
    a = synthetic_candles(1000, start="2024-01-01", granularity="M1", seed=1)
    b = synthetic_candles(1000, start="2024-01-01", granularity="M1", seed=2)
    assert not np.array_equal(a.close, b.close)
    assert not np.array_equal(a.volume, b.volume)


def test_synthetic_default_start_price_depends_on_quote_currency() -> None:
    jpy = synthetic_candles(5, start="2024-01-01", instrument="USD_JPY")
    non_jpy = synthetic_candles(5, start="2024-01-01", instrument="EUR_USD")
    assert jpy.open[0] == pytest.approx(150.0)
    assert non_jpy.open[0] == pytest.approx(1.1)


def test_synthetic_explicit_start_price_is_honored() -> None:
    c = synthetic_candles(5, start="2024-01-01", instrument="EUR_USD", start_price=2.5)
    assert c.open[0] == pytest.approx(2.5)


def test_synthetic_result_is_a_valid_candles_with_metadata() -> None:
    c = synthetic_candles(10, start="2024-01-01", instrument="GBP_USD", granularity="H1")
    assert isinstance(c, Candles)
    assert c.instrument == "GBP_USD"
    assert c.granularity == "H1"
