"""Independent tester verification for T17 (docs/PLAN.md §8 T17).

These are tester-authored tests, deliberately using different fixtures,
seeds and fixture-builders than tests/examples/test_donchian_atr.py, to
independently re-verify the acceptance criteria rather than merely
re-running the developer's own assertions. Written per
docs/tasks/t_667c1dcb/TEST_HANDOFF.md.
"""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.batch import run_batch
from fxbt.candles import Candles
from fxbt.config import AlgorithmConfig, DataConfig, RangeConfig, RunConfig
from fxbt.engine import backtest
from fxbt.examples.donchian_atr import DonchianAtr
from fxbt.indicators import atr as atr_fn
from fxbt.signals import Signals
from fxbt.synthetic import synthetic_candles
from fxbt.testing import assert_no_lookahead
from fxbt.timeutil import parse_utc


def _build_candles(close: list[float], volume: list[float], granularity: str = "H1") -> Candles:
    """A tester-independent OHLC builder (wider padding than the dev's)."""
    close_arr = np.asarray(close, dtype=np.float64)
    n = len(close_arr)
    open_ = np.empty_like(close_arr)
    open_[0] = close_arr[0]
    open_[1:] = close_arr[:-1]
    high = np.maximum(open_, close_arr) + 0.5
    low = np.minimum(open_, close_arr) - 0.5
    time = np.datetime64("2023-06-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(
        1, "h"
    )
    return Candles(
        time=time,
        open=open_,
        high=high,
        low=low,
        close=close_arr,
        volume=np.asarray(volume, dtype=np.int64),
        instrument="GBP_USD",
        granularity=granularity,
    )


# ---------------------------------------------------------------------------
# Owner's volume requirement: independently re-derived fixture.
# ---------------------------------------------------------------------------


def test_identical_ohlc_high_vs_low_volume_signal_differs() -> None:
    """Two separate candle series with identical close path, differing
    only in the breakout candle's volume, must produce different
    actions at the breakout index."""
    close = [20.0, 20.0, 20.0, 20.0, 25.0, 20.0, 20.0, 20.0]
    high_vol = [50] * len(close)
    high_vol[4] = 400  # far above the 50-baseline 3-candle sma
    low_vol = [50] * len(close)
    low_vol[4] = 40  # below the baseline

    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.0)

    sig_hi = algo.signals(_build_candles(close, high_vol))
    sig_lo = algo.signals(_build_candles(close, low_vol))

    assert sig_hi.action[4] == Signals.LONG
    assert sig_lo.action[4] != Signals.LONG
    assert sig_lo.action[4] != Signals.SHORT


def test_volume_factor_above_spike_ratio_removes_signal_independent() -> None:
    close = [20.0, 20.0, 20.0, 20.0, 25.0, 20.0, 20.0, 20.0]
    volume = [50] * len(close)
    volume[4] = 400  # 8x the baseline

    confirmed = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.0)
    too_strict = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=20.0)

    candles = _build_candles(close, volume)
    assert confirmed.signals(candles).action[4] == Signals.LONG
    sig_strict = too_strict.signals(candles)
    assert sig_strict.action[4] != Signals.LONG
    assert sig_strict.action[4] != Signals.SHORT


def test_volume_factor_knob_changes_trade_count_via_run_batch(tmp_path) -> None:
    """End-to-end, via the real run_batch API (not the direct signals()
    call the developer's suite leans on): raising volume_factor on the
    same synthetic data must not increase, and in this configuration
    strictly decreases, the number of trades taken."""

    def _run(volume_factor: float, out_name: str) -> int:
        config = RunConfig(
            name=None,
            data=DataConfig(source="synthetic", seed=4),
            cache_dir=str(tmp_path / "cache"),
            algos_dir=str(tmp_path / "algos"),
            out_dir=str(tmp_path / "out"),
            workers=1,
            spread_pips=0.0,
            algorithms=(
                AlgorithmConfig(name="donchian_atr", params={"volume_factor": volume_factor}),
            ),
            instruments=("EUR_USD",),
            granularities=("H1",),
            ranges=(RangeConfig(start=parse_utc("2024-01-01"), end=parse_utc("2024-04-01")),),
        )
        result = run_batch(config, tmp_path / out_name)
        assert result.had_error is False
        return int(result.rows[0]["trades"])

    trades_lenient = _run(1.0, "lenient")
    trades_strict = _run(8.0, "strict")
    assert trades_lenient > 0
    assert trades_strict <= trades_lenient
    assert trades_strict < trades_lenient


# ---------------------------------------------------------------------------
# Size: bounds, ATR scaling, expanding-mean (no-lookahead), and report math.
# ---------------------------------------------------------------------------


def test_sizes_stay_within_clip_bounds_on_independent_synthetic_data() -> None:
    candles = synthetic_candles(2500, start="2023-06-01", granularity="M15", seed=42)
    algo = DonchianAtr(min_size=0.4, max_size=2.5)
    signals = algo.signals(candles)
    finite = np.isfinite(signals.size)
    assert finite.sum() > 0
    assert np.all(signals.size[finite] >= 0.4 - 1e-9)
    assert np.all(signals.size[finite] <= 2.5 + 1e-9)


def test_higher_atr_gives_smaller_size_independent_fixture() -> None:
    n = 16
    close = np.full(n, 50.0)
    open_ = close.copy()
    high = close.copy()
    low = close.copy()
    high[:8] += 0.05
    low[:8] -= 0.05
    high[8:] += 3.0
    low[8:] -= 3.0
    time = np.datetime64("2023-06-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(
        1, "h"
    )
    candles = Candles(
        time=time,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=np.full(n, 50, dtype=np.int64),
        instrument="GBP_USD",
        granularity="H1",
    )
    algo = DonchianAtr(period=2, atr_period=2, volume_period=2)
    signals = algo.signals(candles)
    calm_size = signals.size[3]
    volatile_size = signals.size[12]
    assert np.isfinite(calm_size) and np.isfinite(volatile_size)
    assert calm_size > volatile_size


def test_target_atr_none_uses_expanding_mean_independent_check() -> None:
    """Independently cross-checks the expanding-mean target against a
    manual cumulative-average computation (not calling any internal
    helper of the algorithm), on a fixture distinct from the
    developer's."""
    n = 14
    close = np.full(n, 50.0)
    open_ = close.copy()
    high = close.copy()
    low = close.copy()
    high[:7] += 0.02
    low[:7] -= 0.02
    high[7:] += 4.0
    low[7:] -= 4.0
    time = np.datetime64("2023-06-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(
        1, "h"
    )
    candles = Candles(
        time=time,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=np.full(n, 50, dtype=np.int64),
        instrument="GBP_USD",
        granularity="H1",
    )
    algo = DonchianAtr(period=2, atr_period=2, volume_period=2)
    atr_vals = atr_fn(high, low, close, 2)

    # Manual expanding mean, independent of the algorithm's internals.
    manual_expanding_mean = np.full(n, np.nan)
    running_sum = 0.0
    running_count = 0
    for i in range(n):
        if np.isfinite(atr_vals[i]):
            running_sum += atr_vals[i]
            running_count += 1
        if running_count > 0:
            manual_expanding_mean[i] = running_sum / running_count

    signals = algo.signals(candles)
    idx = 4  # still in the calm region, before the ATR spike
    expected_raw = manual_expanding_mean[idx] / atr_vals[idx]
    expected_size = float(np.clip(expected_raw, algo.min_size, algo.max_size))
    assert float(signals.size[idx]) == pytest.approx(expected_size)

    # And at the same index, a naive full-series mean would give a
    # materially different (larger) target, because it is polluted by
    # the future ATR spike -- confirming the algorithm does NOT do that.
    full_series_mean = float(np.nanmean(atr_vals))
    assert full_series_mean > manual_expanding_mean[idx] * 1.5
    full_series_size = float(
        np.clip(full_series_mean / atr_vals[idx], algo.min_size, algo.max_size)
    )
    assert float(signals.size[idx]) != pytest.approx(full_series_size)


def test_gross_pips_equals_pips_times_size_independent_seed() -> None:
    candles = synthetic_candles(4000, start="2023-06-01", granularity="M5", seed=99)
    algo = DonchianAtr()
    result = backtest(algo, candles, spread_pips=0.2)
    trades = result.trades
    assert len(trades) > 0
    assert np.allclose(trades.gross_pips, trades.pips * trades.size)
    # Also confirm sizes other than exactly 1.0 occur (owner AC).
    assert any(abs(s - 1.0) > 1e-6 for s in trades.size)


# ---------------------------------------------------------------------------
# No-lookahead, warm-up, and parameter validation (independent spot checks).
# ---------------------------------------------------------------------------


def test_no_lookahead_on_independent_synthetic_series() -> None:
    candles = synthetic_candles(1800, start="2023-06-01", granularity="M30", seed=17)
    algo = DonchianAtr(volume_factor=0.8)
    assert_no_lookahead(algo, candles)


def test_no_nan_sizes_at_any_entry_independent_series() -> None:
    candles = synthetic_candles(2600, start="2023-06-01", granularity="M5", seed=55)
    algo = DonchianAtr()
    signals = algo.signals(candles)
    entries = (signals.action == Signals.LONG) | (signals.action == Signals.SHORT)
    assert entries.any()
    assert np.all(np.isfinite(signals.size[entries]))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"period": True},
        {"atr_period": 0},
        {"volume_period": -3},
        {"min_size": 5.0, "max_size": 1.0},
        {"volume_factor": 0.0},
        {"volume_factor": float("nan")},
        {"target_atr": -2.0},
        {"max_size": float("inf")},
    ],
)
def test_param_validation_rejects_bad_inputs(kwargs: dict) -> None:
    with pytest.raises((TypeError, ValueError)):
        DonchianAtr(**kwargs)


def test_e2e_run_batch_independent_params_gives_non_empty_report(tmp_path) -> None:
    config = RunConfig(
        name=None,
        data=DataConfig(source="synthetic", seed=123),
        cache_dir=str(tmp_path / "cache"),
        algos_dir=str(tmp_path / "algos"),
        out_dir=str(tmp_path / "out"),
        workers=1,
        spread_pips=0.1,
        algorithms=(
            AlgorithmConfig(name="donchian_atr", params={"period": 15, "volume_factor": 0.9}),
        ),
        instruments=("GBP_USD",),
        granularities=("M15",),
        ranges=(RangeConfig(start=parse_utc("2024-02-01"), end=parse_utc("2024-05-01")),),
    )
    out = tmp_path / "e2e_batch"
    result = run_batch(config, out)
    assert result.had_error is False
    row = result.rows[0]
    assert row["status"] == "ok"
    assert row["trades"] >= 1

    run_dir = out / "runs" / row["run_id"]
    for name in ("run.json", "trades.csv", "equity.csv", "report.html"):
        assert (run_dir / name).exists()
    trades_text = (run_dir / "trades.csv").read_text(encoding="utf-8")
    assert len(trades_text.strip().splitlines()) > 1
