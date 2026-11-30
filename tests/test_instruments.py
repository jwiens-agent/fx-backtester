"""Tests for fxbt.instruments (docs/PLAN.md §3.3)."""

from __future__ import annotations

import json

import pytest

from fxbt.instruments import fallback_pip_size, pip_size_from_location, resolve_pip_size


def test_pip_size_from_location_minus_4() -> None:
    assert pip_size_from_location(-4) == pytest.approx(0.0001)


def test_pip_size_from_location_minus_2() -> None:
    assert pip_size_from_location(-2) == pytest.approx(0.01)


def test_fallback_pip_size_eur_usd() -> None:
    assert fallback_pip_size("EUR_USD") == pytest.approx(0.0001)


def test_fallback_pip_size_usd_jpy() -> None:
    assert fallback_pip_size("USD_JPY") == pytest.approx(0.01)


def test_fallback_pip_size_eur_jpy() -> None:
    assert fallback_pip_size("EUR_JPY") == pytest.approx(0.01)


@pytest.mark.parametrize("bad_name", ["EURUSD", "eur_usd", "EUR_USD_X", "", "EUR-USD", "E_USD"])
def test_fallback_pip_size_rejects_bad_instrument_names(bad_name: str) -> None:
    with pytest.raises(ValueError):
        fallback_pip_size(bad_name)


def test_resolve_pip_size_no_cache_dir_uses_fallback() -> None:
    size, source = resolve_pip_size("USD_JPY")
    assert size == pytest.approx(0.01)
    assert source == "fallback"


def test_resolve_pip_size_missing_instruments_json_uses_fallback(tmp_path) -> None:
    size, source = resolve_pip_size("EUR_USD", cache_dir=tmp_path)
    assert size == pytest.approx(0.0001)
    assert source == "fallback"


def test_resolve_pip_size_reads_oanda_instruments_json(tmp_path) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "instruments": {
                    "EUR_USD": {"pipLocation": -4, "displayPrecision": 5, "type": "CURRENCY"},
                    "USD_JPY": {"pipLocation": -2, "displayPrecision": 3, "type": "CURRENCY"},
                },
            }
        )
    )

    size, source = resolve_pip_size("EUR_USD", cache_dir=tmp_path)
    assert size == pytest.approx(0.0001)
    assert source == "oanda"

    size, source = resolve_pip_size("USD_JPY", cache_dir=tmp_path)
    assert size == pytest.approx(0.01)
    assert source == "oanda"


def test_resolve_pip_size_falls_back_for_instrument_not_in_json(tmp_path) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text(
        json.dumps({"schema": 1, "instruments": {"EUR_USD": {"pipLocation": -4}}})
    )

    size, source = resolve_pip_size("GBP_USD", cache_dir=tmp_path)
    assert size == pytest.approx(0.0001)
    assert source == "fallback"


# ---------------------------------------------------------------------------
# M3 (correction round 1): fullmatch, not match-with-$, plus name validation
# on every resolve_pip_size path.
# ---------------------------------------------------------------------------


def test_fallback_pip_size_rejects_trailing_newline() -> None:
    with pytest.raises(ValueError):
        fallback_pip_size("USD_JPY\n")
    with pytest.raises(ValueError):
        fallback_pip_size("EUR_USD\n")


def test_resolve_pip_size_rejects_trailing_newline_with_no_cache_dir() -> None:
    with pytest.raises(ValueError):
        resolve_pip_size("USD_JPY\n")


def test_resolve_pip_size_validates_name_on_the_oanda_path(tmp_path) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text(
        json.dumps({"instruments": {"EUR_USD": {"pipLocation": -4}}})
    )
    with pytest.raises(ValueError):
        resolve_pip_size("eur/usd", cache_dir=tmp_path)
    with pytest.raises(ValueError):
        resolve_pip_size("EUR_USD\n", cache_dir=tmp_path)


def test_resolve_pip_size_rejects_invalid_name_present_as_a_json_key(tmp_path) -> None:
    # The invalid name itself is the JSON key (and matches what we ask
    # resolve_pip_size for), so if the top-level `validate_instrument_name`
    # call were deleted, the lookup would *succeed* silently instead of
    # raising. This is what actually kills that mutant; the test above
    # (where the bad name is never a key) cannot, because the lookup
    # misses regardless and `fallback_pip_size` raises anyway.
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text(
        json.dumps({"instruments": {"eur/usd": {"pipLocation": -4}}})
    )
    with pytest.raises(ValueError):
        resolve_pip_size("eur/usd", cache_dir=tmp_path)


# ---------------------------------------------------------------------------
# m1 (correction round 1): malformed instruments.json must fall back, never
# raise a raw AttributeError/TypeError/OverflowError/UnicodeDecodeError.
# ---------------------------------------------------------------------------


def test_resolve_pip_size_falls_back_on_corrupt_json(tmp_path) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text("{not valid json")

    size, source = resolve_pip_size("EUR_USD", cache_dir=tmp_path)
    assert size == pytest.approx(0.0001)
    assert source == "fallback"


def test_resolve_pip_size_falls_back_on_non_utf8_bytes(tmp_path) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_bytes(b"\xff\xfe\x00bad")

    size, source = resolve_pip_size("EUR_USD", cache_dir=tmp_path)
    assert size == pytest.approx(0.0001)
    assert source == "fallback"


@pytest.mark.parametrize(
    "payload",
    [
        [1, 2, 3],  # top level not a dict
        {"instruments": [1, 2, 3]},  # instruments not a dict
        {"instruments": {"EUR_USD": "not-a-dict"}},  # entry not a dict
        {"instruments": {"EUR_USD": {"pipLocation": "-4"}}},  # pipLocation is a string
        {"instruments": {"EUR_USD": {"pipLocation": None}}},  # pipLocation is null
        {"instruments": {"EUR_USD": {"pipLocation": True}}},  # pipLocation is a bool
        {"instruments": {"EUR_USD": {"pipLocation": -4.5}}},  # pipLocation is a float
        {"instruments": {"EUR_USD": {"pipLocation": 4000}}},  # overflows 10.0**x
    ],
)
def test_resolve_pip_size_falls_back_on_malformed_shapes(tmp_path, payload) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text(json.dumps(payload))

    size, source = resolve_pip_size("EUR_USD", cache_dir=tmp_path)
    assert size == pytest.approx(0.0001)
    assert source == "fallback"


# ---------------------------------------------------------------------------
# m3 (correction round 2): pipLocation must be plausibility-bounded to
# [-10, 0], the derived size must be 0 < size < inf, and a RecursionError
# from a pathologically deep JSON structure must fall back, not raise.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("pip_location", [-400, -11, 1, 5])
def test_resolve_pip_size_falls_back_on_implausible_pip_location(tmp_path, pip_location) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text(
        json.dumps({"instruments": {"EUR_USD": {"pipLocation": pip_location}}})
    )

    size, source = resolve_pip_size("EUR_USD", cache_dir=tmp_path)
    assert size == pytest.approx(0.0001)
    assert source == "fallback"


@pytest.mark.parametrize("pip_location", [-10, 0])
def test_resolve_pip_size_accepts_boundary_pip_locations(tmp_path, pip_location) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text(
        json.dumps({"instruments": {"EUR_USD": {"pipLocation": pip_location}}})
    )

    size, source = resolve_pip_size("EUR_USD", cache_dir=tmp_path)
    assert source == "oanda"
    assert size == pytest.approx(10.0**pip_location)


def test_resolve_pip_size_falls_back_on_deeply_nested_json_without_raising(tmp_path) -> None:
    oanda_dir = tmp_path / "oanda"
    oanda_dir.mkdir()
    (oanda_dir / "instruments.json").write_text("[" * 100_000)

    size, source = resolve_pip_size("EUR_USD", cache_dir=tmp_path)
    assert size == pytest.approx(0.0001)
    assert source == "fallback"
