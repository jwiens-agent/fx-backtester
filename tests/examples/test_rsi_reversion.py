"""Tests for fxbt.examples.rsi_reversion: Example 2, RSI mean reversion
(docs/PLAN.md §8 T16).
"""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.algorithm import compute_signals
from fxbt.candles import Candles
from fxbt.engine import backtest, backtest_signals
from fxbt.examples.rsi_reversion import RsiReversion
from fxbt.signals import Signals
from fxbt.synthetic import synthetic_candles
from fxbt.testing import assert_no_lookahead

# ---------------------------------------------------------------------------
# Hand-built fixture.
#
# close values and RSI(period=2) chosen and independently verified with a
# plain-Python Wilder-RSI reference loop (not `fxbt.indicators.rsi` itself),
# so this test does not merely check the implementation against itself. The
# resulting RSI series (oversold=30, overbought=70, midline=50) is:
#
#   idx:   0    1    2     3    4    5    6      7      8      9
#   close: 100  100  100   96   92   88   92     98     104    112
#   rsi:   nan  nan  50.0  0.0  0.0  0.0  53.33  82.05  91.95  96.74
#
#   idx:   10     11     12     13     14     15     16
#   close: 120    112    104    96     140    20     20
#   rsi:   98.51  47.20  23.12  11.44  86.49  15.38  15.38
#
# (the trailing idx16 candle exists only so idx15's signal is not on the
# last candle -- a signal on the last candle never fills, docs/PLAN.md
# §3.5 -- it adds no RSI crossing of its own, since 15.38 -> 15.38 crosses
# nothing.)
#
# giving these crossings (see docs/tasks/<card>/TEST_HANDOFF.md for the full
# by-hand trace):
#   idx3:  RSI 50.0 -> 0.0    crosses below oversold(30) AND below midline(50)
#          -> LONG entry beats the midline-exit (there is no open position to
#             close yet anyway, but this is also the first "entry beats exit
#             on the same index" case).
#   idx6:  RSI 0.0 -> 53.33   crosses above midline(50)        -> CLOSE (long)
#   idx7:  RSI 53.33 -> 82.05 crosses above overbought(70)     -> SHORT entry
#   idx11: RSI 98.51 -> 47.20 crosses below midline(50)        -> CLOSE (short)
#   idx12: RSI 47.20 -> 23.12 crosses below oversold(30)       -> LONG entry
#   idx14: RSI 11.44 -> 86.49 crosses above midline(50) AND above
#          overbought(70) in the same step -> SHORT entry beats the
#          midline-exit (a real reversal: long -> short directly).
#   idx15: RSI 86.49 -> 15.38 crosses below midline(50) AND below
#          oversold(30) in the same step -> LONG entry beats the
#          midline-exit (short -> long directly).
#   Everywhere else: NONE.
# ---------------------------------------------------------------------------
_CLOSE = [
    100.0,
    100.0,
    100.0,
    96.0,
    92.0,
    88.0,
    92.0,
    98.0,
    104.0,
    112.0,
    120.0,
    112.0,
    104.0,
    96.0,
    140.0,
    20.0,
    20.0,
]
_EXPECTED_ACTION = {
    3: Signals.LONG,
    6: Signals.CLOSE,
    7: Signals.SHORT,
    11: Signals.CLOSE,
    12: Signals.LONG,
    14: Signals.SHORT,
    15: Signals.LONG,
}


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


def test_defaults_are_period_14_oversold_30_overbought_70_midline_50() -> None:
    algo = RsiReversion()
    assert algo.period == 14
    assert algo.oversold == 30
    assert algo.overbought == 70
    assert algo.midline == 50
    assert algo.name == "rsi_reversion"


def test_custom_params_are_stored() -> None:
    algo = RsiReversion(period=2, oversold=25, overbought=75, midline=50)
    assert algo.period == 2
    assert algo.oversold == 25
    assert algo.overbought == 75
    assert algo.midline == 50


@pytest.mark.parametrize(
    ("oversold", "overbought"),
    [
        (70, 30),  # swapped
        (50, 50),  # equal
    ],
)
def test_oversold_not_less_than_overbought_raises(oversold: float, overbought: float) -> None:
    with pytest.raises(ValueError, match="oversold must be < overbought"):
        RsiReversion(oversold=oversold, overbought=overbought)


@pytest.mark.parametrize("midline", [10, 30, 70, 90])
def test_midline_outside_open_interval_raises(midline: float) -> None:
    # oversold=30, overbought=70 (defaults): midline must be strictly
    # between them, so 10 and 90 (outside) and the boundaries 30/70
    # themselves all raise.
    with pytest.raises(ValueError, match="midline must be strictly between"):
        RsiReversion(midline=midline)


@pytest.mark.parametrize("bad", [0, -1])
def test_non_positive_period_raises(bad: int) -> None:
    with pytest.raises(ValueError):
        RsiReversion(period=bad)


@pytest.mark.parametrize("bad", [True, False])
def test_bool_period_raises_type_error(bad: bool) -> None:
    with pytest.raises(TypeError):
        RsiReversion(period=bad)


def test_float_period_raises_type_error() -> None:
    with pytest.raises(TypeError):
        RsiReversion(period=14.5)


def test_non_int_period_raises_type_error() -> None:
    with pytest.raises(TypeError):
        RsiReversion(period="14")


@pytest.mark.parametrize("name", ["oversold", "overbought", "midline"])
@pytest.mark.parametrize("bad", [True, False])
def test_bool_level_raises_type_error(name: str, bad: bool) -> None:
    with pytest.raises(TypeError):
        RsiReversion(**{name: bad})


@pytest.mark.parametrize("name", ["oversold", "overbought", "midline"])
def test_non_numeric_level_raises_type_error(name: str) -> None:
    with pytest.raises(TypeError):
        RsiReversion(**{name: "30"})


@pytest.mark.parametrize("name", ["oversold", "overbought", "midline"])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_nan_inf_level_raises_value_error(name: str, bad: float) -> None:
    with pytest.raises(ValueError):
        RsiReversion(**{name: bad})


def test_level_may_be_a_plain_int() -> None:
    # Defaults are ints (30/70/50); the constructor must not reject them.
    algo = RsiReversion(oversold=20, overbought=80, midline=50)
    assert algo.oversold == 20.0
    assert algo.overbought == 80.0
    assert algo.midline == 50.0


# ---------------------------------------------------------------------------
# Signal correctness on the hand-built series.
# ---------------------------------------------------------------------------


def test_signals_at_known_crossover_indices() -> None:
    candles = _candles_from_close(_CLOSE)
    algo = RsiReversion(period=2)
    signals = algo.signals(candles)

    expected = _expected_action_array(len(_CLOSE))
    assert np.array_equal(
        signals.action, expected
    ), f"action mismatch: got {signals.action.tolist()}, expected {expected.tolist()}"

    # Guards against a mutant that swaps the entry directions (long<->short)
    # or uses the wrong cross direction for an entry.
    assert signals.action[3] == Signals.LONG
    assert signals.action[7] == Signals.SHORT
    assert signals.action[12] == Signals.LONG

    # Guards against a mutant that uses the wrong midline direction for an
    # exit (e.g. swapping close_long/close_short): idx6 and idx11 must be
    # CLOSE, and nothing else in between is.
    assert signals.action[6] == Signals.CLOSE
    assert signals.action[11] == Signals.CLOSE
    assert np.all(signals.action[8:11] == Signals.NONE)

    # Every entry uses size 1.0 (SPEC: "multiplier 1" for this example).
    for idx in _EXPECTED_ACTION:
        if _EXPECTED_ACTION[idx] in (Signals.LONG, Signals.SHORT):
            assert signals.size[idx] == pytest.approx(1.0)


def test_entry_beats_exit_on_same_index() -> None:
    """idx3, idx14 and idx15 each have both an entry and the midline exit
    firing on the same candle; an entry must win (docs/PLAN.md §3.4), so
    none of them is ever CLOSE. A mutant that applies entries before exits
    (instead of after) in `from_masks`, or that hands the exit mask to the
    engine without the corresponding entry, would turn one of these into
    CLOSE instead.
    """
    candles = _candles_from_close(_CLOSE)
    algo = RsiReversion(period=2)
    signals = algo.signals(candles)
    assert signals.action[3] == Signals.LONG
    assert signals.action[14] == Signals.SHORT
    assert signals.action[15] == Signals.LONG


def test_compute_signals_matches_direct_call() -> None:
    candles = _candles_from_close(_CLOSE)
    algo = RsiReversion(period=2)
    via_direct = algo.signals(candles)
    via_compute = compute_signals(algo, candles)
    assert np.array_equal(via_direct.action, via_compute.action)
    assert np.array_equal(via_direct.size, via_compute.size)


def test_wrong_period_gives_different_crossovers() -> None:
    """A mutant that ignores `period` (or uses the wrong one) must fail
    this: period=3 on this exact series gives a different RSI series and
    therefore a different crossing pattern than period=2.
    """
    candles = _candles_from_close(_CLOSE)
    algo = RsiReversion(period=3)
    signals = algo.signals(candles)
    assert not np.array_equal(signals.action, _expected_action_array(len(_CLOSE)))


# ---------------------------------------------------------------------------
# Fill rule: a signal at i fills at open[i+1], never at open[i] (§3.5).
# ---------------------------------------------------------------------------


def test_fill_happens_at_next_open_not_same_candle() -> None:
    candles = _candles_from_close(_CLOSE)
    algo = RsiReversion(period=2)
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
    algo = RsiReversion(period=2)
    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert Signals.LONG in trades.direction
    assert Signals.SHORT in trades.direction
    # Direction order must match the entry order: LONG(idx3), SHORT(idx7,
    # via idx6's close then idx7's entry), LONG(idx12), SHORT(idx14,
    # reversal), LONG(idx15, reversal).
    assert list(trades.direction) == [
        Signals.LONG,
        Signals.SHORT,
        Signals.LONG,
        Signals.SHORT,
        Signals.LONG,
    ]


# ---------------------------------------------------------------------------
# NaN warm-up: no signals before RSI is defined.
# ---------------------------------------------------------------------------


def test_no_signals_during_warmup() -> None:
    # period=14 needs 14 deltas (15 closes) before RSI is defined at all;
    # with only 10 candles RSI never produces a finite value, so there
    # must be no signals whatsoever.
    candles = synthetic_candles(10, start="2024-01-01", granularity="H1", seed=1)
    algo = RsiReversion()  # period=14
    signals = algo.signals(candles)
    assert np.all(signals.action == Signals.NONE)


def test_no_signal_before_rsi_warms_up_small_case() -> None:
    algo = RsiReversion(period=2)
    candles = _candles_from_close(_CLOSE[:3])  # RSI only defined once, at idx 2
    signals = algo.signals(candles)
    # idx 2 is the first index where RSI could be defined, but there is no
    # i-1 with RSI defined too (idx 1's RSI is NaN), so no crossing is
    # possible yet.
    assert np.all(signals.action == Signals.NONE)


# ---------------------------------------------------------------------------
# Synthetic data: both directions occur; no lookahead.
# ---------------------------------------------------------------------------


def test_both_directions_on_synthetic_data() -> None:
    candles = synthetic_candles(3000, start="2024-01-01", granularity="M1", seed=11)
    algo = RsiReversion()  # defaults
    result = backtest(algo, candles, spread_pips=0.0)
    trades = result.trades
    assert len(trades) > 0
    assert Signals.LONG in trades.direction
    assert Signals.SHORT in trades.direction


def test_assert_no_lookahead_passes_on_synthetic_data() -> None:
    candles = synthetic_candles(500, start="2024-01-01", granularity="M1", seed=4)
    algo = RsiReversion()
    assert_no_lookahead(algo, candles)


def test_assert_no_lookahead_passes_on_hand_built_series() -> None:
    candles = _candles_from_close(_CLOSE)
    algo = RsiReversion(period=2)
    assert_no_lookahead(algo, candles)


def test_signals_length_matches_candles() -> None:
    candles = synthetic_candles(123, start="2024-01-01", granularity="H1", seed=5)
    algo = RsiReversion()
    signals = algo.signals(candles)
    assert len(signals) == len(candles)


def test_backtest_signals_runs_without_python_loop_dependency() -> None:
    # Smoke-check that the full pipeline (signals -> backtest_signals)
    # works end to end for the example, independent of `backtest()`'s own
    # wiring.
    candles = _candles_from_close(_CLOSE)
    algo = RsiReversion(period=2)
    signals = algo.signals(candles)
    result = backtest_signals(signals, candles, spread_pips=0.0)
    assert len(result.trades) >= 1


# ---------------------------------------------------------------------------
# E2E: run_batch with a synthetic source, 1 instrument x 1 granularity,
# gives a non-empty report (docs/PLAN.md §8 T16 acceptance).
# ---------------------------------------------------------------------------


def test_e2e_synthetic_batch_gives_non_empty_report(tmp_path) -> None:
    from fxbt.batch import run_batch
    from fxbt.config import AlgorithmConfig, DataConfig, RangeConfig, RunConfig
    from fxbt.timeutil import parse_utc

    config = RunConfig(
        name=None,
        data=DataConfig(source="synthetic", seed=0),
        cache_dir=str(tmp_path / "cache"),
        algos_dir=str(tmp_path / "algos"),
        out_dir="reports",
        workers=1,
        spread_pips=0.0,
        algorithms=(AlgorithmConfig(name="rsi_reversion", params={"period": 5}),),
        instruments=("EUR_USD",),
        granularities=("H1",),
        ranges=(RangeConfig(start=parse_utc("2024-01-01"), end=parse_utc("2024-03-01")),),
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
