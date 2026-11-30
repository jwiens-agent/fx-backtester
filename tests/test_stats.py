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
    for key in (
        "candles",
        "trades",
        "long_trades",
        "short_trades",
        "wins",
        "losses",
        "breakeven",
        "end_of_data_closes",
    ):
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


def test_equity_curve_dtypes() -> None:
    # Reviewer finding #5 (PR #9): the §3.6 signature promises
    # `datetime64[s]`/`float64`; pin both dtypes explicitly so a
    # mutant that narrows either (e.g. to float32) is caught.
    result = _result_with_net_pips(_HAND_SEQUENCE)
    time_arr, cum_pips = equity_curve(result)
    assert time_arr.dtype == np.dtype("datetime64[s]")
    assert cum_pips.dtype == np.dtype("float64")


# ---------------------------------------------------------------------------
# D1 (owner decision, PR #9, "option A"): classify on round(net_pips, 6)
# ---------------------------------------------------------------------------
#
# The T4 engine does not round net_pips, so a trade whose price move
# exactly equals the spread cost can land on a few times 1e-13 pips of
# float noise instead of an exact 0.0 (see the architect's analysis,
# PR #9 comment 7277923268). These tests build real EUR_USD trades
# through `backtest_signals` (not the zero-spread, pip_size=1.0
# `_result_with_net_pips` helper, which never produces that noise) and
# must fail on the pre-correction code, which classified on the raw
# `net_pips`.


def _eurusd_trade_candles(
    moves_pips: list[float], directions: list[int], spread_pips: float
) -> Candles:
    """Build EUR_USD (pip_size 1e-4) candles for `len(moves_pips)`
    sequential round-trip trades, each trade's entry reset to 1.1 so
    every trade sees the *same* float-noise behavior as a standalone
    1.1-based move (see docs/tasks/t_ac278231/OWNER_GUIDE.md).
    `moves_pips[i]` is the price move in pips (move * 1e-4 in price);
    `directions[i]` is `Signals.LONG` or `Signals.SHORT`.
    """
    k = len(moves_pips)
    n = 3 * k + 1
    opens = np.zeros(n, dtype=np.float64)
    action = np.zeros(n, dtype=np.int8)
    for idx in range(k):
        base = idx * 3
        entry_price = 1.1
        exit_price = entry_price + directions[idx] * moves_pips[idx] * 1e-4
        opens[base + 1] = entry_price
        opens[base + 2] = exit_price
        action[base] = directions[idx]
        action[base + 1] = Signals.CLOSE
    opens[n - 1] = opens[n - 2]
    closes = opens.copy()
    highs = opens + 1.0
    lows = opens - 1.0
    time_ = np.arange(n, dtype=np.int64) * 60
    volume = np.ones(n, dtype=np.int64)
    return Candles(
        time=time_,
        open=opens,
        high=highs,
        low=lows,
        close=closes,
        volume=volume,
        instrument="EUR_USD",
        granularity="M1",
    )


def test_one_pip_move_equal_to_spread_is_breakeven_not_a_loss() -> None:
    # D1: a 1-pip EUR_USD move with spread 1.0 nets to ~-1.1e-13 pips
    # of float noise, not an exact 0.0. The pre-correction code (mask
    # on raw net_pips) counts this as a loss; classifying on
    # round(net_pips, 6) counts it as breakeven, matching the 0.0 that
    # trades.csv/run.json would show after §3.13 rounding.
    c = _eurusd_trade_candles([1.0], [Signals.LONG], spread_pips=1.0)
    action = np.zeros(len(c), dtype=np.int8)
    action[0] = Signals.LONG
    action[1] = Signals.CLOSE
    result = backtest_signals(Signals(action), c, spread_pips=1.0)
    assert result.trades.net_pips[0] != 0.0  # the float noise is real
    stats = compute_stats(result)
    assert stats["losses"] == 0
    assert stats["wins"] == 0
    assert stats["breakeven"] == 1


def test_win_then_spread_matched_breakeven_gives_null_profit_factor() -> None:
    # D1: a +19 win followed by a trade whose move exactly equals the
    # spread must give profit_factor null (no losses), not the huge
    # finite ratio (~1.7e14) the raw-float classification produced by
    # treating the noise trade as a loss of ~-1.1e-13 pips.
    c = _eurusd_trade_candles([20.0, 1.0], [Signals.LONG, Signals.LONG], spread_pips=1.0)
    action = np.zeros(len(c), dtype=np.int8)
    action[0] = Signals.LONG
    action[1] = Signals.CLOSE
    action[3] = Signals.LONG
    action[4] = Signals.CLOSE
    result = backtest_signals(Signals(action), c, spread_pips=1.0)
    assert result.trades.net_pips[0] == pytest.approx(19.0, abs=1e-6)
    assert result.trades.net_pips[1] != 0.0
    stats = compute_stats(result)
    assert stats["wins"] == 1
    assert stats["losses"] == 0
    assert stats["breakeven"] == 1
    assert stats["profit_factor"] is None


def test_grid_random_walk_classification_matches_exact_decimal_oracle() -> None:
    # D1: a 5-digit-grid (0.00001) random walk of round-trip trades at
    # each of the spreads named in the correction card (0.5, 1.0,
    # 2.0), checked against an exact-`Decimal` oracle that recomputes
    # net pips from the integer tick values (so it has no float noise
    # at all) and classifies on the oracle's own round-half-even
    # rounding to 6 dp. Zero trades may be misclassified relative to
    # that oracle; this fails under the pre-correction code, which
    # classifies the noisy raw float instead of the rounded value.
    from decimal import ROUND_HALF_EVEN, Decimal

    tick = Decimal("0.00001")
    pip_size_dec = Decimal("0.0001")

    def run_one(spread: float) -> int:
        rng = np.random.default_rng(12345)
        k = 300
        price_tick = 110000
        entry_ticks: list[int] = []
        exit_ticks: list[int] = []
        directions: list[int] = []
        # The spread itself (in ticks of 0.00001) is the exact
        # boundary where net pips is precisely 0: `net = pips -
        # spread` and `pips = delta_ticks / 10`, so `delta_ticks ==
        # spread * 10` makes net exactly 0 for *either* direction.
        # Sprinkle these boundary deltas into the walk (every 7th
        # trade) so the sample actually exercises the float-noise
        # case; a pure random walk almost never lands exactly on it.
        boundary_delta = round(spread * 10)
        for i in range(k):
            d = int(rng.choice([1, -1]))
            delta = d * boundary_delta if i % 7 == 0 else int(rng.integers(-60, 61))
            entry_ticks.append(price_tick)
            exit_tick = price_tick + delta
            exit_ticks.append(exit_tick)
            directions.append(d)
            price_tick = exit_tick

        n = 3 * k + 1
        opens = np.zeros(n, dtype=np.float64)
        action = np.zeros(n, dtype=np.int8)
        for idx in range(k):
            base = idx * 3
            entry_price = float(Decimal(entry_ticks[idx]) * tick)
            exit_price = float(Decimal(exit_ticks[idx]) * tick)
            opens[base] = entry_price
            opens[base + 1] = entry_price
            opens[base + 2] = exit_price
            action[base] = Signals.LONG if directions[idx] == 1 else Signals.SHORT
            action[base + 1] = Signals.CLOSE
        opens[n - 1] = opens[n - 2]
        closes = opens.copy()
        highs = opens + 0.01
        lows = opens - 0.01
        time_ = np.arange(n, dtype=np.int64) * 60
        volume = np.ones(n, dtype=np.int64)
        c = Candles(
            time=time_,
            open=opens,
            high=highs,
            low=lows,
            close=closes,
            volume=volume,
            instrument="EUR_USD",
            granularity="M1",
        )
        result = backtest_signals(Signals(action), c, spread_pips=spread, pip_size=1e-4)
        trades = result.trades
        assert len(trades) == k

        # Exercise the *actual* classification `compute_stats` uses
        # (not a reimplementation of it here), by comparing its
        # wins/losses/breakeven totals against the oracle's per-trade
        # classification built from the exact integer ticks. This
        # fails on the pre-correction code: it classifies the raw,
        # noisy `net_pips` directly, so the boundary trades (net pips
        # exactly equal to the spread) land as wins or losses instead
        # of breakeven, miscounting all three buckets.
        oracle_wins = oracle_losses = oracle_breakeven = 0
        for idx in range(k):
            entry_dec = Decimal(entry_ticks[idx]) * tick
            exit_dec = Decimal(exit_ticks[idx]) * tick
            pips_dec = Decimal(directions[idx]) * (exit_dec - entry_dec) / pip_size_dec
            net_dec = pips_dec - Decimal(str(spread))
            rounded_dec = net_dec.quantize(Decimal("0.000001"), rounding=ROUND_HALF_EVEN)
            if rounded_dec > 0:
                oracle_wins += 1
            elif rounded_dec < 0:
                oracle_losses += 1
            else:
                oracle_breakeven += 1

        stats = compute_stats(result)
        misclassified = (
            abs(stats["wins"] - oracle_wins)
            + abs(stats["losses"] - oracle_losses)
            + abs(stats["breakeven"] - oracle_breakeven)
        )
        return misclassified

    for spread in (0.5, 1.0, 2.0):
        assert run_one(spread) == 0


# ---------------------------------------------------------------------------
# Reviewer non-blocking findings 1-5 (PR #9, test hardening)
# ---------------------------------------------------------------------------


def test_profit_factor_asymmetric_case() -> None:
    # Finding #1: profit_factor was only ever tested at 1.0 and 0.0.
    # [+30, -10, -5] -> 30 / 15 = 2.0, which kills the
    # n_wins/n_losses and avg_win/|avg_loss| mutants (both of which
    # give 1.0 and 0.0 on the previously-tested inputs, but 0.5/4.0 on
    # this one).
    result = _result_with_net_pips([30.0, -10.0, -5.0])
    stats = compute_stats(result)
    assert stats["profit_factor"] == pytest.approx(2.0, abs=1e-9)


def test_short_trade_is_counted_and_closes_at_end_of_data() -> None:
    # Finding #2: no existing test opens a SHORT trade, so the
    # `short_trades = 0` / `long_trades = n_trades` mutants survive.
    c = _candles(5)
    sig = _signals(5, {0: Signals.LONG, 2: Signals.SHORT})
    result = backtest_signals(sig, c)
    stats = compute_stats(result)
    assert stats["trades"] == 2
    assert stats["long_trades"] == 1
    assert stats["short_trades"] == 1
    # the SHORT trade is still open when the data ends, so it closes
    # at end of data.
    assert stats["end_of_data_closes"] == 1


def test_max_drawdown_with_leading_losing_trade() -> None:
    # Finding #3: no test had a losing *first* trade, so the mutant
    # that drops the leading 0 from the drawdown curve (using
    # `cum_pips` directly instead of `[0, cum_pips...]`) survives: for
    # [-10, -5] the curve [0, -10, -15] gives drawdown 15 (peak 0 ->
    # trough -15), but dropping the 0 and starting from -10 would give
    # only 5 (peak -10 -> trough -15).
    result = _result_with_net_pips([-10.0, -5.0])
    stats = compute_stats(result)
    assert stats["max_drawdown_pips"] == pytest.approx(15.0, abs=1e-9)


def test_exact_key_set_and_int_types() -> None:
    # Finding #4: assert the exact §3.6 key set (an added/removed key
    # survives otherwise), and that long_trades/short_trades are
    # plain `int`, not `np.int64` (stdlib `json` cannot serialize
    # numpy integer scalars, which would break T9).
    result = _result_with_net_pips(_HAND_SEQUENCE)
    stats = compute_stats(result)
    assert set(stats) == {
        "candles",
        "trades",
        "long_trades",
        "short_trades",
        "wins",
        "losses",
        "breakeven",
        "total_pips",
        "win_rate",
        "avg_win",
        "avg_loss",
        "profit_factor",
        "max_drawdown_pips",
        "best_trade",
        "worst_trade",
        "end_of_data_closes",
        "first_time",
        "last_time",
        "ignored_last_signal",
    }
    for key in ("long_trades", "short_trades"):
        assert type(stats[key]) is int
