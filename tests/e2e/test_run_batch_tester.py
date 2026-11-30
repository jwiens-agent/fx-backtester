"""Tester-added regression test for T15 (card t_12b37843, reviewer round 1).

`tests/e2e/test_run_batch.py::test_oanda_batch_writes_4_run_dirs_and_summary_files_csv_equals_json`
is the test the developer's TEST_HANDOFF.md names as the one that kills
"use `stats` instead of `round_stats(stats)` in `_execute_run`" (mutant
#3). That fixture (`sma_cross(fast=5, slow=10)` against a strictly
monotonic OANDA candle series) produces **zero trades** on every run, so
every pip-valued stat it compares is either `None` or exactly `0.0` --
`round6(0.0) == 0.0` regardless of whether rounding happened at all, so
the comparison in that test is vacuous for architect carry-over (2)
("Summary rows take pip-valued stats from the SAME round6-rounded dict
that write_run_report uses for run.json").

Verified directly (not just asserted): patching `_execute_run` in
`src/fxbt/batch.py` to use `stats_rounded = stats` (skip
`round_stats(stats)` entirely) leaves the full
`tests/e2e/test_run_batch.py` + `tests/cli/test_run_cli.py` suite
(30 tests) **all green** -- i.e. the mutant named in TEST_HANDOFF.md is
not actually killed by any existing test. See TEST_REPORT.md for the
reproduction command.

This test closes that gap with a synthetic-source batch that genuinely
produces multiple, non-trivial-precision trades (so the pip-valued
stats carry real fractional digits), and compares every summary row's
pip-valued keys and `win_rate`/`profit_factor` against the matching
`run.json`'s `stats` dict bit-for-bit, exactly like the existing test --
except with data that can actually distinguish "rounded" from
"unrounded". It is a *coverage* addition, not a claim that the
implementation is wrong: `src/fxbt/batch.py::_execute_run` already
calls `round_stats(stats)` correctly (confirmed by reading the diff and
by the mutation test below), so no application code changes are
requested for this specific concern -- the gap is in test coverage only.
"""

from __future__ import annotations

import json

from fxbt.batch import run_batch
from fxbt.config import AlgorithmConfig, DataConfig, RangeConfig, RunConfig
from fxbt.timeutil import parse_utc

_PIP_KEYS = (
    "total_pips",
    "max_drawdown_pips",
    "avg_win",
    "avg_loss",
    "best_trade",
    "worst_trade",
)


def _synthetic_trading_config(tmp_path, *, workers: int) -> RunConfig:
    # fast=3/slow=8 on seeded synthetic noise crosses repeatedly over a
    # 60-day H1 window, unlike the oanda fixture's strictly monotonic
    # series (which this algorithm never re-crosses after warm-up).
    return RunConfig(
        name=None,
        data=DataConfig(source="synthetic", seed=0),
        cache_dir=str(tmp_path / "cache"),
        algos_dir=str(tmp_path / "algos"),
        out_dir="reports",
        workers=workers,
        spread_pips=0.0,
        algorithms=(AlgorithmConfig(name="sma_cross", params={"fast": 3, "slow": 8}),),
        instruments=("EUR_USD", "USD_JPY"),
        granularities=("H1",),
        ranges=(RangeConfig(start=parse_utc("2024-01-01"), end=parse_utc("2024-03-01")),),
    )


def test_summary_pip_stats_match_run_json_bit_for_bit_with_real_trades(tmp_path) -> None:
    """AC5 / carry-over (2), with non-trivial (non-zero, non-None) pip values.

    Every run here must have `trades >= 1` so the comparison below is
    not vacuous -- if this precondition ever stops holding (e.g. the
    synthetic generator or sma_cross defaults change), the test fails
    loudly on this assertion rather than silently passing on all-zero
    data, which is exactly what let the mutant above through unnoticed.
    """
    out = tmp_path / "batch"
    result = run_batch(_synthetic_trading_config(tmp_path, workers=1), out)

    assert result.had_error is False
    assert len(result.rows) == 2
    non_trivial = 0
    for row in result.rows:
        assert row["status"] == "ok"
        assert row["trades"] >= 1, "fixture must produce real trades, or this check is vacuous"
        run_json_path = out / "runs" / row["run_id"] / "run.json"
        run_stats = json.loads(run_json_path.read_text(encoding="utf-8"))["stats"]
        for key in _PIP_KEYS:
            assert row[key] == run_stats[key], f"{row['run_id']}.{key}"
            if row[key] not in (None, 0, 0.0):
                non_trivial += 1
        assert row["win_rate"] == run_stats["win_rate"]
        assert row["profit_factor"] == run_stats["profit_factor"]
    # Guard against a future fixture change silently regressing back to
    # an all-zero/all-None comparison (the exact failure mode this file
    # exists to catch).
    assert non_trivial >= 2, "expected at least some non-zero pip stats to compare"


def test_workers_1_and_2_pip_stats_still_match_run_json_with_real_trades(tmp_path) -> None:
    """Same as above, run through the `workers=2` (spawn pool) path."""
    out = tmp_path / "batch_w2"
    result = run_batch(_synthetic_trading_config(tmp_path, workers=2), out)

    assert result.had_error is False
    for row in result.rows:
        assert row["trades"] >= 1
        run_json_path = out / "runs" / row["run_id"] / "run.json"
        run_stats = json.loads(run_json_path.read_text(encoding="utf-8"))["stats"]
        for key in _PIP_KEYS:
            assert row[key] == run_stats[key], f"{row['run_id']}.{key}"
