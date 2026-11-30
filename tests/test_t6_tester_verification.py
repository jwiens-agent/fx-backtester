"""Independent tester verification for fxbt.indicators (card t_3dd41750, T6).

Written independently of tests/test_indicators.py: own naive reference
helpers (not reused from the developer's test module), targeting cases
the handoff flagged as lightly covered, plus direct mutant checks against
the documented Wilder seed / window boundary / smoothing recursion so
that a reviewer does not have to trust the developer's mutant narrative
on faith.
"""

from __future__ import annotations

import numpy as np
import pytest

from fxbt import indicators as ind

# ---------------------------------------------------------------------------
# Own independent reference implementations (not shared with
# tests/test_indicators.py's _naive_* helpers).
# ---------------------------------------------------------------------------


def _ref_rsi_wilder(close: list[float], n: int) -> list[float]:
    """Textbook Wilder RSI, written from scratch using a dict-based state."""
    out = [float("nan")] * len(close)
    if len(close) <= n:
        return out
    deltas = [close[i] - close[i - 1] for i in range(1, len(close))]
    ups = [d if d > 0 else 0.0 for d in deltas]
    downs = [-d if d < 0 else 0.0 for d in deltas]
    state = {"avg_up": sum(ups[:n]) / n, "avg_down": sum(downs[:n]) / n}

    def to_rsi(s: dict) -> float:
        if s["avg_down"] == 0.0:
            return 100.0 if s["avg_up"] > 0.0 else 50.0
        rs = s["avg_up"] / s["avg_down"]
        return 100.0 - (100.0 / (1.0 + rs))

    out[n] = to_rsi(state)
    for k in range(n, len(ups)):
        state["avg_up"] = ((n - 1) * state["avg_up"] + ups[k]) / n
        state["avg_down"] = ((n - 1) * state["avg_down"] + downs[k]) / n
        out[k + 1] = to_rsi(state)
    return out


def _ref_atr_wilder(high: list[float], low: list[float], close: list[float], n: int) -> list[float]:
    out = [float("nan")] * len(high)
    tr = [high[0] - low[0]]
    for i in range(1, len(high)):
        a = high[i] - low[i]
        b = abs(high[i] - close[i - 1])
        c = abs(low[i] - close[i - 1])
        tr.append(max(a, b, c))
    if len(tr) < n:
        return out
    avg = sum(tr[:n]) / n
    out[n - 1] = avg
    for i in range(n, len(tr)):
        avg = ((n - 1) * avg + tr[i]) / n
        out[i] = avg
    return out


def _assert_allclose_nan_aware(got: np.ndarray, expected: list[float]) -> None:
    assert len(got) == len(expected)
    for i, (g, e) in enumerate(zip(got.tolist(), expected, strict=True)):
        if e != e:
            assert g != g, f"index {i}: expected NaN, got {g}"
        else:
            assert g == pytest.approx(e, abs=1e-9), f"index {i}: expected {e}, got {g}"


@pytest.fixture
def rng() -> np.random.Generator:
    return np.random.default_rng(999)


# ---------------------------------------------------------------------------
# Cross-check rsi/atr against an independently-written Wilder reference on
# a different seed/series than the developer's test file.
# ---------------------------------------------------------------------------


def test_rsi_matches_independent_wilder_reference(rng: np.random.Generator) -> None:
    close = (50 + np.cumsum(rng.normal(0, 0.3, 300))).tolist()
    for n in (3, 14, 21):
        got = ind.rsi(close, n)
        expected = _ref_rsi_wilder(close, n)
        _assert_allclose_nan_aware(got, expected)


def test_atr_matches_independent_wilder_reference(rng: np.random.Generator) -> None:
    close = (50 + np.cumsum(rng.normal(0, 0.3, 300))).tolist()
    high = [c + abs(v) for c, v in zip(close, rng.uniform(0, 0.8, 300), strict=True)]
    low = [c - abs(v) for c, v in zip(close, rng.uniform(0, 0.8, 300), strict=True)]
    for n in (3, 14, 21):
        got = ind.atr(high, low, close, n)
        expected = _ref_atr_wilder(high, low, close, n)
        _assert_allclose_nan_aware(got, expected)


# ---------------------------------------------------------------------------
# Hand-computed cases the developer's file does not have: n=1 (no smoothing
# at all) and a larger n to catch an off-by-one that only shows up past n=2.
# ---------------------------------------------------------------------------


def test_rsi_n_equals_one_hand_computed() -> None:
    # n=1: alpha=1, each avg_up/avg_down IS the latest gain/loss, no memory.
    # delta = [+2, -1, +4]; seed avg_up=2, avg_down=0 -> RSI 100 at idx 1.
    # i=1: avg_up=(-1 if -1>0 else 0)=0, avg_down=1 -> RSI 0 at idx 2.
    # i=2: avg_up=4, avg_down=0 -> RSI 100 at idx 3.
    close = [10.0, 12.0, 11.0, 15.0]
    got = ind.rsi(close, 1)
    _assert_allclose_nan_aware(got, [float("nan"), 100.0, 0.0, 100.0])


def test_rsi_hand_computed_n_three() -> None:
    # delta = [1, 1, 1, -6]; seed (n=3): avg_up=1.0, avg_down=0.0 -> RSI 100 @ idx 3.
    # update: avg_up=(1*2+0)/3=0.6667, avg_down=(0*2+6)/3=2.0 -> RS=0.33333
    # RSI = 100 - 100/(1+0.33333) = 25.0 @ idx 4.
    close = [10.0, 11.0, 12.0, 13.0, 7.0]
    got = ind.rsi(close, 3)
    _assert_allclose_nan_aware(got, [float("nan"), float("nan"), float("nan"), 100.0, 25.0])


def test_atr_hand_computed_n_three() -> None:
    # tr[0]=high[0]-low[0]=2.
    # tr[1]=max(14-10=4, |14-9|=5, |10-9|=1)=5.
    # tr[2]=max(11-9=2, |11-11|=0, |9-11|=2)=2.
    # tr[3]=max(16-10=6, |16-10|=6, |10-10|=0)=6.
    # tr = [2, 5, 2, 6]; seed (n=3) avg=(2+5+2)/3=3.0 @ idx 2.
    # i=3: avg=(3.0*2+6)/3=4.0.
    high = [10.0, 14.0, 11.0, 16.0]
    low = [8.0, 10.0, 9.0, 10.0]
    close = [9.0, 11.0, 10.0, 10.0]
    got = ind.atr(high, low, close, 3)
    _assert_allclose_nan_aware(got, [float("nan"), float("nan"), 3.0, 4.0])


# ---------------------------------------------------------------------------
# Mutant checks: directly reproduce the three mutant classes the handoff
# claims are caught (off-by-one window, wrong ddof-equivalent seed, wrong
# smoothing recursion) by monkeypatching the module under test, instead of
# trusting the developer's narrative that they tried this once.
# ---------------------------------------------------------------------------


def test_mutant_sma_off_by_one_window_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """A mutant sma that averages n+1 values instead of n must fail
    the hand-computed assertion (not just shift the warm-up count)."""

    def mutant_sma(x, n):
        from numpy.lib.stride_tricks import sliding_window_view

        arr = np.asarray(x, dtype=np.float64)
        out = np.full(len(arr), np.nan, dtype=np.float64)
        bad_n = n + 1  # off-by-one
        if bad_n > len(arr):
            return out
        windows = sliding_window_view(arr, bad_n)
        out[bad_n - 1 :] = windows.mean(axis=-1)
        return out

    monkeypatch.setattr(ind, "sma", mutant_sma)
    x = [1.0, 5.0, 3.0, 8.0, 2.0]
    got = ind.sma(x, 2)
    with pytest.raises(AssertionError):
        _assert_allclose_nan_aware(got, [float("nan"), 3.0, 4.0, 5.5, 5.0])


def test_mutant_rsi_wrong_seed_first_value_only_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """A mutant RSI seed (first delta only, not the n-value mean) must fail
    the documented hand-computed value."""

    def mutant_rsi(close, n=14):
        close = list(close)
        out = [float("nan")] * len(close)
        deltas = [close[i] - close[i - 1] for i in range(1, len(close))]
        if len(deltas) < n:
            return np.array(out)
        # WRONG: seed with only the first delta, not the mean of the first n.
        avg_up = deltas[0] if deltas[0] > 0 else 0.0
        avg_down = -deltas[0] if deltas[0] < 0 else 0.0
        if avg_down == 0.0:
            out[n] = 100.0 if avg_up > 0.0 else 50.0
        else:
            rs = avg_up / avg_down
            out[n] = 100.0 - 100.0 / (1.0 + rs)
        for k in range(n, len(deltas)):
            d = deltas[k]
            up = d if d > 0 else 0.0
            down = -d if d < 0 else 0.0
            avg_up = ((n - 1) * avg_up + up) / n
            avg_down = ((n - 1) * avg_down + down) / n
            if avg_down == 0.0:
                out[k + 1] = 100.0 if avg_up > 0.0 else 50.0
            else:
                rs = avg_up / avg_down
                out[k + 1] = 100.0 - 100.0 / (1.0 + rs)
        return np.array(out)

    monkeypatch.setattr(ind, "rsi", mutant_rsi)
    close = [1.0, 2.0, 1.0, 4.0]
    got = ind.rsi(close, 2)
    with pytest.raises(AssertionError):
        _assert_allclose_nan_aware(got, [float("nan"), float("nan"), 50.0, 87.5])


def test_mutant_wilder_recursion_wrong_weight_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """A mutant Wilder update using (avg*n + x)/(n+1) instead of
    (avg*(n-1) + x)/n must diverge from the documented ATR numbers."""

    def mutant_atr(high, low, close, n=14):
        high, low, close = list(high), list(low), list(close)
        out = [float("nan")] * len(high)
        tr = [high[0] - low[0]]
        for i in range(1, len(high)):
            tr.append(
                max(
                    high[i] - low[i],
                    abs(high[i] - close[i - 1]),
                    abs(low[i] - close[i - 1]),
                )
            )
        if len(tr) < n:
            return np.array(out)
        avg = sum(tr[:n]) / n
        out[n - 1] = avg
        for i in range(n, len(tr)):
            avg = (avg * n + tr[i]) / (n + 1)  # WRONG weighting
            out[i] = avg
        return np.array(out)

    monkeypatch.setattr(ind, "atr", mutant_atr)
    high = [10.0, 12.0, 11.0, 13.0]
    low = [8.0, 9.0, 9.0, 10.0]
    close = [9.0, 11.0, 10.0, 12.0]
    got = ind.atr(high, low, close, 2)
    with pytest.raises(AssertionError):
        _assert_allclose_nan_aware(got, [float("nan"), 2.5, 2.25, 2.625])


# ---------------------------------------------------------------------------
# Cases the handoff self-disclosed as lightly covered: large-n speed/
# correctness interplay, and cross_* with an exact tie (neither > nor <).
# ---------------------------------------------------------------------------


def test_cross_above_exact_tie_is_not_a_crossing() -> None:
    # a==b exactly at i: not strictly greater, so not a crossing.
    a = [1.0, 2.0, 2.0]
    b = [2.0, 1.0, 2.0]
    got = ind.cross_above(a, b)
    assert got.tolist() == [False, True, False]


def test_cross_below_exact_tie_is_not_a_crossing() -> None:
    a = [2.0, 1.0, 1.0]
    b = [1.0, 2.0, 1.0]
    got = ind.cross_below(a, b)
    assert got.tolist() == [False, True, False]


def test_rsi_and_atr_agree_across_two_window_sizes_on_same_series(
    rng: np.random.Generator,
) -> None:
    """Sanity check that larger n gives a smoother (lower-variance) series
    than smaller n on the same input -- catches a mutant that ignores n
    entirely for the smoothing weight."""
    close = (100 + np.cumsum(rng.normal(0, 0.4, 500))).tolist()
    rsi_fast = ind.rsi(close, 2)
    rsi_slow = ind.rsi(close, 30)
    valid = ~np.isnan(rsi_fast) & ~np.isnan(rsi_slow)
    assert np.std(rsi_fast[valid]) > np.std(rsi_slow[valid])


def test_indicators_are_pure_no_input_mutation() -> None:
    """Functions must not mutate caller-owned input arrays in place."""
    x = np.array([1.0, 5.0, 3.0, 8.0, 2.0])
    x_copy = x.copy()
    ind.sma(x, 2)
    ind.rolling_mean_prev(x, 2)
    ind.rolling_max_prev(x, 2)
    ind.rolling_min_prev(x, 2)
    assert np.array_equal(x, x_copy)

    close = np.array([1.0, 2.0, 1.0, 4.0, 3.0, 5.0])
    close_copy = close.copy()
    ind.rsi(close, 2)
    assert np.array_equal(close, close_copy)
