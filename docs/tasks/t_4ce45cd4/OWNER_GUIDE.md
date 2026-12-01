# T18 — Owner guide: algorithm-authoring tutorial

## What changed, and why

T18 adds `docs/TUTORIAL.md`: a step-by-step guide for writing your own
fxbt algorithm, running it, and reading the results — without needing a
real OANDA token. It exists because `docs/PLAN.md` promises "the owner
can write and run a new algorithm in under ~20 lines", and that claim
needs a concrete, working walkthrough, not just an API reference.

**Correction round 1** (this pass) fixes a real defect the architect
found: §8's "unknown parameter" example reused §5's `--out reports`
directory. Followed in document order, §5 already creates and fills
`reports/`, so §8's command hit `fxbt run`'s "output directory already
exists" error instead of the parameter error it was meant to
demonstrate. §8 now uses its own `--out reports-bad-param`, and a new
test runs both commands in one directory, in document order, to make
sure this cannot regress silently. The same pass also corrected two
wrong example error messages (§8 "Wrong length"/"Sizes ≤ 0" now quote
the real `Signals`/`Signals.from_masks` messages, and note these are a
per-run error — exit 1 — not a config error), fixed a false claim about
`on_candle` and `signals()` seeing the same data, fixed a stale
cross-reference, dropped a wrong reason for quoting YAML dates, and
clarified that the §7 `assert_no_lookahead` snippet must run from the
directory containing `algos/` (or use `importlib` for a test under
`tests/`). Two trivial issues in the tester's own verification file (a
no-op assert, a loose regex) were also fixed.

The tutorial is backed by `tests/test_tutorial.py`, which pulls the
tutorial's own example algorithm and config file straight out of
`docs/TUTORIAL.md` (two HTML-comment-marked blocks) and runs them through
the real `fxbt` CLI via `subprocess`. It specifically checks, byte-for-
byte against the real CLI: the §4 `list-algos` row, the §5 run's summary
stats line, and — running §5's run then §8's unknown-parameter command,
in that order, in one directory — that §8 still produces the documented
`unknown parameter` stderr line and exit 2, not the `--out` collision
error. Those specific lines cannot silently drift from the real CLI;
other prose in the file is not mechanically checked.

No source code changed this round. This task's branch adds
`docs/TUTORIAL.md`, `tests/test_tutorial.py`,
`tests/test_t18_tutorial_tester_verification.py`, and this
`docs/tasks/t_4ce45cd4/` folder.

## How to run it on the Mac

```bash
cd fx-backtester
git fetch origin && git checkout feat/t18-tutorial
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest tests/test_tutorial.py tests/test_t18_tutorial_tester_verification.py -v
```

Expected: `20 passed` for `tests/test_tutorial.py`, `18 passed` for
`tests/test_t18_tutorial_tester_verification.py` (38 total). The full
suite (`.venv/bin/pytest`) is `1368 passed`.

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

7. **Try the documented parameter mistake (this round's fix).** Run the
   exact command in §8 with `--param "not_a_param=1"` and
   `--out reports-bad-param` (a *new* directory — not `reports/`, which
   step 5 already filled). Expected: `fxbt run:
   algorithms[0].params.not_a_param: unknown parameter for
   volume_breakout (valid: volume_factor, window)`, exit code 2, no
   `reports-bad-param/` directory created. If you instead reuse
   `--out reports` here (the old, now-fixed example), you will see
   `fxbt run: output directory reports already exists and is not empty
   (use --overwrite)` instead — that collision is exactly what this
   round fixed.

8. **Run the automated version of all of the above.**
   ```bash
   .venv/bin/pytest tests/test_tutorial.py -v
   ```
   Expected: `20 passed`. This test does steps 2–7 for you, offline, in a
   temp directory, every time the suite runs — including running steps 5
   and 7 back-to-back in one directory, in document order.

## Files worth reading, in order

1. `docs/TUTORIAL.md` — the tutorial itself. §1–§2 for the contract and
   the no-lookahead/fill-at-next-open rules (now correctly distinguishing
   what `on_candle` vs. `signals()` can see), §3 for the example
   algorithm, §5–§6 for running it and reading the report, §7 for
   `assert_no_lookahead` (now with the directory/`importlib` caveat),
   §8 for the corrected error-message examples and the fixed
   unknown-parameter example, and the appendix for the remaining
   documented gotchas.
2. `tests/test_tutorial.py` — `_extract_block` pulls the two marked code
   blocks out of the Markdown; `_console_blocks`/`_find_documented_command`
   (new this round) extract the `$ fxbt ...` commands and their
   documented output straight from the doc text, so the new
   document-order and error-message tests never hand-copy a command that
   could drift from what the doc actually says.
3. `tests/test_t18_tutorial_tester_verification.py` — the tester's
   independent re-derivation of the same claims; only its two trivial
   issues (a no-op assert, a loose regex) were touched this round.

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
- `fxbt list-algos` showing a required constructor parameter as
  `window=None` (reads like a valid default) and `fxbt run` validating
  `--out` before params (the root cause of this round's F1) are both
  pre-existing CLI behaviors, documented in §8 as-is; changing them is
  explicitly out of scope for this docs task (T15/T13 follow-ups).
