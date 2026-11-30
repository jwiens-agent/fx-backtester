"""Stats and equity curve (docs/PLAN.md §3.6).

`compute_stats` summarizes a `BacktestResult`'s trades into a dict of
plain Python scalars (never numpy scalar types, so the values serialize
to JSON/CSV without a custom encoder). `equity_curve` returns the
realized-only cumulative-pips curve (D8): no mark-to-market of an open
position, drawdown is on the closed-trade curve only.

`compute_stats` classifies wins/losses/breakeven, and computes every
derived stat from them, on `round(net_pips, 6)` rather than the raw
`net_pips` (D1, owner decision on PR #9: see the `compute_stats`
docstring below). `net_pips` itself, and the equity curve, stay
unrounded (D8); only the stats summary's own view of the values is
rounded.

Both functions are pure numpy; there is no Python loop over trades.
"""

from __future__ import annotations

import numpy as np

from fxbt.engine import BacktestResult
from fxbt.timeutil import to_iso


def _opt_float(value: float | None) -> float | None:
    if value is None:
        return None
    return float(value)


def compute_stats(result: BacktestResult) -> dict:
    """Return the summary stats dict for `result` (docs/PLAN.md §3.6).

    Uses exactly the keys documented in §3.6, with `None` where noted
    (no trades, no wins, no losses). All values are plain Python
    `int`/`float`/`str`/`bool`/`None`, never numpy scalar types.

    D1 (owner decision, PR #9, "option A"): wins/losses/breakeven are
    classified on `round(net_pips, 6)`, the same rounding
    docs/PLAN.md §3.13 uses when writing `trades.csv`/`run.json`, not
    on the raw float `net_pips`. A trade whose price move exactly
    equals the spread cost can land on a few times 1e-13 pips instead
    of an exact 0.0 because of ordinary float arithmetic; rounding
    first means that trade is breakeven here exactly when it displays
    as 0.0 pips in the reports, instead of being an arbitrary win or
    loss that disagrees with what the report shows. `win_rate`,
    `avg_win`, `avg_loss`, `profit_factor`, `best_trade`,
    `worst_trade` and `max_drawdown_pips` are all derived from the
    same rounded values, so the whole summary stays consistent.
    """
    if not isinstance(result, BacktestResult):
        raise TypeError(
            f"result must be a fxbt.BacktestResult instance, got {type(result).__name__}"
        )

    candles = result.candles
    n = len(candles)
    if n == 0:
        raise ValueError("result.candles must have at least one candle")

    trades = result.trades
    n_trades = len(trades)

    # D1 (owner decision, PR #9): classify wins/losses/breakeven on
    # `round(net_pips, 6)`, the same rounding docs/PLAN.md §3.13 uses
    # for report output, instead of the raw float `net_pips`. Without
    # this, a trade whose price move exactly equals the spread cost
    # comes out as a few times 1e-13 pips of float noise instead of an
    # exact 0.0, so it is misclassified as a win or a loss and
    # `trades.csv` (rounded to 6 dp there too) disagrees with the
    # summary. Every derived stat below (win_rate, avg_win, avg_loss,
    # profit_factor, best/worst trade, drawdown) is computed from this
    # same rounded `net` array, so the whole summary is internally
    # consistent. The engine (T4) and `trades.net_pips`/`cum_pips`
    # themselves are unchanged; only this function's own view of the
    # values is rounded.
    net = np.round(trades.net_pips, 6)

    wins_mask = net > 0
    losses_mask = net < 0
    breakeven_mask = net == 0

    n_wins = int(np.count_nonzero(wins_mask))
    n_losses = int(np.count_nonzero(losses_mask))
    n_breakeven = int(np.count_nonzero(breakeven_mask))

    total_pips = float(np.sum(net)) if n_trades else 0.0

    win_rate = (n_wins / n_trades) if n_trades else None
    avg_win = float(np.mean(net[wins_mask])) if n_wins else None
    avg_loss = float(np.mean(net[losses_mask])) if n_losses else None

    sum_wins = float(np.sum(net[wins_mask])) if n_wins else 0.0
    sum_losses_abs = float(np.sum(np.abs(net[losses_mask]))) if n_losses else 0.0
    profit_factor = (sum_wins / sum_losses_abs) if n_losses else None

    if n_trades:
        # Drawdown is computed on the rounded-net curve too, so it
        # agrees with wins/losses/breakeven above and with the rounded
        # values that end up in trades.csv/run.json (§3.13).
        curve = np.concatenate([[0.0], np.cumsum(net)])
        running_peak = np.maximum.accumulate(curve)
        drawdown = running_peak - curve
        max_drawdown_pips = float(np.max(drawdown))
        best_trade = float(np.max(net))
        worst_trade = float(np.min(net))
    else:
        max_drawdown_pips = 0.0
        best_trade = None
        worst_trade = None

    long_trades = int(np.count_nonzero(trades.direction == 1))
    short_trades = int(np.count_nonzero(trades.direction == -1))

    end_of_data_closes = int(np.count_nonzero(trades.end_of_data))

    return {
        "candles": int(n),
        "trades": int(n_trades),
        "long_trades": long_trades,
        "short_trades": short_trades,
        "wins": n_wins,
        "losses": n_losses,
        "breakeven": n_breakeven,
        "total_pips": total_pips,
        "win_rate": _opt_float(win_rate),
        "avg_win": _opt_float(avg_win),
        "avg_loss": _opt_float(avg_loss),
        "profit_factor": _opt_float(profit_factor),
        "max_drawdown_pips": max_drawdown_pips,
        "best_trade": _opt_float(best_trade),
        "worst_trade": _opt_float(worst_trade),
        "end_of_data_closes": end_of_data_closes,
        "first_time": to_iso(candles.time[0]),
        "last_time": to_iso(candles.time[n - 1]),
        "ignored_last_signal": bool(result.ignored_last_signal),
    }


def equity_curve(result: BacktestResult) -> tuple[np.ndarray, np.ndarray]:
    """Return the realized-only equity curve `(time, cum_pips)` (§3.6).

    One point at `time[0]` with value 0, one point at each trade's exit
    time (in exit order, i.e. `trades.cum_pips` order), and a final
    point at `time[n - 1]` carrying the last value forward. Equity is
    realized (closed-trade) cumulative pips only (D8): an open position
    at the end of the data that was *not* closed (which cannot happen
    here, since the engine always closes at end of data) would not be
    marked to market.

    D2 (owner decision, PR #9): when the last trade's exit is already
    at `time[n - 1]` (every end-of-data close is exactly this), that
    exit point *is* the final point, and no extra carry-forward point
    is appended after it. Appending one would just repeat the same
    `(time[n - 1], last_value)` pair a second time. So the curve has
    `len(trades) + 1` points in that case, and `len(trades) + 2`
    points when the last exit is before `time[n - 1]` (the usual case,
    since there is no matching candle to fill the gap otherwise).
    `cum_pips` itself is never rounded here (D8); see `compute_stats`'s
    docstring for the separate D1 rounding used only for stat
    classification.
    """
    if not isinstance(result, BacktestResult):
        raise TypeError(
            f"result must be a fxbt.BacktestResult instance, got {type(result).__name__}"
        )

    candles = result.candles
    n = len(candles)
    if n == 0:
        raise ValueError("result.candles must have at least one candle")

    trades = result.trades
    last_time = candles.time[n - 1]

    time_points = [candles.time[0:1], candles.time[trades.exit_index]]
    value_points = [np.zeros(1, dtype=np.float64), trades.cum_pips]

    last_value = float(trades.cum_pips[-1]) if len(trades) else 0.0
    if len(trades) == 0 or trades.exit_index[-1] != n - 1:
        time_points.append(np.array([last_time], dtype=candles.time.dtype))
        value_points.append(np.array([last_value], dtype=np.float64))

    time_arr = np.concatenate(time_points).astype("datetime64[s]")
    cum_pips_arr = np.concatenate(value_points).astype(np.float64)
    return time_arr, cum_pips_arr
