"""Independent tester verification for T3 correction round 1 (card t_5594edf4).

Written by the tester, from a cold read of the architect decision
(PR #5 comment 7276219109) and the reviewer report (comment
7276142335), not copied from the developer's own test additions.
These cases deliberately use different algorithms/constructions than
`tests/test_algorithm.py` / `tests/test_testing.py` so a regression in
the developer's fix that happens to satisfy only their exact test
shapes would still be caught here.
"""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.algorithm import Algorithm, compute_signals
from fxbt.signals import Signals
from fxbt.synthetic import synthetic_candles
from fxbt.testing import assert_no_lookahead


def _candles(n: int, seed: int = 7):
    return synthetic_candles(n=n, start="2024-02-01", seed=seed)


# ---------------------------------------------------------------------------
# B1 — size compared only at LONG/SHORT entries
# ---------------------------------------------------------------------------


class _WarmupMeanReversion:
    """Vectorized algo: NONE warm-up with NaN size, then real entries."""

    name = "tester_warmup_mean_reversion"

    def signals(self, candles):
        n = len(candles)
        close = candles.close
        action = np.zeros(n, dtype=np.int8)
        size = np.full(n, np.nan)
        window = 5
        for i in range(window, n):
            mean = close[i - window : i].mean()
            if close[i] > mean:
                action[i] = Signals.LONG
                size[i] = float(close[i] - mean) + 1.0
            elif close[i] < mean:
                action[i] = Signals.SHORT
                size[i] = float(mean - close[i]) + 1.0
        return Signals(action, size)


def test_assert_no_lookahead_passes_for_independent_warmup_algo() -> None:
    c = _candles(60)
    # Must not raise: size is NaN for the first `window` candles (no
    # entry), which B1 made `assert_no_lookahead` flag as lookahead.
    assert_no_lookahead(_WarmupMeanReversion(), c)


class _EntrySizeCheater:
    """Vectorized algo whose entry size peeks at the final candle."""

    name = "tester_entry_size_cheater"

    ENTRY_FROM = 20  # absolute index, so action itself stays causal

    def signals(self, candles):
        n = len(candles)
        close = candles.close
        action = np.zeros(n, dtype=np.int8)
        if n > self.ENTRY_FROM:
            action[self.ENTRY_FROM :] = Signals.LONG
        size = np.full(n, np.nan)
        # Cheat: every entry's size depends on the *last* close of the
        # series actually passed in, not just data up to that index.
        if n > self.ENTRY_FROM:
            size[self.ENTRY_FROM :] = float(close[-1]) + 1.0
        return Signals(action, size)


def test_assert_no_lookahead_still_catches_entry_size_cheating() -> None:
    c = _candles(60)
    with pytest.raises(AssertionError, match="tester_entry_size_cheater.*size"):
        assert_no_lookahead(_EntrySizeCheater(), c)


# ---------------------------------------------------------------------------
# M1 — on_candle return validation
# ---------------------------------------------------------------------------


class _OnCandleBadReturn(Algorithm):
    name = "tester_on_candle_bad_return"

    def __init__(self, bad_value, bad_index: int = 2):
        self.bad_value = bad_value
        self.bad_index = bad_index

    def on_candle(self, i, candles):
        if i == self.bad_index:
            return self.bad_value
        return None


@pytest.mark.parametrize(
    ("bad_value", "error_cls"),
    [
        (2.0, TypeError),  # float action, not bool/int/numpy int -> TypeError
        (np.float64(1.0), TypeError),  # numpy float action, not integer
        ((Signals.SHORT, False), TypeError),  # bool size
        ((Signals.LONG, -5.0), ValueError),  # negative size at an entry
        (999, ValueError),  # action value out of {0,1,-1,2}
    ],
)
def test_on_candle_adapter_rejects_bad_values_independently(bad_value, error_cls) -> None:
    c = _candles(10)
    algo = _OnCandleBadReturn(bad_value)
    with pytest.raises(error_cls, match="tester_on_candle_bad_return"):
        compute_signals(algo, c)


def test_on_candle_adapter_does_not_silently_coerce_float_to_long() -> None:
    """Regression for the exact M1 symptom: a fractional action must
    never silently become a LONG entry with size 1.0."""
    c = _candles(10)
    algo = _OnCandleBadReturn(1.5)
    with pytest.raises(TypeError):
        compute_signals(algo, c)


def test_on_candle_adapter_accepts_well_formed_values() -> None:
    c = _candles(10)
    algo = _OnCandleBadReturn((Signals.LONG, 3.0))
    sig = compute_signals(algo, c)
    assert sig.action[2] == Signals.LONG
    assert sig.size[2] == 3.0


# ---------------------------------------------------------------------------
# D2 — snake_case acronym handling, cases outside the developer's table
# ---------------------------------------------------------------------------


class NYSEOpenGap(Algorithm):
    def signals(self, candles):
        return "not a Signals instance"


class ATRBreakout(Algorithm):
    def signals(self, candles):
        return "not a Signals instance"


@pytest.mark.parametrize(
    ("cls", "expected"),
    [
        (NYSEOpenGap, "nyse_open_gap"),
        (ATRBreakout, "atr_breakout"),
    ],
)
def test_default_name_snake_cases_acronyms_not_in_dev_table(cls, expected) -> None:
    c = _candles(5)
    with pytest.raises(TypeError, match=expected):
        compute_signals(cls(), c)


# ---------------------------------------------------------------------------
# m2 — bare subclass (neither method) raises TypeError naming the algo
# ---------------------------------------------------------------------------


class TesterBareAlgo(Algorithm):
    """Overrides neither signals() nor on_candle()."""


def test_bare_subclass_independent_instance_raises_named_type_error() -> None:
    c = _candles(5)
    with pytest.raises(TypeError, match="tester_bare_algo"):
        compute_signals(TesterBareAlgo(), c)


# ---------------------------------------------------------------------------
# D3/m3 — compute_signals revalidates a Signals result, independent mutation
# ---------------------------------------------------------------------------


class _MutatesAfterFromMasks:
    name = "tester_mutates_after_from_masks"

    def signals(self, candles):
        n = len(candles)
        long_mask = np.zeros(n, dtype=bool)
        long_mask[1] = True
        sig = Signals.from_masks(n, long_entry=long_mask)
        # Mutate the entry's size to something invalid after
        # construction already validated it.
        sig.size[1] = -1.0
        return sig


def test_revalidation_catches_negative_entry_size_set_after_from_masks() -> None:
    c = _candles(10)
    with pytest.raises(ValueError, match="tester_mutates_after_from_masks"):
        compute_signals(_MutatesAfterFromMasks(), c)


class _MutatesActionOutOfRangeViaSetattr:
    name = "tester_mutates_action_value"

    def signals(self, candles):
        n = len(candles)
        sig = Signals(np.zeros(n, dtype=np.int8))
        sig.action[0] = 5  # not in {0, 1, -1, 2}
        return sig


def test_revalidation_catches_out_of_range_action_independent_case() -> None:
    c = _candles(10)
    with pytest.raises(ValueError, match="tester_mutates_action_value"):
        compute_signals(_MutatesActionOutOfRangeViaSetattr(), c)


# ---------------------------------------------------------------------------
# Parity — a second, differently-shaped data-dependent on_candle vs
# vectorized comparison (independent of the developer's trailing
# z-score example), on >=200 candles.
# ---------------------------------------------------------------------------


class _VectorBreakout:
    name = "tester_vector_breakout"

    def signals(self, candles):
        n = len(candles)
        close = candles.close
        action = np.zeros(n, dtype=np.int8)
        size = np.full(n, np.nan)
        window = 8
        for i in range(window, n):
            lo = close[i - window : i].min()
            hi = close[i - window : i].max()
            rng = hi - lo if hi != lo else 1.0
            if close[i] > hi:
                action[i] = Signals.LONG
                size[i] = float(rng) + 0.5
            elif close[i] < lo:
                action[i] = Signals.SHORT
                size[i] = float(rng) + 0.5
            elif action[i - 1] in (Signals.LONG, Signals.SHORT) and lo <= close[i] <= hi:
                action[i] = Signals.CLOSE
        return Signals(action, size)


class _OnCandleBreakout(Algorithm):
    name = "tester_on_candle_breakout"

    def __init__(self):
        self._prev_action = Signals.NONE
        self.window = 8

    def reset(self) -> None:
        self._prev_action = Signals.NONE

    def on_candle(self, i, candles):
        if i < self.window:
            self._prev_action = Signals.NONE
            return None
        close = candles.close
        lo = close[i - self.window : i].min()
        hi = close[i - self.window : i].max()
        rng = hi - lo if hi != lo else 1.0
        c = close[i]
        if c > hi:
            self._prev_action = Signals.LONG
            return Signals.LONG, float(rng) + 0.5
        if c < lo:
            self._prev_action = Signals.SHORT
            return Signals.SHORT, float(rng) + 0.5
        if self._prev_action in (Signals.LONG, Signals.SHORT) and lo <= c <= hi:
            self._prev_action = Signals.CLOSE
            return Signals.CLOSE, 1.0
        self._prev_action = Signals.NONE
        return None


def test_on_candle_matches_vectorized_breakout_on_200_candles_independent() -> None:
    c = _candles(200, seed=42)
    vec = compute_signals(_VectorBreakout(), c)
    oc = compute_signals(_OnCandleBreakout(), c)
    assert np.array_equal(vec.action, oc.action)
    # Size is only meaningful at LONG/SHORT entries (docs/PLAN.md §3.4);
    # compare there, matching assert_no_lookahead's own B1 semantics.
    entry = np.isin(vec.action, (Signals.LONG, Signals.SHORT))
    assert np.array_equal(vec.size[entry], oc.size[entry])
    assert np.any(vec.action == Signals.LONG)
    assert np.any(vec.action == Signals.SHORT)
    assert np.any(vec.size[entry] != 1.0)
