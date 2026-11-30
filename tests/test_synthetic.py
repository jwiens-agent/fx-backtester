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


# ---------------------------------------------------------------------------
# DN1/m4 (correction round 1): realistic volatility scale, start_price/n
# validation.
# ---------------------------------------------------------------------------


@pytest.mark.perf
@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
def test_one_million_m1_candles_stay_within_realistic_band_of_start_price(seed: int) -> None:
    c = synthetic_candles(1_000_000, start="2024-01-01", granularity="M1", seed=seed)
    start_price = 1.1
    assert c.close.min() >= 0.5 * start_price
    assert c.close.max() <= 2.0 * start_price


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
def test_h1_six_month_close_range_is_under_3000_pips(seed: int) -> None:
    c = synthetic_candles(
        start="2024-01-01", end="2024-07-01", granularity="H1", seed=seed, instrument="EUR_USD"
    )
    pip_size = 0.0001
    pip_range = (c.close.max() - c.close.min()) / pip_size
    assert pip_range < 3000


def test_start_price_zero_raises() -> None:
    with pytest.raises(ValueError):
        synthetic_candles(n=5, start="2024-01-01", start_price=0.0)


def test_start_price_negative_raises() -> None:
    with pytest.raises(ValueError):
        synthetic_candles(n=5, start="2024-01-01", start_price=-1.0)


def test_start_price_nan_raises() -> None:
    with pytest.raises(ValueError, match="start_price"):
        synthetic_candles(n=5, start="2024-01-01", start_price=float("nan"))


def test_n_as_bool_raises() -> None:
    with pytest.raises(TypeError, match="n must be an int"):
        synthetic_candles(n=True, start="2024-01-01")


def test_n_as_float_raises() -> None:
    with pytest.raises(TypeError):
        synthetic_candles(n=5.0, start="2024-01-01")  # type: ignore[arg-type]


def test_existing_determinism_ohlc_and_speed_guarantees_still_hold() -> None:
    c1 = synthetic_candles(n=1000, start="2024-01-01", granularity="M5", seed=42)
    c2 = synthetic_candles(n=1000, start="2024-01-01", granularity="M5", seed=42)
    assert np.array_equal(c1.close, c2.close)

    c = synthetic_candles(n=5000, start="2024-01-01", granularity="M1", seed=7)
    assert np.all(c.low <= np.minimum(c.open, c.close))
    assert np.all(c.high >= np.maximum(c.open, c.close))

    t0 = time.perf_counter()
    synthetic_candles(n=1_000_000, start="2024-01-01", granularity="M1", seed=0)
    assert time.perf_counter() - t0 < 1.0


# ---------------------------------------------------------------------------
# m5 (correction round 1): remaining synthetic Build-list behaviour.
# ---------------------------------------------------------------------------


def test_some_volume_is_at_least_3x_the_median_volume() -> None:
    c = synthetic_candles(n=20_000, start="2024-01-01", granularity="M1", seed=3)
    median = np.median(c.volume)
    assert c.volume.max() >= 3 * median


def test_spike_rate_is_higher_on_top_decile_range_candles_than_bottom_decile() -> None:
    c = synthetic_candles(n=50_000, start="2024-01-01", granularity="M1", seed=5)
    candle_range = c.high - c.low
    median_volume = np.median(c.volume)
    is_spike_like = c.volume > 2 * median_volume

    lo_cut, hi_cut = np.quantile(candle_range, [0.1, 0.9])
    bottom_decile = candle_range <= lo_cut
    top_decile = candle_range >= hi_cut

    bottom_rate = is_spike_like[bottom_decile].mean()
    top_rate = is_spike_like[top_decile].mean()
    assert top_rate > bottom_rate


def _block_variance_ratio(c: Candles, block_len: int = 300) -> float:
    """Variance-ratio statistic for the drift-regime test (MJ2).

    Ratio of the variance of block-mean log-returns to the expected
    variance of i.i.d. block means (mean within-block variance /
    block_len). With piecewise-constant drift regimes present, block
    means carry extra, regime-driven variance on top of the i.i.d.
    noise, so the ratio is well above 1. With no regimes (pure i.i.d.
    noise), the ratio is close to 1.
    """
    log_returns = np.log(c.close) - np.log(c.open)
    n_blocks = len(log_returns) // block_len
    blocks = log_returns[: n_blocks * block_len].reshape(n_blocks, block_len)
    block_means = blocks.mean(axis=1)
    within_block_var = blocks.var(axis=1).mean()
    return block_means.var() / (within_block_var / block_len)


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
def test_drift_regime_variance_ratio_exceeds_one_point_five(seed: int) -> None:
    # MJ2: the vacuous "more than one regime" test above can never fail
    # (per-candle noise alone makes np.std(regime_means) > 0). This
    # variance-ratio statistic is sensitive to whether regimes are
    # actually present: >1.5 with regimes (observed 1.86-2.10 for seeds
    # 0-4), ~1.0 if the drift_sd = 0.0 mutant removes them (observed
    # 0.96-1.06).
    c = synthetic_candles(n=300_000, start="2024-01-01", granularity="M1", seed=seed)
    assert _block_variance_ratio(c) > 1.5


def test_every_wick_is_non_negative() -> None:
    c = synthetic_candles(n=20_000, start="2024-01-01", granularity="M1", seed=11)
    body_hi = np.maximum(c.open, c.close)
    body_lo = np.minimum(c.open, c.close)
    assert np.all(c.high - body_hi >= 0)
    assert np.all(body_lo - c.low >= 0)


def test_unaligned_end_rounds_up_to_cover_the_full_range() -> None:
    # 00:00 -> 00:10:30 at M1 (60s) must give 11 candles: the half-open
    # range [00:00, 00:10:30) needs candles at :00..:10, i.e. ceil(630/60).
    c = synthetic_candles(start="2024-01-01T00:00:00", end="2024-01-01T00:10:30", granularity="M1")
    assert len(c) == 11
    assert c.time[-1] == np.datetime64("2024-01-01T00:10:00", "s")


# ---------------------------------------------------------------------------
# m4 (correction round 2): pin the wick scale against a constant-scale
# mutant. Wicks are scaled by the granularity's per-candle sigma, so
# slower granularities get proportionally larger wicks; a constant scale
# would make the H1/M1 ratio close to 1 instead.
# ---------------------------------------------------------------------------


def _median_wick(c: Candles) -> float:
    body_hi = np.maximum(c.open, c.close)
    body_lo = np.minimum(c.open, c.close)
    return float(np.median(np.concatenate([c.high - body_hi, body_lo - c.low])))


def test_median_wick_scales_with_granularity_like_sqrt_of_step_ratio() -> None:
    m1 = synthetic_candles(n=5000, start="2024-01-01", granularity="M1", seed=0)
    h1 = synthetic_candles(n=5000, start="2024-01-01", granularity="H1", seed=0)
    ratio = _median_wick(h1) / _median_wick(m1)
    # H1 is 60x the M1 step, so a sigma-scaled wick gives a ratio near
    # sqrt(60) ~= 7.75 (observed ~7.5). A fixed wick-scale constant
    # mutant gives a ratio near 1, well outside this band.
    assert 6.0 < ratio < 9.0


# ---------------------------------------------------------------------------
# m7 (correction round 2): accept numpy numeric scalars for start_price
# (numbers.Real, excluding bool) and n (operator.index), not just plain
# Python int/float.
# ---------------------------------------------------------------------------


def test_start_price_accepts_numpy_float64() -> None:
    c = synthetic_candles(n=5, start="2024-01-01", start_price=np.float64(1.1), seed=0)
    assert c.open[0] == pytest.approx(1.1)


def test_n_accepts_numpy_int64() -> None:
    c = synthetic_candles(n=np.int64(100), start="2024-01-01", seed=0)
    assert len(c) == 100
