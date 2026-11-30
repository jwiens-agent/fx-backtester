"""Independent tester verification for T5 (card t_f2d8c747).

Written by the tester, not the implementer, to probe behavior that the
developer's own suite (tests/test_stats.py) does not already pin down:
the symmetric "all losses" edge case (handoff explicitly flagged this as
an unasserted gap), avg_loss precision on a non-trivial mean, an
equity-curve case with several non-adjacent exits separated by idle
candles, and that the ValueError/TypeError messages are non-empty and
informative rather than vacuous. Also includes four standalone mutant
checks (win_rate denominator, drawdown peak-to-trough, breakeven
exclusion, profit_factor division-by-zero) applied directly against
`compute_stats`'s behavior on hand-built inputs, independent of the
developer's helper function, so a regression in any of those four
semantics is caught even if `tests/test_stats.py` were deleted.
"""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.candles import Candles
from fxbt.engine import backtest_signals
from fxbt.signals import Signals
from fxbt.stats import compute_stats, equity_curve

# ---------------------------------------------------------------------------
# Helpers (independent construction, not reusing the developer's helper)
# ---------------------------------------------------------------------------


def _candles(n: int, instrument: str = "EUR_USD", granularity: str = "M1") -> Candles:
    opens = 1.2000 + 0.0002 * np.arange(n, dtype=np.float64)
    closes = opens + 0.00003
    highs = np.maximum(opens, closes) + 0.0002
    lows = np.minimum(opens, closes) - 0.0002
    time_ = np.arange(n, dtype=np.int64) * 60
    volume = np.ones(n, dtype=np.int64)
    return Candles(
        time=time_,
        open=opens,
        high=highs,
        low=lows,
        close=closes,
        volume=volume,
        instrument=instrument,
        granularity=granularity,
    )


def _signals(n: int, entries: dict[int, int]) -> Signals:
    action = np.zeros(n, dtype=np.int8)
    for i, act in entries.items():
        action[i] = act
    return Signals(action)


def _result_with_net_pips(net_pips: list[float]):
    """Chain `net_pips` long round-trips, one per 3-candle block, with
    idle (no-signal) candles inserted between each trade's close and
    the next trade's entry so exits are not all adjacent in the curve.
    """
    k = len(net_pips)
    gap = 2  # idle candles between each trade's close and next entry
    block = 3 + gap
    n = block * k + 1
    opens = np.zeros(n, dtype=np.float64)
    for idx, pips in enumerate(net_pips):
        base = idx * block
        entry_price = 100.0 + idx * 1000.0
        opens[base] = entry_price
        opens[base + 1] = entry_price
        opens[base + 2] = entry_price + pips
        # idle candles just carry the exit price forward
        for g in range(gap):
            opens[base + 3 + g] = entry_price + pips
    opens[n - 1] = opens[n - 2]
    closes = opens.copy()
    highs = opens + 1.0
    lows = opens - 1.0
    time_ = np.arange(n, dtype=np.int64) * 60
    volume = np.ones(n, dtype=np.int64)
    candles = Candles(
        time=time_,
        open=opens,
        high=highs,
        low=lows,
        close=closes,
        volume=volume,
        instrument="EUR_USD",
        granularity="M1",
    )
    action = np.zeros(n, dtype=np.int8)
    for idx in range(k):
        base = idx * block
        action[base] = Signals.LONG
        action[base + 1] = Signals.CLOSE
    sig = Signals(action)
    return backtest_signals(sig, candles, spread_pips=0.0, pip_size=1.0)


# ---------------------------------------------------------------------------
# Symmetric "all losses" edge case (handoff explicitly flags this gap)
# ---------------------------------------------------------------------------


def test_all_losses_gives_null_avg_win_and_zero_profit_factor() -> None:
    result = _result_with_net_pips([-10.0, -5.0, -2.5])
    stats = compute_stats(result)
    assert stats["wins"] == 0
    assert stats["losses"] == 3
    assert stats["avg_win"] is None
    assert stats["avg_loss"] == pytest.approx(-5.8333333333, abs=1e-6)
    # sum of wins is 0, sum of |losses| is 17.5 -> profit_factor = 0.0,
    # not null (there ARE losses, so the "no losses" null rule doesn't apply)
    assert stats["profit_factor"] == pytest.approx(0.0, abs=1e-9)
    assert stats["best_trade"] == pytest.approx(-2.5, abs=1e-9)
    assert stats["worst_trade"] == pytest.approx(-10.0, abs=1e-9)


def test_avg_loss_is_mean_not_sum() -> None:
    result = _result_with_net_pips([-10.0, -5.0, -2.5, 4.0])
    stats = compute_stats(result)
    # mean of [-10, -5, -2.5] = -5.8333..., not the sum -17.5
    assert stats["avg_loss"] == pytest.approx(-5.8333333333, abs=1e-6)
    assert stats["avg_loss"] != pytest.approx(-17.5, abs=1e-6)


# ---------------------------------------------------------------------------
# Equity curve with non-adjacent exits (idle candles between trades)
# ---------------------------------------------------------------------------


def test_equity_curve_with_idle_candles_between_trades() -> None:
    result = _result_with_net_pips([20.0, -10.0, 5.0])
    time_arr, cum_pips = equity_curve(result)
    candles = result.candles
    assert time_arr[0] == candles.time[0]
    assert cum_pips[0] == pytest.approx(0.0, abs=1e-9)
    # exits happen at each trade's exit_index, in order, regardless of
    # the idle candles separating them
    exit_idx = result.trades.exit_index
    for i, ei in enumerate(exit_idx):
        assert time_arr[i + 1] == candles.time[ei]
    np.testing.assert_allclose(cum_pips[1 : 1 + len(exit_idx)], result.trades.cum_pips, atol=1e-9)
    # final point carries the last value forward to time[-1]
    assert time_arr[-1] == candles.time[len(candles) - 1]
    assert cum_pips[-1] == pytest.approx(result.trades.cum_pips[-1], abs=1e-9)
    # curve is monotonically non-decreasing in time
    assert np.all(np.diff(time_arr.astype(np.int64)) >= 0)


# ---------------------------------------------------------------------------
# Error messages are informative, not vacuous
# ---------------------------------------------------------------------------


def test_type_error_message_is_informative() -> None:
    with pytest.raises(TypeError) as exc_info:
        compute_stats([1, 2, 3])
    msg = str(exc_info.value)
    assert msg != ""
    assert "BacktestResult" in msg


def test_value_error_message_is_informative() -> None:
    import dataclasses

    c = _candles(5)
    sig = _signals(5, {})
    result = backtest_signals(sig, c)
    empty = dataclasses.replace(result, candles=c[0:0])
    with pytest.raises(ValueError) as exc_info:
        compute_stats(empty)
    msg = str(exc_info.value)
    assert msg != ""
    assert "candle" in msg.lower()


def test_equity_curve_value_error_message_is_informative() -> None:
    import dataclasses

    c = _candles(5)
    sig = _signals(5, {})
    result = backtest_signals(sig, c)
    empty = dataclasses.replace(result, candles=c[0:0])
    with pytest.raises(ValueError) as exc_info:
        equity_curve(empty)
    assert str(exc_info.value) != ""


# ---------------------------------------------------------------------------
# Standalone mutant checks (independent of the developer's helper, run
# directly on hand-built net_pips arrays through compute_stats so the
# four core semantics are pinned regardless of other test file changes)
# ---------------------------------------------------------------------------


def test_mutant_win_rate_uses_all_trades_denominator() -> None:
    # 5 trades: 2 wins, 2 losses, 1 breakeven. win_rate must be 2/5.
    result = _result_with_net_pips([20.0, -10.0, 5.0, -15.0, 0.0])
    stats = compute_stats(result)
    assert stats["win_rate"] == pytest.approx(0.4, abs=1e-9)
    assert stats["trades"] == 5


def test_mutant_drawdown_is_peak_to_trough() -> None:
    # curve after [20, -10, 5, -15, 0] -> [0, 20, 10, 15, 0, 0]
    # peak->trough drawdown is 20 (from 20 down to 0), distinct from
    # |worst_trade| (15) and |total_pips| (0).
    result = _result_with_net_pips([20.0, -10.0, 5.0, -15.0, 0.0])
    stats = compute_stats(result)
    assert stats["max_drawdown_pips"] == pytest.approx(20.0, abs=1e-9)
    assert stats["max_drawdown_pips"] != pytest.approx(abs(stats["worst_trade"]), abs=1e-9)


def test_mutant_breakeven_excluded_from_wins_and_losses() -> None:
    result = _result_with_net_pips([0.0, 0.0, 0.0, 5.0, -5.0])
    stats = compute_stats(result)
    assert stats["breakeven"] == 3
    assert stats["wins"] == 1
    assert stats["losses"] == 1


def test_mutant_profit_factor_no_losses_is_null() -> None:
    result = _result_with_net_pips([1.0, 2.0, 3.0])
    stats = compute_stats(result)
    assert stats["losses"] == 0
    assert stats["profit_factor"] is None
