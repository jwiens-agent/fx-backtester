"""Tests for fxbt.engine: fills and trade accounting (docs/PLAN.md §3.5, AC6)."""

from __future__ import annotations

import time

import numpy as np
import pytest

from fxbt.candles import Candles
from fxbt.engine import backtest, backtest_signals
from fxbt.signals import Signals

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _candles(opens, closes=None, instrument="EUR_USD", granularity="M1") -> Candles:
    opens = np.asarray(opens, dtype=np.float64)
    n = len(opens)
    closes = opens.copy() if closes is None else np.asarray(closes, dtype=np.float64)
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


def _signals(n: int, entries: dict[int, tuple[int, float]]) -> Signals:
    """entries maps candle index -> (action, size)."""
    action = np.zeros(n, dtype=np.int8)
    size = np.ones(n, dtype=np.float64)
    for i, (act, sz) in entries.items():
        action[i] = act
        size[i] = sz
    return Signals(action, size=size)


# The five-candle series used throughout §3.5's hand-computed table.
_EUR_OPENS = [1.1000, 1.1010, 1.1020, 1.1030, 1.1040]
_EUR_CLOSES = [o + 0.0005 for o in _EUR_OPENS]


def _eur_candles() -> Candles:
    return _candles(_EUR_OPENS, _EUR_CLOSES)


# ---------------------------------------------------------------------------
# §3.5 hand-computed table
# ---------------------------------------------------------------------------


def test_long_fills_at_next_open() -> None:
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    trades = result.trades
    assert len(trades) == 1
    assert trades.entry_index[0] == 1
    assert trades.entry_price[0] == pytest.approx(1.1010, abs=1e-9)
    assert trades.exit_index[0] == 3
    assert trades.exit_price[0] == pytest.approx(1.1030, abs=1e-9)
    assert trades.net_pips[0] == pytest.approx(20.0, abs=1e-9)
    assert trades.direction[0] == 1
    assert result.ignored_last_signal is False


def test_short() -> None:
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.SHORT, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    assert result.trades.net_pips[0] == pytest.approx(-20.0, abs=1e-9)
    assert result.trades.direction[0] == -1


def test_multiplier_and_spread() -> None:
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 2.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c, spread_pips=1.5)
    t = result.trades
    assert t.gross_pips[0] == pytest.approx(40.0, abs=1e-9)
    assert t.spread_cost_pips[0] == pytest.approx(3.0, abs=1e-9)
    assert t.net_pips[0] == pytest.approx(37.0, abs=1e-9)


def test_jpy_pip_size() -> None:
    c = _candles([150.00, 150.10, 149.80, 149.60], instrument="USD_JPY")
    sig = _signals(4, {0: (Signals.SHORT, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    assert result.pip_size == pytest.approx(0.01, abs=1e-12)
    t = result.trades
    assert t.entry_price[0] == pytest.approx(150.10, abs=1e-9)
    assert t.exit_price[0] == pytest.approx(149.60, abs=1e-9)
    assert t.net_pips[0] == pytest.approx(50.0, abs=1e-9)


def test_reversal_then_end_of_data() -> None:
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.SHORT, 1.0)})
    result = backtest_signals(sig, c)
    t = result.trades
    assert len(t) == 2

    assert t.direction[0] == 1
    assert t.entry_index[0] == 1
    assert t.entry_price[0] == pytest.approx(1.1010, abs=1e-9)
    assert t.exit_index[0] == 3
    assert t.exit_price[0] == pytest.approx(1.1030, abs=1e-9)
    assert t.exit_reason[0] == "reverse"
    assert t.net_pips[0] == pytest.approx(20.0, abs=1e-9)
    assert bool(t.end_of_data[0]) is False

    assert t.direction[1] == -1
    assert t.entry_index[1] == 3
    assert t.entry_price[1] == pytest.approx(1.1030, abs=1e-9)
    assert t.exit_index[1] == 4
    assert t.exit_price[1] == pytest.approx(1.1045, abs=1e-9)
    assert t.exit_reason[1] == "end_of_data"
    assert bool(t.end_of_data[1]) is True
    assert t.net_pips[1] == pytest.approx(-15.0, abs=1e-9)
    assert t.exit_signal_index[1] == -1

    assert t.cum_pips[0] == pytest.approx(20.0, abs=1e-9)
    assert t.cum_pips[1] == pytest.approx(5.0, abs=1e-9)


def test_last_bar_signal_is_ignored() -> None:
    c = _eur_candles()
    sig = _signals(5, {4: (Signals.LONG, 1.0)})
    result = backtest_signals(sig, c)
    assert len(result.trades) == 0
    assert result.ignored_last_signal is True


def test_redundant_signals_keep_original_size() -> None:
    c = _eur_candles()
    sig = _signals(
        5,
        {
            0: (Signals.LONG, 1.0),
            1: (Signals.LONG, 3.0),
            2: (Signals.CLOSE, 1.0),
        },
    )
    result = backtest_signals(sig, c)
    t = result.trades
    assert len(t) == 1
    assert t.size[0] == pytest.approx(1.0, abs=1e-9)
    assert t.signal_index[0] == 0


def test_no_lookahead_only_open_i_plus_1_matters() -> None:
    """Changing open[i], close[i], high[i], low[i] of the *signal* bar must not matter."""
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.CLOSE, 1.0)})
    baseline = backtest_signals(sig, c)

    mutated_opens = list(_EUR_OPENS)
    mutated_closes = list(_EUR_CLOSES)
    mutated_opens[0] = 999.0
    mutated_closes[0] = 999.0
    c2 = _candles(mutated_opens, mutated_closes)
    # high/low of candle 0 must still enclose its open/close; the helper
    # already does that. Only candle 0 (the signal bar) changed.
    mutated2 = backtest_signals(sig, c2)

    np.testing.assert_allclose(baseline.trades.net_pips, mutated2.trades.net_pips)
    np.testing.assert_allclose(baseline.trades.entry_price, mutated2.trades.entry_price)


# ---------------------------------------------------------------------------
# Extra required cases
# ---------------------------------------------------------------------------


def test_close_while_flat_is_a_no_op() -> None:
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    assert len(result.trades) == 0
    assert result.ignored_last_signal is False


def test_many_reversals_in_a_row() -> None:
    c = _candles([1.0 + 0.001 * i for i in range(8)])
    sig = _signals(
        8,
        {
            0: (Signals.LONG, 1.0),
            1: (Signals.SHORT, 1.0),
            2: (Signals.LONG, 1.0),
            3: (Signals.SHORT, 1.0),
            4: (Signals.LONG, 1.0),
        },
    )
    result = backtest_signals(sig, c)
    t = result.trades
    # 5 opens; the last one (opened at event index 4) closes at end of data.
    assert len(t) == 5
    assert list(t.direction) == [1, -1, 1, -1, 1]
    assert all(r == "reverse" for r in t.exit_reason[:-1])
    assert t.exit_reason[-1] == "end_of_data"
    assert bool(t.end_of_data[-1]) is True


def test_entry_second_to_last_candle_closes_at_end_of_data() -> None:
    c = _eur_candles()  # n=5, last index 4, second-to-last is 3
    sig = _signals(5, {3: (Signals.LONG, 1.0)})
    result = backtest_signals(sig, c)
    t = result.trades
    assert len(t) == 1
    assert t.entry_index[0] == 4
    assert t.entry_price[0] == pytest.approx(_EUR_OPENS[4], abs=1e-9)
    assert t.exit_index[0] == 4
    assert t.exit_price[0] == pytest.approx(_EUR_CLOSES[4], abs=1e-9)
    assert t.exit_reason[0] == "end_of_data"
    assert result.ignored_last_signal is False


def test_zero_events_gives_zero_trades() -> None:
    c = _eur_candles()
    sig = Signals(np.zeros(5, dtype=np.int8))
    result = backtest_signals(sig, c)
    assert len(result.trades) == 0
    assert result.ignored_last_signal is False
    for field in (
        "direction",
        "size",
        "signal_index",
        "entry_index",
        "entry_price",
        "exit_signal_index",
        "exit_index",
        "exit_price",
        "pips",
        "gross_pips",
        "spread_cost_pips",
        "net_pips",
        "cum_pips",
        "end_of_data",
    ):
        assert len(getattr(result.trades, field)) == 0


# ---------------------------------------------------------------------------
# Mutant-resistance: each test below pins a single rule precisely enough
# that the obvious "wrong" implementation fails it.
# ---------------------------------------------------------------------------


def test_fill_is_not_at_the_signal_candle() -> None:
    """A mutant that fills at open[i] instead of open[i+1] must fail this."""
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    entry_price = result.trades.entry_price[0]
    assert entry_price == pytest.approx(_EUR_OPENS[1], abs=1e-9)
    assert entry_price != pytest.approx(_EUR_OPENS[0], abs=1e-9)


def test_wrong_pip_size_detected_by_jpy_case() -> None:
    """A mutant using 0.0001 unconditionally must fail this (expects 50.0, not 0.5)."""
    c = _candles([150.00, 150.10, 149.80, 149.60], instrument="USD_JPY")
    sig = _signals(4, {0: (Signals.SHORT, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    assert result.trades.net_pips[0] == pytest.approx(50.0, abs=1e-9)
    assert result.trades.net_pips[0] != pytest.approx(0.5, abs=1e-9)


def test_multiplier_is_applied_to_gross_and_net() -> None:
    """A mutant that drops `* size` must fail this (20.0 vs 40.0)."""
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 2.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    t = result.trades
    assert t.gross_pips[0] == pytest.approx(40.0, abs=1e-9)
    assert t.net_pips[0] == pytest.approx(40.0, abs=1e-9)  # spread_pips=0.0 here


def test_spread_is_subtracted_not_added() -> None:
    """A mutant that adds the spread cost instead of subtracting must fail this."""
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c, spread_pips=2.0)
    t = result.trades
    assert t.spread_cost_pips[0] == pytest.approx(2.0, abs=1e-9)
    assert t.net_pips[0] == pytest.approx(18.0, abs=1e-9)
    assert t.net_pips[0] != pytest.approx(22.0, abs=1e-9)


def test_reversal_exit_reason_is_reverse_not_signal() -> None:
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.SHORT, 1.0)})
    result = backtest_signals(sig, c)
    assert result.trades.exit_reason[0] == "reverse"


def test_non_reversal_exit_reason_is_signal_not_reverse() -> None:
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    assert result.trades.exit_reason[0] == "signal"


def test_end_of_data_close_uses_last_close_not_last_open() -> None:
    """A mutant that closes at open[n-1] instead of close[n-1] must fail this."""
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0)})
    result = backtest_signals(sig, c)
    t = result.trades
    assert len(t) == 1
    assert t.exit_price[0] == pytest.approx(_EUR_CLOSES[4], abs=1e-9)
    assert t.exit_price[0] != pytest.approx(_EUR_OPENS[4], abs=1e-9)
    assert bool(t.end_of_data[0]) is True
    assert t.exit_signal_index[0] == -1


# ---------------------------------------------------------------------------
# No Python loop over candles (vectorized)
# ---------------------------------------------------------------------------


def test_backtest_signals_has_no_python_loop_over_candles(monkeypatch) -> None:
    def _boom(self, item):
        raise AssertionError("Candles.__getitem__ must not be used by backtest_signals")

    monkeypatch.setattr(Candles, "__getitem__", _boom)

    n = 200_000
    rng = np.random.default_rng(0)
    opens = 1.1 + np.cumsum(rng.normal(0, 0.00005, n))
    closes = opens + rng.normal(0, 0.00002, n)
    c = _candles(opens, closes)

    action = np.zeros(n, dtype=np.int8)
    action[1 : n - 1 : 97] = Signals.LONG
    action[50 : n - 1 : 97] = Signals.CLOSE
    sig = Signals(action)

    start = time.perf_counter()
    result = backtest_signals(sig, c, spread_pips=0.5)
    elapsed = time.perf_counter() - start

    assert elapsed < 0.5, f"backtest_signals took {elapsed:.3f}s on {n} candles"
    assert len(result.trades) > 0


# ---------------------------------------------------------------------------
# backtest() = compute_signals() + backtest_signals()
# ---------------------------------------------------------------------------


def test_backtest_runs_algorithm_then_backtests() -> None:
    class _Algo:
        name = "const_algo"

        def signals(self, candles):
            n = len(candles)
            action = np.zeros(n, dtype=np.int8)
            action[0] = Signals.LONG
            action[2] = Signals.CLOSE
            return Signals(action)

    c = _eur_candles()
    result = backtest(_Algo(), c)
    assert len(result.trades) == 1
    assert result.trades.net_pips[0] == pytest.approx(20.0, abs=1e-9)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def test_backtest_signals_requires_candles_instance() -> None:
    sig = _signals(5, {})
    with pytest.raises(TypeError, match="Candles"):
        backtest_signals(sig, [1, 2, 3])


def test_backtest_signals_requires_signals_instance() -> None:
    c = _eur_candles()
    with pytest.raises(TypeError, match="Signals"):
        backtest_signals([0, 0, 0, 0, 0], c)


def test_backtest_signals_length_mismatch_raises() -> None:
    c = _eur_candles()
    sig = Signals(np.zeros(4, dtype=np.int8))
    with pytest.raises(ValueError, match="length"):
        backtest_signals(sig, c)


def test_backtest_signals_rejects_non_finite_spread() -> None:
    c = _eur_candles()
    sig = _signals(5, {})
    with pytest.raises(ValueError, match="spread_pips"):
        backtest_signals(sig, c, spread_pips=float("nan"))


def test_backtest_signals_rejects_bad_spread_type() -> None:
    c = _eur_candles()
    sig = _signals(5, {})
    with pytest.raises(TypeError, match="spread_pips"):
        backtest_signals(sig, c, spread_pips="1.0")


def test_backtest_signals_rejects_non_positive_pip_size() -> None:
    c = _eur_candles()
    sig = _signals(5, {})
    with pytest.raises(ValueError, match="pip_size"):
        backtest_signals(sig, c, pip_size=0.0)


def test_backtest_signals_rejects_negative_pip_size() -> None:
    c = _eur_candles()
    sig = _signals(5, {})
    with pytest.raises(ValueError, match="pip_size"):
        backtest_signals(sig, c, pip_size=-0.0001)


def test_backtest_signals_rejects_bad_pip_size_type() -> None:
    c = _eur_candles()
    sig = _signals(5, {})
    with pytest.raises(TypeError, match="pip_size"):
        backtest_signals(sig, c, pip_size="x")


def test_backtest_signals_rejects_empty_candles() -> None:
    c = Candles(
        time=np.array([], dtype="datetime64[s]"),
        open=np.array([], dtype=np.float64),
        high=np.array([], dtype=np.float64),
        low=np.array([], dtype=np.float64),
        close=np.array([], dtype=np.float64),
        volume=np.array([], dtype=np.int64),
        instrument="EUR_USD",
        granularity="M1",
    )
    sig = Signals(np.zeros(0, dtype=np.int8))
    with pytest.raises(ValueError, match="at least one candle"):
        backtest_signals(sig, c)
