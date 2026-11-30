# TEST_HANDOFF — T14: Run config and run planning (card t_6a0d4db5)

## Setup (exactly as typed)

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester   # or wherever this branch is checked out
git fetch origin
git checkout feat/t14-config-plan
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Full suite

```
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest -q
```

Expected: `ruff check` and `ruff format --check` print nothing / "All checks
passed!" (exit 0), and pytest prints **`1053 passed`** (no skips, no
failures). This run was offline and deterministic — no network access is
made anywhere in this task's tests (see `tests/conftest.py`'s socket guard,
unchanged by this task).

To run just the two new modules' tests:

```
.venv/bin/pytest -q tests/test_config.py tests/test_plan.py
```

Expected: `51 passed` for `test_config.py`, `30 passed` for `test_plan.py`
(81 total).

## What was built

- `src/fxbt/config.py` — `ConfigError`, `DataConfig`, `AlgorithmConfig`,
  `RangeConfig`, `RunConfig`, `load_config(path)`, `config_from_args(ns)`.
- `src/fxbt/batch.py` — `RunSpec`, `plan(config, registry)`. No execution
  (`run_batch`) yet — that is T15.
- `tests/test_config.py` (51 tests), `tests/test_plan.py` (30 tests).

No other file was touched. `src/fxbt/report/` and every T9 file are
untouched. `docs/PLAN.md`, `pyproject.toml`, `tests/conftest.py`,
`src/fxbt/__init__.py`, `README.md` and `.github/` are all unchanged from
`main` (`git diff origin/main --stat` shows only the four new files).

## Test cases: what to test, input, expected result, AC covered

All of these are already automated in `tests/test_config.py` /
`tests/test_plan.py`; this table is for manually re-deriving or spot
checking a few by hand (e.g. in a `.venv/bin/python` REPL) against the
PLAN.md §8 T14 "Acceptance" bullets.

### 1. YAML and JSON forms give equal `RunConfig`s (AC)

- Input: the YAML in `tests/test_config.py::YAML_TEXT`, and the same data
  dumped to JSON (dates become strings).
- Expected: `load_config(yaml_path) == load_config(json_path)`.
- Covers: "YAML and JSON forms of the same config give equal RunConfigs."

### 2. CLI flags form matches file form (AC)

- Input: a `SimpleNamespace` with `algo="sma_cross"`,
  `param=["fast=10","slow=30"]`, `instrument=["EUR_USD","USD_JPY"]`,
  `granularity=["H1","M15"]`, `from_="2024-01-01"`, `to="2024-07-01"`, versus
  a YAML file with the equivalent single-algorithm config.
- Expected: `config_from_args(ns) == load_config(path)`.
- Covers: "The flags form gives the same result as the file form."

### 3. Cartesian product count and nested order (AC)

- Input: 2 algorithms × 2 instruments × 2 granularities × 1 range via
  `plan(config, registry)`.
- Expected: 8 `RunSpec`s, with the order being algorithm-outermost (every
  instrument/granularity combination for algorithm 0 appears before
  algorithm 1 starts) — i.e. nested order `algorithms -> instruments ->
  granularities -> ranges`.
- Covers: "The cartesian count and order are right (2×2×2×1 = 8 runs, in
  nested order)."
- **Mutant check**: `tests/test_plan.py::test_cartesian_count_and_nested_order`
  asserts the exact ordered sequence of `(algo_index, instrument,
  granularity)` tuples, which fails if the loop nesting is swapped (e.g.
  instrument-outermost) — not just a vacuous length check.

### 4. `run_id` is unique and stable (AC)

- Input: `plan()` on a config with 4 runs.
- Expected: all 4 `run_id`s are distinct; running `plan()` again on the same
  `RunConfig` produces the exact same `run_id`s in the same order; format is
  `"{index:03d}-{algo}-{instrument}-{granularity}-{YYYYMMDD}-{YYYYMMDD}"`,
  e.g. `"000-sma_cross-EUR_USD-H1-20240101-20240201"`.
- Covers: "`run_id` values are unique and stable." Also: run_id never
  contains `/`, `..` or `\\` (safe as a directory name — no path traversal).

### 5. Spread resolution (AC)

- Top-level number: `spread_pips: 0.8` at the top level → every run without
  a per-algorithm override gets `0.8`.
- Mapping with default: `spread_pips: {EUR_USD: 1.2, default: 0.8}` → the
  EUR_USD run gets `1.2`, every other instrument gets `0.8`.
- Mapping with no matching key and no `default` → falls back to `0.0`.
- Per-algorithm override: an algorithm entry with its own `spread_pips: 1.0`
  wins over the top-level value, for that algorithm's runs only (checked
  with a config that mixes one overriding and one non-overriding
  algorithm, in `test_mixed_algorithm_overrides`).
- Covers: "Spread resolution works: top-level number, mapping with
  `default`, per-algorithm override."

### 6. Unknown keys / algorithms / params / bad values, all with field paths (AC)

Run these in a REPL (or just read the matching `test_config.py` /
`test_plan.py` tests) and check the `ConfigError` message starts with the
named field path:

| Bad input | Field path in the error |
|---|---|
| top-level key `bogus: 1` | `<config>.bogus: unknown key ...` |
| `algorithms: []` (empty) | `algorithms: must be a non-empty list` |
| `instruments: ["eurusd"]` (lowercase) | `instruments[0]: invalid instrument name ...` |
| `granularities: ["H5"]` (not in the table) | `granularities[0]: invalid granularity ...` |
| `ranges: [{from: 2024-07-01, to: 2024-01-01}]` | `ranges[0]: from must be before to ...` |
| unknown algorithm name, via `plan()` | `algorithms[0].name: unknown algorithm 'x' (valid: ...)` |
| unknown param, via `plan()`, e.g. `{fsat: 10}` for `sma_cross` | `algorithms[0].params.fsat: unknown parameter for sma_cross (valid: fast, slow)` |

Note the split: `load_config`/`config_from_args` (in `config.py`) catch
every *structural* problem (unknown keys, bad instrument/granularity
strings, bad ranges, bad numbers) with no need for the algorithm registry.
`plan()` (in `batch.py`) is the only function that also has the registry,
so unknown-algorithm and unknown-param checks live there, per the
architect's T13 carry-over note.

### 7. `workers` default (AC)

- Input: a config with no `workers` key; monkeypatch `os.cpu_count()` to
  return 2, then 64.
- Expected: `cfg.workers == 2` (min(4,2)) and then `cfg.workers == 4`
  (min(4,64)).
- Covers: "The workers default is `min(4, cpu_count)`."

### 8. `RunSpec` pickling (AC)

- Input: `pickle.dumps(spec)` / `pickle.loads(...)` on a `RunSpec` from
  `plan()`.
- Expected: round trip gives back an equal `RunSpec`.
- Covers: "A `RunSpec` survives a pickle round trip."

### 9. Absolute algorithm source paths (architect carry-over from T13)

- Input: discover a user algorithm from a relative `algos_dir` (so
  `AlgoInfo.source` is a relative path string), then call `plan()` after
  `chdir`-ing somewhere else.
- Expected: `RunSpec.algo_source` is still an absolute path pointing at the
  original file (`test_user_algo_source_is_resolved_to_an_absolute_path`,
  `test_user_algo_source_resolution_is_independent_of_relative_registry_path`).
  Built-in algorithms keep `algo_source == fxbt.discovery.BUILTIN_SOURCE`
  (never resolved to a path), since that sentinel never names a real file.

### 10. A broken, *unused* user file does not block planning

- Input: `discover()` on an `algos/` dir containing one file with a syntax
  error (goes into `registry.errors`, not `registry`) and the config only
  references `sma_cross`.
- Expected: `plan()` succeeds normally; `registry.errors` is non-empty but
  irrelevant to this call (the caller, not built in T14, is expected to
  surface it as a warning).
- If the config instead *requests* the broken file's (never-registered)
  algorithm name, `plan()` raises the same "unknown algorithm" `ConfigError`
  as any other missing name — this is the "config error, exit 2" case from
  the architect's T13 carry-over note.

## Edge cases and failure paths already covered by the suite

- Empty config file, non-mapping top-level YAML/JSON, unsupported file
  extension (`.toml`) → `ConfigError`.
- `yaml.safe_load` is proven to be the loader used (monkeypatching
  `yaml.safe_load` to raise makes `load_config` raise that same exception;
  see `test_yaml_loader_is_safe_load_only`).
- `spread_pips` rejects `bool`, `NaN`, `inf`, and negative numbers, both at
  the top level and inside a per-instrument mapping, and in a per-algorithm
  override.
- `workers` rejects `bool`, `float`, `0`, and negative ints.
- `data.seed` rejects `bool` and negative ints.
- `--param key` with no `=` is a `ConfigError` naming the bad token.
- `config_from_args` with no `algo` raises `ConfigError`.
- `RunConfig` and `RunSpec` are both frozen dataclasses (`FrozenInstanceError`
  on attribute assignment) and compare equal by value, not identity.

## Known limits (out of scope for this task, by design)

- No execution: `run_batch` is T15.
- `commands/run.py` (the actual CLI) is T15; `config_from_args` is exercised
  here only via a hand-built namespace object, not through `argparse` or a
  real `fxbt run` subprocess.
- The mutual exclusion "a config file and flags cannot both be given" is a
  CLI-level usage check that belongs to T15's `commands/run.py`, not to
  `config.py`/`batch.py`.
- `FXBT_CACHE_DIR` env-var precedence (§3.7) is also a CLI/command-level
  concern, not implemented in `config.py`.
