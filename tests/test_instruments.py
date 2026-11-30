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
