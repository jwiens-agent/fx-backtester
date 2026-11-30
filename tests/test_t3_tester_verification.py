"""Independent tester verification for T3 (card t_ca97aa12).

These tests are written by the reviewer, not the implementer, to map
PLAN.md §3.4 / §8 T3's Build and Acceptance lists onto behavior that the
developer's own test suite (tests/test_signals.py, test_algorithm.py,
test_testing.py) does not already exercise, plus a couple of additional
mutant-style probes to confirm the existing tests are not vacuous.
"""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.algorithm import Algorithm, compute_signals
from fxbt.signals import Signals
from fxbt.synthetic import synthetic_candles
from fxbt.testing import assert_no_lookahead


def _candles(n: int = 50, seed: int = 3):
    return synthetic_candles(n=n, start="2024-01-01", seed=seed)


# ---------------------------------------------------------------------------
# Signals / from_masks — cases not covered by the developer's own tests
# ---------------------------------------------------------------------------


def test_from_masks_integer_mask_rejected_even_though_01_valued() -> None:
    """A 0/1 int array "looks" boolean but must still be rejected.

    §3.4 requires boolean masks; silently accepting an int mask would
    hide a caller bug where a numeric array was passed by mistake.
    """
    with pytest.raises(ValueError, match="long_entry"):
        Signals.from_masks(3, long_entry=np.array([1, 0, 0], dtype=np.int64))


def test_from_masks_short_entry_and_exit_only_no_long() -> None:
    """exit fires; short_entry at a different index; no interaction."""
    s = Signals.from_masks(
        4,
        short_entry=[False, True, False, False],
        exit=[False, False, True, False],
    )
    assert np.array_equal(s.action, [0, Signals.SHORT, Signals.CLOSE, 0])


def test_from_masks_all_three_masks_combined_precedence() -> None:
    """At one index: long_entry and exit both set -> long wins.

    At another: short_entry and exit both set -> short wins. This is a
    stronger combination than the developer's tests, which only ever set
    two masks at a time.
    """
    s = Signals.from_masks(
        4,
        long_entry=[True, False, False, False],
        short_entry=[False, False, True, False],
        exit=[True, False, True, False],
    )
    assert s.action[0] == Signals.LONG
    assert s.action[2] == Signals.SHORT


def test_size_validation_is_per_index_not_global() -> None:
    """A size array invalid at a NONE/CLOSE index must NOT raise, but the
    same array becomes invalid the moment that index also has an entry.
    This checks the entry-size gate is evaluated elementwise, not via a
    blanket "all finite and positive" check over the whole array.
    """
    # size[1] = -3.0 sits under action NONE -> fine.
    Signals([0, 0, 2], size=[1.0, -3.0, 1.0])
    # Flip index 1 to a LONG entry with the same bad size -> must raise
    # and must name index 1 specifically.
    with pytest.raises(ValueError, match=r"index 1"):
        Signals([0, 1, 2], size=[1.0, -3.0, 1.0])


def test_init_rejects_2d_size_array() -> None:
    with pytest.raises(ValueError, match="size"):
        Signals([1, 0, 2], size=np.zeros((3, 1)))


# ---------------------------------------------------------------------------
# compute_signals / Algorithm — additional contract probes
# ---------------------------------------------------------------------------


def test_duck_typed_on_candle_without_algorithm_base_class() -> None:
    """T3's "duck-typed class without a base class works" acceptance item
    is tested by the developer only for the vectorized form. The
    per-candle form must also work on a plain class with no fxbt.Algorithm
    ancestor and no reset() method at all.
    """

    class PlainOnCandle:
        name = "plain_on_candle"

        def on_candle(self, i, candles):
            return Signals.LONG if i == 0 else None

    sig = compute_signals(PlainOnCandle(), _candles(n=5))
    assert sig.action[0] == Signals.LONG
    assert len(sig) == 5


def test_compute_signals_result_length_mismatch_from_on_candle_path_is_impossible_but_vectorized_checked() -> (  # noqa: E501
    None
):
    """The on_candle adapter always builds an array of len(candles) by
    construction, so the length check only has teeth on the vectorized
    path. Confirm a vectorized algorithm under-reporting length still
    raises ValueError naming it (independent restatement of the plan's
    "wrong length... raise errors that name the algorithm", using a
    *longer*-than-expected result rather than the developer's
    shorter-than-expected case).
    """

    class LongAlgo:
        name = "long_algo"

        def signals(self, candles):
            return Signals(np.zeros(len(candles) + 1, dtype=np.int8))

    with pytest.raises(ValueError, match="long_algo"):
        compute_signals(LongAlgo(), _candles(n=10))


def test_on_candle_adapter_never_mutates_shared_candles_arrays() -> None:
    """Candles arrays are read-only (T2); on_candle must receive genuine
    prefix views and never trigger a write attempt. This exercises the
    adapter across a full run rather than a single index.
    """
    c = _candles(n=12)

    class ReadOnlyProbe(Algorithm):
        def on_candle(self, i, candles):
            assert candles.close.flags.writeable is False
            return None

    compute_signals(ReadOnlyProbe(), c)


def test_algorithm_default_name_is_snake_case_for_a_three_word_class() -> None:
    """Independent check of the snake_case default-name rule beyond the
    single example in the developer's suite (a three-word class name,
    not just two).
    """

    class MyThirdAlgoName:
        def signals(self, candles):
            return [0]  # wrong type, to surface the computed name in the error

    with pytest.raises(TypeError, match="my_third_algo_name"):
        compute_signals(MyThirdAlgoName(), _candles(n=1))


# ---------------------------------------------------------------------------
# assert_no_lookahead — an independent cheating algorithm using high/low,
# not close, to make sure the check isn't accidentally close-specific.
# ---------------------------------------------------------------------------


def test_assert_no_lookahead_catches_cheating_via_high_low_not_close() -> None:
    class HighLowCheater(Algorithm):
        name = "high_low_cheater"

        def signals(self, candles):
            n = len(candles)
            action = np.zeros(n, dtype=np.int8)
            future_high = np.roll(candles.high, -1)
            action[future_high > candles.high] = Signals.LONG
            return Signals(action)

    with pytest.raises(AssertionError, match="high_low_cheater"):
        assert_no_lookahead(HighLowCheater(), _candles(n=30))


def test_assert_no_lookahead_cuts_accepts_a_set_not_just_a_list() -> None:
    """`cuts=...` iterable handling: a set (unordered) must work the same
    as a list, since the plan only says "cuts=..." without naming a type.
    """
    assert_no_lookahead(Algorithm_HonestForSet(), _candles(n=20), cuts={5, 10, 18})


class Algorithm_HonestForSet(Algorithm):
    def signals(self, candles):
        n = len(candles)
        action = np.zeros(n, dtype=np.int8)
        close = candles.close
        for i in range(1, n):
            if close[i] > close[i - 1]:
                action[i] = Signals.LONG
        return Signals(action)
