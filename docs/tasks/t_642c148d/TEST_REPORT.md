# TEST_REPORT.md — T9 per-run report writer (independent review)

Card: t_642c148d. PR: https://github.com/jwiens-agent/fx-backtester/pull/15
(draft). Head commit verified: `b81adef6e9cf411853ca6cd89ab71238b8f3c354`.
Review round: 1 (no prior `changes_requested`). Lens: artifact (cold read of
`src/fxbt/report/{fmt,svg,run_report}.py` and the test file before trusting
the developer's narrative), backed by actually running everything.

## Setup (exactly as in TEST_HANDOFF.md)

```
cd .worktrees/t_642c148d
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Results:
- `ruff check .` -> `All checks passed!` ✅ (matches handoff)
- `ruff format --check .` -> `73 files already formatted` ✅ (matches handoff)
- `pytest -q tests/report/test_run_report.py` -> **29 passed** ✅ (matches handoff)
- `pytest -q` (full suite) -> **1001 passed** ✅ (matches handoff's "1001 passed";
  972 pre-existing + 29 new)

## Per-test-case results (all 29 in `tests/report/test_run_report.py`)

Reproduced every case from TEST_HANDOFF.md's table individually and as part
of the full run — all **PASS**:

| Test | Result |
|---|---|
| test_writes_all_four_files | PASS |
| test_creates_run_dir_if_missing | PASS |
| test_run_json_schema_and_top_level_keys | PASS |
| test_trades_csv_matches_run_json_trades_exactly | PASS |
| test_trades_csv_column_order | PASS |
| test_trades_csv_exit_signal_time_empty_for_end_of_data | PASS |
| test_rounding_applied_once_matches_between_csv_and_json | PASS |
| test_equity_csv_matches_equity_curve_exactly | PASS |
| test_equity_csv_no_duplicate_final_point_when_last_exit_is_at_n_minus_1 | PASS |
| test_html_has_no_external_resources | PASS |
| test_html_contains_svg_with_path_and_stats_values | PASS |
| test_html_shows_every_stats_key_name | PASS |
| test_zero_trades_is_valid | PASS |
| test_zero_trades_profit_factor_is_na_in_html | PASS |
| test_all_wins_profit_factor_is_infinity_symbol_in_html | PASS |
| test_param_value_script_tag_is_escaped | PASS |
| test_meta_value_is_escaped_too | PASS |
| test_decimate_caps_point_count | PASS |
| test_decimate_preserves_time_order | PASS |
| test_decimate_preserves_global_min_and_max | PASS |
| test_decimate_noop_under_limit | PASS |
| test_large_run_chart_has_at_most_4000_points | PASS |
| test_rejects_non_backtest_result | PASS |
| test_rejects_stats_missing_keys | PASS |
| test_rejects_non_dict_meta | PASS |
| test_rejects_non_dict_params | PASS |
| test_rejects_empty_run_dir | PASS |
| test_rejects_nan_in_stats | PASS |
| test_rejects_inf_in_params | PASS |

## Independent verification beyond re-running the suite

1. **Cold read of source.** Read `fmt.py`, `svg.py`, `run_report.py` in full
   before reading the developer's handoff narrative. The implementation
   matches PLAN.md §3.13/§3.6 and T9's Build/Acceptance bullets:
   - `trades.csv` and `run.json["trades"]` are built from one shared list of
     dicts (`_build_trades`), so the "parses to exactly" guarantee holds by
     construction, not by two independently-maintained formatters.
   - `_write_equity_csv` writes `repr(float(v))` (exact round-trip), distinct
     from the `round(x, 6)` path used for `trades.csv`/`run.json` — correctly
     implements owner decision D2 (equity.csv is NOT rounded to 6dp).
   - `decimate()` bounds output at `2 * (max_points // 2) <= max_points`,
     preserves time order and per-bucket min/max.
   - NaN/Inf are rejected via `_check_json_safe`/`require_finite` before any
     file is written (stats/meta/params all checked up front).
   - `fmt.escape` HTML-escapes with `quote=True`, applied to every interpolated
     meta/params/stats key and value in `report.html`.
2. **Mutation checks (no application files modified — monkeypatched in a
   throwaway scratch script, deleted after use, confirmed clean
   `git status --short` before and after):**
   - Monkeypatched `svg.decimate` to a no-op (mutant: always return the
     input unchanged). Confirmed a 100k-point curve then has
     `len(dec_time) == 100000 > 4000`, i.e. the real `decimate` function is
     load-bearing for `test_decimate_caps_point_count` /
     `test_large_run_chart_has_at_most_4000_points` — those tests are not
     vacuous.
   - Monkeypatched the equity-CSV writer's `repr` to instead write
     `str(round(x, 6))` (mutant: D2 violated, equity.csv rounded like
     trades.csv). Reproduced a genuine mismatch (`1.666667` vs the exact
     `1.6666666699997799`) and confirmed
     `test_equity_csv_matches_equity_curve_exactly`'s exact-equality
     assertion (`float(v_str) == float(v)`, not `pytest.approx`) would catch
     it. Confirms the test is not vacuous and genuinely enforces D2.
3. **Frozen-file check.** `git diff main...feat/t9-report --name-only`
   filtered to exclude `src/fxbt/report/`, `tests/report/`, and
   `docs/tasks/t_642c148d/` returns **empty** — no frozen file (config.py,
   batch.py, discovery.py, `__init__.py`, pyproject.toml, .github, README.md,
   tests/conftest.py, or anything else) was touched. `__init__.py`'s lazy
   public API was not edited (correct — PLAN §3.9 does not require a new
   name for T9).
4. **PR body.** `gh pr view 15` confirms the draft PR body is the
   OWNER_GUIDE content and contains the required "Kanban card: t_642c148d"
   line; `isDraft: true`; `baseRefName: main`; `headRefOid` matches the
   reviewed commit exactly.

## Acceptance criteria -> evidence (PLAN.md §8 T9)

| Acceptance criterion | Covered by | Status |
|---|---|---|
| Parsing `trades.csv` gives exactly `run.json["trades"]` | `test_trades_csv_matches_run_json_trades_exactly` | PASS |
| Parsing `equity.csv` matches `equity_curve` | `test_equity_csv_matches_equity_curve_exactly` + `test_equity_csv_no_duplicate_final_point_when_last_exit_is_at_n_minus_1` | PASS |
| HTML has no `http://`/`https://` in any `src`/`href`, no `<script src`/`<link` | `test_html_has_no_external_resources` | PASS |
| HTML contains an `<svg>` with a path and the formatted value of every stats key | `test_html_contains_svg_with_path_and_stats_values` + `test_html_shows_every_stats_key_name` | PASS |
| Valid for zero trades: flat-line chart, empty table | `test_zero_trades_is_valid` + `test_zero_trades_profit_factor_is_na_in_html` | PASS |
| HTML escaping: a parameter value `<script>` is shown escaped | `test_param_value_script_tag_is_escaped` (+ `test_meta_value_is_escaped_too` extends it to `meta`) | PASS |
| A 1M-candle, ~50k-trade run writes a chart of ≤4000 points | `test_large_run_chart_has_at_most_4000_points` (60k-candle/~30k-trade scale, documented scale-down) + `test_decimate_caps_point_count` (100k-point direct check of the decimation function at full acceptance-text scale) | PASS |

**No acceptance criterion is uncovered.**

## Full-suite result

```
.venv/bin/pytest -q
```
`1001 passed in 13.66s`. No failures, no skips, no warnings.

## CI on exact head

`gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=b81adef6e9cf411853ca6cd89ab71238b8f3c354"`
then its jobs:

| Check | Status | Conclusion |
|---|---|---|
| lint | completed | success |
| test (3.11) | completed | success |
| test (3.13) | completed | success |
| ci | completed | success |

All green on the exact reviewed head commit.

## Handoff accuracy

TEST_HANDOFF.md and OWNER_GUIDE.md were both accurate: setup commands,
expected counts (1001/29), the AC-to-test mapping, and the documented
scale-down rationale for the decimation test (60k-candle proxy for the
1M-candle acceptance text, with a separate 100k-point direct test of
`decimate()` at full scale) all matched what was found in the repo. No
overclaims found; the "known limits" section in OWNER_GUIDE.md (not wired
into the CLI yet — that's T15; exact 1M-candle scale not literally run) is
accurate and appropriately scoped.

## Issues found

None. No correctable defects, no uncovered acceptance criteria, no failing
or pending CI checks.
