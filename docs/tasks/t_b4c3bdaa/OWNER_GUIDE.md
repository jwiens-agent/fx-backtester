# OWNER_GUIDE — T16: RSI mean reversion example (card t_b4c3bdaa)

## What changed, and why

The backtester now ships a second built-in trading algorithm,
**RSI mean reversion**, alongside the SMA crossover one from T7. It's a
classic "buy the dip, sell the rip" strategy: when the RSI indicator says
an instrument is oversold, go long betting it bounces back; when it says
overbought, go short betting it falls back. Either position is closed once
RSI comes back to the neutral 50 line. This gives `fxbt` a second ready-to-run
example so a new user (or the tutorial in T18) has more than one algorithm
to try `fxbt run` against, and it exercises the RSI indicator (built in T6)
for the first time in an example.

## How to run it on the Mac

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester
git fetch origin feat/t16-rsi
git worktree add /tmp/t16-check feat/t16-rsi   # or just checkout the branch directly
cd /tmp/t16-check
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install --editable ".[dev]"
```

Confirm it shows up:

```
fxbt list-algos
```

Expected output includes a line like:

```
rsi_reversion  builtin  period=14, oversold=30, overbought=70, midline=50  Long when RSI is oversold, short when overbought, exit at the midline.
```

Run it against synthetic data (no network, no token needed):

```
fxbt run --algo rsi_reversion --instrument EUR_USD --granularity H1 \
  --from 2024-01-01 --to 2024-03-01 --source synthetic --out /tmp/t16-run
```

(exact flag names may differ slightly — `fxbt run --help` shows the current
ones; this is the same shape of command the T15/T18 docs already use for
`sma_cross`.) Open `/tmp/t16-run/.../report.html` in a browser: you should
see a non-empty equity curve and at least one trade.

## Step-by-step manual checks

1. **`fxbt list-algos` shows both built-ins.**
   Run the command above. Expected: two rows, `rsi_reversion` and
   `sma_cross`, each with its own params and one-line doc string.
2. **The example runs end to end with no errors.**
   Run the `fxbt run ...` command above. Expected: exit code 0, a run
   directory containing `run.json`, `trades.csv`, `equity.csv`,
   `report.html`, with `trades.csv` having at least one row.
3. **Bad params are rejected with a clear message.**
   In a Python shell (inside the venv):
   ```
   python -c "from fxbt.examples.rsi_reversion import RsiReversion; RsiReversion(oversold=70, overbought=30)"
   ```
   Expected: a `ValueError` whose message says `oversold must be < overbought`,
   not a confusing stack trace from somewhere deep inside numpy.
4. **The automated test suite is green.**
   ```
   python -m pytest -q
   ```
   Expected: `1229 passed`. (See docs/tasks/t_b4c3bdaa/TEST_HANDOFF.md for
   what each new test checks and why.)
5. **Lint is clean.**
   ```
   ruff check .
   ```
   Expected: `All checks passed!`

## Files worth reading, in order

1. `src/fxbt/examples/rsi_reversion.py` — the algorithm itself. Start with
   the class docstring, then `__init__` (parameter validation), then
   `signals()` (the actual strategy logic — four lines of `cross_below`/
   `cross_above` calls plus `Signals.from_masks`).
2. `tests/examples/test_rsi_reversion.py` — the tests. The big comment block
   at the top explains the hand-built example series and exactly which
   candle triggers which signal; the rest of the file is organized into
   the same sections as `docs/tasks/t_b4c3bdaa/TEST_HANDOFF.md`.
3. `tests/test_discovery.py` and `tests/test_t13_tester_handoff.py` — small,
   mechanical diffs. These pre-existing tests (from an earlier task, T13)
   happened to hardcode "there is exactly one built-in algorithm"; now that
   there are two, those assertions were updated to say so. Nothing about
   discovery itself changed.

## Known limits / not tested

- The algorithm was not run against **real OANDA data** (only synthetic
  data and hand-built fixtures) — that's consistent with every other
  example and test in this repo (offline-only CI).
- `donchian_atr.py` (T17, the third example) is being built in parallel on
  a different branch and is untouched here.
- No performance/benchmark test was added for `rsi_reversion` specifically
  (the shared `fxbt.indicators.rsi` function already has its own benchmark
  from T6, and this algorithm adds no new per-candle work on top of it).
