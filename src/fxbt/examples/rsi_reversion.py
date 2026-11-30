"""Example 2: RSI mean reversion (docs/PLAN.md §8 T16, contract §3.4).

The second built-in algorithm. A single Wilder RSI (`fxbt.indicators.rsi`)
drives everything: it opens a position when RSI is deep in oversold or
overbought territory (expecting it to revert) and closes that position
once RSI has reverted back through the neutral midline.
"""

from __future__ import annotations

import operator

import numpy as np

from fxbt.candles import Candles
from fxbt.indicators import cross_above, cross_below, rsi
from fxbt.signals import Signals


def _validate_positive_int(name: str, value: object) -> int:
    """Validate a strictly-positive int parameter with a clear message.

    Rejects `bool` (which satisfies `operator.index` but is never a
    sane window length) and any non-integer (e.g. `float`, `str`)
    before the `>= 1` check, so every bad-type input gets a `TypeError`
    and every bad-value input gets a `ValueError`.
    """
    if isinstance(value, bool):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    try:
        value = operator.index(value)
    except TypeError:
        raise TypeError(f"{name} must be an int, got {type(value).__name__}") from None
    if value < 1:
        raise ValueError(f"{name} must be >= 1, got {value}")
    return value


def _validate_level(name: str, value: object) -> float:
    """Validate an RSI threshold parameter (an int or float, finite).

    Rejects `bool` (never a sane RSI level) and anything that is not a
    plain `int`/`float` (e.g. `str`), before the finiteness check, so
    every bad-type input gets a `TypeError` and every bad-value input
    (NaN, +-inf) gets a `ValueError`.
    """
    if isinstance(value, bool):
        raise TypeError(f"{name} must be an int or float, got {type(value).__name__}")
    if not isinstance(value, int | float):
        raise TypeError(f"{name} must be an int or float, got {type(value).__name__}")
    value = float(value)
    if not np.isfinite(value):
        raise ValueError(f"{name} must be finite, got {value}")
    return value


class RsiReversion:
    """Long when RSI is oversold, short when overbought, exit at the midline.

    Params:
        period: the Wilder RSI window (default 14). Must be a positive int.
        oversold: the RSI level below which a long is opened (default 30).
        overbought: the RSI level above which a short is opened (default 70).
            Must be strictly greater than `oversold`.
        midline: the neutral RSI level that closes an open position
            (default 50). Must lie strictly between `oversold` and
            `overbought`, otherwise a position could never actually
            revert back through it before the next entry fires.

    Entries always use size 1.0 (the SPEC's "multiplier 1" for this
    example). No lookahead: RSI is computed from `fxbt.indicators.rsi`,
    which only ever looks at indices `<= i` (docs/PLAN.md §3.4), and
    `cross_above`/`cross_below` are `False` wherever RSI is still `NaN`
    during warm-up, so the warm-up period produces no signals.

    The signal state is derived entirely from vectorized masks (no
    per-candle loop): `long_entry` fires where RSI crosses below
    `oversold`, `short_entry` fires where RSI crosses above
    `overbought`, and `exit` fires where RSI crosses either side of
    `midline` (closing a long on the way up, a short on the way down).
    `Signals.from_masks` makes an entry beat an exit on the same index
    (docs/PLAN.md §3.4); an exit mask that fires while flat is a no-op
    in the engine.
    """

    name = "rsi_reversion"

    def __init__(
        self,
        period: int = 14,
        oversold: float = 30,
        overbought: float = 70,
        midline: float = 50,
    ) -> None:
        period = _validate_positive_int("period", period)
        oversold = _validate_level("oversold", oversold)
        overbought = _validate_level("overbought", overbought)
        midline = _validate_level("midline", midline)
        if oversold >= overbought:
            raise ValueError(
                f"oversold must be < overbought, got oversold={oversold}, "
                f"overbought={overbought}"
            )
        if not (oversold < midline < overbought):
            raise ValueError(
                f"midline must be strictly between oversold and overbought, got "
                f"oversold={oversold}, midline={midline}, overbought={overbought}"
            )
        self.period = period
        self.oversold = oversold
        self.overbought = overbought
        self.midline = midline

    def signals(self, candles: Candles) -> Signals:
        rsi_vals = rsi(candles.close, self.period)
        n = len(candles)
        oversold_line = np.full(n, self.oversold, dtype=np.float64)
        overbought_line = np.full(n, self.overbought, dtype=np.float64)
        midline_line = np.full(n, self.midline, dtype=np.float64)

        long_entry = cross_below(rsi_vals, oversold_line)
        short_entry = cross_above(rsi_vals, overbought_line)
        close_long = cross_above(rsi_vals, midline_line)
        close_short = cross_below(rsi_vals, midline_line)
        exit_mask = close_long | close_short

        return Signals.from_masks(n, long_entry=long_entry, short_entry=short_entry, exit=exit_mask)
