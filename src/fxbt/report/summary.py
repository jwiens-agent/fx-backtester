"""Batch summary report formats (docs/PLAN.md §3.13, T15, AC5/AC7).

Writes the four files that live at the top of a batch directory:

- `summary.csv`   -- one row per run, the §3.13 column order
- `summary.json`  -- `{"schema": "fxbt.summary/1", "rows": [...]}`, the
  *same* values as the CSV (built from one list of plain-Python-scalar
  dicts, exactly the same pattern `fxbt.report.run_report` uses for
  `trades.csv`/`run.json["trades"]`, so "CSV and JSON match" holds by
  construction)
- `summary.html`  -- self-contained, sortable (inline JS), linking to
  every run's `report.html`
- `batch.json`    -- `{"schema": "fxbt.batch/1", "created", "fxbt_version",
  "config", "runs"}`, where `runs` is the same row list as `summary.json`

`round_stats` is `fxbt.batch`'s single source of truth for "the SAME
round6-rounded dict that write_run_report uses for run.json" (T9-D1,
architect carry-over (2) on T15): it rounds exactly the same pip-valued
keys, with the same `fxbt.report.fmt.round6`, that
`fxbt.report.run_report`'s own (private) rounding step uses. Both
modules compute the identical numbers from the identical input `stats`
dict, so `run.json`'s stats and this batch's summary rows can never
drift apart, without either module reaching into the other's private
internals.
"""

from __future__ import annotations

import csv
import dataclasses
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fxbt.report import fmt
from fxbt.report.run_report import _STATS_ROUND6_KEYS

__all__ = ["round_stats", "write_batch_files"]

_SUMMARY_SCHEMA = "fxbt.summary/1"
_BATCH_SCHEMA = "fxbt.batch/1"

#: §3.13 summary.csv column order.
SUMMARY_COLUMNS = (
    "run_id",
    "status",
    "error",
    "algo",
    "params",
    "instrument",
    "granularity",
    "from",
    "to",
    "spread_pips",
    "candles",
    "trades",
    "total_pips",
    "win_rate",
    "profit_factor",
    "max_drawdown_pips",
    "avg_win",
    "avg_loss",
    "best_trade",
    "worst_trade",
    "end_of_data_closes",
    "report",
)

#: m5: the *same* tuple object `fxbt.report.run_report`'s private
#: `_round_stats` uses before writing run.json/report.html -- imported,
#: not re-typed, so the two modules can never drift onto two different
#: key lists for "the pip-valued §3.6 stats keys that get round6'd".
#: `win_rate` and `profit_factor` are ratios, not pip values, and are
#: deliberately excluded (same decision, same exclusion).


def round_stats(stats: dict) -> dict:
    """Return a *copy* of `stats` with the pip-valued keys round6'd.

    This is the exact same computation (same keys, same `fmt.round6`)
    `fxbt.report.run_report`'s private `_round_stats` applies before
    writing `run.json`/`report.html`. Calling it a second time on an
    already-rounded value is a no-op (`round(round(x, 6), 6) ==
    round(x, 6)`), so a caller may safely round once here and pass the
    result to both `write_run_report` and this module without the two
    ever disagreeing (architect carry-over (2), T15).
    """
    rounded = dict(stats)
    for key in _STATS_ROUND6_KEYS:
        if key in rounded:
            rounded[key] = fmt.round6(rounded[key])
    return rounded


def _check_row_json_safe(row: dict, index: int) -> None:
    for key, value in row.items():
        if isinstance(value, float):
            fmt.require_finite(value, f"rows[{index}].{key}")


def _csv_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        # repr(float) == str(float) in Python 3, and matches exactly what
        # json.dump's float encoder emits, so "CSV and JSON match" holds
        # for every pip-valued/ratio field without a second formatting path.
        return repr(value)
    return str(value)


def _write_summary_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(SUMMARY_COLUMNS)
        for row in rows:
            writer.writerow(_csv_cell(row[col]) for col in SUMMARY_COLUMNS)


def _write_summary_json(path: Path, rows: list[dict]) -> None:
    payload = {"schema": _SUMMARY_SCHEMA, "rows": rows}
    text = json.dumps(payload, indent=2, allow_nan=False) + "\n"
    path.write_text(text, encoding="utf-8")


_CSS = """
body { font-family: -apple-system, Helvetica, Arial, sans-serif; margin: 24px; color: #111; }
h1 { margin-top: 0; }
table { border-collapse: collapse; margin: 0.5em 0; }
th, td { border: 1px solid #ccc; padding: 4px 10px; text-align: left; font-size: 13px; }
th { cursor: pointer; user-select: none; white-space: nowrap; }
th.sorted-asc::after { content: " \\25B2"; }
th.sorted-desc::after { content: " \\25BC"; }
tr.status-error { background: #fdecea; }
.empty { color: #666; font-style: italic; }
"""

#: Inline, self-contained table sort: click a <th data-col> to sort by it
#: (numeric columns compared as numbers, everything else as strings),
#: toggling ascending/descending on repeated clicks. No external script.
_JS = """
(function () {
  function cellValue(row, col) {
    var cell = row.children[col];
    var raw = cell.getAttribute('data-value');
    if (raw === null) { raw = cell.textContent; }
    var num = parseFloat(raw);
    if (!isNaN(num) && String(num) === raw.trim()) { return num; }
    return raw;
  }
  function sortTable(table, col, asc) {
    var tbody = table.tBodies[0];
    var rows = Array.prototype.slice.call(tbody.rows);
    rows.sort(function (a, b) {
      var av = cellValue(a, col), bv = cellValue(b, col);
      if (av < bv) return asc ? -1 : 1;
      if (av > bv) return asc ? 1 : -1;
      return 0;
    });
    rows.forEach(function (row) { tbody.appendChild(row); });
  }
  var table = document.getElementById('summary-table');
  if (!table) { return; }
  var ths = table.tHead.rows[0].cells;
  for (var i = 0; i < ths.length; i++) {
    (function (col, th) {
      th.addEventListener('click', function () {
        var asc = th.getAttribute('data-sort') !== 'asc';
        for (var j = 0; j < ths.length; j++) { ths[j].removeAttribute('data-sort'); }
        for (var j = 0; j < ths.length; j++) {
          ths[j].classList.remove('sorted-asc', 'sorted-desc');
        }
        th.setAttribute('data-sort', asc ? 'asc' : 'desc');
        th.classList.add(asc ? 'sorted-asc' : 'sorted-desc');
        sortTable(table, col, asc);
      });
    })(i, ths[i]);
  }
})();
"""


def _summary_display(row: dict, col: str) -> str:
    if col == "win_rate":
        return fmt.fmt_percent(row[col])
    if col == "profit_factor":
        value = row[col]
        # R5 (§3.13, architect decision B5): null is "∞" when the run
        # had wins, "n/a" when it did not. The summary row has no
        # separate wins count, but `avg_win` is non-null exactly when
        # `wins > 0` (fxbt.stats.compute_stats only sets avg_win when
        # there is at least one winning trade), so that is enough to
        # derive "has wins" without a new CSV column. Reuses
        # fmt.fmt_profit_factor -- the exact same formatting
        # `runs/<run_id>/report.html` uses -- rather than a second,
        # independent "n/a"-only formatting path.
        wins = 1 if row.get("avg_win") is not None else 0
        return fmt.fmt_profit_factor(value, wins)
    pip_cols = (
        "total_pips",
        "max_drawdown_pips",
        "avg_win",
        "avg_loss",
        "best_trade",
        "worst_trade",
    )
    if col in pip_cols:
        return fmt.fmt_pips(row[col])
    if col == "params":
        return row[col]
    value = row[col]
    return "" if value is None else str(value)


def _render_summary_row(row: dict) -> str:
    cells = []
    for col in SUMMARY_COLUMNS:
        raw = row[col]
        data_value = "" if raw is None else str(raw)
        if col == "run_id" and row.get("report"):
            inner = f'<a href="{fmt.escape(row["report"])}">{fmt.escape(raw)}</a>'
        else:
            inner = fmt.escape(_summary_display(row, col))
        cells.append(f'<td data-value="{fmt.escape(data_value)}">{inner}</td>')
    css_class = ' class="status-error"' if row.get("status") == "error" else ""
    return f"<tr{css_class}>" + "".join(cells) + "</tr>"


def _render_summary_table(rows: list[dict]) -> str:
    if not rows:
        return '<p class="empty">(no runs)</p>'
    header = "".join(
        f'<th data-col="{i}">{fmt.escape(col)}</th>' for i, col in enumerate(SUMMARY_COLUMNS)
    )
    body = "\n".join(_render_summary_row(row) for row in rows)
    return (
        '<table id="summary-table">\n<thead><tr>'
        + header
        + "</tr></thead>\n<tbody>\n"
        + body
        + "\n</tbody>\n</table>"
    )


def _render_summary_html(rows: list[dict], *, batch_name: str) -> str:
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>fx-backtester batch summary: {fmt.escape(batch_name)}</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        f"<h1>Batch summary: {fmt.escape(batch_name)}</h1>",
        f"<p>{len(rows)} run(s). Click a column header to sort.</p>",
        _render_summary_table(rows),
        f"<script>{_JS}</script>",
        "</body>",
        "</html>",
    ]
    return "\n".join(parts)


def _write_summary_html(path: Path, rows: list[dict], *, batch_name: str) -> None:
    path.write_text(_render_summary_html(rows, batch_name=batch_name), encoding="utf-8")


def _jsonable(value: Any) -> Any:
    """Recursively turn a (possibly dataclass-of-dataclasses) config value
    into plain JSON-safe types: tuples -> lists, dataclasses -> dicts,
    `np.datetime64` range endpoints -> ISO strings.
    """
    import numpy as np

    from fxbt.timeutil import to_iso

    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _jsonable(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, np.datetime64):
        return to_iso(value)
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, tuple | list):
        return [_jsonable(v) for v in value]
    return value


def config_to_dict(config: object) -> dict:
    """Return a JSON-safe, plain-`dict` normalization of a `RunConfig`."""
    return _jsonable(config)


def write_batch_files(
    batch_dir: str | Path,
    config: object,
    rows: list[dict],
    *,
    now: float | None = None,
) -> None:
    """Write `summary.csv`, `summary.json`, `summary.html` and `batch.json`.

    `rows` must already be in plan order and already carry the
    round6-rounded stats values (`round_stats`, above) -- this function
    only formats and writes them, it never recomputes or re-rounds a
    stat. Every row is checked finite (no NaN/Infinity reaches either
    file) before anything is written.
    """
    batch_dir = Path(batch_dir)
    batch_dir.mkdir(parents=True, exist_ok=True)

    for i, row in enumerate(rows):
        missing = [col for col in SUMMARY_COLUMNS if col not in row]
        if missing:
            raise ValueError(f"rows[{i}] is missing required column(s): {', '.join(missing)}")
        _check_row_json_safe(row, i)

    batch_name = getattr(config, "name", None) or batch_dir.name

    _write_summary_csv(batch_dir / "summary.csv", rows)
    _write_summary_json(batch_dir / "summary.json", rows)
    _write_summary_html(batch_dir / "summary.html", rows, batch_name=batch_name)

    created_s = int(now) if now is not None else int(time.time())
    created = datetime.fromtimestamp(created_s, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    from fxbt import __version__

    batch_payload = {
        "schema": _BATCH_SCHEMA,
        "created": created,
        "fxbt_version": __version__,
        "config": config_to_dict(config),
        "runs": rows,
    }
    batch_text = json.dumps(batch_payload, indent=2, allow_nan=False) + "\n"
    (batch_dir / "batch.json").write_text(batch_text, encoding="utf-8")
