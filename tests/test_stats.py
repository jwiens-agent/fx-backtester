"""Tests for fxbt.stats: summary stats and the equity curve (docs/PLAN.md §3.6)."""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.candles import Candles
from fxbt.engine import backtest_signals
from fxbt.signals import Signals
from fxbt.stats import compute_stats, equity_curve

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _candles(n: int, instrument: str = "EUR_USD", granularity: str = "M1") -> Candles:
    opens = 1.1000 + 0.0001 * np.arange(n, dtype=np.float64)
    closes = opens + 0.00005
    highs = np.maximum(opens, closes) + 0.0001
    lows = np.minimum(opens, closes) - 0.0001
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
    """Build a BacktestResult whose trades have exactly `net_pips` as
    their net pips, in order, by chaining long round-trips at a fixed
    pip_size of 1.0 with zero spread. Each trade opens and closes on
    its own pair of candles so trade k's exit candle precedes trade
    k+1's entry candle.
    """
    k = len(net_pips)
    # 3 candles per trade (open, move, close-signal) plus 1 trailing
    # candle so every signal has a next open to fill at.
    n = 3 * k + 1
    opens = np.zeros(n, dtype=np.float64)
    for idx, pips in enumerate(net_pips):
        base = idx * 3
        # entry fills at open[base + 1] (the LONG signal is at `base`);
        # the CLOSE signal at `base + 1` fills at open[base + 2], so
        # that is the exit price. net_pips = exit - entry (direction
        # +1, pip_size 1.0, zero spread).
        entry_price = 100.0 + idx * 1000.0
        opens[base] = entry_price  # unused price, just needs a value
        opens[base + 1] = entry_price
        opens[base + 2] = entry_price + pips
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
        base = idx * 3
        action[base] = Signals.LONG
        action[base + 1] = Signals.CLOSE
    sig = Signals(action)
    return backtest_signals(sig, candles, spread_pips=0.0, pip_size=1.0)


# ---------------------------------------------------------------------------
# §3.6 hand-computed sequence [+20, -10, +5, -15, 0]
# ---------------------------------------------------------------------------

_HAND_SEQUENCE = [20.0, -10.0, 5.0, -15.0, 0.0]


def test_hand_computed_sequence_counts_and_totals() -> None:
    result = _result_with_net_pips(_HAND_SEQUENCE)
    assert [pytest.approx(p, abs=1e-9) for p in result.trades.net_pips] == [
        pytest.approx(p, abs=1e-9) for p in _HAND_SEQUENCE
    ]
    stats = compute_stats(result)
    assert stats["trades"] == 5
    assert stats["wins"] == 2
    assert stats["losses"] == 2
    assert stats["breakeven"] == 1
    assert stats["total_pips"] == pytest.approx(0.0, abs=1e-9)


def test_hand_computed_sequence_rates_and_averages() -> None:
    result = _result_with_net_pips(_HAND_SEQUENCE)
    stats = compute_stats(result)
    assert stats["win_rate"] == pytest.approx(0.4, abs=1e-9)
    assert stats["avg_win"] == pytest.approx(12.5, abs=1e-9)
    assert stats["avg_loss"] == pytest.approx(-12.5, abs=1e-9)
    assert stats["profit_factor"] == pytest.approx(1.0, abs=1e-9)


def test_hand_computed_sequence_drawdown_and_extremes() -> None:
    result = _result_with_net_pips(_HAND_SEQUENCE)
    stats = compute_stats(result)
    # curve [0, 20, 10, 15, 0, 0]; peak->low: 20 -> 0 after -10,+5,-15
    assert stats["max_drawdown_pips"] == pytest.approx(20.0, abs=1e-9)
    assert stats["best_trade"] == pytest.approx(20.0, abs=1e-9)
    assert stats["worst_trade"] == pytest.approx(-15.0, abs=1e-9)


def test_hand_computed_sequence_long_short_counts() -> None:
    result = _result_with_net_pips(_HAND_SEQUENCE)
    stats = compute_stats(result)
    # _result_with_net_pips only opens longs.
    assert stats["long_trades"] == 5
    assert stats["short_trades"] == 0


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_zero_trades_gives_nulls_and_zero_drawdown() -> None:
    c = _candles(5)
    sig = _signals(5, {})
    result = backtest_signals(sig, c)
    assert len(result.trades) == 0
    stats = compute_stats(result)
    assert stats["trades"] == 0
    assert stats["wins"] == 0
    assert stats["losses"] == 0
    assert stats["breakeven"] == 0
    assert stats["total_pips"] == 0.0
    assert stats["win_rate"] is None
    assert stats["avg_win"] is None
    assert stats["avg_loss"] is None
    assert stats["profit_factor"] is None
    assert stats["max_drawdown_pips"] == 0.0
    assert stats["best_trade"] is None
    assert stats["worst_trade"] is None


def test_all_wins_gives_null_profit_factor() -> None:
    result = _result_with_net_pips([10.0, 5.0, 2.5])
    stats = compute_stats(result)
    assert stats["losses"] == 0
    assert stats["profit_factor"] is None
    assert stats["avg_win"] == pytest.approx(5.8333333333, abs=1e-6)


def test_one_trade() -> None:
    result = _result_with_net_pips([7.0])
    stats = compute_stats(result)
    assert stats["trades"] == 1
    assert stats["wins"] == 1
    assert stats["losses"] == 0
    assert stats["win_rate"] == pytest.approx(1.0, abs=1e-9)
    assert stats["avg_win"] == pytest.approx(7.0, abs=1e-9)
    assert stats["avg_loss"] is None
    assert stats["profit_factor"] is None
    assert stats["best_trade"] == pytest.approx(7.0, abs=1e-9)
    assert stats["worst_trade"] == pytest.approx(7.0, abs=1e-9)
    assert stats["max_drawdown_pips"] == pytest.approx(0.0, abs=1e-9)


# ---------------------------------------------------------------------------
# Metadata keys
# ---------------------------------------------------------------------------


def test_metadata_keys() -> None:
    c = _candles(5)
    sig = _signals(5, {0: Signals.LONG, 2: Signals.CLOSE})
    result = backtest_signals(sig, c)
    stats = compute_stats(result)
    assert stats["candles"] == 5
    assert stats["first_time"] == "1970-01-01T00:00:00Z"
    assert stats["last_time"] == "1970-01-01T00:04:00Z"
    assert stats["end_of_data_closes"] == 0
    assert stats["ignored_last_signal"] is False


def test_ignored_last_signal_last_bar() -> None:
    c = _candles(5)
    sig = _signals(5, {4: Signals.LONG})
    result = backtest_signals(sig, c)
    stats = compute_stats(result)
    assert stats["ignored_last_signal"] is True
    assert stats["trades"] == 0


def test_end_of_data_close_is_counted() -> None:
    c = _candles(5)
    sig = _signals(5, {0: Signals.LONG})
    result = backtest_signals(sig, c)
    stats = compute_stats(result)
    assert stats["end_of_data_closes"] == 1


# ---------------------------------------------------------------------------
# Return types: plain Python scalars, not numpy scalar types
# ---------------------------------------------------------------------------


def test_values_are_plain_python_scalars() -> None:
    result = _result_with_net_pips(_HAND_SEQUENCE)
    stats = compute_stats(result)
    for key in ("candles", "trades", "wins", "losses", "breakeven", "end_of_data_closes"):
        assert type(stats[key]) is int
    for key in (
        "total_pips",
        "win_rate",
        "avg_win",
        "avg_loss",
        "profit_factor",
        "max_drawdown_pips",
        "best_trade",
        "worst_trade",
    ):
        assert isinstance(stats[key], float)
        assert not isinstance(stats[key], np.generic)
    assert isinstance(stats["ignored_last_signal"], bool)
    assert isinstance(stats["first_time"], str)


def test_compute_stats_rejects_non_result() -> None:
    with pytest.raises(TypeError):
        compute_stats({"trades": []})


def test_compute_stats_rejects_empty_candles() -> None:
    import dataclasses

    c = _candles(5)
    sig = _signals(5, {})
    result = backtest_signals(sig, c)
    empty = dataclasses.replace(result, candles=c[0:0])
    with pytest.raises(ValueError):
        compute_stats(empty)


# ---------------------------------------------------------------------------
# Mutant-killing checks (§3.6 exact semantics)
# ---------------------------------------------------------------------------


def test_win_rate_denominator_is_all_trades_not_wins_plus_losses() -> None:
    # Breakeven trades must count toward the denominator (trades), not
    # be excluded or counted as wins/losses. Sequence has 1 breakeven
    # among 5 trades: win_rate must be 2/5, not 2/4.
    result = _result_with_net_pips(_HAND_SEQUENCE)
    stats = compute_stats(result)
    assert stats["win_rate"] != pytest.approx(2 / 4, abs=1e-9)
    assert stats["win_rate"] == pytest.approx(2 / 5, abs=1e-9)


def test_breakeven_not_counted_as_win_or_loss() -> None:
    result = _result_with_net_pips([0.0, 0.0, 5.0])
    stats = compute_stats(result)
    assert stats["wins"] == 1
    assert stats["losses"] == 0
    assert stats["breakeven"] == 2


def test_profit_factor_zero_losses_is_null_not_division_error() -> None:
    result = _result_with_net_pips([3.0, 4.0])
    stats = compute_stats(result)
    assert stats["profit_factor"] is None


def test_max_drawdown_is_peak_to_trough_not_total_loss() -> None:
    # Sequence that ends above its starting low: total change is +15,
    # but the true max drawdown (peak 20 -> trough 0) is 20, not
    # something derived from the net total or the worst single trade.
    result = _result_with_net_pips(_HAND_SEQUENCE)
    stats = compute_stats(result)
    assert stats["max_drawdown_pips"] != pytest.approx(abs(stats["total_pips"]), abs=1e-9)
    assert stats["max_drawdown_pips"] != pytest.approx(abs(stats["worst_trade"]), abs=1e-9)
    assert stats["max_drawdown_pips"] == pytest.approx(20.0, abs=1e-9)


# ---------------------------------------------------------------------------
# equity_curve
# ---------------------------------------------------------------------------


def test_equity_curve_shape_with_trades() -> None:
    c = _candles(5)
    sig = _signals(5, {0: Signals.LONG, 2: Signals.CLOSE})
    result = backtest_signals(sig, c)
    time_arr, cum_pips = equity_curve(result)
    assert len(time_arr) == len(cum_pips)
    # first point: time[0], value 0
    assert time_arr[0] == c.time[0]
    assert cum_pips[0] == pytest.approx(0.0, abs=1e-9)
    # one point per trade exit
    assert time_arr[1] == c.time[result.trades.exit_index[0]]
    assert cum_pips[1] == pytest.approx(result.trades.net_pips[0], abs=1e-9)
    # final point at time[n-1], carrying the last value forward
    assert time_arr[-1] == c.time[len(c) - 1]
    assert cum_pips[-1] == pytest.approx(result.trades.net_pips[0], abs=1e-9)


def test_equity_curve_zero_trades() -> None:
    c = _candles(5)
    sig = _signals(5, {})
    result = backtest_signals(sig, c)
    time_arr, cum_pips = equity_curve(result)
    assert time_arr[0] == c.time[0]
    assert cum_pips[0] == pytest.approx(0.0, abs=1e-9)
    assert time_arr[-1] == c.time[len(c) - 1]
    assert cum_pips[-1] == pytest.approx(0.0, abs=1e-9)
    assert np.all(cum_pips == 0.0)


def test_equity_curve_multiple_trades_matches_cum_pips() -> None:
    result = _result_with_net_pips(_HAND_SEQUENCE)
    time_arr, cum_pips = equity_curve(result)
    # one initial zero point + 5 trade exits + possibly a final carry
    # point if the last trade did not close on the final candle
    assert cum_pips[0] == pytest.approx(0.0, abs=1e-9)
    np.testing.assert_allclose(cum_pips[1:6], result.trades.cum_pips, atol=1e-9)
    assert cum_pips[-1] == pytest.approx(result.trades.cum_pips[-1], abs=1e-9)


def test_equity_curve_no_final_duplicate_when_last_trade_closes_at_end() -> None:
    c = _candles(5)
    sig = _signals(5, {0: Signals.LONG})  # closes at end of data, idx n-1
    result = backtest_signals(sig, c)
    assert result.trades.exit_index[-1] == len(c) - 1
    time_arr, _cum_pips = equity_curve(result)
    # time[0]=0, one exit point at n-1: exactly 2 points, no duplicate
    # final point appended.
    assert len(time_arr) == 2
    assert time_arr[-1] == c.time[len(c) - 1]


def test_equity_curve_is_realized_only_no_mark_to_market() -> None:
    # A still-open position is always closed at end of data by the
    # engine (D8/§3.5 rule 5), so the curve never needs to mark an open
    # position to market mid-series; this locks that the value right
    # after an exit is exactly the realized cum_pips, not something
    # derived from an unrealized/mark-to-market price.
    c = _candles(5)
    sig = _signals(5, {0: Signals.LONG, 2: Signals.CLOSE})
    result = backtest_signals(sig, c)
    _time_arr, cum_pips = equity_curve(result)
    assert cum_pips[1] == pytest.approx(result.trades.net_pips[0], abs=1e-9)


def test_equity_curve_rejects_non_result() -> None:
    with pytest.raises(TypeError):
        equity_curve(object())
