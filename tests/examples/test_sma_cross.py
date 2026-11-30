"""Tests for fxbt.examples.sma_cross: Example 1, SMA crossover (docs/PLAN.md §8 T7)."""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.algorithm import compute_signals
from fxbt.candles import Candles
from fxbt.engine import backtest, backtest_signals
from fxbt.examples.sma_cross import SmaCross
from fxbt.signals import Signals
from fxbt.synthetic import synthetic_candles
from fxbt.testing import assert_no_lookahead

# ---------------------------------------------------------------------------
# Hand-built fixture.
#
# close values chosen (and independently verified with a naive, non-numpy
# SMA loop) so that with fast=2, slow=3 there are exactly three crossovers:
#   cross_above (LONG)  at index 3
#   cross_below (SHORT) at index 7
#   cross_above (LONG)  at index 11
# Everywhere else is NONE. See docs/tasks/<card>/TEST_HANDOFF.md for the
# full by-hand trace of fast/slow at each index.
# ---------------------------------------------------------------------------
_CLOSE = [10.0, 10.0, 10.0, 13.0, 16.0, 16.0, 16.0, 10.0, 7.0, 7.0, 7.0, 13.0, 19.0, 19.0, 19.0]
_EXPECTED_ACTION = {3: Signals.LONG, 7: Signals.SHORT, 11: Signals.LONG}


def _candles_from_close(close: list[float], instrument: str = "EUR_USD") -> Candles:
    """Build a valid Candles series whose `close` is exactly `close`.

    `open[i] = close[i-1]` (open[0] = close[0]); high/low are padded
    symmetrically around whichever of open/close is more extreme, so the
    OHLC invariants hold regardless of how big the close-to-close jump is.
    """
    close_arr = np.asarray(close, dtype=np.float64)
    open_ = np.empty_like(close_arr)
    open_[0] = close_arr[0]
    open_[1:] = close_arr[:-1]
    hi = np.maximum(open_, close_arr) + 0.5
    lo = np.minimum(open_, close_arr) - 0.5
    n = len(close_arr)
    time = np.datetime64("2024-01-01T00:00:00", "s") + np.arange(n, dtype="int64") * np.timedelta64(
        1, "h"
    )
    volume = np.full(n, 100, dtype=np.int64)
    return Candles(
        time=time,
        open=open_,
        high=hi,
        low=lo,
        close=close_arr,
        volume=volume,
        instrument=instrument,
        granularity="H1",
    )


def _expected_action_array(n: int) -> np.ndarray:
    action = np.full(n, Signals.NONE, dtype=np.int8)
    for idx, act in _EXPECTED_ACTION.items():
        action[idx] = act
    return action


# ---------------------------------------------------------------------------
# Construction / parameter validation.
# ---------------------------------------------------------------------------


def test_defaults_are_fast_10_slow_30() -> None:
    algo = SmaCross()
    assert algo.fast == 10
    assert algo.slow == 30
    assert algo.name == "sma_cross"


def test_custom_params_are_stored() -> None:
    algo = SmaCross(fast=2, slow=3)
    assert algo.fast == 2
    assert algo.slow == 3


@pytest.mark.parametrize(
    ("fast", "slow"),
    [
        (30, 10),  # fast > slow
        (10, 10),  # fast == slow
    ],
)
def test_fast_not_less_than_slow_raises(fast: int, slow: int) -> None:
    with pytest.raises(ValueError, match="fast must be < slow"):
        SmaCross(fast=fast, slow=slow)


@pytest.mark.parametrize("bad", [0, -1])
def test_non_positive_window_raises(bad: int) -> None:
    with pytest.raises(ValueError):
        SmaCross(fast=bad, slow=30)
    with pytest.raises(ValueError):
        SmaCross(fast=10, slow=bad)


@pytest.mark.parametrize("bad", [True, False])
def test_bool_param_raises_type_error(bad: bool) -> None:
    with pytest.raises(TypeError):
        SmaCross(fast=bad, slow=30)
    with pytest.raises(TypeError):
        SmaCross(fast=10, slow=bad)


def test_float_param_raises_type_error() -> None:
    with pytest.raises(TypeError):
        SmaCross(fast=10.5, slow=30)
    with pytest.raises(TypeError):
        SmaCross(fast=10, slow=30.0)


def test_non_int_param_raises_type_error() -> None:
    with pytest.raises(TypeError):
        SmaCross(fast="10", slow=30)


# ---------------------------------------------------------------------------
# Signal correctness on the hand-built series.
# ---------------------------------------------------------------------------


def test_signals_at_known_crossover_indices() -> None:
    candles = _candles_from_close(_CLOSE)
    algo = SmaCross(fast=2, slow=3)
    signals = algo.signals(candles)

    expected = _expected_action_array(len(_CLOSE))
    assert np.array_equal(
        signals.action, expected
    ), f"action mismatch: got {signals.action.tolist()}, expected {expected.tolist()}"
    # Guards against a mutant that swaps the entry directions (long<->short)
    # even where *an* entry is right but its sign is wrong.
    assert signals.action[3] == Signals.LONG
    assert signals.action[7] == Signals.SHORT
    assert signals.action[11] == Signals.LONG
    # Every entry uses size 1.0 (SPEC: "multiplier 1" for this example).
    for idx in _EXPECTED_ACTION:
        assert signals.size[idx] == pytest.approx(1.0)


def test_compute_signals_matches_direct_call() -> None:
    candles = _candles_from_close(_CLOSE)
    algo = SmaCross(fast=2, slow=3)
    via_direct = algo.signals(candles)
    via_compute = compute_signals(algo, candles)
    assert np.array_equal(via_direct.action, via_compute.action)
    assert np.array_equal(via_direct.size, via_compute.size)


def test_wrong_windows_give_different_crossovers() -> None:
    """A mutant that swaps which param feeds the fast/slow SMA, or uses the
    wrong window, must fail this: fast=3, slow=2 (which is rejected by
    validation) aside, simply using different windows than (2, 3) on this
    exact series moves the crossover indices, so a hardcoded index check
    like the one above catches an off-by-one or swapped-window mutant.
    """
    candles = _candles_from_close(_CLOSE)
    algo = SmaCross(fast=3, slow=4)
    signals = algo.signals(candles)
    # With different windows the crossover pattern must not equal the
    # fast=2/slow=3 pattern exactly (different warm-up length alone
    # shifts things), proving the windows actually matter to the output.
    assert not np.array_equal(signals.action, _expected_action_array(len(_CLOSE)))


# ---------------------------------------------------------------------------
# Fill rule: a signal at i fills at open[i+1], never at open[i] (§3.5).
# ---------------------------------------------------------------------------


def test_fill_happens_at_next_open_not_same_candle() -> None:
    candles = _candles_from_close(_CLOSE)
    algo = SmaCross(fast=2, slow=3)
    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert len(trades) >= 1

    first = trades.entry_index[0]
    assert first == 4  # signal at index 3 -> fill at open[4]
    assert trades.entry_price[0] == pytest.approx(candles.open[4])
    # The obvious "fill at same candle" mutant would set this instead;
    # make sure it is actually different from the signal candle's open.
    assert trades.entry_price[0] != pytest.approx(candles.open[3])


def test_produces_both_long_and_short_trades_on_hand_built_series() -> None:
    candles = _candles_from_close(_CLOSE)
    algo = SmaCross(fast=2, slow=3)
    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert Signals.LONG in trades.direction
    assert Signals.SHORT in trades.direction
    # Direction order must match the entry order: LONG first (idx3),
    # then SHORT (idx7 -> reversal), then LONG again (idx11).
    assert list(trades.direction) == [Signals.LONG, Signals.SHORT, Signals.LONG]


# ---------------------------------------------------------------------------
# NaN warm-up: no signals before both SMAs are defined.
# ---------------------------------------------------------------------------


def test_no_signals_during_warmup() -> None:
    # slow=30 needs 30 closes before it is defined at all; with only 20
    # candles neither SMA ever has a non-NaN value at the same index as
    # the other being defined long enough to cross, so there must be no
    # signals whatsoever.
    candles = synthetic_candles(20, start="2024-01-01", granularity="H1", seed=1)
    algo = SmaCross()  # fast=10, slow=30
    signals = algo.signals(candles)
    assert np.all(signals.action == Signals.NONE)


def test_no_signal_before_slow_window_warms_up_small_case() -> None:
    algo = SmaCross(fast=2, slow=3)
    candles = _candles_from_close(_CLOSE[:3])  # only 3 candles: slow SMA defined once, at idx 2
    signals = algo.signals(candles)
    # idx 2 is the first index where both SMAs could be defined, but there
    # is no i-1 with both defined (idx 1's slow SMA is NaN), so no crossing
    # is possible yet.
    assert np.all(signals.action == Signals.NONE)


# ---------------------------------------------------------------------------
# Synthetic data: both directions occur; no lookahead.
# ---------------------------------------------------------------------------


def test_both_directions_on_synthetic_data() -> None:
    candles = synthetic_candles(2000, start="2024-01-01", granularity="M1", seed=7)
    algo = SmaCross()  # default fast=10, slow=30
    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert len(trades) > 0
    assert Signals.LONG in trades.direction
    assert Signals.SHORT in trades.direction


def test_assert_no_lookahead_passes_on_synthetic_data() -> None:
    candles = synthetic_candles(500, start="2024-01-01", granularity="M1", seed=3)
    algo = SmaCross()
    assert_no_lookahead(algo, candles)


def test_assert_no_lookahead_passes_on_hand_built_series() -> None:
    candles = _candles_from_close(_CLOSE)
    algo = SmaCross(fast=2, slow=3)
    assert_no_lookahead(algo, candles)


def test_signals_length_matches_candles() -> None:
    candles = synthetic_candles(123, start="2024-01-01", granularity="H1", seed=5)
    algo = SmaCross()
    signals = algo.signals(candles)
    assert len(signals) == len(candles)


def test_backtest_signals_runs_without_python_loop_dependency() -> None:
    # Smoke-check that the full pipeline (signals -> backtest_signals)
    # works end to end for the example, independent of `backtest()`'s own
    # wiring.
    candles = _candles_from_close(_CLOSE)
    algo = SmaCross(fast=2, slow=3)
    signals = algo.signals(candles)
    result = backtest_signals(signals, candles, spread_pips=0.0)
    assert len(result.trades) >= 1
