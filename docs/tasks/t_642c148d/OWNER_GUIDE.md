# OWNER_GUIDE.md — T9 per-run report writer

## What changed and why

Every backtest run now produces a complete, human-readable report on disk: `run.json`,
`trades.csv`, `equity.csv`, and a self-contained `report.html` you can double-click and open
in a browser with no internet connection. This is `fxbt.report.write_run_report(run_dir,
result, stats, meta, params)`. It doesn't run anything by itself yet — the next task (T15)
will call it once per run inside `fxbt run`, and a later batch-summary writer links to each
run's `report.html`. For now this is a pure, well-tested building block.

Three new files under `src/fxbt/report/`:
- `fmt.py` — number formatting (pips to 1 decimal, prices to 5/3 decimals, percentages,
  "n/a"/"∞" for missing stats) and HTML-escaping.
- `svg.py` — draws the equity curve as an inline `<svg>` step chart, shrinking very long
  curves down to at most 4000 chart points without losing the highest/lowest spikes.
- `run_report.py` — the actual writer: builds the trade list, writes the four files.

## How to run it on the Mac

```
cd /path/to/fx-backtester   # or the worktree for this PR
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expected: `1007 passed`.

To actually see a report, the quickest way (no OANDA token needed) is a short Python session
using the synthetic data generator already in the repo:

```
.venv/bin/python
>>> from fxbt import synthetic_candles, backtest, compute_stats
>>> from fxbt.examples.sma_cross import SmaCross
>>> from fxbt.report import write_run_report
>>> candles = synthetic_candles(n=2000, start="2024-01-01", instrument="EUR_USD")
>>> result = backtest(SmaCross(fast=10, slow=30), candles, spread_pips=1.0)
>>> stats = compute_stats(result)
>>> meta = {"run_id": "demo", "algo": "sma_cross", "instrument": "EUR_USD",
...         "granularity": "M1", "from": "2024-01-01", "to": "...", "data_source": "synthetic",
...         "pip_size": 0.0001, "pip_source": "fallback", "spread_pips": 1.0,
...         "candles": 2000, "first_time": stats["first_time"], "last_time": stats["last_time"],
...         "fxbt_version": "0.1.0"}
>>> write_run_report("/tmp/demo-report", result, stats, meta, {"fast": 10, "slow": 30})
```

Then `open /tmp/demo-report/report.html` on the Mac. Turn off Wi-Fi first if you want to prove
to yourself it's really offline — the page still renders fully.

## Step-by-step manual checks

1. **Open `report.html` with Wi-Fi off.** Expected: page loads normally, with a "Meta",
   "Parameters", "Stats" and "Equity curve" section, each populated. Nothing is blank or shows
   a broken-image icon (there is nothing to fetch).
2. **Look at the equity chart.** Expected: a blue step line, a dashed gray zero line, and a
   number at the top-left and bottom-left (max/min cumulative pips). Below the chart, 5 small
   timestamps.
3. **Scroll to the Trades table.** Expected: one row per trade with entry/exit times, prices,
   and pips, and (if there are more than 500 trades) a line like "`123 more in trades.csv`" at
   the bottom instead of a 10,000-row table.
4. **Open `trades.csv` and `equity.csv` in a spreadsheet app.** Expected: plain, readable
   columns; `equity.csv` has exactly `time,cum_pips`.
5. **Open `run.json` in a text editor.** Expected: valid, indented JSON with `schema`,
   `meta`, `params`, `stats`, `trades` keys.
6. **Try a parameter with a weird value**, e.g. re-run the demo above with
   `{"fast": "<script>alert(1)</script>"}` as the params dict. Expected: `report.html` shows
   the literal text `<script>alert(1)</script>` on the page (harmless text), not a popup — the
   escaping test (`test_param_value_script_tag_is_escaped`) is exactly this check, automated.
7. **Try zero trades** (an algorithm/params combination with no signals, or just pass an
   empty `Signals` array through `backtest_signals`). Expected: the report still opens, the
   chart is a flat line at 0, and the Trades section says "(no trades)".

## Files worth reading, in order

1. `src/fxbt/report/fmt.py` — the small formatting/escaping primitives everything else uses;
   read this first since `svg.py` and `run_report.py` both depend on it.
2. `src/fxbt/report/svg.py` — `decimate()` (the ≤4000-point bucketing) then
   `render_equity_svg()` (turns a time/cum_pips array pair into an `<svg>` string).
3. `src/fxbt/report/run_report.py` — `write_run_report()` at the bottom ties it together;
   read `_build_trades` (how one `Trades` row becomes a dict), then the CSV/JSON writers, then
   the HTML renderers.
4. `tests/report/test_run_report.py` — one test per acceptance bullet in docs/PLAN.md §8 T9;
   read the table in `docs/tasks/t_642c148d/TEST_HANDOFF.md` alongside this file.

## Known limits / not tested here

- This task does not wire `write_run_report` into the CLI (`fxbt run`) — that is T15's job.
  There is no end-to-end "run a real backtest from the command line and look at the report"
  check yet; the check above uses the Python API directly.
- The acceptance text names "a 1M-candle, about 50k-trade run" for the decimation check. The
  automated test uses a 60k-candle / 15,000-trade run instead (fast enough for the normal
  test suite, well above the 4000-point decimation threshold) plus a separate 100,000-point
  direct test of the decimation function itself, which is where the literal "≤ 4000" cap is
  checked at full acceptance-text scale. The reviewer did run the literal 1,000,000-candle
  scale during review (correction round 1): 14,614 trades, 3,654 chart points, write time
  0.45s, valid HTML output. If you want that exact scale run again locally, it's a 2-minute
  follow-up using `fxbt.synthetic_candles(n=1_000_000, ...)`.
- `profit_factor` is displayed to 2 decimal places; §3.13 does not specify a digit count for
  it (only for pips, prices and `win_rate`), so 2 was chosen as a reasonable default. If you
  want a different precision, it's a one-line change in `fmt.fmt_profit_factor`.
- `trade_id` (the first `trades.csv` column) is a 1-based sequence number in exit order; §3.13
  lists the column but does not define its numbering scheme, so this is this task's own
  choice, not a value carried over from an upstream task.
