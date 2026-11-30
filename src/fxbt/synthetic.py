"""Deterministic synthetic candle generator (docs/PLAN.md T2, §3.10 defaults)."""

from __future__ import annotations

import numbers
import operator
from datetime import date, datetime

import numpy as np

from fxbt.candles import Candles
from fxbt.timeutil import granularity_seconds, parse_utc

# Annualized volatility target for the log-return random walk. Chosen so
# that even over a very long synthetic series (e.g. 1,000,000 M1 candles,
# roughly two years of continuous trading) the price stays within a
# realistic band of the start price rather than wandering by orders of
# magnitude. sigma for a single candle is then derived from this and the
# granularity's step size: sigma = ANNUAL_VOL * sqrt(step_s / seconds_per_year).
_ANNUAL_VOL = 0.08
_SECONDS_PER_YEAR = 365 * 24 * 60 * 60
_REGIME_LEN = 300
_VOLUME_BASELINE = 1000.0
_VOLUME_NOISE = 0.15
_SPIKE_BASE_PROB = 0.03
_SPIKE_RANGE_SENSITIVITY = 6.0
_SPIKE_FACTOR_LOW = 3.0
_SPIKE_FACTOR_HIGH = 9.0


def _default_start_price(instrument: str) -> float:
    quote = instrument.rsplit("_", 1)[-1] if "_" in instrument else instrument
    return 150.0 if quote == "JPY" else 1.1


def synthetic_candles(
    n: int | None = None,
    *,
    start: str | date | datetime,
    end: str | date | datetime | None = None,
    granularity: str = "M1",
    instrument: str = "EUR_USD",
    seed: int = 0,
    start_price: float | None = None,
) -> Candles:
    """Generate a deterministic synthetic Candles series.

    Exactly one of `n` (candle count) or `end` (exclusive end time) must be
    given. Prices follow a seeded random walk in log space with slowly
    changing drift regimes, so trend and mean-reversion algorithms both
    find something to trade. The per-candle volatility is scaled to the
    granularity from an annualized target (~8%), so the price stays in a
    realistic band even over very long series. Volume is a positive
    baseline series with occasional spikes that are more likely on
    large-range candles.
    """
    if (n is None) == (end is None):
        raise ValueError("exactly one of n or end must be given")

    if n is not None:
        # Accept anything that behaves like an int, including numpy
        # integer scalars (np.int64 is not a subclass of int), but
        # reject bool explicitly since bool satisfies operator.index.
        if isinstance(n, bool):
            raise TypeError(f"n must be an int, got {type(n).__name__}")
        try:
            n = operator.index(n)
        except TypeError:
            raise TypeError(f"n must be an int, got {type(n).__name__}") from None

    step_s = granularity_seconds(granularity)
    start_epoch = int(parse_utc(start).astype("int64"))

    if n is None:
        end_epoch = int(parse_utc(end).astype("int64"))
        if end_epoch <= start_epoch:
            raise ValueError("end must be after start")
        n = (end_epoch - start_epoch + step_s - 1) // step_s
    if n <= 0:
        raise ValueError("n must be positive")

    if start_price is None:
        start_price = _default_start_price(instrument)
    else:
        # numbers.Real accepts int, float and numpy numeric scalars
        # (np.float64, np.float32, np.int64, ...) but not bool (bool is
        # registered under numbers.Integral/Real too, so it is excluded
        # explicitly).
        if isinstance(start_price, bool) or not isinstance(start_price, numbers.Real):
            raise ValueError("start_price must be a finite number greater than 0")
        start_price = float(start_price)
        if not np.isfinite(start_price) or start_price <= 0:
            raise ValueError("start_price must be a finite number greater than 0")

    rng = np.random.default_rng(seed)

    times = np.datetime64(start_epoch, "s") + np.arange(n, dtype="int64") * np.timedelta64(
        step_s, "s"
    )

    # Per-candle log-return sigma, scaled from the annualized volatility
    # target so slower granularities (H1, D, ...) get proportionally
    # larger per-candle moves without the cumulative series exploding.
    sigma = _ANNUAL_VOL * np.sqrt(step_s / _SECONDS_PER_YEAR)
    # Regime drift is sized so that the cumulative drift over one regime
    # is about the same order of magnitude as the cumulative noise over
    # that regime, giving both trending and mean-reverting stretches
    # without either one dominating the price path.
    drift_sd = sigma / np.sqrt(_REGIME_LEN)

    # Slowly changing drift regimes: a piecewise-constant drift that
    # switches sign/magnitude every _REGIME_LEN candles, plus per-candle
    # Gaussian noise. This gives both trending and mean-reverting stretches
    # so SMA-cross and RSI-style algorithms both have something to trade.
    n_regimes = (n + _REGIME_LEN - 1) // _REGIME_LEN
    regime_drift = rng.normal(loc=0.0, scale=drift_sd, size=n_regimes)
    drift = np.repeat(regime_drift, _REGIME_LEN)[:n]

    noise = rng.normal(loc=0.0, scale=sigma, size=n)
    log_returns = drift + noise
    log_prices = np.log(start_price) + np.cumsum(log_returns)
    close = np.exp(log_prices)

    open_ = np.empty(n, dtype=np.float64)
    open_[0] = start_price
    open_[1:] = close[:-1]

    body_hi = np.maximum(open_, close)
    body_lo = np.minimum(open_, close)

    # Wicks: a non-negative random extension above/below the body, scaled
    # to the same per-candle sigma as the returns (not a fixed constant),
    # so JPY-style (150-ish) and major (1.1-ish) pairs, and every
    # granularity, get sane, proportionate ranges.
    wick_up = np.abs(rng.normal(loc=0.0, scale=sigma, size=n)) * close
    wick_down = np.abs(rng.normal(loc=0.0, scale=sigma, size=n)) * close
    high = body_hi + wick_up
    low = body_lo - wick_down

    candle_range = high - low
    range_scale = candle_range / (close * sigma + 1e-12)

    # Volume: a seeded baseline with multiplicative noise, plus occasional
    # spikes that are more likely on large-range candles.
    baseline = _VOLUME_BASELINE * (
        1.0 + rng.normal(loc=0.0, scale=_VOLUME_NOISE, size=n).clip(-0.9, 2.0)
    )
    spike_prob = np.clip(
        _SPIKE_BASE_PROB * (1.0 + range_scale / _SPIKE_RANGE_SENSITIVITY), 0.0, 0.9
    )
    is_spike = rng.random(n) < spike_prob
    spike_factor = rng.uniform(_SPIKE_FACTOR_LOW, _SPIKE_FACTOR_HIGH, size=n)
    volume_f = np.where(is_spike, baseline * spike_factor, baseline)
    volume = np.clip(np.round(volume_f), 1, None).astype(np.int64)

    return Candles(
        time=times,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
        instrument=instrument,
        granularity=granularity,
    )
