# Writing your own algorithm

This is the owner-facing tutorial for `docs/PLAN.md` §8 T18: write and run a
new fxbt algorithm in under ~20 lines. It assumes you already have `fxbt`
installed (`pip install -e .` from the repo root, in a venv). Every command
below was run against the real CLI while writing this file; the output
shown is real, not invented.

> **Safety note:** an algorithm file is your own Python code, and fxbt runs
> it **unsandboxed**, in your own process, exactly as if you had imported
> it yourself. Only run algorithm files you trust — your own, or ones you
> have read.

## 1. The contract

An algorithm is any plain Python class (subclassing `fxbt.Algorithm` is
optional — this is duck typing, not an interface check) that exposes
**one** of two methods:

- **Vectorized — `signals(self, candles: fxbt.Candles) -> fxbt.Signals`**
  (preferred). Called once per run with the *entire* candle series. Must
  return a `fxbt.Signals` whose `action`/`size` arrays are exactly
  `len(candles)` long. This is almost always what you want: it is fast
  (`fxbt.indicators` is all vectorized numpy) and easy to get right.
- **Per-candle — `on_candle(self, i: int, candles: fxbt.Candles)`**. Called
  once per index `i`, with `candles` already sliced to the closed prefix
  `candles[: i + 1]` (so `candles[-1]` is "today", the most recent closed
  candle). Returns `None`, a bare action (`fxbt.Signals.LONG`,
  `fxbt.Signals.SHORT`, `fxbt.Signals.CLOSE`, or `fxbt.Signals.NONE`), or an
  `(action, size)` tuple. Slower (`len(candles)` live Python calls), but
  sometimes easier to reason about for genuinely sequential logic.
  `reset()` is called once before each run if you override it.

Either form only ever sees data at or before the current index: a
`signals()` implementation can accidentally look ahead (e.g.
`np.roll(candles.close, -1)`), which is why the no-lookahead rule below is
something you check yourself, not something the method signature alone
can guarantee for you.

**Each algorithm file is self-contained.** A user file may `import fxbt`,
`numpy`, and anything from the standard library — but **not** a sibling
file in the same `algos/` directory. `algos_dir` is not added to
`sys.path` in this version, so `from my_helpers import x` inside an algos
file fails with `ModuleNotFoundError` even if `my_helpers.py` sits right
next to it. Put everything your algorithm needs in the one file.

## 2. No lookahead, and fill-at-next-open

Two rules, enforced in two different places:

- **No lookahead (your responsibility).** The value your algorithm computes
  for index `i` must depend only on `candles[0..i]`. `fxbt.indicators`
  (`sma`, `rsi`, `atr`, `rolling_mean_prev`, `rolling_max_prev`,
  `rolling_min_prev`, `cross_above`, `cross_below`) are all written this
  way already, so composing them keeps you safe. `fxbt.testing.assert_no_lookahead`
  (§5 below) catches a violation for you before you ever trust a backtest.
- **Fill at the next candle's open (the engine's responsibility, not
  yours).** A signal at index `i` is never filled at `candles.close[i]` or
  `candles.open[i]` — the engine always fills at `candles.open[i + 1]`, the
  first price *after* the signal could realistically have been acted on.
  A signal on the very last candle therefore has no next open to fill at
  and is dropped (reported as `stats["ignored_last_signal"]`). The engine
  also only ever holds **one position at a time**: an opposite-direction
  entry reverses the existing position instead of stacking a second one.

## 3. A complete example: `volume_breakout`

16 non-blank lines, uses two `fxbt.indicators` functions, and one line
(the `avg_volume` line) reads `candles.volume`:

<!-- tutorial:algo -->
```python
from __future__ import annotations

import numpy as np

from fxbt.indicators import rolling_mean_prev, sma
from fxbt.signals import Signals


class VolumeBreakout:
    """Long when price and volume both break out above their recent average."""

    name = "volume_breakout"

    def __init__(self, window: int = 20, volume_factor: float = 1.5) -> None:
        self.window = window
        self.volume_factor = volume_factor

    def signals(self, candles):
        avg_close = sma(candles.close, self.window)
        avg_volume = rolling_mean_prev(candles.volume.astype(np.float64), self.window)
        long_entry = (candles.close > avg_close) & (candles.volume > avg_volume * self.volume_factor)
        exit_mask = candles.close < avg_close
        return Signals.from_masks(len(candles), long_entry=long_entry, exit=exit_mask)
```
<!-- /tutorial:algo -->

What it does: go long once the close is above its `window`-candle SMA
*and* volume is running at least `volume_factor`x its recent average (a
breakout confirmed by volume); close the position once the close drops
back below that same SMA. There is no short side — it only ever emits
`LONG` and `CLOSE` actions, which is a perfectly valid algorithm.

**Why it has no lookahead:** `sma(candles.close, window)` and
`rolling_mean_prev(candles.volume, window)` both only look at indices
`<= i` (`rolling_mean_prev` is even stricter — strictly `< i`), and the
boolean masks built from them inherit that property index-by-index.

**`candles.volume` is OANDA tick volume** (the number of price updates
inside the candle), **not traded units/contracts** — OANDA, like every
retail forex broker, never reports real traded volume. Treat it as an
activity/liquidity proxy, not a position size.

### Parameters

The constructor's keyword arguments **are** the algorithm's parameters;
their defaults are what `fxbt list-algos` shows and what a config file
uses when it omits that key. `volume_breakout` has two: `window` (the SMA
window, an int) and `volume_factor` (how many times the recent average
volume counts as a breakout, a float). A config can override either with
`algorithms[].params`.

### Saving it

Drop the exact code block above into a file under your algos directory
(`algos/` by default, overridable with `--algos-dir`), e.g.
`algos/volume_breakout.py`. The file name does not have to match the
class name or `cls.name`; discovery only cares about what is *inside*
the file.

## 4. Listing it

```console
$ fxbt list-algos --algos-dir algos
NAME             SOURCE                    PARAMS                                                                                                       DOC
donchian_atr     builtin                   period=20, atr_period=14, target_atr=None, min_size=0.25, max_size=3.0, volume_period=20, volume_factor=1.0  Donchian channel breakout, ATR-scaled size, volume-confirmed entries.
rsi_reversion    builtin                   period=14, oversold=30, overbought=70, midline=50                                                            Long when RSI is oversold, short when overbought, exit at the midline.
sma_cross        builtin                   fast=10, slow=30                                                                                             Long on a fast/slow SMA golden cross, short on a death cross.
volume_breakout  algos/volume_breakout.py  window=20, volume_factor=1.5                                                                                 Long when price and volume both break out above their recent average.
$ echo "exit code: $?"
exit code: 0
```

(Output captured verbatim from a real run; your terminal's `SOURCE`
column will show your own path instead of `algos/volume_breakout.py` if
your `--algos-dir`, cwd, or file name differ.)

## 5. Running it with a synthetic config

No OANDA token, no network: `data.source: synthetic` generates
deterministic candles from a seed. Save this as `cfg.yaml`:

<!-- tutorial:config -->
```yaml
name: volume_breakout_demo
data:
  source: synthetic
  seed: 0
algorithms:
  - name: volume_breakout
    params:
      window: 20
      volume_factor: 1.5
instruments:
  - EUR_USD
granularities:
  - H1
ranges:
  - from: "2024-01-01"
    to: "2024-02-01"
```
<!-- /tutorial:config -->

Only **ISO-8601** dates are accepted in `ranges[].from`/`ranges[].to` —
`"2024-01-05"` or a full `"2024-01-05T00:00:00Z"` work, but a non-padded
date like `"2024-1-5"` is rejected. Quote the date so YAML hands it to
fxbt as a string, not a YAML-native timestamp. Real failure, run exactly
as written (only the date changed to `2024-1-5`):

```console
$ fxbt run --algo volume_breakout --algos-dir algos -i EUR_USD -g H1 --from "2024-1-5" --to "2024-02-01" --synthetic --out reports
fxbt run: ranges[0].from: cannot parse '2024-1-5' as a UTC date/datetime
$ echo "exit code: $?"
exit code: 2
```

Then run the real config:

```console
$ fxbt run cfg.yaml --algos-dir algos --out reports
reports
RUN_ID                                            STATUS  TRADES  TOTAL_PIPS  ERROR
000-volume_breakout-EUR_USD-H1-20240101-20240201  ok      15      -13.0
$ echo "exit code: $?"
exit code: 0
```

(Again, real output: the loss on this toy example/seed is not a claim
that `volume_breakout` is a good algorithm — it is a tutorial example,
not investment advice.)

## 6. Reading the reports

`fxbt run` writes one **batch** directory (`reports/` above, or
`<out_dir>/<timestamp>-<name>` if you did not pass `--out`):

```
reports/
  batch.json              # the whole batch: config + every row, machine-readable
  summary.csv / .json / .html   # one row per run, across the whole batch
  runs/
    000-volume_breakout-EUR_USD-H1-20240101-20240201/
      run.json            # this one run: meta, params, stats, every trade
      trades.csv          # one row per trade (same data as run.json["trades"])
      equity.csv          # time,cum_pips — the equity curve
      report.html         # self-contained: stats table + inline SVG chart + trade table
```

The run directory name is `<index>-<algo>-<instrument>-<granularity>-<from>-<to>`
(zero-padded index, dates as `YYYYMMDD`), so it sorts in plan order.

A few things worth knowing before you read the numbers:

- **Pip values are rounded to 6 decimals** in `trades.csv`/`run.json`/
  `report.html` (`entry_price`, `exit_price`, `pips`, `gross_pips`,
  `spread_cost_pips`, `net_pips`, `cum_pips`, and the pip-valued stats
  keys like `total_pips`). A trade is classified win/loss/**breakeven**
  on `round(net_pips, 6)`, not the raw float — so a trade that nets to
  exactly 0.0 pips after rounding counts as breakeven even if the
  unrounded float was something like `3e-13` pips off zero from ordinary
  floating-point arithmetic.
- **Position size is only a multiplier on pips, reported on close.**
  `gross_pips == pips * size`; there is no notion of account equity,
  margin, or lot size anywhere in fxbt. A `size=2.0` trade simply counts
  double in the pips total.
- `fxbt run` only ever exits **0** (every run OK), **1** (at least one
  run errored — the summary table's `ERROR` column says why), or **2**
  (a usage/config/safety problem, nothing was run at all).

Open `report.html` in a browser for the readable version, or load
`run.json`/`trades.csv` for your own analysis.

## 7. Testing your algorithm with `assert_no_lookahead`

`fxbt.testing.assert_no_lookahead(algo, candles)` recomputes your
algorithm's signals on several prefixes of `candles` and checks they
agree with the full series up to each cut — the automated version of the
"no lookahead" rule from §2. Call it from your own test, or interactively:

```python
from fxbt.synthetic import synthetic_candles
from fxbt.testing import assert_no_lookahead
from algos.volume_breakout import VolumeBreakout  # your saved file

candles = synthetic_candles(500, start="2024-01-01", granularity="H1", seed=0)
assert_no_lookahead(VolumeBreakout(), candles)  # raises AssertionError on a violation
```

It raises `AssertionError` naming the algorithm, the cut, and the first
differing index on a real violation — see the first common mistake below
for what that looks like.

## 8. Common mistakes

**Lookahead.** Reaching past the current index, e.g. computing the SMA
of `candles.close` shifted by `np.roll(x, -1)`, or an `on_candle` that
peeks at `candles` instead of the prefix it was given. `assert_no_lookahead`
catches this: swap the example's `avg_close = sma(candles.close, self.window)`
for `avg_close = np.roll(sma(candles.close, self.window), -1)` and it
fails immediately with `AssertionError: volume_breakout: lookahead
detected in action at index ... for cut=...`.

**Wrong length.** `signals()` must return a `Signals` whose arrays are
exactly `len(candles)` long. Returning a truncated or padded array (e.g.
forgetting that `rolling_mean_prev` already returns a full-length array
with leading `NaN`s, and slicing it again) raises `ValueError:
<name>: signals length N does not match candles length M` from
`fxbt.algorithm.compute_signals` before a backtest ever runs.

**Sizes ≤ 0 (or non-finite) at an entry.** Size is only checked where the
action is `LONG`/`SHORT`; a `NaN`, `inf`, zero, or negative size at an
entry index raises `ValueError` (e.g. `"signals.size is <= 0 at index …
where an entry is set"`) rather than being silently clamped or ignored —
`fxbt` never guesses what a non-positive size was supposed to mean.
Everywhere *not* a LONG/SHORT entry, size is unconstrained (commonly left
at the default `1.0`, as in `volume_breakout` above).

**A bad or unknown parameter is a config error, caught before any run
starts** — not a per-run failure. Running the exact example above with a
parameter name the constructor does not accept:

```console
$ fxbt run --algo volume_breakout --algos-dir algos --param "not_a_param=1" -i EUR_USD -g H1 --from 2024-01-01 --to 2024-02-01 --synthetic --out reports
fxbt run: algorithms[0].params.not_a_param: unknown parameter for volume_breakout (valid: volume_factor, window)
$ echo "exit code: $?"
exit code: 2
```

The same is true for a parameter value your `__init__` itself rejects
(e.g. by raising `ValueError`/`TypeError`): fxbt instantiates every
configured algorithm once, in the parent process, before planning any
run, and turns that exception into the same kind of config error
(`algorithms[i].params: …`), exit 2 — never a per-run `status="error"`
(exit 1) and never a raw traceback.

## Appendix: more notes worth knowing

- **Algorithm names must be identifiers** (`^[A-Za-z_][A-Za-z0-9_]*$`).
  A duplicate name — including a user algorithm reusing a built-in's name
  like `sma_cross` — or an invalid name set via `cls.name` makes
  `fxbt list-algos`/`fxbt run` exit **2**, naming both sources for a
  duplicate.
- A **broken file you never reference** in a config is only a warning:
  `fxbt list-algos` still prints the full table of everything that *did*
  import, but exits **1** (not 0) and prints one `fxbt list-algos:
  <path>: <message>` line per broken file to stderr. A **broken file you
  do reference** by name in a config is a config error (exit 2) instead —
  `fxbt run` surfaces the original import error so you see why your own
  algorithm never registered, rather than a bare "unknown algorithm".
- A **per-algorithm `spread_pips` mapping** that has neither the run's
  instrument nor a `default` key falls back to **0**, not to the
  top-level `spread_pips`. If you want a shared fallback spread across
  instruments for one algorithm, put it under that algorithm's own
  `spread_pips.default`, not the top-level key — the top-level value is
  only used when the algorithm has no `spread_pips` block *at all*.
- `fxbt run`/`fxbt list-algos` only ever use exit codes **0**, **1**, and
  **2** — there is no other exit status to special-case in a script that
  wraps them.

## See also

- `tests/test_tutorial.py` runs every command above end-to-end offline
  (extracts the two marked code blocks, writes them to a temp `algos/`
  and `cfg.yaml`, and drives `fxbt list-algos`/`fxbt run` through
  `subprocess`), so this file cannot silently drift from the real CLI.
- `docs/PLAN.md` §3 for the full design, §8 T18 for this task's spec.
- `scripts/smoke_test.py` (T19) for exercising the real OANDA demo path.
