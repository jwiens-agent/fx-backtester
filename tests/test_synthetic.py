"""Tests for fxbt.synthetic.synthetic_candles (docs/PLAN.md T2)."""

from __future__ import annotations

import time

import numpy as np
import pytest

from fxbt.candles import Candles
from fxbt.synthetic import synthetic_candles


def test_requires_exactly_one_of_n_or_end() -> None:
    with pytest.raises(ValueError):
        synthetic_candles(start="2024-01-01")  # neither n nor end
    with pytest.raises(ValueError):
        synthetic_candles(n=10, start="2024-01-01", end="2024-01-02")  # both


def test_n_controls_length() -> None:
    c = synthetic_candles(n=50, start="2024-01-01", granularity="M1")
    assert isinstance(c, Candles)
    assert len(c) == 50


def test_end_controls_length() -> None:
    c = synthetic_candles(start="2024-01-01", end="2024-01-01T01:00:00", granularity="M1")
    assert len(c) == 60


def test_times_are_evenly_spaced_no_weekend_gaps() -> None:
    c = synthetic_candles(n=500, start="2024-01-05", granularity="H1")  # starts on a Friday
    diffs = np.diff(c.time.astype("int64"))
    assert np.all(diffs == 3600)


def test_open_equals_previous_close() -> None:
    c = synthetic_candles(n=200, start="2024-01-01", granularity="M5", seed=3)
    assert np.array_equal(c.open[1:], c.close[:-1])


def test_ohlc_invariants_hold() -> None:
    c = synthetic_candles(n=5000, start="2024-01-01", granularity="M1", seed=7)
    assert np.all(c.low <= np.minimum(c.open, c.close))
    assert np.all(c.high >= np.maximum(c.open, c.close))


def test_ohlc_invariants_hold_on_one_million_candles() -> None:
    c = synthetic_candles(n=1_000_000, start="2024-01-01", granularity="M1", seed=11)
    assert len(c) == 1_000_000
    assert np.all(c.low <= np.minimum(c.open, c.close))
    assert np.all(c.high >= np.maximum(c.open, c.close))
    assert np.all(c.volume >= 0)


def test_generating_one_million_candles_is_fast() -> None:
    start = time.perf_counter()
    synthetic_candles(n=1_000_000, start="2024-01-01", granularity="M1", seed=0)
    elapsed = time.perf_counter() - start
    assert elapsed < 1.0


def test_volume_is_positive_int64_and_not_constant() -> None:
    c = synthetic_candles(n=2000, start="2024-01-01", granularity="M1", seed=5)
    assert c.volume.dtype == np.int64
    assert np.all(c.volume > 0)
    assert c.volume.min() != c.volume.max()


def test_same_seed_gives_byte_identical_arrays() -> None:
    c1 = synthetic_candles(n=1000, start="2024-01-01", granularity="M5", seed=42)
    c2 = synthetic_candles(n=1000, start="2024-01-01", granularity="M5", seed=42)
    assert np.array_equal(c1.open, c2.open)
    assert np.array_equal(c1.high, c2.high)
    assert np.array_equal(c1.low, c2.low)
    assert np.array_equal(c1.close, c2.close)
    assert np.array_equal(c1.volume, c2.volume)
    assert np.array_equal(c1.time, c2.time)


def test_different_seed_gives_different_arrays() -> None:
    c1 = synthetic_candles(n=1000, start="2024-01-01", granularity="M5", seed=1)
    c2 = synthetic_candles(n=1000, start="2024-01-01", granularity="M5", seed=2)
    assert not np.array_equal(c1.close, c2.close)
    assert not np.array_equal(c1.volume, c2.volume)


def test_default_start_price_is_150_for_jpy_quoted_pairs() -> None:
    c = synthetic_candles(n=5, start="2024-01-01", instrument="USD_JPY", seed=0)
    assert c.open[0] == pytest.approx(150.0)


def test_default_start_price_is_1_1_for_non_jpy_pairs() -> None:
    c = synthetic_candles(n=5, start="2024-01-01", instrument="EUR_USD", seed=0)
    assert c.open[0] == pytest.approx(1.1)


def test_explicit_start_price_is_honored() -> None:
    c = synthetic_candles(n=5, start="2024-01-01", instrument="EUR_USD", start_price=1.3, seed=0)
    assert c.open[0] == pytest.approx(1.3)


def test_result_passes_candles_validation() -> None:
    # synthetic_candles returns a real Candles instance, so this is mostly
    # confirming construction did not raise; re-assert the dataclass type.
    c = synthetic_candles(n=100, start="2024-01-01", seed=0)
    assert isinstance(c, Candles)


def test_instrument_and_granularity_are_recorded() -> None:
    c = synthetic_candles(n=5, start="2024-01-01", granularity="H4", instrument="GBP_USD", seed=0)
    assert c.instrument == "GBP_USD"
    assert c.granularity == "H4"


def test_zero_n_raises() -> None:
    with pytest.raises(ValueError):
        synthetic_candles(n=0, start="2024-01-01")
