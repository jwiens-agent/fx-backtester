"""Tests for fxbt.indicators: shared vectorized indicators (docs/PLAN.md §8 T6)."""

from __future__ import annotations

import time

import numpy as np
import pytest

from fxbt import indicators as ind

# ---------------------------------------------------------------------------
# Independent (non-vectorized) reference implementations.
#
# These are deliberately written as plain Python loops over lists, not by
# reusing fxbt.indicators' own numpy code, so a bug in the production
# implementation (off-by-one window, wrong smoothing seed, etc.) has to
# fool two independently-written pieces of logic, not just one.
# ---------------------------------------------------------------------------


def _naive_sma(x: list[float], n: int) -> list[float]:
    out = [float("nan")] * len(x)
    for i in range(len(x)):
        if i >= n - 1:
            window = x[i - n + 1 : i + 1]
            out[i] = sum(window) / n
    return out


def _naive_rolling_mean_prev(x: list[float], n: int) -> list[float]:
    out = [float("nan")] * len(x)
    for i in range(len(x)):
        if i >= n:
            window = x[i - n : i]
            out[i] = sum(window) / n
    return out


def _naive_rolling_max_prev(x: list[float], n: int) -> list[float]:
    out = [float("nan")] * len(x)
    for i in range(len(x)):
        if i >= n:
            out[i] = max(x[i - n : i])
    return out


def _naive_rolling_min_prev(x: list[float], n: int) -> list[float]:
    out = [float("nan")] * len(x)
    for i in range(len(x)):
        if i >= n:
            out[i] = min(x[i - n : i])
    return out


def _naive_rsi(close: list[float], n: int) -> list[float]:
    out = [float("nan")] * len(close)
    gains = []
    losses = []
    for i in range(1, len(close)):
        d = close[i] - close[i - 1]
        gains.append(d if d > 0 else 0.0)
        losses.append(-d if d < 0 else 0.0)
    if len(gains) < n:
        return out
    avg_gain = sum(gains[:n]) / n
    avg_loss = sum(losses[:n]) / n

    def rsi_value(ag: float, al: float) -> float:
        if al == 0.0:
            return 100.0 if ag > 0.0 else 50.0
        rs = ag / al
        return 100.0 - 100.0 / (1.0 + rs)

    out[n] = rsi_value(avg_gain, avg_loss)
    for k in range(n, len(gains)):
        avg_gain = (avg_gain * (n - 1) + gains[k]) / n
        avg_loss = (avg_loss * (n - 1) + losses[k]) / n
        out[k + 1] = rsi_value(avg_gain, avg_loss)
    return out


def _naive_atr(high: list[float], low: list[float], close: list[float], n: int) -> list[float]:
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
        return out
    avg = sum(tr[:n]) / n
    out[n - 1] = avg
    for i in range(n, len(tr)):
        avg = (avg * (n - 1) + tr[i]) / n
        out[i] = avg
    return out


def _naive_cross_above(a: list[float], b: list[float]) -> list[bool]:
    out = [False] * len(a)
    for i in range(1, len(a)):
        if any(map(lambda v: v != v, (a[i], b[i], a[i - 1], b[i - 1]))):
            continue
        out[i] = a[i] > b[i] and a[i - 1] <= b[i - 1]
    return out


def _naive_cross_below(a: list[float], b: list[float]) -> list[bool]:
    out = [False] * len(a)
    for i in range(1, len(a)):
        if any(map(lambda v: v != v, (a[i], b[i], a[i - 1], b[i - 1]))):
            continue
        out[i] = a[i] < b[i] and a[i - 1] >= b[i - 1]
    return out


def _assert_nan_equal(actual: np.ndarray, expected: list[float]) -> None:
    assert len(actual) == len(expected)
    for i, (a, e) in enumerate(zip(actual, expected, strict=True)):
        if e != e:  # NaN
            assert a != a, f"index {i}: expected NaN, got {a}"
        else:
            assert a == pytest.approx(e, abs=1e-9), f"index {i}: expected {e}, got {a}"


# ---------------------------------------------------------------------------
# Random-data cross-checks against the naive reference
# ---------------------------------------------------------------------------


@pytest.fixture
def rng() -> np.random.Generator:
    return np.random.default_rng(12345)


def test_sma_matches_naive_on_random_data(rng: np.random.Generator) -> None:
    x = rng.normal(loc=100, scale=5, size=200)
    for n in (1, 2, 5, 17):
        got = ind.sma(x, n)
        expected = _naive_sma(list(x), n)
        _assert_nan_equal(got, expected)


def test_rolling_mean_prev_matches_naive_on_random_data(rng: np.random.Generator) -> None:
    x = rng.normal(loc=100, scale=5, size=200)
    for n in (1, 2, 5, 17):
        got = ind.rolling_mean_prev(x, n)
        expected = _naive_rolling_mean_prev(list(x), n)
        _assert_nan_equal(got, expected)


def test_rolling_max_prev_matches_naive_on_random_data(rng: np.random.Generator) -> None:
    x = rng.normal(loc=100, scale=5, size=200)
    for n in (1, 2, 5, 17):
        got = ind.rolling_max_prev(x, n)
        expected = _naive_rolling_max_prev(list(x), n)
        _assert_nan_equal(got, expected)


def test_rolling_min_prev_matches_naive_on_random_data(rng: np.random.Generator) -> None:
    x = rng.normal(loc=100, scale=5, size=200)
    for n in (1, 2, 5, 17):
        got = ind.rolling_min_prev(x, n)
        expected = _naive_rolling_min_prev(list(x), n)
        _assert_nan_equal(got, expected)


def test_rsi_matches_naive_on_random_data(rng: np.random.Generator) -> None:
    close = 100 + np.cumsum(rng.normal(0, 0.5, 200))
    for n in (2, 14):
        got = ind.rsi(close, n)
        expected = _naive_rsi(list(close), n)
        _assert_nan_equal(got, expected)


def test_atr_matches_naive_on_random_data(rng: np.random.Generator) -> None:
    close = 100 + np.cumsum(rng.normal(0, 0.5, 200))
    high = close + rng.uniform(0, 1, 200)
    low = close - rng.uniform(0, 1, 200)
    for n in (2, 14):
        got = ind.atr(high, low, close, n)
        expected = _naive_atr(list(high), list(low), list(close), n)
        _assert_nan_equal(got, expected)


def test_cross_above_matches_naive_on_random_data(rng: np.random.Generator) -> None:
    a = rng.normal(size=200)
    b = rng.normal(size=200)
    got = ind.cross_above(a, b)
    expected = _naive_cross_above(list(a), list(b))
    assert got.tolist() == expected


def test_cross_below_matches_naive_on_random_data(rng: np.random.Generator) -> None:
    a = rng.normal(size=200)
    b = rng.normal(size=200)
    got = ind.cross_below(a, b)
    expected = _naive_cross_below(list(a), list(b))
    assert got.tolist() == expected


# ---------------------------------------------------------------------------
# Hand-computed small cases (also catch off-by-one windows and a wrong
# Wilder smoothing seed, since the exact numbers only come out right with
# the documented recursion).
# ---------------------------------------------------------------------------


def test_sma_hand_computed() -> None:
    x = [1.0, 5.0, 3.0, 8.0, 2.0]
    got = ind.sma(x, 2)
    _assert_nan_equal(got, [float("nan"), 3.0, 4.0, 5.5, 5.0])


def test_rolling_mean_prev_hand_computed() -> None:
    x = [1.0, 5.0, 3.0, 8.0, 2.0]
    got = ind.rolling_mean_prev(x, 2)
    _assert_nan_equal(got, [float("nan"), float("nan"), 3.0, 4.0, 5.5])


def test_rolling_max_prev_hand_computed() -> None:
    x = [1.0, 5.0, 3.0, 8.0, 2.0]
    got = ind.rolling_max_prev(x, 2)
    _assert_nan_equal(got, [float("nan"), float("nan"), 5.0, 5.0, 8.0])


def test_rolling_min_prev_hand_computed() -> None:
    x = [1.0, 5.0, 3.0, 8.0, 2.0]
    got = ind.rolling_min_prev(x, 2)
    _assert_nan_equal(got, [float("nan"), float("nan"), 1.0, 3.0, 3.0])


def test_rsi_hand_computed() -> None:
    # delta = [+1, -1, +3]; seed (n=2) avg_gain=0.5, avg_loss=0.5 -> RSI 50.
    # update: avg_gain=(0.5*1+3)/2=1.75, avg_loss=(0.5*1+0)/2=0.25 -> RS=7 -> RSI 87.5.
    close = [1.0, 2.0, 1.0, 4.0]
    got = ind.rsi(close, 2)
    _assert_nan_equal(got, [float("nan"), float("nan"), 50.0, 87.5])


def test_rsi_all_losses_gives_zero() -> None:
    close = [10.0, 9.0, 8.0, 7.0]
    got = ind.rsi(close, 2)
    assert got[2] == pytest.approx(0.0, abs=1e-9)


def test_rsi_no_movement_gives_fifty() -> None:
    close = [10.0, 10.0, 10.0, 10.0]
    got = ind.rsi(close, 2)
    assert got[2] == pytest.approx(50.0, abs=1e-9)


def test_atr_hand_computed() -> None:
    # tr = [2, 3, 2, 3]; seed (n=2) avg=2.5 at index 1;
    # i=2: avg=(2.5*1+2)/2=2.25; i=3: avg=(2.25*1+3)/2=2.625.
    high = [10.0, 12.0, 11.0, 13.0]
    low = [8.0, 9.0, 9.0, 10.0]
    close = [9.0, 11.0, 10.0, 12.0]
    got = ind.atr(high, low, close, 2)
    _assert_nan_equal(got, [float("nan"), 2.5, 2.25, 2.625])


def test_cross_above_hand_computed() -> None:
    a = [1.0, 3.0, 2.0, 5.0, 2.0]
    b = [2.0, 2.0, 3.0, 3.0, 3.0]
    got = ind.cross_above(a, b)
    assert got.tolist() == [False, True, False, True, False]


def test_cross_below_hand_computed() -> None:
    a = [1.0, 3.0, 2.0, 5.0, 2.0]
    b = [2.0, 2.0, 3.0, 3.0, 3.0]
    got = ind.cross_below(a, b)
    assert got.tolist() == [False, False, True, False, True]


def test_cross_functions_ignore_nan_neighbors() -> None:
    a = [1.0, float("nan"), 5.0]
    b = [2.0, 2.0, 2.0]
    # index 1 is NaN -> no crossing there; index 2 compares against the
    # NaN-poisoned previous value -> also not a crossing.
    assert ind.cross_above(a, b).tolist() == [False, False, False]
    assert ind.cross_below(a, b).tolist() == [False, False, False]


# ---------------------------------------------------------------------------
# Warm-up NaN counts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 5, 14, 30])
def test_sma_warmup_nan_count(n: int) -> None:
    x = np.arange(100, dtype=np.float64)
    out = ind.sma(x, n)
    assert np.isnan(out[: n - 1]).all()
    assert not np.isnan(out[n - 1 :]).any()


@pytest.mark.parametrize("n", [1, 5, 14, 30])
def test_rolling_mean_prev_warmup_nan_count(n: int) -> None:
    x = np.arange(100, dtype=np.float64)
    out = ind.rolling_mean_prev(x, n)
    assert np.isnan(out[:n]).all()
    assert not np.isnan(out[n:]).any()


@pytest.mark.parametrize("n", [1, 5, 14, 30])
def test_rolling_max_prev_warmup_nan_count(n: int) -> None:
    x = np.arange(100, dtype=np.float64)
    out = ind.rolling_max_prev(x, n)
    assert np.isnan(out[:n]).all()
    assert not np.isnan(out[n:]).any()


@pytest.mark.parametrize("n", [1, 5, 14, 30])
def test_rolling_min_prev_warmup_nan_count(n: int) -> None:
    x = np.arange(100, dtype=np.float64)
    out = ind.rolling_min_prev(x, n)
    assert np.isnan(out[:n]).all()
    assert not np.isnan(out[n:]).any()


@pytest.mark.parametrize("n", [2, 14])
def test_rsi_warmup_nan_count(n: int, rng: np.random.Generator) -> None:
    close = 100 + np.cumsum(rng.normal(0, 0.5, 100))
    out = ind.rsi(close, n)
    assert np.isnan(out[:n]).all()
    assert not np.isnan(out[n:]).any()


@pytest.mark.parametrize("n", [2, 14])
def test_atr_warmup_nan_count(n: int, rng: np.random.Generator) -> None:
    close = 100 + np.cumsum(rng.normal(0, 0.5, 100))
    high = close + rng.uniform(0, 1, 100)
    low = close - rng.uniform(0, 1, 100)
    out = ind.atr(high, low, close, n)
    assert np.isnan(out[: n - 1]).all()
    assert not np.isnan(out[n - 1 :]).any()


# ---------------------------------------------------------------------------
# No lookahead: the value at i does not depend on data after i.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fn,make_args",
    [
        (ind.sma, lambda x: (x, 7)),
        (ind.rolling_mean_prev, lambda x: (x, 7)),
        (ind.rolling_max_prev, lambda x: (x, 7)),
        (ind.rolling_min_prev, lambda x: (x, 7)),
    ],
)
def test_single_series_indicators_have_no_lookahead(fn, make_args, rng) -> None:
    x = rng.normal(loc=100, scale=5, size=80)
    cut = 40
    full = fn(*make_args(x))
    prefix = fn(*make_args(x[: cut + 1]))
    _assert_nan_equal(prefix, full[: cut + 1].tolist())

    mutated = x.copy()
    mutated[cut + 1 :] += 1000.0  # change everything after the cut
    mutated_out = fn(*make_args(mutated))
    _assert_nan_equal(mutated_out[: cut + 1], full[: cut + 1].tolist())


def test_rsi_has_no_lookahead(rng: np.random.Generator) -> None:
    close = 100 + np.cumsum(rng.normal(0, 0.5, 80))
    cut = 40
    full = ind.rsi(close, 14)
    mutated = close.copy()
    mutated[cut + 1 :] += 1000.0
    mutated_out = ind.rsi(mutated, 14)
    _assert_nan_equal(mutated_out[: cut + 1], full[: cut + 1].tolist())


def test_atr_has_no_lookahead(rng: np.random.Generator) -> None:
    close = 100 + np.cumsum(rng.normal(0, 0.5, 80))
    high = close + rng.uniform(0, 1, 80)
    low = close - rng.uniform(0, 1, 80)
    cut = 40
    full = ind.atr(high, low, close, 14)
    mutated_high, mutated_low, mutated_close = high.copy(), low.copy(), close.copy()
    mutated_high[cut + 1 :] += 1000.0
    mutated_low[cut + 1 :] += 1000.0
    mutated_close[cut + 1 :] += 1000.0
    mutated_out = ind.atr(mutated_high, mutated_low, mutated_close, 14)
    _assert_nan_equal(mutated_out[: cut + 1], full[: cut + 1].tolist())


def test_cross_functions_have_no_lookahead(rng: np.random.Generator) -> None:
    a = rng.normal(size=80)
    b = rng.normal(size=80)
    cut = 40
    full_above = ind.cross_above(a, b)
    full_below = ind.cross_below(a, b)
    mutated_a, mutated_b = a.copy(), b.copy()
    mutated_a[cut + 1 :] += 1000.0
    mutated_b[cut + 1 :] -= 1000.0
    assert (
        ind.cross_above(mutated_a, mutated_b)[: cut + 1].tolist() == full_above[: cut + 1].tolist()
    )
    assert (
        ind.cross_below(mutated_a, mutated_b)[: cut + 1].tolist() == full_below[: cut + 1].tolist()
    )


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def test_sma_rejects_zero_window() -> None:
    with pytest.raises(ValueError):
        ind.sma([1.0, 2.0], 0)


def test_sma_rejects_negative_window() -> None:
    with pytest.raises(ValueError):
        ind.sma([1.0, 2.0], -3)


def test_sma_rejects_non_integer_window() -> None:
    with pytest.raises(TypeError):
        ind.sma([1.0, 2.0], 2.5)


def test_sma_rejects_boolean_window() -> None:
    with pytest.raises(TypeError):
        ind.sma([1.0, 2.0], True)


def test_sma_window_larger_than_length_gives_all_nan() -> None:
    out = ind.sma([1.0, 2.0, 3.0], 10)
    assert np.isnan(out).all()
    assert len(out) == 3


def test_rolling_mean_prev_window_equal_to_length_gives_all_nan() -> None:
    out = ind.rolling_mean_prev([1.0, 2.0, 3.0], 3)
    assert np.isnan(out).all()


def test_indicators_reject_2d_input() -> None:
    with pytest.raises(ValueError):
        ind.sma(np.zeros((3, 3)), 2)


def test_indicators_reject_boolean_array() -> None:
    with pytest.raises(ValueError):
        ind.sma(np.array([True, False, True]), 2)


def test_indicators_reject_non_numeric_dtype() -> None:
    with pytest.raises(ValueError):
        ind.sma(np.array(["a", "b", "c"]), 2)


def test_atr_rejects_length_mismatch() -> None:
    with pytest.raises(ValueError):
        ind.atr([1.0, 2.0, 3.0], [1.0, 2.0], [1.0, 2.0, 3.0], 2)


def test_cross_above_rejects_length_mismatch() -> None:
    with pytest.raises(ValueError):
        ind.cross_above([1.0, 2.0], [1.0, 2.0, 3.0])


def test_indicators_return_float64() -> None:
    out = ind.sma(np.array([1, 2, 3, 4], dtype=np.int64), 2)
    assert out.dtype == np.float64


def test_cross_above_returns_bool() -> None:
    out = ind.cross_above([1.0, 2.0], [0.0, 0.0])
    assert out.dtype == np.bool_


# ---------------------------------------------------------------------------
# Speed: 1M values in < 0.5s for each indicator.
# ---------------------------------------------------------------------------


def test_indicators_handle_one_million_values_fast() -> None:
    n = 1_000_000
    rng_big = np.random.default_rng(7)
    x = 100 + np.cumsum(rng_big.normal(0, 0.01, n))
    high = x + rng_big.uniform(0, 0.5, n)
    low = x - rng_big.uniform(0, 0.5, n)

    checks = [
        ("sma", lambda: ind.sma(x, 20)),
        ("rolling_mean_prev", lambda: ind.rolling_mean_prev(x, 20)),
        ("rolling_max_prev", lambda: ind.rolling_max_prev(x, 20)),
        ("rolling_min_prev", lambda: ind.rolling_min_prev(x, 20)),
        ("rsi", lambda: ind.rsi(x, 14)),
        ("atr", lambda: ind.atr(high, low, x, 14)),
        ("cross_above", lambda: ind.cross_above(x, high)),
        ("cross_below", lambda: ind.cross_below(x, low)),
    ]
    for name, fn in checks:
        start = time.perf_counter()
        fn()
        elapsed = time.perf_counter() - start
        assert elapsed < 0.5, f"{name} took {elapsed:.3f}s on {n} values"
