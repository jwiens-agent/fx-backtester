# TEST_HANDOFF — T8 performance benchmark (t_b73c34cc)

## Setup

```
cd <repo>   # the fx-backtester checkout, branch feat/t8-benchmark
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Full suite

```
.venv/bin/pytest -q
```

Expected: **893 passed**, 0 failed, 0 skipped. (This includes the two new
non-perf tests in `tests/perf/test_benchmark.py` plus the `perf`-marked
benchmark test itself — the suite runs it by default because `pytest -q`
in CI applies no marker filter.)

To run only the perf test:

```
.venv/bin/pytest -q -m perf
```

Expected: 1 passed (`test_benchmark_budget`).

To exclude it (e.g. for a quick local loop):

```
.venv/bin/pytest -q -m "not perf"
```

Expected: 892 passed.

## Recording a real benchmark row (the required manual step)

This is the step the plan calls out explicitly: "the tester runs
`scripts/benchmark.py --record` on the dev machine (Docker sandbox and/or
Mac)". Run it exactly like this from the repo root, with the venv active:

```
.venv/bin/python scripts/benchmark.py --record --machine "$(hostname)"
```

- It prints a JSON report to stdout with `times` (per-stage seconds and
  `total_s`), `candles` (1000000 by default), `python_version`,
  `numpy_version` and `platform`.
- It appends one row to `docs/BENCHMARK.md` with: the UTC timestamp, the
  `--machine` value, Python version, numpy version, platform string,
  candle count, the three stage times, the total, the budget (5.0s by
  default) and `yes`/`no` for pass/fail.
- Exit code: 0 if `total_s < budget`, 1 otherwise.

One row from a real run in the Docker sandbox used to develop this task is
already in `docs/BENCHMARK.md` (machine `docker-sandbox`, total ≈0.023s,
well under the 5s budget — Docker/CI hardware is typically much faster
than the 5s dev-machine budget calls for). **Run the command above again on
the Mac** to add a second real row naming the Mac as the machine; do not
edit the file by hand or invent numbers — every row must come from an
actual run of the script.

Optional flags for a quick check instead of the full 1M-candle run:
`--candles 50000` (much faster, same code path) and `--budget-s 2` (tighter
budget to sanity-check the pass/fail logic).

## Test cases

1. **Full suite passes.** Input: `.venv/bin/pytest -q`. Expected: `893
   passed`. Covers: the benchmark test does not break any existing test
   (no edits to frozen files), and the new tests pass.

2. **Perf test passes and really measures.** Input:
   `.venv/bin/pytest -q -m perf -v`. Expected:
   `tests/perf/test_benchmark.py::test_benchmark_budget PASSED`. Covers
   AC8 ("1M synthetic candles < 5s, excluding reports, recorded").

3. **Budget override via env var — pass.** Input:
   `FXBT_PERF_BUDGET_S=30 .venv/bin/pytest -q -m perf`. Expected: 1 passed
   (same test, now checked against a 30s budget instead of 5s). Covers:
   "budget overridable with `FXBT_PERF_BUDGET_S`".

4. **Budget override via env var — forced failure.** Input:
   `FXBT_PERF_BUDGET_S=0.0000001 .venv/bin/pytest -q -m perf`. Expected: 1
   failed, with an assertion message like `benchmark total 0.0XXs exceeded
   the 0.0s budget (candles=1000000)`. Covers: the test genuinely fails
   when the measured total exceeds the budget (not a vacuous assert).

5. **Invalid budget env var.** Input:
   `FXBT_PERF_BUDGET_S=not-a-number .venv/bin/pytest -q -m perf`. Expected:
   1 error, raised from `_budget_s()` with message
   `FXBT_PERF_BUDGET_S must be a number, got 'not-a-number'`. Also try
   `FXBT_PERF_BUDGET_S=0` and `FXBT_PERF_BUDGET_S=-1`: both raise
   `... must be > 0 ...`. Covers: strict validation with a clear error,
   not a silent fallback to the default.

6. **Env var parsing unit test.** Input:
   `.venv/bin/pytest -q tests/perf/test_benchmark.py::test_budget_env_var_parsing
   -v`. Expected: passes, exercising unset / valid / zero / negative /
   non-numeric / empty-string cases directly (no 1M-candle run needed, so
   it is fast).

7. **`run_benchmark` rejects bad repetitions.** Input:
   `.venv/bin/pytest -q tests/perf/test_benchmark.py::test_run_benchmark_rejects_bad_repetitions`.
   Expected: passes; `run_benchmark(1000, repetitions=0)` raises
   `ValueError` mentioning "repetitions".

8. **Script runs standalone and prints valid JSON.** Input:
   `.venv/bin/python scripts/benchmark.py --candles 50000`. Expected: exit
   code 0, stdout is a single JSON object with keys `candles`, `seed`,
   `repetitions`, `times` (with `compute_signals_s`, `backtest_signals_s`,
   `compute_stats_s`, `total_s`), `python_version`, `numpy_version`,
   `platform`. No output is written to `docs/BENCHMARK.md` (no `--record`
   flag was given) — `git status` on `docs/BENCHMARK.md` should be clean
   after this.

9. **`--record` appends a real row.** Input: the command in "Recording a
   real benchmark row" above. Expected: a new line appended at the end of
   the `docs/BENCHMARK.md` table (the header and any prior rows are
   unchanged), with `total (s) < 5.0` and `pass` = `yes`, and the
   `machine` column showing the value passed to `--machine` (or
   `platform.node()` if omitted).

10. **Lint.** Input: `.venv/bin/ruff check . && .venv/bin/ruff format
    --check .`. Expected: `All checks passed!` for both, no files need
    reformatting.

## Edge cases / failure paths already covered by the tests above

- Non-numeric, zero and negative `FXBT_PERF_BUDGET_S` all raise with a
  clear message instead of silently using the default (case 5).
- `repetitions=0` (or negative) is rejected by `run_benchmark` with a
  clear `ValueError` (case 7), so a caller cannot silently get a
  meaningless `float("inf")` best time.
- The perf test asserts `total_s` is really the sum of the three stage
  times (`pytest.approx`) and that each stage time is `> 0.0` — this
  catches a mutant that hard-codes the total or skips timing one stage
  (see `test_benchmark_budget` in `tests/perf/test_benchmark.py`).
- Running `scripts/benchmark.py` without `--record` never touches
  `docs/BENCHMARK.md` (case 8) — only `--record` writes.
- No network: `synthetic_candles` is deterministic from a seed; no HTTP
  or socket activity happens (the repo-wide offline guard in
  `tests/conftest.py` would fail the test if it did).

## Files touched (only these, as instructed)

- `scripts/benchmark.py` (new)
- `tests/perf/test_benchmark.py` (new)
- `docs/BENCHMARK.md` (new, with one real row already recorded from the
  Docker sandbox)
- `docs/tasks/t_b73c34cc/TEST_HANDOFF.md`, `docs/tasks/t_b73c34cc/OWNER_GUIDE.md` (new)

No frozen files were touched: `src/`, `tests/conftest.py`, `pyproject.toml`,
`.github/`, `README.md`, `docs/PLAN.md` are all unchanged from `main`
(verify with `git diff main...feat/t8-benchmark --stat`).
