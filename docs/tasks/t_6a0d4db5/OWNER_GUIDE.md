# OWNER_GUIDE — T14: Run config and run planning (card t_6a0d4db5)

## What changed and why

Before this task, fx-backtester could discover algorithms (T13) but had no
way to describe "run algorithm X on these instruments, these granularities,
over this date range" as data. T14 adds that: a run config, written as a
YAML or JSON file (or equivalent CLI flags), that **expands** into a flat
list of individual backtest runs. Nothing actually executes yet — that is
T15's job. This task is pure planning: take a config, take the algorithm
registry, and produce the exact list of runs with everything each one
needs (algorithm, instrument, granularity, date range, spread, data
source), ready to be handed to worker processes later.

Two new files:

- `src/fxbt/config.py` — parses and validates a run config (YAML/JSON file
  or CLI-flags namespace) into a `RunConfig` object. Every validation error
  names exactly which field was wrong, e.g.
  `"instruments[0]: invalid instrument name 'eurusd'; ..."`.
- `src/fxbt/batch.py` — `plan(config, registry)` expands a `RunConfig` into
  a list of `RunSpec` objects (one per run), resolving things that only the
  registry knows about: is this really a known algorithm, does it take
  these parameters, and where exactly does its code live on disk.

## How to run it on the Mac

```
cd /path/to/fx-backtester
git fetch origin
git checkout feat/t14-config-plan
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

You should see `1053 passed` and no failures, no network access anywhere.

## Step-by-step manual checks

1. **Write a tiny YAML config and plan it.**

   ```
   .venv/bin/python - <<'PY'
   from fxbt.config import load_config
   from fxbt.batch import plan
   from fxbt.discovery import discover
   import tempfile, os, textwrap

   cfg_text = textwrap.dedent("""
       algorithms:
         - {name: sma_cross, params: {fast: 10, slow: 30}}
       instruments: [EUR_USD, USD_JPY]
       granularities: [H1, M15]
       ranges:
         - {from: 2024-01-01, to: 2024-07-01}
   """)
   with tempfile.TemporaryDirectory() as d:
       path = os.path.join(d, "cfg.yaml")
       open(path, "w").write(cfg_text)
       cfg = load_config(path)
       specs = plan(cfg, discover())
       for s in specs:
           print(s.run_id, s.algo_source, s.instrument, s.granularity, s.spread_pips)
   PY
   ```

   **Expected:** 4 lines printed (sma_cross × {EUR_USD, USD_JPY} ×
   {H1, M15}), with run ids `000-...` through `003-...`, and
   `algo_source == "builtin"` since `sma_cross` ships with the package.

2. **Try an invalid config and read the error.**

   Change `instruments: [EUR_USD, USD_JPY]` to `instruments: [eurusd]` in
   the script above. **Expected:** it raises
   `fxbt.config.ConfigError: instruments[0]: invalid instrument name
   'eurusd'; expected the form 'BASE_QUOTE', e.g. 'EUR_USD'` — the error
   names the exact field, not just "bad config".

3. **Try requesting an algorithm that does not exist.**

   Change `name: sma_cross` to `name: no_such_algo`. **Expected:** it
   raises `algorithms[0].name: unknown algorithm 'no_such_algo' (valid:
   sma_cross)` — this comes from `plan()`, because only `plan()` has the
   algorithm registry, not `load_config()`.

4. **Try a bad parameter name.**

   Change `params: {fast: 10, slow: 30}` to `params: {fsat: 10, slow: 30}`
   (typo). **Expected:**
   `algorithms[0].params.fsat: unknown parameter for sma_cross (valid: fast,
   slow)`.

5. **CLI flags give the same result as a file.** This isn't wired to an
   actual `fxbt run` command yet (that's T15), but you can see it directly:

   ```
   .venv/bin/python - <<'PY'
   from types import SimpleNamespace
   from fxbt.config import config_from_args
   ns = SimpleNamespace(
       algo="sma_cross", param=["fast=10", "slow=30"],
       instrument=["EUR_USD"], granularity=["H1"],
       from_="2024-01-01", to="2024-07-01",
   )
   print(config_from_args(ns))
   PY
   ```

   **Expected:** prints a `RunConfig(...)` with `algorithms=(AlgorithmConfig
   (name='sma_cross', params={'fast': 10, 'slow': 30}, ...),)`,
   `instruments=('EUR_USD',)`, `granularities=('H1',)`.

## Files worth reading, in order

1. `src/fxbt/config.py` — read the module docstring first, then
   `_run_config_from_dict` (the single validation path both `load_config`
   and `config_from_args` funnel through), then `load_config` and
   `config_from_args` themselves.
2. `src/fxbt/batch.py` — read the module docstring, then `plan()` at the
   bottom (it's short — the real work is `_check_algorithm`,
   `_resolve_algo_source`, and `_resolve_spread`, each documented inline).
3. `tests/test_config.py` — shows every validation rule as a concrete
   example; useful as a reference even without running it.
4. `tests/test_plan.py` — shows the cartesian product, spread resolution,
   run-id format, and the absolute-path behavior with actual numbers.

## Known limits / not tested here

- Nothing executes: no candles are fetched, no algorithm actually runs, no
  report is written. That's T15 (`run_batch`, `commands/run.py`).
- `config_from_args` is only tested against a hand-built namespace object
  (a `SimpleNamespace`/`argparse.Namespace`-shaped object), not against a
  real `argparse` parser or a real `fxbt run` subprocess — there is no CLI
  command for `run` yet.
- The "a config file and CLI flags cannot both be given" usage rule and the
  `FXBT_CACHE_DIR` environment-variable override are CLI/command concerns
  that T15 owns; they're not implemented in `config.py`.
- Spread, instrument and granularity validation accept exactly the shapes
  described in `docs/PLAN.md` §3.10; nothing more exotic (e.g. nested
  spread overrides, wildcard instruments) is supported.
