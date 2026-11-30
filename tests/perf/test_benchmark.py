"""Performance benchmark test (docs/PLAN.md T8, AC8).

Marked `perf` (docs/PLAN.md §4, pyproject.toml marker registration) so it
can be deselected locally with `-m "not perf"`, but it runs in CI by
default because `pytest -q` (the CI test step, `.github/workflows/ci.yml`)
applies no marker filter.

The budget is 5 seconds for 1,000,000 synthetic M1 candles through
`compute_signals(SmaCross())`, `backtest_signals` and `compute_stats`
(best of 3, docs/PLAN.md T8/R6). It is overridable with the
`FXBT_PERF_BUDGET_S` environment variable, for slower CI runners.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# scripts/ is not a package; import run_benchmark by path so the test does
# not depend on an editable install exposing it, and does not duplicate
# the measurement logic (docs/PLAN.md T8: "the same measurement").
_SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from benchmark import run_benchmark  # noqa: E402

DEFAULT_BUDGET_S = 5.0
N_CANDLES = 1_000_000


def _budget_s() -> float:
    """Resolve the perf budget from FXBT_PERF_BUDGET_S, or the default.

    Raises a clear error if the env var is set but not a valid positive
    number, instead of silently falling back (so a typo's test failure
    points at the real cause).
    """
    raw = os.environ.get("FXBT_PERF_BUDGET_S")
    if raw is None or raw.strip() == "":
        return DEFAULT_BUDGET_S
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"FXBT_PERF_BUDGET_S must be a number, got {raw!r}") from None
    if not (value > 0):
        raise ValueError(f"FXBT_PERF_BUDGET_S must be > 0, got {value!r}")
    return value


@pytest.mark.perf
def test_benchmark_budget() -> None:
    """1M synthetic M1 candles: compute_signals + backtest_signals +
    compute_stats complete within the budget (AC8)."""
    budget_s = _budget_s()

    report = run_benchmark(N_CANDLES, seed=0, repetitions=3)

    assert report["candles"] == N_CANDLES
    times = report["times"]

    # Every stage must have actually measured something: a real
    # computation on 1M candles takes a non-zero, measurable amount of
    # wall-clock time. A mutant that skips timing a stage (e.g. always
    # reporting 0.0, or not calling the stage at all) is caught here.
    for key in ("compute_signals_s", "backtest_signals_s", "compute_stats_s"):
        assert times[key] > 0.0, f"{key} was not measured (got {times[key]!r})"

    # The reported total must really be the sum of the three stage
    # times, not an independently computed (or hard-coded) number. This
    # catches a mutant that measures all three stages but reports a
    # bogus/disconnected total.
    stage_sum = times["compute_signals_s"] + times["backtest_signals_s"] + times["compute_stats_s"]
    assert times["total_s"] == pytest.approx(stage_sum, rel=1e-9)

    assert times["total_s"] < budget_s, (
        f"benchmark total {times['total_s']:.3f}s exceeded the "
        f"{budget_s:.1f}s budget (candles={N_CANDLES})"
    )


def test_budget_env_var_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    """FXBT_PERF_BUDGET_S overrides the default, and invalid values raise."""
    monkeypatch.delenv("FXBT_PERF_BUDGET_S", raising=False)
    assert _budget_s() == DEFAULT_BUDGET_S

    monkeypatch.setenv("FXBT_PERF_BUDGET_S", "12.5")
    assert _budget_s() == 12.5

    monkeypatch.setenv("FXBT_PERF_BUDGET_S", "0")
    with pytest.raises(ValueError, match="must be > 0"):
        _budget_s()

    monkeypatch.setenv("FXBT_PERF_BUDGET_S", "-3")
    with pytest.raises(ValueError, match="must be > 0"):
        _budget_s()

    monkeypatch.setenv("FXBT_PERF_BUDGET_S", "not-a-number")
    with pytest.raises(ValueError, match="must be a number"):
        _budget_s()

    monkeypatch.setenv("FXBT_PERF_BUDGET_S", "")
    assert _budget_s() == DEFAULT_BUDGET_S


def test_run_benchmark_rejects_bad_repetitions() -> None:
    with pytest.raises(ValueError, match="repetitions"):
        run_benchmark(1000, repetitions=0)
