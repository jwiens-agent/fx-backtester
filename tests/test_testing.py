"""Tests for fxbt.testing.assert_no_lookahead (docs/PLAN.md §3.4, R4)."""

from __future__ import annotations

import numpy as np
import pytest

from fxbt.algorithm import Algorithm
from fxbt.signals import Signals
from fxbt.synthetic import synthetic_candles
from fxbt.testing import _default_cuts, assert_no_lookahead


def _candles(n: int = 40):
    return synthetic_candles(n=n, start="2024-01-01", seed=7)


class _HonestAlgo(Algorithm):
    """A real SMA-style crossover: only ever looks at candles up to i."""

    name = "honest"

    def signals(self, candles):
        n = len(candles)
        action = np.zeros(n, dtype=np.int8)
        close = candles.close
        fast = np.full(n, np.nan)
        slow = np.full(n, np.nan)
        for i in range(n):
            lo_fast = max(0, i - 2)
            lo_slow = max(0, i - 4)
            fast[i] = close[lo_fast : i + 1].mean()
            slow[i] = close[lo_slow : i + 1].mean()
        above = fast > slow
        cross_up = above & ~np.roll(above, 1)
        cross_up[0] = False
        cross_down = ~above & np.roll(above, 1)
        cross_down[0] = False
        action[cross_up] = Signals.LONG
        action[cross_down] = Signals.SHORT
        return Signals(action)


class _CheatingAlgo(Algorithm):
    """Uses np.roll(close, -1), peeking at the next candle's close."""

    name = "cheater"

    def signals(self, candles):
        n = len(candles)
        close = candles.close
        peeked = np.roll(close, -1)
        action = np.zeros(n, dtype=np.int8)
        action[peeked > close] = Signals.LONG
        return Signals(action)


def test_assert_no_lookahead_passes_for_an_honest_algorithm() -> None:
    assert_no_lookahead(_HonestAlgo(), _candles())


def test_assert_no_lookahead_fails_for_a_cheating_algorithm() -> None:
    with pytest.raises(AssertionError, match="cheater"):
        assert_no_lookahead(_CheatingAlgo(), _candles())


def test_assert_no_lookahead_accepts_explicit_cuts() -> None:
    assert_no_lookahead(_HonestAlgo(), _candles(n=20), cuts=[5, 10, 18])


def test_assert_no_lookahead_rejects_out_of_range_cut() -> None:
    with pytest.raises(ValueError, match="cut"):
        assert_no_lookahead(_HonestAlgo(), _candles(n=20), cuts=[25])


def test_assert_no_lookahead_detects_size_lookahead() -> None:
    class SizeCheater(Algorithm):
        name = "size_cheater"

        def signals(self, candles):
            n = len(candles)
            action = np.full(n, Signals.LONG, dtype=np.int8)
            # Size peeks ahead: it depends on the next candle's close.
            size = np.roll(candles.close, -1)
            size[-1] = 1.0
            return Signals(action, size=np.abs(size) + 1.0)

    with pytest.raises(AssertionError, match="size_cheater"):
        assert_no_lookahead(SizeCheater(), _candles(n=20))


def test_default_cuts_are_at_25_50_75_percent_and_n_minus_2() -> None:
    cuts = _default_cuts(100)
    assert cuts == sorted({25, 50, 75, 98})


def test_default_cuts_stay_in_range_for_small_n() -> None:
    cuts = _default_cuts(3)
    assert all(1 <= c <= 3 for c in cuts)
    assert cuts  # non-empty


def test_on_candle_form_cannot_lookahead_by_construction() -> None:
    # on_candle only ever sees candles[: i + 1], so an honest per-candle
    # algorithm always passes.
    class OnCandleHonest(Algorithm):
        def on_candle(self, i, candles):
            if i > 0 and candles.close[i] > candles.close[i - 1]:
                return Signals.LONG
            return None

    assert_no_lookahead(OnCandleHonest(), _candles(n=15))


# ---------------------------------------------------------------------------
# B1 regressions: size is compared only at LONG/SHORT entries.
# ---------------------------------------------------------------------------


def test_assert_no_lookahead_passes_with_nan_size_during_warmup() -> None:
    """A causal size that is NaN before any entry must not be flagged.

    docs/PLAN.md §3.4: size is "used only where action is LONG or SHORT",
    so NaN size elsewhere (e.g. during warm-up) is not a lookahead.
    """

    class CausalWarmupSize(Algorithm):
        name = "nan_warmup"

        def signals(self, candles):
            n = len(candles)
            close = candles.close
            action = np.zeros(n, dtype=np.int8)
            size = np.full(n, np.nan)
            for i in range(n):
                if i >= 10:
                    action[i] = Signals.LONG if i % 7 == 0 else Signals.NONE
                    size[i] = float(close[max(0, i - 3) : i + 1].mean())
            return Signals(action, size=size)

    assert_no_lookahead(CausalWarmupSize(), _candles(n=40))


def test_assert_no_lookahead_passes_with_on_candle_close_and_nan_size() -> None:
    """An on_candle algorithm returning (CLOSE, nan) must pass (CLOSE is not an entry)."""

    class OnCandleCloseNan(Algorithm):
        name = "on_candle_close_nan"

        def on_candle(self, i, candles):
            if i == 5:
                return (Signals.CLOSE, float("nan"))
            if i == 2:
                return (Signals.LONG, 2.0)
            return None

    assert_no_lookahead(OnCandleCloseNan(), _candles(n=20))


def test_assert_no_lookahead_still_detects_size_lookahead_at_entries() -> None:
    """Size lookahead *at an entry* must still fail, naming "size"."""

    class EntrySizeCheater(Algorithm):
        name = "entry_size_cheater"

        def signals(self, candles):
            n = len(candles)
            close = candles.close
            action = np.zeros(n, dtype=np.int8)
            action[10:] = Signals.LONG
            size = np.full(n, np.nan)
            entry = action == Signals.LONG
            # Size at entries peeks at the next candle's close, a lookahead.
            size[entry] = np.abs(np.roll(close, -1))[entry] + 1.0
            return Signals(action, size=size)

    with pytest.raises(AssertionError, match="entry_size_cheater.*size"):
        assert_no_lookahead(EntrySizeCheater(), _candles(n=40))
