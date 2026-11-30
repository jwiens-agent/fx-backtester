"""Tests for fxbt.timeutil (docs/PLAN.md §3.1)."""

from __future__ import annotations

from datetime import date, datetime, timezone

import numpy as np
import pytest

from fxbt.timeutil import GRANULARITY_SECONDS, granularity_seconds, parse_utc, to_iso


def test_granularity_table_matches_oanda_enum() -> None:
    expected = {
        "S5",
        "S10",
        "S15",
        "S30",
        "M1",
        "M2",
        "M4",
        "M5",
        "M10",
        "M15",
        "M30",
        "H1",
        "H2",
        "H3",
        "H4",
        "H6",
        "H8",
        "H12",
        "D",
        "W",
        "M",
    }
    assert set(GRANULARITY_SECONDS) == expected
    assert GRANULARITY_SECONDS["S5"] == 5
    assert GRANULARITY_SECONDS["M1"] == 60
    assert GRANULARITY_SECONDS["H1"] == 3600
    assert GRANULARITY_SECONDS["D"] == 86400
    assert GRANULARITY_SECONDS["W"] == 7 * 86400
    assert GRANULARITY_SECONDS["M"] == 31 * 86400


def test_granularity_seconds_valid() -> None:
    assert granularity_seconds("H1") == 3600
    assert granularity_seconds("M15") == 900


def test_granularity_seconds_invalid_lists_valid_values() -> None:
    with pytest.raises(ValueError) as exc_info:
        granularity_seconds("X1")
    message = str(exc_info.value)
    assert "X1" in message
    assert "H1" in message
    assert "M1" in message


def test_parse_utc_date_string() -> None:
    result = parse_utc("2024-01-01")
    assert result == np.datetime64("2024-01-01T00:00:00", "s")


def test_parse_utc_date_object() -> None:
    result = parse_utc(date(2024, 1, 1))
    assert result == np.datetime64("2024-01-01T00:00:00", "s")


def test_parse_utc_naive_iso_datetime_treated_as_utc() -> None:
    result = parse_utc("2024-01-01T12:30:00")
    assert result == np.datetime64("2024-01-01T12:30:00", "s")


def test_parse_utc_naive_datetime_object_treated_as_utc() -> None:
    result = parse_utc(datetime(2024, 1, 1, 12, 30, 0))
    assert result == np.datetime64("2024-01-01T12:30:00", "s")


def test_parse_utc_offset_datetime_converted_to_utc() -> None:
    # +02:00 -> two hours earlier in UTC.
    result = parse_utc("2024-01-01T12:00:00+02:00")
    assert result == np.datetime64("2024-01-01T10:00:00", "s")


def test_parse_utc_zulu_suffix() -> None:
    result = parse_utc("2024-01-01T12:00:00Z")
    assert result == np.datetime64("2024-01-01T12:00:00", "s")


def test_parse_utc_aware_datetime_object_converted_to_utc() -> None:
    from datetime import timedelta

    tz = timezone(timedelta(hours=-5))
    result = parse_utc(datetime(2024, 1, 1, 7, 0, 0, tzinfo=tz))
    assert result == np.datetime64("2024-01-01T12:00:00", "s")


def test_parse_utc_invalid_string_raises_value_error() -> None:
    with pytest.raises(ValueError):
        parse_utc("not-a-date")


def test_parse_utc_wrong_type_raises_type_error() -> None:
    with pytest.raises(TypeError):
        parse_utc(12345)  # type: ignore[arg-type]


def test_to_iso_formats_as_zulu() -> None:
    t = np.datetime64("2024-03-05T08:09:10", "s")
    assert to_iso(t) == "2024-03-05T08:09:10Z"


def test_to_iso_roundtrips_with_parse_utc() -> None:
    original = "2024-06-15T23:59:59Z"
    assert to_iso(parse_utc(original)) == original


def test_to_iso_accepts_int_epoch_seconds() -> None:
    epoch = int(np.datetime64("1970-01-01T00:16:40", "s").astype("int64"))
    assert to_iso(epoch) == "1970-01-01T00:16:40Z"


# ---------------------------------------------------------------------------
# m6 (correction round 1): floor fractional seconds, reject NaT/bool.
# ---------------------------------------------------------------------------


def test_parse_utc_floors_fractional_seconds_after_the_epoch() -> None:
    assert parse_utc("2024-01-01T00:00:00.9") == np.datetime64("2024-01-01T00:00:00", "s")


def test_parse_utc_floors_fractional_seconds_before_the_epoch() -> None:
    # int()/truncation-toward-zero would give 1970-01-01T00:00:00; floor
    # must give the second before it, consistently with to_iso.
    assert parse_utc("1969-12-31T23:59:59.5") == np.datetime64("1969-12-31T23:59:59", "s")


def test_parse_utc_lowercase_z_suffix_accepted() -> None:
    assert parse_utc("2024-01-01T12:00:00z") == np.datetime64("2024-01-01T12:00:00", "s")


def test_to_iso_rejects_nat() -> None:
    with pytest.raises(ValueError):
        to_iso(np.datetime64("NaT", "s"))


def test_to_iso_rejects_bool() -> None:
    with pytest.raises(TypeError):
        to_iso(True)
    with pytest.raises(TypeError):
        to_iso(False)
