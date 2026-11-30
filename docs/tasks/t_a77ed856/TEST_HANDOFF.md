# TEST_HANDOFF.md — T9 correction round 1 (card t_a77ed856)

Branch: `feat/t9-report`. Commit: `df7fbc67666618fb4d03a2d511d4f18cc9159d93`.
PR: https://github.com/jwiens-agent/fx-backtester/pull/15 (no new PR for
this correction round). Scope: `src/fxbt/report/run_report.py` and
`tests/report/test_run_report.py` only, plus the `docs/tasks/t_642c148d/*`
correction notes. No frozen file touched (verified: `git diff
origin/main...HEAD --name-only` outside `src/fxbt/report/`, `tests/report/`
and `docs/tasks/{t_642c148d,t_a77ed856}/` is empty).

## Setup (exactly as typed)

```
cd <worktree>
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check .` -> "All checks passed!"; `ruff format --check .` -> "73 files
already formatted"; `pytest -q` -> **1007 passed**.

To run only the report test file: `.venv/bin/pytest -q tests/report/test_run_report.py`
-> **35 passed**.

## What changed in `write_run_report`

```python
write_run_report(run_dir, result, stats, meta, params) -> Path
```

Same signature as round 1. Internally:
- `_write_equity_csv` now writes `repr(fmt.round6(float(v)))` for `cum_pips` (was
  `repr(float(v))`).
- A new `_round_stats(stats)` returns a **copy** of `stats` with `total_pips`,
  `max_drawdown_pips`, `avg_win`, `avg_loss`, `best_trade`, `worst_trade` rounded via
  `fmt.round6` (keeping `None`); `win_rate`/`profit_factor` are untouched. This rounded
  copy is used for both `run.json`'s `stats` key and `report.html`'s stats table.
- The function body now builds the `run.json` JSON string and the `report.html` text
  **before** calling `run_dir_path.mkdir(...)` or writing any file, so a value
  `json.dumps` can't serialize (e.g. `np.int64`) raises before any file touches disk.
- HTML/CSV price precision now comes from `result.candles.instrument`, not
  `meta.get("instrument")`.

## New/changed test cases and the correction item each one covers

Run individually with `.venv/bin/pytest -q tests/report/test_run_report.py::<name>`.

| Test | Input | Expected result | Covers |
|---|---|---|---|
| `test_equity_csv_matches_rounded_equity_curve_elementwise` | a ~750-trade, float-noisy fixture (`_noisy_multi_trade_result`, non-zero spread) | every `equity.csv` row's `cum_pips`, parsed as `float`, equals `round(x, 6)` of the matching `equity_curve` value; the test also asserts the fixture actually contains noise (so the check is not vacuous) | **R1**: replaces the old exact-match test |
| `test_equity_csv_last_value_matches_trades_csv_last_cum_pips` | same noisy fixture | last `equity.csv` row's `cum_pips` (as `float`) equals last `trades.csv` row's `cum_pips` | **R1**: the two files describing one run must agree |
| `test_run_json_schema_and_top_level_keys` | 1-trade result | `run.json["stats"]` now equals `stats` with the six pip-valued keys explicitly rounded (not raw `stats`) | **R2** (updated existing test) |
| `test_run_json_stats_pip_keys_rounded_on_noisy_run` | same noisy fixture | every pip-valued key in `run.json["stats"]` equals `round(v, 6)`; `win_rate`/`profit_factor` stay exactly as `compute_stats` produced them | **R2** (new) |
| `test_html_contains_svg_with_path` | 1-trade result | `<svg` and `<path` present | unchanged, renamed (stats checks moved out) |
| `test_stats_table_cells_match_expected_fmt_output` | noisy fixture with both wins and losses | parsing `<table class="stats">` gives, for every key, exactly the expected `fmt.*` output (`fmt_percent` for `win_rate`, `fmt_profit_factor`, `fmt_pips` for pip keys, `fmt_int`/`fmt_bool` otherwise) | **R3**: replaces the vacuous `"5" in html` check. **Mutants named/killed**: `win_rate` shown raw (e.g. `"0.008"` instead of `"0.8%"`) and pip values shown at 3 dp instead of `fmt_pips`'s 1 dp. |
| `test_price_precision_uses_candles_instrument_not_meta` | `meta["instrument"]` deliberately set to `EUR_USD` (5dp) while the real candles are `USD_JPY` (3dp) | the HTML trade table cell shows the entry price at 3 dp, never 5 dp | **m2** |
| `test_no_files_written_when_meta_value_is_not_json_serializable` | `meta["oddity"] = np.int64(5)` | `TypeError`; `run_dir` does not exist afterward | **m1** |
| `test_no_files_written_when_params_value_is_not_json_serializable` | `params = {"fast": np.int64(10)}` | `TypeError`; `run_dir` does not exist afterward | **m1** |
| `test_rejects_nan_in_stats` (updated) | `stats["total_pips"] = float("nan")` | `ValueError`; `run_dir` does not exist afterward | **m1** hardening of an existing test |
| `test_rejects_inf_in_params` (updated) | `params={"threshold": float("inf")}` | `ValueError`; `run_dir` does not exist afterward | **m1** hardening of an existing test |
| `test_large_run_chart_has_at_most_4000_points` (comment only) | 60k-candle fixture | unchanged behavior; the misleading "~30k trades" comment is corrected to the actual 15,000 | **m5** |

All other round-1 tests are unchanged and still pass (see
`docs/tasks/t_642c148d/TEST_HANDOFF.md` for the full original table).

## Mutation verification (how to reproduce)

These are the exact hand-mutations used to confirm each new/changed test actually fails
without the fix (restore the file after each check with `git checkout -- <file>`, then
confirm `pytest -q tests/report/test_run_report.py` is back to 35 passed):

1. **R1 mutant** — in `src/fxbt/report/run_report.py`, in `_write_equity_csv`, change
   `writer.writerow([to_iso(t), repr(fmt.round6(float(v)))])` back to
   `writer.writerow([to_iso(t), repr(float(v))])`. Run
   `pytest -q tests/report/test_run_report.py -k "equity_csv_matches_rounded or equity_csv_last_value"`.
   Expected: **2 failed**.
2. **R2 mutant** — in `write_run_report`, change `stats_out = _round_stats(stats)` to
   `stats_out = dict(stats)`. Run
   `pytest -q tests/report/test_run_report.py -k "stats_pip_keys_rounded"`.
   Expected: **1 failed**.
3. **R3 mutant** — in `_render_stats_table`, change `display = fmt.fmt_percent(value)` to
   `display = str(value)` for the `win_rate` branch. Run
   `pytest -q tests/report/test_run_report.py -k "stats_table_cells"`.
   Expected: **1 failed** (`AssertionError: win_rate`).

## Edge cases and failure paths checked

- Same list as round 1 (`docs/tasks/t_642c148d/TEST_HANDOFF.md`), plus:
- A genuinely noisy (random-walk-generated), multi-trade, non-zero-spread run exercising
  both R1 and R2's rounding on real float noise, not a clean single-trade fixture.
- A run with both winning and losing trades, so `avg_win`/`avg_loss`/`win_rate` are all
  non-trivial for the R3 stats-table test.
- A deliberately mismatched `meta["instrument"]` vs. the real candle instrument (m2).
- A numpy scalar (`np.int64`) in `meta`/`params`, which `json.dumps` cannot serialize at
  all (distinct from the NaN/Infinity case, which is caught earlier and explicitly) (m1).

## Full suite

```
.venv/bin/pytest -q
```

Expected: **1007 passed**.

## CI on exact head

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=df7fbc67666618fb4d03a2d511d4f18cc9159d93"
```
then its jobs:

| Check | Status | Conclusion |
|---|---|---|
| lint | completed | success |
| test (3.11) | completed | success |
| test (3.13) | completed | success |
| ci | completed | success |
