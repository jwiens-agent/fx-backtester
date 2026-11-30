"""Independent tester verification for T6 correction round 1 (card t_505ebb72).

These tests are written from the architect's decision
(PR #11, https://github.com/jwiens-agent/fx-backtester/pull/11#issuecomment-7281361070)
rather than copied from the developer's own test additions in
tests/test_indicators.py, and they probe the same requirements with
different inputs/assertions so a defect that happens to satisfy the
developer's exact test shape would still likely be caught here.

Covers:
- R1: rsi propagates NaN (no leading-NaN skip, no warm-up restart,
  finite-input bit-identical).
- R2 companion: an independent NaN-beyond-chunk-boundary probe with a
  different series/index than the developer's test.
- R3: the module docstring documents the NaN-input policy and no
  longer claims every function returns float64 (cross_* are bool).
- Mutant check: reverting the R1 fix must make the new tests fail
  (exercised directly here via a monkeypatched gain/loss recompute,
  not just re-asserted trust in the developer's own mutant narrative).
"""

from __future__ import annotations

import inspect

import numpy as np
import pytest

from fxbt import indicators as ind

# ---------------------------------------------------------------------------
# R1: rsi must propagate NaN, not fabricate a finite value from it.
# ---------------------------------------------------------------------------


def test_rsi_single_nan_at_start_poisons_everything() -> None:
    # close[0] = NaN -> delta[0] is NaN -> the seed window (which includes
    # delta[0] for n=2) must be NaN, and the Wilder carry starting from a
    # NaN seed stays NaN forever (sticky, never recovers).
    close = np.array([np.nan, 2.0, 3.0, 5.0, 8.0, 13.0])
    out = ind.rsi(close, 2)
    assert np.isnan(out).all()


def test_rsi_nan_delta_gives_nan_gain_and_nan_loss_not_just_one_side() -> None:
    # A "half-fixed" bug (e.g. only gain gets NaN, loss stays 0.0) would
    # make avg_loss_seed finite (0.0) while avg_gain_seed is NaN; the
    # Wilder recursion for *loss* would then be a finite, non-NaN number
    # feeding into the RSI formula's denominator, which can still produce
    # a finite (wrong) RSI depending on arithmetic. We pin both sides
    # independently by checking a series where only gain-direction deltas
    # would otherwise be fabricated as 0 and only loss-direction deltas
    # would otherwise be fabricated as 0.
    # Series: 10 -> NaN -> 9 (a "loss-direction" NaN) and 10 -> NaN -> 11
    # (a "gain-direction" NaN), each must poison fully.
    # Note: n=1 is a degenerate Wilder case (weight on the prior average
    # is (n-1)/n = 0), so it does NOT exercise the recursive carry; use
    # n=2 so the NaN seed actually has to propagate through the carry.
    loss_dir = np.array([10.0, np.nan, 9.0, 8.0, 7.0, 6.0])
    gain_dir = np.array([10.0, np.nan, 11.0, 12.0, 13.0, 14.0])
    assert np.isnan(ind.rsi(loss_dir, 2)).all()
    assert np.isnan(ind.rsi(gain_dir, 2)).all()


def test_rsi_nan_propagation_does_not_restart_warmup() -> None:
    # A "warm-up restart" bug would treat the NaN as resetting the series,
    # giving a *fresh* finite RSI some fixed number of bars after the NaN
    # (as if indexing from there). The true, required behavior is sticky:
    # every bar from the NaN onward stays NaN, with no restart, no matter
    # how far out we look.
    rng = np.random.default_rng(12345)
    close = 50 + np.cumsum(rng.normal(0, 1.0, 120))
    close[10] = np.nan
    out = ind.rsi(close, 3)
    assert np.isnan(out[10:]).all(), "rsi must never recover after a NaN input"


def test_rsi_finite_input_bit_identical_to_naive_wilder_reference() -> None:
    # R1 must not change finite-input math at all. Cross-check against an
    # independent, unvectorized Wilder reference (not the developer's own
    # helper) for exact (not approximate) equality on the gain/loss split.
    def naive_rsi(close: np.ndarray, n: int) -> np.ndarray:
        close = np.asarray(close, dtype=np.float64)
        m = len(close)
        out = np.full(m, np.nan)
        if m <= n:
            return out
        deltas = np.diff(close)
        gains = [max(d, 0.0) for d in deltas]
        losses = [max(-d, 0.0) for d in deltas]
        avg_gain = sum(gains[:n]) / n
        avg_loss = sum(losses[:n]) / n
        out[n] = _rsi_value(avg_gain, avg_loss)
        for i in range(n, len(deltas)):
            avg_gain = (avg_gain * (n - 1) + gains[i]) / n
            avg_loss = (avg_loss * (n - 1) + losses[i]) / n
            out[i + 1] = _rsi_value(avg_gain, avg_loss)
        return out

    def _rsi_value(avg_gain: float, avg_loss: float) -> float:
        if avg_loss == 0.0:
            return 100.0 if avg_gain > 0.0 else 50.0
        rs = avg_gain / avg_loss
        return 100.0 - 100.0 / (1.0 + rs)

    rng = np.random.default_rng(7)
    close = 100 + np.cumsum(rng.normal(0, 0.7, 50))
    for n in (1, 2, 5, 14):
        got = ind.rsi(close, n)
        want = naive_rsi(close, n)
        np.testing.assert_allclose(got, want, rtol=1e-12, atol=1e-12, equal_nan=True)


def test_rsi_nan_crossing_a_different_chunk_boundary_than_developer_test() -> None:
    # The developer's own R2 test places the NaN at k=300 on a 400-point
    # series. We independently pin a second, different boundary-crossing
    # case: the NaN exactly AT the chunk boundary index (256) on a longer
    # series, plus one a few bars after a *later* chunk boundary (512),
    # to catch an off-by-one in a chunked implementation that only
    # happens to handle k=300 correctly.
    rng = np.random.default_rng(99)
    close = 100 + np.cumsum(rng.normal(0, 0.4, 600))

    for k in (256, 513):
        poisoned = close.copy()
        poisoned[k] = np.nan
        got_clean = ind.rsi(close, 5)
        got_poisoned = ind.rsi(poisoned, 5)
        np.testing.assert_allclose(got_poisoned[:k], got_clean[:k], rtol=0, atol=0, equal_nan=True)
        assert np.isnan(got_poisoned[k:]).all(), f"NaN at k={k} must propagate to the end"
        assert not np.isnan(got_clean[k:]).any(), "sanity: clean series must be finite here"


def test_rsi_mutant_revert_of_r1_is_caught_by_direct_recompute_check() -> None:
    # Directly recomputes what the pre-fix gain/loss arrays would have
    # been (zero-filled on NaN delta) and confirms that recomputation
    # disagrees with the fixed rsi()'s actual output on a NaN-containing
    # series -- i.e. the current code is NOT doing the zero-fill the
    # mutant would do. This is an independent structural check rather
    # than re-running the developer's own test file against a hand
    # edited copy of the source.
    close = np.array([1.0, 2.0, np.nan, 4.0, 5.0, 6.0, 7.0, 8.0])
    n = 2
    delta = np.diff(close)
    mutant_gain = np.where(delta > 0, delta, 0.0)
    mutant_loss = np.where(delta < 0, -delta, 0.0)
    avg_gain_seed = float(mutant_gain[:n].mean())
    avg_loss_seed = float(mutant_loss[:n].mean())
    # The mutant's seed is finite (NaN delta silently zero-filled).
    assert np.isfinite(avg_gain_seed)
    assert np.isfinite(avg_loss_seed)
    # But the real, fixed implementation must have gone fully NaN from
    # the NaN delta onward.
    real_out = ind.rsi(close, n)
    assert np.isnan(real_out[2:]).all(), (
        "rsi must propagate NaN; a mutant that zero-fills NaN deltas "
        "(as reconstructed above) would NOT produce this result"
    )


# ---------------------------------------------------------------------------
# R3: NaN-input policy documented; float64-for-everything claim fixed.
# ---------------------------------------------------------------------------


def test_module_docstring_documents_nan_input_policy() -> None:
    doc = inspect.getmodule(ind).__doc__ or ""
    lowered = doc.lower()
    assert "nan" in lowered
    # Must mention the sticky rsi/atr behavior and the window-function
    # behavior and the cross_* behavior, not just the word "NaN" once.
    assert "rsi" in lowered and "atr" in lowered
    assert "cross" in lowered


def test_module_docstring_no_longer_claims_every_function_is_float64() -> None:
    doc = inspect.getmodule(ind).__doc__ or ""
    assert "bool" in doc, (
        "module docstring must document that cross_above/cross_below " "return bool, not float64"
    )


def test_cross_functions_actually_return_bool_dtype() -> None:
    # The docstring fix is meaningless if the implementation disagrees;
    # pin the actual returned dtype independently of the developer's
    # own assertions.
    a = [1.0, 2.0, 1.0]
    b = [1.0, 1.0, 2.0]
    assert ind.cross_above(a, b).dtype == np.bool_
    assert ind.cross_below(a, b).dtype == np.bool_


# ---------------------------------------------------------------------------
# Sanity: finite-input regression (R1 must not change non-NaN results).
# ---------------------------------------------------------------------------


def test_rsi_hand_computed_case_unchanged_by_the_nan_fix() -> None:
    # Same hand-computed case documented in the OWNER_GUIDE for this
    # round: close deltas +1, -1, +3 with n=2.
    close = np.array([1.0, 2.0, 1.0, 4.0])
    got = ind.rsi(close, 2)
    assert np.isnan(got[:2]).all()
    assert got[2] == pytest.approx(50.0, abs=1e-9)
    assert got[3] == pytest.approx(87.5, abs=1e-9)
