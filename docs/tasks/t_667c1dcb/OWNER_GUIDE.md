# OWNER_GUIDE — T17 Donchian ATR volume example

## What changed and why

This adds the third and final built-in trading algorithm,
`donchian_atr` — a Donchian channel breakout strategy. It's the one
you specifically asked for (plan §0): it's the only one of the three
built-ins that uses candle **volume**, and it changes its trade size
up and down instead of always betting the same amount.

In plain terms:

- It watches the highest high and lowest low over the last `period`
  candles (a "Donchian channel").
- It only opens a trade when price breaks out of that channel **and**
  the breakout candle's volume is unusually high (above its own recent
  average) — a breakout on quiet volume is ignored.
- It closes (or flips) the trade based on price crossing back through
  the middle of the channel, or an opposite, volume-confirmed
  breakout.
- The trade size scales inversely with current volatility (ATR):
  calmer markets get a bigger size, choppier markets get a smaller
  one, clipped between 0.25x and 3x.

Nothing else in the tool changed behavior-wise. The `fxbt list-algos`
command and the run config format (`algorithms: [{name: donchian_atr,
...}]`) already worked for this before this PR; this PR just supplies
the algorithm itself.

**Correction round 1 (this update):** the architect found that the
original exit rule could close a long (or short) on an exact
`close == midline` touch even when the next move was in the trade's
favour, because it didn't track which direction was actually open.
The fix makes the exit direction-aware (tracking the direction of the
most recent entry); it only changes behavior on an exact tie on the
instrument's price grid, which is rare on unrounded synthetic data
but routine on real, grid-rounded prices.

## How to run it on the Mac

```
cd fx-backtester
git fetch origin
git checkout feat/t17-donchian
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Check it shows up:

```
.venv/bin/fxbt list-algos
```

You should see three rows now: `sma_cross`, `rsi_reversion` and
`donchian_atr`, with `donchian_atr`'s parameter list and a one-line
description.

Run it on synthetic (fake, offline) data so you don't need a token:

```
.venv/bin/fxbt run --algo donchian_atr -i EUR_USD -g H1 \
  --from 2024-01-01 --to 2024-04-01 --synthetic --seed 1 --out /tmp/donchian-demo
```

Open `/tmp/donchian-demo/runs/<run_id>/report.html` in a browser (no
network needed — it's a plain local file) and look at the stats table
and the equity chart.

## Step-by-step manual checks

1. **It lists correctly.**
   `.venv/bin/fxbt list-algos` — expect `donchian_atr` with params
   `period=20, atr_period=14, target_atr=None, min_size=0.25,
   max_size=3.0, volume_period=20, volume_factor=1.0`.

2. **It actually trades.**
   Run the synthetic command above. Open the printed batch directory's
   `summary.html` in a browser; the `donchian_atr` row should show
   `trades` > 0 and a `total_pips` number (not blank).

3. **Volume really changes the outcome.** This is the easiest way to
   see the owner requirement working: run the same synthetic config
   twice with two different `--param volume_factor=` values, e.g.
   `1.0` and `5.0`:

   ```
   .venv/bin/fxbt run --algo donchian_atr --param volume_factor=1.0 \
     -i EUR_USD -g H1 --from 2024-01-01 --to 2024-04-01 --synthetic --seed 1 \
     --out /tmp/donchian-vf1
   .venv/bin/fxbt run --algo donchian_atr --param volume_factor=5.0 \
     -i EUR_USD -g H1 --from 2024-01-01 --to 2024-04-01 --synthetic --seed 1 \
     --out /tmp/donchian-vf5
   ```

   Expect: the `vf5` run (volume must be 5x its average, a much
   stricter bar) has **fewer trades** than the `vf1` run. (If both
   configs happen to collide with an existing output directory, delete
   `/tmp/donchian-vf1`/`vf5` first or add `--overwrite`.)

4. **Size is not always 1.0.**
   Open `runs/<run_id>/trades.csv` from either run above in a
   spreadsheet or `less`. The `size` column should show values other
   than exactly `1.0` (something between 0.25 and 3.0).

5. **Tests pass.**
   `.venv/bin/pytest -q tests/examples/test_donchian_atr.py` — expect
   `83 passed`. `.venv/bin/pytest -q` (the whole suite) — expect
   `1330 passed`.

## Files worth reading, in order

1. `src/fxbt/examples/donchian_atr.py` — the algorithm itself. The
   module docstring at the top explains the entry/exit/size rules,
   including why the exit must be gated by the direction of the most
   recent entry (`last_dir`, computed with `np.maximum.accumulate`,
   not a per-candle loop): at an exact `close == midline` touch, a
   direction-naive merged exit would otherwise close a long on a
   crossing that is actually a move in its favour (see the correction
   round 1 fix below).
2. `tests/examples/test_donchian_atr.py` — 83 tests; the file is
   organized top-to-bottom the same way the algorithm's docstring is
   (validation, then volume, then exits, then size, then warm-up, then
   no-lookahead, then the end-to-end run). The exit section now also
   has the architect's hand-built exact-touch regression (long and
   short mirror) and a grid-rounded property test comparing the
   position series against a position-aware loop reference of the
   PLAN rule.
3. `tests/test_discovery.py`, `tests/test_t13_tester_handoff.py` — two
   small, mechanical diffs (widening a hardcoded set of expected
   built-in names to also expect `"donchian_atr"`, alongside T16's
   `"rsi_reversion"` after merging `origin/main`). No logic changed in
   these files.

## Known limits / not tested

- The volume rule compares OANDA **tick** volume (how many price
  updates happened in the candle) to its own recent average — not
  real traded volume, which doesn't exist in a consolidated form for
  OTC FX. This is documented in the module and matches the plan's R12
  decision; it's not a bug, just a property of what "volume" means
  for this data source.
- Real OANDA data was never used in these tests (by design — see
  `docs/PLAN.md` §4, offline/deterministic tests only). Everything is
  either a hand-built tiny series or the repo's existing synthetic
  data generator. The tester may want to additionally eyeball a real
  `fxbt fetch` + `fxbt run --algo donchian_atr` against a real demo
  token, but that is outside this PR's automated tests (same as every
  other example).
- This PR does not touch `docs/TUTORIAL.md` or the README's quickstart
  (those are T18/T20's job); `donchian_atr` is not yet mentioned in
  either.
