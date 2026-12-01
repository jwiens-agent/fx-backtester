# fxbt — fx-backtester

Fast backtesting of user-written Python trading algorithms on historical
forex candles from the OANDA demo API. Results are reported as pips gained
or lost over time, with position size as a simple multiplier.

- Spec: [SPEC.md](SPEC.md)
- Plan: [docs/PLAN.md](docs/PLAN.md) (written by the architect)
- Tutorial: [docs/TUTORIAL.md](docs/TUTORIAL.md) — write and run your own
  algorithm in under ~20 lines
- Benchmark: [docs/BENCHMARK.md](docs/BENCHMARK.md) — the 1M-candle
  performance budget (AC8)
- Owner smoke test: [scripts/smoke_test.py](scripts/smoke_test.py) — exercise
  the real OANDA demo path with your own token (AC11, never run in CI)

## Setup

Requires Python 3.11+.

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
source .venv/bin/activate   # Windows: .venv\Scripts\activate
```

That installs the `fxbt` console script and the runtime dependencies only
(`numpy`, `httpx`, `PyYAML`). For development (tests, lint), install the
`dev` extra instead:

```bash
.venv/bin/pip install -e ".[dev]"
source .venv/bin/activate   # Windows: .venv\Scripts\activate
```

**Every `fxbt` command below assumes an activated venv** (the
`source .venv/bin/activate` step above). If you would rather not activate
it, prefix every command with `.venv/bin/` instead (`.venv/bin/fxbt run
...`) — both are equivalent.

## Getting a demo token

fxbt only ever talks to the OANDA **demo** (`fxpractice`) API, never the
live one. To use real OANDA data (`fetch`, or a run config with
`data.source: oanda`) you need a free OANDA demo/practice account:

1. Sign up for a demo account at <https://www.oanda.com/forex-trading/demo-account/>
   (search "OANDA fxTrade practice account" if that link ever moves — any
   *practice*/*demo* account works; you do not need real money or a live
   account).
2. Inside the practice platform, generate a **personal access token**
   (account settings → "Manage API Access" / "Generate Token" in OANDA's
   fxTrade practice UI).
3. Make that token available to fxbt, either as an environment variable:

   ```bash
   export OANDA_API_TOKEN=<your demo token>
   ```

   or in a **git-ignored** `.env` file in the directory you run `fxbt`
   from (normally the repo root; `.env` is read from the current working
   directory, and `.gitignore` already excludes it):

   ```
   OANDA_API_TOKEN=<your demo token>
   OANDA_ACCOUNT_ID=<optional; picks which account's instrument list is used for the pipLocation lookup -- the lookup works without it, using the first account on the token>
   ```

   The environment variable wins if both are set.

### Safety notes

- **Demo host only.** fxbt only ever requests
  `https://api-fxpractice.oanda.com`. The live host
  (`api-fxtrade.oanda.com`/`stream-fxtrade.oanda.com`) is refused **in code**
  before any request is built — there is no flag, config key or environment
  variable that enables it. Any other host is also refused.
- **Read-only.** Every outgoing request is checked against a GET-only
  endpoint allowlist (`/v3/instruments/{instrument}/candles`,
  `/v3/accounts`, `/v3/accounts/{id}/instruments`) before it is sent. fxbt
  never places an order; it only ever requests candles and instrument
  metadata.
- **The token is never written to disk or printed.** It is held in a
  `Secret` wrapper whose `repr`/`str` always print `Secret('***')`; a
  logging filter redacts it from every log line; error messages are built
  from the method, path and status only, never headers. It never appears
  in the cache or in a report file, and the token file itself is never
  committed (`.env` is git-ignored, and `tests/test_repo_hygiene.py`
  checks no tracked file contains a token-shaped string).

## 5-minute quickstart

### 1. Run all three example algorithms on synthetic data (no token, no network)

`--synthetic` generates deterministic candles from a seed — no OANDA
account, no cache, no network call. Each of the three built-in algorithms,
run individually:

```console
$ fxbt run --algo sma_cross --param fast=10 --param slow=30 -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/sma_cross
reports/sma_cross
RUN_ID                                      STATUS  TRADES  TOTAL_PIPS  ERROR
000-sma_cross-EUR_USD-H1-20240101-20240301  ok      52      394.1

$ fxbt run --algo rsi_reversion -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/rsi_reversion
reports/rsi_reversion
RUN_ID                                          STATUS  TRADES  TOTAL_PIPS  ERROR
000-rsi_reversion-EUR_USD-H1-20240101-20240301  ok      18      -318.4

$ fxbt run --algo donchian_atr -i EUR_USD -g H1 --from 2024-01-01 --to 2024-03-01 --synthetic --out reports/donchian_atr
reports/donchian_atr
RUN_ID                                         STATUS  TRADES  TOTAL_PIPS  ERROR
000-donchian_atr-EUR_USD-H1-20240101-20240301  ok      24      92.5
```

(Real, captured output — the exact pips depend on the seeded synthetic
data, not on any claim about algorithm quality.)

Or run all three at once, across 2 instruments and 2 granularities (12
runs total), using the ready-made demo config
[`examples/configs/synthetic_demo.yaml`](examples/configs/synthetic_demo.yaml).
Note its own `--out reports/synthetic_demo` — a directory distinct from
the three used just above, so it can run right after them without
`--overwrite`. This is the command `tests/test_readme_quickstart.py` runs
verbatim offline in CI:

<!-- readme:quickstart -->
```console
$ fxbt run examples/configs/synthetic_demo.yaml --out reports/synthetic_demo
reports/synthetic_demo
RUN_ID                                           STATUS  TRADES  TOTAL_PIPS  ERROR
000-sma_cross-EUR_USD-H1-20240101-20240301       ok      52      394.1
001-sma_cross-EUR_USD-M15-20240101-20240301      ok      208     41.4
002-sma_cross-USD_JPY-H1-20240101-20240301       ok      51      -142.3
003-sma_cross-USD_JPY-M15-20240101-20240301      ok      216     402.4
004-rsi_reversion-EUR_USD-H1-20240101-20240301   ok      18      -318.4
005-rsi_reversion-EUR_USD-M15-20240101-20240301  ok      75      -41.4
006-rsi_reversion-USD_JPY-H1-20240101-20240301   ok      15      -48.4
007-rsi_reversion-USD_JPY-M15-20240101-20240301  ok      84      214.5
008-donchian_atr-EUR_USD-H1-20240101-20240301    ok      24      92.5
009-donchian_atr-EUR_USD-M15-20240101-20240301   ok      66      107.7
010-donchian_atr-USD_JPY-H1-20240101-20240301    ok      25      -332.5
011-donchian_atr-USD_JPY-M15-20240101-20240301   ok      67      -95.0
$ echo "exit code: $?"
exit code: 0
```
<!-- /readme:quickstart -->

### 2. A real fetch + run (needs a demo token)

Once `OANDA_API_TOKEN` is set (see above), fetch some real demo candles and
run `sma_cross` against them. This step is **not** run by the test suite —
it needs a real token and network access, exactly like
[`scripts/smoke_test.py`](scripts/smoke_test.py) (AC11) — but the command
is the same shape as the verified synthetic one above, minus `--synthetic`:

```bash
fxbt fetch -i EUR_USD -g H1 --from 2024-01-01 --to 2024-02-01
fxbt run --algo sma_cross -i EUR_USD -g H1 --from 2024-01-01 --to 2024-02-01 --out reports/oanda_sma_cross
```

`fetch` downloads and caches only the candles that are not already covered
(a second identical `fetch` or `run` makes **zero** HTTP requests). `run`
without `--offline` fetches any still-missing coverage itself before
running, so the explicit `fetch` above is for visibility, not strictly
required.

The same 3×2×2 shape as the synthetic demo also exists for real OANDA data,
in [`examples/configs/oanda_demo.yaml`](examples/configs/oanda_demo.yaml) —
see the comments at the top of that file for exactly what it needs (a
token, and either a pre-filled cache or network access). **Nothing in this
repository has ever actually been run against the real OANDA API** — that
config, like the real-fetch commands above, is meant to be run by the
owner, by hand, with their own token.

## CLI reference

Three subcommands: `fetch`, `run`, `list-algos`. The output below is the
real `--help` text (captured verbatim; re-run `fxbt <command> --help`
yourself to confirm it hasn't drifted). It was captured with Python 3.13
at the default terminal width — the layout varies by Python version (for
example, `fetch --help`/`run --help` print `-i INSTR, --instrument INSTR`
on 3.11/3.12 instead of the 3.13 form below) and by `COLUMNS`.

<details>
<summary><code>fxbt --help</code></summary>

```
usage: fxbt [-h] [--version] {fetch,run,list-algos} ...

Fast forex backtesting.

positional arguments:
  {fetch,run,list-algos}
    fetch               Download candles into the cache.
    run                 Run a backtest batch.
    list-algos          List available algorithms.

options:
  -h, --help            show this help message and exit
  --version             show program's version number and exit
```

</details>

<details>
<summary><code>fxbt fetch --help</code></summary>

```
usage: fxbt fetch [-h] [--config FILE] [-i INSTR] [-g GRAN] [--from DATE]
                  [--to DATE] [--cache-dir DIR] [-v]

Download OANDA candles into the local cache.

options:
  -h, --help            show this help message and exit
  --config FILE         Fetch every OANDA dataset in this run config. Not yet
                        implemented (see T14).
  -i, --instrument INSTR
                        Instrument to fetch, e.g. EUR_USD. Repeatable.
  -g, --granularity GRAN
                        Granularity to fetch, e.g. H1. Repeatable.
  --from DATE           Start date/time (UTC), e.g. 2024-01-01.
  --to DATE             End date/time (UTC); defaults to now.
  --cache-dir DIR       Cache directory (default: ./.fxbt/cache, or
                        $FXBT_CACHE_DIR).
  -v, --verbose         Verbose (DEBUG) logging on stderr.
```

`--config` for `fetch` is not implemented in this version (it exits 2 with
a message saying so) — use `-i`/`-g`/`--from`/`--to` instead. `fxbt run`
(below) *does* accept a full config file.

</details>

<details>
<summary><code>fxbt run --help</code></summary>

```
usage: fxbt run [-h] [--config FILE] [--algo NAME] [--param KEY=VALUE]
                [-i INSTR] [-g GRAN] [--from DATE] [--to DATE] [--spread PIPS]
                [--synthetic] [--seed N] [--name NAME] [--cache-dir DIR]
                [--algos-dir DIR] [--out DIR] [--workers N] [--overwrite]
                [--offline] [-v]
                [CONFIG]

Run a backtest batch.

positional arguments:
  CONFIG                Run config file (YAML or JSON), given positionally.
                        See docs/PLAN.md §3.11.

options:
  -h, --help            show this help message and exit
  --config FILE         Run config file (YAML or JSON). See docs/PLAN.md
                        §3.10.
  --algo NAME           Algorithm name (flags form).
  --param KEY=VALUE     One algorithm parameter, parsed as a YAML scalar.
                        Repeatable.
  -i, --instrument INSTR
                        Instrument to run, e.g. EUR_USD. Repeatable.
  -g, --granularity GRAN
                        Granularity to run, e.g. H1. Repeatable.
  --from DATE           Start date/time (UTC) of the one range.
  --to DATE             End date/time (UTC).
  --spread PIPS         Top-level spread_pips.
  --synthetic           Use deterministic synthetic data.
  --seed N              Synthetic data seed.
  --name NAME           Batch name (used in the output path).
  --cache-dir DIR       Cache directory.
  --algos-dir DIR       User algorithms directory.
  --out DIR             Output base directory (default: reports).
  --workers N           Worker process count.
  --overwrite           Allow writing into an existing, non-empty --out
                        directory.
  --offline             Never fetch; missing OANDA coverage is a usage error
                        (exit 2).
  -v, --verbose         Verbose (DEBUG) logging on stderr.
```

A run config file (`CONFIG`, positional, YAML or JSON) and the flags form
(`--algo`/`-i`/`-g`/`--from`/`--to`/...) are mutually exclusive — see
[docs/PLAN.md §3.10](docs/PLAN.md) for the config file format and
[docs/TUTORIAL.md](docs/TUTORIAL.md) for a worked example of each.

</details>

<details>
<summary><code>fxbt list-algos --help</code></summary>

```
usage: fxbt list-algos [-h] [--algos-dir DIR]

List available algorithms.

options:
  -h, --help       show this help message and exit
  --algos-dir DIR  User algorithms directory (default: algos).
```

</details>

### Important notes (from the design, enforced in code and tested)

- **Dates are ISO-8601 only.** `ranges[].from`/`to` in a config, and
  `--from`/`--to` on the command line, accept `YYYY-MM-DD` or a full ISO
  datetime (optionally with an offset) — `2024-1-5` is rejected with a
  clear `ConfigError`/usage error, not silently reinterpreted.
- **`--out DIR` is the batch directory itself** (not a parent it creates a
  timestamped subdirectory under). An existing, **non-empty** `--out` is
  refused unless `--overwrite` is given — this is checked *before*
  algorithm/parameter validation, so a doomed run never silently
  overwrites a previous one, but it also means a config error can be
  masked by an "already exists" error if you reuse a populated directory
  (see [docs/TUTORIAL.md §8](docs/TUTORIAL.md) for a worked example of
  exactly that ordering).
- **Exit codes are only 0, 1 or 2.** 0 = every run succeeded. 1 = at least
  one run failed (its own `status="error"` in the summary; the batch
  still exits 1, other runs still complete). 2 = a usage, config or safety
  error — nothing was run at all.
- **Algorithm files run unsandboxed, in your own process.** `fxbt` runs
  your `algos/*.py` files exactly as if you had imported them yourself —
  there is no sandbox, no restricted interpreter, no resource limit.
  **Only run algorithm files you trust.** Each file must also be
  **self-contained**: `algos_dir` is not added to `sys.path`, so
  `from my_helpers import x` inside an algos file fails even if
  `my_helpers.py` sits right next to it in the same directory.
- **Volume is OANDA tick volume** (the count of price updates in the
  candle), not traded volume or contract size — OANDA, like every retail
  FX broker, never reports a real traded-volume tape. `donchian_atr`'s
  volume filter, and the tutorial's `volume_breakout` example, both treat
  it as an activity/liquidity proxy.
- **Position size is only a multiplier on pips.** `gross_pips == pips *
  size`; there is no account equity, margin or lot-size concept anywhere
  in fxbt.
- **Pip values are rounded to 6 decimals** in `trades.csv`/`run.json`/
  `report.html` (entry/exit price, every pips-valued field). CSV and JSON
  are written from the same rounded values, so they match exactly.

## Report layout

Each `fxbt run` writes one **batch directory** (the `--out` argument, or
`<out_dir>/<UTC timestamp>-<name>` if `--out` is omitted):

```
<batch_dir>/
  batch.json              # the whole batch: normalized config + every summary row
  summary.csv             # one row per run (see columns below)
  summary.json            # {"schema": "fxbt.summary/1", "rows": [...]} — same values as the CSV
  summary.html            # self-contained, sortable table; each row links to its report.html
  runs/<run_id>/
    run.json              # {"schema": "fxbt.run/1", "meta", "params", "stats", "trades"}
    trades.csv             # one row per trade (same data as run.json["trades"])
    equity.csv              # time,cum_pips — the realized equity curve
    report.html             # self-contained: stats table + inline SVG chart + trade table
```

- `run_id` is `<index>-<algo>-<instrument>-<granularity>-<from>-<to>`
  (zero-padded index, dates as `YYYYMMDD`), so `runs/` sorts in plan order.
- `summary.csv` columns, in order: `run_id`, `status`, `error`, `algo`,
  `params` (compact JSON), `instrument`, `granularity`, `from`, `to`,
  `spread_pips`, `candles`, `trades`, `total_pips`, `win_rate`,
  `profit_factor`, `max_drawdown_pips`, `avg_win`, `avg_loss`,
  `best_trade`, `worst_trade`, `end_of_data_closes`, `report` (a relative
  path to that run's `report.html`).
- `report.html` and `summary.html` have no external resources (`http(s)`
  in any `src`/`href`, no CDN, no `<link>` stylesheet) — both work
  straight from `file://`, offline.
- `report.html` is valid even for zero trades (a flat chart, an empty
  trade table).

## Writing your own algorithm

See [docs/TUTORIAL.md](docs/TUTORIAL.md): the full algorithm contract
(vectorized `signals()` vs per-candle `on_candle()`), a complete
≤20-line example that uses `fxbt.indicators` and `candles.volume`, saving
it to `algos/`, listing it with `fxbt list-algos`, running it with a
synthetic config, reading the reports, testing it with
`fxbt.testing.assert_no_lookahead`, and the common mistakes (lookahead,
wrong signal length, non-positive sizes, bad parameters).

## Owner smoke test

[`scripts/smoke_test.py`](scripts/smoke_test.py) (AC11) exercises the real
OANDA demo path end to end with your own token: it fetches real candles,
runs `sma_cross` on them, runs it again to prove the cache is reused (zero
further HTTP requests), and prints the report paths and stats. It is
**never run in CI** — it is meant for the owner to run by hand:

```bash
export OANDA_API_TOKEN=<your demo token>
.venv/bin/python scripts/smoke_test.py
```

`tests/test_smoke_script.py` exercises the same script fully offline (a
mocked transport and the documented canary token), so its logic is
covered without ever touching the network in CI.

## Development

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

See [docs/PLAN.md](docs/PLAN.md) for the full design (architecture,
contracts, acceptance-criteria traceability in §6) and [SPEC.md](SPEC.md)
for the original product spec.
