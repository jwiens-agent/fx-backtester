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

# D2: snake_case for default algorithm names. Two passes handle acronym
# runs correctly: "SMACross" -> "sma_cross", "RSIReversion" ->
# "rsi_reversion", "DonchianAtr" -> "donchian_atr", "MyAlgo" -> "my_algo".
_ACRONYM_BOUNDARY_RE = re.compile(r"([A-Z]+)([A-Z][a-z])")
_CAMEL_BOUNDARY_RE = re.compile(r"([a-z0-9])([A-Z])")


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


def _to_snake_case(cls_name: str) -> str:
    """Convert a CamelCase class name to snake_case (D2, docs/PLAN.md §3.11)."""
    s = _ACRONYM_BOUNDARY_RE.sub(r"\1_\2", cls_name)
    s = _CAMEL_BOUNDARY_RE.sub(r"\1_\2", s)
    return s.lower()


def _algo_name(algo: object) -> str:
    name = getattr(algo, "name", None)
    if name:
        return str(name)
    cls_name = type(algo).__name__
    return _to_snake_case(cls_name)


def _has_own_on_candle(algo: object) -> bool:
    """True if `type(algo)` overrides `Algorithm.on_candle` (m2).

    The base `Algorithm.on_candle` is a stub that always raises
    `NotImplementedError`; a subclass that inherits it unchanged has not
    actually provided a per-candle implementation, so it must be treated
    as absent, just like a duck-typed class with no `on_candle` at all.
    """
    on_candle_attr = getattr(type(algo), "on_candle", None)
    if on_candle_attr is None or on_candle_attr is Algorithm.on_candle:
        return False
    return callable(getattr(algo, "on_candle", None))


def _validate_on_candle_action(action: object, i: int, name: str) -> int:
    if isinstance(action, bool | np.bool_):
        raise TypeError(f"{name}: on_candle() returned a bool action at index {i}; expected an int")
    if isinstance(action, int | np.integer):
        value = int(action)
    else:
        raise TypeError(
            f"{name}: on_candle() action must be an int, got "
            f"{type(action).__name__} at index {i}"
        )
    if value not in Signals._VALID_ACTIONS:
        raise ValueError(
            f"{name}: on_candle() returned invalid action {value!r} at index {i} "
            f"(must be one of {Signals._VALID_ACTIONS})"
        )
    return value


def _validate_on_candle_size(size: object, action: int, i: int, name: str) -> float:
    if isinstance(size, bool | np.bool_):
        raise TypeError(
            f"{name}: on_candle() returned a bool size at index {i}; " f"expected a real number"
        )
    if isinstance(size, int | float | np.integer | np.floating):
        value = float(size)
    else:
        raise TypeError(
            f"{name}: on_candle() size must be a real number, got "
            f"{type(size).__name__} at index {i}"
        )
    if action in (Signals.LONG, Signals.SHORT) and (not np.isfinite(value) or value <= 0):
        raise ValueError(
            f"{name}: on_candle() size {value!r} at index {i} must be finite "
            f"and > 0 for a LONG/SHORT action"
        )
    return value


def _normalize_on_candle_result(result: object, i: int, name: str) -> tuple[int, float]:
    """Normalize and validate an `on_candle` return value (M1, docs/PLAN.md §3.4).

    Accepts `None`, a bare action (`Signals.LONG`, etc.), or an
    `(action, size) tuple`. Every return value is validated before it is
    written into the result arrays: a type mismatch raises `TypeError`
    and an out-of-range value raises `ValueError`, each naming the
    algorithm and the index `i`.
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
    else:
        action, size = result, 1.0
    action = _validate_on_candle_action(action, i, name)
    size = _validate_on_candle_size(size, action, i, name)
    return action, size


def _revalidate_signals(result: object, name: str) -> Signals:
    """Revalidate a `Signals` result before returning it (D3/m3, §3.4).

    `Signals.action`/`Signals.size` are writable, so a `signals()` or
    `on_candle()` caller may hand back a `Signals` object that was
    mutated after construction (wrong dtype, out-of-range value, wrong
    length, or a NaN/non-positive size at an entry). Re-check the
    invariants here so every failure raises `ValueError` naming the
    algorithm, regardless of how the result was produced.
    """
    action = result.action
    if not isinstance(action, np.ndarray) or action.dtype != np.int8:
        raise ValueError(
            f"{name}: signals.action must be an int8 array, got "
            f"{getattr(action, 'dtype', type(action).__name__)!r}"
        )
    if action.ndim != 1:
        raise ValueError(f"{name}: signals.action must be 1-D, got shape {action.shape!r}")
    bad = np.flatnonzero(~np.isin(action, list(Signals._VALID_ACTIONS)))
    if bad.size:
        raise ValueError(
            f"{name}: signals.action has invalid value {action[bad[0]]!r} "
            f"at index {int(bad[0])}"
        )

    size = result.size
    if not isinstance(size, np.ndarray) or size.dtype != np.float64:
        raise ValueError(
            f"{name}: signals.size must be a float64 array, got "
            f"{getattr(size, 'dtype', type(size).__name__)!r}"
        )
    if size.ndim != 1:
        raise ValueError(f"{name}: signals.size must be 1-D, got shape {size.shape!r}")
    if len(size) != len(action):
        raise ValueError(
            f"{name}: signals.size length {len(size)} does not match "
            f"action length {len(action)}"
        )

    entry = (action == Signals.LONG) | (action == Signals.SHORT)
    bad = np.flatnonzero(entry & ~np.isfinite(size))
    if bad.size:
        raise ValueError(
            f"{name}: signals.size is non-finite at index {int(bad[0])} " f"where an entry is set"
        )
    bad = np.flatnonzero(entry & (size <= 0))
    if bad.size:
        raise ValueError(
            f"{name}: signals.size is <= 0 at index {int(bad[0])} where an entry is set"
        )
    return result


def compute_signals(algo: object, candles: Candles) -> Signals:
    """Compute a `Signals` object for `algo` over `candles` (docs/PLAN.md §3.4).

    Calls `algo.signals(candles)` when the class has a callable `signals`
    attribute, and otherwise loops `algo.on_candle(i, candles[: i + 1])`
    over prefix views. If the class has neither (an inherited
    `Algorithm.on_candle` stub counts as absent), raises `TypeError`. The
    result is revalidated and its length must equal `len(candles)`,
    otherwise `ValueError` naming the algorithm.
    """
    name = _algo_name(algo)
    signals_fn = getattr(algo, "signals", None)

    if callable(signals_fn):
        result = signals_fn(candles)
        if not isinstance(result, Signals):
            raise TypeError(
                f"{name}: signals() must return a fxbt.Signals instance, "
                f"got {type(result).__name__}"
            )
    elif _has_own_on_candle(algo):
        on_candle_fn = algo.on_candle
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

    result = _revalidate_signals(result, name)

    if len(result) != len(candles):
        raise ValueError(
            f"{name}: signals length {len(result)} does not match candles length {len(candles)}"
        )
    return result
