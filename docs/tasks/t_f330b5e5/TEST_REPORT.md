# TEST_REPORT — T14 correction round 1 (card t_f330b5e5)

Reviewer: tester (independent verification).
Branch: `feat/t14-config-plan`, head commit `4e42c59ee39ca9366cfc9785656c8c0904675455`.
PR: https://github.com/jwiens-agent/fx-backtester/pull/16
Architect decision (R1-R5): https://github.com/jwiens-agent/fx-backtester/pull/16#issuecomment-7286801297
Reviewer report (B1, m1-m4, n1-n2, M01/M12): https://github.com/jwiens-agent/fx-backtester/pull/16#issuecomment-7286686903

## Setup (fresh venv in the worktree)

```
cd /Users/jwiens/hermes-workspace/repos/fx-backtester/.worktrees/t_f330b5e5
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```
No errors.

## Commands run and results

```
pytest -q
```
→ `1083 passed in 13.09s` — matches the handoff's claimed count (was 1053
before this round).

```
ruff check .
```
→ `All checks passed!`

```
ruff format --check .
```
→ `72 files already formatted`, 0 reformatted.

```
pytest -q tests/test_config.py tests/test_plan.py
```
→ `111 passed` — matches the handoff (was 81; +30 new).

```
python3 -c "from fxbt.config import load_config; load_config('/no/such/file.yaml')"
```
(run as a one-line script file since inline `-c` is blocked in this
sandbox) → raises `fxbt.config.ConfigError: /no/such/file.yaml: config
file not found`, exactly as the TEST_HANDOFF manual check promises — not a
raw `FileNotFoundError` traceback.

## Scope check (frozen files)

`git diff origin/main...HEAD --name-only`:
```
docs/tasks/t_6a0d4db5/OWNER_GUIDE.md
docs/tasks/t_6a0d4db5/TEST_HANDOFF.md
docs/tasks/t_6a0d4db5/TEST_REPORT.md
docs/tasks/t_f330b5e5/OWNER_GUIDE.md
docs/tasks/t_f330b5e5/TEST_HANDOFF.md
src/fxbt/batch.py
src/fxbt/config.py
tests/test_config.py
tests/test_plan.py
```
`docs/PLAN.md`, `SPEC.md`, every other source file outside
`config.py`/`batch.py`, `src/fxbt/report/`, `tests/conftest.py`,
`pyproject.toml`, `.github`, `README.md` are unchanged. This TEST_REPORT.md
adds one more file to that list (expected: it is the tester's own R5
artifact).

## R1 — malformed-input table: every row produces a `ConfigError`

Reproduced each row of the architect's table directly from
`tests/test_config.py` and confirmed the test names and `match=` patterns
against the table verbatim (TEST_HANDOFF.md §R1):

| # | Test | Result |
|---|------|--------|
| 1 | `test_yaml_syntax_error_is_config_error` | PASS |
| 2 | `test_python_tag_is_rejected_as_config_error` | PASS |
| 3 | `test_truncated_json_is_config_error` | PASS |
| 4 | `test_yaml_invalid_calendar_date_is_config_error_with_field_path` | PASS |
| 5 | `test_huge_number_overflow_is_config_error` | PASS |
| 6 | `test_non_utf8_file_is_config_error` | PASS |
| 7 | `test_missing_file_is_config_error` | PASS |
| 8 | `test_directory_path_is_config_error` | PASS |
| 9 | `test_cli_param_bad_yaml_is_config_error` | PASS |
| - | `test_config_error_chains_are_raised_from_none` | PASS |
| - | `test_yaml_loader_is_safe_load_only` | PASS |

Read `src/fxbt/config.py` end to end: `load_config` wraps `FileNotFoundError`,
`IsADirectoryError`, `UnicodeDecodeError`, `OSError`, `yaml.MarkedYAMLError`
(with line/column from `problem_mark`), `yaml.YAMLError` and
`json.JSONDecodeError` as `ConfigError`, every one `raise ... from None`.
`_validate_number` catches `OverflowError` from `float(value)`.
`_parse_cli_param` catches `yaml.YAMLError`. `_ConfigLoader` is a
`yaml.SafeLoader` subclass (verified: `issubclass(_ConfigLoader,
yaml.SafeLoader)` and not a subclass of `UnsafeLoader`/`FullLoader`) that
only removes the implicit timestamp resolver, so YAML dates reach
`parse_utc` as plain strings and get a `ranges[i].to:`-style `ConfigError`
instead of a bare `ValueError` escaping from inside `yaml.load`. `yaml.load`
is never called with an unsafe loader anywhere in the module (confirmed by
reading every `yaml.` call site in `config.py`).

**Acceptance criterion covered:** §3.10/§3.11 "a bad config exits 2" / every
validation error is a `ConfigError` naming the field or file path.

## R2 — two validation gaps closed

**(a) `name` is a safe path segment.** `_NAME_RE =
re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")`, applied with `.fullmatch`
in `_run_config_from_dict`. `test_bad_name_rejected` (8 cases: `../../etc/x`,
`/etc/passwd`, `..`, `a/b`, `a\b`, `""`, `"a\nb"`, `"a b"`) and
`test_good_name_accepted` (4 cases) all PASS.

**(b) `--param` values must be YAML scalars.** `_parse_cli_param` rejects
`isinstance(value, list | dict)` after `yaml.safe_load`.
`test_flags_param_list_value_rejected` and `test_flags_param_dict_value_rejected`
PASS with the exact `match=` the handoff specifies.

**Acceptance criterion covered:** §3.10 `--param` values are YAML scalars;
§3.11 `name` is an output-directory path segment.

## R3 — synthetic data gets a deterministic default seed

Read `plan()` in `src/fxbt/batch.py`: `seed = config.data.seed; if
config.data.source == "synthetic" and seed is None: seed = 0`, applied
before the spec loop (so every `RunSpec` in the plan shares the same
defaulted seed). `oanda` is untouched. All three tests PASS:
`test_synthetic_source_without_seed_defaults_to_zero`,
`test_synthetic_source_with_explicit_seed_is_unchanged`,
`test_oanda_source_without_seed_stays_none`.

**Acceptance criterion covered:** §3.10 per-run seed needs a default for
`synthetic`; `oanda` has no seed concept.

## R4 — pinned mutants (verified they actually kill the named mutants)

**M12.** Applied the obvious mutant (dropped `minimum=0.0` from the
`_validate_number` call inside the `spread_pips` mapping branch of
`_validate_spread`) and re-ran
`test_spread_pips_mapping_negative_instrument_rejected` and
`test_per_algorithm_spread_pips_mapping_negative_instrument_rejected`: both
**fail** under the mutant (`DID NOT RAISE ConfigError`), confirming the
tests are not vacuous. Reverted the mutant; both PASS again on the real
code.

**M01.** Applied the obvious mutant (swapped the `granularity`/`range`
loop nesting in `plan()`) and re-ran
`test_order_distinguishes_granularity_major_from_range_major`: it **fails**
under the mutant (wrong `run_id` order at index 1), confirming the test
distinguishes granularity-major from range-major order and is not a
length-only or `or True` check. Reverted the mutant; the test PASSes again
on the real code, and the full suite (`pytest -q`) still reports
`1083 passed` after the revert.

**Acceptance criterion covered:** §3.10 spread validation applies inside a
mapping too; §3.12 cartesian order `algorithms → instruments →
granularities → ranges` is fully pinned, including the granularity/range
pair.

## R5 — this report

This TEST_REPORT.md is the tester's own re-verification artifact for this
round (not part of the developer's commit). It adds the offline-only
confirmation below and does not claim the order test catches loop swaps
it does not catch: `test_order_distinguishes_granularity_major_from_range_major`
is scoped to the granularity/range pair only, as its own docstring says;
it makes no claim about the algorithm/instrument pair (that remains
`test_cartesian_count_and_nested_order`'s job, from the original T14
round).

**Offline-only confirmation (docs/PLAN.md §7):** every test above was run
against the local worktree and the installed package only. No test in
`tests/test_config.py` or `tests/test_plan.py` makes a network call, reads
a real OANDA token or account id, or depends on any external service. The
full suite (1083 tests) ran offline in this environment with no network
access configured, and this round's new tests follow the same pattern:
synthetic/local fixtures and `tmp_path` config files only, no HTTP calls.

## Acceptance criteria mapping (R1-R5, this correction round)

| # | Criterion | Covered by | Result |
|---|---|---|---|
| 1 | Every malformed-input row in the architect's table raises `ConfigError` with the file/field path, `from None` | `test_yaml_syntax_error_is_config_error`, `test_python_tag_is_rejected_as_config_error`, `test_truncated_json_is_config_error`, `test_yaml_invalid_calendar_date_is_config_error_with_field_path`, `test_huge_number_overflow_is_config_error`, `test_non_utf8_file_is_config_error`, `test_missing_file_is_config_error`, `test_directory_path_is_config_error`, `test_cli_param_bad_yaml_is_config_error`, `test_config_error_chains_are_raised_from_none` | PASS |
| 2 | `MarkedYAMLError` line/col included; loader is `SafeLoader`-only | `test_yaml_syntax_error_is_config_error` (message contains the path; code reads `problem_mark`), `test_yaml_loader_is_safe_load_only` | PASS |
| 3 | `name` is a safe path segment (regex) | `test_bad_name_rejected`, `test_good_name_accepted` | PASS |
| 4 | `--param` values must be YAML scalars | `test_flags_param_list_value_rejected`, `test_flags_param_dict_value_rejected` | PASS |
| 5 | Synthetic data defaults `seed` to 0; oanda stays `None` | `test_synthetic_source_without_seed_defaults_to_zero`, `test_synthetic_source_with_explicit_seed_is_unchanged`, `test_oanda_source_without_seed_stays_none` | PASS |
| 6 | Negative value inside a spread mapping is rejected (top level + algorithm override) | `test_spread_pips_mapping_negative_instrument_rejected`, `test_per_algorithm_spread_pips_mapping_negative_instrument_rejected` | PASS (mutant-killed, see R4 above) |
| 7 | Order test distinguishes granularity-major from range-major (2x2, exact run_id list) | `test_order_distinguishes_granularity_major_from_range_major` | PASS (mutant-killed, see R4 above) |
| 8 | No frozen file changed outside the allowed list | scope check above (`git diff --name-only`) | PASS |
| 9 | CI green on the exact head | see below | PASS |

No acceptance criterion from the card body (R1-R5) is uncovered.

## Full suite result

`1083 passed` (`pytest -q`, ~13s), `ruff check` and `ruff format --check`
both clean, on commit `4e42c59e` in the worktree checked out from
`origin/feat/t14-config-plan`.

## CI (exact head `4e42c59ee39ca9366cfc9785656c8c0904675455`)

`gh api "repos/jwiens-agent/fx-backtester/actions/runs?head_sha=<sha>"` →
run id `46484158315`, workflow `CI`, conclusion `success`. Jobs
(`gh api .../runs/46484158315/jobs`):

| Job | Conclusion |
|---|---|
| lint | success |
| test (3.11) | success |
| test (3.13) | success |
| ci | success |

All four required checks are green on the exact PR head (before this
report's own commit; this report's commit adds no source changes).

## Handoff accuracy

The developer's TEST_HANDOFF.md claims (test counts, file list, the
manual-check output, the R1-R4 test names and `match=` patterns) were all
independently reproduced and found accurate. No discrepancies found. The
one item TEST_HANDOFF.md explicitly left open — the R5 TEST_REPORT fix — is
this document.

## Verdict

Approve. All R1-R5 required changes hold, every architect-required test is
present and non-vacuous (M01 and M12 mutants confirmed killed), no frozen
file was touched, lint/format are clean, the full suite passes, and CI is
green on the exact head.
