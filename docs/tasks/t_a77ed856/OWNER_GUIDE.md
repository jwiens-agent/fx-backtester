# OWNER_GUIDE.md — T9 correction round 1 (card t_a77ed856)

## What changed and why

The architect requested changes (R1–R3) to T9's per-run report writer
(`fxbt.report.write_run_report`) after review of PR #15:

1. **R1 — equity.csv was not rounded.** The writer's round-1 version wrote
   `cum_pips` in `equity.csv` at full float precision (e.g.
   `-2312.510755878432`), justifying this with a code comment that
   mis-attributed it to "owner decision D2". §3.13 actually says pip values
   are rounded once with `round(x, 6)` before serialization everywhere, and
   D2 only concerns row count (no extra carry-forward point), not
   precision. **Fix:** `equity.csv`'s `cum_pips` is now `fmt.round6(v)`,
   same as `trades.csv`/`run.json`.
2. **R2 — run.json/report.html stats were never rounded.** `max_drawdown_pips`,
   `avg_win`, `avg_loss` etc. were serialized exactly as `compute_stats`
   produced them, with float noise like `2393.846965000004`. **Fix:** the
   six pip-valued stats keys are rounded once, on a copy of the caller's
   `stats` dict, and that one rounded dict feeds both `run.json` and
   `report.html`. `win_rate`/`profit_factor` are ratios and stay unrounded.
3. **R3 — the "every stats key is formatted" test was vacuous.** It checked
   `"5" in html` and `"1" in html`, which pass by coincidence. **Fix:** a new
   test parses the real `<table class="stats">` and compares every cell
   against the expected `fmt.*` output.

Also fixed (recommended by the architect, done because they were cheap):
**m1** (every file's content is now built fully in memory before any file
is written, so a value `json.dumps` can't serialize — e.g. a numpy
scalar — fails before leaving a truncated `run.json` next to already-written
CSVs), **m2** (HTML/CSV price precision now comes from
`result.candles.instrument`, the authoritative source, instead of
`meta["instrument"]`, which can be missing or wrong), and **m5/m6** (stale
doc text: the 60k-candle decimation fixture produces 15,000 trades, not
"~30k"; the OWNER_GUIDE's "nobody ran 1M candles" note is updated with the
reviewer's measured result).

Full context: architect decision —
https://github.com/jwiens-agent/fx-backtester/pull/15#issuecomment-7286744005
; reviewer report —
https://github.com/jwiens-agent/fx-backtester/pull/15#issuecomment-7286515565

## How to run it on the Mac

```
cd /path/to/fx-backtester   # the feat/t9-report worktree/branch
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` -> "All checks passed!"; `ruff format --check` -> "73 files
already formatted"; `pytest -q` -> **1007 passed**.

To see the fix in action, run the architect's own rounding probe (50k M1 candles,
`SmaCross(5, 20)`, spread 1.0 pip):

```
.venv/bin/python
>>> import json, csv
>>> from fxbt import synthetic_candles, backtest, compute_stats
>>> from fxbt.examples.sma_cross import SmaCross
>>> from fxbt.report import write_run_report
>>> candles = synthetic_candles(n=50000, start="2024-01-01", instrument="EUR_USD")
>>> result = backtest(SmaCross(fast=5, slow=20), candles, spread_pips=1.0)
>>> stats = compute_stats(result)
>>> meta = {"run_id": "probe", "algo": "sma_cross", "instrument": "EUR_USD",
...         "granularity": "M1", "from": "2024-01-01", "to": "...", "data_source": "synthetic",
...         "pip_size": 0.0001, "pip_source": "fallback", "spread_pips": 1.0,
...         "candles": 50000, "first_time": stats["first_time"], "last_time": stats["last_time"],
...         "fxbt_version": "0.1.0"}
>>> out = write_run_report("/tmp/probe-report", result, stats, meta, {"fast": 5, "slow": 20})
```

I ran this exact probe. Result: 3,003 trades; **0 of 3,004 `equity.csv` rows have
more than 6 decimals** (round 1 had 3,107 of 3,108); the last `equity.csv`
`cum_pips` (`-2268.739936`) equals the last `trades.csv` `cum_pips`
(`-2268.739936`) exactly; and every pip-valued `run.json` stats key
(`total_pips`, `max_drawdown_pips`, `avg_win`, `avg_loss`, `best_trade`,
`worst_trade`) is rounded to 6 decimals or fewer.

## Step-by-step manual checks

1. **Open `/tmp/probe-report/equity.csv` in a text editor.** Expected: every
   `cum_pips` value has at most 6 digits after the decimal point (before this
   fix, almost every row had 15+ digits).
2. **Compare the last row of `equity.csv` to the last row of `trades.csv`.**
   Expected: both show the same `cum_pips` value (`-2268.739936` in the probe
   above). Before this fix they disagreed in both value and precision.
3. **Open `/tmp/probe-report/run.json` and look at `stats.max_drawdown_pips`,**
   **`stats.avg_win`, `stats.avg_loss`.** Expected: each has at most 6 decimal
   digits (e.g. `2300.418827`, not `2300.418827000004`-style noise).
4. **Open `/tmp/probe-report/report.html` and look at the Stats table's**
   **`win_rate` row.** Expected: shown as a percentage like `34.5%`, not a raw
   ratio like `0.345`.
5. **Run `.venv/bin/pytest -q tests/report/test_run_report.py -v | grep -E`**
   **`"stats_table_cells|rounded_equity_curve|last_value_matches|rounded_on_noisy"`.**
   Expected: all four tests PASS — these are the new R1/R2/R3 tests.

## Files worth reading, in order

1. `src/fxbt/report/run_report.py` — `_write_equity_csv` (R1: now
   `repr(fmt.round6(float(v)))`), `_round_stats` (new, R2), and
   `write_run_report`'s body (now builds everything in memory before
   `mkdir`/writing anything — m1 — and reads `instrument` from
   `result.candles.instrument` — m2).
2. `tests/report/test_run_report.py` — `_noisy_multi_trade_result` (the new
   shared fixture with real float noise, mixed wins/losses, non-zero
   spread) and `_parse_stats_table` (the new stats-table parser for R3),
   then the tests themselves: `test_equity_csv_matches_rounded_equity_curve_elementwise`,
   `test_equity_csv_last_value_matches_trades_csv_last_cum_pips`,
   `test_run_json_stats_pip_keys_rounded_on_noisy_run`,
   `test_stats_table_cells_match_expected_fmt_output`.
3. `docs/tasks/t_642c148d/TEST_REPORT.md` — corrected round-1 test report
   (the "Correction round 1" section at the top explains exactly what
   changed and why).

## Known limits / not tested here

- m3/m4 (additional test-hardening the reviewer suggested — short trades in
  the decimation fixture, SVG structure assertions, a multi-trade
  CSV==JSON equality test) and n1 (nested `params` rendered as a Python
  repr instead of JSON) remain open; the architect's decision marked these
  non-blocking and "fix only if trivial while in the file", and they were
  not touched this round to keep the diff focused on R1–R3.
- This still does not wire `write_run_report` into the CLI — that is T15's
  job, unchanged from round 1.

## CI and PR

- Branch: `feat/t9-report`. Commit: `df7fbc67666618fb4d03a2d511d4f18cc9159d93`.
- CI run: see `gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=df7fbc67666618fb4d03a2d511d4f18cc9159d93"`
  for `lint`, `test (3.11)`, `test (3.13)`, `ci`, all expected `success`.
- PR: https://github.com/jwiens-agent/fx-backtester/pull/15 (unchanged, no
  new PR opened for this correction round).

Kanban card: t_a77ed856 (correction round 1 of T9, card t_642c148d)
