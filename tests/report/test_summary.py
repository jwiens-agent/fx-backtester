"""Tests for `fxbt.report.summary` (docs/PLAN.md §3.13, T15 correction round 1).

R5 (architect decision B5): `summary.html`'s `profit_factor` cell shows
"∞" for a null value when the run had wins, and "n/a" when it did not
-- the same "∞"/"n/a" distinction `runs/<run_id>/report.html` already
gets from `fmt.fmt_profit_factor`, reused here rather than a second,
independent "n/a"-only formatting path.
"""

from __future__ import annotations

from fxbt.config import AlgorithmConfig, DataConfig, RangeConfig, RunConfig
from fxbt.report import run_report, summary
from fxbt.timeutil import parse_utc


def _base_row(**overrides) -> dict:
    row = {
        "run_id": "000-sma_cross-EUR_USD-H1-20240101-20240201",
        "status": "ok",
        "error": "",
        "algo": "sma_cross",
        "params": "{}",
        "instrument": "EUR_USD",
        "granularity": "H1",
        "from": "2024-01-01T00:00:00Z",
        "to": "2024-02-01T00:00:00Z",
        "spread_pips": 0.5,
        "candles": 100,
        "trades": 0,
        "total_pips": None,
        "win_rate": None,
        "profit_factor": None,
        "max_drawdown_pips": None,
        "avg_win": None,
        "avg_loss": None,
        "best_trade": None,
        "worst_trade": None,
        "end_of_data_closes": 0,
        "report": "runs/000-sma_cross-EUR_USD-H1-20240101-20240201/report.html",
    }
    row.update(overrides)
    return row


def test_profit_factor_display_is_infinite_when_null_with_wins() -> None:
    row = _base_row(
        trades=2,
        win_rate=1.0,
        profit_factor=None,
        avg_win=6.25,
        total_pips=12.5,
        max_drawdown_pips=0.0,
        best_trade=7.0,
        worst_trade=5.5,
    )
    assert summary._summary_display(row, "profit_factor") == "\u221e"


def test_profit_factor_display_is_n_a_when_null_without_wins() -> None:
    row = _base_row(trades=0, win_rate=None, profit_factor=None, avg_win=None)
    assert summary._summary_display(row, "profit_factor") == "n/a"


def test_summary_html_shows_infinite_for_an_all_wins_run_and_n_a_for_a_zero_trade_run(
    tmp_path,
) -> None:
    all_wins_row = _base_row(
        run_id="000-sma_cross-EUR_USD-H1-20240101-20240201",
        report="runs/000-sma_cross-EUR_USD-H1-20240101-20240201/report.html",
        trades=2,
        win_rate=1.0,
        profit_factor=None,
        avg_win=6.25,
        total_pips=12.5,
        max_drawdown_pips=0.0,
        best_trade=7.0,
        worst_trade=5.5,
    )
    zero_trade_row = _base_row(
        run_id="001-sma_cross-USD_JPY-H1-20240101-20240201",
        report="runs/001-sma_cross-USD_JPY-H1-20240101-20240201/report.html",
        trades=0,
        win_rate=None,
        profit_factor=None,
        avg_win=None,
    )
    config = RunConfig(
        name="t15-r5",
        data=DataConfig(source="synthetic", seed=0),
        cache_dir=".fxbt/cache",
        algos_dir="algos",
        out_dir="reports",
        workers=1,
        spread_pips=0.0,
        algorithms=(AlgorithmConfig(name="sma_cross", params={"fast": 5, "slow": 10}),),
        instruments=("EUR_USD", "USD_JPY"),
        granularities=("H1",),
        ranges=(RangeConfig(start=parse_utc("2024-01-01"), end=parse_utc("2024-02-01")),),
    )

    summary.write_batch_files(tmp_path, config, [all_wins_row, zero_trade_row])
    html = (tmp_path / "summary.html").read_text(encoding="utf-8")

    all_wins_html = summary._render_summary_row(all_wins_row)
    zero_trade_html = summary._render_summary_row(zero_trade_row)
    assert "\u221e" in all_wins_html
    assert "n/a" in zero_trade_html
    assert all_wins_html in html
    assert zero_trade_html in html


def test_round6_key_tuple_is_shared_with_run_report_not_duplicated() -> None:
    """m5: `fxbt.report.summary`'s round6 key tuple must be the *same*
    object `fxbt.report.run_report` uses, not an independently
    maintained copy that could silently drift out of sync."""
    assert summary._STATS_ROUND6_KEYS is run_report._STATS_ROUND6_KEYS
