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


# ---------------------------------------------------------------------------
# D2: snake_case default names.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cls_name", "expected"),
    [
        ("SmaCross", "sma_cross"),
        ("SMACross", "sma_cross"),
        ("RSIReversion", "rsi_reversion"),
        ("DonchianAtr", "donchian_atr"),
        ("MyAlgo", "my_algo"),
    ],
)
def test_default_name_snake_cases_acronyms_correctly(cls_name, expected) -> None:
    cls = type(cls_name, (), {"signals": lambda self, candles: [0, 1]})
    with pytest.raises(TypeError, match=expected):
        compute_signals(cls(), _candles(n=2))


# ---------------------------------------------------------------------------
# m2: a subclass overriding neither signals() nor on_candle() raises
# TypeError naming the algorithm. The inherited Algorithm.on_candle stub
# must be treated as absent, not as a usable per-candle implementation.
# ---------------------------------------------------------------------------


def test_subclass_overriding_neither_method_raises_type_error() -> None:
    class BareSubclass(Algorithm):
        name = "bare_subclass"

    with pytest.raises(TypeError, match="bare_subclass"):
        compute_signals(BareSubclass(), _candles(n=5))


# ---------------------------------------------------------------------------
# M1: the on_candle adapter validates every return value before writing
# it into the result arrays. Wrong types raise TypeError; wrong values
# raise ValueError. Every message names the algorithm and the index.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bad_return", "error_cls"),
    [
        (1.5, TypeError),
        (True, TypeError),
        ("1", TypeError),
        (257, ValueError),
        (3, ValueError),
        ("buy", TypeError),
        ([1, 1.0], TypeError),
        ((Signals.LONG, True), TypeError),
        ((Signals.LONG, float("nan")), ValueError),
        ((Signals.LONG, 0), ValueError),
        ((Signals.LONG, -1), ValueError),
        ((Signals.LONG, "2"), TypeError),
    ],
)
def test_on_candle_invalid_return_values_raise_naming_algo_and_index(bad_return, error_cls) -> None:
    class BadReturnAlgo(Algorithm):
        name = "bad_return_algo"

        def on_candle(self, i, candles):
            if i == 1:
                return bad_return
            return None

    with pytest.raises(error_cls, match="bad_return_algo") as excinfo:
        compute_signals(BadReturnAlgo(), _candles(n=4))
    assert "index 1" in str(excinfo.value)


@pytest.mark.parametrize(
    "good_return",
    [np.int8(1), (Signals.SHORT, 2)],
)
def test_on_candle_accepts_numpy_int_action_and_valid_sized_tuple(good_return) -> None:
    class GoodReturnAlgo(Algorithm):
        name = "good_return_algo"

        def on_candle(self, i, candles):
            if i == 1:
                return good_return
            return None

    sig = compute_signals(GoodReturnAlgo(), _candles(n=4))
    assert sig.action[1] in (Signals.LONG, Signals.SHORT)


# ---------------------------------------------------------------------------
# D3/m3: compute_signals revalidates the result even if it was mutated
# after construction, and every failure names the algorithm.
# ---------------------------------------------------------------------------


def test_revalidation_rejects_mutated_action_dtype() -> None:
    class MutatesActionDtype:
        name = "mutates_action_dtype"

        def signals(self, candles):
            sig = Signals(np.zeros(len(candles), dtype=np.int8))
            sig.action = sig.action.astype(np.float64)
            return sig

    with pytest.raises(ValueError, match="mutates_action_dtype"):
        compute_signals(MutatesActionDtype(), _candles(n=5))


def test_revalidation_rejects_mutated_action_bool_dtype() -> None:
    class MutatesActionBool:
        name = "mutates_action_bool"

        def signals(self, candles):
            sig = Signals(np.zeros(len(candles), dtype=np.int8))
            sig.action = sig.action.astype(bool)
            return sig

    with pytest.raises(ValueError, match="mutates_action_bool"):
        compute_signals(MutatesActionBool(), _candles(n=5))


def test_revalidation_rejects_out_of_range_action_value() -> None:
    class MutatesActionValue:
        name = "mutates_action_value"

        def signals(self, candles):
            sig = Signals(np.zeros(len(candles), dtype=np.int8))
            sig.action[0] = 7
            return sig

    with pytest.raises(ValueError, match="mutates_action_value"):
        compute_signals(MutatesActionValue(), _candles(n=5))


def test_revalidation_rejects_wrong_length_size_array() -> None:
    class MutatesSizeLength:
        name = "mutates_size_length"

        def signals(self, candles):
            sig = Signals(np.zeros(len(candles), dtype=np.int8))
            sig.size = sig.size[:-1]
            return sig

    with pytest.raises(ValueError, match="mutates_size_length"):
        compute_signals(MutatesSizeLength(), _candles(n=5))


def test_revalidation_rejects_mutated_size_int_dtype() -> None:
    class MutatesSizeDtype:
        name = "mutates_size_dtype"

        def signals(self, candles):
            sig = Signals(np.zeros(len(candles), dtype=np.int8))
            sig.size = sig.size.astype(np.int64)
            return sig

    with pytest.raises(ValueError, match="mutates_size_dtype"):
        compute_signals(MutatesSizeDtype(), _candles(n=5))


def test_revalidation_rejects_nan_entry_size_set_after_construction() -> None:
    class MutatesEntrySizeNan:
        name = "mutates_entry_size_nan"

        def signals(self, candles):
            n = len(candles)
            action = np.zeros(n, dtype=np.int8)
            action[0] = Signals.LONG
            sig = Signals(action)
            sig.size[0] = float("nan")
            return sig

    with pytest.raises(ValueError, match="mutates_entry_size_nan"):
        compute_signals(MutatesEntrySizeNan(), _candles(n=5))


# ---------------------------------------------------------------------------
# Parity (data-dependent): on_candle and vectorized classes computing the
# same causal rule on >=200 synthetic candles must give equal results,
# with at least one LONG, SHORT, CLOSE and a size != 1.0.
# ---------------------------------------------------------------------------


class _VectorTrailingMean(Algorithm):
    """LONG/SHORT/CLOSE from a trailing z-score; sized by the trailing
    standard deviation (a causal, data-dependent rule, not fixed)."""

    name = "vector_trailing_mean"

    def signals(self, candles):
        n = len(candles)
        close = candles.close
        action = np.zeros(n, dtype=np.int8)
        size = np.ones(n, dtype=np.float64)
        for i in range(n):
            lo = max(0, i - 9)
            window = close[lo : i + 1]
            trailing_mean = window.mean()
            trailing_std = float(window.std()) + 1e-12
            size[i] = trailing_std * 100.0 + 0.5
            if i == 0:
                continue
            z = (close[i] - trailing_mean) / trailing_std
            if z < -0.8:
                action[i] = Signals.CLOSE
            elif z > 0.3:
                action[i] = Signals.LONG
            elif z < -0.3:
                action[i] = Signals.SHORT
        return Signals(action, size=size)


class _OnCandleTrailingMean(Algorithm):
    """Equivalent to _VectorTrailingMean, computed per-candle."""

    name = "on_candle_trailing_mean"

    def on_candle(self, i, candles):
        close = candles.close
        lo = max(0, i - 9)
        window = close[lo : i + 1]
        trailing_mean = window.mean()
        trailing_std = float(window.std()) + 1e-12
        size = trailing_std * 100.0 + 0.5
        if i == 0:
            return (Signals.NONE, size)
        z = (close[i] - trailing_mean) / trailing_std
        if z < -0.8:
            return (Signals.CLOSE, size)
        if z > 0.3:
            return (Signals.LONG, size)
        if z < -0.3:
            return (Signals.SHORT, size)
        return (Signals.NONE, size)


def test_on_candle_matches_vectorized_on_data_dependent_synthetic_series() -> None:
    c = _candles(n=250)
    vector_sig = compute_signals(_VectorTrailingMean(), c)
    on_candle_sig = compute_signals(_OnCandleTrailingMean(), c)

    assert np.array_equal(vector_sig.action, on_candle_sig.action)
    assert np.array_equal(vector_sig.size, on_candle_sig.size)

    assert np.any(vector_sig.action == Signals.LONG)
    assert np.any(vector_sig.action == Signals.SHORT)
    assert np.any(vector_sig.action == Signals.CLOSE)
    assert np.any(vector_sig.size != 1.0)
