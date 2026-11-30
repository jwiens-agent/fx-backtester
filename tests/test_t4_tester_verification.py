"""Independent tester verification for T4 (card t_5d6e4c6f).

Written by the tester, not the implementer, to probe behavior that the
developer's own suite (tests/test_engine.py) does not already pin down:
reversal size independence, signal_index vs entry_index semantics, the
reversal "same index/price" contract clause, cumulative pips across
non-adjacent trades, NaN-size-at-non-entry legality (explicitly called
out in docs/PLAN.md and the tester handoff), and a couple of additional
mutant-style probes.
"""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.candles import Candles
from fxbt.engine import backtest_signals
from fxbt.signals import Signals

# ---------------------------------------------------------------------------
# Helpers (mirroring tests/test_engine.py's own helpers)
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
    action = np.zeros(n, dtype=np.int8)
    size = np.ones(n, dtype=np.float64)
    for i, (act, sz) in entries.items():
        action[i] = act
        size[i] = sz
    return Signals(action, size=size)


_EUR_OPENS = [1.1000, 1.1010, 1.1020, 1.1030, 1.1040]
_EUR_CLOSES = [o + 0.0005 for o in _EUR_OPENS]


def _eur_candles() -> Candles:
    return _candles(_EUR_OPENS, _EUR_CLOSES)


# ---------------------------------------------------------------------------
# Reversal: size of the new trade is independent of the old trade's size
# ---------------------------------------------------------------------------


def test_reversal_new_trade_size_is_from_its_own_signal_not_the_old_one() -> None:
    """LONG@0 size 5, SHORT@2 size 3: trade 1 size must be 5, trade 2 size 3.

    A mutant that reuses the closed trade's size for the new reversed
    trade (or always reuses the very first entry's size) would give 5/5
    or some other wrong pairing here.
    """
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 5.0), 2: (Signals.SHORT, 3.0)})
    result = backtest_signals(sig, c)
    t = result.trades
    assert len(t) == 2
    assert t.size[0] == pytest.approx(5.0, abs=1e-9)
    assert t.size[1] == pytest.approx(3.0, abs=1e-9)
    # gross must scale off the matching size, not the other trade's.
    assert t.gross_pips[0] == pytest.approx(20.0 * 5.0, abs=1e-9)
    assert t.gross_pips[1] == pytest.approx(-15.0 * 3.0, abs=1e-9)


# ---------------------------------------------------------------------------
# signal_index vs entry_index / exit_signal_index vs exit_index semantics
# ---------------------------------------------------------------------------


def test_signal_index_is_the_event_index_not_the_fill_index() -> None:
    """§3.5 rule 3: `entry_index = E[k]+1` but `signal_index` is `E[k]` itself."""
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    t = result.trades
    assert t.signal_index[0] == 0
    assert t.entry_index[0] == 1
    assert t.signal_index[0] != t.entry_index[0]


def test_exit_signal_index_is_the_closing_event_not_the_fill_index() -> None:
    """A non-end-of-data close's `exit_signal_index` is the CLOSE/reverse
    candle index (`E[k]`), while `exit_index` is the fill index (`E[k]+1`).
    """
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    t = result.trades
    assert t.exit_signal_index[0] == 2
    assert t.exit_index[0] == 3
    assert t.exit_signal_index[0] != t.exit_index[0]


# ---------------------------------------------------------------------------
# Reversal contract clause: "the new trade opens at the same index and price"
# ---------------------------------------------------------------------------


def test_reversal_new_trade_opens_at_exact_same_index_and_price_as_old_exit() -> None:
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.SHORT, 1.0)})
    result = backtest_signals(sig, c)
    t = result.trades
    assert len(t) == 2
    assert t.exit_index[0] == t.entry_index[1]
    assert t.exit_price[0] == pytest.approx(t.entry_price[1], abs=1e-12)
    assert t.exit_signal_index[0] == t.signal_index[1]


# ---------------------------------------------------------------------------
# Cumulative pips across independent (non-reversal) trades
# ---------------------------------------------------------------------------


def test_cum_pips_accumulates_across_independent_sequential_trades() -> None:
    """Two fully separate (non-reversal) trades: LONG/CLOSE then SHORT/CLOSE.

    cum_pips must be the running sum in exit order, not reset per trade
    and not conflated with the (unrelated) reversal case.
    """
    c = _candles([1.0 + 0.001 * i for i in range(7)])
    sig = _signals(
        7,
        {
            0: (Signals.LONG, 1.0),
            2: (Signals.CLOSE, 1.0),
            3: (Signals.SHORT, 1.0),
            5: (Signals.CLOSE, 1.0),
        },
    )
    result = backtest_signals(sig, c)
    t = result.trades
    assert len(t) == 2
    expected_cum_1 = t.net_pips[0]
    expected_cum_2 = t.net_pips[0] + t.net_pips[1]
    assert t.cum_pips[0] == pytest.approx(expected_cum_1, abs=1e-9)
    assert t.cum_pips[1] == pytest.approx(expected_cum_2, abs=1e-9)


# ---------------------------------------------------------------------------
# NaN size at a non-entry bar is explicitly legal
# ---------------------------------------------------------------------------


def test_nan_size_at_non_entry_bar_does_not_raise_and_does_not_affect_result() -> None:
    """docs/PLAN.md and the tester handoff: the engine never reads `size`
    at a non-entry index, so NaN there must be harmless.
    """
    c = _eur_candles()
    n = 5
    action = np.zeros(n, dtype=np.int8)
    action[0] = Signals.LONG
    action[2] = Signals.CLOSE
    size = np.array([1.0, np.nan, 1.0, np.nan, np.nan], dtype=np.float64)
    sig = Signals(action, size=size)  # must not raise despite NaNs at non-entry bars
    result = backtest_signals(sig, c)
    t = result.trades
    assert len(t) == 1
    assert t.size[0] == pytest.approx(1.0, abs=1e-9)
    assert t.net_pips[0] == pytest.approx(20.0, abs=1e-9)


# ---------------------------------------------------------------------------
# Redundant SHORT (mirror of the developer's redundant-LONG test)
# ---------------------------------------------------------------------------


def test_redundant_short_keeps_original_size_too() -> None:
    """The developer's test only exercises redundant LONG; SHORT must be
    symmetric (the absolute state machine treats both signs the same way).
    """
    c = _eur_candles()
    sig = _signals(
        5,
        {
            0: (Signals.SHORT, 1.0),
            1: (Signals.SHORT, 9.0),
            2: (Signals.CLOSE, 1.0),
        },
    )
    result = backtest_signals(sig, c)
    t = result.trades
    assert len(t) == 1
    assert t.size[0] == pytest.approx(1.0, abs=1e-9)
    assert t.signal_index[0] == 0


# ---------------------------------------------------------------------------
# Default (non-JPY) pip size actually matches fallback_pip_size
# ---------------------------------------------------------------------------


def test_default_pip_size_for_eur_usd_matches_fallback() -> None:
    from fxbt.instruments import fallback_pip_size

    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c)
    assert result.pip_size == pytest.approx(fallback_pip_size("EUR_USD"), abs=1e-12)
    assert result.pip_size == pytest.approx(0.0001, abs=1e-12)


# ---------------------------------------------------------------------------
# Length mismatch: the other direction (signals longer than candles)
# ---------------------------------------------------------------------------


def test_backtest_signals_length_mismatch_raises_when_signals_longer() -> None:
    c = _eur_candles()  # 5 candles
    sig = Signals(np.zeros(6, dtype=np.int8))
    with pytest.raises(ValueError, match="length"):
        backtest_signals(sig, c)


# ---------------------------------------------------------------------------
# spread_pips=0.0 is accepted (boundary of "finite", not just the happy path)
# ---------------------------------------------------------------------------


def test_zero_spread_pips_is_accepted_and_has_no_cost() -> None:
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c, spread_pips=0.0)
    t = result.trades
    assert t.spread_cost_pips[0] == pytest.approx(0.0, abs=1e-12)
    assert t.net_pips[0] == pytest.approx(t.gross_pips[0], abs=1e-12)


# ---------------------------------------------------------------------------
# Negative spread_pips is a real number too (finite, just unusual) — the
# contract only requires finiteness, not non-negativity, so it must not raise.
# ---------------------------------------------------------------------------


def test_negative_spread_pips_is_finite_and_accepted() -> None:
    c = _eur_candles()
    sig = _signals(5, {0: (Signals.LONG, 1.0), 2: (Signals.CLOSE, 1.0)})
    result = backtest_signals(sig, c, spread_pips=-1.0)
    t = result.trades
    # net = gross - (spread_pips * size) = gross - (-1 * 1) = gross + 1
    assert t.net_pips[0] == pytest.approx(t.gross_pips[0] + 1.0, abs=1e-9)


# ---------------------------------------------------------------------------
# Three-way reversal chain with distinct sizes: pins size provenance across
# *two* consecutive reversals, not just one (stronger than the two-trade
# case above — a mutant that happens to work for exactly one reversal by
# off-by-one luck would still be caught here).
# ---------------------------------------------------------------------------


def test_reversal_chain_each_trade_keeps_its_own_distinct_size() -> None:
    c = _candles([1.0 + 0.001 * i for i in range(6)])
    sig = _signals(
        6,
        {
            0: (Signals.LONG, 2.0),
            2: (Signals.SHORT, 7.0),
            4: (Signals.LONG, 11.0),
        },
    )
    result = backtest_signals(sig, c)
    t = result.trades
    assert len(t) == 3
    assert list(t.size) == pytest.approx([2.0, 7.0, 11.0], abs=1e-9)
    assert list(t.direction) == [1, -1, 1]
