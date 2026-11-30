"""Independent tester verification for scripts/benchmark.py (card
t_b73c34cc, T8, AC8).

Written independently of tests/perf/test_benchmark.py: these tests do not
reuse the developer's budget/env-var assertions. Instead they drive the
actual measurement and recording logic with controlled inputs (mocked
``time.perf_counter`` sequences, a counting wrapper around
``synthetic_candles``, a temp ``docs/BENCHMARK.md`` path) so that defects
the developer's own narrative could paper over -- wrong best-of-N
selection, re-generating candles per repetition, a pass/fail column that
does not track the real comparison, or ``--record`` clobbering prior rows
-- are caught directly instead of taken on faith.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import benchmark  # noqa: E402

# ---------------------------------------------------------------------------
# Mutant check: best-of-N must really take the MINIMUM per stage, not the
# average, the max, or the last repetition. Control time.perf_counter
# directly so the result is independent of actual machine speed.
# ---------------------------------------------------------------------------


def test_run_benchmark_takes_minimum_not_average_or_max(monkeypatch: pytest.MonkeyPatch) -> None:
    # 3 repetitions x 3 stages x 2 calls (t0, t1) = 18 perf_counter() calls.
    # Deltas per repetition: rep1 -> 5s/stage, rep2 -> 1s/stage (the true
    # min), rep3 -> 9s/stage. A mutant using mean would report ~5, a mutant
    # using max would report 9, a mutant using "last rep" would report 9.
    deltas_by_rep = [5.0, 1.0, 9.0]
    values = []
    t = 0.0
    for d in deltas_by_rep:
        for _ in range(3):  # 3 stages per repetition
            values.append(t)
            t += d
            values.append(t)

    it = iter(values)
    monkeypatch.setattr(benchmark.time, "perf_counter", lambda: next(it))

    report = benchmark.run_benchmark(500, seed=0, repetitions=3)
    times = report["times"]

    assert times["compute_signals_s"] == pytest.approx(1.0)
    assert times["backtest_signals_s"] == pytest.approx(1.0)
    assert times["compute_stats_s"] == pytest.approx(1.0)
    assert times["total_s"] == pytest.approx(3.0)


# ---------------------------------------------------------------------------
# Mutant check: candles must be generated exactly once (untimed), never
# regenerated per repetition -- the plan explicitly says "not timed" and
# re-generating per rep would also be wasted work hidden inside the loop.
# ---------------------------------------------------------------------------


def test_synthetic_candles_generated_exactly_once_regardless_of_repetitions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"n": 0}
    original = benchmark.synthetic_candles

    def counting_wrapper(*args, **kwargs):
        calls["n"] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(benchmark, "synthetic_candles", counting_wrapper)

    benchmark.run_benchmark(500, seed=0, repetitions=5)

    assert calls["n"] == 1, f"synthetic_candles called {calls['n']} times, expected exactly 1"


# ---------------------------------------------------------------------------
# CLI argument validation: must reject non-positive --candles and
# --repetitions with argparse errors (exit code 2), not silently proceed.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("candles", ["0", "-5"])
def test_cli_rejects_non_positive_candles(candles: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        benchmark.main(["--candles", candles])
    assert exc_info.value.code == 2
    assert "--candles must be > 0" in capsys.readouterr().err


@pytest.mark.parametrize("repetitions", ["0", "-1"])
def test_cli_rejects_non_positive_repetitions(
    repetitions: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        benchmark.main(["--candles", "500", "--repetitions", repetitions])
    assert exc_info.value.code == 2
    assert "--repetitions must be >= 1" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# main()'s return code must really reflect the budget comparison (not a
# hard-coded 0), using a tight real run so it is fast and deterministic.
# ---------------------------------------------------------------------------


def test_main_return_code_reflects_budget_pass_and_fail(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc_fail = benchmark.main(["--candles", "500", "--budget-s", "0.0"])
    capsys.readouterr()  # discard JSON from the failing run
    assert rc_fail == 1

    rc_pass = benchmark.main(["--candles", "500", "--budget-s", "1000.0"])
    assert rc_pass == 0

    # The JSON printed on the passing run must parse and carry the
    # measured keys (sanity check, independent of the dedicated JSON-shape
    # test below).
    report = json.loads(capsys.readouterr().out)
    assert report["times"]["total_s"] < 1000.0


# ---------------------------------------------------------------------------
# --record must append without clobbering prior rows, and the printed JSON
# via plain stdout must be well-formed and complete.
# ---------------------------------------------------------------------------


def test_main_without_record_does_not_touch_benchmark_md(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "BENCHMARK.md"
    monkeypatch.setattr(benchmark, "BENCHMARK_MD", target)

    rc = benchmark.main(["--candles", "500"])
    assert rc == 0
    assert not target.exists()

    report = json.loads(capsys.readouterr().out)
    for key in (
        "candles",
        "seed",
        "repetitions",
        "times",
        "python_version",
        "numpy_version",
        "platform",
    ):
        assert key in report
    for key in ("compute_signals_s", "backtest_signals_s", "compute_stats_s", "total_s"):
        assert key in report["times"]


def test_record_result_appends_without_clobbering_prior_rows(tmp_path: Path) -> None:
    import benchmark as _b

    target = tmp_path / "BENCHMARK.md"
    report1 = _b.run_benchmark(500, seed=0, repetitions=1)
    report2 = _b.run_benchmark(500, seed=1, repetitions=1)

    original_md = _b.BENCHMARK_MD
    _b.BENCHMARK_MD = target
    try:
        _b.record_result(report1, machine="machine-a", budget_s=5.0)
        after_first = target.read_text(encoding="utf-8")
        _b.record_result(report2, machine="machine-b", budget_s=5.0)
        after_second = target.read_text(encoding="utf-8")
    finally:
        _b.BENCHMARK_MD = original_md

    data_lines_first = [
        line
        for line in after_first.splitlines()
        if line.startswith("|") and "recorded (UTC)" not in line
    ]
    data_lines_second = [
        line
        for line in after_second.splitlines()
        if line.startswith("|") and "recorded (UTC)" not in line
    ]
    # Exactly one header separator line ("|---|...") plus data rows; the
    # second call must not have reset/duplicated the header or dropped row 1.
    assert len(data_lines_first) == 2  # separator + row for machine-a
    assert len(data_lines_second) == 3  # separator + row for machine-a + row for machine-b
    assert "machine-a" in after_second
    assert "machine-b" in after_second
    # Row 1's content must be byte-identical before and after the second
    # append (no clobbering/rewriting of prior rows).
    assert after_second.startswith(after_first)


# ---------------------------------------------------------------------------
# The recorded "pass" column must track the real total_s < budget_s
# comparison, in both directions, not a string that is always "yes".
# ---------------------------------------------------------------------------


def test_record_result_pass_column_reflects_real_comparison(tmp_path: Path) -> None:
    import benchmark as _b

    target = tmp_path / "BENCHMARK.md"
    original_md = _b.BENCHMARK_MD
    _b.BENCHMARK_MD = target
    try:
        fast_report = _b.run_benchmark(500, seed=0, repetitions=1)
        _b.record_result(fast_report, machine="m", budget_s=1000.0)

        slow_report = dict(fast_report)
        slow_report["times"] = dict(fast_report["times"])
        slow_report["times"]["total_s"] = 999.0
        _b.record_result(slow_report, machine="m", budget_s=1.0)
        text_both = target.read_text(encoding="utf-8")
    finally:
        _b.BENCHMARK_MD = original_md

    rows = [line for line in text_both.splitlines() if line.startswith("| 20")]
    assert len(rows) == 2
    assert rows[0].rstrip().endswith("| yes |")
    assert rows[1].rstrip().endswith("| no |")


# ---------------------------------------------------------------------------
# Each recorded row must have the same number of "|"-delimited columns as
# the table header, catching header/row-format drift between the two.
# ---------------------------------------------------------------------------


def test_recorded_row_column_count_matches_header_schema() -> None:
    header_cols = benchmark._BENCHMARK_MD_COLUMNS
    report = benchmark.run_benchmark(500, seed=0, repetitions=1)
    row = benchmark._format_row(report, machine="m", budget_s=5.0, passed=True)

    row_cols = [c for c in row.strip().strip("|").split("|")]
    assert len(row_cols) == len(header_cols), (
        f"row has {len(row_cols)} columns, header defines {len(header_cols)}: "
        f"row={row!r} header={header_cols!r}"
    )
