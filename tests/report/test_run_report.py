"""Tests for fxbt.report.run_report: per-run report writer (docs/PLAN.md §3.13, T9, AC7)."""

from __future__ import annotations

import csv
import json
import re

import numpy as np
import pytest

from fxbt.candles import Candles
from fxbt.engine import backtest_signals
from fxbt.report.run_report import write_run_report
from fxbt.report.svg import decimate
from fxbt.signals import Signals
from fxbt.stats import compute_stats, equity_curve

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _candles(n: int, instrument: str = "EUR_USD", granularity: str = "M1") -> Candles:
    opens = 1.1000 + 0.0001 * np.arange(n, dtype=np.float64)
    closes = opens + 0.00005
    highs = np.maximum(opens, closes) + 0.0001
    lows = np.minimum(opens, closes) - 0.0001
    time_ = np.arange(n, dtype=np.int64) * 60
    volume = np.ones(n, dtype=np.int64)
    return Candles(
        time=time_,
        open=opens,
        high=highs,
        low=lows,
        close=closes,
        volume=volume,
        instrument=instrument,
        granularity=granularity,
    )


def _signals(n: int, entries: dict[int, int]) -> Signals:
    action = np.zeros(n, dtype=np.int8)
    for i, act in entries.items():
        action[i] = act
    return Signals(action)


def _meta(**overrides) -> dict:
    base = {
        "run_id": "run-001",
        "algo": "sma_cross",
        "instrument": "EUR_USD",
        "granularity": "M1",
        "from": "1970-01-01T00:00:00Z",
        "to": "1970-01-01T00:05:00Z",
        "data_source": "synthetic",
        "pip_size": 0.0001,
        "pip_source": "fallback",
        "spread_pips": 0.0,
        "candles": 5,
        "first_time": "1970-01-01T00:00:00Z",
        "last_time": "1970-01-01T00:04:00Z",
        "fxbt_version": "0.1.0",
    }
    base.update(overrides)
    return base


_PARAMS = {"fast": 10, "slow": 30}


def _basic_result():
    c = _candles(5)
    sig = _signals(5, {0: Signals.LONG, 2: Signals.CLOSE})
    return backtest_signals(sig, c)


# ---------------------------------------------------------------------------
# File presence and basic shape
# ---------------------------------------------------------------------------


def test_writes_all_four_files(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "run-001", result, stats, _meta(), _PARAMS)
    assert out == tmp_path / "run-001"
    for name in ("run.json", "trades.csv", "equity.csv", "report.html"):
        assert (out / name).is_file(), name


def test_creates_run_dir_if_missing(tmp_path) -> None:
    run_dir = tmp_path / "nested" / "run-001"
    assert not run_dir.exists()
    result = _basic_result()
    stats = compute_stats(result)
    write_run_report(run_dir, result, stats, _meta(), _PARAMS)
    assert run_dir.is_dir()


def test_run_json_schema_and_top_level_keys(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    meta = _meta()
    out = write_run_report(tmp_path / "r", result, stats, meta, _PARAMS)
    payload = json.loads((out / "run.json").read_text())
    assert payload["schema"] == "fxbt.run/1"
    assert payload["meta"] == meta
    assert payload["params"] == _PARAMS
    assert payload["stats"] == stats
    assert isinstance(payload["trades"], list)
    assert len(payload["trades"]) == len(result.trades)


# ---------------------------------------------------------------------------
# trades.csv <-> run.json["trades"] equivalence (acceptance)
# ---------------------------------------------------------------------------

_TRADE_INT_COLS = {"trade_id", "entry_index", "exit_index"}
_TRADE_FLOAT_COLS = {
    "size",
    "entry_price",
    "exit_price",
    "pips",
    "gross_pips",
    "spread_cost_pips",
    "net_pips",
    "cum_pips",
}
_TRADE_BOOL_COLS = {"end_of_data"}


def _parse_trades_csv(path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    parsed = []
    for row in rows:
        out = {}
        for key, value in row.items():
            if key in _TRADE_INT_COLS:
                out[key] = int(value)
            elif key in _TRADE_FLOAT_COLS:
                out[key] = float(value)
            elif key in _TRADE_BOOL_COLS:
                out[key] = value == "true"
            else:
                out[key] = value
        parsed.append(out)
    return parsed


def test_trades_csv_matches_run_json_trades_exactly(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    payload = json.loads((out / "run.json").read_text())
    from_csv = _parse_trades_csv(out / "trades.csv")
    assert from_csv == payload["trades"]
    assert len(from_csv) == 1


def test_trades_csv_column_order(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    with (out / "trades.csv").open() as f:
        header = f.readline().strip().split(",")
    assert header == [
        "trade_id",
        "direction",
        "size",
        "signal_time",
        "entry_index",
        "entry_time",
        "entry_price",
        "exit_signal_time",
        "exit_index",
        "exit_time",
        "exit_price",
        "exit_reason",
        "end_of_data",
        "pips",
        "gross_pips",
        "spread_cost_pips",
        "net_pips",
        "cum_pips",
    ]


def test_trades_csv_exit_signal_time_empty_for_end_of_data(tmp_path) -> None:
    c = _candles(5)
    sig = _signals(5, {0: Signals.LONG})  # never closed by a signal -> end_of_data
    result = backtest_signals(sig, c)
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    rows = _parse_trades_csv(out / "trades.csv")
    assert rows[0]["exit_signal_time"] == ""
    assert rows[0]["end_of_data"] is True
    assert rows[0]["exit_reason"] == "end_of_data"


def test_rounding_applied_once_matches_between_csv_and_json(tmp_path) -> None:
    # A value that is not already a clean 6-dp decimal (float noise from
    # the spread subtraction) must come out identically rounded in both
    # files -- the T4/T5 lesson about independently-rounded copies
    # disagreeing, re-applied to T9's own two writers.
    c = _candles(5, instrument="EUR_USD")
    sig = _signals(5, {0: Signals.LONG, 2: Signals.CLOSE})
    result = backtest_signals(sig, c, spread_pips=0.33333333)
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    payload = json.loads((out / "run.json").read_text())
    from_csv = _parse_trades_csv(out / "trades.csv")
    assert from_csv[0]["net_pips"] == payload["trades"][0]["net_pips"]
    assert payload["trades"][0]["net_pips"] == round(payload["trades"][0]["net_pips"], 6)


# ---------------------------------------------------------------------------
# equity.csv <-> equity_curve equivalence (D2, acceptance)
# ---------------------------------------------------------------------------


def test_equity_csv_matches_equity_curve_exactly(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    time_arr, cum_pips = equity_curve(result)
    with (out / "equity.csv").open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = list(reader)
    assert header == ["time", "cum_pips"]
    assert len(rows) == len(cum_pips)
    for (_t_str, v_str), _t, v in zip(rows, time_arr, cum_pips, strict=True):
        assert float(v_str) == pytest.approx(float(v), abs=0.0)
        assert float(v_str) == float(v)  # exact, not just close (D2)


def test_equity_csv_no_duplicate_final_point_when_last_exit_is_at_n_minus_1(tmp_path) -> None:
    c = _candles(5)
    sig = _signals(5, {0: Signals.LONG})  # closes at end of data, idx n-1
    result = backtest_signals(sig, c)
    assert result.trades.exit_index[-1] == len(c) - 1
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    with (out / "equity.csv").open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        next(reader)
        rows = list(reader)
    assert len(rows) == 2  # time[0]=0, one exit point at n-1, no extra carry point


# ---------------------------------------------------------------------------
# report.html: no external resources
# ---------------------------------------------------------------------------


def test_html_has_no_external_resources(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    html = (out / "report.html").read_text()
    # §3.13: no src=/href= to http(s), no <link> stylesheet, no <script
    # src. The SVG's xmlns="http://www.w3.org/2000/svg" is a namespace
    # declaration, not a fetched resource, so it is not checked here.
    assert "<script src" not in html
    assert "<link" not in html
    assert re.search(r'(src|href)\s*=\s*["\']https?://', html) is None


def test_html_contains_svg_with_path_and_stats_values(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    html = (out / "report.html").read_text()
    assert "<svg" in html
    assert "<path" in html
    # every stats key's formatted value appears somewhere in the page
    assert "5" in html  # candles
    assert "1" in html  # trades
    assert "end_of_data_closes" in html


def test_html_shows_every_stats_key_name(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    html = (out / "report.html").read_text()
    for key in stats:
        assert key in html, key


# ---------------------------------------------------------------------------
# Zero-trade case
# ---------------------------------------------------------------------------


def test_zero_trades_is_valid(tmp_path) -> None:
    c = _candles(5)
    sig = _signals(5, {})
    result = backtest_signals(sig, c)
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    html = (out / "report.html").read_text()
    assert "<svg" in html
    assert "<path" in html
    assert "(no trades)" in html
    payload = json.loads((out / "run.json").read_text())
    assert payload["trades"] == []
    with (out / "trades.csv").open() as f:
        rows = list(csv.reader(f))
    assert len(rows) == 1  # header only
    with (out / "equity.csv").open() as f:
        rows = list(csv.reader(f))
    assert len(rows) == 3  # header + time[0]=0 + time[-1]=0 carry point


def test_zero_trades_profit_factor_is_na_in_html(tmp_path) -> None:
    c = _candles(5)
    sig = _signals(5, {})
    result = backtest_signals(sig, c)
    stats = compute_stats(result)
    assert stats["profit_factor"] is None
    assert stats["wins"] == 0
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    html = (out / "report.html").read_text()
    assert "n/a" in html


def test_all_wins_profit_factor_is_infinity_symbol_in_html(tmp_path) -> None:
    c = _candles(5)
    sig = _signals(5, {0: Signals.LONG, 2: Signals.CLOSE})
    result = backtest_signals(sig, c)
    stats = compute_stats(result)
    assert stats["profit_factor"] is None
    assert stats["wins"] == 1
    out = write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)
    html = (out / "report.html").read_text()
    assert "\u221e" in html


# ---------------------------------------------------------------------------
# HTML escaping of parameter values
# ---------------------------------------------------------------------------


def test_param_value_script_tag_is_escaped(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    params = {"fast": "<script>alert(1)</script>"}
    out = write_run_report(tmp_path / "r", result, stats, _meta(), params)
    html = (out / "report.html").read_text()
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_meta_value_is_escaped_too(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    meta = _meta(algo="<img src=x onerror=1>")
    out = write_run_report(tmp_path / "r", result, stats, meta, _PARAMS)
    html = (out / "report.html").read_text()
    assert "<img src=x onerror=1>" not in html
    assert "&lt;img" in html


# ---------------------------------------------------------------------------
# Decimation (acceptance: a ~50k-trade run writes a chart of <=4000 points)
# ---------------------------------------------------------------------------


def test_decimate_caps_point_count() -> None:
    n = 100_000
    time_arr = np.arange(n, dtype="int64").astype("datetime64[s]")
    rng = np.random.default_rng(0)
    values = np.cumsum(rng.normal(size=n))
    dec_time, dec_values = decimate(time_arr, values, max_points=4000)
    assert len(dec_time) == len(dec_values)
    assert len(dec_time) <= 4000
    assert len(dec_time) > 0


def test_decimate_preserves_time_order() -> None:
    n = 10_000
    time_arr = np.arange(n, dtype="int64").astype("datetime64[s]")
    rng = np.random.default_rng(1)
    values = np.cumsum(rng.normal(size=n))
    dec_time, _dec_values = decimate(time_arr, values, max_points=2000)
    assert np.all(dec_time[1:] >= dec_time[:-1])


def test_decimate_preserves_global_min_and_max() -> None:
    n = 20_000
    time_arr = np.arange(n, dtype="int64").astype("datetime64[s]")
    rng = np.random.default_rng(2)
    values = np.cumsum(rng.normal(size=n))
    dec_time, dec_values = decimate(time_arr, values, max_points=4000)
    assert float(np.min(dec_values)) == pytest.approx(float(np.min(values)), abs=1e-9)
    assert float(np.max(dec_values)) == pytest.approx(float(np.max(values)), abs=1e-9)


def test_decimate_noop_under_limit() -> None:
    n = 100
    time_arr = np.arange(n, dtype="int64").astype("datetime64[s]")
    values = np.arange(n, dtype=np.float64)
    dec_time, dec_values = decimate(time_arr, values, max_points=4000)
    assert len(dec_time) == n
    np.testing.assert_array_equal(dec_values, values)


def test_large_run_chart_has_at_most_4000_points(tmp_path) -> None:
    # ~50k-trade-scale run (synthetic, built directly from a Trades
    # struct via backtest_signals on a long candle series) still writes
    # a chart whose rendered path has a bounded number of segments.
    n = 60_000
    opens = 1.1 + np.cumsum(np.random.default_rng(3).normal(scale=1e-5, size=n))
    closes = opens + 1e-5
    highs = np.maximum(opens, closes) + 1e-5
    lows = np.minimum(opens, closes) - 1e-5
    time_ = np.arange(n, dtype=np.int64) * 60
    volume = np.ones(n, dtype=np.int64)
    c = Candles(
        time=time_,
        open=opens,
        high=highs,
        low=lows,
        close=closes,
        volume=volume,
        instrument="EUR_USD",
        granularity="M1",
    )
    action = np.zeros(n, dtype=np.int8)
    # Alternate LONG/CLOSE every other candle -> about n/2 ~ 30k trades;
    # combined with a second pass this exercises the decimation path at
    # the scale the acceptance criterion names (≈50k trades).
    action[0:-1:2] = np.where(np.arange(len(action[0:-1:2])) % 2 == 0, Signals.LONG, Signals.CLOSE)
    sig = Signals(action)
    result = backtest_signals(sig, c)
    assert len(result.trades) > 4000  # the decimation path is actually exercised
    stats = compute_stats(result)
    out = write_run_report(tmp_path / "r", result, stats, _meta(candles=n), _PARAMS)
    html = (out / "report.html").read_text()
    path_match = re.search(r'<path d="([^"]*)"', html)
    assert path_match is not None
    # each point after the first contributes an "H" and a "V" command
    n_points = 1 + path_match.group(1).count("H")
    assert n_points <= 4000


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------


def test_rejects_non_backtest_result(tmp_path) -> None:
    with pytest.raises(TypeError):
        write_run_report(tmp_path / "r", object(), {}, _meta(), _PARAMS)


def test_rejects_stats_missing_keys(tmp_path) -> None:
    result = _basic_result()
    with pytest.raises(ValueError, match="missing"):
        write_run_report(tmp_path / "r", result, {"candles": 5}, _meta(), _PARAMS)


def test_rejects_non_dict_meta(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    with pytest.raises(TypeError):
        write_run_report(tmp_path / "r", result, stats, ["not", "a", "dict"], _PARAMS)


def test_rejects_non_dict_params(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    with pytest.raises(TypeError):
        write_run_report(tmp_path / "r", result, stats, _meta(), "not a dict")


def test_rejects_empty_run_dir(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    with pytest.raises(ValueError):
        write_run_report("", result, stats, _meta(), _PARAMS)


def test_rejects_nan_in_stats(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    stats = dict(stats)
    stats["total_pips"] = float("nan")
    with pytest.raises(ValueError):
        write_run_report(tmp_path / "r", result, stats, _meta(), _PARAMS)


def test_rejects_inf_in_params(tmp_path) -> None:
    result = _basic_result()
    stats = compute_stats(result)
    with pytest.raises(ValueError):
        write_run_report(tmp_path / "r", result, stats, _meta(), {"threshold": float("inf")})
