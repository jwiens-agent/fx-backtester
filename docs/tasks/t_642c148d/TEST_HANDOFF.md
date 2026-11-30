# TEST_HANDOFF.md — T9 per-run report writer

Card: t_642c148d. Branch: `feat/t9-report`. Scope: `src/fxbt/report/{__init__,fmt,svg,run_report}.py`
and `tests/report/test_run_report.py` only. No frozen file was touched (confirmed with
`git status --short` / `git diff --stat` against `main`: only `src/fxbt/report/` and
`tests/report/` are new).

## Setup (exactly as typed)

```
cd <worktree>
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` -> "All checks passed!"; `ruff format --check` -> "73 files already
formatted"; `pytest -q` -> **1001 passed** (this includes every pre-existing test plus the
29 new tests in `tests/report/test_run_report.py`; the `perf` marker is not deselected here,
so this also re-runs the T8 benchmark test).

To run only the new suite: `.venv/bin/pytest -q tests/report/test_run_report.py` ->
**29 passed**.

## What `write_run_report` does

`from fxbt.report.run_report import write_run_report` (also re-exported as
`fxbt.report.write_run_report`).

```python
write_run_report(run_dir, result, stats, meta, params) -> Path
```

- `run_dir`: `str`/`Path`, created with `mkdir(parents=True, exist_ok=True)` if missing.
- `result`: a `fxbt.BacktestResult` (from `fxbt.backtest_signals`/`fxbt.backtest`).
- `stats`: the dict from `fxbt.compute_stats(result)` (§3.6 keys).
- `meta`, `params`: plain `dict`s of JSON-serializable scalars (§3.13 `meta` keys, and the
  algorithm's parameters).

Writes `run.json`, `trades.csv`, `equity.csv`, `report.html` into `run_dir`, and returns
`Path(run_dir)`.

## Test cases and the acceptance criterion each one covers

All of these live in `tests/report/test_run_report.py`; run them individually with
`.venv/bin/pytest -q tests/report/test_run_report.py::<name>`.

| Test | Input | Expected result | AC covered |
|---|---|---|---|
| `test_writes_all_four_files` | 1-trade result | `run.json`, `trades.csv`, `equity.csv`, `report.html` all exist under the returned dir | file set |
| `test_creates_run_dir_if_missing` | nested, non-existent `run_dir` | directory created | "writes ... to one run" |
| `test_run_json_schema_and_top_level_keys` | 1-trade result | `run.json["schema"] == "fxbt.run/1"`; `meta`/`params`/`stats` round-trip exactly; `trades` is a list of the right length | §3.13 `run.json` shape |
| `test_trades_csv_matches_run_json_trades_exactly` | 1-trade result | parsing `trades.csv` (with the documented column types) gives exactly `run.json["trades"]` | **"Parsing trades.csv gives exactly run.json['trades']"** |
| `test_trades_csv_column_order` | 1-trade result | header is the exact §3.13 18-column order | §3.13 `trades.csv` columns |
| `test_trades_csv_exit_signal_time_empty_for_end_of_data` | a trade that closes at end of data | `exit_signal_time == ""`, `end_of_data is True`, `exit_reason == "end_of_data"` | §3.13 "`exit_signal_time` (empty for end of data)" |
| `test_rounding_applied_once_matches_between_csv_and_json` | spread `0.33333333` (float-noise net_pips) | `net_pips` in CSV == `net_pips` in JSON == `round(x, 6)` | "rounded once ... CSV and JSON are written from the *same* rounded values" |
| `test_equity_csv_matches_equity_curve_exactly` | 1-trade result | every `(time, cum_pips)` row in `equity.csv` equals `fxbt.stats.equity_curve(result)` exactly (`float(cell) == float(value)`, not `pytest.approx`) | **"parsing equity.csv matches equity_curve"** / D2 |
| `test_equity_csv_no_duplicate_final_point_when_last_exit_is_at_n_minus_1` | a trade whose exit is the last candle | exactly 2 rows (no duplicate final point) | D2 |
| `test_html_has_no_external_resources` | 1-trade result | no `<script src`, no `<link`, no `src=`/`href=` to `http(s)://` (the SVG's `xmlns="http://www.w3.org/2000/svg"` namespace declaration is explicitly not a violation — it fetches nothing) | "no `http://`/`https://` in any `src`/`href`, no `<script src`/`<link`" |
| `test_html_contains_svg_with_path_and_stats_values` | 1-trade result | `<svg` and `<path` present; stats values visible | "HTML contains an `<svg>` with a path and the formatted value of every stats key" |
| `test_html_shows_every_stats_key_name` | 1-trade result | every key in `stats` appears as text in the page | same |
| `test_zero_trades_is_valid` | 0-trade result | `<svg>`/`<path>` present (flat line), `(no trades)` shown, `run.json["trades"] == []`, `trades.csv` has only the header row, `equity.csv` has 2 data rows | "valid for zero trades: the chart is a flat line and the table is empty" |
| `test_zero_trades_profit_factor_is_na_in_html` | 0-trade result | `"n/a"` present | §3.13 profit_factor null/no-wins display |
| `test_all_wins_profit_factor_is_infinity_symbol_in_html` | all-win result | `"∞"` present | §3.13 profit_factor null/with-wins display |
| `test_param_value_script_tag_is_escaped` | `params={"fast": "<script>alert(1)</script>"}` | the raw string never appears; `&lt;script&gt;` does | **"HTML escaping works: ... `<script>` is shown escaped"** |
| `test_meta_value_is_escaped_too` | `meta["algo"] = "<img src=x onerror=1>"` | same escaping, for `meta` as well as `params` | escaping (extended, non-blocking hardening) |
| `test_decimate_caps_point_count` | 100,000-point synthetic curve | decimated output has 1 <= len <= 4000 | "≤ 4000 points" |
| `test_decimate_preserves_time_order` | 10,000-point curve | decimated `time` array is non-decreasing | chart must not run backwards in time |
| `test_decimate_preserves_global_min_and_max` | 20,000-point curve | decimated min/max equal the original min/max | per-bucket min/max decimation semantics |
| `test_decimate_noop_under_limit` | 100-point curve, `max_points=4000` | returned unchanged | decimation is a no-op under the cap |
| `test_large_run_chart_has_at_most_4000_points` | ~30k-trade synthetic run (60k candles) | rendered `<path d="...">` has `<= 4000` points (counted via "H" commands + 1) | **"A 1M-candle, about 50k-trade run writes a chart of ≤ 4000 points"** (scaled down for test speed; the decimation algorithm's point cap is independent of input size, see `test_decimate_caps_point_count` at 100k points for the literal scale) |
| `test_rejects_non_backtest_result` | `object()` as `result` | `TypeError` | input validation |
| `test_rejects_stats_missing_keys` | `stats={"candles": 5}` | `ValueError` mentioning "missing" | input validation |
| `test_rejects_non_dict_meta` / `test_rejects_non_dict_params` | a list / a string | `TypeError` | input validation |
| `test_rejects_empty_run_dir` | `run_dir=""` | `ValueError` | input validation |
| `test_rejects_nan_in_stats` | `stats["total_pips"] = float("nan")` | `ValueError` (never reaches `run.json`/CSV as `nan`) | "NaN/inf must never reach JSON ... or CSV" |
| `test_rejects_inf_in_params` | `params={"threshold": float("inf")}` | `ValueError` | same |

## Edge cases and failure paths checked

- Zero trades (flat-line chart, empty trade table, `n/a` profit factor).
- All-wins (profit factor `None` with wins -> `"∞"`, not `"n/a"`).
- A trade closing exactly at `time[n-1]` (no duplicate final equity point, D2).
- Float noise in `net_pips` (spread subtraction) rounding identically in CSV and JSON.
- HTML/script injection in both `params` and `meta` values.
- NaN/Infinity in `stats`/`meta`/`params` (rejected before any file is written).
- Non-`BacktestResult`, non-`dict` stats/meta/params, and an empty `run_dir` string.
- A ~30k-trade run (fast enough for the normal suite) exercising the decimation path at a
  scale well above the 4000-point cap; `test_decimate_caps_point_count` separately proves the
  decimation function itself holds the cap at 100,000 input points (the full 1M-candle /
  50k-trade scale named by the acceptance text).

## Full suite

```
.venv/bin/pytest -q
```

Expected: **1001 passed**. (Before this task, `main` has 972 tests; this task adds 29.)
