# TEST_HANDOFF — T14 correction round 1 (card t_f330b5e5)

Branch: `feat/t14-config-plan` (pushed from worktree branch `wt/t_f330b5e5`).
PR: https://github.com/jwiens-agent/fx-backtester/pull/16
Architect decision (R1–R5): https://github.com/jwiens-agent/fx-backtester/pull/16#issuecomment-7286801297
Reviewer report (B1, m1–m4, n1–n2, M01/M12): https://github.com/jwiens-agent/fx-backtester/pull/16#issuecomment-7286686903

This is correction round 1 of 5 for T14. Only `src/fxbt/config.py`,
`src/fxbt/batch.py`, `tests/test_config.py` and `tests/test_plan.py`
changed — verify with `git diff origin/main...HEAD --stat` that nothing
else is touched (PLAN.md, SPEC.md, `src/fxbt/report/`, `tests/conftest.py`,
`pyproject.toml`, `.github`, `README.md` and every other source file
must be unchanged).

## Setup (exactly as typed)

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester   # or your own clone/worktree of the branch
git fetch origin
git switch feat/t14-config-plan   # or check out the PR branch
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

## Full suite

```
pytest -q
```
Expected: **1083 passed** (was 1053 before this round; +30 new tests).

```
ruff check .
```
Expected: `All checks passed!`

```
ruff format --check .
```
Expected: `N files already formatted`, 0 reformatted.

```
pytest -q tests/test_config.py tests/test_plan.py
```
Expected: **111 passed** (was 81; +30 new: config.py tests went
51 → 73, test_plan.py went 30 → 38).

## R1 — every read/parse failure is a ConfigError (the architect's table)

Setup for each case below: a fresh `tmp_path`. Run with
`pytest -q tests/test_config.py -k <test_name>` to isolate one.

| # | Test | Input | Expected |
|---|------|-------|----------|
| 1 | `test_yaml_syntax_error_is_config_error` | malformed YAML (mismatched brackets) | `ConfigError`, message starts with the file path |
| 2 | `test_python_tag_is_rejected_as_config_error` | `!!python/object/apply:builtins.list` | `ConfigError`, message starts with the file path (never constructs the object) |
| 3 | `test_truncated_json_is_config_error` | `.json` file cut off mid-object | `ConfigError`, message starts with the file path |
| 4 | `test_yaml_invalid_calendar_date_is_config_error_with_field_path` | YAML `to: 2024-02-30` | `ConfigError` matching `ranges[0].to:` (field path, not a bare `ValueError`) |
| 5 | `test_huge_number_overflow_is_config_error` | JSON `spread_pips` = a 400-digit integer | `ConfigError` matching `spread_pips: must be a finite number` |
| 6 | `test_non_utf8_file_is_config_error` | file with invalid UTF-8 bytes | `ConfigError`, message starts with the file path |
| 7 | `test_missing_file_is_config_error` | path that does not exist | `ConfigError`, message starts with the file path |
| 8 | `test_directory_path_is_config_error` | path is a directory | `ConfigError`, message starts with the file path |
| 9 | `test_cli_param_bad_yaml_is_config_error` | `--param fast=[` (`config_from_args`) | `ConfigError` matching `--param 'fast=[': ` |

Also:
- `test_config_error_chains_are_raised_from_none`: the `ConfigError` for
  a missing file has `__cause__ is None` (raised with `raise ... from
  None`, not chained to the original `FileNotFoundError`).
- `test_yaml_loader_is_safe_load_only`: `fxbt.config._ConfigLoader` is a
  `yaml.SafeLoader` subclass, never `yaml.FullLoader`/`yaml.UnsafeLoader`.

**Acceptance criterion covered:** §3.10/§3.11 "a bad config exits 2" /
every validation error is a `ConfigError` naming the field or file path;
never `yaml.load`/`yaml.unsafe_load` with an unsafe loader.

**Manual check (optional):** run
`python -c "from fxbt.config import load_config; load_config('/no/such/file.yaml')"`
from an installed venv — expect a `ConfigError: /no/such/file.yaml: config
file not found` traceback, not a `FileNotFoundError`.

## R2 — two validation gaps closed

**(a) `name` is a safe path segment.**
- `test_bad_name_rejected` (parametrized): `../../etc/x`, `/etc/passwd`,
  `..`, `a/b`, `a\b`, `""`, `"a\nb"`, `"a b"` — all raise `ConfigError`
  matching `^name: `.
- `test_good_name_accepted` (parametrized): `majors-h1`, `run.1`,
  `A_b-C.9`, `x` — all accepted, `cfg.name` equals the input.

**(b) `--param` values must be YAML scalars.**
- `test_flags_param_list_value_rejected`: `--param fast=[1, 2]` raises
  `ConfigError` matching `--param 'fast=\[1, 2\]': value must be a scalar`.
- `test_flags_param_dict_value_rejected`: `--param "fast=a: b"` raises
  `ConfigError` matching the same "must be a scalar" message.

**Acceptance criterion covered:** §3.10 "`--param` values are parsed as
YAML scalars"; §3.11 `name` becomes an output-directory path segment.

## R3 — synthetic data gets a deterministic default seed

- `test_synthetic_source_without_seed_defaults_to_zero`: `data.source =
  "synthetic"`, `data.seed = None` → `plan()`'s `RunSpec.seed == 0`.
- `test_synthetic_source_with_explicit_seed_is_unchanged`: `seed=42` is
  left as `42` (not overridden).
- `test_oanda_source_without_seed_stays_none`: `data.source = "oanda"`,
  `data.seed = None` → `RunSpec.seed is None` (not defaulted).

**Acceptance criterion covered:** §3.10 per-run seed needs a default for
`synthetic`; `oanda` has no seed concept.

## R4 — pinned mutants

**M12 (negative value inside a spread mapping):**
- `test_spread_pips_mapping_negative_instrument_rejected`: top-level
  `spread_pips: {EUR_USD: -1}` → `ConfigError` matching
  `spread_pips\.EUR_USD: must be a finite number >= 0`.
- `test_per_algorithm_spread_pips_mapping_negative_instrument_rejected`:
  same, but inside an algorithm's `spread_pips` override → `ConfigError`
  matching `algorithms\[0\]\.spread_pips\.EUR_USD: must be a finite
  number >= 0`.

**M01 (loop-nesting order: granularity-major vs. range-major):**
- `test_order_distinguishes_granularity_major_from_range_major`: 2
  granularities × 2 ranges; asserts the exact `run_id` list is
  granularity-outermost, range-innermost (`H1`×range1, `H1`×range2,
  `M15`×range1, `M15`×range2). Fails under a mutant that swaps the
  `granularity`/`range` loop nesting (the old order test only pinned
  algorithm/instrument order, not this pair).

**Acceptance criterion covered:** §3.10 spread validation applies inside
a mapping too, not just at the scalar level; §3.12 cartesian order is
`algorithms → instruments → granularities → ranges`, fully pinned.

## R5 — TEST_REPORT

Not implemented by this card: R5 is the *tester's* re-verification step
(adding the §7 offline-only confirmation line to `TEST_REPORT.md` and
removing the overclaim about the order test catching all loop swaps).
That belongs to the tester's own pass in this review round, using this
TEST_HANDOFF and the OWNER_GUIDE below as the basis.

## Edge cases / failure paths already covered by existing tests (unchanged)

- Unknown top-level/nested keys, missing required keys, empty lists,
  `from >= to`, bad instrument/granularity strings, non-number/bool/NaN/
  inf `spread_pips`, workers validation, YAML/JSON/flags equivalence —
  all still pass; none of this round's changes altered their behavior
  or messages (verified by the unchanged assertions in the full suite).

## Full command and expected pass count

```
pytest -q
```
Expected: **1083 passed**, 0 failed, 0 skipped.
