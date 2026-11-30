"""Example 1: SMA crossover (docs/PLAN.md §8 T7, contract §3.4).

The first built-in algorithm. It is intentionally the simplest of the
three examples: two simple moving averages of `close`, long when the
fast one crosses above the slow one, short when it crosses below.
There is no explicit exit signal; the opposite entry reverses the
position (the engine's state machine per §3.5), and the position is
closed at the last close if still open at the end of data.
"""

from __future__ import annotations

import operator

from fxbt.candles import Candles
from fxbt.indicators import cross_above, cross_below, sma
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


class SmaCross:
    """Long on a fast/slow SMA golden cross, short on a death cross.

    Params:
        fast: the fast SMA window (default 10). Must be a positive int.
        slow: the slow SMA window (default 30). Must be a positive int
            and strictly greater than `fast`.

    Entries always use size 1.0 (the SPEC's "multiplier 1" for this
    example). No lookahead: both SMAs are computed from `fxbt.indicators`,
    which only ever look at indices `<= i` (docs/PLAN.md §3.4), and
    `cross_above`/`cross_below` are `False` wherever either SMA is still
    `NaN` during warm-up, so the warm-up period produces no signals.
    """

    name = "sma_cross"

    def __init__(self, fast: int = 10, slow: int = 30) -> None:
        fast = _validate_positive_int("fast", fast)
        slow = _validate_positive_int("slow", slow)
        if fast >= slow:
            raise ValueError(f"fast must be < slow, got fast={fast}, slow={slow}")
        self.fast = fast
        self.slow = slow

    def signals(self, candles: Candles) -> Signals:
        fast_sma = sma(candles.close, self.fast)
        slow_sma = sma(candles.close, self.slow)
        long_entry = cross_above(fast_sma, slow_sma)
        short_entry = cross_below(fast_sma, slow_sma)
        return Signals.from_masks(len(candles), long_entry=long_entry, short_entry=short_entry)
