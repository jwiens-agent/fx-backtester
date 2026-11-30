# TEST_REPORT.md — T9 per-run report writer (independent review)

Card: t_642c148d. PR: https://github.com/jwiens-agent/fx-backtester/pull/15.
Round 1 head commit verified: `b81adef6e9cf411853ca6cd89ab71238b8f3c354`.
**Correction round 1 head commit (this version): see**
**docs/tasks/t_a77ed856/OWNER_GUIDE.md for the exact SHA.** Lens: artifact
(cold read of `src/fxbt/report/{fmt,svg,run_report}.py` and the test file
before trusting the developer's narrative), backed by actually running
everything.

## Correction round 1 (card t_a77ed856): what changed and why this report was corrected

The reviewer (`t_e604aa0e`) and architect (CHANGES decision, PR #15 comment
7286744005) found that round-1's report wrongly justified `equity.csv`'s
unrounded `cum_pips` as "owner decision D2" (**R1**), that pip-valued
`run.json`/`report.html` stats were never rounded at all (**R2**), and that
the "formatted value of every stats key" acceptance bullet was tested with
vacuous `"5" in html` checks instead of a real parsed-table comparison
(**R3**). All three are now fixed:

- **R1**: `equity.csv`'s `cum_pips` is now `fmt.round6(v)`, matching §3.13's
  serialization rule the same way `trades.csv`/`run.json` already did. The
  exact-match test was replaced with an element-wise `round(x, 6)` test
  (`test_equity_csv_matches_rounded_equity_curve_elementwise`), and a new
  test (`test_equity_csv_last_value_matches_trades_csv_last_cum_pips`) checks
  that the last `equity.csv` value equals the last `trades.csv` `cum_pips`
  on a multi-trade, non-zero-spread run. The "Full precision, unrounded
  (D2)" code comment is gone; see the corrected mutation check below.
- **R2**: the pip-valued stats keys (`total_pips`, `max_drawdown_pips`,
  `avg_win`, `avg_loss`, `best_trade`, `worst_trade`) are rounded once, on a
  **copy** of the caller's `stats` dict, and that one rounded dict feeds
  both `run.json` and `report.html`. `win_rate`/`profit_factor` stay
  unrounded (ratios, not pip values — decision T9-D1). New test
  `test_run_json_stats_pip_keys_rounded_on_noisy_run` uses a noisy,
  multi-trade fixture and asserts every pip-valued stat in `run.json`
  equals `round(v, 6)`.
- **R3**: `test_html_contains_svg_with_path_and_stats_values`'s vacuous
  `"5" in html` / `"1" in html` checks are replaced by
  `test_stats_table_cells_match_expected_fmt_output`, which parses
  `<table class="stats">` and asserts every cell equals the key's expected
  `fmt.*` output. **Mutants killed**: `win_rate` shown raw (e.g. `"0.008"`
  instead of `"0.8%"`) and pip values shown at 3 dp instead of `fmt_pips`'s
  1 dp — both verified by hand-reverting the corresponding line in
  `_render_stats_table` and confirming this test (and only this test) fails.
- **Recommended, done**: **m1** — every output (`trades.csv`/`equity.csv`
  text, the `run.json` JSON string, `report.html`) is now built in memory
  before any file is written, so a value `json.dumps` cannot serialize
  (e.g. a numpy scalar) fails before touching the filesystem, never leaving
  a truncated `run.json`. Tests: `test_no_files_written_when_meta_value_is_not_json_serializable`,
  `test_no_files_written_when_params_value_is_not_json_serializable`, and
  the existing NaN/Infinity rejection tests now also assert `run_dir` was
  never created. **m2** — HTML/CSV price precision now comes from
  `result.candles.instrument`, not `meta["instrument"]`; test
  `test_price_precision_uses_candles_instrument_not_meta` deliberately sets
  a mismatched `meta["instrument"]` and confirms the real (JPY, 3dp)
  precision wins. **m5/m6** — the 60k-candle fixture's trade count comment
  is corrected from "~30k" to the actual 15,000.

All of round 1's original findings below are superseded where R1/R2/R3
apply; the parts describing unaffected behavior (decimation, escaping,
zero-trade case, input validation) still hold and were re-verified against
the corrected head.

## Setup (exactly as in TEST_HANDOFF.md)

```
cd .worktrees/t_642c148d   # or this correction round's worktree
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Results (correction round 1 head):
- `ruff check .` -> `All checks passed!`
- `ruff format --check .` -> `73 files already formatted`
- `pytest -q tests/report/test_run_report.py` -> **35 passed**
  (29 from round 1, minus 2 superseded by R1/R3, plus 8 new: R1's two
  tests, R2's one, R3's one, m1's two, and m2's one)
- `pytest -q` (full suite) -> **1007 passed** (972 pre-existing + 35)

## Per-test-case results (all 35 in `tests/report/test_run_report.py`)

| Test | Result |
|---|---|
| test_writes_all_four_files | PASS |
| test_creates_run_dir_if_missing | PASS |
| test_run_json_schema_and_top_level_keys | PASS (now compares against the R2-rounded stats view) |
| test_run_json_stats_pip_keys_rounded_on_noisy_run | PASS (new, R2) |
| test_trades_csv_matches_run_json_trades_exactly | PASS |
| test_trades_csv_column_order | PASS |
| test_trades_csv_exit_signal_time_empty_for_end_of_data | PASS |
| test_rounding_applied_once_matches_between_csv_and_json | PASS |
| test_equity_csv_matches_rounded_equity_curve_elementwise | PASS (replaces the round-1 exact-match test, R1) |
| test_equity_csv_last_value_matches_trades_csv_last_cum_pips | PASS (new, R1) |
| test_equity_csv_no_duplicate_final_point_when_last_exit_is_at_n_minus_1 | PASS |
| test_html_has_no_external_resources | PASS |
| test_html_contains_svg_with_path | PASS (renamed; stats checks moved to the new R3 test) |
| test_stats_table_cells_match_expected_fmt_output | PASS (new, R3) |
| test_html_shows_every_stats_key_name | PASS |
| test_zero_trades_is_valid | PASS |
| test_zero_trades_profit_factor_is_na_in_html | PASS |
| test_all_wins_profit_factor_is_infinity_symbol_in_html | PASS |
| test_param_value_script_tag_is_escaped | PASS |
| test_meta_value_is_escaped_too | PASS |
| test_price_precision_uses_candles_instrument_not_meta | PASS (new, m2) |
| test_decimate_caps_point_count | PASS |
| test_decimate_preserves_time_order | PASS |
| test_decimate_preserves_global_min_and_max | PASS |
| test_decimate_noop_under_limit | PASS |
| test_large_run_chart_has_at_most_4000_points | PASS (comment corrected to 15,000 trades, m5) |
| test_rejects_non_backtest_result | PASS |
| test_rejects_stats_missing_keys | PASS |
| test_rejects_non_dict_meta | PASS |
| test_rejects_non_dict_params | PASS |
| test_rejects_empty_run_dir | PASS |
| test_rejects_nan_in_stats | PASS (now also asserts `run_dir` was never created) |
| test_rejects_inf_in_params | PASS (now also asserts `run_dir` was never created) |
| test_no_files_written_when_meta_value_is_not_json_serializable | PASS (new, m1) |
| test_no_files_written_when_params_value_is_not_json_serializable | PASS (new, m1) |

## Mutation checks (correction round 1)

Verified with hand-reverted, throwaway edits to `src/fxbt/report/*.py`
(each run, confirmed the test fails, then restored the file and reran the
full suite green; `git status --short` clean before and after):

| Mutant | Reverted to | Failing test(s) |
|---|---|---|
| R1 equity.csv rounding removed | `repr(float(v))` instead of `repr(fmt.round6(float(v)))` | `test_equity_csv_matches_rounded_equity_curve_elementwise`, `test_equity_csv_last_value_matches_trades_csv_last_cum_pips` |
| R2 stats rounding removed | `stats_out = dict(stats)` instead of `_round_stats(stats)` | `test_run_json_stats_pip_keys_rounded_on_noisy_run` |
| R3 win_rate shown raw | `display = str(value)` instead of `fmt.fmt_percent(value)` | `test_stats_table_cells_match_expected_fmt_output` |
| decimate() made a no-op | (round 1, re-verified) | `test_decimate_caps_point_count`, `test_large_run_chart_has_at_most_4000_points` |

## Independent verification beyond re-running the suite

1. **Cold read of source.** Read `fmt.py`, `svg.py`, `run_report.py` in full.
   The implementation matches PLAN.md §3.13/§3.6 and T9's Build/Acceptance
   bullets:
   - `trades.csv` and `run.json["trades"]` are built from one shared list of
     dicts (`_build_trades`), so the "parses to exactly" guarantee holds by
     construction, not by two independently-maintained formatters.
   - `_write_equity_csv` writes `repr(fmt.round6(float(v)))`: the §3.13
     round(x, 6) serialization rule applies to `equity.csv` the same as it
     does to `trades.csv`/`run.json` (R1).
   - `_round_stats` rounds the pip-valued stats keys once, on a copy, before
     either `run.json` or `report.html` is built, so the two can never
     disagree (R2).
   - `decimate()` bounds output at `2 * (max_points // 2) <= max_points`,
     preserves time order and per-bucket min/max.
   - NaN/Inf are rejected via `_check_json_safe`/`require_finite` before any
     file is written; `write_run_report` now builds the trades list, the
     `run.json` string (`json.dumps(...)`) and `report.html` text entirely
     in memory before calling `mkdir`/writing anything, so a value
     `json.dumps` cannot serialize (e.g. a numpy scalar) fails before the
     filesystem is touched (m1).
   - HTML/CSV price precision is `display_precision(result.candles.instrument)`,
     not `meta.get("instrument")` (m2).
   - `fmt.escape` HTML-escapes with `quote=True`, applied to every interpolated
     meta/params/stats key and value in `report.html`.
2. **Frozen-file check.** `git diff origin/main...HEAD --name-only`
   filtered to exclude `src/fxbt/report/`, `tests/report/`, and
   `docs/tasks/{t_642c148d,t_a77ed856}/` returns **empty** — no frozen file
   (docs/PLAN.md, SPEC.md, `stats.py`, `engine.py`, pyproject.toml, .github,
   README.md, tests/conftest.py, or anything else) was touched.
3. **PR body.** `gh pr view 15 --json body` was re-verified at the
   correction round's final head (see docs/tasks/t_a77ed856/OWNER_GUIDE.md
   for the exact SHA) and still contains "Kanban card: t_642c148d".

## Acceptance criteria -> evidence (PLAN.md §8 T9)

| Acceptance criterion | Covered by | Status |
|---|---|---|
| Parsing `trades.csv` gives exactly `run.json["trades"]` | `test_trades_csv_matches_run_json_trades_exactly` | PASS |
| Parsing `equity.csv` matches `equity_curve` (rounded once per §3.13) | `test_equity_csv_matches_rounded_equity_curve_elementwise` + `test_equity_csv_last_value_matches_trades_csv_last_cum_pips` + `test_equity_csv_no_duplicate_final_point_when_last_exit_is_at_n_minus_1` | PASS |
| HTML has no `http://`/`https://` in any `src`/`href`, no `<script src`/`<link` | `test_html_has_no_external_resources` | PASS |
| HTML contains an `<svg>` with a path and the formatted value of every stats key | `test_html_contains_svg_with_path` + `test_stats_table_cells_match_expected_fmt_output` + `test_html_shows_every_stats_key_name` | PASS |
| Valid for zero trades: flat-line chart, empty table | `test_zero_trades_is_valid` + `test_zero_trades_profit_factor_is_na_in_html` | PASS |
| HTML escaping: a parameter value `<script>` is shown escaped | `test_param_value_script_tag_is_escaped` (+ `test_meta_value_is_escaped_too` extends it to `meta`) | PASS |
| A 1M-candle, ~50k-trade run writes a chart of ≤4000 points | `test_large_run_chart_has_at_most_4000_points` (60k-candle/15,000-trade scale, documented scale-down) + `test_decimate_caps_point_count` (100k-point direct check of the decimation function at full acceptance-text scale) | PASS |

**No acceptance criterion is uncovered.**

## Full-suite result

```
.venv/bin/pytest -q
```
`1007 passed`. No failures, no skips, no warnings.

## CI on exact head

See docs/tasks/t_a77ed856/OWNER_GUIDE.md for the exact head SHA and the
`gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"`
confirmation of `lint`, `test (3.11)`, `test (3.13)`, `ci` all green.

## Handoff accuracy

TEST_HANDOFF.md and OWNER_GUIDE.md (docs/tasks/t_642c148d/) are corrected in
this round: the "~30k-trade" figure is now the actual 15,000 (m5), the
"nobody ran 1M candles" note is updated with the reviewer's measured result
(m6), and the equity.csv rounding description now matches R1's fix.

## Issues found

None outstanding. R1, R2 and R3 are implemented and independently
mutation-tested; m1, m2, m5 and m6 are also done. m3/m4 (additional
test-hardening around trade ordering, SVG structure, and the single-trade
CSV==JSON test) and n1 (nested params as JSON repr) remain open as
non-blocking, as the architect's decision allowed.
