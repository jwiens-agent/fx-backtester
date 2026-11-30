# OWNER_GUIDE — T8 performance benchmark (t_b73c34cc)

## What changed and why

The plan (`docs/PLAN.md` §8 T8) requires proving and recording that the
core backtest pipeline — turning signals into trades and stats — handles
1,000,000 one-minute candles in under 5 seconds on the dev machine (AC8).
This task adds that proof:

- `scripts/benchmark.py`: generates 1,000,000 synthetic candles (not
  timed), then times `compute_signals(SmaCross())`, `backtest_signals`
  and `compute_stats` with `time.perf_counter`, keeping the best of 3 runs
  for each stage. It prints a JSON report and, with `--record`, appends a
  row to `docs/BENCHMARK.md`.
- `tests/perf/test_benchmark.py`: a pytest test (marker `perf`) that runs
  the same measurement and asserts the total is under the 5-second budget
  — overridable with the `FXBT_PERF_BUDGET_S` environment variable for a
  slower machine.
- `docs/BENCHMARK.md`: the running record of real benchmark runs.

Nothing in `src/`, `tests/conftest.py`, `pyproject.toml`, `.github/` or
`README.md` was touched — the perf test runs in CI automatically because
`pytest -q` (the CI test step) applies no marker filter, so no CI config
change was needed.

## How to run it on the Mac

```
cd <repo>   # branch feat/t8-benchmark
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

Expect `893 passed`. Then record a real measurement naming your machine:

```
.venv/bin/python scripts/benchmark.py --record --machine "$(hostname)"
```

Watch the JSON it prints — `times.total_s` should be a small fraction of a
second on real hardware (the 5s budget has a lot of headroom; see Risk R6
in `docs/PLAN.md`). Then open `docs/BENCHMARK.md` and confirm a new row
was appended with your machine name and `pass` = `yes`.

## Step-by-step manual checks

1. **Run the full suite.**
   `.venv/bin/pytest -q` → expect `893 passed`.
2. **Run just the perf test, verbosely.**
   `.venv/bin/pytest -q -m perf -v` → expect
   `test_benchmark_budget PASSED`.
3. **Run the script directly and read the JSON.**
   `.venv/bin/python scripts/benchmark.py --candles 50000` → a JSON object
   prints with `times.compute_signals_s`, `times.backtest_signals_s`,
   `times.compute_stats_s`, `times.total_s`, `python_version`,
   `numpy_version`, `platform`. All should be small positive numbers.
4. **Record a row and read the file.**
   `.venv/bin/python scripts/benchmark.py --record --machine "$(hostname)"`
   then open `docs/BENCHMARK.md` → a new table row appears at the bottom
   with today's date, your machine name, and `pass` = `yes`.
5. **Try a too-tight budget.**
   `.venv/bin/python scripts/benchmark.py --budget-s 0.0000001` → exit
   code 1 (check with `echo $?`), and the printed JSON's `times.total_s`
   is (obviously) greater than that budget. This proves the pass/fail
   check is real, not hard-coded to always pass.
6. **Lint.**
   `.venv/bin/ruff check . && .venv/bin/ruff format --check .` → both say
   "All checks passed!".

## Files worth reading, in order

1. `scripts/benchmark.py` — the measurement itself: `run_benchmark()` is
   the core (generate once, time three stages, best-of-3), `main()` is
   the CLI, `record_result()`/`_format_row()` append to
   `docs/BENCHMARK.md`.
2. `tests/perf/test_benchmark.py` — imports `run_benchmark` from the
   script (so the test and the script measure exactly the same thing,
   per the plan's wording) and asserts the 5s budget, with the budget
   coming from `FXBT_PERF_BUDGET_S` when set.
3. `docs/BENCHMARK.md` — the recorded results table; one real row from
   the Docker sandbox used to build this is already there.

## Known limits / not tested here

- The 5-second budget is generous on purpose (R6 in the plan): on both
  the Docker sandbox and typical dev hardware the real total is a small
  fraction of a second, so this benchmark does not pin down exactly how
  close to the budget a slow machine would come — it only proves the
  budget is met.
- The benchmark only times `compute_signals`, `backtest_signals` and
  `compute_stats`, exactly as the plan specifies for AC8; it does not
  include report writing (T9), which is explicitly out of scope for this
  acceptance criterion ("excluding reports").
- `--record` appends; it never rewrites or prunes old rows, so
  `docs/BENCHMARK.md` grows with every recorded run. That is intentional
  (a running record), but worth knowing if the file gets long over time.
