"""Tests for fxbt.algorithm.compute_signals and Algorithm (docs/PLAN.md §3.4)."""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.algorithm import Algorithm, compute_signals
from fxbt.signals import Signals
from fxbt.synthetic import synthetic_candles


def _candles(n: int = 30):
    return synthetic_candles(n=n, start="2024-01-01", seed=1)


# ---------------------------------------------------------------------------
# Vectorized (signals) form
# ---------------------------------------------------------------------------


class _VectorAlgo:
    """A duck-typed vectorized algorithm with no base class."""

    name = "vector_algo"

    def signals(self, candles):
        n = len(candles)
        action = np.zeros(n, dtype=np.int8)
        action[0] = Signals.LONG
        if n > 2:
            action[2] = Signals.CLOSE
        return Signals(action)


def test_duck_typed_vectorized_class_works_without_base_class() -> None:
    c = _candles()
    sig = compute_signals(_VectorAlgo(), c)
    assert isinstance(sig, Signals)
    assert sig.action[0] == Signals.LONG
    assert sig.action[2] == Signals.CLOSE
    assert len(sig) == len(c)


def test_signals_result_must_be_a_signals_instance() -> None:
    class BadAlgo:
        def signals(self, candles):
            return [0, 1, 2]

    with pytest.raises(TypeError, match="bad_algo"):
        compute_signals(BadAlgo(), _candles())


def test_wrong_length_signals_raises_naming_the_algorithm() -> None:
    class ShortAlgo:
        name = "short_algo"

        def signals(self, candles):
            return Signals(np.zeros(len(candles) - 1, dtype=np.int8))

    with pytest.raises(ValueError, match="short_algo"):
        compute_signals(ShortAlgo(), _candles())


def test_algo_without_signals_or_on_candle_raises_type_error() -> None:
    class NoContract:
        name = "no_contract"

    with pytest.raises(TypeError, match="no_contract"):
        compute_signals(NoContract(), _candles())


def test_name_defaults_to_snake_case_class_name_when_unset() -> None:
    class MyWeirdAlgo:
        def signals(self, candles):
            return [0, 1]  # wrong type -> triggers the TypeError with the name

    with pytest.raises(TypeError, match="my_weird_algo"):
        compute_signals(MyWeirdAlgo(), _candles(n=2))


# ---------------------------------------------------------------------------
# Per-candle (on_candle) form
# ---------------------------------------------------------------------------


class _OnCandleAlgo(Algorithm):
    """Equivalent to _VectorAlgo, but per-candle, to compare against it."""

    name = "on_candle_algo"

    def on_candle(self, i, candles):
        if i == 0:
            return Signals.LONG
        if i == 2:
            return Signals.CLOSE
        return None


def test_on_candle_gives_same_signals_as_equivalent_vectorized_class() -> None:
    c = _candles()
    vector_sig = compute_signals(_VectorAlgo(), c)
    on_candle_sig = compute_signals(_OnCandleAlgo(), c)
    assert np.array_equal(vector_sig.action, on_candle_sig.action)
    assert np.array_equal(vector_sig.size, on_candle_sig.size)


def test_on_candle_only_ever_sees_prefix_of_length_i_plus_1() -> None:
    seen_lengths = []

    class ProbeAlgo(Algorithm):
        def on_candle(self, i, candles):
            seen_lengths.append((i, len(candles)))
            return None

    compute_signals(ProbeAlgo(), _candles(n=10))
    assert seen_lengths == [(i, i + 1) for i in range(10)]


def test_on_candle_returning_tuple_sets_action_and_size() -> None:
    class SizedAlgo(Algorithm):
        def on_candle(self, i, candles):
            if i == 0:
                return (Signals.LONG, 3.0)
            if i == 2:
                return Signals.CLOSE
            return None

    sig = compute_signals(SizedAlgo(), _candles(n=5))
    assert sig.action[0] == Signals.LONG
    assert sig.size[0] == 3.0
    assert sig.action[2] == Signals.CLOSE


def test_on_candle_bad_tuple_length_raises() -> None:
    class BadTupleAlgo(Algorithm):
        name = "bad_tuple"

        def on_candle(self, i, candles):
            return (Signals.LONG, 1.0, 1.0)

    with pytest.raises(ValueError, match="bad_tuple"):
        compute_signals(BadTupleAlgo(), _candles(n=3))


def test_on_candle_reset_is_called_once_before_each_run() -> None:
    calls = []

    class StatefulAlgo(Algorithm):
        def reset(self) -> None:
            calls.append("reset")
            self.count = 0

        def on_candle(self, i, candles):
            self.count += 1
            return None

    algo = StatefulAlgo()
    compute_signals(algo, _candles(n=5))
    compute_signals(algo, _candles(n=5))
    assert calls == ["reset", "reset"]
    assert algo.count == 5  # reset zeroed it at the start of the second run


def test_base_algorithm_on_candle_not_implemented() -> None:
    with pytest.raises(NotImplementedError):
        Algorithm().on_candle(0, _candles(n=1))


def test_non_callable_signals_and_on_candle_attributes_are_ignored() -> None:
    # `signals`/`on_candle` present but not callable (e.g. accidentally
    # set to None or a non-function value) must not be mistaken for the
    # contract; this must raise TypeError, not AttributeError or a call
    # on a non-callable.
    class NotCallableAlgo:
        name = "not_callable"
        signals = None
        on_candle = None

    with pytest.raises(TypeError, match="not_callable"):
        compute_signals(NotCallableAlgo(), _candles(n=4))


def test_prefers_signals_over_on_candle_when_both_are_present() -> None:
    calls = []

    class BothAlgo(Algorithm):
        name = "both_algo"

        def signals(self, candles):
            calls.append("signals")
            return Signals(np.zeros(len(candles), dtype=np.int8))

        def on_candle(self, i, candles):
            calls.append("on_candle")
            return None

    compute_signals(BothAlgo(), _candles(n=4))
    assert calls == ["signals"]
