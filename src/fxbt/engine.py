"""Engine: fills and trade accounting (docs/PLAN.md §3.5, AC6).

`backtest_signals` turns a `Signals` series into `Trades` using a single
state machine walked over the *events* (candles with a non-NONE action),
not over every candle. Everything after locating the events is plain
numpy array arithmetic: `np.flatnonzero`, fancy indexing, `np.where` and
`np.cumsum`. There is no Python loop over candles or events.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fxbt.algorithm import compute_signals
from fxbt.candles import Candles
from fxbt.instruments import fallback_pip_size
from fxbt.signals import Signals

_EXIT_REASON_DTYPE = "<U11"  # fits "end_of_data" (11 chars), "reverse", "signal"


@dataclass(frozen=True)
class Trades:
    """A struct of numpy arrays, one row per trade, in exit order (docs/PLAN.md §3.5)."""

    direction: np.ndarray  # int8, +1 long / -1 short
    size: np.ndarray  # float64
    signal_index: np.ndarray  # int64, the entry signal's candle index
    entry_index: np.ndarray  # int64
    entry_price: np.ndarray  # float64
    exit_signal_index: np.ndarray  # int64, -1 for an end-of-data close
    exit_index: np.ndarray  # int64
    exit_price: np.ndarray  # float64
    exit_reason: np.ndarray  # str array: "signal" | "reverse" | "end_of_data"
    pips: np.ndarray  # float64
    gross_pips: np.ndarray  # float64
    spread_cost_pips: np.ndarray  # float64
    net_pips: np.ndarray  # float64
    cum_pips: np.ndarray  # float64, running sum of net_pips in exit order
    end_of_data: np.ndarray  # bool

    def __len__(self) -> int:
        return len(self.direction)


@dataclass(frozen=True)
class BacktestResult:
    """The result of one backtest run (docs/PLAN.md §3.5)."""

    candles: Candles
    trades: Trades
    pip_size: float
    spread_pips: float
    ignored_last_signal: bool


def _empty_trades() -> Trades:
    return Trades(
        direction=np.zeros(0, dtype=np.int8),
        size=np.zeros(0, dtype=np.float64),
        signal_index=np.zeros(0, dtype=np.int64),
        entry_index=np.zeros(0, dtype=np.int64),
        entry_price=np.zeros(0, dtype=np.float64),
        exit_signal_index=np.zeros(0, dtype=np.int64),
        exit_index=np.zeros(0, dtype=np.int64),
        exit_price=np.zeros(0, dtype=np.float64),
        exit_reason=np.zeros(0, dtype=_EXIT_REASON_DTYPE),
        pips=np.zeros(0, dtype=np.float64),
        gross_pips=np.zeros(0, dtype=np.float64),
        spread_cost_pips=np.zeros(0, dtype=np.float64),
        net_pips=np.zeros(0, dtype=np.float64),
        cum_pips=np.zeros(0, dtype=np.float64),
        end_of_data=np.zeros(0, dtype=bool),
    )


def _validate_spread_pips(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float | np.integer | np.floating):
        raise TypeError(f"spread_pips must be a real number, got {type(value).__name__}")
    value = float(value)
    if not np.isfinite(value):
        raise ValueError(f"spread_pips must be finite, got {value!r}")
    return value


def _validate_pip_size(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float | np.integer | np.floating):
        raise TypeError(f"pip_size must be a real number, got {type(value).__name__}")
    value = float(value)
    if not (np.isfinite(value) and value > 0):
        raise ValueError(f"pip_size must be a positive, finite number, got {value!r}")
    return value


def _compute_trades(
    event_idx: np.ndarray,
    action: np.ndarray,
    size_all: np.ndarray,
    candles: Candles,
    pip_size: float,
    spread_pips: float,
) -> Trades:
    n = len(candles)
    if event_idx.size == 0:
        return _empty_trades()

    action_e = action[event_idx]
    # The state *after* each event is absolute: LONG -> +1, SHORT -> -1,
    # CLOSE -> 0. Signals.LONG/SHORT are already encoded as +1/-1 (see
    # fxbt.signals.Signals), so only CLOSE (encoded as 2) needs remapping.
    state = np.where(action_e == Signals.CLOSE, 0, action_e).astype(np.int8)
    prev_state = np.empty_like(state)
    prev_state[0] = 0
    prev_state[1:] = state[:-1]

    # A trade opens when the state becomes a new nonzero value, and
    # closes when a nonzero state changes (to zero, or to the opposite
    # nonzero value on a reversal). Both can fire at the same event (a
    # reversal), in which case the close pairs with the previously open
    # trade and the open starts a new one at the same index/price.
    open_mask = (state != 0) & (state != prev_state)
    close_mask = (prev_state != 0) & (state != prev_state)

    entry_signal_index = event_idx[open_mask]
    entry_index = entry_signal_index + 1
    entry_price = candles.open[entry_index]
    entry_size = size_all[entry_signal_index]
    direction = state[open_mask]

    exit_signal_index_c = event_idx[close_mask]
    exit_index_c = exit_signal_index_c + 1
    exit_price_c = candles.open[exit_index_c]
    is_reverse = state[close_mask] == -prev_state[close_mask]
    exit_reason_c = np.where(is_reverse, "reverse", "signal").astype(_EXIT_REASON_DTYPE)
    end_of_data_c = np.zeros(exit_signal_index_c.shape, dtype=bool)

    # Only one position is ever open at a time, so at most one trade
    # (the last one opened) can still be open when the events run out.
    # That happens exactly when the final state is nonzero.
    if state[-1] != 0:
        exit_signal_index = np.concatenate([exit_signal_index_c, [-1]])
        exit_index = np.concatenate([exit_index_c, [n - 1]])
        exit_price = np.concatenate([exit_price_c, [candles.close[n - 1]]])
        exit_reason = np.concatenate([exit_reason_c, ["end_of_data"]]).astype(_EXIT_REASON_DTYPE)
        end_of_data = np.concatenate([end_of_data_c, [True]])
    else:
        exit_signal_index = exit_signal_index_c
        exit_index = exit_index_c
        exit_price = exit_price_c
        exit_reason = exit_reason_c
        end_of_data = end_of_data_c

    pips = direction.astype(np.float64) * (exit_price - entry_price) / pip_size
    gross_pips = pips * entry_size
    spread_cost_pips = spread_pips * entry_size
    net_pips = gross_pips - spread_cost_pips
    cum_pips = np.cumsum(net_pips)

    return Trades(
        direction=direction.astype(np.int8),
        size=entry_size.astype(np.float64),
        signal_index=entry_signal_index.astype(np.int64),
        entry_index=entry_index.astype(np.int64),
        entry_price=entry_price.astype(np.float64),
        exit_signal_index=exit_signal_index.astype(np.int64),
        exit_index=exit_index.astype(np.int64),
        exit_price=exit_price.astype(np.float64),
        exit_reason=exit_reason,
        pips=pips,
        gross_pips=gross_pips,
        spread_cost_pips=spread_cost_pips,
        net_pips=net_pips,
        cum_pips=cum_pips,
        end_of_data=end_of_data,
    )


def backtest_signals(
    signals: Signals,
    candles: Candles,
    *,
    spread_pips: float = 0.0,
    pip_size: float | None = None,
) -> BacktestResult:
    """Turn `signals` over `candles` into a `BacktestResult` (docs/PLAN.md §3.5).

    A signal at index `i` fills at `open[i + 1]`. A signal on the last
    candle cannot fill: it is ignored and `result.ignored_last_signal`
    is set. Only one position is open at a time; an opposite open
    reverses it. A position still open at the end of the data closes at
    the last close and is flagged `end_of_data`.
    """
    if not isinstance(candles, Candles):
        raise TypeError(f"candles must be a fxbt.Candles instance, got {type(candles).__name__}")
    if not isinstance(signals, Signals):
        raise TypeError(f"signals must be a fxbt.Signals instance, got {type(signals).__name__}")

    n = len(candles)
    if n == 0:
        raise ValueError("candles must have at least one candle")
    if len(signals) != n:
        raise ValueError(f"signals length {len(signals)} does not match candles length {n}")

    spread_pips = _validate_spread_pips(spread_pips)
    if pip_size is None:
        pip_size = fallback_pip_size(candles.instrument)
    else:
        pip_size = _validate_pip_size(pip_size)

    action = signals.action
    ignored_last_signal = bool(action[n - 1] != Signals.NONE)

    event_idx = np.flatnonzero(action != Signals.NONE)
    if event_idx.size and event_idx[-1] == n - 1:
        # A signal on the last candle cannot fill (no open[n]); drop it
        # from the event sequence the state machine walks.
        event_idx = event_idx[:-1]

    trades = _compute_trades(event_idx, action, signals.size, candles, pip_size, spread_pips)

    return BacktestResult(
        candles=candles,
        trades=trades,
        pip_size=pip_size,
        spread_pips=spread_pips,
        ignored_last_signal=ignored_last_signal,
    )


def backtest(
    algo: object,
    candles: Candles,
    *,
    spread_pips: float = 0.0,
    pip_size: float | None = None,
) -> BacktestResult:
    """`compute_signals(algo, candles)` followed by `backtest_signals(...)`."""
    signals = compute_signals(algo, candles)
    return backtest_signals(signals, candles, spread_pips=spread_pips, pip_size=pip_size)
