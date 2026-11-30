"""Tests for fxbt.examples.donchian_atr: Example 3, Donchian breakout with
ATR-scaled size and volume confirmation (docs/PLAN.md §8 T17).

This is the owner's required volume example: several tests below prove
that identical price action gives a different signal depending only on
volume, and that `volume_factor` controls that threshold.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from fxbt.algorithm import compute_signals
from fxbt.candles import Candles
from fxbt.discovery import discover
from fxbt.engine import backtest
from fxbt.examples.donchian_atr import DonchianAtr
from fxbt.indicators import atr as atr_fn
from fxbt.indicators import rolling_max_prev, rolling_min_prev, sma
from fxbt.signals import Signals
from fxbt.synthetic import synthetic_candles
from fxbt.testing import assert_no_lookahead

# ---------------------------------------------------------------------------
# Fixture helpers.
# ---------------------------------------------------------------------------


def _candles(
    close: list[float],
    volume: list[int] | None = None,
    *,
    pad: float = 0.2,
    instrument: str = "EUR_USD",
) -> Candles:
    """Build a valid Candles series with the given `close` (and `volume`).

    `open[i] = close[i-1]` (open[0] = close[0]); high/low are padded
    symmetrically by `pad` around whichever of open/close is more
    extreme, so the OHLC invariants hold regardless of how big the
    close-to-close jump is.
    """
    close_arr = np.asarray(close, dtype=np.float64)
    n = len(close_arr)
    open_ = np.empty_like(close_arr)
    open_[0] = close_arr[0]
    open_[1:] = close_arr[:-1]
    high = np.maximum(open_, close_arr) + pad
    low = np.minimum(open_, close_arr) - pad
    time = np.datetime64("2024-01-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(
        1, "h"
    )
    if volume is None:
        volume_arr = np.full(n, 100, dtype=np.int64)
    else:
        volume_arr = np.asarray(volume, dtype=np.int64)
    return Candles(
        time=time,
        open=open_,
        high=high,
        low=low,
        close=close_arr,
        volume=volume_arr,
        instrument=instrument,
        granularity="H1",
    )


# ---------------------------------------------------------------------------
# Construction / parameter validation.
# ---------------------------------------------------------------------------


def test_defaults() -> None:
    algo = DonchianAtr()
    assert algo.period == 20
    assert algo.atr_period == 14
    assert algo.target_atr is None
    assert algo.min_size == 0.25
    assert algo.max_size == 3.0
    assert algo.volume_period == 20
    assert algo.volume_factor == 1.0
    assert algo.name == "donchian_atr"


def test_custom_params_are_stored() -> None:
    algo = DonchianAtr(
        period=10,
        atr_period=5,
        target_atr=0.002,
        min_size=0.5,
        max_size=2.0,
        volume_period=8,
        volume_factor=1.5,
    )
    assert algo.period == 10
    assert algo.atr_period == 5
    assert algo.target_atr == pytest.approx(0.002)
    assert algo.min_size == pytest.approx(0.5)
    assert algo.max_size == pytest.approx(2.0)
    assert algo.volume_period == 8
    assert algo.volume_factor == pytest.approx(1.5)


@pytest.mark.parametrize("param", ["period", "atr_period", "volume_period"])
@pytest.mark.parametrize("bad", [0, -1])
def test_non_positive_int_window_raises(param: str, bad: int) -> None:
    with pytest.raises(ValueError):
        DonchianAtr(**{param: bad})


@pytest.mark.parametrize("param", ["period", "atr_period", "volume_period"])
@pytest.mark.parametrize("bad", [True, False])
def test_bool_int_param_raises_type_error(param: str, bad: bool) -> None:
    with pytest.raises(TypeError):
        DonchianAtr(**{param: bad})


@pytest.mark.parametrize("param", ["period", "atr_period", "volume_period"])
def test_float_int_param_raises_type_error(param: str) -> None:
    with pytest.raises(TypeError):
        DonchianAtr(**{param: 10.5})


@pytest.mark.parametrize("param", ["period", "atr_period", "volume_period"])
def test_non_int_param_raises_type_error(param: str) -> None:
    with pytest.raises(TypeError):
        DonchianAtr(**{param: "10"})


def test_min_size_greater_than_max_size_raises() -> None:
    with pytest.raises(ValueError, match="min_size must be <= max_size"):
        DonchianAtr(min_size=3.0, max_size=0.25)


@pytest.mark.parametrize("param", ["min_size", "max_size", "volume_factor"])
@pytest.mark.parametrize("bad", [0.0, -1.0])
def test_non_positive_float_param_raises_value_error(param: str, bad: float) -> None:
    with pytest.raises(ValueError):
        DonchianAtr(**{param: bad})


@pytest.mark.parametrize("param", ["min_size", "max_size", "volume_factor", "target_atr"])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_float_param_raises_value_error(param: str, bad: float) -> None:
    with pytest.raises(ValueError):
        DonchianAtr(**{param: bad})


@pytest.mark.parametrize("param", ["min_size", "max_size", "volume_factor"])
@pytest.mark.parametrize("bad", [True, False])
def test_bool_float_param_raises_type_error(param: str, bad: bool) -> None:
    with pytest.raises(TypeError):
        DonchianAtr(**{param: bad})


@pytest.mark.parametrize("param", ["min_size", "max_size", "volume_factor"])
def test_non_numeric_float_param_raises_type_error(param: str) -> None:
    with pytest.raises(TypeError):
        DonchianAtr(**{param: "1.0"})


def test_target_atr_zero_or_negative_raises() -> None:
    with pytest.raises(ValueError):
        DonchianAtr(target_atr=0.0)
    with pytest.raises(ValueError):
        DonchianAtr(target_atr=-1.0)


def test_target_atr_positive_is_accepted() -> None:
    algo = DonchianAtr(target_atr=0.01)
    assert algo.target_atr == pytest.approx(0.01)


# ---------------------------------------------------------------------------
# Owner's required volume tests: identical OHLC, different volume ->
# different signals. This is the core AC for T17.
# ---------------------------------------------------------------------------

# period=3, atr_period=3, volume_period=3: breakout candle at index 4
# (close jumps from a flat 10 to 15, breaking the 3-candle high set by
# indices 1-3). Index 8 repeats the same breakout shape (10 -> 15)
# later, once the engine is flat again, as a second independent probe.
_BREAKOUT_CLOSE = [10.0, 10.0, 10.0, 10.0, 15.0, 10.0, 10.0, 10.0, 15.0, 10.0, 10.0, 10.0]


def _breakout_candles(breakout_volume_idx4: int, breakout_volume_idx8: int) -> Candles:
    volume = [100] * len(_BREAKOUT_CLOSE)
    volume[4] = breakout_volume_idx4
    volume[8] = breakout_volume_idx8
    return _candles(_BREAKOUT_CLOSE, volume)


def test_high_volume_breakout_gives_long_entry() -> None:
    # Baseline volume is 100; the breakout candle's own 3-candle SMA
    # (inclusive of itself) with volume=500 clears volume_factor=1.0.
    candles = _breakout_candles(breakout_volume_idx4=500, breakout_volume_idx8=100)
    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.0)
    signals = algo.signals(candles)
    assert signals.action[4] == Signals.LONG
    assert signals.size[4] > 0


def test_low_volume_breakout_gives_no_signal() -> None:
    """Identical OHLC breakout, but low volume -> no entry at all.

    This directly kills the "volume filter dropped" mutant: without the
    volume check, index 8 (an otherwise-identical breakout to index 4)
    would fire LONG.
    """
    candles = _breakout_candles(breakout_volume_idx4=500, breakout_volume_idx8=50)
    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.0)
    signals = algo.signals(candles)
    assert signals.action[4] == Signals.LONG
    # Same breakout shape at index 8, but low volume: no entry.
    assert signals.action[8] != Signals.LONG
    assert signals.action[8] != Signals.SHORT


def test_raising_volume_factor_above_spike_ratio_removes_the_signal() -> None:
    """The index-4 breakout's volume (500) is 5x the 100-baseline. A
    `volume_factor` set above that spike ratio must remove the entry
    that a lower `volume_factor` (1.0, tested above) produces."""
    candles = _breakout_candles(breakout_volume_idx4=500, breakout_volume_idx8=100)
    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=10.0)
    signals = algo.signals(candles)
    assert signals.action[4] != Signals.LONG
    assert signals.action[4] != Signals.SHORT


def test_short_mirror_volume_confirmation() -> None:
    """The short side uses the identical volume rule as the long side."""
    close = [10.0, 10.0, 10.0, 10.0, 5.0, 10.0, 10.0, 10.0, 5.0, 10.0, 10.0, 10.0]
    volume_hi = [100] * len(close)
    volume_hi[4] = 500
    candles_hi = _candles(close, volume_hi)
    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.0)
    signals_hi = algo.signals(candles_hi)
    assert signals_hi.action[4] == Signals.SHORT

    volume_lo = [100] * len(close)
    volume_lo[4] = 50
    candles_lo = _candles(close, volume_lo)
    signals_lo = algo.signals(candles_lo)
    assert signals_lo.action[4] != Signals.SHORT
    assert signals_lo.action[4] != Signals.LONG


def test_volume_sma_includes_the_breakout_candle_itself() -> None:
    """Kills the "volume compared against the wrong window" mutant.

    The volume average must be the `volume_period`-window *including*
    the breakout candle (`sma`, per docs/PLAN.md §0), not a window of
    the `volume_period` candles strictly *before* it
    (`rolling_mean_prev`-style). Baseline volume is 100 for indices
    0-2 (the window before the breakout) and the breakout candle's own
    volume is 200, with `volume_factor=1.6`:

    - inclusive average (correct): (100 + 100 + 200) / 3 = 133.33;
      threshold = 213.3; 200 < 213.3 -> NO entry.
    - exclusive-of-current average (the mutant): (100 + 100 + 100) / 3
      = 100; threshold = 160; 200 > 160 -> WOULD enter.
    """
    close = [10.0, 10.0, 10.0, 10.0, 10.0, 15.0, 10.0, 10.0, 10.0, 10.0]
    volume = [100] * len(close)
    volume[5] = 200
    candles = _candles(close, volume)
    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.6)
    signals = algo.signals(candles)
    assert signals.action[5] != Signals.LONG
    assert signals.action[5] != Signals.SHORT


# ---------------------------------------------------------------------------
# Exits: midline cross, and reversal on an opposite confirmed breakout.
# ---------------------------------------------------------------------------


def test_long_closes_when_close_falls_below_midline() -> None:
    candles = _breakout_candles(breakout_volume_idx4=500, breakout_volume_idx8=100)
    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.0)
    signals = algo.signals(candles)
    assert signals.action[4] == Signals.LONG
    # Price falls back to 10 at index 5; the midline after the
    # breakout is (15.2 + 9.8) / 2 = 12.5, so close=10 at index 5 is a
    # cross from above to below -> CLOSE.
    assert signals.action[5] == Signals.CLOSE


def test_short_closes_when_close_rises_above_midline() -> None:
    close = [10.0, 10.0, 10.0, 10.0, 5.0, 10.0, 10.0, 10.0, 10.0, 10.0]
    volume = [100] * len(close)
    volume[4] = 500
    candles = _candles(close, volume)
    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.0)
    signals = algo.signals(candles)
    assert signals.action[4] == Signals.SHORT
    assert signals.action[5] == Signals.CLOSE


def test_opposite_confirmed_breakout_reverses() -> None:
    close = [10.0, 10.0, 10.0, 15.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0]
    volume = [100] * len(close)
    volume[3] = 500
    volume[4] = 500
    candles = _candles(close, volume)
    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.0)
    signals = algo.signals(candles)
    assert signals.action[3] == Signals.LONG
    assert signals.action[4] == Signals.SHORT

    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert len(trades) >= 2
    assert trades.exit_reason[0] == "reverse"
    assert trades.direction[0] == Signals.LONG
    assert trades.direction[1] == Signals.SHORT
    # The reversal opens the new trade at the same index/price as the
    # old one's exit (engine §3.5 rule 4).
    assert trades.exit_index[0] == trades.entry_index[1]


def test_exact_midline_touch_does_not_close_long_against_plan() -> None:
    """R2(a): architect's hand-built exact-touch repro (PR #19 correction 1).

    period=atr_period=volume_period=3, volume_factor=0.5, close =
    [1.0, 1.1, 1.0, 1.2, 1.1, 1.1, 1.2, 1.25, 1.3], high=low=close.
    Midline = [nan, nan, nan, 1.05, 1.1, 1.1, 1.15, 1.15, 1.175]. A
    long opens at index 3; close sits exactly on the midline at index
    4 (1.1 == 1.1) and index 5 (1.1 == 1.1), then rises to 1.2 at
    index 6. The direction-naive merged exit (`cross_below | cross_above`)
    treats the touch-then-rise as a `cross_above` and incorrectly
    closes the long at index 6, even though that candle moves in the
    long's favour. Gating by `last_dir` (R1) must not fire a CLOSE
    there: the long is held to the end of the series.
    """
    close = np.array([1.0, 1.1, 1.0, 1.2, 1.1, 1.1, 1.2, 1.25, 1.3])
    candles = _exact_candles(close)
    algo = DonchianAtr(period=3, atr_period=1, volume_period=1, volume_factor=0.5)
    signals = algo.signals(candles)

    assert signals.action[3] == Signals.LONG
    assert signals.action[6] != Signals.CLOSE
    # No CLOSE at all after the entry: the long is held to the end.
    assert Signals.CLOSE not in signals.action[4:]

    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert len(trades) >= 1
    assert trades.direction[0] == Signals.LONG
    assert trades.exit_reason[0] == "end_of_data"


def test_exact_midline_touch_does_not_close_short_against_plan() -> None:
    """R2(a) mirrored: the short-side analogue of the test above."""
    close = -np.array([1.0, 1.1, 1.0, 1.2, 1.1, 1.1, 1.2, 1.25, 1.3])
    candles = _exact_candles(close)
    algo = DonchianAtr(period=3, atr_period=1, volume_period=1, volume_factor=0.5)
    signals = algo.signals(candles)

    assert signals.action[3] == Signals.SHORT
    assert signals.action[6] != Signals.CLOSE
    assert Signals.CLOSE not in signals.action[4:]

    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert len(trades) >= 1
    assert trades.direction[0] == Signals.SHORT
    assert trades.exit_reason[0] == "end_of_data"


def _exact_candles(close: np.ndarray) -> Candles:
    """Hand-built series with high == low == close exactly (architect repro)."""
    n = len(close)
    time = np.datetime64("2024-01-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(
        1, "h"
    )
    volume = np.ones(n, dtype=np.float64)
    return Candles(
        time=time,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=volume,
        instrument="EUR_USD",
        granularity="H1",
    )


def _round_candles(candles: Candles, decimals: int) -> Candles:
    """Round OHLC to `decimals` places (an instrument price grid), while
    keeping the low <= min(open, close) <= max(open, close) <= high
    invariant that `Candles.__post_init__` enforces."""
    open_ = np.round(candles.open, decimals)
    high = np.round(candles.high, decimals)
    low = np.round(candles.low, decimals)
    close = np.round(candles.close, decimals)
    low = np.minimum(low, np.minimum(open_, close))
    high = np.maximum(high, np.maximum(open_, close))
    return Candles(
        time=candles.time,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=candles.volume,
        instrument=candles.instrument,
        granularity=candles.granularity,
    )


def _position_from_action(action: np.ndarray) -> np.ndarray:
    """Position held *after* each candle, derived from `action` alone:
    LONG/SHORT set the position, CLOSE clears it (a no-op while already
    flat), NONE leaves it unchanged."""
    pos = np.zeros(len(action), dtype=np.int64)
    current = 0
    for i, a in enumerate(action):
        if a == Signals.LONG:
            current = 1
        elif a == Signals.SHORT:
            current = -1
        elif a == Signals.CLOSE:
            current = 0
        pos[i] = current
    return pos


def _plan_rule_reference_position(candles: Candles, algo: DonchianAtr) -> tuple[np.ndarray, bool]:
    """Position-aware loop reference of docs/PLAN.md's T17 exit rule,
    independent of `DonchianAtr.signals`'s vectorized implementation.

    Returns `(position, touched_while_open)`, where `touched_while_open`
    is True iff at least one candle had `close[i] == mid[i]` exactly
    while a position was already open going into that candle -- the
    case R1 exists to handle correctly.
    """
    high, low, close = candles.high, candles.low, candles.close
    volume = np.asarray(candles.volume, dtype=np.float64)

    upper = rolling_max_prev(high, algo.period)
    lower = rolling_min_prev(low, algo.period)
    mid = (upper + lower) / 2.0

    atr_vals = atr_fn(high, low, close, algo.atr_period)
    size = algo._size_array(atr_vals)
    size_ready = np.isfinite(size)

    volume_avg = sma(volume, algo.volume_period)
    volume_confirmed = (
        np.isfinite(volume_avg) & np.isfinite(volume) & (volume > algo.volume_factor * volume_avg)
    )
    breakout_long = np.isfinite(close) & np.isfinite(upper) & (close > upper)
    breakout_short = np.isfinite(close) & np.isfinite(lower) & (close < lower)
    long_entry = breakout_long & volume_confirmed & size_ready
    short_entry = breakout_short & volume_confirmed & size_ready

    n = len(close)
    position = np.zeros(n, dtype=np.int64)
    touched_while_open = False
    pos = 0
    for i in range(n):
        pre_pos = pos
        if long_entry[i]:
            # Entry beats exit on the same index (§3.4); an opposite
            # confirmed breakout also reverses an open position.
            pos = 1
        elif short_entry[i]:
            pos = -1
        elif pos == 1 and close[i] < mid[i]:
            # PLAN T17: a long closes when close falls below the midline.
            pos = 0
        elif pos == -1 and close[i] > mid[i]:
            # PLAN T17: a short closes when close rises above the midline.
            pos = 0
        position[i] = pos
        if pre_pos != 0 and np.isfinite(mid[i]) and close[i] == mid[i]:
            touched_while_open = True
    return position, touched_while_open


@pytest.mark.parametrize("seed", [2, 3, 5, 6, 8])
def test_position_series_matches_plan_rule_on_grid_rounded_data(seed: int) -> None:
    """R2(b): grid-rounded property test.

    Round 5000 M5 synthetic candles to 5 dp (the OANDA price grid) so
    `close == mid` ties occur with real frequency, then assert that the
    position series derived from `signals().action` matches a
    position-aware loop reference of the PLAN rule exactly. The test
    also asserts that an exact touch while a position is open actually
    happens, so it cannot pass vacuously (without ever exercising R1).
    """
    candles = synthetic_candles(5000, start="2024-01-01", granularity="M5", seed=seed)
    candles = _round_candles(candles, 5)
    algo = DonchianAtr()
    signals = algo.signals(candles)

    actual_position = _position_from_action(signals.action)
    reference_position, touched_while_open = _plan_rule_reference_position(candles, algo)

    assert touched_while_open, (
        f"seed={seed}: expected at least one exact close==mid touch while a "
        "position was open; the test would pass vacuously otherwise"
    )
    np.testing.assert_array_equal(actual_position, reference_position)


# ---------------------------------------------------------------------------
# Fill rule: a signal at i fills at open[i+1] (same-candle-fill mutant).
# ---------------------------------------------------------------------------


def test_fill_happens_at_next_open_not_same_candle() -> None:
    candles = _breakout_candles(breakout_volume_idx4=500, breakout_volume_idx8=100)
    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.0)
    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert len(trades) >= 1
    assert trades.entry_index[0] == 5  # signal at index 4 -> fill at open[5]
    assert trades.entry_price[0] == pytest.approx(candles.open[5])
    assert trades.entry_price[0] != pytest.approx(candles.open[4])


# ---------------------------------------------------------------------------
# Size: clip bounds, higher-ATR -> smaller size, and the full-series-mean
# (lookahead) mutant.
# ---------------------------------------------------------------------------


def test_size_clip_bounds_are_respected_and_not_swapped() -> None:
    """Kills the "clip bounds swapped" mutant: `clip(raw, min, max)`
    with min and max reversed would give the wrong saturation value.
    """
    n = 8
    close = np.full(n, 10.0)
    open_ = close.copy()
    high = close.copy()
    low = close.copy()
    high[:4] += 0.01
    low[:4] -= 0.01
    high[4:] += 10.0
    low[4:] -= 10.0
    time = np.datetime64("2024-01-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(
        1, "h"
    )
    volume = np.full(n, 100, dtype=np.int64)
    candles = Candles(
        time=time,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
        instrument="EUR_USD",
        granularity="H1",
    )
    algo = DonchianAtr(
        period=2, atr_period=2, target_atr=1.0, min_size=0.25, max_size=3.0, volume_period=2
    )
    signals = algo.signals(candles)
    # Tiny ATR region (indices 1-3): raw = 1.0 / tiny -> huge -> clipped to max.
    assert signals.size[1] == pytest.approx(3.0)
    assert signals.size[2] == pytest.approx(3.0)
    assert signals.size[3] == pytest.approx(3.0)
    # Huge ATR region (indices 4-7): raw = 1.0 / huge -> tiny -> clipped to min.
    assert signals.size[4] == pytest.approx(0.25)
    assert signals.size[5] == pytest.approx(0.25)


def test_size_within_min_max_bounds_on_synthetic_data() -> None:
    candles = synthetic_candles(3000, start="2024-01-01", granularity="M5", seed=11)
    algo = DonchianAtr(min_size=0.25, max_size=3.0)
    signals = algo.signals(candles)
    finite = np.isfinite(signals.size)
    assert finite.any()
    assert np.all(signals.size[finite] >= 0.25 - 1e-12)
    assert np.all(signals.size[finite] <= 3.0 + 1e-12)


def test_higher_atr_region_gives_smaller_size_than_lower_atr_region() -> None:
    n = 20
    close = np.full(n, 10.0)
    open_ = close.copy()
    high = close.copy()
    low = close.copy()
    high[:10] += 0.01
    low[:10] -= 0.01
    high[10:] += 5.0
    low[10:] -= 5.0
    time = np.datetime64("2024-01-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(
        1, "h"
    )
    volume = np.full(n, 100, dtype=np.int64)
    candles = Candles(
        time=time,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
        instrument="EUR_USD",
        granularity="H1",
    )
    algo = DonchianAtr(period=2, atr_period=2, volume_period=2)
    signals = algo.signals(candles)
    low_atr_size = signals.size[3]
    high_atr_size = signals.size[15]
    assert np.isfinite(low_atr_size) and np.isfinite(high_atr_size)
    assert low_atr_size > high_atr_size


def test_target_atr_none_uses_expanding_mean_not_full_series_mean() -> None:
    """Kills the "full-series ATR mean (lookahead)" mutant.

    With an early low-ATR region followed by a much later high-ATR
    region, a full-series mean at an early index would be pulled way
    up by the future spike (and clipped to max_size); the correct
    expanding mean at that early index only sees the low-ATR history,
    so the size stays near 1.0, not saturated at max_size.
    """
    n = 20
    close = np.full(n, 10.0)
    open_ = close.copy()
    high = close.copy()
    low = close.copy()
    high[:10] += 0.01
    low[:10] -= 0.01
    high[10:] += 5.0
    low[10:] -= 5.0
    time = np.datetime64("2024-01-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(
        1, "h"
    )
    volume = np.full(n, 100, dtype=np.int64)
    candles = Candles(
        time=time,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
        instrument="EUR_USD",
        granularity="H1",
    )
    algo = DonchianAtr(period=2, atr_period=2, volume_period=2)
    atr_vals = atr_fn(high, low, close, 2)
    full_mean_size_at_3 = float(
        np.clip(np.nanmean(atr_vals) / atr_vals[3], algo.min_size, algo.max_size)
    )
    signals = algo.signals(candles)
    actual_size_at_3 = float(signals.size[3])
    # The mutant (full-series mean) would clip to max_size here; the
    # correct expanding mean does not.
    assert full_mean_size_at_3 == pytest.approx(algo.max_size)
    assert actual_size_at_3 == pytest.approx(1.0)
    assert actual_size_at_3 != pytest.approx(full_mean_size_at_3)


def test_sizes_other_than_1_0_appear_on_synthetic_data() -> None:
    candles = synthetic_candles(3000, start="2024-01-01", granularity="M5", seed=11)
    algo = DonchianAtr()
    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert len(trades) > 0
    assert any(abs(size - 1.0) > 1e-6 for size in trades.size)


def test_gross_pips_equals_pips_times_size() -> None:
    candles = synthetic_candles(3000, start="2024-01-01", granularity="M5", seed=11)
    algo = DonchianAtr()
    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert len(trades) > 0
    assert np.allclose(trades.gross_pips, trades.pips * trades.size)


# ---------------------------------------------------------------------------
# NaN warm-up propagation: no signals or sizes before everything (channel,
# ATR, volume) is warmed up.
# ---------------------------------------------------------------------------


def test_no_signals_before_warmup_completes() -> None:
    # period=20 needs 20 candles of history before a breakout is even
    # possible; with only 15 candles, the channel is never defined.
    candles = synthetic_candles(15, start="2024-01-01", granularity="H1", seed=1)
    algo = DonchianAtr()  # period=20, atr_period=14, volume_period=20
    signals = algo.signals(candles)
    assert np.all(signals.action != Signals.LONG)
    assert np.all(signals.action != Signals.SHORT)


def test_no_entries_with_nan_size() -> None:
    candles = synthetic_candles(2000, start="2024-01-01", granularity="M1", seed=7)
    algo = DonchianAtr()
    signals = algo.signals(candles)
    entry_mask = (signals.action == Signals.LONG) | (signals.action == Signals.SHORT)
    assert np.all(np.isfinite(signals.size[entry_mask]))


def test_no_entries_with_nan_size_when_atr_warms_up_slower_than_channel() -> None:
    """N3 (non-blocking): `atr_period > period` is the only case where
    ATR is still warming up (size NaN) after the Donchian channel is
    already defined. Dropping the `& size_ready` gate from `long_entry`/
    `short_entry` survives every other test in this file because they
    all use `atr_period <= period`; this kills that mutant (it raises
    `ValueError: size: non-finite value ... where an entry is set` from
    `Signals.from_masks`, since an entry fires at index 5, inside the
    period=3..atr_period=10 warm-up gap, with a still-NaN size)."""
    candles = synthetic_candles(500, start="2024-01-01", granularity="M5", seed=0)
    algo = DonchianAtr(period=3, atr_period=10, volume_period=3, volume_factor=1.0)
    signals = algo.signals(candles)  # must not raise (from_masks rejects NaN entry sizes)
    entry_mask = (signals.action == Signals.LONG) | (signals.action == Signals.SHORT)
    assert entry_mask.any()
    assert np.all(np.isfinite(signals.size[entry_mask]))
    # The channel (period=3) is ready well before ATR (atr_period=10); at
    # least one early candle in that gap has no entry, confirming the
    # test actually exercises the size_ready gate rather than passing
    # vacuously because the two windows happen to line up.
    assert not entry_mask[:10].any()


def test_volume_is_validated_present_and_finite() -> None:
    """Defensive check: a non-finite volume value raises, even though
    `fxbt.Candles` itself can never carry one (int64 volume cannot be
    NaN/inf) -- this guards any future caller that hands `signals()` a
    duck-typed object instead of a real `Candles`."""
    n = 10
    fake = SimpleNamespace(
        high=np.full(n, 10.2),
        low=np.full(n, 9.8),
        close=np.full(n, 10.0),
        volume=np.full(n, 100.0),
    )
    fake.volume[5] = np.nan
    algo = DonchianAtr(period=2, atr_period=2, volume_period=2)
    with pytest.raises(ValueError, match="volume"):
        algo.signals(fake)


# ---------------------------------------------------------------------------
# No lookahead, including volume and size.
# ---------------------------------------------------------------------------


def test_assert_no_lookahead_passes_on_synthetic_data() -> None:
    candles = synthetic_candles(1500, start="2024-01-01", granularity="M5", seed=3)
    algo = DonchianAtr()
    assert_no_lookahead(algo, candles)


def test_assert_no_lookahead_passes_on_hand_built_series() -> None:
    candles = _breakout_candles(breakout_volume_idx4=500, breakout_volume_idx8=500)
    algo = DonchianAtr(period=3, atr_period=3, volume_period=3, volume_factor=1.0)
    assert_no_lookahead(algo, candles)


def test_compute_signals_matches_direct_call() -> None:
    candles = synthetic_candles(500, start="2024-01-01", granularity="H1", seed=5)
    algo = DonchianAtr()
    via_direct = algo.signals(candles)
    via_compute = compute_signals(algo, candles)
    assert np.array_equal(via_direct.action, via_compute.action)
    assert np.array_equal(via_direct.size, via_compute.size, equal_nan=True)


def test_signals_length_matches_candles() -> None:
    candles = synthetic_candles(321, start="2024-01-01", granularity="H1", seed=9)
    algo = DonchianAtr()
    assert len(algo.signals(candles)) == len(candles)


# ---------------------------------------------------------------------------
# Both directions occur on plain synthetic data.
# ---------------------------------------------------------------------------


def test_both_directions_on_synthetic_data() -> None:
    candles = synthetic_candles(5000, start="2024-01-01", granularity="M1", seed=21)
    algo = DonchianAtr()
    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert len(trades) > 0
    assert Signals.LONG in trades.direction
    assert Signals.SHORT in trades.direction


# ---------------------------------------------------------------------------
# Discovery: `fxbt.discovery.discover()` must list donchian_atr as builtin
# (same mechanism T7's sma_cross uses -- no __init__.py registration edit
# needed, discovery scans the fxbt.examples package's modules directly).
# ---------------------------------------------------------------------------


def test_e2e_run_batch_on_synthetic_data_gives_non_empty_report(tmp_path) -> None:
    """E2E (docs/PLAN.md §8 T17 acceptance): the real `fxbt.batch.run_batch`
    API, synthetic source, 1 instrument x 1 granularity, gives a non-empty
    report with at least one trade."""
    from fxbt.batch import run_batch
    from fxbt.config import AlgorithmConfig, DataConfig, RangeConfig, RunConfig
    from fxbt.timeutil import parse_utc

    config = RunConfig(
        name=None,
        data=DataConfig(source="synthetic", seed=0),
        cache_dir=str(tmp_path / "cache"),
        algos_dir=str(tmp_path / "algos"),
        out_dir=str(tmp_path / "out"),
        workers=1,
        spread_pips=0.0,
        algorithms=(AlgorithmConfig(name="donchian_atr", params={}),),
        instruments=("EUR_USD",),
        granularities=("M5",),
        ranges=(RangeConfig(start=parse_utc("2024-01-01"), end=parse_utc("2024-04-01")),),
    )
    out = tmp_path / "batch"
    result = run_batch(config, out)

    assert result.had_error is False
    assert len(result.rows) == 1
    row = result.rows[0]
    assert row["status"] == "ok"
    assert row["trades"] >= 1

    run_dir = out / "runs" / row["run_id"]
    for name in ("run.json", "trades.csv", "equity.csv", "report.html"):
        assert (run_dir / name).exists(), f"{run_dir}/{name} missing"
    trades_text = (run_dir / "trades.csv").read_text(encoding="utf-8")
    assert len(trades_text.strip().splitlines()) > 1  # header + at least one trade row


def test_discovered_as_builtin_with_expected_defaults() -> None:
    registry = discover(None)
    assert "donchian_atr" in registry
    info = registry["donchian_atr"]
    assert info.source == "builtin"
    assert info.params == {
        "period": 20,
        "atr_period": 14,
        "target_atr": None,
        "min_size": 0.25,
        "max_size": 3.0,
        "volume_period": 20,
        "volume_factor": 1.0,
    }
