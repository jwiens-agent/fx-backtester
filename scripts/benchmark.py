#!/usr/bin/env python3
"""Performance benchmark for the backtest pipeline (docs/PLAN.md T8, AC8).

Generates 1,000,000 synthetic M1 candles (not timed), then times the three
hot-path stages -- `compute_signals`, `backtest_signals` and
`compute_stats` -- with `time.perf_counter`, taking the best of 3 runs for
each stage. Prints a JSON report with the per-stage times, the total, the
candle count, the Python and numpy versions and the platform.

Usage:

    python scripts/benchmark.py
    python scripts/benchmark.py --record          # also appends a row to docs/BENCHMARK.md
    python scripts/benchmark.py --candles 200000   # smaller run, e.g. for a quick check

This script makes no network calls (data is synthetic) and is safe to run
in CI or on a laptop.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

import numpy as np

# Make `import fxbt` work when running this script directly from a source
# checkout without an editable install (e.g. `python scripts/benchmark.py`).
_SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from fxbt.algorithm import compute_signals  # noqa: E402
from fxbt.engine import backtest_signals  # noqa: E402
from fxbt.examples.sma_cross import SmaCross  # noqa: E402
from fxbt.stats import compute_stats  # noqa: E402
from fxbt.synthetic import synthetic_candles  # noqa: E402

DEFAULT_CANDLES = 1_000_000
DEFAULT_SEED = 0
DEFAULT_REPETITIONS = 3
BENCHMARK_MD = Path(__file__).resolve().parent.parent / "docs" / "BENCHMARK.md"

_BENCHMARK_MD_HEADER = """# fx-backtester performance benchmark (T8, AC8)

Acceptance criterion AC8: 1,000,000 synthetic M1 candles through
`compute_signals` (`SmaCross`), `backtest_signals` and `compute_stats`
complete in under 5 seconds (excluding report writing), on the dev
machine. See `scripts/benchmark.py` and `tests/perf/test_benchmark.py`.

Run with `python scripts/benchmark.py --record` to append a new row below.
Each row is a real measured run; numbers are never hand-edited.

"""

_BENCHMARK_MD_COLUMNS = [
    "recorded (UTC)",
    "machine",
    "python",
    "numpy",
    "platform",
    "candles",
    "compute_signals (s)",
    "backtest_signals (s)",
    "compute_stats (s)",
    "total (s)",
    "budget (s)",
    "pass",
]
_BENCHMARK_MD_HEADER = (
    _BENCHMARK_MD_HEADER
    + "| "
    + " | ".join(_BENCHMARK_MD_COLUMNS)
    + " |\n"
    + "|"
    + "---|" * len(_BENCHMARK_MD_COLUMNS)
    + "\n"
)


def run_benchmark(
    n_candles: int = DEFAULT_CANDLES,
    *,
    seed: int = DEFAULT_SEED,
    repetitions: int = DEFAULT_REPETITIONS,
) -> dict:
    """Run the benchmark once and return a result dict.

    Candle generation is not timed. Each of the three stages
    (`compute_signals`, `backtest_signals`, `compute_stats`) is run
    `repetitions` times and the best (minimum) `time.perf_counter`
    duration is kept, per docs/PLAN.md T8.
    """
    if repetitions < 1:
        raise ValueError(f"repetitions must be >= 1, got {repetitions}")

    candles = synthetic_candles(n_candles, start="2020-01-01", granularity="M1", seed=seed)

    algo = SmaCross()
    best_compute_signals = float("inf")
    best_backtest_signals = float("inf")
    best_compute_stats = float("inf")
    signals = None
    result = None

    for _ in range(repetitions):
        t0 = time.perf_counter()
        signals = compute_signals(algo, candles)
        t1 = time.perf_counter()
        best_compute_signals = min(best_compute_signals, t1 - t0)

        t0 = time.perf_counter()
        result = backtest_signals(signals, candles)
        t1 = time.perf_counter()
        best_backtest_signals = min(best_backtest_signals, t1 - t0)

        t0 = time.perf_counter()
        compute_stats(result)
        t1 = time.perf_counter()
        best_compute_stats = min(best_compute_stats, t1 - t0)

    total = best_compute_signals + best_backtest_signals + best_compute_stats

    return {
        "candles": n_candles,
        "seed": seed,
        "repetitions": repetitions,
        "times": {
            "compute_signals_s": best_compute_signals,
            "backtest_signals_s": best_backtest_signals,
            "compute_stats_s": best_compute_stats,
            "total_s": total,
        },
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "platform": platform.platform(),
    }


def _format_row(report: dict, *, machine: str, budget_s: float, passed: bool) -> str:
    recorded = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    times = report["times"]
    return (
        f"| {recorded} | {machine} | {report['python_version']} | {report['numpy_version']} | "
        f"{report['platform']} | {report['candles']} | {times['compute_signals_s']:.4f} | "
        f"{times['backtest_signals_s']:.4f} | {times['compute_stats_s']:.4f} | "
        f"{times['total_s']:.4f} | {budget_s:.1f} | {'yes' if passed else 'no'} |\n"
    )


def record_result(report: dict, *, machine: str, budget_s: float) -> Path:
    """Append one row for `report` to `docs/BENCHMARK.md`, creating it with
    its header if it does not exist yet. Returns the path written."""
    passed = report["times"]["total_s"] < budget_s
    row = _format_row(report, machine=machine, budget_s=budget_s, passed=passed)

    if not BENCHMARK_MD.exists():
        BENCHMARK_MD.parent.mkdir(parents=True, exist_ok=True)
        BENCHMARK_MD.write_text(_BENCHMARK_MD_HEADER, encoding="utf-8")

    with BENCHMARK_MD.open("a", encoding="utf-8") as f:
        f.write(row)

    return BENCHMARK_MD


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--candles",
        type=int,
        default=DEFAULT_CANDLES,
        help=f"number of candles (default {DEFAULT_CANDLES})",
    )
    parser.add_argument(
        "--seed", type=int, default=DEFAULT_SEED, help="synthetic data seed (default 0)"
    )
    parser.add_argument(
        "--repetitions",
        type=int,
        default=DEFAULT_REPETITIONS,
        help=f"repetitions per stage, best kept (default {DEFAULT_REPETITIONS})",
    )
    parser.add_argument(
        "--record",
        action="store_true",
        help="append a row to docs/BENCHMARK.md with this run's results",
    )
    parser.add_argument(
        "--machine",
        default=platform.node() or "unknown",
        help="machine name to record (default: platform.node())",
    )
    parser.add_argument(
        "--budget-s",
        type=float,
        default=5.0,
        help="pass/fail budget in seconds for the recorded row (default 5.0)",
    )
    args = parser.parse_args(argv)

    if args.candles <= 0:
        parser.error("--candles must be > 0")
    if args.repetitions < 1:
        parser.error("--repetitions must be >= 1")

    report = run_benchmark(args.candles, seed=args.seed, repetitions=args.repetitions)
    print(json.dumps(report, indent=2))

    if args.record:
        path = record_result(report, machine=args.machine, budget_s=args.budget_s)
        print(f"recorded to {path}", file=sys.stderr)

    return 0 if report["times"]["total_s"] < args.budget_s else 1


if __name__ == "__main__":
    raise SystemExit(main())
