# T18 — Owner guide: algorithm-authoring tutorial

## What changed, and why

T18 adds `docs/TUTORIAL.md`: a step-by-step guide for writing your own
fxbt algorithm, running it, and reading the results — without needing a
real OANDA token. It exists because `docs/PLAN.md` promises "the owner
can write and run a new algorithm in under ~20 lines", and that claim
needs a concrete, working walkthrough, not just an API reference.

The tutorial is backed by `tests/test_tutorial.py`, which pulls the
tutorial's own example algorithm and config file straight out of
`docs/TUTORIAL.md` (two HTML-comment-marked blocks) and runs them through
the real `fxbt` CLI via `subprocess`. If a future change to the CLI ever
makes the tutorial's own example stop working, this test fails — the
tutorial cannot silently drift from the real behavior of the code.

No source code changed. This task only added `docs/TUTORIAL.md` and
`tests/test_tutorial.py`.

## How to run it on the Mac

```bash
cd fx-backtester
git fetch origin && git checkout feat/t18-tutorial
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest tests/test_tutorial.py -v
```

Expected: `12 passed`.

## Step-by-step manual checks

All commands assume the venv above is active (`source .venv/bin/activate`)
and you are at the repo root.

1. **Open the tutorial.** `docs/TUTORIAL.md`. Read it top to bottom once —
   it is meant to be read in order, the way a new user would hit it.

2. **Copy the example algorithm out by hand.** Create `algos/` at the repo
   root, and paste the code block under "3. A complete example:
   `volume_breakout`" into `algos/volume_breakout.py`.
   Expected: the file is 16 non-blank lines (`grep -cv '^\s*$'
   algos/volume_breakout.py`).

3. **List it.**
   ```bash
   fxbt list-algos --algos-dir algos
   ```
   Expected: a 4-row table (`donchian_atr`, `rsi_reversion`, `sma_cross`,
   `volume_breakout`), exit code 0. `volume_breakout`'s PARAMS column
   reads `window=20, volume_factor=1.5`.

4. **Copy the example config out by hand.** Paste the YAML block under
   "5. Running it with a synthetic config" into `cfg.yaml` at the repo
   root.

5. **Run it.**
   ```bash
   fxbt run cfg.yaml --algos-dir algos --out reports
   ```
   Expected: exit code 0, one line in the summary table for
   `000-volume_breakout-EUR_USD-H1-20240101-20240201`, status `ok`.
   `reports/runs/000-volume_breakout-EUR_USD-H1-20240101-20240201/report.html`
   exists — open it in a browser; it should show a stats table and an
   equity chart with no external resources needed (works offline).

6. **Try the documented date mistake.** Run the exact command in §5 of
   the tutorial with `--from "2024-1-5"` instead of a real config.
   Expected: `fxbt run: ranges[0].from: cannot parse '2024-1-5' as a UTC
   date/datetime`, exit code 2, nothing written.

7. **Try the documented parameter mistake.** Run the exact command in §8
   with `--param "not_a_param=1"`. Expected: `fxbt run:
   algorithms[0].params.not_a_param: unknown parameter for
   volume_breakout (valid: volume_factor, window)`, exit code 2, no
   `reports/` directory created.

8. **Run the automated version of all of the above.**
   ```bash
   .venv/bin/pytest tests/test_tutorial.py -v
   ```
   Expected: `12 passed`. This test does steps 2–7 for you, offline, in a
   temp directory, every time the suite runs.

## Files worth reading, in order

1. `docs/TUTORIAL.md` — the tutorial itself. Read §1–§2 for the contract
   and the no-lookahead/fill-at-next-open rules, §3 for the example
   algorithm, §5–§6 for running it and reading the report, §8 and the
   appendix for the documented gotchas (the architect's notes (a)–(k)
   are all folded into prose here, each demonstrated with a real command
   where that was possible).
2. `tests/test_tutorial.py` — `_extract_block` pulls the two marked code
   blocks out of the Markdown; the rest of the file is ordinary
   `subprocess`-driven CLI tests plus a couple of direct-API checks
   (`assert_no_lookahead`).

## Known limits, and what was not tested

- The tutorial's `report.html` manual check (step 5 above) was not
  screenshotted or pixel-verified — only its existence and the exit code
  were asserted by the automated test. Open it yourself to eyeball the
  chart.
- The tutorial does not cover `fxbt fetch` or the real OANDA path at all
  (that is `README.md`, T20, and `scripts/smoke_test.py`, T19) — by
  design, per the card's scope.
- `volume_breakout`'s own backtest result (net −13.0 pips on the
  seed-0 synthetic series) is not a claim about the strategy's quality;
  it is a tutorial example, deliberately simple, not a recommendation.
