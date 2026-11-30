# TEST_HANDOFF — T17 correction round 1 (card t_6805f1e3)

Repo: `/Users/jwiens/hermes-workspace/repos/fx-backtester`. Branch:
`feat/t17-donchian`. PR: https://github.com/jwiens-agent/fx-backtester/pull/19.
Final head: `5004b10a2e9e373ede69ae6025fbf18c421a06c4`. (That commit
only updates this document's own SHA references, carried over from
`373506b66dcd8ed4f501fa80c7f3d14de6887056`, which is the SHA CI was
actually run and confirmed green against below — a commit cannot name
its own SHA, same as the previous round's TEST_REPORT.)

This round fixes architect finding F1 (PR #19 review) on
`src/fxbt/examples/donchian_atr.py`'s exit rule. The underlying
algorithm's own tester handoff is
`docs/tasks/t_667c1dcb/TEST_HANDOFF.md` (updated in this round for the
new counts and new tests); this document is scoped to what changed in
*this* correction round specifically.

## Setup (exactly as typed)

```
git fetch origin
git checkout feat/t17-donchian
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## What changed in this round

1. **R1 — `src/fxbt/examples/donchian_atr.py`, exit logic.** The
   midline exit now depends on the direction of the most recent
   entry (`last_dir`: `+1` after a long entry, `-1` after a short
   entry, `0` before the first entry), computed with
   `np.maximum.accumulate` over entry indices (no per-candle loop):
   `exit = ((last_dir == 1) & cross_below(close, mid)) |
   ((last_dir == -1) & cross_above(close, mid))`. Previously the exit
   was the direction-naive `cross_below(close, mid) |
   cross_above(close, mid)`, which could close a long (or short) on
   an exact `close == midline` touch even when the next move favoured
   the open trade.
2. **R2(a) — new regression tests**,
   `test_exact_midline_touch_does_not_close_long_against_plan` and
   `..._short_against_plan`, using the architect's hand-built series
   (`period=3, atr_period=1, volume_period=1, volume_factor=0.5`,
   `close=[1.0,1.1,1.0,1.2,1.1,1.1,1.2,1.25,1.3]`, `high=low=close`).
3. **R2(b) — new property test**,
   `test_position_series_matches_plan_rule_on_grid_rounded_data`
   (parametrized over `seed in [2, 3, 5, 6, 8]`): 5000 M5 synthetic
   candles rounded to 5 dp, position series from `signals().action`
   compared against an independent position-aware loop reference of
   the PLAN T17 rule, with an explicit assertion that at least one
   exact touch occurred while a position was open (so it cannot pass
   vacuously).
4. **N3 (non-blocking, folded in) — new hardening test**,
   `test_no_entries_with_nan_size_when_atr_warms_up_slower_than_channel`:
   `period=3, atr_period=10` on 500 M5 synthetic candles (seed=0) —
   the shape where the Donchian channel is ready before ATR is. Kills
   the `size_ready`-dropped mutant.
5. **R3 — docs.** Rewrote the module docstring's exit paragraph
   (`donchian_atr.py` lines ~19-32) and
   `docs/tasks/t_667c1dcb/OWNER_GUIDE.md` line 105 for the
   direction-aware exit; fixed the zero-ATR comment (lines ~164-166:
   it clips to `max_size`, it does not stay NaN); fixed the
   OWNER_GUIDE report path, "two rows" -> "three rows", and the stale
   `75`/`1257` counts -> `83`/`1330` in both
   `docs/tasks/t_667c1dcb/OWNER_GUIDE.md` and
   `docs/tasks/t_667c1dcb/TEST_HANDOFF.md`.
6. **R4 — merged `origin/main`** (a real merge commit, not a rebase):
   `tests/test_discovery.py` and `tests/test_t13_tester_handoff.py`
   conflicted on the hardcoded built-in name set; both were resolved
   to the union `{"sma_cross", "rsi_reversion", "donchian_atr"}`.

## Test cases and what each covers

| Test | Input | Expected result | Covers |
|---|---|---|---|
| `test_exact_midline_touch_does_not_close_long_against_plan` | `period=3, atr_period=1, volume_period=1, volume_factor=0.5`, `close=[1.0,1.1,1.0,1.2,1.1,1.1,1.2,1.25,1.3]`, `high=low=close` | `action[3]==LONG`, `action[6]!=CLOSE`, no `CLOSE` at all after index 3, `backtest()` trade 0 is `direction=LONG`, `exit_reason=="end_of_data"` | R1/R2(a): exact-touch does not wrongly close a long |
| `test_exact_midline_touch_does_not_close_short_against_plan` | same series negated (mirrors long -> short) | `action[3]==SHORT`, `action[6]!=CLOSE`, trade 0 `direction=SHORT`, `exit_reason=="end_of_data"` | R1/R2(a) mirrored |
| `test_position_series_matches_plan_rule_on_grid_rounded_data[2,3,5,6,8]` | 5000 M5 synthetic candles, seeded, rounded to 5 dp | position series from `signals().action` == independent plan-rule reference loop; at least one exact touch while a position is open | R1/R2(b): grid-rounded property check |
| `test_no_entries_with_nan_size_when_atr_warms_up_slower_than_channel` | `period=3, atr_period=10`, 500 M5 synthetic candles, seed=0 | `signals()` does not raise; every entry's size is finite; no entry in the first 10 candles (channel ready before ATR) | N3: kills the `size_ready`-dropped mutant |

All other 79 tests in `tests/examples/test_donchian_atr.py` are
unchanged from the prior round; see
`docs/tasks/t_667c1dcb/TEST_HANDOFF.md` for their descriptions.

## Edge cases / failure paths checked

- Exact `close == mid` touch while a position is open, both
  immediately after entry and several candles into a held position
  (covered by the R2(b) property test across 5 seeds).
- A touch with *no* subsequent cross (the position should simply stay
  open) vs. a touch followed by a cross *in the trade's favour*
  (R2(a)'s exact fixture: index 4-5 touch, index 6 cross upward while
  long).
- `atr_period > period` (N3): the only shape where `size_ready` can
  differ from the channel/volume readiness, which is otherwise never
  exercised by any test using `atr_period <= period`.
- Merge conflict resolution (R4): verified the resolved registries in
  both `tests/test_discovery.py` and `tests/test_t13_tester_handoff.py`
  list all three built-ins by running those files directly (see
  "Mutant/failure verification" below).

## Mutant / previous-head failure verification (how I confirmed these aren't vacuous)

- **R1 fix correctness:** ran the architect's exact repro series
  directly against the fixed `DonchianAtr.signals()` — action array
  is `[0,0,0,1,0,0,0,1,1]` for the long case (no `CLOSE` anywhere),
  matching the PLAN rule exactly (verified by hand and by the new
  tests).
- **R2(a)/R2(b) fail at the previous head `bae7450`:** checked out
  `bae7450`'s `src/fxbt/examples/donchian_atr.py` (the direction-naive
  exit) against this round's test file. Result: 5 of 7 new tests
  failed (`test_exact_midline_touch_does_not_close_long_against_plan`,
  `..._short_against_plan`, and seeds 3/6/8 of the property test);
  seeds 2 and 5 happened not to produce a differing trade at that
  head but still correctly assert the touch occurred. This satisfies
  "both tests must fail at bae7450" — restore the fixed source before
  trusting any other result.
- **N3 mutant kill:** manually removed `& size_ready` from
  `long_entry`/`short_entry` in `donchian_atr.py`, re-ran just the new
  N3 test — it fails with `ValueError: size: non-finite value at
  index 5 where an entry is set` (raised by `Signals.from_masks`).
  Restored the real gate afterward; the full suite is clean with it
  restored.

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: **1330 passed**, 0 failed. `ruff check` reports "All checks
passed!"; `ruff format --check` reports all files already formatted.

Just the Donchian test file:

```
.venv/bin/pytest -q tests/examples/test_donchian_atr.py
```

Expected: **83 passed** (75 from the prior round + 8 new this round:
2 regression tests, 5 parametrized property-test cases, 1 hardening
test).

## CI

Exact head `373506b66dcd8ed4f501fa80c7f3d14de6887056`, run
`46524104060`: `lint`, `test (3.13)`, `test (3.11)`, `ci` all
`completed`/`success`. Verify with:

```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=373506b66dcd8ed4f501fa80c7f3d14de6887056" --jq '.workflow_runs[] | {name, status, conclusion}'
gh api repos/jwiens-agent/fx-backtester/actions/runs/46524104060/jobs --jq '.jobs[] | {name, status, conclusion}'
```

## Frozen files (should be unchanged against `origin/main`'s `docs/PLAN.md`, `SPEC.md`)

Only touched: `src/fxbt/examples/donchian_atr.py`,
`tests/examples/test_donchian_atr.py`, `tests/test_discovery.py`,
`tests/test_t13_tester_handoff.py` (both widened by the merge, not by
this round's own logic), `docs/tasks/t_667c1dcb/OWNER_GUIDE.md`,
`docs/tasks/t_667c1dcb/TEST_HANDOFF.md`, plus this round's own
`docs/tasks/t_6805f1e3/*`. `docs/PLAN.md`, `SPEC.md`, `pyproject.toml`,
`.github/`, `README.md`, and every other source file are unchanged
relative to `origin/main`.
