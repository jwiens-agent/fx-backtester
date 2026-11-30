# TEST_HANDOFF — T14 correction round 2 (card t_81c98ad1)

Branch: `feat/t14-config-plan`. PR #16:
https://github.com/jwiens-agent/fx-backtester/pull/16

This round closes F1 and F2 from the architect's round-1 review
(https://github.com/jwiens-agent/fx-backtester/pull/16#issuecomment-7288244014
and the review report at
https://github.com/jwiens-agent/fx-backtester/pull/16#issuecomment-7288199981).
Only `src/fxbt/config.py` and `tests/test_config.py` changed. No frozen
file was touched (verify with
`git diff --name-only origin/main...HEAD`).

## Setup

```
cd ~/hermes-workspace/repos/fx-backtester   # or wherever you checked it out
git fetch origin
git switch feat/t14-config-plan
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

## Full suite

```
pytest -q
```
Expected: **1093 passed**, 0 failed, 0 errors (up from 1083 before this
round — 10 new tests).

```
ruff check .
ruff format --check .
git diff --check origin/main...HEAD
```
Expected: `All checks passed!`, `<N> files already formatted` with no
reformat needed, and no trailing-whitespace/no-newline-at-EOF
complaints.

## What changed in `src/fxbt/config.py`

1. `load_config`'s YAML branch: a new
   `except (ValueError, TypeError, RecursionError) as exc: raise
   ConfigError(f"{path}: invalid YAML: {exc}") from None` clause right
   after the existing `yaml.MarkedYAMLError`/`yaml.YAMLError` clauses.
2. `load_config`'s JSON branch: the same new clause (message says
   `invalid JSON`) right after the existing `json.JSONDecodeError`
   clause.
3. `_parse_cli_param`: now parses with `yaml.load(raw_value,
   Loader=_ConfigLoader)` instead of `yaml.safe_load(raw_value)`
   (dates stay strings, file/flags parity); catches
   `(yaml.YAMLError, ValueError, TypeError, RecursionError)`; and the
   scalar check is now `isinstance(value, bool | int | float | str) or
   value is None` (accept), rejecting everything else including `set`
   and `bytes` (previously only `list`/`dict` were rejected).

## Test cases and what they cover

Each test below should be run individually with `pytest -q
tests/test_config.py::<name>` to confirm it passes at HEAD, then you
can optionally re-verify the "kills mutant" claim yourself by reverting
the relevant line in `src/fxbt/config.py` and re-running — all of the
below are independently confirmed non-vacuous (I ran every one of them
against the stated mutant and watched it fail before the fix, then
restored the fix and reran the full suite green).

| # | Test | Input | Expected result | Mutant it kills / acceptance criterion |
|---|------|-------|------------------|------------------------------------------|
| 1 | `test_yaml_invalid_calendar_date_is_config_error_with_field_path` | Hand-written YAML text with a **literal, unquoted** `to: 2024-02-30` (not `yaml.safe_dump`) | `ConfigError` matching `ranges\[0\]\.to:` | **L1**: `_ConfigLoader` reverted to plain `yaml.SafeLoader`. Fixes F1 — the old version used `yaml.safe_dump`, which quotes the date string, so the test passed even with L1 active. |
| 2 | `test_yaml_int_tag_bad_value_is_config_error` | YAML file: `workers: !!int abc` | `ConfigError` matching the file path | Removing the new `except (ValueError, TypeError, RecursionError)` clause from `load_config`'s YAML branch (F2) |
| 3 | `test_yaml_timestamp_tag_bad_calendar_date_is_config_error` | YAML file: `name: !!timestamp 2024-02-30` | `ConfigError` matching the file path | Same YAML-branch clause as #2, via an *explicit* tag (bypasses the removed implicit resolver, so this is a genuinely different code path than test #1) |
| 4 | `test_yaml_5000_digit_integer_is_config_error` | YAML file: `spread_pips: 999...9` (5000 nines) | `ConfigError` matching the file path | Same YAML-branch clause (triggered by Python's int-string conversion digit limit, not a bad tag) |
| 5 | `test_json_5000_digit_integer_is_config_error` | JSON file: `{"spread_pips": 999...9}` (5000 nines) | `ConfigError` matching the file path | The same new clause in `load_config`'s **JSON** branch |
| 6 | `test_json_deeply_nested_is_config_error` | JSON file: `"["` repeated 100000 times | `ConfigError` matching the file path | The `RecursionError` arm of the JSON-branch clause |
| 7 | `test_flags_param_calendar_date_value_stays_a_string` | `--param fast=2024-02-30` | **Succeeds** — `cfg.algorithms[0].params["fast"] == "2024-02-30"` (a `str`), **no exception** | `_parse_cli_param` reverted to plain `yaml.safe_load` — that raises `ValueError: day is out of range for month` instead of returning the string. See the note below on why this is *not* a `ConfigError` case. |
| 8 | `test_flags_param_int_tag_bad_value_is_config_error` | `--param fast=!!int abc` | `ConfigError` matching `--param 'fast=!!int abc': ` | The new `(yaml.YAMLError, ValueError, TypeError, RecursionError)` catch added to `_parse_cli_param` |
| 9 | `test_flags_param_5000_digit_integer_is_config_error` | `--param fast=999...9` (5000 nines) | `ConfigError` matching `--param 'fast=<5000 nines>': ` | Same `_parse_cli_param` catch, via the digit-limit trigger |
| 10 | `test_flags_param_set_tag_is_rejected_as_not_a_scalar` | `--param fast=!!set {a}` | `ConfigError` matching `--param 'fast=!!set \{a\}': value must be a scalar, got set` | The scalar check reverted to only rejecting `list \| dict` (the pre-fix check) — a `set` (or `bytes` from `!!binary`) would silently pass through |
| 11 | `test_flags_param_date_value_stays_a_string_like_the_file_form` | `--param start=2024-01-05` | `cfg.algorithms[0].params["start"] == "2024-01-05"` (a `str`) | `_parse_cli_param` parsing with plain `yaml.safe_load` (keeps the implicit timestamp resolver) — would instead construct `datetime.date(2024, 1, 5)` |

**Important note on test #7** (`--param fast=2024-02-30`): the
architect's R3 bullet list names `--param fast=2024-02-30` under "each
asserting ConfigError", but after the R2 fix this value is parsed by
`_ConfigLoader` exactly like the file form, so it stays the plain
string `"2024-02-30"` and does **not** raise — `config.py` does not
validate algorithm-parameter *values*, only that the raw `--param`
scalar type is one of `None | bool | int | float | str`. I implemented
the test to match the actual, correct post-fix behavior (no exception,
string value) rather than literally asserting `ConfigError`, which
would be impossible to satisfy without reintroducing the bug R2 fixes
(re-enabling the timestamp resolver). If you believe this deviates from
architect intent, please flag it explicitly in your TEST_REPORT rather
than silently reinterpreting the test — I believe the literal R3
wording for this one bullet is inconsistent with the R2 fix it's
listed right next to, and the "same loader as file form" requirement
and the final bullet ("`--param start=2024-01-05` returns the string")
both confirm dates-stay-strings is the intended, correct behavior.

## Edge cases / failure paths already covered elsewhere (do not need
new tests, but worth spot-checking)

- `--param fast=[1,2]` and `--param fast=a: b` (list/dict) are still
  rejected — pre-existing tests `test_flags_param_list_value_rejected`
  / `test_flags_param_dict_value_rejected`, unaffected by this round's
  scalar-check rewrite (still both `False` under the new `isinstance`
  check too).
- `test_cli_param_bad_yaml_is_config_error` (`--param fast=[` —
  unterminated bracket) still passes: `yaml.load` with `_ConfigLoader`
  raises the same `yaml.YAMLError` as `yaml.safe_load` did for this
  input.
- `test_config_error_chains_are_raised_from_none` (missing file ->
  `__cause__ is None`) is unaffected; the new clauses also use `from
  None`.

## Mutation self-check I ran (reproduce if you want independent
confirmation)

```
cp src/fxbt/config.py /tmp/config_backup.py
```
Then, for the **L1** mutant, replace every `Loader=_ConfigLoader` with
`Loader=yaml.SafeLoader` and run:
```
pytest -q tests/test_config.py -k "calendar_date or date_value"
```
Expected: 3 failures (test #1, #7, #11 above).

For the **F2 removal** mutant, delete the two new
`except (ValueError, TypeError, RecursionError)` clauses from
`load_config` and the `(ValueError, TypeError, RecursionError)` part of
`_parse_cli_param`'s except tuple, then run:
```
pytest -q tests/test_config.py -k "int_tag or timestamp_tag or 5000_digit or deeply_nested"
```
Expected: 7 failures (tests #2-6, #8, #9 above).

For the **scalar-check** mutant, revert
`isinstance(value, bool | int | float | str) and value is not None` to
the old `isinstance(value, list | dict)` check, then run:
```
pytest -q tests/test_config.py -k "set_tag"
```
Expected: 1 failure (test #10 above).

Restore with `cp /tmp/config_backup.py src/fxbt/config.py` after each
check, and re-run the full suite to confirm it's back to 1093 passed
before moving on.

## CI

CI must be green on the exact final head SHA (lint, test (3.11), test
(3.13), ci):
```
gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<SHA>"
```
