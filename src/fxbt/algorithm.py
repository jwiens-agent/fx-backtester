"""Algorithm base class and compute_signals() (docs/PLAN.md §3.4).

Subclassing `Algorithm` is optional (D4, duck typing): any plain class
with a callable `signals(candles)` method or a callable
`on_candle(i, candles)` method works with `compute_signals`.
"""

from __future__ import annotations

import re

import numpy as np

from fxbt.candles import Candles
from fxbt.signals import Signals

_CAMEL_BOUNDARY_RE = re.compile(r"(?<!^)(?=[A-Z])")


class Algorithm:
    """Optional convenience base class for the per-candle contract.

    Provides no behavior of its own beyond documenting the contract:
    override `signals` (preferred, vectorized) or `on_candle` (slower,
    per-candle). `reset()` is called once before each run when the
    `on_candle` form is used.
    """

    name: str | None = None

    def reset(self) -> None:
        """Called once before each run. Override to clear per-run state."""

    def on_candle(self, i: int, candles: Candles):
        raise NotImplementedError


def _algo_name(algo: object) -> str:
    name = getattr(algo, "name", None)
    if name:
        return str(name)
    cls_name = type(algo).__name__
    return _CAMEL_BOUNDARY_RE.sub("_", cls_name).lower()


def _normalize_on_candle_result(result: object, i: int, name: str) -> tuple[object, float]:
    """Normalize an `on_candle` return value to an `(action, size)` pair.

    Accepts `None`, a bare action (`Signals.LONG`, etc.), or an
    `(action, size)` tuple.
    """
    if result is None:
        return Signals.NONE, 1.0
    if isinstance(result, tuple):
        if len(result) != 2:
            raise ValueError(
                f"{name}: on_candle() must return None, an action, or an "
                f"(action, size) tuple; got a tuple of length {len(result)} at index {i}"
            )
        action, size = result
        return action, size
    return result, 1.0


def compute_signals(algo: object, candles: Candles) -> Signals:
    """Compute a `Signals` object for `algo` over `candles` (docs/PLAN.md §3.4).

    Calls `algo.signals(candles)` when the class has a callable `signals`
    attribute, and otherwise loops `algo.on_candle(i, candles[: i + 1])`
    over prefix views. If the class has neither, raises `TypeError`. The
    result's length must equal `len(candles)`, otherwise `ValueError`
    naming the algorithm.
    """
    name = _algo_name(algo)
    signals_fn = getattr(algo, "signals", None)
    on_candle_fn = getattr(algo, "on_candle", None)

    if callable(signals_fn):
        result = signals_fn(candles)
        if not isinstance(result, Signals):
            raise TypeError(
                f"{name}: signals() must return a fxbt.Signals instance, "
                f"got {type(result).__name__}"
            )
    elif callable(on_candle_fn):
        reset_fn = getattr(algo, "reset", None)
        if callable(reset_fn):
            reset_fn()
        n = len(candles)
        action = np.full(n, Signals.NONE, dtype=np.int8)
        size = np.ones(n, dtype=np.float64)
        for i in range(n):
            raw = on_candle_fn(i, candles[: i + 1])
            act, sz = _normalize_on_candle_result(raw, i, name)
            action[i] = act
            size[i] = sz
        result = Signals(action, size=size)
    else:
        raise TypeError(
            f"{name}: algorithm has neither a callable signals() nor on_candle() method"
        )

    if len(result) != len(candles):
        raise ValueError(
            f"{name}: signals length {len(result)} does not match candles length {len(candles)}"
        )
    return result
