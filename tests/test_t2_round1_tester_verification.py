"""Independent tester verification for T2 correction round 1 (card t_83a8c946).

These tests reproduce, independently of the implementer's own test suite,
every defect listed in the architect decision
(PR #4 comment 7274485665) at the pre-fix head (47bd63d) and assert the
fix holds at the post-fix head. They are written cold against the
architect's table, not copied from tests/test_candles.py,
tests/test_instruments.py, tests/test_synthetic.py or tests/test_timeutil.py.
"""

from __future__ import annotations

import json

import numpy as np
import pytest

from fxbt.candles import Candles, CandlesValidationError
from fxbt.instruments import fallback_pip_size, resolve_pip_size
from fxbt.synthetic import synthetic_candles
from fxbt.timeutil import parse_utc, to_iso


def _arrays(n: int = 3, **overrides: object) -> dict[str, object]:
    base = {
        "time": np.array(
            [np.datetime64("2024-01-01T00:00:00", "s") + np.timedelta64(i, "m") for i in range(n)]
        ),
        "open": np.array([1.1 + 0.1 * i for i in range(n)]),
        "high": np.array([1.15 + 0.1 * i for i in range(n)]),
        "low": np.array([1.05 + 0.1 * i for i in range(n)]),
        "close": np.array([1.1 + 0.1 * i for i in range(n)]),
        "volume": np.array([10 * (i + 1) for i in range(n)], dtype=np.int64),
    }
    base.update(overrides)
    return base


def _candles(**overrides: object) -> Candles:
    return Candles(instrument="EUR_USD", granularity="M1", **_arrays(**overrides))


# --- M1: volume dtype, reproduced exactly from the architect's table ---


def test_m1_negative_float_volume_does_not_silently_become_zero() -> None:
    with pytest.raises(ValueError, match="volume"):
        _candles(volume=np.array([1.0, -0.5, 2.0]))


def test_m1_fractional_float_volume_does_not_truncate() -> None:
    with pytest.raises(ValueError, match="volume"):
        _candles(volume=np.array([1.7, 2.0, 3.0]))


def test_m1_nan_volume_does_not_become_zero() -> None:
    with pytest.raises(ValueError, match="volume"):
        _candles(volume=np.array([1.0, np.nan, 2.0]))


def test_m1_inf_volume_does_not_become_int64_max() -> None:
    with pytest.raises(ValueError, match="volume"):
        _candles(volume=np.array([1.0, np.inf, 2.0]))


def test_m1_string_volume_rejected() -> None:
    with pytest.raises(ValueError, match="volume"):
        _candles(volume=np.array(["1", "2", "3"]))


def test_m1_bool_volume_rejected() -> None:
    with pytest.raises(ValueError, match="volume"):
        _candles(volume=np.array([True, False, True]))


# --- M2: NaT in the last slot (the architect's reproduction said only
# the first slot was checked at the broken head) ---


def test_m2_nat_in_last_slot_is_rejected() -> None:
    time = np.array(
        [
            np.datetime64("2024-01-01T00:00:00", "s"),
            np.datetime64("2024-01-01T00:01:00", "s"),
            np.datetime64("NaT", "s"),
        ]
    )
    with pytest.raises(ValueError, match="time"):
        _candles(time=time)


def test_m2_nat_in_middle_slot_is_rejected() -> None:
    time = np.array(
        [
            np.datetime64("2024-01-01T00:00:00", "s"),
            np.datetime64("NaT", "s"),
            np.datetime64("2024-01-01T00:02:00", "s"),
        ]
    )
    with pytest.raises(ValueError, match="time"):
        _candles(time=time)


# --- M3: trailing newline on the instrument name ---


def test_m3_fallback_pip_size_rejects_trailing_newline() -> None:
    with pytest.raises(ValueError):
        fallback_pip_size("USD_JPY\n")


def test_m3_resolve_pip_size_validates_name_before_oanda_lookup(tmp_path) -> None:
    cache_dir = tmp_path
    instruments_path = cache_dir / "oanda" / "instruments.json"
    instruments_path.parent.mkdir(parents=True)
    instruments_path.write_text(
        json.dumps({"instruments": {"EUR_USD": {"pipLocation": -4}}}), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        resolve_pip_size("EUR_USD\n", cache_dir=cache_dir)


# --- m2: Candles equality raising ---


def test_m2_equality_does_not_raise() -> None:
    c1 = _candles()
    c2 = _candles()
    assert (c1 == c1) is True
    assert (c1 == c2) is False  # distinct instances, identity equality
    hash(c1)  # must not raise


# --- m4: synthetic_candles(start_price=0.0) producing all-zero prices ---


def test_m4_zero_start_price_raises_instead_of_zero_prices() -> None:
    with pytest.raises(ValueError):
        synthetic_candles(5, start="2024-01-01T00:00:00", start_price=0.0)


def test_m4_negative_start_price_raises() -> None:
    with pytest.raises(ValueError):
        synthetic_candles(5, start="2024-01-01T00:00:00", start_price=-1.1)


# --- DN1: drift/volatility realism at the architect's own reproduction
# parameters (1M M1 candles, seed 0; H1 six months, seeds 0-4) ---


def test_dn1_one_million_m1_candles_seed0_stay_within_band() -> None:
    c = synthetic_candles(
        1_000_000, start="2024-01-01T00:00:00", granularity="M1", instrument="EUR_USD", seed=0
    )
    start_price = 1.1  # EUR_USD default start price
    assert 0.5 * start_price <= float(c.close.min())
    assert float(c.close.max()) <= 2.0 * start_price


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
def test_dn1_h1_six_month_range_under_3000_pips(seed: int) -> None:
    c = synthetic_candles(
        start="2024-01-01T00:00:00",
        end="2024-07-01T00:00:00",
        granularity="H1",
        instrument="EUR_USD",
        seed=seed,
    )
    pip_range = (float(c.close.max()) - float(c.close.min())) / 0.0001
    assert pip_range < 3000


# --- m4 (candles OHLC mutant pins), reproduced independently with a
# fresh construction rather than reusing the implementer's fixtures ---


def test_ohlc_mutant_lower_bound_close_killed() -> None:
    # up candle: open < close; low strictly between close and open would
    # pass a `lower_bound = close` mutant (low > close is False, but
    # low > min(open, close) == low > open is True and should raise).
    with pytest.raises(CandlesValidationError, match="low"):
        _candles(
            open=np.array([1.0, 1.0, 1.0]),
            close=np.array([1.0, 2.0, 1.0]),
            low=np.array([1.0, 1.5, 1.0]),
            high=np.array([1.0, 2.0, 1.0]),
        )


def test_ohlc_mutant_upper_bound_open_killed() -> None:
    # down candle: close < open; high strictly between close and open
    # would pass an `upper_bound = close` mutant.
    with pytest.raises(CandlesValidationError, match="high"):
        _candles(
            open=np.array([1.0, 2.0, 1.0]),
            close=np.array([1.0, 1.0, 1.0]),
            low=np.array([1.0, 1.0, 1.0]),
            high=np.array([1.0, 1.5, 1.0]),
        )


# --- DN2/DN4: ownership and slicing, probed with a mutation-ish check
# that the Candles object truly owns separate memory, not just that the
# flag says so ---


def test_dn2_candles_owns_separate_memory_from_caller_array() -> None:
    caller_open = np.array([1.0, 1.1, 1.2])
    arrays = _arrays()
    arrays["open"] = caller_open
    arrays["close"] = caller_open.copy()  # keep OHLC invariants satisfied
    arrays["low"] = caller_open - 0.1
    arrays["high"] = caller_open + 0.1
    c = Candles(instrument="EUR_USD", granularity="M1", **arrays)
    assert not np.shares_memory(c.open, caller_open)
    caller_open[0] = 999.0
    assert c.open[0] == 1.0


def test_dn4_slice_is_cheap_view_sharing_memory_with_parent() -> None:
    c = _candles(n=5)
    sliced = c[1:3]
    assert np.shares_memory(sliced.open, c.open)
    assert np.shares_memory(sliced.time, c.time)


# --- m5: remaining synthetic behaviours (wicks, regimes, spikes) ---


def test_m5_every_wick_non_negative_over_many_candles() -> None:
    c = synthetic_candles(20_000, start="2024-01-01T00:00:00", seed=7)
    assert np.all(c.high >= np.maximum(c.open, c.close))
    assert np.all(np.minimum(c.open, c.close) >= c.low)


def test_m5_unaligned_end_rounds_up() -> None:
    c = synthetic_candles(start="2024-01-01T00:00:00", end="2024-01-01T00:10:30", granularity="M1")
    assert len(c) == 11
    assert c.time[-1] == np.datetime64("2024-01-01T00:10:00", "s")


# --- m6: timeutil floor and NaT/bool edges ---


def test_m6_parse_utc_floors_pre_epoch_fractional_seconds() -> None:
    dt64 = parse_utc("1969-12-31T23:59:59.5")
    assert dt64 == np.datetime64("1969-12-31T23:59:59", "s")


def test_m6_to_iso_rejects_nat() -> None:
    with pytest.raises(ValueError):
        to_iso(np.datetime64("NaT", "s"))


def test_m6_to_iso_rejects_bool() -> None:
    with pytest.raises(TypeError):
        to_iso(True)
