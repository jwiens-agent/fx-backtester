"""Per-run report writer (docs/PLAN.md §3.13, T9, AC7).

`write_run_report(run_dir, result, stats, meta, params)` writes the four
files of one run's report to `run_dir`:

- `run.json`   -- `{"schema": "fxbt.run/1", "meta", "params", "stats", "trades"}`
- `trades.csv` -- one row per trade, exactly the §3.13 column order
- `equity.csv` -- `time,cum_pips`, matching `fxbt.stats.equity_curve` exactly
- `report.html` -- self-contained (no external resources), with the
  stats table, an inline SVG equity chart, and a trade table (first 500
  rows, "N more in trades.csv" beyond that)

`trades.csv` and `run.json["trades"]` are written from the *same* list
of plain-Python-scalar dicts built once by `_build_trades`, so "parsing
trades.csv gives exactly run.json['trades']" holds by construction, not
by two independent formatting paths that could drift apart.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

from fxbt.engine import BacktestResult
from fxbt.report import fmt
from fxbt.report.svg import render_equity_svg
from fxbt.stats import equity_curve
from fxbt.timeutil import to_iso

__all__ = ["write_run_report"]

_RUN_SCHEMA = "fxbt.run/1"

# §3.6 compute_stats key set; write_run_report requires every one of
# these to be present (and, for the HTML table, formats every one of
# them -- see T9's acceptance: "the formatted value of every stats
# key").
_REQUIRED_STATS_KEYS = (
    "candles",
    "trades",
    "long_trades",
    "short_trades",
    "wins",
    "losses",
    "breakeven",
    "total_pips",
    "win_rate",
    "avg_win",
    "avg_loss",
    "profit_factor",
    "max_drawdown_pips",
    "best_trade",
    "worst_trade",
    "end_of_data_closes",
    "first_time",
    "last_time",
    "ignored_last_signal",
)

# §3.13 trades.csv column order.
_TRADE_COLUMNS = (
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
)

# Pip-value/price fields that get the §3.13 "rounded once with
# round(x, 6) before serialization" treatment.
_ROUND6_FIELDS = (
    "entry_price",
    "exit_price",
    "pips",
    "gross_pips",
    "spread_cost_pips",
    "net_pips",
    "cum_pips",
)

# Pip-valued keys in the §3.6 stats dict that get the same §3.13
# round(x, 6) treatment before they reach run.json/report.html.
# `win_rate` and `profit_factor` are ratios, not pip values, so they
# are deliberately excluded (decision T9-D1).
_STATS_ROUND6_KEYS = (
    "total_pips",
    "max_drawdown_pips",
    "avg_win",
    "avg_loss",
    "best_trade",
    "worst_trade",
)

_TRADE_TABLE_LIMIT = 500


def _validate_result(result: object) -> BacktestResult:
    if not isinstance(result, BacktestResult):
        raise TypeError(
            f"result must be a fxbt.BacktestResult instance, got {type(result).__name__}"
        )
    return result


def _validate_stats(stats: object) -> dict:
    if not isinstance(stats, dict):
        raise TypeError(f"stats must be a dict, got {type(stats).__name__}")
    missing = [k for k in _REQUIRED_STATS_KEYS if k not in stats]
    if missing:
        raise ValueError(f"stats is missing required key(s): {', '.join(missing)}")
    return stats


def _validate_meta(meta: object) -> dict:
    if not isinstance(meta, dict):
        raise TypeError(f"meta must be a dict, got {type(meta).__name__}")
    for key in meta:
        if not isinstance(key, str):
            raise TypeError(f"meta keys must be strings, got {type(key).__name__}")
    return meta


def _validate_params(params: object) -> dict:
    if not isinstance(params, dict):
        raise TypeError(f"params must be a dict, got {type(params).__name__}")
    for key in params:
        if not isinstance(key, str):
            raise TypeError(f"params keys must be strings, got {type(key).__name__}")
    return params


def _check_json_safe(value: object, path: str) -> None:
    """Recursively raise ValueError on any NaN/Infinity float in `value`.

    Run before any file is written, so a bad value in `stats`/`meta`/
    `params` fails with a clear, precise path (e.g.
    "params.threshold: non-finite value inf...") instead of surfacing
    later as an opaque `json.dump(allow_nan=False)` error, or (worse)
    after `trades.csv`/`equity.csv` have already been written.
    """
    if isinstance(value, float):
        fmt.require_finite(value, path)
    elif isinstance(value, dict):
        for key, item in value.items():
            _check_json_safe(item, f"{path}.{key}")
    elif isinstance(value, list | tuple):
        for i, item in enumerate(value):
            _check_json_safe(item, f"{path}[{i}]")


def _validate_run_dir(run_dir: object) -> Path:
    if not isinstance(run_dir, str | Path):
        raise TypeError(f"run_dir must be a str or Path, got {type(run_dir).__name__}")
    text = str(run_dir)
    if not text.strip():
        raise ValueError("run_dir must not be empty")
    return Path(run_dir)


def _entry_signal_time(candles, signal_index: int) -> str:
    return to_iso(candles.time[signal_index])


def _build_trades(result: BacktestResult) -> list[dict]:
    """Build the list of per-trade dicts, in exit order (§3.13).

    Every numeric field is a plain Python `int`/`float` (never a numpy
    scalar, which `json.dump` cannot serialize), every pip/price field
    is passed through `fmt.round6`, and every value is checked finite
    before it can reach either writer.
    """
    candles = result.candles
    trades = result.trades
    out: list[dict] = []
    for i in range(len(trades)):
        exit_signal_index = int(trades.exit_signal_index[i])
        exit_signal_time = (
            "" if exit_signal_index < 0 else _entry_signal_time(candles, exit_signal_index)
        )
        row = {
            "trade_id": i + 1,
            "direction": "long" if int(trades.direction[i]) == 1 else "short",
            "size": float(trades.size[i]),
            "signal_time": _entry_signal_time(candles, int(trades.signal_index[i])),
            "entry_index": int(trades.entry_index[i]),
            "entry_time": to_iso(candles.time[int(trades.entry_index[i])]),
            "entry_price": fmt.round6(float(trades.entry_price[i])),
            "exit_signal_time": exit_signal_time,
            "exit_index": int(trades.exit_index[i]),
            "exit_time": to_iso(candles.time[int(trades.exit_index[i])]),
            "exit_price": fmt.round6(float(trades.exit_price[i])),
            "exit_reason": str(trades.exit_reason[i]),
            "end_of_data": bool(trades.end_of_data[i]),
            "pips": fmt.round6(float(trades.pips[i])),
            "gross_pips": fmt.round6(float(trades.gross_pips[i])),
            "spread_cost_pips": fmt.round6(float(trades.spread_cost_pips[i])),
            "net_pips": fmt.round6(float(trades.net_pips[i])),
            "cum_pips": fmt.round6(float(trades.cum_pips[i])),
        }
        for field in _ROUND6_FIELDS:
            fmt.require_finite(row[field], field)
        fmt.require_finite(row["size"], "size")
        out.append(row)
    return out


def _csv_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _write_trades_csv(path: Path, trades: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(_TRADE_COLUMNS)
        for row in trades:
            writer.writerow(_csv_cell(row[col]) for col in _TRADE_COLUMNS)


def _write_equity_csv(path: Path, time_arr: np.ndarray, cum_pips: np.ndarray) -> None:
    bad = np.flatnonzero(~np.isfinite(cum_pips))
    if bad.size:
        raise ValueError(f"equity_curve: non-finite cum_pips at index {int(bad[0])}")
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["time", "cum_pips"])
        for t, v in zip(time_arr, cum_pips, strict=True):
            # §3.13: "Pip values and prices are rounded once with
            # round(x, 6) before serialization, so float noise such as
            # 19.999999998 does not appear." equity.csv is no exception
            # (D2 only says no extra carry-forward row is added here,
            # not that this file skips the rounding rule); the row
            # count and times still match equity_curve exactly.
            writer.writerow([to_iso(t), repr(fmt.round6(float(v)))])


def _round_stats(stats: dict) -> dict:
    """Return a *copy* of `stats` with the pip-valued keys rounded once
    (§3.13's round(x, 6) serialization rule), applied before the dict
    is handed to either run.json or report.html so the two can never
    disagree. `None` (the "no trades"/"no wins" null case) passes
    through unchanged. The caller's `stats` dict is never mutated.
    """
    rounded = dict(stats)
    for key in _STATS_ROUND6_KEYS:
        if key in rounded:
            rounded[key] = fmt.round6(rounded[key])
    return rounded


def _run_json_payload(meta: dict, params: dict, stats: dict, trades: list[dict]) -> dict:
    return {
        "schema": _RUN_SCHEMA,
        "meta": meta,
        "params": params,
        "stats": stats,
        "trades": trades,
    }


def _render_stats_table(stats: dict) -> str:
    pip_keys = {
        "total_pips",
        "avg_win",
        "avg_loss",
        "max_drawdown_pips",
        "best_trade",
        "worst_trade",
    }
    rows = []
    for key in _REQUIRED_STATS_KEYS:
        value = stats[key]
        if key == "win_rate":
            display = fmt.fmt_percent(value)
        elif key == "profit_factor":
            display = fmt.fmt_profit_factor(value, stats["wins"])
        elif key in pip_keys:
            display = fmt.fmt_pips(value)
        elif key == "ignored_last_signal":
            display = fmt.fmt_bool(value)
        elif isinstance(value, bool):
            display = fmt.fmt_bool(value)
        elif isinstance(value, int):
            display = fmt.fmt_int(value)
        else:
            display = fmt.fmt_plain(value)
        rows.append(f"<tr><th>{fmt.escape(key)}</th><td>{fmt.escape(display)}</td></tr>")
    return '<table class="stats">\n' + "\n".join(rows) + "\n</table>"


def _render_params_table(params: dict) -> str:
    if not params:
        return '<p class="empty">(no parameters)</p>'
    rows = [
        f"<tr><th>{fmt.escape(key)}</th><td>{fmt.escape(value)}</td></tr>"
        for key, value in params.items()
    ]
    return '<table class="params">\n' + "\n".join(rows) + "\n</table>"


def _render_meta_table(meta: dict) -> str:
    if not meta:
        return '<p class="empty">(no metadata)</p>'
    rows = [
        f"<tr><th>{fmt.escape(key)}</th><td>{fmt.escape(value)}</td></tr>"
        for key, value in meta.items()
    ]
    return '<table class="meta">\n' + "\n".join(rows) + "\n</table>"


def _render_trades_table(trades: list[dict], instrument: str) -> str:
    if not trades:
        return '<p class="empty">(no trades)</p>'
    shown = trades[:_TRADE_TABLE_LIMIT]
    header = "".join(f"<th>{fmt.escape(col)}</th>" for col in _TRADE_COLUMNS)
    price_cols = {"entry_price", "exit_price"}
    pip_cols = {"pips", "gross_pips", "spread_cost_pips", "net_pips", "cum_pips"}
    body_rows = []
    for row in shown:
        cells = []
        for col in _TRADE_COLUMNS:
            value = row[col]
            if col in price_cols:
                text = fmt.fmt_price(value, instrument)
            elif col in pip_cols:
                text = fmt.fmt_pips(value)
            elif col == "end_of_data":
                text = fmt.fmt_bool(value)
            else:
                text = fmt.fmt_plain(value)
            cells.append(f"<td>{fmt.escape(text)}</td>")
        body_rows.append("<tr>" + "".join(cells) + "</tr>")
    html = (
        '<table class="trades">\n<thead><tr>'
        + header
        + "</tr></thead>\n<tbody>\n"
        + "\n".join(body_rows)
        + "\n</tbody>\n</table>"
    )
    remaining = len(trades) - len(shown)
    if remaining > 0:
        html += f'\n<p class="more">{remaining} more in trades.csv</p>'
    return html


_CSS = """
body { font-family: -apple-system, Helvetica, Arial, sans-serif; margin: 24px; color: #111; }
h1, h2 { margin-top: 1.5em; }
table { border-collapse: collapse; margin: 0.5em 0; }
th, td { border: 1px solid #ccc; padding: 4px 10px; text-align: left; font-size: 13px; }
table.stats th, table.meta th, table.params th { white-space: nowrap; }
.empty, .more { color: #666; font-style: italic; }
"""


def _render_html(
    *,
    meta: dict,
    params: dict,
    stats: dict,
    trades: list[dict],
    time_arr: np.ndarray,
    cum_pips: np.ndarray,
    instrument: str,
) -> str:
    run_id = meta.get("run_id", "")
    svg = render_equity_svg(time_arr, cum_pips)
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>fx-backtester run report: {fmt.escape(run_id)}</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        f"<h1>Run report: {fmt.escape(run_id)}</h1>",
        "<h2>Meta</h2>",
        _render_meta_table(meta),
        "<h2>Parameters</h2>",
        _render_params_table(params),
        "<h2>Stats</h2>",
        _render_stats_table(stats),
        "<h2>Equity curve (cumulative pips)</h2>",
        svg,
        "<h2>Trades</h2>",
        _render_trades_table(trades, instrument),
        "</body>",
        "</html>",
    ]
    return "\n".join(parts)


def write_run_report(
    run_dir: str | Path,
    result: BacktestResult,
    stats: dict,
    meta: dict,
    params: dict,
) -> Path:
    """Write `run.json`, `trades.csv`, `equity.csv` and `report.html` to
    `run_dir` (created if it does not exist) and return `Path(run_dir)`.

    `result` is the `fxbt.BacktestResult` the report describes; `stats`
    is `fxbt.compute_stats(result)`'s dict (§3.6); `meta` and `params`
    are plain `dict`s of JSON-serializable scalars (§3.13's `meta` keys
    and the algorithm's parameters respectively) -- every value in them
    is HTML-escaped on the way into `report.html`, so an untrusted
    parameter value (e.g. the string `"<script>"`) is always shown
    literally, never interpreted as markup.
    """
    run_dir_path = _validate_run_dir(run_dir)
    result = _validate_result(result)
    stats = _validate_stats(stats)
    meta = _validate_meta(meta)
    params = _validate_params(params)
    _check_json_safe(stats, "stats")
    _check_json_safe(meta, "meta")
    _check_json_safe(params, "params")

    # R2 (§3.13): round the pip-valued stats keys once, on a copy, and
    # feed that same rounded dict to both run.json and report.html so
    # they can never disagree. win_rate/profit_factor stay unrounded.
    stats_out = _round_stats(stats)

    trades = _build_trades(result)
    time_arr, cum_pips = equity_curve(result)
    instrument = result.candles.instrument

    # Build every output in memory *before* touching the filesystem
    # (m1): a bad meta/params/stats value (NaN/Infinity, or something
    # json.dumps cannot serialize at all, e.g. a numpy scalar, a Path,
    # a datetime) raises here, before any file -- not even a truncated
    # run.json -- has been written.
    payload = _run_json_payload(meta, params, stats_out, trades)
    # allow_nan=False: a NaN/Infinity anywhere in meta/params/stats
    # raises here instead of producing the invalid JSON tokens
    # NaN/Infinity/-Infinity (not valid JSON, and not what any
    # consumer of run.json would expect).
    json_text = json.dumps(payload, indent=2, allow_nan=False) + "\n"
    html_text = _render_html(
        meta=meta,
        params=params,
        stats=stats_out,
        trades=trades,
        time_arr=time_arr,
        cum_pips=cum_pips,
        instrument=instrument,
    )

    run_dir_path.mkdir(parents=True, exist_ok=True)
    _write_trades_csv(run_dir_path / "trades.csv", trades)
    _write_equity_csv(run_dir_path / "equity.csv", time_arr, cum_pips)
    (run_dir_path / "run.json").write_text(json_text, encoding="utf-8")
    (run_dir_path / "report.html").write_text(html_text, encoding="utf-8")

    return run_dir_path
