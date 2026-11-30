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
formatted"; `pytest -q` -> **1007 passed** (correction round 1; this includes every
pre-existing test plus the 35 tests in `tests/report/test_run_report.py`; the `perf`
marker is not deselected here, so this also re-runs the T8 benchmark test).

To run only the new suite: `.venv/bin/pytest -q tests/report/test_run_report.py` ->
**35 passed**.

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
| `test_run_json_schema_and_top_level_keys` | 1-trade result | `run.json["schema"] == "fxbt.run/1"`; `meta`/`params` round-trip exactly; `stats` round-trips with its pip-valued keys rounded (R1 correction round 1); `trades` is a list of the right length | §3.13 `run.json` shape |
| `test_run_json_stats_pip_keys_rounded_on_noisy_run` | a ~750-trade, float-noisy fixture | every pip-valued stat in `run.json` equals `round(v, 6)` | §3.13 "rounded once with round(x, 6)" applied to stats (R2) |
| `test_trades_csv_matches_run_json_trades_exactly` | 1-trade result | parsing `trades.csv` (with the documented column types) gives exactly `run.json["trades"]` | **"Parsing trades.csv gives exactly run.json['trades']"** |
| `test_trades_csv_column_order` | 1-trade result | header is the exact §3.13 18-column order | §3.13 `trades.csv` columns |
| `test_trades_csv_exit_signal_time_empty_for_end_of_data` | a trade that closes at end of data | `exit_signal_time == ""`, `end_of_data is True`, `exit_reason == "end_of_data"` | §3.13 "`exit_signal_time` (empty for end of data)" |
| `test_rounding_applied_once_matches_between_csv_and_json` | spread `0.33333333` (float-noise net_pips) | `net_pips` in CSV == `net_pips` in JSON == `round(x, 6)` | "rounded once ... CSV and JSON are written from the *same* rounded values" |
| `test_equity_csv_matches_rounded_equity_curve_elementwise` | float-noisy multi-trade run | every `(time, cum_pips)` row in `equity.csv` equals `round(x, 6)` of `fxbt.stats.equity_curve(result)`, element-wise | **"parsing equity.csv matches equity_curve"**, after §3.13 rounding (R1) |
| `test_equity_csv_last_value_matches_trades_csv_last_cum_pips` | multi-trade, non-zero-spread run | last `equity.csv` row's `cum_pips` == last `trades.csv` row's `cum_pips` | R1: the two files of one run must not disagree |
| `test_equity_csv_no_duplicate_final_point_when_last_exit_is_at_n_minus_1` | a trade whose exit is the last candle | exactly 2 rows (no duplicate final point) | D2 |
| `test_html_has_no_external_resources` | 1-trade result | no `<script src`, no `<link`, no `src=`/`href=` to `http(s)://` (the SVG's `xmlns="http://www.w3.org/2000/svg"` namespace declaration is explicitly not a violation — it fetches nothing) | "no `http://`/`https://` in any `src`/`href`, no `<script src`/`<link`" |
| `test_html_contains_svg_with_path` | 1-trade result | `<svg` and `<path` present | part of "HTML contains an `<svg>` with a path ..." |
| `test_stats_table_cells_match_expected_fmt_output` | float-noisy multi-trade run (wins and losses both present) | parsing `<table class="stats">` gives, for every stats key, exactly the expected `fmt.*` output (`fmt_percent` for win_rate, `fmt_profit_factor`, `fmt_pips` for pip keys, `fmt_int`/`fmt_bool` otherwise) | "... and the formatted value of every stats key" (R3; kills win_rate-shown-raw and pips-at-3dp mutants) |
| `test_html_shows_every_stats_key_name` | 1-trade result | every key in `stats` appears as text in the page | same |
| `test_zero_trades_is_valid` | 0-trade result | `<svg>`/`<path>` present (flat line), `(no trades)` shown, `run.json["trades"] == []`, `trades.csv` has only the header row, `equity.csv` has 2 data rows | "valid for zero trades: the chart is a flat line and the table is empty" |
| `test_zero_trades_profit_factor_is_na_in_html` | 0-trade result | `"n/a"` present | §3.13 profit_factor null/no-wins display |
| `test_all_wins_profit_factor_is_infinity_symbol_in_html` | all-win result | `"∞"` present | §3.13 profit_factor null/with-wins display |
| `test_param_value_script_tag_is_escaped` | `params={"fast": "<script>alert(1)</script>"}` | the raw string never appears; `&lt;script&gt;` does | **"HTML escaping works: ... `<script>` is shown escaped"** |
| `test_meta_value_is_escaped_too` | `meta["algo"] = "<img src=x onerror=1>"` | same escaping, for `meta` as well as `params` | escaping (extended, non-blocking hardening) |
| `test_price_precision_uses_candles_instrument_not_meta` | `meta["instrument"]` deliberately mismatched (EUR_USD) vs. the real JPY candles | HTML/CSV price precision uses `result.candles.instrument` (3dp), not `meta` (5dp) | m2 |
| `test_decimate_caps_point_count` | 100,000-point synthetic curve | decimated output has 1 <= len <= 4000 | "≤ 4000 points" |
| `test_decimate_preserves_time_order` | 10,000-point curve | decimated `time` array is non-decreasing | chart must not run backwards in time |
| `test_decimate_preserves_global_min_and_max` | 20,000-point curve | decimated min/max equal the original min/max | per-bucket min/max decimation semantics |
| `test_decimate_noop_under_limit` | 100-point curve, `max_points=4000` | returned unchanged | decimation is a no-op under the cap |
| `test_large_run_chart_has_at_most_4000_points` | 15,000-trade synthetic run (60k candles) | rendered `<path d="...">` has `<= 4000` points (counted via "H" commands + 1) | **"A 1M-candle, about 50k-trade run writes a chart of ≤ 4000 points"** (scaled down for test speed; the decimation algorithm's point cap is independent of input size, see `test_decimate_caps_point_count` at 100k points for the literal scale) |
| `test_rejects_non_backtest_result` | `object()` as `result` | `TypeError` | input validation |
| `test_rejects_stats_missing_keys` | `stats={"candles": 5}` | `ValueError` mentioning "missing" | input validation |
| `test_rejects_non_dict_meta` / `test_rejects_non_dict_params` | a list / a string | `TypeError` | input validation |
| `test_rejects_empty_run_dir` | `run_dir=""` | `ValueError` | input validation |
| `test_rejects_nan_in_stats` | `stats["total_pips"] = float("nan")` | `ValueError`; `run_dir` never created | "NaN/inf must never reach JSON ... or CSV" |
| `test_rejects_inf_in_params` | `params={"threshold": float("inf")}` | `ValueError`; `run_dir` never created | same |
| `test_no_files_written_when_meta_value_is_not_json_serializable` | `meta["oddity"] = np.int64(5)` | `TypeError`; `run_dir` never created (no truncated `run.json`) | m1 |
| `test_no_files_written_when_params_value_is_not_json_serializable` | `params={"fast": np.int64(10)}` | `TypeError`; `run_dir` never created | m1 |

## Edge cases and failure paths checked

- Zero trades (flat-line chart, empty trade table, `n/a` profit factor).
- All-wins (profit factor `None` with wins -> `"∞"`, not `"n/a"`).
- A trade closing exactly at `time[n-1]` (no duplicate final equity point, D2).
- Float noise in `net_pips` (spread subtraction) rounding identically in CSV and JSON.
- Float noise in `cum_pips` (equity.csv) rounding to `round(x, 6)`, and agreeing with
  `trades.csv`'s last `cum_pips` (R1, correction round 1).
- Float noise in the pip-valued `run.json`/`report.html` stats keys rounding to
  `round(v, 6)` from a single rounded copy shared by both writers (R2, correction round 1).
- The stats table in `report.html` showing the real `fmt.*`-formatted value per key, not
  just the key name or an incidental substring (R3, correction round 1).
- A value `json.dumps` cannot serialize at all (e.g. a numpy scalar in `meta`/`params`)
  failing before any file is written, not leaving a truncated `run.json` (m1, correction
  round 1).
- Price precision using `result.candles.instrument`, immune to a missing/wrong
  `meta["instrument"]` (m2, correction round 1).
- HTML/script injection in both `params` and `meta` values.
- NaN/Infinity in `stats`/`meta`/`params` (rejected before any file is written).
- Non-`BacktestResult`, non-`dict` stats/meta/params, and an empty `run_dir` string.
- A 15,000-trade run (fast enough for the normal suite) exercising the decimation path at a
  scale well above the 4000-point cap; `test_decimate_caps_point_count` separately proves the
  decimation function itself holds the cap at 100,000 input points (the full 1M-candle /
  50k-trade scale named by the acceptance text).

## Full suite

```
.venv/bin/pytest -q
```

Expected: **1007 passed**. (Before this task, `main` has 972 tests; T9 round 1 added 29,
and correction round 1 brought the file to 35.)
